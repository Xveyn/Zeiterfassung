// pwa/test/messages.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { describeError, describeVaultError } from '../messages.js';
import { PROTOCOL } from '../pairing.js';
import { SyncError, classifyHttpError } from '../sync.js';

const errors = JSON.parse(readFileSync(new URL('./fixtures/errors.json', import.meta.url)));

test('every error kind the server can produce has its own text', () => {
  const kinds = new Set(errors.map((row) => row.kind));
  for (const extra of ['offline', 'not_paired', 'timeout', 'desktop_silent', 'throttled', 'too_large']) kinds.add(extra);
  const fallback = describeError(new SyncError({ kind: 'völlig_neu' })).text;
  for (const kind of kinds) {
    const { text } = describeError(new SyncError({ kind, message: 'Text vom Server', code: '' }));
    assert.ok(text.length > 10, kind);
    assert.notEqual(text, fallback, `${kind} fällt auf den Standardtext zurück`);
  }
});

test('re-pairing is offered for every case where the token is no longer accepted', () => {
  for (const code of ['unauthorized', 'token_expired', 'token_revoked']) {
    const result = describeError(new SyncError({ kind: 'repair', code, needsRepair: true }));
    assert.equal(result.action, 'pair', code);
  }
});

test('the revoked, expired and replaced cases are told apart', () => {
  const text = (code) => describeError(new SyncError({ kind: 'repair', code })).text;
  assert.match(text('token_revoked'), /widerrufen/);
  assert.match(text('token_expired'), /abgelaufen/);
  assert.match(text('unauthorized'), /nicht mehr akzeptiert/);
});

test('an unreachable desktop offers a new scan', () => {
  assert.equal(describeError(new SyncError({ kind: 'offline' })).action, 'rescan');
  assert.equal(describeError(new SyncError({ kind: 'address' })).action, 'rescan');
});

test('server texts are passed through for invalid entries and client errors', () => {
  assert.match(describeError(new SyncError({ kind: 'invalid_entry', message: '2026-10-07: Endzeit muss nach Startzeit liegen' })).text,
    /Endzeit muss nach Startzeit liegen/);
  assert.match(describeError(new SyncError({ kind: 'client_error', message: 'Body ist zu groß.' })).text, /Body ist zu groß/);
});

test('clock skew and an invalid code say what to do', () => {
  assert.match(describeError(new SyncError({ kind: 'clock_skew' })).text, /Uhr/);
  assert.match(describeError(new SyncError({ kind: 'invalid_code' })).text, /neuen Code/);
});

test('transient and server errors may be retried', () => {
  assert.equal(describeError(new SyncError({ kind: 'transient', code: 'busy' })).action, 'retry');
  assert.equal(describeError(new SyncError({ kind: 'server' })).action, 'retry');
});

test('anything that is not a SyncError still gets a text', () => {
  assert.ok(describeError(new Error('kaputt')).text.length > 10);
  assert.ok(describeError(null).text.length > 10);
  assert.ok(describeError(undefined).text.length > 10);
});

test('crypto and encryption errors say to pair again and keep the unsent entries', () => {
  for (const kind of ['crypto', 'encryption']) {
    const result = describeError(new SyncError({ kind, needsRepair: true }));
    assert.equal(result.action, 'pair', kind);
    assert.match(result.text, /neu koppeln/, kind);
    assert.match(result.text, /nicht übertragenen Einträge bleiben erhalten/, kind);
  }
  assert.notEqual(describeError(new SyncError({ kind: 'crypto' })).text,
    describeError(new SyncError({ kind: 'encryption' })).text);
});

test('a locked keyring on the desktop is told apart from a busy desktop and may be retried', () => {
  const locked = describeError(new SyncError({ kind: 'transient', code: 'key_unavailable' }));
  const busy = describeError(new SyncError({ kind: 'transient', code: 'busy' }));
  assert.match(locked.text, /Schlüsselbund/);
  assert.equal(locked.action, 'retry');
  assert.notEqual(locked.text, busy.text);
});

// --- Welche Seite ist älter? (#290) ---------------------------------------------------------------

test('a protocol mismatch says which side is older when the desktop names its protocol', () => {
  const older = describeError(new SyncError({ kind: 'protocol', code: 'invalid_protocol', supportedProtocol: PROTOCOL - 1 }));
  assert.match(older.text, /Desktop-App ist älter/);
  assert.equal(older.action, null);

  const newer = describeError(new SyncError({ kind: 'protocol', code: 'invalid_protocol', supportedProtocol: PROTOCOL + 1 }));
  assert.match(newer.text, /Desktop-App ist neuer/);
  assert.equal(newer.action, 'reload');
});

test('without a usable protocol number the generic mismatch text is kept', () => {
  const generic = describeError(new SyncError({ kind: 'protocol', code: 'invalid_protocol' })).text;
  assert.match(generic, /passen nicht zusammen/);
  for (const supportedProtocol of [null, undefined, PROTOCOL, 'x', 1.5, -1]) {
    assert.equal(describeError(new SyncError({ kind: 'protocol', code: 'invalid_protocol', supportedProtocol })).text, generic,
      String(supportedProtocol));
  }
});

test('a timeout names both likely causes and where the history can be reset (#292)', () => {
  const { text, action } = describeError(new SyncError({ kind: 'timeout', retryable: true }));
  assert.match(text, /Zeitüberschreitung/);
  assert.match(text, /Verbindung/);
  assert.match(text, /90 Tage/);
  assert.equal(action, 'retry');
});

// --- Netzfehler: Browser und Adresse (#275) ---------------------------------------------------------

const offline = new SyncError({ kind: 'offline' });

test('an unreachable desktop offers the ping check when the address is known', () => {
  const { text, action } = describeError(offline, { browser: 'chromium', address: '192.168.178.20:17654' });
  assert.match(text, /nicht erreichbar/);
  assert.match(text, /http:\/\/192\.168\.178\.20:17654\/v1\/ping/);
  assert.match(text, /401/);
  assert.doesNotMatch(text, /Browser sperrt/);
  assert.equal(action, 'rescan');
});

test('without an address or browser the text stays what it was', () => {
  const plain = describeError(offline).text;
  assert.equal(plain, 'Der Desktop ist nicht erreichbar. Läuft die App am Rechner, und sind Handy und Rechner im selben WLAN?');
  assert.equal(describeError(offline, { browser: 'unknown' }).text, plain);
});

test('in Firefox and on iOS the text names the likely cause and a browser that works', () => {
  for (const browser of ['firefox', 'ios', 'safari']) {
    const { text, action } = describeError(offline, { browser, address: '192.168.178.20:17654' });
    assert.match(text, /vermutlich/, browser);
    assert.match(text, /Chrome auf Android/, browser);
    assert.match(text, /\/v1\/ping/, browser);                  // der Netz-Test gilt auch dort
    assert.equal(action, 'rescan', browser);
  }
});

test('an address that is not host:port never reaches the text', () => {
  for (const address of ['<img src=x>', 'javascript:alert(1)', '', null, undefined, 'a.b:99999999']) {
    assert.doesNotMatch(describeError(offline, { browser: 'chromium', address }).text, /ping|<img|javascript/, String(address));
  }
});

test('only the offline text changes with the browser, a timeout keeps its own', () => {
  const timeout = new SyncError({ kind: 'timeout' });
  assert.equal(describeError(timeout, { browser: 'firefox' }).text, describeError(timeout).text);
});

// --- Relay-Weg (#358) ----------------------------------------------------------------------------

test('the relay failures have their own texts and say what to do', () => {
  const silent = describeError(new SyncError({ kind: 'desktop_silent', code: 'desktop_silent' }));
  assert.match(silent.text, /Desktop/);
  assert.match(silent.text, /nicht geantwortet/);
  assert.equal(silent.action, 'retry');
  const throttled = describeError(new SyncError({ kind: 'throttled', code: 'throttled' }));
  assert.match(throttled.text, /Minute/);
  assert.equal(throttled.action, 'retry');
  const replaced = describeError(new SyncError({ kind: 'transient', code: 'replaced' }));
  assert.match(replaced.text, /zweite Verbindung/);
  assert.equal(replaced.action, 'retry');
});

test('too large says whether the answer or the request was too large', () => {
  const answer = describeError(new SyncError({ kind: 'too_large', code: 'response_too_large' }));
  assert.match(answer.text, /Antwort/);
  const request = describeError(new SyncError({ kind: 'too_large', code: 'request_too_large' }));
  assert.match(request.text, /Änderungen/);
  assert.notEqual(answer.text, request.text);
  assert.ok(describeError(new SyncError({ kind: 'too_large' })).text.length > 10);
});

// Gemeldet wird erst, wenn das Halbieren nicht mehr hilft (#538): erneut versuchen ändert nichts, und ein neuerer
// Desktop kürzt den Verlauf schon selbst. Der Ausweg ist das WLAN; das Zurücksetzen hilft nur gegen einen älteren.
test('too large points to the WLAN, not to trying again, and limits the 90-day reset to older desktops', () => {
  const answer = describeError(new SyncError({ kind: 'too_large', code: 'response_too_large' })).text;
  const request = describeError(new SyncError({ kind: 'too_large', code: 'request_too_large' })).text;
  for (const text of [answer, request]) {
    assert.match(text, /WLAN/);
    assert.doesNotMatch(text, /später erneut/);
  }
  assert.match(answer, /bis 1\.30\.1[^.]*90 Tage/);
  assert.doesNotMatch(request, /90 Tage/);
});

test('offline over the relay is about the internet, not the WLAN or the browser', () => {
  const result = describeError(new SyncError({ kind: 'offline', code: 'relay_unreachable' }), { transport: 'relay', browser: 'ios' });
  assert.match(result.text, /Relay/);
  assert.match(result.text, /Internet/);
  assert.doesNotMatch(result.text, /WLAN|Chrome/);
  assert.equal(result.action, 'retry');
});

test('a browser that blocks the LAN points to the relay as the way out', () => {
  for (const browser of ['ios', 'safari', 'firefox']) {
    const { text } = describeError(new SyncError({ kind: 'offline' }), { browser });
    assert.match(text, /Über Relay koppeln/, browser);
  }
  assert.doesNotMatch(describeError(new SyncError({ kind: 'offline' }), { browser: 'chromium' }).text, /Über Relay koppeln/);
});

test('the relay texts differ from each other', () => {
  const texts = [
    describeError(new SyncError({ kind: 'desktop_silent' })).text,
    describeError(new SyncError({ kind: 'throttled' })).text,
    describeError(new SyncError({ kind: 'transient', code: 'replaced' })).text,
    describeError(new SyncError({ kind: 'too_large', code: 'response_too_large' })).text,
    describeError(new SyncError({ kind: 'too_large', code: 'request_too_large' })).text,
    describeError(new SyncError({ kind: 'offline' }), { transport: 'relay' }).text,
  ];
  assert.equal(new Set(texts).size, texts.length);
});

test('a too large answer is classified as too_large and does not ask for re-pairing', () => {
  const error = classifyHttpError(413, { error: { code: 'response_too_large', message: 'zu groß' } });
  assert.equal(error.kind, 'too_large');
  assert.equal(error.needsRepair, false);
  assert.equal(error.retryable, false);
});

test('a silent desktop over the relay also names a revoked or re-paired phone and the way out', () => {
  const { text, action } = describeError(new SyncError({ kind: 'desktop_silent', code: 'desktop_silent' }));
  assert.match(text, /widerrufen/);
  assert.match(text, /neu gekoppelt/);
  assert.match(text, /neu koppeln/);
  assert.equal(action, 'retry');
});


test('a lost key says the data is unreadable and offers re-pairing; a newer format only asks for a reload', () => {
  const lost = describeVaultError({ code: 'key_unavailable' });
  assert.equal(lost.canReset, true);
  assert.match(lost.text, /nicht (mehr )?lesen/);
  assert.match(lost.text, /Nicht übertragene Einträge gehen verloren/);

  const newer = describeVaultError({ code: 'unsupported' });
  assert.equal(newer.canReset, false);
  assert.match(newer.text, /neu laden/);

  const broken = describeVaultError({ code: 'unreadable' });
  assert.equal(broken.canReset, true);
  assert.notEqual(broken.text, lost.text);
  assert.equal(describeVaultError(null).canReset, true);                // unbekannt: nie in einer Sackgasse
});

test('a local write conflict is told as transient and offers a retry', () => {
  const result = describeError(new SyncError({ kind: 'transient', code: 'local_conflict', retryable: true }));
  assert.match(result.text, /anderer Tab/);
  assert.doesNotMatch(result.text, /abgelehnt|beschäftigt/);
  assert.equal(result.action, 'retry');
});
