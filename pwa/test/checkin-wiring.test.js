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
  const start = method('startCheckin');
  assert.match(start, /if \(this\.editor\?\.isDirty\(\)\) \{\s*confirmDialog\(\{ title: 'Änderungen verwerfen\?'/);
  assert.match(start, /\(\) => this\.promptCheckin\(date, index\)/);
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

test('checkout schedules a sync after saving, discard updates the push plan', () => {
  const out = method('openCheckout');
  assert.match(out, /lock: editLock\(\{ date: shift\.date, today, meta, hasRecord: true \}\)/);
  assert.match(out, /shiftStep: normalizeShiftStep\(meta\.shift_step_minutes\)/);
  const save = handler(out, 'save');
  // Die Sperre gilt auch beim Speichern, mit dem Stand von jetzt (ein Abgleich kann den Tag krank gemacht haben).
  assert.match(save, /editLock\(\{ date: current\.checkin_shift\.date, today: localIsoDate\(new Date\(\)\), meta: current, hasRecord: true \}\)/);
  assert.match(save, /if \(lock\) return lock\.text;/);
  // Rohwerte des Dialogs wie im Editor (`rowsToSlots`): leere Pause 0, Notiz getrimmt.
  assert.match(save, /await this\.store\.checkout\(\{ start, end, pause: pause === '' \? 0 : Number\(pause\), notiz: notiz\.trim\(\) \}\)/);
  const saved = save.slice(save.indexOf('await this.store.checkout('));
  assert.match(saved, /this\.editor\?\.close\(\);\s*this\.render\(\);\s*this\.scheduleSyncAfterSave\(\);\s*return null;/);
  const discard = handler(out, 'discard');
  const discarded = discard.slice(discard.indexOf('await this.store.discardShift()'));
  assert.notEqual(discard.indexOf('await this.store.discardShift()'), -1);
  assert.match(discarded, /this\.editor\?\.close\(\);\s*this\.render\(\);\s*this\.updatePushSchedule\(\);\s*return null;/);
  assert.doesNotMatch(discard, /scheduleSyncAfterSave/);              // verworfen geht nichts an den Desktop
});

test('every check-out and discard failure stays in the dialog, the shift keeps running', () => {
  const out = method('openCheckout');
  const save = handler(out, 'save');
  // `none`: ausgecheckt hat ein anderer Tab; die Woche zieht nach, der Dialog und ein offener Editor schließen.
  assert.match(save, /if \(error instanceof CheckinError && error\.kind === 'none'\) \{\s*this\.editor\?\.close\(\);\s*return null;\s*\}/);
  assert.match(save, /catch \(error\) \{\s*this\.render\(\);[\s\S]*?return String\(error\?\.message \?\? error\);\s*\}/);
  const discard = handler(out, 'discard');
  assert.match(discard, /catch \(error\) \{\s*this\.render\(\);\s*return String\(error\?\.message \?\? error\);\s*\}/);
  // Ohne Schicht öffnet nichts; Uhrzeiten, Kategorien und Daten der Schicht gehen nie ins Debug-Protokoll.
  assert.match(out, /if \(!shift\) \{\s*this\.render\(\);\s*return false;\s*\}/);
  assert.doesNotMatch(out + method('promptCheckin'), /logFailure|debugLog|console\./);
});

test('startCheckin and openCheckout re-check this.locked after every await before a dialog opens', () => {
  // Ein Dialog, der nach einem `await` öffnet, läge über einer inzwischen gezeigten Sperre (#490).
  const opener = /\b(checkinDialog|checkoutDialog|confirmDialog)\(|this\.(openDay|showDay)\(/g;
  for (const name of ['startCheckin', 'promptCheckin', 'openCheckout']) {
    const body = method(name);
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
