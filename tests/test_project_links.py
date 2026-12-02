"""„Über Zeiterfassung“ (Einstellungen → App) und die Seite „Über die App“ der
Handy-App verweisen auf dasselbe Projekt."""
import re
from pathlib import Path

import src.dialogs.settings_dialog.tab_app as tab_app
from src.dialogs.settings_dialog import tab_rules
from src.updater import REPO

ROOT = Path(__file__).resolve().parent.parent


def test_the_links_point_into_the_repository_the_updater_asks():
    assert tab_rules.PROJECT_URL == f"https://github.com/{REPO}"
    assert tab_rules.ISSUES_URL == f"{tab_rules.PROJECT_URL}/issues"
    assert tab_rules.CONTRIBUTING_URL == f"{tab_rules.PROJECT_URL}/blob/master/CONTRIBUTING.md"
    assert (ROOT / "CONTRIBUTING.md").is_file()


def test_the_web_app_links_the_same_addresses():
    source = (ROOT / "pwa" / "settings-overview.js").read_text(encoding="utf-8")
    for name in ("PROJECT_URL", "ISSUES_URL", "CONTRIBUTING_URL"):
        match = re.search(rf"export const {name} = '([^']+)';", source)
        assert match, f"{name} fehlt in pwa/settings-overview.js"
        assert match.group(1) == getattr(tab_rules, name), name


def test_open_link_hands_the_address_to_the_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(tab_app.webbrowser, "open", opened.append)
    tab_app.open_link(tab_rules.ISSUES_URL)
    assert opened == [tab_rules.ISSUES_URL]


def test_open_link_logs_a_browser_failure_instead_of_raising(monkeypatch, caplog):
    def fail(_url):
        raise OSError("kein Browser")

    monkeypatch.setattr(tab_app.webbrowser, "open", fail)
    tab_app.open_link(tab_rules.PROJECT_URL)
    assert "Browser nicht gestartet" in caplog.text
