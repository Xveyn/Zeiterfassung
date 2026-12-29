"""BackgroundTaskRunner: run() fuehrt fn im Thread aus und liefert das
Ergebnis ueber marshal an on_done. marshal wird im Test synchron gefakt."""

import os
import threading

import pytest

import src.background_tasks as bg
from src.background_tasks import BackgroundTaskRunner
from src.mail import TokenAuthError, TokenNetworkError
from src.settings import Settings


def _run_inline(fn, on_done):
    on_done(fn())


class _DictSettings(dict):
    """Settings-Stand-in: liest wie ein Dict, schreibt über `set` wie Settings."""

    def set(self, key, value):
        self[key] = value


def _runner(**overrides):
    settings = overrides.pop("settings", {})
    kw = dict(
        marshal=lambda cb: cb(),          # synchron ausfuehren
        settings=_DictSettings(settings) if type(settings) is dict else settings,
        base_path=overrides.pop("base_path", "."),
        reservation_store=overrides.pop("reservation_store", None),
        calendar_active=overrides.pop("calendar_active", lambda: False),
        storage=overrides.pop("storage", None),
    )
    kw.update(overrides)
    return BackgroundTaskRunner(**kw)


def test_run_executes_fn_and_delivers_result_to_on_done():
    done = threading.Event()
    received = {}

    def on_done(result):
        received["value"] = result
        done.set()

    _runner().run(lambda: 42, on_done)

    assert done.wait(timeout=5)
    assert received["value"] == 42


def test_run_without_on_done_still_executes_fn():
    ran = threading.Event()

    def fn():
        ran.set()
        return None

    _runner().run(fn)

    assert ran.wait(timeout=5)


def test_run_swallows_and_logs_fn_exception(caplog):
    # N19: wirft fn() unerwartet, darf der Worker nicht still sterben —
    # der Fehler wird geloggt und on_done feuert NICHT (kein halber Zustand).
    import logging
    entered = threading.Event()
    on_done_called = threading.Event()

    def boom():
        entered.set()
        raise RuntimeError("kaputt")

    with caplog.at_level(logging.ERROR):
        _runner().run(boom, on_done=lambda _r: on_done_called.set())
        assert entered.wait(timeout=5)          # fn lief
        assert not on_done_called.wait(timeout=0.5)  # on_done NICHT gefeuert

    assert any("Hintergrund-Task fehlgeschlagen" in r.message for r in caplog.records)


def test_check_update_skips_when_not_due(monkeypatch):
    import src.background_tasks as bg
    monkeypatch.setattr(bg, "should_check", lambda last, freq: False)
    called = {"n": 0}
    monkeypatch.setattr(bg, "check_for_update",
                        lambda repo, include: called.__setitem__("n", called["n"] + 1))
    r = _runner(settings={
        "last_update_check_at": None, "update_check_frequency": "daily",
    })
    r.check_update(on_result=lambda rel, newer: None)
    import time
    time.sleep(0.2)
    assert called["n"] == 0


def test_check_update_reads_frequency_from_settings(monkeypatch):
    import src.background_tasks as bg
    seen = {}

    def fake_should_check(last, freq):
        seen["frequency"] = freq
        return False

    monkeypatch.setattr(bg, "should_check", fake_should_check)
    r = _runner(settings={
        "last_update_check_at": None, "update_check_frequency": "weekly",
    })
    r.check_update(on_result=lambda rel, newer: None)
    import time
    time.sleep(0.2)
    assert seen["frequency"] == "weekly"


def test_check_update_uses_stable_channel_by_default(monkeypatch):
    import src.background_tasks as bg
    seen = {}

    def fake_check(repo, include):
        seen["include"] = include
        return None            # None, damit der Worker sauber abbricht

    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", fake_check)
    r = _runner(settings={
        "last_update_check_at": None, "update_check_frequency": "daily",
        "prerelease_updates_enabled": False,
    })
    r.check_update(on_result=lambda rel, newer: None)
    import time
    time.sleep(0.2)
    assert seen["include"] is False


def test_check_update_passes_prerelease_flag_from_settings(monkeypatch):
    import src.background_tasks as bg
    seen = {}

    def fake_check(repo, include):
        seen["include"] = include
        return None

    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", fake_check)
    r = _runner(settings={
        "last_update_check_at": None, "update_check_frequency": "daily",
        "prerelease_updates_enabled": True,
    })
    r.check_update(on_result=lambda rel, newer: None)
    import time
    time.sleep(0.2)
    assert seen["include"] is True


def test_check_update_compares_against_installed_release_id(monkeypatch):
    import src.background_tasks as bg
    from src.updater import Release

    release = Release(
        version="1.19.0", html_url="x", assets=(),
        release_id="1.19.0-pre.2", is_prerelease=True,
    )
    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", lambda repo, include: release)
    monkeypatch.setattr(bg, "installed_release_id", lambda: "1.19.0-pre.1")
    got = {}
    r = _runner(settings={
        "last_update_check_at": None, "update_check_frequency": "daily",
        "prerelease_updates_enabled": True,
    })
    r.check_update(on_result=lambda rel, newer: got.update(rel=rel, newer=newer))
    import time
    time.sleep(0.3)
    assert got["newer"] is True
    assert got["rel"] is release


def test_reconcile_on_start_skips_when_calendar_inactive():
    ran = {"n": 0}
    r = _runner(calendar_active=lambda: False)
    r.reconcile_on_start(on_ok=lambda result: ran.__setitem__("n", ran["n"] + 1))
    import time
    time.sleep(0.2)
    assert ran["n"] == 0


def test_fetch_sender_email_noop_without_token(tmp_path):
    # base_path ohne token.json -> fetch_user_email darf nicht aufgerufen werden
    import src.background_tasks as bg

    called = {"n": 0}
    orig = bg.fetch_user_email
    bg.fetch_user_email = lambda *a, **k: called.__setitem__("n", called["n"] + 1) or ""
    try:
        _runner(base_path=str(tmp_path)).fetch_sender_email()
        import time
        time.sleep(0.2)
    finally:
        bg.fetch_user_email = orig
    assert called["n"] == 0


def test_reconcile_on_start_passes_storage_and_result_to_on_ok(monkeypatch):
    import src.background_tasks as bt_module

    captured = {}

    def fake_reconcile(reservation_store, settings, base_path, storage, data_lock=None,
                       vacation_store=None):
        captured["storage"] = storage
        return {"ok": True, "error": "", "tb": "", "limit_warnings": ["w"]}

    monkeypatch.setattr(bt_module, "run_calendar_reconcile", fake_reconcile)

    received = {}
    sentinel_storage = object()
    r = _runner(calendar_active=lambda: True, storage=sentinel_storage)
    r.reconcile_on_start(on_ok=lambda result: received.__setitem__("result", result))

    import time
    time.sleep(0.2)
    assert captured["storage"] is sentinel_storage
    assert received["result"]["limit_warnings"] == ["w"]


def test_trigger_reconcile_passes_storage_through(monkeypatch):
    import src.background_tasks as bt_module

    captured = {}

    def fake_reconcile(reservation_store, settings, base_path, storage, data_lock=None,
                       vacation_store=None):
        captured["storage"] = storage
        return {"ok": True, "error": "", "tb": "", "limit_warnings": []}

    monkeypatch.setattr(bt_module, "run_calendar_reconcile", fake_reconcile)

    done = threading.Event()
    sentinel_storage = object()
    r = _runner(calendar_active=lambda: True, storage=sentinel_storage)
    r.trigger_reconcile(lambda result, done=done: done.set())

    assert done.wait(timeout=5)
    assert captured["storage"] is sentinel_storage


# --- refresh_token / fetch_sender_email ------------------------------------
#
# Beide liefern ihr Ergebnis über on_done im UI-Thread aus. Der Marshal-Fake
# meldet, wann das passiert ist — so wartet der Test auf das Ende des
# Workers statt auf eine geratene Schlafdauer.

def _runner_reporting_done(**overrides):
    finished = threading.Event()

    def marshal(callback):
        try:
            callback()
        finally:
            finished.set()

    return _runner(marshal=marshal, **overrides), finished


def _fake_refresh(monkeypatch, raises=None, calls=None):
    def fake(token_path, sync_enabled=False, gcal_enabled=False):
        if calls is not None:
            calls.append((token_path, sync_enabled, gcal_enabled))
        if raises is not None:
            raise raises

    monkeypatch.setattr(bg, "refresh_token_if_needed", fake)


def test_refresh_token_reports_an_auth_error(monkeypatch):
    """Widerrufener Token: der Nutzer muss es erfahren, sonst scheitert erst
    der nächste Versand."""
    _fake_refresh(monkeypatch, raises=TokenAuthError("Token widerrufen"))
    auth_errors, errors = [], []
    runner, finished = _runner_reporting_done()

    runner.refresh_token(on_auth_error=auth_errors.append, on_error=errors.append)

    assert finished.wait(timeout=5)
    assert auth_errors == ["Token widerrufen"]
    assert errors == []


@pytest.mark.parametrize("raises", [
    pytest.param(TokenNetworkError("offline"), id="offline"),
    pytest.param(None, id="erfolgreich"),
])
def test_refresh_token_stays_silent_when_offline_or_fine(monkeypatch, raises):
    """Ein Offline-Start ist kein Fehler — ein Dialog beim Hochfahren im Zug
    wäre genau die Störung, die der stille Refresh vermeiden soll."""
    _fake_refresh(monkeypatch, raises=raises)
    auth_errors, errors = [], []
    runner, finished = _runner_reporting_done()

    runner.refresh_token(on_auth_error=auth_errors.append, on_error=errors.append)

    assert finished.wait(timeout=5)
    assert auth_errors == []
    assert errors == []


def test_refresh_token_reports_an_unexpected_error_with_traceback(monkeypatch):
    """--noconsole schluckt stderr: der Traceback im Dialog ist die einzige
    Spur eines unerwarteten Fehlers."""
    _fake_refresh(monkeypatch, raises=ValueError("token.json kaputt"))
    auth_errors, errors = [], []
    runner, finished = _runner_reporting_done()

    runner.refresh_token(on_auth_error=auth_errors.append, on_error=errors.append)

    assert finished.wait(timeout=5)
    assert auth_errors == []
    assert len(errors) == 1
    assert "Traceback" in errors[0]
    assert "ValueError: token.json kaputt" in errors[0]


def test_refresh_token_requests_the_scopes_of_all_enabled_features(monkeypatch, tmp_path):
    """Gmail, Drive und Kalender teilen einen Token. Refresht der Start ihn
    ohne die Flags, fehlen danach die Scopes der eingeschalteten Features."""
    calls = []
    _fake_refresh(monkeypatch, calls=calls)
    runner, finished = _runner_reporting_done(
        base_path=str(tmp_path),
        settings={"sync_enabled": True, "gcal_enabled": True})

    runner.refresh_token(on_auth_error=lambda msg: None, on_error=lambda tb: None)

    assert finished.wait(timeout=5)
    assert calls == [(os.path.join(str(tmp_path), "token.json"), True, True)]


def _sender_email_setup(tmp_path, monkeypatch, fetched):
    (tmp_path / "token.json").write_text("{}", encoding="utf-8")
    settings = Settings(str(tmp_path / "settings.json"))
    settings.set("sender_email", "alt@example.com")
    monkeypatch.setattr(
        bg, "fetch_user_email",
        lambda token_path, sync_enabled=False, gcal_enabled=False: fetched)
    return _runner_reporting_done(settings=settings, base_path=str(tmp_path))


def test_fetch_sender_email_caches_a_changed_address(tmp_path, monkeypatch):
    runner, finished = _sender_email_setup(tmp_path, monkeypatch, "neu@example.com")

    runner.fetch_sender_email()

    assert finished.wait(timeout=5)
    assert Settings(str(tmp_path / "settings.json")).get("sender_email") == "neu@example.com"


@pytest.mark.parametrize("fetched", [
    pytest.param("", id="leer"),
    pytest.param(None, id="keine-antwort"),
])
def test_fetch_sender_email_keeps_the_cached_address_without_a_result(
        tmp_path, monkeypatch, fetched):
    """Kein Ergebnis heißt „nicht ermittelbar“, nicht „keine Adresse“ — der
    Cache darf davon nicht geleert werden."""
    runner, finished = _sender_email_setup(tmp_path, monkeypatch, fetched)

    runner.fetch_sender_email()

    assert finished.wait(timeout=5)
    assert Settings(str(tmp_path / "settings.json")).get("sender_email") == "alt@example.com"


@pytest.mark.parametrize("outcome", ["ok", "auth", "error", "keyring"])
def test_start_refresh_calls_on_finished_after_every_outcome(outcome, monkeypatch):
    """Der Umzug der Zugangsdaten hängt an on_finished (#101) — er muss nach
    JEDEM Ausgang kommen, sonst zöge eine Installation nie um."""
    from src import background_tasks
    from src.mail import TokenAuthError
    from src.oauth_utils import TokenKeyringUnavailable

    def fake_refresh(*a, **k):
        if outcome == "auth":
            raise TokenAuthError("invalid_grant")
        if outcome == "error":
            raise RuntimeError("kaputt")
        if outcome == "keyring":
            raise TokenKeyringUnavailable()
        return "valid"

    monkeypatch.setattr(background_tasks, "refresh_token_if_needed", fake_refresh)
    runner = background_tasks.BackgroundTaskRunner.__new__(background_tasks.BackgroundTaskRunner)
    runner._base_path = "."
    runner._settings = {"sync_enabled": False, "gcal_enabled": False}
    runner.run = _run_inline
    events = []

    runner.refresh_token(on_auth_error=lambda m: events.append("auth"),
                         on_error=lambda tb: events.append("error"),
                         on_finished=lambda: events.append("finished"))

    assert events[-1] == "finished" and events.count("finished") == 1
    assert ("auth" in events) == (outcome == "auth")
    assert ("error" in events) == (outcome == "error")


def test_migrate_secrets_reports_the_result(tmp_path, monkeypatch):
    from src import background_tasks, secret_migration
    reports = []
    runner = background_tasks.BackgroundTaskRunner.__new__(background_tasks.BackgroundTaskRunner)
    runner._base_path = str(tmp_path)
    runner.run = _run_inline
    monkeypatch.setattr(secret_migration, "migrate",
                        lambda path, store: secret_migration.MigrationReport(token_moved=True))
    runner.migrate_secrets(object(), reports.append)
    assert reports == [secret_migration.MigrationReport(token_moved=True)]


def test_migrate_secrets_swallows_and_logs_unexpected_errors(tmp_path, monkeypatch, caplog):
    from src import background_tasks, secret_migration
    reports = []
    runner = background_tasks.BackgroundTaskRunner.__new__(background_tasks.BackgroundTaskRunner)
    runner._base_path = str(tmp_path)
    runner.run = _run_inline

    def boom(*a):
        raise RuntimeError("kaputt")

    monkeypatch.setattr(secret_migration, "migrate", boom)
    runner.migrate_secrets(object(), reports.append)
    assert reports == [] and "Umzug der Zugangsdaten" in caplog.text


def _capturing_reconcile(captured):
    def fake_reconcile(reservation_store, settings, base_path, storage,
                       data_lock=None, vacation_store=None):
        captured["store"] = reservation_store
        return {"ok": True, "error": "", "tb": "", "limit_warnings": []}
    return fake_reconcile


def test_trigger_reconcile_passes_store_only_when_reservations_enabled(monkeypatch):
    import src.background_tasks as bt_module

    sentinel = object()
    for enabled, expected in ((True, sentinel), (False, None)):
        captured = {}
        monkeypatch.setattr(bt_module, "run_calendar_reconcile",
                            _capturing_reconcile(captured))
        done = threading.Event()
        r = _runner(calendar_active=lambda: True, reservation_store=sentinel,
                    settings={"reservations_enabled": enabled})
        r.trigger_reconcile(lambda result, done=done: done.set())
        assert done.wait(timeout=5)
        assert captured["store"] is expected


def test_reconcile_on_start_passes_store_only_when_reservations_enabled(monkeypatch):
    import src.background_tasks as bt_module

    sentinel = object()
    for enabled, expected in ((True, sentinel), (False, None)):
        captured = {}
        monkeypatch.setattr(bt_module, "run_calendar_reconcile",
                            _capturing_reconcile(captured))
        got = threading.Event()
        r = _runner(calendar_active=lambda: True, reservation_store=sentinel,
                    settings={"reservations_enabled": enabled})
        r.reconcile_on_start(on_ok=lambda result, got=got: got.set())
        assert got.wait(timeout=5)
        assert captured["store"] is expected


# --- Log (Xveyn#401): Ergebnis des Update-Checks --------------------------------------------------


def _rel():
    from src.updater import Release
    return Release(version="9.9.9", html_url="https://x/v9.9.9", assets=())


@pytest.fixture(autouse=True)
def _no_changelog_download(monkeypatch):
    """Der Start-Check lädt den Changelog mit (#579) — in Tests nie aus dem Netz."""
    monkeypatch.setattr(bg, "fetch_changelog_entry", lambda repo, version: None)


def _check_with(monkeypatch, release, installed="1.0.0"):
    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", lambda repo, include: release)
    monkeypatch.setattr(bg, "installed_release_id", lambda: installed)
    r = _runner(settings={"last_update_check_at": None,
                          "update_check_frequency": "daily",
                          "prerelease_updates_enabled": False})
    r.run = _run_inline
    r.check_update(on_result=lambda rel, newer: None)


def test_check_update_logs_newer_release(monkeypatch, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="src.background_tasks"):
        _check_with(monkeypatch, _rel())
    assert [r.getMessage() for r in caplog.records] == [
        "Update-Check: installiert 1.0.0, neueste 9.9.9 (neuer)"]


def test_check_update_logs_up_to_date(monkeypatch, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="src.background_tasks"):
        _check_with(monkeypatch, _rel(), installed="9.9.9")
    assert [r.getMessage() for r in caplog.records] == [
        "Update-Check: installiert 9.9.9, neueste 9.9.9 (aktuell)"]


def test_check_update_logs_when_no_release_found(monkeypatch, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="src.background_tasks"):
        _check_with(monkeypatch, None)
    assert [r.getMessage() for r in caplog.records] == [
        "Update-Check: keine Veröffentlichung gefunden"]


def test_check_update_logs_throttle_with_last_check(monkeypatch, caplog):
    import logging
    monkeypatch.setattr(bg, "should_check", lambda last, freq: False)
    r = _runner(settings={"last_update_check_at": "2026-11-05",
                          "update_check_frequency": "daily"})
    with caplog.at_level(logging.INFO, logger="src.background_tasks"):
        r.check_update(on_result=lambda rel, newer: None)
    assert [x.getMessage() for x in caplog.records] == [
        "Update-Check übersprungen: Drossel, Frequenz 'daily', "
        "zuletzt geprüft 2026-11-05"]


def test_check_update_logs_disabled_differently_from_throttle(monkeypatch, caplog):
    import logging
    monkeypatch.setattr(bg, "should_check", lambda last, freq: False)
    r = _runner(settings={"last_update_check_at": None,
                          "update_check_frequency": "never"})
    with caplog.at_level(logging.INFO, logger="src.background_tasks"):
        r.check_update(on_result=lambda rel, newer: None)
    assert [x.getMessage() for x in caplog.records] == [
        "Update-Check übersprungen: ausgeschaltet (Frequenz 'never')"]


def _messages(caplog):
    return [(x.levelname, x.getMessage()) for x in caplog.records]


def test_check_update_outcomes_are_told_apart_in_the_log(monkeypatch, caplog):
    """Drossel, ausgeschaltet, Abruf fehlgeschlagen: drei verschiedene Zeilen.
    Der Abruf läuft durch das echte `updater` (nur `urlopen` ist ersetzt),
    sonst prüfte der Test nicht, dass Ursache *und* Folgezeile erscheinen."""
    import logging
    from urllib.error import HTTPError

    monkeypatch.setattr(bg, "installed_release_id", lambda: "1.0.0")
    texts = {}

    def run_case(name, frequency, should, fetch_error=None):
        monkeypatch.setattr(bg, "should_check", lambda last, freq: should)
        if fetch_error is not None:
            monkeypatch.setattr("src.updater.urlopen",
                                lambda *a, **k: (_ for _ in ()).throw(fetch_error))
        r = _runner(settings={"last_update_check_at": "2026-11-05",
                              "update_check_frequency": frequency,
                              "prerelease_updates_enabled": False})
        r.run = _run_inline
        caplog.clear()
        with caplog.at_level(logging.INFO):
            r.check_update(on_result=lambda rel, newer: None)
        texts[name] = _messages(caplog)

    run_case("throttle", "daily", False)
    run_case("never", "never", False)
    run_case("http403", "daily", True,
             HTTPError(url="x", code=403, msg="rate limit", hdrs=None, fp=None))

    assert len(texts["throttle"]) == 1 and "Drossel" in texts["throttle"][0][1]
    assert len(texts["never"]) == 1 and "ausgeschaltet" in texts["never"][0][1]
    # Fehlschlag: erst die Ursache (WARNING, mit Status), dann das Ergebnis.
    assert [lvl for lvl, _ in texts["http403"]] == ["WARNING", "INFO"]
    assert "HTTP 403" in texts["http403"][0][1]
    assert "keine Veröffentlichung" in texts["http403"][1][1]
    assert len({m for t in texts.values() for _, m in t}) == 4


def test_check_update_log_does_not_leak_exception_text(monkeypatch, caplog):
    import logging
    from urllib.error import URLError

    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr("src.updater.urlopen", lambda *a, **k: (_ for _ in ()).throw(
        URLError("proxy-auth user:hunter2@proxy.example")))
    r = _runner(settings={"last_update_check_at": None,
                          "update_check_frequency": "daily",
                          "prerelease_updates_enabled": False})
    r.run = _run_inline
    with caplog.at_level(logging.DEBUG):
        r.check_update(on_result=lambda rel, newer: None)
    assert "URLError" in caplog.text
    assert "hunter2" not in caplog.text


def _stable_release():
    from src.updater import Release
    return Release(version="1.30.1", html_url="https://x/v1.30.1", assets=(),
                   release_id="1.30.1")


def _check_once(r):
    """Start-Check synchron: Worker und `on_done` laufen im Aufruf (wie
    `_check_with`), damit kein Test auf einen Thread warten muss."""
    got = {}
    r.run = _run_inline
    r.check_update(on_result=lambda rel, newer: got.update(rel=rel, newer=newer))
    return got


def test_check_update_remembers_the_release_and_loads_its_changelog_once(monkeypatch):
    """#579: der Start-Check füllt den Zwischenstand des Updates-Tabs, samt
    Changelog — geladen nur, solange er zu dieser Version noch fehlt."""
    from src.updater import UPDATE_CACHE_KEY, read_update_cache

    release = _stable_release()
    fetched = []
    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", lambda repo, include: release)
    monkeypatch.setattr(bg, "installed_release_id", lambda: "1.30.0")
    monkeypatch.setattr(bg, "fetch_changelog_entry",
                        lambda repo, version: fetched.append(version) or "- Neu")
    r = _runner(settings={"last_update_check_at": None, "update_check_frequency": "daily",
                          "prerelease_updates_enabled": False})

    assert _check_once(r)["newer"] is True
    _check_once(r)

    cache = read_update_cache(r._settings[UPDATE_CACHE_KEY], include_prereleases=False)
    assert cache is not None and cache.release == release
    assert (cache.changelog_version, cache.changelog_text) == ("1.30.1", "- Neu")
    assert fetched == ["1.30.1"]


def test_check_update_keeps_the_stored_state_when_the_check_fails(monkeypatch):
    from src.updater import UPDATE_CACHE_KEY

    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", lambda repo, include: None)
    r = _runner(settings={"last_update_check_at": None, "update_check_frequency": "daily",
                          UPDATE_CACHE_KEY: {"stehen": "bleiben"}})

    assert _check_once(r) == {}                    # gescheitert: kein on_result
    assert r._settings[UPDATE_CACHE_KEY] == {"stehen": "bleiben"}


def test_check_update_on_the_prerelease_channel_stores_that_channel_without_download(monkeypatch):
    """Pre-Releases bringen ihre Notes mit: kein Changelog-Abruf, und der Stand
    trägt den Kanal, damit der Tab ihn nur mit gesetztem Häkchen zeigt."""
    from src.updater import UPDATE_CACHE_KEY, Release, read_update_cache

    pre = Release(version="1.30.1", html_url="https://x/pre", assets=(),
                  release_id="1.30.1-pre.1", is_prerelease=True, notes="* fix: x")
    fetched = []
    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", lambda repo, include: pre)
    monkeypatch.setattr(bg, "installed_release_id", lambda: "1.30.1")
    monkeypatch.setattr(bg, "fetch_changelog_entry",
                        lambda repo, version: fetched.append(version) or "x")
    r = _runner(settings={"last_update_check_at": None, "update_check_frequency": "daily",
                          "prerelease_updates_enabled": True})

    _check_once(r)

    assert fetched == []
    assert read_update_cache(r._settings[UPDATE_CACHE_KEY], include_prereleases=True).release == pre
    assert read_update_cache(r._settings[UPDATE_CACHE_KEY], include_prereleases=False) is None


def test_a_broken_changelog_download_does_not_stop_the_update_notice(monkeypatch):
    from src.updater import UPDATE_CACHE_KEY, read_update_cache

    def boom(repo, version):
        raise RuntimeError("kaputt")

    release = _stable_release()
    monkeypatch.setattr(bg, "should_check", lambda last, freq: True)
    monkeypatch.setattr(bg, "check_for_update", lambda repo, include: release)
    monkeypatch.setattr(bg, "installed_release_id", lambda: "1.30.0")
    monkeypatch.setattr(bg, "fetch_changelog_entry", boom)
    r = _runner(settings={"last_update_check_at": None, "update_check_frequency": "daily",
                          "prerelease_updates_enabled": False})

    assert _check_once(r)["newer"] is True
    cache = read_update_cache(r._settings[UPDATE_CACHE_KEY], include_prereleases=False)
    assert cache is not None and cache.changelog_text == ""


def test_post_hands_a_callback_to_marshal_without_running_it():
    queued = []
    ran = []
    _runner(marshal=queued.append).post(lambda: ran.append(1))

    assert ran == []
    queued[0]()
    assert ran == [1]


def test_posts_from_the_running_job_arrive_before_its_result():
    order = []
    done = threading.Event()
    runner = _runner()

    def fn():
        runner.post(lambda: order.append("Fortschritt"))
        return "Ergebnis"

    runner.run(fn, lambda result: (order.append(result), done.set()))

    assert done.wait(timeout=5)
    assert order == ["Fortschritt", "Ergebnis"]
