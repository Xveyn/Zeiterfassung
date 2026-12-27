// pwa/test/push-wiring.test.js
// `app.js` hat keinen Test mit Browser; die Auslöser des Zeitplan-Versands (#507) werden deshalb am Quelltext
// festgehalten. Das Verhalten selbst prüfen push-scheduler.test.js und push-sync.test.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
const method = (name) => {
  const start = source.indexOf(`\n  ${name}(`);
  assert.notEqual(start, -1, `${name} fehlt`);
  return source.slice(start, source.indexOf('\n  }\n', start));
};

test('saving sends the plan at once: no timer stands between the entry and the relay', () => {
  assert.match(method('scheduleSyncAfterSave'), /this\.schedulePushUpdate\(\)/);
  assert.match(method('schedulePushUpdate'), /this\.pushScheduler\.request\(\)/);
  assert.doesNotMatch(method('schedulePushUpdate'), /setTimeout/);
  assert.doesNotMatch(source, /setTimeout\(\(\) => this\.updatePushSchedule\(\)/);
});

test('every send goes through the one scheduler, there is no second busy flag that drops requests', () => {
  assert.match(source, /createPushScheduler\(\{ run: \(\) => this\.sendPushPlan\(\) \}\)/);
  assert.doesNotMatch(source, /pushBusy/);
  assert.match(method('updatePushSchedule'), /this\.pushScheduler\.request\(\)/);
});

test('coming back online and hiding the app both send the plan, independent of the desktop sync', () => {
  const online = /addEventListener\('online', \(\) => \{([^\n]*)\}\);/.exec(source);
  assert.ok(online, 'online-Handler fehlt');
  assert.match(online[1], /this\.updatePushSchedule\(\)/);
  const hidden = /if \(document\.visibilityState !== 'visible'\) \{([\s\S]*?)return;/.exec(source);
  assert.ok(hidden, 'Zweig für die versteckte App fehlt');
  assert.match(hidden[1], /this\.updatePushSchedule\(\)/);
});

test('the plan is computed from the local store only: the sender takes no sync result', () => {
  const send = method('async sendPushPlan');
  assert.match(send, /syncPushPlan\(\{/);
  assert.match(send, /store: this\.store/);
  assert.doesNotMatch(send, /lastError|this\.syncing|this\.online/);
});

test('a lost subscription is renewed before the plan is sent, never offline or without an active worker', () => {
  const send = method('async sendPushPlan');
  assert.match(send, /renewSubscription\(\{/);
  assert.ok(send.indexOf('renewSubscription({') < send.indexOf('syncPushPlan({'));
  assert.match(send, /navigator\.onLine !== false/);
  assert.match(send, /capped\(\(\) => navigator\.serviceWorker\.ready\)/);   // nie ein hängender Durchgang
  assert.match(send, /this\.pushRenewTried = true/);
  assert.match(source, /logFailure\('Benachrichtigungen erneuern', /);
  // Wieder online: neuer Versuch erlaubt; Ausschalten während eines Durchgangs bricht ihn ab.
  const online = /addEventListener\('online', \(\) => \{([^\n]*)\}\);/.exec(source);
  assert.ok(online && /this\.pushRenewTried = false/.test(online[1]), 'online setzt den Versuch nicht zurück');
  assert.match(send, /aborted: \(\) => this\.unpairing \|\| !this\.store\.getMeta\(\)\.push_enabled/);
});

test('a planner run follows as soon as the service worker is active', () => {
  assert.match(method('async registerServiceWorker'), /navigator\.serviceWorker\.ready\.then\(\(\) => this\.schedulePushUpdate\(\)\)/);
});

test('enabling and disabling keep the endpoint known to the relay', () => {
  assert.match(method('async enablePush'), /push_endpoint: subscription\.endpoint/);
  assert.match(method('async disablePush'), /push_endpoint: null/);
});

test('the debug report names the switch of the reminders', () => {
  assert.match(method('async collectDebugEnv'), /pushEnabled: /);
});

test('every planner run tells an open notifications page the current push state', () => {
  const send = method('async sendPushPlan');
  assert.match(send, /finally \{\s*void this\.notifyPushWatchers\(\);/);
  assert.match(method('async openSettings'), /watchPush: \(fn\) =>/);
  const views = readFileSync(new URL('../views.js', import.meta.url), 'utf8');
  const section = views.slice(views.indexOf('function pushSection('), views.indexOf('function lockSection('));
  assert.match(section, /handlers\.watchPush\?\.\(/);
  assert.match(section, /isConnected/);                            // nach dem Schließen meldet er sich ab
});

test('the push state is pushed once more after the settings dialog is built', () => {
  // Das Modell entsteht vor einer Wartezeit von bis zu 1 s; erneuert der Planer darin, käme der Beobachter zu spät.
  const open = method('async openSettings');
  assert.ok(open.indexOf('void this.notifyPushWatchers()') > open.indexOf('settingsDialog('));
});

test('the settings get fresh models from the app: overview and every page on demand', () => {
  const open = method('async openSettings');
  assert.match(open, /overview: \(\) => this\.settingsOverviewNow\(\)/);
  assert.match(open, /load: \(id\) => this\.settingsPageModel\(id\)/);
  assert.match(method('async settingsOverviewNow'), /failed: Boolean\(this\.lastError\)/);
  assert.match(method('async settingsOverviewNow'), /updateReady: this\.updateReady/);
});

test('saving categories compares against the state when the categories page opened', () => {
  assert.match(method('async settingsPageModel'), /this\.categoriesBaseline = /);
  assert.match(method('async openSettings'), /current !== this\.categoriesBaseline/);
});

test('a tap right after the switch moved in the background is not taken as the opposite wish', () => {
  const views = readFileSync(new URL('../views.js', import.meta.url), 'utf8');
  const section = views.slice(views.indexOf('function pushSection('), views.indexOf('function lockSection('));
  assert.match(section, /PUSH_SWITCH_SETTLE_MS/);
  assert.match(section, /toggle\.checked = current\.on;\s*return;/);
});

test('unpairing stops the scheduler before the data is wiped', () => {
  const stop = source.indexOf('this.pushScheduler.stop()');
  const run = source.indexOf('const result = await runner();');
  assert.ok(stop !== -1 && run !== -1 && stop < run);
});

test('the box „Neue Version verfügbar“ follows the overview: it shows whenever an update is ready, also after a failed check', () => {
  // Die Zeile der Übersicht wird blau bei `updateState === 'available' || updateReady`; eine gescheiterte Suche setzt
  // `updateState` auf 'error', lässt `updateReady` aber stehen. Der Kasten mit „Jetzt neu laden“ muss dann trotzdem da sein.
  assert.match(method('async settingsPageModel'), /case 'about':[\s\S]*?update: \{[^}]*ready: this\.updateReady/);
  assert.match(method('async openSettings'), /checkUpdate: async \(\) => \(\{[^}]*ready: this\.updateReady/);
  const views = readFileSync(new URL('../views.js', import.meta.url), 'utf8');
  const about = /function aboutPage[\s\S]*?\n\}\r?\n/.exec(views)[0];
  assert.match(about, /ready\.hidden = !\(update\.state === 'available' \|\| update\.ready\);/);
  assert.match(about, /ready\.hidden = !\(next\.state === 'available' \|\| next\.ready\);/);
});

test('„Jetzt neu laden“ marks the update as requested, so the closing dialogs do not start it a second time', () => {
  // `closeAll` schließt die Einstellungen vor dem Neuladen; der `close`-Lauscher ruft `maybeApplyUpdate`, und der darf
  // mit eingeschaltetem Auto-Update kein zweites `reloadForUpdate` starten.
  assert.match(method('async openSettings'), /applyUpdate: async \(\) => \{\s*this\.applyRequested = true;\s*try \{\s*await this\.reloadForUpdate\(\);/);
  assert.match(method('maybeApplyUpdate'), /shouldApplyUpdate\(this\.updateGate\(\)\)/);
  assert.match(method('updateGate'), /requested: this\.applyRequested/);
});

test('a failing reload releases the update request and is logged', () => {
  assert.match(method('async openSettings'), /catch \(error\) \{\s*this\.applyRequested = false;[^}]*logFailure\('Update einspielen', error\);/);
});

test('an update reload waits until the history steps of closed dialogs have arrived', () => {
  // „Jetzt neu laden“ schließt vorher alle Einstellungen (zwei `history.back()`); ein Neuladen davor verwirft Chrome.
  const reload = method('async reloadForUpdate');
  const wait = reload.indexOf('await historySettled();');
  assert.notEqual(wait, -1, 'reloadForUpdate wartet nicht auf den Verlauf');
  assert.ok(wait < reload.indexOf('getRegistration'));
  assert.match(source, /import \{[^}]*\bhistorySettled\b[^}]*\} from '\.\/views\.js';/);
  const views = readFileSync(new URL('../views.js', import.meta.url), 'utf8');
  assert.match(views, /export function historySettled\(\) \{\n {2}return dialogHistory === null \? Promise\.resolve\(\) : dialogHistory\.settled\(\);\n\}/);
});

test('the sync asks the browser whether notifications are active, and never waits long for the answer', () => {
  assert.match(source, /client\.setPushProbe\(async \(\) => \(await capped\(\(\) => this\.pushState\(\)\)\) === 'on'\)/);
});

test('switching off tells the desktop at once, but unpairing (which also switches off) starts no sync', () => {
  const setPush = /setPush: async \(on\) => \{([\s\S]*?)\n {6}\},/.exec(source);
  assert.ok(setPush, 'setPush fehlt');
  assert.match(setPush[1], /await this\.disablePush\(\);\s*this\.trigger\('manual'\)/);
  assert.doesNotMatch(method('async disablePush'), /trigger\(/);
});

test('a renewed subscription is reported to the desktop, which was told "off" meanwhile', () => {
  assert.match(method('async sendPushPlan'), /if \(state === 'on'\) this\.trigger\('manual'\)/);
});
