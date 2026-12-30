// pwa/test/write-guard.test.js
// Bezugspunkte und bedingtes Schreiben der Speicher-Attrappe: ein Tab überschreibt nichts,
// was ein anderer seit seinem Lesen geändert hat.
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { StaleWriteError, WIPE_KEY, WipedError, sameRaw, createSeenRecords } from '../write-guard.js';
import { createMemoryAdapter, createMemoryBackend } from '../memory-adapter.js';

const two = () => { const backend = createMemoryBackend(); return [createMemoryAdapter(backend), createMemoryAdapter(backend), backend]; };
const META = (v) => ({ store: 'meta', op: 'put', key: 'meta', value: v });
const cond = (baseline) => ({ expect: [{ store: 'meta', key: 'meta', baseline }] });

test('a record another adapter changed since this one read it fails the condition and nothing is written', async () => {
  const [a, b, backend] = two();
  await a.getAll('meta');
  const base = a.baseline('meta', 'meta');
  await b.batch([META({ token: 'B' })]);
  await assert.rejects(a.batch([META({ token: 'A' }), { store: 'entries', op: 'put', key: '2026-10-07', value: { x: 1 } }],
    { expect: [{ store: 'meta', key: 'meta', baseline: base }] }), StaleWriteError);
  assert.deepEqual(backend.meta.get('meta'), { token: 'B' });
  assert.equal(backend.entries.has('2026-10-07'), false);
});

test('the error carries a German message and its name', () => {
  const e = new StaleWriteError();
  assert.equal(e.name, 'StaleWriteError');
  assert.equal(e.message, 'Der Speicher wurde gleichzeitig an anderer Stelle geändert.');
});

test('own writes become the baseline', async () => {
  const [a] = two();
  await a.batch([META({ n: 1 })]);
  assert.deepEqual(a.baseline('meta', 'meta'), { n: 1 });
  await a.batch([META({ n: 2 })], cond(a.baseline('meta', 'meta')));
  await a.batch([{ store: 'meta', op: 'delete', key: 'meta' }]);
  assert.equal(a.baseline('meta', 'meta'), undefined);
});

test('a record never read counts as absent', async () => {
  const [a] = two();
  assert.equal(a.baseline('meta', 'meta'), undefined);
  await a.batch([META({ n: 1 })], cond(undefined));
  const [c, d] = two();
  await d.batch([META({ n: 9 })]);
  await assert.rejects(c.batch([META({ n: 1 })], cond(c.baseline('meta', 'meta'))), StaleWriteError);
});

test('getAll forgets records that are gone', async () => {
  const [a, b] = two();
  await b.batch([{ store: 'entries', op: 'put', key: 'D', value: { x: 1 } }]);
  await a.getAll('entries');
  assert.deepEqual(a.baseline('entries', 'D'), { x: 1 });
  await b.batch([{ store: 'entries', op: 'delete', key: 'D' }]);
  await a.getAll('entries');
  assert.equal(a.baseline('entries', 'D'), undefined);
});

test('read returns the fresh value with its baseline and does not move the remembered one', async () => {
  const [a, b] = two();
  await a.getAll('meta');
  await b.batch([META({ token: 'B' })]);
  const r = await a.read('meta', 'meta');
  assert.deepEqual(r.value, { token: 'B' });
  assert.ok(sameRaw(r.baseline, r.value));
  assert.equal(a.baseline('meta', 'meta'), undefined);
  assert.equal((await a.read('meta', 'fehlt')).value, undefined);
});

test('a baseline taken before an own write no longer holds after it', async () => {
  const [a] = two();
  await a.batch([META({ n: 1 })]);
  const base = a.baseline('meta', 'meta');
  await a.batch([META({ n: 2 })]);
  await assert.rejects(a.batch([META({ n: 3 })], cond(base)), StaleWriteError);
});

test('returned values and baselines are copies', async () => {
  const [a, , backend] = two();
  await a.batch([META({ n: 1 })]);
  a.baseline('meta', 'meta').n = 99;
  (await a.getAll('meta'))[0].value.n = 98;
  assert.deepEqual(backend.meta.get('meta'), { n: 1 });
  assert.deepEqual(a.baseline('meta', 'meta'), { n: 1 });
});

test('without a condition a batch writes as before', async () => {
  const [a, b, backend] = two();
  await b.batch([META({ token: 'B' })]);
  await a.batch([META({ token: 'A' })]);
  assert.deepEqual(backend.meta.get('meta'), { token: 'A' });
  assert.equal(createMemoryAdapter().baseline('meta', 'x'), undefined);
});

test('createSeenRecords remembers copies per store', () => {
  const seen = createSeenRecords();
  const v = { a: 1 };
  seen.rememberStore('meta', [{ key: 'k', value: v }]);
  v.a = 2;
  assert.deepEqual(seen.baseline('meta', 'k'), { a: 1 });
  seen.rememberOps([{ store: 'meta', op: 'delete', key: 'k' }]);
  assert.equal(seen.baseline('meta', 'k'), undefined);
});

test('sameRaw', () => {
  assert.equal(sameRaw(undefined, undefined), true);
  assert.equal(sameRaw(undefined, {}), false);
  assert.equal(sameRaw({ a: 1 }, { a: 1 }), true);
  assert.equal(sameRaw({ a: 1 }, { a: 2 }), false);
});

// --- Alles gelöscht (#590) ---------------------------------------------------------------------------

const DAY = { store: 'entries', op: 'put', key: '2026-10-07', value: { x: 1 } };

test('clear empties the whole store, also records this adapter never read', async () => {
  const [a, b, backend] = two();
  await b.batch([DAY]);
  await a.batch([{ store: 'entries', op: 'clear' }]);
  assert.equal(backend.entries.size, 0);
  assert.equal(a.baseline('entries', '2026-10-07'), undefined);
});

test('a write with another wipe id than the stored one writes nothing and says so', async () => {
  const [a, b, backend] = two();
  await b.batch([{ store: 'meta', op: 'put', key: WIPE_KEY, value: 'neu' }]);
  await assert.rejects(a.batch([DAY], { epoch: undefined }), WipedError);
  await assert.rejects(a.batch([DAY], { epoch: 'alt' }), WipedError);
  assert.equal(backend.entries.size, 0);
  await a.batch([DAY], { epoch: 'neu' });
  assert.equal(backend.entries.size, 1);
});

test('the wipe id wins over a changed record: retrying a wiped database makes no sense', async () => {
  const [a, b] = two();
  await b.batch([META({ token: 'B' }), { store: 'meta', op: 'put', key: WIPE_KEY, value: 'neu' }]);
  await assert.rejects(a.batch([DAY], { ...cond(undefined), epoch: 'alt' }), WipedError);
});
