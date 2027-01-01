// pwa/test/sync.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { Store } from '../store.js';
import { pendingReservationMinutes } from '../reservations.js';
import { decodeRequest } from '../relay-frame.js';
import { endpointOf, isPaired } from '../transport.js';
import { createMemoryAdapter, createMemoryBackend } from '../memory-adapter.js';
import { StaleWriteError, WipedError } from '../write-guard.js';
import { createVaultAdapter, memoryVaultKeyStore } from '../vault.js';
import { b64d, b64e, deviceKeys, isEnvelope, openEnvelope, pairKeys, seal } from '../crypto.js';
import {
  SKEW_WARN_MS, SyncClient, SyncError, classifyHttpError, classifyNetworkError, clockSkewMs,
  parseSyncResponse,
} from '../sync.js';

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}`, import.meta.url)));
const SLOT = { start: '08:00', end: '12:00', pause: 0, kategorie: 'Projekt' };
const NOW = '2026-10-08T12:00:00Z';
const RES = { start: '09:00', end: '12:00', kategorie: 'Projekt' };

const DEVICE_ID = '6f1c2b9e-3d4a-4b5c-8d7e-9f0a1b2c3d4e';
const CODE = 'K7M29QXA'.repeat(3) + 'K7M2';
const DEVICE_KEY = Uint8Array.from({ length: 32 }, (_, i) => 255 - i);
const KEY_TEXT = b64e(DEVICE_KEY);
const NEW_KEY = Uint8Array.from({ length: 32 }, (_, i) => i + 1);
const utf8 = (value) => new TextEncoder().encode(JSON.stringify(value));
const unjson = (bytes) => JSON.parse(new TextDecoder().decode(bytes));

/** Eine Antwort-Attrappe für `fetch`: `body` ist der **Klartext**; der Fake-Server verschlüsselt ihn
 *  (Erfolg immer, ein Fehler nur mit `sealed: true`, wie der echte Server nach dem Entschlüsseln). */
function reply(status, body, { sealed = false } = {}) {
  return { status, body, sealed };
}

/** Ein Fake-Server mit Verschlüsselung (Gegenstück zu src/mobile_routes.py): öffnet Anfragen an
 *  /v1/pair (mit dem Code) und /v1/sync (mit dem Geräteschlüssel), reicht den Klartext als `plain`
 *  an den Handler und verschlüsselt dessen Antwort. Alles andere (Ping) bleibt Klartext. */
function fakeFetch(handler, { deviceKey = DEVICE_KEY } = {}) {
  const calls = [];
  const fn = async (url, init) => {
    const path = new URL(url).pathname;
    const raw = init.body ? JSON.parse(init.body) : null;
    const call = { url, init, body: raw, plain: null, seq: null, envelope: raw };
    calls.push(call);
    let context = null;
    if (init.method === 'POST' && (path === '/v1/pair' || path === '/v1/sync' || path === '/v1/unpair')) {
      if (!isEnvelope(raw)) throw new Error(`Klartext-Anfrage an ${path}: ${init.body}`);
      const [requestKey, responseKey] = path === '/v1/pair' ? await pairKeys(CODE) : await deviceKeys(deviceKey);
      const aadDevice = path === '/v1/pair' ? '-' : DEVICE_ID;
      call.plain = unjson(await openEnvelope(requestKey, raw, { direction: 'req', method: 'POST', path, deviceId: aadDevice }));
      call.seq = raw.seq;
      context = { path, responseKey, deviceId: path === '/v1/pair' ? call.plain.device_id : DEVICE_ID, seq: raw.seq };
    }
    const result = await handler(url, init, calls.length, call);
    if (result instanceof Error) throw result;
    let body = result.body;
    if (context && result.body !== undefined && (result.status === 200 || result.sealed)) {
      const payload = result.status === 200 ? result.body : result.body;
      body = await seal(context.responseKey, { direction: 'res', method: 'POST', path: context.path,
        deviceId: context.deviceId, seq: context.seq, plaintext: utf8(payload) });
    }
    return {
      ok: result.status >= 200 && result.status < 300,
      status: result.status,
      json: async () => {
        if (body === undefined) throw new SyntaxError('kein JSON');
        return structuredClone(body);
      },
    };
  };
  fn.calls = calls;
  return fn;
}

const PAIR_ANSWER = () => ({ ...fixture('pair-response.json'), key: b64e(NEW_KEY) });

async function make({ handler = () => reply(200, fixture('sync-response.json')), paired = true, adapter, now = () => new Date(NOW) } = {}) {
  const store = new Store(adapter ?? createMemoryAdapter(), now);
  await store.load();
  if (paired) {
    await store.setMeta({ device_id: DEVICE_ID, token: 'T0', key: KEY_TEXT, seq: 0,
      address: { host: '192.168.1.20', port: 17654 } });
  }
  const fetchFn = fakeFetch(handler);
  const client = new SyncClient({ store, fetchFn, now, timeoutMs: 1000, locks: null });
  return { store, client, fetchFn };
}

const shape = (value) => {
  if (Array.isArray(value)) return value.length ? [shape(value[0])] : [];
  if (value !== null && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((k) => [k, shape(value[k])]));
  }
  return typeof value;
};

const keysOf = (value) => Object.keys(value).sort();

// --- Fehler einordnen ------------------------------------------------------------------------------

for (const row of fixture('errors.json')) {
  test(`classify ${row.status} ${row.code}`, () => {
    const error = classifyHttpError(row.status, { error: { code: row.code, message: 'Text vom Server' } });
    assert.ok(error instanceof SyncError);
    assert.equal(error.kind, row.kind);
    assert.equal(error.needsRepair, row.needs_repair);
    assert.equal(error.retryable, row.retryable);
    assert.equal(error.status, row.status);
    assert.equal(error.code, row.code);
    assert.equal(error.message, 'Text vom Server');
  });
}

test('an unknown code falls back to the status range', () => {
  assert.equal(classifyHttpError(401, { error: { code: 'neu', message: 'x' } }).kind, 'repair');
  assert.equal(classifyHttpError(418, { error: { code: 'neu', message: 'x' } }).kind, 'client_error');
  assert.equal(classifyHttpError(502, { error: { code: 'neu', message: 'x' } }).kind, 'server');
  assert.equal(classifyHttpError(502, null).kind, 'server');
  assert.equal(classifyHttpError(401, 'kein Objekt').kind, 'repair');
  assert.equal(classifyHttpError(500, { error: 5 }).code, '');
});

test('an invalid_entry error carries the day from the message', () => {
  const error = classifyHttpError(422, { error: { code: 'invalid_entry', message: '2026-10-07: Endzeit muss nach Startzeit liegen' } });
  assert.equal(error.day, '2026-10-07');
  assert.equal(classifyHttpError(422, { error: { code: 'invalid_entry', message: "'x': kaputt" } }).day, null);
});

test('the prefix of a rejected day tells work time, reservation and sick day apart', () => {
  const kindOf = (message) => {
    const error = classifyHttpError(422, { error: { code: 'invalid_entry', message } });
    return [error.day, error.dayKind];
  };
  assert.deepEqual(kindOf('Krankheit 2026-03-02: modified_at liegt in der Zukunft.'), ['2026-03-02', 'sick']);
  assert.deepEqual(kindOf('Reservierung 2026-03-02: Endzeit muss nach Startzeit liegen'), ['2026-03-02', 'reservation']);
  assert.deepEqual(kindOf('2026-03-02: Endzeit muss nach Startzeit liegen'), ['2026-03-02', 'entry']);
  assert.deepEqual(kindOf('Höchstens 400 Krankheitstage je Anfrage.'), [null, null]);
  assert.deepEqual(kindOf('Krankheit: 2026-03-02 kaputt'), [null, null]);
});

test('a missing answer is offline, whatever the reason', () => {
  for (const error of [new TypeError('Failed to fetch'), new DOMException('x', 'AbortError'),
    new Error('irgendwas')]) {
    const result = classifyNetworkError(error);
    assert.equal(result.kind, 'offline');
    assert.equal(result.retryable, true);
    assert.equal(result.needsRepair, false);
  }
});

// --- Antwort prüfen --------------------------------------------------------------------------------

test('the example response is accepted', () => {
  const parsed = parseSyncResponse(fixture('sync-response.json'));
  assert.equal(parsed.token.length, 43);
  assert.deepEqual(Object.keys(parsed.entries), ['2026-10-07', '2026-10-06']);
});

test('the example response carries the defaults and the desktop info (#288)', () => {
  const parsed = parseSyncResponse(fixture('sync-response.json'));
  assert.equal(parsed.defaults.pause, 30);
  assert.deepEqual(parsed.defaults.category_times.Projekt, { start: '09:00', end: '17:00', pause: 45 });
  assert.deepEqual(parsed.desktop, { name: 'Büro-PC', version: '1.24.0', platform: 'Linux' });
});

test('a response from an older desktop without defaults and desktop info is still accepted', () => {
  const doc = fixture('sync-response.json');
  delete doc.defaults;
  delete doc.desktop;
  const parsed = parseSyncResponse(doc);
  assert.equal(parsed.defaults, null);
  assert.deepEqual(parsed.desktop, { name: '', version: '', platform: '' });
});

test('garbage in defaults does not refuse the response', () => {
  const doc = fixture('sync-response.json');
  doc.defaults = 'kaputt';
  assert.equal(parseSyncResponse(doc).defaults, null);
});

const broken = (mutate) => {
  const doc = fixture('sync-response.json');
  mutate(doc);
  return doc;
};

for (const [name, doc] of [
  ['protocol 1', broken((d) => { d.protocol = 1; })],
  ['no token', broken((d) => { delete d.token; })],
  ['token with spaces', broken((d) => { d.token = 'x y'; })],
  ['empty token', broken((d) => { d.token = ''; })],
  ['entries as list', broken((d) => { d.entries = []; })],
  ['bad date key', broken((d) => { d.entries = { 'kein-datum': d.entries['2026-10-07'] }; })],
  ['entry without slots', broken((d) => { delete d.entries['2026-10-07'].slots; })],
  ['slots not a list', broken((d) => { d.entries['2026-10-07'].slots = 'x'; })],
  ['deleted not a bool', broken((d) => { d.entries['2026-10-07'].deleted = 'nein'; })],
  ['modified_at not text', broken((d) => { d.entries['2026-10-07'].modified_at = 5; })],
  ['excluded not a bool', broken((d) => { d.excluded = 1; })],
  ['window_days zero', broken((d) => { d.window_days = 0; })],
  ['window_days huge', broken((d) => { d.window_days = 1e9; })],
  ['window_days float', broken((d) => { d.window_days = 90.5; })],
  ['categories not a list', broken((d) => { d.categories = 'x'; })],
  ['category not text', broken((d) => { d.categories = [1]; })],
  ['conflicts not a list', broken((d) => { d.conflicts = {}; })],
  ['conflict without versions', broken((d) => { delete d.conflicts[0].versions; })],
  ['conflict with bad date', broken((d) => { d.conflicts[0].date = 'x'; })],
  ['last_pull_at missing', broken((d) => { delete d.last_pull_at; })],
  ['server_time not a stamp', broken((d) => { d.server_time = 'gestern'; })],
  ['expires_at missing', broken((d) => { delete d.expires_at; })],
  ['not an object', 'text'],
  ['null', null],
  ['list', []],
]) {
  test(`parseSyncResponse refuses: ${name}`, () => {
    assert.throws(() => parseSyncResponse(doc), (error) => error instanceof SyncError && error.kind === 'protocol');
  });
}

test('parseSyncResponse drops unknown top-level fields', () => {
  const parsed = parseSyncResponse(broken((d) => { d.extra = { gefährlich: true }; }));
  assert.equal('extra' in parsed, false);
});

test('clock skew is server minus phone and warns from two minutes', () => {
  assert.equal(clockSkewMs('2026-10-08T12:00:00Z', new Date('2026-10-08T11:59:00Z')), 60000);
  assert.equal(clockSkewMs('2026-10-08T12:00:00Z', new Date('2026-10-08T12:01:00Z')), -60000);
  assert.equal(SKEW_WARN_MS, 120000);
  assert.equal(Number.isNaN(clockSkewMs('kaputt', new Date(NOW))), true);
});

// --- Koppeln ---------------------------------------------------------------------------------------

test('pairing sends one sealed envelope, stores token, key and the permanent device id; no Authorization header', async () => {
  const { store, client, fetchFn } = await make({
    paired: false, handler: () => reply(200, PAIR_ANSWER()) });

  const result = await client.pair({ host: '192.168.1.20', port: 17654, code: CODE.toLowerCase(), deviceName: 'Pixel' });

  const call = fetchFn.calls[0];
  assert.equal(call.url, 'http://192.168.1.20:17654/v1/pair');
  assert.equal(call.init.method, 'POST');
  assert.equal('Authorization' in call.init.headers, false);
  assert.equal(call.init.headers['Content-Type'], 'application/json');
  assert.equal(call.init.credentials, 'omit');
  assert.equal(call.init.cache, 'no-store');
  assert.deepEqual(Object.keys(call.body).sort(), ['c', 'n', 'seq', 'v']);        // nichts im Klartext
  assert.equal(call.seq, 1);
  const wire = JSON.stringify(call.body);
  for (const secret of [CODE, 'Pixel', store.getMeta().device_id, 'device_name', 'code']) {
    assert.equal(wire.includes(secret), false, secret);
  }
  assert.deepEqual(shape(call.plain), shape(fixture('pair-request.json')));       // der Klartext hat die Form des Vertrags
  assert.equal(JSON.stringify(call.plain).includes(CODE), false);                 // der Code ist nur Schlüssel
  assert.equal(result.desktopName, 'Desktop');
  const meta = store.getMeta();
  assert.deepEqual(meta.address, { host: '192.168.1.20', port: 17654 });
  assert.equal(meta.token, fixture('pair-response.json').token);
  assert.equal(meta.key, b64e(NEW_KEY));
  assert.equal(meta.seq, 0);
  assert.equal(meta.desktop_name, 'Desktop');
  assert.equal(meta.window_days, 90);
  assert.match(meta.device_id, /^[A-Za-z0-9-]{8,64}$/);
  assert.equal(call.plain.device_id, meta.device_id);
});

test('a pair answer without a valid key is a protocol error and changes nothing', async () => {
  for (const key of [undefined, '', 'zu kurz', 'B'.repeat(42), 'B'.repeat(44), 5, `${'B'.repeat(42)}=`]) {
    const answer = PAIR_ANSWER();
    if (key === undefined) delete answer.key; else answer.key = key;
    const { store, client } = await make({ handler: () => reply(200, answer) });
    await assert.rejects(client.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' }),
      (e) => e.kind === 'protocol', String(key));
    assert.equal(store.getMeta().token, 'T0');
    assert.equal(store.getMeta().key, KEY_TEXT);
  }
});

test('a pair answer sealed with the wrong key is a crypto error and changes nothing', async () => {
  const { store, client } = await make({ handler: async () => ({
    status: 200, body: undefined, forged: true }) });
  const forging = async () => {
    const [, responseKey] = await pairKeys('A'.repeat(28));
    return seal(responseKey, { direction: 'res', method: 'POST', path: '/v1/pair', deviceId: DEVICE_ID, seq: 1,
      plaintext: utf8(PAIR_ANSWER()) });
  };
  const forged = await forging();
  const fetchFn = async () => ({ ok: true, status: 200, json: async () => forged });
  const attacked = new SyncClient({ store, fetchFn, now: () => new Date(NOW), timeoutMs: 1000 });
  await assert.rejects(attacked.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' }),
    (e) => e.kind === 'crypto');
  assert.equal(store.getMeta().token, 'T0');
  assert.equal(client instanceof SyncClient, true);
});

test('a plaintext pair answer is a protocol error', async () => {
  const { store } = await make({ paired: false });
  const fetchFn = async () => ({ ok: true, status: 200, json: async () => PAIR_ANSWER() });
  const client = new SyncClient({ store, fetchFn, now: () => new Date(NOW), timeoutMs: 1000, locks: null });
  await assert.rejects(client.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' }),
    (e) => e.kind === 'protocol');
  assert.equal(store.getMeta().token, '');
});

test('re-pairing keeps the device id and the unsent days', async () => {
  const { store, client } = await make({ handler: () => reply(200, PAIR_ANSWER()) });
  await store.saveDay('2026-10-07', [SLOT]);
  const before = store.getMeta().device_id;

  await client.pair({ host: '192.168.1.21', port: 17655, code: CODE, deviceName: 'Pixel' });

  assert.equal(store.getMeta().device_id, before);
  assert.deepEqual(store.getMeta().address, { host: '192.168.1.21', port: 17655 });
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});

test('pairing refuses a bad code or address before any request', async () => {
  const { client, fetchFn } = await make({ paired: false });
  await assert.rejects(client.pair({ host: '192.168.1.20', port: 17654, code: `${CODE.slice(0, -1)}0`, deviceName: 'P' }),
    (e) => e.kind === 'invalid_code');
  await assert.rejects(client.pair({ host: '8.8.8.8', port: 17654, code: CODE, deviceName: 'P' }),
    (e) => e.kind === 'address');
  assert.equal(fetchFn.calls.length, 0);
});

test('a refused pairing leaves token and address untouched', async () => {
  const { store, client } = await make({
    handler: () => reply(403, { error: { code: 'invalid_code', message: 'Der Code ist ungültig oder abgelaufen.' } }) });

  await assert.rejects(client.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' }),
    (e) => e.kind === 'invalid_code');

  assert.equal(store.getMeta().token, 'T0');
});

test('a malformed pair answer is a protocol error and changes nothing', async () => {
  const { store, client } = await make({ handler: () => reply(200, { token: 5 }) });
  await assert.rejects(client.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' }),
    (e) => e.kind === 'protocol');
  assert.equal(store.getMeta().token, 'T0');
});

// --- Abgleich --------------------------------------------------------------------------------------

test('a sync sends bearer, request shape and the dirty days, then applies the answer', async () => {
  // Der 16.10. ist am Desktop bekannt (bestätigt): nur dann schickt „leeren“ einen Tombstone.
  const adapter = createMemoryAdapter();
  await adapter.batch([{ store: 'reservations', op: 'put', key: '2026-10-16', value: {
    entry: { slots: [RES], modified_at: '2026-10-07T00:00:00Z', deleted: false },
    dirty_version: 1, synced_version: 1, error: null } }]);
  const { store, client, fetchFn } = await make({ adapter });
  await store.saveDay('2026-10-07', [SLOT]);
  await store.saveDay('2026-10-06', [SLOT]);
  await store.clearDay('2026-10-06');                                // Tombstone
  await store.saveReservation('2026-10-15', [{ ...RES, pause: 0 }]);
  await store.clearReservation('2026-10-16');                        // Tombstone der Reservierung
  await store.applyResponse(parseSyncResponse(fixture('sync-response.json')),   // Desktop bietet Kategorien an
    { entries: {}, versions: {}, reservations: {}, reservationVersions: {} }, '2026-10-08');
  await store.setMeta({ token: 'T0', last_pull_at: '' });          // die Hilfsantwort hat beides verstellt
  await store.saveCategories({ categories: ['Neu'], category_times: { Neu: { start: '09:00' } } });
  await store.markSick('2026-10-01', '2026-10-02');                 // erneut gemeldet: geht wieder hinaus
  await store.clearSick(['2026-10-02']);                             // am Desktop bekannt: Tombstone

  const result = await client.sync();

  const call = fetchFn.calls[0];
  assert.equal(call.url, 'http://192.168.1.20:17654/v1/sync');
  assert.equal(call.init.headers.Authorization, 'Bearer T0');
  assert.equal(call.init.targetAddressSpace, 'local');
  assert.ok(call.init.signal);
  assert.deepEqual(Object.keys(call.body).sort(), ['c', 'n', 'seq', 'v']);        // auf dem Draht nur der Umschlag
  for (const secret of ['2026-10-07', 'entries', 'Projekt', 'last_pull_at']) {
    assert.equal(JSON.stringify(call.body).includes(secret), false, secret);
  }
  const example = fixture('sync-request.json');
  assert.deepEqual(keysOf(call.plain), keysOf(example));
  assert.deepEqual(Object.keys(call.plain.sick).sort(), Object.keys(example.sick).sort());
  for (const date of Object.keys(example.sick)) {
    assert.deepEqual(keysOf(call.plain.sick[date]), keysOf(example.sick[date]), date);
    assert.equal(call.plain.sick[date].deleted, example.sick[date].deleted, date);
  }
  assert.deepEqual(Object.keys(call.plain.entries).sort(), Object.keys(example.entries).sort());
  for (const date of Object.keys(example.entries)) {
    assert.deepEqual(keysOf(call.plain.entries[date]), keysOf(example.entries[date]), date);
  }
  assert.deepEqual(Object.keys(call.plain.reservations).sort(), Object.keys(example.reservations).sort());
  for (const date of Object.keys(example.reservations)) {
    assert.deepEqual(keysOf(call.plain.reservations[date]), keysOf(example.reservations[date]), date);
  }
  assert.deepEqual(Object.keys(call.plain.settings).sort(), Object.keys(example.settings).sort());
  for (const key of Object.keys(example.settings)) {
    assert.deepEqual(keysOf(call.plain.settings[key]), keysOf(example.settings[key]), key);
  }
  assert.deepEqual(call.plain.reservations['2026-10-15'].slots, [{ ...RES, pause: 0 }]);   // ausdrücklich gespeichert, Antwort trug die Fähigkeit
  assert.deepEqual(keysOf(call.plain.reservations['2026-10-15'].slots[0]),
    keysOf(example.reservations['2026-10-15'].slots[0]));
  assert.equal(call.plain.reservations['2026-10-16'].deleted, true);
  assert.equal(call.plain.entries['2026-10-06'].deleted, true);
  assert.deepEqual(call.plain.entries['2026-10-06'].slots, []);
  assert.equal(call.plain.client_time, NOW);
  assert.equal(call.plain.protocol, 2);
  const response = fixture('sync-response.json');
  assert.deepEqual(result, { sent: 2, conflicts: 1, excluded: false,
    received: Object.keys(response.entries).length, window: response.window_days });
  assert.equal(store.getMeta().token, fixture('sync-response.json').token);   // erneuert
  assert.deepEqual(store.dirtyDates(), []);
  assert.deepEqual(store.snapshotSick().sick, {});                    // bestätigt
  assert.equal(store.sickDays()['2026-10-01'].minutes, response.sick['2026-10-01'].minutes);
});

test('a day whose notes the phone does not know is sent exactly as before slot_notes (frozen request)', async () => {
  const { store, client, fetchFn } = await make();
  await client.sync();
  assert.equal(store.getMeta().slot_notes, true);
  await store.saveDay('2026-10-09', [SLOT]);                        // nie vom Desktop erhalten, ohne Notiz gespeichert: unbekannt
  await client.sync();
  const sent = fetchFn.calls[1].plain.entries['2026-10-09'];
  const example = fixture('compat/sync-request-pre-notes.json').entries['2026-10-07'];
  assert.deepEqual(Object.keys(sent).sort(), Object.keys(example).sort());
  assert.deepEqual(sent.slots, example.slots);
});

test('a day whose notes the phone knows is sent like the live request example', async () => {
  const { store, client, fetchFn } = await make();
  await client.sync();                                              // der Desktop-Stand mit Notiz ersetzt den Tag
  assert.equal(store.getDay('2026-10-07').notes_known, true);
  const example = fixture('sync-request.json').entries['2026-10-07'];
  await store.saveDay('2026-10-07', example.slots, { notesKnown: store.getDay('2026-10-07').notes_known });
  await client.sync();
  const sent = fetchFn.calls[1].plain.entries['2026-10-07'];
  assert.deepEqual(Object.keys(sent).sort(), Object.keys(example).sort());
  assert.deepEqual(sent.slots, example.slots);
});

test('a sync without anything to send still pulls', async () => {
  const { client, fetchFn } = await make();
  await client.sync();
  assert.deepEqual(fetchFn.calls[0].plain.entries, {});
});

test('two sync calls at once send one request and share the result', async () => {
  const { client, fetchFn } = await make();
  const [a, b] = await Promise.all([client.sync(), client.sync()]);
  assert.equal(fetchFn.calls.length, 1);
  assert.deepEqual(a, b);
  await client.sync();                                              // danach wieder möglich
  assert.equal(fetchFn.calls.length, 2);
});

test('an unpaired phone cannot sync', async () => {
  const { client, fetchFn } = await make({ paired: false });
  await assert.rejects(client.sync(), (e) => e.kind === 'not_paired');
  assert.equal(fetchFn.calls.length, 0);
});

for (const [name, handler, kind, repair] of [
  ['offline', () => new TypeError('Failed to fetch'), 'offline', false],
  ['expired token', () => reply(401, { error: { code: 'token_expired', message: 'x' } }), 'repair', true],
  ['revoked token', () => reply(401, { error: { code: 'token_revoked', message: 'x' } }), 'repair', true],
  ['replaced token', () => reply(401, { error: { code: 'unauthorized', message: 'x' } }), 'repair', true],
  ['clock skew (sealed)', () => reply(409, { error: { code: 'clock_skew', message: 'x' } }, { sealed: true }), 'clock_skew', false],
  ['busy (sealed)', () => reply(503, { error: { code: 'busy', message: 'x' } }, { sealed: true }), 'transient', false],
  ['replay', () => reply(409, { error: { code: 'replay', message: 'x' } }), 'crypto', true],
  ['decrypt failed', () => reply(400, { error: { code: 'decrypt_failed', message: 'x' } }), 'crypto', true],
  ['encryption required', () => reply(401, { error: { code: 'encryption_required', message: 'x' } }), 'encryption', true],
  ['key unavailable', () => reply(503, { error: { code: 'key_unavailable', message: 'x' } }), 'transient', false],
  ['plaintext protocol refusal', () => reply(400, { error: { code: 'invalid_protocol', message: 'x' } }), 'protocol', false],
  ['broken answer', () => reply(200, { protocol: 1 }), 'protocol', false],
  ['html answer', () => reply(200, undefined), 'protocol', false],
  ['server error without json', () => reply(500, undefined), 'server', false],
]) {
  test(`${name}: the error is classified and no local day is lost`, async () => {
    const { store, client } = await make({ handler });
    await store.saveDay('2026-10-07', [SLOT]);
    await store.applyResponse({ protocol: 2, server_time: NOW, last_pull_at: NOW, excluded: false,
      window_days: 90, entries: { '2026-10-05': { slots: [SLOT], modified_at: NOW, device_id: 'D', deleted: false } },
      conflicts: [], categories: [], token: 'T0', expires_at: NOW }, { entries: {}, versions: {} }, '2026-10-08');
    const metaBefore = store.getMeta();

    await assert.rejects(client.sync(), (error) => error instanceof SyncError && error.kind === kind
      && error.needsRepair === repair);

    assert.deepEqual(store.dirtyDates(), ['2026-10-07']);           // nichts verloren
    assert.notEqual(store.getDay('2026-10-05'), null);
    assert.equal(store.getMeta().token, metaBefore.token);          // Token unverändert
  });
}

test('a 422 marks only that day; the others sync on the next try', async () => {
  let attempt = 0;
  const { store, client, fetchFn } = await make({ handler: (url, init) => {
    attempt += 1;
    if (attempt === 1) {
      return reply(422, { error: { code: 'invalid_entry', message: '2026-10-07: Endzeit muss nach Startzeit liegen' } }, { sealed: true });
    }
    return reply(200, fixture('sync-response.json'));
  } });
  await store.saveDay('2026-10-07', [SLOT]);
  await store.saveDay('2026-10-06', [SLOT]);

  await assert.rejects(client.sync(), (e) => e.kind === 'invalid_entry' && e.day === '2026-10-07');
  assert.equal(store.getDay('2026-10-07').error, '2026-10-07: Endzeit muss nach Startzeit liegen');
  assert.equal(store.getDay('2026-10-07').dirty, true);

  await client.sync();
  assert.deepEqual(Object.keys(fetchFn.calls[1].plain.entries), ['2026-10-06']);   // fehlerhafter Tag bleibt draußen
  assert.equal(store.getDay('2026-10-07').dirty, true);
});

test('a day edited during the request stays dirty after the answer', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await make({ handler: async () => { await gate; return reply(200, fixture('sync-response.json')); } });
  await store.saveDay('2026-10-07', [SLOT]);

  const running = client.sync();
  await Promise.resolve();
  await store.saveDay('2026-10-07', [{ start: '07:00', end: '11:00', pause: 0, kategorie: '' }]);
  release();
  await running;

  assert.equal(store.getDay('2026-10-07').dirty, true);
  assert.equal(store.getDay('2026-10-07').slots[0].start, '07:00');
});

test('the token in the answer is stored together with the days', async () => {
  const adapter = createMemoryAdapter();
  const batches = [];
  const original = adapter.batch.bind(adapter);
  adapter.batch = async (ops, options) => { batches.push(ops); return original(ops, options); };
  const { client } = await make({ adapter });
  batches.length = 0;

  await client.sync();

  assert.equal(batches.length, 2);                                   // erst der Zähler, dann die Antwort in EINER Transaktion
  assert.deepEqual(batches[0].map((op) => op.store), ['meta']);
  assert.equal(batches[0][0].value.seq, 1);
  assert.ok(batches[1].some((op) => op.store === 'meta' && op.value.token === fixture('sync-response.json').token));
  assert.ok(batches[1].some((op) => op.store === 'entries'));         // Token und Tage zusammen
});

// --- Erreichbarkeit --------------------------------------------------------------------------------

test('ping reports the clock skew and remembers it', async () => {
  const { store, client, fetchFn } = await make({ handler: () => reply(200, {
    protocol: 2, server_time: '2026-10-08T12:03:00Z', window_days: 90 }) });

  const result = await client.ping();

  assert.equal(fetchFn.calls[0].init.method, 'GET');
  assert.equal(fetchFn.calls[0].url, 'http://192.168.1.20:17654/v1/ping');
  assert.equal(fetchFn.calls[0].init.headers.Authorization, 'Bearer T0');
  assert.equal(fetchFn.calls[0].init.body, undefined);
  assert.equal(result.skewMs, 180000);
  assert.equal(result.skewWarning, true);
  assert.equal(store.getMeta().server_time, '2026-10-08T12:03:00Z');
});

test('a ping with a small skew does not warn', async () => {
  const { client } = await make({ handler: () => reply(200, {
    protocol: 2, server_time: '2026-10-08T12:00:30Z', window_days: 90 }) });
  assert.equal((await client.ping()).skewWarning, false);
});

test('a bad ping answer is a protocol error', async () => {
  const { client } = await make({ handler: () => reply(200, { protocol: 1 }) });
  await assert.rejects(client.ping(), (e) => e.kind === 'protocol');
});

test('re-pairing during a running sync discards the old answer', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await make({ handler: async (url) => {
    if (url.endsWith('/v1/pair')) return reply(200, PAIR_ANSWER());
    await gate;
    return reply(200, fixture('sync-response.json'));
  } });
  await store.saveDay('2026-10-07', [SLOT]);

  const running = client.sync();
  await client.pair({ host: '192.168.1.99', port: 17655, code: CODE, deviceName: 'P' });
  release();
  const result = await running;

  assert.equal(result.discarded, true);
  const meta = store.getMeta();
  assert.equal(meta.token, fixture('pair-response.json').token);        // das neue Token bleibt
  assert.deepEqual(meta.address, { host: '192.168.1.99', port: 17655 });
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);                  // nichts als übertragen markiert
});

test('a 422 for a day that was edited meanwhile does not mark the new version', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await make({ handler: async () => {
    await gate;
    return reply(422, { error: { code: 'invalid_entry', message: '2026-10-07: Endzeit muss nach Startzeit liegen' } }, { sealed: true });
  } });
  await store.saveDay('2026-10-07', [SLOT]);

  const running = client.sync();
  await store.saveDay('2026-10-07', [{ start: '07:00', end: '11:00', pause: 0, kategorie: '' }]);
  release();
  await assert.rejects(running, (e) => e.kind === 'invalid_entry');

  assert.equal(store.getDay('2026-10-07').error, null);
  assert.deepEqual(Object.keys(store.snapshotDirty().entries), ['2026-10-07']);
});

test('an error from a sync that was running while re-pairing is discarded, not thrown', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await make({ handler: async (url) => {
    if (url.endsWith('/v1/pair')) return reply(200, PAIR_ANSWER());
    await gate;
    return reply(401, { error: { code: 'unauthorized', message: 'nein' } });
  } });
  await store.saveDay('2026-10-07', [SLOT]);

  const running = client.sync();
  await client.pair({ host: '192.168.1.99', port: 17655, code: CODE, deviceName: 'P' });
  release();
  const result = await running;

  assert.equal(result.discarded, true);
  assert.equal(store.getMeta().token, fixture('pair-response.json').token);
});

test('an answer is discarded when another tab paired anew during the request', async () => {
  const backend = createMemoryBackend();
  let reached;
  let release;
  const atServer = new Promise((resolve) => { reached = resolve; });
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await make({ adapter: createMemoryAdapter(backend), handler: async () => {
    reached();
    await gate;
    return reply(200, fixture('sync-response.json'));
  } });
  await store.saveDay('2026-10-07', [SLOT]);
  const other = new Store(createMemoryAdapter(backend), () => new Date(NOW));
  await other.load();

  const running = client.sync();
  await atServer;
  await other.setMeta({ key: b64e(NEW_KEY), seq: 0, token: 'T-NEW', address: { host: '192.168.1.99', port: 17655 } });
  release();
  const result = await running;

  assert.equal(result.discarded, true);
  const stored = storedMeta(backend);
  assert.deepEqual([stored.key, stored.token], [b64e(NEW_KEY), 'T-NEW']);
  const day = backend.entries.get('2026-10-07');
  assert.ok(day.dirty_version > day.synced_version);                    // nicht als übertragen markiert
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});


// --- Verschlüsselung des Abgleichs (#249) ---------------------------------------------------------------

test('the request counter is stored before the request goes out and grows with every sync', async () => {
  const seen = [];
  const { store, client } = await make({ handler: () => {
    seen.push(store.getMeta().seq);                      // zum Zeitpunkt des Sendens schon abgelegt
    return reply(200, fixture('sync-response.json'));
  } });

  await client.sync();
  await client.sync();

  assert.deepEqual(seen, [1, 2]);
  assert.equal(store.getMeta().seq, 2);
});

/** Zwei Tabs über derselben Datenbank: der erste ist gekoppelt (seq 3), der zweite hat danach Zähler und
 *  Token weitergeschrieben, wie nach einem Abgleich im anderen Tab. Der erste Tab weiß davon nichts. */
async function staleTab(handler) {
  const backend = createMemoryBackend();
  const first = await make({ adapter: createMemoryAdapter(backend), handler });
  await first.store.setMeta({ seq: 3 });
  const other = new Store(createMemoryAdapter(backend), () => new Date(NOW));
  await other.load();
  await other.setMeta({ seq: 5, token: 'T5' });
  assert.equal(first.store.getMeta().seq, 3);
  return { ...first, backend };
}

const storedMeta = (backend) => backend.meta.get('meta');

test('the request counter counts on from the stored meta, not from a stale memory', async () => {
  const { client, fetchFn, backend } = await staleTab();

  await client.sync();

  assert.equal(fetchFn.calls[0].seq, 6);
  assert.equal(storedMeta(backend).seq, 6);
});

test('the request carries the token stored with that counter and the answer is not discarded', async () => {
  const { client, fetchFn } = await staleTab();

  const result = await client.sync();

  assert.equal(fetchFn.calls[0].init.headers.Authorization, 'Bearer T5');
  assert.notEqual(result.discarded, true);
});

test('unpair counts on from the stored meta and sends the stored token', async () => {
  const { client, fetchFn, backend } = await staleTab(() => reply(200, {}));

  const result = await client.unpair();

  assert.equal(result.state, 'sent');
  assert.equal(fetchFn.calls[0].seq, 6);
  assert.equal(fetchFn.calls[0].init.headers.Authorization, 'Bearer T5');
  assert.equal(storedMeta(backend).seq, 6);
});

/** Ein Speicher, dessen bedingtes Schreiben immer scheitert, sobald `failing` gesetzt ist (ein anderer Tab schreibt
 *  jedes Mal dazwischen). */
function alwaysStaleAdapter() {
  const inner = createMemoryAdapter();
  const state = { failing: false };
  const adapter = {
    getAll: (name) => inner.getAll(name),
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: async (ops, { expect = [] } = {}) => {
      if (state.failing && expect.length > 0) throw new StaleWriteError();
      return inner.batch(ops, { expect });
    },
  };
  return { adapter, state };
}

const LOCAL_CONFLICT = { kind: 'transient', code: 'local_conflict', retryable: true };

test('a counter that cannot be stored is reported as a transient local conflict', async () => {
  const { adapter, state } = alwaysStaleAdapter();
  const { client, fetchFn } = await make({ adapter });
  state.failing = true;

  await assert.rejects(client.sync(), (error) => error instanceof SyncError
    && error.kind === LOCAL_CONFLICT.kind && error.code === LOCAL_CONFLICT.code && error.retryable === true);
  assert.equal(fetchFn.calls.length, 0);
});

test('an answer that cannot be stored is reported as a transient local conflict', async () => {
  const { adapter, state } = alwaysStaleAdapter();
  const { client } = await make({
    adapter,
    handler: () => { state.failing = true; return reply(200, fixture('sync-response.json'), { sealed: true }); },
  });

  await assert.rejects(client.sync(), (error) => error instanceof SyncError
    && error.kind === LOCAL_CONFLICT.kind && error.code === LOCAL_CONFLICT.code);
});

test('unpair still never throws when the counter cannot be stored', async () => {
  const { adapter, state } = alwaysStaleAdapter();
  const { client } = await make({ adapter });
  state.failing = true;

  assert.equal((await client.unpair()).state, 'failed');
});

/** Web Locks im Kleinen: Anfragen mit demselben Namen laufen nacheinander (Gegenstück zu `navigator.locks`). */
function fakeLocks() {
  let tail = Promise.resolve();
  return {
    request(_name, callback) {
      const run = tail.then(callback);
      tail = run.catch(() => {});
      return run;
    },
  };
}

test('two tabs syncing at once never send the same counter (#277)', async () => {
  const adapter = createMemoryAdapter();
  const locks = fakeLocks();
  const first = await make({ adapter });
  const second = await make({ adapter, paired: false });         // zweiter Tab: lädt dieselbe Datenbank
  await second.store.load();
  first.client = new SyncClient({ store: first.store, fetchFn: first.fetchFn, now: () => new Date(NOW), locks });
  second.client = new SyncClient({ store: second.store, fetchFn: second.fetchFn, now: () => new Date(NOW), locks });

  await Promise.all([first.client.sync(), second.client.sync()]);

  const seqs = [...first.fetchFn.calls, ...second.fetchFn.calls].map((call) => call.seq).sort();
  assert.deepEqual(seqs, [1, 2]);
  const stored = (await adapter.getAll('meta')).find((row) => row.key === 'meta');
  assert.equal(stored.value.seq, 2);                             // die Datenbank trägt den höchsten Zähler
  assert.equal(second.store.getMeta().seq, 2);                   // der zweite Tab hat den Zähler des ersten gesehen
});

/** Zwei Tabs mit gemeinsamer Datenbank und Sperre, der zweite mit einem offenen Tag. */
async function unpairingTabs(over = {}) {
  const backend = createMemoryBackend();
  const locks = fakeLocks();
  const first = await make({ adapter: createMemoryAdapter(backend), handler: () => reply(200, {}) });
  const second = await make({ adapter: createMemoryAdapter(backend), paired: false });
  await second.store.saveDay('2026-10-07', [SLOT]);
  const client = (tab) => new SyncClient({ store: tab.store, fetchFn: tab.fetchFn, now: () => new Date(NOW), timeoutMs: 1000, locks, ...over });
  return { backend, first: { ...first, client: client(first) }, second: { ...second, client: client(second) } };
}

test('a second tab cannot sync between the sign-off and the wipe, and has nothing to sync with after it (#590)', async () => {
  const { backend, first, second } = await unpairingTabs();
  const vault = createVaultAdapter(createMemoryAdapter(backend), { keys: memoryVaultKeyStore() });
  let syncing;

  const state = await first.client.exclusive(async (held) => {
    const result = await held.unpair();
    syncing = second.client.sync();
    syncing.catch(() => {});
    await new Promise((resolve) => setTimeout(resolve, 5));
    assert.equal(second.fetchFn.calls.length, 0);
    await first.store.freeze();
    await vault.wipe();
    return result.state;
  });

  assert.equal(state, 'sent');
  await assert.rejects(syncing, WipedError);
  assert.equal(second.fetchFn.calls.length, 0);
});

test('exclusive does not run the work in a tab whose data another tab wiped', async () => {
  const { backend, first, second } = await unpairingTabs();
  await createVaultAdapter(createMemoryAdapter(backend), { keys: memoryVaultKeyStore() }).wipe();
  let ran = false;

  await assert.rejects(second.client.exclusive(async () => { ran = true; }), WipedError);

  assert.equal(ran, false);
  assert.equal(first.fetchFn.calls.length, 0);
});

test('exclusive still runs the work when the store cannot be read, and the sign-off reads as failed', async () => {
  const { first } = await unpairingTabs();
  first.store.load = async () => { throw new Error('kaputt'); };

  const state = await first.client.exclusive(async (held) => (await held.unpair()).state);

  assert.equal(state, 'failed');
  assert.equal(first.fetchFn.calls.length, 0);
});

test('a day saved while the sync reloads the store goes out in that sync and is not overwritten (#564)', async () => {
  const inner = createMemoryAdapter();
  let hold = null;
  const adapter = {
    async getAll(name) {
      const rows = await inner.getAll(name);
      if (hold && name === 'reservations') {                     // die Tage sind gelesen, getauscht wird noch nicht
        const current = hold;
        hold = null;
        current.reached();
        await current.opened;
      }
      return rows;
    },
    read: (name, key) => inner.read(name, key),
    baseline: (name, key) => inner.baseline(name, key),
    batch: (ops, options) => inner.batch(ops, options),
  };
  const desk = fixture('sync-response.json');
  const { store, fetchFn } = await make({ adapter, handler: (_url, _init, _count, call) => {
    const sent = call.plain?.entries?.['2026-10-07'];               // der Desktop nimmt einen gesendeten Tag an
    return reply(200, { ...desk, entries: sent ? { ...desk.entries, '2026-10-07': sent } : desk.entries });
  } });
  const client = new SyncClient({ store, fetchFn, now: () => new Date(NOW), timeoutMs: 1000, locks: fakeLocks() });
  await client.sync();                                              // der Tag kommt vom Desktop, sauber
  const late = { start: '09:00', end: '17:00', pause: 30, kategorie: 'Projekt' };

  let reached;
  let open;
  const atGate = new Promise((resolve) => { reached = resolve; });
  hold = { reached, opened: new Promise((resolve) => { open = resolve; }) };
  const syncing = client.sync();                                    // lädt unter der Sperre neu ...
  await atGate;
  await store.saveDay('2026-10-07', [late]);                        // ... und genau jetzt speichert die Oberfläche
  open();
  await syncing;

  const times = (slots) => slots?.map(({ start, end, pause }) => [start, end, pause]);
  assert.deepEqual(times(fetchFn.calls.at(-1).plain.entries['2026-10-07']?.slots), [['09:00', '17:00', 30]]);
  const stored = (await inner.getAll('entries')).find((row) => row.key === '2026-10-07').value;
  assert.deepEqual(times(stored.entry.slots), [['09:00', '17:00', 30]]);
  assert.equal(stored.dirty_version, stored.synced_version);
});

test('without Web Locks the sync keeps its old flow and does not reload the store', async () => {
  const { store, client } = await make();
  let loads = 0;
  const load = store.load.bind(store);
  store.load = async () => { loads += 1; return load(); };
  await client.sync();
  assert.equal(loads, 0);
});

test('a failed request still consumed its counter: it is never used again', async () => {
  let attempt = 0;
  const { store, client, fetchFn } = await make({ handler: () => {
    attempt += 1;
    return attempt === 1 ? new TypeError('Failed to fetch') : reply(200, fixture('sync-response.json'));
  } });

  await assert.rejects(client.sync(), (e) => e.kind === 'offline');
  await client.sync();

  assert.deepEqual(fetchFn.calls.map((call) => call.seq), [1, 2]);
  assert.equal(store.getMeta().seq, 2);
});

test('the sealed request carries the counter and binds device, path and direction', async () => {
  const { client, fetchFn } = await make();
  await client.sync();
  const call = fetchFn.calls[0];
  const [requestKey, responseKey] = await deviceKeys(DEVICE_KEY);
  const parts = { direction: 'req', method: 'POST', path: '/v1/sync', deviceId: DEVICE_ID };
  assert.equal(call.body.seq, 1);
  await openEnvelope(requestKey, call.body, parts);                                  // geht
  await assert.rejects(openEnvelope(responseKey, call.body, parts));                  // falscher Schlüssel
  await assert.rejects(openEnvelope(requestKey, call.body, { ...parts, path: '/v1/ping' }));
  await assert.rejects(openEnvelope(requestKey, call.body, { ...parts, deviceId: 'phone-0002' }));
});

test('a sealed error is opened and classified by its inner code, with the day', async () => {
  const { store, client } = await make({ handler: () => reply(422, { error: {
    code: 'invalid_entry', message: '2026-10-07: Endzeit muss nach Startzeit liegen' } }, { sealed: true }) });
  await store.saveDay('2026-10-07', [SLOT]);
  await assert.rejects(client.sync(), (e) => e.kind === 'invalid_entry' && e.day === '2026-10-07' && e.status === 422);
  assert.equal(store.getDay('2026-10-07').error, '2026-10-07: Endzeit muss nach Startzeit liegen');
});

test('an error envelope that does not open is a crypto error, not a classified server error', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const forged = await seal(new Uint8Array(32), { direction: 'res', method: 'POST', path: '/v1/sync',
    deviceId: DEVICE_ID, seq: 1, plaintext: utf8({ error: { code: 'invalid_entry', message: '2026-10-07: x' } }) });
  const fetchFn = async () => ({ ok: false, status: 422, json: async () => forged });
  const client = new SyncClient({ store, fetchFn, now: () => new Date(NOW), timeoutMs: 1000, locks: null });
  await assert.rejects(client.sync(), (e) => e.kind === 'crypto' && e.needsRepair === true);
  assert.equal(store.getDay('2026-10-07').error, null);                                // nichts markiert
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});

test('an answer sealed for another request counter is a crypto error and changes nothing', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const [, responseKey] = await deviceKeys(DEVICE_KEY);
  const wrongSeq = await seal(responseKey, { direction: 'res', method: 'POST', path: '/v1/sync',
    deviceId: DEVICE_ID, seq: 99, plaintext: utf8(fixture('sync-response.json')) });
  const fetchFn = async () => ({ ok: true, status: 200, json: async () => wrongSeq });
  const client = new SyncClient({ store, fetchFn, now: () => new Date(NOW), timeoutMs: 1000, locks: null });
  await assert.rejects(client.sync(), (e) => e.kind === 'crypto');
  assert.equal(store.getMeta().token, 'T0');
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});

test('a plaintext answer to a sync is refused: the token inside must not be trusted', async () => {
  const { store } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  const fetchFn = async () => ({ ok: true, status: 200, json: async () => fixture('sync-response.json') });
  const client = new SyncClient({ store, fetchFn, now: () => new Date(NOW), timeoutMs: 1000, locks: null });
  await assert.rejects(client.sync(), (e) => e.kind === 'protocol');
  assert.equal(store.getMeta().token, 'T0');
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});

test('a phone without a device key must pair again and sends nothing', async () => {
  const { store, client, fetchFn } = await make();
  await store.setMeta({ key: '' });
  await assert.rejects(client.sync(), (e) => e.kind === 'encryption' && e.needsRepair === true);
  assert.equal(fetchFn.calls.length, 0);
});

test('the response is opened with the key of the request, not with a key replaced meanwhile', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await make({ handler: async (url) => {
    if (url.endsWith('/v1/pair')) return reply(200, PAIR_ANSWER());
    await gate;
    return reply(200, fixture('sync-response.json'));
  } });
  const running = client.sync();
  await client.pair({ host: '192.168.1.99', port: 17655, code: CODE, deviceName: 'P' });
  release();
  assert.equal((await running).discarded, true);
  assert.equal(store.getMeta().key, b64e(NEW_KEY));                                   // der neue Schlüssel bleibt
  assert.equal(store.getMeta().seq, 0);                                               // und sein Zähler
});

test('the key is never part of an error message or the stored error of a day', async () => {
  const { store, client } = await make({ handler: () => reply(422, { error: {
    code: 'invalid_entry', message: '2026-10-07: x' } }, { sealed: true }) });
  await store.saveDay('2026-10-07', [SLOT]);
  const error = await client.sync().catch((e) => e);
  for (const text of [error.message, store.getDay('2026-10-07').error, JSON.stringify(error)]) {
    assert.equal(String(text).includes(KEY_TEXT), false);
  }
  assert.equal(b64d(KEY_TEXT).length, 32);
});

for (const [code, status] of [['invalid_entry', 422], ['clock_skew', 409], ['busy', 503]]) {
  test(`a plaintext ${code} is never believed: the server only sends it sealed`, async () => {
    // Ein Angreifer im WLAN kann eine Klartext-Antwort fälschen. Würde die PWA `invalid_entry`
    // glauben, markierte sie einen Tag als abgelehnt und sendete ihn nicht mehr.
    const { store, client } = await make({ handler: () => reply(status, { error: {
      code, message: '2026-10-07: gefälscht' } }) });              // Klartext, nicht sealed
    await store.saveDay('2026-10-07', [SLOT]);

    await assert.rejects(client.sync(), (e) => e.kind === 'protocol' && e.day === null && e.needsRepair === false);

    assert.equal(store.getDay('2026-10-07').error, null);          // nichts markiert
    assert.deepEqual(Object.keys(store.snapshotDirty().entries), ['2026-10-07']);   // geht weiter mit
  });
}

test('plaintext errors the server really sends before decrypting are still classified', async () => {
  for (const [status, code, kind] of [[401, 'token_expired', 'repair'], [401, 'encryption_required', 'encryption'],
    [409, 'replay', 'crypto'], [400, 'decrypt_failed', 'crypto'], [503, 'key_unavailable', 'transient']]) {
    const { client } = await make({ handler: () => reply(status, { error: { code, message: 'x' } }) });
    await assert.rejects(client.sync(), (e) => e.kind === kind, code);
  }
});

test('classifyHttpError keeps the protocol number the desktop names (#290)', () => {
  const body = (supported) => ({ error: { code: 'invalid_protocol', message: 'x', supported_protocol: supported } });
  assert.equal(classifyHttpError(400, body(3)).supportedProtocol, 3);
  for (const bad of [undefined, null, 'x', 1.5, -2, 0, 99999]) {
    assert.equal(classifyHttpError(400, body(bad)).supportedProtocol, null, String(bad));
  }
  assert.equal(classifyHttpError(500, { error: { code: 'internal_error', message: 'x' } }).supportedProtocol, null);
});

test('the request carries the window wish of the phone (#250)', async () => {
  const { store, client, fetchFn } = await make();
  await store.setMeta({ window_wish: 180 });

  await client.sync();

  assert.equal(fetchFn.calls.at(-1).plain.window_days, 180);
});

test('a fresh phone wishes the default window', async () => {
  const { client, fetchFn } = await make();
  await client.sync();
  assert.equal(fetchFn.calls.at(-1).plain.window_days, 90);
});

test('parseSyncResponse reads the maximum tolerantly', () => {
  assert.equal(parseSyncResponse(fixture('sync-response.json')).window_max, 365);
  for (const bad of [undefined, null, 0, -1, 'x', 1.5, 99999, true]) {
    const copy = fixture('sync-response.json');
    if (bad === undefined) delete copy.window_max_days; else copy.window_max_days = bad;
    assert.equal(parseSyncResponse(copy).window_max, null, String(bad));
  }
});

test('parseSyncResponse reads the forward window tolerantly (#265)', () => {
  assert.equal(parseSyncResponse(fixture('sync-response.json')).window_ahead, 14);
  for (const bad of [undefined, null, -1, 'x', 1.5, 99999, true]) {
    const copy = fixture('sync-response.json');
    if (bad === undefined) delete copy.window_ahead_days; else copy.window_ahead_days = bad;
    assert.equal(parseSyncResponse(copy).window_ahead, null, String(bad));
  }
  const zero = fixture('sync-response.json');
  zero.window_ahead_days = 0;
  assert.equal(parseSyncResponse(zero).window_ahead, 0);
});

test('a timeout is its own kind, so the message can point at the history size (#292)', () => {
  const result = classifyNetworkError(new DOMException('x', 'TimeoutError'));
  assert.equal(result.kind, 'timeout');
  assert.equal(result.retryable, true);
  assert.equal(result.needsRepair, false);
});

test('a sync records which wish the answer belongs to and that the desktop has answered (#292)', async () => {
  const { store, client } = await make();
  await store.setMeta({ window_wish: 180 });
  assert.equal(store.getMeta().window_wish_acked, 90);
  assert.equal(store.getMeta().window_max_known, false);

  await client.sync();

  assert.equal(store.getMeta().window_wish_acked, 180);
  assert.equal(store.getMeta().window_max_known, true);
});

test('an old desktop answer still marks the maximum as known (and absent)', async () => {
  const doc = fixture('compat/sync-response-pre-250.json');
  const { store, client } = await make({ handler: () => reply(200, doc) });

  await client.sync();

  assert.equal(store.getMeta().window_max_known, true);
  assert.equal(store.getMeta().window_max, null);
});

// --- Mehr als 400 nicht übertragene Tage (#262) -----------------------------------------------------

test('more than 400 untransferred days go out in chunks within one sync, newest first', async () => {
  const { store, client, fetchFn } = await make();
  const dates = Array.from({ length: 450 }, (_, i) => {
    const day = new Date(Date.UTC(2025, 0, 1 + i));
    return day.toISOString().slice(0, 10);
  });
  for (const date of dates) await store.saveDay(date, [SLOT]);

  const result = await client.sync();

  const sent = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync')).map((c) => Object.keys(c.plain.entries));
  assert.deepEqual(sent.map((chunk) => chunk.length), [400, 50]);
  assert.ok(sent[0].includes(dates.at(-1)) && !sent[1].includes(dates.at(-1)));   // zuerst die neuesten
  assert.equal(new Set(sent.flat()).size, 450);                                   // jeder Tag genau einmal
  assert.equal(result.sent, 450);
  assert.deepEqual(store.dirtyDates(), []);
});

test('a failing later chunk keeps the first one applied and the rest untransferred', async () => {
  let call = 0;
  const { store, client } = await make({ handler: () => (++call === 1
    ? reply(200, fixture('sync-response.json'))
    : reply(503, { error: { code: 'busy', message: 'beschäftigt' } }, { sealed: true })) });
  const dates = Array.from({ length: 450 }, (_, i) => new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10));
  for (const date of dates) await store.saveDay(date, [SLOT]);

  await assert.rejects(() => client.sync(), SyncError);

  assert.equal(store.dirtyDates().length, 50);          // 400 sind durch, 50 warten auf den nächsten Lauf
});

test('with `excluded` the sent days stay open, yet no chunk is sent twice', async () => {
  const { store, client, fetchFn } = await make({ handler: () => reply(200, { ...fixture('sync-response.json'), excluded: true }) });
  const dates = Array.from({ length: 450 }, (_, i) => new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10));
  for (const date of dates) await store.saveDay(date, [SLOT]);

  await client.sync();

  const sent = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync')).map((c) => Object.keys(c.plain.entries));
  assert.deepEqual(sent.map((chunk) => chunk.length), [400, 50]);
});

test('exactly 400 untransferred days need one request, not two', async () => {
  const { store, client, fetchFn } = await make();
  for (let i = 0; i < 400; i += 1) await store.saveDay(new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), [SLOT]);

  await client.sync();

  assert.equal(fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync')).length, 1);
});

// --- Zu große Anfrage: kleinere Päckchen (#538) ------------------------------------------------------

const dayN = (i) => new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10);
const tooLargeLan = (max) => (url, init, n, call) => (call.plain && Object.keys(call.plain.entries).length > max
  ? reply(413, { error: { code: 'payload_too_large', message: 'Body ist zu groß.' } })
  : reply(200, fixture('sync-response.json')));
const sentChunks = (fetchFn) => fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync') && c.plain)
  .map((c) => Object.keys(c.plain.entries).length);

test('a request the desktop finds too large (LAN 413) is sent again in halves, and the rest follows in that size', async () => {
  const { store, client, fetchFn } = await make({ handler: tooLargeLan(100) });
  for (let i = 0; i < 400; i += 1) await store.saveDay(dayN(i), [SLOT]);

  const result = await client.sync();

  assert.deepEqual(sentChunks(fetchFn), [400, 200, 100, 100, 100, 100]);
  assert.equal(result.sent, 400);
  assert.deepEqual(store.dirtyDates(), []);
});

test('halving starts from the days actually pending, not from the chunk limit', async () => {
  const { store, client, fetchFn } = await make({ handler: tooLargeLan(4) });
  for (let i = 0; i < 10; i += 1) await store.saveDay(dayN(i), [SLOT]);

  await client.sync();

  assert.deepEqual(sentChunks(fetchFn), [10, 5, 2, 2, 2, 2, 2]);
  assert.deepEqual(store.dirtyDates(), []);
});

test('a single day that is still too large ends the sync with the error instead of looping', async () => {
  const { store, client, fetchFn } = await make({ handler: tooLargeLan(0) });
  for (let i = 0; i < 3; i += 1) await store.saveDay(dayN(i), [SLOT]);

  await assert.rejects(() => client.sync(), (error) => error instanceof SyncError && error.code === 'payload_too_large');

  assert.deepEqual(sentChunks(fetchFn), [3, 1]);
  assert.equal(store.dirtyDates().length, 3);
});

test('after a too large first request, the first chunk that goes through still carries the sick days', async () => {
  const { store, client, fetchFn } = await make({ handler: tooLargeLan(100) });
  await store.setMeta({ sick_capable: true });
  await store.markSick('2026-10-05', '2026-10-05');
  for (let i = 0; i < 400; i += 1) await store.saveDay(dayN(i), [SLOT]);

  await client.sync();

  const accepted = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync') && Object.keys(c.plain.entries).length <= 100);
  assert.deepEqual(Object.keys(accepted[0].plain.sick), ['2026-10-05']);
  assert.ok(accepted.slice(1).every((c) => !('sick' in c.plain)));
});

test('other client errors are not retried in halves', async () => {
  const { store, client, fetchFn } = await make({ handler: () => reply(400, { error: { code: 'invalid_envelope', message: 'x' } }) });
  for (let i = 0; i < 10; i += 1) await store.saveDay(dayN(i), [SLOT]);

  await assert.rejects(() => client.sync(), SyncError);

  assert.deepEqual(sentChunks(fetchFn), [10]);
});

// --- Krankheitstage ----------------------------------------------------------------------------------

test('the answer carries the sick days only with the capability', () => {
  const live = parseSyncResponse(fixture('sync-response.json'));
  assert.equal(live.sick_days, true);
  assert.deepEqual(live.sick, fixture('sync-response.json').sick);
  const unflagged = parseSyncResponse({ ...fixture('sync-response.json'), sick_days: 'ja' });
  assert.equal(unflagged.sick_days, false);
  assert.equal(unflagged.sick, null);
  const broken = parseSyncResponse({ ...fixture('sync-response.json'), sick: ['kaputt'] });
  assert.equal(broken.sick_days, true);
  assert.equal(broken.sick, null);
});

test('without the capability no sick day is sent or deleted; they go out once a desktop reports it', async () => {
  let call = 0;
  const { store, client, fetchFn } = await make({ handler: () => reply(200, ++call === 1
    ? fixture('compat/sync-response-pre-sick.json') : fixture('sync-response.json')) });
  await store.setMeta({ sick_capable: true });
  await store.markSick('2026-10-05', '2026-10-06');
  await store.setMeta({ sick_capable: false });                     // Desktop seither auf einer älteren Version

  await client.sync();                                              // Antwort ohne `sick_days`
  assert.equal('sick' in fetchFn.calls[0].plain, false);
  assert.equal(store.getMeta().sick_capable, false);
  assert.deepEqual(Object.keys(store.snapshotSick().sick).sort(), ['2026-10-05', '2026-10-06']);

  await client.sync();                                              // die Fähigkeit kommt erst mit dieser Antwort
  assert.equal('sick' in fetchFn.calls[1].plain, false);
  assert.equal(store.getMeta().sick_capable, true);

  await client.sync();
  assert.deepEqual(fetchFn.calls[2].plain.sick, {
    '2026-10-05': { modified_at: NOW, deleted: false }, '2026-10-06': { modified_at: NOW, deleted: false } });
});

test('a sync without untransferred sick days sends no sick block', async () => {
  const { client, fetchFn } = await make();
  await client.sync();
  await client.sync();
  assert.equal('sick' in fetchFn.calls[1].plain, false);
});

test('a rejected sick day is marked as rejected, not a work day of the same date', async () => {
  const { store, client } = await make({ handler: () => reply(422,
    { error: { code: 'invalid_entry', message: 'Krankheit 2026-10-05: modified_at liegt in der Zukunft.' } }, { sealed: true }) });
  await store.setMeta({ sick_capable: true });
  await store.saveDay('2026-10-05', [SLOT]);
  await store.markSick('2026-10-05', '2026-10-06');

  await assert.rejects(() => client.sync(), (error) => error instanceof SyncError && error.dayKind === 'sick');

  assert.equal(store.sickDays()['2026-10-05'].error, 'Krankheit 2026-10-05: modified_at liegt in der Zukunft.');
  assert.equal(store.sickDays()['2026-10-06'].error, null);
  assert.equal(store.getDay('2026-10-05').error, null);
  assert.deepEqual(Object.keys(store.snapshotSick().sick), ['2026-10-06']);
});

test('the push part goes out only with the first chunk', async () => {
  const { store, client, fetchFn } = await make();
  const empty = { entries: {}, versions: {}, reservations: {}, reservationVersions: {} };
  await store.applyResponse(parseSyncResponse(withReminders(REMINDERS)), empty, '2026-10-08');
  await store.setMeta({ token: 'T0' });
  for (let i = 0; i < 401; i += 1) {
    await store.saveDay(new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), [SLOT]);
  }
  await client.sync();
  assert.deepEqual(fetchFn.calls.map((call) => 'push' in call.plain), [true, false]);
});

test('sick days go out only with the first chunk', async () => {
  const { store, client, fetchFn } = await make();
  await store.setMeta({ sick_capable: true });
  await store.markSick('2026-10-05', '2026-10-05');
  for (let i = 0; i < 450; i += 1) await store.saveDay(new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), [SLOT]);

  await client.sync();

  const calls = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync'));
  assert.equal(calls.length, 2);
  assert.deepEqual(Object.keys(calls[0].plain.sick), ['2026-10-05']);
  assert.equal('sick' in calls[1].plain, false);
});

// --- Inhalte der Antwort prüfen (#262) --------------------------------------------------------------

test('foreign values in slots, stamps and conflict versions never reach the store as they are', () => {
  const doc = fixture('sync-response.json');
  doc.entries['2026-10-07'].modified_at = 'x';
  doc.entries['2026-10-07'].slots = [{ start: 5, end: null, pause: 'viel', kategorie: { a: 1 }, extra: '<b>' }, 'kaputt', null];
  doc.conflicts[0].versions = [{ device: 7, name: ['x'], modified_at: 'nie', slots: 'kein Array', extra: 1 }, 'text'];

  const parsed = parseSyncResponse(doc);

  assert.equal(parsed.entries['2026-10-07'].modified_at, '');
  assert.deepEqual(parsed.entries['2026-10-07'].slots, [{ start: '', end: '', pause: 0, kategorie: '', notiz: '' }]);
  assert.deepEqual(parsed.conflicts[0].versions, [{ device: '', name: '', modified_at: '', slots: [] }]);
});

test('valid values pass through unchanged', () => {
  const doc = fixture('sync-response.json');

  const parsed = parseSyncResponse(doc);

  assert.deepEqual(parsed.entries['2026-10-07'], doc.entries['2026-10-07']);
  assert.deepEqual(parsed.conflicts[0].versions, doc.conflicts[0].versions);
});

for (const [name, change] of [
  ['expires_at without a stamp', (d) => { d.expires_at = 'morgen'; }],
  ['window_days of zero', (d) => { d.window_days = 0; }],
  ['window_days absurdly high', (d) => { d.window_days = 1e9; }],
]) {
  test(`pairing refuses an answer with ${name}`, async () => {
    const answer = PAIR_ANSWER();
    change(answer);
    const { client } = await make({ paired: false, handler: () => reply(200, answer) });

    await assert.rejects(client.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' }),
      (error) => error.kind === 'protocol');
  });
}

// --- Reservierungen ---------------------------------------------------------------------------------

test('a response without reservations parses to null: the feature stays hidden', () => {
  assert.equal(parseSyncResponse(fixture('compat/sync-response-pre-reservations.json')).reservations, null);
});

test('reservations in the response are cleaned: four slot fields, valid stamps, active days only', () => {
  const raw = { ...fixture('sync-response.json'), reservations: {
    '2026-10-15': { slots: [{ start: '09:00', end: '12:00', kategorie: 'Projekt', pause: 99, gcal_event_id: 'x' }],
      modified_at: '2026-10-08T11:00:00Z', deleted: false },
    '2026-10-16': { slots: [], modified_at: '2026-10-08T11:00:00Z', deleted: false },
    kaputt: { slots: [{ start: '09:00', end: '12:00', kategorie: '' }], modified_at: 'x' },
    '2026-10-17': 'kein Objekt',
  } };

  assert.deepEqual(parseSyncResponse(raw).reservations, {
    '2026-10-15': { slots: [{ ...RES, pause: 99 }], modified_at: '2026-10-08T11:00:00Z' } });
});

test('a reservations field that is not an object counts as absent', () => {
  assert.equal(parseSyncResponse({ ...fixture('sync-response.json'), reservations: [1] }).reservations, null);
});

test('a rejected reservation day is told apart from a rejected work day', () => {
  const reservation = classifyHttpError(422, { error: { code: 'invalid_entry',
    message: 'Reservierung 2027-12-01: nur bis 365 Tage voraus erlaubt.' } });
  const entry = classifyHttpError(422, { error: { code: 'invalid_entry', message: '2026-10-07: kaputt' } });

  assert.deepEqual([reservation.day, reservation.dayKind], ['2027-12-01', 'reservation']);
  assert.deepEqual([entry.day, entry.dayKind], ['2026-10-07', 'entry']);
});

test('a sync without dirty reservations sends no reservations field', async () => {
  const { store, client, fetchFn } = await make();
  await store.saveDay('2026-10-07', [SLOT]);

  await client.sync();

  assert.equal('reservations' in fetchFn.calls[0].plain, false);
});

test('reservations go out in the first request only, and the answer applies them', async () => {
  const { store, client, fetchFn } = await make();
  await store.saveReservation('2026-10-15', [RES]);

  await client.sync();

  assert.deepEqual(Object.keys(fetchFn.calls[0].plain.reservations), ['2026-10-15']);
  assert.equal(store.getMeta().reservations_enabled, true);
  assert.equal(store.getReservation('2026-10-15').dirty, false);
});

test('a 422 for a reservation day marks only that reservation; the next sync goes through', async () => {
  let n = 0;
  const { store, client, fetchFn } = await make({ handler: () => {
    n += 1;
    return n === 1
      ? reply(422, { error: { code: 'invalid_entry', message: 'Reservierung 2026-10-15: kaputt.' } }, { sealed: true })
      : reply(200, fixture('sync-response.json'));
  } });
  await store.saveReservation('2026-10-15', [RES]);

  await assert.rejects(() => client.sync(), (error) => error.kind === 'invalid_entry' && error.dayKind === 'reservation');
  assert.ok(store.getReservation('2026-10-15').error);

  await client.sync();
  assert.equal('reservations' in fetchFn.calls[1].plain, false);
});

test('a work-day 422 still marks the work day', async () => {
  let n = 0;
  const { store, client } = await make({ handler: () => {
    n += 1;
    return n === 1
      ? reply(422, { error: { code: 'invalid_entry', message: '2026-10-07: kaputt.' } }, { sealed: true })
      : reply(200, fixture('sync-response.json'));
  } });
  await store.saveDay('2026-10-07', [SLOT]);

  await assert.rejects(() => client.sync(), (error) => error.dayKind === 'entry');
  assert.ok(store.getDay('2026-10-07').error);
});

// --- Einstellungen ----------------------------------------------------------------------------------

test('the response lists the writable settings; a response without the field gives an empty list', () => {
  assert.deepEqual(parseSyncResponse(fixture('sync-response.json')).writable_settings, ['categories', 'category_times', 'slot_order_mode']);
  assert.deepEqual(parseSyncResponse(fixture('compat/sync-response-pre-settings.json')).writable_settings, []);
  assert.deepEqual(parseSyncResponse({ ...fixture('sync-response.json'), writable_settings: ['x', 5] }).writable_settings, ['x']);
});

test('a rejected setting is told apart from a rejected day', () => {
  const reject = (message) => classifyHttpError(422, { error: { code: 'invalid_entry', message } });
  for (const [message, key] of [
    ['Einstellung categories: höchstens 100 Kategorien.', 'categories'],
    ['Einstellung category_times Foo: pause muss eine ganze Zahl von 0 bis 1440 sein.', 'category_times'],
  ]) {
    const error = reject(message);
    assert.deepEqual([error.setting, error.day, error.dayKind], [key, null, null], message);
  }
  assert.equal(reject('2026-10-07: kaputt').setting, null);
});

test('a dirty category block goes out in the first request only, with one stamp for both keys', async () => {
  const { store, client, fetchFn } = await make();
  await store.applyResponse(parseSyncResponse(fixture('sync-response.json')),
    { entries: {}, versions: {}, reservations: {}, reservationVersions: {} }, '2026-10-08');
  await store.saveCategories({ categories: ['Neu'], category_times: { Neu: { start: '09:00' } } });

  await client.sync();

  const sent = fetchFn.calls[0].plain.settings;
  assert.deepEqual(Object.keys(sent).sort(), ['categories', 'category_times']);
  assert.deepEqual(sent.categories.value, ['Neu']);
  assert.equal(sent.categories.modified_at, sent.category_times.modified_at);
  assert.equal(store.categoriesDirty(), false);
});

test('a sync without a dirty block sends no settings field', async () => {
  const { store, client, fetchFn } = await make();
  await store.saveDay('2026-10-07', [SLOT]);
  await client.sync();
  assert.equal('settings' in fetchFn.calls[0].plain, false);
});

test('a 422 for the block marks only the block; the next sync goes through without it', async () => {
  let n = 0;
  const { store, client, fetchFn } = await make({ handler: () => {
    n += 1;
    return n === 1
      ? reply(422, { error: { code: 'invalid_entry', message: 'Einstellung categories: höchstens 100 Kategorien.' } }, { sealed: true })
      : reply(200, fixture('sync-response.json'));
  } });
  await store.applyResponse(parseSyncResponse(fixture('sync-response.json')),
    { entries: {}, versions: {}, reservations: {}, reservationVersions: {} }, '2026-10-08');
  await store.saveCategories({ categories: ['Neu'], category_times: {} });

  await assert.rejects(() => client.sync(), (error) => error.kind === 'invalid_entry' && error.setting === 'categories');
  assert.equal(store.getMeta().categories_edit.error !== null, true);

  await client.sync();
  assert.equal('settings' in fetchFn.calls[1].plain, false);
});

test('a 422 in the per-entry form also marks the block; the next sync goes through without it', async () => {
  let n = 0;
  const { store, client, fetchFn } = await make({ handler: () => {
    n += 1;
    return n === 1
      ? reply(422, { error: { code: 'invalid_entry', message: 'Einstellung category_times Foo: pause muss eine ganze Zahl von 0 bis 1440 sein.' } }, { sealed: true })
      : reply(200, fixture('sync-response.json'));
  } });
  await store.applyResponse(parseSyncResponse(fixture('sync-response.json')),
    { entries: {}, versions: {}, reservations: {}, reservationVersions: {} }, '2026-10-08');
  await store.saveCategories({ categories: ['Foo'], category_times: { Foo: { start: '09:00' } } });

  await assert.rejects(() => client.sync(), (error) => error.setting === 'category_times');
  assert.equal(store.getMeta().categories_edit.error !== null, true);

  await client.sync();
  assert.equal('settings' in fetchFn.calls[1].plain, false);
});

// --- Erinnerungen (#331) ----------------------------------------------------------------------------

const REMINDERS = fixture('reminders-contract.json').response_reminders;
const withReminders = (value) => ({ ...fixture('sync-response.json'), reminders: value });

test('a response of a desktop before the reminders has no reminders block', () => {
  const doc = fixture('compat/sync-response-pre-reminders.json');
  assert.ok(!('reminders' in doc));
  assert.equal(parseSyncResponse(doc).reminders, null);
});

test('the reminders block is read as the desktop sends it', () => {
  assert.deepEqual(parseSyncResponse(withReminders(REMINDERS)).reminders, REMINDERS);
});

test('a reminders block that is not an object counts as absent', () => {
  for (const bad of [undefined, null, 5, 'x', [1]]) assert.equal(parseSyncResponse(withReminders(bad)).reminders, null, String(bad));
});

test('unusable parts of the reminders block switch that part off instead of failing the sync', () => {
  const parsed = parseSyncResponse(withReminders({
    reservation: { enabled: true, minutes_before: -5 }, send: { enabled: 'ja', at: 'bald' } })).reminders;
  assert.deepEqual(parsed, { reservation: { enabled: false, minutes_before: 0 }, send: { enabled: false, at: [] } });
  assert.deepEqual(parseSyncResponse(withReminders({})).reminders,
    { reservation: { enabled: false, minutes_before: 0 }, send: { enabled: false, at: [] } });
});

test('send times are valid stamps, unique, sorted and at most 200', () => {
  const at = ['2026-12-01T07:00:00Z', 'kaputt', '2026-11-02T07:00:00Z', '2026-12-01T07:00:00Z', 7,
    ...Array.from({ length: 300 }, (_, i) => new Date(Date.UTC(2027, 0, 1, 0, i)).toISOString().replace(/\.\d+Z$/, 'Z'))];
  const parsed = parseSyncResponse(withReminders({ send: { enabled: true, at } })).reminders.send.at;
  assert.equal(parsed.length, 200);
  assert.deepEqual(parsed.slice(0, 2), ['2026-11-02T07:00:00Z', '2026-12-01T07:00:00Z']);
  assert.deepEqual(parsed, [...parsed].sort());
});

test('minutes before is a whole number from 0 to 1440', () => {
  const minutes = (value) => parseSyncResponse(withReminders({ reservation: { enabled: true, minutes_before: value } }))
    .reminders.reservation.minutes_before;
  assert.equal(minutes(0), 0);
  assert.equal(minutes(1440), 1440);
  assert.equal(minutes(1441), 0);
  assert.equal(minutes(7.5), 0);
});

test('the store keeps the last block and forgets it when the desktop stops sending one', async () => {
  const { store } = await make();
  const empty = { entries: {}, versions: {}, reservations: {}, reservationVersions: {} };
  await store.applyResponse(parseSyncResponse(withReminders(REMINDERS)), empty, '2026-10-08');
  assert.deepEqual(store.getMeta().reminders, REMINDERS);
  await store.applyResponse(parseSyncResponse(fixture('compat/sync-response-pre-reminders.json')), empty, '2026-10-08');
  assert.equal(store.getMeta().reminders, null);
});

async function pushOf(setup) {
  const { store, client, fetchFn } = await make();
  const empty = { entries: {}, versions: {}, reservations: {}, reservationVersions: {} };
  await store.applyResponse(parseSyncResponse(withReminders(setup.block)), empty, '2026-10-08');
  await store.setMeta({ token: 'T0', last_pull_at: '', relay_secret: setup.secret });
  if (setup.probe) client.setPushProbe(setup.probe);
  await client.sync();
  return fetchFn.calls[0].plain;
}

test('the relay secret goes to the desktop only after it has sent a reminders block', async () => {
  const secret = fixture('reminders-contract.json').request_push.relay_secret;
  const probe = async () => true;
  assert.deepEqual((await pushOf({ block: REMINDERS, secret, probe })).push, { relay_secret: secret });
  assert.ok(!('push' in await pushOf({ block: undefined, secret, probe })));
});

test('a phone without active notifications says so instead of sending its secret', async () => {
  const contract = fixture('reminders-contract.json');
  const secret = contract.request_push.relay_secret;
  const off = contract.request_push_off;
  const failing = async () => { throw new Error('gesperrt'); };
  assert.deepEqual((await pushOf({ block: REMINDERS, secret, probe: async () => false })).push, off);
  assert.deepEqual((await pushOf({ block: REMINDERS, secret, probe: failing })).push, off);
  assert.deepEqual((await pushOf({ block: REMINDERS, secret })).push, off);
  assert.deepEqual((await pushOf({ block: REMINDERS, secret: '', probe: async () => true })).push, off);
  assert.ok(!('push' in await pushOf({ block: undefined, secret, probe: async () => false })));
});

test('the request before the reminders had no push field, the live example says it is off', () => {
  assert.ok(!('push' in fixture('compat/sync-request-pre-reminders.json')));
  assert.deepEqual(fixture('sync-request.json').push, fixture('reminders-contract.json').request_push_off);
});

// --- Abgleich über den Relay (#358) -------------------------------------------------------------

const BOX = 'B'.repeat(43);
const BOX2 = 'C'.repeat(43);

function relayBytes(type, ver, payload) {
  const out = new Uint8Array(5 + payload.length);
  out[0] = type;
  new DataView(out.buffer).setUint32(1, ver, false);
  out.set(payload, 5);
  return out.buffer;
}

/** Eine WebSocket-Attrappe, hinter der der Fake-Server von `fakeFetch` als Desktop antwortet: sie nimmt
 *  das `put`, lässt `fakeFetch` die Anfrage öffnen und beantworten und stellt `ok` und `res` (mit dem `n`
 *  der Anfrage) zu. */
function relayFactory(fetchFn, sockets) {
  let ver = 0;
  return (url, protocols) => {
    const listeners = {};
    const ws = {
      url, protocols, closed: false, binaryType: '',
      addEventListener(type, fn) { (listeners[type] ??= []).push(fn); },
      close() { ws.closed = true; },
      emit(type, event = {}) { for (const fn of listeners[type] ?? []) fn(event); },
      async send(data) {
        const request = decodeRequest(data.subarray(1));
        const response = await fetchFn(`http://relay${request.path}`, {
          method: 'POST', headers: request.token ? { Authorization: `Bearer ${request.token}` } : {},
          body: JSON.stringify(request.envelope) });
        let body = {};
        try { body = await response.json(); } catch { body = {}; }
        const bytes = new TextEncoder().encode(JSON.stringify({
          v: 1, status: response.status, seq: request.seq, n: request.n, body }));
        ver += 1;
        ws.emit('message', { data: relayBytes(3, ver, new Uint8Array(0)) });
        ver += 1;
        ws.emit('message', { data: relayBytes(2, ver, bytes) });
      },
    };
    sockets.push(ws);
    queueMicrotask(() => ws.emit('open'));
    return ws;
  };
}

async function makeRelay({ handler = () => reply(200, fixture('sync-response.json')), paired = true } = {}) {
  const store = new Store(createMemoryAdapter(), () => new Date(NOW));
  await store.load();
  if (paired) {
    await store.setMeta({ device_id: DEVICE_ID, token: 'T0', key: KEY_TEXT, seq: 0,
      transport: 'relay', box_secret: BOX, box_have: 0, address: null });
  }
  const fetchFn = fakeFetch(handler);
  const sockets = [];
  const client = new SyncClient({ store, fetchFn, webSocketFactory: relayFactory(fetchFn, sockets),
    now: () => new Date(NOW), timeoutMs: 1000, locks: null });
  return { store, client, fetchFn, sockets };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test('over the relay, days that do not fit one message go out in halves instead of failing (#538)', async () => {
  const { store, client, fetchFn } = await makeRelay();
  const category = `Kategorie-${'x'.repeat(80)}`;
  const slots = Array.from({ length: 10 }, (_, k) => ({
    start: `${String(k).padStart(2, '0')}:00`, end: `${String(k).padStart(2, '0')}:30`, pause: 0, kategorie: category }));
  for (let i = 0; i < 400; i += 1) await store.saveDay(new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), slots);

  const result = await client.sync();

  const sent = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync')).map((c) => Object.keys(c.plain.entries).length);
  assert.deepEqual(sent, [100, 100, 100, 100]);       // 400 und 200 passten nicht in eine Nachricht der Box
  assert.equal(result.sent, 400);
  assert.deepEqual(store.dirtyDates(), []);
});

test('over the relay, an answer too large for one message is fetched again with half the days (#538)', async () => {
  const { store, client, fetchFn } = await makeRelay({ handler: (url, init, n, call) => (
    call.plain && Object.keys(call.plain.entries).length > 50
      ? reply(413, { error: { code: 'response_too_large', message: 'Antwort zu groß.' } })
      : reply(200, fixture('sync-response.json'))) });
  for (let i = 0; i < 120; i += 1) await store.saveDay(new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), [SLOT]);

  const result = await client.sync();

  const sent = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync')).map((c) => Object.keys(c.plain.entries).length);
  assert.deepEqual(sent, [120, 60, 30, 30, 30, 30]);
  assert.equal(result.sent, 120);
  assert.deepEqual(store.dirtyDates(), []);
});

// Ein Desktop ab #538 schickt das `413` im Umschlag (die Route erkennt die Größe selbst), ein älterer im Klartext.
test('over the relay, a sealed answer-too-large from the desktop is fetched again with half the days', async () => {
  const { store, client, fetchFn } = await makeRelay({ handler: (url, init, n, call) => (
    call.plain && Object.keys(call.plain.entries).length > 50
      ? reply(413, { error: { code: 'response_too_large', message: 'Antwort zu groß.' } }, { sealed: true })
      : reply(200, fixture('sync-response.json'))) });
  for (let i = 0; i < 120; i += 1) await store.saveDay(new Date(Date.UTC(2025, 0, 1 + i)).toISOString().slice(0, 10), [SLOT]);

  const result = await client.sync();

  const sent = fetchFn.calls.filter((c) => c.url.endsWith('/v1/sync')).map((c) => Object.keys(c.plain.entries).length);
  assert.deepEqual(sent, [120, 60, 30, 30, 30, 30]);
  assert.equal(result.sent, 120);
  assert.deepEqual(store.dirtyDates(), []);
});

test('pairRelay stores a relay pairing and leaves no address', async () => {
  const { store, client, fetchFn, sockets } = await makeRelay({
    paired: false, handler: () => reply(200, PAIR_ANSWER()) });

  const result = await client.pairRelay({ secret: BOX, code: CODE.toLowerCase(), deviceName: 'iPad' });

  assert.equal(result.desktopName, 'Desktop');
  const call = fetchFn.calls[0];
  assert.equal(call.url, 'http://relay/v1/pair');
  assert.equal('Authorization' in call.init.headers, false);
  assert.equal(call.seq, 1);
  assert.equal(JSON.stringify(call.body).includes(BOX), false);          // das Geheimnis steht nie im Umschlag
  assert.deepEqual(sockets[0].protocols, ['zeit.v1', BOX]);
  const meta = store.getMeta();
  assert.equal(meta.transport, 'relay');
  assert.equal(meta.box_secret, BOX);
  assert.equal(meta.address, null);
  assert.equal(meta.token, fixture('pair-response.json').token);
  assert.equal(meta.key, b64e(NEW_KEY));
  assert.equal(meta.seq, 0);
  assert.equal(meta.box_have, 2);                                         // ok (1) und slot (2) der Attrappe
  assert.equal(isPaired(meta), true);
});

test('a relay pairing syncs, counts seq per attempt and keeps have', async () => {
  const { store, client, fetchFn } = await makeRelay();
  await store.saveDay('2026-10-07', [SLOT]);

  const first = await client.sync();
  await client.sync();
  await settle();

  assert.equal(first.sent, 1);
  assert.deepEqual(fetchFn.calls.map((c) => c.seq), [1, 2]);
  assert.equal(fetchFn.calls[0].url, 'http://relay/v1/sync');
  assert.equal(fetchFn.calls[0].init.headers.Authorization, 'Bearer T0');
  const meta = store.getMeta();
  assert.equal(meta.seq, 2);
  assert.equal(meta.box_have, 4);
});

test('switching between LAN and relay clears the other side and keeps unsent days', async () => {
  const { store, client } = await makeRelay({ paired: false, handler: () => reply(200, PAIR_ANSWER()) });
  await store.saveDay('2026-10-07', [SLOT]);

  await client.pair({ host: '192.168.1.20', port: 17654, code: CODE, deviceName: 'P' });
  assert.deepEqual(
    { t: store.getMeta().transport, s: store.getMeta().box_secret, h: store.getMeta().box_have },
    { t: 'lan', s: '', h: 0 });

  await client.pairRelay({ secret: BOX, code: CODE, deviceName: 'P' });
  assert.equal(store.getMeta().transport, 'relay');
  assert.equal(store.getMeta().address, null);
  assert.equal(store.getMeta().seq, 0);

  await client.pair({ host: '192.168.1.21', port: 17655, code: CODE, deviceName: 'P' });
  const meta = store.getMeta();
  assert.deepEqual([meta.transport, meta.box_secret, meta.box_have], ['lan', '', 0]);
  assert.deepEqual(meta.address, { host: '192.168.1.21', port: 17655 });
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});

test('pairRelay refuses a bad secret or code without any network', async () => {
  const { client, fetchFn, sockets } = await makeRelay({ paired: false });
  for (const secret of ['kurz', `${BOX}x`, `${'B'.repeat(42)} `, '', null]) {
    await assert.rejects(client.pairRelay({ secret, code: CODE, deviceName: 'P' }),
      (error) => error instanceof SyncError && error.kind === 'invalid_code');
  }
  await assert.rejects(client.pairRelay({ secret: BOX, code: `${CODE.slice(0, -1)}0`, deviceName: 'P' }),
    (error) => error.kind === 'invalid_code');
  assert.equal(fetchFn.calls.length, 0);
  assert.equal(sockets.length, 0);
});

test('endpointOf gives a relay endpoint for a relay pairing and a LAN one for an old meta', () => {
  const onHave = () => {};
  assert.deepEqual(
    endpointOf({ token: 'x', transport: 'relay', box_secret: BOX, box_have: 3 }, { onHave }),
    { kind: 'relay', secret: BOX, have: 3, onHave });
  assert.equal(endpointOf({ token: 'x', transport: 'relay', box_secret: 'kurz' }), null);
  assert.equal(endpointOf({ token: '', transport: 'relay', box_secret: BOX }), null);
  assert.deepEqual(endpointOf({ token: 'x', address: { host: '192.168.1.2', port: 17654 } }),
    { kind: 'lan', host: '192.168.1.2', port: 17654 });
});

test('ping on a relay pairing makes no request and reports no skew', async () => {
  const { client, fetchFn, sockets } = await makeRelay();
  assert.deepEqual(await client.ping(), { skewMs: 0, skewWarning: false });
  assert.equal(fetchFn.calls.length, 0);
  assert.equal(sockets.length, 0);
});

test('re-pairing during a running relay sync discards the old answer', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { store, client } = await makeRelay({ handler: async (url) => {
    if (url.endsWith('/v1/pair')) return reply(200, PAIR_ANSWER());
    await gate;
    return reply(200, fixture('sync-response.json'));
  } });
  await store.saveDay('2026-10-07', [SLOT]);

  const running = client.sync();
  await client.pairRelay({ secret: BOX2, code: CODE, deviceName: 'P' });
  release();
  const result = await running;

  assert.equal(result.discarded, true);
  assert.equal(store.getMeta().box_secret, BOX2);
  assert.deepEqual(store.dirtyDates(), ['2026-10-07']);
});

test('a late have of the old box never lands on a new pairing (#425)', async () => {
  const { store, client } = await makeRelay();
  const endpoint = client._endpoint(store.getMeta());               // Abgleich der alten Box läuft
  await store.setMeta({ box_secret: 'N'.repeat(43), box_have: 0 });  // der Nutzer koppelt neu

  endpoint.onHave(9);                                               // ein spätes `slot` der alten Box
  await settle();

  assert.equal(store.getMeta().box_have, 0);
  assert.equal(store.getMeta().box_secret, 'N'.repeat(43));
});

test('the have of the current box is still remembered (#425)', async () => {
  const { store, client } = await makeRelay();
  const endpoint = client._endpoint(store.getMeta());
  endpoint.onHave(5);
  await settle();
  assert.equal(store.getMeta().box_have, 5);
});

// --- Notiz am Slot (#519) -----------------------------------------------------------------------------

test('parseSyncResponse reads slot_notes and the notiz of entries and conflict versions', () => {
  const live = fixture('sync-response.json');
  const parsed = parseSyncResponse(live);
  assert.equal(parsed.slot_notes, true);
  assert.deepEqual(parsed.entries['2026-10-07'].slots, live.entries['2026-10-07'].slots);
  assert.equal(parsed.entries['2026-10-07'].slots[0].notiz, 'Kunde Mustermann');
  for (const [i, version] of parsed.conflicts[0].versions.entries()) {
    assert.deepEqual(version.slots, live.conflicts[0].versions[i].slots);
    for (const slot of version.slots) assert.equal(typeof slot.notiz, 'string');
  }
});

test('without slot_notes no slot carries notiz, even if the desktop sent one', () => {
  const { slot_notes: _flag, ...raw } = fixture('sync-response.json');
  const parsed = parseSyncResponse(raw);
  assert.equal(parsed.slot_notes, false);
  for (const entry of Object.values(parsed.entries)) for (const slot of entry.slots) assert.ok(!('notiz' in slot));
  for (const version of parsed.conflicts[0].versions) for (const slot of version.slots) assert.ok(!('notiz' in slot));
  assert.equal(parseSyncResponse({ ...raw, slot_notes: 'yes' }).slot_notes, false);
});

test('an unusable notiz in the response is cleaned, never thrown', () => {
  const raw = fixture('sync-response.json');
  const day = raw.entries['2026-10-07'];
  const { notiz: _notiz, ...bare } = day.slots[0];
  day.slots = [{ ...bare, notiz: '  a\nb  ' }, { ...bare, start: '13:00', end: '14:00', notiz: 5 },
    { ...bare, start: '15:00', end: '16:00' }];
  raw.conflicts[0].versions[0].slots[0].notiz = 'x'.repeat(250);
  const parsed = parseSyncResponse(raw);
  assert.deepEqual(parsed.entries['2026-10-07'].slots.map((s) => s.notiz), ['ab', '', '']);
  assert.equal(parsed.conflicts[0].versions[0].slots[0].notiz, 'x'.repeat(200));
});

// --- Pause an Reservierungen (#455): Übergang mit und ohne Fähigkeit --------------------------------

test('parseReservations takes the pause per slot: integer >= 0, else 0', () => {
  const raw = { ...fixture('sync-response.json'), reservations: { '2026-10-15': { slots: [
    { ...RES, pause: 30 }, { ...RES, pause: 'x' }, { ...RES }, { ...RES, pause: -5 }, { ...RES, pause: 1.5 }],
    modified_at: '2026-10-07T18:40:00Z' } } };
  assert.deepEqual(parseSyncResponse(raw).reservations['2026-10-15'].slots.map((s) => s.pause), [30, 0, 0, 0, 0]);
});

test('without the capability the pause never goes on the wire; with it, it does', async () => {
  for (const [name, response, expected] of [
    ['frozen', () => fixture('compat/sync-response-pre-pause.json'), ['end', 'kategorie', 'start']],
    ['live', () => fixture('sync-response.json'), ['end', 'kategorie', 'pause', 'start']],
  ]) {
    const { store, client, fetchFn } = await make({ handler: () => reply(200, response()) });
    const day = '2026-10-20';
    await store.saveReservation(day, [{ ...RES, pause: 30 }]);
    await client.sync();
    await store.saveReservation(day, [{ ...RES, start: '10:00', pause: 30 }]);   // die Antwort kennt den Tag nicht: erledigt, also neu angelegt
    assert.equal(pendingReservationMinutes(store.getReservation(day).slots, [], false), 90, name);
    await client.sync();

    assert.equal(fetchFn.calls.length, 2, name);
    // Die Fähigkeit kennt das Handy erst aus der ersten Antwort: die allererste Anfrage geht ohne Pause.
    assert.deepEqual(keysOf(fetchFn.calls[0].plain.reservations[day].slots[0]), ['end', 'kategorie', 'start'], name);
    assert.deepEqual(keysOf(fetchFn.calls[1].plain.reservations[day].slots[0]), expected, name);
    if (name === 'live') assert.equal(fetchFn.calls[1].plain.reservations[day].slots[0].pause, 30);
    else {
      assert.equal(store.getMeta().reservation_pause, false);
    }
  }
});


// --- Abmelden (#499) ----------------------------------------------------------------------------------

test('unpair over LAN is sent with an empty plaintext, counts seq and answers sent', async () => {
  const { store, client, fetchFn } = await make({ handler: () => reply(200, { ok: true }) });

  const result = await client.unpair();

  assert.deepEqual(result, { state: 'sent' });
  const call = fetchFn.calls[0];
  assert.equal(new URL(call.url).pathname, '/v1/unpair');
  assert.deepEqual(call.plain, {});
  assert.equal(call.seq, 1);
  assert.equal(call.init.headers.Authorization, 'Bearer T0');
  assert.equal(store.getMeta().seq, 1);
});

for (const [label, handler] of [
  ['a 404 from an older desktop', () => reply(404, { error: { code: 'not_found', message: 'x' } })],
  ['a revoked token', () => reply(401, { error: { code: 'token_revoked', message: 'x' } }, { sealed: true })],
  ['a replay', () => reply(409, { error: { code: 'replay', message: 'x' } }, { sealed: true })],
  ['a network error', () => new TypeError('Failed to fetch')],
]) {
  test(`unpair over LAN fails without throwing on ${label}, and seq still counts`, async () => {
    const { store, client } = await make({ handler });

    assert.deepEqual(await client.unpair(), { state: 'failed' });
    assert.equal(store.getMeta().seq, 1);
  });
}

test('unpair on an unpaired phone fails without any network call', async () => {
  const { client, fetchFn } = await make({ paired: false });

  assert.deepEqual(await client.unpair(), { state: 'failed' });
  assert.equal(fetchFn.calls.length, 0);
});

test('unpair on a phone without an encryption key fails without any network call', async () => {
  const { store, client, fetchFn } = await make();
  await store.setMeta({ key: '' });

  assert.deepEqual(await client.unpair(), { state: 'failed' });
  assert.equal(fetchFn.calls.length, 0);
});

test('two simultaneous unpair calls send once', async () => {
  const { client, fetchFn } = await make({ handler: () => reply(200, { ok: true }) });

  const [first, second] = await Promise.all([client.unpair(), client.unpair()]);

  assert.deepEqual(first, { state: 'sent' });
  assert.deepEqual(second, first);
  assert.equal(fetchFn.calls.length, 1);
});

test('unpair over the relay is queued at the ok of the relay, counts seq and leaves have to the slots', async () => {
  const { store, client, fetchFn, sockets } = await makeRelay({ handler: () => reply(200, { ok: true }) });

  const result = await client.unpair();
  await settle();

  assert.deepEqual(result, { state: 'queued' });
  assert.equal(fetchFn.calls[0].url, 'http://relay/v1/unpair');
  assert.equal(fetchFn.calls[0].seq, 1);
  assert.equal(store.getMeta().seq, 1);
  assert.deepEqual(sockets[0].protocols, ['zeit.v1', BOX]);
});

test('unpair over a relay that never says ok is failed', async () => {
  const store = new Store(createMemoryAdapter(), () => new Date(NOW));
  await store.load();
  await store.setMeta({ device_id: DEVICE_ID, token: 'T0', key: KEY_TEXT, seq: 0,
    transport: 'relay', box_secret: BOX, box_have: 0, address: null });
  const silent = () => ({
    addEventListener() {}, close() {}, send() {}, binaryType: '',
  });
  const client = new SyncClient({ store, fetchFn: fakeFetch(() => reply(200, {})), webSocketFactory: silent,
    now: () => new Date(NOW), timeoutMs: 50, locks: null });

  assert.deepEqual(await client.unpair(), { state: 'failed' });
  assert.equal(store.getMeta().seq, 1);
});

test('unpair never opens the answer of a queued relay request', async () => {
  const { client } = await makeRelay({ handler: () => reply(200, { ok: 'egal' }) });

  assert.deepEqual(await client.unpair(), { state: 'queued' });
});

test('the unpair plaintext and the answer are the shared contract examples', async () => {
  const { client, fetchFn } = await make({ handler: () => reply(200, fixture('unpair-response.json')) });

  assert.deepEqual(await client.unpair(), { state: 'sent' });
  assert.deepEqual(fetchFn.calls[0].plain, fixture('unpair-request.json'));
});

// --- Tage mit Zukunftsstempel (die Uhr des Handys ging beim Speichern vor) -------------------------------

const STAMP_LIMIT_MS = 15 * 60 * 1000;

/** Ein Desktop, der wie der echte den ersten Tag (in der Reihenfolge der Anfrage) mit Zukunftsstempel ablehnt.
 *  `refuse`: diesen Tag lehnt er immer ab. */
function strictDesktop(clock, { refuse = null } = {}) {
  return (_url, _init, _count, { plain }) => {
    const limit = clock.real + STAMP_LIMIT_MS;
    const bad = Object.keys(plain.entries)
      .find((date) => date === refuse || Date.parse(plain.entries[date].modified_at) > limit);
    if (bad) {
      return reply(422, { error: { code: 'invalid_entry', message: `${bad}: modified_at liegt in der Zukunft.` } }, { sealed: true });
    }
    return reply(200, { ...fixture('sync-response.json'), entries: Object.fromEntries(Object.entries(plain.entries)
      .map(([date, entry]) => [date, { ...entry, device_id: DEVICE_ID }])) });
  };
}

/** Handy und Desktop mit gemeinsamer echter Zeit; `phone` ist der Vorsprung der Handy-Uhr. */
async function makeClocked(options) {
  const clock = { real: Date.parse(NOW), phone: 0 };
  const made = await make({ handler: strictDesktop(clock, options), now: () => new Date(clock.real + clock.phone) });
  const saveAhead = async (dates) => {
    clock.phone = 60 * 60 * 1000;
    for (const date of dates) await made.store.saveDay(date, [SLOT]);
    clock.phone = 0;
  };
  return { ...made, clock, saveAhead };
}

test('days stamped by a fast clock go out in the same sync once the clock is right', async () => {
  const { store, client, fetchFn, saveAhead } = await makeClocked();
  await saveAhead(['2026-10-04', '2026-10-05', '2026-10-06']);
  await store.saveDay('2026-10-07', [SLOT]);

  const result = await client.sync();

  assert.equal(result.sent, 4);
  assert.deepEqual(store.dirtyDates(), []);
  assert.equal(store.errorCount(), 0);
  assert.equal(fetchFn.calls.length, 2);                              // eine Ablehnung heilt alle betroffenen Tage
  assert.equal(fetchFn.calls[1].plain.entries['2026-10-04'].modified_at, NOW);
});

test('a day marked earlier is not sent on its own, saving it again unchanged repairs it', async () => {
  // Automatisch gesendet überschriebe die alte Fassung eine inzwischen am Desktop gemachte Eingabe ohne Konflikt.
  const { store, client, saveAhead } = await makeClocked();
  await saveAhead(['2026-10-06']);
  await store.markDayError('2026-10-06', '2026-10-06: modified_at liegt in der Zukunft.');
  await saveAhead(['2026-10-05']);
  const before = store.getDay('2026-10-06').modified_at;

  await client.sync();
  assert.deepEqual(store.dirtyDates(), ['2026-10-06']);
  assert.equal(store.getDay('2026-10-06').modified_at, before);

  await store.saveDay('2026-10-06', [SLOT]);
  await client.sync();
  assert.deepEqual(store.dirtyDates(), []);
  assert.equal(store.errorCount(), 0);
});

test('a rejected reservation or sick day does not restamp the days', async () => {
  for (const prefix of ['Reservierung ', 'Krankheit ']) {
    const { store, client, fetchFn } = await make({ handler: () => reply(422, { error: { code: 'invalid_entry',
      message: `${prefix}2026-10-07: modified_at liegt in der Zukunft.` } }, { sealed: true }) });
    await store.saveDay('2026-10-07', [SLOT]);
    await assert.rejects(client.sync(), (e) => e.kind === 'invalid_entry');
    assert.equal(fetchFn.calls.length, 1);
    assert.equal(store.getDay('2026-10-07').error, null);
  }
});

test('a cleared day with a future stamp is repaired as well', async () => {
  const { store, client, clock, fetchFn } = await makeClocked();
  await store.saveDay('2026-10-06', [SLOT]);
  clock.phone = 60 * 60 * 1000;
  await store.clearDay('2026-10-06');
  clock.phone = 0;

  await client.sync();

  assert.equal(fetchFn.calls.at(-1).plain.entries['2026-10-06'].deleted, true);
  assert.deepEqual(store.dirtyDates(), []);
});

test('a day the desktop keeps rejecting for its stamp is repaired once, then stays marked', async () => {
  const { store, client, fetchFn } = await makeClocked({ refuse: '2026-10-06' });
  await store.saveDay('2026-10-06', [SLOT]);

  await assert.rejects(client.sync(), (e) => e.kind === 'invalid_entry' && e.day === '2026-10-06');

  assert.equal(fetchFn.calls.length, 2);
  assert.match(store.getDay('2026-10-06').error, /liegt in der Zukunft/);
});

test('without a confirmed clock no stamp is touched', async () => {
  const { store, client } = await make({ handler: () => reply(409, { error: { code: 'clock_skew', message: 'x' } }, { sealed: true }) });
  await store.saveDay('2026-10-07', [SLOT]);
  await store.markDayError('2026-10-07', '2026-10-07: modified_at liegt in der Zukunft.');
  const before = store.getDay('2026-10-07').modified_at;

  await assert.rejects(client.sync(), (e) => e.kind === 'clock_skew');

  assert.equal(store.getDay('2026-10-07').modified_at, before);
  assert.notEqual(store.getDay('2026-10-07').error, null);
});

test('a day rejected for another reason keeps its error and its stamp', async () => {
  const { store, client, saveAhead } = await makeClocked();
  await saveAhead(['2026-10-06']);
  const before = store.getDay('2026-10-06').modified_at;
  await store.markDayError('2026-10-06', '2026-10-06: Endzeit muss nach Startzeit liegen');

  await client.sync();

  assert.equal(store.getDay('2026-10-06').modified_at, before);
  assert.match(store.getDay('2026-10-06').error, /Endzeit/);
});
