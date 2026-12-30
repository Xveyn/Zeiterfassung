// pwa/test/wipe-wiring.test.js
// `app.js` hat keinen Test mit Browser; die beiden Wege, die alle lokalen Daten löschen (Trennen und der Notausgang
// von Sperre und Fehlerbildschirm), werden deshalb am Quelltext festgehalten: vor dem Löschen wird der Store
// eingefroren (#585). Reihenfolge und Fehlerregeln des Trennens prüft unpair.test.js, das Einfrieren store.test.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../app.js', import.meta.url), 'utf8');

test('the unpair runner gets freeze, wipe and thaw as separate steps (#585)', () => {
  const start = source.indexOf('\n  openUnpair() {');
  assert.notEqual(start, -1, 'openUnpair fehlt');
  const found = /createUnpairRunner\(\{([\s\S]*?)\n {4}\}\);/.exec(source.slice(start));
  assert.ok(found, 'createUnpairRunner fehlt in openUnpair');
  const steps = found[1];

  assert.match(steps, /\n {6}freeze: \(\) => this\.store\.freeze\(\),/);
  assert.match(steps, /\n {6}wipe: \(\) => this\.wipeLocalData\(\),/);
  assert.match(steps, /\n {6}thaw: \(\) => this\.store\.thaw\(\),/);
  // Der Store friert der Runner ein, vor dem Löschen: der Schritt `wipe` löscht nur.
  const wipe = /\n {6}wipe: [^\n]*/.exec(steps);
  assert.doesNotMatch(wipe?.[0] ?? '', /freeze|thaw/);
});

test('the emergency exit freezes the store before it wipes and reloads in any case (#585)', () => {
  const start = source.indexOf('\n  const resetLocalData = async () => {');
  assert.notEqual(start, -1, 'resetLocalData fehlt in main');
  const body = source.slice(start, source.indexOf('\n  };\n', start));

  // Erst einfrieren, dann löschen, beides im selben `try`: würfe `freeze()` davor, bliebe das Neuladen aus.
  assert.match(body, /\n {4}try \{\n {6}await store\?\.freeze\(\);\n {6}await wipeAll\(\);\n/,
    'der Store wird nicht direkt vor dem Löschen im selben try eingefroren');
  // Neu geladen wird auch nach einem gescheiterten Löschen: ein eingefrorener Store schriebe nichts mehr.
  assert.match(body, /\n {4}\}\n {4}location\.reload\(\);$/);
});

test('both ways to delete tell the other tabs, and a tab that hears it freezes and reloads (#590)', () => {
  const main = source.slice(source.indexOf('\nasync function main() {'));
  // Erst löschen, dann melden: ein Tab, der vorher neu lädt, sähe noch die alten Daten.
  assert.match(main, /const wipeAll = async \(\) => \{\n {4}await vault\.wipe\(\);\n {4}wipeSignal\.announce\(\);\n {2}\};/);
  assert.match(main, /wipeLocalData: wipeAll/);
  assert.equal(main.match(/vault\.wipe\(/g).length, 1, 'ein Weg löscht am Signal vorbei');
  assert.match(main, /const leaveWiped = \(\) => \{\n {4}void store\?\.freeze\(\);\n {4}location\.reload\(\);\n {2}\};/);
  assert.match(main, /createWipeSignal\(\{ onWiped: leaveWiped \}\)/);
  // Vor dem ersten Laden, sonst bliebe eine Löschung beim Start ohne Folgen.
  const hook = main.indexOf('store.onWiped = leaveWiped;');
  assert.ok(hook > 0 && hook < main.indexOf('await store.load();'));
});

test('unpairing holds the sync lock and signs off inside it (#590)', () => {
  const steps = source.slice(source.indexOf('\n  openUnpair() {'));
  assert.match(steps, /\n {6}exclusive: \(work\) => this\.client\.exclusive\(work\),/);
  assert.match(steps, /\n {6}notifyDesktop: async \(held\) => \(await held\.unpair\(\)\)\.state,/);
});
