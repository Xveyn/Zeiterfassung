# PWA: Löschen und Ändern kommen sicher am Desktop an — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eine Löschung oder Änderung vom Handy kommt am Desktop an und bleibt, oder das Handy zeigt, dass sie abgelehnt wurde (#566, #565, #610, #584).

**Architecture:** Am Desktop misst die Zukunftsprüfung der Reservierungen gegen Uhr **und** gespeicherten Stempel; `merge_phone` lässt einen gelöschten Tag mit Stempel in der Zukunft den Tag nicht sperren; `phone_records` verwirft Löschungen unbekannter Krankheitstage. In der PWA schreibt Löschen immer einen Tombstone, ein abgelehnter Tombstone wird verworfen, und „gesendet und unverändert“ vergleicht zusätzlich den Stempel.

**Tech Stack:** Python 3.12, pytest; reines JavaScript (ES-Module), `node --test`; Ende-zu-Ende über `tests/*_probe.mjs`.

**Spec:** `docs/superpowers/specs/2026-12-14-pwa-loeschen-stempel-design.md`

## Global Constraints

- `PROTOCOL` bleibt 2, kein neues Feld auf dem Draht, keine neue Oberfläche, keine neuen Texte.
- Die PWA ist mit dem Merge live, der Desktop erst mit dem Release: gegen einen älteren Desktop darf keine Reservierungs-Änderung still verloren gehen, die heute sichtbar abgelehnt wird.
- Toleranzen unverändert: `CLOCK_SKEW_LIMIT` 15 Minuten (Desktop), `FUTURE_LIMIT_MS` 14 Minuten (PWA).
- Ablehnungstext unverändert: `Reservierung <Datum>: modified_at liegt in der Zukunft.`
- Kein Log nennt Daten oder Minuten von Krankheitstagen.
- Kommentare sagen das Warum, keine Historie; Anker nur als `(#NNN)`. Docstrings in der Regel höchstens acht Zeilen.
- `src/mobile_*.py` und `src/reservations.py` bleiben vollständig annotiert (`ruff check .`, `npx pyright@1.1.411`); `pwa/store.js` trägt `// @ts-check`.
- Commits enden mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **PWA-Tests auf Windows:** Mit CRLF in der Arbeitskopie scheitern Quelltext-Tests in `layout`, `checkin-wiring`, `push-wiring` u. a. ohne unser Zutun. Einzeldateien (`store`, `sync`, `compat`) laufen direkt; die ganze Suite läuft in einer LF-Kopie (Task 6). Ausgangslage dort: 1907 grün.

## Review Focus

1. Reservierung löschen und vor dem nächsten Abgleich gleich neu anlegen, Desktop-Stempel in der Zukunft → die neuen Zeiten kommen an. Test in Task 3.
2. Krankheitstag entfernen und vor dem Abgleich wieder melden → der Tag geht lebend hinaus. Test in Task 4.
3. Gespeicherter Desktop-Stempel unlesbar oder kein Text → bisherige Regel, kein Absturz. Test in Task 1.
4. Nur **ein** Tag trägt einen Stempel in der Zukunft, ein anderer Tag der Anfrage sendet einen ebensolchen → weiter abgelehnt. Test in Task 1.
5. Reservierungen am Desktop ausgeschaltet → Anfrage wird wie bisher angenommen, gespeicherte Stempel spielen keine Rolle. Abgedeckt durch `test_reservations_are_ignored_when_the_feature_is_off`.

---

### Task 1: Desktop nimmt Änderungen an einem Tag mit Stempel in der Zukunft an (#565)

**Files:**
- Modify: `src/mobile_reservations.py` (`_parse_day`, `parse_reservations`, neuer Helfer)
- Modify: `src/mobile_sync.py:173` (`parse_request`)
- Modify: `src/mobile_routes.py:375`
- Modify: `src/CLAUDE.md` (Absatz „Reservierungen reisen additiv mit“)
- Test: `tests/test_mobile_reservations.py`, `tests/test_mobile_routes.py`

**Interfaces:**
- Produces: `mobile_reservations.day_stamps(stored: Mapping[str, Mapping[str, Any]]) -> dict[str, object]` (Datum → gespeicherter `modified_at`, ungeprüft); `parse_reservations(..., stored_stamps: Mapping[str, object] | None = None)`; `parse_request(..., stored_stamps: Mapping[str, object] | None = None)`. `None` heißt überall: bisherige Regel.

- [ ] **Step 1: Failing Tests** in `tests/test_mobile_reservations.py` (NOW dort 12:00, `parse` bekommt `stored=None` und reicht es als `stored_stamps` durch):

```python
FAR = "2026-10-13T14:00:00Z"                    # zwei Stunden vor der Uhr des Desktops


@pytest.mark.parametrize("entry", [
    day(SLOT, modified_at="2026-10-13T14:00:01Z"),
    day(modified_at="2026-10-13T14:00:01Z", deleted=True),
    day(SLOT, modified_at="2026-10-13T14:15:00Z"),              # Toleranz über dem gespeicherten Stempel
])
def test_a_stored_stamp_in_the_future_lets_the_next_change_through(entry):
    assert parse({"2026-10-20": entry}, {"2026-10-20": FAR})["2026-10-20"]["modified_at"] == entry["modified_at"]


@pytest.mark.parametrize("stored", [
    None, {}, {"2026-10-20": "2026-10-01T08:00:00Z"}, {"2026-10-20": "gestern"}, {"2026-10-20": None},
    {"2026-10-21": FAR},                                        # ein anderer Tag
])
def test_without_a_stored_stamp_in_the_future_the_clock_decides(stored):
    assert "2026-10-20" in parse({"2026-10-20": day(SLOT, modified_at="2026-10-13T12:15:00Z")}, stored)
    with pytest.raises(mr.ReservationError, match="modified_at liegt in der Zukunft"):
        parse({"2026-10-20": day(SLOT, modified_at="2026-10-13T12:15:01Z")}, stored)


def test_more_than_the_tolerance_above_the_stored_stamp_is_rejected():
    with pytest.raises(mr.ReservationError, match="modified_at liegt in der Zukunft"):
        parse({"2026-10-20": day(SLOT, modified_at="2026-10-13T14:15:01Z")}, {"2026-10-20": FAR})
```

und in `tests/test_mobile_routes.py` (NOW 2026-10-08T12:00, Abschnitt „Reservierungen“):

```python
def test_a_reservation_with_a_stored_stamp_in_the_future_can_be_cleared_from_the_phone(env, tmp_path):
    _record, token = add_device(env)
    store, calls = with_reservations(env, tmp_path)
    store.apply_reconciled({"2026-10-20": {**RES_DAY, "modified_at": "2026-10-08T14:00:00Z"}})
    cleared = {"slots": [], "modified_at": "2026-10-08T14:00:01Z", "deleted": True}

    response = sync(env, token, reservations={"2026-10-20": cleared})

    assert response.status == 200 and "2026-10-20" not in response.body["reservations"]
    assert store.get_all_raw()["2026-10-20"] == cleared
    assert calls == [1]
```

- [ ] **Step 2: Rot prüfen.** `python -m pytest -q tests/test_mobile_reservations.py tests/test_mobile_routes.py` → die neuen Tests scheitern (unbekanntes Argument bzw. 422).
- [ ] **Step 3: Umsetzen.** `_parse_day` bekommt `stored: object`; Bezug der Prüfung ist `latest = max(now_dt, parse_utc(stored) or now_dt)`, abgelehnt wird bei `modified - latest > skew_limit`. Kommentar dort: Ein gespeicherter Stempel in der Zukunft stammt von einer falschen Uhr, und das Handy kann ihn nur überbieten. Die Route übergibt `stored_stamps=day_stamps(store.get_all_raw())` nur, wenn Reservierungen aktiv sind (dieselbe Bedingung wie `accept_reservations`), sonst `None`.
- [ ] **Step 4: Grün prüfen.** Derselbe Befehl, dazu `tests/test_mobile_sync.py tests/test_mobile_contract.py` → PASS.
- [ ] **Step 5: `src/CLAUDE.md`**: ein Satz zur Prüfung: höchstens 15 Minuten über Uhr oder gespeichertem Stempel des Tages, je nachdem, welcher später ist (`stored_stamps`, #565).
- [ ] **Step 6: Commit** `fix(mobil): Reservierung mit Stempel in der Zukunft lässt sich am Handy ändern und löschen (#565)`

### Task 2: Ein gelöschter Tag mit Stempel in der Zukunft sperrt den Tag nicht (#565)

**Files:**
- Modify: `src/reservations.py:372` (`merge_phone`)
- Modify: `src/mobile_sync.py:652` (Aufruf in `perform_sync`)
- Modify: `src/CLAUDE.md` (Satz zu „Zwei Uhren“)
- Test: `tests/test_reservations.py`, `tests/test_mobile_sync.py`, `tests/test_reservations_sync.py`

**Interfaces:**
- Consumes: `slot_notes.bump_stamp(stamp) -> str | None`, `time_utils.is_utc_stamp` (beide in `reservations.py` schon importiert).
- Produces: `merge_phone(days, *, floor="", ceiling="", now=None) -> bool`; `ceiling=""` schaltet die Regel ab.

- [ ] **Step 1: Failing Tests** in `tests/test_reservations.py` (Helfer `_phone_store`, `_phone`, `PHONE_SLOT`):

```python
CEILING = "2026-10-13T10:15:00Z"


def _with_day(tmp_path, stamp, *, deleted):
    store = _phone_store(tmp_path)
    store.apply_reconciled({"2026-10-20": {
        "slots": [] if deleted else [dict(PHONE_SLOT, start="08:00")], "modified_at": stamp, "deleted": deleted}})
    return store


def test_merge_phone_new_day_wins_over_a_tombstone_stamped_in_the_future(tmp_path):
    store = _with_day(tmp_path, "2026-10-13T12:00:00Z", deleted=True)
    sent = {"2026-10-20": _phone(PHONE_SLOT)}                  # Stempel 10:00

    assert store.merge_phone(sent, ceiling=CEILING, now="2026-10-13T10:00:00Z") is True
    day = store.get_all_raw()["2026-10-20"]
    assert (day["deleted"], day["modified_at"]) == (False, "2026-10-13T12:00:01Z")
    assert store.merge_phone(sent, ceiling=CEILING, now="2026-10-13T10:05:00Z") is False


@pytest.mark.parametrize("stamp, deleted", [
    (CEILING, True),                                           # genau auf der Grenze: glaubwürdig
    ("2026-10-13T12:00:00Z", False),                           # lebend: das Handy kennt den Tag
])
def test_merge_phone_keeps_the_old_rule_otherwise(tmp_path, stamp, deleted):
    store = _with_day(tmp_path, stamp, deleted=deleted)
    assert store.merge_phone({"2026-10-20": _phone(PHONE_SLOT)}, ceiling=CEILING, now="2026-10-13T10:00:00Z") is False
```

In `tests/test_mobile_sync.py` ein Test, der `perform_sync` mit Reservierungs-Store über einen Tombstone mit Stempel `NOW + 2 h` laufen lässt: `test_a_new_reservation_over_a_desktop_tombstone_from_the_future_is_taken` (Antwort nennt den Tag, Store trägt ihn lebend). In `tests/test_reservations_sync.py` als Festhalter `test_a_tombstone_one_second_above_a_future_event_deletes_the_event`: lokaler Tombstone `…12:00:01Z`, Event `…12:00:00Z` → `merged == {}` und `plan["delete"]` nennt die `event_id`.

- [ ] **Step 2: Rot prüfen.** `python -m pytest -q tests/test_reservations.py tests/test_mobile_sync.py tests/test_reservations_sync.py` → die neuen Tests scheitern, der Festhalter ist grün.
- [ ] **Step 3: Umsetzen.** Vor dem LWW-Vergleich: ist der eingehende Tag lebend, der gespeicherte gelöscht, `ceiling` gesetzt und der gespeicherte Stempel ein gültiger UTC-Stempel hinter `ceiling`, wird der eingehende Stempel `max(eingehend, bump_stamp(gespeichert))` (bei `None` unverändert). `perform_sync` übergibt `mobile_pairing.shift(now, CLOCK_SKEW_LIMIT)`. Begründung in den Docstring: Die Antwort nennt gelöschte Tage nicht, das Handy kann den Stempel also nicht überbieten.
- [ ] **Step 4: Grün prüfen**, derselbe Befehl → PASS.
- [ ] **Step 5: `src/CLAUDE.md`** um `ceiling` ergänzen.
- [ ] **Step 6: Commit** `fix(mobil): neue Reservierung gewinnt gegen gelöschten Tag mit Stempel in der Zukunft (#565)`

### Task 3: PWA, Reservierungen: Stempel, Löschen, abgelehnte Löschung (#565, #610)

**Files:**
- Modify: `pwa/store.js` (`_stampAfter`, `saveReservation`, `clearReservation`, `markReservationError`, `_applyReservations`)
- Modify: `pwa/CLAUDE.md` („Löschen“ unter „Reservierungen“), `docs/known-limitations.md:675`
- Modify: `tests/mobile_session_probe.mjs`
- Test: `pwa/test/store.test.js`, `tests/test_mobile_reservation_clear_e2e.py`

**Interfaces:**
- Consumes: `parse_request(..., stored_stamps=…)`, `day_stamps(raw)` (Task 1), Regel aus Task 2.
- Produces: `_stampAfter(previous, foreign)`: liegt `bisheriger + 1 s` mehr als `FUTURE_LIMIT_MS` vor der Uhr und ist `foreign` wahr, gilt die aktuelle Zeit. Probe-Befehl `reject {date, message}` → `markReservationError(date, message, snapshot.reservationVersions[date])`, liefert `state()`.

- [ ] **Step 1: Failing Tests** in `pwa/test/store.test.js` (Uhr 2026-10-08T12:00Z, `const FAR = '2026-10-08T14:00:00Z'`, `const DAY = '2026-10-20'`):
  - `a desktop reservation stamped in the future is always outbid by one second (#565)` (bleibt so): nach `applyResponse` mit `modified_at: FAR` senden `saveReservation(DAY, [RES_LATE])` und, in einem zweiten Store, `clearReservation(DAY)` jeweils `modified_at === '2026-10-08T14:00:01Z'`.
  - `an own reservation saved with a fast clock goes out with the time of now once the clock is right`: Uhr auf 14:00, `saveReservation`, Uhr zurück auf 12:00; erneutes Speichern mit `RES_LATE` bzw. `clearReservation` (zweiter Store) sendet `'2026-10-08T12:00:00Z'`.
  - `clearing a rejected reservation the desktop never confirmed sends a tombstone (#610)`: **ersetzt** `clearing a rejected reservation the desktop never confirmed just drops it`; nach `saveReservation`, `markReservationError`, `clearReservation` ist `snapshotReservations().reservations[DAY].deleted === true`, `errorCount() === 0`.
  - `a rejected tombstone is dropped, the next response shows the desktop day again (#565)`: Desktop-Tag, `clearReservation`, Snapshot, `markReservationError(DAY, 'abgelehnt', version)` → `reservationDates()` leer, `errorCount()` und `pendingCount()` 0; danach `applyResponse` mit demselben Desktop-Tag → `deleted === false`, `dirty === false`.
  - `a tombstone stored as rejected by an older version is cleaned up by the next response`: Datensatz `{entry: {slots: [], modified_at: FAR, deleted: true}, dirty_version: 2, synced_version: 1, error: 'abgelehnt'}` über `adapter.batch` vor `load()` ablegen; nach einer Antwort mit dem Tag ist er lebend und sauber, nach einer Antwort ohne ihn weg.
  - Im vorhandenen Test `a stamp after a desktop stamp ahead of the phone clock stays within what the desktop accepts` wird die Erwartung `'2026-10-08T12:00:00Z'` (Grenzwert gilt auch für Krankheitstage).
- [ ] **Step 2: Rot prüfen.** `cd pwa; node --test test/store.test.js` → alle außer dem ersten scheitern.
- [ ] **Step 3: Umsetzen.**
  - `_stampAfter` wie unter „Produces“; den Kommentar dort auf den neuen Grenzwert bringen.
  - `saveReservation` und `clearReservation`: `this._stampAfter(old?.entry.modified_at, old?.synced_version === 0)`. Kommentar: Nie bestätigt heißt, der Stempel stammt von diesem Handy. Einen bestätigten begrenzen hieße, gegen ihn still zu verlieren, statt sichtbar abgelehnt zu werden.
  - `clearReservation`: den Zweig `old.error && old.synced_version === 0` entfernen, Docstring kürzen.
  - `markReservationError`: ein Tombstone wird gelöscht (`op: 'delete'`) statt markiert.
  - `_applyReservations`: die Aufräum-Schleife am Anfang nimmt auch abgelehnte Tombstones mit (`record.error && (date < today || record.entry.deleted)`). Der Kommentar zu `version` darunter nennt die entfallene Ausnahme: kürzen, der Grund bleibt die ältere PWA, die jeden Tag mit Version 0 nur lokal verwirft.
- [ ] **Step 4: Grün prüfen.** `node --test test/store.test.js test/sync.test.js test/compat.test.js` → PASS.
- [ ] **Step 5: Ende-zu-Ende-Tests** in `tests/test_mobile_reservation_clear_e2e.py`. `answer(...)` und `sync(...)` bekommen `old_desktop=False`; nur ohne ihn geht `stored_stamps=mobile_reservations.day_stamps(world.store.get_all_raw())` an `parse_request`. Helfer `desk_from_the_future(world)`: `apply_reconciled` mit `R1` und Stempel `2026-10-08T14:00:00Z`, danach `sync` um T1. `T3 = "2026-10-08T12:40:00Z"`.

```python
def test_a_future_stamp_on_the_desktop_does_not_undo_the_clearing(world):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    world.phone.call("clear", date=DAY)
    for now in (T2, T3):
        state = sync(world, now, now)
        assert desk_day(world)["deleted"] is True
        assert (state["reservations"], state["dirty_count"]) == ({}, 0)


@pytest.mark.parametrize("steps", [["save"], ["clear", "save"], ["clear", "sync", "save"]])
def test_new_times_over_a_future_stamp_reach_the_desktop(world, steps):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    for step in steps:
        if step == "sync":
            sync(world, T2, T2)
        else:
            world.phone.call(step, date=DAY, **({"slots": R2} if step == "save" else {}))
    for now in (T3, "2026-10-08T12:50:00Z"):
        state = sync(world, now, now)
        assert starts(desk_day(world)["slots"]) == ["13:00"]
        assert starts(state["reservations"][DAY]["slots"]) == ["13:00"]
        assert state["dirty_count"] == 0


def test_a_desktop_before_the_release_rejects_visibly_and_nothing_stays_stuck(world):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    world.phone.call("clear", date=DAY)
    sent = request(world, T2)
    with pytest.raises(mobile_sync.SyncError, match="modified_at liegt in der Zukunft") as rejected:
        answer(world, T2, sent, T2, old_desktop=True)

    state = world.phone.call("reject", date=DAY, message=rejected.value.message)
    assert (state["reservations"], state["dirty_count"]) == ({}, 0)

    state = sync(world, T3, T3, old_desktop=True)
    assert state["reservations"][DAY]["deleted"] is False
    assert desk_day(world)["deleted"] is False
```

- [ ] **Step 6: Laufen lassen.** `python -m pytest -q tests/test_mobile_reservation_clear_e2e.py tests/test_mobile_reservation_pause_e2e.py tests/test_mobile_reservation_pause_transition.py` → PASS. Gegenprobe: `stored_stamps` in `answer` kurz weglassen → die ersten vier Fälle sind rot; `ceiling` in `perform_sync` kurz weglassen → nur `["clear", "sync", "save"]` ist rot. Beides zurücknehmen.
- [ ] **Step 7: Doku.** `docs/known-limitations.md`: den Punkt „Eine am Handy gelöschte, vom Desktop abgelehnte Reservierung kann einmal zurückkommen“ ersetzen durch: Ein Desktop bis 1.31.0 lehnt Änderungen an einer Reservierung ab, deren Stempel in der Zukunft liegt; eine Löschung verwirft die Web-App dann, die Reservierung erscheint nach dem nächsten Abgleich wieder und lässt sich am Desktop löschen. `pwa/CLAUDE.md`: unter „Löschen“ die Ausnahme streichen, dafür die Regel zu abgelehnten Tombstones und zum Stempel (bestätigt: + 1 s ohne Grenze, nie bestätigt: höchstens 14 Minuten voraus, sonst jetzt).
- [ ] **Step 8: Commit** `fix(pwa): gelöschte Reservierung geht immer hinaus, abgelehnte Löschung hängt nicht fest (#565, #610)`

### Task 4: Krankheitstage: Entfernen geht immer hinaus (#566)

**Files:**
- Modify: `pwa/store.js` (`clearSick`, `markSickError`, `_applySick`)
- Modify: `src/mobile_sick.py:147` (`phone_records`)
- Modify: `pwa/CLAUDE.md` („Version ab 1“, „Bekannte Grenze“ unter „Krankheitstage: Abgleich“), `src/CLAUDE.md`, `docs/known-limitations.md:1001`
- Test: `pwa/test/store.test.js`, `tests/test_mobile_sick.py`, `tests/test_mobile_sick_e2e.py`

**Interfaces:**
- Consumes: `_stampAfter` aus Task 3 (`_sickStamp` bleibt, sein Kommentar zieht nach).

- [ ] **Step 1: Failing Tests (PWA)**, Uhr 12:00, Helfer `makeSick`, `sickResponse`, `sickSnapshot`, `desktopSick`:
  - `clearing a sick day the desktop never confirmed sends a tombstone (#566)`: ersetzt `clearing a sick day the desktop never knew drops it locally`; nach `markSick('2026-10-01', '2026-10-02')` und `clearSick(['2026-10-01'])` ist `snapshotSick().sick['2026-10-01'].deleted === true`, der 02. bleibt lebend, auch nach Neuladen.
  - `a sick day reported again in flight and then removed does not come back (#566)`: `markSick`, Snapshot, erneut `markSick`, `applyResponse` mit dem lebenden Tag, `clearSick` → `snapshotSick().sick['2026-10-01'].deleted === true`; die Antwort auf diesen Snapshot ohne den Tag lässt `sickDays()` leer.
  - `a sick day dropped while the request was in flight …`: nach `clearSick` steht schon ein Tombstone da; nach der Antwort ist er unverändert und geht mit `'2026-10-08T12:00:01Z'` hinaus.
  - `a sick day removed and reported again before the sync goes out alive`: `snapshotSick().sick['2026-10-01'].deleted === false`, `sickDays()['2026-10-01'].minutes === null`.
  - `a rejected sick tombstone is dropped, also one stored by an older version`: wie in Task 3, der gespeicherte Datensatz liegt hier in der Meta (`setMeta({ sick: … })`).
  - Im Test `clearing and rejecting sick days build on the stored days` steht der 01. jetzt als Tombstone in der Liste.
- [ ] **Step 2: Rot prüfen.** `node --test test/store.test.js`.
- [ ] **Step 3: PWA umsetzen.** `clearSick`: den Zweig `synced_version === 0` entfernen. `markSickError`: ein Tombstone entfällt aus `sick` statt markiert zu werden. `_applySick`: abgelehnte Tombstones vor der Schleife herausnehmen (nicht ohne Fähigkeit, die frühe Rückgabe bleibt zuerst) und den Zweig „Während der Anfrage lokal verworfen“ löschen. Docstrings nachziehen.
- [ ] **Step 4: Grün prüfen.** `node --test test/store.test.js test/sync.test.js test/compat.test.js` → PASS.
- [ ] **Step 5: Failing Test (Desktop)** in `tests/test_mobile_sick.py`: `test_a_phone_tombstone_over_a_desktop_tombstone_is_no_change` erwartet künftig `records == {}` (der unbekannte 03. fällt weg, Name um „or an unknown day“ ergänzen). `test_a_tombstone_from_the_phone_carries_zero_minutes_even_if_it_sent_some` bekommt `desktop_raw={"2026-10-02": _rec(300)}`, weil der Fall einen bekannten Tag braucht. Rot prüfen.
- [ ] **Step 6: Desktop umsetzen.** In `phone_records` gilt ein Tombstone als „keine Änderung“, wenn `current is None or current["deleted"]`. Grund in den Docstring: Es gibt nichts zu löschen, und der Tombstone reiste sonst als Gesundheitsdatum mit dem Drive-Sync weiter.
- [ ] **Step 7: Ende-zu-Ende-Tests** in `tests/test_mobile_sick_e2e.py`. `sync(...)` bekommt `lost=False`; mit `lost=True` entfällt nur `apply`.
  - `test_e_a_day_removed_after_a_lost_answer_stays_removed`: `sync` T1, `report` THU, `sync(T2, lost=True)` (Desktop hat den Tag), `remove` THU, `sync` T3 und T4 → `desktop_live(world) == {}`, `state["pending"] == 0`.
  - `test_e_a_day_reported_and_removed_before_the_sync_leaves_no_trace`: `sync` T1, `report` THU, `remove` THU, `sync` T2 → `world.sick.get_all_raw() == {}`, `state["sick"] == {}`, `state["pending"] == 0`.
- [ ] **Step 8: Grün prüfen.** `python -m pytest -q tests/test_mobile_sick.py tests/test_mobile_sick_e2e.py tests/test_mobile_sync.py tests/test_mobile_routes.py` → PASS.
- [ ] **Step 9: Doku.** `docs/known-limitations.md`: den Punkt „Nach einer verlorenen Antwort kann ein am Handy entfernter Krankheitstag einmal zurückkommen“ ersetzen durch die verbleibende Grenze: Liegt der Stempel eines Krankheitstags am Desktop in der Zukunft (Uhr ging vor), verliert eine Änderung am Handy still, bis die Zeit ihn eingeholt hat. `pwa/CLAUDE.md`: „Version ab 1“ und „Bekannte Grenze“ entsprechend. `src/CLAUDE.md`: bei `phone_records` den unbekannten Tag ergänzen.
- [ ] **Step 10: Commit** `fix(pwa): entfernter Krankheitstag kommt nicht zurück (#566)`

### Task 5: „Gesendet und unverändert“ vergleicht auch den Stempel (#584)

**Files:**
- Modify: `pwa/store.js` (`_responseOps` zweimal, `_applyReservations` zweimal)
- Modify: `pwa/CLAUDE.md` („Mehrere Tabs (#277)“)
- Test: `pwa/test/store.test.js`

**Interfaces:**
- Produces: Modul-Helfer `sentUnchanged(record, version, sent)` in `store.js`: wahr, wenn `version` gesetzt ist, `record.dirty_version` gleicht **und** `sent?.modified_at === record.entry.modified_at`. `sent` ist `snapshot.entries?.[date]` bzw. `snapshot.reservations?.[date]`.

- [ ] **Step 1: Failing Tests.** `tabs()` liefert zusätzlich `clocks` (je Store seine Uhr). Vier `bothModes`-Fälle, je für Tag und Reservierung, je mit Antwort, die den Tag nennt, und einer, die ihn nicht nennt. Ablauf für den Tag:

```js
for (const listed of [true, false]) {
  bothModes(`a day another tab saved with the same version during the request survives, ${listed ? 'listed' : 'not listed'} (#584)`, async () => {
    const { stores: [a, b], backend, clocks } = await tabs();
    await a.saveDay('2026-10-07', [SLOT]);
    const snapshot = a.snapshotDirty();
    clocks[1].advance(5000);
    await b.saveDay('2026-10-07', [OTHER]);                  // b kennt den Stand von a nicht: gleiche Versionsnummer

    await a.applyResponse(parsedResponse(listed ? { entries: { '2026-10-07': remoteDay([SLOT]) } } : {}), snapshot, TODAY);

    for (const store of [a, await fresh(backend)]) {
      assert.deepEqual(store.getDay('2026-10-07')?.slots, [OTHER]);
      assert.equal(store.getDay('2026-10-07').dirty, true);
    }
  });
}
```

  Für die Reservierung dasselbe mit `saveReservation('2026-10-20', [RES])`, `emptySnapshot(a.snapshotReservations())`, `[RES_LATE]` und `parsedWith({...})` bzw. `parsedWith({})`, `RES_TODAY`.
- [ ] **Step 2: Rot prüfen.** `node --test test/store.test.js` → acht Fehlschläge (vier Fälle, je offen und verschlüsselt).
- [ ] **Step 3: Umsetzen** an den vier Stellen mit `sent === record.dirty_version`. `_applySick` und der Kategorien-Block bleiben: Sie schreiben über `updateMeta` auf dem frischen Stand.
- [ ] **Step 4: Grün prüfen.** `node --test test/store.test.js test/sync.test.js test/compat.test.js` → PASS.
- [ ] **Step 5: Doku.** `pwa/CLAUDE.md`, Satz „Gesendet und unverändert“: erkannt an `dirty_version` **und** `modified_at`; übrig bleibt eine Kollision in derselben Sekunde.
- [ ] **Step 6: Commit** `fix(pwa): Stand eines zweiten Tabs mit gleicher Versionsnummer bleibt erhalten (#584)`

### Task 6: Restliche Grenzen und Gesamtprüfung

**Files:**
- Modify: `docs/known-limitations.md`

- [ ] **Step 1:** Eine Grenze ergänzen: Löschen oder Ändern einer Reservierung **am Desktop** stempelt mit der aktuellen Zeit; trägt der Google-Kalendertermin einen Stempel in der Zukunft, holt der Kalender-Abgleich sie zurück, bis die Zeit ihn eingeholt hat.
- [ ] **Step 2: Desktop-Suite.** `python -m pytest -q` → alles grün. `ruff check .` und `npx pyright@1.1.411` → 0 Fehler.
- [ ] **Step 3: PWA-Suite in einer LF-Kopie** (nach dem letzten Commit): `git -c core.autocrlf=false archive HEAD | tar -x -C <leerer Ordner im Scratchpad>`, dort in `pwa/` `node --test` → 0 Fehler, mindestens 1907 Tests. In `pwa/` der Arbeitskopie `npm run typecheck` → 0 Fehler. `biome lint --error-on-warnings` läuft in der CI (`lint-js`), lokal nur, wenn das Binary vorhanden ist.
- [ ] **Step 4: Commit** `docs: verbleibende Grenze beim Löschen am Desktop (#565)`
- [ ] **Step 5:** Ergebnis berichten. Push, PR (`Closes #566, #565, #610, #584`) und das Issue zum Löschen am Desktop nur nach Rückfrage.
