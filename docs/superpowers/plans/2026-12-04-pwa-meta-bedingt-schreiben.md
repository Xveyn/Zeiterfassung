# PWA: Meta und Abgleich bedingt schreiben (PR 1 zu #582, schließt #549) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kein Tab der PWA überschreibt mehr Meta-Felder, Tage oder Reservierungen, die ein anderer Tab (oder derselbe Tab dazwischen) geschrieben hat: die Meta wird feldweise auf den frisch gelesenen Stand geschrieben, und `applyResponse` schreibt jeden Datensatz nur, wenn er seit dem Rechnen unverändert ist.

**Architecture:** Der Speicher-Adapter (IndexedDB in `db.js`, Attrappe in `memory-adapter.js`, durchgereicht von `vault.js`) merkt sich je Datensatz den rohen Stand, den er zuletzt gelesen oder selbst geschrieben hat (Bezugspunkt). Ein Batch kann Bedingungen tragen: „dieser Datensatz ist noch genau dieser Bezugspunkt“; Prüfen und Schreiben laufen in einer Transaktion, sonst `StaleWriteError` und nichts geschrieben. Der Store holt Bezugspunkte **beim Rechnen** (nicht beim Schreiben), liest bei Abweichung neu und rechnet neu, höchstens fünfmal.

**Tech Stack:** Reines JavaScript (ES-Module, kein Build), IndexedDB, `node --test`, `tsc` per JSDoc (`// @ts-check`), biome.

**Spec:** `docs/superpowers/specs/2026-12-04-pwa-einchecken-design.md`, Abschnitt „Teil 1 (PR 1)“. Issue #549 (wird geschlossen), Feature-Issue #582.

## Global Constraints

- Nur `pwa/` und Doku. Reines JavaScript ohne Build und ohne Abhängigkeiten.
- IndexedDB-`VERSION` bleibt 2: kein neuer Object Store, keine neue Datenbank.
- Kein neues Feld auf dem Draht, `PROTOCOL` bleibt 2. **Sichtbar ändert sich nichts.**
- Neue DOM-freie Module tragen `// @ts-check` in der ersten Zeile nach dem Dateikommentar; `store.js` und `sync.js` tragen es schon.
- Jede neue Laufzeitdatei unter `pwa/` steht in `PRECACHE` (`pwa/sw-core.js`); `pwa/test/shell.test.js` prüft das.
- Kommentare sagen, was gilt und warum, nicht wie es dazu kam (Root-`CLAUDE.md`, „Kommentare und Docstrings“).
- Fehlertexte für Menschen auf Deutsch.
- Ein Merge unter `pwa/` ist sofort bei allen Handys live (Pages): die bestehende Suite muss unverändert grün bleiben, außer an den in Task 4 genannten Stellen.
- Prüfen: `cd pwa && node --test`; `cd pwa && npm run typecheck`; biome nach `memory`-Hinweis auf einem sauberen Export (`git archive HEAD biome.json pwa relay tests | tar -x -C <tmp>`, dort `biome lint --error-on-warnings` mit dem in `.github/workflows/test.yml` gepinnten Binary).

## Review Focus

1. **Ein Adapter-Wrapper, der das zweite Argument von `batch` verschluckt**, schaltet die Bedingungen still ab (alles läuft, nur ungeschützt). Erwartet: jede Schicht reicht `{expect}` durch; ein Test mit aufzeichnendem Adapter zeigt, dass `setMeta` und `applyResponse` Bedingungen senden (Task 4, Task 6), und der Vault reicht sie durch (Task 3).
2. **Ein eigener Schreibvorgang desselben Tabs zwischen Rechnen und Schreiben** (z. B. `saveDay`, während `applyResponse` auf das Versiegeln wartet). Erwartet: er wird nicht überschrieben (Task 6, Test mit Schranke).
3. **Verschlüsselung an** (`encrypt: true`): versiegelte Datensätze tragen je Schreiben eine neue IV; der Vergleich läuft auf den rohen Werten. Erwartet: Bedingungen greifen genauso (Task 3, Task 4).
4. **Dauernder Wettlauf** (ein anderer Tab schreibt immer wieder). Erwartet: nach fünf Versuchen ein `StaleWriteError` mit deutschem Text; der Speicher des Tabs entspricht danach der Datenbank, nichts halb angewandt (Task 4, Task 6).
5. **Eingefrorener Store nach dem Trennen** (#499): ein später `setMeta`, `updateMeta` oder `applyResponse` schreibt nichts und ändert den Speicher nicht (Task 4, Task 6).

---

## Datei-Übersicht

| Datei | Rolle |
|---|---|
| `pwa/write-guard.js` (neu) | `StaleWriteError`, `sameRaw`, `createSeenRecords()`: die Bezugspunkte je Datensatz. Von `db.js` und `memory-adapter.js` geteilt. |
| `pwa/memory-adapter.js` | Attrappe: gemeinsamer Speicher (`createMemoryBackend`) und ein Adapter je „Tab“ mit eigenen Bezugspunkten. |
| `pwa/db.js` | IndexedDB-Adapter: `read`, `baseline`, bedingter `batch`. |
| `pwa/vault.js` | Reicht `read`/`baseline`/Bedingungen durch, versiegelt vorher; `migrate` bedingt. |
| `pwa/store.js` | `updateMeta(fn)`, `setMeta` darüber, Krankheit/Kategorien aus dem frischen Stand, `applyResponse` bedingt mit Neuversuch. |
| `pwa/sync.js` | Zähler `seq` aus dem gespeicherten Stand. |
| `pwa/sw-core.js` | `./write-guard.js` in `PRECACHE`. |
| `pwa/CLAUDE.md` | Module, „Krankheitstage: Abgleich“, „Mehrere Tabs (#277)“, „Lokale Verschlüsselung“. |

**Adapter-Vertrag (gilt ab Task 1 für alle Adapter und Wrapper):**

- `getAll(store) → Promise<{key, value}[]>` — wie heute; merkt sich danach für **diesen Store** genau die gelesenen Datensätze als Bezugspunkte (nicht gelesene Schlüssel gelten als nicht vorhanden).
- `read(store, key) → Promise<{ value: any, baseline: any }>` — liest einen Datensatz frisch; `value` ist `undefined`, wenn er fehlt. `baseline` ist der dazu gehörende Bezugspunkt. **Ändert die gemerkten Bezugspunkte nicht.**
- `baseline(store, key) → any` — synchron: der rohe Stand, den dieser Adapter zuletzt gelesen (`getAll`) oder selbst geschrieben hat; `undefined` = nicht vorhanden.
- `batch(ops, { expect = [] } = {}) → Promise<void>` — `expect` ist `{store, key, baseline}[]`. Weicht ein gespeicherter Datensatz von seinem `baseline` ab (`sameRaw` falsch), wird **nichts** geschrieben und `StaleWriteError` geworfen. Nach Erfolg gelten die geschriebenen Werte als Bezugspunkte (`delete` → nicht vorhanden).

---

### Task 1: Bezugspunkte und Speicher-Attrappe

**Files:**
- Create: `pwa/write-guard.js`
- Modify: `pwa/memory-adapter.js`, `pwa/sw-core.js` (`PRECACHE`)
- Test: `pwa/test/write-guard.test.js` (neu)

**Interfaces:**
- Produces:
  - `export class StaleWriteError extends Error` — `name = 'StaleWriteError'`, Text `'Der Speicher wurde gleichzeitig an anderer Stelle geändert.'`.
  - `export function sameRaw(a: any, b: any): boolean` — beide `undefined` → wahr; sonst `JSON.stringify(a) === JSON.stringify(b)`.
  - `export function createSeenRecords()` → `{ rememberStore(store: string, rows: {key: string, value: any}[]): void, rememberOps(ops: {store: string, op: 'put'|'delete', key: string, value?: any}[]): void, baseline(store: string, key: string): any }`. Gespeichert werden Kopien (`structuredClone`).
  - `export function createMemoryBackend()` → `{ entries: Map, meta: Map, reservations: Map }`.
  - `export function createMemoryAdapter(backend = createMemoryBackend())` → Adapter nach dem Vertrag oben (eigene `createSeenRecords()` je Aufruf).

- [ ] **Step 1: Write the failing tests** (`pwa/test/write-guard.test.js`)

```js
const two = () => { const backend = createMemoryBackend(); return [createMemoryAdapter(backend), createMemoryAdapter(backend), backend]; };
const META = (v) => ({ store: 'meta', op: 'put', key: 'meta', value: v });

test('a record another adapter changed since this one read it fails the condition and nothing is written', async () => {
  const [a, b, backend] = two();
  await a.getAll('meta');
  const base = a.baseline('meta', 'meta');
  await b.batch([META({ token: 'B' })]);
  await assert.rejects(a.batch([META({ token: 'A' }), { store: 'entries', op: 'put', key: '2026-10-07', value: { x: 1 } }],
    { expect: [{ store: 'meta', key: 'meta', baseline: base }] }), StaleWriteError);
  assert.deepEqual(backend.meta.get('meta'), { token: 'B' });
  assert.equal(backend.entries.has('2026-10-07'), false);
});
// weitere Tests, je mit diesen Zusicherungen:
// 'own writes become the baseline': a.batch(put X) → a.baseline = X; bedingter Batch mit diesem baseline gelingt.
// 'a record never read counts as absent': baseline undefined; gelingt, solange keiner ihn anlegt; nach b.batch(put) → StaleWriteError.
// 'getAll forgets records that are gone': a liest {D}; b löscht D; a.getAll('entries') → a.baseline('entries', D) === undefined.
// 'read returns the fresh value with its baseline and does not move the remembered one':
//    a.getAll; b schreibt; r = await a.read('meta','meta') → r.value = B-Stand, sameRaw(r.baseline, r.value);
//    a.baseline('meta','meta') bleibt der alte Stand.
// 'a baseline taken before an own write no longer holds after it': base = a.baseline; a.batch(put Y);
//    a.batch(put Z, {expect:[{…, baseline: base}]}) → StaleWriteError.
// 'without a condition a batch writes as before'.
// 'sameRaw': undefined/undefined wahr, undefined/{} falsch, gleiche Objekte wahr, andere Werte falsch.
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd pwa && node --test test/write-guard.test.js`
Expected: FAIL (`write-guard.js` fehlt, `createMemoryBackend` ist kein Export).

- [ ] **Step 3: Implement `pwa/write-guard.js` and extend `pwa/memory-adapter.js`**

`createMemoryAdapter` prüft alle `expect` gegen `backend` **vor** der ersten Operation; bestehende Aufrufer ohne Argument bekommen einen eigenen Speicher wie bisher. `./write-guard.js` in `PRECACHE` (nach `./db.js` bzw. alphabetisch zu den Nachbarn passend). `memory-adapter.js` bleibt außerhalb von `PRECACHE` (Testdatei).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd pwa && node --test test/write-guard.test.js test/shell.test.js`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pwa/write-guard.js pwa/memory-adapter.js pwa/sw-core.js pwa/test/write-guard.test.js
git commit -m "fix(pwa): Bezugspunkte für bedingtes Schreiben im Speicher-Adapter (Refs #549)"
```

---

### Task 2: IndexedDB-Adapter liest und schreibt bedingt

**Files:**
- Modify: `pwa/db.js`
- Test: `pwa/test/db.test.js` (Attrappe um `get` erweitern; `oncomplete` erst, wenn keine Anfrage der Transaktion mehr aussteht)

**Interfaces:**
- Consumes: `StaleWriteError`, `sameRaw`, `createSeenRecords` aus Task 1.
- Produces: der Adapter aus `openDatabase()` erfüllt den Adapter-Vertrag (`getAll`, `read`, `baseline`, `batch(ops, {expect})`).

- [ ] **Step 1: Write the failing tests** (`pwa/test/db.test.js`)

```js
test('a conditional batch writes when the expected records are unchanged', async () => {
  const { factory, data } = fakeFactory();
  const db = await openDatabase(factory);
  await db.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'A' } }]);
  await db.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'B' } }],
    { expect: [{ store: 'meta', key: 'meta', baseline: db.baseline('meta', 'meta') }] });
  assert.deepEqual(data.meta.get('meta'), { token: 'B' });
});
// 'a conditional batch aborts and writes nothing when another connection changed a record':
//    zwei openDatabase auf demselben fakeFactory (teilen `data`); erster liest, zweiter schreibt;
//    erster bedingt → rejects StaleWriteError, log.aborted === true, die übrigen ops des Batches nicht in `data`.
// 'read returns a fresh value and its baseline': nach fremdem Schreiben liefert read den neuen Wert,
//    baseline() bleibt beim gelesenen Stand.
```

- [ ] **Step 2: Run to verify failure**

Run: `cd pwa && node --test test/db.test.js`
Expected: FAIL (`read`/`baseline` fehlen, `expect` wird ignoriert).

- [ ] **Step 3: Implement in `pwa/db.js`**

`getAll` und `read` laufen in `readonly`-Transaktionen; `getAll` ruft danach `rememberStore`. `batch` ohne `expect` wie heute. Mit `expect`: in der `readwrite`-Transaktion zuerst je Bedingung ein `get(key)`; erst wenn alle geantwortet haben und alle `sameRaw` sind, die Operationen absetzen (im `onsuccess` der letzten Antwort, die Transaktion ist dann noch aktiv); bei einer Abweichung `transaction.abort()` und `StaleWriteError`. Nach `oncomplete` `rememberOps(ops)`. Dateikommentar oben um den Vertrag ergänzen.

- [ ] **Step 4: Run to verify pass**

Run: `cd pwa && node --test test/db.test.js`
Expected: PASS, auch alle bisherigen Tests der Datei.

- [ ] **Step 5: Commit**

```bash
git add pwa/db.js pwa/test/db.test.js
git commit -m "fix(pwa): IndexedDB-Adapter schreibt bedingt in einer Transaktion (Refs #549)"
```

---

### Task 3: Vault reicht Bedingungen durch; `migrate` bedingt

**Files:**
- Modify: `pwa/vault.js`
- Test: `pwa/test/vault.test.js`

**Interfaces:**
- Consumes: Adapter-Vertrag (Task 1/2), `StaleWriteError`.
- Produces: `createVaultAdapter(...)` erfüllt den Adapter-Vertrag: `read` öffnet `value` und reicht `baseline` (roh, versiegelt) unverändert durch; `baseline` delegiert an `inner`; `batch(ops, options)` versiegelt und gibt `options` an `inner.batch` weiter. `migrate()` schreibt mit Bedingung auf jeden Datensatz (Bezugspunkt aus seinem eigenen Lesen) und versucht es bei `StaleWriteError` höchstens fünfmal mit frischem Lesen, dann wirft es (`main()` loggt das schon und startet weiter).

- [ ] **Step 1: Write the failing tests**

```js
test('a conditional write over sealed records notices another tab', async () => {
  const backend = createMemoryBackend();
  const keys = memoryVaultKeyStore();
  const a = createVaultAdapter(createMemoryAdapter(backend), { keys, encrypt: true });
  const b = createVaultAdapter(createMemoryAdapter(backend), { keys, encrypt: true });
  await a.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'A' } }]);
  const base = a.baseline('meta', 'meta');
  await b.getAll('meta');
  await b.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'B' } }]);
  await assert.rejects(a.batch([{ store: 'meta', op: 'put', key: 'meta', value: { token: 'A2' } }],
    { expect: [{ store: 'meta', key: 'meta', baseline: base }] }), StaleWriteError);
  assert.deepEqual((await a.read('meta', 'meta')).value, { token: 'B' });
});
// 'migrate does not overwrite a record another tab wrote meanwhile': Schranke zwischen migrate-Lesen und -Schreiben
//    (Wrapper um den inneren Adapter); ein zweiter Adapter schreibt dort `meta`; nach migrate liefert getAll
//    den Wert des anderen Tabs; ein zweites migrate versiegelt ihn.
```

- [ ] **Step 2: Run to verify failure**

Run: `cd pwa && node --test test/vault.test.js`
Expected: FAIL.

- [ ] **Step 3: Implement in `pwa/vault.js`**

Der Kommentar zu `migrate` („Lücke, die vor dem Einschalten … zu schließen ist“) wird zur Aussage, was jetzt gilt. Die offene Reihenfolge in `batch` (`sealOps`) bleibt unangetastet.

- [ ] **Step 4: Run to verify pass**

Run: `cd pwa && node --test test/vault.test.js`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pwa/vault.js pwa/test/vault.test.js
git commit -m "fix(pwa): Vault reicht Bedingungen durch, migrate überschreibt nichts Neueres (Refs #549)"
```

---

### Task 4: `Store.updateMeta` – Meta feldweise auf den frischen Stand

**Files:**
- Modify: `pwa/store.js`
- Test: `pwa/test/store.test.js` (neue Tests; Wrapper in `gatedAdapter` und den anderen Test-Adaptern der Datei reichen `read`, `baseline` und das zweite Argument von `batch` durch; ein bestehender Test wird angepasst, s. Step 1)

**Interfaces:**
- Consumes: Adapter-Vertrag, `StaleWriteError` (Task 1).
- Produces:
  - `export const MAX_WRITE_ATTEMPTS = 5`
  - `async updateMeta(fn: (fresh: Meta) => Partial<Meta>): Promise<Meta>` — liest `read('meta','meta')`, normalisiert wie `load()` (Standardwerte, `sick_capable`, `cleanSickRecords`; als Funktion `normalizeMeta(stored)` herausgezogen und von `load()` mitbenutzt), wendet die **Zähler-Regel** an (gleicher `key` wie im Speicher und Speicher-`seq` größer → `seq`, `token`, `token_expires_at` aus dem Speicher: der Zähler sinkt nie), ruft `fn(structuredClone(fresh))`, schreibt `{...fresh, ...patch}` mit `expect: [{store:'meta', key:'meta', baseline}]` (Bezugspunkt aus dem `read`). Bei `StaleWriteError` von vorn, höchstens `MAX_WRITE_ATTEMPTS`, dann wirft es den letzten. Erfolg: `this._meta` = geschriebener Stand, Rückgabe eine Kopie. Wirft `fn`, wird nichts geschrieben. `fn` kann mehrmals laufen und hat keine Seiteneffekte.
  - `async setMeta(patch)` — mischt den Patch **sofort** in den Speicher (wie heute, für synchrone Leser wie `box_have`), dann `updateMeta(() => patch)`.
  - `freeze()` setzt zusätzlich `this._frozen = true`; `updateMeta` liefert dann `getMeta()` ohne Lesen und Schreiben.
  - `_commit(ops, { expect = [] } = {})` reicht `expect` an `adapter.batch` und merkt sich jeden laufenden Schreibvorgang in `this._inflight` (Set von Promises); `async _settle()` wartet, bis keiner mehr läuft (auch solche, die währenddessen dazukommen). Wird in Task 6 gebraucht.
  - `markSick`, `clearSick`, `markSickError`, `saveCategories`, `markSettingsError` rechnen in `fn` aus `fresh` (auch ihre Prüfungen auf `sick_capable`, `settings_writable`, `defaults` und die Versionsvergleiche).

- [ ] **Step 1: Write the failing tests** (`pwa/test/store.test.js`, neuer Abschnitt „Meta bedingt schreiben (#549)“)

Helfer: `async function tabs(n = 2)` baut `n` Stores über `createMemoryAdapter(backend)` mit gemeinsamem `backend`, alle geladen; `fresh(backend)` lädt einen neuen Store zum Nachsehen.

```js
test('a stale tab writing one field leaves the field another tab wrote', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.setMeta({ note_display: 'inline' });
  await a.setMeta({ shift_step_minutes: 30 });                         // a kennt note_display nicht
  const meta = (await fresh(backend)).getMeta();
  assert.deepEqual([meta.note_display, meta.shift_step_minutes], ['inline', 30]);
});
// 'two tabs reporting sick days at once keep both': beide mit sick_capable; a.markSick(D1), b.markSick(D2) → beide in fresh.
// 'saving categories builds on the stored block': b.saveCategories(...) → a.saveCategories(...) →
//    categories_edit.dirty_version === 2 (nicht 1), Kategorien von a.
// 'the counter never goes down within one pairing': a hat seq 7; im backend steht (fremd geschrieben) seq 5, gleicher key →
//    a.setMeta({ note_display: 'inline' }) → backend und a.getMeta() haben seq 7 und a's token.
// 'another pairing in storage wins over a stale tab': backend hat key N → a.setMeta(...) → a.getMeta().key === N.
// 'setMeta changes memory at once, before the write has arrived': Schranke an batch; getMeta().box_have sofort neu.
// 'updateMeta gives up after MAX_WRITE_ATTEMPTS and writes nothing': Adapter, dessen bedingter batch immer
//    StaleWriteError wirft → rejects StaleWriteError mit deutschem Text; batch 5× gerufen; getMeta() unverändert.
// 'a frozen store neither reads nor writes on updateMeta': nach freeze() → kein Adapter-Aufruf, getMeta() unverändert.
// 'setMeta sends a condition on the meta': aufzeichnender Adapter → letzter batch-Aufruf hat expect mit store 'meta'.
// 'with encryption on a stale tab still keeps the other tab's field': wie der erste Test, Stores über
//    createVaultAdapter(createMemoryAdapter(backend), { keys, encrypt: true }) mit gemeinsamem memoryVaultKeyStore().
```

**Angepasster bestehender Test:** `kept meta keeps its own counter when the other one belongs to another pairing or is not newer` wird zu zwei Tests mit den neuen Erwartungen: andere Kopplung im Speicher → nach `markSick` gilt **deren** `key`, `seq`, `token` (der Schreibvorgang baut jetzt auf dem frischen Stand auf); gleiche Kopplung, älterer Zähler → `seq` und `token` des Tabs bleiben (Zähler-Regel). Die übrigen #564-Tests bleiben unverändert grün.

- [ ] **Step 2: Run to verify failure**

Run: `cd pwa && node --test test/store.test.js`
Expected: die neuen Tests FAIL (`updateMeta` fehlt, stale Tab überschreibt), der Rest PASS.

- [ ] **Step 3: Implement in `pwa/store.js`**

Den Dateikommentar oben (Absatz „Jede mutierende Methode …“) um die Regel ergänzen: die Meta schreibt nur `updateMeta`, bedingt auf den frischen Stand.

- [ ] **Step 4: Run to verify pass, typecheck**

Run: `cd pwa && node --test && npm run typecheck`
Expected: alles PASS, `tsc` ohne Fehler.

- [ ] **Step 5: Commit**

```bash
git add pwa/store.js pwa/test/store.test.js
git commit -m "fix(pwa): Meta feldweise auf den frischen Stand schreiben (Refs #549)"
```

---

### Task 5: Zähler `seq` aus dem gespeicherten Stand

**Files:**
- Modify: `pwa/sync.js` (`_unpairOnce` und der Abgleich, heute `const seq = meta.seq + 1; await this._store.setMeta({ seq });`)
- Test: `pwa/test/sync.test.js`

**Interfaces:**
- Consumes: `Store.updateMeta` (Task 4).
- Produces: beide Stellen `const { seq } = await this._store.updateMeta((m) => ({ seq: m.seq + 1 }));` und verwenden diesen Wert für die Anfrage.

- [ ] **Step 1: Write the failing test**

```js
test('the request counter counts on from the stored meta, not from a stale memory', async () => {
  // SyncClient mit locks: null (kein Neuladen vor dem Abgleich), Speicher des Stores mit seq 3,
  // ein zweiter Store über denselben backend setzt seq 5 (gleiche Kopplung).
  // Erwartung: die Anfrage trägt seq 6; danach steht im backend seq 6.
});
```

- [ ] **Step 2: Run to verify failure**

Run: `cd pwa && node --test test/sync.test.js`
Expected: FAIL (Anfrage trägt seq 4).

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run to verify pass**

Run: `cd pwa && node --test && npm run typecheck`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pwa/sync.js pwa/test/sync.test.js
git commit -m "fix(pwa): Anfragezähler aus dem gespeicherten Stand (Refs #549)"
```

---

### Task 6: `applyResponse` schreibt bedingt

**Files:**
- Modify: `pwa/store.js`
- Test: `pwa/test/store.test.js`

**Interfaces:**
- Consumes: `_commit(ops, {expect})`, `_settle()`, `MAX_WRITE_ATTEMPTS`, `this._frozen` (Task 4); `adapter.baseline` (Task 1).
- Produces: `applyResponse(parsed, snapshot, today)` mit unveränderter Signatur und unveränderten Regeln für jeden einzelnen Datensatz.

Ablauf: die bisherige Rechnung bleibt (sie ändert wie heute den Speicher und sammelt `ops`). **Unmittelbar danach, synchron und vor dem ersten `await`,** je Datensatz aus `ops` (ohne Doppelte) den Bezugspunkt `adapter.baseline(store, key)` holen und als `expect` mitschicken. Bei `StaleWriteError`: `await this._settle()`, `await this.load()` (ersetzt den Speicher vollständig aus der Datenbank, weil nichts Eigenes mehr aussteht), dann neu rechnen, höchstens `MAX_WRITE_ATTEMPTS`; nach dem letzten Versuch ebenso `_settle()` und `load()`, dann den Fehler werfen. Andere Fehler wie heute (der Speicher ist dem Speicher voraus). Eingefroren: sofort zurück, ohne Speicher oder Datenbank anzufassen.

- [ ] **Step 1: Write the failing tests** (Abschnitt „Abgleich bedingt anwenden (#549)“)

```js
test('a day another tab saved while the request was out is not overwritten by the response', async () => {
  const { stores: [a, b], backend } = await tabs();
  await b.saveDay('2026-10-07', [SLOT]);                                // b, während a's Anfrage unterwegs ist (a hat nichts gesendet)
  await a.applyResponse(parsedResponse({ entries: { '2026-10-07': remoteDay() } }), emptySnapshot(), TODAY);
  const day = (await fresh(backend));
  assert.deepEqual(day.getDay('2026-10-07').slots, [SLOT]);
  assert.ok(day.dirtyDates().includes('2026-10-07'));
});
// 'a clean day in the inner window another tab edited meanwhile is not deleted': Antwort ohne D, b bearbeitet D → bleibt.
// 'a day another tab created that the response also brings keeps the other tab's version'.
// 'a reservation another tab saved during the request survives'.
// 'a meta field another tab wrote during the request survives, and the response still applies':
//    b.setMeta({ note_display: 'inline' }) → nach a.applyResponse: fresh hat note_display 'inline' und token 'T1'.
// 'an own saveDay between computing and writing is not overwritten': Schranke vor a's batch der Antwort,
//    a.saveDay(D) läuft durch, Schranke öffnen → D trägt den eigenen Stand und ist dirty.
// 'after MAX_WRITE_ATTEMPTS the response is not applied and memory equals storage': Adapter mit immer
//    abweichendem Bezugspunkt → rejects StaleWriteError; a.getMeta().token bleibt 'T0'; a's Tage = fresh's Tage.
// 'applyResponse sends a condition for every record it writes or deletes': aufzeichnender Adapter.
// 'a frozen store ignores a late response'.
```

`TODAY`, `RES_TODAY`, `parsedResponse`, `remoteDay`, `SLOT`, `emptySnapshot` sind die vorhandenen Helfer der Datei; für Reservierungen `emptySnapshot(store.snapshotReservations())` und `RES_TODAY` wie in den bestehenden Reservierungs-Tests.

- [ ] **Step 2: Run to verify failure**

Run: `cd pwa && node --test test/store.test.js`
Expected: die neuen Tests FAIL.

- [ ] **Step 3: Implement in `pwa/store.js`**

Docstring von `applyResponse` um eine Zeile ergänzen: bedingt, bei Abweichung neu laden und neu rechnen.

- [ ] **Step 4: Run to verify pass**

Run: `cd pwa && node --test && npm run typecheck`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pwa/store.js pwa/test/store.test.js
git commit -m "fix(pwa): Abgleich schreibt nur, was seit dem Rechnen unverändert ist (Refs #549)"
```

---

### Task 7: Doku und Gesamtprüfung

**Files:**
- Modify: `pwa/CLAUDE.md`

- [ ] **Step 1: `pwa/CLAUDE.md` nachziehen**
  - **Module:** `write-guard.js` aufnehmen (Bezugspunkte, `StaleWriteError`); bei `store.js` den Adapter-Vertrag (`getAll`, `read`, `baseline`, `batch(ops, {expect})`) und `createMemoryBackend` für Tests mit mehreren Tabs.
  - **„Krankheitstage: Abgleich“**, Punkt „Speicher in der Meta“: der offene Punkt entfällt; die Meta wird feldweise und bedingt geschrieben (`updateMeta`).
  - **„Mehrere Tabs (#277)“**: Meta und `applyResponse` schreiben bedingt; offen bleiben die übrigen Schreibwege eines veralteten Tabs für Tage und Reservierungen (Tag speichern, leeren, Reservierung speichern). Zähler-Regel (sinkt nie innerhalb einer Kopplung) erwähnen.
  - **„Lokale Verschlüsselung“**: die Lücke von `migrate` ist geschlossen; die Reihenfolge in `vault.batch` bleibt offen (für die Meta durch die Bedingung abgedeckt, für Tage und Reservierungen nicht).
  - `docs/known-limitations.md` nennt diese Grenze nicht (geprüft), bleibt unverändert.

- [ ] **Step 2: Gesamtprüfung**

Run: `cd pwa && node --test && npm run typecheck`
Expected: PASS, `tsc` ohne Fehler.

Run (Repo-Root, `.venv`): `.venv/bin/python -m pytest -q tests/test_mobile_contract.py tests/test_pwa_pages.py tests/test_mobile_reservation_pause_e2e.py tests/test_mobile_sick_e2e.py tests/test_mobile_relay_e2e.py`
Expected: PASS (die Probes in `tests/*.mjs` nutzen `createMemoryAdapter()` ohne Argument).

Run: biome wie unter „Global Constraints“.
Expected: keine Befunde.

- [ ] **Step 3: Im Browser mit zwei Tabs prüfen** (Dev-Server `python scripts/pwa_devserver.py --reservations`, Chromium, Tipps in `pwa/CLAUDE.md` „Entwickeln und prüfen“)

Koppeln in Tab A, Tab B öffnen. In B „Bedienung › Notizen“ umstellen, danach in A (ohne Neuladen) „Zeiten verschieben“ umstellen; beide Tabs neu laden: beide Einstellungen stehen. In B einen Tag speichern, in A abgleichen: der Tag aus B bleibt und geht beim nächsten Abgleich hinaus. Ergebnis im PR-Text festhalten.

- [ ] **Step 4: Commit**

```bash
git add pwa/CLAUDE.md
git commit -m "docs(pwa): bedingtes Schreiben von Meta und Abgleich beschreiben (Refs #549)"
```

PR erst nach Rückfrage (Ablauf des Nutzers): Titel „PWA: Meta und Abgleich bedingt schreiben“, Text mit `Closes #549`, `Refs #582`, Ergebnis der Browser-Prüfung, Attribution laut Systemhinweis.
