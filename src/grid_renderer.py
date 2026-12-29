"""Kalender-/Grid-Rendering der App (Monats-/Wochenansicht, Zelltypen,
Double-Buffer). Eigenständig herausgelöst aus dem App-God-Object (#49).

Tk-nutzend, aber kein src.ui-Import. Datum/View ist NICHT Renderer-Eigentum:
es kommt per refresh(...)/measure_max_width(...)-Parametern; App bleibt die
Quelle (von _navigate/_set_view mutiert)."""

import calendar
import datetime
import platform
import tkinter as tk
import tkinter.font as tkfont

from src.time_utils import (
    DAYS_DE, MONTHS_DE,
    calculate_hours, format_hours_colon, format_iso_date, format_minutes_hm,
    get_week_dates, get_week_label, hours_to_minutes, week_spans_months,
)
from src import send_reminder, slot_notes
from src.holidays_de import get_holidays
from src.slot_order import normalize_mode, sorted_slots
from src.tooltip import attach_tooltip
from src import sick_view
from src.vacations import period_for_day
from src.theme import (
    BG, CELL_BG, WEEKEND_BG, ACCENT, TEXT, TEXT_MUTED,
    ENTRY_BG, WEEKEND_ENTRY_BG, WEEKEND_FG,
    HOLIDAY_BG, HOLIDAY_BG_HOVER, HOLIDAY_ACCENT,
    REMINDER_ACCENT, RESERVATION_ACCENT, TODAY_ACCENT,
    VACATION_BG, VACATION_BG_HOVER, VACATION_ACCENT,
    SICK_BG, SICK_BG_HOVER, SICK_ACCENT,
    CELL_BG_HOVER, WEEKEND_BG_HOVER, ENTRY_BG_HOVER, WEEKEND_ENTRY_BG_HOVER,
    FONT, FONT_BOLD, FONT_TINY, FONT_SMALL, FONT_HEADER, FONT_HEADER_SMALL,
    pin_window_size, px, _should_show_delete_button,
)

# Probe-Label-Geometrie zur Zellgrößen-Messung (aus ui.py übernommen).
# HEIGHT=4: die Eintragszelle trägt drei Textzeilen (Tagnummer, brutto
# start-end, Netto-Stunden) — bei 3 schnitt pack_propagate(False) die
# Stunden-Zeile ab. Die Skalierungswarnung rechnet mit dieser Zeilenzahl
# (`theme/geometry.CALENDAR_TEXT_LINES`).
PROBE_WIDTH_WIDE = 12
PROBE_WIDTH_NARROW = 8
PROBE_HEIGHT = 4


class GridRenderer:
    def __init__(self, root, storage, settings, reservation_store, conflicts_store,
                 on_cell_click, on_cell_right_click, reservations_active,
                 vacation_store=None, sick_store=None):
        self._root = root
        self._storage = storage
        self._settings = settings
        self._reservation_store = reservation_store
        self._conflicts_store = conflicts_store
        self._on_cell_click = on_cell_click            # (date_str) -> None
        self._on_cell_right_click = on_cell_right_click  # (date_str) -> None
        self._reservations_active = reservations_active  # () -> bool
        self._vacation_store = vacation_store
        self._sick_store = sick_store
        # Rendering-State:
        self.grid_container = None
        self._grid_frames = []
        self._active_grid_idx = 0
        self._grid_frame = None
        self._day_header = None
        self._day_header_cols = None
        self._header_label = None
        self._footer_label = None
        self._fixed_width = None
        self._view_heights = {}  # (Ansicht, Spalten) → Höhe ohne Banner
        self._suppress_geometry = False
        self._last_refresh_view = None
        self._last_refresh_columns = None
        self._last_footer_wide = None
        # Transienter Datum/View-Stand (von refresh gesetzt; Defaults nur
        # Platzhalter, refresh() überschreibt sie vor jedem Render).
        self._view_mode = "month"
        self._year = 0
        self._month = 0
        self._iso_year = 0
        self._current_week = 0

    def build_grid(self, parent):
        # Double-Buffer: zwei dauerhafte Frames im selben Grid-Slot. Refresh
        # baut in den inaktiven (versteckt unter dem aktiven), dann lift()
        # tauscht atomar.
        self.grid_container = tk.Frame(parent, bg=BG)
        self.grid_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.grid_container.rowconfigure(1, weight=1)
        self.grid_container.columnconfigure(0, weight=1)
        # Wochentags-Kopfzeile (Mo … So) FEST über beiden Puffern, nicht in
        # ihnen (#150): sie wird nur neu gebaut, wenn sich die Spaltenzahl
        # ändert. Lag sie im Puffer, entstand sie bei jedem Blättern neu und
        # sprang unter X11 kurz seitwärts, bis das Layout des frisch gehobenen
        # Puffers stand. Kopf und Zellen liegen trotzdem exakt übereinander:
        # beide Grids teilen die Breite gleichmäßig (`uniform="day"`).
        self._day_header = tk.Frame(self.grid_container, bg=BG)
        self._day_header.grid(row=0, column=0, sticky="ew")
        self._day_header_cols = None
        self._grid_frames = []
        for _ in range(2):
            f = tk.Frame(self.grid_container, bg=BG)
            f.grid(row=1, column=0, sticky="nsew")
            for col in range(7):
                f.columnconfigure(col, weight=1, uniform="day")
            self._grid_frames.append(f)
        self._grid_frames[0].lift()
        self._active_grid_idx = 0
        self._grid_frame = self._grid_frames[0]

    def attach_labels(self, header_label, footer_label):
        self._header_label = header_label
        self._footer_label = footer_label

    def refresh(self, view_mode: str, year: int, month: int,
                iso_year: int, current_week: int):
        self._view_mode = view_mode
        self._year = year
        self._month = month
        self._iso_year = iso_year
        self._current_week = current_week
        if self._view_mode == "month":
            # FONT_HEADER (16pt) + width=16 — längste Variante "September 2026".
            font, width = FONT_HEADER, 16
            self._header_label.config(
                text=f"{MONTHS_DE[self._month]} {self._year}", font=font, width=width,
            )
            self._refresh_month()
        else:
            # FONT_HEADER_SMALL (12pt) + width=28 — KW-Variante mit Jahreswechsel
            # (längstes Label „KW 53 · 28.12.2020 – 03.01.2021": 296 px auf Linux,
            # Box bei 28 Zeichen ~313 px; bei 24 würde es abgeschnitten).
            font, width = FONT_HEADER_SMALL, 28
            self._header_label.config(
                text=get_week_label(self._iso_year, self._current_week),
                font=font, width=width,
            )
            self._refresh_week()
        current_cols = self._visible_day_count()
        view_changed = self._last_refresh_view != self._view_mode
        cols_changed = self._last_refresh_columns != current_cols
        if view_changed or cols_changed:
            self._last_refresh_view = self._view_mode
            self._last_refresh_columns = current_cols
            # Inactive-Frame komplett ersetzen umgeht Tks reqheight-Cache.
            inactive_idx = 1 - self._active_grid_idx
            self._grid_frames[inactive_idx].destroy()
            new_inactive = tk.Frame(self.grid_container, bg=BG)
            new_inactive.grid(row=1, column=0, sticky="nsew")
            for col in range(7):
                self._configure_day_column(new_inactive, col, col < current_cols)
            self._grid_frames[inactive_idx] = new_inactive
            self._grid_frames[self._active_grid_idx].lift()

        # Footer-Reservierung (s. _update_footer) wechselt die Breite, wenn der
        # Stundenlohn zur Laufzeit gesetzt/entfernt wird — dann muss die fixe
        # Fensterbreite nachziehen, auch ohne Spalten-/View-Wechsel, sonst würde
        # die breitere Lohn-Variante unter dem fixen Fenster abgeschnitten.
        footer_wide = (self._settings.get("hourly_rate") or 0) > 0
        if view_changed or cols_changed or self._last_footer_wide != footer_wide:
            self._last_footer_wide = footer_wide
            self.repin_geometry()

    def repin_geometry(self):
        """Pinnt Fensterbreite (>= gemessenes Maximum) und -höhe (aktuelle
        reqheight) neu auf die fixe Geometrie.

        Aufrufer: der View-/Spalten-Wechsel in refresh() **und** das Ein-/
        Ausblenden des Update-Banners (UpdateBanner._show/_dismiss über einen
        injizierten Callback) — der ändert die nötige Höhe, ohne dass sich View
        oder Spaltenzahl ändern, würde also sonst nicht nachgeführt und liefe
        unter dem fixen Fenster über (#92). Das Fenster bleibt
        resizable(False, False); gewachsen/geschrumpft wird nur kontrolliert
        hier. Während der Vorab-Messung (measure_max_width) unterdrückt
        _suppress_geometry den Resize.

        Die Breite **ratcht**: _fixed_width wächst mit der breitesten je
        angeforderten reqwidth mit, schrumpft aber nie wieder. Grund: der Footer
        ist ohne Stundenlohn schmal (width=20) und mit Lohn breit (width=42,
        s. _update_footer). Startet die App ohne Lohn, pinnt measure_max_width
        die schmale Breite; trägt der Nutzer später einen Lohn ein, wächst das
        Fenster hier einmalig auf die breite Variante. Ohne Ratchet würde es beim
        Entfernen des Lohns wieder zurückschrumpfen und bei jedem Lohn-Ein/Aus
        zwischen schmal und breit springen. Die Höhe ratcht bewusst NICHT (das
        Update-Banner braucht sie in beide Richtungen).

        Gepinnt wird über `theme.pin_window_size` (minsize/maxsize), nie über
        `geometry("BxH")`: das schickt eine Position mit, und unter KWin spränge das
        Fenster um eine Titelleiste (#666, Begründung dort)."""
        self._root.update_idletasks()
        if not self._suppress_geometry:
            width = max(self._fixed_width or 0, self._root.winfo_reqwidth())
            self._fixed_width = width
            pin_window_size(self._root, width, self._root.winfo_reqheight())

    def measure_max_width(self, view_mode: str, year: int, month: int,
                          iso_year: int, current_week: int):
        """Pre-warm: rendert alle 4 (view × show_weekend)-Kombinationen einmal
        in den versteckten Backbuffer und merkt die maximale reqwidth
        (self._fixed_width) und die Höhe je Ansicht (`month_height`). show_weekend wird über settings.override_in_memory
        temporär verstellt (kein Disk-Save, danach wiederhergestellt);
        _suppress_geometry verhindert den Resize während der Messung. Läuft vor
        mainloop()."""
        max_w = 0
        self._suppress_geometry = True
        try:
            for view in ("month", "week"):
                for weekend in (True, False):
                    with self._settings.override_in_memory("show_weekend", weekend):
                        self._last_refresh_view = None
                        self._last_refresh_columns = None
                        self.refresh(view, year, month, iso_year, current_week)
                        self._root.update_idletasks()
                        self._view_heights[(view, self._visible_day_count())] = (
                            self._root.winfo_reqheight())
                        w = self._root.winfo_reqwidth()
                        if w > max_w:
                            max_w = w
        finally:
            self._suppress_geometry = False
            self._last_refresh_view = None
            self._last_refresh_columns = None
        self._fixed_width = max_w
        return max_w

    def month_height(self):
        """Höhe des Fensters in der Monatsansicht, auch wenn gerade die Woche offen ist
        (sie ist viel niedriger, #668); 0 vor `measure_max_width`. Ein seither
        eingeblendeter Banner zählt mit."""
        if not self._view_heights:
            return 0
        extra = self._root.winfo_reqheight() - self._measured_height(self._view_mode)
        return self._measured_height("month") + extra

    def _measured_height(self, view):
        """Gemerkte Höhe bei der sichtbaren Spaltenzahl; war beim Start `workweek_only`
        an, sind nur fünf Spalten gemessen, dann gilt dieser Wert."""
        heights = self._view_heights
        return (heights.get((view, self._visible_day_count()))
                or max(h for (v, _cols), h in heights.items() if v == view))

    def _visible_day_count(self):
        """Sichtbare Wochentag-Spalten (5 bei show_weekend=False, sonst 7).

        `workweek_only` überstimmt `show_weekend`: im Nur-Werktage-Modus sind
        Sa/So immer aus (die Checkbox im App-Tab ist dann deaktiviert).

        Wird von _ensure_day_header und den Refresh-Pfaden als einzige
        Quelle der Wahrheit konsultiert.
        """
        if self._settings.get("workweek_only"):
            return 5
        return 7 if self._settings.get("show_weekend") else 5

    def _wide_cells(self):
        """Breite Zellen, sobald nur 5 Spalten sichtbar sind (5 Spalten = mehr
        Horizontalplatz je Spalte). Aus _visible_day_count abgeleitet, damit
        workweek_only mitzieht — nicht show_weekend erneut lesen.
        """
        return self._visible_day_count() == 5

    @staticmethod
    def _configure_day_column(frame, col, visible):
        """Sichtbare Tagesspalten teilen sich die Breite gleichmäßig
        (`uniform`), ausgeblendete (Sa/So ohne Wochenende) bekommen nichts ab.
        Gilt für die Kopfzeile und beide Puffer gleich — nur so stehen Mo … So
        exakt über ihren Zellen, obwohl sie in getrennten Grids liegen."""
        if visible:
            frame.columnconfigure(col, weight=1, uniform="day")
        else:
            frame.columnconfigure(col, weight=0, uniform="")

    def _ensure_day_header(self):
        """Baut die feste Wochentags-Kopfzeile — nur wenn sich die Spaltenzahl
        geändert hat (Wochenende ein/aus). Beim Blättern bleibt sie unberührt,
        s. build_grid (#150)."""
        n = self._visible_day_count()
        if self._day_header_cols == n:
            return
        self._day_header_cols = n
        for child in list(self._day_header.winfo_children()):
            child.destroy()
        for col in range(7):
            self._configure_day_column(self._day_header, col, col < n)
        for col, day_name in enumerate(DAYS_DE[:n]):
            fg = TEXT_MUTED if col < 5 else WEEKEND_FG
            tk.Label(
                self._day_header, text=day_name, font=FONT_BOLD, bg=BG, fg=fg,
            ).grid(row=0, column=col, sticky="nsew", padx=2, pady=2)

    def _slot_order(self):
        """Der eingestellte Modus der Slot-Reihenfolge (#520)."""
        return normalize_mode(self._settings.get("slot_order_mode"))

    def _build_entry_cell(self, parent, date_str, day_text, entry, is_weekend, pad,
                          cell_size=None, time_font=FONT_TINY, bg=None, hover_bg=None):
        # bg/hover_bg übersteuern die Wochenend-Ableitung: ein Tag mit
        # Ist-Zeit UND Urlaub behält Zeit- und Stundenzeile, wechselt aber den
        # Untergrund. Neu entstehen kann dieser Zustand nicht mehr (Urlaub und
        # Arbeitszeit schließen sich am selben Tag aus, s. CLAUDE.md); der
        # Zweig deckt Alt-Daten ab, die ihn schon tragen. Ohne Übersteuerung
        # verhält sich die Zelle exakt wie bisher.
        if bg is None:
            bg = WEEKEND_ENTRY_BG if is_weekend else ENTRY_BG
        if hover_bg is None:
            hover_bg = WEEKEND_ENTRY_BG_HOVER if is_weekend else ENTRY_BG_HOVER
        cell = tk.Frame(
            parent, bg=bg, relief=tk.SOLID,
            highlightbackground=ACCENT, highlightthickness=1, cursor="hand2",
        )
        if cell_size is not None:
            # Pixel-fixiert wie die Feiertagszelle — sonst weitet die Zeit-Zeile
            # ("HH:MM-HH:MM" in FONT_SMALL) die Spalte auf und der Header-Reflow
            # lässt den Monatsnamen flackern, sobald Einträge dazukommen.
            cell.config(width=cell_size[0], height=cell_size[1])
            cell.pack_propagate(False)
        day_lbl = tk.Label(
            cell, text=day_text, font=FONT,
            bg=bg, fg=TEXT, cursor="hand2",
        )
        day_lbl.pack(pady=(pad, 0))
        # time_font default FONT_TINY (7pt) damit "HH:MM-HH:MM" in die
        # pixel-fixierte Standardzelle (width=8 in FONT) reinpasst. Wenn der
        # Caller eine breitere Zelle nutzt (z.B. bei ausgeblendeten Wochenenden
        # mit width=11), kann eine größere Schrift übergeben werden.
        slots = entry.get("slots", [])
        time_text = GridRenderer._cell_time_text(slots, self._slot_order())
        time_lbl = tk.Label(
            cell, text=time_text,
            font=time_font, bg=bg, fg=TEXT_MUTED, cursor="hand2",
        )
        time_lbl.pack()
        self._fit_time_line(cell, time_lbl, time_text,
                            GridRenderer._cell_time_short(slots, self._slot_order()))
        # Netto-Stunden unter der Brutto-Zeit: macht den Footer nachrechenbar.
        # Gleiche Schrift wie die Zeit-Zeile, aber kräftigeres fg — die Stunden
        # sind die Zahl, um die es geht, start-end ist der Beleg dazu.
        hours_lbl = tk.Label(
            cell, text=self._fmt_cell_hours(entry),
            font=time_font, bg=bg, fg=TEXT, cursor="hand2",
        )
        hours_lbl.pack(pady=(0, pad))
        labels = (day_lbl, time_lbl, hours_lbl)
        for w in (cell, *labels):
            w.bind("<Button-1>", lambda e, d=date_str: self._on_cell_click(d))
            w.bind("<Button-3>", lambda e, d=date_str: self._on_cell_right_click(d))
            w.bind("<Enter>", lambda e, c=cell, ls=labels, hb=hover_bg: self._hover(c, hb, *ls))
            w.bind("<Leave>", lambda e, c=cell, ls=labels, ob=bg: self._hover(c, ob, *ls))
        return cell

    def _build_vacation_cell(self, parent, date_str, day_text, minutes, pad,
                             cell_size, time_font=FONT_TINY):
        """Urlaubstag ohne erfasste Ist-Zeit: Tagnummer, „Urlaub" und die
        Stundenzeile nur, wenn der Tag Minuten trägt und `vacation_show_hours`
        gesetzt ist. Wochenend- und Feiertags-Tage einer Periode stehen mit
        0 Minuten im Store — sie werden eingefärbt (der Zeitraum bleibt als
        Block sichtbar), zeigen aber keine Dauer.

        Stundenformat H:MM wie in _fmt_cell_hours — dort ist begründet, warum
        die Zelle NICHT `format_minutes_hm` spricht: zwei Notationen fürs
        selbe im selben Fenster lasen sich widersprüchlich, und „7 h 30 min"
        sind 10 Zeichen in einer auf 8 fixierten Zelle. Der Tooltip darf
        `format_minutes_hm` behalten — dort ist Platz.
        """
        bg, hover_bg = VACATION_BG, VACATION_BG_HOVER
        cell = tk.Frame(
            parent, bg=bg, relief=tk.SOLID,
            highlightbackground=VACATION_ACCENT, highlightthickness=1,
            cursor="hand2",
        )
        if cell_size is not None:
            cell.config(width=cell_size[0], height=cell_size[1])
            cell.pack_propagate(False)
        day_lbl = tk.Label(cell, text=day_text, font=FONT, bg=bg, fg=TEXT,
                           cursor="hand2")
        day_lbl.pack(pady=(pad, 0))
        name_lbl = tk.Label(cell, text="Urlaub", font=time_font, bg=bg,
                            fg=VACATION_ACCENT, cursor="hand2")
        name_lbl.pack()
        # Die Stundenzeile ist abschaltbar (`vacation_show_hours`, Schalter im
        # Dialog „Urlaub verwalten"). Abgeschaltet bleibt das Label leer
        # stehen, statt zu entfallen: die Zelle behält damit ihre drei Zeilen
        # und ihre Höhe — dieselbe Bauform wie beim 0-Minuten-Tag, sonst
        # sprängen Urlaubs- und Arbeitstage im selben Raster verschieden hoch.
        show_hours = self._settings.get("vacation_show_hours")
        hours_lbl = tk.Label(
            cell,
            text=(f"{format_hours_colon(minutes / 60)} h"
                  if minutes and show_hours else ""),
            font=time_font, bg=bg, fg=TEXT, cursor="hand2")
        hours_lbl.pack(pady=(0, pad))
        labels = (day_lbl, name_lbl, hours_lbl)
        for w in (cell, *labels):
            w.bind("<Button-1>", lambda e, d=date_str: self._on_cell_click(d))
            w.bind("<Button-3>", lambda e, d=date_str: self._on_cell_right_click(d))
            w.bind("<Enter>", lambda e, c=cell, ls=labels, hb=hover_bg: self._hover(c, hb, *ls))
            w.bind("<Leave>", lambda e, c=cell, ls=labels, ob=bg: self._hover(c, ob, *ls))
        return cell

    def _build_sick_cell(self, parent, date_str, day_text, minutes, pad,
                         cell_size, time_font=FONT_TINY):
        """Krankheitstag ohne erfasste Ist-Zeit: Tagnummer, „krank“ und eine
        Stundenzeile (H:MM wie bei Urlaub), wenn der Tag Minuten trägt. Die
        Zelle behält ihre drei Zeilen auch bei 0 Minuten, damit das Raster
        gleich hoch bleibt."""
        bg, hover_bg = SICK_BG, SICK_BG_HOVER
        cell = tk.Frame(
            parent, bg=bg, relief=tk.SOLID,
            highlightbackground=SICK_ACCENT, highlightthickness=1,
            cursor="hand2",
        )
        if cell_size is not None:
            cell.config(width=cell_size[0], height=cell_size[1])
            cell.pack_propagate(False)
        day_lbl = tk.Label(cell, text=day_text, font=FONT, bg=bg, fg=TEXT,
                           cursor="hand2")
        day_lbl.pack(pady=(pad, 0))
        name_lbl = tk.Label(cell, text="krank", font=time_font, bg=bg,
                            fg=SICK_ACCENT, cursor="hand2")
        name_lbl.pack()
        hours_lbl = tk.Label(
            cell,
            text=(f"{format_hours_colon(minutes / 60)} h"
                  if minutes else ""),
            font=time_font, bg=bg, fg=TEXT, cursor="hand2")
        hours_lbl.pack(pady=(0, pad))
        labels = (day_lbl, name_lbl, hours_lbl)
        for w in (cell, *labels):
            w.bind("<Button-1>", lambda e, d=date_str: self._on_cell_click(d))
            w.bind("<Button-3>", lambda e, d=date_str: self._on_cell_right_click(d))
            w.bind("<Enter>", lambda e, c=cell, ls=labels, hb=hover_bg: self._hover(c, hb, *ls))
            w.bind("<Leave>", lambda e, c=cell, ls=labels, ob=bg: self._hover(c, ob, *ls))
        return cell

    @staticmethod
    def _fmt_slot_line(slot, with_pause=False):
        """Eine Tooltip-Zeile für einen Slot: 'HH:MM-HH:MM  Kategorie · Notiz'
        (leere Teile entfallen, die Notiz ist gekürzt), mit `with_pause`
        (nur Reservierungen) bei Pause > 0 zusätzlich '  · N min Pause'."""
        label = slot_notes.label(slot.get("kategorie", ""),
                                 slot_notes.shorten(slot_notes.clean_note(slot.get("notiz", ""))))
        kat = f"  {label}" if label else ""
        pause = (slot.get("pause", 0) or 0) if with_pause else 0
        pz = f"  \u00b7 {pause} min Pause" if pause > 0 else ""
        return f"{GridRenderer._fmt_slot_time(slot)}{kat}{pz}"

    @staticmethod
    def _cell_time_text(slots, slot_order="chrono"):
        """Zeitzeile der Zelle: der erste Slot der Reihenfolge, bei mehreren `+N`."""
        if not slots:
            return ""
        text = GridRenderer._fmt_slot_time(sorted_slots(slots, slot_order)[0])
        if len(slots) > 1:
            text += f"  +{len(slots) - 1}"
        return text

    @staticmethod
    def _fit_time_line(cell, label, full, short):
        """Zeigt in `label` die volle Zeitzeile, solange sie in die Zelle passt,
        sonst die Kurzform. Die Zelle wächst mit dem Fenster (`sticky="nsew"`),
        ihre Breite steht also erst nach dem Layout fest. Ohne Stundenlohn ist
        das Fenster schmaler, und „08:00-09:00  +2" passt dann nicht hinein."""
        if full == short:
            return
        measure = tkfont.nametofont(label.cget("font")).measure
        # Abgeschnitten wird nur der Text selbst; der Innenabstand des Labels hat
        # die Farbe der Zelle. Abzuziehen sind also nur der Rahmen der Zelle und
        # ein Pixel Luft je Seite.
        overhead = 2 * int(cell.cget("highlightthickness")) + 2

        def fit(event):
            text = GridRenderer._fit_cell_text(full, short, measure, event.width - overhead)
            if label.cget("text") != text:
                label.config(text=text)

        cell.bind("<Configure>", fit, add="+")

    @staticmethod
    def _cell_time_short(slots, slot_order="chrono"):
        """Kurzform der Zeitzeile für zu schmale Zellen: nur der Beginn des
        ersten Slots, bei mehreren `+N`. Alle Slots stehen im Tooltip."""
        if not slots:
            return ""
        text = sorted_slots(slots, slot_order)[0].get("start") or "?"
        if len(slots) > 1:
            text += f"  +{len(slots) - 1}"
        return text

    @staticmethod
    def _fit_cell_text(full, short, measure, available):
        """Die volle Zeitzeile, wenn sie in `available` Pixel passt, sonst die
        Kurzform. `measure` misst einen Text in Pixeln (die Schrift der Zeile)."""
        return full if measure(full) <= available else short

    @staticmethod
    def _fmt_slot_time(slot):
        """'HH:MM-HH:MM'. Die Lese-Grenze (`sanitize_slot`) liefert für eine kaputte Zeit
        `None`; das soll nicht als 'None-None' in der Zelle stehen."""
        return f"{slot.get('start') or '?'}-{slot.get('end') or '?'}"

    @staticmethod
    def _holiday_in_combined_tip(entry, reservation, vacation, has_conflict):
        """Trägt der kombinierte Tooltip den Feiertagsnamen? Genau dann, wenn
        es ihn ohnehin gibt — bei Eintrag, Reservierung, Urlaub oder Konflikt.
        Sonst hängt die Feiertagszelle ihren eigenen an (`name_tooltip`).

        Beide Stellen leiten das hieraus ab, damit nie zwei `attach_tooltip`
        an derselben Zelle landen (Xveyn#177: Feiertag mit Konflikt bekam
        beide). Reine Funktion, Tk-frei."""
        return bool(entry or reservation is not None or vacation is not None
                    or has_conflict)

    @staticmethod
    def _reminder_for(settings, reservation):
        """`(Ende, Minuten)` der Sende-Erinnerung dieser Reservierung, wenn sie im Kalender
        erscheinen soll (#340), sonst `None`. Nur bei aktiver Funktion — `send_reminder_enabled`
        und die Kopplung an Reservierungen, wie `entry_dialog.reminder_block_visible`: sonst
        deutete der Punkt auf eine Erinnerung, die nie auslöst."""
        if reservation is None:
            return None
        if not (settings.get("send_reminder_enabled")
                and settings.get("send_reminder_reservations_enabled")):
            return None
        return send_reminder.marked_slot(reservation.get("slots", []))

    @staticmethod
    def _build_tooltip_text(entry, reservation, holiday_name, has_conflict=False,
                            vacation=None, vacation_minutes=0, reminder=None,
                            slot_order="chrono"):
        """Baut den kombinierten Hover-Tooltip aus den vorhandenen Einheiten.

        Reine Funktion (Tk-frei, testbar): entscheidet, WELCHE Blöcke der
        Tooltip enthält und in welcher Reihenfolge. Gibt "" zurück, wenn nichts
        anzuzeigen ist.

        vacation: die Urlaubsperiode dieses Tages (mit `name`/`from`/`to`) oder
        None; vacation_minutes die Minuten DIESES Tages — Wochenend- und
        Feiertags-Tage einer Periode tragen 0 und zeigen dann keine Dauer.
        Der Periodenname steht bewusst nur hier und im Verwaltungs-Dialog:
        im Bericht heißt es schlicht „Urlaub".

        holiday_name: Feiertagsname, falls der Tag ein Feiertag ist, sonst None.
        Er kommt in den kombinierten Tooltip, sobald es den ohnehin gibt
        (`_holiday_in_combined_tip`: Eintrag, Reservierung, Urlaub oder
        Konflikt) — dann hängt die Feiertagszelle keinen eigenen an.

        has_conflict: der Konflikt-Hinweis wird in DENSELBEN Tooltip gefaltet
        (Audit M11) — ein zweiter attach_tooltip am selben Widget verletzte den
        'genau EIN Tooltip pro Zelle'-Invariant.

        reminder: `(Ende, Minuten)` der Sende-Erinnerung an der Reservierung (#340, aus
        `_reminder_for`); die Zeile steht im Reservierungs-Block, ohne Reservierung entfällt sie.
        """
        parts = []
        if entry and entry.get("slots"):
            parts.append(
                "Arbeitszeit:\n"
                + "\n".join(
                    GridRenderer._fmt_slot_line(s)
                    for s in sorted_slots(entry["slots"], slot_order)))
        if reservation is not None:
            lines = [GridRenderer._fmt_slot_line(s, with_pause=True)
                     for s in sorted_slots(reservation.get("slots", []), slot_order)]
            if reminder is not None:
                lines.append(send_reminder.reminder_tooltip_line(*reminder))
            parts.append("Reservierung:\n" + "\n".join(lines))
        if vacation is not None:
            span = (f"{format_iso_date(vacation.get('from'))} – "
                    f"{format_iso_date(vacation.get('to'))}")
            if vacation_minutes:
                span += f"  ·  {format_minutes_hm(vacation_minutes)}"
            parts.append(f"Urlaub: {vacation.get('name', '')}\n{span}")
        if holiday_name and GridRenderer._holiday_in_combined_tip(
                entry, reservation, vacation, has_conflict):
            parts.append(f"Feiertag: {holiday_name}")
        if has_conflict:
            parts.append("Konflikt — bitte auflösen")
        return "\n".join(parts)

    def _add_reservation_marker(self, cell):
        """Runder violetter Eck-Punkt auf einer Ist-Zeitzelle, die zusätzlich
        eine Reservierung hat. Ein Canvas-Oval statt eines Text-Bullets — „•"
        rendert je nach Font als kaum sichtbarer Fleck; das Oval gibt einen
        sauber gerundeten, größenkontrollierten Punkt. place() überlagert die
        gepackten Kind-Widgets. Der Marker wird als cell._reservation_marker
        getaggt, damit _hover seinen Hintergrund beim Hover mitfärbt.

        Größe und Offsets laufen durch `px()` (UI-Skalierung): die Zelle
        wächst mit der Schrift, ein fester Punkt würde darin winzig. `px()`
        wird hier ausgewertet, nicht als Konstante — `init_fonts` läuft erst
        nach der Root-Erzeugung."""
        box, dot = px(12), px(7)
        marker = tk.Canvas(
            cell, width=box, height=box, bg=cell.cget("bg"),
            highlightthickness=0, cursor="hand2",
        )
        inset = (box - dot) // 2
        marker.create_oval(
            inset, inset, inset + dot, inset + dot,
            fill=RESERVATION_ACCENT, outline="",
        )
        marker.place(relx=1.0, x=-px(3), y=px(3), anchor="ne")
        cell._reservation_marker = marker

    def _add_reminder_marker(self, cell):
        """Bernsteinfarbener Eck-Punkt links neben dem violetten: an diesem Tag hängt die
        Sende-Erinnerung an einer Reservierung (#340). Gleiche Technik wie
        `_add_reservation_marker` (Canvas-Oval, `place()`, `px()` zur Laufzeit); getaggt als
        `cell._reminder_marker`, damit `_hover` ihn mitfärbt. Oben links bleibt das macOS-✕ frei."""
        box, dot = px(12), px(7)
        marker = tk.Canvas(
            cell, width=box, height=box, bg=cell.cget("bg"),
            highlightthickness=0, cursor="hand2",
        )
        inset = (box - dot) // 2
        marker.create_oval(
            inset, inset, inset + dot, inset + dot,
            fill=REMINDER_ACCENT, outline="",
        )
        marker.place(relx=1.0, x=-(px(3) + box), y=px(3), anchor="ne")
        cell._reminder_marker = marker

    def _add_delete_button(self, cell, date_str):
        """macOS-only: kleines ✕ oben links, das den Lösch-Pfad auslöst.

        <Button-3> ist auf macOS unzuverlässig (Sekundärklick je nach Tk-Version
        <Button-2>/Control-Klick); dieser Button gibt dort einen verlässlichen
        Lösch-Auslöser, ohne den Linksklick-Dialog mit Lösch-Buttons zu belasten.
        Klick ruft denselben _on_cell_right_click-Pfad wie der Win/Linux-Rechtsklick
        (Ja/Nein bzw. Slot-Auswahl). Getaggt als cell._delete_button, damit
        _hover seinen Hintergrund beim Hover mitfärbt."""
        bg = cell.cget("bg")
        btn = tk.Label(
            cell, text="✕", font=FONT_TINY, bg=bg, fg=TEXT_MUTED, cursor="hand2",
        )
        btn.place(relx=0.0, x=px(3), y=px(2), anchor="nw")
        # "break" stoppt jede Propagation, damit der Klick nicht zusätzlich als
        # Zell-Linksklick (Bearbeiten-Dialog) durchschlägt.
        btn.bind("<Button-1>",
                 lambda e, d=date_str: (self._on_cell_right_click(d), "break")[1])
        # fg-Hover (rot als Lösch-Affordance) steuert der Button selbst; den bg
        # färbt _hover mit der Zelle.
        btn.bind("<Enter>", lambda e: btn.config(fg=ACCENT))
        btn.bind("<Leave>", lambda e: btn.config(fg=TEXT_MUTED))
        cell._delete_button = btn

    def _build_empty_cell(self, parent, date_str, day_text, is_weekend, cell_size):
        bg = WEEKEND_BG if is_weekend else CELL_BG
        hover_bg = WEEKEND_BG_HOVER if is_weekend else CELL_BG_HOVER
        fg = WEEKEND_FG if is_weekend else TEXT
        # Pixel-fixiert auf dieselbe Außengröße wie Entry-/Holiday-Zellen, damit
        # die per sticky="nsew"+weight gestreckten Spalten unabhängig vom Inhalt
        # gleich breit bleiben.
        # Breite OHNE Aufschlag: die reqwidth muss exakt der der gefüllten Zellen
        # entsprechen (die mit width=cell_size[0]+highlightthickness=1 gebaut
        # werden). Tk zählt den 1-px-Highlight-Rand hier NICHT zur reqwidth, also
        # ist deren reqwidth ebenfalls cell_size[0]. Ein früher gesetztes +2
        # machte leere Spalten 2 px breiter als Eintragsspalten — in der
        # Wochenansicht (1 Zelle pro Spalte) verschob das die Spaltenbreiten
        # gegenüber der Monatsansicht (dort mittelt sich der Unterschied über die
        # 6 Zeilen weg). Höhe +2 kompensiert den Rand der gefüllten Zellen
        # vertikal und betrifft die Spaltenbreite nicht.
        cell = tk.Frame(parent, bg=bg, cursor="hand2")
        cell.config(width=cell_size[0], height=cell_size[1] + 2)
        cell.pack_propagate(False)
        day_lbl = tk.Label(
            cell, text=day_text, font=FONT, bg=bg, fg=fg, cursor="hand2",
        )
        day_lbl.pack(expand=True)
        for w in (cell, day_lbl):
            w.bind("<Button-1>", lambda e, d=date_str: self._on_cell_click(d))
            w.bind("<Button-3>", lambda e, d=date_str: self._on_cell_right_click(d))
            w.bind("<Enter>", lambda e, c=cell, dl=day_lbl, hb=hover_bg: self._hover(c, hb, dl))
            w.bind("<Leave>", lambda e, c=cell, dl=day_lbl, ob=bg: self._hover(c, ob, dl))
        return cell

    def _build_day_cell(self, parent, date_str, day_text, day_date, is_weekend,
                        entry, holidays_map, pad,
                        holiday_max_len, cell_size, conflict_dates=None,
                        entry_time_font=FONT_TINY, holiday_name_font=FONT_SMALL,
                        reservation=None, vacation=None, sick=None):
        """Dispatcht auf Sick-, Vacation-, Entry-, Holiday- oder Empty-Zelle.

        vacation: die Urlaubsperiode dieses Tages oder None. Urlaub GEWINNT —
        er färbt die Zelle auch über Feiertag und Wochenende hinweg, damit der
        Zeitraum im Kalender ein durchgehender Block bleibt. Der Feiertagsname
        geht dabei nicht verloren: er wandert in den kombinierten Tooltip.
        Liegt am selben Tag Ist-Zeit vor, wird weiterhin die Eintragszelle
        gebaut — nur mit dem Urlaubs-Untergrund. Neue solche Tage entstehen
        nicht mehr (Urlaub und Arbeitszeit schließen sich aus, s. CLAUDE.md),
        Alt-Daten bleiben so aber lesbar statt unsichtbar.

        reservation: optionales {slots} für den Tag. Eine Reservierung ändert
        den Zelltyp NICHT — sie wird ausschließlich als kleiner violetter
        Eck-Punkt (plus Tooltip) auf die ohnehin gebaute Zelle gelegt.

        sick: der Krankheitsblock dieses Tages oder None. Krankheit gewinnt
        die Zellfarbe über Urlaub, Feiertag und Wochenende; Urlaub und
        Feiertag stehen dann im Tooltip.
        """
        is_holiday = day_date in holidays_map
        # Minuten aus der Periode selbst — sie bringt ihre `days` mit, eine
        # zweite Store-Sicht wäre eine zweite Quelle für dieselbe Zahl.
        vacation_minutes = (
            vacation.get("days", {}).get(date_str, 0) if vacation else 0)
        has_conflict = bool(conflict_dates and date_str in conflict_dates)
        if entry:
            if sick is not None:
                ebg, ehover = SICK_BG, SICK_BG_HOVER
            elif vacation is not None:
                ebg, ehover = VACATION_BG, VACATION_BG_HOVER
            else:
                ebg = ehover = None
            cell = self._build_entry_cell(
                parent, date_str, day_text, entry, is_weekend, pad,
                cell_size=cell_size, time_font=entry_time_font,
                bg=ebg, hover_bg=ehover,
            )
        elif sick is not None:
            cell = self._build_sick_cell(
                parent, date_str, day_text, sick.days.get(date_str, 0), pad,
                cell_size=cell_size, time_font=entry_time_font,
            )
        elif vacation is not None:
            cell = self._build_vacation_cell(
                parent, date_str, day_text, vacation_minutes, pad,
                cell_size=cell_size, time_font=entry_time_font,
            )
        elif is_holiday:
            cell = self._build_holiday_cell(
                parent, day_text=day_text,
                name=holidays_map[day_date], max_name_len=holiday_max_len,
                on_click=lambda d=date_str: self._on_cell_click(d),
                on_right_click=lambda d=date_str: self._on_cell_right_click(d),
                cell_size=cell_size,
                name_font=holiday_name_font,
                # Trägt der kombinierte Tooltip unten den Feiertagsnamen
                # (Reservierung oder Konflikt), bekommt die Zelle keinen
                # eigenen — sonst klebten zwei unabhängige Tooltips am selben
                # Widget (s. attach_tooltip, Xveyn#177).
                name_tooltip=not self._holiday_in_combined_tip(
                    None, reservation, None, has_conflict),
            )
        else:
            cell = self._build_empty_cell(
                parent, date_str, day_text, is_weekend, cell_size,
            )

        # Reservierung ist ein reiner Overlay-Marker (Eck-Punkt) — sie ändert
        # den Zelltyp nicht. Genau EIN attach_tooltip pro Zelle (Mehrfachaufruf
        # erzeugt überlappende Tooltips); deshalb alle relevanten Infos
        # (Arbeitszeit-Slots, Reservierung, Urlaub, Feiertag, Konflikt-Hinweis)
        # in einen kombinierten Tooltip (Textaufbau in _build_tooltip_text). Ein
        # Feiertag OHNE Eintrag/Reservierung/Urlaub/Konflikt zeigt seinen Namen
        # weiterhin als Zelltext (Holiday-Zelle) bzw. eigenen Tooltip
        # (name_tooltip) und kommt hier NICHT rein (_holiday_in_combined_tip).
        reminder = self._reminder_for(self._settings, reservation)
        if reservation is not None:
            self._add_reservation_marker(cell)
        if reminder is not None:
            self._add_reminder_marker(cell)
        holiday_name = holidays_map[day_date] if is_holiday else None
        if sick is not None:
            # Urlaub und Feiertag stehen schon im Krankheits-Text, der Rest
            # (Arbeitszeit, Reservierung, Konflikt) hängt darunter.
            tip_text = sick_view.cell_tooltip(
                date_str, sick,
                vacation_name=vacation.get("name", "") if vacation else None,
                holiday=holiday_name)
            rest = self._build_tooltip_text(
                entry, reservation, None, has_conflict=has_conflict,
                reminder=reminder, slot_order=self._slot_order())
            if rest:
                tip_text += "\n" + rest
        else:
            tip_text = self._build_tooltip_text(
                entry, reservation, holiday_name, has_conflict=has_conflict,
                vacation=vacation, vacation_minutes=vacation_minutes,
                reminder=reminder, slot_order=self._slot_order())
        if tip_text:
            attach_tooltip(cell, tip_text)

        # macOS-only Lösch-Button (✕) oben links, sobald der Tag löschbare
        # Einheiten hat (Ist-Zeit, aktive Reservierung, Urlaub ODER Krankheit,
        # auch an einem 0-Minuten-Tag des Blocks). reservation
        # wird nur bei aktivem Kalender-Sync übergeben (vgl.
        # _add_reservation_marker), daher deckt `reservation is not None` die
        # aktive Reservierung ab.
        if _should_show_delete_button(
            platform.system() == "Darwin", bool(entry), reservation is not None,
            vacation is not None, sick is not None,
        ):
            self._add_delete_button(cell, date_str)

        # Heutigen Tag mit blauem Rahmen hervorheben. Vor dem Konflikt-Block,
        # damit ein Konflikt (orange) auf demselben Tag den Rand gewinnt.
        if day_date == datetime.date.today():
            cell.configure(highlightbackground=TODAY_ACCENT, highlightthickness=2)

        # Der Konflikt-Hinweis steckt bereits im kombinierten Tooltip oben
        # (has_conflict → _build_tooltip_text, Audit M11); hier nur noch der
        # orange Rand als visuelle Markierung, KEIN zweiter attach_tooltip.
        if has_conflict:
            cell.configure(highlightbackground="orange", highlightthickness=2)

        return cell

    def _sick_blocks_by_day(self):
        """`{Tag: Krankheitsblock}`, einmal je Render statt je Zelle."""
        if not self._sick_store:
            return {}
        return {day: block for block in self._sick_store.blocks()
                for day in block.days}

    def _get_inactive_grid(self):
        """Liefert das versteckte Grid-Frame (Double-Buffer-Backbuffer).
        Children, Row- und Column-Config werden zurückgesetzt. Nur sichtbare
        Spalten erhalten weight=1 — ausgeblendete (Sa/So bei show_weekend=False)
        würden sonst den vom Header/Footer geforderten Extra-Platz absorbieren
        und einen Leerraum-Streifen rechts neben Fr produzieren."""
        inactive = self._grid_frames[1 - self._active_grid_idx]
        for child in list(inactive.winfo_children()):
            child.destroy()
        for row in range(8):
            inactive.rowconfigure(row, minsize=0, weight=0)
        n = self._visible_day_count()
        for col in range(7):
            self._configure_day_column(inactive, col, col < n)
        return inactive

    def _activate_grid(self, frame):
        """Hebt das eben gefüllte Backbuffer-Frame nach vorne. Der bisherige
        Front-Buffer bleibt als Backbuffer hinten — keine Destroy-Lücke.

        Vorher `update_idletasks`: das Grid-Layout des gefüllten Puffers wird
        berechnet, solange er noch verdeckt ist. Sonst erschien er unter X11
        für einen Frame im halbfertigen Zustand und rückte erst danach an
        seinen Platz (#150) — dasselbe Prinzip wie bei den Dialogen
        („verborgen aufbauen, dann zeigen")."""
        frame.update_idletasks()
        frame.lift()
        self._active_grid_idx = 1 - self._active_grid_idx
        self._grid_frame = frame

    def _update_footer(self, total_minutes):
        """Footer aus den ANGEZEIGTEN Minuten der Zellen, nicht aus der Summe
        der Dezimalstunden — sonst weicht die Gesamtsumme von der Summe ab,
        die der Nutzer in den Zellen sieht (s. hours_to_minutes)."""
        rate = self._settings.get("hourly_rate") or 0
        total_text = format_minutes_hm(total_minutes)
        # width fixiert die reqwidth des Labels → kein Pack-Reflow, wenn sich die
        # Summe beim Monatswechsel ändert. Die Reservierung hängt am Stundenlohn:
        # mit Lohn deckt width=42 die längste Variante ab
        # ("Gesamt: 999 h 50 min  —  99999.99 € brutto" ≈ 42 Zeichen); ohne Lohn
        # zeigt der Footer nur "Gesamt: X h Y min" (≤ 20 Zeichen), dann genügt
        # width=20 — sonst
        # zöge die leere 40-Zeichen-Reservierung das Fenster unnötig breiter als
        # das Kalender-Grid (der Footer packt fill=X unter der Root und geht so in
        # deren reqwidth ein). refresh() pinnt die Breite neu, wenn der Lohn zur
        # Laufzeit gesetzt/entfernt wird (Wechsel der Reservierungsbreite).
        if rate > 0:
            # Geld aus DEMSELBEN Minutenwert wie die angezeigte Summe —
            # sonst widersprächen sich Stunden- und Euro-Anzeige im selben
            # Footer (Differenz sub-Cent, aber sichtbar inkonsistent).
            brutto = round(total_minutes / 60 * rate, 2)
            self._footer_label.config(
                text=f"Gesamt: {total_text}  —  {brutto:.2f} € brutto",
                width=42,
            )
        else:
            self._footer_label.config(text=f"Gesamt: {total_text}", width=20)

    @staticmethod
    def _display_minutes(entry):
        """Die Minuten, die die Zelle für diesen Tag ANZEIGT.

        Der Footer summiert genau diese Werte auf — dadurch stimmt seine
        Summe per Konstruktion mit dem überein, was in den Zellen steht.
        """
        return hours_to_minutes(GridRenderer._entry_hours(entry))

    @staticmethod
    def _entry_hours(entry):
        return round(sum(
            calculate_hours(s["start"], s["end"], pause_minutes=s.get("pause", 0))
            for s in entry.get("slots", [])
        ), 2)

    @staticmethod
    def _fmt_cell_hours(entry):
        """Zellzeile 'H:MM h · PM': gezählte Netto-Stunden des Tages + die
        abgezogene Pause (Summe über alle Slots), "" ohne Slots.

        Die Zeit-Zeile darüber zeigt brutto start-end; ohne diese Zeile ist der
        Footer nicht nachrechenbar (die Pause ist unsichtbar abgezogen). Die
        Pause steht bewusst mit dran, damit ein Tag mit abweichender Pause
        (z.B. P0 unter 6 h, keine Pflichtpause) als Absicht erkennbar ist statt
        wie ein Vertipper auszusehen.

        H:MM statt Dezimalstunden, damit Zelle und Footer (format_hours_hm)
        dieselbe Schreibweise sprechen — zwei Notationen fürs selbe im selben
        Fenster lasen sich widersprüchlich. Kompaktform, weil die Zeile hier
        mit 'HH:MM-HH:MM' um die Spaltenbreite konkurriert.
        """
        slots = entry.get("slots", [])
        if not slots:
            return ""
        pause = sum(int(s.get("pause", 0)) for s in slots)
        return f"{format_hours_colon(GridRenderer._entry_hours(entry))} h · P{pause}"

    def _dates_with_unresolved_conflicts(self):
        """Gibt die Menge der ISO-Datums-Strings zurück, für die ungelöste
        Konflikte vom Typ 'entry' vorliegen."""
        if not self._conflicts_store:
            return set()
        return self._conflicts_store.unresolved_entry_keys()

    def _cell_layout_metrics(self, frame):
        """Misst die natürliche Pixelgröße einer Standard-Tageszelle (Probe-
        Label) und liefert die layout-abhängigen Größen.

        Bei ausgeblendetem Wochenende (5 statt 7 Spalten) bleibt mehr Horizontal-
        platz pro Spalte: breitere Zellen und größere Zeit-/Feiertagsschrift
        (FONT statt FONT_SMALL), damit z.B. '09:30-17:00' bequem lesbar bleibt.
        Holiday-Zellen werden später auf `cell_size` fixiert, damit lange
        Feiertagsnamen die Spalte nicht aufweiten (Header-Reflow/Flackern)."""
        wide_cells = self._wide_cells()
        probe_width = PROBE_WIDTH_WIDE if wide_cells else PROBE_WIDTH_NARROW
        entry_time_font = FONT if wide_cells else FONT_SMALL
        holiday_name_font = FONT if wide_cells else FONT_SMALL
        probe = tk.Label(frame, text="", font=FONT, width=probe_width, height=PROBE_HEIGHT)
        probe.update_idletasks()
        cell_size = (probe.winfo_reqwidth(), probe.winfo_reqheight())
        probe.destroy()
        return cell_size, entry_time_font, holiday_name_font, wide_cells

    def _refresh_month(self):
        # In den versteckten Backbuffer bauen, dann via lift() in den Vordergrund
        # holen — verhindert sichtbare leere Fläche zwischen Refreshes.
        new_frame = self._get_inactive_grid()
        self._ensure_day_header()

        cal = calendar.Calendar(firstweekday=0)
        entries = self._storage.get_all()
        reservations = (
            self._reservation_store.get_all() if self._reservations_active() else {})
        vacation_periods = (
            self._vacation_store.get_all() if self._vacation_store else {})
        sick_by_day = self._sick_blocks_by_day()
        total_minutes = 0

        state = self._settings.get("state")
        holidays_map = get_holidays(state, self._year) if state else {}

        cell_size, entry_time_font, holiday_name_font, wide_cells = \
            self._cell_layout_metrics(new_frame)

        # Auf 6 Wochen padden, damit die Fensterhöhe zwischen Monaten konstant
        # bleibt und das Blättern keinen sichtbaren Resize auslöst.
        n = self._visible_day_count()
        weeks = cal.monthdayscalendar(self._year, self._month)
        # Bei ausgeblendetem Wochenende: führende Wochen verwerfen, deren
        # sichtbarer Anteil (Mo–Fr) komplett aus 0 besteht — sonst entsteht
        # eine sichtbar leere erste Zeile, wenn der Monat am Sa/So beginnt.
        if n < 7:
            while weeks and not any(weeks[0][:n]):
                weeks.pop(0)
        while len(weeks) < 6:
            weeks.append([0] * 7)

        # Einmal pro Render berechnen, nicht pro Zelle.
        conflict_dates = self._dates_with_unresolved_conflicts()

        for row, week in enumerate(weeks, start=1):
            for col, day in enumerate(week[:n]):
                if day == 0:
                    tk.Label(new_frame, text="", bg=BG, relief=tk.FLAT).grid(
                        row=row, column=col, sticky="nsew", padx=2, pady=2)
                    continue

                date_str = f"{self._year}-{self._month:02d}-{day:02d}"
                day_date = datetime.date(self._year, self._month, day)
                entry = entries.get(date_str)
                if entry:
                    total_minutes += self._display_minutes(entry)

                cell = self._build_day_cell(
                    new_frame, date_str, str(day), day_date,
                    is_weekend=col >= 5, entry=entry, holidays_map=holidays_map,
                    pad=4,
                    # Bei schmalen Zellen (7-Spalten-Modus) kürzer trunkieren,
                    # damit der padx=4-Innenraum der Holiday-Zelle erhalten bleibt.
                    holiday_max_len=12 if wide_cells else 9,
                    cell_size=cell_size,
                    conflict_dates=conflict_dates,
                    entry_time_font=entry_time_font,
                    holiday_name_font=holiday_name_font,
                    reservation=reservations.get(date_str),
                    vacation=period_for_day(vacation_periods, date_str),
                    sick=sick_by_day.get(date_str),
                )
                cell.grid(row=row, column=col, sticky="nsew", padx=2, pady=2)

        row_min_h = cell_size[1] + 4  # +4 für pady=2 oben/unten
        for row in range(1, 7):
            new_frame.rowconfigure(row, minsize=row_min_h)

        self._activate_grid(new_frame)
        self._update_footer(total_minutes)

    def _refresh_week(self):
        new_frame = self._get_inactive_grid()
        self._ensure_day_header()

        dates = get_week_dates(self._iso_year, self._current_week)
        entries = self._storage.get_all()
        reservations = (
            self._reservation_store.get_all() if self._reservations_active() else {})
        vacation_periods = (
            self._vacation_store.get_all() if self._vacation_store else {})
        sick_by_day = self._sick_blocks_by_day()
        total_minutes = 0
        spans = week_spans_months(self._iso_year, self._current_week)
        state = self._settings.get("state")
        holidays_map: dict[datetime.date, str] = {}
        if state:
            for y in {dates[0].year, dates[-1].year}:
                holidays_map.update(get_holidays(state, y))

        cell_size, entry_time_font, holiday_name_font, wide_cells = \
            self._cell_layout_metrics(new_frame)

        n = self._visible_day_count()
        # Einmal pro Render berechnen, nicht pro Zelle.
        conflict_dates = self._dates_with_unresolved_conflicts()

        for col, day_date in enumerate(dates[:n]):
            date_str = day_date.isoformat()
            entry = entries.get(date_str)
            if entry:
                total_minutes += self._display_minutes(entry)
            day_text = f"{day_date.day}.{day_date.month}." if spans else str(day_date.day)

            cell = self._build_day_cell(
                new_frame, date_str, day_text, day_date,
                is_weekend=col >= 5, entry=entry, holidays_map=holidays_map,
                # pad=4 wie in der Monatsansicht, damit die vertikale Anordnung
                # von Tagesziffer und Zeitzeile beim View-Wechsel nicht springt.
                pad=4,
                # 18 war zu lang für die gerenderte Spaltenbreite — "Christi
                # Himmelfa…" lief über den Zellenrand hinaus. Werte unten
                # passen zu den effektiv gestreckten Spalten in beiden Modi.
                holiday_max_len=14 if wide_cells else 12,
                cell_size=cell_size,
                conflict_dates=conflict_dates,
                entry_time_font=entry_time_font,
                holiday_name_font=holiday_name_font,
                reservation=reservations.get(date_str),
                vacation=period_for_day(vacation_periods, date_str),
                sick=sick_by_day.get(date_str),
            )
            cell.grid(row=1, column=col, sticky="nsew", padx=2, pady=2)

        self._activate_grid(new_frame)
        self._update_footer(total_minutes)

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        if len(text) <= max_len:
            return text
        return text[: max_len - 1] + "…"

    def _build_holiday_cell(self, parent, day_text, name, max_name_len, on_click,
                             cell_size=None, name_font=FONT_SMALL,
                             name_tooltip=True, on_right_click=None):
        """Grüne Feiertagszelle. Layout analog zur Eintragszelle.

        cell_size: optional (width_px, height_px). Wenn gesetzt, wird der Frame
        auf diese Pixel-Größe fixiert (verhindert Aufweitung der Spalte durch
        längere Namen — relevant für die Wochenansicht).
        name_font: Schriftart für den Feiertagsnamen. Default FONT_SMALL (8pt);
        bei breiteren Zellen (Wochenenden ausgeblendet) kann FONT übergeben werden.
        name_tooltip: ob bei abgeschnittenem Namen ein Voll-Namen-Tooltip
        angehängt wird. False, wenn der Aufrufer selbst einen Tooltip setzt
        (Doppel-Tooltip am selben Widget vermeiden).
        """
        cell = tk.Frame(
            parent, bg=HOLIDAY_BG, relief=tk.SOLID,
            highlightbackground=HOLIDAY_ACCENT, highlightthickness=1,
            cursor="hand2",
        )
        if cell_size is not None:
            cell.config(width=cell_size[0], height=cell_size[1])
            cell.pack_propagate(False)
        day_lbl = tk.Label(
            cell, text=day_text, font=FONT,
            bg=HOLIDAY_BG, fg=TEXT, cursor="hand2",
        )
        day_lbl.pack(pady=(4, 0))
        truncated = self._truncate(name, max_name_len)
        name_lbl = tk.Label(
            cell, text=truncated,
            font=name_font, bg=HOLIDAY_BG, fg=TEXT_MUTED, cursor="hand2",
        )
        # padx=4 für sichtbare Innenränder, sonst klebt der Feiertagsname an
        # den Zellrändern. Caller sorgt mit passendem max_name_len dafür,
        # dass der Text in die verbleibende Breite passt.
        name_lbl.pack(pady=(0, 4), padx=4)

        for w in (cell, day_lbl, name_lbl):
            w.bind("<Button-1>", lambda e: on_click())
            if on_right_click is not None:
                w.bind("<Button-3>", lambda e: on_right_click())
            w.bind("<Enter>", lambda e, c=cell, dl=day_lbl, nl=name_lbl:
                self._hover(c, HOLIDAY_BG_HOVER, dl, nl))
            w.bind("<Leave>", lambda e, c=cell, dl=day_lbl, nl=name_lbl:
                self._hover(c, HOLIDAY_BG, dl, nl))
        if name_tooltip and truncated != name:
            # Geteilter Tooltip über alle drei Widgets — _Tooltip trackt sie
            # gemeinsam, sodass Pointer-Wechsel zwischen Frame und Child-
            # Labels den Tooltip nicht schließt/neu öffnet.
            attach_tooltip((cell, day_lbl, name_lbl), f"Feiertag: {name}")
        return cell

    @staticmethod
    def _hover(frame, bg, *labels):
        """Färbt Zelle + übergebene Labels beim Hover. Die Eck-Overlays
        (_reservation_marker, macOS-_delete_button) werden mitgefaerbt, sonst
        bleibt ein andersfarbiges Rechteck stehen. Nur bg — die fg des
        Lösch-Buttons steuert dessen eigener Enter/Leave-Handler."""
        frame.config(bg=bg)
        for lbl in labels:
            lbl.config(bg=bg)
        for attr in ("_reservation_marker", "_reminder_marker", "_delete_button"):
            w = getattr(frame, attr, None)
            if w is not None:
                w.config(bg=bg)
