// pwa/store.js
// @ts-check
// Lokaler Zustand der Handy-Erfassung: erfasste Tage, die Warteschlange der noch nicht
// übertragenen und die Meta-Daten (Adresse, Token, Kategorien …). Rein bis auf den
// Adapter, der das Schreiben übernimmt (IndexedDB in `db.js`, Speicher in den Tests).
//
// Jeder Tag trägt `dirty_version` (steigt mit jeder Änderung) und `synced_version` (der
// Stand, den der Desktop bestätigt hat); „nicht übertragen“ heißt `dirty_version >
// synced_version`. Das schließt die Lücke zwischen Senden und Antwort: wurde der Tag
// inzwischen erneut geändert, bleibt die lokale Fassung stehen und der nächste Abgleich
// merged erneut.
//
// Jede mutierende Methode für Tage und Reservierungen (und `applyResponse`) ändert den Cache synchron und ruft danach
// EINMAL `_commit(ops)` (schreibt über `adapter.batch`): ein Tag und das neue Token werden nie getrennt geschrieben.
// Transaktionen für Tage und Reservierungen entstehen in Aufrufreihenfolge, eine zusätzliche Warteschlange braucht
// es dafür nicht. Scheitert das Schreiben, wirft die Methode; der Cache ist dem Speicher dann
// voraus, und die Oberfläche meldet den Fehler. `applyResponse` schreibt dabei bedingt (s. dort).
//
// Jede andere Änderung der Meta läuft über `updateMeta`: es liest die Meta frisch, rechnet die Änderung auf diesem
// Stand und schreibt bedingt; hat ein anderer Tab sie seit dem Lesen geändert, beginnt es von vorn. So überschreibt
// ein veralteter Tab keine Felder, die ein anderer geschrieben hat (Krankheitstage, Kategorien, Zähler). Die
// Änderungen eines Tabs laufen nacheinander durch eine Warteschlange: die spätere gewinnt, und eigene Aufrufe
// verbrauchen einander keine Versuche. Der Speicher übernimmt danach den geschriebenen Stand; `setMeta` mischt seinen
// Patch zusätzlich sofort ein. Gibt `updateMeta` auf, gilt im Speicher der zuletzt gelesene Stand der Datenbank.
//
// Die laufende Schicht von Check-in & Check-out (#582) steht in der Meta (`checkin_shift`). Einchecken und Verwerfen
// laufen über `updateMeta`. Auschecken schreibt Tag und Meta zusammen und bedingt, durch die Meta-Warteschlange, und
// den Speicher erst nach Erfolg: es gibt nie einen Slot ohne Ende der Schicht und nie eine verlorene Schicht.
import { addDays, isIsoDate, localIsoDate, normalizeSlots, utcStamp, validateSlots } from './minutes.js';
import { normalizeSlotOrder, sortedSlots } from './slot-order.js';
import {
  RESERVATION_HORIZON_DAYS, normalizeReservationSlots, reservationEditable, reservationSignature,
  validateReservationSlots,
} from './reservations.js';
import { aheadDays } from './window-policy.js';
import { blockSignature, categoryRows, validateCategoryRows } from './categories.js';
import { checkNote } from './notes.js';
import { checkoutNotes, cleanShift, normalizeCheckinOffset } from './checkin.js';
import { MAX_SICK_BLOCK_DAYS, sickRange } from './sick.js';
import { StaleWriteError, WIPE_KEY, WipedError, sameRaw } from './write-guard.js';

/** @typedef {import('./checkin.js').Shift} Shift */

/** Ein Krankheitstag des Handys (Meta `sick`, Schlüssel = Datum). `minutes` ist `null`, solange der Desktop sie
 *  nicht gerechnet hat; ein Tombstone trägt 0. Versionen wie bei den Tagen.
 * @typedef {object} SickRecord
 * @property {number | null} minutes
 * @property {string} modified_at
 * @property {boolean} deleted
 * @property {number} dirty_version
 * @property {number} synced_version
 * @property {string | null} error
 */

/** Die Meta des Stores. `null` heißt bei den markierten Feldern „älterer Desktop“ (Feature-Erkennung), nie „leer“.
 * @typedef {object} Meta
 * @property {string | null} address         Adresse des Desktops im LAN; null = nicht gekoppelt
 * @property {string} token
 * @property {string} token_expires_at
 * @property {string} key                    Geräteschlüssel k_dev (base64url, #249)
 * @property {number} seq                    höchster gesendeter Anfragezähler (Replay-Schutz)
 * @property {string} device_id
 * @property {string} desktop_name
 * @property {string} last_pull_at
 * @property {string[]} categories
 * @property {Record<string, any> | null} defaults       Standardzeiten (#288); null = älterer Desktop
 * @property {{ name: string, version: string, platform: string }} desktop
 * @property {number} window_days
 * @property {number} window_wish            gewünschtes Fenster in Tagen (#250)
 * @property {number} window_wish_acked      Wunsch der zuletzt angewandten Antwort (#292)
 * @property {number | null} window_ahead    Tage nach heute (#265); null = älterer Desktop
 * @property {number | null} window_max      Obergrenze; null = kam nicht mit. Drei Zustände mit `window_max_known`
 * @property {boolean} window_max_known      erst nach der ersten angewandten Antwort wahr
 * @property {number} storage_hint_dismissed_at
 * @property {boolean} auto_update
 * @property {boolean} lock_enabled
 * @property {string} lock_credential
 * @property {number} lock_delay_ms
 * @property {string} note_display         Notiz in der Wochenliste: 'line' | 'inline' (#519)
 * @property {number} shift_step_minutes
 * @property {boolean} reservations_enabled
 * @property {boolean} reservation_pause
 * @property {boolean} desktop_unpair
 * @property {boolean} slot_notes            Desktop liefert und versteht `notiz` an Ist-Zeit-Slots (#519)
 * @property {string} slot_order
 * @property {boolean} settings_writable
 * @property {Record<string, any> | null} reminders      Block `reminders` der letzten Antwort (#331); null = Desktop kennt ihn nicht
 * @property {boolean} push_enabled
 * @property {string | null} push_signature  Signatur des zuletzt an den Relay gesendeten Plans
 * @property {number} push_sent_at
 * @property {string | null} push_endpoint   Endpoint des Abos, das der Relay zuletzt angenommen hat
 * @property {string} relay_secret
 * @property {'lan' | 'relay'} transport
 * @property {string} box_secret
 * @property {number} box_have
 * @property {{ modified_at: string, dirty_version: number, synced_version: number, error: string | null } | null} categories_edit
 * @property {boolean} sick_capable          Desktop kennt Krankheitstage (Feld `sick_days` der Antwort)
 * @property {Record<string, SickRecord>} sick  Krankheitstage je Datum, in der Meta statt in einem eigenen Object Store
 * @property {boolean} checkin_enabled      Check-in & Check-out bei Reservierungen eingeschaltet; gerätelokal
 * @property {number | null} checkin_remind_in   Minuten relativ zum geplanten Beginn (negativ = vorher), null = keine Erinnerung
 * @property {number | null} checkin_remind_out  dasselbe relativ zum geplanten Ende
 * @property {string[]} checkin_off_categories  Kategorien (nach Namen), für die es kein Check-in gibt
 * @property {Shift | null} checkin_shift       die laufende Schicht
 * @property {boolean} excluded
 * @property {any[]} conflicts
 * @property {string} server_time
 */

/** @type {Readonly<Meta>} */
const DEFAULT_META = Object.freeze({
  address: null,
  token: '',
  token_expires_at: '',
  key: '',                 // Geräteschlüssel k_dev (base64url), kommt verschlüsselt mit der Kopplungsantwort (#249)
  seq: 0,                  // höchster gesendeter Anfragezähler (Replay-Schutz); wird VOR dem Senden abgelegt
  device_id: '',
  desktop_name: '',
  last_pull_at: '',
  categories: [],
  defaults: null,          // Standardzeiten des Desktops (#288); null bei älterem Desktop
  desktop: { name: '', version: '', platform: '' },
  window_days: 90,
  window_wish: 90,         // gewünschtes Fenster in Tagen (#250); der Desktop deckelt
  window_wish_acked: 90,   // der Wunsch, zu dem die letzte angewandte Antwort gehört (#292)
  window_ahead: null,      // Tage nach heute, die der Desktop mitschickt (#265); null = älterer Desktop
  window_max: null,        // Obergrenze des Desktops; null = kam nicht mit (älterer Desktop)
  window_max_known: false, // erst nach der ersten angewandten Antwort wahr; vorher weiß man nichts
  storage_hint_dismissed_at: 0, // wann der Speicher-Hinweis geschlossen wurde (ms); gerätelokal, 7 Tage Ruhe
  auto_update: false,      // Updates der PWA automatisch einspielen (#290); gerätelokal, Standard aus
  lock_enabled: false,     // App-Sperre über die Geräte-Entsperrung (#490); gerätelokal, Standard aus
  lock_credential: '',     // Credential-ID (base64url) des Passkeys der Sperre; ohne sie gilt die Sperre nicht
  lock_delay_ms: 60000,    // Frist nach dem Verlassen der App, vor der gesperrt wird (0, 1 Minute, 5 Minuten)
  shift_step_minutes: 10,  // Schrittweite des Wischs auf den Zeitfeldern (#500): 0 = aus, sonst 5/10/15/30/60; gerätelokal
  note_display: 'line',    // Notiz in der Wochenliste (#519): line (eigene Zeile) | inline (hinter der Kategorie); gerätelokal
  reservations_enabled: false, // Desktop bietet Reservierungen an (Feld in der Antwort); fehlt es, bleibt alles verborgen
  reservation_pause: false,   // Desktop versteht `pause` an Reservierungs-Slots (Feld `reservation_pause`, #455); sonst geht sie nie auf den Draht
  slot_order: 'chrono',       // Reihenfolge der Slots (Feld `slot_order` der Antwort, #520): chrono | category | custom
  slot_notes: false,          // Desktop liefert und versteht `notiz` an Ist-Zeit-Slots (Feld `slot_notes` der Antwort, #519)
  desktop_unpair: false,      // Desktop kennt `POST /v1/unpair` (Feld `unpair` der Antwort, #499); sonst warnt die Rückfrage vor dem Trennen
  settings_writable: false,   // Desktop versteht `settings` (Feld `writable_settings` in der Antwort); sonst ist das Bearbeiten aus
  reminders: null,            // Block `reminders` der letzten Antwort (#331); null = Desktop kennt ihn nicht
  push_enabled: false,        // Benachrichtigungen in diesem Gerät eingeschaltet (#331); die Erlaubnis selbst liegt im Browser
  push_signature: null,       // Signatur des zuletzt an den Relay gesendeten Plans
  push_sent_at: 0,            // wann das war (ms); nach 12 h wird auch ein unveränderter Plan erneuert
  push_endpoint: null,        // Endpoint des Abos, das der Relay zuletzt angenommen hat; weicht das Abo ab, wird neu angemeldet
  relay_secret: '',           // Geheimnis dieses Handys beim Push-Relay (Identität und Bearer); gerätelokal
  transport: 'lan',           // Weg zum Desktop (#358): 'lan' (HTTP im WLAN) oder 'relay' (Box des Relays); ältere Stände: 'lan'
  box_secret: '',             // Geheimnis der Box bei transport 'relay' (Subprotocol der WebSocket); sonst leer, nie angezeigt
  box_have: 0,                // `ver` des zuletzt empfangenen `slot` der Box; wächst nur, bei `wiped` wieder 0
  categories_edit: null,      // Kategorien-Block des Handys: { modified_at, dirty_version, synced_version, error } oder null
  sick_capable: false,        // Desktop kennt Krankheitstage (Feld `sick_days`); sonst verborgen, nichts gesendet, nichts gelöscht
  sick: {},                   // Krankheitstage je Datum (SickRecord); in der Meta, damit die IndexedDB-`VERSION` 2 bleibt
  checkin_enabled: false,     // Hauptschalter von Check-in & Check-out; gerätelokal, ohne Abgleich
  checkin_remind_in: 0,       // Erinnerung zum Check-in: Minuten zum geplanten Beginn, null = aus
  checkin_remind_out: 0,      // Erinnerung zum Check-out: Minuten zum geplanten Ende, null = aus
  checkin_off_categories: [], // Kategorien ohne Check-in, nach Namen
  checkin_shift: null,        // die laufende Schicht (cleanShift) oder null
  excluded: false,
  conflicts: [],
  server_time: '',
});

/** So oft beginnt ein bedingtes Schreiben neu, wenn zwischen Lesen und Schreiben jemand außerhalb der eigenen
 *  Warteschlange geschrieben hat: ein anderer Tab oder die Antwort eines Abgleichs. */
export const MAX_WRITE_ATTEMPTS = 5;

/** Pause vor dem `attempt`-ten Neuversuch (1, 2, …): Obergrenze 5, 10, 20, 40 ms, die Dauer zufällig zwischen der Hälfte
 *  und dem Ganzen. Ohne Pause ist ein Tab, der einen Stoß Schreibvorgänge in seiner Warteschlange hat, bei jedem Versuch
 *  schneller als der andere, und der gibt nach `MAX_WRITE_ATTEMPTS` auf. Ein `setTimeout`, damit die Makrotasks des
 *  anderen Tabs dazwischen laufen können; die Streuung verhindert, dass zwei Verlierer im Gleichschritt bleiben.
 *  @param {number} attempt
 *  @returns {Promise<void>} */
function retryPause(attempt) {
  const cap = 5 * 2 ** Math.min(attempt - 1, 3);
  return new Promise((resolve) => { setTimeout(resolve, cap * (0.5 + Math.random() / 2)); });
}

/** @typedef {'running' | 'none' | 'sick' | 'invalid'} CheckinErrorKind */

/** @type {Record<CheckinErrorKind, string>} */
const CHECKIN_TEXTS = {
  running: 'Auf diesem Handy läuft schon ein Check-in.',
  none: 'Es läuft kein Check-in.',
  sick: 'An diesem Tag bist du krank gemeldet.',
  invalid: 'Der Check-in ist ungültig.',
};

/** Ein abgelehntes Einchecken oder Auschecken; geschrieben wurde dann nichts. `kind`: `running` (es läuft schon eine
 *  Schicht, `shift` ist sie), `none` (die Schicht, für die der Aufruf gilt, läuft nicht mehr), `sick` (der Tag der Schicht
 *  ist ein Krankheitstag), `invalid` (die Schicht ist unbrauchbar oder der Slot besteht die Prüfung des Tages-Editors
 *  nicht; dann deren Text). */
export class CheckinError extends Error {
  /** @param {CheckinErrorKind} kind
   *  @param {string} [message]
   *  @param {Shift | null} [shift] */
  constructor(kind, message = CHECKIN_TEXTS[kind], shift = null) {
    super(message);
    this.name = 'CheckinError';
    this.kind = kind;
    this.shift = shift;
  }
}

/** Ist `fresh` (aus der Datenbank) die Schicht `expected`, für die ein Dialog offen ist? Verglichen werden Tag, Start,
 *  Pause und der eingecheckte Slot: ein anderer Tab kann inzwischen verworfen und neu eingecheckt haben, und dessen
 *  Schicht darf ein veralteter Dialog weder schließen noch verwerfen.
 *  @param {Shift | null} fresh
 *  @param {Shift | null | undefined} expected */
function sameShift(fresh, expected) {
  if (!fresh || !expected?.slot) return false;
  return fresh.date === expected.date && fresh.started === expected.started && fresh.pause === expected.pause
    && fresh.slot.start === expected.slot.start && fresh.slot.end === expected.slot.end
    && fresh.slot.kategorie === expected.slot.kategorie;
}

const MAX_RESERVATIONS_PER_REQUEST = 400;      // Gegenstück zu `MAX_RESERVATIONS` in src/mobile_reservations.py
const MAX_SICK_PER_REQUEST = 400;              // Gegenstück zu `MAX_SICK_DAYS` in src/mobile_sick.py
const FUTURE_LIMIT_MS = 14 * 60 * 1000;
const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const isDirty = (record) => record.dirty_version > record.synced_version;
/** Inhalt eines Tages oder einer Reservierung, wie er gespeichert ist: `deleted` und die Slots samt Notiz und Pause in
 *  ihrer Reihenfolge. Nicht die Form auf dem Draht: die lässt Notiz bzw. Pause weg, wenn der Desktop sie nicht kennt,
 *  und ein Vergleich mit ihr hielte einen solchen Tag bei jedem Abgleich für geändert.
 *  @param {{ slots: unknown[], deleted: boolean }} entry */
const contentOf = (entry) => JSON.stringify([entry.deleted === true, entry.slots]);
/** Ist `record` noch genau die Fassung, die der Abgleich gesendet hat? Die Versionsnummer allein reicht nicht: ein
 *  zweiter Tab zählt auf seinem eigenen Stand und kommt während der Anfrage auf dieselbe Nummer (#584). Der Stempel auch
 *  nicht: liegt der bisherige vor der Uhr, rechnen beide Tabs „bisheriger + 1 s“ (#642). Deshalb zählt auch der Inhalt.
 *  @param {{ dirty_version: number, entry: { modified_at: string, slots: unknown[], deleted: boolean } }} record
 *  @param {number | undefined} version
 *  @param {{ modified_at: string } | undefined} sent
 *  @param {string | undefined} content  `contentOf` des gesendeten Stands, aus dem Schnappschuss; fehlt er, gilt der
 *    Stand als geändert (die sichere Richtung: er geht noch einmal hinaus) */
const sentUnchanged = (record, version, sent, content) => version !== undefined && version === record.dirty_version
  && sent?.modified_at === record.entry.modified_at && content === contentOf(record.entry);
const editDirty = (edit) => Boolean(edit) && edit.dirty_version > edit.synced_version;

/** Die lesbaren Krankheitstage einer gespeicherten Meta; Unbrauchbares entfällt (wie bei den Tagen). */
function cleanSickRecords(raw) {
  /** @type {Record<string, SickRecord>} */
  const out = {};
  if (!isObject(raw)) return out;
  for (const [date, record] of Object.entries(raw)) {
    if (!isIsoDate(date) || !isObject(record)) continue;
    const { minutes, modified_at: stamp, deleted, dirty_version: dirty, synced_version: synced, error } = record;
    if (!(minutes === null || Number.isInteger(minutes)) || typeof stamp !== 'string' || typeof deleted !== 'boolean'
      || !Number.isInteger(dirty) || !Number.isInteger(synced)) continue;
    out[date] = { minutes, modified_at: stamp, deleted, dirty_version: dirty, synced_version: synced,
      error: typeof error === 'string' ? error : null };
  }
  return out;
}

/** Die Meta aus einem gespeicherten Wert: Standardwerte für fehlende Felder, unbrauchbare Krankheitstage entfallen.
 *  @param {any} stored  der Wert des Datensatzes `meta`; fehlt er oder ist er kein Objekt, gelten die Standardwerte
 *  @returns {Meta} */
function normalizeMeta(stored) {
  const meta = { ...structuredClone(DEFAULT_META), ...(isObject(stored) ? stored : {}) };
  return {
    ...meta,
    sick_capable: meta.sick_capable === true,
    sick: cleanSickRecords(meta.sick),
    checkin_enabled: meta.checkin_enabled === true,
    checkin_remind_in: normalizeCheckinOffset(meta.checkin_remind_in),
    checkin_remind_out: normalizeCheckinOffset(meta.checkin_remind_out),
    checkin_off_categories: Array.isArray(meta.checkin_off_categories)
      ? meta.checkin_off_categories.filter((name) => typeof name === 'string') : [],
    checkin_shift: cleanShift(meta.checkin_shift),
  };
}

function signature(slots) {
  // Reihenfolge der Slots ist keine Änderung (wie am Desktop); eine geänderte Notiz schon.
  return JSON.stringify(slots.map((s) => [s.start, s.end, s.pause, s.kategorie, s.notiz ?? '']).sort());
}

function validRecord(date, record) {
  if (!isIsoDate(date) || !isObject(record) || !isObject(record.entry)) return false;
  const { entry } = record;
  return Array.isArray(entry.slots) && typeof entry.modified_at === 'string'
    && typeof entry.deleted === 'boolean'
    && Number.isInteger(record.dirty_version) && Number.isInteger(record.synced_version);
}

/** Ein gespeicherter Tag (Object Store `entries`).
 * @typedef {object} DayRecord
 * @property {{ slots: any[], modified_at: string, device_id?: string, deleted: boolean }} entry
 * @property {number} dirty_version
 * @property {number} synced_version
 * @property {string | null} error
 * @property {boolean} notes_known
 * @property {string | null} notes_base
 */

/** Ein gelesener Datensatz eines Tages in der Form des Stores, oder `null`, wenn er unbrauchbar ist: er wird dann
 *  übersprungen, nie geworfen. Für `_read` (je Zeile) und `checkout`.
 *  @param {string} date
 *  @param {any} value
 *  @returns {DayRecord | null} */
function storedDay(date, value) {
  if (!isObject(value)) return null;
  const record = {
    entry: value.entry,
    dirty_version: value.dirty_version,
    synced_version: Number.isInteger(value.synced_version) ? value.synced_version : 0,
    error: typeof value.error === 'string' ? value.error : null,
    notes_known: value.notes_known === true,
    notes_base: typeof value.notes_base === 'string' ? value.notes_base : null,
  };
  return validRecord(date, record) ? record : null;
}

/** Schlüssel eines geschriebenen Datensatzes (Object Store und Schlüssel), für `Store._commit` und `load()`. */
const writeMark = (store, key) => `${store}/${key}`;

/** Übernimmt für jeden Schlüssel von `store`, den `kept` nennt, den Stand aus `current` in `fresh` (fehlt er dort,
 *  fehlt er auch in `fresh`): dieser Tab hat ihn geschrieben, nachdem `fresh` gelesen wurde. */
function keepWritten(kept, store, fresh, current) {
  const prefix = writeMark(store, '');
  for (const mark of kept) {
    if (!mark.startsWith(prefix)) continue;
    const key = mark.slice(prefix.length);
    if (current.has(key)) fresh.set(key, current.get(key));
    else fresh.delete(key);
  }
}

export class Store {
  constructor(adapter, now = () => new Date()) {
    this._adapter = adapter;
    this._now = now;
    this._days = new Map();
    this._reservations = new Map();
    /** @type {Meta} */
    this._meta = structuredClone(DEFAULT_META);
    /** @type {Map<string, number>} Schreibvorgänge je Schlüssel (`writeMark`), die der Adapter noch nicht abgeschlossen hat. */
    this._unsettled = new Map();
    /** @type {Set<Set<string>>} Je laufendem `load()` die Schlüssel, die währenddessen geschrieben werden. */
    this._loadWatchers = new Set();
    /** @type {Set<Promise<void>>} Je laufendem Schreibvorgang ein Versprechen, das an seinem Ende erfüllt wird. */
    this._inflight = new Set();
    /** @type {{ patch: Partial<Meta> }[]} Die Patches der `setMeta`-Aufrufe dieses Tabs, deren Schreiben noch läuft,
     *  in Aufrufreihenfolge: sie stehen schon im Speicher und bleiben dort, bis ihr Schreiben fertig ist. */
    this._pendingMeta = [];
    /** @type {Promise<void>} Ende der Warteschlange der Meta-Änderungen dieses Tabs; scheitert nie. */
    this._metaQueue = Promise.resolve();
    /** @type {string | null} Der Tag, den ein Check-out gerade schreibt (s. `markDayError`). */
    this._checkoutDay = null;
    this._frozen = false;
    /** @type {any} Der echte Adapter, solange der Store eingefroren ist (`freeze`/`thaw`). */
    this._liveAdapter = null;
    /** @type {any} Die Löschkennung der Datenbank beim ersten Laden (`undefined`: noch nie gelöscht, #590). */
    this._epoch = undefined;
    this._loaded = false;
    this._wiped = false;
    /** @type {() => void} Läuft einmal, wenn ein anderer Tab alle Daten gelöscht hat; der Store ist dann eingefroren. */
    this.onWiped = () => {};
  }

  /** Schreibt `ops` über den Adapter, als eine Transaktion, nur wenn jeder Datensatz in `expect` noch seinem
   *  Bezugspunkt entspricht (sonst `StaleWriteError`). Bis das Schreiben abgeschlossen ist, gilt jeder Schlüssel
   *  als offen, und ein laufendes `load()` erfährt von ihm: der Stand im Speicher ist dann neuer als das, was
   *  `load()` liest (#564). Hat ein anderer Tab inzwischen alles gelöscht, wird nichts geschrieben und es wirft
   *  `WipedError` (#590).
   *  @param {{ store: string, op: string, key: string, value?: any }[]} ops
   *  @param {{ expect?: { store: string, key: string, baseline: any }[] }} [options] */
  async _commit(ops, { expect = [] } = {}) {
    const marks = ops.map(({ store, key }) => writeMark(store, key));
    for (const mark of marks) {
      this._unsettled.set(mark, (this._unsettled.get(mark) ?? 0) + 1);
      for (const watcher of this._loadWatchers) watcher.add(mark);
    }
    /** @type {() => void} */
    let finished = () => {};
    const running = new Promise((resolve) => { finished = () => resolve(undefined); });
    this._inflight.add(running);
    try {
      await this._adapter.batch(ops, { expect, epoch: this._epoch });
    } catch (error) {
      if (error instanceof WipedError) this._markWiped();
      throw error;
    } finally {
      for (const mark of marks) {
        const left = (this._unsettled.get(mark) ?? 1) - 1;
        if (left > 0) this._unsettled.set(mark, left);
        else this._unsettled.delete(mark);
      }
      this._inflight.delete(running);
      finished();
    }
  }

  /** Wartet, bis kein Schreibvorgang dieses Stores mehr läuft, auch keiner, der währenddessen dazukommt. */
  async _settle() {
    while (this._inflight.size > 0) await Promise.all([...this._inflight]);
  }

  /** Ab jetzt schreibt und liest dieser Store nichts mehr, bis `thaw()` ihn freigibt; `setMeta` und `updateMeta` ändern
   *  auch den Speicher nicht mehr (Trennen, #499, #585; Begründung in `pwa/CLAUDE.md`, „Trennen“). Gesperrt wird sofort,
   *  erfüllt wird erst, wenn die Schreibvorgänge angekommen sind, die schon unterwegs waren: sie schreiben noch in die
   *  echte Datenbank, das Löschen muss nach ihnen kommen. */
  async freeze() {
    this._block();
    await this._settle();
  }

  _block() {
    if (this._frozen) return;
    this._frozen = true;
    this._liveAdapter = this._adapter;
    // Leer bis auf die Löschkennung: ein `load()` im eingefrorenen Zustand hielte die Daten sonst für gelöscht.
    const kept = this._epoch === undefined ? [] : [{ key: WIPE_KEY, value: this._epoch }];
    this._adapter = {
      getAll: async (/** @type {string} */ name) => (name === 'meta' ? kept : []),
      read: async () => ({ value: undefined, baseline: undefined }),
      baseline: () => undefined,
      batch: async () => {},
    };
  }

  /** Ein anderer Tab hat alles gelöscht (#590): was dieser Tab noch weiß, darf nie zurück in die Datenbank. Sperrt
   *  endgültig (`thaw()` hebt es nicht auf) und meldet es einmal. */
  _markWiped() {
    if (this._wiped) return;
    this._wiped = true;
    this._block();
    this.onWiped();
  }

  /** Hebt `freeze()` auf, wenn das Löschen gescheitert ist (#585), und lädt den Speicher neu: die Datenbank ist dann
   *  der Stand, und ein `load()` im eingefrorenen Zustand kann den Speicher geleert haben. Was eingefroren geschrieben
   *  werden sollte, bleibt verworfen, auch wenn es noch unterwegs ist. Wirft `load()`, schreibt der Store trotzdem
   *  wieder in die Datenbank und der Speicher bleibt bis zum nächsten Laden alt. Ohne `freeze()` tut es nichts, nach
   *  einem Löschen ebenso (`_markWiped`). */
  async thaw() {
    if (!this._frozen) return;
    // Erst die eingefroren begonnenen Schreibvorgänge ausklingen lassen: als offen behielte `load()` sie im Speicher.
    await this._settle();
    if (!this._frozen || this._wiped) return;                        // ein zweites `thaw()` war schneller
    this._adapter = this._liveAdapter;
    this._liveAdapter = null;
    this._frozen = false;
    await this.load();
  }

  /** Liest alles aus dem Adapter. Unbrauchbare Datensätze werden übersprungen, nie geworfen:
   *  eine kaputte Zeile darf die App nicht am Start hindern. Wirft `WipedError`, wenn ein anderer Tab seit dem
   *  ersten Laden alles gelöscht hat, auch wenn inzwischen neu gekoppelt ist (#590). */
  async load() {
    // Erst in lokale Maps lesen, dann tauschen: `load()` läuft auch mitten im Betrieb (Abgleich unter
    // dem Tab-Lock, s. `SyncClient.sync`), eine Ansicht dazwischen darf keinen leeren Stand sehen.
    // Was dieser Tab währenddessen schreibt oder vorher schrieb, ohne dass es angekommen ist, fehlt im Gelesenen: es
    // bleibt aus dem Speicher (#564), sonst überschriebe die Antwort des Abgleichs es danach auch in der Datenbank.
    // Alles andere kommt frisch aus der Datenbank, auch was ein anderer Tab geschrieben hat (#277).
    const kept = new Set(this._unsettled.keys());
    this._loadWatchers.add(kept);
    let read;
    try {
      read = await this._readCurrent();
    } finally {
      // Abmelden in derselben Fortsetzung wie der Tausch. Nicht `.finally()` am Versprechen: das meldet einige
      // Mikrotasks vor dem Tausch ab, ein Schreiben dazwischen ginge verloren.
      this._loadWatchers.delete(kept);
    }
    const { days, reservations, stored } = read;
    keepWritten(kept, 'entries', days, this._days);
    keepWritten(kept, 'reservations', reservations, this._reservations);
    this._days = days;
    this._reservations = reservations;
    if (kept.has(writeMark('meta', 'meta'))) {
      // Die eigene Meta bleibt. Hat ein anderer Tab inzwischen abgeglichen (dieselbe Kopplung, höherer Zähler), gelten
      // dessen Zähler und Token: mit den eigenen lehnte der Desktop die Anfrage als `409 replay` ab.
      const other = stored && isObject(stored.value) ? stored.value : null;
      if (other && other.key === this._meta.key && Number.isInteger(other.seq) && other.seq > this._meta.seq) {
        this._meta = { ...this._meta, seq: other.seq, token: other.token, token_expires_at: other.token_expires_at };
      }
      return;
    }
    // Ein `setMeta`, dessen Schreiben noch nicht begonnen hat, zählt hier nicht als offen; sein Wert bleibt trotzdem.
    // Die Zähler-Regel gilt auch hier: hat ein Tab mit älterer PWA die ganze Meta zurückgeschrieben, sinkt `seq` nicht.
    this._meta = this._keepCounter(this._withPendingMeta(normalizeMeta(stored?.value)));
  }

  /** `_read()`, geprüft gegen die Löschkennung. Das erste Laden merkt sie sich: gelesen vor und nach den Datensätzen,
   *  damit ein Löschen dazwischen keinen alten Stand unter der neuen Kennung hinterlässt. Danach genügt die eine
   *  Lesung zuletzt, denn ein Löschen vorher zeigt sich in ihr. */
  async _readCurrent() {
    while (!this._loaded) {
      const { value: before } = await this._adapter.read('meta', WIPE_KEY);
      const read = await this._read();
      if (!sameRaw(read.epoch, before)) continue;
      this._epoch = read.epoch;
      this._loaded = true;
      return read;
    }
    const read = await this._read();
    if (!sameRaw(read.epoch, this._epoch)) {
      this._markWiped();
      throw new WipedError();
    }
    return read;
  }

  /** Liest Tage, Reservierungen, den Meta-Datensatz und die Löschkennung aus dem Adapter, ohne den Cache anzufassen. */
  async _read() {
    const days = new Map();
    for (const { key, value } of await this._adapter.getAll('entries')) {
      const record = storedDay(key, value);
      if (record) days.set(key, record);
    }
    const reservations = new Map();
    for (const { key, value } of await this._adapter.getAll('reservations')) {
      const record = isObject(value) ? {
        entry: value.entry,
        dirty_version: value.dirty_version,
        synced_version: Number.isInteger(value.synced_version) ? value.synced_version : 0,
        error: typeof value.error === 'string' ? value.error : null,
      } : null;
      if (record && validRecord(key, record)) reservations.set(key, record);
    }
    const metaRows = await this._adapter.getAll('meta');               // zuletzt, s. `_readCurrent`
    const stored = metaRows.find((row) => row.key === 'meta');
    const epoch = metaRows.find((row) => row.key === WIPE_KEY)?.value;
    return { days, reservations, stored, epoch };
  }

  // --- Lesen -----------------------------------------------------------------------------------

  getMeta() {
    return structuredClone(this._meta);
  }

  days() {
    return [...this._days.keys()].sort();
  }

  getDay(date) {
    const record = this._days.get(date);
    if (!record) return null;
    return {
      slots: structuredClone(record.entry.slots),
      modified_at: record.entry.modified_at,
      deleted: record.entry.deleted,
      dirty: isDirty(record),
      error: record.error,
      notes_known: record.notes_known === true,
    };
  }

  dirtyDates() {
    return this.days().filter((date) => isDirty(this._days.get(date)));
  }

  /** Was der nächste Abgleich schickt: nur Tage ohne Fehler. `versions` und `contents` merken sich, mit
   *  welchem Stand gesendet wurde (`applyResponse` vergleicht danach). Mit `limit` nur die
   *  neuesten `limit` Tage (der Desktop nimmt höchstens 400 je Anfrage), ohne die Tage in `skip`; der Rest bleibt
   *  „nicht übertragen“ und geht im nächsten Durchgang hinaus. */
  snapshotDirty(limit = Infinity, skip = new Set()) {
    const entries = {};
    const versions = {};
    const contents = {};
    const dates = limit === Infinity ? this.dirtyDates() : [...this.dirtyDates()].sort().reverse();
    for (const date of dates) {
      const record = this._days.get(date);
      if (record.error || skip.has(date)) continue;
      if (Object.keys(entries).length >= limit) break;
      entries[date] = {
        slots: this._wireSlots(record),
        modified_at: record.entry.modified_at,
        device_id: this._meta.device_id,
        deleted: record.entry.deleted,
      };
      versions[date] = record.dirty_version;
      contents[date] = contentOf(record.entry);
    }
    return { entries, versions, contents };
  }

  /** Die Slots eines Tages für die Anfrage: `notiz` an jedem Slot (`""` = keine), wenn der Desktop
   *  Notizen versteht und die PWA die Notizen dieses Tages kennt; sonst an keinem. `""` heißt am
   *  Desktop „entfernt“: ein Tag mit unbekannten Notizen ginge so mit leeren hinaus und löschte sie,
   *  ohne `notiz` erbt er sie dort. Gemischt lehnt der Desktop ab. */
  _wireSlots(record) {
    const withNotes = this._meta.slot_notes && record.notes_known === true;
    return record.entry.slots.map((slot) => {
      const { notiz, ...bare } = slot;
      return withNotes ? { ...bare, notiz: typeof notiz === 'string' ? notiz : '' } : bare;
    });
  }

  // --- Schreiben -------------------------------------------------------------------------------

  /** Ändert die Meta feldweise auf dem Stand der Datenbank: liest sie frisch, rechnet mit `fn` die Änderung darauf
   *  und schreibt nur, wenn niemand sie seit dem Lesen geändert hat; sonst von vorn, höchstens `MAX_WRITE_ATTEMPTS`
   *  Mal, dann wirft es den letzten `StaleWriteError`. Die Aufrufe eines Stores laufen nacheinander (`_queueMeta`).
   *  `fn` bekommt eine Kopie, kann mehrmals laufen und hat keine Seiteneffekte; wirft es, wird nichts geschrieben,
   *  liefert es `null` oder `undefined`, gibt es nichts zu schreiben. Zähler-Regel: trägt die Datenbank dieselbe
   *  Kopplung (`key`) mit kleinerem `seq` als der Speicher, gelten `seq`, `token` und `token_expires_at` des
   *  Speichers, schon für `fn` — der Zähler sinkt innerhalb einer Kopplung nie. Liefert den geschriebenen Stand
   *  (Kopie), sonst den Speicher; eingefroren liest und schreibt es nichts.
   *  @param {(fresh: Meta) => Partial<Meta> | null | undefined} fn
   *  @returns {Promise<Meta>} */
  async updateMeta(fn) {
    return this._queueMeta(() => this._writeMeta(fn, null));
  }

  /** Hängt eine Aufgabe an die Warteschlange der Meta (eine Änderung, ein Check-out): sie beginnt erst, wenn die
   *  vorige fertig ist, gleich ob gelungen oder gescheitert. So schreibt ein Tab seine Änderungen in Aufrufreihenfolge
   *  (die spätere gewinnt), und ein Neuversuch entsteht nur durch ein Schreiben von außerhalb der Warteschlange.
   *  @template T
   *  @param {() => Promise<T>} task
   *  @returns {Promise<T>} */
  _queueMeta(task) {
    const run = this._metaQueue.then(task);
    this._metaQueue = run.then(() => {}, () => {});
    return run;
  }

  /** Der Körper von `updateMeta`. Gibt es nach `MAX_WRITE_ATTEMPTS` auf, gilt im Speicher der zuletzt gelesene Stand
   *  mit den Patches der übrigen laufenden `setMeta`-Aufrufe: nichts halb angewandt, der eigene Patch entfällt.
   *  @param {(fresh: Meta) => Partial<Meta> | null | undefined} fn
   *  @param {{ patch: Partial<Meta> } | null} own  Eintrag des `setMeta`-Aufrufs in `_pendingMeta`
   *  @returns {Promise<Meta>} */
  async _writeMeta(fn, own) {
    const settle = () => {
      const index = own ? this._pendingMeta.indexOf(own) : -1;
      if (index >= 0) this._pendingMeta.splice(index, 1);
    };
    try {
      /** @type {unknown} */
      let failure;
      /** @type {Meta | null} */
      let fresh = null;
      for (let attempt = 0; attempt < MAX_WRITE_ATTEMPTS; attempt += 1) {
        if (attempt > 0) await retryPause(attempt);
        if (this._frozen) return this.getMeta();
        const { value, baseline } = await this._adapter.read('meta', 'meta');
        if (this._frozen) return this.getMeta();
        fresh = this._keepCounter(normalizeMeta(value));
        const patch = fn(structuredClone(fresh));
        if (patch === null || patch === undefined) return this.getMeta();
        /** @type {Meta} */
        const next = { ...fresh, ...structuredClone(patch) };
        try {
          await this._commit([{ store: 'meta', op: 'put', key: 'meta', value: next }],
            { expect: [{ store: 'meta', key: 'meta', baseline }] });
        } catch (error) {
          if (!(error instanceof StaleWriteError)) throw error;
          failure = error;
          continue;
        }
        settle();
        if (!this._frozen) this._meta = this._withPendingMeta(next);
        return structuredClone(next);
      }
      settle();
      if (fresh && !this._frozen) this._meta = this._withPendingMeta(fresh);
      throw failure;
    } finally {
      settle();
    }
  }

  /** Wartet, bis keine Änderung der Meta mehr läuft oder wartet, auch keine, die währenddessen dazukommt: wer danach
   *  rechnet, rechnet nicht mit einem Speicher, dem ein eigenes Schreiben der Meta noch bevorsteht. */
  async _metaIdle() {
    let tail;
    do {
      tail = this._metaQueue;
      await tail;
    } while (tail !== this._metaQueue);
  }

  /** Die Zähler-Regel von `updateMeta` auf einen frisch gelesenen Stand.
   *  @param {Meta} fresh
   *  @returns {Meta} */
  _keepCounter(fresh) {
    const own = this._meta;
    if (fresh.key !== own.key || !(own.seq > fresh.seq)) return fresh;
    return { ...fresh, seq: own.seq, token: own.token, token_expires_at: own.token_expires_at };
  }

  /** `meta` mit den Patches der noch laufenden `setMeta`-Aufrufe darüber, in Aufrufreihenfolge: ein Stand aus der
   *  Datenbank darf einen Wert, den dieser Tab schon zeigt, nicht wieder verschwinden lassen.
   *  @param {Meta} meta
   *  @returns {Meta} */
  _withPendingMeta(meta) {
    const merged = structuredClone(meta);
    for (const { patch } of this._pendingMeta) Object.assign(merged, structuredClone(patch));
    return merged;
  }

  /** Mischt `patch` sofort in den Speicher (synchrone Leser wie `box_have` sehen ihn gleich) und schreibt ihn
   *  über `updateMeta` auf den Stand der Datenbank. Bis dahin bleibt er im Speicher, auch wenn `load()` oder ein
   *  anderes Schreiben der Meta den Speicher dazwischen ersetzt. Gibt `updateMeta` auf, verschwindet er wieder
   *  (Speicher wie Datenbank); scheitert das Schreiben anders, bleibt er nur bis zum nächsten gelungenen Schreiben der
   *  Meta im Speicher, dann gilt wieder der Stand der Datenbank (`_withPendingMeta`).
   *  @param {Partial<Meta>} patch */
  async setMeta(patch) {
    if (this._frozen) return;
    const own = { patch: structuredClone(patch) };
    this._meta = { ...this._meta, ...structuredClone(own.patch) };
    this._pendingMeta.push(own);
    await this._queueMeta(() => this._writeMeta(() => own.patch, own));
  }

  _stampAfter(previous, limited = false) {
    const now = this._now();
    let stamp = utcStamp(now);
    const before = Date.parse(previous);
    if (!Number.isNaN(before) && stamp <= previous) {
      // Mindestens eine Sekunde nach dem bisherigen Stempel, sonst verlöre die Änderung in LWW gegen ihn.
      // Mit `limited` gilt stattdessen die Uhr, sobald das mehr als FUTURE_LIMIT_MS vor ihr läge: der Server
      // lehnt Stempel mehr als 15 Minuten in der Zukunft ab, und ein vorauslaufender Stempel (Gerät mit
      // falscher Uhr) machte sonst jede Änderung daran zu einem dauerhaften 422. Gegen einen so fernen Stempel
      // gewänne auch ein Wert an der Grenze nicht, er würde nur abgelehnt, sobald diese Uhr etwas vorgeht.
      // Verliert die Änderung an einem Ist-Tag dann gegen den Desktop, meldet der Abgleich einen Konflikt.
      const wanted = before + 1000;
      stamp = limited && wanted > now.getTime() + FUTURE_LIMIT_MS ? stamp : utcStamp(new Date(wanted));
    }
    return stamp;
  }

  _isForeign(record) {
    return Boolean(record) && record.entry.device_id !== this._meta.device_id;
  }

  _putIn(map, storeName, date, entry, ops, extra = {}) {
    const old = map.get(date);
    const record = {
      entry,
      dirty_version: (old ? old.dirty_version : 0) + 1,
      synced_version: old ? old.synced_version : 0,
      error: null,
      ...extra,
    };
    map.set(date, record);
    ops.push({ store: storeName, op: 'put', key: date, value: record });
  }

  /** `notesKnown`: kennt die PWA die Notizen des Tages (s. `_wireSlots`)? `notes_base` (Stempel des zuletzt
   *  übernommenen Desktop-Stands, auf dem dieses Wissen beruht) bleibt beim Bearbeiten stehen. */
  _put(date, entry, ops, notesKnown) {
    const notesBase = this._days.get(date)?.notes_base ?? null;
    this._putIn(this._days, 'entries', date, entry, ops, { notes_known: notesKnown, notes_base: notesBase });
  }

  /** Speichert einen Tag (geprüfte Slots). Wirft bei ungültigen Slots oder Datum. `notesKnown`
   *  sagt, dass die Slots die Notizen des Tages tragen (Editor mit Notizfeld). Ein bisheriges Wissen
   *  bleibt nur, wenn die Slots `notiz` tragen: ohne (Desktop ohne `slot_notes`) ist es verloren,
   *  der Tag geht dann ohne `notiz` hinaus und der Desktop behält seine Notizen. Gespeichert wird `notiz` nur an
   *  einem Tag mit Notizwissen (getrimmt): ein noch offener Tab vor den Notizen sendet gespeicherte Slots
   *  unverändert, ein `notiz: ""` von dort löschte am Desktop. */
  async saveDay(date, slots, { notesKnown = false } = {}) {
    if (!isIsoDate(date)) throw new Error(`Ungültiges Datum: ${date}`);
    const old = this._days.get(date);
    const carries = Array.isArray(slots) && slots.some((slot) => typeof slot?.notiz === 'string');
    const known = notesKnown || (carries && old?.notes_known === true);
    const result = this._dayRecord(old, slots, { known, slotOrder: this._meta.slot_order });
    if (result.unchanged) {
      // Unverändert: nicht dirty machen, aber erneut versuchen (Fehler weg) und das Wissen ablegen.
      const stale = !known && old.entry.slots.some((slot) => 'notiz' in slot);
      if (old.error || old.notes_known !== known || stale) {
        old.error = null;
        old.notes_known = known;
        if (stale) old.entry.slots = result.slots;
        await this._commit([{ store: 'entries', op: 'put', key: date, value: old }]);
      }
      return;
    }
    this._days.set(date, result.record);
    await this._commit([{ store: 'entries', op: 'put', key: date, value: result.record }]);
  }

  /** Die Regel, nach der ein Tag gespeichert wird (`saveDay`, `checkout`): Slots in der Reihenfolge von `slotOrder`,
   *  geprüft wie im Tages-Editor, `notiz` (getrimmt) nur mit `known`. Version, `notes_base` und der Stempel (danach)
   *  kommen aus dem bisherigen Datensatz `old`. Dieselben Slots wie an einem lebenden `old` ergeben `unchanged` mit
   *  den bereinigten Slots. Wirft bei ungültigen Slots oder Notizen; fasst weder `_days` noch den Adapter an.
   *  @param {DayRecord | null | undefined} old
   *  @param {any} slots
   *  @param {{ known: boolean, slotOrder: string }} options
   *  @returns {{ record?: DayRecord, unchanged?: true, slots?: any[] }} */
  _dayRecord(old, slots, { known, slotOrder }) {
    // In der Reihenfolge des Desktop-Modus gespeichert (#520; „custom“ = wie eingegeben); Reservierungen (`saveReservation`) bleiben in Zeilenreihenfolge.
    const sorted = sortedSlots(normalizeSlots(slots), slotOrder);
    const check = validateSlots(sorted);
    if (!check.ok) throw new Error(check.message);
    for (const slot of sorted) {
      if (slot.notiz === undefined) continue;
      const note = checkNote(slot.notiz);
      if (!note.ok) throw new Error(`Notiz: ${note.message}`);
    }
    const normalized = sorted.map((slot) => {
      const { notiz, ...bare } = slot;
      if (!known || notiz === undefined) return bare;
      const note = checkNote(notiz);
      return { ...bare, notiz: note.ok ? note.note : '' };
    });
    if (old && !old.entry.deleted && signature(old.entry.slots) === signature(normalized)) {
      return { unchanged: true, slots: normalized };
    }
    return {
      record: {
        entry: {
          slots: normalized,
          modified_at: this._stampAfter(old?.entry.modified_at, this._isForeign(old)),
          device_id: this._meta.device_id,
          deleted: false,
        },
        dirty_version: (old ? old.dirty_version : 0) + 1,
        synced_version: old ? old.synced_version : 0,
        error: null,
        notes_known: known,
        notes_base: old?.notes_base ?? null,
      },
    };
  }

  /** „Tag leeren“: ein Tombstone, den der nächste Abgleich überträgt. */
  async clearDay(date) {
    const old = this._days.get(date);
    if (!old || old.entry.deleted) return;
    const ops = [];
    this._put(date, {
      slots: [],
      modified_at: this._stampAfter(old.entry.modified_at, this._isForeign(old)),
      device_id: this._meta.device_id,
      deleted: true,
    }, ops, old.notes_known === true);
    await this._commit(ops);
  }

  /** Markiert einen Tag als vom Server abgelehnt — aber nur, wenn er noch die Version hat, die
   *  gesendet wurde (`version`): wurde er seither geändert, gilt die Ablehnung der älteren
   *  Fassung nicht für die neue. Solange ein Check-out für den Tag läuft (vom ersten Lesen bis zum letzten Versuch),
   *  tut es nichts: die Ablehnung gilt der Fassung davor, und dieser unbedingte Schreibvorgang überschriebe den
   *  ausgecheckten Slot. */
  async markDayError(date, message, version) {
    if (date === this._checkoutDay) return;
    const record = this._days.get(date);
    if (!record) return;
    if (version !== undefined && record.dirty_version !== version) return;
    record.error = String(message);
    await this._commit([{ store: 'entries', op: 'put', key: date, value: record }]);
  }

  /** Stempelt nicht übertragene Tage neu, deren Stempel zu weit in der Zukunft liegt (die Uhr dieses Handys ging beim
   *  Speichern vor), dazu den gerade deswegen abgelehnten Tag `rejected`. Liefert die Tage. Nur rufen, wenn der Desktop
   *  die Uhr gerade bestätigt hat: bei nachgehender Uhr gälten sonst richtige Stempel als zu weit voraus.
   *  Ein schon früher als abgelehnt markierter Tag bleibt liegen: seither können Abgleiche `last_pull_at` über eine
   *  Änderung am Desktop gerückt haben, und die alte Fassung überschriebe sie ohne Konflikt. Erst erneutes Speichern
   *  gibt ihn frei. Tage in `skip` und ein Tag, der gerade ausgecheckt wird (s. `markDayError`), bleiben ebenso. Hat ein
   *  anderer Tab einen der Tage geändert, schreibt es nichts, lädt neu und liefert keinen.
   *  @param {string} rejected
   *  @param {Set<string>} [skip]
   *  @returns {Promise<string[]>} */
  async restampFutureDays(rejected, skip = new Set()) {
    const now = this._now();
    const ops = [];
    for (const [date, record] of this._days) {
      if (!isDirty(record) || record.error || skip.has(date) || date === this._checkoutDay) continue;
      // Den abgelehnten Tag immer: geht die Handy-Uhr etwas vor, liegt er hier noch unter der Grenze.
      const ahead = Date.parse(record.entry.modified_at) > now.getTime() + FUTURE_LIMIT_MS;
      if (!ahead && date !== rejected) continue;
      record.entry.modified_at = utcStamp(now);
      ops.push({ store: 'entries', op: 'put', key: date, value: record });
    }
    if (ops.length === 0) return [];
    try {
      await this._commit(ops, { expect: this._baselines(ops) });
    } catch (error) {
      if (!(error instanceof StaleWriteError)) throw error;
      await this._settle();
      await this.load();
      return [];
    }
    return ops.map(({ key }) => key);
  }

  // --- Check-in & Check-out (#582) -------------------------------------------------------------

  /** Legt die laufende Schicht an (`updateMeta`) und liefert die geschriebene Meta. Wirft `CheckinError`: `running`,
   *  wenn in der Datenbank schon eine läuft (der Speicher ist danach neu geladen und zeigt sie), `invalid` für eine
   *  Schicht, die `cleanShift` verwirft.
   *  @param {Shift} shift
   *  @returns {Promise<Meta>} */
  async checkin(shift) {
    try {
      return await this.updateMeta((fresh) => {
        if (fresh.checkin_shift) throw new CheckinError('running', undefined, fresh.checkin_shift);
        const clean = cleanShift(shift);
        if (!clean) throw new CheckinError('invalid');
        return { checkin_shift: clean };
      });
    } catch (error) {
      // Eingecheckt hat ein anderer Tab: erst neu laden, damit die Oberfläche dessen Schicht zeigt.
      if (error instanceof CheckinError && error.kind === 'running') await this.load();
      throw error;
    }
  }

  /** Verwirft die Schicht `shift` (die des Dialogs), ohne einen Slot anzulegen (`updateMeta`). Läuft sie nicht mehr
   *  (`sameShift`), wirft es `CheckinError` `none`, schreibt nichts und lädt den Speicher neu.
   *  @param {Shift} shift
   *  @returns {Promise<Meta>} */
  async discardShift(shift) {
    try {
      return await this.updateMeta((fresh) => {
        if (!sameShift(fresh.checkin_shift, shift)) throw new CheckinError('none');
        return { checkin_shift: null };
      });
    } catch (error) {
      // Ausgecheckt, verworfen oder neu eingecheckt hat ein anderer Tab: die Oberfläche soll dessen Stand zeigen.
      if (error instanceof CheckinError) await this.load();
      throw error;
    }
  }

  /** Beendet die Schicht `shift` (die des Dialogs): ihr Tag bekommt den Slot `start`–`end` mit `pause` und ihrer
   *  Kategorie, die Schicht wird leer, beides in einem Schreibvorgang, bedingt auf Tag und Meta, in der Warteschlange
   *  der Meta. Wie `updateMeta` gerechnet auf dem frischen Stand, mit Neuversuchen; gibt es auf, gilt der Stand der
   *  Datenbank. Der Speicher folgt erst nach Erfolg. `notiz` trägt der Slot nur, wenn das Handy die Notizen des Tages
   *  kennt (`checkoutNotes`, frischer Stand). Wirft `CheckinError` `none` (die Schicht läuft nicht mehr, `sameShift`;
   *  Speicher dann neu geladen), `sick` oder `invalid` (Prüfung des Tages-Editors). Solange ein Check-out schreibt,
   *  lässt die Oberfläche kein `saveDay`/`clearDay` desselben Tages zu, weil der Dialog modal ist.
   *  @param {{ start: string, end: string, pause: number, notiz?: string, shift: Shift }} input
   *  @returns {Promise<void>} */
  async checkout({ start, end, pause, notiz = '', shift }) {
    return this._queueMeta(async () => {
      // Vom ersten Lesen bis zum letzten Versuch tut `markDayError` für diesen Tag nichts: sein unbedingtes Schreiben
      // überschriebe den ausgecheckten Slot, auch wenn es vor dem Schreiben des Check-outs beginnt und danach ankommt.
      this._checkoutDay = shift?.date ?? null;             // ohne Schicht wirft `_writeCheckout` `none`
      try {
        await this._writeCheckout({ start, end, pause, notiz, expected: shift });
      } finally {
        this._checkoutDay = null;
      }
    });
  }

  /** Der Körper von `checkout`.
   *  @param {{ start: string, end: string, pause: number, notiz: string, expected: Shift }} input
   *  @returns {Promise<void>} */
  async _writeCheckout({ start, end, pause, notiz, expected }) {
    /** @type {unknown} */
    let failure;
    for (let attempt = 0; attempt < MAX_WRITE_ATTEMPTS; attempt += 1) {
      if (attempt > 0) await retryPause(attempt);
      if (this._frozen) return;
      await this._settle();                       // ein eigenes, noch offenes `saveDay` ist dann angekommen
      if (this._frozen) return;
      const meta = await this._adapter.read('meta', 'meta');
      if (this._frozen) return;
      const fresh = this._keepCounter(normalizeMeta(meta.value));
      const shift = fresh.checkin_shift;
      if (!shift || !sameShift(shift, expected)) {
        await this.load();                        // ausgecheckt, verworfen oder neu eingecheckt hat ein anderer Tab
        throw new CheckinError('none');
      }
      const sick = Object.hasOwn(fresh.sick, shift.date) ? fresh.sick[shift.date] : null;
      if (fresh.sick_capable && sick && !sick.deleted) throw new CheckinError('sick');
      const day = await this._adapter.read('entries', shift.date);
      if (this._frozen) return;
      const old = storedDay(shift.date, day.value);
      const known = checkoutNotes(fresh,
        old && { slots: old.entry.slots, deleted: old.entry.deleted, notes_known: old.notes_known });
      const slot = { start, end, pause, kategorie: shift.slot.kategorie, ...(known ? { notiz } : {}) };
      const slots = old && !old.entry.deleted ? [...old.entry.slots, slot] : [slot];
      let record;
      try {
        ({ record } = this._dayRecord(old, slots, { known, slotOrder: fresh.slot_order }));
      } catch (error) {
        throw new CheckinError('invalid', error instanceof Error ? error.message : String(error));
      }
      // Ein angehängter Slot ändert den Tag immer; ohne Datensatz gäbe es nichts zu schreiben.
      if (!record) throw new CheckinError('invalid');
      // Über der Version im Speicher: ist ein `saveDay` an der Datenbank gescheitert, trägt der Speicher schon die
      // nächste Nummer, ein Abgleich kann sie gesendet haben, und seine Antwort hielte den Tag sonst für bestätigt.
      record.dirty_version = Math.max(record.dirty_version, (this._days.get(shift.date)?.dirty_version ?? 0) + 1);
      /** @type {Meta} */
      const next = { ...fresh, checkin_shift: null };
      try {
        await this._commit([
          { store: 'entries', op: 'put', key: shift.date, value: record },
          { store: 'meta', op: 'put', key: 'meta', value: next },
        ], { expect: [
          { store: 'entries', key: shift.date, baseline: day.baseline },
          { store: 'meta', key: 'meta', baseline: meta.baseline },
        ] });
      } catch (error) {
        if (!(error instanceof StaleWriteError)) throw error;
        failure = error;
        continue;
      }
      if (this._frozen) return;
      this._days.set(shift.date, record);
      this._meta = this._withPendingMeta(next);
      return;
    }
    // Der Speicher kennt dann nicht, was dazwischen geschrieben wurde: erst alles Eigene ankommen lassen, dann laden.
    if (this._frozen) return;
    await this._settle();
    if (this._frozen) return;
    await this.load();
    throw failure;
  }

  // --- Reservierungen --------------------------------------------------------------------------

  reservationDates() {
    return [...this._reservations.keys()].sort();
  }

  getReservation(date) {
    const record = this._reservations.get(date);
    if (!record) return null;
    return {
      slots: structuredClone(record.entry.slots),
      modified_at: record.entry.modified_at,
      deleted: record.entry.deleted,
      dirty: isDirty(record),
      error: record.error,
    };
  }

  /** Nicht übertragene Änderungen: Ist-Zeiten, Reservierungen und Krankheitstage zusammen (Statuszeile). */
  pendingCount() {
    const block = this._meta.settings_writable && editDirty(this._meta.categories_edit) ? 1 : 0;
    const sick = this._visibleSick().filter((record) => isDirty(record)).length;
    if (!this._meta.reservations_enabled) return this.dirtyDates().length + block + sick;
    return this.dirtyDates().length + block + sick
      + [...this._reservations.values()].filter((record) => isDirty(record)).length;
  }

  /** Tage mit abgelehntem Stand, Ist-Zeiten, Reservierungen und Krankheitstage zusammen. Ist eine Funktion
   *  verborgen (der Desktop bietet sie nicht an), zählt sie nicht: man könnte sie nicht ansehen. */
  errorCount() {
    const reservations = this._meta.reservations_enabled ? [...this._reservations.values()] : [];
    const block = this._meta.settings_writable && this._meta.categories_edit?.error ? 1 : 0;
    return [...this._days.values(), ...reservations, ...this._visibleSick()].filter((record) => record.error).length + block;
  }

  /** Die Krankheitstage, die die Oberfläche zeigt: ohne Fähigkeit des Desktops keine. */
  _visibleSick() {
    return this._meta.sick_capable ? Object.values(this._meta.sick) : [];
  }

  // --- Kategorien (Einstellungen) --------------------------------------------------------------

  categoriesDirty() {
    return editDirty(this._meta.categories_edit);
  }

  /** Speichert den Kategorien-Block (Namen und Standardzeiten zusammen) auf dem gespeicherten Block. Die lokale
   *  Ansicht (`categories`, `defaults.category_times`) ändert sich mit dem Schreiben; der Abgleich schickt den Block. */
  async saveCategories({ categories, category_times: categoryTimes }) {
    await this.updateMeta((fresh) => {
      if (!fresh.settings_writable || !fresh.defaults) {
        throw new Error('Der Desktop unterstützt das Bearbeiten der Kategorien nicht. Bitte die Desktop-App aktualisieren.');
      }
      const check = validateCategoryRows(categoryRows(categories, categoryTimes));
      if (!check.ok) throw new Error(check.message);
      if (blockSignature(categories, categoryTimes)
        === blockSignature(fresh.categories, fresh.defaults.category_times)) return null;
      const old = fresh.categories_edit;
      return {
        categories: structuredClone(categories),
        defaults: { ...fresh.defaults, category_times: structuredClone(categoryTimes) },
        categories_edit: {
          modified_at: this._stampAfter(old?.modified_at),
          dirty_version: (old ? old.dirty_version : 0) + 1,
          synced_version: old ? old.synced_version : 0,
          error: null,
        },
      };
    });
  }

  /** Der Block für den nächsten Abgleich (`null`: nichts zu senden, abgelehnt oder Desktop versteht es nicht). */
  snapshotSettings() {
    const edit = this._meta.categories_edit;
    if (!this._meta.settings_writable || !editDirty(edit) || edit.error || !this._meta.defaults) return null;
    return {
      settings: {
        categories: { value: structuredClone(this._meta.categories), modified_at: edit.modified_at },
        category_times: { value: structuredClone(this._meta.defaults.category_times), modified_at: edit.modified_at },
      },
      settingsVersion: edit.dirty_version,
    };
  }

  async markSettingsError(message, version) {
    await this.updateMeta((fresh) => {
      const edit = fresh.categories_edit;
      if (!edit || (version !== undefined && edit.dirty_version !== version)) return null;
      return { categories_edit: { ...edit, error: String(message) } };
    });
  }

  /** Stempel einer geänderten Reservierung. Einen Stand, den der Desktop bestätigt hat, überbietet sie immer, auch
   *  einen mit Stempel in der Zukunft: er nimmt sie an oder lehnt sie sichtbar ab, begrenzt verlöre sie still (#565).
   *  Nie bestätigt (`synced_version` 0) stammt der Stempel von diesem Handy, dessen Uhr seither gestellt sein kann. */
  _reservationStamp(old) {
    return this._stampAfter(old?.entry.modified_at, old?.synced_version === 0);
  }

  /** Speichert die Reservierung eines Tages. Wirft bei ungültigen Slots oder Datum. */
  async saveReservation(date, slots) {
    if (!isIsoDate(date)) throw new Error(`Ungültiges Datum: ${date}`);
    // Der Desktop lehnt Tage hinter heute + 365 mit der ganzen Anfrage ab: gar nicht erst annehmen.
    if (!reservationEditable(date, localIsoDate(this._now()))) {
      throw new Error(`Reservierungen sind nur für heute und höchstens ${RESERVATION_HORIZON_DAYS - 1} Tage im Voraus möglich (365 Tage).`);
    }
    const normalized = normalizeReservationSlots(slots);
    const check = validateReservationSlots(normalized);
    if (!check.ok) throw new Error(check.message);
    const old = this._reservations.get(date);
    if (old && !old.entry.deleted && reservationSignature(old.entry.slots) === reservationSignature(normalized)) {
      if (old.error) {                                             // erneut speichern = erneut versuchen
        old.error = null;
        // Nie bestätigt: abgelehnt wurde vielleicht der Stempel dieses Handys, dessen Uhr seither gestellt sein kann.
        if (old.synced_version === 0) old.entry.modified_at = this._reservationStamp(old);
        await this._commit([{ store: 'reservations', op: 'put', key: date, value: old }]);
      }
      return;
    }
    const ops = [];
    this._putIn(this._reservations, 'reservations', date, {
      slots: normalized, modified_at: this._reservationStamp(old), deleted: false,
    }, ops);
    await this._commit(ops);
  }

  /** „Tag leeren“ für die Reservierung: ein Tombstone, den der nächste Abgleich überträgt, auch wenn der Desktop
   *  den Tag nie bestätigt hat. Er kann ihn trotzdem kennen (die Anfrage ist unterwegs, oder eine frühere Fassung
   *  wurde angenommen), und nur so verschwindet ein Datensatz nie, während eine Anfrage ihn trägt (#551). Einen
   *  Tombstone für einen unbekannten Tag verwirft der Desktop. */
  async clearReservation(date) {
    const old = this._reservations.get(date);
    if (!old || old.entry.deleted) return;
    const ops = [];
    this._putIn(this._reservations, 'reservations', date, {
      slots: [], modified_at: this._reservationStamp(old), deleted: true,
    }, ops);
    await this._commit(ops);
  }

  /** Markiert eine Reservierung als abgelehnt, nur in der gesendeten Version (wie `markDayError`). Eine abgelehnte
   *  Löschung gilt dagegen als erledigt: die Oberfläche zeigt gelöschte Tage nicht, sie hinge unsichtbar fest. Der
   *  nächste Abgleich bringt den Stand des Desktops zurück, und man kann erneut löschen (#565). Kennt der Desktop den
   *  Tag, bleibt der Tombstone bis dahin liegen: eine inzwischen neu angelegte Reservierung braucht seinen Stempel,
   *  sonst verlöre sie still gegen den des Desktops. */
  async markReservationError(date, message, version) {
    const record = this._reservations.get(date);
    if (!record) return;
    if (version !== undefined && record.dirty_version !== version) return;
    if (record.entry.deleted && record.synced_version === 0) {
      this._reservations.delete(date);
      await this._commit([{ store: 'reservations', op: 'delete', key: date }]);
      return;
    }
    if (record.entry.deleted) record.synced_version = record.dirty_version;
    else record.error = String(message);
    await this._commit([{ store: 'reservations', op: 'put', key: date, value: record }]);
  }

  /** Was der nächste Abgleich an Reservierungen schickt: dirty Tage ohne Fehler, neueste zuerst,
   *  höchstens `limit` (der Desktop nimmt höchstens 400). Form der Anfrage: `{slots, modified_at,
   *  deleted}` — ohne `device_id`. `pause` steht an den Slots nur, wenn der Desktop sie versteht
   *  (`reservation_pause`); ein älterer nimmt sie an, verwirft sie aber still, und nach seinem Echo
   *  ersetzt der pausenlose Stand den Slot. Lokal bleibt sie bis dahin, nur der Draht lässt sie weg. */
  snapshotReservations(limit = MAX_RESERVATIONS_PER_REQUEST) {
    const reservations = {};
    const reservationVersions = {};
    const reservationContents = {};
    for (const date of this.reservationDates().reverse()) {
      const record = this._reservations.get(date);
      if (!isDirty(record) || record.error) continue;
      if (Object.keys(reservations).length >= limit) break;
      reservations[date] = {
        slots: record.entry.slots.map((slot) => {
          const { pause, ...bare } = slot;
          return this._meta.reservation_pause ? { ...bare, pause } : bare;
        }),
        modified_at: record.entry.modified_at,
        deleted: record.entry.deleted,
      };
      reservationVersions[date] = record.dirty_version;
      reservationContents[date] = contentOf(record.entry);
    }
    return { reservations, reservationVersions, reservationContents };
  }

  /** Wendet die `reservations` der Antwort an (`null`: der Desktop bietet sie nicht an — lokal bleibt
   *  alles stehen, nur die Funktion ist verborgen). Gleiche Regeln wie bei den Ist-Zeiten: ein
   *  gesendeter, unveränderter Tag wird vom Desktop-Stand ersetzt, ein inzwischen geänderter bleibt.
   *  Ein sauberer Tag, den die Antwort nicht kennt, ist am Desktop gelöscht oder vergangen — aber nur
   *  bis `heute + 365`; dahinter gehört er dem Desktop nicht. Ein gesendeter, unveränderter Tag, den
   *  die Antwort nicht kennt, ist erledigt (Tombstone eingelöst, oder vergangen und vom Desktop still
   *  verworfen). */
  _applyReservations(parsed, snapshot, today, ops) {
    // Ein abgelehnter Tag, der inzwischen vergangen ist, lässt sich nicht mehr bearbeiten und würde
    // nie wieder gesendet: aufräumen, sonst bliebe er als „abgelehnt“ und „nicht übertragen“ stehen.
    // Ebenso eine abgelehnte Löschung, die eine ältere PWA noch als solche gespeichert hat.
    for (const [date, record] of [...this._reservations]) {
      if (record.error && (date < today || record.entry.deleted)) {
        this._reservations.delete(date);
        ops.push({ store: 'reservations', op: 'delete', key: date });
      }
    }
    if (parsed.reservations === null || parsed.reservations === undefined) return;
    const remote = new Map(Object.entries(parsed.reservations));
    const horizon = addDays(today, RESERVATION_HORIZON_DAYS);
    const unchanged = (date, record) => sentUnchanged(record, snapshot.reservationVersions?.[date],
      snapshot.reservations?.[date], snapshot.reservationContents?.[date]);

    const sentStamp = (date) => snapshot.reservations?.[date]?.modified_at;
    for (const [date, entry] of remote) {
      if (!isIsoDate(date)) continue;
      const record = this._reservations.get(date);
      if (record && isDirty(record) && !unchanged(date, record)) {
        let changed = this._outbid(record, sentStamp(date), entry.modified_at);
        if (record.synced_version === 0) {
          // Der Desktop kennt den Tag (Regel darunter). Bliebe die Version 0, begrenzte `_reservationStamp` die
          // nächste Änderung auf die Uhr des Handys, und sie verlöre wieder gegen den eben überbotenen Stempel.
          record.synced_version = 1;
          record.dirty_version = Math.max(record.dirty_version, 2);
          changed = true;
        }
        if (changed) ops.push({ store: 'reservations', op: 'put', key: date, value: record });
        continue;
      }
      // Ein Tag vom Desktop ist ihm bekannt: Version ab 1, denn `synced_version` 0 heißt „nie bestätigt“. Einen
      // solchen Tag verwirft eine ältere PWA (offener Tab, Rollback von Pages) beim Löschen nur lokal, der nächste
      // Abgleich brächte ihn zurück; und `_reservationStamp` begrenzte seinen Stempel. Ein gespeicherter Desktop-Tag
      // mit Version 0 rückt hier ebenso auf 1.
      const version = Math.max(record ? record.dirty_version : 0, 1);
      const next = {
        entry: { slots: structuredClone(entry.slots), modified_at: entry.modified_at, deleted: false },
        dirty_version: version,
        synced_version: version,
        error: null,
      };
      this._reservations.set(date, next);
      ops.push({ store: 'reservations', op: 'put', key: date, value: next });
    }
    for (const [date, record] of [...this._reservations]) {
      if (remote.has(date)) continue;
      const dropSent = isDirty(record) && unchanged(date, record);
      const dropClean = !isDirty(record) && date <= horizon;
      if (dropSent || dropClean) {
        this._reservations.delete(date);
        ops.push({ store: 'reservations', op: 'delete', key: date });
      } else if (isDirty(record) && this._outbid(record, sentStamp(date), undefined)) {
        ops.push({ store: 'reservations', op: 'put', key: date, value: record });
      }
    }
  }

  /** Eine Reservierung, die nach dem Senden geändert wurde (hier oder in einem zweiten Tab), muss den Stand überbieten,
   *  den der Desktop jetzt hält: den in der Antwort genannten, sonst mindestens den gesendeten. Sie trägt danach dessen
   *  Stempel + 1 s, wie jede Änderung an einer bestätigten Reservierung (#565); bei gleichem Stempel entschiede am
   *  Desktop der Inhalt, und sie verlöre still (#642). Ein Stempel, der schon darüber liegt, bleibt; eine in dieser
   *  Anfrage nicht gesendete Reservierung auch (über ihren Stand hat der Desktop nichts gesagt). Ändert nur den
   *  Speicher; schreiben muss der Aufrufer.
   *  @param {{ entry: { modified_at: string } }} record
   *  @param {string | undefined} sent  Stempel der gesendeten Fassung, aus dem Schnappschuss
   *  @param {string | undefined} listed  Stempel des Tages in der Antwort
   *  @returns {boolean} ob der Stempel gehoben wurde */
  _outbid(record, sent, listed) {
    if (sent === undefined) return false;
    const stamps = [sent, listed].map((stamp) => Date.parse(stamp ?? '')).filter(Number.isFinite);
    if (stamps.length === 0) return false;
    const latest = Math.max(...stamps);
    if (Date.parse(record.entry.modified_at) > latest) return false;
    record.entry.modified_at = utcStamp(new Date(latest + 1000));
    return true;
  }

  // --- Krankheitstage --------------------------------------------------------------------------

  /** Alle Krankheitstage samt Tombstones (Kopie). Die Oberfläche zeigt sie nur mit `sick_capable`. */
  sickDays() {
    return structuredClone(this._meta.sick);
  }

  /** Stempel eines Krankheitstags: der bisherige kann vom Desktop stammen (die Antwort nennt kein Gerät), also nie
   *  mehr als `FUTURE_LIMIT_MS` vor der Uhr — einen Stempel weiter in der Zukunft lehnte der Desktop ab. */
  _sickStamp(previous) {
    return this._stampAfter(previous, true);
  }

  /** Meldet `from` bis `to` krank. Jeder Tag wird lebend und geht beim nächsten Abgleich hinaus, auch ein schon
   *  kranker: der Desktop rechnet die Minuten je lückenloser Folge über den ganzen gemeldeten Zeitraum und lässt
   *  einen unveränderten Tag stehen. Bekannte Minuten eines lebenden Tags bleiben bis zur Antwort (der Desktop
   *  behält sie), sonst `null`. Wirft ohne Fähigkeit des Desktops und bei ungültigem oder zu langem Zeitraum.
   *  Gerechnet wird auf den gespeicherten Krankheitstagen (`updateMeta`). */
  async markSick(from, to) {
    const dates = sickRange(from, to);
    await this.updateMeta((fresh) => {
      if (!fresh.sick_capable) {
        throw new Error('Der Desktop kennt keine Krankheitstage. Bitte die Desktop-App aktualisieren.');
      }
      if (dates.length === 0) throw new Error('Ungültiger Zeitraum.');
      if (dates.length > MAX_SICK_BLOCK_DAYS) {
        throw new Error(`Ein Krankheitszeitraum darf höchstens ${MAX_SICK_BLOCK_DAYS} Tage umfassen.`);
      }
      const sick = { ...fresh.sick };
      for (const date of dates) {
        const old = Object.hasOwn(sick, date) ? sick[date] : null;
        sick[date] = {
          minutes: old && !old.deleted ? old.minutes : null,
          modified_at: this._sickStamp(old?.modified_at),
          deleted: false,
          dirty_version: (old ? old.dirty_version : 0) + 1,
          synced_version: old ? old.synced_version : 0,
          error: null,
        };
      }
      return { sick };
    });
  }

  /** „Krankheit entfernen“: ein Tombstone je lebendem Tag aus `dates`, den der nächste Abgleich überträgt, auch für
   *  einen nie bestätigten Tag: der Desktop kann ihn trotzdem kennen (Antwort verloren, oder die Anfrage ist
   *  unterwegs), lokal verworfen käme er zurück (#566). Einen Tombstone für einen unbekannten Tag verwirft der
   *  Desktop. Wirft ohne Fähigkeit des Desktops: lokal Gespeichertes wird dann nie gelöscht. Gerechnet wird auf den
   *  gespeicherten Krankheitstagen. */
  async clearSick(dates) {
    await this.updateMeta((fresh) => {
      if (!fresh.sick_capable) {
        throw new Error('Der Desktop kennt keine Krankheitstage. Bitte die Desktop-App aktualisieren.');
      }
      const sick = { ...fresh.sick };
      let changed = false;
      for (const date of dates) {
        const old = Object.hasOwn(sick, date) ? sick[date] : null;
        if (!old || old.deleted) continue;
        changed = true;
        sick[date] = {
          minutes: 0, modified_at: this._sickStamp(old.modified_at), deleted: true,
          dirty_version: old.dirty_version + 1, synced_version: old.synced_version, error: null,
        };
      }
      return changed ? { sick } : null;
    });
  }

  /** Was der nächste Abgleich an Krankheitstagen schickt: geänderte Tage ohne Fehler, neueste zuerst, höchstens
   *  `limit` (der Desktop nimmt höchstens 400). Form `{modified_at, deleted}`, nie `minutes`: die rechnet der
   *  Desktop. `sickVersions` merkt sich die gesendeten Versionen für `applyResponse`. */
  snapshotSick(limit = MAX_SICK_PER_REQUEST) {
    const sick = {};
    const sickVersions = {};
    let count = 0;
    for (const date of Object.keys(this._meta.sick).sort().reverse()) {
      const record = this._meta.sick[date];
      if (!isDirty(record) || record.error) continue;
      if (count >= limit) break;
      sick[date] = { modified_at: record.modified_at, deleted: record.deleted };
      sickVersions[date] = record.dirty_version;
      count += 1;
    }
    return { sick, sickVersions };
  }

  /** Markiert einen Krankheitstag als abgelehnt, nur in der gesendeten Version (wie `markDayError`). Ein abgelehntes
   *  Entfernen entfällt dagegen, aus demselben Grund wie bei `markReservationError`. */
  async markSickError(date, message, version) {
    await this.updateMeta((fresh) => {
      const record = Object.hasOwn(fresh.sick, date) ? fresh.sick[date] : null;
      if (!record) return null;
      if (version !== undefined && record.dirty_version !== version) return null;
      const sick = { ...fresh.sick };
      if (record.deleted) delete sick[date];
      else sick[date] = { ...record, error: String(message) };
      return { sick };
    });
  }

  /** Die Krankheitstage nach der Antwort (neuer Stand für die Meta). Ohne Fähigkeit oder ohne lesbaren Block
   *  bleibt alles, wie es ist: nichts bestätigt, nichts gelöscht. Sonst gelten die Regeln der Tage: ein gesendeter,
   *  unveränderter Tag wird vom Stand des Desktops ersetzt (samt Minuten), ein seither geänderter bleibt; ein
   *  sauberer Tag, den die Antwort nicht nennt, entfällt im inneren Fenster und weit außerhalb; ein gesendeter,
   *  unveränderter ohne Antwort ist erledigt. Ein Tag vom Desktop beginnt bei Version 1: einen mit `synced_version` 0
   *  verwirft eine ältere PWA (offener Tab, Rollback von Pages) beim Entfernen nur lokal, er käme zurück. */
  _applySick(parsed, snapshot, { innerFrom, innerTo, pruneBefore, pruneAfter }) {
    if (parsed.sick_days !== true || !isObject(parsed.sick)) return this._meta.sick;
    // Ein abgelehntes Entfernen, das eine ältere PWA noch als solches gespeichert hat, ginge nie wieder hinaus.
    const current = Object.fromEntries(Object.entries(this._meta.sick)
      .filter(([, record]) => !(record.error && record.deleted)));
    const remote = parsed.sick;
    const sentVersions = snapshot.sickVersions ?? {};
    const next = { ...current };
    for (const [date, entry] of Object.entries(remote)) {
      const record = Object.hasOwn(current, date) ? current[date] : null;
      const sent = sentVersions[date];
      if (record && isDirty(record) && sent !== record.dirty_version) continue;
      const version = record ? record.dirty_version : 1;
      next[date] = { minutes: entry.minutes, modified_at: entry.modified_at, deleted: entry.deleted,
        dirty_version: version, synced_version: version, error: null };
    }
    for (const [date, record] of Object.entries(next)) {
      // Ein abgelehnter Tag geht nicht wieder hinaus, und vor dem Fenster lässt er sich nicht erneut melden: ohne Aufräumen
      // stünde er für immer als „abgelehnt“ und „nicht übertragen“ (wie die vergangenen Reservierungen).
      if (record.error && date < pruneBefore) {
        delete next[date];
        continue;
      }
      const outside = date < pruneBefore || date > pruneAfter;
      if (Object.hasOwn(remote, date)) {
        if (!isDirty(record) && outside) delete next[date];
      } else if (isDirty(record)) {
        if (sentVersions[date] === record.dirty_version) delete next[date];
      } else if ((date >= innerFrom && date <= innerTo) || outside) {
        delete next[date];
      }
    }
    return next;
  }

  /** Wendet eine geprüfte Antwort an (`sync.parseSyncResponse`). `snapshot` ist, was gesendet
   *  wurde, `today` das lokale Datum des Handys.
   *
   *  - Gesendeter Tag, seither unverändert: der Stand des Desktops ersetzt ihn, der Tag ist
   *    sauber. Seither geändert: die lokale Fassung bleibt, der nächste Abgleich merged erneut.
   *  - Tag, den die Antwort nicht kennt: sauber und im INNEREN Fenster → lokal entfernt; ein
   *    gesendeter, unveränderter (der Desktop hat ihn verworfen, `excluded`) ebenso; ein
   *    nicht übertragener bleibt. Aus „nicht im Fenster“ folgt nie ein Löschen.
   *  - Sauber und weit außerhalb des Fensters → aufgeräumt; außerhalb bleiben nur noch nicht
   *    übertragene Tage.
   *  Das Fenster der PWA ist enger als das des Desktops (die PWA kennt nur ihr eigenes
   *  Datum): Randtage gehören dem Desktop.
   *
   *  Geschrieben wird bedingt: hat sich ein Datensatz seit dem Stand, auf dem gerechnet wurde, geändert, lädt es neu und rechnet erneut,
   *  höchstens `MAX_WRITE_ATTEMPTS` Mal, dann gilt der Stand der Datenbank und es wirft den `StaleWriteError`.
   *  Liefert `true`, wenn die Antwort angewandt ist, `false`, wenn der Store eingefroren ist oder inzwischen eine
   *  andere Kopplung gilt (die Antwort gehört dann zur alten).
   *  @returns {Promise<boolean>} */
  async applyResponse(parsed, snapshot, today) {
    // Die Kopplung, zu der die Antwort gehört: der Aufrufer prüft sie unmittelbar davor. Gemerkt vor dem ersten
    // Warten, denn währenddessen kann auch dieser Tab neu koppeln.
    const key = this._meta.key;
    /** @type {unknown} */
    let failure;
    for (let attempt = 0; attempt < MAX_WRITE_ATTEMPTS; attempt += 1) {
      if (this._frozen) return false;
      // `updateMeta` ändert den Speicher erst, wenn das Schreiben angekommen ist: eine Rechnung davor ließe eine schon
      // gespeicherte Änderung weg (etwa einen eben gemeldeten Krankheitstag), und ihr Bezugspunkt passte trotzdem.
      await this._metaIdle();
      if (this._frozen) return false;
      if (this._meta.key !== key) return false;
      // Rechnen und Bezugspunkte holen in derselben Fortsetzung: dazwischen darf nichts schreiben.
      const ops = this._responseOps(parsed, snapshot, today);
      try {
        await this._commit(ops, { expect: this._baselines(ops) });
        return true;
      } catch (error) {
        if (!(error instanceof StaleWriteError)) throw error;
        failure = error;
      }
      // Der Speicher trägt die verworfene Rechnung: erst alles Eigene ankommen lassen, dann ganz aus der Datenbank.
      if (this._frozen) return false;
      // Vor dem Neuladen kurz warten (`retryPause`), aber nicht nach dem letzten Versuch.
      if (attempt + 1 < MAX_WRITE_ATTEMPTS) {
        await retryPause(attempt + 1);
        if (this._frozen) return false;
      }
      await this._settle();
      if (this._frozen) return false;
      await this.load();
    }
    throw failure;
  }

  /** Je Datensatz aus `ops` einmal der Bezugspunkt des Adapters: der Stand, den dieser Tab zuletzt gelesen oder
   *  geschrieben hat und auf dem die Rechnung beruht.
   *  @param {{ store: string, op: string, key: string, value?: any }[]} ops
   *  @returns {{ store: string, key: string, baseline: any }[]} */
  // Invariante: Die Bezugspunkte des Adapters bewegt nur `Store.load()`, das zugleich den Speicher erneuert. Ein
  // `getAll` am Adapter dieses Stores außerhalb davon (heute `vault.migrate()`) verschöbe sie ohne Erneuerung und
  // schaltete den Schutz von `applyResponse` still ab.
  _baselines(ops) {
    const expect = new Map();
    for (const { store, key } of ops) {
      const mark = writeMark(store, key);
      if (!expect.has(mark)) expect.set(mark, { store, key, baseline: this._adapter.baseline(store, key) });
    }
    return [...expect.values()];
  }

  /** Die Rechnung von `applyResponse`: ändert den Speicher synchron und liefert die Operationen dazu. */
  _responseOps(parsed, snapshot, today) {
    const ops = [];
    const remote = new Map(Object.entries(parsed.entries));
    const windowStart = addDays(today, -parsed.window_days);
    const innerFrom = addDays(windowStart, 1);
    // Nach vorn gilt das Fenster des Desktops (#265); ohne das Feld liefert er nichts nach heute.
    const innerTo = addDays(today, (parsed.window_ahead ?? 0) - 1);
    const pruneBefore = addDays(windowStart, -1);
    const pruneAfter = addDays(today, aheadDays(parsed.window_ahead));

    for (const [date, entry] of remote) {
      if (!isIsoDate(date)) continue;
      const record = this._days.get(date);
      const sent = snapshot.entries?.[date];
      if (record && isDirty(record) && !sentUnchanged(record, snapshot.versions[date], sent, snapshot.contents?.[date])) {
        this._forgetStaleNotes(record, entry, parsed, date, ops, sent);
        continue;
      }
      const next = {
        entry: structuredClone(entry),
        dirty_version: record ? record.dirty_version : 0,
        synced_version: record ? record.dirty_version : 0,
        error: null,
        notes_known: parsed.slot_notes === true,      // mit `slot_notes` trägt der Stand des Desktops seine Notizen
        notes_base: entry.modified_at,
      };
      this._days.set(date, next);
      ops.push({ store: 'entries', op: 'put', key: date, value: next });
    }

    for (const [date, record] of [...this._days]) {
      if (remote.has(date)) {
        if (!isDirty(record) && (date < pruneBefore || date > pruneAfter)) {
          this._drop(date, ops);
        }
        continue;
      }
      if (isDirty(record)) {
        // Bei `excluded` verwirft der Desktop gesendete Tage per Self-Heal (Handy länger
        // offline als die letzte Kompaktierung). Das Handy schickt aber nur Tage, die es
        // seit dem letzten Abgleich geändert hat: das ist Arbeit, keine Wiederbelebung.
        // Sie bleibt liegen; der nächste Abgleich (last_pull_at liegt dann hinter dem
        // Watermark) nimmt sie an.
        if (sentUnchanged(record, snapshot.versions[date], snapshot.entries?.[date], snapshot.contents?.[date])
          && !parsed.excluded) {
          this._drop(date, ops);
        }
      } else if ((date >= innerFrom && date <= innerTo) || date < pruneBefore || date > pruneAfter) {
        this._drop(date, ops);
      }
    }

    this._applyReservations(parsed, snapshot, today, ops);
    const sick = this._applySick(parsed, snapshot, { innerFrom, innerTo, pruneBefore, pruneAfter });

    // Kategorien-Block: bestätigt, wenn genau der gesendete Stand noch gilt; ein dirty, nicht
    // (mehr) gesendeter Block bleibt lokal stehen, der Desktop-Stand ersetzt ihn dann nicht.
    const edit = this._meta.categories_edit;
    const sentSettings = snapshot.settingsVersion;
    const confirmed = editDirty(edit) && sentSettings !== undefined && sentSettings === edit.dirty_version;
    const keepLocal = editDirty(edit) && !confirmed;
    const nextDefaults = structuredClone(parsed.defaults ?? null);
    if (keepLocal && nextDefaults && this._meta.defaults) {
      nextDefaults.category_times = structuredClone(this._meta.defaults.category_times);
    }

    this._meta = {
      ...this._meta,
      reminders: parsed.reminders ? structuredClone(parsed.reminders) : null,
      reservations_enabled: parsed.reservations !== null && parsed.reservations !== undefined,
      // Nur eine Antwort MIT `reservations` sagt etwas über die Fähigkeit; fehlt der Block (Reservierungen am
      // Desktop vorübergehend aus), bleibt das Flag stehen — sonst ginge eine dirty Pause beim Wiedereinschalten
      // ohne Pause hinaus und käme als 0 zurück.
      reservation_pause: parsed.reservations != null ? parsed.reservation_pause === true : this._meta.reservation_pause,
      desktop_unpair: parsed.unpair === true,
      sick_capable: parsed.sick_days === true,
      sick,
      slot_notes: parsed.slot_notes === true,
      slot_order: normalizeSlotOrder(parsed.slot_order),
      last_pull_at: parsed.last_pull_at,
      server_time: parsed.server_time,
      settings_writable: Array.isArray(parsed.writable_settings)
        && parsed.writable_settings.includes('categories') && parsed.writable_settings.includes('category_times'),
      categories: keepLocal ? this._meta.categories : [...parsed.categories],
      defaults: nextDefaults,
      categories_edit: confirmed ? { ...edit, synced_version: edit.dirty_version, error: null } : edit,
      desktop: { ...parsed.desktop },
      window_days: parsed.window_days,
      window_ahead: parsed.window_ahead ?? null,
      window_max: parsed.window_max ?? null,
      window_max_known: true,
      window_wish_acked: parsed.window_wish_sent ?? this._meta.window_wish_acked,
      excluded: parsed.excluded,
      conflicts: structuredClone(parsed.conflicts),
      token: parsed.token,
      token_expires_at: parsed.expires_at,
    };
    ops.push({ store: 'meta', op: 'put', key: 'meta', value: this._meta });
    return ops;
  }

  /** Ein lokal behaltener Tag, den der Desktop seit dem übernommenen Stand (`notes_base`) geändert hat: das
   *  Notizwissen gilt nicht mehr. Der Desktop sieht darin keinen Konflikt (seine Änderung liegt vor
   *  `last_pull_at`), `notiz` an jedem Slot löschte also still seine neuen Notizen. Ohne `notiz` erbt er sie;
   *  eine in genau dieser Fassung getippte Notiz geht dafür nicht hinaus. Hält der Desktop genau, was diese
   *  Anfrage gesendet hat (`sent`, die eigene Rückmeldung mit neuem Stempel), bleibt das Wissen mit neuer Basis. */
  _forgetStaleNotes(record, entry, parsed, date, ops, sent) {
    if (parsed.slot_notes !== true || record.notes_known !== true) return;
    if (record.notes_base === entry.modified_at) return;
    if (sent && sent.deleted === entry.deleted && signature(sent.slots) === signature(entry.slots)) {
      record.notes_base = entry.modified_at;
      ops.push({ store: 'entries', op: 'put', key: date, value: record });
      return;
    }
    record.notes_known = false;
    record.entry.slots = record.entry.slots.map(({ notiz: _notiz, ...bare }) => bare);
    ops.push({ store: 'entries', op: 'put', key: date, value: record });
  }

  _drop(date, ops) {
    this._days.delete(date);
    ops.push({ store: 'entries', op: 'delete', key: date });
  }
}
