// pwa/test/layout.test.js
// Das Layout der Web-App wird im Browser geprüft (Playwright gegen den Dev-Server, s. pwa/CLAUDE.md); Node hat
// kein DOM. Diese Zusicherungen halten am Quelltext fest, woran die gefundenen Fehler hingen: ein schwebender
// ×-Knopf im Slot, die zweispaltige Liste der Einstellungen, ein Fuß, der bei wenig Höhe aus dem Dialog fällt.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';

const css = readFileSync(new URL('../app.css', import.meta.url), 'utf8');
const views = readFileSync(new URL('../views.js', import.meta.url), 'utf8');
const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');

/** Der Rumpf der ersten Regel mit genau diesem Selektor, sonst Fehler (ein Test, der sein Ziel nicht mehr
 *  findet, ist rot). */
function rule(selector, source = css) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = new RegExp(`(?:^|\\n)\\s*${escaped}\\s*\\{([^}]*)\\}`).exec(source);
  assert.ok(match, `Regel nicht gefunden: ${selector}`);
  return match[1];
}

test('the remove button of a slot does not float: it would squeeze the time fields next to it', () => {
  assert.doesNotMatch(rule('.slot .remove'), /float/);
});

test('a slot with several rows has a header row that holds the label and the remove button', () => {
  const head = rule('.slot-head');
  assert.match(head, /display:\s*flex/);
  assert.match(head, /justify-content:\s*space-between/);
  assert.match(views, /class: 'slot-head'/);
});

test('the settings list stacks label above value on narrow screens', () => {
  const media = /@media \(max-width: (\d+)px\)\s*\{[^@]*?\.settings-dialog dl\s*\{[^}]*grid-template-columns:\s*1fr/.exec(css);
  assert.ok(media, 'keine einspaltige Liste für schmale Breiten');
  assert.ok(Number(media[1]) >= 400, 'die Grenze liegt unter den gängigen Handybreiten');
});

test('hints break long unbroken text such as an address instead of running out of the card', () => {
  assert.match(rule('.hint'), /overflow-wrap:\s*anywhere/);
});

test('only the footer buttons of a dialog stay in view when it scrolls (landscape phones)', () => {
  const footer = rule('dialog > .buttons, dialog > form > .buttons');
  assert.match(footer, /position:\s*sticky/);
  assert.match(footer, /bottom:/);
  assert.match(footer, /background:/);
});

test('button groups inside a panel (updates, connection, categories) do not stick: they would cover the text below', () => {
  // Der Fehler: `dialog .buttons` galt für jede Gruppe, auch die „Nach Updates suchen / Reparieren“ im Reiter
  // „Updates“; sie klebte am Rand und deckte den Hinweis darunter ab.
  assert.doesNotMatch(rule('dialog .buttons'), /position:\s*sticky/);
});

test('time inputs step in five minutes and snap on change', () => {
  assert.doesNotMatch(views, /type: 'time', step: 60/);
  assert.match(views, /TIME_STEP_MINUTES \* 60/);
  assert.match(views, /\? snapTime :/);
  assert.match(views, /onchange/);
});

test('the pause fields step in five minutes and snap on change like the desktop picker', () => {
  assert.match(views, /\? snapPause :/);
  assert.equal((views.match(/'Pause \(Min\)', \{[^}]*step: TIME_STEP_MINUTES/g) || []).length, 2);
});

test('the reservation pause field is the same field as the actual-time one, shown only with the flag', () => {
  // Ein Feld, eine Zeile: gleiche Breitenregeln, gleiche Rasterung; nur die Bedingung unterscheidet sich.
  assert.match(views, /const showPause = withPause \|\| pauseEnabled;/);
  assert.match(views, /showPause && field\(index, 'pause', 'Pause \(Min\)', \{ type: 'number', inputmode: 'numeric', min: 0, step: TIME_STEP_MINUTES \}\)/);
  assert.equal((views.match(/field\(index, 'pause'/g) || []).length, 1);
});

test('app.js hands pauseEnabled to the rows, the validation, the save and the editor', () => {
  assert.match(app, /reservationRows\(reservation, meta\.defaults, weekdayKey\(date\), \{ pauseEnabled \}\)/);
  assert.match(app, /validateReservationRows\(rows, \{ pauseEnabled \}\)/);
  assert.match(app, /reservationRowsToSlots\(rows, \{ pauseEnabled \}\)/);
  assert.match(app, /startWith,\s*pauseEnabled,/);
});

test('the calendar note sits only in the reservation tab and only with the flag', () => {
  assert.match(readFileSync(new URL('../messages.js', import.meta.url), 'utf8'), /RESERVATION_CALENDAR_NOTE = 'Falls dein Desktop mit dem Google-Kalender abgleicht: Der Termin zeigt die volle Zeitspanne, die Pause wird dort nicht abgezogen\.'/);
  assert.equal((views.match(/RESERVATION_CALENDAR_NOTE/g) || []).length, 2);     // Import + eine Verwendung
  assert.match(views, /!withPause && pauseEnabled && h\('p', \{ class: 'muted note' \}, 'ⓘ ', RESERVATION_CALENDAR_NOTE/);
  assert.match(views, /withPause: false, pauseEnabled/);
  assert.match(views, /categoryDisplay\(state\[index\], defaults, weekday, withPause\);/);   // Reservierungspause setzt kein `*`
});

test('on narrow phones the dialog buttons use less padding so Cancel and Save stay on one row', () => {
  assert.match(css, /@media \(max-width: 3\d\dpx\)\s*\{[^@]*?dialog \.buttons button\s*\{[^}]*padding/);
});

test('the page behind an open dialog does not scroll', () => {
  assert.match(css, /html:has\(dialog\[open\]\)\s*\{[^}]*overflow:\s*hidden/);
  assert.match(rule('dialog'), /overscroll-behavior:\s*contain/);
});

test('a day whose reservation is done shows no planned list', () => {
  assert.match(views, /day\.reservation\?\.slots\.length > 0/);
});

test('the privacy notice is linked from the pairing screen and the notifications, connection and about pages, opening safely in a new tab', () => {
  assert.match(views, /import \{ PRIVACY_URL \} from '\.\/relay-client\.js'/);
  assert.match(views, /const externalLink = \(href, label\) => h\('a', \{ href, target: '_blank', rel: 'noopener noreferrer' \}, label\);/);
  assert.match(views, /const privacyLink = \(label = 'Datenschutzhinweise'\) => externalLink\(PRIVACY_URL, label\);/);
  assert.match(readFileSync(new URL('../relay-client.js', import.meta.url), 'utf8'), /export const PRIVACY_URL = '\.\/datenschutz\.html';/);
  // Alle Stellen rufen den Helfer: der Koppel-Bildschirm und die Seiten der Einstellungen.
  const pair = /export function pairView[\s\S]*?\n\}\r?\n/.exec(views)[0];
  assert.match(pair, /privacyLink\(\)/);
  for (const name of ['pushPage', 'connectionPage', 'aboutPage']) {
    assert.match(new RegExp(`function ${name}[\\s\\S]*?\\n\\}\\r?\\n`).exec(views)[0], /privacyLink\(\)/, name);
  }
});

test('the about page links source, issues and contributing, opening in a new tab', () => {
  const about = /function aboutPage[\s\S]*?\n\}\r?\n/.exec(views)[0];
  for (const target of ['PROJECT_URL', 'ISSUES_URL', 'CONTRIBUTING_URL']) {
    assert.match(about, new RegExp(`externalLink\\(${target},`), target);
  }
  assert.match(rule('.project a'), /overflow-wrap:\s*anywhere/);   // die Adresse bricht bei 280 px um
});

test('links in the web app use the accent colour, not the browser default', () => {
  assert.match(css, /(?:^|\n)a\s*\{[^}]*color:\s*var\(--accent-text\)/);
});

test('a dismissible hint leaves room for its close button so the text never runs under it', () => {
  assert.match(rule('.hint.dismissible'), /padding-right:\s*52px/);          // Knopf 44 px + Rand
  assert.match(rule('.hint .dismiss'), /min-width:\s*var\(--tap\)/);
  assert.match(views, /hint\.dismissible && button\('✕'/);
  assert.match(views, /'aria-label': 'Hinweis schließen'/);
});

test('the “heute” label sits in the date column, not beside the weekday (the column is only 48 px wide)', () => {
  assert.match(views, /day\.isToday && h\('div', \{ class: 'tag' \}, 'heute'\)/);
  assert.match(css, /\.day \.tag \{[^}]*display: inline-block/);
  assert.match(css, /grid-template-columns: 48px 1fr auto/);
});

test('the editor rows that use display:flex still honour [hidden] (day total, net line)', () => {
  const css = readFileSync(new URL('../app.css', import.meta.url), 'utf8');
  assert.match(css, /\.daysum\[hidden\][^{]*\{ display: none; \}/);
  assert.match(css, /\.slot \.net\[hidden\]/);
});

test('the unsaved-categories bar sits above the list, carries the save button and honours [hidden]', () => {
  const panel = /function categoriesPanel[\s\S]*?\n\}\r?\n/.exec(views)[0];
  assert.match(panel, /h\('div', \{ class: 'dirty', role: 'status' \}, h\('span', \{\}, 'Änderungen nicht gespeichert'\), save\)/);
  assert.ok(panel.indexOf('dirtyBar,') < panel.indexOf('    list,'));
  assert.match(panel, /dirtyBar\.hidden = !\(model\.editable && dirty\(\)\)/);
  assert.match(css, /\.dirty\[hidden\] \{ display: none; \}/);                // display:flex überstimmt sonst `hidden`
});

test('buttons outside dialogs (pairing screen) keep a gap so Cancel and Pair do not read as one button', () => {
  assert.match(rule('main .buttons'), /gap:\s*8px/);
});

test('the push switch is a real checkbox with role switch, fixed size, and does not inherit the full-width input style', () => {
  assert.match(views, /type: 'checkbox', role: 'switch', class: 'switch-input'/);
  assert.match(rule('input.switch-input'), /width:\s*46px/);
  assert.match(rule('input.switch-input'), /appearance:\s*none/);
  assert.match(views, /h\('label', \{ class: 'switch', for: 'push-toggle' \}/);   // das Label macht die ganze Zeile antippbar
});

test('the storage notice never hands null to the native replaceChildren (it would print “null”)', () => {
  assert.match(views, /replaceChildren\(\.\.\.\[h\('div', \{\}, model\.text\)[^\]]*\]\.filter\(Boolean\)\)/);
});

test('on phones the settings dialog fills the screen with a header and a scrolling body; on wide screens it stays a dialog', () => {
  const media = /@media \(max-width: 600px\) \{([\s\S]*?)\n\}/.exec(css.slice(css.indexOf('Einstellungen auf dem Handy')));
  assert.ok(media, 'Media-Query für schmale Bildschirme fehlt');
  assert.match(media[1], /\.settings-dialog \{[^}]*width: 100vw[^}]*height: 100dvh/);
  assert.match(media[1], /\.settings-dialog > \.buttons \{ display: none; \}/);
  // Kopfzeile, scrollender Körper und Flex gelten auf allen Breiten (Übersicht und Seiten sind breit gleich groß).
  assert.match(css, /\.settings-dialog\[open\] \{ display: flex/);            // nur offen: `display` überstimmt sonst das Verborgene des geschlossenen Dialogs
  assert.doesNotMatch(media[1], /\.settings-dialog\[open\]/);
  assert.match(rule('.settings-body'), /overflow-y: auto/);
  assert.match(css, /\.settings-head \.back \{ display: none;/);               // breit: kein ‹ in der Übersicht
  assert.match(views, /h\('div', \{ class: 'settings-head' \}/);
  assert.match(views, /'aria-label': 'Zurück', 'data-focus': 'settings-back'/);
});

test('every dialog opens through openDialog, which ties it to the browser history (back gesture closes it) — except the lock', () => {
  // Drei Aufrufe von `showModal()`: `openDialog`, die Sperre und deren Wiederöffnen. Die Sperre darf nicht am Verlauf hängen,
  // sonst schlösse sie die Zurück-Geste.
  assert.equal((views.match(/\.showModal\(\)/g) || []).length, 3);
  assert.match(views, /dialogHistory\.attach\(dialog\);\s*\n\s*document\.body\.append\(dialog\);/);
  assert.match(views, /window\.addEventListener\('popstate', listener\)/);
});

test('the lock dialog stays out of the browser history and cannot be dismissed', () => {
  const source = /export function lockDialog[\s\S]*?\n}\n/.exec(views)?.[0];
  assert.ok(source, 'lockDialog fehlt');
  assert.doesNotMatch(source, /openDialog\(|dialogHistory|history\./);
  assert.match(source, /dialog\.addEventListener\('cancel', \(event\) => event\.preventDefault\(\)\)/);
  assert.match(source, /dialog\.addEventListener\('close', \(\) => \{ if \(handlers\.isLocked\(\)\) dialog\.showModal\(\); \}\)/);
});

test('the stylesheet closes every block: a missing brace would swallow the rest of the file into the last @media query', () => {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, '').replace(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g, '""');
  let depth = 0;
  for (const char of code) {
    if (char === '{') depth += 1;
    if (char === '}') depth -= 1;
    assert.ok(depth >= 0, 'eine schließende Klammer zu viel');
  }
  assert.equal(depth, 0, 'am Dateiende ist ein Block offen (alles dahinter gilt nur innerhalb von dessen @media)');
});

test('the hidden button groups of the lock section really disappear (display: flex would override `hidden`)', () => {
  assert.match(rule('.lock .buttons[hidden]'), /display:\s*none/);
  assert.match(rule('.lock-dialog .buttons[hidden]'), /display:\s*none/);
  assert.match(rule('.lock-dialog button[hidden]'), /display:\s*none/);
});

test('the lock dialog covers the whole screen on every width', () => {
  assert.match(rule('.lock-dialog'), /width:\s*100vw/);
  assert.match(rule('.lock-dialog'), /height:\s*100dvh/);
  assert.match(rule('.lock-dialog'), /border-radius:\s*0/);
  assert.match(rule('.lock-dialog[open]'), /display:\s*flex/);       // nur offen: `display` überstimmt sonst das Verborgene des geschlossenen Dialogs
});

// --- Einstellungen: Übersicht und Seiten (#577) ---------------------------------------------------------

const settingsSource = () => /export function settingsDialog[\s\S]*?\n\}\r?\n/.exec(views)[0];
const fn = (name) => new RegExp(`function ${name}[\\s\\S]*?\\n\\}\\r?\\n`).exec(views)?.[0] ?? assert.fail(`${name} fehlt`);

test('the connection page starts with the state card; technical details are folded away; unpairing comes last', () => {
  const page = fn('connectionPage');
  const card = page.indexOf('settingsCard(model.card)');
  assert.ok(card >= 0, 'Statuskarte fehlt');
  assert.ok(card < page.indexOf("h('details', { class: 'tech' }"));
  assert.ok(page.indexOf("h('details', { class: 'tech' }") < page.indexOf('unpairSection('));
  assert.match(page, /h\('summary', \{\}, 'Technische Details'\)/);
});

test('the lock holds the dialogs below it against the back gesture until it is unlocked (#693)', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(/export function lockDialog[\s\S]*?\n}\n/.exec(views)?.[0] ?? '', /closedby: 'none'/);
  assert.match(app, /\n {2}showLock\(\) \{\s*holdDialogs\(\);/);
  assert.match(/\n {2}afterUnlock\([\s\S]*?\n {2}\}\n/.exec(app)?.[0] ?? '', /releaseDialogs\(\);/);
});

test('every settings page opens through openDialog, starts on its own heading and has a back button on every width', () => {
  const page = fn('settingsPage');
  assert.match(page, /openDialog\(page\)/);
  assert.match(page, /id: `settings-page-title-\$\{id\}`/);
  assert.match(page, /tabindex: -1/);
  assert.match(css, /\.settings-page \.settings-head \.back \{ display: block; \}/);
  assert.match(css, /\.settings-page::backdrop \{ background: transparent; \}/);
});

test('a page with something unsaved asks before it goes back (categories, half-enabled lock)', () => {
  assert.match(fn('settingsPage'), /addEventListener\('cancel', \(event\) => \{\s*\n\s*if \(!guard\?\.dirty\(\)\) return;\s*\n\s*event\.preventDefault\(\);/);
  assert.match(views, /guard: \{ dirty, ask: \{ title: 'Änderungen verwerfen\?'/);
  assert.match(views, /guard: \{ dirty: lockPart\.pending, ask: \{ title: 'Sperre nicht eingeschaltet'/);
});

test('a second tap while a page loads opens nothing, and a failed load leaves the rows usable (Review Focus 2)', () => {
  const source = settingsSource();
  assert.match(source, /if \(opening\) return;/);
  assert.match(source, /finally \{ opening = false; \}/);
});

test('nothing opens over the lock or next to closed settings (Review Focus 4)', () => {
  assert.match(settingsSource(), /if \(!model \|\| !dialog\.open\) return;/);
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  const open = /async openSettings\(\) \{[\s\S]*?\n {2}\}\n/.exec(app)[0];
  assert.ok(open.indexOf('await this.settingsOverviewNow()') < open.indexOf('if (this.locked) return;'));
  assert.match(/async settingsPageModel\(id\) \{[\s\S]*?\n {2}\}\n/.exec(app)[0], /if \(this\.locked\) return null;/);
});

test('rebuilding after a page closed checks the dialog after the wait and keeps only the newest result', () => {
  assert.match(settingsSource(), /if \(!dialog\.open \|\| mine !== latest\) return;/);
});

test('the overview follows the push state while open and stops when closed', () => {
  const source = settingsSource();
  assert.match(source, /handlers\.watchPush\?\.\(/);
  assert.match(source, /dialog\.addEventListener\('close', \(\) => \{[^}]*stop/);
});

test('closeAll closes the pages from the top down before the overview', () => {
  assert.match(settingsSource(), /for \(const page of \[\.\.\.pages\]\.reverse\(\)\) page\.close\(\);\s*\n\s*dialog\.close\(\);/);
});

test('the overview rows carry symbol, status and the attention class; long values wrap (Review Focus 5)', () => {
  assert.match(settingsSource(), /symbol\(row\.symbol\)/);
  assert.match(settingsSource(), /'data-focus': `settings-row-\$\{row\.id\}`/);
  assert.match(settingsSource(), /autofocus/);
  assert.match(rule('.settings-row .status'), /overflow-wrap:\s*anywhere/);
  assert.match(rule('.tile.warn::after'), /background:\s*var\(--warn\)/);
  assert.match(rule('.tile.info::after'), /background:\s*var\(--info\)/);
});

test('the wide close button of the overview does not rely on the dialog padding', () => {
  assert.match(rule('.settings-dialog > .buttons'), /position:\s*static/);
  assert.match(rule('.category-edit-dialog'), /max-height:\s*90vh/);
});

// --- Übergänge (#461) ------------------------------------------------------------------------------------------

/** Alle Zeitangaben (ms) hinter `animation:`/`transition:` im Stylesheet. */
function motionDurations() {
  const found = [];
  for (const [, value] of css.matchAll(/(?:^|[;{\s])(?:animation|transition)\s*:\s*([^;}]+)/g)) {
    for (const [, number, unit] of value.matchAll(/(?<![\w.-])(\d*\.?\d+)(ms|s)\b/g)) found.push(Number(number) * (unit === 's' ? 1000 : 1));
  }
  return found;
}

test('every animation and transition is short: at most 200 ms (the app is used in passing)', () => {
  const durations = motionDurations();
  assert.ok(durations.length >= 4, 'es gibt Übergänge');
  assert.ok(durations.every((ms) => ms <= 200), `zu lang: ${durations.filter((ms) => ms > 200)}`);
});

test('keyframes move only transform and opacity (cheap on weak phones, no layout work)', () => {
  const blocks = [...css.matchAll(/@keyframes\s+([\w-]+)\s*\{((?:[^{}]*\{[^}]*\})*)\s*\}/g)];
  assert.ok(blocks.length >= 3, 'es gibt Keyframes');
  for (const [, name, body] of blocks) {
    const properties = [...body.matchAll(/([\w-]+)\s*:/g)].map((match) => match[1]);
    assert.ok(properties.every((property) => ['opacity', 'transform'].includes(property)), `${name}: ${properties}`);
  }
});

test('reduced motion switches all animations and transitions off', () => {
  const block = /@media \(prefers-reduced-motion: reduce\) \{([\s\S]*?)\n\}/.exec(css);
  assert.ok(block, 'Block für reduzierte Bewegung fehlt');
  assert.match(block[1], /animation:\s*none\s*!important/);
  assert.match(block[1], /transition:\s*none\s*!important/);
});

test('dialogs and their backdrop fade in; only the hints host animates new hints, not the week (it is rebuilt on every render)', () => {
  assert.match(css, /dialog\[open\] \{ animation: dialog-in/);
  assert.match(css, /dialog\[open\]::backdrop \{ animation: backdrop-in/);
  assert.match(css, /\.hints \.hint \{ animation: hint-in/);
  assert.doesNotMatch(css, /(?:^|\n)\.hint \{[^}]*animation/);
  assert.doesNotMatch(css, /\.week[^{]*\{[^}]*animation/);
});

test('a dialog footer with a delete button keeps Cancel and Save together: delete on the left, the pair wraps as one', () => {
  assert.match(rule('.buttons .destructive'), /margin-right:\s*auto/);
  assert.match(rule('.buttons .button-group'), /display:\s*flex/);
  // Der Tages-Editor und „Kategorie bearbeiten“ bauen ihre Fußzeile über denselben Helfer.
  assert.match(views, /function footerButtons\(destructive, cancel, primary\)/);
  assert.equal((views.match(/footerButtons\(/g) || []).length, 5);               // Definition + Editor, Kategorie, Check-out (2)
  assert.match(views, /footerButtons\(\s*clearButton,/);
  assert.match(views, /footerButtons\(\s*remove,/);
  assert.match(views, /button\('Tag leeren', \(\) => handlers\.clear\(active, dialog, otherTabWarning\(active, edited\)\), 'link destructive'\)/);
  assert.match(views, /'link destructive', \{ 'data-focus': 'category-remove' \}/);
});

// --- Antippen auf Touch-Geräten ---------------------------------------------------------------------------------

test('no native tap highlight: Android would flash the tapped day and leave it lingering over the opening dialog', () => {
  assert.match(rule(':root'), /-webkit-tap-highlight-color:\s*transparent/);
});

test('hover colours only apply where hovering exists; on touch a tap leaves :hover stuck on the element', () => {
  assert.doesNotMatch(css, /(?:^|\n)button:hover/);
  assert.doesNotMatch(css, /(?:^|\n)button\.primary:hover/);
  const block = /@media \(hover: hover\) \{([\s\S]*?)\n\}/.exec(css);
  assert.ok(block, 'Block für Geräte mit Hover fehlt');
  assert.match(block[1], /button:hover \{ background: var\(--cell-hover\); \}/);
  assert.match(block[1], /button\.primary:hover \{ background: var\(--accent-hover\); \}/);
});

// --- Einrichtungs-Screen (#496) ---------------------------------------------------------------------

test('the setup screen has no opacity: later steps stay readable, only their number turns grey', () => {
  const rules = [...css.matchAll(/(^|\n)(\.setup[^{]*)\{([^}]*)\}/g)];
  assert.ok(rules.length > 10, 'the setup rules exist');
  for (const [, , selector, body] of rules) assert.doesNotMatch(body, /opacity/, selector);
  assert.match(css, /\.setup-step\.later \.num \{ background: var\(--line\); \}/);
});

test('the privacy link of the setup screen is grey, so the main button is the only red target', () => {
  assert.match(css, /\.setup-foot a \{ color: var\(--muted\); \}/);
  assert.doesNotMatch(css, /\.setup[^{]*\{[^}]*color:\s*var\(--accent-text\)/);
});

test('the scrollbar gutter stays reserved, so the page does not jump sideways when content grows past the screen', () => {
  assert.match(rule('html'), /scrollbar-gutter:\s*stable/);
});

// --- Trennen (#499) ---------------------------------------------------------------------------------------

test('the unpair section is no main button: outlined in the accent, text in the text token, never filled', () => {
  const open = rule('.unpair button.unpair-open');
  assert.match(open, /border:\s*1px solid var\(--accent\)/);
  assert.match(open, /color:\s*var\(--accent-text\)/);
  assert.match(open, /background:\s*none/);
  assert.doesNotMatch(open, /opacity/);
});

test('the unpair rules use no opacity and hover only where there is a hover', () => {
  const rules = [...css.matchAll(/(^|\n)(\.unpair[^{]*)\{([^}]*)\}/g)];
  assert.ok(rules.length >= 4, 'the unpair rules exist');
  for (const [, , selector, body] of rules) assert.doesNotMatch(body, /opacity/, selector);
  assert.match(css, /@media \(hover: hover\) \{\n {2}\.unpair button\.unpair-open:hover/);
});

test('a green hint border exists for the all-synced summary of the unpair dialog', () => {
  assert.match(css, /\.hint\.ok \{ border-color: var\(--ok\); \}/);
});

test('the time row of a slot leaves horizontal drags to the shift gesture, but only while it is on', () => {
  // Ohne `pan-y` bricht der Browser einen waagerechten Zug nach wenigen Bewegungen ab (`pointercancel`, #500).
  assert.match(rule('.slot .row.shiftable, .slot .row.shiftable input'), /touch-action:\s*pan-y/);
  assert.doesNotMatch(rule('form .row'), /touch-action/);
});

test('slotSection binds the gesture through bindShiftGesture with SHIFT_HINT and shiftWindow', () => {
  // Der Editor verschiebt Start und Ende gemeinsam; Zug, Fenster-Listener und Klick-Sperre teilt er mit den Dialogen.
  const section = fn('slotSection');
  assert.match(section, /bindShiftGesture\(\{/);
  assert.match(section, /idleText: SHIFT_HINT\b/);
  assert.match(section, /stepMinutes: shiftStep\b/);
  assert.match(section, /shiftWindow\(row\.start, row\.end, 0, shiftStep\)/);
  assert.match(section, /shiftWindow\(origin\.start, origin\.end, steps, shiftStep\)/);
  // Ohne neuen Schritt wird nichts geschrieben und kein `onChange` gemeldet: nur ein neuer Schritt ist eine Eingabe.
  assert.match(section, /if \(next\.start === row\.start && next\.end === row\.end\) return next\.steps;/);
  // Die Pointer-Events des Zugs sammelt nur die Bindung (das `pointerdown` am Dokument gehört der Notizliste).
  assert.doesNotMatch(section, /line\.addEventListener|window\.(?:add|remove)EventListener|pointermove|pointerup|pointercancel/);
  assert.doesNotMatch(section, /mayStartShift|stepsForDistance|SHIFT_CLICK_GUARD_MS|SHIFT_LABEL_MS/);
  // Zeile und Hinweis bleiben, wie sie waren: Klasse und Hinweis nur bei eingeschalteter Geste.
  assert.match(section, /h\('div', \{ class: shiftStep > 0 \? 'row shiftable' : 'row' \}, startField, endField\)/);
  assert.match(section, /shiftStep > 0 && h\('div', \{ class: 'shift-hint', 'aria-hidden': 'true' \}, SHIFT_HINT\)/);
});

test('the click guard and the window pointerup/pointercancel live in bindShiftGesture', () => {
  const bind = fn('bindShiftGesture');
  assert.match(bind, /mayStartShift\(\{ pointerType: event\.pointerType, width: window\.innerWidth, startX: event\.clientX \}\)/);
  assert.match(bind, /const origin = begin\(\);\s*if \(origin === null\) return;/);
  // Am Fenster: verlässt der Finger den Bildschirm, kommt das Ende nicht mehr am Feld an.
  assert.match(bind, /window\.addEventListener\('pointerup', finish\);\s*window\.addEventListener\('pointercancel', finish\);/);
  assert.match(bind, /window\.removeEventListener\('pointerup', finish\);\s*window\.removeEventListener\('pointercancel', finish\);/);
  assert.match(bind, /if \(drag\.moved\) guardUntil = event\.timeStamp \+ SHIFT_CLICK_GUARD_MS;/);
  assert.match(bind, /line\.addEventListener\('click', \(event\) => \{\s*if \(event\.timeStamp < guardUntil\) \{ event\.stopPropagation\(\); event\.preventDefault\(\); \}\s*\}, true\);/);
  // Der Hinweis zeigt beim Ziehen die Verschiebung und kehrt danach zum Ruhetext des Aufrufers zurück.
  assert.match(bind, /if \(steps === null \|\| steps === drag\.steps\) return;/);
  assert.match(bind, /hint\.textContent = shiftLabel\(steps \* stepMinutes\);/);
  assert.match(bind, /hint\.textContent = idleText; hint\.classList\.remove\('live'\); \}, SHIFT_LABEL_MS\)/);
  // Die Bindung kennt weder Zeile noch Regel: die liefern `begin` und `apply`.
  assert.doesNotMatch(bind, /shiftWindow|shiftTime|SHIFT_HINT|refs|onChange|update\(\)/);
  // Nur sie hängt den Zug ans Fenster und setzt die Klick-Sperre.
  assert.equal(views.match(/window\.addEventListener\('pointer(?:up|cancel)'/g).length, 2);
  assert.equal(views.match(/SHIFT_CLICK_GUARD_MS/g).length, 2);           // Definition und Bindung
});

test('a single time field with the gesture allows vertical scrolling only', () => {
  // Wie die Zeile im Editor: ohne `pan-y` auf Feld und Eingabe bricht Chromium den waagerechten Zug ab (#500).
  assert.match(rule('.time-shift, .time-shift input'), /touch-action:\s*pan-y/);
  assert.match(views, /\bSHIFT_HINT_SINGLE = '↔ Ziehen verschiebt diese Zeit';/);
});

test('a slot box never grows wider than the dialog: a fieldset is at least as wide as its content by default', () => {
  // Bei 280 px ragte der Kasten 20 px über den Dialogrand: `min-inline-size: min-content` ist der Browser-Standard.
  assert.match(rule('.slot'), /min-width:\s*0/);
});

test('on very narrow screens the dialog gets its full width and the slot box gives room to the time fields', () => {
  // Nur `min-width: 0` drückte die Zeitfelder bei 280 px auf 87 px („08:0“). Der Browser-Standard deckelt
  // `<dialog>` schmaler als `width` verlangt; mit der vollen Breite und weniger Innenabstand bleiben 98 px.
  const narrow = /@media \(max-width: 340px\) \{([\s\S]*?)\n\}/.exec(css);
  assert.ok(narrow, 'Block für sehr schmale Bildschirme nicht gefunden');
  assert.match(rule('dialog', narrow[1]), /max-width:\s*calc\(100vw - 24px\)/);
  assert.match(rule('.slot', narrow[1]), /padding-left:\s*6px;\s*padding-right:\s*6px/);
});

test('time fields give up their native look: on iOS they otherwise ignore their width and overlap (#511)', () => {
  // Safari auf iOS zeichnet `<input type="time">` nativ mit eigener Mindestbreite; „von“ und „bis“ schoben sich
  // in der zweispaltigen Slot-Zeile ineinander. Auf dem Gerät gemessen: nur `appearance: none` behebt es.
  const body = rule('input[type="time"]');
  assert.match(body, /-webkit-appearance:\s*none/);
  assert.match(body, /(?<!-)appearance:\s*none/);
});

// --- Notiz am Slot (#519) ---------------------------------------------------------------------------

test('the note field is one frame like the other fields, holding the input and the ▾ button', () => {
  const combo = rule('.combo');
  assert.match(combo, /border:\s*1px solid var\(--line\)/);
  assert.match(combo, /border-radius:\s*8px/);
  assert.match(combo, /background:\s*var\(--cell\)/);
  assert.match(rule('.combo-field'), /display:\s*flex/);
  // Das Feld darf schrumpfen, der Knopf nicht: bei 280 px bliebe sonst kein Platz für ▾.
  assert.match(rule('.combo-field input'), /min-width:\s*0/);
  assert.match(rule('.combo-toggle'), /flex:\s*none/);
  assert.match(rule('.combo-toggle'), /min-width:\s*var\(--tap\)/);
});

test('the list of previous notes sits in the flow, scrolls inside after about five entries and has no fixed width', () => {
  const list = rule('.combo-list');
  assert.match(list, /max-height:/);
  assert.match(list, /overflow-y:\s*auto/);
  assert.doesNotMatch(list, /(?<![-\w])width:\s*\d+px/);
  assert.doesNotMatch(list, /position:\s*(absolute|fixed)/);   // kein schwebendes Popup: im <dialog> und auf iOS unzuverlässig
  const entry = rule('.combo-list button');
  assert.match(entry, /min-height:\s*var\(--tap\)/);
  assert.match(entry, /text-overflow:\s*ellipsis/);
  assert.match(entry, /white-space:\s*nowrap/);
});

test('the note field is a combobox with a list below it, without maxlength (the check reports the limit)', () => {
  const field = /const noteField = [\s\S]*?\n {2}\};\n/.exec(views);
  assert.ok(field, 'noteField nicht gefunden');
  assert.doesNotMatch(field[0], /maxlength/);
  assert.match(views, /role: 'combobox'/);
  assert.match(views, /'aria-expanded'/);
  assert.match(views, /'aria-controls'/);
  assert.match(views, /autocomplete: 'off'/);
  assert.match(views, /placeholder: 'optional'/);
  assert.match(views, /'aria-label': 'Bisherige Notizen zeigen'/);
  // Der Name folgt dem Zustand: offen blendet derselbe Knopf die Liste aus.
  assert.match(views, /toggle\.setAttribute\('aria-label', open \? 'Bisherige Notizen ausblenden' : 'Bisherige Notizen zeigen'\)/);
  assert.match(views, /role: 'listbox'/);
});

test('the opened note list scrolls into view above the sticky footer of the dialog, without smooth scrolling', () => {
  // Bei 320×568 lagen sonst 14 px der Liste im sichtbaren Bereich; die Fußknöpfe kleben unten und deckten den Rest.
  const field = /const noteField = [\s\S]*?\n {2}\};\n/.exec(views)[0];
  assert.match(field, /setOpen\(true\);\s*revealList\(\);/);
  assert.match(field, /list\.scrollIntoView\(\{ block: 'nearest' \}\)/);
  assert.doesNotMatch(field, /behavior: 'smooth'/);
  assert.match(field, /closest\('dialog'\)\?\.querySelector\(':scope > \.buttons, :scope > form > \.buttons'\)/);
  assert.match(field, /list\.style\.setProperty\('--footer-height', `\$\{footer \? footer\.offsetHeight : 0\}px`\)/);
  assert.match(rule('.combo-list'), /scroll-margin-bottom:\s*var\(--footer-height, 0px\)/);
});

test('an open note list removes its outside listener when the rows are rebuilt or the field left the page', () => {
  const field = /const noteField = [\s\S]*?\n {2}\};\n/.exec(views)[0];
  assert.match(field, /if \(!combo\.isConnected\) \{ closeList\(\); return; \}/);
  assert.match(field, /if \(open\) openLists\.add\(closeList\); else openLists\.delete\(closeList\);/);
  assert.match(views, /const build = \(\) => \{\n {4}for \(const close of \[\.\.\.openLists\]\) close\(\);/);
});

test('Escape inside the open note list closes the list, not the editor', () => {
  // Chromium vergibt für Escape sonst `cancel` an den Dialog; die Taste selbst abfangen, solange die Liste offen ist.
  assert.match(views, /event\.key === 'Escape' && isOpen\(\)\) \{ event\.preventDefault\(\); event\.stopPropagation\(\); focusInput\(\); closeList\(\);/);
});

test('app.js shows the note field only with slot_notes and saves through daySave with the stored day', () => {
  assert.match(app, /const notes = Boolean\(meta\.slot_notes\)/);
  assert.match(app, /validateRows\(rows, \{ notes \}\)/);
  assert.match(app, /daySave\(rows, current, \{ notes \}\)/);
  assert.match(app, /saveDay\(date, slots, \{ notesKnown \}\)/);
  assert.doesNotMatch(app, /saveDay\(date, rowsToSlots\(/);
  // Der einzige Ort, der Ist-Zeiten speichert: ein zweiter müsste die Notizen genauso weiterreichen.
  assert.equal((app.match(/\.saveDay\(/g) || []).length, 1);
});

test('the note of a slot is a muted single line that is cut off with an ellipsis, in the week list and the conflict box (#519)', () => {
  assert.match(css, /\.day \.slots \.slot-note, \.version \.slot-note \{[^}]*margin: 0[^}]*display: block[^}]*overflow: hidden[^}]*text-overflow: ellipsis[^}]*white-space: nowrap[^}]*\}/);
  assert.match(css, /\.day \.content \{[^}]*min-width: 0/);
  assert.match(views, /h\('li', \{\}, text, note && h\('span', \{ class: 'slot-note' \}, note\)\)/);
});

test('the app wires the note display: week model option, settings section only with slot_notes, stored via setMeta (#519)', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(app, /noteDisplay: meta\.note_display/);
  assert.match(app, /notes: meta\.slot_notes \? \{ display: normalizeNoteDisplay\(meta\.note_display\), options: NOTE_DISPLAY_OPTIONS \} : null/);
  assert.match(app, /setNoteDisplay: async[\s\S]*?this\.store\.setMeta\(\{ note_display: display \}\);\s*this\.render\(\);/);   // die Woche folgt sofort
});

// --- Krankheitstage ----------------------------------------------------------------------------------

test('a checkbox row that is hidden really disappears (label.check is display: flex)', () => {
  assert.match(rule('label.check[hidden]'), /display: none/);
});

test('the week row shows a sick day with its label, the hours from the model and its flags', () => {
  assert.match(views, /day\.sick && 'sick'/);
  assert.match(views, /day\.sick && h\('div', \{ class: 'sick-line' \}, h\('span', \{ class: 'sick-label' \}, day\.sick\.label\)\)/);
  assert.match(views, /day\.sick\?\.dirty && h\('span', \{ class: 'mark-dirty', title: 'Krankheit nicht übertragen' \}/);
  assert.match(views, /day\.sick\?\.error && h\('span', \{ class: 'err' \}, day\.sick\.error\)/);
});

test('the editor offers „Krank melden“ only when told so and removes the sickness from the lock hint', () => {
  assert.match(views, /reportSick && button\('Krank melden', \(\) => handlers\.reportSick\(dialog\)/);
  // Unter beiden Reitern: an Tagen nach heute öffnet der Editor bei der Reservierung.
  assert.doesNotMatch(views, /sickButton\.hidden/);
  assert.match(views, /l\.action === 'remove-sick' && button\(l\.buttonText, \(\) => handlers\.removeSick\(dialog\), 'remove-sick'/);
  // Auf der Hinweiskarte (--cell) braucht der Knopf einen Rahmen, sonst läse er sich als Text.
  assert.match(rule('.hint button.remove-sick'), /border: 1px solid var\(--line\)/);
});

test('app.js wires sick days: week model only with the capability, report and removal through the store', () => {
  assert.match(app, /sickDays: meta\.sick, sickEnabled: meta\.sick_capable/);
  assert.match(app, /reportSick: canReportSick\(\{ date, today, meta \}\)/);
  assert.match(app, /await this\.store\.markSick\(date, to\)/);
  assert.match(app, /for \(const day of current\.reservations\.dates\)[\s\S]*?await this\.store\.clearReservation\(day\)/);
  assert.match(app, /confirmDialog\(\{ title: 'Krankheit entfernen\?', text: sickRemovalText\(block\)[\s\S]*?await this\.store\.clearSick\(block\.dates\)/);
  // Nach dem Melden und Entfernen läuft ein Abgleich, wie nach dem Speichern eines Tages.
  const sickCode = /\n {2}reportSick\(date, editor\) \{[\s\S]*?\n {2}\}\n[\s\S]*?\n {2}removeSick\(date, editor\) \{[\s\S]*?\n {2}\}\n/.exec(app)?.[0];
  assert.ok(sickCode, 'reportSick/removeSick fehlen');
  assert.equal((sickCode.match(/this\.scheduleSyncAfterSave\(\)/g) || []).length, 2);
  // Krankheitstage gehen nie ins Debug-Protokoll: weder Daten noch Minuten.
  assert.doesNotMatch(sickCode, /logFailure|debugLog|console\./);
  // Das Modell (welche Reservierungen gelöscht werden) entsteht VOR `markSick`: danach sind die Tage krank, das
  // Häkchen böte keine mehr an und löschte still nichts.
  const model = sickCode.indexOf('const current = modelFor(to);');
  const mark = sickCode.indexOf('await this.store.markSick(date, to)');
  assert.ok(model > 0 && mark > model, 'modelFor(to) muss vor markSick stehen');
  assert.match(sickCode, /return sickSaveResult\(\{ markError: error \}\)/);
  assert.match(sickCode, /return sickSaveResult\(\{ reservationError: failed \}\)/);
});

test('app.js opens a future sick day on the actual time and re-checks the lock when saving work time', () => {
  // „Krankheit entfernen“ steht nur unter der Arbeitszeit; welcher Reiter vorn ist, entscheidet `editorStartTab`.
  assert.match(app, /const startWith = editorStartTab\(\{ date, today, reservationOn, lock \}\);/);
  // Ein Abgleich bei offenem Editor kann den Tag krank gemacht haben: die Sperre vom Öffnen genügt beim Speichern nicht.
  const save = /\n {6}save: async \(kind, rows\) => \{[\s\S]*?\n {6}\},\n {6}clear:/.exec(app)?.[0];
  assert.ok(save, 'save-Handler des Tages-Editors fehlt');
  assert.match(save, /const current = this\.store\.getDay\(date\);\s*const currentLock = editLock\(\{ date, today: localIsoDate\(new Date\(\)\), meta: this\.store\.getMeta\(\),\s*hasRecord: Boolean\(current\) \}\);\s*if \(currentLock\) return currentLock\.text;/);
  assert.doesNotMatch(save, /if \(lock\) return lock\.text;/);
});

test('after a partial failure the sick dialog only closes: no second report, the message stays', () => {
  const dialog = /export function sickDialog[\s\S]*?\n}\n/.exec(views)?.[0];
  assert.ok(dialog, 'sickDialog fehlt');
  assert.match(dialog, /if \(result\.final\) \{[\s\S]*?save\.disabled = true;[\s\S]*?save\.hidden = true;[\s\S]*?cancel\.textContent = 'Schließen';[\s\S]*?message\.textContent = result\.message;/);
  assert.match(dialog, /if \(finished\) return;/);                        // auch Enter im Feld meldet nicht erneut
});

test('on a sick day the reservation tab is locked in the editor and re-checked when saving', () => {
  assert.match(views, /reservationLock = null/);
  assert.match(views, /save\.disabled = Boolean\(active === 'work' \? lock : reservationLock\)/);
  assert.match(views, /res\.element\.inert = Boolean\(reservationLock\)/);
  assert.match(views, /resHint\.hidden = kind !== 'reservation'/);
  assert.match(app, /reservationLock: reservationLock\(\{ date, meta \}\)/);
  const save = /\n {6}save: async \(kind, rows\) => \{[\s\S]*?\n {6}\},\n {6}clear:/.exec(app)?.[0];
  assert.ok(save);
  assert.match(save, /const resLock = reservationLock\(\{ date, meta: this\.store\.getMeta\(\) \}\);\s*if \(resLock\) return resLock\.text;/);
});

test('the week shows sick hours as an own line under the worked time, only when there are any', () => {
  assert.match(views, /model\.sickMinutes > 0 && h\('div', \{ class: 'total sick' \},\s*h\('span', \{\}, 'Krankheit'\), h\('span', \{\}, model\.sickLabel\)\)/);
  const total = views.indexOf("'Woche gesamt'");
  const sick = views.indexOf("'Krankheit'), h('span', {}, model.sickLabel)");
  assert.ok(total > 0 && sick > total);
  assert.match(css, /\.total\.pending, \.total\.sick \{/);
});

test('after a page closes, focus goes to the page still above the overview, else to the overview', () => {
  const settings = settingsSource();
  assert.match(settings, /focusByKey\(pages\.length === 0 \? body : pages\.at\(-1\), focusLater\)/);
});

test('dayRow draws day.running and ACTION_LABELS knows checkout', () => {
  const row = fn('dayRow');
  assert.match(row, /day\.running && h\('div', \{ class: 'running-line' \}, day\.running\.text\)/);
  assert.match(row, /day\.running \? `, \$\{day\.running\.text\}`/, 'das aria-label nennt den Lauf');
  assert.match(views, /ACTION_LABELS = \{[^}]*checkout: 'Check-out'/);
});

test('the running hint stays visible under a lock, the planned section does not', () => {
  const parts = fn('checkinParts');
  assert.match(parts, /const planned = !lock && /);
  assert.doesNotMatch(parts.slice(parts.indexOf('const running'), parts.indexOf('const planned')), /lock/);
  assert.match(parts, /erst Check-out/);
  const dialog = fn('editorDialog');
  assert.match(dialog, /runningHint\.hidden = kind !== 'work'/);
  assert.match(dialog, /plannedSection\.hidden = kind !== 'work'/);
});

test('editorDialog has no cancel guard; it only exposes isDirty', () => {
  const dialog = fn('editorDialog');
  assert.match(dialog, /dialog\.isDirty = \(\) => edited\.work \|\| edited\.reservation/);
  assert.match(dialog, /button\('Abbrechen', \(\) => dialog\.close\(\)\)/);
  assert.doesNotMatch(dialog, /addEventListener\('cancel'|oncancel/);
});

test('new flex rows honour [hidden]', () => {
  assert.match(css, /\.checkin-row\[hidden\][^{]*\{\s*display:\s*none/);
  assert.match(css, /\.checkin-planned\[hidden\][^{]*\{\s*display:\s*none/);
  assert.match(css, /\.running-hint\[hidden\][^{]*\{\s*display:\s*none/);
});

test('the editor keeps its shift gesture bound', () => {
  assert.ok(views.includes('if (shiftHint) watchShift(row, index, timeRow, shiftHint);'));
});

// --- Check-in-Rückfrage und Check-out-Dialog ---------------------------------------------------------------

test('checkinDialog and checkoutDialog open through openDialog and add no showModal of their own', () => {
  for (const name of ['checkinDialog', 'checkoutDialog']) {
    const source = fn(name);
    assert.match(source, /openDialog\(dialog\);/, `${name} öffnet nicht über openDialog`);
    assert.doesNotMatch(source, /showModal/);
  }
  assert.match(views, /export function checkinDialog\(model, \{/);
  assert.match(views, /export function checkoutDialog\(model, \{/);
  assert.equal((views.match(/\.showModal\(\)/g) || []).length, 3);
});

test('the dialogs use their own element ids, none of them the id of another dialog', () => {
  const source = fn('checkinDialog') + fn('checkoutDialog');
  assert.match(source, /'checkin-title'/);
  assert.match(source, /'checkout-title'/);
  assert.doesNotMatch(source, /'confirm-title'|'category-title'|'sick-title'/);
});

test('the check-out dialog binds one gesture per time field with the single hint, each with its own hint element', () => {
  const field = fn('shiftTimeField');
  assert.match(field, /bindShiftGesture\(\{/);
  assert.match(field, /idleText: SHIFT_HINT_SINGLE/);
  assert.match(field, /shiftTime\(/);
  assert.match(field, /class: stepMinutes > 0 \? 'time-shift' : ''/);                  // die Geste nur mit Schrittweite
  assert.match(field, /h\('div', \{ class: 'shift-hint', 'aria-hidden': 'true' \}/);   // je Feld ein eigener Hinweis: kein gemeinsamer Timer
  assert.match(field, /if \(next\.time === input\.value\) return next\.steps;/);       // apply läuft bei jeder Bewegung
  assert.equal((fn('checkoutDialog').match(/shiftTimeField\(\{/g) || []).length, 2);   // Start und Ende
  assert.match(fn('checkinDialog'), /shiftTimeField\(\{/);
});

test('the check-out dialog checks its fields like the editor and asks before discarding', () => {
  const out = fn('checkoutDialog');
  assert.match(out, /rowProblems\(/);
  assert.match(out, /footerButtons\(\s*discard,\s*button\('Abbrechen'/);
  assert.match(out, /'Check-in verwerfen'/);
  assert.match(out, /confirmDialog\(\{ title: 'Check-in verwerfen\?'/);
  assert.match(out, /'Speichern'/);
});

test('a locked check-out offers the reason, discarding and a plain way out, nothing to save', () => {
  const out = fn('checkoutDialog');
  const locked = /if \(model\.lock\) \{([\s\S]*?)\n {2}\}\n/.exec(out)?.[1] ?? assert.fail('Sperrzweig fehlt');
  assert.match(locked, /model\.lock\.text/);
  assert.match(locked, /message/);                                     // ein gescheitertes Verwerfen steht auch hier
  // „Abbrechen“ schließt nur: ohne ihn bliebe in einer installierten Web-App ohne Zurück-Geste nur das Verwerfen.
  // Dieselbe Fußzeile wie ohne Sperre, das Verwerfen links, „Abbrechen“ rechts.
  assert.match(locked, /footerButtons\(\s*discard,\s*button\('Abbrechen', \(\) => \{ dialog\.close\(\); cancel\(\); \}\)\)/);
  assert.doesNotMatch(locked, /Speichern|shiftTimeField|type: 'submit'/);
});

test('discarding waits for the result: a failure stays in the open dialog, the shift keeps running', () => {
  const out = fn('checkoutDialog');
  assert.match(out, /async \(\) => \{\s*const failure = await discardShift\(\);\s*if \(failure\) message\.textContent = failure; else dialog\.close\(\);\s*\}/);
  assert.ok(out.indexOf("id: 'checkout-message'") < out.indexOf('if (model.lock)'), 'die Meldung entsteht vor dem Sperrzweig');
});

test('the hint line of the dialogs is muted text and its live value normal text', () => {
  assert.match(rule('.slot .shift-hint, .time-shift .shift-hint'), /color: var\(--muted\)/);
  assert.match(rule('.slot .shift-hint.live, .time-shift .shift-hint.live'), /color: var\(--text\)/);
});

test('the check-in page opens through openDialog like every settings page', () => {
  assert.match(views, /const PAGES = \{[^}]*checkin: checkinPage/);
  const page = fn('checkinPage');
  assert.match(page, /settingsPage\(\{ id: 'checkin', title: PAGE_TITLES\.checkin/);
  assert.doesNotMatch(page, /showModal/);
  assert.match(page, /role: 'switch'/);
  assert.match(page, /ctx\.open\('push'/);
  // Ohne Hauptschalter sind Erinnerungen und Kategorien ausgegraut.
  assert.match(page, /control\.disabled = !model\.enabled/);
});

test('the check-in page follows the saved state and never leaves a control disabled', () => {
  const page = fn('checkinPage');
  // Der Hinweis ist immer gebaut und folgt dem Modell über `hidden`.
  assert.doesNotMatch(page, /model\.needsPush &&/);
  assert.match(page, /push\.hidden = !model\.needsPush/);
  // Jede Änderung: sperren, speichern, im `finally` aus dem (neuen oder vorigen) Modell zeichnen und entsperren.
  assert.match(page, /control\.disabled = true;\s*try \{\s*model = await save\(\);[\s\S]*?\} catch \(error\) \{[\s\S]*?\} finally \{\s*sync\(\);/);
  assert.match(page, /main\.disabled = false;/);
  for (const handler of ['setCheckinEnabled', 'setCheckinOffset', 'setCheckinCategory']) assert.match(page, new RegExp(`handlers\\.${handler}\\(`));
});

test('the drag sentence of the controls page mentions check-in only with the flag', () => {
  assert.match(fn('shiftSection'), /checkin \? ' Beim Check-in und Check-out verschiebt der Zug nur die berührte Zeit\.' : ''/);
});

test('the unpair dialog shows the running shift text', () => {
  assert.match(fn('unpairDialog'), /model\.runningText/);
});

test('the web app addresses the user with „du“, never with the formal „Sie“', () => {
  // Wurzel-`CLAUDE.md`, „Ansprache“. Gesucht werden die eindeutigen Formen in den Zeichenketten aller
  // Laufzeitdateien; „Sie“ am Satzanfang kann „sie“ (die Daten) meinen.
  const formal = /\b(Ihre|Ihren|Ihrem|Ihrer|Ihnen)\b|\b(solange|wenn|bitte|Bitte|Nutzen|Wählen|Tippen) Sie\b/;
  const dir = new URL('../', import.meta.url);
  const files = readdirSync(dir).filter((name) => /\.(js|html)$/.test(name));
  assert.ok(files.includes('messages.js') && files.includes('views.js'));
  for (const file of files) {
    const source = readFileSync(new URL(file, dir), 'utf8');
    const strings = source.match(/'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`|>[^<>]+</g) ?? [];
    for (const text of strings) assert.doesNotMatch(text, formal, `${file}: ${text.slice(0, 80)}`);
  }
});
