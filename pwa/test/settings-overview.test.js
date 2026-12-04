import { test } from 'node:test';
import assert from 'node:assert/strict';

import { CONTRIBUTING_URL, ISSUES_URL, PROJECT_URL, settingsOverview, settingsCard } from '../settings-overview.js';

const row = (overview, id) => overview.groups.flatMap((g) => g.rows).find((r) => r.id === id);
const pair = (r) => [r.status, r.attention];

test('the overview has two groups with the six rows in order', () => {
  const o = settingsOverview({});
  assert.deepEqual(o.groups.map((g) => g.label), ['Dieses Handy', 'Mit dem Desktop']);
  assert.deepEqual(o.groups.map((g) => g.rows.map((r) => r.id)), [['push', 'controls', 'security'], ['categories', 'connection', 'about']]);
});

test('push row: state words, and what needs attention is yellow', () => {
  const s = (push) => row(settingsOverview({ push }), 'push');
  assert.deepEqual(pair(s({ state: 'on', desktopReady: true })), ['An', null]);
  assert.equal(s({ state: 'off' }).status, 'Aus');
  assert.equal(s({ state: 'denied' }).status, 'Im Browser gesperrt');
  assert.equal(s({ state: 'unsupported' }).status, 'Nicht unterstützt');
  assert.deepEqual(pair(s({ state: 'needs_resubscribe' })), ['Abo abgelaufen', 'warn']);
  assert.deepEqual(pair(s({ state: 'on', desktopReady: true, lastError: 'x' })), ['An · Fehler beim Relay', 'warn']);
  assert.deepEqual(pair(s({ state: 'on', desktopReady: false })), ['An · Desktop sendet noch keine', 'warn']);
});

test('controls row: note display only with notes, swipe step or off; a foreign step falls back to the default', () => {
  const s = (controls) => row(settingsOverview({ controls }), 'controls').status;
  assert.equal(s({ notes: 'line', shiftStep: 15 }), 'Notizen: Eigene Zeile · Wischen 15 min');
  assert.equal(s({ notes: 'inline', shiftStep: 0 }), 'Notizen: Hinter der Kategorie · Wischen aus');
  assert.equal(s({ notes: null, shiftStep: 5 }), 'Wischen 5 min');
  assert.equal(s({ notes: null, shiftStep: 'x' }), 'Wischen 10 min');
});

test('security row: a lock that is on wins over unknown support; storage not persistent is yellow, unknown is left out', () => {
  const r = (security) => row(settingsOverview({ security }), 'security');
  assert.equal(r({ lockAvailable: true, lockOn: true, persistent: true }).status, 'Sperre an · Speicher dauerhaft');
  assert.equal(r({ lockAvailable: false, lockOn: true, persistent: true }).status, 'Sperre an · Speicher dauerhaft');
  assert.equal(r({ lockAvailable: true, lockOn: false, persistent: null }).status, 'Sperre aus');
  assert.equal(r({ lockAvailable: false, lockOn: false, persistent: true }).status, 'Sperre nicht verfügbar · Speicher dauerhaft');
  assert.deepEqual(pair(r({ lockAvailable: true, lockOn: false, persistent: false })), ['Sperre aus · Speicher nicht dauerhaft', 'warn']);
});

test('categories row: count, read-only and a rejected block', () => {
  const r = (categories) => row(settingsOverview({ categories }), 'categories');
  assert.equal(r({ count: 0, writable: true }).status, 'Keine Kategorien');
  assert.equal(r({ count: 1, writable: true }).status, '1 Kategorie');
  assert.equal(r({ count: 3, writable: false }).status, '3 Kategorien · nur am Desktop änderbar');
  assert.deepEqual(pair(r({ count: 3, writable: true, error: 'x' })), ['Vom Desktop abgelehnt', 'warn']);
});

test('connection row: name and way, an outdated desktop is yellow', () => {
  const r = (connection) => row(settingsOverview({ connection }), 'connection');
  assert.equal(r({ desktopName: 'Büro-PC', transport: 'relay' }).status, 'Büro-PC · über Relay');
  assert.equal(r({ desktopName: '', transport: 'lan' }).status, 'Desktop · im WLAN');
  assert.deepEqual(pair(r({ desktopName: 'Büro-PC', transport: 'lan', outdated: true })), ['Desktop-App veraltet', 'warn']);
});

test('about row: build and update state; a waiting version is blue even after a later failed search', () => {
  const r = (about) => row(settingsOverview({ about: { build: '12/1.30.0 (a1b2c3d)', ...about } }), 'about');
  assert.equal(r({ updateState: 'current' }).status, '12/1.30.0 (a1b2c3d) · aktuell');
  assert.equal(r({ updateState: 'idle' }).status, '12/1.30.0 (a1b2c3d) · nicht geprüft');
  assert.equal(r({ updateState: 'error' }).status, '12/1.30.0 (a1b2c3d) · Suche fehlgeschlagen');
  assert.deepEqual(pair(r({ updateState: 'available' })), ['Neue Version bereit', 'info']);
  assert.deepEqual(pair(r({ updateState: 'error', updateReady: true })), ['Neue Version bereit', 'info']);
});

test('about row without a build shows only the update word', () => {
  const s = (about) => row(settingsOverview({ about }), 'about').status;
  assert.equal(s({ updateState: 'idle' }), 'nicht geprüft');
  assert.equal(s({ build: '', updateState: 'current' }), 'aktuell');
});

test('the card says when the last sync failed, offline wins', () => {
  const card = (c) => settingsCard({ desktopName: 'Büro-PC', lastSyncAt: '', ...c });
  assert.deepEqual([card({ online: true }).pill, card({ online: true }).kind], ['Verbunden', 'ok']);
  assert.deepEqual([card({ online: true, failed: true }).pill, card({ online: true, failed: true }).kind], ['Abgleich fehlgeschlagen', 'warn']);
  assert.equal(card({ online: false, failed: true }).pill, 'Offline');
  assert.deepEqual(settingsOverview({ card: { online: true, failed: true } }).card, settingsCard({ online: true, failed: true }));
});

test('foreign or missing data never throws and falls back to plain words', () => {
  const o = settingsOverview({ push: { state: 'weird' }, controls: { shiftStep: 'x' }, categories: { count: -1 },
    connection: { transport: 7 }, about: { updateState: 'weird' } });
  assert.equal(row(o, 'push').status, 'Aus');
  assert.equal(row(o, 'categories').status, 'Keine Kategorien');
  assert.equal(row(o, 'connection').status, 'Desktop · im WLAN');
  assert.match(row(o, 'about').status, /nicht geprüft/);
});

test('a null sub-object counts as missing', () => {
  const o = settingsOverview({ push: null, controls: null, security: null, categories: null, connection: null, about: null, card: null });
  assert.equal(row(o, 'push').status, 'Aus');
});

test('the check-in row sits between notifications and controls and only with reservations', () => {
  const ids = (o) => o.groups[0].rows.map((r) => r.id);
  const meta = { checkin_enabled: false, categories: ['A'] };

  assert.deepEqual(ids(settingsOverview({ checkin: { meta, pushState: 'off' } })), ['push', 'checkin', 'controls', 'security']);
  assert.deepEqual(ids(settingsOverview({ checkin: null })), ['push', 'controls', 'security']);
  assert.deepEqual(ids(settingsOverview({})), ['push', 'controls', 'security']);
  const r = row(settingsOverview({ checkin: { meta, pushState: 'off' } }), 'checkin');
  assert.deepEqual([r.title, r.symbol, r.status, r.attention], ['Check-in & Check-out', 'checkin', 'Aus', null]);
  const on = row(settingsOverview({ checkin: { meta: { ...meta, checkin_enabled: true }, pushState: 'off' } }), 'checkin');
  assert.deepEqual([on.status, on.attention], ['An · alle Kategorien', 'info']);
});

test('the project links of the about page all point into the one repository', () => {
  assert.match(PROJECT_URL, /^https:\/\/github\.com\/[^/]+\/[^/]+$/);
  assert.equal(ISSUES_URL, `${PROJECT_URL}/issues`);
  assert.equal(CONTRIBUTING_URL, `${PROJECT_URL}/blob/master/CONTRIBUTING.md`);
});
