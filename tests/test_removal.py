"""„Zeiterfassung entfernen" (#50): Plan, Ausführung, Hinweise — Tk-frei."""

import ast
import importlib
import os
import pathlib
import re

import pytest

from src import box_relay, push_relay, removal
from src.removal import StepResult


def _touch(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _populate(base, *, credentials=True, data=True):
    if credentials:
        for name in removal.CREDENTIAL_FILES:
            _touch(base / name)
    if data:
        for name in (*removal.USER_DATA_FILES, removal.SETTINGS_FILE):
            _touch(base / name)
        _touch(base / removal.LOGS_DIR / "zeiterfassung.log")


@pytest.fixture
def quiet(monkeypatch, tmp_path_factory):
    """Schlüsselbund und Autostart sind hier nicht das Thema, und der Menüeintrag des Rechners
    (`<XDG_DATA_HOME>/applications/Zeiterfassung.desktop`) bleibt unangetastet."""
    monkeypatch.setattr(removal.secret_migration, "forget_all", lambda base, **_: None)
    monkeypatch.setattr(removal, "disable_autostart", lambda system=None: None)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path_factory.mktemp("xdg-data")))


def _names(steps):
    return [name for name, _fn in steps]


# --- Verfügbarkeit ----------------------------------------------------------

@pytest.mark.parametrize("system, frozen, expected", [
    ("Linux", True, True), ("Darwin", True, True),
    ("Windows", True, False), ("Linux", False, False), ("Darwin", False, False),
])
def test_is_available(system, frozen, expected):
    assert removal.is_available(system, frozen) is expected


# --- Plan -------------------------------------------------------------------

def test_plan_is_empty_on_windows(tmp_path):
    assert removal.plan_removal(str(tmp_path), True, "Windows") == []


def test_plan_linux_with_data_in_order(tmp_path):
    steps = removal.plan_removal(str(tmp_path), True, "Linux",
                                 pending_update_path="/x/.u")
    assert _names(steps) == [
        "Schlüsselbund-Einträge", "Relay-Boxen und Push-Geräte", "Autostart", "Menüeintrag",
        "Vorbereitetes Update", "Zugangsdaten",
        "Zeiten, Einstellungen und Protokoll", "Datenordner",
    ]


def test_plan_macos_has_no_menu_entry_step(tmp_path):
    steps = removal.plan_removal(str(tmp_path), False, "Darwin")
    assert _names(steps) == ["Schlüsselbund-Einträge", "Relay-Boxen und Push-Geräte", "Autostart",
                             "Zugangsdaten"]


def test_plan_without_data_skips_data_and_folder(tmp_path):
    names = _names(removal.plan_removal(str(tmp_path), False, "Linux"))
    assert "Zeiten, Einstellungen und Protokoll" not in names
    assert "Datenordner" not in names


def test_keyring_runs_before_any_file_is_deleted(tmp_path, monkeypatch):
    """Die Schlüssel stehen in token.json/webhooks.json/smtp.json — erst
    abräumen, dann löschen."""
    _populate(tmp_path)
    seen = {}
    monkeypatch.setattr(removal.secret_migration, "forget_all",
                        lambda base, **_: seen.update(token=(tmp_path / "token.json").exists()))
    monkeypatch.setattr(removal, "disable_autostart", lambda system=None: None)

    removal.execute_removal(str(tmp_path), True, "Linux")

    assert seen == {"token": True}


# --- Ausführung -------------------------------------------------------------

def test_run_removal_isolates_failures():
    calls = []

    def boom():
        raise OSError("gesperrt")

    steps = [("a", lambda: calls.append("a")), ("b", boom),
             ("c", lambda: calls.append("c"))]

    results = removal.run_removal(steps)

    assert calls == ["a", "c"]
    assert [(r.name, r.ok) for r in results] == [("a", True), ("b", False), ("c", True)]
    assert "gesperrt" in results[1].error


def test_execute_removal_never_raises(tmp_path, monkeypatch):
    def broken(*_a, **_k):
        raise RuntimeError("Plan kaputt")

    monkeypatch.setattr(removal, "plan_removal", broken)

    results = removal.execute_removal(str(tmp_path), True, "Linux")

    assert len(results) == 1 and results[0].ok is False
    assert "Plan kaputt" in results[0].error


# --- Dateischritte ----------------------------------------------------------

def test_credentials_removed_user_data_kept_without_data(tmp_path, quiet):
    _populate(tmp_path)

    results = removal.execute_removal(str(tmp_path), False, "Linux")

    assert all(r.ok for r in results)
    for name in removal.CREDENTIAL_FILES:
        assert not (tmp_path / name).exists()
    for name in (*removal.USER_DATA_FILES, removal.SETTINGS_FILE):
        assert (tmp_path / name).exists()
    assert (tmp_path / removal.LOGS_DIR).is_dir()


def test_credential_quarantine_removed_without_data(tmp_path, quiet):
    """Eine Quarantäne-Kopie von webhooks.json trägt dieselben Secrets."""
    _touch(tmp_path / "webhooks.json.corrupt-20260101")
    _touch(tmp_path / ".token-abc.tmp")
    _touch(tmp_path / "zeiterfassung.json.corrupt-20260101")

    removal.execute_removal(str(tmp_path), False, "Linux")

    assert not (tmp_path / "webhooks.json.corrupt-20260101").exists()
    assert not (tmp_path / ".token-abc.tmp").exists()
    # Nutzerdaten-Quarantäne gehört zum Häkchen, nicht zu den Zugangsdaten.
    assert (tmp_path / "zeiterfassung.json.corrupt-20260101").exists()


def test_user_data_removed_with_data_and_empty_dir_goes(tmp_path, quiet):
    base = tmp_path / "Zeiterfassung"
    _populate(base)
    _touch(base / "zeiterfassung.json.corrupt-20260101")

    results = removal.execute_removal(str(base), True, "Linux")

    assert all(r.ok for r in results), results
    assert not base.exists()


def test_data_dir_kept_with_foreign_file(tmp_path, quiet):
    _populate(tmp_path)
    _touch(tmp_path / "meine-notizen.txt")

    results = removal.execute_removal(str(tmp_path), True, "Linux")

    assert all(r.ok for r in results), results
    assert (tmp_path / "meine-notizen.txt").exists()
    assert not (tmp_path / "settings.json").exists()


def test_missing_files_are_not_errors(tmp_path, quiet):
    results = removal.execute_removal(str(tmp_path), True, "Linux")

    assert all(r.ok for r in results), results


def test_linux_menu_entry_and_icon_removed(tmp_path, monkeypatch, quiet):
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))
    entry = xdg / "applications" / "Zeiterfassung.desktop"
    base = xdg / "Zeiterfassung"
    _touch(entry)
    _touch(base / "icon.png")

    results = removal.execute_removal(str(base), False, "Linux")

    assert all(r.ok for r in results), results
    assert not entry.exists()
    assert not (base / "icon.png").exists()


def test_pending_update_file_discarded(tmp_path, quiet):
    pending = tmp_path / ".Zeiterfassung.update-1-ab"
    _touch(pending)

    removal.execute_removal(str(tmp_path), False, "Linux",
                            pending_update_path=str(pending))

    assert not pending.exists()


# --- Hinweise ---------------------------------------------------------------

def test_app_file_hint_linux():
    env = {"APPIMAGE": "/home/u/Apps/Zeiterfassung-1.0-x86_64.AppImage"}
    assert (removal.app_file_hint("Linux", env, "/tmp/.mount_x/Zeiterfassung")
            == "/home/u/Apps/Zeiterfassung-1.0-x86_64.AppImage")


def test_app_file_hint_linux_frozen_binary_without_appimage():
    """#298: das gefrorene Binary ohne `$APPIMAGE` ist die Programmdatei."""
    assert (removal.app_file_hint("Linux", {}, "/home/u/.local/bin/Zeiterfassung",
                                  frozen=True)
            == "/home/u/.local/bin/Zeiterfassung")


def test_app_file_hint_linux_appimage_wins_over_executable():
    env = {"APPIMAGE": "/home/u/Apps/Z.AppImage"}
    assert (removal.app_file_hint("Linux", env, "/tmp/.mount_x/Zeiterfassung",
                                  frozen=True) == "/home/u/Apps/Z.AppImage")


def test_app_file_hint_linux_not_frozen_is_none():
    """Repo-Modus: `sys.executable` ist der Interpreter — daraus darf kein
    `rm -- /usr/bin/python3` werden."""
    assert removal.app_file_hint("Linux", {}, "/usr/bin/python3") is None
    assert removal.app_file_hint("Linux", {}, "/usr/bin/python3",
                                 frozen=False) is None


def test_app_file_hint_macos_walks_up_to_bundle():
    exe = "/Applications/Zeiterfassung.app/Contents/MacOS/Zeiterfassung"
    assert removal.app_file_hint("Darwin", {}, exe) == "/Applications/Zeiterfassung.app"


def test_app_file_hint_macos_without_bundle():
    assert removal.app_file_hint("Darwin", {}, "/usr/local/bin/zeit") is None


def test_summary_lists_steps_and_app_file():
    text = removal.format_summary(
        [StepResult("Autostart", True), StepResult("Zugangsdaten", False, "OSError: x")],
        "/home/u/Z.AppImage", had_token=False)
    assert "✓ Autostart" in text
    assert "✗ Zugangsdaten — OSError: x" in text
    assert "/home/u/Z.AppImage" in text
    assert "myaccount.google.com" not in text


def test_app_file_command_linux_quotes_path():
    cmd = removal.app_file_command("Linux", "/home/u/My Apps/Z's.AppImage")
    assert cmd == "rm -- '/home/u/My Apps/Z'\"'\"'s.AppImage'"


def test_app_file_command_only_for_linux_with_file():
    assert removal.app_file_command("Linux", None) is None
    assert removal.app_file_command("Darwin", "/Applications/Zeiterfassung.app") is None


def test_summary_shows_terminal_command():
    text = removal.format_summary([], "/home/u/Z.AppImage", False,
                                  command="rm -- /home/u/Z.AppImage")
    assert "Terminal" in text
    assert "rm -- /home/u/Z.AppImage" in text


def test_summary_mentions_google_only_with_token():
    text = removal.format_summary([], None, had_token=True)
    assert "https://myaccount.google.com/permissions" in text


def test_summary_always_points_to_readme():
    """Review Focus 1: der Schlüsselbund-Schritt meldet ✓ auch bei einem
    geschluckten Fehler — der Hinweis auf die Handarbeit muss immer da sein."""
    text = removal.format_summary([StepResult("Schlüsselbund-Einträge", True)],
                                  None, had_token=False)
    assert "Vollständig entfernen" in text


# --- Listen gegen den Windows-Uninstaller ----------------------------------

def _installer():
    path = os.path.join(os.path.dirname(__file__), "..", "installer.iss")
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_credential_files_match_installer():
    # Nur [UninstallDelete]: [InstallDelete] räumt beim Upgrade Programmdateien ab.
    section = re.search(r"^\[UninstallDelete\]$(.*?)(?=^\[|\Z)", _installer(), re.M | re.S)
    assert section, "[UninstallDelete] fehlt"
    names = set(re.findall(r'Type: files; Name: "\{app\}\\([^"*]+)"', section.group(1)))
    assert names == set(removal.CREDENTIAL_FILES)


def _proc_body(text, name):
    start = text.index(f"procedure {name}()")
    return text[start:text.index("end;", start)]


def test_credential_backups_match_installer():
    """#286: `<datei>.corrupt-<stamp>` der Zugangsdaten trägt dieselben Secrets;
    der Uninstaller räumt sie wie `removal._credential_paths` mit ab."""
    body = _proc_body(_installer(), "DeleteCredentialBackups")
    names = set(re.findall(r"DeleteMatching\('([^']+)\.corrupt-\*'\)", body))
    assert names == set(removal.CREDENTIAL_FILES)


def test_user_data_files_match_installer():
    names = set(re.findall(r"DeleteFile\(ExpandConstant\('\{app\}\\([^']+)'\)\)",
                           _proc_body(_installer(), "DeleteUserData")))
    assert names == {*removal.USER_DATA_FILES, removal.SETTINGS_FILE}


def test_sick_days_are_user_data():
    assert "sick.json" in removal.USER_DATA_FILES
    assert "sick.json" in _installer()


def test_user_data_backups_match_installer():
    """#242: die Sicherungen (`<datei>.corrupt-*`) sind volle Kopien der Nutzerdaten;
    „meine Daten löschen" muss sie genauso mitnehmen wie `removal.py`."""
    body = _proc_body(_installer(), "DeleteUserData")
    names = set(re.findall(r"DeleteMatching\('([^']+)\.corrupt-\*'\)", body))
    assert names == {*removal.USER_DATA_FILES, removal.SETTINGS_FILE}


def _temp_patterns(body):
    """Die `DeleteMatching`-Muster eines Inno-Abschnitts ohne die Sicherungen `.corrupt-*`."""
    return {p for p in re.findall(r"DeleteMatching\('([^']+)'\)", body) if not p.endswith(".corrupt-*")}


def test_credential_temp_patterns_match_installer():
    """#550: Temp-Reste der Zugangsdaten (Secret-Schreiber und `json_store`) räumt der Uninstaller
    immer ab, genau wie `removal._credential_paths`."""
    assert _temp_patterns(_proc_body(_installer(), "DeleteCredentialBackups")) == set(
        removal.CREDENTIAL_TEMP_PATTERNS)


def test_user_data_temp_patterns_match_installer():
    """#550: Temp-Reste der Nutzerdaten (auch des Journals, mit allen Krankheitstagen) nimmt
    „Daten löschen“ unter Windows genauso mit wie `removal._delete_user_data`."""
    assert _temp_patterns(_proc_body(_installer(), "DeleteUserData")) == set(removal.USER_DATA_TEMP_PATTERNS)
    # `DeleteMatching` prüft ein Muster mit `?` Zeichen für Zeichen auf gleiche Länge (Windows ließe `?`
    # sonst auch null Zeichen treffen); das geht nur ohne `*` im selben Muster.
    patterns = (*removal.USER_DATA_TEMP_PATTERNS, *removal.CREDENTIAL_TEMP_PATTERNS)
    assert not [p for p in patterns if "?" in p and "*" in p]
    assert "MatchesExactly(FindRec.Name, Pattern)" in _installer()


def test_every_mkstemp_in_src_has_a_prefix():
    """#550: `mkstemp` ohne `prefix=` heißt `tmp<zufall>.tmp`; kein Aufräumen kann so eine Datei
    ihrem Ziel zuordnen, und sie bliebe nach „Entfernen“ und Deinstallieren liegen. Ob der Präfix
    zu einem Muster passt, halten die Absturz-Tests unten fest."""
    root = pathlib.Path(__file__).resolve().parent.parent
    missing = []
    for path in sorted((root / "src").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", None)
            if name != "mkstemp":
                continue
            prefix = next((k.value for k in node.keywords if k.arg == "prefix"), None)
            if prefix is None or (isinstance(prefix, ast.Constant) and not prefix.value):
                missing.append(f"{path.relative_to(root)}:{node.lineno}")
    assert missing == []


def _crash_after_mkstemp(monkeypatch, write):
    """Ruft `write` und lässt den Prozess „sterben“, sobald die Temp-Datei angelegt ist: sie bleibt
    liegen wie nach einem Absturz. Liefert ihren Pfad."""
    import tempfile
    created = []
    real = tempfile.mkstemp

    def crash(*args, **kwargs):
        fd, path = real(*args, **kwargs)
        os.close(fd)
        created.append(path)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(tempfile, "mkstemp", crash)
        with pytest.raises(KeyboardInterrupt):
            write()
    (leftover,) = created
    return leftover


@pytest.mark.parametrize("with_data", [False, True])
def test_a_crashed_journal_write_belongs_to_the_user_data(tmp_path, quiet, monkeypatch, with_data):
    from src import sync_journal
    journal = str(tmp_path / sync_journal.JOURNAL_FILENAME)
    leftover = _crash_after_mkstemp(monkeypatch, lambda: sync_journal._atomic_write_json(journal, {"entries": {}}))
    assert os.path.basename(leftover).startswith(sync_journal.JOURNAL_FILENAME + ".")

    removal.execute_removal(str(tmp_path), with_data, "Linux")

    assert os.path.exists(leftover) is not with_data


@pytest.mark.parametrize("with_data", [False, True])
def test_leftovers_of_the_old_journal_writer_belong_to_the_user_data(tmp_path, quiet, with_data):
    # Vor #550 schrieb das Journal über `mkstemp(suffix=".tmp")`: `tmp` plus acht Zeichen.
    _touch(tmp_path / "tmpa1b_9z3k.tmp")

    removal.execute_removal(str(tmp_path), with_data, "Linux")

    assert (tmp_path / "tmpa1b_9z3k.tmp").exists() is not with_data


def test_the_old_journal_pattern_takes_only_the_names_mkstemp_made(tmp_path, quiet):
    # `tmp` plus genau acht Zeichen und `.tmp`, nichts Kürzeres, Längeres oder anders Endendes.
    keep = ("tmp1234.tmp", "tmp.tmp", "tmp123456789.tmp", "tmp-liste.txt", "tmpabcdefgh.tmpl")
    for name in (*keep, "tmpa1b_9z3k.tmp"):
        _touch(tmp_path / name)

    removal.execute_removal(str(tmp_path), True, "Linux")

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(keep)


def test_the_device_list_temp_file_is_removed_without_data(tmp_path, quiet, monkeypatch):
    from src.mobile_store import MobileStore
    store = MobileStore(str(tmp_path / "mobile_devices.json"))
    leftover = _crash_after_mkstemp(monkeypatch, lambda: store.replace_all([]))

    removal.execute_removal(str(tmp_path), False, "Linux")

    assert not os.path.exists(leftover)


def test_the_secret_temp_files_of_1_25_are_removed_without_data(tmp_path, quiet):
    # Bis 1.25.2 schrieben Geräteschlüssel und Relay-Geheimnis mit Bindestrich im Präfix (#572).
    for name in (".mobile-keys-a1b2c3d4.tmp", ".mobile-relay-a1b2c3d4.tmp"):
        _touch(tmp_path / name)

    removal.execute_removal(str(tmp_path), False, "Linux")

    assert not list(tmp_path.glob(".mobile-*"))


def test_temp_leftovers_are_ignored_in_the_repo():
    lines = (pathlib.Path(__file__).resolve().parent.parent / ".gitignore").read_text(
        encoding="utf-8").splitlines()
    for pattern in ("*.json.*.tmp", "sync-apply.journal.*.tmp", "sync_history.json.tmp"):
        assert pattern in lines, pattern


# --- Review-Fixes (Final) ---------------------------------------------------

def test_macos_autostart_removes_plist_without_launchctl(tmp_path, monkeypatch):
    """I4: `launchctl unload` beendet den per RunAtLoad gestarteten Prozess —
    also die App selbst. Auf macOS wird nur die plist gelöscht."""
    plist = tmp_path / "LaunchAgents" / "com.margenheld.zeiterfassung.plist"
    _touch(plist)
    monkeypatch.setattr(removal.secret_migration, "forget_all", lambda base, **_: None)
    monkeypatch.setattr(removal, "macos_plist_path", lambda: str(plist))

    def unload():
        raise AssertionError("launchctl darf auf macOS nicht laufen")

    monkeypatch.setattr(removal, "disable_autostart", unload)

    results = removal.execute_removal(str(tmp_path / "data"), False, "Darwin")

    assert all(r.ok for r in results), results
    assert not plist.exists()


def test_linux_autostart_still_uses_disable_autostart(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(removal.secret_migration, "forget_all", lambda base, **_: None)
    monkeypatch.setattr(removal, "disable_autostart", calls.append)

    removal.execute_removal(str(tmp_path), False, "Linux")

    # Die Plattform kommt aus dem Plan, nicht aus einer zweiten Abfrage (M9).
    assert calls == ["Linux"]


def test_summary_states_keyring_is_not_verified():
    """I3 / Review Focus 1: ✓ heißt „ausgeführt“, nicht „nachgeprüft“."""
    text = removal.format_summary([StepResult("Schlüsselbund-Einträge", True)],
                                  None, had_token=False)
    assert "nicht nachgeprüft" in text


def test_summary_without_keyring_step_has_no_keyring_hint():
    text = removal.format_summary([StepResult("Autostart", True)], None, False)
    assert "nicht nachgeprüft" not in text


def test_credential_temp_files_removed_without_data(tmp_path, quiet):
    """M3: mkstemp-Reste der Secret-Schreiber tragen Klartext."""
    for name in (".smtp-ab.tmp", ".webhooks-ab.tmp", ".instance-secret-ab.tmp"):
        _touch(tmp_path / name)
    _touch(tmp_path / "zeiterfassung.json.ab.tmp")

    removal.execute_removal(str(tmp_path), False, "Linux")

    for name in (".smtp-ab.tmp", ".webhooks-ab.tmp", ".instance-secret-ab.tmp"):
        assert not (tmp_path / name).exists()
    assert (tmp_path / "zeiterfassung.json.ab.tmp").exists()   # gehört zum Häkchen


def test_api_token_and_its_leftovers_removed_without_data(tmp_path, quiet):
    for name in ("api-token", ".api-token-ab.tmp", "api-token.corrupt-20261006"):
        _touch(tmp_path / name)
    _touch(tmp_path / "zeiterfassung.json")          # Nutzerdaten bleiben ohne Häkchen

    removal.execute_removal(str(tmp_path), False, "Linux")

    for name in ("api-token", ".api-token-ab.tmp", "api-token.corrupt-20261006"):
        assert not (tmp_path / name).exists()
    assert (tmp_path / "zeiterfassung.json").exists()


def test_user_data_temp_files_removed_with_data(tmp_path, quiet):
    _touch(tmp_path / "zeiterfassung.json.ab.tmp")
    _touch(tmp_path / "sync_history.json.tmp")

    removal.execute_removal(str(tmp_path), True, "Linux")

    assert not tmp_path.exists()


def test_settings_file_is_removed_last(tmp_path, monkeypatch):
    _populate(tmp_path)
    order = []
    real_remove = os.remove

    def recording(path, *a, **k):
        order.append(os.path.basename(path))
        return real_remove(path, *a, **k)

    monkeypatch.setattr(os, "remove", recording)

    removal._delete_user_data(str(tmp_path))

    assert order[-1] == "settings.json"


def test_special_characters_in_base_path(tmp_path, quiet):
    base = tmp_path / "a[1] (x86)"
    _touch(base / "webhooks.json.corrupt-1")
    _touch(base / ".smtp-x.tmp")

    results = removal.execute_removal(str(base), False, "Linux")

    assert all(r.ok for r in results), results
    assert not (base / "webhooks.json.corrupt-1").exists()
    assert not (base / ".smtp-x.tmp").exists()


def test_real_forget_all_removes_keyring_entry_and_files(tmp_path, monkeypatch,
                                                         fake_keyring):
    """Kein Stub: Schlüssel aus token.json → Eintrag weg, dann die Dateien."""
    import json

    from src import keyring_store, oauth_utils

    fake = fake_keyring()
    key = "google-oauth:k1"
    fake.store[(keyring_store.service_for(key), key)] = "1//r"
    (tmp_path / "token.json").write_text(
        json.dumps({oauth_utils.REFRESH_TOKEN_KEY: key, "token": "t"}),
        encoding="utf-8")
    monkeypatch.setattr(removal, "disable_autostart", lambda system=None: None)

    results = removal.execute_removal(str(tmp_path), False, "Linux")

    assert all(r.ok for r in results), results
    assert fake.store == {}
    assert not (tmp_path / "token.json").exists()


# --- RemovalState: darf jetzt entfernt werden? ------------------------------

def test_state_begin_takes_the_guard_and_never_gives_it_back():
    import threading

    guard = threading.Lock()
    state = removal.RemovalState()

    assert state.begin(guard) is True
    assert state.active is True
    assert guard.locked()


def test_state_begin_refuses_while_a_sync_holds_the_guard():
    """I5 / Review Focus 5: nichts wird angetastet."""
    import threading

    guard = threading.Lock()
    guard.acquire()
    state = removal.RemovalState()

    assert state.begin(guard) is False
    assert state.active is False


def test_state_begin_without_a_guard():
    state = removal.RemovalState()
    assert state.begin(None) is True and state.active is True


def test_state_claim_tells_a_second_call_from_a_running_sync():
    """M11: der zweite Aufruf sieht den selbst belegten Guard — das ist kein Sync."""
    import threading

    guard = threading.Lock()
    state = removal.RemovalState()

    assert state.claim(guard) == "started"
    assert state.claim(guard) == "running"
    assert state.active is True


def test_state_claim_reports_a_real_sync():
    import threading

    guard = threading.Lock()
    guard.acquire()
    state = removal.RemovalState()

    assert state.claim(guard) == "sync"
    assert state.active is False


def test_state_admits_everything_until_active_then_only_forced():
    """I2: fremde Callbacks anderer Worker dürfen nichts mehr schreiben."""
    state = removal.RemovalState()
    assert state.admits(False) is True

    state.begin(None)

    assert state.admits(False) is False
    assert state.admits(True) is True


def test_foreign_files_keep_the_folder_and_say_so(tmp_path):
    """M4 (#204): ✓ allein ließe den Nutzer glauben, der Ordner sei weg."""
    _touch(tmp_path / "fremd.txt")

    results = removal.run_removal(
        [("Datenordner", lambda: removal._remove_dir_if_empty(str(tmp_path)))])

    assert results[0].ok and "fremde Dateien" in results[0].note
    text = removal.format_summary(results, None, False)
    assert "✓ Datenordner — bleibt" in text


def test_empty_folder_is_removed_without_a_note(tmp_path):
    results = removal.run_removal(
        [("Datenordner", lambda: removal._remove_dir_if_empty(str(tmp_path)))])

    assert results == [StepResult("Datenordner", True)]
    assert not tmp_path.exists()


TRANSLOCATED = ("/private/var/folders/zy/jmx4mdfx6s36fdtd0_4ndl7c0000gn/T/"
                "AppTranslocation/613DF902-6BE1-4C37-A4C2-34/d/"
                "Zeiterfassung.app/Contents/MacOS/Zeiterfassung")


def test_translocated_app_has_no_file_hint():
    """M6: der Pfad unter AppTranslocation ist schreibgeschützt und dem Nutzer
    unbekannt — ihn zu nennen wäre falsch."""
    assert removal.is_translocated("Darwin", TRANSLOCATED)
    assert removal.app_file_hint("Darwin", {}, TRANSLOCATED) is None


def test_normal_mac_app_is_not_translocated():
    exe = "/Applications/Zeiterfassung.app/Contents/MacOS/Zeiterfassung"
    assert not removal.is_translocated("Darwin", exe)
    assert removal.app_file_hint("Darwin", {}, exe) == "/Applications/Zeiterfassung.app"


def test_translocation_marker_only_counts_on_macos():
    assert not removal.is_translocated("Linux", TRANSLOCATED)


def test_summary_explains_translocation_instead_of_a_path():
    text = removal.format_summary([StepResult("Autostart", True)], None,
                                  had_token=False, translocated=True)
    assert "App Translocation" in text
    assert "AppTranslocation" not in text  # kein Pfad
    assert "lösche sie selbst" not in text


def test_pending_update_keys_cleared_when_settings_stay(tmp_path, quiet):
    """M7: ohne „Nutzerdaten" bleibt settings.json — sie darf nicht auf die
    gelöschte Update-Datei zeigen."""
    pending = tmp_path / ".Zeiterfassung.update-1-ab"
    _touch(pending)
    cleared = []

    removal.execute_removal(str(tmp_path), False, "Linux",
                            pending_update_path=str(pending),
                            clear_pending=lambda: cleared.append(pending.exists()))

    # Geleert wird erst, nachdem die Datei weg ist.
    assert cleared == [False]


def test_pending_update_keys_untouched_when_settings_go(tmp_path, quiet):
    """Mit Häkchen verschwindet settings.json ohnehin; ein Schreiben davor
    wäre überflüssig, eines danach legte sie neu an."""
    pending = tmp_path / ".Zeiterfassung.update-1-ab"
    _touch(pending)
    cleared = []

    removal.execute_removal(str(tmp_path), True, "Linux",
                            pending_update_path=str(pending),
                            clear_pending=lambda: cleared.append(1))

    assert cleared == []
    assert not pending.exists()


def test_pending_update_keys_kept_when_file_cannot_be_deleted(tmp_path, quiet,
                                                              monkeypatch):
    pending = tmp_path / ".Zeiterfassung.update-1-ab"
    _touch(pending)
    cleared = []

    def boom(_path):
        raise OSError("gesperrt")

    monkeypatch.setattr(removal.self_update, "discard_download", boom)

    results = removal.execute_removal(str(tmp_path), False, "Linux",
                                      pending_update_path=str(pending),
                                      clear_pending=lambda: cleared.append(1))

    assert cleared == []
    assert [r.ok for r in results if r.name == "Vorbereitetes Update"] == [False]


def test_the_mobile_devices_file_is_removed_and_ignored():
    import pathlib
    assert "mobile_devices.json" in removal.CREDENTIAL_FILES
    assert "mobile_keys.json" in removal.CREDENTIAL_FILES
    ignore = (pathlib.Path(__file__).resolve().parent.parent / ".gitignore")
    lines = ignore.read_text(encoding="utf-8").splitlines()
    assert "mobile_devices.json" in lines and "mobile_devices.json.corrupt-*" in lines
    assert "mobile_keys.json" in lines and "mobile_keys.json.corrupt-*" in lines
    assert "mobile_relay.json" in removal.CREDENTIAL_FILES
    assert "mobile_relay.json" in lines and "mobile_relay.json.corrupt-*" in lines
    installer = (pathlib.Path(__file__).resolve().parent.parent / "installer.iss").read_text(encoding="utf-8")
    assert '{app}\\mobile_relay.json' in installer
    assert "mobile_box.json" in removal.CREDENTIAL_FILES
    assert "mobile_box.json" in lines and "mobile_box.json.corrupt-*" in lines
    assert '{app}\\mobile_box.json' in installer
    assert "DeleteMatching('mobile_box.json.corrupt-*')" in installer


def test_the_cursor_temp_file_is_ignored_removed_and_uninstalled(tmp_path, quiet):
    """`json_store.atomic_write_json` legt `mobile_box_cursor.json.<zufall>.tmp` an."""
    import pathlib
    import tempfile
    root = pathlib.Path(__file__).resolve().parent.parent
    lines = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "mobile_box_cursor.json.*.tmp" in lines
    installer = (root / "installer.iss").read_text(encoding="utf-8")
    assert "DeleteMatching('mobile_box_cursor.json.*.tmp')" in installer
    fd, leftover = tempfile.mkstemp(dir=str(tmp_path), prefix="mobile_box_cursor.json.",
                                    suffix=".tmp")
    os.close(fd)

    removal.execute_removal(str(tmp_path), False, "Linux")

    assert not os.path.exists(leftover)


# --- Temp-Präfixe der Secret-Schreiber passen zur Aufräum-Suche (#358) -------

# Welche Credential-Datei schreibt welches Modul über `secure_file.write_secret_*`.
_SECRET_WRITERS = {
    "token.json": "src.oauth_utils",
    "instance-secret": "src.single_instance",
    "webhooks.json": "src.webhook_store",
    "smtp.json": "src.smtp_store",
    "api-token": "src.api_auth",
    "mobile_keys.json": "src.mobile_keys",
    "mobile_relay.json": "src.mobile_relay_store",
    "mobile_box.json": "src.mobile_box_store",
}
# Nicht über `secure_file` geschrieben: vom Nutzer abgelegt bzw. nur Token-Hashes (`json_store`).
_NOT_SECRET_WRITTEN = {"credentials.json", "mobile_devices.json", "mobile_box_cursor.json"}
_WRITER_FUNCS = {"write_secret_bytes", "write_secret_text", "write_secret_json"}


def _resolve_prefix(node, module_name):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        module = importlib.import_module(module_name)
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(str(value.value))
            elif isinstance(value, ast.FormattedValue) and isinstance(value.value, ast.Name):
                parts.append(str(getattr(module, value.value.id)))
            else:
                raise AssertionError(f"{module_name}: Präfix nicht auflösbar")
        return "".join(parts)
    raise AssertionError(f"{module_name}: Präfix ist kein Literal")


def _secret_writer_prefixes():
    """{Modul: Präfix} aller Aufrufe von `write_secret_*` mit `prefix=` in `src/` (außer `secure_file`)."""
    root = pathlib.Path(__file__).resolve().parent.parent
    found = {}
    for path in sorted((root / "src").rglob("*.py")):
        rel = path.relative_to(root).with_suffix("")
        module_name = ".".join(rel.parts)
        if module_name == "src.secure_file":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name not in _WRITER_FUNCS:
                continue
            for keyword in node.keywords:
                if keyword.arg == "prefix":
                    found.setdefault(module_name, set()).add(_resolve_prefix(keyword.value, module_name))
    return found


def test_every_credential_file_is_classified_for_the_temp_sweep():
    assert set(_SECRET_WRITERS) | _NOT_SECRET_WRITTEN == set(removal.CREDENTIAL_FILES)
    assert set(_secret_writer_prefixes()) == set(_SECRET_WRITERS.values())


@pytest.mark.parametrize("filename, module_name", sorted(_SECRET_WRITERS.items()))
def test_a_leftover_temp_file_of_every_secret_writer_is_swept(tmp_path, filename, module_name):
    prefixes = _secret_writer_prefixes().get(module_name)
    assert prefixes, f"{module_name} ruft write_secret_* nicht mit prefix= auf"
    for prefix in prefixes:
        leftover = tmp_path / f"{prefix}k3j9_x2.tmp"            # so benennt mkstemp(prefix, ".tmp")
        _touch(leftover)

        assert str(leftover) in removal._credential_paths(str(tmp_path)), (filename, prefix)


# --- Boxen am Relay (#358) ---------------------------------------------------

def _box_secrets():
    from src.mobile_relay_codec import generate_box_secret
    return generate_box_secret(), generate_box_secret()


def _write_boxes(base, pending, device):
    import json
    _touch(base / "mobile_box.json", json.dumps({
        "schema_version": 1,
        "pending": {"secret": pending, "created_at": "2026-11-03T10:00:00Z"},
        "devices": {"phone-0001": {"secret": device}}}))


def test_removal_deletes_all_boxes_before_credentials(tmp_path, quiet, monkeypatch):
    pending, device = _box_secrets()
    _populate(tmp_path)
    _write_boxes(tmp_path, pending, device)
    seen = []
    monkeypatch.setattr(box_relay, "delete_box",
                        lambda s: seen.append((s, (tmp_path / "mobile_box.json").exists())) or True)

    results = removal.execute_removal(str(tmp_path), False, "Linux")

    assert seen == [(pending, True), (device, True)]
    assert all(r.ok for r in results), results
    assert not (tmp_path / "mobile_box.json").exists()
    assert [r.name for r in results].index(removal.RELAY_STEP) < [r.name for r in results].index("Zugangsdaten")


def test_removal_continues_when_relay_unreachable(tmp_path, quiet, monkeypatch):
    pending, device = _box_secrets()
    _populate(tmp_path)
    _write_boxes(tmp_path, pending, device)
    monkeypatch.setattr(box_relay, "delete_box", lambda s: False)

    results = removal.execute_removal(str(tmp_path), True, "Linux")

    assert all(r.ok for r in results), results
    assert not (tmp_path / "token.json").exists()
    box = next(r for r in results if r.name == removal.RELAY_STEP)
    assert "2" in box.note and "14 Tagen" in box.note
    text = removal.format_summary(results, None, False)
    assert "14 Tagen" in text
    assert pending not in text and device not in text


def test_removal_with_unreadable_box_file_does_not_overwrite_it(tmp_path, quiet, monkeypatch):
    pending, device = _box_secrets()
    _write_boxes(tmp_path, pending, device)
    before = (tmp_path / "mobile_box.json").read_bytes()
    calls = []
    monkeypatch.setattr(box_relay, "delete_box", lambda s: calls.append(s) or True)

    def boom(path):
        raise OSError("gesperrt")

    monkeypatch.setattr("src.mobile_box_store.load_json_or_quarantine", boom)
    steps = dict(removal.plan_removal(str(tmp_path), False, "Linux"))
    steps[removal.RELAY_STEP]()                    # wirft nicht, Datei bleibt unberührt
    assert calls == []
    assert (tmp_path / "mobile_box.json").read_bytes() == before


def _recorder(calls):
    """Schreibt mit statt zu werfen: einen `AssertionError` finge der Catch-all des Abräumens
    als „nicht gelöscht“ ab, der Test bemerkte den Aufruf nie."""
    return lambda s: calls.append(s) or True


def test_removal_without_box_file_makes_no_network_call(tmp_path, quiet, monkeypatch):
    calls = []
    monkeypatch.setattr(box_relay, "delete_box", _recorder(calls))
    monkeypatch.setattr(push_relay, "delete_device", _recorder(calls))
    results = removal.execute_removal(str(tmp_path), False, "Linux")
    assert all(r.ok and not r.note for r in results if r.name == removal.RELAY_STEP)
    assert calls == []


def test_plan_removal_makes_no_network_call(tmp_path, quiet, monkeypatch):
    pending, device = _box_secrets()
    _write_boxes(tmp_path, pending, device)
    _write_push(tmp_path, PUSH_SECRET)
    calls = []
    monkeypatch.setattr(box_relay, "delete_box", _recorder(calls))
    monkeypatch.setattr(push_relay, "delete_device", _recorder(calls))
    removal.plan_removal(str(tmp_path), False, "Linux")
    assert calls == []


# --- Push-Geräte am Relay (#606) --------------------------------------------

PUSH_SECRET = "P" * 43


def _write_push(base, *secrets):
    from src.mobile_relay_store import MobileRelayStore
    relay = MobileRelayStore(str(base / "mobile_relay.json"))
    for index, secret in enumerate(secrets, start=1):
        relay.set(f"phone-{index:04d}", secret)


def test_removal_deletes_the_push_devices_before_credentials(tmp_path, quiet, monkeypatch):
    _populate(tmp_path)
    _write_push(tmp_path, PUSH_SECRET)
    seen = []
    monkeypatch.setattr(push_relay, "delete_device",
                        lambda s: seen.append((s, (tmp_path / "mobile_relay.json").exists())) or True)

    results = removal.execute_removal(str(tmp_path), False, "Linux")

    assert seen == [(PUSH_SECRET, True)]
    assert all(r.ok for r in results), results
    assert not (tmp_path / "mobile_relay.json").exists()


def test_after_deleting_push_devices_the_summary_names_what_to_do_on_the_phone(
        tmp_path, quiet, monkeypatch):
    """Die Web-App legt ihr Push-Objekt beim nächsten Zeitplan neu an: ein ✓ allein ließe
    glauben, die Erinnerungen hörten auf."""
    _write_push(tmp_path, PUSH_SECRET)
    monkeypatch.setattr(push_relay, "delete_device", lambda s: True)

    results = removal.execute_removal(str(tmp_path), False, "Linux")

    step = next(r for r in results if r.name == removal.RELAY_STEP)
    assert step.ok and "Handy" in step.note and "Benachrichtigungen" in step.note
    assert "nicht gelöscht" not in step.note


def test_unreached_push_devices_are_named_with_their_period(tmp_path, quiet, monkeypatch, caplog):
    import logging
    _populate(tmp_path)
    _write_push(tmp_path, PUSH_SECRET, "Q" * 43)
    monkeypatch.setattr(push_relay, "delete_device", lambda s: False)

    with caplog.at_level(logging.DEBUG):
        results = removal.execute_removal(str(tmp_path), False, "Linux")

    step = next(r for r in results if r.name == removal.RELAY_STEP)
    assert step.ok and "2 Push-Geräte am Relay nicht gelöscht" in step.note
    assert "90 Tagen ohne Aktualisierung" in step.note
    assert "Box" not in step.note
    blob = repr(results) + caplog.text + removal.format_summary(results, None, False)
    assert PUSH_SECRET not in blob


def test_an_unreachable_relay_names_boxes_and_push_devices_without_waiting_twice(
        tmp_path, quiet, monkeypatch):
    pending, device = _box_secrets()
    _populate(tmp_path)
    _write_boxes(tmp_path, pending, device)
    _write_push(tmp_path, PUSH_SECRET)
    monkeypatch.setattr(box_relay, "delete_box", lambda s: False)
    pushed = []
    monkeypatch.setattr(push_relay, "delete_device", _recorder(pushed))

    results = removal.execute_removal(str(tmp_path), False, "Linux")

    assert pushed == []                              # keine zweite Wartezeit
    step = next(r for r in results if r.name == removal.RELAY_STEP)
    assert "2 Boxen" in step.note and "14 Tagen" in step.note
    assert "1 Push-Gerät " in step.note and "90 Tagen" in step.note


def test_the_keyring_step_leaves_the_relay_to_its_own_step(tmp_path, monkeypatch):
    """Sonst liefe der Relay zweimal, und der Hinweis des eigenen Schritts fehlte."""
    calls = []
    monkeypatch.setattr(removal.secret_migration, "forget_all",
                        lambda base, **kwargs: calls.append(kwargs))
    steps = dict(removal.plan_removal(str(tmp_path), False, "Linux"))

    steps[removal.KEYRING_STEP]()

    assert calls == [{"relay": False}]


def test_removal_never_shows_or_logs_box_secrets(tmp_path, quiet, monkeypatch, caplog):
    import logging
    pending, device = _box_secrets()
    _write_boxes(tmp_path, pending, device)
    monkeypatch.setattr(box_relay, "delete_box", lambda s: False)
    with caplog.at_level(logging.DEBUG):
        results = removal.execute_removal(str(tmp_path), False, "Linux")
    blob = repr(results) + caplog.text
    assert pending not in blob and device not in blob


# --- Schlüsselbund: was stehen blieb (#605) ---------------------------------

def _keyring_result(tmp_path, monkeypatch, missed):
    monkeypatch.setattr(removal.secret_migration, "forget_all", lambda base, **_: missed)
    monkeypatch.setattr(removal.secret_migration, "forget_relay",
                        lambda base: removal.secret_migration.RelayCleanup(0, 0, 0))
    monkeypatch.setattr(removal, "disable_autostart", lambda system=None: None)
    results = removal.execute_removal(str(tmp_path), False, "Linux")
    return next(r for r in results if r.name == removal.KEYRING_STEP)


@pytest.mark.parametrize("missed, count", [(1, "1 Eintrag"), (2, "2 Einträge")])
def test_keyring_step_names_the_entries_that_may_remain(tmp_path, monkeypatch, missed, count):
    step = _keyring_result(tmp_path, monkeypatch, missed)

    assert step.ok
    assert step.note.startswith(f"{count} nicht gelöscht")
    assert "„Zeiterfassung“" in step.note


def test_keyring_step_without_failures_has_no_note(tmp_path, monkeypatch):
    assert _keyring_result(tmp_path, monkeypatch, 0).note == ""


def test_the_uninstaller_always_deletes_the_update_log():
    """#571: der Update-Helfer schreibt sein Protokoll neben die Exe. Ohne Löschen überstand es
    jede Deinstallation, und der Programmordner blieb mit dieser einen Datei stehen — auch im
    Silent-Uninstall und ohne „Daten löschen“, es ist weder Zugangs- noch Nutzerdatum."""
    from src import self_update

    text = _installer()
    start = text.index("procedure CurUninstallStepChanged")
    uninstall = text[start:text.index("if not UninstallSilent then", start)]
    assert (f"DeleteFile(ExpandConstant('{{app}}\\{self_update.HELPER_LOG_NAME}'));"
            in uninstall)


def test_the_update_helper_logs_under_the_name_the_uninstaller_deletes(monkeypatch, tmp_path):
    from src import self_update

    seen = {}
    monkeypatch.setattr(self_update, "windows_helper_script",
                        lambda pid, setup, exe, log, restart: seen.setdefault("log", log) or "")
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: None)
    exe = str(tmp_path / "Zeiterfassung.exe")

    self_update.apply_windows(exe, str(tmp_path / "Setup.exe"), pid=1, restart=False)

    assert seen["log"] == str(tmp_path / self_update.HELPER_LOG_NAME)
