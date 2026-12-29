"""Tab „App": Fenster, Darstellung (Skalierung), Daten (Datenordner, Import),
Datenschutz und „Über Zeiterfassung“ (Verweise aufs Projekt)."""

import logging
import os
import platform
import sys
import tkinter as tk
import traceback
import webbrowser
from tkinter import messagebox, ttk

from src import dpi, removal
from src.autostart import (
    disable_autostart, enable_autostart, is_autostart_enabled, linux_desktop_path,
    resolve_autostart_target,
)
from src.dialogs.settings_dialog.fields import FieldSet
from src.dialogs.settings_dialog.form_model import SaveOutcome
from src.dialogs.settings_dialog.tab_rules import (
    CONTRIBUTING_URL, ISSUES_URL, PROJECT_URL, app_updates, autostart_path_hint,
    slider_percent,
)
from src.logging_setup import get_log_dir
from src.platform_open import open_folder
from src.theme import (
    ACCENT, BG, CELL_BG, FONT, FONT_BOLD, FONT_FOOTER, FONT_HEADER, TEXT, TEXT_MUTED,
    Form, LineHeights, current_scale, line_height, link_label, px, scaled_px,
    scaled_window_fits, scaled_window_height, themed_askyesno, themed_showerror, themed_showinfo,
    workarea_for,
)


class AppTab:
    """Baut den App-Tab; Tab-Schnittstelle für den `SaveCoordinator` (#132)."""

    def __init__(self, frame, settings, dialog, parent, base_path, *,
                 month_height, storage=None, reservation_store=None, on_change=None,
                 on_request_removal=None):
        self.frame = frame
        self._month_height = month_height
        self._on_request_removal = on_request_removal
        self._storage = storage
        self._reservation_store = reservation_store
        self._on_change = on_change
        form = Form(frame, scroll=True)
        form.frame.pack(fill="both", expand=True)
        body = form.body

        autostart_var = tk.BooleanVar(value=is_autostart_enabled())
        always_on_top_var = tk.BooleanVar(value=settings.get("always_on_top"))
        minimize_to_tray_var = tk.BooleanVar(value=settings.get("minimize_to_tray"))
        form.section("Fenster")
        form.check("Autostart (minimiert bei Anmeldung)", autostart_var)
        path_hint = autostart_path_hint(platform.system(), linux_desktop_path())
        if path_hint is not None:
            form.hint(path_hint)
        form.check("Immer im Vordergrund", always_on_top_var)
        form.check("Beim Schließen in den Infobereich minimieren", minimize_to_tray_var)

        # --- Darstellung (UI-Skalierung, gerätelokal) ---
        form.section("Darstellung")
        scale_cell = tk.Frame(body, bg=BG)
        # ttk.Scale statt klassischer tk.Scale: das clam-Theme ist via
        # apply_combobox_style aktiv, klassische tk.Scale rendert unter Windows
        # einen hellen System-Trough/-Regler. Wert in eigenem Label (kein
        # showvalue-Kasten); auf 5er-Schritte gerastert (ttk.Scale kennt kein
        # resolution). Akzent analog dark_entry: Ruhe TEXT_MUTED, Press ACCENT.
        scale_style = ttk.Style(frame)
        scale_style.configure(
            "Display.Horizontal.TScale",
            background=TEXT_MUTED, troughcolor=CELL_BG,
            bordercolor=CELL_BG, darkcolor=TEXT_MUTED, lightcolor=TEXT_MUTED,
        )
        scale_style.map(
            "Display.Horizontal.TScale",
            background=[("pressed", ACCENT)],
            darkcolor=[("pressed", ACCENT)],
            lightcolor=[("pressed", ACCENT)],
        )
        scale_var = tk.DoubleVar(value=round(settings.get("ui_scale") * 100))
        scale_value_label = tk.Label(
            scale_cell, text=f"{slider_percent(scale_var.get())} %", font=FONT,
            bg=BG, fg=TEXT_MUTED, width=5, anchor="w",
        )

        # Als Trace statt als `command`: `command` feuert nur bei einer
        # Bewegung des Nutzers, die Beschriftung muss aber auch beim
        # Verwerfen (`load`) mitziehen.
        def _on_scale(*_args):
            scale_value_label.config(text=f"{slider_percent(scale_var.get())} %")

        scale_var.trace_add("write", _on_scale)

        scale_widget = ttk.Scale(
            scale_cell, from_=75, to=200, orient="horizontal",
            variable=scale_var, length=px(200),
            style="Display.Horizontal.TScale",
        )
        scale_widget.bind(
            "<ButtonPress-1>", lambda _e: scale_value_label.config(fg=ACCENT), add="+",
        )
        scale_widget.bind(
            "<ButtonRelease-1>", lambda _e: scale_value_label.config(fg=TEXT_MUTED), add="+",
        )
        scale_widget.pack(side=tk.LEFT)
        scale_value_label.pack(side=tk.LEFT, padx=(8, 0))
        form.row("Skalierung:", scale_cell)
        form.hint("Änderung startet die App neu.")
        auto_scale_var = tk.BooleanVar(
            value=bool(settings.get("auto_scale_restart")))
        # Nur unter Linux: nur dort erkennt die App den Monitorwechsel
        # (Xveyn#201; Windows Xveyn#493).
        if platform.system() == "Linux":
            form.check("Skalierung bei Monitorwechsel automatisch anpassen",
                       auto_scale_var)
            form.hint("Startet die App neu, wenn der Monitor eine andere "
                      "Skalierung hat — erst, wenn kein Dialog offen ist "
                      "und nichts im Hintergrund läuft. Ohne Haken erscheint "
                      "stattdessen ein Hinweis mit Neustart-Knopf.")
        system_hint = dpi.scale_hint(dpi.system_scale())
        if system_hint:
            form.hint(system_hint)

        # --- Daten ---
        form.section("Daten")
        # Eine Reihe: die drei Knöpfe bleiben auf jeder Skalierungsstufe (75–200 %)
        # schmaler als die Reiterleiste, verbreitern den Dialog also nicht.
        data_buttons = [("Datenordner öffnen", self._open_data_folder),
                        ("Log-Ordner öffnen", self._open_log_folder)]
        if storage is not None:
            data_buttons.append(("Daten importieren", self._open_import_dialog))
        form.buttons(*data_buttons)
        form.hint("Im Datenordner liegen Einträge, Einstellungen und "
                  "credentials.json. Importiert werden geteilte Arbeitszeiten "
                  "(JSON-Datei aus „Teilen“). Das Log "
                  "(zeiterfassung.log) liegt im Unterordner „logs“ — für die "
                  "Fehlersuche, etwa in einem Issue.")
        if on_request_removal is not None and removal.is_available(
                platform.system(), getattr(sys, "frozen", False)):
            form.buttons(("Zeiterfassung entfernen", self._request_removal))
            form.hint("Räumt Schlüsselbund, Zugangsdaten, Autostart und "
                      "Menüeintrag ab und beendet die App. Die Programmdatei "
                      "löschst du danach selbst.")

        # --- Datenschutz ---
        form.section("Datenschutz")
        form.buttons(("Datenschutzhinweise", self._open_privacy))
        form.hint("Was die Handy-Erfassung über den Relay weitergibt und wo es liegt.")

        # --- Über Zeiterfassung ---
        form.section("Über Zeiterfassung")
        form.block(_link_line(body, "Quellcode:",
                              (PROJECT_URL.removeprefix("https://"), PROJECT_URL)),
                   pady=(4, 2))
        form.block(_link_line(body, "Fehler melden oder mitmachen:",
                              ("Issues", ISSUES_URL), ("Mitwirken", CONTRIBUTING_URL)),
                   pady=(2, 4))

        self.autostart_var = autostart_var
        self.always_on_top_var = always_on_top_var
        self.minimize_to_tray_var = minimize_to_tray_var
        self.scale_var = scale_var
        self.auto_scale_var = auto_scale_var

        self.title = "App"
        self._settings = settings
        self._dialog = dialog
        self._parent = parent
        self._base_path = base_path

        fields = FieldSet()
        fields.add("autostart", autostart_var)
        fields.add("always_on_top", always_on_top_var)
        fields.add("minimize_to_tray", minimize_to_tray_var)
        # Gerastert gelesen: ein hin- und zurückgezogener Regler ist keine
        # Änderung.
        fields.add("ui_scale", scale_var, read=slider_percent)
        fields.add("auto_scale_restart", auto_scale_var)
        self.fields = fields

    def values(self):
        return self.fields.values()

    def load(self, values):
        self.fields.load(values)

    def validate(self):
        return None

    def save(self):
        settings = self._settings
        updates = app_updates(self.values())
        old_scale = settings.get("ui_scale")
        new_scale = updates["ui_scale"]
        # Erst die Frage, dann die Nebenwirkung: wer die Skalierung hier
        # ablehnt, soll keinen bereits umgeschalteten Autostart zurückbehalten.
        # Nur beim Vergrößern gefragt — wer herunterskaliert, kann nichts
        # verlieren.
        if new_scale > old_scale and not self._scale_confirmed(new_scale):
            return SaveOutcome(saved=False)
        # Autostart vor dem Schreiben: scheitert er, wird nichts gespeichert.
        new_autostart = updates["autostart"]
        if new_autostart != is_autostart_enabled():
            try:
                if new_autostart:
                    target, arguments = resolve_autostart_target(self._base_path)
                    enable_autostart(target, arguments)
                else:
                    disable_autostart()
            except Exception as e:
                themed_showerror(
                    self._dialog, "Autostart-Fehler",
                    f"Autostart konnte nicht geändert werden:\n{e}",
                )
                return SaveOutcome(saved=False)
        settings.apply_updates(updates)
        return SaveOutcome(saved=True, restart=new_scale != old_scale)

    def _open_data_folder(self):
        self._open_folder(self._base_path, "Datenordner")

    def _open_log_folder(self):
        folder = get_log_dir(self._base_path)
        if not os.path.isdir(folder):
            # Bekannter Fall (das Logging-Setup ist nicht-fatal, s. `main()`):
            # kurze, kuratierte Meldung statt Traceback.
            themed_showinfo(
                self._dialog, "Kein Log vorhanden",
                "Es wurde noch kein Log geschrieben.")
            return
        self._open_folder(folder, "Log-Ordner")

    def _open_folder(self, path, what):
        try:
            open_folder(path)
        except Exception as e:
            logging.getLogger(__name__).exception(
                "%s konnte nicht geöffnet werden", what)
            messagebox.showerror(
                "Ordner konnte nicht geöffnet werden",
                f"{type(e).__name__}: {e}\n\n{traceback.format_exc()}",
                parent=self._dialog,
            )

    def _request_removal(self):
        from src.dialogs.removal_dialog import ask_removal

        # Lokale Bindung: Pyright trägt das None-Narrowing sonst nicht in die
        # Closure (reportOptionalCall-FP, Muster wie in background_tasks.run).
        callback = self._on_request_removal
        if callback is None:
            return
        with_data = ask_removal(self._dialog)
        if with_data is None:
            return
        # Schließt den Einstellungen-Dialog ohne Rückfrage nach ungespeicherten
        # Änderungen (dialog.py::_remove) — ein Speichern danach legte
        # settings.json neu an.
        callback(with_data)

    def _open_privacy(self):
        from src.dialogs.privacy_dialog import open_privacy_dialog

        open_privacy_dialog(self._dialog)

    def _open_import_dialog(self):
        from src.dialogs.import_dialog import open_import_dialog

        # Der Einstellungen-Dialog bleibt nach dem Import offen (#132): er
        # schloss sich früher, und das nahm ungespeicherte Änderungen eines
        # Tabs ohne Rückfrage mit. on_change aktualisiert den Kalender.
        open_import_dialog(
            self._dialog, self._storage, self._settings,
            self._on_change or (lambda: None),
            reservation_store=self._reservation_store,
        )

    def _line_heights(self, scale):
        root = self._parent
        return LineHeights(
            text=line_height(root, FONT, scale),
            bold=line_height(root, FONT_BOLD, scale),
            header=line_height(root, FONT_HEADER, scale),
            footer=line_height(root, FONT_FOOTER, scale),
            button_pad=scaled_px(4, scale))  # pady von `secondary_button`

    def _scale_confirmed(self, new_scale):
        """Passt die größere Skalierung auf den Bildschirm? Sonst fragen.

        Das Hauptfenster ist `resizable(False, False)` und wird auf seine
        angeforderte Größe gepinnt — ist es höher als der Bildschirm, ist die
        Fußzeile abgeschnitten. Verhindert wird nichts: die Entscheidung
        gehört dem Nutzer, und sie ist umkehrbar, weil das Zahnrad im Header
        sitzt."""
        _, wa_top, _, wa_bottom = workarea_for(self._parent)
        available = wa_bottom - wa_top
        month_height = self._month_height()
        # Derselbe Faktor, den `main._apply_ui_scaling` nach dem Neustart setzt
        # (außer nach einem Monitorwechsel, s. docs/known-limitations.md).
        needed = month_height and scaled_window_height(
            month_height, self._line_heights(current_scale()),
            self._line_heights(new_scale * dpi.system_scale()))
        if scaled_window_fits(needed, available):
            return True
        return themed_askyesno(
            self._dialog, "Passt nicht auf den Bildschirm",
            f"Bei {round(new_scale * 100)} % braucht das Fenster in der Monatsansicht "
            f"etwa {needed} Pixel Höhe — dein Bildschirm bietet "
            f"{available}.\n\nDie Fußzeile mit "
            "„Arbeitszeiten senden“, „Export“ und „Teilen“ wäre dann "
            "abgeschnitten. Die Einstellungen bleiben über das Zahnrad "
            "oben erreichbar.\n\nTrotzdem übernehmen?",
        )


def _link_line(parent, prefix, *links):
    """Eine Textzeile „prefix link · link …“; jeder Link öffnet seine Adresse im Browser."""
    line = tk.Frame(parent, bg=BG)
    tk.Label(line, text=prefix, font=FONT, bg=BG, fg=TEXT).pack(side=tk.LEFT)
    for i, (text, url) in enumerate(links):
        if i:
            tk.Label(line, text="·", font=FONT, bg=BG, fg=TEXT_MUTED).pack(side=tk.LEFT)
        link_label(line, text, lambda u=url: open_link(u)).pack(side=tk.LEFT, padx=(4, 4))
    return line


def open_link(url):
    """Öffnet eine Projektadresse im Standardbrowser."""
    try:
        webbrowser.open(url)
    except Exception:
        # Nur ein Verweis: ohne startbaren Browser bleibt der Dialog stehen, das Log nennt den Grund.
        logging.getLogger(__name__).warning("Browser nicht gestartet: %s", url, exc_info=True)
