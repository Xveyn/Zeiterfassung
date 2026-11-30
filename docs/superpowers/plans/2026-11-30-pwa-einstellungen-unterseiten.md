# Web-App: Einstellungen als Liste mit Unterseiten — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die vier Reiter der PWA-Einstellungen werden eine Übersicht in zwei Gruppen mit sechs Unterseiten (plus Debug als dritte Ebene); jede Zeile zeigt ihren Zustand, Hinweise markieren die Zeile.

**Architecture:** Ein reines Modell (`settings-overview.js`) rechnet Statuskarte und Zeilen. `views.js` baut die Übersicht als `settingsDialog` und jede Unterseite als eigenen Dialog über `openDialog` (Verlauf, Zurück-Geste); die bisherigen Abschnitte ziehen in ihre Unterseite. `app.js` liefert Übersicht und Seitenmodelle frisch beim Öffnen.

**Tech Stack:** Reines JavaScript (ES-Module, kein Build), `node --test`, Playwright gegen `scripts/pwa_devserver.py`; Desktop-Seite Python 3.12/pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-pwa-einstellungen-navigation-design.md` (Issue #577, Branch `feat/pwa-einstellungen-unterseiten`)

## Global Constraints

- Nur `createElement`/`createElementNS` und Textknoten; kein `innerHTML`/`outerHTML`/`insertAdjacentHTML` (`test/shell.test.js`).
- Jede neue Laufzeitdatei unter `pwa/` steht in `PRECACHE` (`pwa/sw-core.js`), sonst wird `test/shell.test.js` rot.
- Farben nur über Tokens in `:root` von `app.css`; Text ≥ 4,5:1, Grafik/Rahmen ≥ 3:1 (`test/contrast.test.js`). Rot (`--accent`, `--accent-text`) nie für Symbole oder Zustände.
- Übergänge ≤ 200 ms, nur `transform`/`opacity`; keine Seitwärts-Animation der Unterseiten.
- Breiten 280–1024 px und 667 × 375; bis 600 px füllen Übersicht und Unterseiten den Schirm.
- Kein geändertes Verhalten einer Einstellung, kein Vertrag mit dem Desktop berührt, `PROTOCOL` bleibt 2.
- **Sperre:** Wer nach einem `await` einen Dialog öffnet, prüft danach `this.locked` (`pwa/CLAUDE.md`, „App-Sperre“).
- Texte deutsch; Kommentare sagen das Warum, nicht die Geschichte (Root-`CLAUDE.md`, „Kommentare und Docstrings“).
- Hover-Regeln nur in `@media (hover: hover)`; `hidden` an Elementen mit `display: flex` braucht eine eigene `[hidden]`-Regel.
- Die allgemeinen Regeln `.tabs`/`.tabs button` in `app.css` gehören dem Tages-Editor und bleiben (`test/shell.test.js`).
- **Prüfbefehle:** `cd pwa && node --test`; `cd pwa && npm run typecheck`; Link-Check `cd pwa && node --input-type=module -e "await import('./views.js'); await import('./settings-overview.js'); await import('./symbols.js')"` (fängt stehengebliebene Importe; `app.js` lässt sich in Node nicht laden, ein fehlender Import dort fällt beim Rauchtest im Browser sofort auf); biome nach dem Commit auf einem sauberen Export: `tmp=$(mktemp -d) && git archive HEAD biome.json pwa relay tests | tar -x -C "$tmp" && (cd "$tmp" && biome lint --error-on-warnings)` (`noUnusedImports`, `noFloatingPromises`: nicht abgewartete Versprechen bekommen `void`); Desktop `.venv/bin/python -m pytest -q`, `ruff check .`, `uvx --quiet pyright@1.1.411 --pythonpath .venv/bin/python` (5 bekannte `websockets`-Importfehler der lokalen Umgebung sind kein Befund).

## Review Focus

1. **Zwei gestapelte Dialoge schließen zugleich** („Neu koppeln“, „Trennen“, „Auf 90 Tage zurücksetzen“ aus „Verbindung“): danach entspricht `history.state` dem Stand vor dem Öffnen, die nächste Zurück-Geste schließt den Folgedialog. In Chromium gemessen (Review), Prüfung im Browser in Task 4, Schritt 3.
2. **Doppeltipp auf eine Zeile** öffnet genau eine Unterseite; ein Fehler beim Laden lässt die Zeilen bedienbar. Test in Task 3.
3. **Fremde oder fehlende Meta** (kein Desktopname, `categories` kein Array, unbekannter Update- oder Push-Zustand, `persistent === null`, fremde Schrittweite): die Übersicht entsteht ohne Ausnahme. Test in Task 1.
4. **Sperre oder Schließen während eines Ladens** (Übersicht oder Seite lädt, die App wird gesperrt oder die Übersicht per Zurück-Geste geschlossen): es öffnet sich nichts über der Sperre oder neben geschlossenen Einstellungen. Test in Task 3.
5. **Lange Werte bei 280 px** (Desktopname mit 60 Zeichen, Kennung `123/1.30.0 (abcdef1)`): die Zustandszeile bricht um. Test in Task 3, Sichtprüfung in Task 4.

---

### Task 1: Modell der Übersicht

**Files:**
- Create: `pwa/settings-overview.js`
- Modify: `pwa/view-model.js` (`pushModel`, ab Z. 876)
- Modify: `pwa/sw-core.js` (`PRECACHE`)
- Test: `pwa/test/settings-overview.test.js` (neu), `pwa/test/view-model.test.js` (Push-Tests ab Z. 726)

**Interfaces:**
- Consumes: `connectionSummary`, `NOTE_DISPLAY_OPTIONS` (view-model.js), `normalizeShiftStep` (shift-policy.js).
- Produces:
  - `SETTINGS_ROWS: Array<{ id, title, symbol, group }>` in dieser Reihenfolge:
    `push`/„Benachrichtigungen“/`bell`/`device`, `controls`/„Bedienung“/`sliders`/`device`,
    `security`/„Sicherheit & Speicher“/`lock`/`device`, `categories`/„Kategorien“/`tag`/`desktop`,
    `connection`/„Verbindung“/`devices`/`desktop`, `about`/„Über die App“/`info`/`desktop`.
  - `SETTINGS_GROUPS = { device: 'Dieses Handy', desktop: 'Mit dem Desktop' }`
  - `PAGE_TITLES: Record<string, string>` = Titel der sechs Zeilen plus `debug: 'Debug-Protokoll'`.
  - `settingsCard(card) → { pill, kind, name, detail }` — Statuskarte für Übersicht **und** Seite „Verbindung“, über `connectionSummary`; `online && failed` ersetzt `pill`/`kind` durch „Abgleich fehlgeschlagen“/`warn`.
  - `settingsOverview(input) → { card, groups: Array<{ label, rows: Array<{ id, title, symbol, status, attention }> }> }`
    mit `input = { card, push, controls, security, categories, connection, about }`, jedes Teilobjekt optional:
    `card: { online, failed, desktopName, lastSyncAt, tokenUntil, timeZone, now }`,
    `push: { state, lastError, desktopReady }`, `controls: { notes: 'line'|'inline'|null, shiftStep }`,
    `security: { lockAvailable, lockOn, persistent }`, `categories: { count, writable, error }`,
    `connection: { desktopName, transport, outdated }`, `about: { build, updateState, updateReady }`.
    `attention` ist `'warn'`, `'info'` oder `null`.
  - `pushModel(...)` liefert zusätzlich `hint: string`; `text` enthält den Satz „Der Desktop sendet noch keine …“ nicht mehr.

- [ ] **Step 1: Write the failing tests** in `pwa/test/settings-overview.test.js`

```js
const row = (overview, id) => overview.groups.flatMap((g) => g.rows).find((r) => r.id === id);
const pair = (r) => [r.status, r.attention];

test('the overview has two groups with the six rows in order', () => {
  const o = settingsOverview({});
  assert.deepEqual(o.groups.map((g) => g.label), ['Dieses Handy', 'Mit dem Desktop']);
  assert.deepEqual(o.groups.map((g) => g.rows.map((r) => r.id)), [['push', 'controls', 'security'], ['categories', 'connection', 'about']]);
});

test('push row: state words, and what needs attention is yellow', () => {
  const s = (push) => row(settingsOverview({ push }), 'push');
  assert.deepEqual(pair(s({ state: 'on', desktopReady: true })), ['An', null]);
  assert.equal(s({ state: 'off' }).status, 'Aus');
  assert.equal(s({ state: 'denied' }).status, 'Im Browser gesperrt');
  assert.equal(s({ state: 'unsupported' }).status, 'Nicht unterstützt');
  assert.deepEqual(pair(s({ state: 'needs_resubscribe' })), ['Abo abgelaufen', 'warn']);
  assert.deepEqual(pair(s({ state: 'on', desktopReady: true, lastError: 'x' })), ['An · Fehler beim Relay', 'warn']);
  assert.deepEqual(pair(s({ state: 'on', desktopReady: false })), ['An · Desktop sendet noch keine', 'warn']);
});

test('controls row: note display only with notes, swipe step or off; a foreign step falls back to the default', () => {
  const s = (controls) => row(settingsOverview({ controls }), 'controls').status;
  assert.equal(s({ notes: 'line', shiftStep: 15 }), 'Notizen: Eigene Zeile · Wischen 15 min');
  assert.equal(s({ notes: 'inline', shiftStep: 0 }), 'Notizen: Hinter der Kategorie · Wischen aus');
  assert.equal(s({ notes: null, shiftStep: 5 }), 'Wischen 5 min');
  assert.equal(s({ notes: null, shiftStep: 'x' }), 'Wischen 10 min');
});

test('security row: a lock that is on wins over unknown support; storage not persistent is yellow, unknown is left out', () => {
  const r = (security) => row(settingsOverview({ security }), 'security');
  assert.equal(r({ lockAvailable: true, lockOn: true, persistent: true }).status, 'Sperre an · Speicher dauerhaft');
  assert.equal(r({ lockAvailable: false, lockOn: true, persistent: true }).status, 'Sperre an · Speicher dauerhaft');
  assert.equal(r({ lockAvailable: true, lockOn: false, persistent: null }).status, 'Sperre aus');
  assert.equal(r({ lockAvailable: false, lockOn: false, persistent: true }).status, 'Sperre nicht verfügbar · Speicher dauerhaft');
  assert.deepEqual(pair(r({ lockAvailable: true, lockOn: false, persistent: false })), ['Sperre aus · Speicher nicht dauerhaft', 'warn']);
});

test('categories row: count, read-only and a rejected block', () => {
  const r = (categories) => row(settingsOverview({ categories }), 'categories');
  assert.equal(r({ count: 0, writable: true }).status, 'Keine Kategorien');
  assert.equal(r({ count: 1, writable: true }).status, '1 Kategorie');
  assert.equal(r({ count: 3, writable: false }).status, '3 Kategorien · nur am Desktop änderbar');
  assert.deepEqual(pair(r({ count: 3, writable: true, error: 'x' })), ['Vom Desktop abgelehnt', 'warn']);
});

test('connection row: name and way, an outdated desktop is yellow', () => {
  const r = (connection) => row(settingsOverview({ connection }), 'connection');
  assert.equal(r({ desktopName: 'Büro-PC', transport: 'relay' }).status, 'Büro-PC · über Relay');
  assert.equal(r({ desktopName: '', transport: 'lan' }).status, 'Desktop · im WLAN');
  assert.deepEqual(pair(r({ desktopName: 'Büro-PC', transport: 'lan', outdated: true })), ['Desktop-App veraltet', 'warn']);
});

test('about row: build and update state; a waiting version is blue even after a later failed search', () => {
  const r = (about) => row(settingsOverview({ about: { build: '12/1.30.0 (a1b2c3d)', ...about } }), 'about');
  assert.equal(r({ updateState: 'current' }).status, '12/1.30.0 (a1b2c3d) · aktuell');
  assert.equal(r({ updateState: 'idle' }).status, '12/1.30.0 (a1b2c3d) · nicht geprüft');
  assert.equal(r({ updateState: 'error' }).status, '12/1.30.0 (a1b2c3d) · Suche fehlgeschlagen');
  assert.deepEqual(pair(r({ updateState: 'available' })), ['Neue Version bereit', 'info']);
  assert.deepEqual(pair(r({ updateState: 'error', updateReady: true })), ['Neue Version bereit', 'info']);
});

test('the card says when the last sync failed, offline wins', () => {
  const card = (c) => settingsCard({ desktopName: 'Büro-PC', lastSyncAt: '', ...c });
  assert.deepEqual([card({ online: true }).pill, card({ online: true }).kind], ['Verbunden', 'ok']);
  assert.deepEqual([card({ online: true, failed: true }).pill, card({ online: true, failed: true }).kind], ['Abgleich fehlgeschlagen', 'warn']);
  assert.equal(card({ online: false, failed: true }).pill, 'Offline');
  assert.deepEqual(settingsOverview({ card: { online: true, failed: true } }).card, settingsCard({ online: true, failed: true }));
});

test('foreign or missing data never throws and falls back to plain words', () => {
  const o = settingsOverview({ push: { state: 'weird' }, controls: { shiftStep: 'x' }, categories: { count: -1 },
    connection: { transport: 7 }, about: { updateState: 'weird' } });
  assert.equal(row(o, 'push').status, 'Aus');
  assert.equal(row(o, 'categories').status, 'Keine Kategorien');
  assert.equal(row(o, 'connection').status, 'Desktop · im WLAN');
  assert.match(row(o, 'about').status, /nicht geprüft/);
});
```

In `pwa/test/view-model.test.js` den Test „switched on but the desktop sends no reminders yet“ ersetzen:

```js
test('switched on but the desktop sends no reminders yet: a separate hint says what is missing', () => {
  const model = pushModel({ state: 'on', lastError: null, desktopReady: false });
  assert.match(model.hint, /Der Desktop sendet noch keine Erinnerungen/);
  assert.doesNotMatch(model.text, /sendet noch keine/);
  assert.equal(pushModel({ state: 'on', lastError: null, desktopReady: true }).hint, '');
  assert.equal(pushModel({ state: 'off', lastError: null, desktopReady: false }).hint, '');
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd pwa && node --test test/settings-overview.test.js test/view-model.test.js`
Expected: FAIL (Modul `settings-overview.js` fehlt; `hint` ist `undefined`).

- [ ] **Step 3: Implement** `settings-overview.js` (DOM-frei, ohne `@ts-check`) und `hint` in `pushModel`

Vorrang in der Push-Zeile: `needs_resubscribe`, dann an mit `lastError`, dann an ohne `desktopReady`, dann der Grundzustand; Unbekanntes wie `off`. Kurzformen des Update-Zustands: `idle` „nicht geprüft“, `checking` „wird geprüft“, `current` „aktuell“, `offline` „offline nicht prüfbar“, `error` „Suche fehlgeschlagen“, `unsupported` „keine Updates im Hintergrund“, Unbekanntes wie `idle`; `updateState === 'available' || updateReady` ergibt „Neue Version bereit“/`info`. Schrittweite über `normalizeShiftStep`. Notiz-Beschriftung aus `NOTE_DISPLAY_OPTIONS`. Der Text von `hint` ist der bisherige Anhang ohne führendes Leerzeichen: „Der Desktop sendet noch keine Erinnerungen für das Handy: dort „Auch aufs Handy senden“ einschalten und die Desktop-App aktualisieren.“ `./settings-overview.js` in `PRECACHE` eintragen (neben `./view-model.js`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd pwa && node --test`
Expected: alle grün (auch `shell.test.js` mit dem neuen `PRECACHE`-Eintrag).

- [ ] **Step 5: Commit**

```bash
git add pwa/settings-overview.js pwa/view-model.js pwa/sw-core.js pwa/test/settings-overview.test.js pwa/test/view-model.test.js
git commit -m "feat(pwa): Modell der Einstellungs-Übersicht (Refs #577)"
```

---

### Task 2: Symbole und Farben

**Files:**
- Create: `pwa/symbols.js`
- Modify: `pwa/app.css` (`:root`: Tokens `--icon: #c9d3ee`, `--info: #60a5fa`; `.hint.info` nutzt `var(--info)`)
- Modify: `pwa/sw-core.js` (`PRECACHE`)
- Test: `pwa/test/symbols.test.js` (neu), `pwa/test/contrast.test.js`

**Interfaces:**
- Consumes: `SETTINGS_ROWS` (Task 1).
- Produces:
  - `SYMBOLS: Record<'bell'|'sliders'|'lock'|'tag'|'devices'|'info', Array<[tag: 'path'|'rect'|'circle', attrs: Record<string, string>]>>` — die Formen aus der Spec, Abschnitt „Symbole“.
  - `symbol(name: string) → SVGSVGElement` über `createElementNS(SVG_NS, …)` mit `SVG_NS = 'http://www.w3.org/2000/svg'`: `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="2"`, `stroke-linecap="round"`, `stroke-linejoin="round"`, `aria-hidden="true"`, `focusable="false"`, `class="symbol"`. Unbekannter Name: leeres `svg` (wirft nie).

- [ ] **Step 1: Write the failing tests**

`pwa/test/symbols.test.js`:

```js
test('there is one symbol per settings row, built only from path, rect and circle', () => {
  assert.deepEqual(Object.keys(SYMBOLS).sort(), ['bell', 'devices', 'info', 'lock', 'sliders', 'tag']);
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
```

`pwa/test/contrast.test.js`, neuer Test:

```js
test('settings overview: symbol on its tile, the attention dots and the blue status line are readable', () => {
  atLeast('icon auf weekend (Kachel)', token('icon'), token('weekend'), 3);
  atLeast('warn-Punkt auf weekend', token('warn'), token('weekend'), 3);
  atLeast('info-Punkt auf weekend', token('info'), token('weekend'), 3);
  atLeast('info-Text auf cell', token('info'), token('cell'), 4.5);
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd pwa && node --test test/symbols.test.js test/contrast.test.js`
Expected: FAIL (Modul fehlt, Token `--icon`/`--info` fehlt).

- [ ] **Step 3: Implement** `symbols.js`, die zwei Tokens und `./symbols.js` in `PRECACHE`

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd pwa && node --test`
Expected: alle grün.

- [ ] **Step 5: Commit**

```bash
git add pwa/symbols.js pwa/app.css pwa/sw-core.js pwa/test/symbols.test.js pwa/test/contrast.test.js
git commit -m "feat(pwa): Linien-Symbole und Farben der Einstellungs-Übersicht (Refs #577)"
```

---

### Task 3: Übersicht und Unterseiten (`views.js`, `app.js`, CSS)

`views.js` und `app.js` ändern sich gemeinsam: die Signatur von `settingsDialog` wechselt, ein Zwischenstand mit nur einer Seite ließe die Einstellungen nicht öffnen.

**Files:**
- Modify: `pwa/views.js` (Einstellungen ab Z. 751 bis Ende von `settingsDialog`, Z. ~1292; Import Z. 16–18)
- Modify: `pwa/app.js` (`openSettings`, Z. 856–948)
- Modify: `pwa/view-model.js` (`SETTINGS_TABS`, `TAB_LABELS`, `settingsTabLabel` entfernen)
- Modify: `pwa/app.css` (Block „Einstellungen …“, Z. ~160–286)
- Test: `pwa/test/layout.test.js`, `pwa/test/push-wiring.test.js`, `pwa/test/view-model.test.js`

**Interfaces:**
- Consumes: `settingsOverview`, `settingsCard`, `PAGE_TITLES`, `pushModel().hint` (Task 1), `symbol(name)` (Task 2).
- Produces:
  - `settingsDialog(overview, handlers) → HTMLDialogElement`. Neue Handler neben den bisherigen:
    - `handlers.overview(): Promise<Overview>` — frisches Übersichtsmodell;
    - `handlers.load(id): Promise<PageModel | null>` für `id` aus `push|controls|security|categories|connection|about|debug`; `null` heißt: nichts öffnen (gesperrt). Seitenmodelle:
      `push → { push: pushModel }`, `controls → { shift: { step, options }, notes: { display, options } | null }`,
      `security → { lock: lockModel, persistent: boolean|null }`, `categories → categoriesModel`,
      `connection → { card, desktop, hint, address, transport, persistent, window }` (`card` = dieselbe Eingabe wie für die Übersicht),
      `about → { build, update: { state, detail, auto } }`, `debug → {}`.
    - Bestehende Handler (`setPush`, `watchPush`, `testPush`, `persist`, `createLock`, `confirmLock`, `removeLock`, `setLockDelay`, `setShiftStep`, `setNoteDisplay`, `saveCategories`, `pair`, `unpair`, `resetWindow`, `checkUpdate`, `applyUpdate`, `repairUpdates`, `setAutoUpdate`, Debug-Handler) behalten ihre Signatur.
  - In `app.js`: `async openSettings()` (ohne Parameter), `async settingsOverviewNow() → Overview`, `async settingsPageModel(id) → PageModel | null`, Feld `this.categoriesBaseline`.

**Bauplan `views.js`** (Namen sind Vorgabe, Tests und Aufrufer hängen daran):

- *Übersicht* (`settingsDialog`): Kopfzeile wie heute (‹ mit wörtlich `'aria-label': 'Zurück', 'data-focus': 'settings-back'`, `h2#settings-title` „Einstellungen“), Körper `.settings-body` mit der Statuskarte als `button.status-card` (`'data-focus': 'settings-card'`, öffnet `connection`), je Gruppe `h3.group-label` und `ul` mit `button.settings-row` (`'data-focus': `settings-row-${row.id}``; Kachel `span.tile` mit Klasse `warn`/`info` bei `attention` und `symbol(row.symbol)`; Titel; `span.status` mit Klasse `warn`/`info`; `›` mit `aria-hidden`). Die erste Zeile trägt `autofocus`. Breit unten „Schließen“ wie heute.
- *Öffnen* `open(id, returnKey)`: `if (opening) return;` dann `opening = true; try { const model = await handlers.load(id); if (!model || !dialog.open) return; PAGES[id](model, ctx) } catch (error) { logFailure('Einstellungen öffnen', error); } finally { opening = false; }` (`logFailure` aus `diagnose.js`). `returnKey` ist `settings-card` oder `settings-row-<id>`.
- *Seite* `settingsPage({ id, title, content, guard = null, returnKey })`: `const page = h('dialog', { 'aria-labelledby': `settings-page-title-${id}`, class: 'settings-dialog settings-page' })`, Kopfzeile `settings-head` mit ‹ (`'aria-label': 'Zurück', 'data-focus': 'page-back'`) und `h2` mit `id: `settings-page-title-${id}``, `tabindex: -1`, `autofocus` (Anfangsfokus auf der Überschrift, nicht auf ‹); Körper `.settings-body`; keine Fußknöpfe. ‹ dispatcht ein abbrechbares `cancel` und schließt, wenn es nicht verhindert wurde. Der `cancel`-Handler: `if (!guard?.dirty()) return; event.preventDefault(); confirmDialog(guard.ask, () => page.close());`. Öffnen über `openDialog(page)`; im `close` der Seite: aus dem Stapel nehmen, `void refresh(returnKey)`.
- *Nachziehen* `refresh(focusKey = null)`: Zähler `const mine = ++latest`; `const next = await handlers.overview()`; danach `if (!dialog.open || mine !== latest) return;`; Karte und Zeilen nur neu bauen, wenn sich `card` oder ein `status`/`attention` geändert hat; dabei den fokussierten `data-focus`-Schlüssel erhalten (`focusState`/`focusByKey` aus `dom.js`); mit `focusKey` danach diesen fokussieren. Liegt noch eine Seite über der Übersicht (Debug geschlossen, „Über die App“ offen), wird nur neu gebaut, nicht fokussiert.
- *Push live*: Die Übersicht meldet bei `handlers.watchPush?.(() => void refresh())` an und im `close` der Übersicht wieder ab.
- *Alles schließen* `closeAll(then)`: `for (const page of [...pages].reverse()) page.close();` dann `dialog.close();` dann `then()`. Ersetzt das bisherige `closeThen` für „QR neu scannen / Neu koppeln“, „Trennen und lokale Daten löschen“, „Auf 90 Tage zurücksetzen“ und „Jetzt neu laden“ (ersetzt dort den bisherigen `guard`). **Nicht** für „Reparieren“: im Erfolgsfall lädt `App.repairServiceWorker` die Seite selbst neu (`app.js` ~Z. 1179), im Fehlerfall muss der Text auf der offenen Seite stehen; der tote Verlaufseintrag nach einem gelungenen Reparieren bleibt bekannte Grenze.
- `PAGES` (id → Bauer `(model, ctx) => void`, jeder ruft `settingsPage`): `pushPage`, `controlsPage`, `securityPage`, `categoriesPage`, `connectionPage`, `aboutPage`, `debugPage`.
  - `pushPage`: `pushSection` ohne eigene `h3` (die Seite heißt schon so); zeigt `model.hint` als `p.hint.warn` (verborgen ohne Text), `apply` setzt ihn, der Vergleich im `watchPush`-Callback prüft `next.hint !== current.hint` mit. Darunter „Erinnerungen laufen über den Relay, auch wenn der Desktop aus ist. Was er verarbeitet: “ + `privacyLink()` + „.“.
  - `controlsPage`: `notesSection` (nur mit Modell) und `shiftSection`, unverändert.
  - `securityPage`: `const lockPart = lockSection(model.lock, handlers)` (gibt jetzt `{ element, pending }` zurück; `pending()` = Passkey angelegt, Bestätigung offen) und der Speicher-Teil: `dl` „Dauerhafter Speicher“ ja/nein/unbekannt und der bisherige `showNotice`-Kasten aus `connectionPanel` samt „Dauerhaft sichern“. `guard: { dirty: lockPart.pending, ask: { title: 'Sperre nicht eingeschaltet', text: 'Der Passkey ist angelegt, die Entsperrung aber noch nicht bestätigt. Ohne Bestätigung bleibt die Sperre aus.', confirmLabel: 'Trotzdem zurück' } }`.
  - `categoriesPage`: `const { element, dirty } = categoriesPanel(model, handlers)`; `guard: { dirty, ask: { title: 'Änderungen verwerfen?', text: 'Die Änderungen an den Kategorien sind noch nicht gespeichert.', confirmLabel: 'Verwerfen' } }`.
  - `connectionPage`: Statuskarte (`settingsCard(model.card)`, kein Knopf), `model.hint` als `p.hint.warn`, bei `transport === 'relay'` „Der Abgleich läuft verschlüsselt über den Relay. Was er verarbeitet: “ + `privacyLink()` + „.“, „QR neu scannen / Neu koppeln“, `details.tech` wie bisher (Desktop-Version, Plattform, Adresse, Dauerhafter Speicher, Verlauf mit „Auf 90 Tage zurücksetzen“), `unpairSection`.
  - `aboutPage`: `p.hint.info` „Neue Version verfügbar.“ mit „Jetzt neu laden“ — sichtbar bei `update.state === 'available'` und nach jedem „Nach Updates suchen“ neu gesetzt (wie heute `apply.hidden`); `dl` Handy-App/Updates; „Nach Updates suchen“; die Checkbox „Updates automatisch einspielen“ unverändert; `h3` „Probleme“ mit „Reparieren“ samt Erklärsatz und dem Knopf „Debug-Protokoll ›“ (`open('debug', 'about-debug')`, `'data-focus': 'about-debug'`); dann `privacyLink()`.
  - `debugPage`: `debugPanel`, `void load()` direkt nach dem Öffnen.

**Bauplan `app.js`:**

- `openSettings()`: wie heute erst `pushModelNow` vorbereiten und auf `lockSupportNow()` höchstens 1 s warten, dann `const overview = await this.settingsOverviewNow();`, **danach** `if (this.locked) return;`, dann `settingsDialog(overview, { overview: () => this.settingsOverviewNow(), load: (id) => this.settingsPageModel(id), watchPush: …, …bisherige Handler })`, Rückfokus in die Woche wie heute, zuletzt `void this.notifyPushWatchers();`.
- `settingsOverviewNow()`: `card` aus `this.online`, `failed: Boolean(this.lastError)`, `meta.desktop_name`, `meta.server_time`, `localDateDe(meta.token_expires_at)`; `push` aus `await this.pushState()`, `this.pushError`, `Boolean(meta.reminders)`; `controls` aus `meta.slot_notes ? normalizeNoteDisplay(meta.note_display) : null` und `meta.shift_step_minutes`; `security` aus `this.lockModelNow()` (`available`, `on`) und `this.persistent`; `categories` aus `categoriesModel(...).rows.length`, `Boolean(meta.settings_writable)`, `meta.categories_edit?.error ?? null`; `connection` aus `meta.desktop_name`, `meta.transport`, `desktopHint(meta) !== ''`; `about` aus `BUILD`, `this.updateState`, `this.updateReady`.
- `settingsPageModel(id)`: liefert `null`, wenn `this.locked` (auch nach dem `await` von `pushModelNow` erneut prüfen); sonst die Modelle aus der Tabelle oben — die Ausdrücke sind die bisherigen aus `openSettings`, `notes: meta.slot_notes ? { display: normalizeNoteDisplay(meta.note_display), options: NOTE_DISPLAY_OPTIONS } : null` bleibt wörtlich; für `categories` setzt es `this.categoriesBaseline = signature(meta)`, `saveCategories` vergleicht `current !== this.categoriesBaseline`.
- Kommentare „Reiter „Verbindung““ in `app.js` (Z. 95, 427, 436, 464, 468, 696, 782, 792, 946) nennen die Seite „Benachrichtigungen“ bzw. „Einstellungen“.

**CSS** (Block „Einstellungen …“):
- Kopfzeile, scrollender Körper und Flex gelten auf allen Breiten: `.settings-dialog[open] { display: flex; flex-direction: column; }`, `.settings-body { flex: 1; min-height: 0; overflow-y: auto; padding: var(--gutter); }`, `.settings-dialog { padding: 0; overflow: hidden; }`.
- Breit: `.settings-dialog { height: min(640px, 90vh); }`. Die geteilte Regel `.settings-dialog, .category-edit-dialog { max-height: 90vh; overflow-y: auto; }` auftrennen: `.category-edit-dialog` behält beides.
- Fuß der Übersicht: eigene Regel `.settings-dialog > .buttons { position: static; margin: 0; padding: 8px var(--gutter) var(--gutter); }` (die allgemeine Regel `dialog > .buttons, dialog > form > .buttons` setzt das Dialog-Padding voraus und bleibt wörtlich, `layout.test.js` sucht sie).
- Bis 600 px wie heute Vollbild (`width: 100vw`, `height: 100dvh`, kein Rand), `.settings-dialog > .buttons { display: none; }`, ‹ sichtbar.
- `.settings-head .back { display: none; … }` bleibt (breit kein ‹ in der Übersicht); `.settings-page .settings-head .back { display: block; }`; `.settings-page::backdrop { background: transparent; }`.
- Neu: `.status-card` als Knopf (`width: 100%`, `text-align: left`, Inhalt untereinander), `.group-label`, `.settings-row` (Flex, `min-height: var(--tap)`, Fläche `--cell`), `.tile` (Kachel `--weekend`, Farbe `--icon`, `position: relative`), `.tile.warn::after { … background: var(--warn); }`, `.tile.info::after { … background: var(--info); }` (Punkt oben rechts, Ring `--cell`), `.settings-row .status { overflow-wrap: anywhere; }` mit `.status.warn`/`.status.info` in `--warn`/`--info`.
- Entfallen: `.settings-dialog .tabs …` (zwei Regeln und die in `@media (max-width: 340px)`).

- [ ] **Step 1: Write the failing tests**

In `pwa/test/layout.test.js` **entfernen**: „the settings tabs shrink their text …“ (Z. 39), „technical details are folded away; the state card and the storage notice come first“ (Z. 160), „the settings dialog still asks before it closes with unsaved categories …“ (Z. 224), „the settings dialog starts with focus on the active tab …“ (Z. 229), „the four settings tabs are sized by their text …“ (Z. 301), „below 340 px the settings tabs …“ (Z. 308). In `pwa/test/view-model.test.js` die Zusicherungen zu `SETTINGS_TABS` (Z. 674–675) und `SETTINGS_TABS`/`settingsTabLabel` im Import (Z. 6).

Im Test „the privacy notice is linked from the pairing screen and the connection tab …“ (Z. 107) **nur** die zwei Zeilen zu `connectionPanel` (Z. 113, 115) ersetzen; Import, `href`-Zeile und `pairView` bleiben:

```js
  for (const name of ['pushPage', 'connectionPage', 'aboutPage']) {
    assert.match(new RegExp(`function ${name}[\\s\\S]*?\\n\\}\\r?\\n`).exec(views)[0], /privacyLink\(\)/, name);
  }
```

Den Test „on phones the settings dialog fills the screen …“ (Z. 172) anpassen: `100vw`/`100dvh` und `.settings-dialog > .buttons { display: none; }` weiter in der Media-Query bis 600 px; `.settings-dialog[open] { display: flex` und `.settings-body { … overflow-y: auto` jetzt außerhalb; `.settings-head .back { display: none;` und `'aria-label': 'Zurück', 'data-focus': 'settings-back'` bleiben.

Neu:

```js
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
  const open = /async openSettings\(\) \{[\s\S]*?\n  \}\n/.exec(app)[0];
  assert.ok(open.indexOf('await this.settingsOverviewNow()') < open.indexOf('if (this.locked) return;'));
  assert.match(/async settingsPageModel\(id\) \{[\s\S]*?\n  \}\n/.exec(app)[0], /if \(this\.locked\) return null;/);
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
```

In `pwa/test/push-wiring.test.js` den Test „the push state is pushed once more …“ (Z. 81) auf `open.indexOf('settingsDialog(')` umstellen und ergänzen:

```js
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd pwa && node --test test/layout.test.js test/push-wiring.test.js test/view-model.test.js`
Expected: FAIL bei den neuen Tests (`settingsPage`, `connectionPage`, `settingsOverviewNow` … fehlen).

- [ ] **Step 3: Implement** nach den Bauplänen

Reihenfolge der Funktionen in `views.js` beibehalten: `pushSection` steht vor `lockSection` (`test/push-wiring.test.js` schneidet dazwischen). Kommentare und Docstrings nennen Seiten statt Reiter.

- [ ] **Step 4: Run all checks**

Run: `cd pwa && node --test && npm run typecheck` und den Link-Check aus „Global Constraints“.
Expected: alle grün, `tsc` ohne Fehler, Link-Check ohne Ausnahme.

- [ ] **Step 5: Rauchtest im Browser**

Dev-Server wie in Task 4, Schritt 1; bei 390 und 1024 px: Einstellungen öffnen, eine Zeile antippen, ‹ zurück, „Schließen“. Sieht etwas kaputt aus (Fuß außerhalb, Kachel ohne Symbol, Karte zentriert), hier beheben.

- [ ] **Step 6: Commit und biome**

```bash
git add pwa/views.js pwa/app.js pwa/view-model.js pwa/app.css pwa/test/layout.test.js pwa/test/push-wiring.test.js pwa/test/view-model.test.js
git commit -m "feat(pwa): Einstellungen als Übersicht mit Unterseiten (Refs #577)"
```

Danach biome wie in „Global Constraints“; Befunde beheben und als eigenen Commit nachziehen.

---

### Task 4: Prüfung im Browser und Screenshots

**Files:**
- Create: `docs/screenshots/handy-einstellungen-v--VERSION--.png`, `docs/screenshots/handy-kategorien-v--VERSION--.png`
- Delete: `docs/screenshots/handy-verbindung-v1.30.0.png`, `docs/screenshots/handy-kategorien-v1.30.0.png`
- Modify: `README.md` (Bildtabelle Z. 446–451: dritte Zelle Übersicht, vierte Zelle Seite „Kategorien“, Alt-Texte; Bildunterschrift Z. 454), `docs/screenshots/README.md` (Tabelle Z. 23–24)
- Modify (nur bei Befund): Dateien unter `pwa/`, `pwa/CLAUDE.md`

Vorher `pwa/CLAUDE.md`, „Entwickeln und prüfen“, lesen (Service Worker abmelden, echte Klicks für Verlaufstests, hängende Screenshots; Bilder nur unter dem Projekt-Root oder `.playwright-mcp/`).

- [ ] **Step 1: Dev-Server starten**

Run: `.venv/bin/python /home/sven/projects/Zeiterfassung/scripts/pwa_devserver.py --reservations` (bei belegtem Port 17654 `--api-port 17655`); mit dem gedruckten Koppel-Link koppeln.

- [ ] **Step 2: Layout prüfen** bei 280, 320, 390, 1024 px und 667 × 375: Übersicht und jede Seite (auch Debug) ohne waagerechtes Scrollen, Zustandszeilen umbrechend, ‹ auf jeder Seite sichtbar, breit deckt die Seite die Übersicht genau ab und „Schließen“ sitzt im Dialog.

- [ ] **Step 3: Verhalten prüfen** (echte Klicks, `page.goBack()`):
  - Zurück-Geste: Debug → Über die App → Übersicht → Woche, je eine Geste; danach `history.state` wie vor dem Öffnen; Fokus nach dem Zurückkommen auf der Zeile bzw. der Karte, von der aus geöffnet wurde.
  - Kategorie ändern, Zurück → Rückfrage; „Abbrechen“ lässt die Seite offen, „Verwerfen“ schließt sie.
  - „Neu koppeln“ aus „Verbindung“: Koppel-Seite offen; eine Zurück-Geste danach tut nichts Unerwartetes (Review Focus 1).
  - Benachrichtigungen umschalten (sofern der Browser Push erlaubt), zurück → Zeile zeigt den neuen Zustand; offene Übersicht: Fokus bleibt nach einem Planer-Durchgang stehen.
  - Hinweise: „Update wartend“ — eine Leerzeile in `pwa/app.css` anhängen (der Dev-Server stempelt neu), prüfen, danach mit `git checkout -- pwa/app.css` zurücknehmen; „Speicher nicht dauerhaft“ — im Test-Browser meist schon so (`navigator.storage.persisted()` ist `false`). „Älterer Desktop“ lässt sich mit dem Dev-Server nicht herstellen (verschlüsselte Antworten, kein Schalter): abgedeckt durch die Node-Tests aus Task 1.
  - „Jetzt neu laden“ (mit „Updates automatisch einspielen“ aus **und** an): die Seite lädt einmal neu, die erste Zurück-Geste danach tut nichts Unerwartetes. „Reparieren“: die Zahl der toten Verlaufseinträge danach messen.
  - Gefundene Fehler hier beheben (mit Test, wo die Ursache im Quelltext festzuhalten ist) und als eigenen Commit `fix(pwa): …` ablegen.

- [ ] **Step 4: Screenshots** mit Demo-Daten bei 390 px Breite: Übersicht und Seite „Kategorien“; Desktopname vorher wie in `docs/screenshots/README.md` beschrieben ersetzen. README-Tabelle, Alt-Texte, Bildunterschrift und Screenshot-Tabelle umhängen, alte Bilder löschen.

Run: `.venv/bin/python scripts/resolve_readme_version.py --check`
Expected: meldet die zwei neuen Platzhalter-Dateien (aufgelöst wird erst im Release-PR) und sonst nichts.

- [ ] **Step 5: Commit**

```bash
git add docs/screenshots README.md
git commit -m "docs(screenshots): Einstellungen der Web-App als Übersicht (Refs #577)"
```

---

### Task 5: Texte außerhalb der PWA und Doku

**Files:**
- Modify: `src/dialogs/settings_dialog/tab_rules.py:239`, Test `tests/test_tab_rules.py` (nach Z. 853)
- Modify: `docs/datenschutz.md:178,195`, dann `pwa/test/fixtures/privacy-blocks.json` (erzeugt)
- Modify: `README.md` (Z. 88, Badge-Text bei Z. 414, 460, 468, 470, 472, 474), `tests/test_readme_pwa_badge.py:41`
- Modify: `SECURITY.md:48`, `docs/known-limitations.md:591,680,754`, `docs/screenshots/README.md:96`
- Modify: `pwa/CLAUDE.md`, Kommentare in `pwa/*.js`

Neue Pfade: Benachrichtigungen → „Einstellungen → Benachrichtigungen“; Sperre → „Einstellungen → Sicherheit & Speicher“; Zeiten verschieben, Notizen → „Einstellungen → Bedienung“; Version, Updates → „Einstellungen → Über die App“; Debug → „Einstellungen → Über die App → Debug-Protokoll“; Trennen, Neu koppeln, Verlauf → bleibt „Einstellungen → Verbindung“; Datenschutz-Link der Web-App → „unter Einstellungen → Benachrichtigungen und Über die App“. Unverändert bleiben `src/updater.py:161` (meint den Desktop) und die Texte in `pwa/messages.js` (Verlauf und Neu koppeln stehen weiter unter Verbindung).

- [ ] **Step 1: Write the failing tests**

`tests/test_tab_rules.py`, nach `test_phone_hint_always_says_where_the_permission_is_given`:

```python
def test_phone_hint_points_to_the_notifications_page_of_the_web_app():
    assert "(Einstellungen → Benachrichtigungen)" in tr.phone_hint(1)
    assert "Verbindung" not in tr.phone_hint(1)
```

`tests/test_readme_pwa_badge.py:41`: `assert "Einstellungen → Über die App" in after`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_tab_rules.py tests/test_readme_pwa_badge.py -q`
Expected: 2 failed.

- [ ] **Step 3: Texte ändern, Datenschutz-Fixtures neu erzeugen**

- Nach dem Ändern von `docs/datenschutz.md`: `.venv/bin/python scripts/privacy_fixtures.py`.
- Kommentare: `grep -n "Reiter" pwa/*.js` und die Treffer, die die Einstellungen meinen (nicht die Reiter des Tages-Editors), auf Seiten umstellen — u. a. `pwa/debug-info.js:2`, `pwa/push-policy.js:2,31`, `pwa/view-model.js` (Abschnittskopf „Reiter „Verbindung““, `pushModel`-, `storageNotice`-, `windowRow`-, `categoriesModel`-Docstrings), `pwa/defaults.js:74`, `pwa/lock.js:272`, `pwa/sw-repair.js:2`.
- `pwa/CLAUDE.md`: Modulliste um `settings-overview.js` und `symbols.js` ergänzen; „Einstellungen und Kategorien“ beschreibt Übersicht, Gruppen, Seiten, Hinweis-Regel und `closeAll`; „Einstellungen › Verbindung (#461)“ wird „Einstellungen › Seiten“ mit dem Inhalt je Seite; „Zurück-Geste und Vollbild-Einstellungen“ nennt die gestapelten Seiten, ‹ auf Seiten auf allen Breiten, die feste Höhe breit, die Grenze „nach Reparieren bleiben tote Verlaufseinträge“ (Zahl aus Task 4) und „auf iOS ungeprüft“; außerdem die Fundstellen Z. 90, 244, 475, 508, 517–519, 727, 767, 783, 801, 897, 1061, 1079, 1129, 1142 und 1305 („alle vier Reiter“ → „Übersicht und alle Seiten“). Beim Umschreiben von „Updates der PWA“ bleiben wörtlich: „höchstens alle 30 Minuten (`UPDATE_CHECK_INTERVAL_MS`)“ und „Standard **aus**“ (`tests/test_pwa_claude_md_claims.py`).
- `docs/screenshots/README.md:96`: „auf der Seite „Verbindung““.

- [ ] **Step 4: Run all checks**

Run: `.venv/bin/python -m pytest -q && ruff check . && uvx --quiet pyright@1.1.411 --pythonpath .venv/bin/python` und `cd pwa && node --test`
Expected: pytest und Node grün; ruff ohne Befund; pyright nur die 5 bekannten `websockets`-Importfehler.

- [ ] **Step 5: Commit**

```bash
git add src/dialogs/settings_dialog/tab_rules.py tests/test_tab_rules.py tests/test_readme_pwa_badge.py docs/datenschutz.md pwa/test/fixtures/privacy-blocks.json README.md SECURITY.md docs/known-limitations.md docs/screenshots/README.md pwa/CLAUDE.md pwa/*.js
git commit -m "docs: Wege zu den Einstellungen der Web-App nachgezogen (Refs #577)"
```
