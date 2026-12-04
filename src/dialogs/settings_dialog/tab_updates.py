"""Tab „Updates": Update-Status, Changelog und Check-Häufigkeit."""

import logging
import math
import os
import platform
import sys
import tempfile
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from dataclasses import replace

from src.auto_update import manual_outcome
from src.changelog import fetch_changelog_entry, parse_changelog_markdown
from src.dialogs.settings_dialog.fields import FieldSet
from src.dialogs.settings_dialog.form_model import SaveOutcome
from src.dialogs.settings_dialog.tab_rules import (
    CHANGELOG_DEFAULT_HEADING, cached_updates_view, changelog_box_lines,
    failed_view, last_check_line, render_changes, update_button_views,
    update_status_text, update_tab_updates, updates_view,
)
from src.self_update import (
    UpdateBlocked, apply_linux, apply_windows, discard_download,
    download_and_verify_update, download_dest, plan_update,
    supports_self_update, verify_file,
)
from src.theme import (
    BG, FONT, FONT_BOLD, FONT_SMALL, STATUS_OK, STATUS_WARN, TEXT, TEXT_MUTED, TODAY_ACCENT,
    Form, px,
    dark_combo, dark_text, primary_button, secondary_button,
    set_button_style, set_button_text, themed_showerror,
)
from src.updater import (
    FREQUENCY_OPTIONS, REPO, UPDATE_CACHE_KEY, cached_changelog,
    check_for_update_outcome, fetch_missing_changelog, pick_asset_url,
    remember_check, resolve_check_result, today_iso,
)
from src.version import (
    UPDATES_UNSUPPORTED_HINT, installed_release_id, updates_supported,
)


# Beschriftung der Changelog-Box. Ein Pre-Release hat bewusst KEINEN
# kuratierten Changelog-Eintrag — dort stehen die generierten Release-Notes,
# und die Box sagt das auch, statt "Changelog" zu behaupten.

# Der Knopf heißt nur dort "Update installieren", wo die App das auch kann.
# Sonst bleibt es beim bisherigen Browser-Download.
_LABEL_INSTALL = "Update installieren"
_LABEL_DOWNLOAD = "Download"

_STATUS_READY = "Update bereit — wird beim Beenden installiert"

# Farbe der Statuszeile je Art (nur Palette-Farben). `muted` ist der Normalfall
# (Prüfe…, Fortschritt); die übrigen tragen das Prüfergebnis, jeweils mit einem
# Symbol (`tab_rules.update_status_text`), damit es nicht nur an der Farbe hängt.
_STATUS_COLORS = {
    "muted": TEXT_MUTED,
    "current": STATUS_OK,
    "ready": STATUS_OK,
    "available": TODAY_ACCENT,
    "failed": STATUS_WARN,
}

# Umbruchbreite der Statuszeile: die Fehlertexte sind Sätze, und ohne Umbruch
# bestimmten sie die Breite des Reiters (wie im API-Tab, 380 px bei 100 %).
_WRAP_PX = 380


class UpdatesTab:
    """Baut den Updates-Tab; Tab-Schnittstelle für den `SaveCoordinator`
    (#132)."""

    def __init__(self, frame, settings, runner, auto_updater):
        self.frame = frame
        self._settings = settings
        self._runner = runner
        # Die Auto-Update-Policy der App, samt dem EINEN Guard für jeden
        # Update-Download (R9) — der Tab fährt keinen eigenen stillen Lauf.
        self._auto_updater = auto_updater
        self._latest_release = None
        # Was gerade angezeigt wird (tab_rules.UpdatesView) und welcher
        # Statustext in der Zeile steht: neu gezeichnet wird nur, was sich
        # ändert (#579). Die Statuszeile schreiben auch Auto-Update und
        # Selbst-Update, deshalb wird sie getrennt verfolgt.
        self._view = None
        self._status_shown = None
        self._download_shown = False
        self._checked = False
        self._checking = False
        self._updating = False
        # Läuft der stille Hintergrund-Download (Auto-Update)? Dämpft den
        # Installationsknopf, ohne dass der Tab selbst gerade lädt.
        self._download_busy = False

        form = Form(frame, scroll=True)
        form.frame.pack(fill="both", expand=True)
        body = form.body

        form.row("Installierte Version:", tk.Label(
            body, text=installed_release_id(), font=FONT, bg=BG, fg=TEXT))
        # Metazeile unter den Knöpfen: Datum der letzten ERFOLGREICHEN Prüfung
        # (ein fehlgeschlagener Abruf lässt es stehen). Dev-/Source-Builds
        # prüfen nie, dort wird sie nicht platziert.
        self._last_check_label = tk.Label(
            body, text=last_check_line(settings.get("last_update_check_at")),
            font=FONT_SMALL, bg=BG, fg=TEXT_MUTED, anchor="w")

        self._status_label = tk.Label(
            body, text="", font=FONT, bg=BG, fg=TEXT_MUTED, anchor="w",
            justify="left", wraplength=px(_WRAP_PX),
        )
        form.block(self._status_label)

        btn_row = tk.Frame(body, bg=BG)
        self._check_btn = primary_button(btn_row, "Jetzt prüfen", self._check_now)
        self._check_btn.pack(side=tk.LEFT)
        # Feste Breite: „Prüfe…“ ist schmaler, und der Installieren-Knopf
        # daneben rückte sonst bei jeder Prüfung seitwärts (#579).
        check_label = self._check_btn._label
        check_font = tkfont.Font(font=check_label.cget("font"))
        check_label.config(width=math.ceil(
            check_font.measure("Jetzt prüfen") / check_font.measure("0")))
        self._can_self_update = supports_self_update(
            platform.system(), getattr(sys, "frozen", False))
        self._download_btn = secondary_button(
            btn_row,
            _LABEL_INSTALL if self._can_self_update else _LABEL_DOWNLOAD,
            self._open_latest_download,
        )
        # Dev-/Source-Builds: keine Knöpfe, stattdessen der Hinweis in der
        # Statuszeile (die Knöpfe bleiben ungepackt, aber als Attribute da).
        self._updates_supported = updates_supported()
        if self._updates_supported:
            form.block(btn_row)
            form.block(self._last_check_label, pady=(0, 4))
        else:
            self._set_status(UPDATES_UNSUPPORTED_HINT)
        self._restyle_buttons()

        # Direkt unter Status und Knöpfen (#132). Beim Aufbau bleiben Label +
        # Text gegridded: ihre Breite fließt in die einmal festgenagelte
        # Reiterbreite (`pin_notebook_width`) ein. Ein gespeicherter Stand
        # füllt sie schon im Aufbau (nur einer mit Changelog, `_cached_view`);
        # ausgeblendet werden sie erst, wenn ein Prüfergebnis ohne Changelog
        # eintrifft (`_show_changelog`) — das läuft immer nach dem Aufbau.
        self._changelog_label = tk.Label(
            body, text=CHANGELOG_DEFAULT_HEADING, font=FONT, bg=BG, fg=TEXT,
            anchor="w",
        )
        # Bei Dev-/Source-Builds ganz weg: es gibt keinen Check und damit
        # nichts, was die Box füllen könnte (leer wirkte sie kaputt).
        self._changelog_text = dark_text(body, 58, 12)
        if self._updates_supported:
            form.block(self._changelog_label, pady=(12, 4))
            form.block(self._changelog_text)
        self._changelog_text.tag_configure("heading", font=FONT_BOLD)
        self._changelog_text.tag_configure("bold", font=FONT_BOLD)
        self._changelog_text.tag_configure("hanging_indent", lmargin1=0, lmargin2=20)
        self._changelog_text.config(state="disabled")
        # Im Aufbau kennt die Box nur ihre Wunschbreite; gestreckt auf die
        # Reiterbreite brechen weniger Zeilen um. Die Höhe deshalb neu zählen,
        # sobald sich die Breite ändert (vor dem ersten Zeichnen).
        self._fitted_width = None
        self._changelog_text.bind("<Configure>", self._on_changelog_configure, add="+")

        form.section("Optionen")
        current_frequency = settings.get("update_check_frequency")
        current_label = next(
            (lbl for value, lbl in FREQUENCY_OPTIONS if value == current_frequency),
            FREQUENCY_OPTIONS[0][1],
        )
        self.frequency_var = tk.StringVar(value=current_label)
        form.row("Automatisch prüfen:", dark_combo(
            body, self.frequency_var, [lbl for _, lbl in FREQUENCY_OPTIONS], width=14))

        # Nur bauen, wo Selbst-Update überhaupt möglich ist — ein Schalter
        # für ein Feature, das die Plattform nicht hat, ist Rauschen. Steht vor
        # den Vorabversionen: er gehört zur Aktion „Update installieren".
        self.auto_update_var = None
        if self._can_self_update:
            self.auto_update_var = tk.BooleanVar(
                value=bool(settings.get("auto_update_enabled")))
            form.check("Updates automatisch installieren", self.auto_update_var)
            form.hint("Lädt im Hintergrund und installiert beim nächsten "
                      "Beenden — nie mitten in der Arbeit.")

        # Opt-in für Pre-Releases (Experten-Schalter, deshalb zuletzt): ohne
        # Häkchen verhält sich der Tab exakt wie bisher (nur echte Releases
        # über /releases/latest).
        self.prerelease_var = tk.BooleanVar(
            value=settings.get("prerelease_updates_enabled"))
        form.check("Auch Vorabversionen (Pre-Releases) anbieten", self.prerelease_var)
        form.hint("Testbuilds vor dem echten Release — können Fehler enthalten.")

        self.title = "Updates"
        fields = FieldSet()
        fields.add("update_check_frequency", self.frequency_var)
        fields.add("prerelease_updates_enabled", self.prerelease_var)
        if self.auto_update_var is not None:
            fields.add("auto_update_enabled", self.auto_update_var)
        self.fields = fields

        # Der letzte erfolgreiche Stand steht sofort da (#579); die Prüfung
        # beim ersten Zeigen des Tabs ändert ihn nur, wenn die Antwort anders
        # ausfällt. Noch im Aufbau: die Box ist gegridded, ihre Breite geht in
        # die Reiterbreite ein.
        if self._updates_supported:
            cached = self._cached_view()
            if cached is not None:
                self._render(cached)

    def values(self):
        return self.fields.values()

    def load(self, values):
        self.fields.load(values)

    def validate(self):
        return None

    def save(self):
        self._settings.apply_updates(update_tab_updates(self.values()))
        return SaveOutcome(saved=True)

    def on_tab_selected(self):
        """Löst den Live-Check nur beim ersten Sichtbarwerden des Tabs aus."""
        if self._checked:
            return
        self._checked = True
        self._check_now()

    def _finish_checking(self):
        self._checking = False
        set_button_text(self._check_btn, "Jetzt prüfen")
        self._restyle_buttons()

    def _restyle_buttons(self):
        """Hauptaktion und Dämpfung beider Knöpfe aus dem Tab-Zustand
        (`tab_rules.update_button_views`): ist ein Update da, ist das
        Installieren der rote Knopf, sonst das Prüfen."""
        check, install = update_button_views(
            available=self._latest_release is not None,
            checking=self._checking, updating=self._updating,
            download_busy=self._download_busy)
        set_button_style(self._check_btn, primary=check.primary,
                         enabled=check.enabled)
        set_button_style(self._download_btn, primary=install.primary,
                         enabled=install.enabled)

    def _set_status(self, text, kind="muted"):
        """Statuszeile setzen: Text (mit Symbol je Art) und Farbe."""
        self._status_shown = (text, kind)
        self._status_label.config(text=update_status_text(kind, text),
                                  fg=_STATUS_COLORS[kind])

    def _cached_view(self):
        """Anzeige aus dem gespeicherten Stand (`tab_rules.cached_updates_view`),
        nur mit Changelog: eine ausgeblendete Box im Aufbau ginge nicht in die
        Reiterbreite ein. Schreibt nichts und startet nichts."""
        try:
            view = cached_updates_view(
                self._settings.get(UPDATE_CACHE_KEY),
                bool(self.prerelease_var.get()), installed_release_id())
        except Exception:
            # Der Stand ist eine Hilfe beim Öffnen; was immer ihn unlesbar
            # macht, darf den Einstellungen-Dialog nicht am Öffnen hindern.
            logging.getLogger(__name__).warning(
                "Updates-Tab: gespeicherter Stand nicht lesbar", exc_info=True)
            return None
        if view is None or view.changelog is None:
            return None
        return self._with_ready(view)

    def _with_ready(self, view):
        """Liegt das Update schon geprüft bereit (Auto-Update), sagt die
        Statuszeile das gleich — sonst wechselte sie nach jeder Prüfung von
        „verfügbar“ auf „bereit“. Nur gelesen, ohne `maybe_start`."""
        release = view.latest_release
        if release is not None and self._auto_updater.is_ready(release):
            return replace(view, status_text=_STATUS_READY, status_kind="ready")
        return view

    def _render(self, view):
        """Zeigt `view` an und fasst dabei nur an, was sich gegenüber der
        Anzeige ändert (`tab_rules.render_changes`)."""
        changes = render_changes(self._view, view, self._status_shown,
                                 self._download_shown)
        self._view = view
        self._latest_release = view.latest_release
        if changes.status:
            self._set_status(view.status_text, view.status_kind)
        if changes.box is not None:
            self._show_changelog(changes.box == "show")
        if changes.heading:
            self._changelog_label.config(text=view.heading)
        if changes.text:
            self._set_changelog(view.changelog)
        if changes.download == "pack":
            self._download_btn.pack(side=tk.LEFT, padx=(8, 0))
        elif changes.download == "forget":
            self._download_btn.pack_forget()
        self._download_shown = view.show_download
        self._restyle_buttons()
    def _show_changelog(self, visible):
        """Blendet Changelog-Label und -Box ein bzw. aus. `grid_remove` merkt
        sich die Grid-Optionen, `grid()` stellt sie wieder her."""
        if visible:
            self._changelog_label.grid()
            self._changelog_text.grid()
        else:
            self._changelog_label.grid_remove()
            self._changelog_text.grid_remove()

    def _set_changelog(self, text):
        self._changelog_text.config(state="normal")
        self._changelog_text.delete("1.0", "end")
        for line in parse_changelog_markdown(text):
            if line is None:
                self._changelog_text.insert("end", "\n")
                continue
            line_start = self._changelog_text.index("end-1c")
            for segment_text, tags in line["segments"]:
                if tags:
                    self._changelog_text.insert("end", segment_text, tags)
                else:
                    self._changelog_text.insert("end", segment_text)
            if line["hanging_indent"]:
                self._changelog_text.tag_add("hanging_indent", line_start, "end-1c")
            self._changelog_text.insert("end", "\n")
        self._changelog_text.config(state="disabled")
        self._fit_changelog_height()

    def _fit_changelog_height(self, settle=True):
        """Höhe der Box an den Inhalt anpassen (`tab_rules.changelog_box_lines`).
        Gezählt werden Anzeigezeilen, also mit Umbruch; dafür muss die Box
        ihre Breite kennen, deshalb vorher `update_idletasks` — außer aus dem
        `<Configure>` der Box, dort steht die Breite schon fest und `update`
        bringt die Zeilenmaße auf den Stand."""
        if settle:
            self._changelog_text.update_idletasks()
        self._fitted_width = self._changelog_text.winfo_width()
        counted = self._changelog_text.count("1.0", "end-1c", "update", "displaylines")
        lines = counted[0] if isinstance(counted, tuple) else int(counted or 0)
        self._changelog_text.config(height=changelog_box_lines(lines))

    def _on_changelog_configure(self, event):
        """Neue Breite der Box: Zeilen neu zählen (eine Höhenänderung allein
        löst nichts aus, sonst riefe sich das selbst wieder auf)."""
        if self._fitted_width is not None and event.width != self._fitted_width:
            self._fit_changelog_height(settle=False)

    def _check_now(self):
        # self._updating: während ein Selbst-Update läuft (Download/Prüf-
        # /Installier-Phase), darf "Jetzt prüfen" nicht dazwischenfunken —
        # sonst ersetzte es self._latest_release und _finish_checking()
        # aktivierte die Knöpfe wieder, obwohl das Update noch läuft.
        if self._checking or self._updating or not self._updates_supported:
            return
        self._checking = True
        set_button_text(self._check_btn, "Prüfe…")
        self._restyle_buttons()
        # Bis zur Antwort bleibt die Anzeige stehen (#579); nur ohne jeden
        # Stand gibt es nichts zu halten.
        if self._view is None:
            self._set_status("Prüfe…")

        # Tk-Variable im UI-Thread lesen und als Wert in die Closure geben —
        # nie aus dem Daemon-Thread. Bewusst der AKTUELLE Checkbox-Zustand,
        # nicht der gespeicherte: sonst wirkt das Häkchen erst nach Speichern
        # und erneutem Öffnen des Dialogs.
        include_prereleases = bool(self.prerelease_var.get())
        cache = self._settings.get(UPDATE_CACHE_KEY)

        def fn():
            outcome = check_for_update_outcome(REPO, include_prereleases)
            if outcome.release is None:
                return outcome, None
            # Der Changelog kommt im selben Worker: einmal je Version, danach
            # aus dem gespeicherten Stand. Ein Fehler dabei kostet nur den Text.
            try:
                changelog = fetch_missing_changelog(
                    cache, outcome.release, installed_release_id(),
                    lambda version: fetch_changelog_entry(REPO, version))
            except Exception:
                logging.getLogger(__name__).warning(
                    "Updates-Tab: Changelog nicht geladen", exc_info=True)
                changelog = None
            return outcome, changelog

        def on_done(answer):
            outcome, changelog = answer
            if outcome.release is not None:
                # Den Stand auch dann merken, wenn der Dialog inzwischen zu ist:
                # er ist die Anzeige des nächsten Öffnens.
                remember_check(self._settings, outcome.release,
                               include_prereleases, changelog)
            if not self.frame.winfo_exists():
                return
            result = resolve_check_result(
                installed_release_id(), outcome.release, outcome.failure)
            self._finish_checking()
            if outcome.release is not None:
                # Erfolgreich geprüft (auch wenn nichts Neues da ist): das
                # Datum gilt wie beim Tray-Check auch für den Hintergrund-Check.
                self._settings.set("last_update_check_at", today_iso())
                self._last_check_label.config(text=last_check_line(today_iso()))
                if result["persist"]:
                    self._settings.set_many(result["persist"])
            if self._updating:
                # Installieren wurde während der Prüfung angeklickt: dessen
                # Fortschritt bleibt in der Statuszeile, und kein stiller
                # Download startet daneben.
                return
            if outcome.release is None:
                # Gescheitert: die Warnung in der Statuszeile, der letzte
                # Stand bleibt stehen.
                self._render(failed_view(self._view, result["status_text"]))
                return
            version = result["changelog_version"]
            text = (cached_changelog(self._settings.get(UPDATE_CACHE_KEY), version)
                    if version else None)
            self._render(self._with_ready(updates_view(outcome.release, result, text)))
            if self._latest_release is not None:
                # Derselbe Check, der den Nutzer über den Knopf informiert,
                # löst bei aktivem Häkchen zusätzlich den stillen
                # Hintergrund-Download aus — kein eigener Timer (Regel 1 aus
                # dem Design: "vorhandener Update-Check").
                self._maybe_start_auto_update(self._latest_release)

        self._runner.run(fn, on_done)

    def _open_latest_download(self):
        # `set_button_style` graut den Knopf nur optisch aus, die
        # Bindung feuert weiter (s. dessen Docstring) — der Guard hier ist
        # das, was einen zweiten Klick während des Downloads wirklich stoppt.
        if self._latest_release is None or self._updating:
            return
        if self._can_self_update:
            self._start_self_update(self._latest_release)
            return
        self._open_download(self._latest_release)

    def _maybe_start_auto_update(self, release):
        """Reicht den Check an die gemeinsame Auto-Update-Policy weiter
        (`auto_update.AutoUpdater`, R9) und zeigt deren Ausgang an.

        Geladen und geprüft wird dort — auch wenn der Start-Check der App
        schon lädt: dann hängt sich der Tab nur an dessen Fortschritt und
        Ausgang, statt selbst ein zweites Mal zu laden. Angewendet wird erst
        beim nächsten Beenden (`UpdateCoordinator._apply_pending_update`)."""
        outcome = self._auto_updater.maybe_start(
            release, on_progress=self._report_status,
            on_finished=self._on_auto_update_finished)
        if outcome == "pending":
            self._set_status(_STATUS_READY, "ready")
        elif outcome in ("started", "busy"):
            # Nur optisch (s. `set_button_style`) — ein Klick landet trotzdem
            # in `_start_self_update`, und dort stoppt ihn der gemeinsame
            # Guard.
            self._download_busy = True
            self._restyle_buttons()

    def _on_auto_update_finished(self, ok):
        # Der Runner ist `App._bg` und überlebt den Dialog: persistiert hat
        # der AutoUpdater bereits, hier bleibt nur die Anzeige.
        if not self.frame.winfo_exists():
            return
        self._download_busy = False
        self._restyle_buttons()
        if ok:
            self._set_status(_STATUS_READY, "ready")
        else:
            self._set_status(
                "Automatischer Download fehlgeschlagen — neuer Versuch beim "
                "nächsten Check", "failed")

    def _report_status(self, text):
        """Fortschrittstext aus dem Worker-Thread in die Statuszeile."""
        # Nie direkt ans Widget. Analog App._marshal_to_ui (ui.py) werden
        # Einplanen UND Ausführen gegen TclError abgesichert: schließt der
        # Nutzer den Einstellungen-Dialog während des Downloads, existiert
        # self._status_label beim Feuern nicht mehr, und der TclError liefe
        # sonst ungefangen in Tkinters report_callback_exception — das dieses
        # Projekt global auf ein sichtbares Fehler-Popup legt
        # (logging_setup.py). Der Fortschritt feuert pro 1-MB-Chunk, bei
        # einem ~65-MB-Asset also dutzende Male, während der Download im
        # Hintergrund weiterläuft — ohne Guard dutzende Popups.
        def apply_text():
            try:
                self._set_status(text)
            except tk.TclError:
                pass  # Dialog schon zu, die Meldung hat kein Ziel mehr
        try:
            self.frame.after(0, apply_text)
        except tk.TclError:
            pass  # Dialog schon zu, das Einplanen selbst hat kein Ziel mehr

    def _start_self_update(self, release):
        """Laden, prüfen, installieren — der Ein-Klick-Weg.

        Reihenfolge mit Absicht: `plan_update` stellt ALLE Abbruchgründe
        fest, bevor ein Byte fliesst. Ein halb geladenes Update, das dann an
        einer Kleinigkeit scheitert, wäre die schlechtere Erfahrung.
        """
        plan = plan_update(
            release, platform.system(), platform.machine(),
            getattr(sys, "frozen", False),
            os.environ.get("APPIMAGE", ""), sys.executable)
        if isinstance(plan, UpdateBlocked):
            themed_showerror(
                self.frame.winfo_toplevel(), "Update nicht möglich",
                plan.reason)
            self._open_download(release)
            return

        if not self._auto_updater.acquire_manual():
            # Der stille Download (Start-Check der App oder dieser Tab) läuft
            # schon. Ein zweiter daneben liesse beim sofortigen Installieren
            # den halben stillen Download in %TEMP% zurück (R9).
            self._set_status("Update wird bereits im Hintergrund geladen …")
            return

        # ACHTUNG: `set_button_style` ändert NUR die Optik — die Klick-Bindung
        # bleibt aktiv. Der Callback muss deshalb selbst ein No-op machen,
        # siehe `self._updating`-Guard oben in `_open_latest_download`.
        self._updating = True
        self._restyle_buttons()

        # Pro Lauf ein eigener Zielname (s. `download_dest`).
        local = download_dest(platform.system(), plan.asset_name, plan.target,
                              tempfile.gettempdir())

        # Laden+Prüfen ist gemeinsamer Kern mit dem stillen Automatik-Pfad
        # (`auto_update.AutoUpdater`) — beide rufen dieselbe Funktion in
        # self_update.py, damit die beiden Abläufe nicht auseinanderlaufen.
        def work():
            return download_and_verify_update(
                plan, local, on_progress=self._report_status)

        def done(result):
            self._auto_updater.release_manual()
            # `alive` statt eines frühen `return`: der Runner ist `App._bg`
            # und überlebt den Dialog — ein ~65-MB-Download läuft nach dem
            # Schliessen des Einstellungen-Dialogs fertig. Was dann mit der
            # Datei geschieht, entscheidet `manual_outcome`.
            ok = not isinstance(result, str)
            outcome = manual_outcome(ok, bool(self.frame.winfo_exists()))
            if outcome == "log":
                # `download_and_verify_update` hat seine Datei bereits selbst
                # weggeräumt, und für eine Meldung ist niemand mehr da.
                logging.getLogger(__name__).info(
                    "Update abgebrochen (Dialog bereits zu): %s", result)
                return
            if outcome == "show_error":
                self._fail_update(result)
                return
            if outcome == "discard":
                logging.getLogger(__name__).info(
                    "Update verworfen: der Dialog wurde während des "
                    "Downloads geschlossen")
                discard_download(result.path)
                return
            self._set_status("Installiere …")
            self._apply(plan, result.path, result.sha256)

        self._runner.run(work, done)

    def _fail_update(self, message):
        """Bricht den laufenden Update-Versuch ab: Guard und beide Knöpfe
        wieder hoch, Fehlermeldung zeigen.

        EIN Ausstiegspunkt für alle Fehlerpfade nach dem Setzen von
        `self._updating = True` (Download-/Prüf-Fehler in `done()` UND
        Anwenden-Fehler in `_apply`) — sonst bleibt der Guard in
        `_open_latest_download` für den Rest der Dialog-Session auf `True`
        hängen und blockt jeden weiteren Klick, während "Jetzt prüfen"
        zusätzlich optisch tot bliebe."""
        self._updating = False
        self._restyle_buttons()
        self._set_status("Update fehlgeschlagen", "failed")
        themed_showerror(
            self.frame.winfo_toplevel(), "Update fehlgeschlagen", message)

    def _apply(self, plan, local, expected_sha256):
        """Anwenden und die App beenden bzw. neu starten.

        Erneut geprüft wird hier bewusst, UNMITTELBAR bevor installiert
        wird — dieselbe Prüfung wie in `UpdateCoordinator._apply_pending_update`, aus
        demselben Grund: unter Windows startet `apply_windows` den Helfer nur
        ab und beendet diesen Prozess sofort danach, installiert wird also
        asynchron, NACHDEM die App schon weg ist. Was zwischen Download-Ende
        und diesem Aufruf mit der Datei passiert ist (Aufräum-Tool,
        Virenscanner, jemand mit einem Editor), sieht sonst niemand mehr —
        und M9 verlangt, dass nur installiert wird, was geprüft ist.

        Was diese Prüfung ausdrücklich NICHT mehr abzuwehren hat, ist ein
        zeitgleicher stiller Automatik-Download: seit `download_dest` jedem
        Lauf einen eigenen Zielnamen gibt, können sich die beiden Wege gar
        nicht mehr in derselben Datei begegnen. Eine Prüfung hätte dieses
        Rennen ohnehin nie schließen können — sie liegt VOR dem
        Zeitfenster, nicht darin.
        """
        if not os.path.exists(local) or not verify_file(local, expected_sha256):
            discard_download(local)
            self._fail_update(
                "Die geladene Datei ist nicht mehr vorhanden oder wurde "
                "zwischenzeitlich verändert. Bitte erneut versuchen.")
            return

        # Ein vom Automatik-Lauf vorbereitetes Update wird HIER sofort
        # angewendet (Sofort-Ablauf gewinnt gegen "beim Beenden") — ohne
        # Aufräumen würde UpdateCoordinator._apply_pending_update beim nächsten
        # regulären Beenden dieselbe, längst installierte Datei erneut
        # anzuwenden versuchen.
        pending = self._settings.get("pending_update_path")
        if pending and pending != local:
            # Seit `download_dest` trägt jeder Lauf einen eigenen Namen: die
            # still vorbereitete Datei ist eine ANDERE als die eben geladene
            # und würde sonst als ~65-MB-Leiche liegen bleiben, weil sie
            # kein späterer Lauf mehr überschreibt.
            discard_download(pending)
        self._settings.set_many({"pending_update_path": "",
                                 "pending_update_sha256": "",
                                 "pending_update_release_id": ""})
        if platform.system() == "Windows":
            # restart=True: der Nutzer hat eben geklickt und will
            # weiterarbeiten (Gegenstück: der Beenden-Weg in ui.py).
            if not apply_windows(plan.target, local, os.getpid(), True):
                # Wie im apply_linux-Zweig unten: pending_update_* ist zwei
                # Zeilen weiter oben geleert, es gibt danach KEINE Referenz
                # mehr auf diese Datei — ohne Aufräumen bleiben ~65 MB
                # dauerhaft im %TEMP% (die Zusage steht im Docstring von
                # `download_dest`).
                discard_download(local)
                self._fail_update("Der Update-Helfer ließ sich nicht starten.")
                return
            self.frame.winfo_toplevel().quit()
            return

        error = apply_linux(plan.target, local)
        if error is not None:
            # Die heruntergeladene Datei blieb sonst neben der AppImage
            # liegen — halbe/nicht-übernommene Downloads bleiben in diesem
            # Projekt an keiner Stelle bewusst zurück (s. download_to,
            # verify_file oben).
            discard_download(local)
            self._fail_update(error)
            return
        os.execv(plan.target, [plan.target])

    def _open_download(self, release):
        url = pick_asset_url(
            release.assets, platform.system(), release.version,
            platform.machine(),
        ) or release.html_url
        webbrowser.open(url)
