// pwa/test/db.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { openDatabase, requestPersistentStorage } from '../db.js';
import { StaleWriteError, WIPE_KEY, WipedError } from '../write-guard.js';

/** Minimale Attrappe der IndexedDB-Schnittstelle: genug für Form und Fehlerpfade. Die Handler
 *  werden von `db.js` NACH dem Aufruf zugewiesen, deshalb feuern die Attrappen per Microtask. */
function fakeFactory({ failOpen = false, throwOnSecondPut = false, failRequest = false, blocked = false, existing = [] } = {}) {
  const data = { entries: new Map(), meta: new Map(), reservations: new Map() };
  const created = [...existing];       // schon vorhandene Object Stores (Upgrade einer älteren Datenbank)
  const log = { aborted: false, closed: 0 };
  let puts = 0;
  const factory = {
    open() {
      const request = {};
      queueMicrotask(() => {
        if (failOpen) {
          request.error = new Error('kaputt');
          request.onerror();
          return;
        }
        request.result = {
          objectStoreNames: { contains: (name) => created.includes(name) },
          createObjectStore: (name) => created.push(name),
          close: () => { log.closed += 1; },
          transaction(_names, mode) {
            // Wie der Browser: nach Commit oder Abbruch nimmt die Transaktion keine Anfragen mehr an.
            const inactiveCheck = () => {
              if (transaction.completed || transaction.aborted) throw new Error('TransactionInactiveError');
            };
            const transaction = {
              pending: 0,
              aborted: false,
              objectStore: (name) => ({
                get: (key) => {
                  inactiveCheck();
                  const r = {};
                  transaction.pending += 1;
                  queueMicrotask(() => {
                    r.result = structuredClone(data[name].get(key));
                    r.onsuccess();
                    transaction.pending -= 1;
                    queueMicrotask(settle);
                  });
                  return r;
                },
                put: (value, key) => {
                  inactiveCheck();
                  puts += 1;
                  if (throwOnSecondPut && puts === 2) throw new Error('DataCloneError');
                  data[name].set(key, value);
                },
                delete: (key) => { inactiveCheck(); data[name].delete(key); },
                clear: () => { inactiveCheck(); data[name].clear(); },
                getAllKeys: () => {
                  const r = {};
                  queueMicrotask(() => { r.result = [...data[name].keys()]; r.onsuccess(); });
                  return r;
                },
                getAll: () => {
                  const r = {};
                  queueMicrotask(() => { r.result = [...data[name].values()]; r.onsuccess(); });
                  return r;
                },
              }),
            };
            transaction.abort = () => {
              if (transaction.completed) throw new Error('InvalidStateError');
              log.aborted = true;
              transaction.aborted = true;
              queueMicrotask(() => transaction.onabort?.());
            };
            // Wie der Browser: `oncomplete` erst, wenn keine Anfrage der Transaktion mehr aussteht.
            const settle = () => {
              if (transaction.aborted || transaction.completed || transaction.pending > 0) return;
              transaction.completed = true;
              transaction.oncomplete?.();
            };
            if (mode === 'readwrite' && failRequest) {
              // Wie der Browser: der Fehler steht am Auslöser, `transaction.error` ist noch leer.
              queueMicrotask(() => transaction.onerror({ target: { error: new Error('QuotaExceededError') } }));
            } else if (mode === 'readwrite') {
              queueMicrotask(() => queueMicrotask(settle));
            }
            return transaction;
          },
        };
        log.database = request.result;
        request.onupgradeneeded();
        if (blocked) {
          request.onblocked();
          queueMicrotask(() => request.onsuccess());
          return;
        }
        request.onsuccess();
      });
      return request;
    },
  };
  return { factory, data, created, log };
}

test('opening creates all three object stores', async () => {
  const { factory, created } = fakeFactory();
  await openDatabase(factory);
  assert.deepEqual(created.sort(), ['entries', 'meta', 'reservations']);
});

test('a batch writes puts and deletes and getAll reads them back', async () => {
  const { factory } = fakeFactory();
  const adapter = await openDatabase(factory);
  await adapter.batch([
    { store: 'entries', op: 'put', key: '2026-10-07', value: { a: 1 } },
    { store: 'meta', op: 'put', key: 'meta', value: { token: 'T' } },
  ]);
  assert.deepEqual(await adapter.getAll('entries'), [{ key: '2026-10-07', value: { a: 1 } }]);
  await adapter.batch([{ store: 'entries', op: 'delete', key: '2026-10-07' }]);
  assert.deepEqual(await adapter.getAll('entries'), []);
});

test('an empty batch does nothing', async () => {
  const adapter = await openDatabase(fakeFactory().factory);
  await adapter.batch([]);
});

test('opening fails clearly without IndexedDB or on an error', async () => {
  await assert.rejects(openDatabase(null), /nicht verfügbar/);
  await assert.rejects(openDatabase(fakeFactory({ failOpen: true }).factory), /kaputt/);
});

test('an unknown operation is refused', async () => {
  const adapter = await openDatabase(fakeFactory().factory);
  await assert.rejects(adapter.batch([{ store: 'entries', op: 'merge', key: 'x', value: 1 }]), /unbekannte Operation/);
});

test('persistent storage: granted, refused, missing, failing', async () => {
  assert.equal(await requestPersistentStorage({ persist: async () => true }), true);
  assert.equal(await requestPersistentStorage({ persist: async () => false }), false);
  assert.equal(await requestPersistentStorage(undefined), false);
  assert.equal(await requestPersistentStorage({}), false);
  assert.equal(await requestPersistentStorage({ persist: async () => { throw new Error('x'); } }), false);
});

test('a request error rejects with the real error, not null', async () => {
  const { factory } = fakeFactory({ failRequest: true });
  const db = await openDatabase(factory);

  await assert.rejects(() => db.batch([{ store: 'entries', op: 'put', key: 'a', value: 1 }]),
    (error) => error instanceof Error && error.message === 'QuotaExceededError');
});

test('a throw in the middle of a batch aborts the transaction', async () => {
  const { factory, log } = fakeFactory({ throwOnSecondPut: true });
  const db = await openDatabase(factory);

  await assert.rejects(() => db.batch([
    { store: 'entries', op: 'put', key: 'a', value: 1 },
    { store: 'entries', op: 'put', key: 'b', value: 2 }]), /DataCloneError/);

  assert.equal(log.aborted, true);
});

test('a connection that arrives after a blocked open is closed, not leaked', async () => {
  const { factory, log } = fakeFactory({ blocked: true });

  await assert.rejects(() => openDatabase(factory), /blockiert/);
  await new Promise((resolve) => setTimeout(resolve, 5));

  assert.equal(log.closed, 1);
});

test('the connection lets go when another tab upgrades the schema', async () => {
  const { factory, log } = fakeFactory();
  await openDatabase(factory);

  log.database.onversionchange();

  assert.equal(log.closed, 1);
});

test('upgrading a version 1 database adds only the reservations store and keeps the old ones', async () => {
  const { factory, created } = fakeFactory({ existing: ['entries', 'meta'] });
  await openDatabase(factory);
  assert.deepEqual(created.sort(), ['entries', 'meta', 'reservations']);        // keine Duplikate, nichts neu angelegt
});

test('a conditional batch writes when the expected records are unchanged', async () => {
  const { factory, data } = fakeFactory();
  const db = await openDatabase(factory);
  await db.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'A' } }]);
  await db.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'B' } }],
    { expect: [{ store: 'meta', key: 'meta', baseline: db.baseline('meta', 'meta') }] });
  assert.deepEqual(data.meta.get('meta'), { token: 'B' });
  assert.deepEqual(db.baseline('meta', 'meta'), { token: 'B' });
});

test('a conditional batch aborts and writes nothing when another connection changed a record', async () => {
  const { factory, data, log } = fakeFactory();
  const first = await openDatabase(factory);
  const second = await openDatabase(factory);
  await first.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'A' } }]);
  await first.getAll('meta');
  await second.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'FREMD' } }]);
  log.aborted = false;

  await assert.rejects(() => first.batch([
    { store: 'entries', op: 'put', key: '2026-10-07', value: { a: 1 } },
    { store: 'meta', op: 'put', key: 'meta', value: { token: 'B' } }],
  { expect: [{ store: 'meta', key: 'meta', baseline: first.baseline('meta', 'meta') }] }),
  (error) => error instanceof StaleWriteError);

  assert.equal(log.aborted, true);
  assert.equal(data.entries.size, 0);
  assert.deepEqual(data.meta.get('meta'), { token: 'FREMD' });
  assert.deepEqual(first.baseline('meta', 'meta'), { token: 'A' });
});

test('a missing record matches an absent baseline and a changed absence is stale', async () => {
  const { factory } = fakeFactory();
  const first = await openDatabase(factory);
  const second = await openDatabase(factory);
  await first.batch([{ store: 'meta', op: 'put', key: 'x', value: 1 }],
    { expect: [{ store: 'meta', key: 'x', baseline: undefined }] });
  await assert.rejects(() => second.batch([{ store: 'meta', op: 'put', key: 'x', value: 2 }],
    { expect: [{ store: 'meta', key: 'x', baseline: undefined }] }), StaleWriteError);
});

test('an op that throws in a conditional batch aborts and rejects with that error', async () => {
  const { factory, log } = fakeFactory({ throwOnSecondPut: true });
  const db = await openDatabase(factory);
  await assert.rejects(() => db.batch([
    { store: 'entries', op: 'put', key: 'a', value: 1 },
    { store: 'entries', op: 'put', key: 'b', value: 2 }],
  { expect: [{ store: 'meta', key: 'meta', baseline: undefined }] }), /DataCloneError/);
  assert.equal(log.aborted, true);
});

test('read returns a fresh value and its baseline without moving the remembered one', async () => {
  const { factory } = fakeFactory();
  const first = await openDatabase(factory);
  const second = await openDatabase(factory);
  await first.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'A' } }]);
  await second.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'B' } }]);

  assert.deepEqual(await first.read('meta', 'meta'), { value: { token: 'B' }, baseline: { token: 'B' } });
  assert.deepEqual(first.baseline('meta', 'meta'), { token: 'A' });
  assert.deepEqual(await first.read('meta', 'fehlt'), { value: undefined, baseline: undefined });
});

test('getAll remembers exactly the rows it read', async () => {
  const { factory } = fakeFactory();
  const first = await openDatabase(factory);
  const second = await openDatabase(factory);
  await second.batch([{ store: 'entries', op: 'put', key: 'd1', value: { v: 1 } }]);
  assert.equal(first.baseline('entries', 'd1'), undefined);
  await first.getAll('entries');
  assert.deepEqual(first.baseline('entries', 'd1'), { v: 1 });
});

// --- Alles gelöscht (#590) ---------------------------------------------------------------------------

const DAY = { store: 'entries', op: 'put', key: 'd1', value: { v: 1 } };

test('clear empties the store in the same transaction as the other operations', async () => {
  const { factory, data } = fakeFactory();
  const db = await openDatabase(factory);
  await db.batch([DAY]);
  await db.batch([{ store: 'entries', op: 'clear' }, { store: 'meta', op: 'put', key: WIPE_KEY, value: 'neu' }]);
  assert.equal(data.entries.size, 0);
  assert.equal(data.meta.get(WIPE_KEY), 'neu');
  assert.equal(db.baseline('entries', 'd1'), undefined);
});

test('a write with another wipe id aborts the transaction, with and without conditions', async () => {
  const { factory, data, log } = fakeFactory();
  const db = await openDatabase(factory);
  await db.batch([{ store: 'meta', op: 'put', key: WIPE_KEY, value: 'neu' }]);
  await assert.rejects(db.batch([DAY], { epoch: undefined }), WipedError);
  assert.equal(log.aborted, true);
  await assert.rejects(db.batch([DAY], { epoch: 'alt', expect: [{ store: 'entries', key: 'd1', baseline: { v: 0 } }] }), WipedError);
  assert.equal(data.entries.size, 0);
  await db.batch([DAY], { epoch: 'neu' });
  assert.deepEqual(data.entries.get('d1'), { v: 1 });
});
