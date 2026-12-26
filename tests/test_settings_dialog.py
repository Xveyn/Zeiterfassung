"""build_oauth_enable_task: fn/on_done-Kontrakt eines OAuth-Aktivieren-Toggles,
headless (der Dialog selbst ist Tk-gebunden, M16)."""

from unittest.mock import MagicMock

import src.dialogs.settings_dialog.oauth_task as sd
from src.dialogs.settings_dialog.oauth_task import build_oauth_enable_task


class _FakeSettings:
    def __init__(self):
        self.sets = []

    def set(self, key, value):
        self.sets.append((key, value))


class _FakeCheckbox:
    """Fake tk.Checkbutton: steuerbares winfo_exists + config-Rekorder."""
    def __init__(self, alive=True):
        self._alive = alive
        self.config_calls = []

    def winfo_exists(self):
        return self._alive

    def config(self, **kwargs):
        self.config_calls.append(kwargs)


class _FakeVar:
    def __init__(self):
        self.value = True

    def set(self, v):
        self.value = v


def _build(*, service_ok=True, alive=True, on_success_ui=None):
    settings = _FakeSettings()
    checkbox = _FakeCheckbox(alive=alive)
    var = _FakeVar()
    on_change = MagicMock()

    def service_fn():
        if not service_ok:
            raise RuntimeError("boom")

    fn, on_done = build_oauth_enable_task(
        service_fn=service_fn, settings=settings, setting_key="sync_enabled",
        checkbox=checkbox, toggle_var=var, on_change=on_change,
        dialog=object(), error_title="Titel",
        on_success_dialog_ui=on_success_ui,
    )
    return settings, checkbox, var, on_change, fn, on_done


def test_success_persists_and_updates_ui(monkeypatch):
    monkeypatch.setattr(sd.messagebox, "showerror", lambda *a, **k: None)
    ui = MagicMock()
    settings, checkbox, var, on_change, fn, on_done = _build(on_success_ui=ui)
    on_done(fn())
    assert settings.sets == [("sync_enabled", True)]
    on_change.assert_called_once_with()
    assert {"state": "normal"} in checkbox.config_calls
    ui.assert_called_once_with()
    assert var.value is True  # kein Revert


def test_success_persists_even_when_dialog_closed(monkeypatch):
    monkeypatch.setattr(sd.messagebox, "showerror", lambda *a, **k: None)
    ui = MagicMock()
    settings, checkbox, var, on_change, fn, on_done = _build(alive=False,
                                                             on_success_ui=ui)
    on_done(fn())
    assert settings.sets == [("sync_enabled", True)]   # Persistenz überlebt
    on_change.assert_called_once_with()                 # root-scoped, läuft
    assert checkbox.config_calls == []                  # kein Widget-Zugriff
    ui.assert_not_called()                              # Dialog-Kosmetik übersprungen


def test_failure_no_persist_and_reverts(monkeypatch):
    errors = []
    monkeypatch.setattr(sd.messagebox, "showerror",
                        lambda *a, **k: errors.append(a))
    settings, checkbox, var, on_change, fn, on_done = _build(service_ok=False)
    on_done(fn())
    assert settings.sets == []          # keine Persistenz bei Fehler
    on_change.assert_not_called()
    assert {"state": "normal"} in checkbox.config_calls
    assert var.value is False           # Revert
    assert errors                       # Fehler-Messagebox gezeigt


def test_failure_dialog_closed_skips_all_ui(monkeypatch):
    errors = []
    monkeypatch.setattr(sd.messagebox, "showerror",
                        lambda *a, **k: errors.append(a))
    settings, checkbox, var, on_change, fn, on_done = _build(service_ok=False,
                                                             alive=False)
    on_done(fn())
    assert settings.sets == []
    on_change.assert_not_called()
    assert checkbox.config_calls == []
    assert var.value is True            # kein Revert (Dialog weg)
    assert errors == []


def test_success_without_on_success_ui(monkeypatch):
    monkeypatch.setattr(sd.messagebox, "showerror", lambda *a, **k: None)
    settings, checkbox, var, on_change, fn, on_done = _build(on_success_ui=None)
    on_done(fn())  # darf nicht werfen
    assert settings.sets == [("sync_enabled", True)]
    assert {"state": "normal"} in checkbox.config_calls


def test_shift_labels_are_distinct_and_mapped():
    from src.send_reminder import SHIFT_LABELS, label_for_shift, shift_for_label

    assert set(SHIFT_LABELS) == {"none", "backward", "forward"}
    assert len(set(SHIFT_LABELS.values())) == 3
    for mode in SHIFT_LABELS:
        assert shift_for_label(label_for_shift(mode)) == mode


def test_keyring_failure_is_a_themed_message_without_traceback(monkeypatch):
    """Schlüsselbund gesperrt ist ein bekannter Fehler (#101): themed, kurz,
    kein Traceback — nicht der native Catch-all-Dialog."""
    from src.oauth_utils import KEYRING_UNAVAILABLE_TITLE, TokenKeyringUnavailable
    native, themed = [], []
    monkeypatch.setattr(sd.messagebox, "showerror", lambda *a, **k: native.append(a))
    monkeypatch.setattr(sd, "themed_showerror", lambda *a: themed.append(a))
    checkbox, var = _FakeCheckbox(), _FakeVar()

    def service_fn():
        raise TokenKeyringUnavailable()

    fn, on_done = build_oauth_enable_task(
        service_fn=service_fn, settings=_FakeSettings(), setting_key="sync_enabled",
        checkbox=checkbox, toggle_var=var, on_change=MagicMock(),
        dialog="dlg", error_title="Titel")
    on_done(fn())

    assert native == []
    assert len(themed) == 1 and themed[0][0] == "dlg"
    assert themed[0][1] == KEYRING_UNAVAILABLE_TITLE
    assert "Traceback" not in themed[0][2]
    assert var.value is False


# --- Bekannte Google-Fehler: themed statt nativem Traceback (#132, PR 3) ----
# Beim Pre-Release-Test aufgefallen: ohne credentials.json zeigte der
# Kalender-/Sync-Schalter „OAuth-Flow fehlgeschlagen" mit Traceback im nativen
# Dialog — ein erwarteter Fehler, für den es den themed „Keine
# Zugangsdaten"-Dialog längst gibt.


def _run_failing(monkeypatch, error, *, base_path="/daten"):
    native, themed, missing = [], [], []
    monkeypatch.setattr(sd.messagebox, "showerror", lambda *a, **k: native.append(a))
    monkeypatch.setattr(sd, "themed_showerror", lambda *a: themed.append(a))
    monkeypatch.setattr(sd, "_show_missing_credentials",
                        lambda parent, path, action: missing.append((parent, path, action)))
    checkbox, var = _FakeCheckbox(), _FakeVar()

    def service_fn():
        raise error

    fn, on_done = build_oauth_enable_task(
        service_fn=service_fn, settings=_FakeSettings(), setting_key="gcal_enabled",
        checkbox=checkbox, toggle_var=var, on_change=MagicMock(),
        dialog="dlg", error_title="Google Kalender aktivieren",
        base_path=base_path)
    on_done(fn())
    return native, themed, missing, var


def test_missing_credentials_shows_the_themed_credentials_dialog(monkeypatch):
    native, themed, missing, var = _run_failing(
        monkeypatch, FileNotFoundError("credentials.json nicht gefunden unter:\n/daten"))

    assert native == [] and themed == []
    # Die Aktion reist mit: der Dialog nennt sie statt des Gmail-Textes.
    assert missing == [("dlg", "/daten", "Google Kalender aktivieren")]
    assert var.value is False   # Schalter zurückgedreht wie bei jedem Fehlschlag


def test_offline_is_a_themed_message_without_traceback(monkeypatch):
    native, themed, missing, _var = _run_failing(
        monkeypatch, ConnectionError("Network is unreachable"))

    assert native == [] and missing == []
    assert len(themed) == 1
    parent, title, text = themed[0]
    assert parent == "dlg" and title == "Keine Internetverbindung"
    assert "Google Kalender aktivieren" in text


def test_unexpected_error_stays_native_with_traceback(monkeypatch):
    native, themed, missing, _var = _run_failing(monkeypatch, RuntimeError("boom"))

    assert themed == [] and missing == []
    assert len(native) == 1
    assert "Traceback" in native[0][1]


def test_show_known_google_failure_returns_false_for_unknown(monkeypatch):
    monkeypatch.setattr(sd, "themed_showerror", lambda *a: None)
    assert sd.show_known_google_failure("dlg", RuntimeError("x"), "/d", "X") is False
    assert sd.show_known_google_failure(
        "dlg", ConnectionError("down"), "/d", "X") is True


def test_unfinished_consent_is_a_themed_message_without_traceback(monkeypatch):
    from src.oauth_utils import CONSENT_ABORTED_MSG, CONSENT_ABORTED_TITLE, ConsentAborted
    native, themed, missing, var = _run_failing(monkeypatch, ConsentAborted())
    assert native == [] and missing == []
    assert themed == [("dlg", CONSENT_ABORTED_TITLE, CONSENT_ABORTED_MSG)]
    assert var.value is False
