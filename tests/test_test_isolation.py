"""Kein Test erreicht das echte Home des Rechners, auf dem `pytest` läuft (#670).

Menüeintrag, Autostart, Datenordner und LaunchAgents leiten ihre Pfade aus `HOME`
(unter Windows `USERPROFILE`) und den `XDG_*`-Variablen ab; „Entfernen“ löschte im
Test sonst den Menüeintrag der installierten App. `REAL_HOME` wird beim Sammeln
ausgewertet, bevor eine Fixture läuft.
"""
import os

from src import autostart, desktop_entry

REAL_HOME = os.path.realpath(os.path.expanduser("~"))


def _contains(home, path):
    home, path = os.path.normcase(home), os.path.normcase(path)
    return os.path.commonpath([home, path]) == home


def test_home_is_a_fresh_temp_dir():
    home = os.path.expanduser("~")
    assert os.path.realpath(home) != REAL_HOME
    assert os.path.isdir(home)
    assert os.listdir(home) == []


def test_path_variables_of_the_machine_are_hidden():
    for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "ZEITERFASSUNG_DATA_DIR"):
        assert name not in os.environ, name


def test_user_paths_lie_in_the_temp_home():
    home = os.path.expanduser("~")
    assert os.path.realpath(home) != REAL_HOME
    for path in (desktop_entry.menu_entry_path(), autostart.linux_desktop_path(),
                 autostart.macos_plist_path()):
        assert _contains(home, path), path


def test_undo_falls_back_to_a_temp_home(monkeypatch):
    monkeypatch.undo()
    assert os.path.realpath(os.path.expanduser("~")) != REAL_HOME
    assert "XDG_DATA_HOME" not in os.environ
