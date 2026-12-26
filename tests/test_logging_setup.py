# tests/test_logging_setup.py
import logging
import sys
import threading
import tkinter as tk
from logging.handlers import RotatingFileHandler

import pytest

from src.logging_setup import (
    setup_logging, get_log_path, active_log_file, LOG_SUBDIR, LOGFILE_NAME, PRIVATE_LOGGERS,
    QUIET_LOGGERS,
)


@pytest.fixture
def isolated_logging():
    """Fixture: Speichert + restored Root-Logger und Excepthooks pro Test."""
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    saved_quiet = {n: logging.getLogger(n).level
                   for n in (*QUIET_LOGGERS, *PRIVATE_LOGGERS)}
    saved_excepthook = sys.excepthook
    saved_thread_hook = threading.excepthook
    saved_tk_hook = tk.Tk.report_callback_exception
    yield
    # Cleanup: Handler schließen, damit das Logfile nicht von Windows gelockt bleibt.
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers = saved_handlers
    root.setLevel(saved_level)
    for name, level in saved_quiet.items():
        logging.getLogger(name).setLevel(level)
    sys.excepthook = saved_excepthook
    threading.excepthook = saved_thread_hook
    tk.Tk.report_callback_exception = saved_tk_hook


def test_setup_logging_creates_subdir_and_logfile(tmp_path, isolated_logging):
    log_path = setup_logging(str(tmp_path))
    assert log_path == str(tmp_path / LOG_SUBDIR / LOGFILE_NAME)
    assert (tmp_path / LOG_SUBDIR).is_dir()


def test_setup_logging_writes_log_records(tmp_path, isolated_logging):
    log_path = setup_logging(str(tmp_path))
    logging.getLogger("test").info("hallo welt")
    for h in logging.getLogger().handlers:
        h.flush()
    with open(log_path, "r", encoding="utf-8") as f:
        content = f.read()
    assert "hallo welt" in content
    assert "INFO" in content


def test_setup_logging_is_idempotent(tmp_path, isolated_logging):
    setup_logging(str(tmp_path))
    setup_logging(str(tmp_path))
    handlers = [
        h for h in logging.getLogger().handlers
        if isinstance(h, RotatingFileHandler)
    ]
    assert len(handlers) == 1


def test_setup_logging_installs_sys_excepthook(tmp_path, isolated_logging):
    original = sys.excepthook
    setup_logging(str(tmp_path))
    assert sys.excepthook is not original


def _logged(log_path):
    for h in logging.getLogger().handlers:
        h.flush()
    with open(log_path, "r", encoding="utf-8") as f:
        return f.read()


def test_an_uncaught_exception_is_logged_as_error_with_traceback(tmp_path, isolated_logging):
    log_path = setup_logging(str(tmp_path), console=False)
    try:
        raise ValueError("kaputt")
    except ValueError as exc:
        sys.excepthook(type(exc), exc, exc.__traceback__)
    content = _logged(log_path)
    assert "[ERROR]" in content and "Uncaught exception" in content
    assert "Traceback (most recent call last)" in content


def test_ctrl_c_is_one_info_line_without_traceback(tmp_path, isolated_logging):
    """Strg+C im Terminal beendet die App gewollt: kein ERROR, kein Traceback."""
    log_path = setup_logging(str(tmp_path), console=False)
    try:
        raise KeyboardInterrupt
    except KeyboardInterrupt as exc:
        sys.excepthook(type(exc), exc, exc.__traceback__)
    content = _logged(log_path)
    assert "[INFO]" in content and "Strg+C" in content
    assert "[ERROR]" not in content and "Traceback" not in content


def _run_thread(target):
    thread = threading.Thread(target=target, name="sync-worker")
    thread.start()
    thread.join()


def test_a_crashing_thread_is_logged_with_its_name_type_and_stack_but_not_its_text(
        tmp_path, isolated_logging):
    """#639: ohne Hook ginge der Fehler nur nach stderr, das es im Build nicht gibt. Der Text der
    Ausnahme bleibt draußen, er kann ein Geheimnis tragen (Schlüsselbund, Relay)."""
    log_path = setup_logging(str(tmp_path), console=False)

    def crash():
        secret = "geheim-" + "4711"
        try:
            raise KeyError(secret)
        except KeyError as exc:
            raise RuntimeError(f"Schlüssel {secret}") from exc

    _run_thread(crash)

    content = _logged(log_path)
    assert "[ERROR] sync-worker" in content
    assert "RuntimeError" in content
    assert "in crash" in content                              # der Stack zeigt die Stelle
    assert "geheim-4711" not in content


def test_a_thread_that_ends_itself_is_not_an_error(tmp_path, isolated_logging):
    log_path = setup_logging(str(tmp_path), console=False)
    _run_thread(sys.exit)
    assert "[ERROR]" not in _logged(log_path)


def test_ctrl_c_in_a_tk_callback_ends_the_app_without_error_dialog(
        tmp_path, isolated_logging, monkeypatch):
    """tkinter fängt im Callback alles außer `SystemExit` und reicht es an diesen
    Hook; Strg+C geht weiter an die Mainloop, die App endet wie sonst auch."""
    from tkinter import messagebox
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: shown.append(a))
    log_path = setup_logging(str(tmp_path), console=False)
    try:
        raise KeyboardInterrupt
    except KeyboardInterrupt as exc:
        with pytest.raises(KeyboardInterrupt):
            tk.Tk.report_callback_exception(None, type(exc), exc, exc.__traceback__)
    assert shown == []
    assert "[ERROR]" not in _logged(log_path)


def test_setup_logging_installs_tk_callback_excepthook(tmp_path, isolated_logging):
    original = tk.Tk.report_callback_exception
    setup_logging(str(tmp_path))
    assert tk.Tk.report_callback_exception is not original


def test_get_log_path_does_not_create_dir(tmp_path):
    path = get_log_path(str(tmp_path))
    assert path == str(tmp_path / LOG_SUBDIR / LOGFILE_NAME)
    assert not (tmp_path / LOG_SUBDIR).exists()


def _console_handlers():
    return [h for h in logging.getLogger().handlers
            if type(h) is logging.StreamHandler]


def test_setup_logging_console_adds_stream_handler_once(tmp_path, isolated_logging):
    setup_logging(str(tmp_path), console=True)
    setup_logging(str(tmp_path), console=True)
    assert len(_console_handlers()) == 1


def test_setup_logging_without_console_adds_no_stream_handler(tmp_path, isolated_logging):
    setup_logging(str(tmp_path), console=False)
    assert _console_handlers() == []


def test_setup_logging_console_auto_follows_frozen(tmp_path, isolated_logging, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    setup_logging(str(tmp_path))
    assert _console_handlers() == []


def test_setup_logging_console_auto_in_source_mode(tmp_path, isolated_logging, monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    setup_logging(str(tmp_path))
    assert len(_console_handlers()) == 1


def test_log_level_env_overrides_default(tmp_path, isolated_logging, monkeypatch):
    monkeypatch.setenv("ZEITERFASSUNG_LOG_LEVEL", "debug")
    setup_logging(str(tmp_path), console=False)
    assert logging.getLogger().level == logging.DEBUG


@pytest.mark.parametrize("value", ["", "quatsch", "42"])
def test_log_level_env_invalid_falls_back_to_default(
        tmp_path, isolated_logging, monkeypatch, value):
    monkeypatch.setenv("ZEITERFASSUNG_LOG_LEVEL", value)
    setup_logging(str(tmp_path), console=False)
    assert logging.getLogger().level == logging.INFO


def test_noisy_third_party_loggers_are_quieted(tmp_path, isolated_logging):
    setup_logging(str(tmp_path), console=False)
    for name, level in QUIET_LOGGERS.items():
        assert logging.getLogger(name).level == level


def test_noisy_loggers_stay_loud_under_debug(tmp_path, isolated_logging, monkeypatch):
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.NOTSET)
    monkeypatch.setenv("ZEITERFASSUNG_LOG_LEVEL", "DEBUG")
    setup_logging(str(tmp_path), console=False)
    for name in QUIET_LOGGERS:
        assert logging.getLogger(name).level == logging.NOTSET


@pytest.mark.parametrize("level", ["DEBUG", "INFO", ""])
def test_pdf_library_never_logs_the_report(tmp_path, isolated_logging,
                                           monkeypatch, level):
    # xhtml2pdf schreibt auf DEBUG das ganze Quell-HTML ins Log, mit
    # „Krankheit ausweisen“ also Krankheitstage samt Stunden.
    logging.getLogger("xhtml2pdf").setLevel(logging.NOTSET)
    monkeypatch.setenv("ZEITERFASSUNG_LOG_LEVEL", level)
    setup_logging(str(tmp_path), console=False)
    for name in ("xhtml2pdf", "xhtml2pdf.document", "xhtml2pdf.parser"):
        logger = logging.getLogger(name)
        assert not logger.isEnabledFor(logging.DEBUG)
        assert not logger.isEnabledFor(logging.INFO)
        assert logger.isEnabledFor(logging.WARNING)


def test_googleapiclient_http_is_not_quieted():
    # Die 403-Warnungen dort sind das Signal für einen fehlenden Scope (#45).
    assert "googleapiclient.http" not in QUIET_LOGGERS


def test_log_lines_carry_the_thread_name(tmp_path, isolated_logging):
    import threading
    log_path = setup_logging(str(tmp_path), console=False)
    t = threading.Thread(target=lambda: logging.getLogger("t").info("aus dem worker"),
                         name="sync-worker")
    t.start()
    t.join()
    for h in logging.getLogger().handlers:
        h.flush()
    with open(log_path, "r", encoding="utf-8") as f:
        content = f.read()
    assert "[INFO] sync-worker t: aus dem worker" in content


def test_get_log_dir_is_the_parent_of_the_log_path(tmp_path):
    from src.logging_setup import get_log_dir
    import os
    assert get_log_dir(str(tmp_path)) == str(tmp_path / LOG_SUBDIR)
    assert os.path.dirname(get_log_path(str(tmp_path))) == get_log_dir(str(tmp_path))
    assert not (tmp_path / LOG_SUBDIR).exists()


def test_the_active_log_file_is_the_one_written_to(tmp_path, isolated_logging):
    logging.getLogger().handlers = [h for h in logging.getLogger().handlers
                                    if not isinstance(h, RotatingFileHandler)]
    assert active_log_file() is None             # z. B. Datenordner nicht beschreibbar (#620)

    path = setup_logging(str(tmp_path), console=False)

    assert active_log_file() == path


@pytest.mark.parametrize("name", [
    "requests_oauthlib.oauth2_session", "oauthlib.oauth2", "google_auth_oauthlib.flow"])
def test_oauth_libraries_never_log_tokens_even_on_debug(
        tmp_path, isolated_logging, monkeypatch, name):
    monkeypatch.setenv("ZEITERFASSUNG_LOG_LEVEL", "DEBUG")
    log_path = setup_logging(str(tmp_path), console=False)
    logging.getLogger(name).info("Obtained token %s.", "geheim-123")
    logging.getLogger(name).warning("sichtbar")
    content = _logged(log_path)
    assert "geheim-123" not in content
    assert "sichtbar" in content
