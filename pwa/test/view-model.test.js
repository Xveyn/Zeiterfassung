// pwa/test/view-model.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  categoriesModel, categoryRemovalText, categoryRenameHint, retentionLabel,
  WEEKDAYS, dayTitle, normalizeNoteDisplay, categoryDisplay, categoryLabel, categoryOptions, conflictsModel, dayChanged, editLock, reservationLock, editorRows, focusKeyToRestore, hintKey, hintsModel, desktopHint, localTime, nextRow, olderModel, pickCategory, rowsToSlots, slotText,
  otherTabWarning, reachedAfterSyncError, saveEditorTabs, unpairDialogModel, statusModel, localDateDe, validateRows, weekModel, windowRow, reservationRows, reservationRowsToSlots, validateReservationRows,
} from '../view-model.js';
import { SyncError } from '../sync.js';
import { formatMinutes } from '../minutes.js';

const SLOT = { start: '08:00', end: '12:00', pause: 0, kategorie: 'Projekt' };
const days = (map) => (date) => map[date] ?? null;
const live = (slots, over = {}) => ({ slots, deleted: false, dirty: false, error: null, modified_at: 'x', ...over });

// --- Titel des Tages-Editors ---------------------------------------------------------------------

test('the editor title names the weekday next to the German date', () => {
  assert.equal(dayTitle('2026-11-02'), 'Mo, 02.11.2026');
  assert.equal(dayTitle('2026-11-04'), 'Mi, 04.11.2026');
  assert.equal(dayTitle('2026-11-08'), 'So, 08.11.2026');
  assert.equal(dayTitle('2024-02-29'), 'Do, 29.02.2024');          // Schaltjahr
});

test('the editor title agrees with the weekday of the week list for every day of a week', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-11-04', today: '2026-11-04' });
  for (const day of week.days) assert.equal(dayTitle(day.date), `${day.weekday}, ${day.label}`);
});

test('the editor title falls back to the plain text for something that is no ISO date', () => {
  assert.equal(dayTitle('kaputt'), 'kaputt');
  assert.equal(dayTitle(''), '');
});

// --- Woche -----------------------------------------------------------------------------------------

test('a slot reads start–end, pause and category', () => {
  assert.equal(slotText(SLOT), '08:00–12:00 · Projekt');
  assert.equal(slotText({ start: '08:00', end: '16:30', pause: 30, kategorie: '' }), '08:00–16:30 · 30 min Pause');
  assert.equal(slotText({ start: '08:00', end: '12:00', pause: 15, kategorie: 'A' }), '08:00–12:00 · 15 min Pause · A');
  assert.equal(slotText({ start: '08:00', end: '12:00', pause: 'x', kategorie: 5 }), '08:00–12:00');
});

test('the week model lists Monday to Sunday with German dates and the ISO week', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08' });
  assert.equal(week.title, 'KW 41');
  assert.equal(week.range, '05.10.–11.10.2026');
  assert.equal(week.anchor, '2026-10-05');
  assert.equal(week.isCurrent, true);
  assert.deepEqual(week.days.map((d) => d.weekday), WEEKDAYS);
  assert.deepEqual(week.days.map((d) => d.date), [
    '2026-10-05', '2026-10-06', '2026-10-07', '2026-10-08', '2026-10-09', '2026-10-10', '2026-10-11']);
  assert.equal(week.days[3].isToday, true);
  assert.deepEqual(week.days.map((d) => d.isWeekend), [false, false, false, false, false, true, true]);
  assert.equal(week.days[3].label, '08.10.2026');
});

test('a week that does not contain today is not current', () => {
  assert.equal(weekModel({ getDay: days({}), anchor: '2026-09-30', today: '2026-10-08' }).isCurrent, false);
});

test('sums are whole minutes per day and for the week', () => {
  const getDay = days({
    '2026-10-05': live([{ start: '08:00', end: '10:20', pause: 0, kategorie: '' }, { start: '10:30', end: '12:07', pause: 0, kategorie: '' }]),
    '2026-10-06': live([{ start: '09:00', end: '17:30', pause: 30, kategorie: '' }]),
  });
  const week = weekModel({ getDay, anchor: '2026-10-05', today: '2026-10-08' });
  assert.equal(week.days[0].minutes, 140 + 97);
  assert.equal(week.days[0].minutesLabel, '3:57');
  assert.equal(week.days[1].minutesLabel, '8:00');
  assert.equal(week.totalMinutes, 237 + 480);
  assert.equal(week.totalLabel, '11:57');
  assert.equal(week.days[2].minutesLabel, '');
});

test('day states: empty, filled; a cleared day looks empty; flags for pending, error and conflict', () => {
  const getDay = days({
    '2026-10-05': live([SLOT], { dirty: true }),
    '2026-10-06': live([], { deleted: true }),
    '2026-10-07': live([SLOT], { error: 'abgelehnt' }),
  });
  const week = weekModel({ getDay, anchor: '2026-10-05', today: '2026-10-08', conflictDates: ['2026-10-07'] });
  assert.deepEqual(week.days.slice(0, 4).map((d) => d.state), ['filled', 'empty', 'filled', 'empty']);
  assert.equal(week.days[0].dirty, true);
  assert.equal(week.days[1].minutes, 0);
  assert.equal(week.days[2].error, 'abgelehnt');
  assert.equal(week.days[2].conflict, true);
  assert.equal(week.days[0].conflict, false);
});

test('days after tomorrow are marked as beyond the window', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08' });
  assert.deepEqual(week.days.map((d) => d.beyondWindow), [false, false, false, false, false, true, true]);
});

test('with a forward window the days inside it are shown like any other day (#265)', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08', aheadDays: 14 });
  assert.deepEqual(week.days.map((d) => d.beyondWindow), [false, false, false, false, false, false, false]);
  assert.deepEqual(week.days.map((d) => d.outsideWindow), [false, false, false, false, false, false, false]);
  const far = weekModel({ getDay: days({}), anchor: '2026-10-19', today: '2026-10-08', aheadDays: 14 });
  assert.deepEqual(far.days.map((d) => d.beyondWindow), [false, false, false, false, true, true, true]);   // ab 23.10.
  assert.deepEqual(far.days.map((d) => d.outsideWindow), [false, false, false, false, true, true, true]);
});

test('the sum ignores broken stored slots instead of throwing', () => {
  const getDay = days({ '2026-10-05': live([{ start: 'x', end: null, pause: 'a' }, SLOT]) });
  assert.equal(weekModel({ getDay, anchor: '2026-10-05', today: '2026-10-05' }).totalMinutes, 240);
});

// --- Status ----------------------------------------------------------------------------------------

test('the local time is shown in the given zone', () => {
  assert.equal(localTime('2026-10-08T12:34:56Z', 'UTC'), '12:34');
  assert.equal(localTime('2026-10-08T12:34:56Z', 'Europe/Berlin'), '14:34');
  assert.equal(localTime('kaputt', 'UTC'), '');
});

test('the status line says online, pending changes and the last sync', () => {
  const status = statusModel({ paired: true, online: true, syncing: false, pending: 3,
    lastSyncAt: '2026-10-08T12:34:00Z', timeZone: 'UTC', now: Date.parse('2026-10-08T15:00:00Z') });
  assert.equal(status.connection, 'Online');
  assert.equal(status.pendingText, '3 Änderungen nicht übertragen');
  assert.equal(status.lastText, 'zuletzt abgeglichen um 12:34');
  assert.equal(status.canSync, true);
});

test('status line variants', () => {
  const base = { paired: true, online: true, syncing: false, pending: 0, lastSyncAt: '', timeZone: 'UTC' };
  assert.equal(statusModel({ ...base, pending: 1 }).pendingText, '1 Änderung nicht übertragen');
  assert.equal(statusModel(base).pendingText, '');
  assert.equal(statusModel(base).lastText, 'noch nicht abgeglichen');
  assert.equal(statusModel({ ...base, online: false }).connection, 'Offline');
  assert.equal(statusModel({ ...base, syncing: true }).connection, 'Gleiche ab …');
  assert.equal(statusModel({ ...base, syncing: true }).canSync, false);
  assert.equal(statusModel({ ...base, paired: false }).connection, 'Nicht gekoppelt');
  assert.equal(statusModel({ ...base, paired: false }).canSync, false);
});

// --- Zeitpunkte in Ortszeit (#534) ----------------------------------------------------------------

test('timestamps read like on the desktop: no zone is UTC, space or T, offsets with or without colon', () => {
  assert.equal(localTime('2026-10-08T12:34:56', 'Europe/Berlin'), '14:34');
  assert.equal(localTime('2026-10-08 12:34:56', 'Europe/Berlin'), '14:34');
  assert.equal(localTime('2026-10-08T12:34:56z', 'Europe/Berlin'), '14:34');
  assert.equal(localTime('2026-10-08T13:34:56+0100', 'UTC'), '12:34');
  assert.equal(localTime('2026-10-08T13:34:56+01', 'UTC'), '12:34');
  assert.equal(localTime('2026-10-08T13:34:56.250+01:00', 'UTC'), '12:34');
  assert.equal(localTime('2026-10-08T18:04:56+05:30', 'UTC'), '12:34');
  assert.equal(localTime('2026-10-08T13:35:56+0101', 'UTC'), '12:34');
  assert.equal(localTime('Thu, 08 Oct 2026 12:34:56 GMT', 'UTC'), '');
});

test('the local date of a timestamp follows the zone; a calendar day is never shifted', () => {
  assert.equal(localDateDe('2026-12-25T23:30:00Z', 'Europe/Berlin'), '26.12.2026');
  assert.equal(localDateDe('2026-12-25T23:30:00Z', 'UTC'), '25.12.2026');
  assert.equal(localDateDe('2026-12-26T05:00:00Z', 'America/Los_Angeles'), '25.12.2026');
  assert.equal(localDateDe('2026-12-25', 'America/Los_Angeles'), '25.12.2026');
  assert.equal(localDateDe('1999-12-31', 'America/Los_Angeles'), '1999-12-31');   // Kalendertag, auch außerhalb 2000–2100
  assert.equal(localDateDe('kaputt', 'UTC'), '');
  assert.equal(localDateDe('', 'UTC'), '');
});

test('the last sync names the day when it was not today, in the local zone', () => {
  const base = { paired: true, online: true, syncing: false, pending: 0, timeZone: 'Europe/Berlin' };
  const now = Date.parse('2026-10-08T10:00:00Z');                          // 12:00 in Berlin
  assert.equal(statusModel({ ...base, now, lastSyncAt: '2026-10-07T22:30:00Z' }).lastText,
    'zuletzt abgeglichen um 00:30');                                        // nach Mitternacht: heute
  // Kurz: die Statusleiste bricht bei 280 px sonst um und verdeckt Inhalt.
  assert.equal(statusModel({ ...base, now, lastSyncAt: '2026-10-07T21:30:00Z' }).lastText, 'zuletzt am 07.10., 23:30');
  assert.equal(statusModel({ ...base, now, lastSyncAt: '2025-12-31T10:00:00Z' }).lastText, 'zuletzt am 31.12.2025, 11:00');
  assert.equal(connectionSummary({ online: true, desktopName: 'D', lastSyncAt: '2026-10-07T21:30:00Z', tokenUntil: '',
    timeZone: 'Europe/Berlin', now }).detail, 'zuletzt am 07.10., 23:30');
});

test('a conflict version shows date and time in the same zone', () => {
  const [model] = conflictsModel([{ id: 'c', date: '2026-11-26', versions: [
    { device: 'a', modified_at: '2026-11-25T23:30:00Z', slots: [] }] }], 'Europe/Berlin');
  assert.equal(model.versions[0].when, '26.11.2026 00:30');
});

// --- Hinweise --------------------------------------------------------------------------------------

const none = { lastError: null, excluded: false, skewMs: 0, persistent: true, updateReady: false, conflictCount: 0, errorDays: 0 };

test('no hints when everything is fine', () => {
  assert.deepEqual(hintsModel(none), []);
});

test('each situation gets its hint and way out', () => {
  const ids = (over) => hintsModel({ ...none, ...over }).map((hint) => hint.id);
  assert.deepEqual(ids({ lastError: new SyncError({ kind: 'offline' }) }), ['error']);
  assert.deepEqual(ids({ excluded: true }), ['excluded']);
  assert.deepEqual(ids({ skewMs: 180000 }), ['skew']);
  assert.deepEqual(ids({ skewMs: -180000 }), ['skew']);
  assert.deepEqual(ids({ skewMs: 60000 }), []);
  assert.deepEqual(ids({ skewMs: 119999 }), []);
  assert.deepEqual(ids({ skewMs: 120000 }), ['skew']);
  assert.deepEqual(ids({ persistent: false }), ['storage']);
  assert.deepEqual(ids({ persistent: null }), []);                  // noch nicht gefragt
  assert.deepEqual(ids({ updateReady: true }), ['update']);
  assert.deepEqual(ids({ conflictCount: 2 }), ['conflicts']);
  assert.deepEqual(ids({ errorDays: 1 }), ['rejected']);
});

test('hint texts and actions', () => {
  const find = (over, id) => hintsModel({ ...none, ...over }).find((hint) => hint.id === id);
  assert.equal(find({ lastError: new SyncError({ kind: 'repair', code: 'token_expired' }) }, 'error').action, 'pair');
  assert.equal(find({ lastError: new SyncError({ kind: 'offline' }) }, 'error').action, 'rescan');
  assert.match(find({ excluded: true }, 'excluded').text, /Am Desktop gelöschte Einträge bleiben gelöscht/);
  assert.match(find({ skewMs: 180000 }, 'skew').text, /3 Minuten/);
  assert.match(find({ persistent: false }, 'storage').text, /dauerhaft/);
  assert.equal(find({ updateReady: true }, 'update').action, 'reload');
  assert.equal(find({ conflictCount: 1 }, 'conflicts').text, '1 Konflikt: am Desktop lösen.');
  assert.equal(find({ conflictCount: 3 }, 'conflicts').text, '3 Konflikte: am Desktop lösen.');
  assert.equal(find({ conflictCount: 3 }, 'conflicts').action, 'conflicts');
  assert.equal(find({ errorDays: 2 }, 'rejected').text, '2 Tage wurden vom Desktop abgelehnt — bitte prüfen.');
});

test('an error hint comes first', () => {
  const hints = hintsModel({ ...none, lastError: new SyncError({ kind: 'offline' }), conflictCount: 1, updateReady: true });
  assert.equal(hints[0].id, 'error');
});

// --- Konflikte -------------------------------------------------------------------------------------

test('a conflict shows both versions read-only with names, times and sums', () => {
  const conflicts = [{ id: 'c1', date: '2026-10-05', versions: [
    { device: '6f1c2b9e-3d4a-4b5c', name: 'Pixel von Sven', modified_at: '2026-10-07T18:30:00Z', slots: [SLOT] },
    { device: 'DESKTOP-ABCDEF', name: '', modified_at: '2026-10-07T20:00:00Z',
      slots: [{ start: '09:00', end: '13:00', pause: 0, kategorie: '' }] },
  ] }];
  const [model] = conflictsModel(conflicts, 'UTC');
  assert.equal(model.id, 'c1');
  assert.equal(model.dateLabel, '05.10.2026');
  assert.equal(model.versions[0].who, 'Pixel von Sven');
  assert.equal(model.versions[1].who, 'DESKTOP-');                  // ohne Namen: gekürzte ID
  assert.equal(model.versions[0].when, '07.10.2026 18:30');
  assert.deepEqual(model.versions[0].slots, [{ text: '08:00–12:00 · Projekt', note: '' }]);
  assert.equal(model.versions[0].minutesLabel, '4:00');
});

test('a conflict with a deleted version says so', () => {
  const [model] = conflictsModel([{ id: 'c', date: '2026-10-05', versions: [
    { device: 'A', name: 'A', modified_at: '2026-10-07T18:30:00Z', slots: [] }] }], 'UTC');
  assert.deepEqual(model.versions[0].slots, []);
  assert.equal(model.versions[0].minutesLabel, '0:00');
});

test('conflicts are sorted by date and junk is skipped', () => {
  const models = conflictsModel([
    { id: 'b', date: '2026-10-06', versions: [] }, null, 'x', { id: 'a', date: '2026-10-05', versions: 'x' },
  ], 'UTC');
  assert.deepEqual(models.map((m) => m.id), ['a', 'b']);
});

// --- Editor ----------------------------------------------------------------------------------------

const plain = ({ start, end, pause, kategorie }) => ({ start, end, pause, kategorie });

test('the editor starts from the stored slots or from one blank row', () => {
  assert.deepEqual(editorRows(null).map(plain), [{ start: '', end: '', pause: '0', kategorie: '' }]);
  assert.deepEqual(editorRows(live([], { deleted: true })).map(plain), [{ start: '', end: '', pause: '0', kategorie: '' }]);
  assert.deepEqual(editorRows(live([{ start: '08:00', end: '12:00', pause: 15, kategorie: 'A' }])),
    [{ start: '08:00', end: '12:00', pause: '15', kategorie: 'A', notiz: '' }]);
});

test('a new row continues after the previous one', () => {
  assert.deepEqual(plain(nextRow({ start: '08:00', end: '12:00', pause: '0', kategorie: 'A' })),
    { start: '12:00', end: '', pause: '0', kategorie: 'A' });
  assert.deepEqual(plain(nextRow({ start: '08:00', end: '', pause: '0', kategorie: '' })),
    { start: '', end: '', pause: '0', kategorie: '' });
});

test('rows become wire slots; blank rows are dropped', () => {
  const rows = [
    { start: '08:00', end: '12:00', pause: '15', kategorie: ' Projekt ' },
    { start: '', end: '', pause: '0', kategorie: '' },
    { start: '13:00', end: '17:00', pause: '', kategorie: '' },
  ];
  assert.deepEqual(rowsToSlots(rows), [
    { start: '08:00', end: '12:00', pause: 15, kategorie: ' Projekt ' },
    { start: '13:00', end: '17:00', pause: 0, kategorie: '' },
  ]);
});

test('validation uses the same rules as the server and speaks German', () => {
  const ok = [{ start: '08:00', end: '12:00', pause: '0', kategorie: 'A' }];
  assert.deepEqual(validateRows(ok), { ok: true, message: '' });
  assert.equal(validateRows([{ start: '', end: '', pause: '0', kategorie: '' }]).ok, false);
  assert.match(validateRows([{ start: '', end: '', pause: '0', kategorie: '' }]).message, /Mindestens ein Slot/);
  assert.equal(validateRows([{ ...ok[0], end: '07:00' }]).message, 'Endzeit muss nach Startzeit liegen');
  assert.equal(validateRows([{ ...ok[0], start: '' }]).message, 'Startzeit ungültig (Format: HH:MM)');
  assert.equal(validateRows([{ ...ok[0], pause: '1.5' }]).ok, false);
  assert.equal(validateRows([{ ...ok[0], pause: 'abc' }]).ok, false);
  assert.equal(validateRows([{ ...ok[0], pause: '240' }]).ok, false);
  assert.equal(validateRows([ok[0], { start: '11:00', end: '13:00', pause: '0', kategorie: '' }]).message,
    'Zeitslots dürfen sich zeitlich nicht überlappen.');
  assert.equal(validateRows([{ ...ok[0], kategorie: 'x'.repeat(101) }]).ok, false);
});

test('days outside the read window are marked, because saving there can replace desktop entries', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-07-06', today: '2026-10-08', windowDays: 90 });
  // Fenster: ab 2026-07-10 (heute − 90)
  assert.deepEqual(week.days.map((d) => d.outsideWindow), [true, true, true, true, false, false, false]);
  const current = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08', windowDays: 90 });
  assert.deepEqual(current.days.map((d) => d.outsideWindow), [false, false, false, false, false, true, true]);
});

test('without a known window nothing is marked before it', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-01-05', today: '2026-10-08' });
  assert.equal(week.days.every((d) => d.outsideWindow === false), true);
});

// --- Kategorie-Auswahl -----------------------------------------------------------------------------

test('category options keep the server order and mark the current one', () => {
  assert.deepEqual(categoryOptions(['A', 'B'], 'B'), [{ name: 'A', active: false }, { name: 'B', active: true }]);
  assert.deepEqual(categoryOptions(['A', 'B'], ''), [{ name: 'A', active: false }, { name: 'B', active: false }]);
  assert.deepEqual(categoryOptions([], ''), []);
});

test('a current category the server does not list is appended, not lost', () => {
  assert.deepEqual(categoryOptions(['A'], 'Frei'), [{ name: 'A', active: false }, { name: 'Frei', active: true }]);
  assert.deepEqual(categoryOptions(['A'], 'a'), [{ name: 'A', active: false }, { name: 'a', active: true }]);
  assert.deepEqual(categoryOptions([], 'Frei'), [{ name: 'Frei', active: true }]);
});

test('the category button label names the category or invites to choose one', () => {
  assert.equal(categoryLabel('Projekt'), 'Projekt');
  assert.equal(categoryLabel(''), 'Wählen');
  assert.equal(categoryLabel(undefined), 'Wählen');
});

// --- Tag seit dem Öffnen des Editors geändert? ---------------------------------------------------------

test('a day is unchanged when nothing about its content differs', () => {
  assert.equal(dayChanged(null, null), false);
  assert.equal(dayChanged(live([SLOT]), live([SLOT])), false);
});

test('a pending flag turning off after an acknowledged sync is not a change', () => {
  assert.equal(dayChanged(live([SLOT], { dirty: true }), live([SLOT], { dirty: false })), false);
});

test('a newer modified_at, different slots or a deletion count as changed', () => {
  assert.equal(dayChanged(live([SLOT]), live([SLOT], { modified_at: 'y' })), true);
  assert.equal(dayChanged(live([SLOT]), live([{ ...SLOT, end: '13:00' }])), true);
  assert.equal(dayChanged(live([SLOT]), live([SLOT], { deleted: true })), true);
});

test('a day that appeared or vanished since opening counts as changed', () => {
  assert.equal(dayChanged(null, live([SLOT])), true);
  assert.equal(dayChanged(live([SLOT]), null), true);
});

// --- Hinweise: Identität -------------------------------------------------------------------------------

test('a hint keeps its key while id, text and action stay the same', () => {
  const hint = { id: 'error', kind: 'error', text: 'Offline', action: 'retry' };
  assert.equal(hintKey(hint), hintKey({ ...hint }));
  assert.notEqual(hintKey(hint), hintKey({ ...hint, text: 'Server nicht erreichbar' }));
  assert.notEqual(hintKey(hint), hintKey({ ...hint, action: null }));
  assert.notEqual(hintKey(hint), hintKey({ ...hint, id: 'other' }));
});

// --- Fokus über Renders hinweg -------------------------------------------------------------------------

test('focus inside the app is restored by its key', () => {
  assert.equal(focusKeyToRestore({ activeKey: 'sync', inRoot: true, isBody: false, last: 'x' }), 'sync');
});

test('focus lost to the body (element disabled or removed) falls back to the last key', () => {
  assert.equal(focusKeyToRestore({ activeKey: null, inRoot: false, isBody: true, last: 'sync' }), 'sync');
  assert.equal(focusKeyToRestore({ activeKey: null, inRoot: false, isBody: true, last: null }), null);
});

test('focus in a dialog or elsewhere is left alone and forgets the last key', () => {
  assert.equal(focusKeyToRestore({ activeKey: null, inRoot: false, isBody: false, last: 'sync' }), null);
  assert.equal(focusKeyToRestore({ activeKey: null, inRoot: true, isBody: false, last: 'sync' }), null);
});

// --- Vorbelegung (#288) --------------------------------------------------------------------------

const DEFAULTS = {
  pause: 30,
  weekdays: { mon: { start: '08:00', end: '16:00' }, fri: { start: '08:00', end: '13:00' } },
  category_times: { Büro: { start: '09:00', end: '17:00', pause: 45 } },
};

test('a new day starts with the weekday defaults', () => {
  const [row] = editorRows(null, DEFAULTS, 'fri');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause, kategorie: row.kategorie },
    { start: '08:00', end: '13:00', pause: '30', kategorie: '' });
});

test('without defaults (older desktop) a new day stays blank as before', () => {
  const [row] = editorRows(null, null, 'mon');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause }, { start: '', end: '', pause: '0' });
  assert.deepEqual(editorRows(null)[0].start, '');
});

test('a deleted or empty day is prefilled like a new one', () => {
  assert.equal(editorRows({ deleted: true, slots: [] }, DEFAULTS, 'mon')[0].end, '16:00');
  assert.equal(editorRows({ deleted: false, slots: [] }, DEFAULTS, 'mon')[0].end, '16:00');
});

test('saved slots are shown as they are', () => {
  const [row] = editorRows(live([SLOT]), DEFAULTS, 'mon');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause }, { start: '08:00', end: '12:00', pause: '0' });
});

test('picking a category fills the fields that are still untouched', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon');
  pickCategory(row, 'Büro', DEFAULTS, 'mon');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause, kategorie: row.kategorie },
    { start: '09:00', end: '17:00', pause: '45', kategorie: 'Büro' });
});

test('picking a category keeps fields the user already changed', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon');
  row.start = '07:30';
  pickCategory(row, 'Büro', DEFAULTS, 'mon');
  assert.equal(row.start, '07:30');
  assert.equal(row.end, '17:00');
});

test('a second pick applies again as long as the fields stayed on the applied values', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon');
  pickCategory(row, 'Büro', DEFAULTS, 'mon');
  pickCategory(row, '', DEFAULTS, 'mon');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause, kategorie: row.kategorie },
    { start: '08:00', end: '16:00', pause: '30', kategorie: '' });
});

test('a saved slot keeps its times when the category changes', () => {
  const [row] = editorRows(live([SLOT]), DEFAULTS, 'mon');
  pickCategory(row, 'Büro', DEFAULTS, 'mon');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause, kategorie: row.kategorie },
    { start: '08:00', end: '12:00', pause: '0', kategorie: 'Büro' });
});

test('picking a category without defaults only sets the name', () => {
  const [row] = editorRows(null, null, 'mon');
  pickCategory(row, 'Büro', null, 'mon');
  assert.deepEqual({ start: row.start, end: row.end, pause: row.pause, kategorie: row.kategorie },
    { start: '', end: '', pause: '0', kategorie: 'Büro' });
});

test('an added slot keeps the previous end as start and only takes end and pause from the category', () => {
  const next = nextRow({ start: '08:00', end: '12:00', pause: '0', kategorie: '' });
  assert.deepEqual({ start: next.start, end: next.end, pause: next.pause }, { start: '12:00', end: '', pause: '0' });
  pickCategory(next, 'Büro', DEFAULTS, 'mon');
  assert.deepEqual({ start: next.start, end: next.end, pause: next.pause }, { start: '12:00', end: '17:00', pause: '45' });
});

test('rowsToSlots ignores the bookkeeping of a row', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon');
  assert.deepEqual(Object.keys(rowsToSlots([row])[0]).sort(), ['end', 'kategorie', 'pause', 'start']);
});

// --- Hinweis bei älterem Desktop (#290) ----------------------------------------------------------

test('an old desktop is recognised by the missing desktop info after a sync', () => {
  const synced = { last_pull_at: '2026-10-08T12:00:00Z', desktop: { name: '', version: '', platform: '' }, defaults: null };
  assert.match(desktopHint(synced), /Desktop-App ist älter/);
  assert.equal(desktopHint({ ...synced, desktop: { name: 'PC', version: '1.25.0', platform: 'Linux' } }), '');
});

test('no hint before the first sync (nothing is known yet)', () => {
  assert.equal(desktopHint({ last_pull_at: '', desktop: { name: '', version: '', platform: '' }, defaults: null }), '');
  assert.equal(desktopHint({}), '');
});

// --- Ältere Zeiten (#250) ----------------------------------------------------------------------

test('nothing is shown while the week is inside the window', () => {
  assert.equal(olderModel({ kind: 'none' }), null);
});

test('the load notice names the step and offers the button', () => {
  const model = olderModel({ kind: 'load', wish: 180 });
  assert.match(model.text, /noch nicht geladen/);
  assert.equal(model.action, 'older');
  assert.equal(model.wish, 180);
  assert.match(model.buttonText, /180 Tage/);
});

test('capped, trimmed and old-desktop notices explain instead of offering a dead button', () => {
  const capped = olderModel({ kind: 'capped', days: 180 });
  assert.match(capped.text, /höchstens 180 Tage/);
  assert.match(capped.text, /Einstellungen → Mobil/);
  assert.equal(capped.action, null);
  // Bei 365 (Maximum der Desktop-Einstellung) gibt es nichts mehr einzustellen.
  const atMaximum = olderModel({ kind: 'capped', days: 365 });
  assert.equal(atMaximum.text, 'Mehr als 365 Tage gibt es nur am Desktop.');
  assert.doesNotMatch(atMaximum.text, /Einstellungen/);
  assert.equal(atMaximum.action, null);

  const trimmed = olderModel({ kind: 'trimmed', days: 120 });
  assert.match(trimmed.text, /wegen der Datenmenge nur 120 Tage/);
  assert.equal(trimmed.action, null);

  const old = olderModel({ kind: 'old_desktop' });
  assert.match(old.text, /Desktop-App aktualisieren/);
  assert.equal(old.action, null);
});

test('the connection row reads the window and offers a reset only when it is above the default', () => {
  assert.deepEqual(windowRow({ days: 90, max: 365, wish: 90 }), { text: '90 Tage (Desktop erlaubt bis 365)', canReset: false });
  assert.deepEqual(windowRow({ days: 180, max: 365, wish: 180 }), { text: '180 Tage (Desktop erlaubt bis 365)', canReset: true });
  assert.deepEqual(windowRow({ days: 90, max: null, wish: 90 }), { text: '90 Tage', canReset: false });
  assert.deepEqual(windowRow({ days: 120, max: 365, wish: 365 }),
    { text: '120 Tage (gewünscht 365, Desktop erlaubt bis 365)', canReset: true });
});

test('the connection row names the forward window when the desktop has one (#265)', () => {
  assert.equal(windowRow({ days: 90, max: 365, wish: 90, ahead: 14 }).text, '90 Tage (Desktop erlaubt bis 365), dazu 14 Tage voraus');
  assert.equal(windowRow({ days: 90, max: null, wish: 90, ahead: 14 }).text, '90 Tage, dazu 14 Tage voraus');
  assert.equal(windowRow({ days: 90, max: 365, wish: 90, ahead: null }).text, '90 Tage (Desktop erlaubt bis 365)');
  assert.equal(windowRow({ days: 90, max: 365, wish: 90, ahead: 0 }).text, '90 Tage (Desktop erlaubt bis 365)');
});

test('an unknown maximum asks for a sync first instead of blaming the desktop (#292)', () => {
  const model = olderModel({ kind: 'unknown' });
  assert.match(model.text, /abgleich/i);
  assert.doesNotMatch(model.text, /aktualisieren/);
  assert.equal(model.action, null);
});

// --- Reservierungen ---------------------------------------------------------------------------------

const RES_SLOT = { start: '09:00', end: '12:00', kategorie: 'Projekt' };
const reservations = (map) => (date) => map[date] ?? null;
const reserved = (slots, over = {}) => ({ slots, deleted: false, dirty: false, error: null, modified_at: 'x', ...over });

test('a reservation shows on today and future days when the feature is on, and not in the total', () => {
  const week = weekModel({
    getDay: days({ '2026-10-08': live([SLOT]) }), anchor: '2026-10-08', today: '2026-10-08',
    getReservation: reservations({ '2026-10-09': reserved([RES_SLOT], { dirty: true }) }), reservationsEnabled: true });

  assert.deepEqual(week.days[4].reservation.slots, ['09:00–12:00 · Projekt']);
  assert.equal(week.days[4].reservation.dirty, true);
  assert.equal(week.days[4].minutes, 0);
  assert.equal(week.totalMinutes, week.days[3].minutes);
});

const pendingWeek = (reservationMap, extra = {}) => weekModel({
  getDay: days(extra.days ?? {}), anchor: '2026-10-08', today: '2026-10-08',
  getReservation: reservations(reservationMap), reservationsEnabled: extra.enabled ?? true });

test('the week lists what is still pending from reservations, kept out of the total (#329)', () => {
  const week = pendingWeek({ '2026-10-09': reserved([RES_SLOT]), '2026-10-10': reserved([RES_SLOT, { start: '13:00', end: '14:30' }]) });
  assert.equal(week.pendingMinutes, 3 * 60 + 4.5 * 60);
  assert.equal(week.pendingLabel, '7:30');
  assert.equal(week.totalMinutes, 0);
});

test('nothing pending means no pending figure (#329)', () => {
  assert.equal(pendingWeek({}).pendingMinutes, 0);
  assert.equal(pendingWeek({ '2026-10-09': reserved([RES_SLOT]) }, { enabled: false }).pendingMinutes, 0);
  assert.equal(pendingWeek({ '2026-10-07': reserved([RES_SLOT]) }).pendingMinutes, 0);        // gestern
  assert.equal(pendingWeek({ '2026-10-09': reserved([], { deleted: true }) }).pendingMinutes, 0);
});

test('today only a reservation slot without matching actual time is pending (#329)', () => {
  const afternoon = { start: '13:00', end: '17:00', kategorie: 'Projekt' };
  const reservation = { '2026-10-08': reserved([RES_SLOT, afternoon]) };
  // Vormittag schon erfasst (leicht abweichend): nur der Nachmittag steht noch aus.
  const partly = pendingWeek(reservation, { days: { '2026-10-08': live([{ start: '09:05', end: '11:50', pause: 0, kategorie: 'Projekt' }]) } });
  assert.equal(partly.pendingMinutes, 4 * 60);
  assert.equal(pendingWeek(reservation).pendingMinutes, 7 * 60);
  // An einem künftigen Tag zählt Ist-Zeit nie.
  assert.equal(pendingWeek({ '2026-10-09': reserved([RES_SLOT]) },
    { days: { '2026-10-09': live([SLOT]) } }).pendingMinutes, 3 * 60);
});

test('reservations are hidden when the feature is off or the day is in the past', () => {
  const get = reservations({ '2026-10-07': reserved([RES_SLOT]), '2026-10-09': reserved([RES_SLOT]) });
  const off = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08', getReservation: get, reservationsEnabled: false });
  const on = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08', getReservation: get, reservationsEnabled: true });

  assert.ok(off.days.every((d) => d.reservation === null && d.reservationVisible === false));
  assert.equal(on.days[2].reservation, null);              // gestern: nichts, auch keine vorhandene
  assert.equal(on.days[2].reservationVisible, false);
  assert.notEqual(on.days[4].reservation, null);
  assert.equal(on.days[3].reservationVisible, true);       // heute
});

test('a cleared reservation is not shown', () => {
  const week = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08',
    getReservation: reservations({ '2026-10-09': reserved([], { deleted: true }) }), reservationsEnabled: true });
  assert.equal(week.days[4].reservation, null);
});

const PAUSE_DEFAULTS = { pause: 30, weekdays: { fr: { start: '09:00', end: '17:00' } }, category_times: {} };

test('new reservation rows carry the default pause only with the flag, and nothing is stored without it', () => {
  const on = reservationRows(null, PAUSE_DEFAULTS, 'fr', { pauseEnabled: true });
  assert.equal(on[0].pause, '30');
  assert.deepEqual(reservationRowsToSlots(on, { pauseEnabled: true }),
    [{ start: '09:00', end: '17:00', kategorie: '', pause: 30 }]);
  const off = reservationRows(null, PAUSE_DEFAULTS, 'fr');
  assert.equal(off[0].pause, '0');
  assert.deepEqual(reservationRowsToSlots(off), [{ start: '09:00', end: '17:00', kategorie: '' }]);
  // Auch eine von Hand befüllte Pause geht ohne Flag nie in den Slot.
  assert.deepEqual(Object.keys(reservationRowsToSlots(on)[0]).sort(), ['end', 'kategorie', 'start']);
});

test('saved reservation rows show their slots and a blank new row is dropped', () => {
  const rows = reservationRows(reserved([RES_SLOT]), null, 'mo');
  assert.deepEqual(reservationRowsToSlots(rows), [RES_SLOT]);
  const added = [...rows, { start: '', end: '', pause: '0', kategorie: '' }];
  assert.deepEqual(reservationRowsToSlots(added), [RES_SLOT]);
  assert.equal(validateReservationRows(added).ok, true);
});

test('reservation pause rows: empty and zero become 0, text input never yields NaN', () => {
  const row = (pause) => ({ start: '09:00', end: '12:00', pause, kategorie: '' });
  const pauseOf = (pause) => reservationRowsToSlots([row(pause)], { pauseEnabled: true })[0].pause;
  assert.equal(pauseOf(''), 0);
  assert.equal(pauseOf('0'), 0);
  assert.equal(pauseOf('30'), 30);
  assert.equal(pauseOf('  '), 0);
});

test('an invalid reservation pause errors like the Ist tab instead of becoming 0', () => {
  const rows = (pause) => [{ start: '09:00', end: '12:00', pause, kategorie: '' }];
  for (const pause of ['-30', '12.5', 'abc']) {
    const res = validateReservationRows(rows(pause), { pauseEnabled: true });
    assert.equal(res.ok, false, pause);
    assert.equal(res.message, validateRows(rows(pause)).message, pause);
  }
  assert.equal(validateReservationRows(rows(''), { pauseEnabled: true }).ok, true);
  assert.equal(validateReservationRows(rows('-30')).ok, true);       // ohne Flag zählt die Pause nicht
});

test('a stray pause validates without the flag, and with it must be shorter than the span', () => {
  const rows = [{ start: '09:00', end: '10:00', pause: '30', kategorie: '' }];
  assert.equal(validateReservationRows(rows).ok, true);
  assert.equal(validateReservationRows(rows, { pauseEnabled: true }).ok, true);
  const long = [{ start: '09:00', end: '10:00', pause: '60', kategorie: '' }];
  const bad = validateReservationRows(long, { pauseEnabled: true });
  assert.equal(bad.ok, false);
  assert.equal(bad.message, validateRows(long).message);
});

test('slotText names the pause of a reservation slot like an actual slot', () => {
  assert.equal(slotText({ start: '08:00', end: '15:30', kategorie: 'Projekt', pause: 30 }), '08:00–15:30 · 30 min Pause · Projekt');
  assert.equal(slotText({ start: '08:00', end: '15:30', kategorie: 'Projekt', pause: 0 }), '08:00–15:30 · Projekt');
  assert.equal(slotText({ start: '08:00', end: '15:30', kategorie: 'Projekt' }), '08:00–15:30 · Projekt');
});

test('the actual-time suggestion takes the reservation pause, or the default for older reservations', () => {
  const pauseOfSuggestion = (slot) => editorRows(null, PAUSE_DEFAULTS, 'fr', reserved([slot]))[0].pause;
  assert.equal(pauseOfSuggestion({ start: '08:00', end: '15:30', kategorie: '', pause: 45 }), '45');
  assert.equal(pauseOfSuggestion({ start: '08:00', end: '15:30', kategorie: '', pause: 0 }), '30');
  assert.equal(pauseOfSuggestion({ start: '08:00', end: '15:30', kategorie: '' }), '30');
  const row = editorRows(null, PAUSE_DEFAULTS, 'fr', reserved([{ start: '08:00', end: '15:30', kategorie: '', pause: 45 }]))[0];
  assert.equal(row.base.pause, '45');
});

test('the week nets the pause of reservations in "Noch ausstehend"', () => {
  const slot = (end) => ({ start: '08:00', end, kategorie: 'Projekt', pause: 30 });
  const week = pendingWeek({ '2026-10-09': reserved([slot('15:30')]), '2026-10-10': reserved([slot('15:30')]),
    '2026-10-11': reserved([slot('14:30')]) });
  assert.equal(week.pendingMinutes, 1200);
  assert.equal(week.pendingLabel, formatMinutes(1200));
});

// --- Einstellungen / Kategorien -----------------------------------------------------------------------

test('retention labels use singular for one day', () => {
  assert.deepEqual([1, 7, 30].map(retentionLabel), ['1 Tag', '7 Tage', '30 Tage']);
});

test('the categories model lists rows with a summary and is editable with a writable desktop', () => {
  const model = categoriesModel({ categories: ['Projekt', 'Support'], writable: true,
    defaults: { category_times: { Projekt: { start: '09:00', end: '17:00', pause: 45 },
      Support: { mode: 'per_day', days: {} } } }, edit: null });

  assert.equal(model.editable, true);
  assert.deepEqual(model.rows.map((r) => r.summary), ['09:00–17:00, 45 min Pause', 'pro Wochentag']);
  assert.equal(model.hint, '');
  assert.equal(model.dirty, false);
});

test('an older desktop leaves the list readable but not editable, with a hint', () => {
  const model = categoriesModel({ categories: ['A'], writable: false, defaults: { category_times: {} }, edit: null });
  assert.equal(model.editable, false);
  assert.match(model.hint, /Desktop-App/);
  assert.equal(model.rows.length, 1);
});

test('without any defaults the list is still readable', () => {
  const model = categoriesModel({ categories: ['A'], writable: true, defaults: null, edit: null });
  assert.equal(model.editable, false);
  assert.equal(model.rows[0].summary, 'Keine Standardzeiten');
});

test('a writable desktop without defaults yet asks for a sync instead of blaming an older desktop', () => {
  const model = categoriesModel({ categories: ['A'], writable: true, defaults: null, edit: null });
  assert.equal(model.editable, false);
  assert.equal(model.hint, 'Die Kategorien sind noch nicht abgeglichen. Bitte erst abgleichen.');
  assert.doesNotMatch(model.hint, /älter/);
});

test('the model reports a dirty and a rejected block', () => {
  const model = categoriesModel({ categories: ['A'], writable: true, defaults: { category_times: {} },
    edit: { modified_at: 'x', dirty_version: 2, synced_version: 1, error: 'Einstellung categories: zu viele' } });
  assert.equal(model.dirty, true);
  assert.equal(model.error, 'Einstellung categories: zu viele');
});

test('removing and renaming say that existing entries keep the old name', () => {
  assert.match(categoryRemovalText('Projekt'), /Projekt/);
  assert.match(categoryRemovalText('Projekt'), /behalten/);
  assert.match(categoryRenameHint, /alten Namen/);
});

// --- Benachrichtigungen (#331) -------------------------------------------------------------------

import { pushModel } from '../view-model.js';

test('the push model offers enabling when off and disabling when on', () => {
  assert.deepEqual(pushModel({ state: 'off', lastError: null, desktopReady: true }).action, 'enable');
  assert.equal(pushModel({ state: 'off', lastError: null, desktopReady: true }).actionLabel, 'Benachrichtigungen erlauben');
  assert.equal(pushModel({ state: 'on', lastError: null, desktopReady: true }).action, 'disable');
  assert.equal(pushModel({ state: 'on', lastError: null, desktopReady: true }).actionLabel, 'Ausschalten');
});

test('a denied or unsupported browser offers no button', () => {
  for (const state of ['denied', 'unsupported']) {
    const model = pushModel({ state, lastError: null, desktopReady: true });
    assert.equal(model.action, null);
    assert.equal(model.actionLabel, '');
  }
});

test('a relay error is shown with the state', () => {
  assert.match(pushModel({ state: 'on', lastError: 'Der Relay ist nicht erreichbar.', desktopReady: true }).text, /nicht erreichbar/);
});

test('switched on but the desktop sends no reminders yet: a separate hint says what is missing', () => {
  const model = pushModel({ state: 'on', lastError: null, desktopReady: false });
  assert.match(model.hint, /Der Desktop sendet noch keine Erinnerungen/);
  assert.doesNotMatch(model.text, /sendet noch keine/);
  assert.equal(pushModel({ state: 'on', lastError: null, desktopReady: true }).hint, '');
  assert.equal(pushModel({ state: 'off', lastError: null, desktopReady: false }).hint, '');
});

test('the push model offers the test only when on and the secret exists', () => {
  assert.equal(pushModel({ state: 'on', lastError: null, desktopReady: true, canTest: true }).canTest, true);
  assert.equal(pushModel({ state: 'on', lastError: null, desktopReady: true, canTest: false }).canTest, false);
  for (const state of ['off', 'denied', 'unsupported', 'needs_resubscribe']) {
    assert.equal(pushModel({ state, lastError: null, desktopReady: true, canTest: true }).canTest, false, state);
  }
});

// --- Vorschlag aus der Reservierung und Override-Sternchen (#376) ---------------------------------

const plain3 = (row) => ({ start: row.start, end: row.end, pause: row.pause, kategorie: row.kategorie });
const resv = (slots, over = {}) => ({ slots, deleted: false, dirty: false, error: null, modified_at: 'x', ...over });

test('a day with a reservation but no actual time suggests its first slot, category included', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon', resv([{ start: '10:00', end: '14:00', kategorie: 'Büro' }]));
  assert.deepEqual(plain3(row), { start: '10:00', end: '14:00', pause: '30', kategorie: 'Büro' });
});

test('with several reservation slots the times come from the first, the category stays open', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon', resv([
    { start: '10:00', end: '12:00', kategorie: 'Büro' }, { start: '13:00', end: '15:00', kategorie: 'Büro' }]));
  assert.deepEqual(plain3(row), { start: '10:00', end: '12:00', pause: '30', kategorie: '' });
});

test('the suggestion keeps a blank category and works without defaults', () => {
  const [row] = editorRows(null, null, 'mon', resv([{ start: '10:00', end: '14:00', kategorie: '' }]));
  assert.deepEqual(plain3(row), { start: '10:00', end: '14:00', pause: '0', kategorie: '' });
});

test('a deleted or empty reservation suggests nothing', () => {
  assert.equal(editorRows(null, DEFAULTS, 'mon', resv([{ start: '10:00', end: '14:00', kategorie: 'Büro' }], { deleted: true }))[0].start, '08:00');
  assert.equal(editorRows(null, DEFAULTS, 'mon', resv([]))[0].start, '08:00');
});

test('saved actual time wins over the reservation and stays untouched', () => {
  const rows = editorRows(live([SLOT]), DEFAULTS, 'mon', resv([{ start: '10:00', end: '14:00', kategorie: 'Büro' }]));
  assert.deepEqual(rows.map(plain3), [{ start: '08:00', end: '12:00', pause: '0', kategorie: 'Projekt' }]);
  assert.equal(rows[0].base, undefined);
});

test('a suggested row still takes the defaults of a newly picked category', () => {
  const [row] = editorRows(null, DEFAULTS, 'mon', resv([{ start: '10:00', end: '14:00', kategorie: 'Büro' }]));
  pickCategory(row, 'Büro', DEFAULTS, 'mon');
  assert.deepEqual(plain3(row), { start: '09:00', end: '17:00', pause: '45', kategorie: 'Büro' });
});

test('the category label carries a star when times differ from the category defaults', () => {
  const row = { start: '09:00', end: '17:00', pause: '45', kategorie: 'Büro' };
  assert.equal(categoryDisplay(row, DEFAULTS, 'mon', true), 'Büro');
  assert.equal(categoryDisplay({ ...row, start: '09:30' }, DEFAULTS, 'mon', true), 'Büro*');
  assert.equal(categoryDisplay({ ...row, end: '18:00' }, DEFAULTS, 'mon', true), 'Büro*');
  assert.equal(categoryDisplay({ ...row, pause: '30' }, DEFAULTS, 'mon', true), 'Büro*');
});

test('the pause only counts for actual time, not for reservations', () => {
  const row = { start: '09:00', end: '17:00', pause: '0', kategorie: 'Büro' };
  assert.equal(categoryDisplay(row, DEFAULTS, 'mon', false), 'Büro');
});

test('no category reads Wählen, and without defaults there is never a star', () => {
  assert.equal(categoryDisplay({ start: '08:00', end: '16:00', pause: '30', kategorie: '' }, DEFAULTS, 'mon', true), 'Wählen');
  assert.equal(categoryDisplay({ start: '01:00', end: '02:00', pause: '0', kategorie: 'Büro' }, null, 'mon', true), 'Büro');
});

test('a category unknown to the defaults compares against the weekday defaults', () => {
  const row = { start: '08:00', end: '16:00', pause: '30', kategorie: 'Frei' };
  assert.equal(categoryDisplay(row, DEFAULTS, 'mon', true), 'Frei');
  assert.equal(categoryDisplay({ ...row, end: '15:00' }, DEFAULTS, 'mon', true), 'Frei*');
});

// --- Bearbeiten außerhalb des Fensters (#273) ------------------------------------------------------------

const LOCK_TODAY = '2026-10-08';
const lockMeta = (over = {}) => ({ window_days: 90, window_ahead: 14, window_max: 365, window_max_known: true,
  window_wish_acked: 90, ...over });
const lock = (date, over = {}, hasRecord = false) => editLock({ date, today: LOCK_TODAY, meta: lockMeta(over), hasRecord });

test('a day inside the window, including both edges, is editable', () => {
  assert.equal(lock('2026-10-08'), null);
  assert.equal(lock('2026-07-10'), null);                 // heute − 90
  assert.equal(lock('2026-10-22'), null);                 // heute + 14
});

test('a day before the window is locked with the way out: load older times (#273)', () => {
  const model = lock('2026-07-09');                       // heute − 91
  assert.equal(model.kind, 'older');
  assert.equal(model.action, 'older');
  assert.equal(model.wish, 180);
  assert.equal(model.buttonText, 'Ältere Zeiten laden (bis 180 Tage)');
  assert.match(model.text, /lässt sich hier nicht bearbeiten/);
  assert.match(model.text, /nicht geladen/);
  assert.equal(lock('2026-01-01').wish, 365);             // 280 Tage zurück: die kleinste Stufe, die reicht
});

test('a day before the window the desktop will not deliver can only be edited there', () => {
  const capped = lock('2026-01-01', { window_days: 180, window_max: 180 });
  assert.equal(capped.action, null);
  assert.match(capped.text, /höchstens 180 Tage/);
  const atMaximum = lock('2025-01-01', { window_days: 365 });
  assert.equal(atMaximum.action, null);
  assert.match(atMaximum.text, /nur am Desktop/);
  const trimmed = lock('2026-04-01', { window_days: 120, window_wish_acked: 365 });
  assert.equal(trimmed.action, null);
  assert.match(trimmed.text, /wegen der Datenmenge nur 120 Tage/);
  const old = lock('2026-07-09', { window_max: null });
  assert.equal(old.action, null);
  assert.match(old.text, /Desktop-App aktualisieren/);
});

test('before the first sync the lock asks for a sync instead of blaming the desktop', () => {
  const model = lock('2026-07-09', { window_max_known: false, window_max: null });
  assert.equal(model.action, null);
  assert.match(model.text, /Abgleich/);
  assert.doesNotMatch(model.text, /aktualisieren/);
});

test('a day after the forward window is locked and names the limit (#265, #273)', () => {
  const model = lock('2026-10-23');                       // heute + 15
  assert.equal(model.kind, 'future');
  assert.equal(model.action, null);
  assert.match(model.text, /14 Tage im Voraus/);
  const older = lock('2026-10-10', { window_ahead: null });   // ältere Desktop: nur bis morgen
  assert.match(older.text, /1 Tag im Voraus/);
  assert.equal(lock('2026-10-09', { window_ahead: null }), null);
});

test('a day the phone already holds stays editable even outside the window', () => {
  assert.equal(lock('2026-05-01', {}, true), null);
  assert.equal(lock('2026-12-01', {}, true), null);
});

test('the error hint passes the browser and address on to the message (#275)', () => {
  const none = { lastError: new SyncError({ kind: 'offline' }), excluded: false, skewMs: 0, persistent: true,
    updateReady: false, conflictCount: 0, errorDays: 0 };
  const hint = hintsModel({ ...none, errorEnv: { browser: 'firefox', address: '192.168.178.20:17654' } }).find((h) => h.id === 'error');
  assert.match(hint.text, /vermutlich/);
  assert.match(hint.text, /192\.168\.178\.20:17654\/v1\/ping/);
  assert.match(hintsModel(none).find((h) => h.id === 'error').text, /nicht erreichbar/);
});

// --- Relay: Koppel-Seite und Verbindungsanzeige (#358) -----------------------------------------------

import { connectionLabel, pairFields } from '../view-model.js';

test('the pair page of a relay link has neither an address nor a code field', () => {
  assert.deepEqual(pairFields({ relay: true }), { address: false, code: false });
  assert.deepEqual(pairFields({ relay: false }), { address: true, code: true });
  assert.deepEqual(pairFields({}), { address: true, code: true });
});

test('connectionLabel names the way, never the secret', () => {
  const secret = 'S'.repeat(43);
  assert.equal(connectionLabel({ transport: 'relay', box_secret: secret, address: null }), 'Relay (über das Internet)');
  assert.equal(connectionLabel({ transport: 'lan', address: { host: '192.168.1.2', port: 17654 } }), '192.168.1.2:17654');
  assert.equal(connectionLabel({ address: { host: '192.168.1.2', port: 17654 } }), '192.168.1.2:17654');
  assert.equal(connectionLabel({ transport: 'lan', address: null }), '');
  assert.equal(connectionLabel({ transport: 'relay', box_secret: secret }).includes(secret), false);
});

// --- iOS: Installation auf den Home-Bildschirm (#358) -------------------------------------------------

import { iosInstallHint } from '../view-model.js';

test('iOS in a browser tab is told to install first, and why', () => {
  const text = iosInstallHint({ browser: 'ios', standalone: false });
  assert.match(text, /Home-Bildschirm/);
  assert.match(text, /sieben Tage/);
  assert.match(text, /koppeln/);
});

test('no install hint in the installed web app, on other browsers or when the mode is unknown', () => {
  assert.equal(iosInstallHint({ browser: 'ios', standalone: true }), '');
  for (const browser of ['chromium', 'firefox', 'safari', 'unknown', undefined]) {
    assert.equal(iosInstallHint({ browser, standalone: false }), '', String(browser));
  }
  assert.equal(iosInstallHint({ browser: 'ios' }), '');
  assert.equal(iosInstallHint(), '');
});

test('hintsModel carries the install hint as an info hint without action, only where it applies', () => {
  const none = { lastError: null, excluded: false, skewMs: 0, persistent: true, updateReady: false, conflictCount: 0, errorDays: 0 };
  const hint = hintsModel({ ...none, errorEnv: { browser: 'ios', standalone: false } }).find((item) => item.id === 'ios-install');
  assert.equal(hint.kind, 'info');
  assert.equal(hint.action, null);
  assert.match(hint.text, /Home-Bildschirm/);
  for (const env of [{ browser: 'ios', standalone: true }, { browser: 'chromium', standalone: false }, { browser: 'firefox', standalone: false }, {}]) {
    assert.equal(hintsModel({ ...none, errorEnv: env }).some((item) => item.id === 'ios-install'), false, JSON.stringify(env));
  }
});

test('the iOS install hint says to scan inside the installed app, not with the camera app', () => {
  const text = iosInstallHint({ browser: 'ios', standalone: false });
  assert.match(text, /QR-Code scannen/);
  assert.match(text, /Kamera-App/);
  assert.match(text, /nicht immer/);             // die Kamera-App geht (iPhone geprüft), je nach iOS aber nicht immer
  assert.doesNotMatch(text, /nicht mit der Kamera-App/);
});

test('today the planned line goes away once actual time with that category exists, whatever the time', () => {
  const week = pendingWeek({ '2026-10-08': reserved([RES_SLOT], { dirty: true }) },
    { days: { '2026-10-08': live([{ start: '13:00', end: '17:00', pause: 0, kategorie: 'Projekt' }]) } });
  const today = week.days[3];
  assert.deepEqual(today.reservation.slots, []);
  assert.equal(today.reservation.dirty, true);          // die Markierung „nicht übertragen“ bleibt
  assert.equal(today.pendingMinutes, 0);
  assert.equal(week.pendingMinutes, 0);
});

test('today the planned line stays for another category and for the slot nothing has completed', () => {
  const afternoon = { start: '13:00', end: '17:00', kategorie: 'Projekt' };
  const other = pendingWeek({ '2026-10-08': reserved([RES_SLOT]) },
    { days: { '2026-10-08': live([{ start: '09:00', end: '12:00', pause: 0, kategorie: 'Support' }]) } });
  assert.deepEqual(other.days[3].reservation.slots, ['09:00–12:00 · Projekt']);
  assert.equal(other.pendingMinutes, 3 * 60);
  const partly = pendingWeek({ '2026-10-08': reserved([RES_SLOT, afternoon]) },
    { days: { '2026-10-08': live([{ start: '15:00', end: '18:00', pause: 0, kategorie: 'Projekt' }]) } });
  assert.deepEqual(partly.days[3].reservation.slots, ['13:00–17:00 · Projekt']);
});

test('a future day keeps its planned line even with actual time of that category', () => {
  const week = pendingWeek({ '2026-10-09': reserved([RES_SLOT]) },
    { days: { '2026-10-09': live([{ start: '09:00', end: '12:00', pause: 0, kategorie: 'Projekt' }]) } });
  assert.deepEqual(week.days[4].reservation.slots, ['09:00–12:00 · Projekt']);
});

test('in the reservation tab (withPause false) the pause never sets the category asterisk', () => {
  const defaults = { pause: 0, weekdays: {}, category_times: { Projekt: { mode: 'general', start: '09:00', end: '12:00', pause: 30 } } };
  const row = (pause) => ({ start: '09:00', end: '12:00', pause, kategorie: 'Projekt' });
  assert.equal(categoryDisplay(row('0'), defaults, 'mo', false), 'Projekt');
  assert.equal(categoryDisplay(row('45'), defaults, 'mo', false), 'Projekt');
  assert.equal(categoryDisplay(row('0'), defaults, 'mo', true), 'Projekt*');
  assert.equal(categoryDisplay({ ...row('30'), start: '10:00' }, defaults, 'mo', false), 'Projekt*');
});

// --- Woche: Speicher-Hinweis schließbar, leere Tage laden ein (#461) -----------------------------

const DAY_MS_T = 86400000;

test('the storage hint can be dismissed and offers to ask the browser again', () => {
  const find = (over) => hintsModel({ ...none, persistent: false, now: 10 * DAY_MS_T, ...over }).find((hint) => hint.id === 'storage');
  const hint = find({});
  assert.equal(hint.dismissible, true);
  assert.equal(hint.action, 'persist');
  assert.equal(find({ dismissedAt: 10 * DAY_MS_T - DAY_MS_T }), undefined);                  // gestern geschlossen: bleibt weg
  assert.equal(find({ dismissedAt: 10 * DAY_MS_T - 7 * DAY_MS_T + 1 }), undefined);          // knapp unter 7 Tage
  assert.ok(find({ dismissedAt: 10 * DAY_MS_T - 7 * DAY_MS_T }));                            // nach 7 Tagen wieder da
  assert.ok(find({ dismissedAt: 11 * DAY_MS_T }));                                           // Uhr zurückgestellt: nie ewig verborgen
});

test('after the browser refuses, the storage hint says what helps instead of offering the same button', () => {
  const hint = hintsModel({ ...none, persistent: false, persistRefused: true }).find((item) => item.id === 'storage');
  assert.equal(hint.action, null);
  assert.equal(hint.dismissible, true);
  assert.match(hint.text, /abgelehnt/);
  assert.match(hint.text, /Startbildschirm/);
});

test('other hints are not dismissible', () => {
  const hints = hintsModel({ ...none, conflictCount: 1, excluded: true });
  assert.ok(hints.length > 0);
  assert.ok(hints.every((hint) => !hint.dismissible));
});

test('empty days invite to add something, only where adding is possible', () => {
  const week = (over = {}) => weekModel({ getDay: days({ '2026-10-08': live([SLOT]) }), anchor: '2026-10-08', today: '2026-10-08',
    windowDays: 90, ...over });
  const day = (model, date) => model.days.find((item) => item.date === date);
  assert.equal(day(week(), '2026-10-09').addHint, 'Eintragen');                              // leer, in der Zukunft, ohne Reservierungen
  assert.equal(day(week(), '2026-10-08').addHint, '');                                       // gefüllt
  assert.equal(day(week({ reservationsEnabled: true }), '2026-10-09').addHint, 'Eintragen oder planen');
  assert.equal(day(week({ reservationsEnabled: true }), '2026-10-06').addHint, 'Eintragen'); // vergangen: keine Reservierung möglich
  assert.equal(day(week({ windowDays: 2 }), '2026-10-05').addHint, '');                      // außerhalb des Fensters: gesperrt
  assert.equal(day(week({ aheadDays: 0 }), '2026-10-10').addHint, '');                       // hinter dem Vorschaufenster
});

test('a cleared day also invites, a day with only a reservation does not', () => {
  const cleared = weekModel({ getDay: days({ '2026-10-08': live([], { deleted: true }) }), anchor: '2026-10-08', today: '2026-10-08', windowDays: 90 });
  assert.equal(cleared.days.find((item) => item.date === '2026-10-08').addHint, 'Eintragen');
  const planned = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-07', windowDays: 90, reservationsEnabled: true,
    getReservation: (date) => (date === '2026-10-09' ? live([SLOT]) : null) });
  assert.equal(planned.days.find((item) => item.date === '2026-10-09').addHint, '');
});

// --- Editor: Netto, Feldfehler, Schnellwahl (#461) -------------------------------------------------

import { QUICK_END_MINUTES, QUICK_PAUSES, addToTime, dayNetMinutes, rowNetMinutes, rowProblems, editorTitle } from '../view-model.js';

test('the net minutes of a row are span minus pause, never negative, null while unusable', () => {
  assert.equal(rowNetMinutes({ start: '08:00', end: '16:00', pause: '30' }), 450);
  assert.equal(rowNetMinutes({ start: '08:00', end: '08:30', pause: '45' }), 0);
  assert.equal(rowNetMinutes({ start: '08:00', end: '', pause: '0' }), null);
  assert.equal(rowNetMinutes({ start: '08:00', end: '09:00', pause: 'x' }), 60);
});

test('the day total sums whole minutes of the usable rows, and ignores the pause without the flag', () => {
  const rows = [{ start: '08:00', end: '12:00', pause: '0' }, { start: '12:30', end: '17:00', pause: '30' }, { start: '17:00', end: '', pause: '0' }];
  assert.equal(dayNetMinutes(rows), 240 + 240);
  assert.equal(dayNetMinutes(rows, { withPause: false }), 240 + 270);
});

test('row problems name the field: missing start or end, end not after start; blank rows have none', () => {
  assert.deepEqual(rowProblems({ start: '', end: '', pause: '0', kategorie: '' }), {});
  assert.deepEqual(rowProblems({ start: '16:00', end: '', pause: '0', kategorie: '' }), { end: 'Ende fehlt' });
  assert.deepEqual(rowProblems({ start: '', end: '16:00', pause: '0', kategorie: '' }), { start: 'Start fehlt' });
  assert.deepEqual(rowProblems({ start: '16:00', end: '15:00', pause: '0', kategorie: '' }), { end: 'Ende muss nach dem Start liegen' });
  assert.deepEqual(rowProblems({ start: '08:00', end: '16:00', pause: '0', kategorie: '' }), {});
});

test('quick end adds minutes to the start and stops at 23:55', () => {
  assert.deepEqual(QUICK_END_MINUTES, [30, 60, 240, 480]);
  assert.deepEqual(QUICK_PAUSES, [0, 30, 45]);
  assert.equal(addToTime('08:00', 480), '16:00');
  assert.equal(addToTime('08:00', 30), '08:30');
  assert.equal(addToTime('20:00', 480), '23:55');
  assert.equal(addToTime('', 60), '');
});

test('the editor title names the type only where both exist', () => {
  assert.equal(editorTitle('07.11.2026', 'work', false), '07.11.2026');
  assert.equal(editorTitle('07.11.2026', 'reservation', true), '07.11.2026 · Reservierung');
  assert.equal(editorTitle('07.11.2026', 'work', true), '07.11.2026 · Arbeitszeit');
});

// --- Einstellungen › Seiten (#461) -------------------------------------------------------------

import { connectionSummary, storageNotice } from '../view-model.js';

test('the connection summary says the state first: connected or offline, then when it last synced', () => {
  const ok = connectionSummary({ online: true, desktopName: 'Desktop (Dev)', lastSyncAt: '2026-11-06T16:36:00Z', tokenUntil: '06.12.2026', timeZone: 'UTC',
    now: Date.parse('2026-11-06T18:00:00Z') });
  assert.equal(ok.pill, 'Verbunden');
  assert.equal(ok.kind, 'ok');
  assert.equal(ok.name, 'Desktop (Dev)');
  assert.equal(ok.detail, 'zuletzt abgeglichen um 16:36 · Kopplung gültig bis 06.12.2026');
  const off = connectionSummary({ online: false, desktopName: '', lastSyncAt: '', tokenUntil: '' });
  assert.equal(off.pill, 'Offline');
  assert.equal(off.kind, 'warn');
  assert.equal(off.name, 'Desktop');                                                   // ohne Namen nicht leer
  assert.equal(off.detail, 'noch nicht abgeglichen');
});

test('the storage notice appears only when the browser refuses to keep the data, with the way out', () => {
  assert.equal(storageNotice(true), null);
  assert.equal(storageNotice(null), null);                                              // noch nicht gefragt
  const notice = storageNotice(false);
  assert.equal(notice.action, 'persist');
  assert.match(notice.text, /nicht dauerhaft/);
  assert.match(storageNotice(false, { refused: true }).text, /abgelehnt/);
  assert.equal(storageNotice(false, { refused: true }).action, null);
});

test('the push model exposes the switch position and whether it can be flipped', () => {
  const base = { desktopReady: true };
  assert.deepEqual([pushModel({ ...base, state: 'on' }).on, pushModel({ ...base, state: 'on' }).toggle], [true, true]);
  assert.deepEqual([pushModel({ ...base, state: 'off' }).on, pushModel({ ...base, state: 'off' }).toggle], [false, true]);
  assert.deepEqual([pushModel({ ...base, state: 'denied' }).on, pushModel({ ...base, state: 'denied' }).toggle], [false, false]);
  assert.deepEqual([pushModel({ ...base, state: 'unsupported' }).on, pushModel({ ...base, state: 'unsupported' }).toggle], [false, false]);
});

// --- Einrichtungs-Screen (#496) ------------------------------------------------------------------------

import { isSetupPhase, setupModel } from '../view-model.js';

const stepTitles = (model) => model.steps.map((step) => step.title);

test('setup: title and lead sentence are the same on every platform', () => {
  for (const browser of ['chromium', 'firefox', 'ios', 'safari', 'unknown']) {
    const model = setupModel({ browser, standalone: false, canScan: true });
    assert.equal(model.title, 'Zeiterfassung App', browser);
    assert.match(model.lead, /Der Desktop bleibt die Quelle/, browser);
  }
});

test('setup: Chromium and unknown browsers get the LAN variant with one scan button and two ways out', () => {
  for (const browser of ['chromium', 'unknown', undefined]) {
    const model = setupModel({ browser, standalone: false, canScan: true });
    assert.equal(model.variant, 'lan', String(browser));
    assert.deepEqual(stepTitles(model), ['Am Desktop öffnen', 'QR-Code scannen', 'Handy benennen']);
    assert.match(model.steps[0].text, /„Gerät koppeln“/);
    assert.equal(model.steps[1].state, 'focus');
    assert.equal(model.scan, true);
    assert.deepEqual(model.alternatives.map((a) => [a.id, a.action]), [['relay-hint', null], ['manual', 'manual']]);
    assert.match(model.alternatives[0].text, /Über Relay koppeln/);
    assert.equal(model.note, null);
  }
});

test('setup: where the browser blocks the LAN only the relay way is offered, and it says why', () => {
  for (const [browser, standalone] of [['firefox', false], ['safari', false], ['ios', true]]) {
    const model = setupModel({ browser, standalone, canScan: true });
    assert.equal(model.variant, 'relay', browser);
    assert.match(model.steps[0].text, /„Über Relay koppeln“/);
    assert.equal(model.alternatives.some((a) => a.id === 'manual'), false, 'no typing of address and code');
    assert.equal(model.scan, true);
    assert.equal(model.note.kind, 'info');
    assert.match(model.note.text, /Internet/);
  }
});

test('setup: iOS in a browser tab installs first, the rest waits, and scanning stays reachable in a grey entry', () => {
  const model = setupModel({ browser: 'ios', standalone: false, canScan: true });
  assert.equal(model.variant, 'install');
  assert.deepEqual(stepTitles(model),
    ['Zum Home-Bildschirm', 'Am Desktop öffnen', 'QR-Code scannen', 'Handy benennen']);
  assert.deepEqual(model.steps.map((step) => step.state), ['focus', 'later', 'later', 'later']);
  assert.match(model.steps[0].text, /Teilen/);
  assert.match(model.steps[2].text, /Web-App/);
  assert.equal(model.scan, false, 'no red main button before installing');
  assert.deepEqual(model.alternatives.map((a) => [a.id, a.action]), [['browser-anyway', 'scan']]);
  assert.equal(model.note.kind, 'warn');
  assert.match(model.note.text, /7 Tagen/);
});

test('setup: an installed iOS web app counts as normal relay variant, a missing mode as not installed', () => {
  assert.equal(setupModel({ browser: 'ios', standalone: true, canScan: true }).variant, 'relay');
  assert.equal(setupModel({ browser: 'ios', canScan: true }).variant, 'relay', 'unknown mode: no install nagging');
});

test('setup: without a camera there is no scan button and the step says what to do instead', () => {
  const lan = setupModel({ browser: 'chromium', standalone: false, canScan: false });
  assert.equal(lan.scan, false);
  assert.match(lan.steps[1].text, /Kamera-App/);
  assert.equal(lan.alternatives.some((a) => a.id === 'manual'), true, 'typing still works');
  const relay = setupModel({ browser: 'firefox', standalone: false, canScan: false });
  assert.equal(relay.scan, false);
  assert.match(relay.steps[1].text, /Kamera-App/);
});

test('setup: every step has a title, a text and a known state; alternatives have an action or none', () => {
  for (const browser of ['chromium', 'firefox', 'ios', 'safari', 'unknown']) {
    for (const standalone of [true, false]) {
      for (const canScan of [true, false]) {
        const model = setupModel({ browser, standalone, canScan });
        for (const step of model.steps) {
          assert.ok(step.title && step.text, `${browser}/${standalone}/${canScan}`);
          assert.ok(['todo', 'focus', 'later'].includes(step.state));
        }
        for (const alt of model.alternatives) assert.ok([null, 'scan', 'manual'].includes(alt.action));
      }
    }
  }
});

test('setup phase: only while nothing is entered, scanned or failed', () => {
  assert.equal(isSetupPhase({}), true);
  assert.equal(isSetupPhase(), true);
  assert.equal(isSetupPhase({ address: '', code: '', relay: null, manual: false, busy: false, error: '' }), true);
  assert.equal(isSetupPhase({ relay: { secret: 'x' } }), false, 'a scanned relay link goes to the name form');
  assert.equal(isSetupPhase({ address: '192.168.1.2:17654' }), false);
  assert.equal(isSetupPhase({ code: 'ABCD' }), false);
  assert.equal(isSetupPhase({ manual: true }), false, 'typing by hand shows the fields');
  assert.equal(isSetupPhase({ busy: true }), false);
  assert.equal(isSetupPhase({ error: 'Falscher Code' }), false, 'an error stays next to the fields it belongs to');
});

import { pairingAfterBack } from '../view-model.js';

test('back from the pairing form returns to the setup screen and drops what was entered or scanned', () => {
  const entered = { address: '192.168.1.2:17654', code: 'ABCD', deviceName: 'Pixel', busy: false, error: 'Falscher Code', relay: null, manual: true };
  const back = pairingAfterBack(entered);
  assert.equal(isSetupPhase(back), true);
  assert.deepEqual(back, { address: '', code: '', deviceName: 'Pixel', busy: false, error: '', relay: null, manual: false });
});

test('back drops a scanned relay secret but keeps the name the user typed', () => {
  const scanned = { address: '', code: 'ABCD', deviceName: 'Mein Handy', busy: false, error: '', relay: { secret: 'S'.repeat(43) } };
  const back = pairingAfterBack(scanned);
  assert.equal(back.relay, null);
  assert.equal(back.code, '');
  assert.equal(back.deviceName, 'Mein Handy');
  assert.equal(JSON.stringify(back).includes('S'.repeat(43)), false, 'the secret is gone');
});

test('back copes with a missing or odd state', () => {
  assert.equal(isSetupPhase(pairingAfterBack()), true);
  assert.equal(pairingAfterBack({ deviceName: 42 }).deviceName, '');
});


// --- Trennen: Rückfrage (#499) --------------------------------------------------------------------------

// `reached`: der Abgleich davor hat den Desktop erreicht (LAN) bzw. der Relay hat die Anfrage angenommen.
const unpairInput = (over = {}) => ({ reached: true, openDays: 0, desktopUnpair: true, ...over });

test('nothing open: green summary, the normal confirm label, no retry, the desktop is told', () => {
  const model = unpairDialogModel(unpairInput());

  assert.deepEqual(model.summary, { kind: 'ok', text: 'Alle Tage sind am Desktop gesichert.' });
  assert.equal(model.confirmLabel, 'Ja, trennen und löschen');
  assert.equal(model.canRetry, false);
  assert.equal(model.notifiesDesktop, true);
  assert.equal(model.warnDesktop, null);
});

test('open days name their number in singular and plural and switch to Trotzdem löschen with a retry', () => {
  const one = unpairDialogModel(unpairInput({ reached: false, openDays: 1 }));
  const three = unpairDialogModel(unpairInput({ reached: false, openDays: 3 }));

  assert.deepEqual(one.summary, { kind: 'warn', text: '1 Änderung ist noch nicht am Desktop.' });
  assert.deepEqual(three.summary, { kind: 'warn', text: '3 Änderungen sind noch nicht am Desktop.' });
  assert.equal(three.confirmLabel, 'Trotzdem löschen');
  assert.equal(three.canRetry, true);
});

test('a silent desktop behind an accepting relay still gets the queued unpair, even with open days', () => {
  const model = unpairDialogModel(unpairInput({ reached: true, openDays: 2 }));

  assert.equal(model.notifiesDesktop, true);
  assert.equal(model.warnDesktop, null);
});

test('when neither the desktop nor the relay was reached the dialog warns, over the relay too', () => {
  const model = unpairDialogModel(unpairInput({ reached: false }));

  assert.equal(model.notifiesDesktop, false);
  assert.match(model.warnDesktop, /erfährt nichts vom Trennen/);
});

test('a desktop without the capability is never told, whatever was reached', () => {
  const model = unpairDialogModel(unpairInput({ desktopUnpair: false }));

  assert.equal(model.notifiesDesktop, false);
  assert.match(model.warnDesktop, /entfernst oder widerrufst/);
});

test('unknown inputs fall back to the careful reading', () => {
  const model = unpairDialogModel({});

  assert.equal(model.notifiesDesktop, false);
  assert.equal(typeof model.warnDesktop, 'string');
  assert.equal(model.summary.kind, 'ok');
});

// --- Erreicht der Abgleich den Desktop? ----------------------------------------------------------------

const syncError = (over) => Object.assign(new Error('x'), { kind: 'client_error', status: 0, code: '', ...over });

test('an answer with a status means the desktop was reached, whatever it said', () => {
  for (const [status, code] of [[503, 'busy'], [503, 'key_unavailable'], [422, 'clock_skew'], [409, 'replay'], [500, 'internal_error']]) {
    assert.equal(reachedAfterSyncError(syncError({ status, code, kind: 'transient' })), true, `${status} ${code}`);
  }
});

test('a silent desktop behind an accepting relay counts as reached: the unpair would wait in the box', () => {
  assert.equal(reachedAfterSyncError(syncError({ kind: 'desktop_silent' })), true);
});

test('no answer at all, or an answer that says the token is gone, is not reached', () => {
  assert.equal(reachedAfterSyncError(syncError({ kind: 'offline' })), false);
  assert.equal(reachedAfterSyncError(syncError({ kind: 'offline', code: 'relay_unreachable' })), false);
  assert.equal(reachedAfterSyncError(syncError({ status: 401, code: 'token_expired', kind: 'repair' })), false);
  assert.equal(reachedAfterSyncError(syncError({ status: 401, code: 'token_revoked', kind: 'repair' })), false);
  assert.equal(reachedAfterSyncError(new TypeError('Failed to fetch')), false);
  assert.equal(reachedAfterSyncError(null), false);
});

// --- Reihenfolge der Slots (#520) --------------------------------------------------------------------

const LATE = { start: '11:00', end: '13:00', pause: 0, kategorie: '' };
const EARLY = { start: '09:00', end: '11:00', pause: 0, kategorie: '' };

test('the week list shows the slots of a day in chronological order', () => {
  const week = weekModel({ getDay: days({ '2026-10-08': live([LATE, EARLY]) }), anchor: '2026-10-08', today: '2026-10-08' });
  assert.deepEqual(week.days[3].slots, [{ text: '09:00–11:00', note: '' }, { text: '11:00–13:00', note: '' }]);
});

test('the editor opens the stored slots in chronological order', () => {
  assert.deepEqual(editorRows(live([LATE, EARLY])).map(({ start }) => start), ['09:00', '11:00']);
});

test('a conflict version lists its slots in chronological order', () => {
  const model = conflictsModel([{ id: 'c', date: '2026-10-08', versions: [{ slots: [LATE, EARLY] }] }], 'UTC');
  assert.deepEqual(model[0].versions[0].slots, [{ text: '09:00–11:00', note: '' }, { text: '11:00–13:00', note: '' }]);
});

test('reservation rows keep the stored order: the desktop hands over event ids and the reminder by position (#520)', () => {
  const stored = { slots: [LATE, EARLY], deleted: false };
  assert.deepEqual(reservationRows(stored, null, '', { pauseEnabled: true }).map(({ start }) => start), ['11:00', '09:00']);
});

test('the week list and the editor follow the slot order of the desktop (#520)', () => {
  const ZETA = { start: '09:00', end: '10:00', pause: 0, kategorie: 'Zeta' };
  const ALPHA = { start: '13:00', end: '14:00', pause: 0, kategorie: 'Alpha' };
  const model = (slotOrder) => weekModel({ getDay: days({ '2026-10-08': live([ZETA, ALPHA]) }), anchor: '2026-10-08', today: '2026-10-08', slotOrder });
  assert.deepEqual(model('chrono').days[3].slots.map((s) => s.text.slice(0, 5)), ['09:00', '13:00']);
  assert.deepEqual(model('category').days[3].slots.map((s) => s.text.slice(0, 5)), ['13:00', '09:00']);
  assert.deepEqual(model('custom').days[3].slots.map((s) => s.text.slice(0, 5)), ['09:00', '13:00']);
  const rows = (order) => editorRows(live([ALPHA, ZETA]), null, '', null, { order }).map(({ start }) => start);
  assert.deepEqual(rows('chrono'), ['09:00', '13:00']);
  assert.deepEqual(rows('custom'), ['13:00', '09:00']);
});

// --- Notiz am Slot (#519) ---------------------------------------------------------------------------

import { daySave, noteChoices, noteListModel, filterSuggestions } from '../view-model.js';

test('every editor row carries its note: stored slots keep theirs, new rows start empty', () => {
  const rows = editorRows(live([{ ...SLOT, notiz: 'Kunde Mustermann' }, { start: '13:00', end: '14:00', pause: 0, kategorie: '' }]));
  assert.deepEqual(rows.map((row) => row.notiz), ['Kunde Mustermann', '']);
  assert.equal(editorRows(null).at(0).notiz, '');
  assert.equal(editorRows(null, null, '', live([SLOT])).at(0).notiz, '');
  assert.equal(nextRow(rows[0]).notiz, '');
});

test('reservation rows carry no note: reservations have none', () => {
  assert.equal('notiz' in reservationRows(live([SLOT])).at(0), false);
});

test('rows become slots with a trimmed note only with notes on; without, no slot has notiz', () => {
  const rows = [{ start: '08:00', end: '12:00', pause: '0', kategorie: 'A', notiz: '  Kunde  ' },
    { start: '13:00', end: '14:00', pause: '0', kategorie: '', notiz: '' }];
  assert.deepEqual(rowsToSlots(rows, { notes: true }).map((slot) => slot.notiz), ['Kunde', '']);
  assert.equal(rowsToSlots(rows).some((slot) => 'notiz' in slot), false);
});

test('a row with only a note is not blank: it stays and the check names the missing times', () => {
  const rows = [{ start: '08:00', end: '12:00', pause: '0', kategorie: '', notiz: '' },
    { start: '', end: '', pause: '0', kategorie: '', notiz: 'vergessen' }];
  assert.equal(rowsToSlots(rows, { notes: true }).length, 2);
  assert.equal(validateRows(rows, { notes: true }).ok, false);
  assert.deepEqual(rowProblems(rows[1], { notes: true }), { start: 'Start fehlt', end: 'Ende fehlt' });
  // Ohne Notizfeld zählt die Notiz nicht: die Zeile ist leer wie zuvor.
  assert.deepEqual(rowProblems(rows[1]), {});
});

test('validation rejects a note of 201 characters or with a line break, and names the field', () => {
  const ok = { start: '08:00', end: '12:00', pause: '0', kategorie: '', notiz: 'x'.repeat(200) };
  assert.equal(validateRows([ok], { notes: true }).ok, true);
  const long = { ...ok, notiz: 'x'.repeat(201) };
  const broken = { ...ok, notiz: 'eins\nzwei' };
  assert.deepEqual(validateRows([long], { notes: true }), { ok: false, message: 'Notiz: Höchstens 200 Zeichen.' });
  assert.deepEqual(validateRows([broken], { notes: true }), { ok: false, message: 'Notiz: Nur eine Zeile, keine Steuerzeichen.' });
  assert.deepEqual(rowProblems(long, { notes: true }), { notiz: 'Höchstens 200 Zeichen.' });
  assert.deepEqual(rowProblems(broken, { notes: true }), { notiz: 'Nur eine Zeile, keine Steuerzeichen.' });
  // Ohne Notizfeld wird die Notiz nicht geprüft (sie geht auch nicht mit).
  assert.equal(validateRows([long]).ok, true);
});

test('saving: notes known stays known, a typed note makes the day known, a shown field alone does not', () => {
  const rows = [{ start: '08:00', end: '12:00', pause: '15', kategorie: 'A', notiz: '' }];
  assert.deepEqual(daySave(rows, { notes_known: false }, { notes: true }),
    { slots: [{ start: '08:00', end: '12:00', pause: 15, kategorie: 'A', notiz: '' }], notesKnown: false });
  assert.equal(daySave(rows, null, { notes: true }).notesKnown, false);
  assert.equal(daySave(rows, { notes_known: true }, { notes: true }).notesKnown, true);
  assert.equal(daySave([{ ...rows[0], notiz: ' Kunde ' }], null, { notes: true }).notesKnown, true);
  assert.equal(daySave([{ ...rows[0], notiz: '   ' }], null, { notes: true }).notesKnown, false);
  // Ohne Fähigkeit des Desktops ändert sich nichts: kein notiz, kein Wissen.
  assert.deepEqual(daySave([{ ...rows[0], notiz: 'Kunde' }], { notes_known: true }, { notes: false }),
    { slots: [{ start: '08:00', end: '12:00', pause: 15, kategorie: 'A' }], notesKnown: false });
});

test('note choices split the suggestions into the own category and the others', () => {
  const stored = {
    '2026-10-06': live([{ ...SLOT, kategorie: 'B', notiz: 'Wartung' }, { ...SLOT, start: '13:00', end: '14:00', notiz: 'Kunde' }]),
    '2026-10-07': live([{ ...SLOT, notiz: 'kunde' }, { ...SLOT, start: '13:00', end: '14:00', kategorie: 'B', notiz: 'Planung' }]),
  };
  assert.deepEqual(noteChoices(stored, 'Projekt'), { own: ['kunde'], other: ['Planung', 'Wartung'] });
  assert.deepEqual(noteChoices(stored, 'Leer'), { own: [], other: ['kunde', 'Planung', 'Wartung'] });
  assert.deepEqual(noteChoices(null, 'Projekt'), { own: [], other: [] });
});

test('the suggestion filter matches a case-insensitive substring and keeps the order', () => {
  assert.deepEqual(filterSuggestions(['Kunde Mustermann', 'Planung', 'Kundentermin'], 'KUNDE'), ['Kunde Mustermann', 'Kundentermin']);
  assert.deepEqual(filterSuggestions(['A', 'B'], '  '), ['A', 'B']);
  assert.deepEqual(filterSuggestions(['A', 'B'], 'x'), []);
});

test('the list names the own category only when other notes follow; others always come under „Weitere Notizen“', () => {
  const both = { own: ['Kunde'], other: ['Planung'] };
  assert.deepEqual(noteListModel(both, 'Projekt'),
    [{ heading: 'Projekt', items: ['Kunde'] }, { heading: 'Weitere Notizen', items: ['Planung'] }]);
  assert.deepEqual(noteListModel(both, ''),
    [{ heading: 'Ohne Kategorie', items: ['Kunde'] }, { heading: 'Weitere Notizen', items: ['Planung'] }]);
  assert.deepEqual(noteListModel({ own: ['Kunde'], other: [] }, 'Projekt'), [{ heading: null, items: ['Kunde'] }]);
  assert.deepEqual(noteListModel({ own: [], other: ['Planung'] }, 'Projekt'), [{ heading: 'Weitere Notizen', items: ['Planung'] }]);
  assert.deepEqual(noteListModel(both, 'Projekt', 'kun'), [{ heading: null, items: ['Kunde'] }]);
  assert.deepEqual(noteListModel(both, 'Projekt', 'zzz'), []);
});

test('typing searches all previous notes, not only the newest 20; without text at most 20 are shown', () => {
  const stored = {};
  for (let i = 0; i < 25; i += 1) {
    const iso = `2026-09-${String(i + 1).padStart(2, '0')}`;
    stored[iso] = live([{ ...SLOT, notiz: i === 0 ? 'Altlast Archiv' : `Notiz ${i}` }]);
  }
  const choices = noteChoices(stored, 'Projekt');
  assert.deepEqual(noteListModel(choices, 'Projekt', 'altlast'), [{ heading: null, items: ['Altlast Archiv'] }]);
  const all = noteListModel(choices, 'Projekt');
  assert.equal(all.reduce((sum, group) => sum + group.items.length, 0), 20);
  assert.equal(all[0].items[0], 'Notiz 24');
});

test('the 20-entry cap counts both groups: the own ones first, the others fill up', () => {
  const own = Array.from({ length: 15 }, (_, i) => `eigen ${i}`);
  const other = Array.from({ length: 10 }, (_, i) => `fremd ${i}`);
  const groups = noteListModel({ own, other }, 'Projekt');
  assert.equal(groups[0].items.length, 15);
  assert.equal(groups[1].items.length, 5);
});

// --- Notiz in Wochenliste und Konflikten (#519) ---------------------------------------------------

const NOTED = { start: '08:00', end: '12:00', pause: 30, kategorie: 'Montage', notiz: 'Kunde Mustermann' };

test('a note is its own line by default and follows the category in the inline mode', () => {
  const getDay = days({ '2026-10-08': live([NOTED, EARLY]) });
  const line = weekModel({ getDay, anchor: '2026-10-08', today: '2026-10-08' }).days[3].slots;
  assert.deepEqual(line, [{ text: '08:00–12:00 · 30 min Pause · Montage', note: 'Kunde Mustermann' }, { text: '09:00–11:00', note: '' }]);
  const inline = weekModel({ getDay, anchor: '2026-10-08', today: '2026-10-08', noteDisplay: 'inline' }).days[3].slots;
  assert.deepEqual(inline, [{ text: '08:00–12:00 · 30 min Pause · Montage · Kunde Mustermann', note: '' }, { text: '09:00–11:00', note: '' }]);
});

test('an unknown note display counts as the own line', () => {
  assert.equal(normalizeNoteDisplay('inline'), 'inline');
  for (const value of ['line', 'x', undefined, null, 3]) assert.equal(normalizeNoteDisplay(value), 'line');
  const getDay = days({ '2026-10-08': live([NOTED]) });
  assert.equal(weekModel({ getDay, anchor: '2026-10-08', today: '2026-10-08', noteDisplay: 'x' }).days[3].slots[0].note, 'Kunde Mustermann');
});

test('reservations stay plain text, a conflict version shows the note as its own line', () => {
  const week = weekModel({ getDay: days({}), getReservation: () => ({ slots: [NOTED], deleted: false }), reservationsEnabled: true,
    anchor: '2026-10-08', today: '2026-10-05', noteDisplay: 'inline' });
  assert.deepEqual(week.days[3].reservation.slots, ['08:00–12:00 · 30 min Pause · Montage']);
  const [model] = conflictsModel([{ id: 'c', date: '2026-10-08', versions: [{ slots: [NOTED] }] }], 'UTC');
  assert.deepEqual(model.versions[0].slots, [{ text: '08:00–12:00 · 30 min Pause · Montage', note: 'Kunde Mustermann' }]);
});

// --- Krankheitstage ------------------------------------------------------------------------------

import { SICK_RESERVATION_TEXT, SICK_RESERVATION_TEXT_NEW_DAYS, canReportSick, editorStartTab, sickDialogModel, sickLabel, sickRemovalText, sickSaveResult } from '../view-model.js';

const SICK_TODAY = '2026-10-08';
const sickRecord = (minutes, over = {}) => ({ minutes, modified_at: '2026-10-07T20:00:00Z', deleted: false,
  dirty_version: 1, synced_version: 1, error: null, ...over });
const sickMeta = (sick = {}, over = {}) => ({ window_days: 90, window_ahead: 14, window_max: 365, window_max_known: true,
  window_wish_acked: 90, sick_capable: true, sick, reservations_enabled: true, ...over });

test('the sick label names the hours once the desktop has computed them', () => {
  assert.equal(sickLabel(null), 'krank');
  assert.equal(sickLabel(0), 'krank');                               // Wochenende, Feiertag: keine Stunden
  assert.equal(sickLabel(450), 'krank · 7:30 h');
});

test('the week marks sick days with hours, flags and no invitation; tombstones and other days stay as they were', () => {
  const sickDays = {
    '2026-10-05': sickRecord(450),
    '2026-10-06': sickRecord(null, { dirty_version: 2, synced_version: 1 }),
    '2026-10-07': sickRecord(0, { deleted: true, dirty_version: 3, synced_version: 3 }),
    '2026-10-09': sickRecord(null, { dirty_version: 1, synced_version: 0, error: 'Krankheit 2026-10-09: abgelehnt' }),
  };
  const week = weekModel({ getDay: days({}), anchor: SICK_TODAY, today: SICK_TODAY, aheadDays: 14, sickDays, sickEnabled: true,
    reservationsEnabled: true });
  assert.deepEqual(week.days[0].sick, { minutes: 450, label: 'krank · 7:30 h', dirty: false, error: null });
  assert.deepEqual(week.days[1].sick, { minutes: null, label: 'krank', dirty: true, error: null });
  assert.equal(week.days[2].sick, null);                               // Tombstone: kein Krankheitstag
  assert.equal(week.days[3].sick, null);
  assert.deepEqual(week.days[4].sick, { minutes: null, label: 'krank', dirty: true, error: 'Krankheit 2026-10-09: abgelehnt' });
  assert.equal(week.days[0].addHint, '');                              // kein „Eintragen“ an einem Krankheitstag
  assert.equal(week.days[4].addHint, '');
  assert.equal(week.days[3].addHint, 'Eintragen oder planen');
  assert.equal(week.totalMinutes, 0);                                  // Krankheit zählt nicht in die Ist-Zeit
  // Eigene Zeile „Krankheit“: nur Minuten, die der Desktop schon gerechnet hat; Tombstones zählen nicht.
  assert.equal(week.sickMinutes, 450);
  assert.equal(week.sickLabel, '7:30');
});

test('the sick line of the week adds up the known hours and stays apart from the worked time', () => {
  const sickDays = { '2026-10-05': sickRecord(450), '2026-10-06': sickRecord(240), '2026-10-10': sickRecord(0) };
  const week = weekModel({ getDay: days({ '2026-10-07': live([SLOT]) }), anchor: SICK_TODAY, today: SICK_TODAY,
    aheadDays: 14, sickDays, sickEnabled: true });
  assert.equal(week.sickMinutes, 690);
  assert.equal(week.sickLabel, '11:30');
  assert.equal(week.totalMinutes, 240);                                // „Woche gesamt“ bleibt die Arbeitszeit
  assert.equal(weekModel({ getDay: days({}), anchor: SICK_TODAY, today: SICK_TODAY }).sickMinutes, 0);
});

test('a reservation on a sick day is not pending: „Noch ausstehend“ leaves it out', () => {
  const getReservation = reservations({ '2026-10-09': reserved([RES_SLOT]), '2026-10-10': reserved([RES_SLOT]) });
  const sickDays = { '2026-10-09': sickRecord(180), '2026-10-10': sickRecord(0, { deleted: true }) };
  const at = (sickEnabled) => weekModel({ getDay: days({}), anchor: SICK_TODAY, today: SICK_TODAY, aheadDays: 14,
    reservationsEnabled: true, getReservation, sickDays, sickEnabled });
  const week = at(true);
  assert.equal(week.days[4].pendingMinutes, 0);                        // krank: nichts mehr ausstehend
  assert.equal(week.days[5].pendingMinutes, 180);                      // Tombstone: kein Krankheitstag
  assert.equal(week.pendingMinutes, 180);
  assert.equal(week.pendingLabel, '3:00');
  assert.deepEqual(week.days[4].reservation.slots, ['09:00–12:00 · Projekt']);   // die Reservierung bleibt sichtbar
  assert.equal(at(false).pendingMinutes, 360);                         // ohne Fähigkeit zählt sie wie bisher
});

test('saving a sick report: a refused report can be retried, a partial failure is final and keeps its message', () => {
  assert.equal(sickSaveResult({}), null);
  assert.deepEqual(sickSaveResult({ markError: new Error('Ungültiger Zeitraum.') }), { message: 'Ungültiger Zeitraum.', final: false });
  const partial = sickSaveResult({ reservationError: new DOMException('Speicher voll', 'QuotaExceededError') });
  assert.equal(partial.final, true);
  assert.match(partial.message, /^Krankheit gespeichert, aber nicht alle Reservierungen ließen sich löschen\. Bitte die Reservierungen prüfen/);
  assert.match(partial.message, /QuotaExceededError/);
  assert.equal(sickSaveResult({ reservationError: 'kaputt' }).final, true);
});

test('without the capability the week shows no sick day', () => {
  const sickDays = { '2026-10-05': sickRecord(450) };
  const week = weekModel({ getDay: days({}), anchor: SICK_TODAY, today: SICK_TODAY, sickDays, sickEnabled: false });
  assert.equal(week.days[0].sick, null);
  assert.equal(week.sickMinutes, 0);
  assert.equal(week.days[0].addHint, 'Eintragen');
  assert.equal(weekModel({ getDay: days({}), anchor: SICK_TODAY, today: SICK_TODAY }).days[0].sick, null);
});

test('a sick day locks the actual time with a way to remove the sickness', () => {
  const model = editLock({ date: '2026-10-05', today: SICK_TODAY, meta: sickMeta({ '2026-10-05': sickRecord(450) }) });
  assert.deepEqual(model, { kind: 'sick', action: 'remove-sick', buttonText: 'Krankheit entfernen',
    text: 'An diesem Tag bist du krank gemeldet.' });
  // auch mit gehaltenem Tag (Ist-Zeit am Krankheitstag) und vor dem Fenster, wenn das Handy den Krankheitstag hält
  assert.equal(editLock({ date: '2026-10-05', today: SICK_TODAY, meta: sickMeta({ '2026-10-05': sickRecord(450) }), hasRecord: true }).kind, 'sick');
  assert.equal(editLock({ date: '2026-05-04', today: SICK_TODAY, meta: sickMeta({ '2026-05-04': sickRecord(null) }) }).kind, 'sick');
});

test('a future sick day opens the editor on the actual time, where „Krankheit entfernen“ stands', () => {
  const lockOn = (date) => editLock({ date, today: SICK_TODAY, meta: sickMeta({ '2026-10-09': sickRecord(450) }) });
  assert.equal(editorStartTab({ date: '2026-10-09', today: SICK_TODAY, reservationOn: true, lock: lockOn('2026-10-09') }), 'work');
  // sonst wie bisher: nach heute bei der Reservierung, heute und ohne Reservierungen bei der Arbeitszeit
  assert.equal(editorStartTab({ date: '2026-10-10', today: SICK_TODAY, reservationOn: true, lock: lockOn('2026-10-10') }), 'reservation');
  assert.equal(editorStartTab({ date: SICK_TODAY, today: SICK_TODAY, reservationOn: true, lock: null }), 'work');
  assert.equal(editorStartTab({ date: '2026-10-09', today: SICK_TODAY, reservationOn: false, lock: lockOn('2026-10-09') }), 'work');
  // Eine andere Sperre der Arbeitszeit (zu weit voraus) lässt die Reservierung vorn: nur dort lässt sich etwas tun.
  const future = editLock({ date: '2026-10-30', today: SICK_TODAY, meta: sickMeta() });
  assert.equal(future.kind, 'future');
  assert.equal(editorStartTab({ date: '2026-10-30', today: SICK_TODAY, reservationOn: true, lock: future }), 'reservation');
});

test('a tombstone, another day or a desktop without the capability does not lock as sick', () => {
  const sick = { '2026-10-05': sickRecord(0, { deleted: true }), '2026-10-06': sickRecord(450) };
  assert.equal(editLock({ date: '2026-10-05', today: SICK_TODAY, meta: sickMeta(sick) }), null);
  assert.equal(editLock({ date: '2026-10-07', today: SICK_TODAY, meta: sickMeta(sick) }), null);
  assert.equal(editLock({ date: '2026-10-06', today: SICK_TODAY, meta: sickMeta(sick, { sick_capable: false }) }), null);
  assert.equal(editLock({ date: '2026-10-06', today: SICK_TODAY, meta: sickMeta(null) }), null);
});

test('reporting sick is offered inside the window only, never on a sick day or without the capability (#273)', () => {
  const meta = sickMeta({ '2026-10-06': sickRecord(450) });
  assert.equal(canReportSick({ date: SICK_TODAY, today: SICK_TODAY, meta }), true);
  assert.equal(canReportSick({ date: '2026-07-10', today: SICK_TODAY, meta }), true);     // heute − 90
  assert.equal(canReportSick({ date: '2026-10-22', today: SICK_TODAY, meta }), true);     // heute + 14
  assert.equal(canReportSick({ date: '2026-07-09', today: SICK_TODAY, meta }), false);    // vor dem Fenster
  assert.equal(canReportSick({ date: '2026-10-23', today: SICK_TODAY, meta }), false);    // nach dem Fenster
  assert.equal(canReportSick({ date: '2026-10-06', today: SICK_TODAY, meta }), false);    // schon krank
  assert.equal(canReportSick({ date: SICK_TODAY, today: SICK_TODAY, meta: { ...meta, sick_capable: false } }), false);
  assert.equal(canReportSick({ date: 'kaputt', today: SICK_TODAY, meta }), false);
  // vor der ersten Antwort ist nichts vor dem Fenster bekannt: gesperrt wie die Arbeitszeit
  assert.equal(canReportSick({ date: '2026-07-09', today: SICK_TODAY, meta: { ...meta, window_max_known: false } }), false);
});

test('the sick dialog allows a to-date up to the end of the window, never before the start', () => {
  const at = (to, date = '2026-10-06') => sickDialogModel({ date, to, today: SICK_TODAY, meta: sickMeta(), getDay: days({}) });
  const model = at(undefined);
  assert.equal(model.from, '2026-10-06');
  assert.equal(model.to, '2026-10-06');
  assert.equal(model.maxTo, '2026-10-22');                             // heute + 14
  assert.equal(model.maxLabel, '22.10.2026');
  assert.equal(model.canSave, true);
  assert.equal(model.error, '');
  assert.deepEqual(at('2026-10-08').dates, ['2026-10-06', '2026-10-07', '2026-10-08']);
  assert.equal(at('2026-10-22').canSave, true);
  for (const to of ['2026-10-23', '2026-10-05', '', 'kaputt']) {
    const bad = at(to);
    assert.equal(bad.canSave, false, to);
    assert.equal(bad.error, 'Das Bis-Datum muss zwischen 06.10.2026 und 22.10.2026 liegen.', to);
    assert.deepEqual(bad.dates, [], to);
  }
  const older = sickDialogModel({ date: '2026-10-06', today: SICK_TODAY, meta: sickMeta({}, { window_ahead: null }), getDay: days({}) });
  assert.equal(older.maxTo, '2026-10-09');                             // älterer Desktop: heute + 1
});

test('a long range stops at 366 days, even when the window would reach further', () => {
  const model = sickDialogModel({ date: '2025-10-08', today: SICK_TODAY, meta: sickMeta({}, { window_days: 365 }), getDay: days({}) });
  assert.equal(model.maxTo, '2026-10-08');                             // 366 Tage ab dem 08.10.2025
});

test('the sick dialog refuses days with actual time and lists them', () => {
  const getDay = days({ '2026-10-07': live([SLOT]), '2026-10-08': live([], { deleted: true }), '2026-10-09': live([SLOT]) });
  const model = sickDialogModel({ date: '2026-10-06', to: '2026-10-10', today: SICK_TODAY, meta: sickMeta(), getDay });
  assert.equal(model.canSave, false);
  assert.deepEqual(model.blocked, ['2026-10-07', '2026-10-09']);
  assert.equal(model.error, 'An diesen Tagen ist bereits Arbeitszeit erfasst: 07.10.2026, 09.10.2026. '
    + 'Krankheit und Arbeitszeit schließen sich am selben Tag aus; zuerst die Einträge löschen oder einen anderen Zeitraum wählen.');
  const many = {};
  for (let day = 10; day <= 20; day += 1) many[`2026-10-${day}`] = live([SLOT]);
  const long = sickDialogModel({ date: '2026-10-10', to: '2026-10-20', today: SICK_TODAY, meta: sickMeta(), getDay: days(many) });
  assert.match(long.error, /: 10\.10\.2026, .*, 17\.10\.2026 … und 3 weitere\. /);
});

test('the reservation checkbox shows only with reservations at the desktop and in the range, today or later', () => {
  const plans = reservations({ '2026-10-07': reserved([RES_SLOT]), '2026-10-09': reserved([RES_SLOT]),
    '2026-10-10': reserved([], { deleted: true }) });
  const at = (from, to, meta = sickMeta()) => sickDialogModel({ date: from, to, today: SICK_TODAY, meta, getDay: days({}), getReservation: plans })
    .reservations;
  assert.deepEqual(at('2026-10-08', '2026-10-10'), { visible: true, dates: ['2026-10-09'], label: SICK_RESERVATION_TEXT });
  assert.equal(SICK_RESERVATION_TEXT, 'Reservierungen in diesem Zeitraum löschen');
  assert.equal(at('2026-10-10', '2026-10-12').visible, false);         // im Zeitraum keine (nur ein Tombstone)
  assert.equal(at('2026-10-06', '2026-10-07').visible, false);         // vergangen: das Handy zeigt sie nicht
  assert.equal(at('2026-10-08', '2026-10-10', sickMeta({}, { reservations_enabled: false })).visible, false);
});

test('reservations on days that were sick before are not offered, and the label says so', () => {
  const plans = reservations({ '2026-10-09': reserved([RES_SLOT]), '2026-10-10': reserved([RES_SLOT]) });
  const meta = sickMeta({ '2026-10-10': sickRecord(450), '2026-10-12': sickRecord(0, { deleted: true }) });
  const model = sickDialogModel({ date: '2026-10-08', to: '2026-10-12', today: SICK_TODAY, meta, getDay: days({}), getReservation: plans });
  assert.deepEqual(model.reservations, { visible: true, dates: ['2026-10-09'], label: SICK_RESERVATION_TEXT_NEW_DAYS });
  assert.equal(SICK_RESERVATION_TEXT_NEW_DAYS, 'Reservierungen an den neu krank gemeldeten Tagen löschen');
  const onlySick = sickDialogModel({ date: '2026-10-08', to: '2026-10-10', today: SICK_TODAY,
    meta: sickMeta({ '2026-10-09': sickRecord(450), '2026-10-10': sickRecord(450) }), getDay: days({}), getReservation: plans });
  assert.equal(onlySick.reservations.visible, false);
  // ein Tombstone war kein Krankheitstag: „in diesem Zeitraum“ bleibt richtig
  const tomb = sickDialogModel({ date: '2026-10-11', to: '2026-10-12', today: SICK_TODAY, meta, getDay: days({}),
    getReservation: reservations({ '2026-10-12': reserved([RES_SLOT]) }) });
  assert.deepEqual(tomb.reservations, { visible: true, dates: ['2026-10-12'], label: SICK_RESERVATION_TEXT });
});

test('the removal text names the whole block', () => {
  assert.equal(sickRemovalText({ from: '2026-10-05', to: '2026-10-09', dates: [] }),
    'Die Krankheit vom 05.10.2026 bis 09.10.2026 wird gelöscht (beim nächsten Abgleich auch am Desktop).');
  assert.equal(sickRemovalText({ from: '2026-10-05', to: '2026-10-05', dates: [] }),
    'Die Krankheit vom 05.10.2026 wird gelöscht (beim nächsten Abgleich auch am Desktop).');
});

test('a sick day locks the reservation too, with the same way out; other days stay free', () => {
  const meta = sickMeta({ '2026-10-05': sickRecord(450), '2026-05-04': sickRecord(null) });
  const model = reservationLock({ date: '2026-10-05', meta });
  assert.deepEqual(model, { kind: 'sick', action: 'remove-sick', buttonText: 'Krankheit entfernen',
    text: 'An diesem Tag bist du krank gemeldet.' });
  assert.equal(reservationLock({ date: '2026-05-04', meta }).kind, 'sick');          // 0 Minuten: ebenfalls gesperrt
  assert.equal(reservationLock({ date: '2026-10-06', meta }), null);
  assert.equal(reservationLock({ date: '2026-10-05', meta: sickMeta({ '2026-10-05': sickRecord(450) }, { sick_capable: false }) }), null);
  assert.equal(reservationLock({ date: '2026-10-05', meta: sickMeta({ '2026-10-05': { ...sickRecord(450), deleted: true } }) }), null);
});

// --- Check-in: laufende Schicht in Woche, Hinweis, Trennen ----------------------------------------------

const SHIFT = { date: '2026-10-08', slot: { start: '09:00', end: '12:00', kategorie: 'Projekt', pause: 0 }, started: '09:05', pause: 0 };
const shiftWeek = (reservationMap, shift, extra = {}) => weekModel({
  getDay: days(extra.days ?? {}), anchor: '2026-10-08', today: '2026-10-08',
  getReservation: reservations(reservationMap), reservationsEnabled: true, shift });

test('the week shows the running shift instead of its open slot', () => {
  const week = shiftWeek({ '2026-10-08': reserved([RES_SLOT, { start: '13:00', end: '15:00', kategorie: 'Projekt' }]) }, SHIFT);
  const day = week.days[3];

  assert.deepEqual(day.running, { text: '● läuft seit 09:05 · Projekt' });
  assert.deepEqual(day.reservation.slots, ['13:00–15:00 · Projekt']);
  assert.equal(week.days.filter((d) => d.running).length, 1);
});

test('a shift without matching slot shows as its own line', () => {
  const week = shiftWeek({}, SHIFT);

  assert.deepEqual(week.days[3].running, { text: '● läuft seit 09:05 · Projekt' });
  assert.equal(week.days[3].reservation, null);
  assert.equal(week.days[3].addHint, '');
});

test('a shift on a past day shows its line even where reservations are hidden', () => {
  const past = { ...SHIFT, date: '2026-10-07' };
  const week = shiftWeek({ '2026-10-07': reserved([RES_SLOT]) }, past);

  assert.equal(week.days[2].reservationVisible, false);
  assert.deepEqual(week.days[2].running, { text: '● läuft seit 09:05 · Projekt' });
  assert.equal(week.days[2].addHint, '');
  assert.equal(week.days[3].running, null);
});

test('the shift is not counted in the week total and keeps its slot pending', () => {
  const map = { '2026-10-08': reserved([RES_SLOT]) };
  const without = shiftWeek(map, null);
  const running = shiftWeek(map, SHIFT);

  assert.equal(running.totalMinutes, without.totalMinutes);
  assert.equal(running.pendingMinutes, without.pendingMinutes);
  assert.ok(running.pendingMinutes > 0);
});

test('without a shift the week model is unchanged', () => {
  const map = { '2026-10-08': reserved([RES_SLOT]) };
  const base = weekModel({ getDay: days({}), anchor: '2026-10-08', today: '2026-10-08',
    getReservation: reservations(map), reservationsEnabled: true });
  const nulled = shiftWeek(map, null);

  assert.deepEqual(nulled.days.map(({ running, ...rest }) => rest), base.days.map(({ running, ...rest }) => rest));
  assert.ok(nulled.days.every((d) => d.running === null));
});

test('the missing checkout hint appears only for a past shift and is not dismissible', () => {
  const find = (over) => hintsModel({ ...none, ...over }).find((hint) => hint.id === 'checkout');

  assert.equal(find({}), undefined);
  assert.equal(find({ missingCheckout: null }), undefined);
  const hint = find({ missingCheckout: { date: '2026-10-07', text: 'Check-out vom Mi 07.10. fehlt' } });
  assert.deepEqual(hint, { id: 'checkout', kind: 'warn', text: 'Check-out vom Mi 07.10. fehlt', action: 'checkout' });
});

test('the unpair dialog names a running shift', () => {
  const model = unpairDialogModel({ ...unpairInput(), running: SHIFT });

  assert.equal(model.runningText, 'Ein laufender Check-in (Projekt, seit 09:05) wird gelöscht.');
  assert.equal(unpairDialogModel(unpairInput()).runningText, null);
  assert.equal(unpairDialogModel({ ...unpairInput(), running: { ...SHIFT, slot: { ...SHIFT.slot, kategorie: '' } } }).runningText,
    'Ein laufender Check-in (seit 09:05) wird gelöscht.');
});

// --- „Speichern“ mit zwei Reitern (#693) -------------------------------------------------------------

/** Ein Editor zum Mitschreiben: welche Reiter wurden gespeichert, in welcher Reihenfolge? */
function tabs({ active, work = false, reservation = false, invalid = [], failing = {} }) {
  const saved = [];
  return { saved, run: () => saveEditorTabs({
    active, edited: { work, reservation },
    check: (kind) => ({ ok: !invalid.includes(kind) }),
    save: async (kind) => { if (failing[kind]) return failing[kind]; saved.push(kind); return null; },
  }) };
}

test('saving writes the open tab even when nothing was changed (accepting the prefill)', async () => {
  const editor = tabs({ active: 'work' });
  assert.deepEqual(await editor.run(), { saved: ['work'], stop: null });
});

test('saving also writes the other tab when it was changed, in either direction', async () => {
  for (const active of ['work', 'reservation']) {
    const editor = tabs({ active, work: true, reservation: true });
    assert.deepEqual(await editor.run(), { saved: ['work', 'reservation'], stop: null });
    assert.deepEqual(editor.saved, ['work', 'reservation']);
  }
  const untouched = tabs({ active: 'reservation', reservation: true });
  await untouched.run();
  assert.deepEqual(untouched.saved, ['reservation']);
});

test('an invalid tab stops everything before anything is written; the open tab is named first', async () => {
  const other = tabs({ active: 'reservation', work: true, reservation: true, invalid: ['work'] });
  assert.deepEqual(await other.run(), { saved: [], stop: { kind: 'work', invalid: true, message: '' } });
  const both = tabs({ active: 'reservation', work: true, reservation: true, invalid: ['work', 'reservation'] });
  assert.equal((await both.run()).stop.kind, 'reservation');
  assert.deepEqual([...other.saved, ...both.saved], []);
});

test('an invalid tab that is neither open nor changed does not block saving', async () => {
  const editor = tabs({ active: 'work', work: true, invalid: ['reservation'] });
  assert.equal((await editor.run()).stop, null);
});

test('a failed write names its tab and keeps what is already saved', async () => {
  const editor = tabs({ active: 'work', work: true, reservation: true, failing: { reservation: 'Gesperrt' } });
  assert.deepEqual(await editor.run(), { saved: ['work'], stop: { kind: 'reservation', invalid: false, message: 'Gesperrt' } });
});

test('the clear question names unsaved changes in the other tab', () => {
  assert.equal(otherTabWarning('work', { work: true, reservation: false }), '');
  assert.equal(otherTabWarning('work', { work: false, reservation: true }), ' Ungespeicherte Änderungen im Reiter „Reservierung“ gehen dabei verloren.');
  assert.equal(otherTabWarning('reservation', { work: true, reservation: false }), ' Ungespeicherte Änderungen im Reiter „Arbeitszeit“ gehen dabei verloren.');
});
