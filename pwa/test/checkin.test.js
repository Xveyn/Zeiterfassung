// pwa/test/checkin.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  CHECKIN_OFFSETS, buildShift, categoryChecksIn, checkinOffsetOptions, checkinPageModel, checkinPlanInput,
  checkinPromptModel, checkinRows, checkinSettings, checkinStatus, checkoutModel, checkoutNotes, cleanShift,
  findCheckinRow, forgottenCheckout, normalizeCheckinOffset, offsetFromOption, remindersNeedPush, runningHint,
  runningWeekText, shiftPause, shiftStandsFor, withoutShiftSlot,
} from '../checkin.js';

const TODAY = '2026-12-09';
const PLAN = { start: '08:00', end: '12:00', kategorie: 'Projekt', pause: 0 };
const OTHER = { start: '13:00', end: '17:00', kategorie: 'Intern', pause: 0 };
const meta = (extra = {}) => ({
  checkin_enabled: true, reservations_enabled: true, categories: ['Projekt', 'Intern', 'Support', 'X'], ...extra,
});
const reservation = (...slots) => ({ slots, deleted: false });
const rows = (over = {}) => checkinRows({
  date: TODAY, today: TODAY, meta: meta(), reservation: reservation(PLAN, OTHER), day: null, ...over,
});
const SHIFT = { date: TODAY, slot: PLAN, started: '08:05', pause: 0 };

test('a slot of today with an enabled category is ready', () => {
  const result = rows();
  assert.deepEqual(result.map((r) => [r.index, r.state, r.text]),
    [[0, 'ready', '08:00–12:00 · Projekt'], [1, 'ready', '13:00–17:00 · Intern']]);
  assert.equal(result[0].slot, PLAN);
});

test('with the feature off there are no rows', () => {
  assert.deepEqual(rows({ meta: meta({ checkin_enabled: false }) }), []);
});

test('a slot without category is never offered', () => {
  const result = rows({ reservation: reservation({ ...PLAN, kategorie: '' }, { ...OTHER, kategorie: '  ' }) });
  assert.deepEqual(result, []);
});

test('a switched-off category is not offered', () => {
  const result = rows({ meta: meta({ checkin_off_categories: ['Projekt'] }) });
  assert.deepEqual(result.map((r) => r.index), [1]);
});

test('a slot already done by an Ist-Zeit of the same category is not offered', () => {
  const day = { slots: [{ start: '08:10', end: '11:50', kategorie: 'Projekt', pause: 0 }], deleted: false };
  assert.deepEqual(rows({ day }).map((r) => r.index), [1]);
  assert.deepEqual(rows({ day: { ...day, deleted: true } }).map((r) => r.index), [0, 1]);
});

test('only today: tomorrow and yesterday give no rows', () => {
  assert.deepEqual(rows({ date: '2026-12-10' }), []);
  assert.deepEqual(rows({ date: '2026-12-08' }), []);
});

test('a sick day gives no rows', () => {
  const sick = { [TODAY]: { deleted: false } };
  assert.deepEqual(rows({ meta: meta({ sick_capable: true, sick }) }), []);
  assert.equal(rows({ meta: meta({ sick_capable: true, sick: { [TODAY]: { deleted: true } } }) }).length, 2);
  assert.equal(rows({ meta: meta({ sick_capable: false, sick }) }).length, 2);
});

test('without visible reservations, or with a missing, deleted or empty reservation there are no rows', () => {
  assert.deepEqual(rows({ meta: meta({ reservations_enabled: false }) }), []);
  assert.deepEqual(rows({ reservation: null }), []);
  assert.deepEqual(rows({ reservation: { slots: [PLAN], deleted: true } }), []);
  assert.deepEqual(rows({ reservation: reservation() }), []);
});

test('while a shift runs the other slots are blocked and its own slot is gone', () => {
  const result = rows({ meta: meta({ checkin_shift: SHIFT }) });
  assert.deepEqual(result.map((r) => [r.index, r.state]), [[1, 'blocked']]);
});

test('the row index is the position in reservation.slots', () => {
  const result = rows({ reservation: reservation({ ...OTHER, kategorie: '' }, OTHER, PLAN) });
  assert.deepEqual(result.map((r) => r.index), [1, 2]);
  assert.equal(findCheckinRow(result, { start: '08:00', end: '12:00' }).index, 2);
  assert.equal(findCheckinRow(result, { start: '09:00', end: '12:00' }), null);
});

test('shiftPause takes the planned pause when > 0, else the category default', () => {
  const defaults = { pause: 30, weekdays: {}, category_times: { Projekt: { pause: 45 } } };
  assert.equal(shiftPause({ kategorie: 'Projekt', pause: 20 }, defaults, TODAY), 20);
  assert.equal(shiftPause({ kategorie: 'Projekt', pause: 0 }, defaults, TODAY), 45);
  assert.equal(shiftPause({ kategorie: 'Intern' }, defaults, TODAY), 30);
  assert.equal(shiftPause({ kategorie: 'Projekt', pause: 0 }, null, TODAY), 0);
  const shift = buildShift({ date: TODAY, slot: PLAN, started: '08:05', defaults });
  assert.deepEqual(shift, { date: TODAY, slot: PLAN, started: '08:05', pause: 45 });
});

test('checkoutModel ends now (snapped) today and at the planned end for a past day', () => {
  const lock = { locked: false };
  const input = { shift: { ...SHIFT, pause: 15 }, meta: meta(), day: null, today: TODAY, nowTime: '11:58', lock };
  assert.deepEqual(checkoutModel(input), {
    title: 'Check-out', start: '08:05', end: '12:00', pause: '15', kategorie: 'Projekt', notes: false, lock,
  });
  assert.equal(checkoutModel({ ...input, nowTime: '11:46' }).end, '11:45');
  assert.equal(checkoutModel({ ...input, today: '2026-12-10', nowTime: '07:00' }).end, '12:00');
});

test('checkoutNotes only for a day without slots or with known notes, and only with slot_notes', () => {
  const slots = [{ start: '08:00', end: '09:00', kategorie: 'A', pause: 0 }];
  assert.equal(checkoutNotes({ slot_notes: false }, null), false);
  assert.equal(checkoutNotes({ slot_notes: true }, null), true);
  assert.equal(checkoutNotes({ slot_notes: true }, { slots: [], deleted: false }), true);
  assert.equal(checkoutNotes({ slot_notes: true }, { slots, deleted: true }), true);
  assert.equal(checkoutNotes({ slot_notes: true }, { slots, deleted: false, notes_known: false }), false);
  assert.equal(checkoutNotes({ slot_notes: true }, { slots, deleted: false, notes_known: true }), true);
});

test('forgottenCheckout names a past day and is null for today', () => {
  const past = { ...SHIFT, date: '2026-12-07' };
  assert.deepEqual(forgottenCheckout({ shift: past, today: TODAY }), { date: '2026-12-07', text: 'Check-out vom Mo 07.12. fehlt' });
  assert.equal(forgottenCheckout({ shift: SHIFT, today: TODAY }), null);
});

test('checkinStatus counts enabled categories and flags reminders without push', () => {
  assert.deepEqual(checkinStatus({ meta: meta({ checkin_enabled: false }), pushState: 'on' }), { status: 'Aus', attention: null });
  assert.deepEqual(checkinStatus({ meta: meta(), pushState: 'on' }), { status: 'An · alle Kategorien', attention: null });
  assert.deepEqual(checkinStatus({ meta: meta({ checkin_off_categories: ['X', 'Support'] }), pushState: 'off' }),
    { status: 'An · 2 von 4 Kategorien', attention: 'info' });
  assert.equal(checkinStatus({ meta: meta({ checkin_remind_in: null, checkin_remind_out: null }), pushState: 'off' }).attention, null);
  assert.equal(checkinStatus({ meta: meta({ checkin_enabled: false }), pushState: 'off' }).attention, null);
  assert.equal(remindersNeedPush(checkinSettings(meta()), 'denied'), true);
});

test('checkinPageModel and checkinPlanInput', () => {
  const m = meta({ checkin_remind_in: -5, checkin_remind_out: null, checkin_off_categories: ['X'], checkin_shift: SHIFT });
  const page = checkinPageModel({ meta: m, pushState: 'off' });
  assert.equal(page.remindIn, '-5');
  assert.equal(page.remindOut, 'off');
  assert.equal(page.needsPush, true);
  assert.deepEqual(page.categories.map((c) => c.on), [true, true, true, false]);
  assert.equal(page.options.length, 8);
  assert.deepEqual(checkinPlanInput(m), { enabled: true, remindIn: -5, remindOut: null, offCategories: ['X'], shift: SHIFT });
});

test('cleanShift rejects every malformed shift', () => {
  assert.deepEqual(cleanShift(SHIFT), SHIFT);
  assert.deepEqual(cleanShift({ ...SHIFT, extra: 1 }), SHIFT);
  const bad = [
    null, 'x', [], {}, { ...SHIFT, date: '2026-13-40' }, { ...SHIFT, date: 5 }, { ...SHIFT, started: '8:05' },
    { ...SHIFT, started: '25:00' }, { ...SHIFT, pause: -1 }, { ...SHIFT, pause: 1.5 }, { ...SHIFT, slot: null },
    { ...SHIFT, slot: { ...PLAN, start: 'x' } }, { ...SHIFT, slot: { ...PLAN, end: '' } },
    { ...SHIFT, slot: { ...PLAN, kategorie: 3 } }, { ...SHIFT, slot: { ...PLAN, pause: 'a' } },
  ];
  for (const raw of bad) assert.equal(cleanShift(raw), null, JSON.stringify(raw));
});

test('offset options and normalisation', () => {
  assert.deepEqual(CHECKIN_OFFSETS, [null, -15, -10, -5, 0, 5, 10, 15]);
  const options = checkinOffsetOptions();
  assert.deepEqual(options.map((o) => o.value), ['off', '-15', '-10', '-5', '0', '5', '10', '15']);
  assert.deepEqual(options.map((o) => o.label), ['Aus', '15 Minuten vorher', '10 Minuten vorher', '5 Minuten vorher',
    'Pünktlich', '5 Minuten danach', '10 Minuten danach', '15 Minuten danach']);
  assert.equal(offsetFromOption('off'), null);
  assert.equal(offsetFromOption('-10'), -10);
  assert.equal(offsetFromOption('7'), 0);
  assert.equal(offsetFromOption('zz'), 0);
  assert.equal(normalizeCheckinOffset(null), null);
  assert.equal(normalizeCheckinOffset(5), 5);
  assert.equal(normalizeCheckinOffset(7), 0);
  assert.equal(normalizeCheckinOffset('5'), 0);
  assert.equal(normalizeCheckinOffset(undefined), 0);
});

test('withoutShiftSlot drops exactly the slot shiftStandsFor picks', () => {
  const res = reservation(OTHER, PLAN);
  assert.equal(shiftStandsFor(res.slots, [], SHIFT, TODAY), 1);
  assert.deepEqual(withoutShiftSlot(res, null, SHIFT, TODAY).slots, [OTHER]);
  assert.equal(withoutShiftSlot(res, null, null, TODAY), res);
  assert.equal(withoutShiftSlot(res, null, SHIFT, '2026-12-10'), res);
  assert.equal(withoutShiftSlot(null, null, SHIFT, TODAY), null);
  // ein erledigter Slot steht nicht mehr offen
  const done = { slots: [{ start: '09:00', end: '10:00', kategorie: 'Projekt', pause: 0 }], deleted: false };
  assert.equal(shiftStandsFor(res.slots, done.slots, SHIFT, TODAY), -1);
  assert.equal(withoutShiftSlot(res, done, SHIFT, TODAY), res);
});

test('texts of the running shift and of the prompt', () => {
  assert.equal(runningWeekText(SHIFT), '● läuft seit 08:05 · Projekt');
  assert.equal(runningHint(SHIFT), 'Läuft seit 08:05 · Projekt');
  assert.equal(runningHint({ ...SHIFT, slot: { ...PLAN, kategorie: '' } }), 'Läuft seit 08:05');
  assert.deepEqual(checkinPromptModel({ shift: { slot: PLAN }, nowTime: '08:07' }),
    { title: 'Check-in', start: '08:05', slotText: '08:00–12:00 · Projekt' });
  assert.equal(categoryChecksIn({ enabled: true, offCategories: [] }, ' Projekt '), true);
});

test('a shift of another day blocks but does not hide today\'s matching slot', () => {
  const yesterday = { ...SHIFT, date: '2026-12-08' };
  const result = rows({ meta: meta({ checkin_shift: yesterday }) });
  assert.deepEqual(result.map((r) => [r.index, r.state]), [[0, 'blocked'], [1, 'blocked']]);
});

test('shiftStandsFor returns -1 for a shift of another day', () => {
  const slots = [PLAN, OTHER];
  assert.equal(shiftStandsFor(slots, [], { ...SHIFT, date: '2026-12-08' }, TODAY), -1);
  assert.equal(shiftStandsFor(slots, [], null, TODAY), -1);
  assert.equal(shiftStandsFor(slots, [], SHIFT, TODAY), 0);
});
