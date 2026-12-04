// pwa/test/push-message.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { clickAction, clickTarget, describe, messageFor } from '../push-message.js';

const item = (kind, extra = {}) => ({
  id: 'x', fireAt: new Date('2026-10-22T10:00:00Z'), kind, date: '2026-10-22', category: 'Projekt', end: '12:00', ...extra,
});
const SCOPE = 'https://xveyn.github.io/Zeiterfassung/';

test('the plain text carries only what the notification needs', () => {
  assert.deepEqual(messageFor(item('upcoming')), { k: 'upcoming', c: 'Projekt', e: '12:00', d: '2026-10-22' });
  assert.deepEqual(messageFor(item('missed')), { k: 'missed', c: 'Projekt', e: '12:00', d: '2026-10-22' });
  assert.deepEqual(messageFor(item('send', { date: '', category: '', end: '' })), { k: 'send', t: 1792663200 });
});

test('a long category is cut to the allowed length', () => {
  assert.equal(messageFor(item('upcoming', { category: 'k'.repeat(300) })).c.length, 100);
});

test('texts per kind', () => {
  assert.deepEqual(describe({ k: 'upcoming', c: 'Projekt', e: '12:00', d: '2026-10-22' }), {
    title: 'Erinnerung: Projekt', body: 'Deine Reservierung endet um 12:00 Uhr.', tag: 'upcoming-2026-10-22-12:00-Projekt' });
  assert.deepEqual(describe({ k: 'missed', c: 'Projekt', e: '12:00', d: '2026-10-22' }), {
    title: 'Zeit nicht erfasst: Projekt', body: 'Die Reservierung bis 12:00 Uhr ist vorbei, es fehlt die Ist-Zeit.', tag: 'missed-2026-10-22-12:00-Projekt' });
  assert.deepEqual(describe({ k: 'send', t: 1792663200 }), {
    title: 'Arbeitszeiten senden', body: 'Zeit, die Arbeitszeiten zu senden.', tag: 'send-1792663200' });
});

test('anything unusable becomes the general notification', () => {
  const general = { title: 'Erinnerung', body: 'Zeiterfassung öffnen.' };
  for (const bad of [null, undefined, 5, 'text', [], {}, { k: 'unbekannt' }, { k: 'upcoming' }, { k: 'upcoming', c: 5, e: '12:00' }]) {
    assert.deepEqual(describe(bad), general, JSON.stringify(bad));
  }
});

test('the click opens the day for reservation reminders and the app otherwise', () => {
  assert.equal(clickTarget({ k: 'upcoming', c: 'P', e: '12:00', d: '2026-10-22' }, SCOPE), `${SCOPE}?open=2026-10-22`);
  assert.equal(clickTarget({ k: 'missed', c: 'P', e: '12:00', d: '2026-10-22' }, SCOPE), `${SCOPE}?open=2026-10-22`);
  assert.equal(clickTarget({ k: 'send', t: 1 }, SCOPE), SCOPE);
  assert.equal(clickTarget({ k: 'upcoming', d: 'morgen' }, SCOPE), SCOPE);
  assert.equal(clickTarget(null, SCOPE), SCOPE);
});

// --- Check-in und Check-out (#582) ---------------------------------------------------------------

test('check-in and check-out carry the start in the blob, the old kinds stay as they were', () => {
  assert.deepEqual(messageFor(item('checkin', { start: '08:00' })), { k: 'checkin', c: 'Projekt', e: '12:00', d: '2026-10-22', s: '08:00' });
  assert.deepEqual(messageFor(item('checkout', { start: '08:15' })), { k: 'checkout', c: 'Projekt', e: '12:00', d: '2026-10-22', s: '08:15' });
  assert.equal('s' in messageFor(item('upcoming', { start: '08:00' })), false);
});

test('texts and tags of check-in and check-out', () => {
  const inn = { k: 'checkin', c: 'Projekt', e: '12:00', d: '2026-10-22', s: '08:00' };
  assert.deepEqual(describe(inn), { title: 'Check-in: Projekt', body: 'Deine Reservierung beginnt um 08:00 Uhr.',
    tag: 'checkin-2026-10-22-08:00-Projekt' });
  const out = { k: 'checkout', c: 'Projekt', e: '12:00', d: '2026-10-22', s: '08:00' };
  assert.deepEqual(describe(out, new Date(2026, 9, 22, 12, 1)), { title: 'Check-out: Projekt',
    body: 'Geplantes Ende war 12:00 Uhr.', tag: 'checkout-2026-10-22-08:00' });
  // Zwei Schichten an einem Tag: die zweite Erinnerung ersetzt eine noch stehende erste nicht.
  assert.notEqual(describe({ ...out, s: '13:00' }).tag, describe(out).tag);
  assert.equal(describe(out, new Date(2026, 9, 22, 11, 59)).body, 'Geplantes Ende ist 12:00 Uhr.');
  assert.equal(describe(out, new Date(2026, 9, 21, 20, 0)).body, 'Geplantes Ende ist 12:00 Uhr.');
  assert.equal(describe(out, new Date(2026, 9, 23, 1, 0)).body, 'Geplantes Ende war 12:00 Uhr.');
});

test('unusable check-in and check-out blobs become the general notification', () => {
  const general = { title: 'Erinnerung', body: 'Zeiterfassung öffnen.' };
  assert.deepEqual(describe({ k: 'checkin', c: 'P', e: '12:00', d: '2026-10-22' }), general);
  assert.deepEqual(describe({ k: 'checkin', c: 'P', e: '12:00', d: '2026-10-22', s: 'früh' }), general);
  assert.deepEqual(describe({ k: 'checkout', c: 5, e: '12:00', d: '2026-10-22' }), general);
  assert.deepEqual(describe({ k: 'checkout', c: 'P', e: '12:00', d: '2026-10-22' }), general);
  assert.deepEqual(describe({ k: 'checkout', c: 'P', e: '12:00', d: '2026-10-22', s: 'früh' }), general);
});

test('the click targets of check-in and check-out and their way back', () => {
  const inn = clickTarget({ k: 'checkin', c: 'Projekt', e: '12:00', d: '2026-10-22', s: '08:00' }, SCOPE);
  assert.equal(inn, `${SCOPE}?checkin=2026-10-22&s=08:00&e=12:00`);
  assert.deepEqual(clickAction(new URL(inn).search), { type: 'checkin', date: '2026-10-22', start: '08:00', end: '12:00' });
  const out = clickTarget({ k: 'checkout', c: 'P', e: '12:00', d: '2026-10-22', s: '08:00' }, SCOPE);
  assert.equal(out, `${SCOPE}?checkout=1`);
  assert.deepEqual(clickAction(new URL(out).search), { type: 'checkout' });
  assert.deepEqual(clickAction('?open=2026-10-22'), { type: 'day', date: '2026-10-22' });
  assert.equal(clickTarget({ k: 'checkin', d: '2026-10-22', s: '08:00' }, SCOPE), SCOPE);
});

test('clickAction accepts only valid values', () => {
  for (const bad of ['', '?', '?open=morgen', '?checkin=2026-10-22', '?checkin=2026-10-22&s=8&e=12:00',
    '?checkin=x&s=08:00&e=12:00', '?checkout=0', '?foo=1']) {
    assert.equal(clickAction(bad), null, bad);
  }
});

// --- Testbenachrichtigung (#340) ----------------------------------------------------------------

import { TEST_PAYLOAD, describeTest, testResultText } from '../push-message.js';
import { readFileSync } from 'node:fs';

test('the test notification has its own title, text and tag', () => {
  assert.deepEqual(describeTest(), {
    title: 'Testbenachrichtigung', body: 'Der Weg Relay → Handy funktioniert.', tag: 'test' });
});

test('the test payload is the one the relay sends', () => {
  const source = readFileSync(new URL('../../relay/src/push.js', import.meta.url), 'utf8');
  const match = source.match(/export const TEST_PAYLOAD = '([^']+)'/);
  assert.ok(match);
  assert.equal(TEST_PAYLOAD, match[1]);
});

test('every outcome of the test has a text', () => {
  assert.equal(testResultText('ok'), 'Testbenachrichtigung gesendet. Sie sollte in wenigen Sekunden erscheinen.');
  assert.equal(testResultText('no_subscription'),
    'Der Relay kennt dieses Gerät nicht (mehr). Am Handy die Benachrichtigungen aus- und wieder einschalten.');
  assert.equal(testResultText('gone'),
    'Das Abo des Handys ist abgelaufen. Am Handy die Benachrichtigungen neu erlauben.');
  assert.equal(testResultText('too_soon'), 'Bitte einen Moment warten und dann erneut versuchen.');
  assert.equal(testResultText('rate_limited'), 'Zu viele Anfragen an den Relay, später erneut versuchen.');
  assert.equal(testResultText('unknown_route'),
    'Der Relay kennt den Test noch nicht (muss neu ausgerollt werden).');
  assert.equal(testResultText('offline'), 'Der Relay ist nicht erreichbar.');
  assert.equal(testResultText('push_failed'), 'Der Push-Dienst hat die Nachricht nicht angenommen.');
  assert.equal(testResultText('push_failed', 403), 'Der Push-Dienst hat die Nachricht nicht angenommen (Antwort 403).');
  assert.equal(testResultText('push_failed', 503), 'Der Push-Dienst hat die Nachricht nicht angenommen (Antwort 503).');
  assert.equal(testResultText('push_failed', 'network'), 'Der Push-Dienst hat die Nachricht nicht angenommen (nicht erreichbar).');
  assert.equal(testResultText('push_failed', 'build'),
    'Der Push-Dienst hat die Nachricht nicht angenommen (Schlüssel des Relays unbrauchbar).');
  assert.equal(testResultText('push_failed', 'irgendwas'), 'Der Push-Dienst hat die Nachricht nicht angenommen.');
  assert.equal(testResultText('gone', 403), 'Das Abo des Handys ist abgelaufen. Am Handy die Benachrichtigungen neu erlauben.');
  for (const kind of ['unauthorized', 'server', 'irgendwas']) assert.ok(testResultText(kind).length > 10, kind);
});
