// pwa/test/reminders-plan.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { MAX_ITEMS, planReminders, signature } from '../reminders-plan.js';
import { localIsoDate } from '../minutes.js';

const cases = JSON.parse(readFileSync(new URL('./fixtures/reminder-plan-cases.json', import.meta.url)));

/** 'YYYY-MM-DDTHH:MM' als lokale Wanduhrzeit des Rechners. */
const wall = (text) => {
  const [date, time] = text.split('T');
  const [y, m, d] = date.split('-').map(Number);
  const [h, mi] = time.split(':').map(Number);
  return new Date(y, m - 1, d, h, mi);
};
const wallText = (date) => `${localIsoDate(date)}T${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
const block = (c) => ({
  reservation: { enabled: c.reservation_enabled !== false, minutes_before: c.minutes_before },
  send: { enabled: c.send_at.length > 0, at: c.send_at },
});

for (const c of cases) {
  test(`plan: ${c.name}`, () => {
    const items = planReminders({ reservations: c.reservations, entries: c.entries, reminders: block(c), now: wall(c.now) });
    assert.deepEqual(
      items.map((i) => ({ kind: i.kind, date: i.date, category: i.category, end: i.end, fire: wallText(i.fireAt) })),
      c.expected);
    // Die Ids hängen an der Position des Slots in der Reservierung des Tages.
    assert.deepEqual(items.map((i) => i.id), c.expected.map((e) => {
      const index = c.reservations[e.date].slots.findIndex((s) => s.kategorie.trim() === e.category && s.end === e.end);
      return `r${e.date.replace(/-/g, '')}-${index}-${e.kind === 'missed' ? 'm' : 'u'}`;
    }));
  });
}

const slot = (start, end) => ({ slots: [{ start, end, kategorie: 'Projekt' }], deleted: false });
const reminders = { reservation: { enabled: true, minutes_before: 15 }, send: { enabled: false, at: [] } };

test('send reminders come from the desktop list, only future and only when enabled', () => {
  const now = wall('2026-10-22T08:00');
  const at = ['2026-10-22T05:00:00Z', '2026-11-01T07:00:00Z'];
  const on = planReminders({ reservations: {}, entries: {}, reminders: { ...reminders, send: { enabled: true, at } }, now: new Date('2026-10-22T06:00:00Z') });
  assert.deepEqual(on.map((i) => [i.kind, i.fireAt.toISOString()]), [['send', '2026-11-01T07:00:00.000Z']]);
  const off = planReminders({ reservations: {}, entries: {}, reminders: { ...reminders, send: { enabled: false, at } }, now });
  assert.deepEqual(off, []);
});

test('ids are unique and valid for the relay', () => {
  const reservations = { '2026-10-22': { slots: [
    { start: '09:00', end: '10:00', kategorie: 'A' }, { start: '10:00', end: '11:00', kategorie: 'B' }], deleted: false } };
  const items = planReminders({ reservations, entries: {}, reminders, now: wall('2026-10-22T08:00') });
  assert.equal(items.length, 4);
  assert.equal(new Set(items.map((i) => i.id)).size, 4);
  for (const item of items) assert.match(item.id, /^[A-Za-z0-9_-]{1,64}$/);
});

test('with more than 200 items the earliest ones stay, in order', () => {
  const reservations = {};
  const at = Array.from({ length: 300 }, (_, i) => new Date(Date.UTC(2026, 10, 1, 0, i)).toISOString().replace(/\.\d+Z$/, 'Z'));
  const items = planReminders({
    reservations, entries: {}, reminders: { ...reminders, send: { enabled: true, at } }, now: new Date('2026-10-22T06:00:00Z'),
  });
  assert.equal(items.length, MAX_ITEMS);
  assert.equal(items[0].fireAt.toISOString(), '2026-11-01T00:00:00.000Z');
  assert.equal(items.at(-1).fireAt.toISOString(), '2026-11-01T03:19:00.000Z');
});

test('the signature changes with the plan and not with the order of input days', () => {
  const now = wall('2026-10-22T08:00');
  const a = planReminders({ reservations: { '2026-10-22': slot('09:00', '12:00') }, entries: {}, reminders, now });
  const b = planReminders({ reservations: { '2026-10-22': slot('09:00', '12:30') }, entries: {}, reminders, now });
  assert.notEqual(signature(a), signature(b));
  assert.equal(signature(a), signature([...a]));
  assert.equal(signature([]), signature([]));
});

test('slots with an unusable time are skipped instead of throwing', () => {
  const reservations = { '2026-10-22': { slots: [{ start: 'kaputt', end: '12:00', kategorie: 'Projekt' }], deleted: false } };
  assert.deepEqual(planReminders({ reservations, entries: {}, reminders, now: wall('2026-10-22T08:00') }), []);
});

test('nothing further than 89 days ahead is planned: the relay would refuse the whole schedule', () => {
  const now = new Date('2026-10-22T06:00:00Z');
  const at = ['2027-01-15T07:00:00Z', '2027-01-21T07:00:00Z'];     // +85 und +91 Tage
  const items = planReminders({ reservations: {}, entries: {}, reminders: { ...reminders, send: { enabled: true, at } }, now });
  assert.deepEqual(items.map((i) => i.fireAt.toISOString()), ['2027-01-15T07:00:00.000Z']);
});

// --- Check-in und Check-out (nur JS, die Fixture kennt die Arten nicht) ---
const ON = { enabled: true, remindIn: 0, remindOut: 0, offCategories: [], shift: null };
const NOW = wall('2026-10-22T08:00');
const reserved = (...slots) => ({ '2026-10-22': { slots, deleted: false } });
const R = (start, end, kategorie = 'Projekt') => ({ start, end, kategorie });
const plan = (over) => planReminders({ reservations: reserved(R('09:00', '10:00')), entries: {}, reminders, now: NOW, ...over });
const view = (items) => items.map((i) => [i.kind, wallText(i.fireAt)]);
const shiftOf = (over = {}) => ({ date: '2026-10-22', slot: { start: '09:00', end: '17:00', kategorie: 'Projekt', pause: 0 }, started: '09:05', pause: 0, ...over });

test('a disabled checkin leaves every fixture plan and its signature unchanged', () => {
  for (const c of cases) {
    const args = { reservations: c.reservations, entries: c.entries, reminders: block(c), now: wall(c.now) };
    const base = planReminders(args);
    for (const checkin of [{ enabled: false }, { enabled: false, remindIn: 0, remindOut: 0, offCategories: [], shift: null }]) {
      const items = planReminders({ ...args, checkin });
      assert.deepEqual(items, base, c.name);
      assert.equal(signature(items), signature(base), c.name);
    }
  }
});

test('with every fixture category switched off the plan equals the fixture', () => {
  for (const c of cases) {
    const names = new Set(Object.values(c.reservations).flatMap((d) => (d.slots ?? []).map((s) => s.kategorie)));
    const args = { reservations: c.reservations, entries: c.entries, reminders: block(c), now: wall(c.now) };
    assert.deepEqual(planReminders({ ...args, checkin: { ...ON, offCategories: [...names] } }), planReminders(args));
  }
});

test('checkin replaces upcoming for a check-in category and missed stays', () => {
  assert.deepEqual(view(plan({ checkin: ON })), [['checkin', '2026-10-22T09:00'], ['missed', '2026-10-22T10:00']]);
  const [checkin] = plan({ checkin: ON });
  assert.equal(checkin.id, 'r20261022-0-c');
  assert.equal(checkin.start, '09:00');
});

test('checkin with every offset fires at start + offset', () => {
  for (const offset of [-15, -10, -5, 0, 5, 10, 15]) {
    const [first] = plan({ checkin: { ...ON, remindIn: offset } });
    assert.equal(first.kind, 'checkin');
    assert.equal(first.fireAt.getTime(), wall('2026-10-22T09:00').getTime() + offset * 60000);
  }
});

test('an offset across midnight fires on the day before', () => {
  const items = plan({ reservations: reserved(R('00:05', '01:00')), now: wall('2026-10-21T08:00'), checkin: { ...ON, remindIn: -15 } });
  assert.deepEqual(view(items)[0], ['checkin', '2026-10-21T23:50']);
});

test('remindIn off gives no checkin but missed stays', () => {
  assert.deepEqual(view(plan({ checkin: { ...ON, remindIn: null } })), [['missed', '2026-10-22T10:00']]);
});

test('a running shift gets checkout at end + offset with every offset and its slot nothing else', () => {
  for (const offset of [-15, -10, -5, 0, 5, 10, 15]) {
    const items = plan({ reservations: reserved(R('09:00', '17:00')), checkin: { ...ON, remindOut: offset, shift: shiftOf() } });
    assert.deepEqual(view(items), [['checkout', wallText(new Date(wall('2026-10-22T17:00').getTime() + offset * 60000))]]);
    assert.equal(items[0].id, 'o20261022');
    assert.equal(items[0].start, '09:05');
    assert.equal(items[0].category, 'Projekt');
    assert.equal(items[0].end, '17:00');
  }
});

test('remindOut off keeps missed for the shift\'s slot', () => {
  const items = plan({ reservations: reserved(R('09:00', '17:00')), checkin: { ...ON, remindOut: null, shift: shiftOf() } });
  assert.deepEqual(view(items), [['missed', '2026-10-22T17:00']]);
});

test('checkout also when the feature or category was switched off', () => {
  const reservations = reserved(R('09:00', '17:00'));
  for (const off of [{ enabled: false }, { offCategories: ['Projekt'] }]) {
    const items = plan({ reservations, checkin: { ...ON, ...off, shift: shiftOf() } });
    assert.deepEqual(view(items), [['checkout', '2026-10-22T17:00']]);
  }
  const without = planReminders({ reservations: {}, entries: {}, reminders: null, now: NOW, checkin: { ...ON, enabled: false, shift: shiftOf() } });
  assert.deepEqual(view(without), [['checkout', '2026-10-22T17:00']]);
});

test('no slot ever has missed and checkout, or checkin and upcoming, at once', () => {
  const reservations = reserved(R('09:00', '17:00'), R('17:00', '18:00', 'Andere'), R('18:00', '19:00', 'Projekt'));
  for (const remindOut of [null, 0]) for (const enabled of [true, false]) {
    const items = plan({ reservations, checkin: { ...ON, enabled, remindOut, shift: shiftOf() } });
    for (const idx of [0, 1, 2]) {
      const k = items.filter((i) => i.id.startsWith(`r20261022-${idx}-`)).map((i) => i.kind);
      assert.ok(!(k.includes('checkin') && k.includes('upcoming')));
    }
    assert.ok(!(items.some((i) => i.id === 'r20261022-0-m') && items.some((i) => i.kind === 'checkout')));
  }
});

test('nothing in the past', () => {
  const items = plan({ reservations: reserved(R('09:00', '09:20')), now: wall('2026-10-22T09:30'), checkin: { ...ON, shift: shiftOf({ slot: { start: '09:00', end: '09:20', kategorie: 'Projekt', pause: 0 } }) } });
  assert.deepEqual(items, []);
});

test('without a reminders block only checkin and checkout are planned', () => {
  const reservations = reserved(R('09:00', '10:00'), R('11:00', '12:00', 'Andere'));
  const items = plan({ reminders: null, reservations, checkin: { ...ON, shift: shiftOf({ slot: { start: '11:00', end: '12:00', kategorie: 'Andere', pause: 0 } }) } });
  assert.deepEqual(view(items), [['checkin', '2026-10-22T09:00'], ['checkout', '2026-10-22T12:00']]);
  assert.deepEqual(planReminders({ reservations, entries: {}, reminders: null, now: NOW, checkin: { ...ON, enabled: false } }), []);
});

test('a slot of another category keeps upcoming and missed', () => {
  const items = plan({ reservations: reserved(R('09:00', '10:00', 'Andere')), checkin: { ...ON, offCategories: ['Andere'] } });
  assert.deepEqual(view(items), [['upcoming', '2026-10-22T09:45'], ['missed', '2026-10-22T10:00']]);
});

test('a shift stands for its slot only on its own day', () => {
  const reservations = { ...reserved(R('09:00', '17:00')), '2026-10-23': { slots: [R('09:00', '17:00')], deleted: false } };
  const items = plan({ reservations, checkin: { ...ON, remindIn: null, shift: shiftOf({ date: '2026-10-23' }) } });
  assert.deepEqual(view(items).filter(([k]) => k === 'missed'), [['missed', '2026-10-22T17:00']]);
});

test('signature of a plan without start is unchanged', () => {
  const items = plan({});
  assert.equal(signature(items), items.map((i) => `${i.id}@${i.fireAt.getTime()}:${i.kind}:${i.category}:${i.end}`).join('|'));
  assert.match(signature(plan({ checkin: ON })), /:09:00\|/);
});

test('a check-in after end + remindOut gets checkout at the planned end', () => {
  const items = plan({ reservations: reserved(R('09:00', '17:00')), now: wall('2026-10-22T16:51'),
    checkin: { ...ON, remindOut: -15, shift: shiftOf({ started: '16:50' }) } });
  assert.deepEqual(view(items), [['checkout', '2026-10-22T17:00']]);
});

test('a replan after the checkout fired adds nothing for the shift\'s slot', () => {
  const items = plan({ reservations: reserved(R('09:00', '17:00')), now: wall('2026-10-22T17:01'),
    checkin: { ...ON, remindOut: -15, shift: shiftOf({ started: '16:50' }) } });
  assert.deepEqual(items, []);
});
