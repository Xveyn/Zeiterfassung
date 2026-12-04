// pwa/test/symbols.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SYMBOLS } from '../symbols.js';
import { SETTINGS_ROWS } from '../settings-overview.js';

test('there is one symbol per settings row, built only from path, rect and circle', () => {
  assert.deepEqual(Object.keys(SYMBOLS).sort(), ['bell', 'checkin', 'devices', 'info', 'lock', 'sliders', 'tag']);
  for (const [name, parts] of Object.entries(SYMBOLS)) {
    assert.ok(parts.length > 0, name);
    for (const [tag, attrs] of parts) {
      assert.ok(['path', 'rect', 'circle'].includes(tag), `${name}: ${tag}`);
      for (const key of Object.keys(attrs)) assert.ok(['d', 'x', 'y', 'width', 'height', 'rx', 'cx', 'cy', 'r'].includes(key), `${name}: ${key}`);
    }
  }
});

test('every settings row names an existing symbol', () => {
  for (const row of SETTINGS_ROWS) assert.ok(SYMBOLS[row.symbol], row.id);
});

test('symbols are built with createElementNS and hidden from screen readers', () => {
  const source = readFileSync(new URL('../symbols.js', import.meta.url), 'utf8');
  assert.match(source, /createElementNS\(SVG_NS/);
  assert.match(source, /'aria-hidden', 'true'/);
});
