"""Scheitert der Start vor der Mainloop, kommt eine Meldung statt eines stillen Endes (#620)."""

import io
import logging
import os
import sys
import tkinter as tk

import pytest

from src import main as main_mod
from src import single_instance


class FakeGuard:
    def __init__(self, calls):
        self.calls = calls

    def release(self):
        self.calls.append("release")

    def serve(self, show_fn):
        self.calls.append("serve")


def _quiet_start(monkeypatch, tmp_path, calls):
    """`main()` bis zum Start: ohne echtes Logging, Autostart, Linux-Menü und Single-Instance-Port."""
    monkeypatch.setattr(sys, "argv", ["Zeiterfassung"])
    monkeypatch.setattr(main_mod, "get_base_path", lambda: str(tmp_path))
    monkeypatch.setattr(main_mod, "setup_logging", lambda base: None)
    monkeypatch.setattr(main_mod, "migrate_legacy_autostart", lambda base: None)
    monkeypatch.setattr(main_mod, "_refresh_linux_integration", lambda base: None)
    monkeypatch.setattr(single_instance, "acquire", lambda base, show_requested: FakeGuard(calls))
    shown = []
    monkeypatch.setattr(main_mod, "_show_native",
                        lambda title, text, tk_factory=None: (calls.append("show"),
                                                             shown.append((title, text))))
    return shown


def test_a_store_that_cannot_be_set_aside_ends_the_start_with_a_message(tmp_path, monkeypatch):
    """Der Fall aus #620: kaputte Datei, die Quarantäne scheitert. Kein Fenster, Meldung, Exit 1."""
    (tmp_path / "zeiterfassung.json").write_text("{kaputt", encoding="utf-8")
    real_replace = os.replace

    def locked(src, dst, *args, **kwargs):
        if os.fspath(src).endswith("zeiterfassung.json"):
            raise PermissionError(13, "gesperrt", os.fspath(src), None, os.fspath(dst))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", locked)
    calls = []
    shown = _quiet_start(monkeypatch, tmp_path, calls)
    monkeypatch.setattr(main_mod, "active_log_file", lambda: "/protokoll/zeiterfassung.log")
    monkeypatch.setattr(main_mod, "_create_root",
                        lambda tk_factory=None: calls.append("root") or pytest.fail("kein Fenster"))

    with pytest.raises(SystemExit) as exit_info:
        main_mod.main()

    assert exit_info.value.code == 1
    assert calls == ["release", "show"]
    (title, text), = shown
    assert title == "Zeiterfassung kann nicht starten"
    assert "„zeiterfassung.json“" in text and "gesperrt" in text
    assert "/protokoll/zeiterfassung.log" in text
    assert (tmp_path / "zeiterfassung.json").read_text(encoding="utf-8") == "{kaputt"


@pytest.mark.parametrize("exc", [SystemExit(1), KeyboardInterrupt()])
def test_an_exit_or_ctrl_c_during_the_start_passes_through_without_a_message(
        tmp_path, monkeypatch, exc):
    """`SystemExit` kommt etwa aus `_create_root` ohne Display (#145), mit eigener Meldung."""
    calls = []
    _quiet_start(monkeypatch, tmp_path, calls)

    def start(base, guard, progress):
        raise exc

    monkeypatch.setattr(main_mod, "_start", start)

    with pytest.raises(type(exc)):
        main_mod.main()

    assert "show" not in calls


def test_an_unusable_data_folder_is_reported_without_a_log(tmp_path, monkeypatch):
    calls = []
    shown = _quiet_start(monkeypatch, tmp_path, calls)

    def no_folder():
        raise PermissionError(13, "gesperrt", str(tmp_path / "Zeiterfassung"))

    monkeypatch.setattr(main_mod, "get_base_path", no_folder)
    monkeypatch.setattr(main_mod, "setup_logging",
                        lambda base: pytest.fail("ohne Datenordner kein Logging"))

    with pytest.raises(SystemExit) as exit_info:
        main_mod.main()

    assert exit_info.value.code == 1
    (_, text), = shown
    assert "„Zeiterfassung“" in text
    assert "Protokoll" not in text


class FakeRoot:
    """Root mit zwei ausstehenden Timern (`after info`), wie ihn ein halb gebautes `App` hinterlässt."""

    def __init__(self, calls):
        self.calls = calls
        self.tk = self

    def call(self, *args):
        return ("after#1", "after#2") if args == ("after", "info") else ""

    def splitlist(self, value):
        return value

    def after_cancel(self, timer):
        self.calls.append(("cancel", timer))

    def destroy(self):
        self.calls.append("destroy")


def _window_then(monkeypatch, tmp_path, calls, exc):
    """`main()` bis nach dem Fenster; `App` wirft `exc`."""
    _quiet_start(monkeypatch, tmp_path, calls)
    monkeypatch.setattr(main_mod.dpi, "init_system_scale", lambda **kwargs: 1.0)
    monkeypatch.setattr(main_mod.dpi, "migrate_ui_scale", lambda settings: None)
    monkeypatch.setattr(main_mod.dpi, "neutralize_xft_dpi", lambda: None)
    monkeypatch.setattr(main_mod, "_create_root", lambda tk_factory=None: FakeRoot(calls))
    monkeypatch.setattr(main_mod, "_apply_ui_scaling", lambda *a, **k: None)
    monkeypatch.setattr(main_mod, "apply_widget_defaults", lambda root: None)

    def broken_app(*args, **kwargs):
        raise exc

    monkeypatch.setattr(main_mod, "App", broken_app)


def test_a_failure_after_the_window_destroys_it_and_keeps_the_port(tmp_path, monkeypatch):
    """Ein halb gebautes Fenster liefe sonst hinter der Meldung weiter (Timer, Worker). Lokale API,
    Handy-Instanz und Tray können schon laufen: der Single-Instance-Port bleibt belegt, bis die
    Meldung bestätigt ist, sonst schriebe eine zweite Instanz daneben in dieselben Dateien."""
    calls = []
    _window_then(monkeypatch, tmp_path, calls, RuntimeError("App kaputt"))

    with pytest.raises(SystemExit):
        main_mod.main()

    assert calls == [("cancel", "after#1"), ("cancel", "after#2"), "destroy", "show"]


def test_ctrl_c_after_the_window_still_destroys_it_without_a_message(tmp_path, monkeypatch):
    calls = []
    _window_then(monkeypatch, tmp_path, calls, KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt):
        main_mod.main()

    assert "destroy" in calls and "show" not in calls


def test_an_error_in_the_main_loop_is_not_a_failed_start(tmp_path, monkeypatch):
    """Nach dem Start gilt der globale Excepthook, nicht die Startmeldung."""
    calls = []
    _quiet_start(monkeypatch, tmp_path, calls)

    class Running:
        def mainloop(self):
            raise RuntimeError("später")

    monkeypatch.setattr(main_mod, "_start", lambda base, guard, progress: Running())

    with pytest.raises(RuntimeError, match="später"):
        main_mod.main()

    assert "show" not in calls


def test_the_report_releases_the_guard_before_the_message(monkeypatch):
    calls = []
    monkeypatch.setattr(main_mod, "_show_native",
                        lambda title, text, tk_factory=None: calls.append("show"))

    main_mod._report_startup_failure(RuntimeError("x"), FakeGuard(calls), None)

    assert calls == ["release", "show"]


def test_the_report_never_raises_even_if_the_message_fails(monkeypatch, caplog):
    calls = []

    def broken(title, text, tk_factory=None):
        raise RuntimeError("Dialog kaputt")

    monkeypatch.setattr(main_mod, "_show_native", broken)

    with caplog.at_level(logging.WARNING, logger="src.main"):
        main_mod._report_startup_failure(RuntimeError("x"), FakeGuard(calls), None)

    assert calls == ["release"]
    assert "Dialog kaputt" in caplog.text


def test_the_report_logs_the_cause_and_writes_it_to_stderr(monkeypatch, caplog):
    monkeypatch.setattr(main_mod, "_show_native", lambda title, text, tk_factory=None: None)
    stderr = io.StringIO()
    monkeypatch.setattr(main_mod.sys, "stderr", stderr)

    with caplog.at_level(logging.ERROR, logger="src.main"):
        main_mod._report_startup_failure(RuntimeError("Ursache"), None, None)

    assert "Ursache" in caplog.text
    assert "Zeiterfassung kann nicht starten." in stderr.getvalue()


def test_the_report_without_stderr_still_shows_the_message(monkeypatch):
    shown = []
    monkeypatch.setattr(main_mod, "_show_native",
                        lambda title, text, tk_factory=None: shown.append(text))
    monkeypatch.setattr(main_mod.sys, "stderr", None)

    main_mod._report_startup_failure(RuntimeError("x"), None, None)

    assert len(shown) == 1


class FakeTk:
    def __init__(self, calls):
        self.calls = calls

    def withdraw(self):
        self.calls.append("withdraw")

    def attributes(self, *args):
        self.calls.append(("attributes",) + args)

    def destroy(self):
        self.calls.append("destroy")


def test_the_native_message_uses_a_hidden_topmost_window_of_its_own(monkeypatch):
    """Nativ (Konvention: unerwartete Fehler), im Vordergrund auch beim Autostart, danach weg."""
    calls = []
    root = FakeTk(calls)
    monkeypatch.setattr(main_mod.messagebox, "showerror",
                        lambda title, text, parent=None: calls.append(("showerror", title, parent)))

    main_mod._show_native("Titel", "Text", tk_factory=lambda: root)

    assert calls == ["withdraw", ("attributes", "-topmost", True),
                     ("showerror", "Titel", root), "destroy"]


def test_without_a_display_the_native_message_is_skipped(monkeypatch, caplog):
    def no_display():
        raise tk.TclError("no display name and no $DISPLAY environment variable")

    with caplog.at_level(logging.WARNING, logger="src.main"):
        main_mod._show_native("Titel", "Text", tk_factory=no_display)

    assert "ohne Fenster" in caplog.text
