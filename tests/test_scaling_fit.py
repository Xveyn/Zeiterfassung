"""Passt die gewählte UI-Skalierung noch auf den Bildschirm?

Gerechnet wird aus den Zeilenhöhen der Schriften (#668): Punktgrößen runden, die
Fensterhöhe wächst deshalb nicht proportional zum Faktor. Die Zahlen sind am echten
Hauptfenster unter Linux gemessen (DejaVu Sans, Demo-Daten).
"""

import ast
import inspect
import itertools
import pathlib
from types import SimpleNamespace

import pytest

from src.dialogs.settings_dialog import tab_app
from src.grid_renderer import PROBE_HEIGHT
from src.theme import FONT, FONT_BOLD, FONT_FOOTER, FONT_HEADER, secondary_button
from src.theme.geometry import (
    CALENDAR_TEXT_LINES, LineHeights, scaled_window_fits, scaled_window_height,
)

# Faktor → (Höhe Monatsansicht, Zeilenhöhen)
MEASURED = {
    0.75: (467, LineHeights(text=13, bold=13, header=19, footer=15, button_pad=3)),
    1.0: (580, LineHeights(text=17, bold=17, header=26, footer=19, button_pad=4)),
    1.25: (640, LineHeights(text=19, bold=19, header=32, footer=24, button_pad=5)),
    1.5: (778, LineHeights(text=24, bold=24, header=38, footer=29, button_pad=6)),
    1.75: (916, LineHeights(text=29, bold=29, header=44, footer=33, button_pad=7)),
    2.0: (1003, LineHeights(text=32, bold=32, header=51, footer=38, button_pad=8)),
}


@pytest.mark.parametrize("old,new", itertools.permutations(MEASURED, 2))
def test_hoehe_trifft_die_messung_auf_den_pixel(old, new):
    height, lines = MEASURED[old]
    assert scaled_window_height(height, lines, MEASURED[new][1]) == MEASURED[new][0]


def test_ein_banner_bleibt_als_aufschlag_erhalten():
    height, lines = MEASURED[1.0]
    assert scaled_window_height(height + 40, lines, MEASURED[2.0][1]) == 1003 + 40


def test_kalenderzeilen_folgen_dem_raster():
    """Sechs Wochen, je Zelle PROBE_HEIGHT Textzeilen. Wer das Raster ändert,
    zieht die Rechnung nach."""
    assert CALENDAR_TEXT_LINES == 6 * PROBE_HEIGHT


FONT_FIELDS = {FONT: "text", FONT_BOLD: "bold", FONT_HEADER: "header", FONT_FOOTER: "footer"}


def _ask(monkeypatch, *, running, new_scale, system, workarea):
    """`AppTab._scale_confirmed` ohne Tk. `running` ist der laufende Gesamtfaktor.
    Liefert die Texte der gestellten Fragen."""
    asked = []
    monkeypatch.setattr(tab_app, "line_height", lambda _root, font, scale:
                        getattr(MEASURED[scale][1], FONT_FIELDS[font]))
    monkeypatch.setattr(tab_app, "current_scale", lambda: running)
    monkeypatch.setattr(tab_app.dpi, "system_scale", lambda: system)
    monkeypatch.setattr(tab_app, "workarea_for", lambda _w: (0, 0, 1920, workarea))
    monkeypatch.setattr(tab_app, "themed_askyesno",
                        lambda _dialog, _title, text: asked.append(text))
    tab = SimpleNamespace(_parent=None, _dialog=None,
                          _month_height=lambda: MEASURED[running][0])
    tab._line_heights = lambda scale: tab_app.AppTab._line_heights(tab, scale)
    confirmed = tab_app.AppTab._scale_confirmed(tab, new_scale)
    assert bool(confirmed) is not bool(asked)
    return asked


def test_200_prozent_auf_1080p_warnt_nicht_mehr(monkeypatch):
    """Der Fall aus #668: proportional geschätzt waren es 1160 px. 1050 ist die
    Arbeitsfläche, die Tk unter Linux auf 1080p meldet."""
    assert _ask(monkeypatch, running=1.0, new_scale=2.0, system=1.0, workarea=1050) == []


def test_warnung_nennt_die_gerechnete_hoehe(monkeypatch):
    [text] = _ask(monkeypatch, running=1.0, new_scale=2.0, system=1.0, workarea=1000)
    assert "Bei 200 %" in text and "1003 Pixel" in text and "1000." in text


def test_systemskalierung_geht_in_die_rechnung_ein(monkeypatch):
    """Regler 100 → 160 % bei Systemskalierung 125 %: der Gesamtfaktor wird 2,0."""
    [text] = _ask(monkeypatch, running=1.25, new_scale=1.6, system=1.25, workarea=900)
    assert "Bei 160 %" in text and "1003 Pixel" in text


def test_knopfabstand_ist_der_von_secondary_button():
    pady = inspect.signature(secondary_button).parameters["pady"].default
    assert MEASURED[1.0][1].button_pad == pady


def test_grenze_ist_die_arbeitsflaeche_ohne_zuschlag():
    assert scaled_window_fits(1036, 1036)
    assert not scaled_window_fits(1037, 1036)


@pytest.mark.parametrize("height,workarea", [(0, 1036), (-1, 1036), (1160, 0)])
def test_unbrauchbare_eingaben_warnen_nicht(height, workarea):
    """Ohne belastbare Zahlen gibt es keine Aussage, also keine Warnung."""
    assert scaled_window_fits(height, workarea)


def test_app_reicht_die_monatshoehe_an_die_einstellungen():
    tree = ast.parse((pathlib.Path(__file__).resolve().parent.parent
                      / "src" / "ui.py").read_text(encoding="utf-8"))
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                and getattr(n.func, "id", None) == "open_settings_dialog")
    passed = {kw.arg: ast.unparse(kw.value) for kw in call.keywords}
    assert passed["month_height"] == "self._renderer.month_height"
