// pwa/test/update-wiring.test.js
// `app.js` hat keinen Test mit Browser; wie ein Tab auf ein Update aus einem anderen Tab reagiert (#609), wird deshalb
// am Quelltext festgehalten. Die Entscheidungen selbst prüft update-policy.test.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
const method = (name) => {
  const start = source.indexOf(`\n  ${name}(`);
  assert.notEqual(start, -1, `${name} fehlt`);
  return source.slice(start, source.indexOf('\n  }\n', start));
};

test('the controller watch starts with the controller the page had, before the first await', () => {
  const register = method('async registerServiceWorker');
  const watch = register.indexOf('this.controllerWatch = createControllerWatch(navigator.serviceWorker.controller);');
  const listen = register.indexOf("addEventListener('controllerchange', () => this.onControllerChange())");
  assert.ok(watch !== -1 && listen !== -1, 'Ausgangsstand oder Listener fehlt');
  assert.ok(register.indexOf('try {') < watch, 'im try, sonst endet ein Fehler als unbehandelte Ablehnung');
  assert.ok(Math.max(watch, listen) < register.indexOf('await '), 'sonst ginge ein Wechsel während der Registrierung verloren');
});

test('a worker change goes through the watch; an update approved elsewhere marks this tab ready', () => {
  const change = method('onControllerChange');
  assert.match(change, /this\.controllerWatch\.change\(navigator\.serviceWorker\.controller, this\.reloading\)/);
  assert.match(change, /'reload'\) location\.reload\(\)/);
  assert.match(change, /this\.updateAcceptedElsewhere = true;\s*this\.markUpdateReady\(\);/);
  assert.match(source, /this\.updateAcceptedElsewhere = false;/);   // Ausgangswert im Konstruktor
});

test('the gate knows the other tab, a hidden page under the lock and a running pairing', () => {
  const gate = method('updateGate');
  assert.match(gate, /acceptedElsewhere: this\.updateAcceptedElsewhere/);
  assert.match(gate, /hidden: document\.visibilityState === 'hidden'/);
  assert.match(gate, /lockActive: lockActive\(meta\)/);
  assert.match(gate, /syncing: this\.syncing \|\| this\.pairing\.busy/);
  assert.match(method('maybeApplyUpdate'), /shouldApplyUpdate\(this\.updateGate\(\)\)/);
});

test('the automatic way checks again after waiting and activates a further worker only with auto update', () => {
  assert.match(method('maybeApplyUpdate'), /void this\.applyAutomatically\(\);/);
  const auto = method('async applyAutomatically');
  const settled = auto.indexOf('await historySettled();');
  const again = auto.indexOf('shouldApplyUpdate({ ...this.updateGate(), requested: false })');
  assert.ok(settled !== -1 && again > settled, 'nach dem Warten nicht erneut geprüft');
  assert.match(auto, /this\.applyRequested = false;\s*return;/);              // der nächste Auslöser versucht es wieder
  assert.match(auto, /if \(this\.store\.getMeta\(\)\.auto_update\) await this\.reloadForUpdate\(\);\s*else location\.reload\(\);/);
});

test('a tab whose update was approved elsewhere reloads without searching for an update first', () => {
  const reload = method('async reloadForUpdate');
  assert.match(reload, /if \(!registration\?\.waiting && !this\.updateAcceptedElsewhere\) \{/);
});
