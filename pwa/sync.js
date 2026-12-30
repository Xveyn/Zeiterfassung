// pwa/sync.js
// @ts-check
// Der Sync-Client der Handy-Erfassung: Koppeln, Erreichbarkeit, Abgleich. Kennt nur
// `Store`, `fetch` und die Uhr (beides wird hereingereicht) — kein DOM, kein globaler
// Zustand. Fehler werden eingeordnet (`SyncError.kind`), die Oberfläche (PR 7) zeigt je Art
// den passenden Hinweis; die lokalen, nicht übertragenen Einträge bleiben in JEDEM
// Fehlerfall erhalten.
//
// Die Fehlerarten stehen in `test/fixtures/errors.json`; `tests/test_mobile_contract.py`
// verlangt dort jedes (Status, Code)-Paar, das der Server senden kann.
import { normalizeSlotOrder } from './slot-order.js';
import { CryptoFailure, b64d, deviceKeys, isEnvelope, openEnvelope, pairKeys, seal } from './crypto.js';
import { parseDefaults, parseDesktopInfo } from './defaults.js';
import { isIsoDate, localIsoDate, utcStamp } from './minutes.js';
import { cleanNote } from './notes.js';
import {
  PROTOCOL, isBoxSecret, isLanAddress, isValidDeviceId, newDeviceId, normalizeCode, pairRequestBody,
} from './pairing.js';
import { logFailure } from './diagnose.js';
import { parseSickBlock } from './sick.js';
import { RelayTransport } from './relay-transport.js';
import { SyncError, classifyHttpError, classifyNetworkError, isStampRejection } from './sync-errors.js';
import { StaleWriteError, WipedError } from './write-guard.js';
import { LanTransport, endpointOf, isPaired } from './transport.js';

export { SyncError, classifyHttpError, classifyNetworkError };

export const SKEW_WARN_MS = 120000;
const MAX_WINDOW_DAYS = 3650;
const MAX_DAYS_PER_REQUEST = 400;         // Gegenstück zu `MAX_ENTRIES` in src/mobile_sync.py

/** Anfrage oder Antwort war zu groß und wird mit weniger Tagen kleiner: die Anfrage für eine Nachricht der
 *  Box (`request_too_large`, entsteht hier) oder für den Body im LAN (`413 payload_too_large`), die Antwort
 *  des Desktops für eine Nachricht der Box (`413 response_too_large`; gesendete Tage kommen immer zurück).
 *  Ein `413` im Klartext (LAN, Ersatzrahmen des Relay-Adapters) kann gefälscht sein; es kostet nur kleinere
 *  Päckchen. */
const TOO_LARGE_CODES = new Set(['request_too_large', 'payload_too_large', 'response_too_large']);
const tooLarge = (error) => error instanceof SyncError && TOO_LARGE_CODES.has(error.code);
const STAMP_RE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$/;
const TOKEN_RE = /^[A-Za-z0-9_-]{16,256}$/;
const KEY_RE = /^[A-Za-z0-9_-]{43}$/;                            // 32 Bytes, base64url ohne Padding

// Name der Web-Locks-Sperre, die den Abgleich über alle Tabs serialisiert (#277).
const SYNC_LOCK = 'zeiterfassung-sync';

// Diese Codes entstehen am Desktop erst NACH dem Entschlüsseln und gehen deshalb nur als Umschlag
// zurück. Im Klartext kämen sie von einem Dritten im WLAN: geglaubt, markierte `invalid_entry` einen
// Tag als abgelehnt (er würde nicht mehr gesendet) und `clock_skew`/`busy` führten in die Irre.
const SEALED_ONLY_CODES = new Set(['invalid_entry', 'clock_skew', 'busy']);

/** Ein Ist-Tag, den der Desktop wegen eines Stempels in der Zukunft ablehnt und den dieser Lauf noch nicht neu
 *  gestempelt hat (`restamped`). */
const repairable = (error, restamped) => error instanceof SyncError && error.dayKind === 'entry'
  && isStampRejection(error.message) && !restamped.has(error.day);

const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const protocolError = (message) => new SyncError({ kind: 'protocol', message });

function parseEntry(date, raw, notes) {
  if (!isIsoDate(date)) throw protocolError(`Ungültiger Tag in der Antwort: ${String(date).slice(0, 20)}`);
  if (!isObject(raw) || !Array.isArray(raw.slots) || typeof raw.modified_at !== 'string'
    || typeof raw.device_id !== 'string' || typeof raw.deleted !== 'boolean') {
    throw protocolError(`Ungültiger Eintrag in der Antwort: ${date}`);
  }
  return { slots: cleanSlots(raw.slots, notes), modified_at: cleanStamp(raw.modified_at), device_id: raw.device_id, deleted: raw.deleted };
}

/** Ein Zeitstempel wie ihn der Desktop schreibt, sonst leer (der Desktop schickt `""` für einen
 *  Eintrag ohne Stempel). Fremdes landete sonst im Store und in `_stampAfter`. */
const cleanStamp = (value) => (typeof value === 'string' && STAMP_RE.test(value) ? value : '');

/** Nur die vier Felder des Protokolls, mit ihren Typen; Unbrauchbares wird zu einem leeren
 *  Wert (die Anzeige rendert die Slots). Eine Ablehnung der ganzen Antwort wegen eines
 *  Slots wäre schlimmer: der Abgleich scheiterte dann bei jedem Versuch. Mit `notes` (die
 *  Antwort nennt `slot_notes`) trägt jeder Slot `notiz`, bereinigt; ohne keiner. */
function cleanSlots(slots, notes) {
  const text = (value) => (typeof value === 'string' ? value : '');
  return slots.filter(isObject).map((slot) => ({
    start: text(slot.start), end: text(slot.end),
    pause: Number.isInteger(slot.pause) ? slot.pause : 0, kategorie: text(slot.kategorie),
    ...(notes ? { notiz: cleanNote(slot.notiz) } : {}),
  }));
}

/** Reservierungen der Antwort: `null`, wenn das Feld fehlt oder kein Objekt ist (der Desktop bietet
 *  sie nicht an, Feature-Erkennung). Einzelne unbrauchbare Tage entfallen, statt die Antwort zu kippen. */
function parseReservations(raw) {
  if (!isObject(raw)) return null;
  const text = (value) => (typeof value === 'string' ? value : '');
  const out = {};
  for (const [date, entry] of Object.entries(raw)) {
    if (!isIsoDate(date) || !isObject(entry) || !Array.isArray(entry.slots)) continue;
    const slots = entry.slots.filter(isObject).map((slot) => ({
      start: text(slot.start), end: text(slot.end), kategorie: text(slot.kategorie),
      pause: Number.isInteger(slot.pause) && slot.pause >= 0 ? slot.pause : 0 }));
    if (slots.length === 0) continue;
    out[date] = { slots, modified_at: cleanStamp(entry.modified_at) };
  }
  return out;
}

const MAX_SEND_TIMES = 200;
const MAX_MINUTES_BEFORE = 1440;

/** Der Block `reminders` der Antwort (#331): `null`, wenn er fehlt oder kein Objekt ist (älterer Desktop,
 *  Feature-Erkennung). Unbrauchbare Teile schalten nur diesen Teil aus, die Antwort kippt deshalb nie. */
function parseReminders(raw) {
  if (!isObject(raw)) return null;
  const reservation = isObject(raw.reservation) ? raw.reservation : {};
  const send = isObject(raw.send) ? raw.send : {};
  const minutes = reservation.minutes_before;
  const valid = Number.isInteger(minutes) && minutes >= 0 && minutes <= MAX_MINUTES_BEFORE;
  const at = Array.isArray(send.at)
    ? [...new Set(send.at.filter((stamp) => typeof stamp === 'string' && STAMP_RE.test(stamp)))].sort().slice(0, MAX_SEND_TIMES)
    : [];
  return {
    reservation: { enabled: reservation.enabled === true && valid, minutes_before: valid ? minutes : 0 },
    send: { enabled: send.enabled === true, at: send.enabled === true ? at : [] },
  };
}

/** Prüft eine Sync-Antwort vollständig, BEVOR sie den Zustand anfasst. Die Antwort kommt vom
 *  Desktop, kann aber von einer anderen Version stammen; eine halbe Anwendung wäre schlimmer
 *  als eine Ablehnung. Unbekannte Felder werden verworfen. */
export function parseSyncResponse(raw) {
  if (!isObject(raw) || raw.protocol !== PROTOCOL) throw protocolError('Unbekanntes Protokoll des Desktops.');
  if (typeof raw.token !== 'string' || !TOKEN_RE.test(raw.token)) throw protocolError('Antwort ohne gültiges Token.');
  if (typeof raw.expires_at !== 'string' || !STAMP_RE.test(raw.expires_at)) throw protocolError('Antwort ohne Ablauf.');
  if (typeof raw.server_time !== 'string' || !STAMP_RE.test(raw.server_time)) throw protocolError('Antwort ohne Serverzeit.');
  if (typeof raw.last_pull_at !== 'string' || !STAMP_RE.test(raw.last_pull_at)) throw protocolError('Antwort ohne last_pull_at.');
  if (typeof raw.excluded !== 'boolean') throw protocolError('Antwort ohne excluded.');
  if (!Number.isInteger(raw.window_days) || raw.window_days < 1 || raw.window_days > MAX_WINDOW_DAYS) {
    throw protocolError('Antwort mit ungültigem Lesefenster.');
  }
  if (!isObject(raw.entries)) throw protocolError('Antwort ohne Einträge.');
  if (!Array.isArray(raw.categories) || !raw.categories.every((c) => typeof c === 'string')) {
    throw protocolError('Antwort mit ungültigen Kategorien.');
  }
  if (!Array.isArray(raw.conflicts)) throw protocolError('Antwort ohne Konfliktliste.');
  const notes = raw.slot_notes === true;               // fehlt bei älterem Desktop: keine Notizen (#519)
  const entries = {};
  for (const [date, entry] of Object.entries(raw.entries)) entries[date] = parseEntry(date, entry, notes);
  const conflicts = raw.conflicts.map((conflict) => {
    if (!isObject(conflict) || typeof conflict.id !== 'string' || !isIsoDate(conflict.date)
      || !Array.isArray(conflict.versions)) throw protocolError('Ungültiger Konflikt in der Antwort.');
    return { id: conflict.id, date: conflict.date, versions: conflict.versions.filter(isObject).map((v) => ({
      device: typeof v.device === 'string' ? v.device : '', name: typeof v.name === 'string' ? v.name : '',
      modified_at: cleanStamp(v.modified_at), slots: Array.isArray(v.slots) ? cleanSlots(v.slots, notes) : [] })) };
  });
  const max = raw.window_max_days;
  const windowMax = Number.isInteger(max) && max >= 1 && max <= MAX_WINDOW_DAYS ? max : null;   // fehlt bei älterem Desktop
  const ahead = raw.window_ahead_days;
  const windowAhead = Number.isInteger(ahead) && ahead >= 0 && ahead <= MAX_WINDOW_DAYS ? ahead : null;   // fehlt bei älterem Desktop (#265)
  return {
    protocol: PROTOCOL, server_time: raw.server_time, last_pull_at: raw.last_pull_at,
    excluded: raw.excluded, window_days: raw.window_days, window_ahead: windowAhead, window_max: windowMax, entries, conflicts,
    categories: [...raw.categories], token: raw.token, expires_at: raw.expires_at,
    defaults: parseDefaults(raw.defaults), desktop: parseDesktopInfo(raw.desktop),
    reservations: parseReservations(raw.reservations), reservation_pause: raw.reservation_pause === true,
    unpair: raw.unpair === true,
    slot_notes: notes,
    slot_order: normalizeSlotOrder(raw.slot_order),      // fehlt bei älterem Desktop: chronologisch (#520)
    reminders: parseReminders(raw.reminders),
    // Fähigkeit: der Desktop kennt Krankheitstage. Fehlt sie (älterer Desktop), bleibt die Funktion verborgen.
    sick_days: raw.sick_days === true,
    sick: raw.sick_days === true ? parseSickBlock(raw.sick) : null,
    writable_settings: Array.isArray(raw.writable_settings) ? raw.writable_settings.filter((key) => typeof key === 'string') : [],
  };
}

/** Serverzeit minus Handy-Zeit in Millisekunden (`NaN` bei kaputter Serverzeit). */
export function clockSkewMs(serverTime, now) {
  return Date.parse(serverTime) - now.getTime();
}

/** Was eine gelungene Kopplung in der Meta ablegt (gleich für beide Wege); der Zähler beginnt neu. */
const pairingMeta = (answer) => ({
  token: answer.token, token_expires_at: answer.expires_at, desktop_name: answer.desktop_name,
  window_days: answer.window_days, key: answer.key, seq: 0,
});

const DISCARDED = () => ({ sent: 0, conflicts: 0, excluded: false, discarded: true });

export class SyncClient {
  constructor({ store, fetchFn = (input, init) => globalThis.fetch(input, init), now = () => new Date(), timeoutMs = 15000,
    locks = globalThis.navigator?.locks ?? null, transports = null, webSocketFactory = undefined }) {
    this._store = store;
    this._now = now;
    // Je Art der Kopplung ein Transport (`endpoint.kind`); die Zeitüberschreitung gehört dem Transport.
    this._transports = transports ?? {
      lan: new LanTransport({ fetchFn, timeoutMs }),
      relay: new RelayTransport({ webSocketFactory, timeoutMs }),
    };
    this._locks = locks;
    this._running = null;
    this._unpairing = null;
    this._pushProbe = async () => false;
  }

  /** Setzt die Frage „kommen in diesem Gerät Benachrichtigungen an?“ (eingeschaltet, erlaubt, Abo vorhanden). Die
   *  Antwort kennt nur der Browser; sie entscheidet, ob der Desktop seinen Toast unterdrücken darf.
   *  @param {() => Promise<boolean>} probe */
  setPushProbe(probe) {
    this._pushProbe = probe;
  }

  /** Der Teil `push` der Anfrage: das Relay-Geheimnis, wenn Benachrichtigungen ankommen, sonst ausdrücklich „aus“. Eine
   *  gescheiterte Abfrage gilt als „aus“: lieber zwei Meldungen als keine. */
  async _pushPart(secret) {
    let active = false;
    try {
      active = await this._pushProbe() === true;
    } catch {
      // `active` bleibt falsch (s. o.); der Abgleich selbst hängt nicht an der Abfrage.
    }
    return active && secret ? { relay_secret: secret } : { enabled: false };
  }

  async _request(method, path, endpoint, { token = null, body = null, openError = null, ackOnly = false } = {}) {
    const transport = this._transports[endpoint.kind];
    const { status, json } = await transport.exchange({ method, path, token, body, endpoint, ackOnly });
    if (status < 200 || status > 299) {
      // Fehler nach dem Entschlüsseln gehen verschlüsselt zurück: erst öffnen, dann einordnen.
      throw classifyHttpError(status, openError ? await openError(json) : json);
    }
    return json;
  }

  /** Eine verschlüsselte Anfrage (POST). `aadRequest`/`aadResponse` sind die Geräte-IDs in den
   *  Zusatzdaten (bei der Kopplung vorher `-`, die Antwort trägt die echte ID); `seq` der Zähler.
   *  Liefert den entschlüsselten Klartext (Objekt) der Erfolgsantwort; ein Fehler-Umschlag wird
   *  geöffnet und als `SyncError` geworfen. Was nicht zu öffnen ist, ist `crypto` — nie ein
   *  Klartext, dem man glauben dürfte. */
  async _sealedPost(path, endpoint, { token, requestKey, responseKey, aadRequest, aadResponse, seq, payload, ackOnly = false }) {
    const envelope = await seal(requestKey, {
      direction: 'req', method: 'POST', path, deviceId: aadRequest, seq,
      plaintext: new TextEncoder().encode(JSON.stringify(payload)),
    });
    const open = async (json) => {
      try {
        const plain = await openEnvelope(responseKey, json, {
          direction: 'res', method: 'POST', path, deviceId: aadResponse, seq });
        return JSON.parse(new TextDecoder().decode(plain));
      } catch (error) {
        if (error instanceof CryptoFailure || error instanceof SyntaxError) {
          throw new SyncError({ kind: 'crypto', needsRepair: true,
            message: 'Die Antwort des Desktops ließ sich nicht entschlüsseln.' });
        }
        throw error;
      }
    };
    const openError = async (json) => {
      if (isEnvelope(json)) return open(json);
      const code = json && typeof json === 'object' && json.error && typeof json.error === 'object'
        ? json.error.code : '';
      if (SEALED_ONLY_CODES.has(code)) {
        throw new SyncError({ kind: 'protocol', message: 'Unerwartete, nicht verschlüsselte Fehlerantwort.' });
      }
      return json;                                     // Fehler vor dem Entschlüsseln: nur der Grund
    };
    const answer = await this._request('POST', path, endpoint, { token, body: envelope, openError, ackOnly });
    if (ackOnly) return null;                          // nur das `ok` des Relays: es gibt keine Antwort zu öffnen
    if (!isEnvelope(answer)) throw protocolError('Die Antwort des Desktops ist nicht verschlüsselt.');
    return open(answer);
  }

  /** Koppelt mit dem Kopplungscode: legt Adresse, Token, den Geräteschlüssel und (einmalig) die
   *  Geräte-ID ab. Der Code geht nie über das Netz — er leitet nur die Schlüssel ab, mit denen
   *  Anfrage und Antwort verschlüsselt sind. Die Geräte-ID bleibt über erneutes Koppeln
   *  erhalten; nicht übertragene Tage bleiben liegen. Ein neuer Schlüssel setzt den Zähler zurück. */
  async pair({ host, port, code, deviceName }) {
    const normalized = normalizeCode(code);
    if (normalized === null) {
      throw new SyncError({ kind: 'invalid_code', message: 'Der Code hat nicht das richtige Format.' });
    }
    if (!isLanAddress(host)) {
      throw new SyncError({ kind: 'address', message: 'Die Adresse muss im privaten Netz liegen.' });
    }
    const answer = await this._pairExchange({ kind: 'lan', host, port }, normalized, deviceName);
    await this._store.setMeta({
      transport: 'lan', box_secret: '', box_have: 0, address: { host, port }, ...pairingMeta(answer),
    });
    return { desktopName: answer.desktop_name };
  }

  /** Koppelt über die Box des Relays (#358): `secret` und `code` stammen aus dem Koppel-Link. Sonst wie
   *  `pair`; die Kopplung hat danach keine Adresse, dafür Geheimnis und `have` der Box. */
  async pairRelay({ secret, code, deviceName }) {
    const normalized = normalizeCode(code);
    if (normalized === null) {
      throw new SyncError({ kind: 'invalid_code', message: 'Der Code hat nicht das richtige Format.' });
    }
    if (!isBoxSecret(secret)) {
      throw new SyncError({ kind: 'invalid_code', message: 'Der Koppel-Link ist ungültig.' });
    }
    let have = 0;
    const endpoint = { kind: 'relay', secret, have: 0, onHave: (ver) => { have = ver === 0 ? 0 : Math.max(have, ver); } };
    const answer = await this._pairExchange(endpoint, normalized, deviceName);
    await this._store.setMeta({
      transport: 'relay', box_secret: secret, box_have: have, address: null, ...pairingMeta(answer),
    });
    return { desktopName: answer.desktop_name };
  }

  /** Der gemeinsame Teil der beiden Wege: Geräte-ID sichern, Pair-Umschlag senden, Antwort prüfen. */
  async _pairExchange(endpoint, normalizedCode, deviceName) {
    let { device_id: deviceId } = this._store.getMeta();
    if (!isValidDeviceId(deviceId)) {
      deviceId = newDeviceId();
      await this._store.setMeta({ device_id: deviceId });
    }
    const [requestKey, responseKey] = await pairKeys(normalizedCode);
    const answer = await this._sealedPost('/v1/pair', endpoint, {
      token: null, requestKey, responseKey, aadRequest: '-', aadResponse: deviceId, seq: 1,
      payload: pairRequestBody({ deviceName, deviceId }) });
    if (!isObject(answer) || answer.protocol !== PROTOCOL || typeof answer.token !== 'string'
      || !TOKEN_RE.test(answer.token) || typeof answer.expires_at !== 'string' || !STAMP_RE.test(answer.expires_at)
      || !Number.isInteger(answer.window_days) || answer.window_days < 1 || answer.window_days > MAX_WINDOW_DAYS || typeof answer.desktop_name !== 'string'
      || typeof answer.key !== 'string' || !KEY_RE.test(answer.key) || b64d(answer.key).length !== 32) {
      throw protocolError('Ungültige Antwort beim Koppeln.');
    }
    return answer;
  }

  /** Wohin die Kopplung spricht; `have` der Box wird dabei dauerhaft mitgeführt. */
  _endpoint(meta) {
    return endpointOf(meta, { onHave: (ver) => this._rememberHave(ver, meta.box_secret) });
  }

  /** `secret` ist die Box, zu der der laufende Abgleich gehört: koppelt der Nutzer währenddessen neu, darf ein
   *  spätes `slot` der alten Box das `box_have` der neuen nicht setzen. */
  _rememberHave(ver, secret) {
    const meta = this._store.getMeta();
    if (meta.box_secret !== secret) return;
    const current = meta.box_have;
    if (ver !== 0 && !(ver > current)) return;
    this._store.setMeta({ box_have: ver }).catch((error) => logFailure('Relay: have nicht gespeichert', error));
  }

  /** Erreichbarkeits- und Uhrprüfung. */
  async ping() {
    const meta = this._store.getMeta();
    if (!isPaired(meta)) throw new SyncError({ kind: 'not_paired', message: 'Noch nicht gekoppelt.' });
    const endpoint = this._endpoint(meta);
    // Der Relay-Weg hat keine Ping-Route; den Versatz der Uhren liefert die Antwort des Abgleichs (`server_time`).
    if (endpoint.kind === 'relay') return { skewMs: 0, skewWarning: false };
    const answer = await this._request('GET', '/v1/ping', endpoint, { token: meta.token });
    if (!isObject(answer) || answer.protocol !== PROTOCOL || typeof answer.server_time !== 'string'
      || !STAMP_RE.test(answer.server_time)) throw protocolError('Ungültige Antwort auf die Erreichbarkeitsprüfung.');
    const skewMs = clockSkewMs(answer.server_time, this._now());
    await this._store.setMeta({ server_time: answer.server_time });
    return { skewMs, skewWarning: Math.abs(skewMs) >= SKEW_WARN_MS };
  }

  /** Gleicht ab. Gleichzeitige Aufrufe teilen sich EINEN Request. */
  sync() {
    if (!this._running) {
      this._running = this._runExclusive().finally(() => { this._running = null; });
    }
    return this._running;
  }

  /** Über alle Tabs und Fenster dieser Web-App nur ein Abgleich zugleich (Web Locks), und der Stand
   *  kommt unter der Sperre frisch aus der Datenbank: jeder Tab lädt `meta` nur einmal, ein zweiter
   *  sendete sonst denselben Zähler (`409 replay` → „neu koppeln“) und schriebe Zähler und Token des
   *  anderen zurück (#277). Ohne Web Locks (ältere Browser, Tests) bleibt es beim bisherigen Ablauf. */
  async _runExclusive() {
    try {
      return await this._exclusive(() => this._run());
    } catch (error) {
      // Zähler oder Antwort ließen sich nach allen Versuchen nicht speichern, weil ein anderer Tab dauernd
      // dazwischen schrieb. Abgelehnt hat niemand; die Tage bleiben offen, der nächste Abgleich holt alles nach.
      if (error instanceof StaleWriteError) {
        throw new SyncError({ kind: 'transient', code: 'local_conflict', retryable: true,
          message: 'Ein anderer Tab dieser App hat gleichzeitig gespeichert.' });
      }
      throw error;
    }
  }

  /** Führt `work` unter der Sperre des Abgleichs aus: solange gleicht kein anderer Tab ab (#590; ohne Web Locks fehlt
   *  dieser Schutz). `work` bekommt `{unpair}`, die Abmeldung unter der schon gehaltenen Sperre (`unpair()` und `sync()`
   *  darin warteten auf sich selbst). Lässt sich der Speicher nicht lesen, läuft `work` trotzdem, die Abmeldung ist dann
   *  `failed`: Löschen muss auch dann gehen. Hat dagegen ein anderer Tab schon gelöscht, läuft es nicht (`WipedError`):
   *  in der Datenbank kann inzwischen eine neue Kopplung liegen. */
  exclusive(work) {
    const run = (readable) => work({
      unpair: async () => {
        if (!readable) return { state: 'failed' };
        try { return await this._unpairOnce(); } catch { return { state: 'failed' }; }
      },
    });
    if (!this._locks) return run(true);
    return this._locks.request(SYNC_LOCK, async () => {
      let readable = true;
      try {
        await this._store.load();
      } catch (error) {
        if (error instanceof WipedError) throw error;
        logFailure('Speicher vor dem Trennen lesen', error);
        readable = false;
      }
      return run(readable);
    });
  }

  async _exclusive(work) {
    if (!this._locks) return work();
    return this._locks.request(SYNC_LOCK, async () => {
      await this._store.load();
      return work();
    });
  }

  /** Meldet dieses Handy beim Desktop ab (#499). Wirft nie: `sent` (LAN, der Desktop hat geantwortet),
   *  `queued` (Relay, die Anfrage liegt in der Box) oder `failed` (alles andere, auch ein älterer Desktop
   *  ohne die Route). Gleichzeitige Aufrufe teilen sich EINEN Versuch; er läuft unter der Sperre des
   *  Abgleichs und zählt `seq` wie dieser, vor dem Senden. Nach einer Abmeldung darf kein Abgleich mehr
   *  folgen: ein weiteres `put` ersetzte den Slot, bevor der Desktop ihn abgeholt hat. */
  unpair() {
    if (!this._unpairing) {
      this._unpairing = Promise.resolve(this.exclusive((held) => held.unpair()))
        .catch(() => ({ state: 'failed' }))
        .finally(() => { this._unpairing = null; });
    }
    return this._unpairing;
  }

  async _unpairOnce() {
    const meta = this._store.getMeta();
    if (!isPaired(meta) || !KEY_RE.test(meta.key || '')) return { state: 'failed' };
    // Zähler, Token und Schlüssel kommen aus dem Stand, den `updateMeta` geschrieben hat: ein anderer Tab kann
    // beides weitergeschrieben haben, und das Token gehört zu dem Zähler, mit dem es gesendet wird.
    const sent = await this._store.updateMeta((m) => ({ seq: m.seq + 1 }));
    if (!isPaired(sent) || !KEY_RE.test(sent.key || '')) return { state: 'failed' };
    const { seq } = sent;
    const [requestKey, responseKey] = await deviceKeys(b64d(sent.key));
    const endpoint = this._endpoint(sent);
    const relay = endpoint.kind === 'relay';
    try {
      await this._sealedPost('/v1/unpair', endpoint, {
        token: sent.token, requestKey, responseKey, aadRequest: sent.device_id, aadResponse: sent.device_id,
        seq, payload: {}, ackOnly: relay });
    } catch {
      // Jeder Grund (Netz, 401, 404, Zeitüberschreitung) heißt für den Aufrufer dasselbe: der Desktop erfährt es nicht.
      return { state: 'failed' };
    }
    return { state: relay ? 'queued' : 'sent' };
  }

  _pairingChanged(meta) {
    const current = this._store.getMeta();
    if (current.token !== meta.token) return true;
    const relay = meta.transport === 'relay';
    if ((current.transport === 'relay') !== relay) return true;
    if (relay) return current.box_secret !== meta.box_secret;
    return current.address?.host !== meta.address?.host || current.address?.port !== meta.address?.port;
  }

  /** Alle nicht übertragenen Tage, in Päckchen zu höchstens `MAX_DAYS_PER_REQUEST` (der Desktop
   *  lehnt mehr mit 422 ohne Tag ab, sonst scheiterte der Abgleich bei jedem Versuch). Das erste
   *  Päckchen holt zugleich die Antwort; ein späteres Päckchen, das scheitert, lässt die
   *  vorherigen angewendet und den Rest „nicht übertragen“.
   *
   *  Ist ein Päckchen zu groß (Anfrage oder Antwort, `tooLarge`, #538), geht die halbe Zahl der
   *  anstehenden Tage noch einmal hinaus und der Rest des Laufs in dieser Größe; erst ein einzelner
   *  Tag, der nicht passt, beendet den Lauf mit dem Fehler. Eine zu große Anfrage ist nicht angewendet,
   *  bei einer zu großen Antwort hat der Desktop die Tage schon übernommen, aber `last_pull_at` und
   *  Token behalten: das erneute Senden ist dort idempotent (`src/mobile_routes.py`, `_sync`).
   *
   *  Tage mit einem Stempel zu weit in der Zukunft (die Handy-Uhr ging beim Speichern vor) stempelt der Lauf neu und
   *  sendet sie noch einmal, jeden höchstens einmal. Erst nach einer Ablehnung wegen des Stempels: der Desktop prüft die
   *  Uhr vor den Tagen, sie stimmt dann also wieder. */
  async _run() {
    let total = { sent: 0, conflicts: 0, excluded: false };
    const done = new Set();         // schon gesendet: bei `excluded` bleiben sie „offen“, gingen sonst endlos hinaus
    let first = true;               // Reservierungen und Einstellungen gehen nur im ersten Päckchen hinaus
    let limit = MAX_DAYS_PER_REQUEST;
    const restamped = new Set();
    for (;;) {
      let result;
      try {
        result = await this._runOnce(limit, done, first, restamped);
      } catch (error) {
        if (repairable(error, restamped)) {
          const dates = await this._store.restampFutureDays(error.day, restamped);
          for (const date of dates) restamped.add(date);
          if (dates.length > 0) continue;
        }
        const pending = Object.keys(this._store.snapshotDirty(limit, done).entries).length;
        if (!tooLarge(error) || pending <= 1) throw error;
        limit = Math.floor(pending / 2);
        continue;
      }
      first = false;
      if (result.discarded) return result;
      total = { ...result, sent: total.sent + result.sent };
      if (result.sent < limit
        || Object.keys(this._store.snapshotDirty(1, done).entries).length === 0) return total;
    }
  }

  async _runOnce(limit, done, first = false, restamped = new Set()) {
    const meta = this._store.getMeta();
    if (!isPaired(meta)) throw new SyncError({ kind: 'not_paired', message: 'Noch nicht gekoppelt.' });
    if (!KEY_RE.test(meta.key || '')) {
      throw new SyncError({ kind: 'encryption', needsRepair: true,
        message: 'Diese Kopplung ist noch nicht verschlüsselt. Bitte neu koppeln.' });
    }
    const snapshot = this._store.snapshotDirty(limit, done);
    Object.assign(snapshot, first
      ? this._store.snapshotReservations() : { reservations: {}, reservationVersions: {}, reservationContents: {} });
    const settings = first ? this._store.snapshotSettings() : null;
    if (settings) Object.assign(snapshot, settings); else snapshot.settingsVersion = undefined;
    // Krankheitstage nur an einen Desktop, der sie kennt: ein älterer ignorierte sie, und die Antwort bestätigte nichts.
    Object.assign(snapshot, first && meta.sick_capable ? this._store.snapshotSick() : { sick: {}, sickVersions: {} });
    // Nur an einen Desktop, der das Feld kennt (er sendet `reminders`).
    const push = first && meta.reminders ? await this._pushPart(meta.relay_secret) : null;
    const now = this._now();
    const wishSent = meta.window_wish ?? 90;
    // Den Zähler VOR dem Senden dauerhaft ablegen: ein Absturz mitten im Request darf ihn nie
    // wiederverwenden (der Desktop lehnt einen wiederholten Zähler als Replay ab).
    // Zähler, Token, Schlüssel und Adresse stammen aus dem Stand, den `updateMeta` geschrieben hat (ein anderer
    // Tab kann sie weitergeschrieben haben; das Token gehört zu seinem Zähler), und er ist auch die Grundlage
    // des Vergleichs in `_pairingChanged`.
    const sent = await this._store.updateMeta((m) => ({ seq: m.seq + 1 }));
    if (!isPaired(sent)) throw new SyncError({ kind: 'not_paired', message: 'Noch nicht gekoppelt.' });
    if (!KEY_RE.test(sent.key || '')) {
      throw new SyncError({ kind: 'encryption', needsRepair: true,
        message: 'Diese Kopplung ist noch nicht verschlüsselt. Bitte neu koppeln.' });
    }
    const { seq } = sent;
    const [requestKey, responseKey] = await deviceKeys(b64d(sent.key));
    let raw;
    try {
      raw = await this._sealedPost('/v1/sync', this._endpoint(sent), {
        token: sent.token, requestKey, responseKey, aadRequest: sent.device_id, aadResponse: sent.device_id, seq,
        payload: { protocol: PROTOCOL, client_time: utcStamp(now), last_pull_at: meta.last_pull_at || '',
          window_days: wishSent, entries: snapshot.entries,
          ...(Object.keys(snapshot.reservations).length > 0 ? { reservations: snapshot.reservations } : {}),
          ...(settings ? { settings: settings.settings } : {}),
          ...(Object.keys(snapshot.sick).length > 0 ? { sick: snapshot.sick } : {}),
          ...(push ? { push } : {}) } });
    } catch (error) {
      // Währenddessen neu gekoppelt: der Fehler gehört zum alten Server/Token und darf weder
      // den Zustand der neuen Kopplung markieren noch als deren Fehler erscheinen.
      if (this._pairingChanged(sent)) return DISCARDED();
      if (error instanceof SyncError && error.kind === 'invalid_entry' && error.day) {
        if (error.dayKind === 'reservation') {
          await this._store.markReservationError(error.day, error.message, snapshot.reservationVersions[error.day]);
        } else if (error.dayKind === 'sick') {
          await this._store.markSickError(error.day, error.message, snapshot.sickVersions[error.day]);
        } else if (!repairable(error, restamped)) {      // sonst stempelt `_run` ihn neu, statt ihn zu markieren
          await this._store.markDayError(error.day, error.message, snapshot.versions[error.day]);
        }
      }
      if (error instanceof SyncError && error.kind === 'invalid_entry' && error.setting && snapshot.settingsVersion !== undefined) {
        await this._store.markSettingsError(error.message, snapshot.settingsVersion);
      }
      throw error;
    }
    const parsed = parseSyncResponse(raw);
    parsed.window_wish_sent = wishSent;       // zu welchem Wunsch diese Antwort gehört (#292)
    if (this._pairingChanged(sent)) {
      // Währenddessen wurde neu gekoppelt: die Antwort gehört zum alten Server/Token. Sie
      // anzuwenden legte das alte Token über das neue und markierte Tage als übertragen,
      // die ein anderer Desktop nie bekam. Die Tage bleiben „nicht übertragen“.
      return DISCARDED();
    }
    if (!(await this._store.applyResponse(parsed, snapshot, localIsoDate(now)))) {
      // Inzwischen gilt eine andere Kopplung (oder der Store ist eingefroren): verworfen wie oben, die Tage bleiben
      // „nicht übertragen“.
      return DISCARDED();
    }
    for (const date of Object.keys(snapshot.entries)) done.add(date);
    return {
      sent: Object.keys(snapshot.entries).length, conflicts: parsed.conflicts.length, excluded: parsed.excluded,
      received: Object.keys(parsed.entries).length, window: parsed.window_days,   // fürs Debug-Protokoll
    };
  }
}
