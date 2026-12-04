"""Anzeigemodell des Updates-Tabs (#579): was Statuszeile, Überschrift,
Changelog-Box und Installieren-Knopf zeigen. Aus dem Zwischenstand und aus
einer Live-Prüfung entsteht dasselbe Modell; der Tab zeichnet nur neu, wenn
es sich ändert."""

import ast
import inspect
import re
import textwrap

from src.dialogs.settings_dialog import tab_updates
from src.dialogs.settings_dialog.tab_rules import (
    CHANGELOG_UNAVAILABLE, RenderChanges, UpdatesView, cached_updates_view,
    failed_view, render_changes, updates_view,
)
from src.updater import Release, resolve_check_result, store_update_cache

STABLE = Release(version="1.30.1", html_url="https://x/v1.30.1", assets=(),
                 release_id="1.30.1")
PRE = Release(version="1.30.1", html_url="https://x/v1.30.1-pre.1", assets=(),
              release_id="1.30.1-pre.1", is_prerelease=True,
              notes="## What's Changed\n* fix(pwa): Knopf by @jemand in https://x/pull/1")


def _view(installed, release, changelog_text=None, failure=None):
    return updates_view(release, resolve_check_result(installed, release, failure),
                        changelog_text)


def test_current_version_shows_its_own_changelog_and_no_install_button():
    view = _view("1.30.1", STABLE, "- Neu: x")
    assert view == UpdatesView(
        status_text="Du hast die aktuelle Version (1.30.1).", status_kind="current",
        heading="Änderungen in 1.30.1:", changelog="- Neu: x",
        show_download=False, latest_release=None)


def test_a_newer_version_shows_its_changelog_and_the_install_button():
    view = _view("1.30.0", STABLE, "- Neu: x")
    assert (view.status_kind, view.heading, view.show_download) == ("available", "Neu in 1.30.1:", True)
    assert view.latest_release == STABLE


def test_a_prerelease_shows_its_notes_cleaned_for_display():
    view = _view("1.30.1", PRE)
    assert view.heading == "Enthaltene Änderungen:"
    assert "fix(pwa): Knopf" in view.changelog
    assert "@jemand" not in view.changelog


def test_a_missing_changelog_says_so_instead_of_an_empty_box():
    assert _view("1.30.1", STABLE, None).changelog == CHANGELOG_UNAVAILABLE


def test_a_failed_check_without_a_previous_state_hides_the_box():
    view = _view("1.30.1", None, failure="offline")
    assert view.status_kind == "failed"
    assert view.changelog is None and view.show_download is False


def test_a_failed_check_keeps_the_last_state_and_only_warns_in_the_status_line():
    previous = _view("1.30.0", STABLE, "- Neu: x")
    view = failed_view(previous, "Keine Verbindung zu GitHub.")
    assert (view.status_text, view.status_kind) == ("Keine Verbindung zu GitHub.", "failed")
    assert (view.heading, view.changelog, view.show_download, view.latest_release) == (
        previous.heading, previous.changelog, previous.show_download, previous.latest_release)


def test_a_failed_check_without_any_state_shows_only_the_warning():
    view = failed_view(None, "Keine Verbindung zu GitHub.")
    assert view.status_kind == "failed"
    assert view.changelog is None and view.show_download is False and view.latest_release is None


def test_the_same_answer_gives_the_same_view_so_nothing_is_redrawn():
    assert _view("1.30.1", STABLE, "- x") == _view("1.30.1", STABLE, "- x")
    assert _view("1.30.1", STABLE, "- x") != _view("1.30.1", PRE)


# --- Ansicht aus dem gespeicherten Stand ----------------------------------------

def test_the_stored_state_gives_the_same_view_as_the_live_answer():
    """Sonst wechselte die Anzeige nach jedem Öffnen einmal, obwohl die Antwort
    gleich bleibt — genau das Flackern aus #579."""
    cases = [("1.30.0", STABLE, ("1.30.1", "- Neu")), ("1.30.1", STABLE, ("1.30.1", "- Neu")),
             ("1.30.1", PRE, None), ("1.30.1-pre.1", PRE, None)]
    for installed, release, changelog in cases:
        include = release.is_prerelease
        raw = store_update_cache(None, release, include, changelog)
        live = _view(installed, release, changelog[1] if changelog else None)
        assert cached_updates_view(raw, include, installed) == live, (installed, release.release_id)


def test_no_stored_view_for_the_other_channel_or_without_a_state():
    raw = store_update_cache(None, PRE, True, None)
    assert cached_updates_view(raw, False, "1.30.1") is None
    assert cached_updates_view({}, False, "1.30.1") is None


def test_no_stored_view_when_its_changelog_is_missing():
    """Fehlt der Changelog zur gebrauchten Version (z. B. von Hand neuer
    installiert als der Stand), zeigt der Tab nicht „konnte nicht geladen
    werden“, obwohl gar nicht geladen wurde — er wartet auf die Prüfung."""
    raw = store_update_cache(None, STABLE, False, ("1.30.0", "- alt"))
    assert cached_updates_view(raw, False, "1.30.1") is None


# --- Was beim Zeichnen angefasst wird ---------------------------------------------

def test_the_same_view_touches_nothing():
    view = _view("1.30.0", STABLE, "- x")
    changes = render_changes(view, view, (view.status_text, view.status_kind), True)
    assert changes == RenderChanges(status=False, box=None, heading=False, text=False, download=None)


def test_the_first_view_sets_everything_it_shows():
    view = _view("1.30.0", STABLE, "- x")
    assert render_changes(None, view, None, False) == RenderChanges(
        status=True, box="show", heading=True, text=True, download="pack")


def test_a_status_written_by_someone_else_is_restored_but_nothing_else_moves():
    view = _view("1.30.0", STABLE, "- x")
    changes = render_changes(view, view, ("Update fehlgeschlagen", "failed"), True)
    assert changes == RenderChanges(status=True, box=None, heading=False, text=False, download=None)


def test_a_new_changelog_replaces_only_the_text_and_heading_that_changed():
    old, new = _view("1.30.1", STABLE, "- alt"), _view("1.30.1", STABLE, "- neu")
    assert render_changes(old, new, (new.status_text, new.status_kind), False) == RenderChanges(
        status=False, box=None, heading=False, text=True, download=None)


def test_a_view_without_changelog_hides_the_box_and_the_install_button():
    old = _view("1.30.0", STABLE, "- x")
    new = failed_view(None, "Keine Verbindung")
    changes = render_changes(old, new, (old.status_text, old.status_kind), True)
    assert (changes.box, changes.download, changes.status) == ("hide", "forget", True)


# --- Verdrahtung im Tab (Tk-Code: am Quelltext festgehalten) ------------------

def _method(name):
    source = textwrap.dedent(inspect.getsource(getattr(tab_updates.UpdatesTab, name)))
    return source, ast.parse(source)


def _calls(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            names.add(func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", ""))
    return names


def test_check_now_leaves_status_box_and_button_alone_until_the_answer():
    """Vor dem Abruf ändert sich nur der Knopf: kein Leeren der Box, kein
    Verstecken des Installieren-Knopfs, keine Statuszeile „Prüfe…", solange
    ein Stand angezeigt wird (#579)."""
    source, _ = _method("_check_now")
    before_worker = source.split("def fn(")[0]
    assert "_set_changelog(" not in before_worker
    assert "pack_forget" not in before_worker
    assert "_show_changelog(" not in before_worker
    assert "self._latest_release = None" not in before_worker
    assert re.search(r"if self\._view is None:\s*\n\s*self\._set_status\(\"Prüfe…\"\)", before_worker)


def test_the_tab_shows_the_stored_state_when_it_is_built():
    source, tree = _method("__init__")
    assert "_cached_view" in _calls(tree)
    _, cached = _method("_cached_view")
    assert {"cached_updates_view", "_with_ready"} <= _calls(cached)


def test_a_waiting_auto_update_is_shown_from_the_settings_without_starting_anything():
    _, tree = _method("_with_ready")
    assert "is_ready" in _calls(tree)
    assert "maybe_start" not in _calls(tree)


def test_render_asks_render_changes_what_to_touch():
    _, tree = _method("_render")
    assert "render_changes" in _calls(tree)


def test_an_answer_during_a_running_install_neither_redraws_nor_starts_a_download():
    """Der Installieren-Knopf bleibt während der Prüfung bedienbar; kommt die
    Antwort, während das Update läuft, bleibt die Fortschrittszeile stehen (S3)."""
    source, _ = _method("_check_now")
    on_done = source[source.index("def on_done("):]
    guard = on_done.index("if self._updating:")
    assert guard < on_done.index("updates_view(")
    assert guard < on_done.index("failed_view(")
    assert guard < on_done.index("self._maybe_start_auto_update(")


def test_the_stored_state_is_written_even_if_the_dialog_closed_meanwhile():
    source, _ = _method("_check_now")
    on_done = source[source.index("def on_done("):]
    assert on_done.index("remember_check(") < on_done.index("winfo_exists()")


def test_showing_the_stored_state_neither_persists_nor_starts_an_auto_update():
    """Nur eine echte Prüfung darf `dismissed_version`/Toast-Marker setzen und
    den stillen Download anstoßen — sonst unterdrückte schon das Anzeigen den
    Toast."""
    for name in ("_cached_view", "_render"):
        _, tree = _method(name)
        assert not {"set", "set_many", "_maybe_start_auto_update"} & _calls(tree), name


def test_a_successful_check_writes_the_stored_state():
    _, tree = _method("_check_now")
    assert {"remember_check", "fetch_missing_changelog", "failed_view", "updates_view",
            "_render"} <= _calls(tree)
