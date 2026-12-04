// pwa/test/contrast.test.js
// Kontrast nach WCAG 2.x, gemessen am echten Stylesheet: Normaltext mindestens 4,5:1, Rahmen und Schalter-Spur
// (Bedienelemente) mindestens 3:1. Die Farben kommen aus `:root` von `app.css`, nicht aus einer Kopie im Test.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('../app.css', import.meta.url), 'utf8');

const token = (name) => {
  const match = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(css);
  assert.ok(match, `Token --${name} fehlt in :root`);
  return match[1];
};

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const ratio = (a, b) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

// Die Liste der bisherigen Notizen unter dem Notizfeld (#519) hat eine eigene Fläche; ihr Wert kommt aus der Regel.
function noteListBackground() {
  const match = /\.combo-list \{[^}]*background:\s*(#[0-9a-fA-F]{6})/.exec(css);
  assert.ok(match, '.combo-list braucht eine feste Hintergrundfarbe');
  return match[1];
}

// Flächen, auf denen Text steht: die Tokens plus die festen Farben aus dem Stylesheet.
const surfaces = () => ({
  bg: token('bg'), cell: token('cell'), 'cell-hover': token('cell-hover'), weekend: token('weekend'), entry: token('entry'),
  statusbar: '#101a30', 'dirty-bar': '#3a2f10', 'pill-ok': '#14351f', 'note-list': noteListBackground(), sick: token('sick'),
});

const atLeast = (label, a, b, min) => assert.ok(ratio(a, b) >= min, `${label}: ${ratio(a, b).toFixed(2)}:1 (mindestens ${min}:1)`);

test('normal text and muted text reach 4.5:1 on every surface they sit on', () => {
  for (const [name, surface] of Object.entries(surfaces())) {
    atLeast(`text auf ${name}`, token('text'), surface, 4.5);
    atLeast(`muted auf ${name}`, token('muted'), surface, 4.5);
  }
});

test('accent text (links, errors, the plus) reaches 4.5:1 on the surfaces it sits on', () => {
  for (const [name, surface] of Object.entries(surfaces())) atLeast(`accent-text auf ${name}`, token('accent-text'), surface, 4.5);
});

test('white text on the accent fill and its hover reaches 4.5:1; the fill is still a visible outline (3:1) on the page', () => {
  atLeast('weiss auf accent', '#ffffff', token('accent'), 4.5);
  atLeast('weiss auf accent-hover', '#ffffff', token('accent-hover'), 4.5);
  atLeast('accent als Rand auf bg', token('accent'), token('bg'), 3);
});

test('status colours stay readable on the surfaces they use', () => {
  for (const name of ['bg', 'cell', 'entry', 'dirty-bar', 'pill-ok', 'sick']) {
    atLeast(`ok auf ${name}`, token('ok'), surfaces()[name], 4.5);
    atLeast(`warn auf ${name}`, token('warn'), surfaces()[name], 4.5);
  }
});

test('borders of fields and the switch track reach 3:1 against the page', () => {
  atLeast('line auf bg', token('line'), token('bg'), 3);
  atLeast('line auf cell', token('line'), token('cell'), 3);
});

test('text never uses the fill colour; accent text and the control line come from their own tokens', () => {
  assert.doesNotMatch(css, /(?<![-\w])color:\s*var\(--accent\)/);              // Text: --accent-text
  const withLine = [/border: 1px solid var\(--line\)/g, /background: var\(--line\)/g]
    .map((pattern) => (css.match(pattern) || []).length);
  assert.ok(withLine[0] >= 3, 'Felder, Auswahl und Chips nutzen --line');
  assert.ok(withLine[1] >= 1, 'die Schalter-Spur nutzt --line');
  assert.doesNotMatch(css, /input, select \{[^}]*#2a3a5a/);
  assert.doesNotMatch(css, /input\.switch-input \{[^}]*#2a3a5a/);
});

test('the shift hint under the time fields is muted text, its live value normal text, never dimmed', () => {
  const rule = (selector) => (css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`)) || [])[1] || '';
  assert.match(rule('.slot .shift-hint, .time-shift .shift-hint'), /color: var\(--muted\)/);            // --muted erreicht 4,5:1 auf der Dialogfläche (--bg)
  assert.match(rule('.slot .shift-hint.live, .time-shift .shift-hint.live'), /color: var\(--text\)/);
  assert.doesNotMatch(rule('.slot .shift-hint, .time-shift .shift-hint') + rule('.slot .shift-hint.live, .time-shift .shift-hint.live'), /opacity/);
  assert.match(css, /dialog \{[^}]*background: var\(--bg\)/);                 // die Fläche, gegen die oben gemessen wird
});

test('the note list: entries in normal text, the group heading muted, the highlighted entry on --cell-hover', () => {
  const rule = (selector) => (css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`)) || [])[1] || '';
  assert.match(rule('.combo-list button'), /color: var\(--text\)/);
  assert.match(rule('.combo-head'), /color: var\(--muted\)/);
  assert.match(rule('.combo-list button[aria-selected="true"]'), /background: var\(--cell-hover\)/);
  assert.match(rule('.combo-field input::placeholder'), /color: var\(--muted\)/);
  assert.doesNotMatch(rule('.combo-list button') + rule('.combo-head'), /opacity/);
});

test('the note under a slot is muted text on --entry, --weekend, --cell (conflict box) and --bg (#519)', () => {
  const rule = (selector) => (css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`)) || [])[1] || '';
  assert.match(rule('.day .slots .slot-note, .version .slot-note'), /color: var\(--muted\)/);
  for (const name of ['entry', 'weekend', 'cell', 'bg']) atLeast(`muted auf ${name}`, token('muted'), surfaces()[name], 4.5);
});

test('a sick day sits on its own surface; its label „krank“ uses the sick colour and reaches 4.5:1 there', () => {
  const rule = (selector) => (css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`)) || [])[1] || '';
  assert.match(rule('.day.sick'), /background: var\(--sick\)/);
  assert.match(rule('.day .sick-label'), /color: var\(--sick-text\)/);
  assert.doesNotMatch(rule('.day.sick') + rule('.day .sick-label'), /opacity/);
  atLeast('sick-text auf sick', token('sick-text'), token('sick'), 4.5);
  // `.day.sick` steht nach `.day.filled` und `.day.weekend`: Krankheit gewinnt die Farbe der Zeile (wie am Desktop)
  assert.ok(css.indexOf('.day.sick {') > css.indexOf('.day.filled {'));
  assert.ok(css.indexOf('.day.sick {') > css.indexOf('.day.weekend {'));
});

test('settings overview: symbol on its tile, the attention dots and the blue status line are readable', () => {
  atLeast('icon auf weekend (Kachel)', token('icon'), token('weekend'), 3);
  atLeast('warn-Punkt auf weekend', token('warn'), token('weekend'), 3);
  atLeast('info-Punkt auf weekend', token('info'), token('weekend'), 3);
  atLeast('info-Text auf cell', token('info'), token('cell'), 4.5);
});

test('the running line (ok green) is readable on every day surface', () => {
  for (const name of ['cell', 'cell-hover', 'weekend', 'entry', 'sick']) atLeast(`ok auf ${name}`, token('ok'), surfaces()[name], 4.5);
});
