# PWA: Check-in & Check-out bei Reservierungen (PR 2, schließt #582) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In der Handy-Web-App an Reservierungs-Slots von heute einchecken und auschecken. Die echten Zeiten werden im Moment festgehalten, Erinnerungen relativ zu Beginn und Ende sind einstellbar, und erst der Check-out legt einen normalen Ist-Slot an.

**Architecture:**
- Alle Regeln und Anzeigemodelle liegen DOM-frei im neuen Modul `pwa/checkin.js`.
- Die laufende Schicht ist ein Meta-Feld. Einchecken und Verwerfen schreiben über `Store.updateMeta`. Auschecken schreibt Tag und Meta in **einer** bedingten Transaktion durch die Meta-Warteschlange (Grundlage: PR 1, #583).
- Erinnerungen erweitern `planReminders` um `checkin` und `checkout`; bei ausgeschaltetem Feature bleibt der Plan byte-gleich.
- `views.js` und `app.js` verdrahten nur.

**Tech Stack:** Reines JavaScript (ES-Module, kein Build), IndexedDB, Web Push, `node --test`, `tsc` per JSDoc, biome.

**Spec:** `docs/superpowers/specs/2026-12-04-pwa-einchecken-design.md`, Abschnitt „Teil 2 (PR 2)“, dazu „Ziele, Nicht-Ziele, Anti-Ziele“, „Rahmen“ und „Bekannte Grenzen“. Issue #582. Grundlage: PR 1 (#583, gemergt).

## Global Constraints

- Nur `pwa/` und Doku. Reines JavaScript ohne Build und ohne Abhängigkeiten. DOM nur über `h()`/`createElement` und Textknoten (`test/shell.test.js` verbietet `innerHTML` & Co.), SVG über `createElementNS`.
- IndexedDB-`VERSION` bleibt 2. `PROTOCOL` bleibt 2, kein neues Feld auf dem Draht, kein neuer Stand unter `test/fixtures/compat/`, Relay und Desktop bleiben unverändert.
- Entscheidungslogik DOM-frei und in Node getestet. Neue DOM-freie Module tragen `// @ts-check`. Jede neue Laufzeitdatei steht in `PRECACHE` (`pwa/sw-core.js`).
- Breiten 280 bis 1024 px und Querformat. Farben nur über die Tokens in `:root`; jede neue Fläche kommt in `surfaces()` von `test/contrast.test.js`. Übergänge höchstens 200 ms.
- Ins Debug-Protokoll gehen weder Uhrzeiten noch Kategorien noch Daten einer Schicht. `logFailure`-Kontexte sind Literale.
- Jeder Dialog geht über `openDialog` in `views.js` (`test/layout.test.js` zählt `showModal()`). Element-Ids neuer Dialoge sind eindeutig. Nach jedem `await` prüft `app.js` `this.locked`, bevor ein Dialog öffnet.
- **Anti-Ziel:** Bei ausgeschaltetem Feature, für Kategorien ohne Check-in und gegenüber einem älteren Desktop ändert sich nichts. Das betrifft Woche, Editor (auch „Abbrechen“ ohne neue Nachfrage), die Geste im Editor, den Erinnerungsplan samt Signatur und `test/fixtures/reminder-plan-cases.json`, das unverändert in JS und Python läuft (`tests/test_mobile_contract.py`). Neu sichtbar ist nur die Zeile „Check-in & Check-out · Aus“ der Übersicht, und nur mit `reservations_enabled`.
- Texte wörtlich aus der Spec (Tabelle „Texte in der Oberfläche“). Code, Meta-Felder und Plan-Arten heißen `checkin`/`checkout`.
- Kommentare sagen, was gilt und warum, keine Geschichte. Fehlertexte für Menschen auf Deutsch.
- Commit-Nachrichten enden mit einer Leerzeile und `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, ohne Zeile mit einem Link auf eine claude.ai-Session (gitleaks lehnt ihn ab).
- Prüfen:
  - `cd pwa && node --test` und `cd pwa && npm run typecheck` (Node ≥ 22)
  - biome auf einem sauberen Export (`git archive HEAD biome.json pwa relay tests`, dort `biome lint --error-on-warnings`, Binary aus `.github/workflows/test.yml`)
  - pytest `tests/test_mobile_contract.py tests/test_pwa_pages.py tests/test_privacy_doc.py tests/test_pwa_claude_md_claims.py`

## Review Focus

1. **Feature aus, Kategorie aus, älterer Desktop.** Erwartet: Plan, Woche, Editor und Geste sind unverändert. Abgedeckt in Task 3 (Geste), Task 4 (Plan), Task 6 (Modelle) und Task 7 (Editor ohne neuen Abbrechen-Guard).
2. **Eine laufende Schicht verschwindet nicht.** Sie überlebt Neuladen, Abgleich, einen zweiten Tab, das Abschalten von Feature oder Kategorie, eine gelöschte Reservierung und einen Krankheitstag. Sie bleibt sichtbar und auscheckbar oder verwerfbar (Task 2, 6, 7, 8).
3. **Vergessener Check-out am Folgetag.** Erwartet: Der Dialog ist mit dem geplanten Ende vorbelegt, in der Woche steht der Hinweis mit beschriftetem Knopf, beim Start öffnet die App den Dialog erst nach dem Entsperren, und eine Klick-Adresse hat Vorrang (Task 1, 6, 7, 10).
4. **Nie keine, nie zwei Meldungen zur selben Sache.** `missed` und `checkout` kommen nie zugleich, ebenso `checkin` und `upcoming`. Jeder nicht eingecheckte Slot ohne Ist-Zeit behält `missed`, und auch eine laufende Schicht mit „Check-out: Aus“ behält es, solange der Desktop Reservierungs-Erinnerungen an hat. Ein einmal gesendeter Plan wird geleert, wenn nichts mehr zu planen ist (Task 4).
5. **App-Sperre beim Klick auf eine Benachrichtigung oder beim Start.** Erwartet: Nichts öffnet über der Sperre. Danach läuft die zuletzt angeforderte Sache, ob Tag oder Aktion (Task 10).

---

## Datei-Übersicht

| Datei | Rolle |
|---|---|
| `pwa/checkin.js` (neu, `// @ts-check`) | Einstellungen, Abstände, Eincheckbarkeit, Pause, Texte, Status, Modelle für Rückfrage, Check-out und Seite, Plan-Eingabe. |
| `pwa/minutes.js` | `WEEKDAYS` und `slotText` ziehen aus `view-model.js` hierher um; `view-model.js` re-exportiert beide. |
| `pwa/store.js` | Meta-Felder, `checkin`, `checkout`, `discardShift`, eine Regel für den Tagesdatensatz, geteilt mit `saveDay`. |
| `pwa/shift-policy.js` | `shiftTime` für eine einzelne Zeit. |
| `pwa/reminders-plan.js`, `pwa/push-sync.js` | Arten `checkin`/`checkout`, Planen ohne `reminders`-Block, Leeren eines alten Plans. |
| `pwa/push-message.js`, `pwa/sw.js` | Blob mit Startzeit, Texte, Klickziele ohne Kategorie, Nachrichten an eine offene App. |
| `pwa/view-model.js`, `pwa/settings-overview.js`, `pwa/symbols.js` | Wochenzeile, Hinweis, Rückfrage beim Trennen, Zeile der Übersicht. |
| `pwa/views.js`, `pwa/app.css` | Wochenzeile, Abschnitte im Editor, zwei Dialoge, Seite, geteilte Geste. |
| `pwa/app.js`, `pwa/lock.js` | Verdrahtung, `openAction`, Start, Klick. |
| `pwa/CLAUDE.md`, `README.md`, `docs/datenschutz.md` | Doku. |

**Meta-Felder** (gerätelokal, ohne Abgleich, in `DEFAULT_META` und `@typedef Meta`):

| Feld | Standard | Bedeutung |
|---|---|---|
| `checkin_enabled` | `false` | Hauptschalter |
| `checkin_remind_in` | `0` | Minuten relativ zum geplanten Beginn, negativ = vorher, `null` = aus |
| `checkin_remind_out` | `0` | dasselbe, relativ zum geplanten Ende |
| `checkin_off_categories` | `[]` | ausgeschaltete Kategorien, nach Namen |
| `checkin_shift` | `null` | die laufende Schicht |

**Schicht (`Shift`):** `{ date: 'YYYY-MM-DD', slot: { start, end, kategorie, pause }, started: 'HH:MM', pause: number }`.
- `slot` ist die Kopie des Reservierungs-Slots, `slot.pause` die geplante Pause.
- `pause` ist die beim Check-in bestimmte Pause.
- `normalizeMeta` reinigt die Schicht über `cleanShift`; Unbrauchbares wird `null`.

---

### Task 1: `checkin.js` – Regeln und Modelle ohne DOM, Meta-Felder

**Files:**
- Create: `pwa/checkin.js`
- Modify: `pwa/minutes.js` (`WEEKDAYS`, `slotText`), `pwa/view-model.js` (beide re-exportieren, keine Verhaltensänderung), `pwa/store.js` (`DEFAULT_META`, `@typedef Meta`, `normalizeMeta`), `pwa/sw-core.js` (`PRECACHE`)
- Test: `pwa/test/checkin.test.js` (neu), `pwa/test/store.test.js`

**Interfaces** (alle aus `pwa/checkin.js`; Importe nur aus `minutes.js`, `reservations.js`, `defaults.js`):
- `CHECKIN_OFFSETS = [null, -15, -10, -5, 0, 5, 10, 15]`
- `normalizeCheckinOffset(v): number|null` — `null` bleibt `null`, ein Wert aus der Liste bleibt, alles andere wird `0`.
- `checkinOffsetOptions(): {value: string, label: string}[]` — Werte `'off'`, `'-15'` … `'15'`. Labels: „Aus“, „15 Minuten vorher“, „10 Minuten vorher“, „5 Minuten vorher“, „Pünktlich“, „5 Minuten danach“, „10 Minuten danach“, „15 Minuten danach“.
- `offsetFromOption(value: string): number|null`
- `checkinSettings(meta): {enabled, remindIn, remindOut, offCategories: string[]}`
- `categoryChecksIn(settings, kategorie): boolean` — das Feature ist an, die getrimmte Kategorie ist nicht leer und steht nicht in `offCategories`.
- `cleanShift(raw): Shift|null`
- `shiftPause(slot, defaults, date): number` — die geplante Pause, wenn sie > 0 ist. Sonst die Pause aus `resolveSlotDefaults(defaults, slot.kategorie, weekdayKey(date))`, ohne `defaults` 0. Das ist der **Kategorie**-Standard laut Spec und weicht bewusst von `suggestedRow` ab, das die globale Pause nimmt.
- `buildShift({date, slot, started, defaults}): Shift`
- `shiftStandsFor(reservationSlots, actualSlots, shift, date): number` — Position in `reservationSlots` des offenen Slots (über `openReservationSlots(…, true)`) mit gleicher Kategorie, gleichem Beginn und gleichem Ende, sonst `-1`. Ist `shift.date !== date` (oder keine Schicht), immer `-1`: eine Schicht steht nur am eigenen Tag für einen Slot.
- `withoutShiftSlot(reservation, day, shift, date)` — die Reservierung ohne den Slot, den `shiftStandsFor` wählt. Ohne Schicht oder an einem anderen Tag bleibt sie unverändert. Gedacht für die Vorbelegung #376.
- `checkinRows({date, today, meta, reservation, day}): {index, slot, text, state: 'ready'|'blocked'}[]`
  - `index` ist die Position in `reservation.slots`, dieselbe wie in der Plan-Id.
  - `[]` bei ausgeschaltetem Feature, ohne `reservations_enabled`, wenn der Tag nicht `today` ist, an einem lebenden Krankheitstag (`sick_capable`), oder wenn `reservation` `null`, gelöscht oder leer ist.
  - Sonst eine Zeile je offenem Slot (`openReservationSlots`, Ist-Slots aus `day`, ein Tombstone zählt als `[]`) mit `categoryChecksIn`.
  - Läuft eine Schicht, steht jede Zeile auf `'blocked'`, und der Slot aus `shiftStandsFor` fehlt.
  - `text` ist `slotText`.
- `findCheckinRow(rows, {start, end}): row|null`
- `runningWeekText(shift)` → „● läuft seit 08:05 · Projekt“; `runningHint(shift)` → „Läuft seit 08:05 · Projekt“
- `checkoutNotes(meta, day): boolean` — `meta.slot_notes === true` und (der Tag hat keinen lebenden Slot oder `day.notes_known === true`).
- `checkoutModel({shift, meta, day, today, nowTime, lock}): {title: 'Check-out', start, end, pause: string, kategorie, notes: boolean, lock}`
  - `end` ist `snapTime(nowTime)`, wenn `shift.date === today`, sonst `shift.slot.end`.
  - `lock` wird durchgereicht; der Aufrufer bildet es mit `editLock` aus `view-model.js`.
- `checkinPromptModel({shift: {slot}, nowTime})` → `{title: 'Check-in', start: snapTime(nowTime), slotText}`
- `forgottenCheckout({shift, today}): {date, text}|null` — z. B. „Check-out vom Mo 07.12. fehlt“, nur wenn `shift.date < today` (`WEEKDAYS` aus `minutes.js`).
- `checkinStatus({meta, pushState}): {status, attention: null|'info'}`
  - `status`: „Aus“, „An · alle Kategorien“ oder „An · 2 von 4 Kategorien“, gezählt über `meta.categories`.
  - `'info'`, wenn das Feature an ist, mindestens ein Abstand nicht `null` ist und `pushState !== 'on'`.
- `remindersNeedPush(settings, pushState): boolean` — dieselbe Bedingung.
- `checkinPageModel({meta, pushState}): {enabled, remindIn: string, remindOut: string, options, needsPush: boolean, categories: {name, on}[]}`
- `checkinPlanInput(meta): {enabled, remindIn, remindOut, offCategories, shift}`

In `store.js` kommen die fünf Meta-Felder mit Standard hinzu. `normalizeMeta` ruft `cleanShift` und `normalizeCheckinOffset` auf und macht aus `checkin_off_categories` eine Liste von Texten.

- [ ] **Step 1: Write the failing tests** (`checkin.test.js`; je Bedingung der Eincheckbarkeit ein eigener Test)

```js
test('a slot of today with an enabled category is ready', …)
test('with the feature off there are no rows', …)
test('a slot without category is never offered', …)
test('a switched-off category is not offered', …)
test('a slot already done by an Ist-Zeit of the same category is not offered', …)
test('only today: tomorrow and yesterday give no rows', …)
test('a sick day gives no rows', …)
test('without visible reservations, or with a missing, deleted or empty reservation there are no rows', …)
test('while a shift runs the other slots are blocked and its own slot is gone', …)
test('the row index is the position in reservation.slots', …)
test('shiftPause takes the planned pause when > 0, else the category default', …)   // Kategorie mit eigener Pause 45, global 30 → 45
test('checkoutModel ends now (snapped) today and at the planned end for a past day', …)
test('checkoutNotes only for a day without slots or with known notes, and only with slot_notes', …)
test('forgottenCheckout names a past day and is null for today', …)                 // 'Check-out vom Mo 07.12. fehlt'
test('checkinStatus counts enabled categories and flags reminders without push', …)
test('cleanShift rejects every malformed shift', …)
test('offset options and normalisation', …)                                         // 'off' ↔ null, unbekannt → 0
test('withoutShiftSlot drops exactly the slot shiftStandsFor picks', …)
```

In `store.test.js`: „a stored meta without check-in fields loads with the defaults“, außerdem mit kaputtem `checkin_shift`.

- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/checkin.test.js test/store.test.js`; erwartet: FAIL.
- [ ] **Step 3: Implement**: `WEEKDAYS` und `slotText` umziehen, die bestehenden Tests von `view-model.js` bleiben unverändert grün. `./checkin.js` kommt in `PRECACHE`.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test && npm run typecheck`.
- [ ] **Step 5: Commit** — `feat(pwa): Regeln und Modelle für Check-in & Check-out ohne DOM (Refs #582)`.

---

### Task 2: Store – einchecken, auschecken, verwerfen

**Files:**
- Modify: `pwa/store.js`
- Test: `pwa/test/store.test.js` (Abschnitt „Check-in & Check-out (#582)“, Helfer `tabs`, `fresh`, `bothModes`, `recordingAdapter`, `heldAdapter`, `gatedAdapter`; `gatedAdapter` bekommt einen optionalen Parameter `inner` für zwei Tabs)

**Interfaces:**
- Consumes: `cleanShift`, `checkoutNotes`-Regel (Task 1); `_queueMeta`, `_writeMeta`, `retryPause`, `_commit(ops, {expect})`, `_settle`, `_keepCounter`, `_withPendingMeta`, `normalizeMeta`, `adapter.read` (PR 1).
- Produces:
  - **`CheckinError extends Error`** mit `kind: 'running'|'none'|'sick'|'invalid'` und `shift` (bei `running` die laufende Schicht). Deutsche Texte, etwa „Auf diesem Handy läuft schon ein Check-in.“, „Es läuft kein Check-in.“, „An diesem Tag bist du krank gemeldet.“; bei `invalid` der Text aus `validateSlots`.
  - **`async checkin(shift): Promise<Meta>`** über `updateMeta`.
    - `fn` wirft `running`, wenn der frische Stand schon eine Schicht hat, und `invalid` bei `cleanShift(shift) === null`.
    - Vor dem Werfen von `running` lädt der Store neu (`await this.load()`), damit der Speicher die Schicht des anderen Tabs zeigt.
  - **`async discardShift(): Promise<Meta>`** über `updateMeta`. `fn` liefert `{checkin_shift: null}`; ohne Schicht liefert es `null`, dann wird nichts geschrieben.
  - **`async checkout({start, end, pause, notiz = ''}): Promise<void>`** über dieselbe Warteschlange (`_queueMeta` so verallgemeinern, dass sie beliebige Aufgaben nacheinander ausführt). Je Versuch:
    1. `await this._settle()`, damit ein eigenes, noch offenes `saveDay` gelandet ist.
    2. `read('meta', 'meta')`, normalisieren, `_keepCounter` anwenden.
       - Ohne Schicht: `await this.load()`, dann `CheckinError('none')`.
       - Ist `shift.date` ein lebender Krankheitstag (`sick_capable`): `CheckinError('sick')`.
    3. `read('entries', shift.date)`. Den Datensatz prüft derselbe Helfer, den `_read` je Zeile benutzt; dafür die Prüfung aus `_read` herausziehen.
    4. Das Notizwissen kommt aus dem **frischen** Stand: `known = fresh.slot_notes === true && (kein lebender Slot || record.notes_known === true)`. Nur bei `known` trägt der neue Slot `notiz` (getrimmt, auch `''`). Die übrigen Slots bleiben, wie sie sind.
    5. Slots sind die vorhandenen (bei Tombstone `[]`) plus `{start, end, pause, kategorie: shift.slot.kategorie, notiz?}`.
       - Den Datensatz baut **dieselbe** reine Regel wie in `saveDay`: Signatur, `notes_known`, `notes_base` aus dem alten Datensatz, `_stampAfter`, `dirty_version + 1`, Reihenfolge nach `slot_order`.
       - Diese Regel aus `saveDay` herausziehen als `(old, slots, {known, slotOrder}) → {record} | {unchanged: true}`. Sie fasst weder `this._days` noch `ops` an; `saveDay` benutzt sie mit.
       - Ungültige Slots: `CheckinError('invalid', message)`, ohne Neuversuch.
    6. `this._checkoutDay = shift.date`. Dann `_commit([entries put, meta put mit checkin_shift: null], {expect: [Bezugspunkt Tag, Bezugspunkt Meta]})`, beide aus den `read` dieses Versuchs. Danach im `finally` wieder `null`.
    7. Bei Erfolg: `this._days.set(date, record)`, Meta-Speicher wie in `_writeMeta`.
    8. Bei `StaleWriteError`: `retryPause`, von vorn. Nach `MAX_WRITE_ATTEMPTS`: `_settle()` und `load()`, dann den Fehler werfen. Eingefroren: sofort zurück.
       - Andere Fehler aus `_commit` gehen ohne Neuversuch durch. Der Speicher ist dann unverändert, weil er erst nach Erfolg gesetzt wird.
  - **`markDayError(date, …)`** tut nichts, solange `date === this._checkoutDay`. Die Ablehnung gilt der Fassung vor dem Check-out, und ein unbedingter Schreibvorgang im Fenster des Commits überschriebe den ausgecheckten Slot.
  - Ein Satz im Docstring: Solange ein Check-out schreibt, lässt die Oberfläche kein `saveDay`/`clearDay` desselben Tages zu, weil der Dialog modal ist.

- [ ] **Step 1: Write the failing tests** (mit `bothModes`, zwei Tabs über `tabs()`)

```js
test('two tabs checking in at once: exactly one wins, the loser sees the running shift', …)
  // allSettled → einer fulfilled, einer CheckinError 'running' mit shift; getMeta() des Verlierers zeigt die Schicht
test('checkout adds the slot and clears the shift in one conditional write', …)       // recordingAdapter: ein batch, ops entries+meta, expect für beide
test('checkout after another tab saved the same day keeps that tab\'s slots', …)
test('a second checkout from another tab adds nothing and refreshes memory', …)       // 'none'; getMeta().checkin_shift null; getDay zeigt den Slot
test('a failing write leaves neither a slot without shift end nor a lost shift', …)   // Nicht-Stale-Fehler → fresh unverändert, Speicher unverändert
test('markDayError during the checkout commit leaves the slot and the cleared shift', …) // heldAdapter hält den batch
test('checkout that overlaps an existing slot is refused and the shift keeps running', …)
test('checkout on a day that became a sick day is refused', …)
test('a running shift survives applyResponse, reload and another tab writing meta', …)
test('discardShift removes the shift without adding a slot', …)
test('checkout on a day with unknown notes adds no notiz and keeps notes_known false', …)
test('checkout on a new day with slot_notes keeps the notiz', …)
test('checkout within the same five minutes is refused as invalid', …)                // Ende ≤ Start
```

- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/store.test.js`.
- [ ] **Step 3: Implement** wie unter Interfaces. Dateikopf ergänzen: Auschecken schreibt Tag und Meta zusammen und bedingt, durch die Meta-Warteschlange, und den Speicher erst nach Erfolg.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test && npm run typecheck`.
- [ ] **Step 5: Commit** — `feat(pwa): Check-in, Check-out und Verwerfen im Store (Refs #582)`.

---

### Task 3: Wisch-Geste für eine einzelne Zeit, Bindung geteilt

**Files:**
- Modify: `pwa/shift-policy.js`, `pwa/views.js`, `pwa/app.css`
- Test: `pwa/test/shift-policy.test.js`, `pwa/test/layout.test.js`

**Interfaces:**
- **`shiftTime(time, steps, stepMinutes): {time, steps}|null`** in `shift-policy.js`.
  - Gleiche Regeln wie `shiftWindow`: `null` bei unlesbarer Zeit, nicht ganzzahligen `steps` oder `stepMinutes <= 0`.
  - Die Zeit bleibt zwischen 00:00 und 23:59 nach dem letzten ganzen Schritt stehen; ein Versatz außerhalb des Rasters bleibt erhalten.
- **`bindShiftGesture({line, hint, idleText, stepMinutes, begin, apply})`** in `views.js`.
  - `begin()` liefert beim `pointerdown` den Ausgangszustand oder `null` (dann kein Zug).
  - `apply(origin, steps)` setzt den Zustand und liefert die tatsächlich gegangenen Schritte oder `null`.
  - Die Bindung besitzt ihren Zustand: Zug, Klick-Sperre (`SHIFT_CLICK_GUARD_MS`), Rücksetzen des Hinweises (`SHIFT_LABEL_MS`), `pointerup`/`pointercancel` am `window`, `mayStartShift`.
- **`slotSection`** benutzt sie mit `SHIFT_HINT` und `shiftWindow`. Verhalten, Klassen und Texte im Editor bleiben **unverändert**.
- **`SHIFT_HINT_SINGLE = '↔ Ziehen verschiebt diese Zeit'`.**
- **CSS-Klasse `.time-shift`** für ein einzelnes Feld mit Geste, samt `touch-action: pan-y`. Sie steht nur, solange die Geste an ist.

- [ ] **Step 1: Write the failing tests**

```js
// shift-policy.test.js
test('shiftTime moves one time by whole steps', …)              // ('08:00', 2, 10) → {time:'08:20', steps:2}
test('shiftTime stops at the day edges after the last whole step', …) // ('23:50',3,10) → steps 0; ('00:15',-2,10) → '00:05', steps −1
test('shiftTime keeps an off-grid offset', …)                    // ('08:03',1,10) → '08:13'
test('shiftTime rejects bad input', …)
// layout.test.js
test('slotSection binds the gesture through bindShiftGesture with SHIFT_HINT and shiftWindow', …)
test('the click guard and the window pointerup/pointercancel live in bindShiftGesture', …)
test('a single time field with the gesture allows vertical scrolling only', …) // .time-shift { touch-action: pan-y }
```

- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/shift-policy.test.js test/layout.test.js`.
- [ ] **Step 3: Implement**. Die bestehenden Tests in `layout.test.js` und `shift-policy.test.js` bleiben unverändert grün.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test`.
- [ ] **Step 5: Commit** — `feat(pwa): Wisch-Geste für eine einzelne Zeit, Bindung geteilt (Refs #582)`.

---

### Task 4: Erinnerungsplan mit `checkin` und `checkout`

**Files:**
- Modify: `pwa/reminders-plan.js`, `pwa/push-sync.js`
- Test: `pwa/test/reminders-plan.test.js`, `pwa/test/push-sync.test.js`

**Interfaces:**
- **`planReminders({…, checkin})`**: `checkin` darf fehlen. Fehlt es oder ist es aus und läuft keine Schicht, ist das Ergebnis **gleich** dem heutigen.
- **Je Reservierungs-Slot mit `categoryChecksIn`:**
  - Kein `upcoming`.
  - `checkin` zu `start + remindIn`, wenn `remindIn` nicht `null` ist; nur Zukünftiges.
  - `missed` bleibt zum Ende, solange `reminders?.reservation?.enabled`.
- **Laufende Schicht:** Für ihren Slot (`shiftStandsFor`) gibt es kein `upcoming` und kein `checkin`.
  - Ist `remindOut` nicht `null`, kommt `checkout` zu `shift.slot.end + remindOut`, nur Zukünftiges, auch wenn Feature oder Kategorie inzwischen aus sind. Dann gibt es kein `missed` für diesen Slot.
  - Ist `remindOut` `null`, behält der Slot `missed`, sofern `reminders?.reservation?.enabled` (Spec, Ausnahme zu „aus“).
- **Ohne `reminders`-Block** wird trotzdem geplant, sobald `checkin` aktiv ist; dann nur `checkin` und `checkout`.
- **Ids:** `r<YYYYMMDD>-<idx>-c` für `checkin`, `o<YYYYMMDD>` für `checkout`.
- **`start`:** Einträge tragen zusätzlich `start`, bei `checkin` den geplanten Beginn, bei `checkout` die eingecheckte Startzeit, sonst `''`.
- **`signature(items)`** hängt `:<start>` nur bei nicht leerem `start` an, sonst bleibt die Zeichenkette byte-gleich.
- **`syncPushPlan`:**
  - Übergibt `checkin: checkinPlanInput(meta)`.
  - Übersprungen wird, wenn weder ein `reminders`-Block da ist noch aktive Check-in-Erinnerungen. Aktiv heißt: Feature an und ein Abstand nicht `null`, oder Schicht läuft und `remindOut` nicht `null`.
  - **Aber** nur, wenn der zuletzt gesendete Plan leer war (`push_signature` ist `null` oder `''`). Sonst wird einmal der leere Plan gesendet, damit am Relay nichts stehen bleibt.

- [ ] **Step 1: Write the failing tests** (JS-only; `reminder-plan-cases.json` bleibt unverändert)

```js
test('without check-in input the plan equals today\'s for every fixture case', …)  // checkin undefined und {enabled:false}
test('with every fixture category switched off the plan equals the fixture', …)
test('checkin replaces upcoming for a check-in category and missed stays', …)
test('checkin with every offset fires at start + offset', …)                       // −15 … +15
test('an offset across midnight fires on the day before', …)                       // 00:05 −15 → 23:50 Vortag
test('remindIn off gives no checkin but missed stays', …)
test('a running shift gets checkout at end + offset with every offset and its slot nothing else', …)
test('remindOut off keeps missed for the shift\'s slot', …)
test('checkout also when the feature or category was switched off', …)
test('no slot ever has missed and checkout, or checkin and upcoming, at once', …)
test('nothing in the past', …)
test('without a reminders block only checkin and checkout are planned', …)
test('a slot of another category keeps upcoming and missed', …)
test('signature of a plan without start is unchanged', …)
// push-sync.test.js
test('a plan is sent without a reminders block when check-in reminders are set', …)
test('switching check-in off after such a plan sends one empty plan, then skips', …)
test('nothing is sent without reminders block, without check-in reminders and without an earlier plan', …)
```

- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/reminders-plan.test.js test/push-sync.test.js`.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test`; `.venv/bin/python -m pytest -q tests/test_mobile_contract.py`.
- [ ] **Step 5: Commit** — `feat(pwa): Erinnerungen zum Check-in und Check-out planen (Refs #582)`.

---

### Task 5: Benachrichtigungen – Texte, Startzeit, Klickziele

**Files:**
- Modify: `pwa/push-message.js` (importiert weiter nur `./minutes.js`), `pwa/sw.js`
- Test: `pwa/test/push-message.test.js` (die Import-Liste in `log-contexts.test.js` bleibt gleich)

**Interfaces:**
- `messageFor(item)` trägt bei `checkin` und `checkout` zusätzlich `s: item.start`. Die alten Arten bleiben byte-gleich.
- `describe(plain, now = new Date())`:
  - `checkin`: Titel „Check-in: Projekt“, Text „Deine Reservierung beginnt um 08:00 Uhr.“ (aus `s`).
  - `checkout`: Titel „Check-out: Projekt“, Text „Geplantes Ende war 12:00 Uhr.“. Liegt `now` vor dem Ende am Tag `d` (Ortszeit), lautet er „Geplantes Ende ist 12:00 Uhr.“.
  - Tags: `checkin-<d>-<s>-<c>` und `checkout-<d>`.
  - Unbrauchbares ergibt wie bisher „Erinnerung“.
- `clickTarget(plain, scope)`:
  - `checkin` → `?checkin=<d>&s=<start>&e=<end>`, **ohne Kategorie**. Reservierungs-Slots eines Tages überlappen nicht.
  - `checkout` → `?checkout=1`.
  - Sonst wie bisher.
- `clickAction(search): {type:'day', date}|{type:'checkin', date, start, end}|{type:'checkout'}|null` — nimmt nur gültige Werte an.
- `sw.js` `notificationclick`, für eine offene App:
  - `day` → `{type: 'OPEN_DAY', date}` wie bisher.
  - `checkin` → `{type: 'OPEN_CHECKIN', date, start, end}`.
  - `checkout` → `{type: 'OPEN_CHECKOUT'}`.
  - Ohne offene App: `openWindow(target)`.

- [ ] **Step 1: Write the failing tests** — Texte und Tags je Art; „war“ gegenüber „ist“ mit festem `now`; Klickziel und `clickAction` hin und zurück; unbrauchbare Adressen ergeben `null`; der alte Rückfall bleibt; `messageFor` der alten Arten bleibt unverändert.
- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/push-message.test.js`.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test`.
- [ ] **Step 5: Commit** — `feat(pwa): Benachrichtigungen zum Check-in und Check-out (Refs #582)`.

---

### Task 6: Anzeigemodelle – Woche, Hinweis, Trennen, Übersicht

**Files:**
- Modify: `pwa/view-model.js`, `pwa/settings-overview.js`, `pwa/symbols.js`
- Test: `pwa/test/view-model.test.js`, `pwa/test/settings-overview.test.js`, `pwa/test/symbols.test.js`

**Interfaces:**
- **`weekModel({…, shift = null})`**
  - Der Tag der Schicht bekommt `running: {text}` (`runningWeekText`), auch an einem vergangenen Tag und auch, wenn dort Reservierungen verborgen sind.
  - Steht die Schicht für einen offenen Slot (`shiftStandsFor`), fällt dieser aus `reservation.slots` heraus.
  - Die Schicht zählt nicht in „Woche gesamt“, ihr Slot bleibt in `pendingMinutes`.
  - `addHint` ist an diesem Tag leer. Ohne `shift` bleibt das Modell gleich.
- **`hintsModel({…, missingCheckout = null})`**: mit gesetztem Argument kommt `{id: 'checkout', kind: 'warn', text, action: 'checkout'}` dazu, nicht schließbar.
- **`unpairDialogModel({…, running = null})`**: das Feld `runningText`, z. B. „Ein laufender Check-in (Projekt, seit 08:05) wird gelöscht.“, sonst `null`.
- **Übersicht der Einstellungen:**
  - `SETTINGS_ROWS` bekommt `{id: 'checkin', title: 'Check-in & Check-out', symbol: 'checkin', group: 'device'}` zwischen `push` und `controls`.
  - `BUILDERS.checkin` baut die Zeile über `checkinStatus`. Ist `input.checkin` `null` (keine Reservierungen), fällt die Zeile weg.
  - `SYMBOLS.checkin` ist eine Linienform auf dem 24-px-Raster. `symbols.test.js` erlaubt nur `path`, `rect`, `circle` und hält die Liste der Schlüssel fest; die Liste wird nachgezogen.

- [ ] **Step 1: Write the failing tests**

```js
test('the week shows the running shift instead of its open slot', …)
test('a shift without matching slot shows as its own line', …)
test('a shift on a past day shows its line even where reservations are hidden', …)
test('the shift is not counted in the week total and keeps its slot pending', …)
test('without a shift the week model is unchanged', …)
test('the missing checkout hint appears only for a past shift and is not dismissible', …)
test('the unpair dialog names a running shift', …)
test('the check-in row sits between notifications and controls and only with reservations', …)
```

- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/view-model.test.js test/settings-overview.test.js test/symbols.test.js`.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test && npm run typecheck`.
- [ ] **Step 5: Commit** — `feat(pwa): Anzeige der laufenden Schicht und Zeile der Übersicht (Refs #582)`.

---

### Task 7: Woche und Tages-Editor zeichnen

**Files:**
- Modify: `pwa/views.js`, `pwa/app.css`
- Test: `pwa/test/layout.test.js`, `pwa/test/contrast.test.js`

**Interfaces:**
- **`dayRow`** zeichnet `day.running && h('div', {class: 'running-line'}, day.running.text)` vor der Slot-Liste. Das `aria-label` des Tages nennt den Text.
- **`ACTION_LABELS.checkout = 'Check-out'`.**
- **`editorDialog(…, {checkin: {rows, running: string|null} | null}, handlers + {startCheckin(index), openCheckout()})`:**
  - **Lauf-Hinweis** (`running`, Text plus Knopf „Check-out“) und **Abschnitt „Geplant“** (`rows`, je Zeile Text und Knopf „Check-in“; bei `blocked` gesperrt mit „erst Check-out“) sind eigene Elemente neben `work.element`.
  - Der Lauf-Hinweis ist im Reiter „Arbeitszeit“ **auch bei gesetztem `lock`** sichtbar. „Geplant“ erscheint nur ohne `lock`. Beide sind im Reiter „Reservierung“ verborgen (`show(kind)`).
  - Ohne Reservierungs-Reiter (keine Tabs) erscheinen beide trotzdem.
  - Das Dialog-Element liefert `isDirty()` (`edited.work || edited.reservation`).
  - Abbrechen, Escape und Zurück-Geste bleiben **unverändert**; es gibt keinen neuen `cancel`-Guard.
- **CSS:** `.running-line`, `.checkin-planned` und `.running-hint` nur mit Tokens. Neue Flächen kommen in `surfaces()`. Flex-Zeilen, die per `hidden` verschwinden, bekommen eine eigene `[hidden]`-Regel.

- [ ] **Step 1: Write the failing tests** (`layout.test.js`, am Quelltext)

```js
test('dayRow draws day.running and ACTION_LABELS knows checkout', …)
test('the running hint stays visible under a lock, the planned section does not', …)
test('editorDialog has no cancel guard; it only exposes isDirty', …)
test('new flex rows honour [hidden]', …)
```

In `contrast.test.js` kommen neue Flächen dazu, falls es welche gibt.

- [ ] **Step 2: Run to verify failure** — `cd pwa && node --test test/layout.test.js test/contrast.test.js`.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run to verify pass** — `cd pwa && node --test`.
- [ ] **Step 5: Commit** — `feat(pwa): laufende Schicht in Woche und Tages-Editor zeichnen (Refs #582)`.

---

### Task 8: Rückfrage zum Check-in und Check-out-Dialog

**Files:**
- Modify: `pwa/views.js`, `pwa/app.css`
- Test: `pwa/test/layout.test.js`

**Interfaces:**
- **`checkinDialog(model, {confirm(start)})`**, Modell aus `checkinPromptModel`:
  - Titel „Check-in“, die Zeile des Slots, das Zeitfeld „Start“ mit `bindShiftGesture` (`shiftTime`, `SHIFT_HINT_SINGLE`, `.time-shift` nur bei Schrittweite > 0).
  - Knöpfe „Abbrechen“ / „Check-in“.
  - `confirm` liefert eine Fehlermeldung oder `null`; die Meldung steht im Dialog.
- **`checkoutDialog(model, {save(values), discard(), cancel()})`**, Modell aus `checkoutModel`:
  - Titel „Check-out“.
  - Felder „Start“ und „Ende“, jedes mit eigener Geste; „Pause“; „Notiz“ nur bei `model.notes`; die Kategorie als Text.
  - Fußzeile `footerButtons(„Check-in verwerfen“, „Abbrechen“, „Speichern“)`. „Check-in verwerfen“ fragt vorher nach.
  - Fehler am Feld und unten wie im Editor (`rowProblems`), `save` liefert eine Meldung oder `null`.
  - Bei **jeder** Sperre (`model.lock`, z. B. `sick` oder `older`) stehen nur der Grund und „Check-in verwerfen“ da.
  - Element-Ids sind eindeutig.

- [ ] **Step 1: Write the failing tests** (`layout.test.js`)

```js
test('checkinDialog and checkoutDialog open through openDialog', …)        // Zählung der showModal() bleibt
test('the check-out dialog binds one gesture per time field with the single hint', …)
test('a locked check-out offers only discarding', …)
```

- [ ] **Step 2: Run to verify failure**, **Step 3: Implement**, **Step 4: Run to verify pass** — `cd pwa && node --test`.
- [ ] **Step 5: Commit** — `feat(pwa): Dialoge für Check-in und Check-out (Refs #582)`.

---

### Task 9: `app.js` – Check-in, Check-out, Verwerfen verdrahten

**Files:**
- Modify: `pwa/app.js`
- Test: `pwa/test/checkin-wiring.test.js` (neu, Quelltext-Regeln nach dem Muster von `push-wiring.test.js`)

**Interfaces:**
- Consumes: Task 1 (`checkinRows`, `buildShift`, `checkinPromptModel`, `checkoutModel`, `withoutShiftSlot`, `forgottenCheckout`), Task 2, Task 6, Task 7, Task 8; `editLock` aus `view-model.js`.
- **`startCheckin(date, index)`:**
  - Ist der Editor geändert (`isDirty()`), fragt `confirmDialog` zuerst „Änderungen verwerfen?“.
  - Danach die Rückfrage. Bestätigen ruft `store.checkin(buildShift(...))`, schließt Rückfrage und Editor und ruft `render()` sowie `updatePushSchedule()`.
  - `CheckinError('running')` erscheint als Meldung in der Rückfrage; danach `render()`, der Store hat neu geladen.
- **`openCheckout()`:**
  - Modell über `checkoutModel` mit `lock = editLock({date: shift.date, today, meta, hasRecord: true})`. Die Sperre wird beim Öffnen **und** beim Speichern mit dem Stand von jetzt geprüft.
  - `save` ruft `store.checkout(...)`. Danach schließen Dialog und ein offener Editor, dann `render()` und `scheduleSyncAfterSave()`.
  - `discard` ruft `store.discardShift()`. Danach schließen Dialog und Editor, dann `render()` und `updatePushSchedule()`.
  - Jeder Fehler (`CheckinError`, `StaleWriteError`, Speicherfehler) erscheint als Text im Dialog, und die Schicht läuft weiter. Bei `none` ruft die App `render()` und schließt.
- **`showDay`:**
  - Die Vorbelegung #376 nimmt `withoutShiftSlot(...)`.
  - An den Editor gehen `checkin.rows` (`checkinRows`) und `checkin.running` (`runningHint`) — `running` **unabhängig vom Hauptschalter**.
- **`render()`:** übergibt `shift: meta.checkin_shift` an `weekModel` und `missingCheckout: forgottenCheckout(...)` an `hintsModel`, ohne Bedingung am Schalter.
- **Sperre:** Nach jedem `await` in `startCheckin` und `openCheckout` steht `if (this.locked) return`.

- [ ] **Step 1: Write the failing tests** (`checkin-wiring.test.js`, am Quelltext von `app.js`)

```js
test('render passes shift and missingCheckout without a condition on the switch', …)
test('checkout schedules a sync after saving, discard updates the push plan', …)
test('startCheckin and openCheckout re-check this.locked after every await', …)
test('showDay builds the prefill without the checked-in slot', …)
```

- [ ] **Step 2: Run to verify failure**, **Step 3: Implement**, **Step 4: Run to verify pass** — `cd pwa && node --test && npm run typecheck`.
- [ ] **Step 5: Commit** — `feat(pwa): Check-in und Check-out in der App verdrahten (Refs #582)`.

---

### Task 10: App-Sperre, Start und Klick auf eine Benachrichtigung

**Files:**
- Modify: `pwa/lock.js`, `pwa/app.js`
- Test: `pwa/test/lock.test.js`, `pwa/test/checkin-wiring.test.js`

**Interfaces:**
- **`lock.js`:**
  - `openDay(date, open)` bleibt **unverändert**.
  - Neu ist `openAction(run): boolean`. Entsperrt ruft es `run()` sofort und liefert `true`; gesperrt merkt es `run` vor und liefert `false`.
  - Es gibt genau **einen** Merker, Tag oder Aktion: die zuletzt angeforderte Sache ersetzt die andere.
  - Nach dem Entsperren erst `onUnlock(day ?? null)` wie bisher, **danach** `run?.()`, mit `locked === false`.
- **`app.js`:**
  - `openDayFromLink` wird zu `openFromLink`. Es wertet `clickAction(location.search)` aus und entfernt `open`, `checkin`, `s`, `e` und `checkout` **immer** aus der Adresse (`history.replaceState`), auch bei ungültigen Werten. Es handelt nur bei `this.paired && this.screen === 'week'`.
  - `checkin` öffnet über `lockCtl.openAction` die Rückfrage für den Slot aus `findCheckinRow`; ist er nicht mehr eincheckbar, öffnet sich der Tag. `checkout` öffnet über `openAction` den Check-out-Dialog; ohne Schicht passiert nichts. `day` läuft wie bisher.
  - `listenForNotificationClicks` versteht zusätzlich `OPEN_CHECKIN` und `OPEN_CHECKOUT`, mit denselben Wegen.
  - **Beim Start:** Trägt die Adresse eine Klick-Aktion, gewinnt sie. Sonst öffnet bei `forgottenCheckout` einmal der Check-out-Dialog über `openAction`.
  - `hintHandlers.checkout` öffnet den Check-out-Dialog.

- [ ] **Step 1: Write the failing tests**

```js
// lock.test.js
test('openAction runs at once when not locked', …)
test('an action requested while locked runs after onUnlock and with locked false', …)
test('a day after an action wins, and an action after a day wins', …)
// bestehende openDay-Tests bleiben unverändert grün
// checkin-wiring.test.js
test('OPEN_CHECKIN, OPEN_CHECKOUT and the start path open dialogs only through lockCtl.openAction', …)
test('openFromLink always scrubs the click parameters from the address', …)
```

- [ ] **Step 2: Run to verify failure**, **Step 3: Implement**, **Step 4: Run to verify pass** — `cd pwa && node --test && npm run typecheck`.
- [ ] **Step 5: Commit** — `feat(pwa): Start und Benachrichtigung öffnen Check-in und Check-out (Refs #582)`.

---

### Task 11: Einstellungs-Seite und Trennen

**Files:**
- Modify: `pwa/views.js`, `pwa/app.js`
- Test: `pwa/test/layout.test.js`, `pwa/test/checkin-wiring.test.js`

**Interfaces:**
- **`checkinPage(model, ctx)`** in `PAGES`, Modell aus `checkinPageModel`:
  - Hauptschalter „Check-in & Check-out bei Reservierungen“ (`role="switch"`).
  - Abhängig davon, ausgegraut solange aus: „Erinnerung zum Check-in“ und „Erinnerung zum Check-out“ (je `<select>`).
  - Bei `needsPush` der Hinweis „Für Erinnerungen müssen die Benachrichtigungen dieses Handys an sein.“ mit einem Knopf, der die Seite „Benachrichtigungen“ öffnet (`ctx.open('push', …)`).
  - „Kategorien“ mit je einem Schalter.
- **`app.js`:**
  - `settingsPageModel('checkin')`.
  - `settingsOverviewNow` liefert `checkin` nur mit `reservations_enabled`, sonst `null`.
  - Handler `setCheckinEnabled(on)` und `setCheckinOffset('in'|'out', value)` über `setMeta`, danach `render()` und `updatePushSchedule()`.
  - `setCheckinCategory(name, on)` über `updateMeta((fresh) => …)` auf `fresh.checkin_off_categories`, nicht über einen aus dem Speicher berechneten Patch.
- **Seite „Bedienung“:** Der Erklärsatz von `shiftSection` bekommt nur mit `reservations_enabled` den Satz „Beim Check-in und Check-out verschiebt der Zug nur die berührte Zeit.“ (`shiftSection` bekommt ein Flag).
- **Trennen:** `openUnpair` übergibt `running: meta.checkin_shift`; `unpairDialog` zeigt `runningText`.

- [ ] **Step 1: Write the failing tests**

```js
test('the check-in page opens through openDialog like every settings page', …)   // layout.test.js
test('setCheckinCategory builds its change from the fresh meta', …)               // checkin-wiring.test.js: updateMeta im Handler
```

- [ ] **Step 2: Run to verify failure**, **Step 3: Implement**, **Step 4: Run to verify pass** — `cd pwa && node --test && npm run typecheck`.
- [ ] **Step 5: Commit** — `feat(pwa): Einstellungs-Seite Check-in & Check-out (Refs #582)`.

---

### Task 12: Doku und Gesamtprüfung

**Files:**
- Modify: `pwa/CLAUDE.md`, `README.md`, `docs/datenschutz.md`, `pwa/test/fixtures/privacy-blocks.json` (erzeugt)

- [ ] **Step 1: Doku**
  - **`pwa/CLAUDE.md`:**
    - In der Modulliste `checkin.js`; `WEEKDAYS` und `slotText` stehen jetzt in `minutes.js`.
    - Neuer Abschnitt „Check-in & Check-out (#582)“:
      - Meta-Felder, Eincheckbarkeit, Ablauf.
      - Die eine Transaktion beim Auschecken (Speicher erst nach Erfolg, `markDayError`-Sperre, `_settle` vorweg).
      - Erinnerungsregeln samt „nie keine“ (`phone_covers`) und der Ausnahme bei „Check-out: Aus“.
      - Leeren eines alten Plans, Klickziele ohne Kategorie, `openAction`.
      - Vergessener Check-out, Wisch-Geste für eine Zeit.
    - **Bekannte Grenzen:**
      - Die aus der Spec.
      - Ein veralteter zweiter Tab, der denselben Tag danach speichert, überschreibt den ausgecheckten Slot (#277).
      - Ein Check-in um 23:55 lässt sich nicht gültig auschecken (`snapTime` deckelt).
      - „Krank melden“ ist während der Schicht möglich, danach bleibt nur Verwerfen.
      - Die Seite „Benachrichtigungen“ sagt „Der Desktop sendet noch keine Erinnerungen“, auch wenn Check-in-Erinnerungen laufen.
    - „Zeiten verschieben (#500)“ verweist auf den neuen Abschnitt.
  - **`README.md`**, Abschnitt „Handy-Erfassung“: ein Absatz **Check-in & Check-out** *(ab --VERSION--)* im Stil von „App-Sperre“.
  - **`docs/datenschutz.md`**, Abschnitt 9: ein Satz, dass eine laufende Schicht (Datum, Zeiten, Kategorie) nur lokal in der Meta liegt. Danach `python scripts/privacy_fixtures.py`.
- [ ] **Step 2: Gesamtprüfung** — `cd pwa && node --test && npm run typecheck`; pytest `tests/test_mobile_contract.py tests/test_pwa_pages.py tests/test_privacy_doc.py tests/test_claude_md_claims.py tests/test_pwa_claude_md_claims.py tests/test_readme_pwa_badge.py`; biome auf sauberem Export.
- [ ] **Step 3: Commit** — `docs(pwa): Check-in & Check-out beschreiben (Refs #582)`.
- [ ] **Step 4: Browser- und Geräteprüfung** (Controller, nach dem Abschluss-Review). Dev-Server `scripts/pwa_devserver.py --reservations --api-port 17655`, Chromium bei 280, 320 und 1024 px.
  - **Regression im Tages-Editor**, beide Reiter, bei ausgeschaltetem Feature: Ein Zug verschiebt beide Zeiten, ein Klick direkt danach öffnet keine Zeitauswahl, bei „Aus“ gibt es keine Geste, „Abbrechen“ fragt nicht.
  - **Feature an:** Rückfrage, Woche während der Schicht, Check-out mit Zug auf Start und auf Ende (Touch-Emulation), „Check-in verwerfen“, Krankheitstag während der Schicht.
  - **Hinweis am Folgetag** (Uhr vorstellen) samt beschriftetem Knopf.
  - **Klick-Adressen** `?checkin=…` und `?checkout=1`, auch mit aktiver Sperre.
  - **Gerätetest** auf Android und iPad/iPhone.
  - Das Ergebnis kommt in den PR-Text.

PR erst nach Rückfrage; vorher das Fable-Review des ganzen Branches.
- Titel: „PWA: Check-in & Check-out bei Reservierungen“.
- Text mit `Closes #582` und dem Ergebnis der Browser- und Geräteprüfung. Attribution wie im Systemhinweis, aber ohne Link auf eine Session.
- Mit Abstand zu PR 1 ausliefern: Tabs mit dem Stand vor #583 schreiben die Meta noch als Ganzes zurück.
