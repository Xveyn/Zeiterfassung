"""SyncOrchestrator: reine Formatier-Helfer (ohne Tk) + Klassen-Tests."""

import datetime
from unittest.mock import MagicMock

import pytest

from src.drive import DriveAuthError, DriveNetworkError
from src.sync_orchestrator import SyncOrchestrator, _status_view, _tray_toast
from src.theme.palette import STATUS_WARN, TEXT_MUTED

TODAY = datetime.date(2026, 6, 14)


def test_status_view_synced_today_shows_check_and_stays_muted():
    text, fg, _tip = _status_view(0, "2026-06-14T09:00:00Z", today=TODAY)
    assert text == "✓ 14.06.2026"
    assert fg == TEXT_MUTED


def test_status_view_synced_before_today_drops_the_check():
    # Der Haken behauptete bisher auch für wochenalte Daten, alles sei aktuell.
    text, fg, _tip = _status_view(0, "2026-06-10T09:00:00Z", today=TODAY)
    assert text == "⚠ 10.06.2026"
    assert fg == STATUS_WARN


def test_status_view_never_pulled_is_a_warning():
    text, fg, _tip = _status_view(0, None, today=TODAY)
    assert text == "⚠ noch nie"
    assert fg == STATUS_WARN


def test_status_view_unparsable_timestamp_is_treated_as_never():
    text, _fg, _tip = _status_view(0, "kaputt", today=TODAY)
    assert text == "⚠ noch nie"


def test_status_view_single_conflict_singular():
    text, fg, _tip = _status_view(1, "2026-06-14T09:00:00Z", today=TODAY)
    assert text == "⚠ 1 Konflikt"
    assert fg == STATUS_WARN


def test_status_view_multiple_conflicts_plural():
    text, _fg, _tip = _status_view(3, "2026-06-14T09:00:00Z", today=TODAY)
    assert text == "⚠ 3 Konflikte"


def test_status_view_conflicts_win_over_a_stale_date():
    text, _fg, _tip = _status_view(2, "2026-06-10T09:00:00Z", today=TODAY)
    assert text == "⚠ 2 Konflikte"


def test_status_view_tooltip_names_the_date_when_synced_today():
    _text, _fg, tip = _status_view(0, "2026-06-14T09:00:00Z", today=TODAY)
    assert "14.06.2026" in tip


def test_status_view_tooltip_says_today_is_missing_when_stale():
    _text, _fg, tip = _status_view(0, "2026-06-10T09:00:00Z", today=TODAY)
    assert "10.06.2026" in tip
    assert "heute noch nicht" in tip


def test_status_view_tooltip_points_at_the_conflicts():
    _text, _fg, tip = _status_view(2, "2026-06-14T09:00:00Z", today=TODAY)
    assert "Konflikte" in tip


def test_status_view_tooltip_never_synced():
    _text, _fg, tip = _status_view(0, "", today=TODAY)
    assert "Noch nie" in tip


def test_tray_toast_ok_no_conflicts():
    assert _tray_toast(True, 0, None) == "Synchronisiert."


def test_tray_toast_ok_single_conflict():
    assert _tray_toast(True, 1, None) == "Synchronisiert — 1 Konflikt offen."


def test_tray_toast_ok_multiple_conflicts():
    assert _tray_toast(True, 2, None) == "Synchronisiert — 2 Konflikte offen."


# So kommt der abgelaufene/widerrufene Token aus google-auth an: repr eines
# Tupels aus Meldung und Fehler-Dict — im Toast vier Zeilen Jargon,
# aus denen nicht hervorgeht, was zu tun ist.
REVOKED = ("('invalid_grant: Token has been expired or revoked.', "
           "{'error': 'invalid_grant', 'error_description': "
           "'Token has been expired or revoked.'})")


def test_tray_toast_failure_auth_is_curated():
    toast = _tray_toast(False, 0, REVOKED)
    assert "invalid_grant" not in toast
    assert toast == ("Sync fehlgeschlagen:\n"
                     "Die Google-Verbindung muss erneuert werden.")


def test_tray_toast_failure_network_is_curated():
    assert _tray_toast(False, 0, DriveNetworkError("timeout")) == (
        "Sync fehlgeschlagen:\nKeine Internetverbindung.")


def test_tray_toast_failure_unknown_keeps_its_text():
    """Der unbekannte Fall ist die einzige Spur — Text bleibt stehen."""
    assert _tray_toast(False, 0, "boom") == "Sync fehlgeschlagen:\nboom"


# ---------------------------------------------------------------------------
# SyncOrchestrator class tests
# ---------------------------------------------------------------------------

class _FakeRunner:
    def __init__(self, execute=True):
        self.calls = []
        self._execute = execute

    def run(self, fn, on_done=None):
        self.calls.append((fn, on_done))
        if self._execute:
            result = fn()
            if on_done is not None:
                on_done(result)


class _FakeLabel:
    def __init__(self):
        self.text = None
        self.fg = None

    def config(self, text, fg=None):
        self.text = text
        self.fg = fg

    def pack_forget(self):
        pass


class _FakeButton:
    """Fake für den Sync-Button: winfo_ismapped für update_status_label
    (meldet sich als bereits gepackt). Das optische Enable/Disable läuft über
    theme.set_icon_button_enabled, das die Tests im Orchestrator-Namespace
    monkeypatchen (der echte icon_button ist ein _LabelButton mit `_label`)."""
    def winfo_ismapped(self):
        return True


def _patch_dim(monkeypatch):
    """Ersetzt set_icon_button_enabled im Orchestrator durch einen Rekorder und
    gibt die Aufrufliste [(button, enabled), ...] zurück."""
    import src.sync_orchestrator as so
    calls = []
    monkeypatch.setattr(so, "set_icon_button_enabled",
                        lambda btn, enabled, **k: calls.append((btn, enabled)))
    return calls


def _orch(sync_enabled=True, execute_runner=False, get_tray=lambda: None,
          conflicts=0, on_refresh=None, data_lock=None, sync_guard=None,
          last_pull_at=None):
    _vals = {"sync_enabled": sync_enabled, "last_pull_at": last_pull_at}
    settings = MagicMock(get=lambda k, d=None: _vals.get(k, d))
    conflicts_store = MagicMock(count_unresolved=lambda: conflicts)
    runner = _FakeRunner(execute=execute_runner)
    orch = SyncOrchestrator(
        root=object(), storage=object(), settings=settings,
        conflicts_store=conflicts_store, base_path=".", runner=runner,
        on_refresh=on_refresh or (lambda: None), get_tray=get_tray,
        data_lock=data_lock, sync_guard=sync_guard,
    )
    return orch, runner


def test_on_sync_clicked_disabled_does_not_run(monkeypatch):
    import src.sync_orchestrator as so
    shown = []
    monkeypatch.setattr(so, "themed_showinfo",
                        lambda *a, **k: shown.append(a))
    orch, runner = _orch(sync_enabled=False)
    orch.on_sync_clicked()
    assert runner.calls == []
    assert shown  # Hinweis-Dialog gezeigt


def test_on_sync_clicked_enabled_sets_label_and_runs(monkeypatch):
    _patch_dim(monkeypatch)
    orch, runner = _orch(sync_enabled=True, execute_runner=False)
    label = _FakeLabel()
    orch.attach_widgets(sync_button=_FakeButton(), status_label=label,
                        next_button=object())
    orch.on_sync_clicked()
    assert label.text == "Synchronisiere…"
    assert len(runner.calls) == 1
    assert runner.calls[0][1] == orch._on_manual_done


def test_on_tray_done_notifies_with_toast():
    tray = MagicMock()
    orch, _ = _orch(get_tray=lambda: tray, conflicts=2)
    # ohne attach_widgets -> update_status_label() no-op (status_label None)
    orch._on_tray_done({"ok": True})
    tray.notify.assert_called_once_with("Synchronisiert — 2 Konflikte offen.",
                                        title="")


def test_on_tray_done_without_tray_does_not_crash():
    orch, _ = _orch(get_tray=lambda: None)
    orch._on_tray_done({"ok": True})  # darf nicht werfen


def test_push_on_quit_disabled_is_noop(monkeypatch):
    pushes = []
    monkeypatch.setattr("src.sync_orchestrator.run_push_blocking",
                        lambda *a, **k: pushes.append(k) or {"ok": True})
    orch, _ = _orch(sync_enabled=False)

    orch.push_on_quit()

    assert pushes == []


def test_on_sync_clicked_dims_button(monkeypatch):
    calls = _patch_dim(monkeypatch)
    orch, runner = _orch(sync_enabled=True, execute_runner=False)
    label, button = _FakeLabel(), _FakeButton()
    orch.attach_widgets(sync_button=button, status_label=label,
                        next_button=object())
    orch.on_sync_clicked()
    assert calls == [(button, False)]   # optisch deaktiviert (kein -state!)
    assert orch._sync_in_progress is True


def test_on_manual_done_reenables_button(monkeypatch):
    calls = _patch_dim(monkeypatch)
    orch, _ = _orch(sync_enabled=True)
    label, button = _FakeLabel(), _FakeButton()
    orch.attach_widgets(sync_button=button, status_label=label,
                        next_button=object())
    orch._on_manual_done({"ok": True})
    assert calls == [(button, True)]    # optisch wieder aktiv
    assert orch._sync_in_progress is False


def test_on_sync_clicked_reentrant_is_noop(monkeypatch):
    # Der icon_button ist nur optisch deaktivierbar; das _sync_in_progress-Flag
    # trägt den No-op. Runner führt NICHT aus -> _on_manual_done setzt das Flag
    # nicht zurück, der zweite Klick muss folgenlos bleiben.
    _patch_dim(monkeypatch)
    orch, runner = _orch(sync_enabled=True, execute_runner=False)
    label, button = _FakeLabel(), _FakeButton()
    orch.attach_widgets(sync_button=button, status_label=label,
                        next_button=object())
    orch.on_sync_clicked()
    orch.on_sync_clicked()              # zweiter Klick während laufendem Sync
    assert len(runner.calls) == 1       # war ein No-op


def test_on_manual_done_skipped_shows_no_error(monkeypatch):
    import src.sync_orchestrator as so
    _patch_dim(monkeypatch)
    errors = []
    monkeypatch.setattr(so, "_show_sync_error", lambda *a, **k: errors.append(a))
    refreshed = []
    orch, _ = _orch(sync_enabled=True, on_refresh=lambda: refreshed.append(1))
    label, button = _FakeLabel(), _FakeButton()
    orch.attach_widgets(sync_button=button, status_label=label,
                        next_button=object())
    orch._on_manual_done({"ok": False, "skipped": True})
    assert errors == []          # kein Fehlerdialog — anderer Sync läuft nur
    assert refreshed == []       # kein Refresh nötig, nichts hat sich geändert
    assert orch._sync_in_progress is False


def test_on_tray_done_skipped_no_toast():
    tray = MagicMock()
    orch, _ = _orch(get_tray=lambda: tray)
    orch._on_tray_done({"ok": False, "skipped": True})
    tray.notify.assert_not_called()


def test_push_passes_lock_guard_and_timeouts(monkeypatch):
    captured = {}

    def fake(storage, settings, conflicts_store, base, timeout_seconds=5, **kw):
        captured.update(kw)
        captured["timeout_seconds"] = timeout_seconds
        return {"ok": True}

    monkeypatch.setattr("src.sync_orchestrator.run_push_blocking", fake)
    lock, guard = object(), object()
    orch, _ = _orch(sync_enabled=True, data_lock=lock, sync_guard=guard)
    orch._push()
    assert captured["data_lock"] is lock
    assert captured["sync_guard"] is guard
    assert captured["guard_timeout"] == 0
    assert captured["timeout_seconds"] == 15


def test_push_on_quit_uses_guard_timeout(monkeypatch):
    captured = {}

    def fake(storage, settings, conflicts_store, base, timeout_seconds=5, **kw):
        captured.update(kw)
        captured["timeout_seconds"] = timeout_seconds
        return {"ok": True}

    monkeypatch.setattr("src.sync_orchestrator.run_push_blocking", fake)
    orch, _ = _orch(sync_enabled=True)
    orch.push_on_quit()
    assert captured["guard_timeout"] == 5
    assert captured["timeout_seconds"] == 10


def test_push_on_quit_skipped_logs_no_dialog(monkeypatch):
    import src.sync_orchestrator as so
    errors = []
    monkeypatch.setattr(so, "_show_sync_error", lambda *a, **k: errors.append(a))
    monkeypatch.setattr("src.sync_orchestrator.run_push_blocking",
                        lambda *a, **k: {"ok": False, "skipped": True})
    orch, _ = _orch(sync_enabled=True)
    orch.push_on_quit()
    assert errors == []


def _capture_error_dialogs(monkeypatch):
    """Fängt beide Dialog-Wege ab, die `_show_sync_error` nehmen kann.
    Liefert die Liste [(weg, titel, meldung), ...]."""
    import src.sync_orchestrator as so
    shown = []
    monkeypatch.setattr(so.messagebox, "showerror",
                        lambda title, message, parent=None: shown.append(("native", title, message)))
    monkeypatch.setattr(so, "themed_showinfo",
                        lambda parent, title, message: shown.append(("themed", title, message)))
    return shown


def test_push_on_quit_failure_shows_the_error_and_that_local_data_is_safe(monkeypatch):
    """Beim Beenden sieht der Nutzer den Fehler als letztes — ohne den Zusatz
    klänge er, als seien die Stunden verloren."""
    shown = _capture_error_dialogs(monkeypatch)
    monkeypatch.setattr("src.sync_orchestrator.run_push_blocking",
                        lambda *a, **k: {"ok": False, "error": "HttpError 500",
                                         "tb": "Traceback (most recent call last): …"})
    orch, _ = _orch(sync_enabled=True)

    orch.push_on_quit()

    assert len(shown) == 1
    way, title, message = shown[0]
    assert (way, title) == ("native", "Synchronisation fehlgeschlagen")
    assert "HttpError 500" in message
    assert "Lokale Daten bleiben erhalten" in message


def test_push_on_quit_exception_is_shown_instead_of_breaking_the_quit(monkeypatch):
    """Wirft der Push selbst (statt ein Result-Dict zu liefern), darf das den
    Beenden-Pfad nicht abbrechen — Tray-Stop und root.destroy stehen danach."""
    shown = _capture_error_dialogs(monkeypatch)

    def _raise(*a, **k):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr("src.sync_orchestrator.run_push_blocking", _raise)
    orch, _ = _orch(sync_enabled=True)

    orch.push_on_quit()

    assert len(shown) == 1
    _way, _title, message = shown[0]
    assert "RuntimeError: can't start new thread" in message
    assert "Lokale Daten bleiben erhalten" in message


# --- Status-Label: Farbe, Tooltip und Tages-Rollover ------------------------

def _labelled_orch(**kw):
    """Orchestrator mit angehängten Widget-Attrappen. Gibt (orch, label) zurück;
    `label.config` ist der Rekorder, an dem die Tests hängen."""
    orch, _runner = _orch(**kw)
    label = MagicMock()
    orch.attach_widgets(MagicMock(), label, MagicMock())
    return orch, label


def test_update_status_label_warns_when_last_sync_was_not_today():
    orch, label = _labelled_orch(last_pull_at="2026-06-10T09:00:00Z")
    orch.update_status_label(today=datetime.date(2026, 6, 14))
    kwargs = label.config.call_args.kwargs
    assert kwargs["text"] == "⚠ 10.06.2026"
    assert kwargs["fg"] == STATUS_WARN


def test_update_status_label_stays_muted_when_synced_today():
    orch, label = _labelled_orch(last_pull_at="2026-06-14T09:00:00Z")
    orch.update_status_label(today=datetime.date(2026, 6, 14))
    assert label.config.call_args.kwargs["fg"] == TEXT_MUTED


def test_status_tooltip_follows_the_current_state():
    orch, _label = _labelled_orch(last_pull_at="2026-06-10T09:00:00Z")
    assert "heute noch nicht" in orch.status_tooltip(today=datetime.date(2026, 6, 14))


def test_poll_day_change_rerenders_after_midnight():
    orch, label = _labelled_orch(last_pull_at="2026-06-14T09:00:00Z")
    orch.update_status_label(today=datetime.date(2026, 6, 14))
    label.config.reset_mock()
    orch.poll_day_change(today=datetime.date(2026, 6, 15))
    assert label.config.call_args.kwargs["fg"] == STATUS_WARN


def test_poll_day_change_is_quiet_within_the_same_day():
    orch, label = _labelled_orch(last_pull_at="2026-06-14T09:00:00Z")
    orch.update_status_label(today=datetime.date(2026, 6, 14))
    label.config.reset_mock()
    orch.poll_day_change(today=datetime.date(2026, 6, 14))
    assert label.config.call_args is None


# --- Auth-Fall ohne Consent-Flow (Xveyn#129) ---------------------------------
#
# Ohne Klick werfen die Builder einen Auth-Fehler, statt den Browser zu öffnen.
# Der Hinweis „Google-Verbindung erneuern" erscheint aber nur, wenn die
# Klassifikation diesen Fehler auch als Auth-Fall erkennt — sonst käme
# „unerwarteter Fehler" mit Traceback. Geprüft werden deshalb die ECHTEN
# Fehler der Builder, in den Formen, in denen die Flows sie weiterreichen.

def test_calendar_auth_failure_without_consent_is_classified_as_auth(
        tmp_path, monkeypatch):
    from src import gcal
    from src.sync_orchestrator import classify_sync_error
    from tests.conftest import forbid_consent_flow

    forbid_consent_flow(monkeypatch)
    with pytest.raises(gcal.CalendarAuthError) as caught:
        gcal.get_calendar_service(str(tmp_path / "credentials.json"),
                                  str(tmp_path / "token.json"))
    error = caught.value

    assert classify_sync_error(error) == "auth"
    # run_calendar_reconcile reicht "Typ: Text" als String weiter.
    assert classify_sync_error(f"{type(error).__name__}: {error}") == "auth"


def test_drive_auth_failure_without_consent_is_classified_as_auth(
        tmp_path, monkeypatch):
    from src import drive
    from src.sync_orchestrator import classify_sync_error
    from tests.conftest import forbid_consent_flow

    (tmp_path / "credentials.json").write_text('{"installed": {}}')
    forbid_consent_flow(monkeypatch)
    with pytest.raises(DriveAuthError) as caught:
        drive.get_drive_service(str(tmp_path / "credentials.json"),
                                str(tmp_path / "token.json"))
    error = caught.value

    assert classify_sync_error(error) == "auth"
    # run_push_blocking reicht nur str(e) weiter — ohne Typinformation.
    assert classify_sync_error(str(error)) == "auth"


def test_keyring_unavailable_is_its_own_kind_as_exception_and_as_text():
    from src.oauth_utils import TokenKeyringUnavailable
    from src.sync_orchestrator import (
        _friendly_sync_message, _short_sync_error, classify_sync_error,
    )
    error = TokenKeyringUnavailable()
    assert classify_sync_error(error) == "keyring"
    assert classify_sync_error(f"{type(error).__name__}: {error}") == "keyring"
    title, _msg, known = _friendly_sync_message(error)
    assert title == "Schlüsselbund nicht erreichbar" and known is True
    assert _short_sync_error(error) == "Der Schlüsselbund ist nicht erreichbar."
