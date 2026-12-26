# Fünf Desktop-Befunde Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fünf unabhängige Fehler der Desktop-App beheben: Update-Downgrade, hängender Updates-Tab, Tokens im DEBUG-Log, hängende Google-Anmeldung, Rechtsklick-Löschen ohne Sperren.

**Architecture:** Jede Korrektur sitzt an der vorhandenen Stelle. Neu sind nur `oauth_utils.run_consent_flow` samt `ConsentAborted` und `App._open_conflict_dialog`. Ein Commit je Task, ein PR.

**Tech Stack:** Python 3.12, Tkinter, pytest, `google-auth-oauthlib==1.4.0`.

**Spec:** `docs/superpowers/specs/2026-12-26-desktop-befunde-design.md`

## Global Constraints

- Arbeit in einem Worktree auf Branch `fix/desktop-befunde` ab `origin/master`.
- Google-Bibliotheken nur lazy in Funktionen importieren, nie auf Modulebene.
- Bekannte Fehler themed und ohne Traceback; die Oberfläche duzt.
- Kommentare nennen das Warum, keine Historie; ein Catch-all loggt, meldet oder begründet.
- Kein Versionsbump, kein CHANGELOG-Eintrag, keine neue Abhängigkeit.
- Commits enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, ohne Session-Link.
- Tests: `.venv/bin/python -m pytest` mit der `.venv` des Haupt-Checkouts, aus dem Worktree heraus.

## Review Focus

- Vorgemerkte Datei ohne Kennung (vor #176 geladen): wird verworfen, nicht installiert (Task 1).
- Pre-Release installiert, vorgemerkt ist das ältere gleichnamige Release: kein Downgrade (Task 1).
- GitHub antwortet mit unlesbaren Bytes: Fehlermeldung statt hängendem Tab (Task 2).
- Nutzer lehnt bei Google ab, statt das Fenster zu schließen: Meldung ohne Traceback (Task 4).
- Rechtsklick am Konflikttag kurz nach dem Schließen eines Dialogs: der durchschlagende Klick öffnet nichts (Task 5).

---

### Task 1: Vorgemerktes Update nur anwenden, wenn erwünscht und neuer

**Files:**
- Modify: `src/update_coordinator.py` (`_apply_pending_update`), `CLAUDE.md` („Update-Weg“, Absatz zu `auto_update_enabled`)
- Test: `tests/test_update_coordinator_apply_pending.py`

- [ ] **Step 1: Tests schreiben.** `_FakeApp` ergänzt die Vorgaben `auto_update_enabled=True` und `pending_update_release_id="99.0.0"`, die `settings_data` überschreiben kann; die bestehenden Tests bleiben sonst unverändert.

```python
@pytest.mark.parametrize("overrides, installed", [
    ({"auto_update_enabled": False}, "1.31.2"),
    ({"pending_update_release_id": "1.31.1"}, "1.31.2"),
    ({"pending_update_release_id": "1.31.2"}, "1.31.2"),
    ({"pending_update_release_id": "1.31.2"}, "1.31.2-pre.1"),
    ({"pending_update_release_id": ""}, "1.31.2"),
    ({"pending_update_release_id": "kaputt"}, "1.31.2"),
])
def test_unwanted_or_older_pending_update_is_discarded(monkeypatch, tmp_path, overrides, installed):
    path = tmp_path / "setup.exe"
    path.write_bytes(b"Update")
    monkeypatch.setattr("src.update_coordinator.installed_release_id", lambda: installed)
    calls = []
    monkeypatch.setattr("src.update_coordinator.apply_windows", lambda *a: calls.append(a))
    monkeypatch.setattr("src.update_coordinator.apply_linux", lambda *a: calls.append(a))
    fake = _FakeApp({"pending_update_path": str(path),
                     "pending_update_sha256": hashlib.sha256(b"Update").hexdigest(), **overrides})

    fake.coordinator.apply_pending_on_quit()

    assert calls == []
    assert not path.exists()
    assert fake.settings.get("pending_update_path") == ""
```

- [ ] **Step 2: Laufen lassen.** `pytest tests/test_update_coordinator_apply_pending.py` → die sechs neuen Fälle scheitern (Update wird angewendet bzw. Datei bleibt).
- [ ] **Step 3: Umsetzen.** In `_apply_pending_update` Schalter und Kennung **vor** dem Leeren der Settings lesen, danach prüfen: `auto_update_enabled` und `is_newer(installed_release_id(), release_id)`. Bei Nein `discard_download(path)`, Logzeile auf INFO mit Grund („Automatik aus“ bzw. „nicht neuer als die installierte Version“), `return`. Die Hash-Prüfung bleibt dahinter.
- [ ] **Step 4: Laufen lassen.** `pytest tests/test_update_coordinator_apply_pending.py tests/test_update_coordinator.py tests/test_auto_update.py tests/test_ui_update_wiring.py` → grün.
- [ ] **Step 5: `CLAUDE.md`** um einen Satz ergänzen: angewendet wird nur bei eingeschalteter Automatik und neuerer Kennung, sonst verworfen.
- [ ] **Step 6: Commit** `fix(update): vorgemerktes Update nur bei aktiver Automatik und neuerer Version anwenden`

### Task 2: Abgerissene GitHub-Antwort als Fehler behandeln

**Files:**
- Modify: `src/updater.py` (`_FETCH_ERRORS`, `classify_fetch_error`), `src/changelog.py` (`fetch_changelog_entry`)
- Test: `tests/test_updater.py`, `tests/test_changelog.py`

- [ ] **Step 1: Tests schreiben.** In `TestClassifyFetchError.test_kind` drei Fälle ergänzen: `(IncompleteRead(b"x"), "offline")`, `(BadStatusLine("x"), "offline")`, `(UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"), "other")`. Dazu je Weg ein Test, bei dem `response.read()` scheitert:

```python
@pytest.mark.parametrize("include_prereleases", [False, True])
@pytest.mark.parametrize("read, kind", [
    (Mock(side_effect=IncompleteRead(b"{")), "offline"),
    (Mock(return_value=b"\xff\xfe"), "other"),
])
def test_broken_response_body_is_a_failure_not_an_exception(include_prereleases, read, kind):
    with patch("src.updater.urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value.read = read
        outcome = check_for_update_outcome("o/r", include_prereleases)
    assert (outcome.release, outcome.failure) == (None, kind)
```

`tests/test_changelog.py`: `test_fetch_changelog_entry_incomplete_read_is_none` mit demselben Muster auf `src.changelog.urlopen`, `assert fetch_changelog_entry("o/r", "1.0.0") is None`.

- [ ] **Step 2: Laufen lassen.** `pytest tests/test_updater.py tests/test_changelog.py` → neue Fälle scheitern mit `IncompleteRead` bzw. `UnicodeDecodeError`.
- [ ] **Step 3: Umsetzen.** `_FETCH_ERRORS` um `HTTPException` und `UnicodeDecodeError` erweitern; `classify_fetch_error` liefert für `(OSError, HTTPException)` `FAILURE_OFFLINE`, die `HTTPError`-Prüfung bleibt davor. `fetch_changelog_entry` fängt zusätzlich `HTTPException`. Import: `from http.client import HTTPException`.
- [ ] **Step 4: Laufen lassen.** Derselbe Aufruf → grün.
- [ ] **Step 5: Commit** `fix(update): abgerissene GitHub-Antwort als Verbindungsfehler melden`

### Task 3: OAuth-Bibliotheken im DEBUG-Log deckeln

**Files:**
- Modify: `src/logging_setup.py` (`PRIVATE_LOGGERS`), `CLAUDE.md` (Zeile zu `src/logging_setup.py`)
- Test: `tests/test_logging_setup.py`

- [ ] **Step 1: Test schreiben.**

```python
@pytest.mark.parametrize("name", ["requests_oauthlib.oauth2_session", "oauthlib.oauth2"])
def test_oauth_libraries_never_log_tokens_even_on_debug(tmp_path, isolated_logging, monkeypatch, name):
    monkeypatch.setenv("ZEITERFASSUNG_LOG_LEVEL", "DEBUG")
    log_path = setup_logging(str(tmp_path), console=False)
    logging.getLogger(name).debug("Obtained token %s.", "geheim-123")
    logging.getLogger(name).warning("sichtbar")
    content = _logged(log_path)
    assert "geheim-123" not in content
    assert "sichtbar" in content
```

- [ ] **Step 2: Laufen lassen.** `pytest tests/test_logging_setup.py` → beide Fälle scheitern an `geheim-123`.
- [ ] **Step 3: Umsetzen.** `"requests_oauthlib"` und `"oauthlib"` mit `logging.WARNING` in `PRIVATE_LOGGERS`; der Kommentar darüber nennt den Grund (Refresh-Token, Access-Token und Auth-Code auf DEBUG). `CLAUDE.md` nachziehen.
- [ ] **Step 4: Laufen lassen** → grün.
- [ ] **Step 5: Commit** `fix(log): Google-Tokens auch bei DEBUG nicht protokollieren`

### Task 4: Google-Anmeldung mit Zeitlimit und eigener Meldung

**Files:**
- Modify: `src/oauth_utils.py`, `src/mail.py`, `src/drive.py`, `src/gcal.py` (je der `run_local_server`-Aufruf), `src/dialogs/mail_task.py`, `src/dialogs/send_task.py` (`_KIND_TEXTS`), `src/dialogs/settings_dialog/oauth_task.py` (`show_known_google_failure`), `CLAUDE.md` (Zeile zu `src/oauth_utils.py`)
- Test: `tests/test_oauth_utils.py`, `tests/test_gcal.py`, `tests/test_drive.py`, `tests/test_mail_task.py`, `tests/test_send_task.py`, `tests/test_settings_dialog.py` (`oauth_task`)

**Interfaces (in `src/oauth_utils.py`):**
- `CONSENT_TIMEOUT_SECONDS = 300`
- `CONSENT_ABORTED_TITLE = "Anmeldung nicht abgeschlossen"`
- `CONSENT_ABORTED_MSG = "Die Google-Anmeldung im Browser wurde nicht abgeschlossen. Bitte versuche es erneut."`
- `class ConsentAborted(Exception)`, Text immer `CONSENT_ABORTED_MSG`
- `run_consent_flow(flow: Any) -> Any`, liefert die Credentials oder wirft `ConsentAborted`

- [ ] **Step 1: Tests schreiben.**

```python
def test_consent_flow_passes_the_time_limit():
    flow = Mock()
    flow.run_local_server.return_value = "CREDS"
    assert run_consent_flow(flow) == "CREDS"
    flow.run_local_server.assert_called_once_with(port=0, timeout_seconds=300)

@pytest.mark.parametrize("error", [WSGITimeoutError("t"), AccessDeniedError()])
def test_unfinished_consent_is_consent_aborted(error):
    flow = Mock()
    flow.run_local_server.side_effect = error
    with pytest.raises(ConsentAborted, match="nicht abgeschlossen"):
        run_consent_flow(flow)

def test_other_consent_errors_pass_through():
    flow = Mock()
    flow.run_local_server.side_effect = AttributeError("Bug")
    with pytest.raises(AttributeError):
        run_consent_flow(flow)
```

`mail_task`: `classify_mail_error(ConsentAborted())` ergibt `ok=False`, `kind="consent"`, `tb=None`. `send_task`: `format_result_summary([{"name": "Gmail", "ok": False, "kind": "consent"}]) == "✗  Gmail — Anmeldung nicht abgeschlossen"`. `oauth_task`: `show_known_google_failure(dialog, ConsentAborted(), None, "x")` ist `True` und ruft `themed_showerror` mit `CONSENT_ABORTED_TITLE` und `CONSENT_ABORTED_MSG`. Dazu je Wrapper (Gmail, Drive, Kalender) ein Test mit einem Flow, dessen `run_local_server` `WSGITimeoutError` wirft: `ConsentAborted` kommt heraus, `token.json` entsteht nicht.

- [ ] **Step 2: Laufen lassen.** `pytest tests/test_oauth_utils.py tests/test_gcal.py tests/test_drive.py tests/test_mail_task.py tests/test_send_task.py tests/test_settings_dialog.py` → `ImportError` für die neuen Namen.
- [ ] **Step 3: `run_consent_flow` umsetzen.** `WSGITimeoutError` (`google_auth_oauthlib.flow`) und `AccessDeniedError` (`oauthlib.oauth2`) lazy importieren und als `ConsentAborted` weiterwerfen (`from`). Nicht `AttributeError` fangen: `WSGITimeoutError` erbt davon, ein echter Programmfehler soll sichtbar bleiben.
- [ ] **Step 4: Aufrufer umstellen.** Die drei Wrapper rufen `run_consent_flow(flow)`; `mail_task`, `_KIND_TEXTS` (`"consent": "Anmeldung nicht abgeschlossen"`) und `show_known_google_failure` nach den Tests. Sende- und Teilen-Dialog brauchen nichts: beide zeigen unbekannte Arten ohne `tb` schon themed. Die beiden `_Flow`-Attrappen in `tests/test_gcal.py` nehmen `timeout_seconds` an.
- [ ] **Step 5: Laufen lassen** → grün; `grep -rn "run_local_server(" src` findet nur `oauth_utils.py`.
- [ ] **Step 6: Commit** `fix(google): Anmeldung nach 5 Minuten abbrechen und verständlich melden`

### Task 5: Rechtsklick-Löschen mit den Sperren des Linksklicks

**Files:**
- Modify: `src/ui.py` (`_open_dialog`, `_delete_day`), `CLAUDE.md` („Kalender-Interaktion“)
- Test: `tests/test_ui_removal.py`, `tests/test_ui_delete.py`

**Interfaces:** `App._open_conflict_dialog(self, date_str: str) -> bool` — öffnet den auf den Tag gefilterten `ConflictsDialog` und liefert `True`, wenn der Tag einen ungelösten Konflikt hat; sonst `False`.

- [ ] **Step 1: Tests schreiben** (Attrappe wie `_fake` in `tests/test_ui_removal.py`, `fake.root._dialog_closed_at = 0`, Aufruf `App._delete_day(fake, "2026-10-02")`):
  - `test_right_click_does_nothing_while_removing`: `active=True` → `fake.storage.get` und `fake._open_conflict_dialog` nicht gerufen.
  - `test_right_click_on_a_conflict_day_opens_the_conflict_dialog`: `_open_conflict_dialog` liefert `True` → mit `"2026-10-02"` gerufen, `fake.storage.get` nicht gerufen.
  - `test_stray_right_click_opens_no_conflict_dialog`: `fake.root._dialog_closed_at = time.monotonic()` → `_open_conflict_dialog` nicht gerufen.
  - `test_open_conflict_dialog_only_for_unresolved_days`: `ConflictsDialog` in `src.dialogs.conflicts_dialog` ersetzt; ungelöster Tag → `True` und `filter_key="2026-10-02"`; anderer Tag und `conflicts_store=None` → `False`, kein Dialog.
- [ ] **Step 2: Laufen lassen.** `pytest tests/test_ui_removal.py tests/test_ui_delete.py` → neue Tests scheitern.
- [ ] **Step 3: Umsetzen.** Den Konflikt-Block aus `_open_dialog` samt Begründung nach `_open_conflict_dialog` ziehen. Reihenfolge in beiden Methoden: Entfernen läuft → Stray-Klick → Konflikt → Rest.
- [ ] **Step 4: Laufen lassen.** Dazu `tests/test_conflicts_dialog.py tests/test_click_guard.py` → grün.
- [ ] **Step 5: `CLAUDE.md`** um einen Satz ergänzen: am Konflikttag öffnen Links- wie Rechtsklick den Konfliktdialog.
- [ ] **Step 6: Commit** `fix(kalender): Rechtsklick-Löschen beachtet Sync-Konflikte und laufendes Entfernen`

### Task 6: Gesamtprüfung, Review, PR

- [ ] **Step 1: Gesamtprüfung.** Volle Suite in vier parallelen Teilen, `ruff check .`, `pyright` → grün; lokal erwartet sind nur die fünf `pyright`-Meldungen zum fehlenden Paket `websockets`.
- [ ] **Step 2: Kritisches Review durch einen frischen Fable-Agenten** über `git diff origin/master...HEAD`, mit Spec und Plan, ohne meine Einschätzung. Jeden Befund am Code prüfen, berechtigte beheben (Test zuerst), Step 1 wiederholen.
- [ ] **Step 3: Issue und PR.** Ein Sammel-Issue mit den fünf Fehlern, danach Push und PR mit `Closes #<Issue>`, Design und Plan im PR. Abschnitt „Im Pre-Release prüfen“:
  - Windows, Linux: von einem Build mit dieser Änderung auf einen danach gebauten updaten, Vorabversionen an; zusätzlich Automatik nach dem Laden abschalten und beenden → alte Version bleibt.
  - Rechtsklick-Löschen an einem normalen Tag.
  - Google-Anmeldung im Browser schließen → nach 5 Minuten die Meldung (nur, falls Google genutzt wird).
- [ ] **Step 4: CI abwarten**, Ergebnis melden. Gemergt wird vom Nutzer.
