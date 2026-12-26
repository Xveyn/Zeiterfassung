"""`ui.App` während „Zeiterfassung entfernen" (#50): was gesperrt ist.

Muster wie `test_ui_update_wiring.py`: `App`-Methoden gegen ein `MagicMock`,
die Entscheidungen selbst liegen Tk-frei in `removal.RemovalState`."""

import time
from unittest.mock import MagicMock

from src.ui import App


def _fake(active):
    fake = MagicMock()
    fake._removal.active = active
    fake._removal.admits.return_value = not active
    return fake


def test_close_is_ignored_while_removing():
    """I1: der reguläre Beenden-Pfad würde ein vorbereitetes Update anwenden,
    das Verstecken im Tray ließe kein Fenster zurück."""
    fake = _fake(active=True)

    App._on_close(fake)

    fake._quit_with_sync_push.assert_not_called()
    fake.root.withdraw.assert_not_called()


def test_close_still_quits_when_not_removing():
    fake = _fake(active=False)
    fake.settings.get.return_value = False

    App._on_close(fake)

    fake._quit_with_sync_push.assert_called_once()


def test_settings_cannot_be_opened_while_removing(monkeypatch):
    opened = []
    monkeypatch.setattr("src.ui.open_settings_dialog",
                        lambda *a, **k: opened.append(k))

    App._open_settings(_fake(active=True))

    assert opened == []


def test_day_dialog_cannot_be_opened_while_removing():
    fake = _fake(active=True)

    App._open_dialog(fake, "2026-10-02")

    fake.conflicts_store.unresolved_entry_keys.assert_not_called()


def test_foreign_callbacks_are_dropped_while_removing():
    """I2: ein Update-Check darf `settings.json` nicht neu anlegen."""
    fake = _fake(active=True)

    App._marshal_to_ui(fake, lambda: None)

    fake._ui_queue.put.assert_not_called()


def test_the_removal_finish_callback_still_passes():
    fake = _fake(active=True)
    fake._removal.admits.side_effect = lambda forced: forced

    App._marshal_to_ui(fake, lambda: None, force=True)

    fake._ui_queue.put.assert_called_once()


def test_remove_application_refuses_while_a_sync_runs_and_touches_nothing():
    """I5 / Review Focus 5."""
    fake = _fake(active=False)
    fake._removal.claim.return_value = "sync"

    assert App.remove_application(fake, True) is False

    fake._tray.stop.assert_not_called()
    fake._reminders.stop.assert_not_called()
    fake._bg.run.assert_not_called()


def test_remove_application_second_call_is_a_quiet_noop():
    """M11: läuft das Entfernen schon, ist das kein „Sync läuft“ — der Dialog
    darf schließen, aufgeräumt wird nicht zweimal."""
    fake = _fake(active=True)
    fake._removal.claim.return_value = "running"

    assert App.remove_application(fake, True) is True

    fake._tray.stop.assert_not_called()
    fake._bg.run.assert_not_called()


# --- Rechtsklick-Löschen: dieselben Sperren wie der Linksklick ---

def _fake_click(active=False, conflict=False, closed_at=0):
    fake = _fake(active=active)
    fake.root._dialog_closed_at = closed_at
    fake._open_conflict_dialog.return_value = conflict
    # Ohne die Sperre liefe der Klick in einen Dialog auf dem MagicMock-Root,
    # und Tk sucht dort endlos nach der Wurzel: sofort scheitern statt hängen.
    past_guard = AssertionError("Klick kam an der Sperre vorbei")
    fake.storage.get.side_effect = past_guard
    fake.sick_store.block_for.side_effect = past_guard
    return fake


def test_right_click_does_nothing_while_removing():
    fake = _fake_click(active=True)
    App._delete_day(fake, "2026-10-02")
    fake._open_conflict_dialog.assert_not_called()
    fake.storage.get.assert_not_called()


def test_right_click_on_a_conflict_day_opens_the_conflict_dialog():
    fake = _fake_click(conflict=True)
    App._delete_day(fake, "2026-10-02")
    fake._open_conflict_dialog.assert_called_once_with("2026-10-02")
    fake.storage.get.assert_not_called()


def test_left_click_on_a_conflict_day_opens_only_the_conflict_dialog():
    fake = _fake_click(conflict=True)
    App._open_dialog(fake, "2026-10-02")
    fake._open_conflict_dialog.assert_called_once_with("2026-10-02")
    fake.sick_store.block_for.assert_not_called()


def test_stray_right_click_opens_no_conflict_dialog():
    fake = _fake_click(conflict=True, closed_at=time.monotonic())
    App._delete_day(fake, "2026-10-02")
    fake._open_conflict_dialog.assert_not_called()


def test_open_conflict_dialog_only_for_unresolved_days(monkeypatch):
    opened = MagicMock()
    monkeypatch.setattr("src.dialogs.conflicts_dialog.ConflictsDialog", opened)
    fake = _fake(active=False)
    fake.conflicts_store.unresolved_entry_keys.return_value = {"2026-10-02"}

    assert App._open_conflict_dialog(fake, "2026-10-03") is False
    opened.assert_not_called()
    assert App._open_conflict_dialog(fake, "2026-10-02") is True
    assert opened.call_args.kwargs["filter_key"] == "2026-10-02"

    fake.conflicts_store = None
    assert App._open_conflict_dialog(fake, "2026-10-02") is False
