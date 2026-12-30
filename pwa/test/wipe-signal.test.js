// pwa/test/wipe-signal.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { createWipeSignal } from '../wipe-signal.js';

/** Kanäle wie im Browser: jeder bekommt die Nachrichten der anderen, nie die eigenen. */
function channels() {
  const open = [];
  return class {
    constructor(name) { this.name = name; open.push(this); }
    postMessage(data) {
      for (const other of open) if (other !== this && other.name === this.name) other.onmessage?.({ data });
    }
  };
}

test('announcing a wipe reaches every other tab, not the own one (#590)', () => {
  const Channel = channels();
  const heard = [];
  const first = createWipeSignal({ onWiped: () => heard.push('first'), Channel });
  createWipeSignal({ onWiped: () => heard.push('second'), Channel });
  createWipeSignal({ onWiped: () => heard.push('third'), Channel });

  first.announce();

  assert.deepEqual(heard, ['second', 'third']);
});

test('a foreign message on the channel is ignored', () => {
  const Channel = channels();
  const heard = [];
  createWipeSignal({ onWiped: () => heard.push('wiped'), Channel });
  const other = new Channel('zeiterfassung-wipe');

  for (const data of [null, 'wiped', {}, { type: 'other' }]) other.postMessage(data);

  assert.deepEqual(heard, []);
});

test('without BroadcastChannel, or when it throws, announcing does nothing', () => {
  class Broken { constructor() { throw new Error('gesperrt'); } }
  class Closed { postMessage() { throw new Error('geschlossen'); } }
  for (const Channel of [null, Broken, Closed]) {
    assert.doesNotThrow(() => createWipeSignal({ onWiped: () => {}, Channel }).announce());
  }
});
