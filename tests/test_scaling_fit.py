"""Passt die gewählte UI-Skalierung noch auf den Bildschirm?

Gerechnet wird aus den Zeilenhöhen der Schriften (#668): Punktgrößen runden, die
Fensterhöhe wächst deshalb nicht proportional zum Faktor. Die Zahlen sind am echten
Hauptfenster unter Linux gemessen (DejaVu Sans, Demo-Daten).
"""

import ast
import itertools
import pathlib

import pytest

from src.grid_renderer import PROBE_HEIGHT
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


def test_200_prozent_auf_1080p_warnt_nicht_mehr():
    """Der Fall aus #668: proportional geschätzt waren es 1160 px."""
    assert scaled_window_fits(1003, 1036)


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
