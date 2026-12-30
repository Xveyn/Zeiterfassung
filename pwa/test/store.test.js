// pwa/test/store.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { readFileSync } from 'node:fs';
import { parseSyncResponse } from '../sync.js';
import { pendingReservationMinutes } from '../reservations.js';
import { CheckinError, MAX_WRITE_ATTEMPTS, Store } from '../store.js';
import { createMemoryAdapter, createMemoryBackend } from '../memory-adapter.js';
import { StaleWriteError, WipedError } from '../write-guard.js';
import { createVaultAdapter, memoryVaultKeyStore } from '../vault.js';
import { daySave, editorRows } from '../view-model.js';

const SLOT = { start: '08:00', end: '12:00', pause: 0, kategorie: 'Projekt' };
const OTHER = { start: '13:00', end: '17:00', pause: 0, kategorie: '' };

function clock(startIso = '2026-10-08T12:00:00Z') {
  let current = new Date(startIso);
  const now = () => new Date(current);
  now.set = (iso) => { current = new Date(iso); };
  now.advance = (ms) => { current = new Date(current.getTime() + ms); };
  return now;
}

async function make({ adapter = createMemoryAdapter(), now = clock() } = {}) {
  const store = new Store(adapter, now);
  await store.load();
  await store.setMeta({ device_id: 'phone-0001', token: 'T0', address: { host: '192.168.1.20', port: 17654 } });
  return { store, adapter, now };
}

function parsedResponse(over = {}) {
  return {
    protocol: 1, server_time: '2026-10-08T12:00:00Z', last_pull_at: '2026-10-08T12:00:00Z',
    excluded: false, window_days: 90, window_max: 365, entries: {}, conflicts: [], categories: ['Projekt'],
    token: 'T1', expires_at: '2026-11-07T12:00:00Z', ...over,
  };
}

const remoteDay = (slots = [OTHER], over = {}) => ({
  slots, modified_at: '2026-10-07T20:00:00Z', device_id: 'DESK', deleted: false, ...over,
});

const TODAY = '2026-10-08';

// --- Erfassen -------------------------------------------------------------------------------------

test('saving a day marks it dirty and stamps it in UTC with the device id', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);

  const day = store.getDay('2026-10-07');
  assert.deepEqual(day.slots, [SLOT]);
  assert.equal(day.dirty, true);
  assert.equal(day.deleted, false);
  assert.equal(day.modified_at, '2026-10-08T12:00:00Z');
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'], {
    slots: [SLOT], modified_at: '2026-10-08T12:00:00Z', device_id: 'phone-0001', deleted: false });
});

test('saving identical slots changes nothing, even in another order', async () => {
  const { store, now } = await make();
  await store.saveDay('2026-10-07', [SLOT, OTHER]);
  const before = store.snapshotDirty();
  now.advance(60000);

  await store.saveDay('2026-10-07', [OTHER, SLOT]);

  assert.deepEqual(store.snapshotDirty(), before);
});

test('a day is stored in chronological order, however the rows were entered (#520)', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [OTHER, SLOT]);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, [SLOT, OTHER]);
});

test('modified_at never runs backwards: at least one second after the previous stamp', async () => {
  const { store, now } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.saveDay('2026-10-07', [OTHER]);                       // gleiche Sekunde
  assert.equal(store.getDay('2026-10-07').modified_at, '2026-10-08T12:00:01Z');

  now.set('2026-10-08T11:00:00Z');                                  // Uhr zurückgestellt
  await store.saveDay('2026-10-07', [SLOT]);
  assert.equal(store.getDay('2026-10-07').modified_at, '2026-10-08T12:00:02Z');
});

test('clearing a day makes a dirty tombstone; clearing it again is a no-op', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.clearDay('2026-10-07');

  const day = store.getDay('2026-10-07');
  assert.equal(day.deleted, true);
  assert.deepEqual(day.slots, []);
  assert.equal(day.dirty, true);
  const snapshot = store.snapshotDirty();
  await store.clearDay('2026-10-07');
  assert.deepEqual(store.snapshotDirty(), snapshot);
  await store.clearDay('2026-10-01');                               // gab es nie
  assert.equal(store.getDay('2026-10-01'), null);
});

test('saving a day again after clearing revives it', async () => {
  const { store } = await make();
  await store.clearDay('2026-10-07');
  await store.saveDay('2026-10-07', [SLOT]);                        // nichts da: neuer Tag
  await store.clearDay('2026-10-07');
  await store.saveDay('2026-10-07', [SLOT]);
  assert.equal(store.getDay('2026-10-07').deleted, false);
});

test('days() is sorted', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.saveDay('2026-09-30', [SLOT]);
  await store.saveDay('2026-10-08', [SLOT]);
  assert.deepEqual(store.days(), ['2026-09-30', '2026-10-07', '2026-10-08']);
});

test('a day with an error is not sent until it is edited', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.saveDay('2026-10-06', [SLOT]);
  await store.markDayError('2026-10-07', 'abgelehnt');

  assert.deepEqual(Object.keys(store.snapshotDirty().entries), ['2026-10-06']);
  assert.equal(store.getDay('2026-10-07').error, 'abgelehnt');
  assert.equal(store.getDay('2026-10-07').dirty, true);              // bleibt „nicht übertragen“

  await store.saveDay('2026-10-07', [OTHER]);
  assert.equal(store.getDay('2026-10-07').error, null);
  assert.deepEqual(Object.keys(store.snapshotDirty().entries).sort(), ['2026-10-06', '2026-10-07']);
});

// --- Antwort anwenden: Tage ------------------------------------------------------------------------

test('a sent day that stayed unchanged is replaced by the desktop state and becomes clean', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const snapshot = store.snapshotDirty();

  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([OTHER]) } }), snapshot, TODAY);

  const day = store.getDay('2026-10-07');
  assert.deepEqual(day.slots, [OTHER]);
  assert.equal(day.dirty, false);
  assert.deepEqual(store.dirtyDates(), []);
});

test('a day edited while the request was in flight stays local and dirty', async () => {
  const { store, now } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const snapshot = store.snapshotDirty();
  now.advance(5000);
  await store.saveDay('2026-10-07', [OTHER]);                       // während des Sendens

  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT]) } }), snapshot, TODAY);

  assert.deepEqual(store.getDay('2026-10-07').slots, [OTHER]);
  assert.equal(store.getDay('2026-10-07').dirty, true);
});

test('a day cleared while the request was in flight is not revived by the response', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const snapshot = store.snapshotDirty();
  await store.clearDay('2026-10-07');

  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT]) } }), snapshot, TODAY);

  assert.equal(store.getDay('2026-10-07').deleted, true);
  assert.equal(store.getDay('2026-10-07').dirty, true);
});

test('a dirty day that was not part of the request keeps the local version', async () => {
  const { store } = await make();
  const snapshot = store.snapshotDirty();                           // leer
  await store.saveDay('2026-10-07', [SLOT]);

  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([OTHER]) } }), snapshot, TODAY);

  assert.deepEqual(store.getDay('2026-10-07').slots, [SLOT]);
  assert.equal(store.getDay('2026-10-07').dirty, true);
});

test('a desktop day that is new to the phone is added clean', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ entries: { '2026-10-05': remoteDay() } }), store.snapshotDirty(), TODAY);
  assert.equal(store.getDay('2026-10-05').dirty, false);
  assert.deepEqual(store.getDay('2026-10-05').slots, [OTHER]);
});

test('a desktop tombstone arrives as a clean deleted day', async () => {
  const { store } = await make();
  await store.applyResponse(
    parsedResponse({ entries: { '2026-10-05': remoteDay([], { deleted: true }) } }), store.snapshotDirty(), TODAY);
  assert.equal(store.getDay('2026-10-05').deleted, true);
  assert.equal(store.getDay('2026-10-05').dirty, false);
});

// --- Antwort anwenden: Fenster ---------------------------------------------------------------------

async function withCleanDays(dates) {
  const made = await make();
  const entries = Object.fromEntries(dates.map((d) => [d, remoteDay()]));
  await made.store.applyResponse(parsedResponse({ entries }), made.store.snapshotDirty(), TODAY);
  return made;
}

test('a clean day inside the window that the response lacks is removed', async () => {
  const { store } = await withCleanDays(['2026-10-05', '2026-10-06']);
  await store.applyResponse(parsedResponse({ entries: { '2026-10-06': remoteDay() } }), store.snapshotDirty(), TODAY);
  assert.equal(store.getDay('2026-10-05'), null);
  assert.notEqual(store.getDay('2026-10-06'), null);
});

test('a dirty day that the response lacks is kept', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-05', [SLOT]);
  await store.applyResponse(parsedResponse(), { entries: {}, versions: {} }, TODAY);   // nicht mitgeschickt
  assert.equal(store.getDay('2026-10-05').dirty, true);
});

test('only the inner window is cleaned: the boundary days are never deleted by absence', async () => {
  // window_days 90, heute 2026-10-08 → Fenster 2026-07-10 … 2026-10-08;
  // innen: 2026-07-11 … 2026-10-07. Die Ränder gehören dem Desktop.
  const { store } = await withCleanDays(['2026-07-10', '2026-07-11', '2026-10-07', '2026-10-08']);
  await store.applyResponse(parsedResponse(), store.snapshotDirty(), TODAY);
  assert.notEqual(store.getDay('2026-07-10'), null);
  assert.equal(store.getDay('2026-07-11'), null);
  assert.equal(store.getDay('2026-10-07'), null);
  assert.notEqual(store.getDay('2026-10-08'), null);
});

test('clean days far outside the window are removed, dirty ones stay', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({
    entries: { '2026-06-01': remoteDay(), '2026-07-09': remoteDay(), '2026-10-10': remoteDay() } }),
    store.snapshotDirty(), TODAY);
  assert.equal(store.getDay('2026-06-01'), null);                    // weit außerhalb
  assert.notEqual(store.getDay('2026-07-09'), null);                 // eine Zeile Rand: bleibt
  assert.equal(store.getDay('2026-10-10'), null);                    // > heute + 1

  await store.saveDay('2026-05-01', [SLOT]);
  await store.applyResponse(parsedResponse(), { entries: {}, versions: {} }, TODAY);
  assert.equal(store.getDay('2026-05-01').dirty, true);
});

test('a sent day outside the window is clean afterwards but then pruned', async () => {
  const { store } = await make();
  await store.saveDay('2026-01-15', [SLOT]);
  const snapshot = store.snapshotDirty();
  await store.applyResponse(parsedResponse({ entries: { '2026-01-15': remoteDay([SLOT]) } }), snapshot, TODAY);
  assert.equal(store.getDay('2026-01-15'), null);
  assert.deepEqual(store.dirtyDates(), []);
});

test('excluded: a sent day the desktop dropped stays dirty so the next sync can send it again', async () => {
  // Das Handy schickt nur Tage, die es seit dem letzten Abgleich geändert hat — nie einen
  // veralteten. Verwirft der Desktop sie wegen `excluded` (Kompaktierung), ist das keine
  // Wiederbelebung, sondern echte Arbeit: sie darf nicht lokal gelöscht werden. Der nächste
  // Abgleich nimmt sie an (last_pull_at liegt dann hinter dem Watermark).
  const { store } = await make();
  await store.saveDay('2026-09-01', [SLOT]);
  const snapshot = store.snapshotDirty();
  await store.applyResponse(parsedResponse({ excluded: true }), snapshot, TODAY);
  assert.deepEqual(store.getDay('2026-09-01').slots, [SLOT]);
  assert.equal(store.getDay('2026-09-01').dirty, true);
  assert.equal(store.getMeta().excluded, true);
});

test('a sent day the desktop dropped without excluded (settled tombstone) is removed when unchanged', async () => {
  const { store } = await make();
  await store.saveDay('2026-09-01', [SLOT]);
  await store.clearDay('2026-09-01');
  const snapshot = store.snapshotDirty();
  await store.applyResponse(parsedResponse(), snapshot, TODAY);
  assert.equal(store.getDay('2026-09-01'), null);
});

test('a sent day the desktop dropped is kept when it was edited meanwhile', async () => {
  const { store, now } = await make();
  await store.saveDay('2026-09-01', [SLOT]);
  const snapshot = store.snapshotDirty();
  now.advance(5000);
  await store.saveDay('2026-09-01', [OTHER]);
  await store.applyResponse(parsedResponse({ excluded: true }), snapshot, TODAY);
  assert.deepEqual(store.getDay('2026-09-01').slots, [OTHER]);
});

// --- Antwort anwenden: Meta und Persistenz ---------------------------------------------------------

test('the response updates token, last_pull_at, categories, window and conflicts', async () => {
  const { store } = await make();
  const conflicts = [{ id: 'c1', date: '2026-10-05', versions: [] }];

  await store.applyResponse(parsedResponse({ conflicts, categories: ['A', 'B'], window_days: 60 }),
    store.snapshotDirty(), TODAY);

  const meta = store.getMeta();
  assert.equal(meta.token, 'T1');
  assert.equal(meta.token_expires_at, '2026-11-07T12:00:00Z');
  assert.equal(meta.last_pull_at, '2026-10-08T12:00:00Z');
  assert.deepEqual(meta.categories, ['A', 'B']);
  assert.equal(meta.window_days, 60);
  assert.deepEqual(meta.conflicts, conflicts);
  assert.equal(meta.excluded, false);
  assert.equal(meta.device_id, 'phone-0001');                        // bleibt
});

test('the response stores the defaults and the desktop info, and an older desktop clears them (#288)', async () => {
  const { store } = await make();
  const defaults = { pause: 30, weekdays: {}, category_times: {} };
  const desktop = { name: 'PC', version: '1.24.0', platform: 'Linux' };

  await store.applyResponse(parsedResponse({ defaults, desktop }), store.snapshotDirty(), TODAY);
  assert.deepEqual(store.getMeta().defaults, defaults);
  assert.deepEqual(store.getMeta().desktop, desktop);

  await store.applyResponse(parsedResponse({ defaults: null, desktop: { name: '', version: '', platform: '' } }),
    store.snapshotDirty(), TODAY);
  assert.equal(store.getMeta().defaults, null);
});

test('a store without the new meta fields starts with no defaults', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().defaults, null);
  assert.deepEqual(store.getMeta().desktop, { name: '', version: '', platform: '' });
});

test('days and the new token are written in one batch', async () => {
  const adapter = createMemoryAdapter();
  const batches = [];
  const original = adapter.batch.bind(adapter);
  adapter.batch = async (ops, options) => { batches.push(ops); return original(ops, options); };
  const { store } = await make({ adapter });
  await store.saveDay('2026-10-07', [SLOT]);
  batches.length = 0;

  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT]) } }),
    store.snapshotDirty(), TODAY);

  assert.equal(batches.length, 1);
  assert.ok(batches[0].some((op) => op.store === 'meta' && op.value.token === 'T1'));
  assert.ok(batches[0].some((op) => op.store === 'entries' && op.key === '2026-10-07'));
});

test('a new store over the same adapter restores days and meta', async () => {
  const { store, adapter } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.setMeta({ categories: ['X'] });

  const again = new Store(adapter, clock());
  await again.load();

  assert.deepEqual(again.getDay('2026-10-07').slots, [SLOT]);
  assert.equal(again.getDay('2026-10-07').dirty, true);
  assert.equal(again.getMeta().token, 'T0');
  assert.deepEqual(again.getMeta().categories, ['X']);
});

test('load() ignores junk records instead of crashing', async () => {
  const adapter = createMemoryAdapter();
  await adapter.batch([
    { store: 'entries', op: 'put', key: 'kein-datum', value: { entry: { slots: [] } } },
    { store: 'entries', op: 'put', key: '2026-10-07', value: 'text' },
    { store: 'entries', op: 'put', key: '2026-10-06', value: { entry: { slots: 'x' }, dirty_version: 1 } },
    { store: 'entries', op: 'put', key: '2026-10-05', value: {
      entry: { slots: [SLOT], modified_at: '2026-10-05T10:00:00Z', device_id: 'x', deleted: false },
      dirty_version: 2, synced_version: 1, error: null } },
    { store: 'meta', op: 'put', key: 'meta', value: 'kaputt' },
  ]);

  const store = new Store(adapter, clock());
  await store.load();

  assert.deepEqual(store.days(), ['2026-10-05']);
  assert.equal(store.getDay('2026-10-05').dirty, true);
  assert.deepEqual(store.getMeta().categories, []);                 // Standardwerte statt Müll
});

test('getMeta returns a copy', async () => {
  const { store } = await make();
  store.getMeta().token = 'gestohlen';
  assert.equal(store.getMeta().token, 'T0');
});

test('a write error from the adapter is thrown to the caller', async () => {
  const adapter = createMemoryAdapter();
  const { store } = await make({ adapter });
  adapter.batch = async () => { throw new Error('QuotaExceededError'); };
  await assert.rejects(store.saveDay('2026-10-07', [SLOT]), /QuotaExceededError/);
});

test('keys like __proto__ cannot pollute the prototype', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({
    entries: JSON.parse('{"__proto__": {"slots": [], "modified_at": "x", "device_id": "x", "deleted": false}}'),
  }), store.snapshotDirty(), TODAY);
  assert.equal({}.slots, undefined);
  assert.equal(store.getDay('__proto__'), null);
});

test('a day edited during the request is kept even far outside the window and even if the response lists it', async () => {
  const { store, now } = await make();
  await store.saveDay('2026-01-15', [SLOT]);
  const snapshot = store.snapshotDirty();
  now.advance(5000);
  await store.saveDay('2026-01-15', [OTHER]);                       // während des Sendens

  await store.applyResponse(parsedResponse({ entries: { '2026-01-15': remoteDay([SLOT]) } }), snapshot, TODAY);

  assert.deepEqual(store.getDay('2026-01-15').slots, [OTHER]);
  assert.equal(store.getDay('2026-01-15').dirty, true);
});

test('an error for an older version does not mark the newer edit', async () => {
  const { store, now } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const { versions } = store.snapshotDirty();
  now.advance(5000);
  await store.saveDay('2026-10-07', [OTHER]);                       // Änderung während des Sendens

  await store.markDayError('2026-10-07', 'abgelehnt', versions['2026-10-07']);

  assert.equal(store.getDay('2026-10-07').error, null);
  assert.deepEqual(Object.keys(store.snapshotDirty().entries), ['2026-10-07']);
});

test('an error for the current version marks the day', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const { versions } = store.snapshotDirty();
  await store.markDayError('2026-10-07', 'abgelehnt', versions['2026-10-07']);
  assert.equal(store.getDay('2026-10-07').error, 'abgelehnt');
});

test('saving the same slots again clears an error so the user can retry without changing anything', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.markDayError('2026-10-07', 'abgelehnt');

  await store.saveDay('2026-10-07', [SLOT]);

  assert.equal(store.getDay('2026-10-07').error, null);
  assert.deepEqual(Object.keys(store.snapshotDirty().entries), ['2026-10-07']);
});

test('a stamp far in the future on the desktop does not push the phone stamp into the future', async () => {
  // Der Server lehnt modified_at mehr als 15 Minuten in der Zukunft ab. Stand der Tag mit
  // einem vorauslaufenden Stempel (Gerät mit falscher Uhr) in der Antwort, würde „+1 s“
  // jede Änderung daran zum dauerhaften 422 machen.
  const { store, now } = await make();
  await store.applyResponse(parsedResponse({ entries: {
    '2026-10-07': remoteDay([OTHER], { modified_at: '2026-10-08T14:00:00Z' }) } }),
    store.snapshotDirty(), TODAY);

  await store.saveDay('2026-10-07', [SLOT]);

  const stamp = Date.parse(store.getDay('2026-10-07').modified_at);
  assert.ok(stamp - now().getTime() <= 14 * 60 * 1000, store.getDay('2026-10-07').modified_at);
});

test('a broken stored stamp does not make the day uneditable', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ entries: {
    '2026-10-07': remoteDay([OTHER], { modified_at: 'x' }) } }), store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-07', [SLOT]);
  assert.equal(store.getDay('2026-10-07').modified_at, '2026-10-08T12:00:00Z');
});

test('the meta knows the device key and the request counter, empty by default', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().key, '');
  assert.equal(store.getMeta().seq, 0);
});

test('the device key and the counter survive a reload together with the token', async () => {
  const adapter = createMemoryAdapter();
  const first = new Store(adapter, () => new Date('2026-10-08T12:00:00Z'));
  await first.load();
  await first.setMeta({ key: 'B'.repeat(43), seq: 7, token: 'T0' });
  const second = new Store(adapter, () => new Date('2026-10-08T12:00:00Z'));
  await second.load();
  assert.deepEqual([second.getMeta().key, second.getMeta().seq, second.getMeta().token], ['B'.repeat(43), 7, 'T0']);
});

test('automatic updates are off by default and the choice survives a restart (#290)', async () => {
  const adapter = createMemoryAdapter();
  const { store } = await make({ adapter });
  assert.equal(store.getMeta().auto_update, false);

  await store.setMeta({ auto_update: true });
  const again = new Store(adapter, clock());
  await again.load();
  assert.equal(again.getMeta().auto_update, true);
});

test('the wish defaults to 90, survives a restart, and the maximum comes from the response (#250)', async () => {
  const adapter = createMemoryAdapter();
  const { store } = await make({ adapter });
  assert.equal(store.getMeta().window_wish, 90);
  assert.equal(store.getMeta().window_max, null);

  await store.setMeta({ window_wish: 365 });
  await store.applyResponse(parsedResponse({ window_max: 180, window_days: 180 }), store.snapshotDirty(), TODAY);
  const again = new Store(adapter, clock());
  await again.load();
  assert.equal(again.getMeta().window_wish, 365);          // der Wunsch bleibt, auch über der Obergrenze
  assert.equal(again.getMeta().window_max, 180);
});

test('a shrinking window removes clean days outside it but keeps unsent ones (#250)', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ window_days: 365, window_max: 365, entries: {
    '2026-03-02': remoteDay(), '2026-09-30': remoteDay() } }), store.snapshotDirty(), TODAY);
  const snapshot = store.snapshotDirty();                    // ... der Abgleich läuft los ...
  await store.saveDay('2026-03-03', [SLOT]);                 // ... und währenddessen entsteht ein Tag, weit zurück
  assert.deepEqual(store.days().sort(), ['2026-03-02', '2026-03-03', '2026-09-30']);

  await store.applyResponse(parsedResponse({ window_days: 90, window_max: 90, entries: {
    '2026-09-30': remoteDay() } }), snapshot, TODAY);

  assert.deepEqual(store.days().sort(), ['2026-03-03', '2026-09-30']);   // sauber → weg, unübertragen → bleibt
});

test('the maximum is unknown until an answer arrived, and an answer without it means an old desktop (#292)', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().window_max_known, false);
  assert.equal(store.getMeta().window_wish_acked, 90);

  await store.applyResponse(parsedResponse({ window_max: null, window_wish_sent: 120 }), store.snapshotDirty(), TODAY);

  assert.equal(store.getMeta().window_max_known, true);
  assert.equal(store.getMeta().window_max, null);
  assert.equal(store.getMeta().window_wish_acked, 120);
});

// --- Reservierungen ---------------------------------------------------------------------------------

const RES = { start: '09:00', end: '12:00', kategorie: 'Projekt' };
const RES_LATE = { start: '13:00', end: '17:00', kategorie: 'Projekt' };
const RES_TODAY = '2026-10-13';
const parsedWith = (reservations, over = {}) => parsedResponse({ reservations, ...over });
const emptySnapshot = (extra = {}) => ({ entries: {}, versions: {}, reservations: {}, reservationVersions: {}, ...extra });

test('saving a reservation marks it dirty, strips everything but the four fields and stamps it', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [{ ...RES, pause: 30, gcal_event_id: 'x' }]);

  const day = store.getReservation('2026-10-20');
  assert.deepEqual(day.slots, [{ ...RES, pause: 30 }]);
  assert.equal(day.dirty, true);
  assert.equal(day.deleted, false);
  assert.match(day.modified_at, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
  assert.deepEqual(store.reservationDates(), ['2026-10-20']);
});

test('saving identical reservation slots changes nothing', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const first = store.getReservation('2026-10-20');

  await store.saveReservation('2026-10-20', [{ ...RES }]);

  assert.equal(store.getReservation('2026-10-20').modified_at, first.modified_at);
});

test('saving invalid reservation slots throws and stores nothing', async () => {
  const { store } = await make();
  await assert.rejects(() => store.saveReservation('2026-10-20', [{ start: '12:00', end: '09:00', kategorie: '' }]));
  assert.deepEqual(store.reservationDates(), []);
});

test('clearing a confirmed reservation makes a dirty tombstone; clearing again is a no-op', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-13T12:00:00Z' } }),
    emptySnapshot(store.snapshotReservations()), RES_TODAY);
  await store.clearReservation('2026-10-20');
  const cleared = store.getReservation('2026-10-20');
  assert.equal(cleared.deleted, true);
  assert.deepEqual(cleared.slots, []);
  assert.equal(cleared.dirty, true);

  await store.clearReservation('2026-10-20');
  assert.equal(store.getReservation('2026-10-20').modified_at, cleared.modified_at);
});

test('the snapshot holds dirty reservations without a device id or a pause, newest first, and skips errors', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  await store.saveReservation('2026-10-21', [RES]);
  await store.saveReservation('2026-10-22', [RES]);
  await store.markReservationError('2026-10-22', 'abgelehnt');
  await store.setMeta({ reservations_enabled: true });

  const snapshot = store.snapshotReservations();

  assert.deepEqual(Object.keys(snapshot.reservations).sort(), ['2026-10-20', '2026-10-21']);
  assert.deepEqual(Object.keys(snapshot.reservations['2026-10-20']).sort(), ['deleted', 'modified_at', 'slots']);
  assert.deepEqual(Object.keys(snapshot.reservationVersions).sort(), ['2026-10-20', '2026-10-21']);
  assert.equal(Object.keys(store.snapshotReservations(1).reservations).length, 1);
  assert.equal(store.errorCount(), 1);
});

test('a sent reservation that stayed unchanged is replaced by the desktop state and becomes clean', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const snapshot = emptySnapshot(store.snapshotReservations());

  await store.applyResponse(parsedWith({
    '2026-10-20': { slots: [RES], modified_at: '2026-10-13T12:00:00Z' } }), snapshot, RES_TODAY);

  const day = store.getReservation('2026-10-20');
  assert.equal(day.dirty, false);
  assert.equal(day.modified_at, '2026-10-13T12:00:00Z');
  assert.equal(store.getMeta().reservations_enabled, true);
});

test('a reservation edited while the request was in flight stays local and dirty', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const snapshot = emptySnapshot(store.snapshotReservations());
  await store.saveReservation('2026-10-20', [{ ...RES, end: '13:00' }]);

  await store.applyResponse(parsedWith({
    '2026-10-20': { slots: [RES], modified_at: '2026-10-13T12:00:00Z' } }), snapshot, RES_TODAY);

  assert.equal(store.getReservation('2026-10-20').slots[0].end, '13:00');
  assert.equal(store.getReservation('2026-10-20').dirty, true);
});

test('a clean reservation the desktop no longer lists is removed inside the future window only', async () => {
  const { store } = await make();
  await store.applyResponse(parsedWith({
    '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' },
    '2027-10-14': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }), emptySnapshot(), RES_TODAY);
  assert.deepEqual(store.reservationDates(), ['2026-10-20', '2027-10-14']);

  await store.applyResponse(parsedWith({}), emptySnapshot(), RES_TODAY);

  assert.deepEqual(store.reservationDates(), ['2027-10-14']);      // hinter heute + 365 gehört dem Desktop nicht
});

test('past reservations are cleaned up: clean ones by absence, sent dirty ones the desktop dropped', async () => {
  const { store } = await make();
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);
  await store.saveReservation('2026-10-21', [RES]);                       // wird dirty
  const snapshot = emptySnapshot(store.snapshotReservations());

  // zehn Tage später: beide sind vergangen, der Desktop liefert sie nicht mehr
  await store.applyResponse(parsedWith({}), snapshot, '2026-10-23');

  assert.deepEqual(store.reservationDates(), []);
});

test('a dirty reservation that was not part of the request survives a response without it', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);

  await store.applyResponse(parsedWith({}), emptySnapshot(), RES_TODAY);

  assert.equal(store.getReservation('2026-10-20').dirty, true);
});

test('a desktop without reservations changes nothing locally and switches the feature off', async () => {
  const { store } = await make();
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);
  await store.saveReservation('2026-10-21', [RES]);

  await store.applyResponse(parsedWith(null), emptySnapshot(), RES_TODAY);

  assert.equal(store.getMeta().reservations_enabled, false);
  assert.deepEqual(store.reservationDates(), ['2026-10-20', '2026-10-21']);
  assert.equal(store.getReservation('2026-10-21').dirty, true);
});

test('reservations survive a reload', async () => {
  const { store, adapter } = await make();
  await store.saveReservation('2026-10-20', [RES]);

  const second = new Store(adapter);
  await second.load();

  assert.deepEqual(second.getReservation('2026-10-20').slots, [RES]);
});

test('a broken stored reservation row is skipped, not thrown', async () => {
  const adapter = createMemoryAdapter();
  await adapter.batch([{ store: 'reservations', op: 'put', key: '2026-10-20', value: { entry: 'kaputt' } }]);
  const store = new Store(adapter);

  await store.load();

  assert.deepEqual(store.reservationDates(), []);
});

test('the pending count includes dirty days and dirty reservations', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await store.saveReservation('2026-10-20', [RES]);
  await store.setMeta({ reservations_enabled: true });

  assert.equal(store.pendingCount(), 2);
});

test('a reservation beyond the horizon is refused on the phone', async () => {
  const { store, now } = await make({ now: clock('2026-10-13T10:00:00Z') });
  await assert.rejects(() => store.saveReservation('2027-12-01', [RES]), /365 Tage/);
  assert.deepEqual(store.reservationDates(), []);
  assert.ok(now);
});

test('clearing a reservation the desktop never confirmed leaves a tombstone; an answer without the day settles it', async () => {
  const { store } = await make();
  await store.setMeta({ reservations_enabled: true });
  await store.saveReservation('2026-10-20', [RES]);

  await store.clearReservation('2026-10-20');

  const cleared = store.getReservation('2026-10-20');
  assert.equal(cleared?.deleted, true);
  assert.equal(cleared?.dirty, true);
  assert.equal(store.pendingCount(), 1);

  // Der Desktop verwirft einen Tombstone für einen ihm unbekannten Tag und nennt den Tag nicht.
  await store.applyResponse(parsedWith({}), emptySnapshot(store.snapshotReservations()), RES_TODAY);
  assert.deepEqual(store.reservationDates(), []);
  assert.equal(store.pendingCount(), 0);
});

test('clearing a rejected reservation the desktop never confirmed sends a tombstone (#610)', async () => {
  // Er kann eine frühere Fassung kennen: lokal verworfen, käme sie mit der nächsten Antwort zurück.
  const { store } = await make();
  await store.setMeta({ reservations_enabled: true });
  await store.saveReservation('2026-10-20', [RES]);
  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt');

  await store.clearReservation('2026-10-20');

  assert.equal(store.snapshotReservations().reservations['2026-10-20']?.deleted, true);
  assert.equal(store.errorCount(), 0);
});

/** Ein Store, dessen Reservierung vom 20.10. der Desktop mit einem Stempel zwei Stunden vor der Uhr kennt. */
async function withFarReservation() {
  const made = await make();
  await made.store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-08T14:00:00Z' } }),
    emptySnapshot(), TODAY);
  return made;
}

test('a desktop reservation stamped in the future is always outbid by one second (#565)', async () => {
  // Begrenzt verlöre die Änderung still; so nimmt der Desktop sie an oder lehnt sie sichtbar ab.
  const { store: changed } = await withFarReservation();
  await changed.saveReservation('2026-10-20', [RES_LATE]);
  assert.equal(changed.snapshotReservations().reservations['2026-10-20'].modified_at, '2026-10-08T14:00:01Z');

  const { store: cleared } = await withFarReservation();
  await cleared.clearReservation('2026-10-20');
  assert.equal(cleared.snapshotReservations().reservations['2026-10-20'].modified_at, '2026-10-08T14:00:01Z');
});

for (const [name, change] of [
  ['saved again', (store) => store.saveReservation('2026-10-20', [RES_LATE])],
  ['cleared', (store) => store.clearReservation('2026-10-20')],
]) {
  test(`an own reservation saved with a fast clock and ${name} once the clock is right carries the time of now`, async () => {
    const { store, now } = await make({ now: clock('2026-10-08T14:00:00Z') });
    await store.saveReservation('2026-10-20', [RES]);
    now.set('2026-10-08T12:00:00Z');

    await change(store);

    assert.equal(store.snapshotReservations().reservations['2026-10-20'].modified_at, '2026-10-08T12:00:00Z');
  });
}

test('a rejected tombstone is settled, the next response shows the desktop day again (#565)', async () => {
  const { store } = await withFarReservation();
  await store.clearReservation('2026-10-20');
  const { reservationVersions } = store.snapshotReservations();

  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt', reservationVersions['2026-10-20']);

  assert.notEqual(store.getReservation('2026-10-20')?.deleted, false);       // die Oberfläche zeigt keinen geplanten Tag
  assert.equal(store.errorCount(), 0);
  assert.equal(store.pendingCount(), 0);
  assert.deepEqual(store.snapshotReservations().reservations, {});

  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-08T14:00:00Z' } }),
    emptySnapshot(store.snapshotReservations()), TODAY);
  const day = store.getReservation('2026-10-20');
  assert.deepEqual([day.deleted, day.dirty], [false, false]);
});

test('a reservation saved after a rejected tombstone still outbids the desktop stamp (#565)', async () => {
  // Mit der Zeit von jetzt nähme ein Desktop bis 1.31.0 sie an, und sie verlöre dort still gegen seinen Stand.
  const { store } = await withFarReservation();
  await store.clearReservation('2026-10-20');
  const { reservationVersions } = store.snapshotReservations();
  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt', reservationVersions['2026-10-20']);

  await store.saveReservation('2026-10-20', [RES_LATE]);

  assert.equal(store.snapshotReservations().reservations['2026-10-20'].modified_at, '2026-10-08T14:00:02Z');
});

test('a rejected tombstone the desktop does not list any more goes away', async () => {
  const { store } = await withFarReservation();
  await store.clearReservation('2026-10-20');
  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt');

  await store.applyResponse(parsedWith({}), emptySnapshot(store.snapshotReservations()), TODAY);

  assert.deepEqual(store.reservationDates(), []);
});

test('an own rejected reservation saved again unchanged once the clock is right carries the time of now (#565)', async () => {
  const { store, now } = await make({ now: clock('2026-10-08T14:00:00Z') });
  await store.saveReservation('2026-10-20', [RES]);
  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt');
  now.set('2026-10-08T12:00:00Z');

  await store.saveReservation('2026-10-20', [RES]);

  assert.equal(store.errorCount(), 0);
  assert.equal(store.snapshotReservations().reservations['2026-10-20'].modified_at, '2026-10-08T12:00:00Z');
});

test('a rejected change to a desktop reservation saved again unchanged keeps outbidding the desktop stamp', async () => {
  const { store } = await withFarReservation();
  await store.saveReservation('2026-10-20', [RES_LATE]);
  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt');

  await store.saveReservation('2026-10-20', [RES_LATE]);

  assert.equal(store.snapshotReservations().reservations['2026-10-20'].modified_at, '2026-10-08T14:00:01Z');
});

test('a rejected tombstone is only dropped in the version that was sent', async () => {
  const { store } = await withFarReservation();
  await store.clearReservation('2026-10-20');
  const { reservationVersions } = store.snapshotReservations();
  await store.saveReservation('2026-10-20', [RES_LATE]);               // während der Anfrage neu angelegt
  await store.clearReservation('2026-10-20');

  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt', reservationVersions['2026-10-20']);

  assert.equal(store.snapshotReservations().reservations['2026-10-20']?.deleted, true);
});

test('a tombstone stored as rejected by an older version is cleaned up by the next response', async () => {
  const stuck = { entry: { slots: [], modified_at: '2026-10-08T14:00:01Z', deleted: true },
    dirty_version: 2, synced_version: 1, error: 'abgelehnt' };
  for (const known of [true, false]) {
    const adapter = createMemoryAdapter();
    await adapter.batch([{ store: 'reservations', op: 'put', key: '2026-10-20', value: structuredClone(stuck) }]);
    const { store } = await make({ adapter });

    const days = known ? { '2026-10-20': { slots: [RES], modified_at: '2026-10-08T14:00:00Z' } } : {};
    await store.applyResponse(parsedWith(days), emptySnapshot(store.snapshotReservations()), TODAY);

    const day = store.getReservation('2026-10-20');
    assert.deepEqual(day && [day.deleted, day.dirty], known ? [false, false] : null);
    assert.equal(store.errorCount(), 0);
  }
});

test('a rejected change to a reservation from the desktop still goes out as a tombstone when cleared', async () => {
  const { store } = await make();
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-07T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);
  await store.saveReservation('2026-10-20', [RES_LATE]);
  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt');

  await store.clearReservation('2026-10-20');

  const cleared = store.getReservation('2026-10-20');
  assert.equal(cleared?.deleted, true);
  assert.equal(cleared?.dirty, true);
});

test('clearing a confirmed reservation still leaves a tombstone', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-13T12:00:00Z' } }),
    { ...emptySnapshot(store.snapshotReservations()) }, RES_TODAY);

  await store.clearReservation('2026-10-20');

  assert.equal(store.getReservation('2026-10-20').deleted, true);
});

test('a reservation that came from the desktop counts as known: clearing it sends a tombstone', async () => {
  const { store } = await make();
  await store.setMeta({ reservations_enabled: true });
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);
  assert.equal(store.getReservation('2026-10-20').dirty, false);

  await store.clearReservation('2026-10-20');

  const cleared = store.getReservation('2026-10-20');
  assert.equal(cleared.deleted, true);
  assert.equal(cleared.dirty, true);
  assert.deepEqual(store.snapshotReservations().reservations['2026-10-20'],
    { slots: [], modified_at: cleared.modified_at, deleted: true });

  // Der Desktop löscht ihn und nennt ihn nicht mehr: erledigt, er kommt nicht zurück.
  const snapshot = emptySnapshot(store.snapshotReservations());
  await store.applyResponse(parsedWith({}), snapshot, RES_TODAY);
  assert.deepEqual(store.reservationDates(), []);
});

test('a stored desktop reservation at version 0 counts as known after the next answer', async () => {
  const adapter = createMemoryAdapter();
  await adapter.batch([{ store: 'reservations', op: 'put', key: '2026-10-20', value: {
    entry: { slots: [RES], modified_at: '2026-10-12T12:00:00Z', deleted: false },
    dirty_version: 0, synced_version: 0, error: null } }]);
  const { store } = await make({ adapter });
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);

  await store.clearReservation('2026-10-20');

  assert.equal(store.snapshotReservations().reservations['2026-10-20'].deleted, true);
});

// #551: Während eine Anfrage mit dem Tag unterwegs ist, darf er lokal weder verschwinden noch neu bei Version 1
// beginnen, sonst hält `_applyReservations` den Stand des Desktops für die Antwort auf genau diese Fassung.
const takenR1 = () => parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-08T12:00:01Z' } });

test('a reservation cleared while its first request was in flight goes out as a tombstone, though the desktop took it', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const inFlight = emptySnapshot(store.snapshotReservations());
  await store.clearReservation('2026-10-20');                      // während der Anfrage gelöscht

  await store.applyResponse(takenR1(), inFlight, RES_TODAY);

  const day = store.getReservation('2026-10-20');
  assert.equal(day?.deleted, true);
  assert.equal(day?.dirty, true);
  assert.deepEqual(Object.keys(store.snapshotReservations().reservations), ['2026-10-20']);
});

test('a reservation cleared and saved anew while the request was in flight keeps the new slots', async () => {
  const { store, now } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const inFlight = emptySnapshot(store.snapshotReservations());
  await store.clearReservation('2026-10-20');
  now.advance(2000);
  await store.saveReservation('2026-10-20', [RES_LATE]);

  await store.applyResponse(takenR1(), inFlight, RES_TODAY);

  const day = store.getReservation('2026-10-20');
  assert.deepEqual(day.slots.map((slot) => slot.start), ['13:00']);
  assert.equal(day.dirty, true);
  assert.deepEqual(store.snapshotReservations().reservations['2026-10-20']?.slots.map((slot) => slot.start), ['13:00']);
});

test('a rejection of the sent version does not mark a reservation cleared and saved anew in the meantime', async () => {
  const { store, now } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const sent = store.snapshotReservations().reservationVersions['2026-10-20'];
  await store.clearReservation('2026-10-20');
  now.advance(2000);
  await store.saveReservation('2026-10-20', [RES_LATE]);

  await store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt', sent);   // wie `SyncClient`

  assert.equal(store.getReservation('2026-10-20').error, null);
});

test('a reservation changed while the request was in flight and cleared afterwards goes out as a tombstone', async () => {
  const { store, now } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const inFlight = emptySnapshot(store.snapshotReservations());
  now.advance(2000);
  await store.saveReservation('2026-10-20', [RES_LATE]);          // während der Anfrage geändert
  await store.applyResponse(takenR1(), inFlight, RES_TODAY);

  await store.clearReservation('2026-10-20');                      // vor dem nächsten Abgleich gelöscht

  assert.equal(store.getReservation('2026-10-20')?.deleted, true);
  assert.deepEqual(Object.keys(store.snapshotReservations().reservations), ['2026-10-20']);
});

test('a rejected reservation that is now in the past is cleaned up', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-15', [RES]);
  await store.markReservationError('2026-10-15', 'abgelehnt');

  await store.applyResponse(parsedWith({}), emptySnapshot(), '2026-10-16');

  assert.deepEqual(store.reservationDates(), []);
  assert.equal(store.errorCount(), 0);
});

test('with the feature off, reservations neither count as pending nor as rejected', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  await store.markReservationError('2026-10-20', 'x');
  await store.setMeta({ reservations_enabled: true });
  assert.equal(store.pendingCount(), 1);                           // Funktion an: zählt
  await store.applyResponse(parsedWith(null), emptySnapshot(), RES_TODAY);

  assert.equal(store.pendingCount(), 0);
  assert.equal(store.errorCount(), 0);
});

// --- Neu laden, während dieser Tab schreibt (#564) ---------------------------------------------------

/** Ein Speicher-Adapter mit einer Schranke für den nächsten Aufruf: `holdAt('getAll', name)` hält `getAll(name)` an,
 *  nachdem gelesen wurde (`load()` hat gelesen, aber noch nicht getauscht), `holdAt('read', name)` ebenso `read`,
 *  `holdAt('batch')` das nächste Schreiben, bevor es ankommt. `inner` ist der Adapter darunter (für zwei Tabs einer
 *  über einem gemeinsamen Speicher). */
function gatedAdapter(inner = createMemoryAdapter()) {
  let gate = null;
  const pass = async () => {
    const current = gate;
    gate = null;
    current.reached();
    await current.opened;
  };
  const adapter = {
    async getAll(name) {
      const rows = await inner.getAll(name);
      if (gate?.kind === 'getAll' && gate.name === name) await pass();
      return rows;
    },
    async read(name, key) {
      const result = await inner.read(name, key);
      if (gate?.kind === 'read' && gate.name === name) await pass();
      return result;
    },
    baseline: (name, key) => inner.baseline(name, key),
    async batch(ops, options) {
      if (gate?.kind === 'batch') await pass();
      return inner.batch(ops, options);
    },
  };
  const holdAt = (kind, name) => {
    let reached;
    let open;
    const atGate = new Promise((resolve) => { reached = resolve; });
    const opened = new Promise((resolve) => { open = resolve; });
    gate = { kind, name, reached, opened };
    return { reached: atGate, open };
  };
  return { adapter, inner, holdAt };
}

async function gatedStore() {
  const { adapter, inner, holdAt } = gatedAdapter();
  const { store } = await make({ adapter });
  return { store, inner, holdAt };
}

/** Lädt wie ein Abgleich und führt `write` aus, während `load()` an der Schranke steht. */
async function writeWhileLoading(store, holdAt, name, write) {
  const gate = holdAt('getAll', name);
  const loading = store.load();
  await gate.reached;
  await write();
  gate.open();
  await loading;
}

test('a day saved while load() reads keeps the saved state and goes out with the next sync', async () => {
  const { store, holdAt } = await gatedStore();
  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), store.snapshotDirty(), TODAY);

  await writeWhileLoading(store, holdAt, 'reservations', () => store.saveDay('2026-10-07', [SLOT]));

  const day = store.getDay('2026-10-07');
  assert.deepEqual(day.slots, [SLOT]);
  assert.equal(day.dirty, true);
  assert.deepEqual(Object.keys(store.snapshotDirty().entries), ['2026-10-07']);
});

test('a day added while load() reads is still there afterwards', async () => {
  const { store, holdAt } = await gatedStore();

  await writeWhileLoading(store, holdAt, 'meta', () => store.saveDay('2026-10-06', [SLOT]));

  assert.deepEqual(store.getDay('2026-10-06')?.slots, [SLOT]);
});

test('a reservation cleared while load() reads stays cleared', async () => {
  const { store, holdAt } = await gatedStore();
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);

  await writeWhileLoading(store, holdAt, 'meta', () => store.clearReservation('2026-10-20'));

  assert.equal(store.getReservation('2026-10-20').deleted, true);
  assert.equal(store.snapshotReservations().reservations['2026-10-20']?.deleted, true);
});

test('sick days reported while load() reads the meta stay reported', async () => {
  const { store, holdAt } = await gatedStore();
  await store.setMeta({ sick_capable: true });

  await writeWhileLoading(store, holdAt, 'meta', () => store.markSick('2026-10-08', '2026-10-08'));

  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-08']);
  assert.deepEqual(Object.keys(store.snapshotSick().sick), ['2026-10-08']);
});

test('kept meta still takes the counter and token another tab advanced meanwhile (#277)', async () => {
  const { store, inner, holdAt } = await gatedStore();
  await store.setMeta({ key: 'K'.repeat(43), seq: 3, token: 'T-A', token_expires_at: '2026-11-01T12:00:00Z',
    sick_capable: true });
  await inner.batch([{ store: 'meta', op: 'put', key: 'meta', value: {          // ein anderer Tab hat abgeglichen
    ...store.getMeta(), seq: 5, token: 'T-B', token_expires_at: '2026-11-07T12:00:00Z' } }]);

  await writeWhileLoading(store, holdAt, 'meta', () => store.markSick('2026-10-08', '2026-10-08'));

  const meta = store.getMeta();
  assert.deepEqual([meta.seq, meta.token, meta.token_expires_at], [5, 'T-B', '2026-11-07T12:00:00Z']);
  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-08']);
});

test('kept meta takes key, counter and token of another pairing stored meanwhile', async () => {
  const { store, inner, holdAt } = await gatedStore();
  await store.setMeta({ key: 'K'.repeat(43), seq: 3, token: 'T-A', sick_capable: true });
  await inner.batch([{ store: 'meta', op: 'put', key: 'meta', value: {          // ein anderer Tab hat neu gekoppelt
    ...store.getMeta(), key: 'N'.repeat(43), seq: 9, token: 'T-NEW' } }]);

  await writeWhileLoading(store, holdAt, 'meta', () => store.markSick('2026-10-08', '2026-10-08'));

  const meta = store.getMeta();
  assert.deepEqual([meta.key, meta.seq, meta.token], ['N'.repeat(43), 9, 'T-NEW']);   // geschrieben auf den frischen Stand
  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-08']);
});

test('kept meta keeps its own counter when the stored one of the same pairing is older', async () => {
  const { store, inner, holdAt } = await gatedStore();
  await store.setMeta({ key: 'K'.repeat(43), seq: 3, token: 'T-A', sick_capable: true });
  await inner.batch([{ store: 'meta', op: 'put', key: 'meta', value: {
    ...store.getMeta(), seq: 2, token: 'T-OLD' } }]);

  await writeWhileLoading(store, holdAt, 'meta', () => store.markSick('2026-10-08', '2026-10-08'));

  const stored = (await inner.read('meta', 'meta')).value;
  for (const meta of [store.getMeta(), stored]) assert.deepEqual([meta.seq, meta.token], [3, 'T-A']);
  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-08']);
});

test('a write still on its way when load() starts is kept', async () => {
  const { store, holdAt } = await gatedStore();
  const gate = holdAt('batch');
  const saving = store.saveDay('2026-10-07', [SLOT]);               // im Speicher, das Schreiben hängt
  await gate.reached;

  await store.load();                                                // liest die Datenbank ohne den Tag

  assert.deepEqual(store.getDay('2026-10-07')?.slots, [SLOT]);
  gate.open();
  await saving;
});

test('a rejected tombstone dropped while load() reads stays gone', async () => {
  const { store, holdAt } = await gatedStore();
  await store.saveReservation('2026-10-20', [RES]);
  await store.clearReservation('2026-10-20');

  await writeWhileLoading(store, holdAt, 'meta',                        // löscht den Datensatz
    () => store.markReservationError('2026-10-20', 'Reservierung 2026-10-20: abgelehnt'));

  assert.equal(store.getReservation('2026-10-20'), null);
});

test('two unfinished writes to the same day: load() keeps the day until the last one has arrived', async () => {
  const inner = createMemoryAdapter();
  const held = [];
  let holding = false;
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: (ops, options) => (holding ? new Promise((resolve) => { held.push(() => resolve(inner.batch(ops, options))); })
      : inner.batch(ops, options)),
  };
  const { store } = await make({ adapter });
  holding = true;
  const first = store.saveDay('2026-10-07', [OTHER]);
  const second = store.saveDay('2026-10-07', [SLOT]);
  held[0]();
  await first;                                                       // in der Datenbank steht die erste Fassung

  await store.load();

  assert.deepEqual(store.getDay('2026-10-07').slots, [SLOT]);
  held[1]();
  await second;
});

test('after a failed write load() takes the day from the database again', async () => {
  const inner = createMemoryAdapter();
  let failNext = false;
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, options) => {
      if (failNext) {
        failNext = false;
        throw new Error('Speicher voll');
      }
      return inner.batch(ops, options);
    },
  };
  const { store } = await make({ adapter });
  failNext = true;
  await assert.rejects(() => store.saveDay('2026-10-07', [SLOT]));
  assert.ok(store.getDay('2026-10-07'));                              // der Cache ist dem Speicher voraus

  await store.load();

  assert.equal(store.getDay('2026-10-07'), null);
});

test('every write of the store goes through _commit', () => {
  // `load()` erfährt nur über `_commit`, was dieser Tab schreibt (#564); ein direktes `batch` fiele durch.
  const source = readFileSync(new URL('../store.js', import.meta.url), 'utf8');
  assert.equal(source.match(/_adapter\.batch\(/g)?.length, 1);
});

test('a write a few microtasks after the last read still survives load()', async () => {
  // Zwischen dem letzten Lesen und dem Tausch darf kein Schreiben unbemerkt bleiben, gleich wie viele Mikrotasks
  // der Adapter dazwischenlegt (der Speicher-Adapter legt keine Task dazwischen, IndexedDB schon).
  for (let ticks = 0; ticks <= 8; ticks += 1) {
    const inner = createMemoryAdapter();
    let store;
    let armed = false;
    let saving;
    const adapter = {
      async getAll(name) {
        const rows = await inner.getAll(name);
        if (armed && name === 'meta') {
          armed = false;
          saving = (async () => {
            for (let i = 0; i < ticks; i += 1) await null;
            await store.saveDay('2026-10-07', [SLOT]);
          })();
        }
        return rows;
      },
      read: (name, key) => inner.read(name, key),
      baseline: (name, key) => inner.baseline(name, key),
      batch: (ops, options) => inner.batch(ops, options),
    };
    ({ store } = await make({ adapter }));
    armed = true;

    await store.load();
    await saving;

    assert.deepEqual(store.getDay('2026-10-07')?.slots, [SLOT], `Schreiben ${ticks} Mikrotasks nach dem Lesen`);
  }
});

test('load() still takes what another tab wrote to days and meta this tab did not touch', async () => {
  const { store, inner, holdAt } = await gatedStore();
  await inner.batch([                                                // ein anderer Tab: ein Tag und ein neues Token
    { store: 'entries', op: 'put', key: '2026-10-05',
      value: { entry: remoteDay(), dirty_version: 0, synced_version: 0, error: null } },
    { store: 'meta', op: 'put', key: 'meta', value: { ...store.getMeta(), token: 'T-OTHER', seq: 9 } },
  ]);

  await writeWhileLoading(store, holdAt, 'meta', () => store.saveDay('2026-10-07', [SLOT]));

  assert.deepEqual(store.getDay('2026-10-05')?.slots, [OTHER]);
  assert.deepEqual([store.getMeta().token, store.getMeta().seq], ['T-OTHER', 9]);
  assert.deepEqual(store.getDay('2026-10-07')?.slots, [SLOT]);
});

// --- Kategorien-Block --------------------------------------------------------------------------------

const DEFAULTS = { pause: 0, weekdays: {}, category_times: { Projekt: { start: '09:00', end: '17:00', pause: 45 } } };
const withDesktop = (over = {}) => parsedResponse({
  categories: ['Projekt', 'Intern'], defaults: structuredClone(DEFAULTS),
  writable_settings: ['categories', 'category_times'], ...over });
const settingsSnapshot = (store) => ({ ...emptySnapshot(), ...(store.snapshotSettings() ?? {}) });

async function writable() {
  const made = await make();
  await made.store.applyResponse(withDesktop(), emptySnapshot(), RES_TODAY);
  return made;
}

test('saving categories changes the local view at once and marks the block dirty', async () => {
  const { store } = await writable();

  await store.saveCategories({ categories: ['Neu', 'Projekt'],
    category_times: { Projekt: { start: '08:00' } } });

  const meta = store.getMeta();
  assert.deepEqual(meta.categories, ['Neu', 'Projekt']);
  assert.deepEqual(meta.defaults.category_times, { Projekt: { start: '08:00' } });
  assert.equal(store.categoriesDirty(), true);
  assert.equal(store.pendingCount(), 1);
});

test('saving an unchanged block is a no-op', async () => {
  const { store } = await writable();
  await store.saveCategories({ categories: ['Projekt', 'Intern'], category_times: DEFAULTS.category_times });
  assert.equal(store.categoriesDirty(), false);
  assert.equal(store.getMeta().categories_edit, null);
});

test('an invalid block throws and changes nothing', async () => {
  const { store } = await writable();
  await assert.rejects(() => store.saveCategories({ categories: ['A', 'A'], category_times: {} }), /doppelt/);
  assert.deepEqual(store.getMeta().categories, ['Projekt', 'Intern']);
});

test('without writable_settings saving is refused', async () => {
  const { store } = await make();
  await store.applyResponse(withDesktop({ writable_settings: undefined }), emptySnapshot(), RES_TODAY);
  await assert.rejects(() => store.saveCategories({ categories: ['X'], category_times: {} }), /Desktop/);
  assert.equal(store.getMeta().settings_writable, false);
});

test('the snapshot carries both keys with one stamp and the version; clean or rejected blocks send nothing', async () => {
  const { store } = await writable();
  assert.equal(store.snapshotSettings(), null);
  await store.saveCategories({ categories: ['Neu'], category_times: {} });

  const snapshot = store.snapshotSettings();

  assert.deepEqual(Object.keys(snapshot.settings).sort(), ['categories', 'category_times']);
  assert.deepEqual(snapshot.settings.categories.value, ['Neu']);
  assert.equal(snapshot.settings.categories.modified_at, snapshot.settings.category_times.modified_at);
  assert.equal(snapshot.settingsVersion, 1);

  await store.markSettingsError('abgelehnt', snapshot.settingsVersion);
  assert.equal(store.snapshotSettings(), null);
  assert.equal(store.errorCount(), 1);
});

test('a confirmed block becomes clean and the desktop state replaces the local one', async () => {
  const { store } = await writable();
  await store.saveCategories({ categories: ['Neu'], category_times: {} });
  const snapshot = settingsSnapshot(store);

  await store.applyResponse(withDesktop({ categories: ['Neu'], defaults: { ...DEFAULTS, category_times: {} } }),
    snapshot, RES_TODAY);

  assert.equal(store.categoriesDirty(), false);
  assert.deepEqual(store.getMeta().categories, ['Neu']);
});

test('a block edited while the request was in flight stays local and dirty', async () => {
  const { store } = await writable();
  await store.saveCategories({ categories: ['Eins'], category_times: {} });
  const snapshot = settingsSnapshot(store);
  await store.saveCategories({ categories: ['Eins', 'Zwei'], category_times: {} });

  await store.applyResponse(withDesktop({ categories: ['Eins'], defaults: { ...DEFAULTS, category_times: {} } }),
    snapshot, RES_TODAY);

  assert.deepEqual(store.getMeta().categories, ['Eins', 'Zwei']);
  assert.equal(store.categoriesDirty(), true);
});

test('a dirty block that was not sent survives a response with other categories', async () => {
  const { store } = await writable();
  await store.saveCategories({ categories: ['Lokal'], category_times: {} });

  await store.applyResponse(withDesktop({ categories: ['Desktop'] }), emptySnapshot(), RES_TODAY);

  assert.deepEqual(store.getMeta().categories, ['Lokal']);
  assert.equal(store.categoriesDirty(), true);
});

test('other defaults still follow the desktop while the block is dirty', async () => {
  const { store } = await writable();
  await store.saveCategories({ categories: ['Lokal'], category_times: {} });

  await store.applyResponse(withDesktop({ defaults: { ...DEFAULTS, pause: 30 } }), emptySnapshot(), RES_TODAY);

  assert.equal(store.getMeta().defaults.pause, 30);
  assert.deepEqual(store.getMeta().defaults.category_times, {});
});

test('a desktop that drops writable_settings hides the block: it neither counts nor is sent', async () => {
  const { store } = await writable();
  await store.saveCategories({ categories: ['Lokal'], category_times: {} });

  await store.applyResponse(withDesktop({ writable_settings: undefined }), emptySnapshot(), RES_TODAY);

  assert.equal(store.pendingCount(), 0);
  assert.equal(store.snapshotSettings(), null);
  assert.equal(store.categoriesDirty(), true);                       // bleibt liegen für später
});

test('the category block survives a reload', async () => {
  const { store, adapter } = await writable();
  await store.saveCategories({ categories: ['Neu'], category_times: {} });

  const second = new Store(adapter);
  await second.load();

  assert.deepEqual(second.getMeta().categories, ['Neu']);
  assert.equal(second.categoriesDirty(), true);
});

test('a desktop with a forward window keeps clean days up to that many days after today (#265)', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ window_ahead: 14,
    entries: { '2026-10-09': remoteDay(), '2026-10-22': remoteDay(), '2026-10-23': remoteDay() } }),
  store.snapshotDirty(), TODAY);
  assert.notEqual(store.getDay('2026-10-09'), null);
  assert.notEqual(store.getDay('2026-10-22'), null);                 // heute + 14: noch im Fenster
  assert.equal(store.getDay('2026-10-23'), null);                    // heute + 15: dahinter, aufgeräumt
  assert.equal(store.getMeta().window_ahead, 14);
});

test('a clean future day the desktop no longer lists is removed inside the forward window, not at its edge (#265)', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ window_ahead: 14,
    entries: { '2026-10-12': remoteDay(), '2026-10-22': remoteDay() } }), store.snapshotDirty(), TODAY);
  await store.applyResponse(parsedResponse({ window_ahead: 14, entries: {} }), store.snapshotDirty(), TODAY);
  assert.equal(store.getDay('2026-10-12'), null);                    // innen: der Desktop hat ihn nicht mehr
  assert.notEqual(store.getDay('2026-10-22'), null);                 // Randtag gehört dem Desktop
});

test('an unsent future day stays even when the desktop does not list it (#265)', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-12', [SLOT]);
  await store.applyResponse(parsedResponse({ window_ahead: 14, entries: {} }), { entries: {}, versions: {} }, TODAY);
  assert.equal(store.getDay('2026-10-12').dirty, true);
});

test('without a forward window (older desktop) future days after tomorrow are still pruned (#265)', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ window_ahead: null,
    entries: { '2026-10-09': remoteDay(), '2026-10-10': remoteDay() } }), store.snapshotDirty(), TODAY);
  assert.notEqual(store.getDay('2026-10-09'), null);
  assert.equal(store.getDay('2026-10-10'), null);
  assert.equal(store.getMeta().window_ahead, null);
});

test('the relay pairing fields have defaults, also for a stored meta from before', async () => {
  const adapter = createMemoryAdapter();
  const first = new Store(adapter, () => new Date('2026-10-08T12:00:00Z'));
  await first.load();
  assert.deepEqual(
    { t: first.getMeta().transport, s: first.getMeta().box_secret, h: first.getMeta().box_have },
    { t: 'lan', s: '', h: 0 });
  await first.setMeta({ token: 'x', address: { host: '192.168.1.2', port: 17654 } });
  const second = new Store(adapter, () => new Date('2026-10-08T12:00:00Z'));
  await second.load();
  assert.equal(second.getMeta().transport, 'lan');
  assert.equal(second.getMeta().box_have, 0);
});

// --- Pause an Reservierungen: Fähigkeit `reservation_pause` (#455) ----------------------------------

const liveResponse = () => JSON.parse(readFileSync(new URL('./fixtures/sync-response.json', import.meta.url)));
const frozenResponse = () => JSON.parse(readFileSync(new URL('./fixtures/compat/sync-response-pre-pause.json', import.meta.url)));

test('the real parser chain carries the capability: live response true, frozen response false', async () => {
  const { store } = await make();
  const live = parseSyncResponse(liveResponse());
  assert.equal(live.reservation_pause, true);
  assert.equal(live.reservations['2026-10-15'].slots[0].pause, 15);
  const old = parseSyncResponse(frozenResponse());
  assert.equal(old.reservation_pause, false);
  assert.equal(old.reservations['2026-10-15'].slots[0].pause, 0);

  await store.applyResponse(live, emptySnapshot(), '2026-10-08');
  assert.equal(store.getMeta().reservation_pause, true);
  await store.applyResponse(old, emptySnapshot(), '2026-10-08');
  assert.equal(store.getMeta().reservation_pause, false);
});

test('the capability defaults to false before any response', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().reservation_pause, false);
});

test('the snapshot carries the pause with the capability and omits it without', async () => {
  const { store } = await make();
  await store.applyResponse(parseSyncResponse(liveResponse()), emptySnapshot(), '2026-10-08');
  await store.saveReservation('2026-10-20', [{ ...RES, pause: 30 }]);
  assert.deepEqual(store.snapshotReservations().reservations['2026-10-20'].slots, [{ ...RES, pause: 30 }]);

  await store.applyResponse(parseSyncResponse(frozenResponse()), emptySnapshot(), '2026-10-08');
  assert.deepEqual(store.snapshotReservations().reservations['2026-10-20'].slots, [RES]);
  assert.deepEqual(Object.keys(store.snapshotReservations().reservations['2026-10-20'].slots[0]).sort(),
    ['end', 'kategorie', 'start']);
});

test('a slot saved without pause stays "not given" and is sent without it once the capability arrives', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  await store.applyResponse(parseSyncResponse(liveResponse()), emptySnapshot(), '2026-10-08');
  assert.equal(store.getMeta().reservation_pause, true);
  assert.deepEqual(JSON.parse(JSON.stringify(store.snapshotReservations().reservations['2026-10-20'].slots)), [RES]);
});

test('losing the capability keeps a dirty pause local until it is sent; the pause-less echo then replaces it with 0', async () => {
  const { store } = await make();
  await store.applyResponse(parseSyncResponse(liveResponse()), emptySnapshot(), '2026-10-08');
  await store.saveReservation('2026-10-20', [{ ...RES, pause: 30 }]);
  await store.applyResponse(parseSyncResponse(frozenResponse()), emptySnapshot(), '2026-10-08');

  const stored = store.getReservation('2026-10-20');
  assert.equal(stored.slots[0].pause, 30);
  assert.equal('pause' in store.snapshotReservations().reservations['2026-10-20'].slots[0], false);
  assert.equal(pendingReservationMinutes(stored.slots, [], false), 150);

  // Der ältere Desktop verwirft die Pause und echot den Slot ohne sie: danach ist sie weg (echtes Verhalten).
  const snapshot = store.snapshotReservations();
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [{ ...RES, pause: 0 }], modified_at: snapshot.reservations['2026-10-20'].modified_at } }),
    { ...emptySnapshot(), ...snapshot }, RES_TODAY);
  assert.equal(store.getReservation('2026-10-20').slots[0].pause, 0);
});

test('a response without reservations does not drop the capability: a dirty pause survives desktop off/on', async () => {
  const { store } = await make();
  await store.applyResponse(parseSyncResponse(liveResponse()), emptySnapshot(), '2026-10-08');
  await store.saveReservation('2026-10-20', [{ ...RES, pause: 30 }]);
  // Reservierungen am Desktop aus: weder `reservations` noch das Flag in der Antwort.
  await store.applyResponse(parsedWith(null), emptySnapshot(), RES_TODAY);
  assert.equal(store.getMeta().reservation_pause, true);
  assert.equal(store.getMeta().reservations_enabled, false);
  // Wieder an: die Pause geht hinaus und kommt als 30 zurück.
  await store.applyResponse(parsedWith({}, { reservation_pause: true }), emptySnapshot(), RES_TODAY);
  const snapshot = store.snapshotReservations();
  assert.equal(snapshot.reservations['2026-10-20'].slots[0].pause, 30);
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [{ ...RES, pause: 30 }], modified_at: snapshot.reservations['2026-10-20'].modified_at } },
    { reservation_pause: true }), { ...emptySnapshot(), ...snapshot }, RES_TODAY);
  assert.equal(store.getReservation('2026-10-20').slots[0].pause, 30);
});

test('a response with reservations but without the flag clears the capability', async () => {
  const { store } = await make();
  await store.applyResponse(parseSyncResponse(liveResponse()), emptySnapshot(), '2026-10-08');
  await store.applyResponse(parsedWith({}), emptySnapshot(), RES_TODAY);
  assert.equal(store.getMeta().reservation_pause, false);
});

test('a desktop answer replaces the slot with its pause while the day is not dirty locally', async () => {
  const { store } = await make();
  const answer = (pause) => parsedWith({ '2026-10-20': {
    slots: [{ ...RES, pause }], modified_at: '2026-10-13T12:00:00Z' } }, { reservation_pause: true });
  await store.applyResponse(answer(15), emptySnapshot(), RES_TODAY);
  assert.equal(store.getReservation('2026-10-20').slots[0].pause, 15);
  await store.applyResponse(answer(45), emptySnapshot(), RES_TODAY);
  assert.equal(store.getReservation('2026-10-20').slots[0].pause, 45);

  await store.saveReservation('2026-10-20', [{ ...RES, pause: 10 }]);           // lokal geändert: bleibt
  await store.applyResponse(answer(60), emptySnapshot(), RES_TODAY);
  assert.equal(store.getReservation('2026-10-20').slots[0].pause, 10);
});


test('the shift step is device-local and defaults to ten minutes', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().shift_step_minutes, 10);
  await store.setMeta({ shift_step_minutes: 30 });
  const reloaded = new Store(store._adapter, () => new Date());
  await reloaded.load();
  assert.equal(reloaded.getMeta().shift_step_minutes, 30);
});

test('the lock settings are device-local and default to off with a one-minute delay', async () => {
  const { store } = await make();
  const meta = store.getMeta();
  assert.equal(meta.lock_enabled, false);
  assert.equal(meta.lock_credential, '');
  assert.equal(meta.lock_delay_ms, 60000);
  await store.setMeta({ lock_enabled: true, lock_credential: 'abc', lock_delay_ms: 300000 });
  const reloaded = new Store(store._adapter, () => new Date());
  await reloaded.load();
  assert.deepEqual([reloaded.getMeta().lock_enabled, reloaded.getMeta().lock_credential, reloaded.getMeta().lock_delay_ms], [true, 'abc', 300000]);
});


// --- Fähigkeit `unpair` (#499) -----------------------------------------------------------------------

test('the capability unpair follows the response and defaults to false', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().desktop_unpair, false);

  const live = parseSyncResponse(liveResponse());
  assert.equal(live.unpair, true);
  await store.applyResponse(live, emptySnapshot(), '2026-10-08');
  assert.equal(store.getMeta().desktop_unpair, true);

  const old = parseSyncResponse(frozenResponse());
  assert.equal(old.unpair, false);
  await store.applyResponse(old, emptySnapshot(), '2026-10-08');
  assert.equal(store.getMeta().desktop_unpair, false);
});

test('the slot order of the desktop is kept in the meta, an older desktop means chronological (#520)', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().slot_order, 'chrono');
  await store.applyResponse(parsedResponse({ slot_order: 'custom' }), store.snapshotDirty(), TODAY);
  assert.equal(store.getMeta().slot_order, 'custom');
  await store.applyResponse(parsedResponse(), store.snapshotDirty(), TODAY);          // ohne Feld: älterer Desktop
  assert.equal(store.getMeta().slot_order, 'chrono');
});

test('a day is stored in the order of the mode: sorted, or as entered for the own order (#520)', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ slot_order: 'custom' }), store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-07', [OTHER, SLOT]);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, [OTHER, SLOT]);

  await store.applyResponse(parsedResponse({ slot_order: 'category' }), store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-08', [{ ...SLOT, kategorie: 'Zeta' }, { ...OTHER, kategorie: 'Alpha' }]);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-08'].slots.map((s) => s.kategorie), ['Alpha', 'Zeta']);
});

// --- Notiz am Slot (#519) ---------------------------------------------------------------------------

const NOTED = { ...SLOT, notiz: 'Kunde Mustermann' };
const notesOn = (over = {}) => parsedResponse({ slot_notes: true, ...over });
/** Jeder gesendete Tag trägt `notiz` an allen Slots oder an keinem. */
function assertNeverMixed(entries) {
  for (const [date, entry] of Object.entries(entries)) {
    const noted = entry.slots.map((slot) => 'notiz' in slot);
    assert.ok(noted.every(Boolean) || !noted.some(Boolean), date);
  }
}

test('a response with slot_notes stores the note on the slot and marks the day as known', async () => {
  const { store } = await make();
  assert.equal(store.getMeta().slot_notes, false);
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED, { ...OTHER, notiz: '' }]) } }),
    store.snapshotDirty(), TODAY);

  const day = store.getDay('2026-10-07');
  assert.deepEqual(day.slots, [NOTED, { ...OTHER, notiz: '' }]);
  assert.equal(day.notes_known, true);
  assert.equal(store.getMeta().slot_notes, true);
});

test('a response without slot_notes stores no note and leaves the day unknown', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT]) } }), store.snapshotDirty(), TODAY);

  const day = store.getDay('2026-10-07');
  assert.deepEqual(day.slots, [SLOT]);
  assert.equal(day.notes_known, false);
  assert.equal(store.getMeta().slot_notes, false);
});

test('review focus 1: a day changed before slot_notes and not sent goes out without notiz afterwards', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);                        // vor slot_notes, nicht gesendet
  await store.saveDay('2026-10-06', [SLOT]);
  const snapshot = store.snapshotDirty();
  await store.saveDay('2026-10-06', [{ ...SLOT, pause: 15 }]);      // gesendet, seither geändert
  const sent = { entries: {}, versions: { '2026-10-06': snapshot.versions['2026-10-06'] } };

  await store.applyResponse(notesOn({ entries: {
    '2026-10-07': remoteDay([NOTED]), '2026-10-06': remoteDay([NOTED]) } }), sent, TODAY);

  const next = store.snapshotDirty().entries;
  assert.deepEqual(Object.keys(next).sort(), ['2026-10-06', '2026-10-07']);
  assert.deepEqual(next['2026-10-07'].slots, [SLOT]);
  assert.deepEqual(next['2026-10-06'].slots, [{ ...SLOT, pause: 15 }]);
  assert.equal(store.getDay('2026-10-07').notes_known, false);
});

test('review focus 2: a known day with a note, pause changed, sends the note at 08:00 and "" elsewhere', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED, { ...OTHER, notiz: '' }]) } }),
    store.snapshotDirty(), TODAY);
  const day = store.getDay('2026-10-07');

  // Der Editor reicht die Notiz der Zeile weiter; die Zeile ohne Notiz kommt hier ohne Schlüssel.
  await store.saveDay('2026-10-07', [{ ...NOTED, pause: 15 }, OTHER], { notesKnown: day.notes_known });

  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots,
    [{ ...NOTED, pause: 15 }, { ...OTHER, notiz: '' }]);
});

test('review focus 3: changing only the note makes the day dirty', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED]) } }), store.snapshotDirty(), TODAY);
  assert.equal(store.getDay('2026-10-07').dirty, false);

  await store.saveDay('2026-10-07', [{ ...SLOT, notiz: 'Kunde Beispiel' }], { notesKnown: true });

  assert.equal(store.getDay('2026-10-07').dirty, true);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, [{ ...SLOT, notiz: 'Kunde Beispiel' }]);
});

test('a note saved on an unknown day marks it known; without notesKnown it stays unknown', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn(), store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-05', [SLOT]);
  await store.saveDay('2026-10-04', [NOTED], { notesKnown: true });

  assert.equal(store.getDay('2026-10-05').notes_known, false);
  assert.equal(store.getDay('2026-10-04').notes_known, true);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-05'].slots, [SLOT]);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-04'].slots, [NOTED]);
});

test('notesKnown on an unchanged day is stored without making it dirty, and an earlier true is kept while slots carry notiz', async () => {
  const { store, adapter } = await make();
  await store.applyResponse(notesOn(), store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-05', [SLOT]);
  const version = store.snapshotDirty().versions['2026-10-05'];

  await store.saveDay('2026-10-05', [SLOT], { notesKnown: true });
  assert.equal(store.getDay('2026-10-05').notes_known, true);
  assert.equal(store.snapshotDirty().versions['2026-10-05'], version);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-05'].slots, [{ ...SLOT, notiz: '' }]);

  await store.saveDay('2026-10-05', [{ ...SLOT, pause: 10, notiz: '' }]);   // ohne Flag, Slots mit notiz: bleibt bekannt
  assert.equal(store.getDay('2026-10-05').notes_known, true);

  const again = new Store(adapter, clock());
  await again.load();
  assert.equal(again.getDay('2026-10-05').notes_known, true);
});

test('a cleared day keeps knowing its notes', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED]) } }), store.snapshotDirty(), TODAY);
  await store.clearDay('2026-10-07');
  assert.equal(store.getDay('2026-10-07').notes_known, true);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, []);
});

test('a sent day is never mixed: all slots carry notiz or none, across several days', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-01', [SLOT, OTHER]);                 // vor slot_notes, nicht gesendet
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED, { ...OTHER, notiz: '' }]) } }),
    { entries: {}, versions: {} }, TODAY);
  await store.saveDay('2026-10-07', [{ ...NOTED, pause: 5 }, OTHER], { notesKnown: true });
  await store.saveDay('2026-10-03', [NOTED, OTHER], { notesKnown: true });
  await store.saveDay('2026-10-02', [NOTED, OTHER]);                // Notiz ohne Flag: wird nicht gesendet

  const { entries } = store.snapshotDirty();
  assertNeverMixed(entries);
  assert.ok(!('notiz' in entries['2026-10-01'].slots[0]));
  assert.ok(!('notiz' in entries['2026-10-02'].slots[0]));
  assert.deepEqual(entries['2026-10-03'].slots.map((s) => s.notiz), ['Kunde Mustermann', '']);
  assert.deepEqual(entries['2026-10-07'].slots.map((s) => s.notiz), ['Kunde Mustermann', '']);
});

test('without slot_notes in the meta no day sends notiz, even a known one', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED], { modified_at: '2026-10-01T00:00:00Z' }) } }),
    store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-07', [{ ...NOTED, pause: 5 }], { notesKnown: true });
  await store.applyResponse(parsedResponse(), { entries: {}, versions: {} }, TODAY);   // Desktop ohne slot_notes

  assert.equal(store.getMeta().slot_notes, false);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, [{ ...SLOT, pause: 5 }]);
});

test('the editor path keeps a desktop note when only the pause changes (rows → slots → saveDay → request)', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED, { ...OTHER, notiz: '' }]) } }),
    store.snapshotDirty(), TODAY);
  const day = store.getDay('2026-10-07');
  const rows = editorRows(day);
  rows[0].pause = '15';

  const { slots, notesKnown } = daySave(rows, day, { notes: store.getMeta().slot_notes });
  await store.saveDay('2026-10-07', slots, { notesKnown });

  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots,
    [{ ...NOTED, pause: 15 }, { ...OTHER, notiz: '' }]);
});

test('saveDay rejects a note that is no valid single line', async () => {
  const { store } = await make();
  await assert.rejects(store.saveDay('2026-10-07', [{ ...SLOT, notiz: 'eins\nzwei' }], { notesKnown: true }),
    /Nur eine Zeile/);
  await assert.rejects(store.saveDay('2026-10-07', [{ ...SLOT, notiz: 'x'.repeat(201) }], { notesKnown: true }),
    /Höchstens 200 Zeichen/);
  assert.equal(store.getDay('2026-10-07'), null);
});

test('a save without notes after slot_notes was lost resets the knowledge: the day later goes out without notiz', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED], { modified_at: '2026-10-01T00:00:00Z' }) } }),
    store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-07', [{ ...NOTED, pause: 5 }], { notesKnown: true });     // bekannt, noch nicht gesendet
  await store.applyResponse(parsedResponse(), { entries: {}, versions: {} }, TODAY);     // Desktop ohne slot_notes
  assert.equal(store.getMeta().slot_notes, false);
  assert.equal(store.getDay('2026-10-07').notes_known, true);
  const day = store.getDay('2026-10-07');
  const rows = editorRows(day);
  rows[0].pause = '15';
  const { slots, notesKnown } = daySave(rows, day, { notes: store.getMeta().slot_notes });
  await store.saveDay('2026-10-07', slots, { notesKnown });
  assert.equal(store.getDay('2026-10-07').notes_known, false);

  await store.applyResponse(notesOn(), { entries: {}, versions: {} }, TODAY);           // Desktop wieder mit slot_notes
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, [{ ...SLOT, pause: 15 }]);
});

// --- Lokal behaltener Tag: Notizwissen gegen den Stempel des Desktops -------------------------------

const BASE = '2026-10-07T20:00:00Z';
const LATER = '2026-10-08T11:00:00Z';
const known = () => notesOn({ entries: { '2026-10-07': remoteDay([SLOT, { ...OTHER, notiz: '' }], { modified_at: BASE }) } });
const desktopNoted = (modified) => notesOn({ entries: {
  '2026-10-07': remoteDay([NOTED, { ...OTHER, notiz: '' }], { modified_at: modified }) } });
/** Speichern wie der Editor (`daySave`), `edit` ändert die Zeilen. */
async function editorSave(store, date, edit) {
  const day = store.getDay(date);
  const rows = editorRows(day);
  edit(rows);
  const { slots, notesKnown } = daySave(rows, day, { notes: store.getMeta().slot_notes });
  await store.saveDay(date, slots, { notesKnown });
}

test('race: a day saved while the request is in flight forgets its notes when the desktop changed it meanwhile', async () => {
  const { store, adapter } = await make();
  await store.applyResponse(known(), store.snapshotDirty(), TODAY);
  const inFlight = store.snapshotDirty();                                  // Tag sauber, nicht gesendet
  await editorSave(store, '2026-10-07', (rows) => { rows[1].pause = '30'; });

  await store.applyResponse(desktopNoted(LATER), inFlight, TODAY);         // Desktop hat eine Notiz ergänzt

  assert.equal(store.getDay('2026-10-07').notes_known, false);
  const sent = store.snapshotDirty().entries['2026-10-07'].slots;
  assert.ok(sent.every((slot) => !('notiz' in slot)));
  assert.deepEqual(sent, [SLOT, { ...OTHER, pause: 30 }]);
  const again = new Store(adapter, clock());
  await again.load();
  assert.equal(again.getDay('2026-10-07').notes_known, false);
  assert.ok(again.getDay('2026-10-07').slots.every((slot) => !('notiz' in slot)));
});

test('error day: a rejected day forgets its notes when the desktop changed it; the retry goes out without notiz', async () => {
  const { store } = await make();
  await store.applyResponse(known(), store.snapshotDirty(), TODAY);
  await editorSave(store, '2026-10-07', (rows) => { rows[1].pause = '30'; });
  await store.markDayError('2026-10-07', 'abgelehnt');

  await store.applyResponse(desktopNoted(LATER), store.snapshotDirty(), TODAY);   // Tag weder gesendet noch ersetzt
  assert.equal(store.getDay('2026-10-07').notes_known, false);

  await editorSave(store, '2026-10-07', (rows) => { rows[1].pause = '45'; });
  const sent = store.snapshotDirty().entries['2026-10-07'].slots;
  assert.deepEqual(sent, [SLOT, { ...OTHER, pause: 45 }]);
});

test('a kept day keeps its notes knowledge while the desktop stamp is unchanged, and the note goes out', async () => {
  const { store } = await make();
  await store.applyResponse(known(), store.snapshotDirty(), TODAY);
  const inFlight = store.snapshotDirty();
  await editorSave(store, '2026-10-07', (rows) => { rows[1].notiz = 'Neu'; });

  await store.applyResponse(known(), inFlight, TODAY);                     // derselbe Stand des Desktops

  assert.equal(store.getDay('2026-10-07').notes_known, true);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots.map((s) => s.notiz), ['', 'Neu']);
});

test('the notes base survives saving, clearing and reloading', async () => {
  const { store, adapter } = await make();
  await store.applyResponse(known(), store.snapshotDirty(), TODAY);
  await editorSave(store, '2026-10-07', (rows) => { rows[1].pause = '30'; });
  await store.clearDay('2026-10-07');
  const again = new Store(adapter, clock());
  await again.load();

  await again.applyResponse(known(), again.snapshotDirty(), TODAY);       // Tombstone nicht gesendet, Stempel gleich
  assert.equal(again.getDay('2026-10-07').notes_known, true);
});

test('a kept record without notes base (older PWA) forgets its notes knowledge', async () => {
  const adapter = createMemoryAdapter();
  await adapter.batch([{ store: 'entries', op: 'put', key: '2026-10-07', value: {
    entry: { slots: [{ ...SLOT, notiz: '' }], modified_at: '2026-10-08T10:00:00Z', device_id: 'phone-0001', deleted: false },
    dirty_version: 2, synced_version: 1, error: null, notes_known: true } }]);
  const { store } = await make({ adapter });

  await store.applyResponse(known(), store.snapshotDirty(Infinity, new Set(['2026-10-07'])), TODAY);

  assert.equal(store.getDay('2026-10-07').notes_known, false);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots, [SLOT]);
});

test('without slot_notes in the response a kept day keeps its record unchanged', async () => {
  const { store } = await make();
  await store.applyResponse(known(), store.snapshotDirty(), TODAY);
  const inFlight = store.snapshotDirty();
  await editorSave(store, '2026-10-07', (rows) => { rows[1].pause = '30'; });

  await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT, OTHER], { modified_at: LATER }) } }),
    inFlight, TODAY);

  assert.equal(store.getDay('2026-10-07').notes_known, true);
});

// --- Gespeicherte Form der Notiz (alte Tabs senden gespeicherte Slots unverändert) ------------------

test('a day that does not know its notes is stored without notiz, a known one with the trimmed note', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn(), store.snapshotDirty(), TODAY);
  await editorSave(store, '2026-10-05', (rows) => { rows[0].start = '08:00'; rows[0].end = '12:00'; });
  assert.equal(store.getDay('2026-10-05').notes_known, false);
  assert.ok(store.getDay('2026-10-05').slots.every((slot) => !('notiz' in slot)));

  await store.saveDay('2026-10-04', [{ ...SLOT, notiz: '  Kunde Mustermann  ' }], { notesKnown: true });
  assert.deepEqual(store.getDay('2026-10-04').slots, [NOTED]);
});

test('losing the knowledge on an unchanged day also drops the stored notiz', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([{ ...SLOT, notiz: '' }]) } }),
    store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-07', [SLOT]);                               // gleiche Slots, ohne notiz und ohne Flag
  assert.equal(store.getDay('2026-10-07').notes_known, false);
  assert.deepEqual(store.getDay('2026-10-07').slots, [SLOT]);
});

// --- Eigene Rückmeldung: der Desktop hält genau die gesendete Fassung ------------------------------

/** Bekannter Tag mit Desktop-Notiz; v1 gesendet, v2 (`edit`) gespeichert, bevor die Antwort auf v1 ankommt. */
async function doubleSave(edit, echo = (sent) => sent) {
  const { store, adapter } = await make();
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED, { ...OTHER, notiz: '' }], { modified_at: BASE }) } }),
    store.snapshotDirty(), TODAY);
  await editorSave(store, '2026-10-07', (rows) => { rows[1].pause = '30'; });                 // v1
  const inFlight = store.snapshotDirty();
  await editorSave(store, '2026-10-07', edit);                                              // v2
  const sent = inFlight.entries['2026-10-07'];
  await store.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay(echo(sent.slots), { modified_at: LATER }) } }),
    inFlight, TODAY);
  return { store, adapter };
}

test('double save: a note typed in the second version still goes out after the echo of the first', async () => {
  const { store, adapter } = await doubleSave((rows) => { rows[1].notiz = 'Termin'; });
  assert.equal(store.getDay('2026-10-07').notes_known, true);
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots.map((s) => s.notiz), ['Kunde Mustermann', 'Termin']);
  const again = new Store(adapter, clock());
  await again.load();
  await again.applyResponse(notesOn({ entries: { '2026-10-07': remoteDay([NOTED], { modified_at: LATER }) } }),
    { entries: {}, versions: {} }, TODAY);                                                  // derselbe Stand: Basis gilt
  assert.equal(again.getDay('2026-10-07').notes_known, true);
});

test('double save: a moved slot keeps its note at the new start', async () => {
  const { store } = await doubleSave((rows) => { rows[0].start = '08:30'; });
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots.map((s) => [s.start, s.notiz]),
    [['08:30', 'Kunde Mustermann'], ['13:00', '']]);
});

test('double save: a cleared note stays cleared', async () => {
  const { store } = await doubleSave((rows) => { rows[0].notiz = ''; });
  assert.deepEqual(store.snapshotDirty().entries['2026-10-07'].slots.map((s) => s.notiz), ['', '']);
});

test('double save: an answer that differs from what was sent still drops the knowledge', async () => {
  const { store } = await doubleSave((rows) => { rows[1].notiz = 'Termin'; },
    (slots) => slots.map((slot, index) => (index === 1 ? { ...slot, notiz: 'Vom Desktop' } : slot)));
  assert.equal(store.getDay('2026-10-07').notes_known, false);
  assert.ok(store.snapshotDirty().entries['2026-10-07'].slots.every((slot) => !('notiz' in slot)));
});

// --- Krankheitstage ---------------------------------------------------------------------------------

const SICK_TODAY = '2026-10-08';
const desktopSick = (minutes, over = {}) => ({ minutes, modified_at: '2026-10-07T20:00:00Z', deleted: false, ...over });
const sickResponse = (sick, over = {}) => parsedResponse({ window_ahead: 14, sick_days: true, sick, ...over });
const sickSnapshot = (store) => ({ entries: {}, versions: {}, reservations: {}, reservationVersions: {}, ...store.snapshotSick() });

async function makeSick(options) {
  const made = await make(options);
  await made.store.setMeta({ sick_capable: true });
  return made;
}

test('marking a range sick stores live days without minutes; the snapshot never carries minutes', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-09-30', '2026-10-01');

  assert.deepEqual(store.sickDays(), {
    '2026-09-30': { minutes: null, modified_at: '2026-10-08T12:00:00Z', deleted: false, dirty_version: 1, synced_version: 0, error: null },
    '2026-10-01': { minutes: null, modified_at: '2026-10-08T12:00:00Z', deleted: false, dirty_version: 1, synced_version: 0, error: null },
  });
  const snapshot = store.snapshotSick();
  assert.deepEqual(snapshot.sick, {
    '2026-09-30': { modified_at: '2026-10-08T12:00:00Z', deleted: false },
    '2026-10-01': { modified_at: '2026-10-08T12:00:00Z', deleted: false },
  });
  assert.deepEqual(snapshot.sickVersions, { '2026-09-30': 1, '2026-10-01': 1 });
  assert.equal(store.pendingCount(), 2);
});

test('marking sick is refused without the capability, for nonsense ranges and beyond 366 days', async () => {
  const { store } = await make();
  await assert.rejects(() => store.markSick('2026-10-01', '2026-10-01'), /Desktop/);
  await store.setMeta({ sick_capable: true });
  await assert.rejects(() => store.markSick('2026-10-02', '2026-10-01'));
  await assert.rejects(() => store.markSick('2026-02-30', '2026-03-01'));
  await assert.rejects(() => store.markSick('2025-10-01', '2026-10-02'), /366/);
  assert.deepEqual(store.sickDays(), {});
  await store.markSick('2025-10-02', '2026-10-02');                 // genau 366 Tage
  assert.equal(Object.keys(store.sickDays()).length, 366);
});

test('marking a known sick day again keeps its minutes, but sends it again', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), sickSnapshot(store), SICK_TODAY);
  await store.markSick('2026-10-01', '2026-10-02');

  const days = store.sickDays();
  assert.equal(days['2026-10-01'].minutes, 450);
  assert.equal(days['2026-10-01'].dirty_version > days['2026-10-01'].synced_version, true);
  assert.equal(days['2026-10-02'].minutes, null);
  assert.deepEqual(Object.keys(store.snapshotSick().sick).sort(), ['2026-10-01', '2026-10-02']);
});

test('a stamp after a desktop stamp ahead of the phone clock stays within what the desktop accepts', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450, { modified_at: '2026-10-08T13:00:00Z' }) }),
    sickSnapshot(store), SICK_TODAY);
  await store.markSick('2026-10-01', '2026-10-01');
  assert.equal(store.sickDays()['2026-10-01'].modified_at, '2026-10-08T12:00:00Z');
});

test('clearing a sick day the desktop never confirmed sends a tombstone (#566)', async () => {
  // `synced_version` 0 beweist nicht, dass der Desktop ihn nie kannte: die Antwort kann verloren gegangen sein.
  const { store, adapter } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-02');
  await store.clearSick(['2026-10-01']);

  const again = new Store(adapter, clock());
  await again.load();
  for (const one of [store, again]) {
    const { sick } = one.snapshotSick();
    assert.equal(sick['2026-10-01']?.deleted, true);
    assert.equal(sick['2026-10-02'].deleted, false);
  }
});

test('a sick day reported again in flight and then removed does not come back (#566)', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-01');
  const first = sickSnapshot(store);
  await store.markSick('2026-10-01', '2026-10-01');                  // während der Anfrage erneut gemeldet
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), first, SICK_TODAY);
  await store.clearSick(['2026-10-01']);

  const second = sickSnapshot(store);
  assert.equal(second.sick['2026-10-01']?.deleted, true);
  await store.applyResponse(sickResponse({}), second, SICK_TODAY);
  assert.deepEqual(store.sickDays(), {});
  assert.equal(store.pendingCount(), 0);
});

test('a sick day removed and reported again before the sync goes out alive', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), sickSnapshot(store), SICK_TODAY);
  await store.clearSick(['2026-10-01']);
  await store.markSick('2026-10-01', '2026-10-01');

  assert.equal(store.snapshotSick().sick['2026-10-01'].deleted, false);
  assert.equal(store.sickDays()['2026-10-01'].minutes, null);        // die alten Minuten gelten nicht mehr
});

test('a rejected sick tombstone is dropped, also one stored by an older version', async () => {
  const known = { '2026-10-01': desktopSick(450) };
  const { store } = await makeSick();
  await store.applyResponse(sickResponse(known), sickSnapshot(store), SICK_TODAY);
  await store.clearSick(['2026-10-01']);
  const { sickVersions } = store.snapshotSick();
  await store.markSickError('2026-10-01', 'Krankheit 2026-10-01: abgelehnt', sickVersions['2026-10-01']);

  assert.deepEqual(store.sickDays(), {});
  assert.deepEqual([store.errorCount(), store.pendingCount()], [0, 0]);

  for (const remote of [known, {}]) {
    await store.setMeta({ sick: { '2026-10-01': { minutes: 0, modified_at: '2026-10-08T12:00:00Z', deleted: true,
      dirty_version: 2, synced_version: 1, error: 'abgelehnt' } } });
    await store.applyResponse(sickResponse(remote), sickSnapshot(store), SICK_TODAY);
    assert.deepEqual(Object.values(store.sickDays()).map((day) => day.deleted), Object.keys(remote).map(() => false));
    assert.deepEqual([store.errorCount(), store.pendingCount()], [0, 0]);
  }
});

test('clearing a sick day from the desktop makes a dirty tombstone; clearing again is a no-op', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), sickSnapshot(store), SICK_TODAY);
  await store.clearSick(['2026-10-01', '2026-10-05']);               // der 5. ist gar nicht krank

  const cleared = store.sickDays()['2026-10-01'];
  assert.equal(cleared.deleted, true);
  assert.equal(cleared.dirty_version > cleared.synced_version, true);
  assert.deepEqual(store.snapshotSick().sick, { '2026-10-01': { modified_at: cleared.modified_at, deleted: true } });
  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-01']);

  await store.clearSick(['2026-10-01']);
  assert.deepEqual(store.sickDays()['2026-10-01'], cleared);
});

test('an answer with sick days confirms what was sent and takes the minutes of the desktop', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-02');
  const snapshot = sickSnapshot(store);

  await store.applyResponse(sickResponse({
    '2026-10-01': desktopSick(450, { modified_at: '2026-10-08T12:00:01Z' }),
    '2026-10-02': desktopSick(0, { modified_at: '2026-10-08T12:00:01Z' }),
    '2026-09-20': desktopSick(480),                                // am Desktop gemeldet
    '2026-09-21': desktopSick(0, { deleted: true }),               // am Desktop gelöscht
  }), snapshot, SICK_TODAY);

  const days = store.sickDays();
  assert.deepEqual(Object.keys(days).sort(), ['2026-09-20', '2026-09-21', '2026-10-01', '2026-10-02']);
  assert.equal(days['2026-10-01'].minutes, 450);
  assert.equal(days['2026-10-01'].modified_at, '2026-10-08T12:00:01Z');
  assert.equal(days['2026-10-02'].minutes, 0);
  assert.equal(days['2026-09-21'].deleted, true);
  for (const record of Object.values(days)) {
    assert.equal(record.dirty_version, record.synced_version);
    assert.equal(record.error, null);
  }
  assert.deepEqual(store.snapshotSick().sick, {});
  assert.equal(store.pendingCount(), 0);
  assert.equal(store.getMeta().sick_capable, true);
});

test('for a sent, unchanged sick day the answer decides: an older stamp and the other state are taken as they are', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450), '2026-10-02': desktopSick(450) }),
    sickSnapshot(store), SICK_TODAY);
  await store.markSick('2026-10-01', '2026-10-01');                 // unverändert gemeldet: der Desktop behält seinen Datensatz
  await store.markSick('2026-10-03', '2026-10-03');                 // ein neuerer Tombstone am Desktop gewinnt
  await store.clearSick(['2026-10-02']);                             // ein neuerer lebender Tag am Desktop gewinnt
  const snapshot = sickSnapshot(store);

  await store.applyResponse(sickResponse({
    '2026-10-01': desktopSick(450),
    '2026-10-02': desktopSick(480, { modified_at: '2026-10-08T12:05:00Z' }),
    '2026-10-03': desktopSick(0, { modified_at: '2026-10-08T12:05:00Z', deleted: true }),
  }), snapshot, SICK_TODAY);

  const days = store.sickDays();
  assert.equal(days['2026-10-01'].modified_at, '2026-10-07T20:00:00Z');   // älter als der lokale Stempel
  assert.deepEqual([days['2026-10-02'].deleted, days['2026-10-02'].minutes], [false, 480]);
  assert.deepEqual([days['2026-10-03'].deleted, days['2026-10-03'].minutes], [true, 0]);
  assert.deepEqual(store.snapshotSick().sick, {});
});

test('a sick day from the desktop counts as known: clearing it sends a tombstone', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-09-20': desktopSick(480) }), sickSnapshot(store), SICK_TODAY);
  await store.clearSick(['2026-09-20']);
  assert.equal(store.snapshotSick().sick['2026-09-20'].deleted, true);
});

test('a sick day changed while the request was in flight stays local and dirty', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-01');
  const snapshot = sickSnapshot(store);
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), snapshot, SICK_TODAY);
  await store.markSick('2026-10-02', '2026-10-02');
  const inFlight = sickSnapshot(store);
  await store.clearSick(['2026-10-01']);                              // während der Anfrage geleert

  await store.applyResponse(sickResponse({
    '2026-10-01': desktopSick(450), '2026-10-02': desktopSick(450) }), inFlight, SICK_TODAY);

  const days = store.sickDays();
  assert.equal(days['2026-10-01'].deleted, true);
  assert.equal(days['2026-10-01'].dirty_version > days['2026-10-01'].synced_version, true);
  assert.equal(days['2026-10-02'].minutes, 450);
  assert.deepEqual(Object.keys(store.snapshotSick().sick), ['2026-10-01']);
});

test('a sick day dropped while the request was in flight, but taken by the desktop, goes out as a tombstone', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-01');
  const inFlight = sickSnapshot(store);
  await store.clearSick(['2026-10-01']);
  const cleared = store.sickDays()['2026-10-01'];
  assert.equal(cleared?.deleted, true);

  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), inFlight, SICK_TODAY);

  assert.deepEqual(store.sickDays()['2026-10-01'], cleared);
  assert.deepEqual(store.snapshotSick().sick, { '2026-10-01': { modified_at: '2026-10-08T12:00:01Z', deleted: true } });
});

test('a clean sick day the answer no longer lists goes inside the window and far outside, not at its edge', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({
    '2026-10-01': desktopSick(450),                                // inneres Fenster
    '2026-07-10': desktopSick(450),                                // Randtag (heute − 90)
    '2026-10-22': desktopSick(450),                                // Randtag (heute + 14)
    '2026-05-01': desktopSick(450),                                // weit davor
  }), sickSnapshot(store), SICK_TODAY);
  assert.deepEqual(Object.keys(store.sickDays()).sort(), ['2026-07-10', '2026-10-01', '2026-10-22']);

  await store.applyResponse(sickResponse({}), sickSnapshot(store), SICK_TODAY);

  assert.deepEqual(Object.keys(store.sickDays()).sort(), ['2026-07-10', '2026-10-22']);
});

test('a sent, unchanged sick day the answer does not list is done; an unsent one stays', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), sickSnapshot(store), SICK_TODAY);
  await store.clearSick(['2026-10-01']);
  await store.markSick('2026-10-03', '2026-10-03');
  await store.markSickError('2026-10-03', 'Krankheit 2026-10-03: abgelehnt');
  const snapshot = sickSnapshot(store);                              // nur der Tombstone geht hinaus

  await store.applyResponse(sickResponse({}), snapshot, SICK_TODAY);

  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-03']);
});

test('an answer without sick days hides the feature, sends nothing and never deletes a sick day', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), sickSnapshot(store), SICK_TODAY);
  await store.markSick('2026-10-02', '2026-10-02');
  const before = store.sickDays();

  await store.applyResponse(parsedResponse({ window_ahead: 14, sick_days: false, sick: null }), sickSnapshot(store), SICK_TODAY);

  assert.equal(store.getMeta().sick_capable, false);
  assert.deepEqual(store.sickDays(), before);
  assert.equal(store.pendingCount(), 0);                             // Funktion verborgen: zählt nicht
  await store.markSickError('2026-10-02', 'abgelehnt');
  assert.equal(store.errorCount(), 0);

  await store.applyResponse(sickResponse({}), { entries: {}, versions: {} }, SICK_TODAY);   // Desktop kann es wieder
  assert.equal(store.pendingCount(), 1);
  assert.equal(store.errorCount(), 1);
});

test('an unreadable sick block keeps the capability, but confirms and deletes nothing', async () => {
  const { store } = await makeSick();
  await store.applyResponse(sickResponse({ '2026-10-01': desktopSick(450) }), sickSnapshot(store), SICK_TODAY);
  await store.markSick('2026-10-02', '2026-10-02');
  const before = store.sickDays();

  await store.applyResponse(sickResponse(null), sickSnapshot(store), SICK_TODAY);

  assert.equal(store.getMeta().sick_capable, true);
  assert.deepEqual(store.sickDays(), before);
});

test('a rejected sick day before the window is cleaned up; an unsent one there and a rejected one inside stay', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-05-01', '2026-05-01');                 // vor dem Fenster (heute − 90 = 2026-07-10)
  await store.markSickError('2026-05-01', 'Krankheit 2026-05-01: abgelehnt');
  await store.markSick('2026-05-04', '2026-05-04');                 // vor dem Fenster, nicht übertragen
  await store.markSick('2026-07-09', '2026-07-09');                 // Randtag: gehört noch dem Desktop
  await store.markSickError('2026-07-09', 'Krankheit 2026-07-09: abgelehnt');
  await store.markSick('2026-10-03', '2026-10-03');                 // im Fenster
  await store.markSickError('2026-10-03', 'Krankheit 2026-10-03: abgelehnt');
  assert.equal(store.errorCount(), 3);

  await store.applyResponse(sickResponse({}), { entries: {}, versions: {} }, SICK_TODAY);

  assert.deepEqual(Object.keys(store.sickDays()).sort(), ['2026-05-04', '2026-07-09', '2026-10-03']);
  assert.equal(store.errorCount(), 2);
  assert.equal(store.pendingCount(), 3);
});

test('without the capability clearing sick days is refused and deletes nothing locally', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-02');
  await store.applyResponse(sickResponse({ '2026-09-20': desktopSick(480) }), { entries: {}, versions: {} }, SICK_TODAY);
  await store.setMeta({ sick_capable: false });
  const before = store.sickDays();

  await assert.rejects(() => store.clearSick(['2026-10-01', '2026-09-20']), /Desktop/);

  assert.deepEqual(store.sickDays(), before);
});

test('a rejected sick day is marked only in the version that was sent and is not sent again', async () => {
  const { store } = await makeSick();
  await store.markSick('2026-10-01', '2026-10-02');
  const { sickVersions } = store.snapshotSick();
  await store.markSick('2026-10-02', '2026-10-02');                 // seither erneut gemeldet

  await store.markSickError('2026-10-01', 'Krankheit 2026-10-01: kaputt', sickVersions['2026-10-01']);
  await store.markSickError('2026-10-02', 'Krankheit 2026-10-02: kaputt', sickVersions['2026-10-02']);
  await store.markSickError('2026-10-09', 'kein Tag');

  assert.equal(store.sickDays()['2026-10-01'].error, 'Krankheit 2026-10-01: kaputt');
  assert.equal(store.sickDays()['2026-10-02'].error, null);
  assert.deepEqual(Object.keys(store.snapshotSick().sick), ['2026-10-02']);
  assert.equal(store.errorCount(), 1);
  await store.markSick('2026-10-01', '2026-10-01');                 // erneut melden = erneut versuchen
  assert.equal(store.sickDays()['2026-10-01'].error, null);
});

test('more than 400 untransferred sick days go out newest first, at most 400', async () => {
  const { store } = await makeSick();
  await store.markSick('2025-06-01', '2026-05-31');
  await store.markSick('2026-06-01', '2026-08-31');
  const { sick } = store.snapshotSick();
  assert.equal(Object.keys(sick).length, 400);
  assert.ok('2026-08-31' in sick);
  assert.ok(!('2025-06-01' in sick));
});

test('broken sick records in the stored meta are skipped on load', async () => {
  const adapter = createMemoryAdapter();
  const good = { minutes: null, modified_at: '2026-10-08T12:00:00Z', deleted: false, dirty_version: 1, synced_version: 0, error: null };
  await adapter.batch([{ store: 'meta', op: 'put', key: 'meta', value: { sick_capable: 'ja', sick: {
    '2026-10-01': good,
    '2026-10-02': { ...good, minutes: 'viel' },
    '2026-10-03': { ...good, dirty_version: 'eins' },
    '2026-10-04': { ...good, deleted: 1 },
    'kein-datum': good,
    '2026-10-05': 'krank',
  } } }]);
  const store = new Store(adapter, clock());
  await store.load();
  assert.deepEqual(Object.keys(store.sickDays()), ['2026-10-01']);
  assert.equal(store.getMeta().sick_capable, false);

  const other = createMemoryAdapter();
  await other.batch([{ store: 'meta', op: 'put', key: 'meta', value: { sick: ['kaputt'] } }]);
  const broken = new Store(other, clock());
  await broken.load();
  assert.deepEqual(broken.sickDays(), {});
});

// --- Meta bedingt schreiben (#549) ------------------------------------------------------------------

const KEY_K = 'K'.repeat(43);
const KEY_N = 'N'.repeat(43);

// Die Zwei-Tab-Tests laufen im Klartext und mit Vault; alle Tabs eines Tests teilen sich dann einen Schlüsselspeicher.
let activeKeys = null;

/** Registriert den Test zweimal: unverschlüsselt und `(verschlüsselt)`; `tabs()`/`fresh()` folgen dem Modus. */
function bothModes(name, fn) {
  test(name, fn);
  test(`${name} (verschlüsselt)`, async (t) => {
    activeKeys = memoryVaultKeyStore();
    try { await fn(t); } finally { activeKeys = null; }
  });
}

const tabAdapter = (backend, keys) => (keys
  ? createVaultAdapter(createMemoryAdapter(backend), { keys, encrypt: true }) : createMemoryAdapter(backend));

/** `n` Tabs über einem gemeinsamen Speicher, alle geladen, je mit eigener Uhr; mit `keys` verschlüsselt (Vault). */
async function tabs(n = 2, { keys = activeKeys } = {}) {
  const backend = createMemoryBackend();
  const stores = [];
  const clocks = [];
  for (let i = 0; i < n; i += 1) {
    const now = clock();
    const store = new Store(tabAdapter(backend, keys), now);
    await store.load();
    stores.push(store);
    clocks.push(now);
  }
  return { stores, backend, clocks };
}

/** Schreibt die Meta am Store vorbei in die Datenbank, wie ein Tab mit der alten PWA (ganzer Datensatz). */
const putMeta = (backend, value) => tabAdapter(backend, activeKeys).batch([{ store: 'meta', op: 'put', key: 'meta', value }]);

/** Ein neu geladener Store über `backend`, zum Nachsehen, was in der Datenbank steht. */
async function fresh(backend, keys = activeKeys) {
  const store = new Store(tabAdapter(backend, keys), clock());
  await store.load();
  return store;
}

/** Ein Speicher-Adapter, der jeden Aufruf mitschreibt (Methode, Argumente). */
function recordingAdapter(inner = createMemoryAdapter()) {
  const calls = [];
  const adapter = {
    getAll: (name) => { calls.push({ method: 'getAll', name }); return inner.getAll(name); },
    read: (name, key) => { calls.push({ method: 'read', name, key }); return inner.read(name, key); },
    baseline: (name, key) => { calls.push({ method: 'baseline', name, key }); return inner.baseline(name, key); },
    batch: (ops, options) => { calls.push({ method: 'batch', ops, options }); return inner.batch(ops, options); },
  };
  return { adapter, calls };
}

const nextTask = () => new Promise((resolve) => { setImmediate(resolve); });

bothModes('a stale tab writing one field leaves the field another tab wrote', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.setMeta({ note_display: 'inline' });
  await a.setMeta({ shift_step_minutes: 30 });                         // a kennt note_display nicht

  const meta = (await fresh(backend)).getMeta();
  assert.deepEqual([meta.note_display, meta.shift_step_minutes], ['inline', 30]);
  assert.equal(a.getMeta().note_display, 'inline');                    // a hat den geschriebenen Stand übernommen
});

bothModes('two tabs reporting sick days at once keep both', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.setMeta({ sick_capable: true });
  await b.load();

  await a.markSick('2026-10-01', '2026-10-01');
  await b.markSick('2026-10-05', '2026-10-05');                       // b kennt den Tag von a nicht

  assert.deepEqual(Object.keys((await fresh(backend)).sickDays()).sort(), ['2026-10-01', '2026-10-05']);
  assert.deepEqual(Object.keys(b.sickDays()).sort(), ['2026-10-01', '2026-10-05']);
});

for (const listed of [true, false]) {
  const how = listed ? 'listed' : 'not listed';
  bothModes(`a day another tab saved with the same version during the request survives, ${how} (#584)`, async () => {
    const { stores: [a, b], backend, clocks } = await tabs();
    await a.saveDay('2026-10-07', [SLOT]);
    const snapshot = a.snapshotDirty();
    clocks[1].advance(5000);
    await b.saveDay('2026-10-07', [OTHER]);                  // b kennt den Stand von a nicht: gleiche Versionsnummer

    await a.applyResponse(parsedResponse(listed ? { entries: { '2026-10-07': remoteDay([SLOT]) } } : {}), snapshot, TODAY);

    for (const store of [a, await fresh(backend)]) {
      assert.deepEqual(store.getDay('2026-10-07')?.slots, [OTHER]);
      assert.equal(store.getDay('2026-10-07').dirty, true);
    }
  });

  bothModes(`a reservation another tab saved with the same version during the request survives, ${how} (#584)`, async () => {
    const { stores: [a, b], backend, clocks } = await tabs();
    await a.saveReservation('2026-10-20', [RES]);
    const snapshot = emptySnapshot(a.snapshotReservations());
    clocks[1].advance(5000);
    await b.saveReservation('2026-10-20', [RES_LATE]);

    const days = listed ? { '2026-10-20': { slots: [RES], modified_at: '2026-10-08T12:00:00Z' } } : {};
    await a.applyResponse(parsedWith(days), snapshot, RES_TODAY);

    for (const store of [a, await fresh(backend)]) {
      assert.equal(store.getReservation('2026-10-20')?.slots[0].start, RES_LATE.start);
      assert.equal(store.getReservation('2026-10-20').dirty, true);
    }
  });
}

// Liegt der bisherige Stempel vor der Uhr des Handys, rechnen beide Tabs „bisheriger + 1 s“ und kommen auf denselben
// Stempel, auch wenn sie Sekunden auseinander speichern (#642). Dann entscheidet der Inhalt.
const AHEAD = '2026-10-08T12:00:40Z';                       // 40 s vor der Uhr der Tabs
const LATE = { start: '18:00', end: '19:00', pause: 0, kategorie: '' };
const RES_OTHER = { start: '18:00', end: '19:00', kategorie: 'Projekt' };

for (const listed of [true, false]) {
  const how = listed ? 'listed' : 'not listed';
  bothModes(`a day another tab saved with the same version and stamp survives, ${how} (#642)`, async () => {
    const { stores: [a, b], backend, clocks } = await tabs();
    await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT], { modified_at: AHEAD }) } }),
      emptySnapshot(), TODAY);
    await b.load();
    await a.saveDay('2026-10-07', [OTHER]);
    const snapshot = a.snapshotDirty();
    clocks[1].advance(15000);
    await b.saveDay('2026-10-07', [LATE]);                   // gleiche Versionsnummer, gleicher Stempel, anderer Inhalt
    assert.equal(b.getDay('2026-10-07').modified_at, a.getDay('2026-10-07').modified_at);

    const echo = listed ? { '2026-10-07': remoteDay([OTHER], { modified_at: '2026-10-08T12:00:41Z' }) } : {};
    await a.applyResponse(parsedResponse({ entries: echo }), snapshot, TODAY);

    for (const store of [a, await fresh(backend)]) {
      assert.deepEqual(store.getDay('2026-10-07')?.slots, [LATE]);
      assert.equal(store.getDay('2026-10-07').dirty, true);
    }
  });

  bothModes(`a reservation another tab saved with the same version and stamp survives, ${how} (#642)`, async () => {
    const { stores: [a, b], backend, clocks } = await tabs();
    await a.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: AHEAD } }), emptySnapshot(), RES_TODAY);
    await b.load();
    await a.saveReservation('2026-10-20', [RES_LATE]);
    const snapshot = emptySnapshot(a.snapshotReservations());
    clocks[1].advance(15000);
    await b.saveReservation('2026-10-20', [RES_OTHER]);
    assert.equal(b.getReservation('2026-10-20').modified_at, a.getReservation('2026-10-20').modified_at);

    const days = listed ? { '2026-10-20': { slots: [RES_LATE], modified_at: '2026-10-08T12:00:41Z' } } : {};
    await a.applyResponse(parsedWith(days), snapshot, RES_TODAY);

    for (const store of [a, await fresh(backend)]) {
      assert.equal(store.getReservation('2026-10-20')?.slots[0].start, RES_OTHER.start);
      assert.equal(store.getReservation('2026-10-20').dirty, true);
      // Mit dem Stempel, den der Desktop schon für a hält, entschiede dort der Inhalt: b überbietet ihn.
      assert.equal(store.getReservation('2026-10-20').modified_at, '2026-10-08T12:00:42Z');
    }
  });
}

test('a reservation changed during the request outbids the stamp the response names (#642)', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const snapshot = emptySnapshot(store.snapshotReservations());
  await store.saveReservation('2026-10-20', [RES_LATE]);        // während der Anfrage geändert

  // Der Desktop hat die erste Fassung über einen gelöschten Stand in der Zukunft gehoben (#565).
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-08T12:10:00Z' } }),
    snapshot, RES_TODAY);

  const day = store.getReservation('2026-10-20');
  assert.deepEqual([day.slots[0].start, day.dirty, day.modified_at], [RES_LATE.start, true, '2026-10-08T12:10:01Z']);
});

test('a reservation not sent in this request keeps its stamp, even below the one the response names (#642)', async () => {
  const { store } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const own = store.getReservation('2026-10-20').modified_at;

  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES_LATE], modified_at: '2026-10-08T12:10:00Z' } }),
    emptySnapshot(), RES_TODAY);

  const day = store.getReservation('2026-10-20');
  assert.deepEqual([day.slots[0].start, day.dirty, day.modified_at], [RES.start, true, own]);
});

test('a reservation changed during the request keeps a stamp that already lies above the desktop (#642)', async () => {
  const { store, now } = await make();
  await store.saveReservation('2026-10-20', [RES]);
  const snapshot = emptySnapshot(store.snapshotReservations());
  now.advance(60000);
  await store.saveReservation('2026-10-20', [RES_LATE]);
  const own = store.getReservation('2026-10-20').modified_at;

  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-08T12:00:30Z' } }),
    snapshot, RES_TODAY);

  assert.equal(store.getReservation('2026-10-20').modified_at, own);
});

test('a new reservation the desktop names keeps outbidding it on the next changes (#642)', async () => {
  const { store, adapter, now } = await make();
  await store.saveReservation('2026-10-20', [RES]);             // neu, vom Desktop nie bestätigt
  const snapshot = emptySnapshot(store.snapshotReservations());
  await store.saveReservation('2026-10-20', [RES_LATE]);        // während der Anfrage geändert
  // Der Desktop hob die erste Fassung über einen gelöschten Stand zwei Stunden voraus, weiter als die 14 Minuten,
  // die ein Stempel dieses Handys vorgehen darf.
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-08T14:00:00Z' } }),
    snapshot, RES_TODAY);

  now.advance(5000);
  await store.saveReservation('2026-10-20', [RES_OTHER]);
  assert.equal(store.getReservation('2026-10-20').modified_at, '2026-10-08T14:00:02Z');
  now.advance(5000);
  await store.clearReservation('2026-10-20');

  const again = new Store(adapter, now);
  await again.load();
  for (const s of [store, again]) {
    const day = s.getReservation('2026-10-20');
    assert.deepEqual([day.deleted, day.dirty, day.modified_at], [true, true, '2026-10-08T14:00:03Z']);
  }
});

bothModes('a day another tab saved with the same version and stamp survives when this tab already loaded it (#642)',
  async () => {
    const { stores: [a, b], backend, clocks } = await tabs();
    await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([SLOT], { modified_at: AHEAD }) } }),
      emptySnapshot(), TODAY);
    await b.load();
    await a.saveDay('2026-10-07', [OTHER]);
    const snapshot = a.snapshotDirty();
    clocks[1].advance(15000);
    await b.saveDay('2026-10-07', [LATE]);
    await a.load();                                        // a kennt den Stand von b schon: kein Umweg über StaleWriteError

    await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay([OTHER], { modified_at: '2026-10-08T12:00:41Z' }) } }),
      snapshot, TODAY);

    for (const store of [a, await fresh(backend)]) {
      assert.deepEqual(store.getDay('2026-10-07')?.slots, [LATE]);
      assert.equal(store.getDay('2026-10-07').dirty, true);
    }
  });

test('a day with a note sent to a desktop without notes counts as confirmed (#642)', async () => {
  const { store } = await make();
  await store.applyResponse(notesOn({ entries: {} }), emptySnapshot(), TODAY);
  await store.saveDay('2026-10-07', [NOTED], { notesKnown: true });
  assert.equal(store.getDay('2026-10-07').slots[0].notiz, NOTED.notiz);
  await store.setMeta({ slot_notes: false });              // Desktop zurückgestuft: die Anfrage trägt keine Notiz
  const snapshot = store.snapshotDirty();
  assert.equal(snapshot.entries['2026-10-07'].slots[0].notiz, undefined);

  await store.applyResponse(parsedResponse({}), snapshot, TODAY);

  assert.equal(store.getDay('2026-10-07')?.dirty ?? false, false);
});

bothModes('clearing and rejecting sick days build on the stored days', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.setMeta({ sick_capable: true });
  await b.load();
  await a.markSick('2026-10-01', '2026-10-02');
  await b.markSick('2026-10-05', '2026-10-05');

  await a.clearSick(['2026-10-01']);                                  // a kennt 2026-10-05 nicht
  await a.markSickError('2026-10-02', 'Krankheit 2026-10-02: kaputt', 1);

  const days = (await fresh(backend)).sickDays();
  assert.deepEqual(Object.entries(days).sort().map(([date, day]) => [date, day.deleted]),
    [['2026-10-01', true], ['2026-10-02', false], ['2026-10-05', false]]);
  assert.equal(days['2026-10-02'].error, 'Krankheit 2026-10-02: kaputt');
});

bothModes('reporting sick follows the capability in storage, not a stale tab', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.setMeta({ sick_capable: true });                            // b hat inzwischen abgeglichen
  await a.markSick('2026-10-01', '2026-10-01');                       // a kennt die Fähigkeit noch nicht
  assert.deepEqual(Object.keys((await fresh(backend)).sickDays()), ['2026-10-01']);

  await b.setMeta({ sick_capable: false });
  await assert.rejects(() => a.clearSick(['2026-10-01']), /Desktop/);
  assert.deepEqual(Object.keys((await fresh(backend)).sickDays()), ['2026-10-01']);
});

bothModes('saving categories builds on the stored block', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.applyResponse(withDesktop(), emptySnapshot(), RES_TODAY);
  await b.load();

  await b.saveCategories({ categories: ['Von B'], category_times: {} });
  await a.saveCategories({ categories: ['Von A'], category_times: {} });   // a kennt den Block von b nicht

  const meta = (await fresh(backend)).getMeta();
  assert.equal(meta.categories_edit.dirty_version, 2);
  assert.deepEqual(meta.categories, ['Von A']);
  assert.deepEqual(a.getMeta().categories, ['Von A']);
});

bothModes('a category error is marked on the stored block, only in the version that was sent', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.applyResponse(withDesktop(), emptySnapshot(), RES_TODAY);
  await b.load();
  await a.saveCategories({ categories: ['Eins'], category_times: {} });   // Version 1, gesendet
  await b.load();
  await b.saveCategories({ categories: ['Zwei'], category_times: {} });   // Version 2; a kennt sie nicht

  await a.markSettingsError('abgelehnt', 1);                                // gilt nicht mehr
  assert.equal((await fresh(backend)).getMeta().categories_edit.error, null);

  await a.markSettingsError('abgelehnt', 2);
  const meta = (await fresh(backend)).getMeta();
  assert.deepEqual([meta.categories, meta.categories_edit.error], [['Zwei'], 'abgelehnt']);
});

bothModes('the counter never goes down within one pairing', async () => {
  const { stores: [a], backend } = await tabs(1);
  await a.setMeta({ key: KEY_K, seq: 7, token: 'T-A', token_expires_at: '2026-11-01T12:00:00Z' });
  await createMemoryAdapter(backend).batch([{ store: 'meta', op: 'put', key: 'meta', value: {   // ein veralteter Tab
    ...a.getMeta(), seq: 5, token: 'T-OLD', token_expires_at: '2026-10-20T12:00:00Z' } }]);

  await a.setMeta({ note_display: 'inline' });

  for (const meta of [(await fresh(backend)).getMeta(), a.getMeta()]) {
    assert.deepEqual([meta.seq, meta.token, meta.token_expires_at, meta.note_display],
      [7, 'T-A', '2026-11-01T12:00:00Z', 'inline']);
  }
});

bothModes('the counter rule applies before the change is computed', async () => {
  const { stores: [a], backend } = await tabs(1);
  await a.setMeta({ key: KEY_K, seq: 7, token: 'T-A' });
  await createMemoryAdapter(backend).batch([{ store: 'meta', op: 'put', key: 'meta', value: {
    ...a.getMeta(), seq: 5, token: 'T-OLD' } }]);

  const meta = await a.updateMeta((m) => ({ seq: m.seq + 1 }));

  assert.equal(meta.seq, 8);
  assert.equal((await fresh(backend)).getMeta().seq, 8);
});

bothModes('another pairing in storage wins over a stale tab', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.setMeta({ key: KEY_K, seq: 3, token: 'T-A' });
  await b.load();
  await b.setMeta({ key: KEY_N, seq: 0, token: 'T-N' });              // b koppelt neu

  await a.setMeta({ note_display: 'inline' });

  for (const meta of [a.getMeta(), (await fresh(backend)).getMeta()]) {
    assert.deepEqual([meta.key, meta.seq, meta.token, meta.note_display], [KEY_N, 0, 'T-N', 'inline']);
  }
});

bothModes('load() keeps the higher counter of the same pairing when storage holds an older one', async () => {
  const { stores: [a], backend } = await tabs(1);
  await a.setMeta({ key: 'KEY', seq: 7, token: 'T7', token_expires_at: 'E7' });
  // Ein Tab mit alter PWA schreibt die ganze Meta zurück: Zähler 5 unter demselben Schlüssel.
  await putMeta(backend, { ...(await fresh(backend)).getMeta(), seq: 5, token: 'T5', token_expires_at: 'E5' });

  await a.load();
  assert.deepEqual([a.getMeta().seq, a.getMeta().token, a.getMeta().token_expires_at], [7, 'T7', 'E7']);
});

bothModes('load() takes the stored pairing when its key differs', async () => {
  const { stores: [a], backend } = await tabs(1);
  await a.setMeta({ key: 'KEY', seq: 7, token: 'T7', token_expires_at: 'E7' });
  await putMeta(backend, { ...(await fresh(backend)).getMeta(), key: 'ANDERE', seq: 2, token: 'T2', token_expires_at: 'E2' });

  await a.load();
  assert.deepEqual([a.getMeta().key, a.getMeta().seq, a.getMeta().token], ['ANDERE', 2, 'T2']);
});

bothModes('re-pairing in this tab starts the counter at the pairing values', async () => {
  const { stores: [a], backend } = await tabs(1);
  await a.setMeta({ key: KEY_K, seq: 9, token: 'T-OLD' });

  await a.setMeta({ key: KEY_N, seq: 0, token: 'T-NEW', token_expires_at: '2026-11-07T12:00:00Z' });

  for (const meta of [a.getMeta(), (await fresh(backend)).getMeta()]) {
    assert.deepEqual([meta.key, meta.seq, meta.token], [KEY_N, 0, 'T-NEW']);
  }
});

bothModes('a burst of meta writes in one tab does not make another tab\'s write fail', async () => {
  const { stores: [a, b], backend } = await tabs(2);

  const burst = [];
  for (let i = 1; i <= 20; i += 1) {
    burst.push(a.setMeta({ box_have: i }));
    if (i % 4 === 0) burst.push(a.updateMeta(() => ({ relay_secret: `R${i}` })));
  }
  const other = b.setMeta({ note_display: 'inline' });

  await Promise.all([...burst, other]);

  const meta = (await fresh(backend)).getMeta();
  assert.deepEqual([meta.box_have, meta.note_display], [20, 'inline']);
});

test('setMeta changes memory at once, before the write has arrived', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('batch');

  const saving = store.setMeta({ box_have: 7 });
  assert.equal(store.getMeta().box_have, 7);                          // synchron, wie `_rememberHave` es liest
  await gate.reached;
  assert.equal(store.getMeta().box_have, 7);
  assert.equal((await inner.read('meta', 'meta')).value.box_have, 0);
  gate.open();
  await saving;

  assert.equal((await inner.read('meta', 'meta')).value.box_have, 7);
});

/** Ein Speicher-Adapter, der die nächsten `adapter.hold` Schreibvorgänge festhält, bis `held[i]()` sie freigibt. */
function heldAdapter(inner = createMemoryAdapter()) {
  const held = [];
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    hold: 0,
    batch: (ops, options) => {
      if (adapter.hold === 0) return inner.batch(ops, options);
      adapter.hold -= 1;
      return new Promise((resolve, reject) => { held.push(() => inner.batch(ops, options).then(resolve, reject)); });
    },
  };
  return { adapter, held, inner };
}

test('a second setMeta in the same tab stays in memory while the first write lands', async () => {
  const { adapter, held, inner } = heldAdapter();
  const { store } = await make({ adapter });
  adapter.hold = 2;
  const first = store.setMeta({ note_display: 'inline', box_have: 1 });
  const second = store.setMeta({ shift_step_minutes: 30, box_have: 2 });
  await nextTask();
  assert.equal(held.length, 1);                                       // das zweite beginnt erst nach dem ersten
  assert.deepEqual([store.getMeta().note_display, store.getMeta().shift_step_minutes, store.getMeta().box_have],
    ['inline', 30, 2]);

  held[0]();
  await first;                                                        // das erste ist angekommen, das zweite nicht
  assert.deepEqual([store.getMeta().note_display, store.getMeta().shift_step_minutes, store.getMeta().box_have],
    ['inline', 30, 2]);
  await nextTask();
  assert.equal(held.length, 2);
  held[1]();
  await second;

  const stored = (await inner.read('meta', 'meta')).value;
  for (const meta of [stored, store.getMeta()]) {
    assert.deepEqual([meta.note_display, meta.shift_step_minutes, meta.box_have], ['inline', 30, 2]);
  }
});

test('parallel setMeta calls of one tab never run out of attempts', async () => {
  const inner = createMemoryAdapter();
  const { store } = await make({ adapter: inner });

  const results = await Promise.allSettled([1, 2, 3, 4, 5, 6, 7].map((have) => store.setMeta({ box_have: have })));

  assert.deepEqual(results.map((result) => result.status), Array(7).fill('fulfilled'));
  assert.equal((await inner.read('meta', 'meta')).value.box_have, 7);
  assert.equal(store.getMeta().box_have, 7);
});

test('the later of two setMeta calls on the same field wins', async () => {
  const { adapter, held, inner } = heldAdapter();
  const { store } = await make({ adapter });
  adapter.hold = 1;                                                   // nur das erste Schreiben bleibt hängen
  const first = store.setMeta({ shift_step_minutes: 30 });
  const second = store.setMeta({ shift_step_minutes: 60 });
  await nextTask();

  held[0]();
  await Promise.all([first, second]);

  assert.equal((await inner.read('meta', 'meta')).value.shift_step_minutes, 60);
  assert.equal(store.getMeta().shift_step_minutes, 60);
});

test('_metaIdle waits for every queued meta change, also one queued while waiting', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('batch');
  const first = store.setMeta({ note_display: 'inline' });
  let idle = false;
  const idling = store._metaIdle().then(() => { idle = true; });
  await gate.reached;
  const second = store.setMeta({ shift_step_minutes: 30 });          // kommt dazu, während gewartet wird
  await nextTask();
  assert.equal(idle, false);

  gate.open();
  await idling;

  const stored = (await inner.read('meta', 'meta')).value;
  assert.deepEqual([stored.note_display, stored.shift_step_minutes], ['inline', 30]);
  await Promise.all([first, second]);
});

test('a load() while setMeta reads keeps the new value in memory', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('read', 'meta');
  const saving = store.setMeta({ note_display: 'inline' });
  await gate.reached;

  await store.load();                                                 // die Datenbank kennt den Wert noch nicht

  assert.equal(store.getMeta().note_display, 'inline');
  gate.open();
  await saving;
  assert.equal((await inner.read('meta', 'meta')).value.note_display, 'inline');
});

test('updateMeta gives up after MAX_WRITE_ATTEMPTS and writes nothing', async () => {
  const inner = createMemoryAdapter();
  let failing = false;
  let attempts = 0;
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, { expect = [] } = {}) => {
      if (failing && expect.length > 0) {                             // ein anderer Tab schreibt immer dazwischen
        attempts += 1;
        throw new StaleWriteError();
      }
      return inner.batch(ops, { expect });
    },
  };
  const { store } = await make({ adapter });
  const before = store.getMeta();
  failing = true;

  await assert.rejects(store.updateMeta(() => ({ note_display: 'inline' })),
    (error) => error instanceof StaleWriteError && /gleichzeitig an anderer Stelle/.test(error.message));

  assert.deepEqual([attempts, MAX_WRITE_ATTEMPTS], [5, 5]);
  assert.deepEqual(store.getMeta(), before);
  assert.equal((await inner.read('meta', 'meta')).value.note_display, 'line');
});

test('a change that throws in updateMeta writes nothing', async () => {
  const { adapter, calls } = recordingAdapter();
  const { store } = await make({ adapter });
  const before = store.getMeta();
  calls.length = 0;

  await assert.rejects(store.updateMeta(() => { throw new Error('nein'); }), /nein/);

  assert.deepEqual(calls.filter((call) => call.method === 'batch'), []);
  assert.deepEqual(store.getMeta(), before);
});

test('a change without anything to write leaves storage and memory alone', async () => {
  const { adapter, calls } = recordingAdapter();
  const { store } = await make({ adapter });
  await store.applyResponse(withDesktop(), emptySnapshot(), RES_TODAY);
  await store.setMeta({ sick_capable: true });
  const before = store.getMeta();
  calls.length = 0;

  await store.saveCategories({ categories: ['Projekt', 'Intern'], category_times: DEFAULTS.category_times });
  await store.markSettingsError('abgelehnt');                          // kein Block
  await store.clearSick(['2026-10-01']);                               // kein Krankheitstag
  await store.markSickError('2026-10-01', 'kein Tag');
  await store.updateMeta(() => undefined);                             // wie `null`: nichts zu schreiben

  assert.deepEqual(calls.filter((call) => call.method === 'batch'), []);
  assert.deepEqual(store.getMeta(), before);
});

test('a failed meta change does not hold up the next one', async () => {
  const inner = createMemoryAdapter();
  const { store } = await make({ adapter: inner });

  const failing = store.updateMeta(() => { throw new Error('nein'); });
  const next = store.setMeta({ note_display: 'inline' });

  await assert.rejects(failing, /nein/);
  await next;
  assert.equal((await inner.read('meta', 'meta')).value.note_display, 'inline');
});

test('after giving up, memory equals the stored meta: without the own patch, with later ones still pending', async () => {
  const backend = createMemoryBackend();
  const inner = createMemoryAdapter(backend);
  let stale = 0;
  let holdNext = false;
  let release = null;
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, { expect = [] } = {}) => {
      if (stale > 0 && expect.length > 0) {                          // ein anderer Tab schreibt immer dazwischen
        stale -= 1;
        throw new StaleWriteError();
      }
      if (holdNext) {
        holdNext = false;
        await new Promise((resolve) => { release = resolve; });
      }
      return inner.batch(ops, { expect });
    },
  };
  const { store } = await make({ adapter });
  await createMemoryAdapter(backend).batch([{ store: 'meta', op: 'put', key: 'meta', value: {   // ein anderer Tab
    ...store.getMeta(), note_display: 'inline' } }]);
  stale = MAX_WRITE_ATTEMPTS;
  holdNext = true;

  const first = store.setMeta({ shift_step_minutes: 30 });
  const second = store.setMeta({ box_have: 4 });
  await assert.rejects(first, StaleWriteError);

  const meta = store.getMeta();                                       // das zweite Schreiben hängt noch
  assert.deepEqual([meta.note_display, meta.shift_step_minutes, meta.box_have], ['inline', 10, 4]);
  for (let i = 0; i < 20 && !release; i += 1) await nextTask();
  assert.ok(release, 'das zweite Schreiben ist angekommen');
  release();
  await second;
  const stored = (await fresh(backend)).getMeta();
  assert.deepEqual(store.getMeta(), stored);
  assert.deepEqual([stored.note_display, stored.shift_step_minutes, stored.box_have], ['inline', 10, 4]);
});

test('a frozen store neither reads nor writes on updateMeta', async () => {
  const { store } = await make();
  const before = store.getMeta();
  await store.freeze();
  let computed = false;

  const result = await store.updateMeta(() => { computed = true; return { note_display: 'inline' }; });
  await store.setMeta({ push_signature: 'spät' });                    // z. B. ein Zeitplan-Versand nach dem Trennen

  assert.equal(computed, false);
  assert.deepEqual(result, before);
  assert.deepEqual(store.getMeta(), before);
});

test('setMeta sends a condition on the meta', async () => {
  const { adapter, calls } = recordingAdapter();
  const { store } = await make({ adapter });
  calls.length = 0;

  await store.setMeta({ note_display: 'inline' });

  const writes = calls.filter((call) => call.method === 'batch');
  assert.equal(writes.length, 1);
  assert.deepEqual(writes[0].options.expect.map(({ store: name, key }) => [name, key]), [['meta', 'meta']]);
  assert.equal(writes[0].options.expect[0].baseline.token, 'T0');     // der Stand, auf dem gerechnet wurde
});

test('with encryption on a stale tab still keeps the other tab\'s field', async () => {
  const keys = memoryVaultKeyStore();
  const { stores: [a, b], backend } = await tabs(2, { keys });
  await b.setMeta({ note_display: 'inline' });
  await a.setMeta({ shift_step_minutes: 30 });

  const meta = (await fresh(backend, keys)).getMeta();
  assert.deepEqual([meta.note_display, meta.shift_step_minutes], ['inline', 30]);
  assert.equal(backend.meta.get('meta').vault, 1);                    // wirklich versiegelt geschrieben
});

// --- Abgleich bedingt anwenden (#549) ---------------------------------------------------------------

bothModes('a day another tab saved while the request was out is not overwritten by the response', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.saveDay('2026-10-07', [SLOT]);                                // b, während a's Anfrage unterwegs ist (a hat nichts gesendet)
  await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);
  const day = (await fresh(backend));
  assert.deepEqual(day.getDay('2026-10-07').slots, [SLOT]);
  assert.ok(day.dirtyDates().includes('2026-10-07'));
});

bothModes('a clean day in the inner window another tab edited meanwhile is not deleted', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);
  await b.load();
  await b.saveDay('2026-10-07', [SLOT]);

  await a.applyResponse(parsedResponse(), emptySnapshot(), TODAY);   // a hält den Tag für sauber, die Antwort kennt ihn nicht

  for (const store of [await fresh(backend), a]) {
    assert.deepEqual(store.getDay('2026-10-07')?.slots, [SLOT]);
    assert.equal(store.getDay('2026-10-07').dirty, true);
  }
});

bothModes('a day another tab created that the response also brings keeps the other tab\'s version', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.saveDay('2026-10-07', [SLOT]);

  await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay(), '2026-10-06': remoteDay() } }),
    emptySnapshot(), TODAY);

  for (const store of [a, await fresh(backend)]) {                     // a hat neu geladen und neu gerechnet
    assert.deepEqual(store.getDay('2026-10-07').slots, [SLOT]);
    assert.equal(store.getDay('2026-10-07').dirty, true);
    assert.deepEqual(store.getDay('2026-10-06')?.slots, [OTHER]);      // der Rest der Antwort gilt
    assert.equal(store.getMeta().token, 'T1');
  }
});

bothModes('a reservation another tab saved during the request survives', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } }),
    emptySnapshot(), RES_TODAY);
  await b.load();
  await b.saveReservation('2026-10-20', [RES_LATE]);

  await a.applyResponse(parsedWith({}), emptySnapshot(a.snapshotReservations()), RES_TODAY);   // a hält ihn für sauber

  const day = (await fresh(backend)).getReservation('2026-10-20');
  assert.deepEqual([day?.slots, day?.dirty], [[RES_LATE], true]);
});

bothModes('a meta field another tab wrote during the request survives, and the response still applies', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.setMeta({ note_display: 'inline' });

  const applied = await a.applyResponse(parsedResponse(), emptySnapshot(), TODAY);

  assert.equal(applied, true);
  for (const meta of [(await fresh(backend)).getMeta(), a.getMeta()]) {
    assert.deepEqual([meta.note_display, meta.token], ['inline', 'T1']);
  }
});

test('an own saveDay between computing and writing is not overwritten', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('batch');
  const applying = store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }),
    store.snapshotDirty(), TODAY);
  await gate.reached;                                                 // gerechnet, das Schreiben der Antwort steht

  await store.saveDay('2026-10-07', [SLOT]);
  gate.open();
  await applying;

  const stored = (await inner.read('entries', '2026-10-07')).value;
  assert.deepEqual(stored.entry.slots, [SLOT]);
  assert.ok(stored.dirty_version > stored.synced_version);
  assert.deepEqual([store.getDay('2026-10-07').slots, store.getDay('2026-10-07').dirty], [[SLOT], true]);
  assert.equal((await inner.read('meta', 'meta')).value.token, 'T1');
});

test('after MAX_WRITE_ATTEMPTS the response is not applied and memory equals storage', async () => {
  const backend = createMemoryBackend();
  const inner = createMemoryAdapter(backend);
  let skewed = false;
  let attempts = 0;
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => (skewed ? { anders: true } : inner.baseline(name, key)),   // ein anderer Tab schreibt immer dazwischen
    batch: (ops, options) => {
      if (skewed) attempts += 1;
      return inner.batch(ops, options);
    },
  };
  const { store } = await make({ adapter });
  await store.saveDay('2026-10-05', [SLOT]);
  skewed = true;

  await assert.rejects(store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY),
    (error) => error instanceof StaleWriteError && /gleichzeitig an anderer Stelle/.test(error.message));

  assert.equal(attempts, MAX_WRITE_ATTEMPTS);
  assert.equal(store.getMeta().token, 'T0');
  const stored = await fresh(backend);
  assert.deepEqual(store.days(), stored.days());
  for (const date of stored.days()) assert.deepEqual(store.getDay(date), stored.getDay(date));
  assert.deepEqual(store.getMeta(), stored.getMeta());
});

test('applyResponse sends a condition for every record it writes or deletes', async () => {
  const backend = createMemoryBackend();
  const { adapter, calls } = recordingAdapter(createMemoryAdapter(backend));
  const { store } = await make({ adapter });
  await store.applyResponse(parsedWith({ '2026-10-20': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } },
    { entries: { '2026-10-06': remoteDay() } }), emptySnapshot(), TODAY);
  const before = Object.fromEntries(Object.entries(backend).map(([name, rows]) => [name, new Map(rows)]));
  calls.length = 0;

  await store.applyResponse(parsedWith({ '2026-10-21': { slots: [RES], modified_at: '2026-10-12T12:00:00Z' } },
    { entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);

  const writes = calls.filter((call) => call.method === 'batch');
  assert.equal(writes.length, 1);
  const { ops, options } = writes[0];
  const marks = (list) => list.map(({ store: name, key }) => `${name}/${key}`).sort();
  assert.deepEqual(marks(ops.filter((op) => op.op === 'delete')), ['entries/2026-10-06', 'reservations/2026-10-20']);
  assert.deepEqual(marks(options.expect), ['entries/2026-10-06', 'entries/2026-10-07', 'meta/meta',
    'reservations/2026-10-20', 'reservations/2026-10-21']);
  assert.deepEqual(marks(options.expect), [...new Set(marks(ops))]);
  for (const { store: name, key, baseline } of options.expect) {
    assert.deepEqual(baseline, before[name].get(key), `${name}/${key}`);   // der Stand, auf dem gerechnet wurde
  }
});

test('freeze settles only after a write already on its way has arrived; later writes go nowhere (#585)', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('batch');
  const saving = store.saveDay('2026-10-07', [SLOT]);
  await gate.reached;
  let settled = false;
  const freezing = store.freeze().then(async () => {
    settled = true;
    return (await inner.read('entries', '2026-10-07')).value;          // was unterwegs war, steht vor dem Löschen da
  });
  await nextTask();
  assert.equal(settled, false);

  gate.open();
  assert.notEqual(await freezing, undefined);
  await saving;
  await store.saveDay('2026-10-08', [SLOT]);
  assert.equal((await inner.read('entries', '2026-10-08')).value, undefined);
});

test('freeze locks at once: a write begun while it still waits goes nowhere (#585)', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('batch');
  const saving = store.saveDay('2026-10-07', [SLOT]);
  await gate.reached;
  const freezing = store.freeze();

  await store.saveDay('2026-10-08', [SLOT]);                         // beginnt, während freeze noch wartet
  gate.open();
  await freezing;
  await saving;

  assert.equal((await inner.read('entries', '2026-10-08')).value, undefined);
});

test('thaw drops a write made while frozen, also one that has not settled yet (#585)', async () => {
  const { store, adapter } = await make();
  await store.freeze();
  const saving = store.saveDay('2026-10-07', [SLOT]);                 // im selben Zug wie thaw

  await store.thaw();
  await saving;

  assert.equal(store.getDay('2026-10-07'), null);
  assert.equal((await adapter.read('entries', '2026-10-07')).value, undefined);
});

test('thaw makes the database the truth again and writes reach it (#585)', async () => {
  const { store, adapter } = await make();
  await store.saveDay('2026-10-05', [SLOT]);
  await store.freeze();
  await store.load();                                                 // ein Laden im eingefrorenen Zustand liest nichts
  assert.equal(store.getDay('2026-10-05'), null);

  await store.thaw();

  assert.equal(store.getMeta().token, 'T0');
  assert.notEqual(store.getDay('2026-10-05'), null);
  await store.saveDay('2026-10-06', [SLOT]);
  await store.setMeta({ note_display: 'inline' });
  assert.notEqual((await adapter.read('entries', '2026-10-06')).value, undefined);
  assert.equal((await adapter.read('meta', 'meta')).value.note_display, 'inline');
});

test('two thaws at once leave a store that writes to the database (#585)', async () => {
  const { store, adapter } = await make();
  await store.freeze();

  await Promise.all([store.thaw(), store.thaw()]);

  await store.saveDay('2026-10-06', [SLOT]);
  assert.notEqual((await adapter.read('entries', '2026-10-06')).value, undefined);
});

test('freezing twice and thawing once writes to the database again; thaw on a live store changes nothing', async () => {
  const { store, adapter } = await make();
  await store.thaw();
  await store.freeze();
  await store.freeze();

  await store.thaw();

  await store.saveDay('2026-10-06', [SLOT]);
  assert.notEqual((await adapter.read('entries', '2026-10-06')).value, undefined);
});

test('a frozen store ignores a late response', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-05', [SLOT]);
  const before = { meta: store.getMeta(), days: store.days() };
  await store.freeze();

  const applied = await store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }),
    store.snapshotDirty(), TODAY);

  assert.equal(applied, false);
  assert.deepEqual({ meta: store.getMeta(), days: store.days() }, before);
});

test('a store frozen while the response waits for a meta write applies nothing', async () => {
  const { adapter, held, inner } = heldAdapter();
  const { store } = await make({ adapter });
  adapter.hold = 1;
  const having = store.setMeta({ box_have: 3 });
  const applying = store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);
  await nextTask();
  void store.freeze();
  held[0]();
  await having;

  assert.equal(await applying, false);
  assert.equal(store.getDay('2026-10-07'), null);
  assert.equal((await inner.read('entries', '2026-10-07')).value, undefined);
  assert.equal((await inner.read('meta', 'meta')).value.token, 'T0');
});

test('a store frozen while its stale write is on its way does not reload', async () => {
  const { store, inner, holdAt } = await gatedStore();
  const gate = holdAt('batch');
  const applying = store.applyResponse(parsedResponse(), emptySnapshot(), TODAY);
  await gate.reached;
  await inner.batch([{ store: 'meta', op: 'put', key: 'meta', value: { ...store.getMeta(), token: 'T-OTHER' } }]);
  void store.freeze();
  gate.open();

  assert.equal(await applying, false);
  assert.equal(store.getMeta().device_id, 'phone-0001');               // nicht aus dem eingefrorenen Adapter neu geladen
});

test('a sick day reported while the response is applied survives', async () => {
  const backend = createMemoryBackend();
  const inner = createMemoryAdapter(backend);
  let hold = null;
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    async batch(ops, options) {
      await inner.batch(ops, options);                               // das Schreiben kommt an ...
      if (hold) {                                                     // ... ist aber erst später fertig
        const current = hold;
        hold = null;
        current.reached();
        await current.opened;
      }
    },
  };
  const { store } = await makeSick({ adapter });
  let reached;
  let open;
  const atGate = new Promise((resolve) => { reached = resolve; });
  hold = { reached, opened: new Promise((resolve) => { open = resolve; }) };
  const marking = store.markSick('2026-10-01', '2026-10-01');
  await atGate;

  const applying = store.applyResponse(sickResponse({}), sickSnapshot(store), SICK_TODAY);
  await nextTask();
  open();
  await Promise.all([marking, applying]);

  for (const meta of [store.getMeta(), (await fresh(backend)).getMeta()]) {
    assert.deepEqual([Object.keys(meta.sick), meta.token], [['2026-10-01'], 'T1']);
  }
});

bothModes('a response for a pairing another tab replaced meanwhile is not applied', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.setMeta({ key: KEY_K, seq: 3, token: 'T-A' });
  await b.load();
  await b.setMeta({ key: KEY_N, seq: 0, token: 'T-N' });              // b koppelt neu, während a's Anfrage unterwegs ist

  const applied = await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);

  assert.equal(applied, false);
  for (const store of [await fresh(backend), a]) {
    assert.deepEqual([store.getMeta().key, store.getMeta().token], [KEY_N, 'T-N']);
    assert.equal(store.getDay('2026-10-07'), null);
  }
});

test('a pairing stored in this tab while the response waits for a meta write wins', async () => {
  const { adapter, held, inner } = heldAdapter();
  const { store } = await make({ adapter });
  adapter.hold = 1;
  const having = store.setMeta({ box_have: 3 });
  const applying = store.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);
  const pairing = store.setMeta({ key: KEY_N, seq: 0, token: 'T-N' });   // neu gekoppelt; die Antwort gehört zur alten Kopplung
  await nextTask();
  held[0]();
  await Promise.all([having, pairing]);

  assert.equal(await applying, false);
  const stored = (await inner.read('meta', 'meta')).value;
  for (const meta of [stored, store.getMeta()]) assert.deepEqual([meta.key, meta.token], [KEY_N, 'T-N']);
  assert.equal(store.getDay('2026-10-07'), null);
});

// --- Check-in & Check-out (#582) -------------------------------------------------------------------

test('a stored meta without check-in fields loads with the defaults', async () => {
  const { store } = await make();
  const meta = store.getMeta();
  assert.equal(meta.checkin_enabled, false);
  assert.equal(meta.checkin_remind_in, 0);
  assert.equal(meta.checkin_remind_out, 0);
  assert.deepEqual(meta.checkin_off_categories, []);
  assert.equal(meta.checkin_shift, null);
});

test('stored check-in fields are cleaned on load', async () => {
  const adapter = createMemoryAdapter();
  const first = new Store(adapter, clock());
  await first.load();
  await first.setMeta({
    checkin_enabled: true, checkin_remind_in: -5, checkin_remind_out: null, checkin_off_categories: ['A', 3],
    checkin_shift: { date: '2026-10-08', slot: { start: 'kaputt' }, started: '08:00', pause: 0 },
  });
  const second = new Store(adapter, clock());
  await second.load();
  const meta = second.getMeta();
  assert.equal(meta.checkin_enabled, true);
  assert.equal(meta.checkin_remind_in, -5);
  assert.equal(meta.checkin_remind_out, null);
  assert.deepEqual(meta.checkin_off_categories, ['A']);
  assert.equal(meta.checkin_shift, null);
});

const SHIFT = {
  date: TODAY, slot: { start: '08:00', end: '12:00', kategorie: 'Projekt', pause: 0 }, started: '08:05', pause: 30,
};
const TIMES = { start: '08:05', end: '12:10', pause: 30 };
const CHECKOUT = { ...TIMES, shift: SHIFT };                          // die Schicht, für die der Dialog offen ist
const CHECKED_OUT = { ...TIMES, kategorie: 'Projekt' };
/** Die Schicht, bei der ein anderer Tab eincheckt, nachdem er SHIFT verworfen hat. */
const NEWER_SHIFT = { date: TODAY, slot: { start: '14:00', end: '18:00', kategorie: 'Support', pause: 0 }, started: '14:10', pause: 0 };
const isCheckinError = (kind) => (error) => error instanceof CheckinError && error.kind === kind;

/** Ein geladener Tab über `adapter`. */
async function loaded(adapter) {
  const store = new Store(adapter, clock());
  await store.load();
  return store;
}

bothModes('two tabs checking in at once: exactly one wins, the loser sees the running shift', async () => {
  const { stores: [a, b], backend } = await tabs();

  const results = await Promise.allSettled([a.checkin(SHIFT), b.checkin({ ...SHIFT, started: '08:10' })]);

  assert.deepEqual(results.map((result) => result.status).sort(), ['fulfilled', 'rejected']);
  const stored = (await fresh(backend)).getMeta().checkin_shift;
  assert.ok(stored);
  const lost = results.find((result) => result.status === 'rejected');
  assert.ok(isCheckinError('running')(lost.reason), String(lost.reason));
  assert.deepEqual(lost.reason.shift, stored);
  for (const store of [a, b]) assert.deepEqual(store.getMeta().checkin_shift, stored);   // der Verlierer hat neu geladen
});

bothModes('checkin with a broken shift is refused as invalid and writes nothing', async () => {
  const { stores: [store], backend } = await tabs(1);

  await assert.rejects(store.checkin({ ...SHIFT, started: '25:00' }), isCheckinError('invalid'));

  for (const tab of [store, await fresh(backend)]) assert.equal(tab.getMeta().checkin_shift, null);
});

bothModes('checkout adds the slot and clears the shift in one conditional write', async () => {
  const backend = createMemoryBackend();
  const { adapter, calls } = recordingAdapter(tabAdapter(backend, activeKeys));
  const store = await loaded(adapter);
  await store.checkin(SHIFT);
  const before = structuredClone(backend.meta.get('meta'));
  calls.length = 0;

  await store.checkout(CHECKOUT);

  const writes = calls.filter((call) => call.method === 'batch');
  assert.equal(writes.length, 1);
  const marks = (list) => list.map(({ store: name, key }) => `${name}/${key}`).sort();
  assert.deepEqual(marks(writes[0].ops), ['entries/2026-10-08', 'meta/meta']);
  assert.deepEqual(marks(writes[0].options.expect), ['entries/2026-10-08', 'meta/meta']);
  const baseline = (name) => writes[0].options.expect.find((item) => item.store === name).baseline;
  assert.equal(baseline('entries'), undefined);                       // der Tag war leer
  assert.deepEqual(baseline('meta'), before);                         // der Stand mit der Schicht
  for (const tab of [store, await fresh(backend)]) {
    assert.deepEqual(tab.getDay(TODAY).slots, [CHECKED_OUT]);
    assert.equal(tab.getDay(TODAY).dirty, true);
    assert.equal(tab.getMeta().checkin_shift, null);
  }
});

bothModes('checkout after another tab saved the same day keeps that tab\'s slots', async () => {
  const backend = createMemoryBackend();
  const { adapter, holdAt } = gatedAdapter(tabAdapter(backend, activeKeys));
  const a = await loaded(adapter);
  const b = await fresh(backend);
  await a.checkin(SHIFT);
  const gate = holdAt('read', 'entries');
  const checking = a.checkout(CHECKOUT);
  await gate.reached;                                                 // a hat den leeren Tag gelesen

  await b.saveDay(TODAY, [OTHER]);
  gate.open();
  await checking;

  for (const tab of [a, await fresh(backend)]) {
    assert.deepEqual(tab.getDay(TODAY).slots, [CHECKED_OUT, OTHER]);
    assert.equal(tab.getMeta().checkin_shift, null);
  }
});

bothModes('checkout waits for an own saveDay still on its way', async () => {
  const backend = createMemoryBackend();
  const { adapter, held } = heldAdapter(tabAdapter(backend, activeKeys));
  const store = await loaded(adapter);
  await store.checkin(SHIFT);
  adapter.hold = 1;
  const saving = store.saveDay(TODAY, [OTHER]);                        // das Schreiben hängt

  const checking = store.checkout(CHECKOUT);
  for (let i = 0; i < 10; i += 1) await nextTask();
  held[0]();
  await Promise.all([saving, checking]);

  for (const tab of [store, await fresh(backend)]) {
    assert.deepEqual(tab.getDay(TODAY).slots, [CHECKED_OUT, OTHER]);
    assert.equal(tab.getMeta().checkin_shift, null);
  }
});

bothModes('a second checkout from another tab adds nothing and refreshes memory', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.checkin(SHIFT);
  await b.load();                                                     // b zeigt die Schicht
  await a.checkout(CHECKOUT);

  await assert.rejects(b.checkout({ ...CHECKOUT, end: '12:20' }), isCheckinError('none'));

  assert.equal(b.getMeta().checkin_shift, null);
  for (const tab of [b, await fresh(backend)]) assert.deepEqual(tab.getDay(TODAY).slots, [CHECKED_OUT]);
});

bothModes('a failing write leaves neither a slot without shift end nor a lost shift', async () => {
  const backend = createMemoryBackend();
  const inner = tabAdapter(backend, activeKeys);
  let failing = false;
  let writes = 0;
  const store = await loaded({
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, options) => {
      if (!failing) return inner.batch(ops, options);
      writes += 1;
      throw new Error('Speicher voll');
    },
  });
  await store.checkin(SHIFT);
  const before = store.getMeta();
  failing = true;

  await assert.rejects(store.checkout(CHECKOUT), /Speicher voll/);

  assert.equal(writes, 1);                                            // kein Neuversuch
  assert.deepEqual(store.getMeta(), before);
  assert.equal(store.getDay(TODAY), null);
  const stored = await fresh(backend);
  assert.deepEqual(stored.getMeta().checkin_shift, SHIFT);
  assert.equal(stored.getDay(TODAY), null);
});

bothModes('markDayError during the checkout commit leaves the slot and the cleared shift', async () => {
  const backend = createMemoryBackend();
  // Unter dem Vault festgehalten: die Schreibvorgänge kommen in der Reihenfolge an, in der sie freigegeben werden.
  const { adapter: raw, held } = heldAdapter(createMemoryAdapter(backend));
  const store = await loaded(activeKeys ? createVaultAdapter(raw, { keys: activeKeys, encrypt: true }) : raw);
  await store.saveDay(TODAY, [OTHER]);
  const { versions } = store.snapshotDirty();                         // gesendet; die Antwort lehnt den Tag ab
  await store.checkin(SHIFT);
  raw.hold = 2;
  const checking = store.checkout(CHECKOUT);
  while (held.length === 0) await nextTask();                         // das Schreiben des Check-outs steht

  const marking = store.markDayError(TODAY, 'abgelehnt', versions[TODAY]);
  for (let i = 0; i < 10; i += 1) await nextTask();
  for (const release of [...held]) release();
  await Promise.all([checking, marking]);
  raw.hold = 0;

  for (const tab of [store, await fresh(backend)]) {
    const day = tab.getDay(TODAY);
    assert.deepEqual(day.slots, [CHECKED_OUT, OTHER]);
    assert.equal(day.error, null);
    assert.equal(tab.getMeta().checkin_shift, null);
  }
});

bothModes('markDayError while the checkout reads writes nothing, even if its write would land late', async () => {
  const backend = createMemoryBackend();
  // Unter dem Vault festgehalten: ein langsames Versiegeln ließe das Schreiben von markDayError nach dem Check-out ankommen.
  const { adapter: raw, held } = heldAdapter(createMemoryAdapter(backend));
  const { adapter, holdAt } = gatedAdapter(activeKeys ? createVaultAdapter(raw, { keys: activeKeys, encrypt: true }) : raw);
  const store = await loaded(adapter);
  await store.saveDay(TODAY, [OTHER]);
  const { versions } = store.snapshotDirty();                         // gesendet; die Antwort lehnt den Tag ab
  await store.checkin(SHIFT);
  const gate = holdAt('read', 'entries');
  const checking = store.checkout(CHECKOUT);
  await gate.reached;                                                 // der Check-out hat den Tag gelesen

  raw.hold = 1;
  const marking = store.markDayError(TODAY, 'abgelehnt', versions[TODAY]);
  for (let i = 0; i < 10; i += 1) await nextTask();
  raw.hold = 0;
  gate.open();
  await checking;
  for (const release of [...held]) release();
  await marking;

  for (const tab of [store, await fresh(backend)]) {
    const day = tab.getDay(TODAY);
    assert.deepEqual(day.slots, [CHECKED_OUT, OTHER]);
    assert.equal(day.error, null);
    assert.equal(tab.getMeta().checkin_shift, null);
  }
});

test('after a checkout, succeeded or refused, markDayError marks the day again', async () => {
  const marks = async (store) => {
    await store.markDayError(TODAY, 'abgelehnt');
    return store.getDay(TODAY).error;
  };
  // Erfolg
  const { stores: [done] } = await tabs(1);
  await done.checkin(SHIFT);
  await done.checkout(CHECKOUT);
  assert.equal(await marks(done), 'abgelehnt');
  // Abgelehnt beim Prüfen des Tages (überlappt)
  const { stores: [refused] } = await tabs(1);
  await refused.saveDay(TODAY, [{ start: '09:00', end: '10:00', pause: 0, kategorie: '' }]);
  await refused.checkin(SHIFT);
  await assert.rejects(refused.checkout(CHECKOUT), isCheckinError('invalid'));
  assert.equal(await marks(refused), 'abgelehnt');
  // Gescheitert beim Schreiben
  const inner = createMemoryAdapter();
  let failing = false;
  const broken = await loaded({
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, options) => {
      if (failing) { failing = false; throw new Error('Speicher voll'); }
      return inner.batch(ops, options);
    },
  });
  await broken.saveDay(TODAY, [OTHER]);
  await broken.checkin(SHIFT);
  failing = true;
  await assert.rejects(broken.checkout(CHECKOUT), /Speicher voll/);
  assert.equal(await marks(broken), 'abgelehnt');
});

bothModes('checkout after a failed saveDay keeps its slot unsent when the sync of that save answers', async () => {
  const backend = createMemoryBackend();
  const inner = tabAdapter(backend, activeKeys);
  let failNext = false;
  const { store } = await make({ adapter: {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, options) => {
      if (!failNext) return inner.batch(ops, options);
      failNext = false;
      throw new Error('Speicher voll');
    },
  } });
  const early = { start: '06:00', end: '07:00', pause: 0, kategorie: 'Intern' };
  const edited = { ...early, end: '07:30' };
  const own = (slots, modifiedAt) => remoteDay(slots, { modified_at: modifiedAt, device_id: 'phone-0001' });
  await store.saveDay(TODAY, [early]);
  await store.applyResponse(parsedResponse({ entries: { [TODAY]: own([early], '2026-10-08T12:00:00Z') } }),
    store.snapshotDirty(), TODAY);                                     // bestätigt, Version 1
  await store.checkin(SHIFT);
  failNext = true;
  await assert.rejects(store.saveDay(TODAY, [edited]), /Speicher voll/);   // der Speicher trägt Version 2, die Datenbank 1
  const sent = store.snapshotDirty();                                 // ein Abgleich sendet die gescheiterte Fassung
  assert.equal(sent.versions[TODAY], 2);

  await store.checkout(CHECKOUT);                                     // während der Abgleich unterwegs ist
  await store.applyResponse(parsedResponse({ entries: { [TODAY]: own([edited], '2026-10-08T12:00:01Z') } }), sent, TODAY);

  for (const tab of [store, await fresh(backend)]) {
    const day = tab.getDay(TODAY);
    assert.deepEqual(day.slots, [early, CHECKED_OUT]);                // der ausgecheckte Slot ist nicht als bestätigt verloren
    assert.equal(day.dirty, true);
    assert.equal(tab.getMeta().checkin_shift, null);
  }
});

bothModes('checkout that overlaps an existing slot is refused and the shift keeps running', async () => {
  const { stores: [store], backend } = await tabs(1);
  const late = { start: '11:00', end: '13:00', pause: 0, kategorie: '' };
  await store.saveDay(TODAY, [late]);
  await store.checkin(SHIFT);

  await assert.rejects(store.checkout(CHECKOUT),
    (error) => isCheckinError('invalid')(error) && error.message === 'Zeitslots dürfen sich zeitlich nicht überlappen.');

  for (const tab of [store, await fresh(backend)]) {
    assert.deepEqual(tab.getMeta().checkin_shift, SHIFT);
    assert.deepEqual(tab.getDay(TODAY).slots, [late]);
  }
});

bothModes('checkout on a day that became a sick day is refused', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.checkin(SHIFT);
  await b.setMeta({ sick_capable: true });                            // a weiß davon nichts
  await b.markSick(TODAY, TODAY);

  await assert.rejects(a.checkout(CHECKOUT), isCheckinError('sick'));

  const stored = await fresh(backend);
  assert.deepEqual(stored.getMeta().checkin_shift, SHIFT);
  assert.equal(stored.getDay(TODAY), null);
});

bothModes('a running shift survives applyResponse, reload and another tab writing meta', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.checkin(SHIFT);

  await b.setMeta({ note_display: 'inline' });                         // b kennt die Schicht nicht
  await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);
  await a.load();

  assert.deepEqual(b.getMeta().checkin_shift, SHIFT);
  for (const tab of [a, await fresh(backend)]) {
    const meta = tab.getMeta();
    assert.deepEqual([meta.checkin_shift, meta.note_display, meta.token], [SHIFT, 'inline', 'T1']);
  }
});

bothModes('discardShift removes the shift without adding a slot', async () => {
  const backend = createMemoryBackend();
  const { adapter, calls } = recordingAdapter(tabAdapter(backend, activeKeys));
  const store = await loaded(adapter);
  await store.checkin(SHIFT);

  const meta = await store.discardShift(SHIFT);

  assert.equal(meta.checkin_shift, null);
  for (const tab of [store, await fresh(backend)]) {
    assert.equal(tab.getMeta().checkin_shift, null);
    assert.deepEqual(tab.days(), []);
  }
  calls.length = 0;
  await assert.rejects(store.discardShift(SHIFT), isCheckinError('none'));   // keine Schicht: nichts zu schreiben
  assert.deepEqual(calls.filter((call) => call.method === 'batch'), []);
});

bothModes('checkout from a stale tab does not close another tab\'s newer shift', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.checkin(SHIFT);
  await b.load();                                                     // b öffnet den Check-out-Dialog für SHIFT
  await a.discardShift(SHIFT);
  await a.checkin(NEWER_SHIFT);

  await assert.rejects(b.checkout(CHECKOUT), isCheckinError('none'));

  for (const tab of [b, await fresh(backend)]) {                      // b hat neu geladen und zeigt NEWER_SHIFT
    assert.equal(tab.getDay(TODAY), null);
    assert.deepEqual(tab.getMeta().checkin_shift, NEWER_SHIFT);
  }
});

bothModes('discard from a stale tab does not remove another tab\'s newer shift', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.checkin(SHIFT);
  await b.load();
  await a.discardShift(SHIFT);
  await a.checkin(NEWER_SHIFT);

  await assert.rejects(b.discardShift(SHIFT), isCheckinError('none'));

  for (const tab of [b, await fresh(backend)]) assert.deepEqual(tab.getMeta().checkin_shift, NEWER_SHIFT);
});

test('checkout and discard compare the whole shift: one field off counts as none and writes nothing', async () => {
  const { stores: [store], backend } = await tabs(1);
  await store.checkin(SHIFT);
  const variants = [
    { ...SHIFT, date: '2026-10-07' }, { ...SHIFT, started: '08:10' }, { ...SHIFT, pause: 15 },
    { ...SHIFT, slot: { ...SHIFT.slot, start: '08:30' } }, { ...SHIFT, slot: { ...SHIFT.slot, end: '12:30' } },
    { ...SHIFT, slot: { ...SHIFT.slot, kategorie: 'Support' } }, undefined,
  ];
  for (const shift of variants) {
    await assert.rejects(store.checkout({ ...TIMES, shift }), isCheckinError('none'), JSON.stringify(shift));
    await assert.rejects(store.discardShift(shift), isCheckinError('none'), JSON.stringify(shift));
  }

  for (const tab of [store, await fresh(backend)]) {
    assert.deepEqual(tab.getMeta().checkin_shift, SHIFT);
    assert.equal(tab.getDay(TODAY), null);
  }
});

bothModes('checkout on a day with unknown notes adds no notiz and keeps notes_known false', async () => {
  const { stores: [a, b], backend } = await tabs();
  await a.setMeta({ slot_notes: true });
  await a.saveDay(TODAY, [{ ...OTHER, notiz: 'Wartung' }], { notesKnown: true });   // a kennt die Notizen
  await a.checkin(SHIFT);
  await b.saveDay(TODAY, [{ ...OTHER, pause: 15 }]);                  // b speichert ohne Notizwissen

  await a.checkout({ ...CHECKOUT, notiz: 'Kunde Mustermann' });

  for (const tab of [a, await fresh(backend)]) {
    const day = tab.getDay(TODAY);
    assert.deepEqual(day.slots, [CHECKED_OUT, { ...OTHER, pause: 15 }]);
    assert.equal(day.notes_known, false);
  }
  // ohne `notiz` erbt der Desktop seine Notizen; ein `notiz: ""` an OTHER löschte „Wartung“ dort
  assert.deepEqual(a.snapshotDirty().entries[TODAY].slots, [CHECKED_OUT, { ...OTHER, pause: 15 }]);
});

bothModes('checkout on a new day with slot_notes keeps the notiz', async () => {
  const { stores: [store], backend } = await tabs(1);
  await store.setMeta({ slot_notes: true });
  await store.checkin(SHIFT);

  await store.checkout({ ...CHECKOUT, notiz: '  Kunde Mustermann  ' });

  for (const tab of [store, await fresh(backend)]) {
    const day = tab.getDay(TODAY);
    assert.deepEqual(day.slots, [{ ...CHECKED_OUT, notiz: 'Kunde Mustermann' }]);
    assert.equal(day.notes_known, true);
  }
  // Ein zweiter Check-out ohne Notiz am jetzt bekannten Tag: `notiz: ""`, die vorhandene Notiz bleibt.
  const second = { ...SHIFT, slot: { ...SHIFT.slot, start: '13:00', end: '17:00' }, started: '13:00' };
  await store.checkin(second);
  await store.checkout({ start: '13:00', end: '17:00', pause: 0, shift: second });
  assert.deepEqual(store.getDay(TODAY).slots, [{ ...CHECKED_OUT, notiz: 'Kunde Mustermann' },
    { start: '13:00', end: '17:00', pause: 0, kategorie: 'Projekt', notiz: '' }]);
});

bothModes('checkout within the same five minutes is refused as invalid', async () => {
  const { stores: [store], backend } = await tabs(1);
  await store.checkin(SHIFT);

  await assert.rejects(store.checkout({ start: '08:05', end: '08:05', pause: 0, shift: SHIFT }),
    (error) => isCheckinError('invalid')(error) && error.message === 'Endzeit muss nach Startzeit liegen');

  for (const tab of [store, await fresh(backend)]) {
    assert.deepEqual(tab.getMeta().checkin_shift, SHIFT);
    assert.equal(tab.getDay(TODAY), null);
  }
});

test('checkout gives up after MAX_WRITE_ATTEMPTS: the shift keeps running and memory equals storage', async () => {
  const backend = createMemoryBackend();
  const inner = createMemoryAdapter(backend);
  let failing = false;
  let attempts = 0;
  const store = await loaded({
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, { expect = [] } = {}) => {
      if (failing && expect.length > 0) {                             // ein anderer Tab schreibt immer dazwischen
        attempts += 1;
        throw new StaleWriteError();
      }
      return inner.batch(ops, { expect });
    },
  });
  await store.checkin(SHIFT);
  await createMemoryAdapter(backend).batch([{ store: 'entries', op: 'put', key: '2026-10-06',   // ein anderer Tab
    value: { entry: remoteDay(), dirty_version: 0, synced_version: 0, error: null } }]);
  failing = true;

  await assert.rejects(store.checkout(CHECKOUT), StaleWriteError);

  assert.equal(attempts, MAX_WRITE_ATTEMPTS);
  const stored = await fresh(backend);
  assert.deepEqual(store.getMeta(), stored.getMeta());
  assert.deepEqual(store.days(), ['2026-10-06']);                     // neu geladen
  assert.deepEqual(stored.getMeta().checkin_shift, SHIFT);
  assert.equal(stored.getDay(TODAY), null);
});

test('a frozen store neither reads nor writes on checkout', async () => {
  const inner = createMemoryAdapter();
  const store = await loaded(inner);
  await store.checkin(SHIFT);
  const before = store.getMeta();
  await store.freeze();

  await store.checkout(CHECKOUT);

  assert.deepEqual(store.getMeta(), before);
  assert.equal(store.getDay(TODAY), null);
  assert.deepEqual((await inner.read('meta', 'meta')).value.checkin_shift, SHIFT);
});

test('a store frozen while checkout reads changes neither storage nor memory', async () => {
  const { store, inner, holdAt } = await gatedStore();
  await store.checkin(SHIFT);
  const before = store.getMeta();
  const gate = holdAt('read', 'meta');
  const checking = store.checkout(CHECKOUT);
  await gate.reached;

  void store.freeze();                                                // Trennen, während der Check-out liest
  gate.open();
  await checking;

  assert.deepEqual(store.getMeta(), before);
  assert.equal(store.getDay(TODAY), null);
  assert.deepEqual((await inner.read('meta', 'meta')).value.checkin_shift, SHIFT);
  assert.equal((await inner.read('entries', TODAY)).value, undefined);
});

bothModes('restamping a day from the future never overwrites what another tab saved', async () => {
  const { stores: [a, b], backend, clocks } = await tabs();
  clocks[0].advance(3600000);
  await a.saveDay('2026-10-07', [OTHER]);
  clocks[0].advance(-3600000);
  await b.load();
  await b.saveDay('2026-10-07', [LATE]);

  assert.deepEqual(await a.restampFutureDays('2026-10-07'), []);          // a kennt den Stand von b nicht: nichts schreiben, neu laden

  for (const store of [a, await fresh(backend)]) assert.deepEqual(store.getDay('2026-10-07').slots, [LATE]);
  assert.deepEqual(await a.restampFutureDays('2026-10-07'), ['2026-10-07']);
  assert.deepEqual((await fresh(backend)).getDay('2026-10-07').slots, [LATE]);
});

test('restamping leaves transferred days and stamps within the allowed lead alone', async () => {
  const { store } = await make();
  await store.applyResponse(parsedResponse({ entries: {
    '2026-10-06': remoteDay([OTHER], { modified_at: '2026-10-09T12:00:00Z' }),
    '2026-10-07': remoteDay([OTHER], { modified_at: '2026-10-08T12:10:00Z' }) } }), store.snapshotDirty(), TODAY);
  await store.saveDay('2026-10-07', [SLOT]);                  // überbietet den Stand des Desktops: 12:10:01

  assert.deepEqual(await store.restampFutureDays('2026-10-05'), []);

  assert.equal(store.getDay('2026-10-06').modified_at, '2026-10-09T12:00:00Z');
  assert.equal(store.getDay('2026-10-07').modified_at, '2026-10-08T12:10:01Z');
});

test('restamping leaves the day of a running checkout alone', async () => {
  const { store, now } = await make();
  now.advance(3600000);
  await store.saveDay('2026-10-07', [SLOT]);
  now.advance(-3600000);
  store._checkoutDay = '2026-10-07';
  assert.deepEqual(await store.restampFutureDays('2026-10-07'), []);
  store._checkoutDay = null;
  assert.deepEqual(await store.restampFutureDays('2026-10-07'), ['2026-10-07']);
});

// --- Ein anderer Tab hat alles gelöscht (#590) -----------------------------------------------------------

test('neither an answer of the desktop nor a check-out brings anything back after a wipe', async () => {
  const actions = {
    applyResponse: (store) => store.applyResponse(
      parsedResponse({ entries: { '2026-10-07': remoteDay([OTHER]) } }), store.snapshotDirty(), TODAY),
    checkout: (store) => store.checkout(CHECKOUT),
  };
  for (const [name, act] of Object.entries(actions)) {
    const backend = createMemoryBackend();
    const store = await loaded(createMemoryAdapter(backend));
    await store.checkin(SHIFT);
    await createVaultAdapter(createMemoryAdapter(backend), { keys: memoryVaultKeyStore() }).wipe();

    await assert.rejects(act(store), WipedError, name);

    assert.equal(backend.entries.size, 0, name);
    assert.equal(backend.meta.has('meta'), false, name);
  }
});
