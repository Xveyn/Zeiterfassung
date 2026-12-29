// pwa/test/dialog-history.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { createDialogHistory } from '../dialog-history.js';

/** Ein Browser-Verlauf wie im echten: `back()` wirkt asynchron und löst danach `popstate` aus; `gesture()` ist die Zurück-Geste. */
function fakeBrowser() {
  const entries = [null];
  let index = 0;
  const listeners = [];
  const settle = () => new Promise((resolve) => { setTimeout(resolve, 0); });
  const goBack = () => {
    if (index === 0) return;
    index -= 1;
    setTimeout(() => listeners.forEach((listener) => listener({ state: entries[index] })), 0);
  };
  const history = {
    pushState(state) { entries.splice(index + 1); entries.push(state); index += 1; },
    back: goBack,
  };
  return { history, addPopListener: (fn) => listeners.push(fn), gesture: goBack, settle, depth: () => index };
}

function fakeDialog() {
  const dialog = new EventTarget();
  dialog.open = true;
  dialog.closed = 0;
  dialog.close = () => { if (!dialog.open) return; dialog.open = false; dialog.closed += 1; dialog.dispatchEvent(new Event('close')); };
  return dialog;
}

/** Wie im Browser: `close()` macht `open` sofort falsch, das Ereignis `close` kommt erst als eigene Aufgabe. */
function browserDialog() {
  const dialog = fakeDialog();
  dialog.close = () => {
    if (!dialog.open) return;
    dialog.open = false;
    dialog.closed += 1;
    setTimeout(() => dialog.dispatchEvent(new Event('close')), 0);
  };
  return dialog;
}

test('opening a dialog adds one history entry and closing it by button takes it away again', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const dialog = fakeDialog();
  dialogs.attach(dialog);
  assert.equal(browser.depth(), 1);
  dialog.close();
  await browser.settle();
  assert.equal(browser.depth(), 0);
  assert.equal(dialog.closed, 1);
});

test('the back gesture closes the open dialog and leaves the history as it was', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const dialog = fakeDialog();
  dialogs.attach(dialog);
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.equal(dialog.open, false);
  assert.equal(dialog.closed, 1);
  assert.equal(browser.depth(), 0);
});

test('a dialog that vetoes the close (unsaved changes) stays open, and the next gesture still works', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const dialog = fakeDialog();
  let veto = true;
  dialog.addEventListener('cancel', (event) => { if (veto) event.preventDefault(); });
  dialogs.attach(dialog);
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.equal(dialog.open, true);
  assert.equal(browser.depth(), 1);              // der Eintrag ist wieder da: der Verlauf passt zum offenen Dialog
  veto = false;
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.equal(dialog.open, false);
  assert.equal(browser.depth(), 0);
});

test('with nested dialogs a gesture closes only the topmost one', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const settings = fakeDialog();
  const edit = fakeDialog();
  dialogs.attach(settings);
  dialogs.attach(edit);
  assert.equal(browser.depth(), 2);
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.deepEqual([settings.open, edit.open], [true, false]);
  assert.equal(browser.depth(), 1);
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.deepEqual([settings.open, edit.open], [false, false]);
  assert.equal(browser.depth(), 0);
});

test('closing the lower dialog first keeps the count right: the other one is still closed by the gesture', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const lower = fakeDialog();
  const upper = fakeDialog();
  dialogs.attach(lower);
  dialogs.attach(upper);
  lower.close();
  await browser.settle();
  assert.equal(browser.depth(), 1);
  assert.equal(upper.open, true);
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.equal(upper.open, false);
  assert.equal(browser.depth(), 0);
});

test('a gesture with no dialog open does nothing', async () => {
  const browser = fakeBrowser();
  createDialogHistory(browser);
  browser.history.pushState({}, '');            // z. B. ein Vorwärts-Eintrag aus einem früheren Dialog
  browser.gesture();
  await browser.settle();
  assert.equal(browser.depth(), 0);
});

test('closing the same dialog twice takes the entry away only once', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const a = fakeDialog();
  const b = fakeDialog();
  dialogs.attach(a);
  dialogs.attach(b);
  b.close();
  b.close();
  await browser.settle();
  assert.equal(browser.depth(), 1);
});

test('a self-made back that fires no popstate does not swallow a later real gesture', async () => {
  const browser = fakeBrowser();
  let clock = 0;
  const dialogs = createDialogHistory({ ...browser, now: () => clock });
  const first = fakeDialog();
  dialogs.attach(first);
  browser.history.back = () => {};              // der Verlauf reagiert nicht (kein popstate)
  first.close();
  await browser.settle();
  const second = fakeDialog();
  dialogs.attach(second);
  browser.history.back = browser.gesture;       // wieder normal
  clock = 5000;                                 // weit nach Ablauf
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.equal(second.open, false);
});

test('settled is fulfilled at once when no own back is under way', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  let done = false;
  void dialogs.settled().then(() => { done = true; });
  await Promise.resolve();
  assert.equal(done, true);
});

test('settled waits for the popstate of every own back (a reload before it would be dropped by Chrome)', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory({ ...browser, setTimer: () => {} });
  const overview = browserDialog();
  const page = browserDialog();
  dialogs.attach(overview);
  dialogs.attach(page);
  page.close();
  overview.close();
  // Gleich danach (wie `closeAll(then)`): die `close`-Ereignisse und damit die eigenen `back()` stehen noch aus.
  let done = false;
  void dialogs.settled().then(() => { done = true; });
  await Promise.resolve();
  assert.equal(done, false);
  await browser.settle();
  assert.equal(done, false);
  await browser.settle();
  await browser.settle();
  assert.equal(browser.depth(), 0);
  assert.equal(done, true);
});

test('settled gives up after the expiry time when an own back fires no popstate', async () => {
  const browser = fakeBrowser();
  const timers = [];
  const dialogs = createDialogHistory({ ...browser, setTimer: (fn, ms) => { timers.push({ fn, ms }); } });
  const dialog = fakeDialog();
  dialogs.attach(dialog);
  browser.history.back = () => {};              // der Verlauf reagiert nicht (kein popstate)
  dialog.close();
  let done = false;
  void dialogs.settled().then(() => { done = true; });
  await browser.settle();
  assert.equal(done, false);
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, 1000);
  timers[0].fn();
  await Promise.resolve();
  assert.equal(done, true);
});

// --- Unter der App-Sperre (#693) -------------------------------------------------------------------

test('while held, the back gesture leaves the dialogs that were open alone', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const settings = fakeDialog();
  const page = fakeDialog();
  dialogs.attach(settings);
  dialogs.attach(page);
  dialogs.hold();
  for (let i = 0; i < 3; i += 1) {
    browser.gesture();
    await browser.settle();
    await browser.settle();
  }
  assert.deepEqual([settings.open, page.open], [true, true]);
  assert.equal(browser.depth(), 2);
  dialogs.releaseHold();
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.deepEqual([settings.open, page.open], [true, false]);
  assert.equal(browser.depth(), 1);
});

test('a held dialog is not even asked to cancel', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const dialog = fakeDialog();
  let asked = 0;
  dialog.addEventListener('cancel', () => { asked += 1; });
  dialogs.attach(dialog);
  dialogs.hold();
  browser.gesture();
  await browser.settle();
  assert.equal(asked, 0);
});

test('a dialog opened while held still closes on the gesture, the one below stays', async () => {
  const browser = fakeBrowser();
  const dialogs = createDialogHistory(browser);
  const editor = fakeDialog();
  dialogs.attach(editor);
  dialogs.hold();
  const confirm = fakeDialog();
  dialogs.attach(confirm);
  browser.gesture();
  await browser.settle();
  await browser.settle();
  assert.deepEqual([editor.open, confirm.open], [true, false]);
  assert.equal(browser.depth(), 1);
});

test('held dialogs ignore close requests of the browser (Escape, Android back) and take them again afterwards', () => {
  const dialogs = createDialogHistory(fakeBrowser());
  const editor = fakeDialog();
  dialogs.attach(editor);
  dialogs.hold();
  assert.equal(editor.closedBy, 'none');
  const confirm = fakeDialog();
  dialogs.attach(confirm);
  assert.equal(confirm.closedBy, undefined);
  dialogs.releaseHold();
  assert.equal(editor.closedBy, 'closerequest');
});
