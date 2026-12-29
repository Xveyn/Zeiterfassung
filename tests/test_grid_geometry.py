"""repin_geometry: die fixe Fensterbreite ratcht (waechst mit, schrumpft nie).

Hintergrund: ohne Stundenlohn ist der Footer schmal, mit Lohn breit
(_update_footer, width 16 vs 40). Startet die App ohne Lohn, pinnt
measure_max_width die schmale Breite. Traegt der Nutzer spaeter einen Lohn ein,
wird der Footer breit und repin_geometry waechst das Fenster. Entfernt er ihn
wieder, darf das Fenster NICHT zurueckschrumpfen — sonst springt die Breite bei
jedem Lohn-Ein/Aus. Tk-frei ueber ein gemocktes root. Gepinnt wird ueber
minsize/maxsize, nie ueber `geometry()` (#666, Begruendung bei `pin_window_size`)."""

from unittest.mock import MagicMock

from src.grid_renderer import GridRenderer
from src.settings import Settings


def _renderer_with_root(reqwidth, reqheight=400):
    root = MagicMock()
    root.winfo_reqwidth.return_value = reqwidth
    root.winfo_reqheight.return_value = reqheight
    settings = MagicMock(get=lambda k, d=None: d)
    r = GridRenderer(
        root=root, storage=object(), settings=settings,
        reservation_store=None, conflicts_store=None,
        on_cell_click=lambda d: None, on_cell_right_click=lambda d: None,
        reservations_active=lambda: False,
    )
    return r, root


def _pinned(root):
    """Die zuletzt gepinnte Größe: minsize und maxsize müssen gleich sein."""
    assert root.minsize.called and root.maxsize.called
    low = root.minsize.call_args_list[-1].args
    high = root.maxsize.call_args_list[-1].args
    assert low == high
    return low


def test_repin_grows_and_pins_wide_footer():
    r, root = _renderer_with_root(reqwidth=721)
    r._fixed_width = 552  # measure_max_width hat schmal gepinnt (Start ohne Lohn)
    r.repin_geometry()
    assert r._fixed_width == 721
    assert _pinned(root) == (721, 400)


def test_repin_follows_the_requested_height():
    r, root = _renderer_with_root(reqwidth=721, reqheight=580)
    r.repin_geometry()          # Monatsansicht
    root.winfo_reqheight.return_value = 192
    r.repin_geometry()          # Wochenansicht: das Fenster wird niedriger
    assert _pinned(root) == (721, 192)


def test_repin_does_not_shrink_below_widest_seen():
    r, root = _renderer_with_root(reqwidth=721)
    r._fixed_width = 552
    r.repin_geometry()  # Lohn gesetzt -> breit (721)

    # Lohn wieder entfernt: reqwidth faellt zurueck auf schmal, Fenster bleibt breit
    root.winfo_reqwidth.return_value = 482
    r.repin_geometry()
    assert r._fixed_width == 721
    assert _pinned(root) == (721, 400)


def test_repin_never_uses_wm_geometry():
    """`wm geometry` schickt eine Position mit (#666)."""
    r, root = _renderer_with_root(reqwidth=721)
    r.repin_geometry()
    root.winfo_reqwidth.return_value = 800
    r.repin_geometry()
    root.geometry.assert_not_called()
    root.wm_geometry.assert_not_called()


def test_repin_suppressed_during_measure_leaves_geometry_untouched():
    r, root = _renderer_with_root(reqwidth=721)
    r._fixed_width = 552
    r._suppress_geometry = True
    r.repin_geometry()
    root.geometry.assert_not_called()
    root.minsize.assert_not_called()
    root.maxsize.assert_not_called()
    assert r._fixed_width == 552  # kein Ratchet waehrend der Vorab-Messung


# --- workweek_only: Nur-Werktage-Modus für Kalender-Spalten ---


def _renderer_with_settings(**values):
    """GridRenderer mit gestubbten Settings; nicht gesetzte Keys → None."""
    root = MagicMock()
    root.winfo_reqwidth.return_value = 700
    root.winfo_reqheight.return_value = 400
    settings = MagicMock(get=lambda k, d=None: values.get(k, d))
    return GridRenderer(
        root=root, storage=object(), settings=settings,
        reservation_store=None, conflicts_store=None,
        on_cell_click=lambda d: None, on_cell_right_click=lambda d: None,
        reservations_active=lambda: False,
    )


def test_workweek_only_hides_weekend_even_when_show_weekend_is_on():
    """Der Nur-Werktage-Modus überstimmt den Kalender-Schalter — sonst stünde
    im App-Tab ein Haken, der sichtbar nichts tut."""
    r = _renderer_with_settings(show_weekend=True, workweek_only=True)
    assert r._visible_day_count() == 5


def test_show_weekend_still_governs_when_workweek_only_is_off():
    assert _renderer_with_settings(
        show_weekend=True, workweek_only=False)._visible_day_count() == 7
    assert _renderer_with_settings(
        show_weekend=False, workweek_only=False)._visible_day_count() == 5


def test_wide_cells_respects_workweek_only():
    """_wide_cells (von _cell_layout_metrics genutzt) muss aus
    _visible_day_count ableiten, nicht show_weekend erneut lesen. Sonst haben
    5-Spalten-Layouts die Zell-Metriken für 7 Spalten (kleinere Schrift,
    gedrängter). Tk-frei: prüft direkt _wide_cells() statt die Probe-Messung
    zu fahren (die braucht ein echtes Tk-Widget und bricht die CI ohne
    Display, s. tests/test_grid_geometry.py Finding CRITICAL)."""
    # workweek_only=True überstimmt show_weekend=True → 5 Spalten → wide_cells
    assert _renderer_with_settings(
        show_weekend=True, workweek_only=True)._wide_cells() is True
    # Gegenprobe: workweek_only=False lässt show_weekend wieder entscheiden.
    assert _renderer_with_settings(
        show_weekend=True, workweek_only=False)._wide_cells() is False
    assert _renderer_with_settings(
        show_weekend=False, workweek_only=False)._wide_cells() is True


def test_week_header_width_between_clipping_and_old_excess():
    """#94: die fixe Zeichen-Breite des Wochen-Titels darf nicht unter den
    gemessenen Bedarf fallen (längstes KW-Label braucht auf Linux ~27 Zeichen-
    breiten, darunter wird es abgeschnitten) und nicht mehr die 32 sein, die
    das Fenster ~60 px zu breit pinnten."""
    r, _root = _renderer_with_root(reqwidth=500)
    header, footer = MagicMock(), MagicMock()
    r.attach_labels(header, footer)
    r._refresh_week = lambda: None
    r._visible_day_count = lambda: 7
    r.repin_geometry = lambda: None
    r._last_refresh_view = "week"  # Grid-Neuaufbau überspringen (kein Tk)
    r._last_refresh_columns = 7
    r._last_footer_wide = False

    r.refresh("week", 2026, 12, 2026, 53)

    assert 27 <= header.config.call_args.kwargs["width"] < 32


def _renderer_with_view_heights(monkeypatch, tmp_path):
    """Ein Renderer, dessen root je Ansicht eine andere Höhe anfordert (gesetzte
    Werte): Monat 580 px mit und 572 px ohne Wochenende, Woche 192 px."""
    r, root = _renderer_with_root(reqwidth=721)
    r._settings = Settings(str(tmp_path / "settings.json"))

    def fake_refresh(view, *_args):
        r._view_mode = view
        month = 580 if r._visible_day_count() == 7 else 572
        root.winfo_reqheight.return_value = {"month": month, "week": 192}[view]

    monkeypatch.setattr(r, "refresh", fake_refresh)
    r.measure_max_width("month", 2026, 12, 2026, 53)
    return r, root


def test_month_height_is_known_in_the_week_view(monkeypatch, tmp_path):
    """Die Skalierungswarnung prüft die Monatsansicht, auch wenn die Woche offen ist (#668)."""
    r, _root = _renderer_with_view_heights(monkeypatch, tmp_path)
    r.refresh("week")
    assert r.month_height() == 580
    r.refresh("month")
    assert r.month_height() == 580


def test_month_height_includes_a_visible_banner(monkeypatch, tmp_path):
    r, root = _renderer_with_view_heights(monkeypatch, tmp_path)
    r.refresh("week")
    root.winfo_reqheight.return_value = 192 + 40
    assert r.month_height() == 580 + 40


def test_month_height_follows_the_visible_weekend(monkeypatch, tmp_path):
    r, _root = _renderer_with_view_heights(monkeypatch, tmp_path)
    r._settings.set("show_weekend", False)
    r.refresh("week")
    assert r.month_height() == 572


def test_month_height_after_switching_off_workweek_only(monkeypatch, tmp_path):
    """Mit `workweek_only` beim Start sind nur fünf Spalten gemessen."""
    r, root = _renderer_with_root(reqwidth=721)
    r._settings = Settings(str(tmp_path / "s.json"))
    r._view_heights = {("month", 5): 572, ("week", 5): 192}
    r._view_mode = "week"
    root.winfo_reqheight.return_value = 192
    assert r._visible_day_count() == 7
    assert r.month_height() == 572


def test_month_height_is_zero_before_the_measurement():
    r, _root = _renderer_with_root(reqwidth=721)
    assert r.month_height() == 0


def test_all_cell_types_request_the_same_size(monkeypatch):
    """Sonst hängt die Zeilenhöhe davon ab, welche Tage gefüllt sind, und das Fenster
    passt nach dem Blättern nicht mehr (#691). Tk zählt den Rand der gefüllten
    Zellen nicht zur angeforderten Größe, ein Ausgleich dafür wäre falsch."""
    from src import grid_renderer
    monkeypatch.setattr(grid_renderer, "tk", MagicMock())
    monkeypatch.setattr(GridRenderer, "_fit_time_line", lambda *a: None)
    r, _root = _renderer_with_root(reqwidth=721)
    size = (90, 72)
    entry = {"slots": [{"start": "08:00", "end": "12:00", "pause": 0, "kategorie": ""}]}

    def requested(build):
        frame = grid_renderer.tk.Frame.return_value
        frame.reset_mock()
        build()
        options = {}
        for call in frame.config.call_args_list:
            options.update(call.kwargs)
        return options["width"], options["height"]

    day = "2026-12-29"
    sizes = {
        "leer": requested(lambda: r._build_empty_cell(None, day, "29", False, size)),
        "eintrag": requested(lambda: r._build_entry_cell(
            None, day, "29", entry, False, 4, cell_size=size)),
        "urlaub": requested(lambda: r._build_vacation_cell(
            None, day, "29", 480, 4, cell_size=size)),
        "krank": requested(lambda: r._build_sick_cell(
            None, day, "29", 480, 4, cell_size=size)),
        "feiertag": requested(lambda: r._build_holiday_cell(
            None, "29", "Neujahr", 12, lambda: None, cell_size=size)),
    }
    assert sizes == dict.fromkeys(sizes, size)
