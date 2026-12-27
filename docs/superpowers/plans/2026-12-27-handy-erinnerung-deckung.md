# Deckung von Erinnerungen durch das Handy – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Desktop-Toast entfällt nur noch, wenn das Handy die Erinnerung nach allem, was der Desktop weiß, haben kann.

**Architecture:** Die Entscheidung bleibt Tk-frei in `mobile_reminders.phone_covers` und bekommt zwei Frische-Bedingungen. Die Web-App meldet im Teil `push` der Abgleich-Anfrage „aus“, der Desktop löscht dann das Relay-Geheimnis. `MobileService._maintain_keys` vergisst lange abgelaufene Geräte.

**Tech Stack:** Python 3.12, pytest; PWA in reinem JavaScript, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-27-handy-erinnerung-deckung-design.md`

**Nach dem Review geändert:** `phone_covers` nimmt `stamps` statt `reservation_stamp` (die Ist-Zeit des Tages zählt mit), der letzte Abgleich ist `last_pull_at` (`sync_times`), und `ReservationStore.save` lässt den Stempel eines unveränderten Tages stehen. Maßgeblich ist die Spec.

## Global Constraints

- Schlimmstenfalls zwei Meldungen, nie keine: unlesbar, unbekannt oder in der Zukunft heißt „nicht abgedeckt“.
- `COVER_DAYS = 14`; gleich `mobile_sync.WINDOW_AHEAD_DAYS` und `HORIZON_DAYS` in `pwa/reminders-plan.js`.
- `PROTOCOL` bleibt 2, alle Felder additiv; `push` nur im ersten Päckchen und nur an einen Desktop, der `reminders` sendet.
- Nie ein Relay-Geheimnis oder einen Gerätenamen loggen; `phone_covers` liest nur Speicher (UI-Thread).
- Kommentare nennen das Warum, keine Historie. Kein Versionsbump, kein CHANGELOG-Eintrag.
- Python-Tests mit `/home/sven/projects/Zeiterfassung/.venv/bin/python -m pytest`, PWA-Tests mit `node --test` in `pwa/`, beides aus dem Worktree.
- Commits enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, ohne Session-Link.

## Review Focus

- Reservierung ohne oder mit kaputtem `modified_at`: der Toast kommt (Task 1).
- Zwei Handys, eines aktuell, eines seit Wochen still: das aktuelle deckt ab, das stille nicht (Task 1).
- Der Browser antwortet auf die Abo-Abfrage nicht: der Abgleich läuft trotzdem und meldet „aus“ (Task 3).
- Trennen des Handys: das Ausschalten dabei löst keinen Abgleich aus, der die Abmeldung in der Relay-Box ersetzte (Task 3).
- Gerätedatei beim Start gesperrt: nichts wird vergessen (Task 4).

---

### Task 1: Frische-Prüfung am Desktop

**Files:**
- Modify: `src/mobile_reminders.py` (`phone_covers`), `src/reservations.py`, `src/ui.py` (`_phone_covers`), `src/reminder_scheduler.py`, `src/send_reminder_scheduler.py`, `src/CLAUDE.md`, `docs/known-limitations.md`
- Test: `tests/test_mobile_reminders.py`, `tests/test_reservations.py`, `tests/test_reminder_scheduler.py`, `tests/test_send_reminder_scheduler.py`, `tests/test_mobile_wiring.py`

**Interfaces (Produces):**
- `mobile_reminders.COVER_DAYS = 14`
- `phone_covers(settings, last_syncs: Collection[str], kind, *, now: str, reservation_stamp: str | None = None) -> bool` — `last_syncs`: `last_seen` der gekoppelten Handys mit bekanntem Geheimnis; `now`: UTC-Stempel; `reservation_stamp`: `None` = hängt an keiner Reservierung (nur bei `kind="send"` erlaubt, bei `"reservation"` gilt `None` als unbekannt).
- `ReservationStore.stamp(date_str: str) -> str` — `modified_at` des lebenden Tages, sonst `""`.
- Rückruf der Scheduler: `phone_covers(kind, date_str=None)`; `date_str` ist der ISO-Tag der Reservierung.

- [ ] **Step 1: Tests für `phone_covers`.** Der Helfer `covers` bekommt `last_syncs=("2026-12-20T10:00:00Z",)`, `now="2026-12-27T10:00:00Z"`, `stamp="2026-12-20T09:00:00Z"`; die bestehenden Tests ziehen auf ihn um. Neu:

```python
@pytest.mark.parametrize("last_sync, expected", [
    ("2026-12-13T00:00:00Z", True),      # 14 Kalendertage
    ("2026-12-12T23:59:59Z", False),     # 15
    ("2026-12-27T10:00:01Z", False),     # Zukunft
    ("", False), ("kaputt", False)])
@pytest.mark.parametrize("kind", ["reservation", "send"])
def test_only_a_recent_sync_covers(tmp_path, kind, last_sync, expected):
    assert covers(tmp_path, kind=kind, last_syncs=(last_sync,), stamp="2026-12-01T00:00:00Z") is expected

@pytest.mark.parametrize("stamp, expected", [
    ("2026-12-20T09:59:59Z", True), ("2026-12-20T10:00:00Z", True),
    ("2026-12-20T10:00:01Z", False), ("", False), ("kaputt", False)])
@pytest.mark.parametrize("kind", ["reservation", "send"])
def test_a_reservation_changed_after_the_sync_is_not_covered(tmp_path, kind, stamp, expected):
    assert covers(tmp_path, kind=kind, stamp=stamp) is expected

def test_only_the_monthly_send_reminder_needs_no_reservation(tmp_path):
    assert covers(tmp_path, kind="send", stamp=None) is True
    assert covers(tmp_path, kind="reservation", stamp=None) is False

def test_one_phone_must_meet_both_conditions(tmp_path):
    old, fresh = "2026-12-01T10:00:00Z", "2026-12-26T10:00:00Z"
    assert covers(tmp_path, last_syncs=(old, fresh), stamp="2026-12-25T00:00:00Z") is True
    assert covers(tmp_path, last_syncs=(old, "2026-12-20T10:00:00Z"), stamp="2026-12-25T00:00:00Z") is False

def test_the_days_are_counted_in_local_time(tmp_path, monkeypatch):
    monkeypatch.setattr("src.time_utils.local_zone", lambda: ZoneInfo("Europe/Berlin"))
    # 23:30 UTC ist in Berlin schon der 13.12.
    assert covers(tmp_path, last_syncs=("2026-12-12T23:30:00Z",), stamp="2026-12-01T00:00:00Z") is True

def test_the_cover_window_is_the_horizon_of_the_phone():
    source = (ROOT / "pwa" / "reminders-plan.js").read_text(encoding="utf-8")
    assert COVER_DAYS == WINDOW_AHEAD_DAYS == int(re.search(r"HORIZON_DAYS = (\d+);", source)[1])
```

- [ ] **Step 2: Tests für Store und Scheduler.**
  - `ReservationStore.stamp`: Stempel nach `save`, `""` für unbekannten und gelöschten Tag.
  - Die Attrappen der Scheduler-Tests nehmen `(kind, date_str=None)` an. Aufzeichnen: Reservierungs-Erinnerung fragt `("reservation", "2026-07-02")`, tagesbezogene Sende-Erinnerung `("send", "2026-07-02")`, monatliche `("send", None)`.
  - `tests/test_mobile_wiring.py`: der Rumpf von `_phone_covers` enthält zusätzlich `last_seen` und `.stamp(`.
- [ ] **Step 3: Laufen lassen.** `pytest tests/test_mobile_reminders.py tests/test_reservations.py tests/test_reminder_scheduler.py tests/test_send_reminder_scheduler.py tests/test_mobile_wiring.py` → neue Tests scheitern.
- [ ] **Step 4: Umsetzen.** Tage über `time_utils.local_date_of_iso` zählen, Form über `is_utc_stamp` prüfen, danach Stempel als Strings vergleichen. `App._phone_covers(kind, date_str=None)` sammelt `last_seen` der nicht widerrufenen Geräte mit Geheimnis und reicht `utc_now_iso()` und, mit `date_str`, `self.reservation_store.stamp(date_str)` weiter.
- [ ] **Step 5: Laufen lassen** → grün.
- [ ] **Step 6: Doku.** `docs/known-limitations.md`, „Der Desktop-Toast entfällt nur mit Sicherheit“: die beiden neuen Bedingungen und die bleibenden Grenzen aus der Spec. `src/CLAUDE.md`, „Erinnerungen reisen additiv mit“: ein Satz zur Frische.
- [ ] **Step 7: Commit** `fix(erinnerungen): Toast nur unterdrücken, wenn das Handy den Stand kennt`

### Task 2: Der Desktop versteht „aus“

**Files:**
- Modify: `src/mobile_reminders.py`, `src/mobile_sync.py` (`SyncRequest`, `parse_request`), `src/mobile_routes.py` (`_file_relay_secret`), `pwa/test/fixtures/reminders-contract.json`, `src/CLAUDE.md`
- Test: `tests/test_mobile_reminders.py`, `tests/test_mobile_sync.py`, `tests/test_mobile_routes.py`, `tests/test_mobile_contract.py`

**Interfaces (Produces):**
- `mobile_reminders.push_disabled(raw: object) -> bool` — `True` nur für ein Objekt mit `enabled` genau `False`.
- `SyncRequest.push_disabled: bool = False`
- Fixture-Schlüssel `request_push_off`: `{"enabled": false}`

- [ ] **Step 1: Tests schreiben.**
  - `push_disabled`: `{"enabled": False}` und `{"enabled": False, "relay_secret": SECRET}` → `True`; `None`, `{}`, `[]`, `{"enabled": True}`, `{"enabled": 0}`, `{"enabled": None}`, `{"relay_secret": SECRET}` → `False`.
  - `parse(push={"enabled": False, "relay_secret": SECRET})`: `push_disabled is True`, `relay_secret is None`.
  - Route (`FakeRelayStore` bekommt `remove(device_id)`): zwei Geräte mit Geheimnis, „aus“ von einem → nur dessen Eintrag fehlt, Status 200. Scheitert `remove` mit `OSError`, ist der Status 200 und das Geheimnis nicht im Log. Ohne `push` bleibt der Eintrag stehen.
  - Vertrag: `push_disabled(load("reminders-contract.json")["request_push_off"]) is True`.
- [ ] **Step 2: Laufen lassen.** `pytest tests/test_mobile_reminders.py tests/test_mobile_sync.py tests/test_mobile_routes.py tests/test_mobile_contract.py` → neue Tests scheitern.
- [ ] **Step 3: Umsetzen.** „Aus“ gewinnt schon in `parse_request`. In der Route läuft das Entfernen an derselben Stelle wie das Ablegen (nach der Gerätesperre), mit derselben Fehlerbehandlung. Kein Aufruf am Relay: das Objekt löscht das Handy.
- [ ] **Step 4: Laufen lassen** → grün. `src/CLAUDE.md` nachziehen.
- [ ] **Step 5: Commit** `fix(mobil): Desktop vergisst das Relay-Geheimnis, wenn das Handy Push ausschaltet`

### Task 3: Die Web-App meldet „aus“

**Files:**
- Modify: `pwa/sync.js`, `pwa/app.js` (Konstruktor, `setPush`), `pwa/CLAUDE.md` („Feature-Erkennung“)
- Test: `pwa/test/sync.test.js`, `pwa/test/push-wiring.test.js`

**Interfaces:**
- Consumes: Fixture `request_push_off` aus Task 2.
- Produces: `SyncClient.setPushProbe(probe: () => Promise<boolean>)`; ohne Probe gilt „nicht aktiv“.

- [ ] **Step 1: Tests schreiben.** `pushOf(setup)` ruft `client.setPushProbe(setup.probe)`, falls gesetzt; der bestehende Test zum Geheimnis setzt `probe: async () => true`.

```js
test('a phone without active notifications says so instead of sending its secret', async () => {
  const contract = fixture('reminders-contract.json');
  const secret = contract.request_push.relay_secret;
  const off = contract.request_push_off;
  const failing = async () => { throw new Error('gesperrt'); };
  assert.deepEqual((await pushOf({ block: REMINDERS, secret, probe: async () => false })).push, off);
  assert.deepEqual((await pushOf({ block: REMINDERS, secret, probe: failing })).push, off);
  assert.deepEqual((await pushOf({ block: REMINDERS, secret })).push, off);
  assert.deepEqual((await pushOf({ block: REMINDERS, secret: '', probe: async () => true })).push, off);
  assert.ok(!('push' in await pushOf({ block: undefined, secret, probe: async () => false })));
});
```

  Dazu: bei zwei Päckchen trägt nur das erste `push`. `push-wiring.test.js`: die Probe in `app.js` läuft über `capped(() => this.pushState())` und vergleicht mit `'on'`; `setPush` ruft nach `disablePush()` `this.trigger('manual')`; der Rumpf von `disablePush` enthält kein `trigger(`.
- [ ] **Step 2: Laufen lassen.** In `pwa/`: `node --test test/sync.test.js test/push-wiring.test.js` → neue Tests scheitern.
- [ ] **Step 3: Umsetzen.** In `_runOnce` die Probe vor dem Hochzählen von `seq` abfragen, nur bei `first && meta.reminders`; ein Fehler gilt als `false`. `capped` begrenzt die Abfrage auf 2 s. Der Abgleich beim Ausschalten steht in `setPush`, nicht in `disablePush`: das ruft auch das Trennen.
- [ ] **Step 4: Laufen lassen.** `node --test` in `pwa/` → grün; `npm run typecheck` in `pwa/` ohne Meldung.
- [ ] **Step 5: `pwa/CLAUDE.md`** nachziehen: wann `relay_secret`, wann `{enabled: false}`.
- [ ] **Step 6: Commit** `fix(pwa): dem Desktop melden, wenn Benachrichtigungen aus sind`

### Task 4: Abgelaufene Handys vergessen

**Files:**
- Modify: `src/mobile_service.py` (`_maintain_keys`), `docs/known-limitations.md`, `src/CLAUDE.md`
- Test: `tests/test_mobile_service.py`

- [ ] **Step 1: Tests schreiben** (Fixture `relay`; `expires_at` von `phone-aaaa` auf `2026-01-01T00:00:00Z` setzen):
  - `test_maintaining_the_keys_forgets_long_expired_devices`: danach nur noch `phone-bbbb` im Gerätespeicher, in den Schlüsseln und in den Geheimnissen; der Box-Aufräumer wurde mit `None` gerufen, als der Datensatz schon weg war; `calls == []` (kein Aufruf am Relay).
  - `test_a_recently_expired_device_is_kept`: 29 Tage abgelaufen → alles bleibt.
  - `test_forgetting_logs_only_the_number`: Name und ID stehen nicht im Log.
  - Der bestehende Test zur nicht gelesenen Gerätedatei prüft zusätzlich, dass `prune` nicht gerufen wird.
- [ ] **Step 2: Laufen lassen.** `pytest tests/test_mobile_service.py` → die neuen Tests scheitern.
- [ ] **Step 3: Umsetzen.** Neue erste Stufe `"forget"` vor `"retain"`: `prune(self._context.now())` unter `devices_lock`, bei Treffern eine INFO-Zeile mit der Anzahl.
- [ ] **Step 4: Laufen lassen.** `pytest tests/test_mobile_service.py tests/test_mobile_store.py tests/test_relay_service.py` → grün.
- [ ] **Step 5: Doku.** `docs/known-limitations.md`: die Aussage zum Vergessen stimmt jetzt; ergänzen, dass eine Uhr, die um Wochen vorgeht, gültige Handys treffen kann. `src/CLAUDE.md`: die Stufe nennen.
- [ ] **Step 6: Commit** `fix(mobil): lange abgelaufene Handys beim Start vergessen`

### Task 5: Gesamtprüfung, Review, PR

- [ ] **Step 1:** Volle Python-Suite in sechs parallelen Teilen, `node --test` in `pwa/`, `ruff check .`, `pyright`, `npm run typecheck` in `pwa/`. Erwartet: grün, bei `pyright` lokal nur die fünf Meldungen zu `websockets`.
- [ ] **Step 2:** Kritisches Review durch einen frischen Fable-Agenten über `git diff origin/master...HEAD`, mit Spec, Plan und Review Focus. Berechtigte Befunde beheben (Test zuerst), Step 1 wiederholen.
- [ ] **Step 3:** Issue mit den vier Fällen, Push, PR mit `Closes #<Issue>`. „Im Pre-Release prüfen“ aus dem Abschnitt „Umfang“ der Spec, dazu: Erinnerung am Desktop unterdrückt weiterhin, wenn das Handy frisch abgeglichen ist.
- [ ] **Step 4:** CI abwarten, Ergebnis melden. Gemergt wird vom Nutzer; die Web-App ist damit sofort live.
