"""Tests der Tk-freien Formular-Logik (theme/form_logic.py, #132)."""

import pytest

from src.theme.form_logic import (
    BODY_MAX_HEIGHT,
    MIN_BODY_HEIGHT,
    NOTCH_UNITS,
    DIALOG_CHROME,
    SCREEN_MARGIN,
    body_height,
    enabled_states,
    focus_scrolls,
    scroll_target,
    scroll_units,
    in_popdown,
    is_descendant,
    wheel_route,
    wheel_units,
)


# --- enabled_states ---------------------------------------------------------

def test_top_level_group_follows_its_switch():
    assert enabled_states({"g0": None}, {"g0": True}) == {"g0": True}
    assert enabled_states({"g0": None}, {"g0": False}) == {"g0": False}


def test_nested_group_needs_every_switch_above():
    parents = {"g0": None, "g1": "g0"}
    assert enabled_states(parents, {"g0": True, "g1": True}) == {"g0": True, "g1": True}
    # Unterpunkt an, Hauptpunkt aus → Unterpunkt bleibt grau.
    assert enabled_states(parents, {"g0": False, "g1": True})["g1"] is False
    assert enabled_states(parents, {"g0": True, "g1": False})["g1"] is False


def test_three_levels_deep():
    parents = {"a": None, "b": "a", "c": "b"}
    values = {"a": True, "b": False, "c": True}
    assert enabled_states(parents, values) == {"a": True, "b": False, "c": False}


def test_missing_switch_value_counts_as_off():
    assert enabled_states({"g0": None, "g1": "g0"}, {"g1": True}) == {"g0": False, "g1": False}


def test_missing_ancestor_group_still_counts_its_switch_value():
    """Der Vorfahr einer Gruppe muss nicht selbst ein Eintrag in `parents`
    sein (z.B. eine Gruppe ohne eigenen `depends_on`-Aufruf) — sein Wert im
    `values`-Dict zählt trotzdem. Fehlt dort auch sein Wert, gilt er als aus
    (dieselbe Regel wie bei einem bekannten Vorfahren, s.
    `test_missing_switch_value_counts_as_off`)."""
    parents = {"g1": "g0"}
    assert enabled_states(parents, {"g0": True, "g1": True})["g1"] is True
    assert enabled_states(parents, {"g0": False, "g1": True})["g1"] is False
    assert enabled_states(parents, {"g1": True})["g1"] is False


def test_cycle_is_a_programming_error():
    with pytest.raises(ValueError):
        enabled_states({"a": "b", "b": "a"}, {"a": True, "b": True})


# --- wheel_units ------------------------------------------------------------

def test_x11_buttons_4_and_5():
    assert wheel_units("Linux", 0, 4) == -1
    assert wheel_units("Linux", 0, 5) == 1


def test_windows_delta_in_multiples_of_120():
    assert wheel_units("Windows", 120, None) == -1
    assert wheel_units("Windows", -240, None) == 2


def test_windows_touchpad_fraction_still_moves_one_step():
    assert wheel_units("Windows", 30, None) == -1
    assert wheel_units("Windows", -30, None) == 1


def test_macos_raw_delta():
    assert wheel_units("Darwin", 3, None) == -3
    assert wheel_units("Darwin", -1, None) == 1


def test_zero_delta_does_not_scroll():
    assert wheel_units("Windows", 0, None) == 0
    assert wheel_units("Darwin", 0, None) == 0


# --- wheel_route ------------------------------------------------------------

def test_self_scrolling_widgets_keep_the_wheel():
    assert wheel_route("Text") == "widget"
    assert wheel_route("Listbox") == "widget"


def test_combobox_is_protected():
    assert wheel_route("TCombobox") == "form_block"


def test_spinbox_is_protected():
    # Spinbox (tk) und TSpinbox (ttk) ändern beim Rad ebenfalls ihren Wert —
    # dieselbe Falle wie bei der Combobox.
    assert wheel_route("TSpinbox") == "form_block"
    assert wheel_route("Spinbox") == "form_block"


def test_everything_else_scrolls_the_form():
    for cls in ("Label", "Frame", "Entry", "Checkbutton", "Canvas", "TScrollbar"):
        assert wheel_route(cls) == "form"


# --- in_popdown -------------------------------------------------------------

def test_the_list_of_a_combobox_is_a_popdown():
    # Die Auswahlliste heißt `<combobox>.popdown` und hängt damit im Tk-Pfad UNTER dem
    # Formular, obwohl sie ein eigenes Fenster ist. Ein Mausrad-Schritt dort darf das
    # Formular nicht unter der offenen Liste wegscrollen (die Liste bliebe stehen).
    assert in_popdown(".!toplevel.!notebook.!frame2.!frame.!canvas.!frame.!combobox4.popdown.f.l")
    assert in_popdown(".dlg.canvas.frame.combobox.popdown")
    assert in_popdown(".dlg.canvas.frame.combobox.popdown.f.sb")


def test_ordinary_form_widgets_are_not_a_popdown():
    assert not in_popdown(".!toplevel.!notebook.!frame2.!frame.!canvas.!frame.!combobox4")
    assert not in_popdown(".!toplevel.!notebook.!frame2.!frame.!canvas.!frame.!listbox")
    assert not in_popdown(".")
    assert not in_popdown("")


def test_only_a_whole_path_component_counts_as_popdown():
    assert not in_popdown(".dlg.canvas.my_popdown_field")
    assert not in_popdown(".dlg.canvas.popdowns.x")


# --- is_descendant ----------------------------------------------------------

def test_descendant_by_tk_path():
    assert is_descendant(".!toplevel.!canvas.!frame.!label", ".!toplevel.!canvas")
    assert is_descendant(".!toplevel.!canvas", ".!toplevel.!canvas")


def test_sibling_with_common_prefix_is_not_a_descendant():
    # ".!canvas2" beginnt mit ".!canvas", ist aber ein Geschwister.
    assert not is_descendant(".!toplevel.!canvas2.!label", ".!toplevel.!canvas")


def test_everything_descends_from_root():
    assert is_descendant(".!toplevel", ".")


# --- body_height ------------------------------------------------------------

def test_short_content_keeps_its_natural_height():
    assert body_height(300, 1.0, 1440) == 300


def test_capped_at_max_height_times_scale():
    assert body_height(2000, 1.0, 1440) == BODY_MAX_HEIGHT
    assert body_height(2000, 1.5, 1440) == round(BODY_MAX_HEIGHT * 1.5)


def test_capped_by_screen_height():
    # 1.5 × 600 = 900, aber der Bildschirm abzüglich fester und skalierter
    # Reserve ist enger.
    assert body_height(2000, 1.5, 1000) == (
        1000 - SCREEN_MARGIN - round(DIALOG_CHROME * 1.5))


# Gemessen im Einstellungs-Dialog (#132, PR 3, Linux): Reiter + Knopfreihe
# über dem Körper je Skalierung. Titelleiste (~30) und Taskleiste (bis 48)
# wachsen NICHT mit der App-Skalierung.
_MEASURED_OVERHEAD = {0.75: 88, 1.0: 104, 1.25: 116, 1.5: 131, 1.75: 146, 2.0: 160}
_TITLE_BAR, _TASKBAR = 30, 48


@pytest.mark.parametrize("scale", sorted(_MEASURED_OVERHEAD))
@pytest.mark.parametrize("screen", [768, 900, 1080, 1440])
def test_dialog_fits_on_screen_with_taskbar(scale, screen):
    # Ein 1366×768-Laptop bei 100 %: die alte Reserve (160 × Skalierung)
    # ließ den Dialog dort unter die Taskleiste ragen.
    body = body_height(10**6, scale, screen)
    if body == MIN_BODY_HEIGHT:
        return  # winziger Schirm: Bedienbarkeit schlägt „passt ganz"
    total = body + _MEASURED_OVERHEAD[scale] + _TITLE_BAR + _TASKBAR
    assert total <= screen, (scale, screen, body, total)


def test_tiny_screen_keeps_a_usable_minimum():
    assert body_height(2000, 2.0, 400) == MIN_BODY_HEIGHT


def test_minimum_never_pads_short_content():
    assert body_height(120, 2.0, 400) == 120


def test_wheel_route_idle_self_scroller_goes_to_form():
    # Ein Textfeld ohne Überlauf fängt das Rad sonst still ab — mitten im
    # Formular stünde die Seite dann (Vorlagen-Felder im Versand-Tab).
    assert wheel_route("Text", can_scroll=False) == "form"
    assert wheel_route("Listbox", can_scroll=False) == "form"
    assert wheel_route("Text", can_scroll=True) == "widget"
    # Für alle anderen Klassen spielt can_scroll keine Rolle.
    assert wheel_route("TCombobox", can_scroll=False) == "form_block"
    assert wheel_route("Frame", can_scroll=False) == "form"


def test_scroll_units_notch_platforms_multiply():
    assert scroll_units("Windows", 120, None) == -NOTCH_UNITS
    assert scroll_units("Windows", -240, None) == 2 * NOTCH_UNITS
    assert scroll_units("Linux", 0, 5) == NOTCH_UNITS
    assert scroll_units("Linux", 0, 4) == -NOTCH_UNITS


def test_scroll_units_macos_keeps_raw_trackpad_values():
    # Trackpads liefern viele kleine Deltas — multipliziert spränge die Seite.
    assert scroll_units("Darwin", 2, None) == -2
    assert scroll_units("Darwin", 0, None) == 0


def test_scroll_target_visible_item_stays():
    # Sichtbar: 0–300 von 1000 px.
    assert scroll_target(100, 30, 0.0, 0.3, 1000) is None
    assert scroll_target(270, 30, 0.0, 0.3, 1000) is None


def test_scroll_target_item_above_aligns_top():
    assert scroll_target(100, 30, 0.5, 0.8, 1000) == 0.1


def test_scroll_target_item_below_aligns_bottom():
    # Unterkante 630 soll am Sichtrand liegen: erster sichtbarer Pixel 330.
    assert scroll_target(600, 30, 0.0, 0.3, 1000) == 0.33


def test_scroll_target_item_taller_than_view_aligns_top():
    assert scroll_target(400, 500, 0.0, 0.3, 1000) == 0.4


def test_scroll_target_rounds_down_the_form_to_the_scroll_step():
    # Der Canvas rundet auf seine Schrittweite: Ziel 164 würde 160, und dem
    # Feld fehlten unten 4 px (Xveyn#669).
    assert scroll_target(440, 24, 0.0, 0.3, 1000, step=20) == 0.18
    # Schon auf der Schrittweite: kein Schritt zu viel.
    assert scroll_target(436, 24, 0.0, 0.3, 1000, step=20) == 0.16


def test_scroll_target_rounds_up_the_form_to_the_scroll_step():
    # Ziel 111 würde 120, und dem Feld fehlte die Oberkante.
    assert scroll_target(111, 30, 0.5, 0.8, 1000, step=20) == 0.1


def test_scroll_target_step_never_hides_the_top():
    # 290 von 300 px hoch: aufgerundet (440) läge die Oberkante (425) draußen.
    assert scroll_target(425, 290, 0.0, 0.3, 1000, step=20) == 0.42


def test_scroll_target_degenerate_total():
    assert scroll_target(0, 10, 0.0, 1.0, 0) is None


# --- focus_scrolls ----------------------------------------------------------

BODY = ".dlg.nb.tab.canvas.body"


def test_focus_scrolls_for_field_in_body():
    assert focus_scrolls(BODY + ".entry3", BODY)
    assert focus_scrolls(BODY + ".row.entry3", BODY)


def test_focus_ignores_the_body_itself():
    # Das FocusIn des Körpers selbst hätte Oberkante 0 und Gesamthöhe —
    # scroll_target spränge dafür ganz nach oben.
    assert not focus_scrolls(BODY, BODY)


def test_focus_ignores_widgets_outside_the_body():
    assert not focus_scrolls(".dlg.nb.tab.canvas", BODY)
    assert not focus_scrolls(BODY + "2.entry", BODY)


def test_focus_ignores_combobox_popdown():
    # Die Auswahlliste ist ein eigenes Fenster, das im Pfad unter der Combobox
    # (und damit unter dem Körper) hängt.
    assert not focus_scrolls(BODY + ".combo.popdown.f.l", BODY)


# --- pane_width / hint_wrap (#206) -----------------------------------------

from src.theme.form_logic import hint_wrap, pane_width  # noqa: E402


def test_pane_width_is_the_widest_tab():
    assert pane_width(400, [(300, False), (520, False), (450, False)], 15) == 520


def test_pane_width_is_at_least_the_tab_bar():
    assert pane_width(538, [(300, False), (427, False)], 15) == 538


def test_pane_width_reserves_the_scrollbar_for_tabs_that_scroll():
    # Der Reiter fordert 500 px an und bekommt eine Leiste dazu — die Breite
    # muss von Anfang an 515 sein, nicht erst, wenn die Leiste erscheint.
    assert pane_width(400, [(500, True), (480, False)], 15) == 515


def test_pane_width_without_tabs_is_the_tab_bar():
    assert pane_width(420, [], 15) == 420


def test_hint_wrap_subtracts_indent_and_edge():
    assert hint_wrap(600, 34, 12, 200) == 554


def test_hint_wrap_never_goes_below_the_floor():
    assert hint_wrap(220, 100, 12, 200) == 200
