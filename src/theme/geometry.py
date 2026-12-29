# src/theme/geometry.py
"""Fenster-Geometrie und reine Funktionen.

`center_dialog_on_parent` ist der Geometrie-Teil, `workarea_for` die
Arbeitsflächen-Ermittlung darunter (auch vom Einstellungen-Dialog genutzt),
`pin_window_size` pinnt die Größe des Hauptfensters;
`_stray_click_suppressed` (Streuklick-Guard), `_should_show_delete_button`
(macOS-✕-Regel) sowie `scaled_window_height`/`scaled_window_fits` (passt die
gewählte UI-Skalierung noch auf den Bildschirm?) sind Tk-freie Policy-Funktionen.
"""

import logging
import platform
import time
import tkinter as tk
from typing import NamedTuple

log = logging.getLogger(__name__)


def workarea_for(parent):
    """Liefert (left, top, right, bottom) der taskbar-freien Arbeitsfläche
    des Monitors, auf dem `parent` liegt.

    `wm_maxsize()` liefert auf Windows nur die Arbeitsfläche des Primär-
    monitors — bei einem Parent auf Monitor 2 würde das Clamping den Dialog
    fälschlich zurück auf Monitor 1 ziehen. Daher auf Windows direkt via
    ctypes den richtigen Monitor des Parent ermitteln.

    macOS/Linux: Multi-Monitor-Workarea ist ohne externe Lib nicht sauber
    aus Tk abrufbar — Fallback auf den Primärmonitor (`wm_maxsize`). Hat
    `pin_window_size` das Fenster gepinnt, gilt dessen Wert von vor dem ersten
    Pin: `wm_maxsize()` liefert danach die Fenstergröße.

    `parent` darf ein beliebiges Widget sein: `wm_maxsize` gibt es nur auf
    Fenstern, deshalb wird zuerst auf das Toplevel aufgelöst (Xveyn#295).
    """
    parent = parent.winfo_toplevel()
    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            class RECT(ctypes.Structure):
                _fields_ = [
                    ("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG),
                ]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                    ("rcWork", RECT), ("dwFlags", wintypes.DWORD),
                ]

            user32 = ctypes.windll.user32
            # argtypes/restype explizit setzen — ohne das ist restype c_int
            # (32 Bit), und ein HMONITOR auf 64-Bit-Windows kann darüber
            # liegen → truncated → GetMonitorInfo bekommt einen ungültigen
            # Handle → Fallback auf Primärmonitor.
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.MonitorFromPoint.restype = wintypes.HANDLE
            user32.GetMonitorInfoW.argtypes = [
                wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
            user32.GetMonitorInfoW.restype = wintypes.BOOL

            MONITOR_DEFAULTTONEAREST = 2
            # Lookup über den Mittelpunkt des Parent statt über dessen HWND:
            # Tk's winfo_id() liefert auf Windows den Client-HWND (nicht den
            # WM-Frame). MonitorFromPoint umgeht die HWND-Abstraktion und
            # arbeitet direkt auf den Bildschirmkoordinaten, die Tk per
            # winfo_rootx/y konsistent liefert.
            cx = parent.winfo_rootx() + parent.winfo_width() // 2
            cy = parent.winfo_rooty() + parent.winfo_height() // 2
            pt = wintypes.POINT(cx, cy)
            hmon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
            if hmon:
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    r = mi.rcWork
                    return (r.left, r.top, r.right, r.bottom)
        except Exception:
            pass  # Fallback unten

    try:
        max_w, max_h = vars(parent).get(_SCREEN_MAX_ATTR) or parent.wm_maxsize()
    except tk.TclError:
        max_w = parent.winfo_screenwidth()
        max_h = parent.winfo_screenheight()
    return (0, 0, max_w, max_h)


# Tks Standardwert von `wm maxsize` (die Bildschirmfläche), am Fenster festgehalten,
# bevor `pin_window_size` ihn überschreibt; `workarea_for` liest ihn statt `wm_maxsize()`.
_SCREEN_MAX_ATTR = "_zeit_screen_max"


def pin_window_size(window, width, height):
    """Pinnt die Größe von `window` über minsize und maxsize mit demselben Wert.

    Nicht über `geometry("BxH")`: Tk hängt an jedes `wm geometry` die gemerkte
    Position an, und KWin legt sie bei einem X11-Client als Ecke des Rahmens aus — das
    Fenster spränge um eine Titelleiste (#666). Weil danach `wm_maxsize()` die
    Fenstergröße liefert, wird Tks Standardwert vor dem ersten Pin festgehalten.
    """
    if _SCREEN_MAX_ATTR not in vars(window):
        try:
            setattr(window, _SCREEN_MAX_ATTR, tuple(window.wm_maxsize()))
        except tk.TclError:
            log.debug("Bildschirmfläche vor dem Pin nicht gelesen", exc_info=True)
    window.minsize(width, height)
    window.maxsize(width, height)


STRAY_CLICK_GUARD_S = 0.2


def _stray_click_suppressed(closed_at, now, window=STRAY_CLICK_GUARD_S):
    """True, wenn ein Klick unterdrückt werden soll, weil gerade (< `window`
    Sekunden) ein Dialog geschlossen wurde — sonst schlägt der Schließ-Klick auf
    eine Kalenderzelle durch (#44).

    `closed_at` ist ein `time.monotonic()`-Wert oder 0/None (nie ein Dialog
    geschlossen); die Grenze ist offen.
    """
    if not closed_at:
        return False
    return 0 <= (now - closed_at) < window


def _should_show_delete_button(is_macos, has_entry, has_reservation,
                               has_vacation=False, has_sick=False):
    """macOS-only Lösch-Button (✕) in der Tageszelle: nur auf macOS und nur,
    wenn der Tag löschbare Einheiten hat — Ist-Zeit, aktive Reservierung ODER
    Urlaub oder Krankheit."""
    return is_macos and (has_entry or has_reservation or has_vacation
                         or has_sick)


# Textzeilen in FONT, aus denen das Raster der Monatsansicht besteht: sechs Wochen mit je
# `grid_renderer.PROBE_HEIGHT` Zeilen (ein Test hält beides zusammen).
CALENDAR_TEXT_LINES = 24


class LineHeights(NamedTuple):
    """Zeilenhöhen (Pixel) der Schriften, die die Höhe des Hauptfensters bestimmen, bei
    einem Skalierungsfaktor; `button_pad` ist der senkrechte Innenabstand der Fußzeilen-Knöpfe."""
    text: int
    bold: int
    header: int
    footer: int
    button_pad: int


def _scaling_height(lines: LineHeights) -> int:
    """Der Teil der Fensterhöhe (Monatsansicht), der mit der Skalierung wächst: Wochen,
    Wochentagszeile, Kopf- und Fußzeile. Folgt dem Aufbau in `ui._build_header`/
    `_build_footer` und `grid_renderer`; wer dort eine Zeile ergänzt, ergänzt sie hier."""
    return (CALENDAR_TEXT_LINES * lines.text
            + lines.bold
            + max(lines.header, lines.bold)
            + max(lines.footer, lines.text + 2 * lines.button_pad))


def scaled_window_height(month_height: int, current: LineHeights, new: LineHeights) -> int:
    """Höhe des Hauptfensters in der Monatsansicht nach einem Wechsel der Skalierung.

    Nicht proportional: Punktgrößen runden (#668). Der Rest der Höhe (Abstände, Ränder,
    ein sichtbarer Banner) gilt als unverändert."""
    return month_height + _scaling_height(new) - _scaling_height(current)


def scaled_window_fits(needed_height: int, workarea_height: int) -> bool:
    """Passt das Hauptfenster auf den Bildschirm? Ohne belastbare Eingaben `True`: eine
    Warnung ins Blaue erschiene bei jedem Speichern und wäre bald weggeklickt."""
    if needed_height <= 0 or workarea_height <= 0:
        return True
    return needed_height <= workarea_height


def center_dialog_on_parent(dialog, parent):
    """Position a Toplevel dialog over its parent's screen rect.

    Tk-Default platziert Toplevels auf dem Primärmonitor — bei Multi-Monitor-
    Setups öffnet sich der Dialog daher nicht beim Parent. Ist der Dialog
    größer als der Parent (z.B. Settings-Modal über kleinem App-Fenster), wird
    statt zentriert auf Parent-Top-Left ausgerichtet, sonst rutscht die
    Titlebar oberhalb des Monitorrands. Danach wird die Position an die
    Arbeitsfläche **des Parent-Monitors** geklammert (siehe `workarea_for`).

    `parent` darf ein beliebiges Widget sein (etwa ein Reiter-Frame); gebunden
    und zentriert wird am zugehörigen Toplevel — `transient` und `wm_maxsize`
    kennen nur Fenster (Xveyn#295).

    Muss gerufen werden, nachdem alle Widgets erstellt sind, damit
    winfo_reqwidth/reqheight die finale Größe liefern.

    transient() bindet den Dialog an den Parent (Z-Order über Parent, Icon,
    gemeinsames Minimieren). ABER: Ist der Parent gerade `withdraw()`n (Tray-
    Modus — Dialog kommt aus einer Tray-Quick-Action), zeigt der Window-Manager
    ein transientes Fenster zu einem versteckten Master NICHT sauber an: es
    erscheint unfokussiert hinter anderen Fenstern und die Dark-Titelleiste
    wird nicht gerendert. Daher transient nur bei sichtbarem Parent setzen; ist
    er versteckt, bleibt der Dialog ein eigenständiges Top-Level und wird unten
    selbst in den Vordergrund geholt und fokussiert.
    """
    parent = parent.winfo_toplevel()
    parent_viewable = bool(parent.winfo_viewable())
    if parent_viewable:
        dialog.transient(parent)
    dialog.update_idletasks()
    w = dialog.winfo_reqwidth()
    h = dialog.winfo_reqheight()
    px = parent.winfo_rootx()
    py = parent.winfo_rooty()
    pw = parent.winfo_width()
    ph = parent.winfo_height()
    wa_left, wa_top, wa_right, wa_bottom = workarea_for(parent)
    if parent_viewable:
        x = px + max(0, (pw - w) // 2)
        y = py + max(0, (ph - h) // 2)
        # max(wa_*, wa_*_far - *) sorgt dafür, dass bei einem Dialog größer als
        # der Bildschirm der obere/linke Rand sichtbar bleibt.
        x = max(wa_left, min(x, max(wa_left, wa_right - w)))
        y = max(wa_top, min(y, max(wa_top, wa_bottom - h)))
    else:
        # Hauptfenster versteckt (Tray-Quick-Action): an der letzten Parent-
        # Position zu zentrieren wirkt zufällig. Stattdessen auf der Arbeits-
        # fläche des (zuletzt genutzten) Monitors mittig setzen.
        x = wa_left + max(0, (wa_right - wa_left - w) // 2)
        y = wa_top + max(0, (wa_bottom - wa_top - h) // 2)
    dialog.geometry(f"+{x}+{y}")

    # Jetzt — und keinen Moment früher — sichtbar machen. `transient()` oben
    # war der letzte Tk-Call, der das Win32-Fenster neu erzeugt; erst danach
    # steht der Handle fest, auf dem die dunkle Titelleiste gesetzt werden
    # kann (Xveyn#34, Begründung in `chrome.create_dialog`). Der Aufruf läuft
    # über ein Attribut statt über einen Import: `geometry` liegt in der
    # Theme-Schichtung vor `chrome`.
    #
    # Einmalig: ein zweiter Zentrier-Aufruf (z.B. nach einer Größenänderung)
    # darf nicht erneut greifen — `grab_set` auf einem bereits modalen Dialog
    # wäre wirkungslos, `focus_set` risse aber den Fokus aus einem Eingabefeld.
    reveal = getattr(dialog, "_zeit_reveal", None)
    if reveal is not None:
        dialog._zeit_reveal = None
        reveal()

    if not parent_viewable:
        # Ohne transient-Bindung muss der Dialog selbst nach vorn — sonst
        # öffnet er bei verstecktem Hauptfenster unfokussiert im Hintergrund.
        dialog.lift()
        dialog.focus_force()

    # Stray-Klick-Guard (#44): Schließt dieser Dialog, während das Hauptfenster
    # sichtbar dahinter liegt, kann der Schließ-Klick auf eine Kalenderzelle
    # durchschlagen. Beim Zerstören den Schließzeitpunkt aufs Toplevel stempeln;
    # die Klick-Handler in ui.py ignorieren Klicks im Guard-Fenster. Nur bei
    # sichtbarem Parent (im Tray-/withdrawn-Zustand gibt es keinen Durchschlag).
    def _stamp_close(event, _dialog=dialog, _parent=parent):
        if str(event.widget) != str(_dialog):
            return  # Destroy eines Kind-Widgets, nicht des Dialogs selbst.
        try:
            if _parent.winfo_viewable():
                _parent.winfo_toplevel()._dialog_closed_at = time.monotonic()
        except tk.TclError:
            pass  # Parent bereits zerstört (App-Teardown) — irrelevant.

    dialog.bind("<Destroy>", _stamp_close, add="+")
