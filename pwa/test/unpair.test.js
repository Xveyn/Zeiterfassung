// pwa/test/unpair.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { createUnpairRunner } from '../unpair.js';
import { WipedError } from '../write-guard.js';

function setup(over = {}) {
  const calls = [];
  const logs = [];
  const step = (name, result) => async () => { calls.push(name); return result; };
  const steps = {
    notifyDesktop: step('notifyDesktop', 'queued'),
    disablePush: step('disablePush'),
    clearSession: step('clearSession'),
    clearDebug: step('clearDebug'),
    freeze: step('freeze'),
    wipe: step('wipe'),
    thaw: step('thaw'),
    reload: step('reload'),
    log: (label, error) => logs.push([label, String(error?.message ?? error)]),
    ...over,
  };
  return { calls, logs, run: createUnpairRunner(steps) };
}

test('the steps run in the specified order and the result carries the desktop state', async () => {
  const { calls, run } = setup();

  const result = await run();

  assert.deepEqual(calls, ['notifyDesktop', 'disablePush', 'clearSession', 'clearDebug', 'freeze', 'wipe', 'reload']);
  assert.deepEqual(result, { ok: true, notified: 'queued' });
});

test('the wipe starts only once the store is frozen (#585)', async () => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { calls, run } = setup({ freeze: async () => { calls.push('freeze'); await gate; calls.push('frozen'); } });

  const running = run();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(calls.includes('wipe'), false);
  release();
  await running;

  assert.deepEqual(calls.slice(-4), ['freeze', 'frozen', 'wipe', 'reload']);
});

for (const name of ['notifyDesktop', 'disablePush', 'clearSession', 'clearDebug']) {
  test(`a failing ${name} is logged and stops nothing`, async () => {
    const calls = [];
    const { logs, run } = setup({ [name]: async () => { calls.push(name); throw new Error(`${name} kaputt`); } });

    const result = await run();

    assert.equal(result.ok, true);
    assert.equal(calls.includes(name), true);
    assert.equal(logs.length, 1);
    assert.match(logs[0][1], /kaputt/);
    assert.ok(logs[0][0].length > 0, 'the step label is passed to the logger');
  });
}

test('a throwing notifyDesktop reads as failed', async () => {
  const { run } = setup({ notifyDesktop: async () => { throw new Error('x'); } });
  assert.deepEqual(await run(), { ok: true, notified: 'failed' });
});

test('a failing wipe thaws the store, never reloads and reports the error', async () => {
  const { calls, run } = setup({ wipe: async () => { calls.push('wipe'); throw new Error('IndexedDB voll'); } });

  const result = await run();

  assert.equal(result.ok, false);
  assert.equal(result.error.message, 'IndexedDB voll');
  assert.deepEqual(calls.slice(-3), ['freeze', 'wipe', 'thaw']);
  assert.equal(calls.includes('reload'), false);
});

test('a failing freeze wipes nothing and thaws', async () => {
  const { calls, run } = setup({ freeze: async () => { calls.push('freeze'); throw new Error('eingefroren?'); } });

  const result = await run();

  assert.equal(result.ok, false);
  assert.equal(result.error.message, 'eingefroren?');
  assert.deepEqual(calls.slice(-2), ['freeze', 'thaw']);
});

test('a failing thaw is logged, the wipe error stays the result', async () => {
  const { calls, logs, run } = setup({
    wipe: async () => { calls.push('wipe'); throw new Error('IndexedDB voll'); },
    thaw: async () => { calls.push('thaw'); throw new Error('Laden kaputt'); },
  });

  const result = await run();

  assert.equal(result.error.message, 'IndexedDB voll');
  assert.equal(calls.includes('reload'), false);
  assert.deepEqual(logs.map(([, message]) => message), ['IndexedDB voll', 'Laden kaputt']);
});

test('a second call while the first runs shares it: one notification, one wipe', async () => {
  const calls = [];
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const { run } = setup({
    notifyDesktop: async () => { calls.push('notifyDesktop'); await gate; return 'sent'; },
    wipe: async () => { calls.push('wipe'); },
  });

  const first = run();
  const second = run();
  release();
  const [a, b] = await Promise.all([first, second]);

  assert.deepEqual(calls, ['notifyDesktop', 'wipe']);
  assert.deepEqual(a, b);
});

test('after a failed wipe a new attempt runs again and freezes again', async () => {
  let attempts = 0;
  const { calls, run } = setup({ wipe: async () => {
    calls.push('wipe');
    attempts += 1;
    if (attempts === 1) throw new Error('x');
  } });

  assert.equal((await run()).ok, false);
  assert.equal((await run()).ok, true);
  assert.equal(attempts, 2);
  assert.deepEqual(calls.filter((name) => ['freeze', 'wipe', 'thaw', 'reload'].includes(name)),
    ['freeze', 'wipe', 'thaw', 'freeze', 'wipe', 'reload']);
});

// --- Unter der Sperre des Abgleichs (#590) -------------------------------------------------------------

test('everything from the notification to the reload runs inside the lock and notifies with what it hands over', async () => {
  const handed = { unpair: () => {} };
  let received;
  const { calls, run } = setup({
    exclusive: async (work) => { calls.push('lock'); const result = await work(handed); calls.push('unlock'); return result; },
    notifyDesktop: async (held) => { calls.push('notifyDesktop'); received = held; return 'queued'; },
  });

  const result = await run();

  assert.equal(calls[0], 'lock');
  assert.deepEqual(calls.slice(-3), ['wipe', 'reload', 'unlock']);
  assert.equal(received, handed);
  assert.deepEqual(result, { ok: true, notified: 'queued' });
});

test('a lock that cannot be taken does not stop the deletion', async () => {
  const { calls, logs, run } = setup({
    exclusive: async () => { throw new Error('keine Sperre'); },
    notifyDesktop: async (held) => (await held.unpair()).state,
  });

  const result = await run();

  assert.deepEqual(result, { ok: true, notified: 'failed' });
  assert.equal(logs.length, 1);
  assert.deepEqual(calls.slice(-3), ['freeze', 'wipe', 'reload']);
  assert.match(logs[0][1], /keine Sperre/);
});

test('a lock that breaks after the work ran does not run it twice', async () => {
  const { calls, run } = setup({ exclusive: async (work) => { await work({}); throw new Error('Sperre verloren'); } });

  const result = await run();

  assert.equal(result.ok, true);
  assert.equal(calls.filter((name) => name === 'wipe').length, 1);
});

test('a tab whose data another tab already wiped deletes nothing: the database may hold a new pairing', async () => {
  const { calls, run } = setup({ exclusive: async () => { throw new WipedError(); } });

  const result = await run();

  assert.equal(result.ok, false);
  assert.ok(result.error instanceof WipedError);
  assert.deepEqual(calls, []);
});

test('a push sign-off that never answers does not hold the lock forever', async () => {
  const { calls, logs, run } = setup({ disablePush: () => new Promise(() => {}), pushLimitMs: 5 });

  const result = await run();

  assert.equal(result.ok, true);
  assert.deepEqual(calls.slice(-3), ['freeze', 'wipe', 'reload']);
  assert.equal(logs[0][0], 'Push abmelden');
});
