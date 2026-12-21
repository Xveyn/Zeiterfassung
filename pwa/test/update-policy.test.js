// pwa/test/update-policy.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  UPDATE_CHECK_INTERVAL_MS, controllerChangeAction, createControllerWatch, shouldApplyUpdate, shouldCheckForUpdate,
  updateStatusText,
} from '../update-policy.js';

const base = { trigger: 'visible', now: 10_000_000, lastCheckAt: 0, online: true, checking: false, supported: true };

test('the update check runs at most every 30 minutes on its own', () => {
  assert.equal(UPDATE_CHECK_INTERVAL_MS, 30 * 60 * 1000);
  assert.equal(shouldCheckForUpdate(base), true);
  assert.equal(shouldCheckForUpdate({ ...base, lastCheckAt: base.now - UPDATE_CHECK_INTERVAL_MS + 1 }), false);
  assert.equal(shouldCheckForUpdate({ ...base, lastCheckAt: base.now - UPDATE_CHECK_INTERVAL_MS }), true);
  assert.equal(shouldCheckForUpdate({ ...base, trigger: 'start', lastCheckAt: base.now - 1000 }), false);
});

test('a manual check ignores the interval but not a running check', () => {
  assert.equal(shouldCheckForUpdate({ ...base, trigger: 'manual', lastCheckAt: base.now - 1000 }), true);
  assert.equal(shouldCheckForUpdate({ ...base, trigger: 'manual', checking: true }), false);
});

test('no check without a service worker, and none on its own while offline', () => {
  assert.equal(shouldCheckForUpdate({ ...base, supported: false, trigger: 'manual' }), false);
  assert.equal(shouldCheckForUpdate({ ...base, online: false }), false);
  assert.equal(shouldCheckForUpdate({ ...base, online: false, trigger: 'manual' }), true);   // der Nutzer will die Antwort „offline“ sehen
});

test('unknown triggers never check', () => {
  assert.equal(shouldCheckForUpdate({ ...base, trigger: 'save' }), false);
});

const ready = { autoUpdate: true, updateReady: true, dialogOpen: false, syncing: false, requested: false };

test('a waiting update is applied automatically only at a safe moment', () => {
  assert.equal(shouldApplyUpdate(ready), true);
  assert.equal(shouldApplyUpdate({ ...ready, autoUpdate: false }), false);       // Standard: Nutzer entscheidet
  assert.equal(shouldApplyUpdate({ ...ready, updateReady: false }), false);
  assert.equal(shouldApplyUpdate({ ...ready, dialogOpen: true }), false);        // offene Eingabe
  assert.equal(shouldApplyUpdate({ ...ready, syncing: true }), false);
  assert.equal(shouldApplyUpdate({ ...ready, requested: true }), false);         // pro Worker genau einmal
});

test('an update approved in another tab is applied at a safe moment, even without auto update (#609)', () => {
  const elsewhere = { ...ready, autoUpdate: false, acceptedElsewhere: true };
  assert.equal(shouldApplyUpdate(elsewhere), true);
  assert.equal(shouldApplyUpdate({ ...elsewhere, dialogOpen: true }), false);
  assert.equal(shouldApplyUpdate({ ...elsewhere, syncing: true }), false);
  assert.equal(shouldApplyUpdate({ ...elsewhere, requested: true }), false);
  assert.equal(shouldApplyUpdate({ ...elsewhere, updateReady: false }), false);
});

test('the tab that sent SKIP_WAITING reloads when its worker changes', () => {
  assert.equal(controllerChangeAction({ reloading: true, hadController: true, hasController: true }), 'reload');
});

test('a worker taken over from another tab counts as an approved update here (#609)', () => {
  assert.equal(controllerChangeAction({ reloading: false, hadController: true, hasController: true }), 'accepted');
});

test('a hidden page with the app lock on is not reloaded: it would come back without asking (#609)', () => {
  for (const reason of [{ autoUpdate: true }, { autoUpdate: false, acceptedElsewhere: true }]) {
    const gate = { ...ready, ...reason };
    assert.equal(shouldApplyUpdate({ ...gate, hidden: true, lockActive: true }), false);
    assert.equal(shouldApplyUpdate({ ...gate, hidden: true, lockActive: false }), true);   // ohne Sperre: still im Hintergrund
    assert.equal(shouldApplyUpdate({ ...gate, hidden: false, lockActive: true }), true);   // sichtbar: die Sperre fragt vorher
  }
});

test('the controller watch: the first takeover is no update, every later change is (#609)', () => {
  const fresh = createControllerWatch(null);
  assert.equal(fresh.change('v1', false), 'none');
  assert.equal(fresh.change('v2', false), 'accepted');
  assert.equal(fresh.change('v3', true), 'reload');
  assert.equal(createControllerWatch('v1').change('v2', false), 'accepted');
});

test('the first takeover of an uncontrolled page is no update', () => {
  assert.equal(controllerChangeAction({ reloading: false, hadController: false, hasController: true }), 'none');
  assert.equal(controllerChangeAction({ reloading: false, hadController: true, hasController: false }), 'none');
});

test('the status text names every state', () => {
  const texts = ['idle', 'checking', 'current', 'available', 'offline', 'error', 'unsupported']
    .map((state) => updateStatusText(state));
  assert.equal(new Set(texts).size, texts.length);
  for (const text of texts) assert.ok(text.length > 3);
  assert.match(updateStatusText('available'), /Neue Version/);
  assert.equal(updateStatusText('völlig_neu'), updateStatusText('idle'));
});
