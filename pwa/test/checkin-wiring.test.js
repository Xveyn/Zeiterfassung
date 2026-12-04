// pwa/test/checkin-wiring.test.js
// `app.js` hat keinen Test mit Browser; die Verdrahtung von Check-in & Check-out (#582) wird deshalb am Quelltext
// festgehalten. Die Entscheidungen selbst prüfen checkin.test.js, store.test.js und view-model.test.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
const method = (name) => {
  const start = source.indexOf(`\n  ${name}(`);
  assert.notEqual(start, -1, `${name} fehlt`);
  return source.slice(start, source.indexOf('\n  }\n', start));
};
/** Wie `method`, für `async name(…)`. */
const asyncMethod = (name) => {
  const start = source.indexOf(`\n  async ${name}(`);
  assert.notEqual(start, -1, `${name} fehlt`);
  return source.slice(start, source.indexOf('\n  }\n', start));
};
/** Der Körper eines Handlers `name: async (…) => { … }` innerhalb von `text` (Einrückung 6). */
const handler = (text, name) => {
  const found = new RegExp(`\\n {6}${name}: async \\([^)]*\\) => \\{([\\s\\S]*?)\\n {6}\\},?\\n`).exec(text);
  assert.ok(found, `Handler ${name} fehlt`);
  return found[1];
};
/** Der Inhalt des ersten Aufrufs `call({ … });` in `text`. */
const callArgs = (text, call) => {
  const found = new RegExp(`${call}\\(\\{([\\s\\S]*?)\\}\\);`).exec(text);
  assert.ok(found, `${call} fehlt`);
  return found[1];
};

test('render passes shift and missingCheckout without a condition on the switch', () => {
  const render = method('render');
  assert.match(render, /const shift = meta\.checkin_shift;/);
  assert.match(callArgs(render, 'weekModel'), /\bshift,?\s*$/);
  assert.match(callArgs(render, 'hintsModel'), /missingCheckout: shift && forgottenCheckout\(\{ shift, today \}\)/);
  // Nichts verschwindet still: weder der Hauptschalter noch eine ausgeschaltete Kategorie blenden die Schicht aus.
  assert.doesNotMatch(render, /checkin_enabled|checkin_off_categories|checkinSettings|categoryChecksIn/);
});

test('showDay builds the prefill without the checked-in slot', () => {
  const show = method('showDay');
  assert.match(show, /const shift = this\.store\.getMeta\(\)\.checkin_shift;|const shift = meta\.checkin_shift;/);
  assert.match(show, /rows: editorRows\(day, meta\.defaults, weekdayKey\(date\), withoutShiftSlot\(reservation, day, shift, date\), \{ order: meta\.slot_order \}\)/);
  // Der Reiter „Reservierung“ zeigt die Reservierung vollständig, nur die Vorbelegung der Arbeitszeit lässt den Slot weg.
  assert.match(show, /rows: reservationRows\(reservation, meta\.defaults/);
  // Eincheckbar nur nach den Schaltern (`checkinRows`), der Lauf-Hinweis an seinem Tag immer.
  assert.match(show, /checkin: \{ rows: checkinRows\(\{ date, today, meta, reservation, day \}\), running: shift\?\.date === date \? runningHint\(shift\) : null \}/);
  assert.doesNotMatch(show, /checkin_enabled|checkin_off_categories|checkinSettings|categoryChecksIn/);
  assert.match(show, /startCheckin: \(index\) => this\.startCheckin\(date, index\)/);
  assert.match(show, /openCheckout: \(\) => \{ if \(!this\.openCheckout\(\)\) dialog\.close\(\); \}/);
  // Der offene Editor ist bekannt, bis er schließt: Check-in und Check-out schließen ihn.
  assert.match(show, /this\.editor = dialog;/);
  assert.match(show, /if \(this\.editor === dialog\) this\.editor = null;/);
});

test('startCheckin asks before dropping edits and checks in with the state of now', () => {
  assert.match(source, /\nconst DISCARD_EDITS = \{ title: 'Änderungen verwerfen\?', text: 'Die Änderungen an diesem Tag sind noch nicht gespeichert\.',\s*confirmLabel: 'Verwerfen' \};/);
  const start = method('startCheckin');
  assert.match(start, /if \(this\.editor\?\.isDirty\(\)\) \{\s*confirmDialog\(DISCARD_EDITS, \(\) => this\.promptCheckin\(date, index\)\);\s*return;\s*\}/);
  const prompt = method('promptCheckin');
  // Die Zeile wird beim Tipp neu gerechnet: ein Abgleich bei offenem Editor kann den Slot erledigt haben.
  assert.match(prompt, /checkinRows\(\{ date, today, meta, reservation: this\.store\.getReservation\(date\), day: this\.store\.getDay\(date\) \}\)/);
  assert.match(prompt, /if \(!row \|\| row\.state !== 'ready'\) \{\s*this\.editor\?\.close\(\);\s*this\.render\(\);\s*this\.openDay\(date\);\s*return;\s*\}/);
  assert.match(prompt, /checkinDialog\(checkinPromptModel\(\{ shift: \{ slot: row\.slot \}, nowTime: clockTime\(now\) \}\), \{/);
  assert.match(prompt, /shiftStep: normalizeShiftStep\(meta\.shift_step_minutes\)/);
  const confirm = handler(prompt, 'confirm');
  assert.match(confirm, /editLock\(\{ date, today: localIsoDate\(new Date\(\)\), meta: current, hasRecord: true \}\)/);
  assert.match(confirm, /await this\.store\.checkin\(buildShift\(\{ date, slot: row\.slot, started: start, defaults: current\.defaults \}\)\)/);
  // `running`: die Meldung steht in der Rückfrage, die Woche zeigt die Schicht des anderen Tabs.
  assert.match(confirm, /catch \(error\) \{\s*this\.render\(\);[^\n]*\s*return String\(error\?\.message \?\? error\);\s*\}/);
  const after = confirm.slice(confirm.indexOf('await this.store.checkin('));
  assert.match(after, /this\.editor\?\.close\(\);\s*this\.render\(\);\s*this\.updatePushSchedule\(\);\s*return null;/);
});

test('openCheckout asks before dropping edits of an open editor, from the week it opens at once', () => {
  const open = method('openCheckout');
  assert.match(open, /if \(!this\.store\.getMeta\(\)\.checkin_shift\) \{\s*this\.render\(\);\s*return false;\s*\}/);
  // Abbrechen der Rückfrage lässt den Editor, wie er ist; ohne offenen Editor (Hinweis der Woche) gibt es keine Rückfrage.
  assert.match(open, /if \(this\.editor\?\.isDirty\(\)\) confirmDialog\(DISCARD_EDITS, \(\) => this\.showCheckout\(\)\);\s*else this\.showCheckout\(\);/);
  assert.doesNotMatch(open, /checkoutDialog\(/);
});

test('checkout schedules a sync after saving, discard updates the push plan', () => {
  const out = method('showCheckout');
  assert.match(out, /lock: editLock\(\{ date: shift\.date, today, meta, hasRecord: true \}\)/);
  assert.match(out, /shiftStep: normalizeShiftStep\(meta\.shift_step_minutes\)/);
  const save = handler(out, 'save');
  // Die Sperre gilt auch beim Speichern, mit dem Stand von jetzt (ein Abgleich kann den Tag krank gemacht haben).
  assert.match(save, /editLock\(\{ date: shift\.date, today: localIsoDate\(new Date\(\)\), meta: this\.store\.getMeta\(\), hasRecord: true \}\)/);
  assert.match(save, /if \(lock\) return lock\.text;/);
  // Rohwerte des Dialogs wie im Editor (`rowsToSlots`): leere Pause 0, Notiz getrimmt. Der Store schließt nur die
  // Schicht, für die der Dialog offen ist (ein anderer Tab kann inzwischen eine andere begonnen haben).
  assert.match(save, /await this\.store\.checkout\(\{ start, end, pause: pause === '' \? 0 : Number\(pause\), notiz: notiz\.trim\(\), shift \}\)/);
  const saved = save.slice(save.indexOf('await this.store.checkout('));
  assert.match(saved, /this\.editor\?\.close\(\);\s*this\.render\(\);\s*this\.scheduleSyncAfterSave\(\);\s*return null;/);
  const discard = handler(out, 'discard');
  const discarded = discard.slice(discard.indexOf('await this.store.discardShift(shift)'));
  assert.notEqual(discard.indexOf('await this.store.discardShift(shift)'), -1);
  assert.match(discarded, /this\.editor\?\.close\(\);\s*this\.render\(\);\s*this\.updatePushSchedule\(\);\s*return null;/);
  assert.doesNotMatch(discard, /scheduleSyncAfterSave/);              // verworfen geht nichts an den Desktop
});

test('every check-out and discard failure stays in the dialog, the shift keeps running', () => {
  const out = method('showCheckout');
  // `none`: die Schicht des Dialogs läuft nicht mehr (anderer Tab); die Woche zieht nach, Dialog und Editor schließen.
  const none = /if \(error instanceof CheckinError && error\.kind === 'none'\) \{\s*this\.editor\?\.close\(\);\s*return null;\s*\}/;
  for (const name of ['save', 'discard']) {
    const body = handler(out, name);
    assert.match(body, none, name);
    assert.match(body, /catch \(error\) \{\s*this\.render\(\);[\s\S]*?return String\(error\?\.message \?\? error\);\s*\}/, name);
  }
  // Ohne Schicht öffnet nichts; Uhrzeiten, Kategorien und Daten der Schicht gehen nie ins Debug-Protokoll.
  assert.match(out, /if \(!shift\) \{\s*this\.render\(\);\s*return;\s*\}/);
  assert.doesNotMatch(out + method('openCheckout') + method('promptCheckin'), /logFailure|debugLog|console\./);
});

test('ratchet: startCheckin and openCheckout re-check this.locked after every await before a dialog opens', () => {
  // Ein Dialog, der nach einem `await` öffnet, läge über einer inzwischen gezeigten Sperre (#490). Heute öffnet keiner
  // nach einem `await`; die Prüfung greift erst, wenn einer dazukommt. Damit sie dann nicht ins Leere läuft, muss jede
  // Methode mindestens einen Öffner zeigen: findet das Herausschneiden der Methode oder das Muster nichts, ist der Test rot.
  const opener = /\b(checkinDialog|checkoutDialog|confirmDialog)\(|this\.(openDay|showDay)\(/g;
  for (const name of ['startCheckin', 'promptCheckin', 'openCheckout', 'showCheckout']) {
    const body = method(name);
    assert.ok([...body.matchAll(opener)].length > 0, `${name}: kein Öffner gefunden, die Prüfung liefe ins Leere`);
    for (const match of body.matchAll(opener)) {
      const before = body.slice(0, match.index);
      const lastAwait = before.lastIndexOf('await ');
      if (lastAwait === -1) continue;
      assert.match(before.slice(lastAwait), /if \(this\.locked\) return/, `${name}: ${match[0]} öffnet nach einem await ohne Prüfung der Sperre`);
    }
  }
});

test('the hint of a forgotten check-out opens the check-out dialog', () => {
  assert.match(source, /checkout: \(\) => this\.openCheckout\(\),/);
});

test('OPEN_CHECKIN, OPEN_CHECKOUT and the start path open dialogs only through lockCtl.openAction', () => {
  const link = method('openFromLink');
  const listen = method('listenForNotificationClicks');
  const run = method('runClickAction');
  assert.match(listen, /OPEN_CHECKIN/);
  assert.match(listen, /OPEN_CHECKOUT/);
  assert.match(run, /this\.lockCtl\.openAction\(/);
  assert.match(run, /findCheckinRow/);
  assert.match(run, /this\.openCheckout\(\)/);
  assert.match(run, /this\.startCheckin\(/);
  assert.match(link, /clickAction\(location\.search\)/);
  assert.match(link, /forgottenCheckout\(/);
  assert.match(link, /this\.lockCtl\.openAction\(/);
  // Geöffnet wird nur im Rumpf von `openAction(() => …)` (einzeilig oder als Block), nie unmittelbar.
  const outside = (text) => text.replace(/this\.lockCtl\.openAction\(\(\) => (\{[\s\S]*?\n {6}\}|[^\n]*?)\);/g, '');
  for (const text of [link, run]) assert.doesNotMatch(outside(text), /this\.(openCheckout|startCheckin|showCheckout|promptCheckin|showDay)\(/);
  // Der Tag geht über `openDay` (und damit über die Sperre), nicht unmittelbar über `showDay`.
  assert.match(run, /type === 'day'\) \{\s*this\.openDay\(action\.date\);/);
  // Eine Klick-Adresse hat Vorrang vor dem Check-out einer vergessenen Schicht.
  assert.match(link, /this\.runClickAction\(action\);\s*return;/);
  assert.doesNotMatch(listen, /this\.(openCheckout|startCheckin|showCheckout|promptCheckin|showDay|openDay)\(/);
  assert.doesNotMatch(source, /openDayFromLink/);
});

test('openFromLink always scrubs the click parameters from the address', () => {
  const link = method('openFromLink');
  for (const name of ['open', 'checkin', 's', 'e', 'checkout']) assert.match(link, new RegExp(`delete\\(['"]${name}['"]\\)|'${name}'`));
  assert.match(link, /history\.replaceState/);
  assert.match(link, /if \(scrubbed\.length > 0\) \{/);   // unabhängig davon, ob die Werte gültig sind
  assert.ok(link.indexOf('history.replaceState') < link.indexOf('this.paired'), 'erst aufräumen, dann prüfen');
  assert.match(link, /!this\.paired \|\| this\.screen !== 'week'/);
});

test('the check-in settings page is loaded through settingsPageModel and re-checks the lock after the await', () => {
  const model = asyncMethod('settingsPageModel');
  const found = /case 'checkin': \{([\s\S]*?)\n {6}\}/.exec(model);
  assert.ok(found, "case 'checkin' fehlt");
  assert.match(found[1], /checkinPageModel\(\{ meta, pushState: await this\.pushState\(\) \}\)/);
  assert.match(found[1], /if \(this\.locked\) return null;/);
});

test('the overview offers the check-in row only with reservations', () => {
  const overview = asyncMethod('settingsOverviewNow');
  assert.match(overview, /checkin: meta\.reservations_enabled \? \{ meta, pushState \} : null/);
  // Der Zustand der Benachrichtigungen wird einmal erfragt und geteilt.
  assert.equal((overview.match(/this\.pushState\(\)/g) || []).length, 1);
});

test('the check-in handlers return the fresh page model, not the requested value', () => {
  assert.match(asyncMethod('checkinPageNow'), /checkinPageModel\(\{ meta: this\.store\.getMeta\(\), pushState: await this\.pushState\(\) \}\)/);
  for (const name of ['setCheckinEnabled', 'setCheckinOffset', 'setCheckinCategory']) {
    assert.match(handler(source, name), /return this\.checkinPageNow\(\);/);
  }
});

test('the check-in handlers save through setMeta, then render and plan the push', () => {
  for (const name of ['setCheckinEnabled', 'setCheckinOffset']) {
    const body = handler(source, name);
    assert.match(body, /this\.store\.setMeta\(/);
    assert.match(body, /this\.render\(\);/);
    assert.match(body, /this\.updatePushSchedule\(\);/);
  }
  assert.match(handler(source, 'setCheckinOffset'), /offsetFromOption\(/);
});

test('setCheckinCategory builds its change from the fresh meta', () => {
  const body = handler(source, 'setCheckinCategory');
  assert.match(body, /this\.store\.updateMeta\(\(fresh\) => /);
  assert.match(body, /fresh\.checkin_off_categories/);
  assert.doesNotMatch(body, /this\.store\.getMeta\(\)/);
  assert.match(body, /this\.updatePushSchedule\(\);/);
});

test('the unpair question names a running shift', () => {
  assert.match(method('openUnpair'), /unpairDialogModel\(\{ reached, openDays: this\.store\.pendingCount\(\), desktopUnpair: meta\.desktop_unpair, running: meta\.checkin_shift \}\)/);
});

test('the controls page tells about the check-in drag only with reservations', () => {
  const model = /case 'controls':[\s\S]*?case 'security'/.exec(asyncMethod('settingsPageModel'))[0];
  assert.match(model, /checkin: Boolean\(meta\.reservations_enabled\)/);
});
