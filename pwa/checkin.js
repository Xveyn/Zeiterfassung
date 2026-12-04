// pwa/checkin.js
// @ts-check
// Check-in & Check-out bei Reservierungen ohne DOM: Einstellungen, Abstände der Erinnerungen,
// wann ein Slot eincheckbar ist, die laufende Schicht und die Modelle der Dialoge und der Seite.
// Alles gerätelokal; auf dem Draht und am Desktop ändert sich dadurch nichts.
import { WEEKDAYS, formatDateDe, isIsoDate, parseTime, slotText, snapTime } from './minutes.js';
import { resolveSlotDefaults, weekdayKey } from './defaults.js';
import { openReservationSlots } from './reservations.js';

/**
 * Die laufende Schicht. `slot` ist die Kopie des Reservierungs-Slots (`slot.pause` die geplante Pause),
 * `pause` die beim Check-in bestimmte.
 * @typedef {object} Shift
 * @property {string} date
 * @property {{ start: string, end: string, kategorie: string, pause: number }} slot
 * @property {string} started
 * @property {number} pause
 */

/** Minuten relativ zum geplanten Zeitpunkt; `null` = keine Erinnerung. */
export const CHECKIN_OFFSETS = [null, -15, -10, -5, 0, 5, 10, 15];

const OFFSET_LABELS = new Map([
  [null, 'Aus'], [-15, '15 Minuten vorher'], [-10, '10 Minuten vorher'], [-5, '5 Minuten vorher'],
  [0, 'Pünktlich'], [5, '5 Minuten danach'], [10, '10 Minuten danach'], [15, '15 Minuten danach'],
]);

const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const isClock = (value) => typeof value === 'string' && parseTime(value) !== null;
const isPause = (value) => Number.isInteger(value) && value >= 0;

/** `null` bleibt `null`, ein Wert der Liste bleibt, alles andere wird 0.
 *  @returns {number | null} */
export function normalizeCheckinOffset(value) {
  if (value === null) return null;
  return typeof value === 'number' && CHECKIN_OFFSETS.includes(value) ? value : 0;
}

/** Die Auswahl der Abstände: Wert als Text (`'off'`, `'-15'` … `'15'`) und Beschriftung. */
export function checkinOffsetOptions() {
  return CHECKIN_OFFSETS.map((offset) => ({ value: offset === null ? 'off' : String(offset), label: String(OFFSET_LABELS.get(offset)) }));
}

/** Umkehrung von `checkinOffsetOptions`; Unbekanntes wird 0.
 *  @param {string} value
 *  @returns {number | null} */
export function offsetFromOption(value) {
  return value === 'off' ? null : normalizeCheckinOffset(Number(value));
}

const optionOf = (offset) => (offset === null ? 'off' : String(offset));

/** Die Einstellungen aus der Meta, bereinigt.
 *  @param {Record<string, any>} meta */
export function checkinSettings(meta) {
  return {
    enabled: meta.checkin_enabled === true,
    remindIn: normalizeCheckinOffset(meta.checkin_remind_in === undefined ? 0 : meta.checkin_remind_in),
    remindOut: normalizeCheckinOffset(meta.checkin_remind_out === undefined ? 0 : meta.checkin_remind_out),
    offCategories: Array.isArray(meta.checkin_off_categories)
      ? /** @type {string[]} */ (meta.checkin_off_categories.filter((name) => typeof name === 'string')) : [],
  };
}

/** Ob für die Kategorie ein Check-in angeboten wird: Feature an, Kategorie nicht leer und nicht ausgeschaltet.
 *  @param {{ enabled: boolean, offCategories: string[] }} settings
 *  @param {unknown} kategorie */
export function categoryChecksIn(settings, kategorie) {
  const name = typeof kategorie === 'string' ? kategorie.trim() : '';
  return settings.enabled && name !== '' && !settings.offCategories.includes(name);
}

/** Die Schicht aus gespeicherten Daten oder `null`, wenn irgendetwas nicht stimmt.
 *  @param {any} raw
 *  @returns {Shift | null} */
export function cleanShift(raw) {
  if (!isObject(raw) || !isObject(raw.slot)) return null;
  const { slot } = raw;
  if (!isIsoDate(raw.date) || !isClock(raw.started) || !isPause(raw.pause)) return null;
  if (!isClock(slot.start) || !isClock(slot.end) || typeof slot.kategorie !== 'string' || !isPause(slot.pause)) return null;
  return {
    date: raw.date,
    slot: { start: slot.start, end: slot.end, kategorie: slot.kategorie, pause: slot.pause },
    started: raw.started,
    pause: raw.pause,
  };
}

/** Die Pause einer Schicht: die geplante, wenn sie > 0 ist, sonst die der Kategorie aus den Standardzeiten
 *  (nicht die globale, anders als `suggestedRow`), ohne Standardzeiten 0.
 *  @param {{ kategorie?: string, pause?: number }} slot
 *  @param {any} defaults
 *  @param {string} date */
export function shiftPause(slot, defaults, date) {
  const planned = slot.pause;
  if (typeof planned === 'number' && Number.isInteger(planned) && planned > 0) return planned;
  if (!defaults) return 0;
  const { pause } = resolveSlotDefaults(defaults, slot.kategorie ?? '', weekdayKey(date));
  return Number.isInteger(pause) && pause > 0 ? pause : 0;
}

/** @param {{ date: string, slot: any, started: string, defaults: any }} input
 *  @returns {Shift} */
export function buildShift({ date, slot, started, defaults }) {
  const planned = { start: slot.start, end: slot.end, kategorie: slot.kategorie ?? '', pause: Number.isInteger(slot.pause) ? slot.pause : 0 };
  return { date, slot: planned, started, pause: shiftPause(planned, defaults, date) };
}

const sameSlot = (a, b) => a.kategorie === b.kategorie && a.start === b.start && a.end === b.end;

/** Die Slots eines Tages; ein Tombstone zählt als leer. */
function liveSlots(day) {
  return day && !day.deleted && Array.isArray(day.slots) ? day.slots : [];
}

/** Position in `reservationSlots` des offenen Slots, für den die Schicht an `date` steht (gleiche Kategorie, Beginn und
 *  Ende), sonst -1. Eine Schicht steht nur an ihrem eigenen Tag für einen Slot.
 *  @param {any[]} reservationSlots
 *  @param {any[]} actualSlots
 *  @param {Shift | null} shift
 *  @param {string} date */
export function shiftStandsFor(reservationSlots, actualSlots, shift, date) {
  if (!shift || shift.date !== date) return -1;
  const open = openReservationSlots(reservationSlots, actualSlots, true);
  return reservationSlots.findIndex((slot) => open.includes(slot) && sameSlot(slot, shift.slot));
}

/** Die Reservierung ohne den Slot der Schicht (für die Vorbelegung des Check-outs); ohne Schicht oder an einem
 *  anderen Tag unverändert.
 *  @param {any} reservation
 *  @param {any} day
 *  @param {Shift | null} shift
 *  @param {string} date */
export function withoutShiftSlot(reservation, day, shift, date) {
  if (!reservation) return reservation;
  const index = shiftStandsFor(reservation.slots, liveSlots(day), shift, date);
  if (index < 0) return reservation;
  return { ...reservation, slots: reservation.slots.filter((_slot, i) => i !== index) };
}

function liveSickDay(meta, date) {
  if (meta.sick_capable !== true || !isObject(meta.sick) || !Object.hasOwn(meta.sick, date)) return false;
  const record = meta.sick[date];
  return isObject(record) && record.deleted === false;
}

/** Die Slots, die heute eincheckbar sind. `index` ist die Position in `reservation.slots` (wie in der Plan-Id).
 *  @param {{ date: string, today: string, meta: Record<string, any>, reservation: any, day: any }} input
 *  @returns {{ index: number, slot: any, text: string, state: 'ready' | 'blocked' }[]} */
export function checkinRows({ date, today, meta, reservation, day }) {
  const settings = checkinSettings(meta);
  if (!settings.enabled || meta.reservations_enabled !== true || date !== today || liveSickDay(meta, date)) return [];
  if (!reservation || reservation.deleted || !Array.isArray(reservation.slots) || reservation.slots.length === 0) return [];
  const actual = liveSlots(day);
  const shift = cleanShift(meta.checkin_shift);
  const running = shiftStandsFor(reservation.slots, actual, shift, date);
  const open = openReservationSlots(reservation.slots, actual, true);
  /** @type {{ index: number, slot: any, text: string, state: 'ready' | 'blocked' }[]} */
  const rows = [];
  reservation.slots.forEach((slot, index) => {
    if (!open.includes(slot) || index === running || !categoryChecksIn(settings, slot.kategorie)) return;
    rows.push({ index, slot, text: slotText(slot), state: shift ? 'blocked' : 'ready' });
  });
  return rows;
}

/** Die Zeile zu einem Slot (Beginn und Ende), z. B. aus einer Klick-Adresse.
 *  @param {{ slot: { start: string, end: string } }[]} rows
 *  @param {{ start: string, end: string }} wanted */
export function findCheckinRow(rows, { start, end }) {
  return rows.find((row) => row.slot.start === start && row.slot.end === end) ?? null;
}

const shiftLabel = (/** @type {Shift} */ shift) => `seit ${shift.started}${shift.slot.kategorie ? ` · ${shift.slot.kategorie}` : ''}`;

/** @param {Shift} shift */
export function runningWeekText(shift) {
  return `● läuft ${shiftLabel(shift)}`;
}

/** @param {Shift} shift */
export function runningHint(shift) {
  return `Läuft ${shiftLabel(shift)}`;
}

/** Ob der Check-out-Dialog das Notizfeld zeigt: der Desktop kennt Notizen, und der Tag trägt keine, die das Handy
 *  nicht kennt (kein lebender Slot oder bekannte Notizen).
 *  @param {Record<string, any>} meta
 *  @param {any} day */
export function checkoutNotes(meta, day) {
  return meta.slot_notes === true && (liveSlots(day).length === 0 || day.notes_known === true);
}

/** Das Modell des Check-out-Dialogs. Heute endet die Schicht jetzt (auf 5 Minuten gerundet), an einem früheren Tag
 *  zum geplanten Ende. `lock` bildet der Aufrufer mit `editLock`.
 *  @param {{ shift: Shift, meta: Record<string, any>, day: any, today: string, nowTime: string, lock: any }} input */
export function checkoutModel({ shift, meta, day, today, nowTime, lock }) {
  return {
    title: 'Check-out',
    start: shift.started,
    end: shift.date === today ? snapTime(nowTime) : shift.slot.end,
    pause: String(shift.pause),
    kategorie: shift.slot.kategorie,
    notes: checkoutNotes(meta, day),
    lock,
  };
}

/** @param {{ shift: { slot: any }, nowTime: string }} input */
export function checkinPromptModel({ shift, nowTime }) {
  return { title: 'Check-in', start: snapTime(nowTime), slotText: slotText(shift.slot) };
}

/** Der Hinweis auf eine Schicht eines früheren Tages, deren Check-out fehlt, sonst `null`.
 *  @param {{ shift: Shift, today: string }} input */
export function forgottenCheckout({ shift, today }) {
  if (shift.date >= today) return null;
  const weekday = WEEKDAYS[['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].indexOf(weekdayKey(shift.date))];
  return { date: shift.date, text: `Check-out vom ${weekday} ${formatDateDe(shift.date).slice(0, 6)} fehlt` };
}

/** Erinnerungen brauchen Push: das Feature ist an, ein Abstand gesetzt, und Push läuft nicht.
 *  @param {{ enabled: boolean, remindIn: number | null, remindOut: number | null }} settings
 *  @param {string} pushState */
export function remindersNeedPush(settings, pushState) {
  return settings.enabled && (settings.remindIn !== null || settings.remindOut !== null) && pushState !== 'on';
}

/** Die Zeile in der Übersicht der Einstellungen.
 *  @param {{ meta: Record<string, any>, pushState: string }} input
 *  @returns {{ status: string, attention: null | 'info' }} */
export function checkinStatus({ meta, pushState }) {
  const settings = checkinSettings(meta);
  const attention = remindersNeedPush(settings, pushState) ? 'info' : null;
  if (!settings.enabled) return { status: 'Aus', attention };
  const names = Array.isArray(meta.categories) ? meta.categories : [];
  const on = names.filter((name) => categoryChecksIn(settings, name)).length;
  return { status: on === names.length ? 'An · alle Kategorien' : `An · ${on} von ${names.length} Kategorien`, attention };
}

/** @param {{ meta: Record<string, any>, pushState: string }} input */
export function checkinPageModel({ meta, pushState }) {
  const settings = checkinSettings(meta);
  const names = Array.isArray(meta.categories) ? meta.categories : [];
  return {
    enabled: settings.enabled,
    remindIn: optionOf(settings.remindIn),
    remindOut: optionOf(settings.remindOut),
    options: checkinOffsetOptions(),
    needsPush: remindersNeedPush(settings, pushState),
    categories: names.map((name) => ({ name, on: !settings.offCategories.includes(String(name).trim()) })),
  };
}

/** Was der Erinnerungsplan von den Einstellungen braucht. Die laufende Schicht wird bereinigt gelesen.
 *  @param {Record<string, any>} meta */
export function checkinPlanInput(meta) {
  const { enabled, remindIn, remindOut, offCategories } = checkinSettings(meta);
  return { enabled, remindIn, remindOut, offCategories, shift: cleanShift(meta.checkin_shift) };
}
