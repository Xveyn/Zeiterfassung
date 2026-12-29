# src/ui.py
import tkinter as tk
from tkinter import messagebox
import ctypes
import datetime
import logging
import os
import platform
import subprocess
import sys
import threading
import time
from src.time_utils import (
    format_iso_date, get_week_dates, utc_now_iso,
)

from src.version import VERSION, installed_release_id, version_label

from src.background_tasks import BackgroundTaskRunner
from src.api_routes import ApiContext
from src.api_service import ApiService, RefreshCoalescer
from src.devices import default_device_name
from src.mobile_pairing import PairingSession
from src.mobile_reminders import phone_covers, sync_times
from src.mobile_routes import MobileContext
from src.mobile_service import MobileService
from src.unpair_notice import unpair_notice_channel, unpair_notice_text, unpair_toast_text
from src.relay_service import RelayService
from src.weekly_limit import format_limit_warnings
from src.reservations import reservations_active
from src.repair_notice import (
    RESERVATIONS, SICK, STORAGE, VACATIONS, collect_repairs, repair_log_text, repair_notice_text,
    repair_toast_text,
)
from src.grid_renderer import GridRenderer
from src.slot_order import normalize_mode, ordered
from src.paths import get_resource_path, relaunch_command, relaunch_env
from src.mail import friendly_token_message
from src import dpi, keyring_store, removal, secret_migration
from src.topmost_relief import TopmostRelief, activity_hook
from src.sync_orchestrator import classify_sync_error, SyncOrchestrator
from src.scale_banner import ScaleBanner
from src.scale_watch import ScaleWatcher, may_auto_restart
from src.update_banner import UpdateBanner
from src.update_coordinator import UpdateCoordinator
from src.reminder_scheduler import ReminderScheduler
from src.send_reminder_scheduler import SendReminderScheduler
from src.dialogs.entry_dialog import open_entry_dialog
from src.dialogs.sick_dialog import open_sick_dialog
from src import sick_view
from src.dialogs.send_dialog import open_send_dialog
from src.dialogs.settings_dialog import open_settings_dialog
from src.tooltip import attach_tooltip
from src.ui_queue import UiQueue
from src.theme import (
    BG, ACCENT, TEXT, TEXT_MUTED,
    FONT_HEADER, FONT_FOOTER, FONT_SMALL, apply_dark_titlebar, restore_app_focus, themed_askyesno, themed_ask_action, themed_ask_delete_choice, themed_showerror, themed_showinfo,
    themed_showwarning,
    icon_button, secondary_button, set_toggle_active, toggle_button,
    STRAY_CLICK_GUARD_S, _stray_click_suppressed,
)


def _delete_action(slots, selected, prefix):
    """Entscheidet beim Rechtsklick-Löschen, was mit einem Typ (Arbeitszeit
    bzw. Reservierung) passiert.

    `selected` ist die Menge angehakter Keys; pro Typ entweder '<prefix>:all'
    (ganzer Typ) oder '<prefix>:<index>' (einzelne Slots). Liefert (action,
    keep): 'none' (Typ nicht betroffen) / 'delete' (Tag-Typ ganz löschen) /
    'save' (mit den verbleibenden Slots überschreiben)."""
    keys = {k for k in selected if k.startswith(prefix + ":")}
    if not keys:
        return "none", None
    if f"{prefix}:all" in keys:
        return "delete", None
    keep = [s for i, s in enumerate(slots) if f"{prefix}:{i}" not in keys]
    if not keep:
        return "delete", None
    return "save", keep


def _sick_delete_option(block):
    """Die Löscheinheit der Krankheit: immer der ganze Block."""
    return sick_view.delete_key(block), sick_view.block_label(block)


def _apply_sick_selection(selected, sick, sick_store):
    """Löscht den Krankheitsblock, wenn seine Einheit gewählt ist; True, wenn
    gelöscht wurde."""
    if sick is None or sick_view.delete_key(sick) not in selected:
        return False
    sick_store.delete_days(sick.days)
    return True


def _delete_units(entry_slots, res_slots, vacation, sick, slot_order="chrono"):
    """Die löschbaren Einheiten eines Tages als (Schlüssel, Beschriftung):
    Ist-Slots, Reservierungs-Slots, die Urlaubsperiode und der Krankheitsblock
    (die beiden Letzten immer als Ganzes)."""
    options = _delete_options(entry_slots, "entry", "Arbeitszeit",
                              GridRenderer._fmt_slot_line, slot_order)
    options += _delete_options(
        res_slots, "reservation", "Reservierung",
        lambda s: GridRenderer._fmt_slot_line(s, with_pause=True), slot_order)
    if vacation is not None:
        # Einzelne Tage aus der Mitte herauszubrechen würde die days-Invariante
        # (lückenlos von from bis to) verletzen; Korrekturen laufen über den
        # Verwaltungs-Dialog.
        spanne = (f"{format_iso_date(vacation['from'])} – "
                  f"{format_iso_date(vacation['to'])}")
        options.append((f"vacation:{vacation['id']}",
                        f"Urlaub „{vacation['name']}“ ({spanne})"))
    if sick is not None:
        options.append(_sick_delete_option(sick))
    return options


def _single_delete_question(key, date_de, vacation, sick):
    """(Art, Frage) der Bestätigung, wenn der Tag genau eine Einheit hat."""
    if key.startswith("entry"):
        return "Arbeitszeit", f"Arbeitszeit für {date_de} löschen?"
    if key.startswith("reservation"):
        return "Reservierung", f"Reservierung für {date_de} löschen?"
    if key.startswith("sick:"):
        assert sick is not None
        return "Krankheit", f"{sick_view.block_label(sick)} komplett löschen?"
    assert vacation is not None
    return "Urlaub", (f"Urlaub „{vacation['name']}“ "
                      f"({format_iso_date(vacation['from'])} – "
                      f"{format_iso_date(vacation['to'])}) komplett löschen?")


def _delete_options(slots, prefix, label, fmt, slot_order="chrono"):
    """Löschbare Einheiten eines Typs: ein Slot = der Typ als Ganzes, sonst je
    Slot eine Zeile. Angezeigt wird im eingestellten Slot-Modus (#520), der Schlüssel trägt
    aber den Index in der **gespeicherten** Liste — darauf rechnet
    `_delete_action`."""
    if not slots:
        return []
    if len(slots) == 1:
        return [(f"{prefix}:all", label)]
    return [(f"{prefix}:{i}", f"{label}  {fmt(s)}") for i, s in ordered(slots, slot_order)]


class App:
    def __init__(self, root, storage, settings, base_path=".", conflicts_store=None,
                 reservation_store=None, single_instance=None,
                 data_lock=None, sync_guard=None, webhook_store=None,
                 vacation_store=None, smtp_store=None, mobile_store=None, mobile_keys=None,
                 mobile_relay_store=None, mobile_box_store=None,
                 mobile_box_cursor=None, sick_store=None):
        self.root = root
        self.storage = storage
        self.settings = settings
        self._single_instance = single_instance
        self.base_path = base_path
        self.conflicts_store = conflicts_store
        self.reservation_store = reservation_store
        self.vacation_store = vacation_store
        self.sick_store = sick_store
        self._data_lock = data_lock      # geteilter Store-RLock (Audit H1)
        self._sync_guard = sync_guard    # Sync-Re-Entrancy-Guard (Audit H2)
        self._removal = removal.RemovalState()   # „Zeiterfassung entfernen“ (#50)
        # Worker legen ihre Callbacks hier ab statt root.after aufzurufen: vor
        # der Mainloop wirft das RuntimeError (Xveyn#244). Der Poll läuft ab
        # jetzt, noch vor dem ersten Worker.
        self._ui_queue = UiQueue()
        self._ui_queue.start(self.root.after)
        # Gerätelokale Webhook-Konfiguration; None bedeutet „Feature nicht
        # verfügbar" und wird von den Dialogen wie eine leere Liste behandelt.
        self._webhook_store = webhook_store
        # Gerätelokale SMTP-Konten; None bedeutet ebenso „Feature nicht
        # verfügbar" (wie beim webhook_store).
        self._smtp_store = smtp_store
        self.root.title(f"Zeiterfassung v{version_label()}")
        self.root.configure(bg=BG)
        apply_dark_titlebar(self.root)

        # Win32-Fenster-/Taskbar-Identität nur unter Windows (Audit N21) — die
        # AUMID-/DisplayName-Registry-Schritte sind auf macOS/Linux ohnehin
        # No-ops (ctypes.windll/winreg fehlen), das Gate macht das explizit.
        if platform.system() == "Windows":
            self._setup_windows_app_identity()
        self._setup_window_icon(get_resource_path())

        self.root.resizable(False, False)
        self._init_view_state()

        self._tray = None
        self._bg = BackgroundTaskRunner(
            self._marshal_to_ui, self.settings, self.base_path,
            self.reservation_store, self._calendar_push_active, self.storage,
            data_lock=data_lock,
            vacation_store=self.vacation_store,
        )
        self._sync = SyncOrchestrator(
            self.root, self.storage, self.settings, self.conflicts_store,
            self.base_path, self._bg, self._refresh, lambda: self._tray,
            data_lock=data_lock, sync_guard=sync_guard, sick_store=sick_store,
        )
        # Lokale HTTP-API (#92): Lebenszyklus samt Token-Laden im Worker. Der
        # Dienst startet nur bei `api_enabled`; lesende Routen halten keinen
        # Lock, schreibende prüfen und speichern unter dem geteilten `data_lock`
        # und melden die Änderung über den Marshal (der Server-Thread berührt nie
        # ein Widget).
        # Viele API-Schreibzugriffe nacheinander lösen nur EINEN Refresh aus.
        self._api_refresh = RefreshCoalescer(self._marshal_to_ui, self._refresh)
        self._api = ApiService(
            self.settings, self.base_path,
            ApiContext(storage=self.storage, settings=self.settings,
                       app_version=installed_release_id,
                       data_lock=self._data_lock,
                       conflicts_store=self.conflicts_store,
                       vacation_store=self.vacation_store,
                       sick_store=self.sick_store,
                       reservation_store=self.reservation_store,
                       on_reservations_change=self._on_remote_calendar_data_changed,
                       on_vacations_change=self._on_remote_calendar_data_changed,
                       on_change=self._api_refresh.request),
            run=self._bg.run)
        # Handy-Instanz (#221): gleiche Bauart wie die lokale API, aber im LAN und mit
        # Gerätetoken. Ohne Store (Tests, Alt-Aufrufer) gibt es sie nicht. Teilt sich
        # den Coalescer: ein Schwung Abgleiche löst nur EINEN Refresh aus. Der Dienst
        # startet nur bei `mobile_enabled`.
        self._mobile = None
        if mobile_store is not None and mobile_keys is not None:
            self._mobile = MobileService(
                self.settings,
                MobileContext(
                    pairing=PairingSession(), devices=mobile_store,
                    devices_lock=threading.RLock(), keys=mobile_keys, storage=self.storage,
                    settings=self.settings, conflicts_store=self.conflicts_store,
                    base=self.base_path,
                    desktop_name=lambda: self.settings.get("device_name") or default_device_name(),
                    data_lock=self._data_lock, sync_guard=self._sync_guard,
                    reservation_store=self.reservation_store,
                    sick_store=self.sick_store, vacation_store=self.vacation_store,
                    relay_store=mobile_relay_store,
                    on_change=self._api_refresh.request,
                    on_reservations_change=self._on_remote_calendar_data_changed,
                    on_unpaired=self._on_mobile_unpaired),
                run=self._bg.run)
        # Relay-Abgleich (#358): braucht den Kontext der Handy-Instanz, deshalb erst
        # danach. Ohne Handy-Instanz oder einen der beiden Stores gibt es ihn nicht.
        self._relay = None
        if (self._mobile is not None and mobile_box_store is not None
                and mobile_box_cursor is not None):
            self._relay = RelayService(
                self.settings, self._mobile.context, mobile_box_store,
                mobile_box_cursor, run=self._bg.run)
            self._mobile.set_box_cleanup(self._relay.forget_devices)
            self._mobile.set_lan_pair_hook(self._relay.release_after_lan_pairing)
        self._renderer = GridRenderer(
            self.root, self.storage, self.settings, self.reservation_store,
            self.conflicts_store, self._open_dialog, self._delete_day,
            self._reservations_active,
            vacation_store=self.vacation_store, sick_store=self.sick_store,
        )
        self._relay_store = mobile_relay_store
        self._reminders = ReminderScheduler(
            self.root, self.settings, self.storage,
            self.reservation_store, lambda: self._tray,
            phone_covers=self._phone_covers,
        )
        self._send_reminders = SendReminderScheduler(
            self.root, self.settings, lambda: self._tray,
            reservation_store=self.reservation_store,
            phone_covers=self._phone_covers,
        )
        self._update_banner = UpdateBanner(
            self.root, self.settings, lambda: self._renderer.grid_container,
            on_resize=self._renderer.repin_geometry,
            on_open_updates_tab=lambda: self._open_settings(initial_tab="updates"))
        # Monitorwechsel (Xveyn#201): Hinweis statt Neustart von selbst.
        self._scale_banner = ScaleBanner(
            self.root, lambda: self._renderer.grid_container,
            on_restart=self.restart_for_scaling,
            on_resize=self._renderer.repin_geometry)
        self._scale_mismatch = False
        self._scale_retry_id = None
        self._started_at = time.monotonic()
        self._scale_watch = ScaleWatcher(
            self.root, dpi.system_scale_changed, self._on_scale_mismatch)
        # Update-Lebenszyklus (R11): Start-Check, Toast/Banner, Tray-Check,
        # Anwenden beim Beenden — und der AutoUpdater (R9) für den
        # Einstellungsdialog. Den Banner baut die App, weil er an root und
        # am Renderer hängt; der Coordinator bekommt ihn fertig. Gebaut wird
        # er hier, vor `_apply_tray_setting()`: der Tray-Eintrag „Nach
        # Updates suchen" liest `self._updates` beim Klick im pystray-Thread
        # — vorher gäbe ein Klick in diesem Fenster einen `AttributeError`.
        self._updates = UpdateCoordinator(
            self.settings, self._bg, self._update_banner, lambda: self._tray)
        self._build_header()
        self._renderer.build_grid(self.root)
        self._build_footer()
        self._renderer.attach_labels(self.header_label, self.footer_label)
        self._sync.attach_widgets(
            self.sync_button, self.sync_status_label, self._next_button)
        attach_tooltip(self.sync_status_label, self._sync.status_tooltip)
        self._sync.update_status_label()
        # Tages-Tick: hält das ✓/⚠ aktuell, wenn die App über Mitternacht
        # offen bleibt (s. SyncOrchestrator.poll_day_change).
        self._sync.start_day_watch()
        # Nur Linux: unter Windows liest ein Neustart denselben Systemwert
        # (Xveyn#493), unter macOS löst das System die Skalierung selbst.
        if platform.system() == "Linux":
            self._scale_watch.start()
        # „Immer im Vordergrund" fällt kurz, solange der Schlüsselbund fragt
        # (Xveyn#186). Vor dem ersten Zugriff registrieren: der kommt gleich
        # unten beim Token-Refresh, wenn der Schlüsselbund meist noch zu ist.
        self._topmost_relief = TopmostRelief(
            self._set_topmost,
            lambda: bool(self.settings.get("always_on_top")),
            self.root.after, self.root.after_cancel)
        keyring_store.set_activity_hook(
            activity_hook(self._marshal_to_ui, self._topmost_relief))
        self._apply_always_on_top()
        self._apply_tray_setting()
        self._apply_reminder_setting()
        self._apply_send_reminder_setting()
        self._apply_api_setting()
        self._apply_mobile_setting()
        self.root.bind("<Left>", lambda e: self._navigate(-1))
        self.root.bind("<Right>", lambda e: self._navigate(+1))
        # Tab schaltet zwischen Monat- und Wochenansicht. "break" verhindert
        # die Default-Focus-Traversal, die sonst zwischen den Toggle-Buttons
        # springen würde und das Toggle visuell zerschießt.
        self.root.bind("<Tab>", self._on_tab_toggle_view)
        # Vor dem ersten echten Refresh: alle 4 Kombinationen
        # (view × show_weekend) einmal in den Backbuffer rendern, max reqwidth
        # observen. Das Fenster ist noch nicht gemappt (mainloop nicht
        # gestartet) — keine sichtbaren Zwischenzustände.
        self._renderer.measure_max_width(
            self.view_mode, self.year, self.month, self.iso_year, self.current_week)
        self._refresh()
        self._bg.refresh_token(
            on_auth_error=lambda msg: themed_showinfo(
                self.root, *friendly_token_message(msg)),
            # Catch-all-Zweig: nativ und mit Traceback (Konvention
            # „bekannt-themed / unerwartet-nativ“, s. CLAUDE.md) — ein themed
            # Dialog baut selbst Tk-Widgets auf und ist im gestörten Zustand
            # die unzuverlässigere Schicht.
            on_error=lambda tb: messagebox.showerror(
                "Gmail-Anmeldung konnte nicht erneuert werden",
                "Beim Erneuern der Gmail-Anmeldung ist ein unerwarteter "
                f"Fehler aufgetreten:\n\n{tb}\n\n"
                "Beim nächsten Senden fragt die App nach einer neuen Freigabe.",
                parent=self.root,
            ),
            # Erst NACH dem Start-Refresh: beide schreiben token.json (#101).
            on_finished=lambda: self._bg.migrate_secrets(
                self._webhook_store, self._on_secrets_migrated),
        )
        self._bg.fetch_sender_email()
        # Erst in der Hauptschleife: main() minimiert das Fenster (--minimized) erst
        # NACH App(); ein Dialog hier liefe modal mitten im Aufbau, vor dem Mappen.
        self.root.after(300, self._notify_repairs)
        self._updates.start()
        self._bg.reconcile_on_start(on_ok=self._on_reconcile_start_done)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_windows_app_identity(self):
        """Setzt die AppUserModelID und registriert den Toast-DisplayName
        (Windows-only, aus __init__ extrahiert — Audit N21).

        Die AUMID bleibt bewusst die stabile, namespaced ID — Windows knüpft
        Taskbar-Pins und Fenster-Gruppierung daran; ein Wechsel würde
        bestehende Pins beim Update lösen. Den lesbaren Absender-Namen für
        Toast-Benachrichtigungen (inkl. dynamischer Version) registrieren wir
        separat als DisplayName unter dem AUMID-Registry-Key — den greift
        Windows für die Toast-Attribution, ohne die AUMID selbst zu ändern.
        Jeder Schritt ist einzeln gegen Fehler abgesichert."""
        app_aumid = "margenheld.zeiterfassung"
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_aumid)
        except Exception:
            # Best-Effort (s. Docstring): ohne AUMID gruppiert Windows die
            # Fenster nur anders — kein Grund, den Start abzubrechen.
            pass
        try:
            import winreg
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                rf"Software\Classes\AppUserModelId\{app_aumid}",
            ) as _aumid_key:
                winreg.SetValueEx(
                    _aumid_key, "DisplayName", 0, winreg.REG_SZ,
                    f"Zeiterfassung v{VERSION}",
                )
        except Exception:
            # Best-Effort (s. Docstring): ohne DisplayName zeigt der Toast
            # den rohen AUMID als Absender an, mehr passiert nicht.
            pass

    def _setup_window_icon(self, resource_path):
        """Setzt App-/Taskbar-Icon (aus __init__ extrahiert — Audit N21).

        Unter Windows das .ico als Tk-Default (`wm iconbitmap -default`), damit
        künftige Toplevels (Settings, Entry, …) es erben statt des Tk-Default-
        Feder-Icons; zusätzlich das .png als iconphoto auf allen Plattformen."""
        ico_path = os.path.join(resource_path, "assets", "app-icon.ico")
        png_path = os.path.join(resource_path, "assets", "app-icon.png")
        if platform.system() == "Windows" and os.path.exists(ico_path):
            self.root.iconbitmap(default=ico_path)
        if os.path.exists(png_path):
            # Seit dem Umstieg auf get_resource_path() (statt get_base_path())
            # ist dieser Zweig auf macOS/Linux erstmals erreichbar — vorher
            # zeigte os.path.exists(png_path) dort immer False. Ein fehlendes
            # oder kaputtes PNG darf trotzdem nie den Start verhindern (analog
            # theme.apply_app_icon): degradiert auf "kein Fenster-Icon".
            try:
                icon = tk.PhotoImage(file=png_path)
                self.root.iconphoto(True, icon)
                self._icon_ref = icon
            except tk.TclError:
                pass

    def _init_view_state(self):
        """Initialer Kalender-View-Zustand aus dem heutigen Datum (aus __init__
        extrahiert — Audit N21): Jahr/Monat + Monatsansicht, ISO-Jahr/-Woche."""
        today = datetime.date.today()
        self.year = today.year
        self.month = today.month
        self.view_mode = "month"  # "month" or "week"
        iso = today.isocalendar()
        self.iso_year = iso[0]
        self.current_week = iso[1]

    def _phone_covers(self, kind, date_str=None):
        """Darf der Desktop-Toast dieser Art entfallen, weil das Handy die Erinnerung bekommt (#331)?
        `date_str` ist der Tag der Reservierung, an der sie hängt. Ob an eine Reservierung erinnert
        wird, hängt auch an der Ist-Zeit des Tages (erfasste Kategorien entfallen); deshalb zählt dort
        deren letzte Änderung mit, auch das Löschen. Liest nur Speicher (läuft im UI-Thread)."""
        if self._mobile is None or self._relay_store is None:
            return False
        stamps = []
        if date_str is not None:
            stamps.append(self.reservation_store.stamp(date_str) if self.reservation_store is not None else "")
            entry = self.storage.get_all_raw().get(date_str) if kind == "reservation" else None
            if entry is not None:
                stamps.append(entry.get("modified_at") or "")
        return phone_covers(self.settings, sync_times(self._mobile.list_devices(), self._relay_store.known_ids()),
                            kind, now=utc_now_iso(), stamps=stamps)

    def _reservations_active(self):
        """True, wenn Reservierungen angezeigt/bearbeitet werden dürfen: ein
        Store existiert UND der Nutzer hat sie in den Einstellungen
        eingeschaltet (`reservations_enabled`). Unabhängig vom Google-Kalender
        — der gleicht sie nur optional ab."""
        return reservations_active(self.reservation_store, self.settings)

    def _active_reservation_store(self):
        """Der Reservierungs-Store für Dialoge — `None`, wenn Reservierungen
        aus sind (dann zeigen und prüfen die Dialoge keine)."""
        return self.reservation_store if self._reservations_active() else None

    def _calendar_push_active(self):
        """True, wenn der Google-Kalender-Abgleich läuft (Reservierungen,
        sofern an, und Urlaub)."""
        return bool(self.settings.get("gcal_enabled"))

    def _on_reconcile_done(self, result):
        if not result.get("ok"):
            error = result.get("error", "?")
            if classify_sync_error(error) == "auth":
                themed_showinfo(
                    self.root,
                    "Google-Verbindung abgelaufen",
                    "Die Änderung wurde lokal gespeichert. Der "
                    "Kalender-Abgleich ist fehlgeschlagen, weil die Verbindung "
                    "zu Google abgelaufen oder widerrufen wurde.\n\nBitte "
                    "verbinde die App in den Einstellungen neu (Google-Kalender "
                    "aus- und wieder einschalten). Der Abgleich wird danach "
                    "automatisch nachgeholt.",
                )
            elif classify_sync_error(error) == "keyring":
                themed_showinfo(
                    self.root,
                    "Schlüsselbund nicht erreichbar",
                    "Die Änderung wurde lokal gespeichert. Der Kalender-Abgleich "
                    "ist fehlgeschlagen, weil der Schlüsselbund des "
                    "Betriebssystems gerade nicht antwortet.\n\nEr wird beim "
                    "nächsten Abgleich automatisch nachgeholt.",
                )
            else:
                messagebox.showerror(
                    "Google-Kalender-Abgleich fehlgeschlagen",
                    f"Die Änderung wurde lokal gespeichert, der Kalender-Abgleich "
                    f"ist aber fehlgeschlagen:\n\n{error}\n\n"
                    f"{result.get('tb', '')}\n\n"
                    "Der Abgleich wird beim nächsten Start erneut versucht.",
                    parent=self.root,
                )
        self._refresh()
        self._show_limit_warnings(result.get("limit_warnings"))

    def _on_reconcile_start_done(self, result):
        self._refresh()
        self._show_limit_warnings(result.get("limit_warnings"))

    def _on_secrets_migrated(self, report):
        """Einmaliger Hinweis, wenn Zugangsdaten in den Schlüsselbund
        umgezogen sind (#101). Sichtbares Fenster → Dialog; beim Start in den
        Tray (--minimized) → Toast statt Pop-up; sonst nur das Log."""
        if not report.moved_anything:
            return
        # "zoomed": maximiertes Fenster unter Windows — ebenfalls sichtbar.
        if self.root.state() in ("normal", "zoomed"):
            title, text = secret_migration.notice(report, platform.system())
            themed_showinfo(self.root, title, text)
        elif self._tray is not None:
            self._tray.notify(secret_migration.toast_text(report))
        else:
            logging.getLogger(__name__).info(
                "Zugangsdaten in den Schlüsselbund umgezogen")

    def _on_mobile_unpaired(self, device_id, name):
        """Ein Handy hat sich getrennt (#499). Kommt aus einem Server-/Relay-Thread, die
        Anzeige läuft deshalb auf dem UI-Thread."""
        self._marshal_to_ui(lambda: self._show_unpair_notice(device_id, name))

    def _show_unpair_notice(self, device_id, name):
        """Dialog / Tray-Toast / nur Log, wie `_on_secrets_migrated`. Jeder Zweig fängt seinen
        Fehler: der Widerruf ist geschrieben, ein defekter Tray oder ein zerstörtes Fenster darf
        daraus nichts machen. Ins Log nur die ID, nie der Name."""
        log = logging.getLogger(__name__)
        channel = unpair_notice_channel(
            window_visible=self.root.state() in ("normal", "zoomed"),
            tray_available=self._tray is not None)
        try:
            if channel == "dialog":
                title, text = unpair_notice_text(name)
                themed_showinfo(self.root, title, text)
            elif channel == "toast":
                self._tray.notify(unpair_toast_text(name))
            else:
                log.info("Handy %s hat sich getrennt", device_id)
        except Exception:
            log.warning("Hinweis zur Abmeldung von Handy %s nicht angezeigt", device_id, exc_info=True)

    def _notify_repairs(self):
        """Einmaliger Hinweis, wenn Stores beim Laden repariert wurden (#242, #486),
        damit Verschwundenes auf die Sicherung zeigt: einer für alle Stores. Wie
        `_on_secrets_migrated`: Dialog / Tray-Toast / nur Log."""
        repairs = collect_repairs((
            (STORAGE, self.storage), (RESERVATIONS, self.reservation_store),
            (VACATIONS, self.vacation_store), (SICK, self.sick_store)))
        if not repairs:
            return
        if self.root.state() in ("normal", "zoomed"):
            themed_showwarning(self.root, *repair_notice_text(repairs))
        elif self._tray is not None:
            self._tray.notify(repair_toast_text(repairs))
        else:
            logging.getLogger(__name__).info("%s", repair_log_text(repairs))

    def _show_limit_warnings(self, warnings):
        if not warnings:
            return
        themed_showwarning(
            self.root, "Wochenlimit überschritten",
            "Der Kalender-Import betrifft Wochen über dem konfigurierten "
            f"Werkstudenten-Limit:\n\n{format_limit_warnings(warnings)}\n\n"
            "Grobe Näherung, keine rechtliche Bewertung.",
        )

    # Kopf- und Fußzeile bestimmen die Fensterhöhe mit: ändert sich ihre höchste Schrift,
    # gehört `theme/geometry._scaling_height` nachgezogen.
    def _build_header(self):
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(fill=tk.X, padx=10, pady=(10, 0))
        self.header_frame = frame

        # H\u00f6hen-Anker: leeres Label mit FONT_HEADER. H\u00e4lt die Header-Reihe auf
        # konstanter H\u00f6he (= Lineh\u00f6he von FONT_HEADER), damit Toggle- und
        # Icon-Buttons beim View-Wechsel nicht vertikal springen \u2014 das
        # header_label wechselt zwischen 16pt (Monat) und 12pt (Woche), und
        # die Reihenh\u00f6he folgt sonst dem gr\u00f6\u00dften Kind.
        tk.Label(frame, text="", font=FONT_HEADER, bg=BG, width=0).pack(side=tk.LEFT)

        prev_button = icon_button(frame, "\u2039", lambda: self._navigate(-1))
        prev_button.pack(side=tk.LEFT)
        # Callable statt festem Text: derselbe Button blättert im Monatsmodus
        # Monate und im Wochenmodus Wochen (s. _navigate) — der Text entsteht
        # daher erst beim Hovern.
        attach_tooltip(
            prev_button,
            lambda: "Vorheriger Monat" if self.view_mode == "month"
            else "Vorherige Woche",
        )

        toggle_frame = tk.Frame(frame, bg=BG)
        toggle_frame.pack(side=tk.LEFT, padx=10)

        self.btn_month = toggle_button(
            toggle_frame, "Monat", lambda: self._set_view("month"), active=True,
        )
        self.btn_month.pack(side=tk.LEFT, padx=(0, 1))

        self.btn_week = toggle_button(
            toggle_frame, "Woche", lambda: self._set_view("week"), active=False,
        )
        self.btn_week.pack(side=tk.LEFT)

        # header_label steht im pack-Fluss und füllt (expand) den freien Bereich
        # zwischen Toggle- und Sync-Gruppe; der Text sitzt darin mittig. Font und
        # width setzt _refresh() je View — die fixe Zeichen-Breite verhindert
        # Pack-Reflow beim Textwechsel innerhalb derselben View, und die
        # Wochen-Variante braucht eine kleinere Schrift, weil das KW-Label sonst
        # breiter als das Fenster ist.
        #
        # Bis #94 war das Label per `place` auf die Fensterbreite zentriert (damit
        # es beim Sync-Status nicht wandert) und ein unsichtbarer Spacer trug
        # seinen Breitenbedarf in die reqwidth. Fensterzentriert braucht der Titel
        # aber 2×(Ende der Toggle-Gruppe) + Textbreite, und die zu breite
        # Wochen-Box pinnte das Fenster ~60 px über das, was Grid und Footer
        # brauchen. Preis der Umstellung: der Titel versetzt sich um die halbe
        # Breite der Sync-Gruppe, sobald sie erscheint — deren Status-Label hat
        # deshalb eine feste Breite, damit er beim Syncen nicht wandert.
        self.header_label = tk.Label(frame, text="", bg=BG, fg="#ffffff")
        self.header_label.pack(side=tk.LEFT, expand=True)

        settings_button = icon_button(
            frame, "\u2699", self._open_settings,
            fg=TEXT_MUTED, hover_fg=TEXT,
        )
        settings_button.pack(side=tk.RIGHT)
        attach_tooltip(settings_button, "Einstellungen")

        self._next_button = icon_button(frame, "\u203a", lambda: self._navigate(+1))
        self._next_button.pack(side=tk.RIGHT, padx=(0, 5))
        attach_tooltip(
            self._next_button,
            lambda: "Nächster Monat" if self.view_mode == "month"
            else "Nächste Woche",
        )

        # --- Sync-Button und Status (Multi-Device-Sync) ---
        # Widgets werden erzeugt, aber nur gepackt wenn sync_enabled. Sync
        # ist opt-in; bei deaktiviertem Sync soll der Header unver\u00e4ndert wirken.
        self.sync_button = icon_button(frame, "\u27f3", self._sync.on_sync_clicked)
        attach_tooltip(self.sync_button, "Jetzt mit Google Drive synchronisieren")
        # Feste Breite (längster Text „⚠ 10 Konflikte"): sonst wandert der
        # mittige Header-Titel, wenn der Status-Text wechselt.
        self.sync_status_label = tk.Label(
            frame, text="", bg=BG, fg=TEXT_MUTED, font=FONT_SMALL,
            width=14, anchor="e")

    def _build_footer(self):
        footer_frame = tk.Frame(self.root, bg=BG)
        footer_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        # Die reqwidth-fixierende Label-Breite setzt GridRenderer._update_footer
        # abhängig vom Stundenlohn (16 ohne, 40 mit — Details dort). Der
        # Startwert 16 gilt bis zum ersten refresh (Vorab-Messung vor mainloop).
        self.footer_label = tk.Label(
            footer_frame, text="Gesamt: 0.0h", font=FONT_FOOTER,
            bg=BG, fg=ACCENT, width=16,
        )
        self.footer_label.pack(side=tk.LEFT, expand=True)

        share_button = secondary_button(
            footer_frame, "Teilen", self._share, padx=12,
        )
        share_button.pack(side=tk.RIGHT, padx=(0, 4))
        attach_tooltip(
            share_button,
            "Arbeitszeiten und Reservierungen als Datei per Mail schicken, "
            "zum Import in eine andere Zeiterfassung",
        )

        export_button = secondary_button(
            footer_frame, "Export", self._export, padx=12,
        )
        export_button.pack(side=tk.RIGHT, padx=(0, 4))
        attach_tooltip(
            export_button,
            "Bericht für einen Zeitraum als PDF-Datei speichern",
        )

        send_button = secondary_button(
            footer_frame, "Arbeitszeiten senden", self._send, padx=12,
        )
        send_button.pack(side=tk.RIGHT, padx=(0, 4))
        attach_tooltip(
            send_button,
            "Bericht für einen Zeitraum per Mail oder Webhook versenden",
        )

    def _navigate(self, direction):
        """Blättert die Ansicht um `direction` Einheiten (-1 zurück, +1 vor):
        im Monatsmodus ±1 Monat (mit Jahreswechsel), im Wochenmodus ±7 Tage."""
        if self.view_mode == "month":
            m = self.month + direction
            if m < 1:
                self.month, self.year = 12, self.year - 1
            elif m > 12:
                self.month, self.year = 1, self.year + 1
            else:
                self.month = m
        else:
            monday = get_week_dates(self.iso_year, self.current_week)[0] \
                + datetime.timedelta(days=7 * direction)
            self.iso_year, self.current_week = monday.isocalendar()[:2]
        self._refresh()

    def _on_tab_toggle_view(self, _event=None):
        self._set_view("week" if self.view_mode == "month" else "month")
        return "break"

    def _set_view(self, mode):
        if mode == self.view_mode:
            return
        today = datetime.date.today()
        if mode == "week":
            iso = today.isocalendar()
            self.iso_year = iso[0]
            self.current_week = iso[1]
        else:
            self.year = today.year
            self.month = today.month
        self.view_mode = mode
        self._update_toggle_style()
        self._refresh()

    def _update_toggle_style(self):
        set_toggle_active(self.btn_month, self.view_mode == "month")
        set_toggle_active(self.btn_week, self.view_mode == "week")

    def _open_settings(self, initial_tab=None):
        if self._removal.active:
            return  # Entfernen läuft (#50): nichts mehr speichern
        def _on_change():
            self._refresh()
            self._sync.update_status_label()
            self._apply_always_on_top()
            self._apply_tray_setting()
            self._apply_reminder_setting()
            self._apply_send_reminder_setting()
            self._apply_api_setting()
            self._apply_mobile_setting()
            self._auto_scale_restart_tick()
            # Nach jeder Settings-Speicherung den sender_email-Fetch nochmal
            # anstoßen. Damit erscheint die Absender-Adresse automatisch nach
            # Sync-Aktivierung (frischer Token mit userinfo.email-Scope), ohne
            # dass der User den "Aktualisieren"-Button drücken muss.
            self._bg.fetch_sender_email()
        open_settings_dialog(
            self.root, self.settings, self.base_path,
            on_change=_on_change,
            runner=self._bg,
            conflicts_store=self.conflicts_store,
            storage=self.storage,
            reservation_store=self.reservation_store,
            on_request_restart=self.restart_for_scaling,
            data_lock=self._data_lock,
            sync_guard=self._sync_guard,
            webhook_store=self._webhook_store,
            vacation_store=self.vacation_store,
            on_vacation_change=self._on_vacation_change,
            smtp_store=self._smtp_store,
            on_vacation_display_change=self._refresh,
            api_service=self._api,
            mobile_service=self._mobile,
            relay_service=self._relay,
            sick_store=self.sick_store,
            on_sick_change=self._refresh,
            on_reservations_deleted=self._on_remote_calendar_data_changed,
            initial_tab=initial_tab,
            auto_updater=self._updates.auto_updater,
            month_height=self._renderer.month_height,
            on_request_removal=self.remove_application,
        )

    def _on_vacation_change(self):
        """Nach einer Urlaubsänderung den Kalender neu zeichnen und den
        Google-Kalender-Push anstoßen. `trigger_reconcile` selbst gatet auf
        `_calendar_push_active` (== gcal_enabled) — ohne Kalender-Sync
        also ein No-op."""
        self._refresh()
        self._bg.trigger_reconcile(self._on_reconcile_done)

    def _on_remote_calendar_data_changed(self):
        """Das Handy oder die lokale API hat Reservierungen oder Urlaub verändert:
        Kalender-Push anstoßen. Läuft im Server-Thread, deshalb über `_marshal_to_ui`; `trigger_reconcile` gatet selbst
        auf `gcal_enabled`. Das Neuzeichnen kommt schon über `on_change`."""
        self._marshal_to_ui(lambda: self._bg.trigger_reconcile(self._on_reconcile_done))

    def _apply_always_on_top(self):
        """Tk-übergreifender Topmost-Toggle. Funktioniert auf Windows, macOS
        und Linux (X11/Wayland mit gängigen WMs) identisch — kein OS-Sniffing
        nötig. Bei deaktivierter Option wird das Attribut explizit auf False
        gesetzt, damit ein Toggle wirklich zurücksetzt. Während eines
        Schlüsselbund-Zugriffs, der länger dauert, bleibt das Topmost aufgehoben
        (`TopmostRelief`) — ein Speichern der Einstellungen holt es nicht zurück."""
        self._set_topmost(self._topmost_relief.effective())

    def _set_topmost(self, value):
        try:
            self.root.attributes("-topmost", bool(value))
        except tk.TclError:
            # Sehr exotische WMs ohne topmost-Unterstützung — silently ignore.
            pass

    def _apply_tray_setting(self):
        """Startet oder stoppt das Tray-Icon abhängig vom Settings-Toggle.

        Ob die Plattform überhaupt eines tragen kann, entscheidet allein
        `tray.is_supported()`: Windows ja, Linux wenn die Sitzung einen
        StatusNotifierWatcher hat (#42), macOS nur mit gesetzter
        Opt-in-Env-Var, bis sein manuelles Plattform-Gate grün ist (#88).
        Sagt es nein, werden die drei Tray-abhängigen Optionen
        mit einem Hinweis wieder abgeschaltet — das Tray ist nicht nur
        Minimize-Ziel, sondern auch der einzige Toast-Kanal.

        Scheitert der Start trotz `is_supported()` (fehlende Lib im
        Frozen-Build, kein Session-Bus, kein StatusNotifierWatcher), wirft das
        Backend synchron; das wird hier gefangen, angezeigt und führt zur
        gleichen Abschaltung.
        """
        from src.tray import TrayIcon, is_supported

        # Tray dient mehrerem: Minimize-to-Tray UND als Toast-Kanal für
        # Reservierungs- und Sende-Erinnerungen. Es läuft, sobald EINES aktiv ist.
        want_tray = (bool(self.settings.get("minimize_to_tray"))
                     or bool(self.settings.get("reminders_enabled"))
                     or bool(self.settings.get("send_reminder_enabled")))

        if want_tray and self._tray is None:
            if not is_supported():
                if platform.system() == "Linux":
                    reason = ("Diese Desktop-Sitzung hat keinen Infobereich für "
                              "App-Icons (StatusNotifier). Unter GNOME stellt ihn "
                              "die Erweiterung „AppIndicator and KStatusNotifierItem "
                              "Support“ bereit; KDE Plasma und XFCE bringen ihn mit.")
                else:
                    reason = ("Infobereich-Icon und Toast-Benachrichtigungen sind "
                              "auf dieser Plattform noch nicht freigeschaltet.")
                themed_showinfo(
                    self.root,
                    "Infobereich-Icon / Benachrichtigungen",
                    f"{reason}\n\nDie Optionen wurden wieder deaktiviert.",
                )
                self.settings.set("minimize_to_tray", False)
                self.settings.set("reminders_enabled", False)
                self.settings.set("send_reminder_enabled", False)
                return
            tray = TrayIcon(
                get_resource_path(),
                on_show=lambda: self.root.after(0, self._restore_from_tray),
                on_quit=lambda: self.root.after(0, self._quit_with_sync_push),
                actions=self._tray_actions(),
            )
            try:
                tray.start()
            except Exception as e:
                logging.getLogger(__name__).exception("Tray-Start fehlgeschlagen")
                themed_showerror(
                    self.root,
                    "Infobereich-Icon",
                    f"Tray-Icon konnte nicht gestartet werden:\n\n{e}",
                )
                self.settings.set("minimize_to_tray", False)
                self.settings.set("reminders_enabled", False)
                self.settings.set("send_reminder_enabled", False)
                return
            self._tray = tray

        elif not want_tray and self._tray is not None:
            self._tray.stop()
            self._tray = None

    def _tray_actions(self):
        """Die Quick-Actions des Tray-Menüs als (label, callback, visible).

        Eigene Methode, damit das Menü ohne Tk/pystray testbar ist — gebaut
        wird die Liste in `_apply_tray_setting`, gerendert von allen drei
        Backends (pystray auf Windows; NSStatusItem auf macOS und dbusmenu auf
        Linux über `build_menu_model`).
        Die Callbacks laufen im Backend-Thread und marshallen deshalb selbst
        per `root.after(0, …)` auf den Tk-Thread.
        """
        return [
            ("Arbeitszeiten senden",
             lambda: self.root.after(0, self._send), None),
            ("Teilen",
             lambda: self.root.after(0, self._share), None),
            ("Export",
             lambda: self.root.after(0, self._export), None),
            ("Mit Google Drive synchronisieren",
             lambda: self.root.after(0, self._sync.tray_sync),
             lambda: bool(self.settings.get("sync_enabled"))),
            ("Nach Updates suchen",
             lambda: self.root.after(0, self._updates.tray_check), None),
        ]

    def _apply_reminder_setting(self):
        """Startet/stoppt den Reminder-Poll abhängig vom Setting. Braucht ein
        laufendes Tray-Icon als Toast-Kanal — ohne Tray wird gestoppt.

        MUSS nach `_apply_tray_setting()` laufen (liest `self._tray`): erst wird
        der Tray-Kanal (de)aktiviert, dann der Poll daran gekoppelt. Beide
        Call-Sites (__init__, Settings-`_on_change`) halten diese Reihenfolge."""
        want = bool(self.settings.get("reminders_enabled")) and self._tray is not None
        if want:
            self._reminders.start()
        else:
            self._reminders.stop()

    def _apply_api_setting(self):
        """Bringt die lokale API in den Zustand der Settings (#92). Die Arbeit
        läuft im Worker (Token-Laden blockiert); hier wird nur angestoßen."""
        self._api.apply()

    def _apply_mobile_setting(self):
        """Bringt die Handy-Instanz in den Zustand der Settings (#221). Die Arbeit läuft
        im Worker (Adressauflösung kann blockieren); hier wird nur angestoßen."""
        if self._mobile is not None:
            self._mobile.apply()
        if self._relay is not None:
            self._relay.apply()

    def _apply_send_reminder_setting(self):
        """Startet/stoppt den Sende-Reminder-Poll abhängig vom Setting.
        `send_reminder_enabled` ist der Haupt-Schalter über BEIDE Kanäle des
        Schedulers (monatlicher Termin und tagesbezogene Erinnerung) — wer ihn
        ausschaltet, schaltet auch die Reservierungs-Erinnerung stumm. Braucht
        ein laufendes Tray-Icon als Toast-Kanal — ohne Tray wird gestoppt.

        MUSS nach `_apply_tray_setting()` laufen (liest `self._tray`), wie
        `_apply_reminder_setting()`."""
        want = bool(self.settings.get("send_reminder_enabled")) and self._tray is not None
        if want:
            self._send_reminders.start()
        else:
            self._send_reminders.stop()

    def _restore_from_tray(self):
        """Bringt das Fenster aus dem `withdraw()`-Zustand zurück; den Fokus bekommt ein offener
        modaler Dialog, sonst das Hauptfenster (#630)."""
        self.root.deiconify()
        self.root.lift()
        restore_app_focus(self.root)

    def _marshal_to_ui(self, fn, force=False):
        """Marshallt `fn` aus einem Daemon-Worker auf den Tk-Thread (über die
        `UiQueue`, s. src/CLAUDE.md, „Threading-Modell“) und verwirft den Aufruf still, falls das Fenster
        zwischenzeitlich geschlossen wurde.

        Hintergrund-Threads (Sync-Pull, Reconcile, Update-Check, Token-
        Refresh) legen ihr Ergebnis in die Queue. Schließt der Nutzer das
        Fenster, bevor der Callback feuert, läuft er gegen den zerstörten
        Tk-Interpreter -> "application has been destroyed" (TclError). Sowohl
        das Einplanen als auch das spätere Ausführen werden daher gegen
        TclError abgesichert (vgl. tooltip.py).

        Läuft „Zeiterfassung entfernen“ (#50), werden fremde Callbacks
        verworfen — sonst schriebe ein Update-Check oder Reconcile nach dem
        Löschen `settings.json` & Co. neu. Nur der eigene Abschluss kommt mit
        `force=True` durch."""
        if not self._removal.admits(force):
            return

        def guarded():
            try:
                fn()
            except tk.TclError:
                pass
        self._ui_queue.put(guarded)

    def _refresh(self):
        self._renderer.refresh(
            self.view_mode, self.year, self.month, self.iso_year, self.current_week)

    def _open_conflict_dialog(self, date_str):
        """Öffnet den Konfliktdialog für genau diesen Tag und liefert True,
        wenn seine Ist-Zeit einen ungelösten Sync-Konflikt hat; sonst False.

        Ein solcher Tag lässt sich weder bearbeiten noch löschen: die Ist-Zeit
        steht zur Debatte, jede Änderung vor der Auflösung überschriebe einen
        der beiden Kandidaten."""
        if (self.conflicts_store is None
                or date_str not in self.conflicts_store.unresolved_entry_keys()):
            return False
        from src.dialogs.conflicts_dialog import ConflictsDialog
        ConflictsDialog(
            self.root, self.storage, self.settings, self.conflicts_store,
            data_lock=self._data_lock, filter_key=date_str,
            on_resolved=self._refresh,
        )
        return True

    def _delete_day(self, date_str):
        """Rechtsklick-Löschen für einen Tag. Löscht NIE ohne Bestätigung.

        - Genau eine löschbare Einheit (1 Arbeitszeit-Slot ODER 1 Reservierung)
          → Ja/Nein-Abfrage.
        - Mehrere Einheiten (mehrere Slots und/oder Arbeitszeit + Reservierung)
          → Auswahl-Dialog: pro Slot bzw. pro Typ eine Checkbox, alle
          vorausgewählt.

        Beide Dialogvarianten sperren ihren Bestätigen-Button nach dem Öffnen
        kurz (lock_ms=600, siehe theme.py) — gegen versehentliches Sofort-
        Löschen, z.B. durch einen schnellen Doppel-Rechtsklick.

        Reservierungen werden nur berücksichtigt, wenn sie aktiv sind
        (_reservations_active); eine Reservierungs-Änderung stößt den Kalender-
        Abgleich an.
        """
        if self._removal.active:
            return  # Entfernen läuft (#50): nichts mehr ändern
        if _stray_click_suppressed(getattr(self.root, "_dialog_closed_at", 0),
                                   time.monotonic()):
            return  # Rechtsklick schlägt von einem eben geschlossenen Dialog durch (#44).
        if self._open_conflict_dialog(date_str):
            return
        entry = self.storage.get(date_str)
        reservation = (
            self.reservation_store.get(date_str)
            if self._reservations_active() else None
        )
        vacation = (
            self.vacation_store.period_for_date(date_str)
            if self.vacation_store is not None else None
        )
        sick = (self.sick_store.block_for(date_str)
                if self.sick_store is not None else None)
        entry_slots = entry["slots"] if entry else []
        res_slots = reservation["slots"] if reservation else []
        if not entry_slots and not res_slots and vacation is None and sick is None:
            return

        date_de = format_iso_date(date_str)

        # Löschbare Einheiten: bei genau einem Slot der Typ als Ganzes, bei
        # mehreren je Slot eine Checkbox; Urlaub und Krankheit immer als
        # ganze Periode bzw. ganzer Block.
        slot_order = normalize_mode(self.settings.get("slot_order_mode"))
        options = _delete_units(entry_slots, res_slots, vacation, sick, slot_order)

        if len(options) == 1:
            key = options[0][0]
            kind, frage = _single_delete_question(key, date_de, vacation, sick)
            if not themed_askyesno(self.root, f"{kind} löschen", frage, lock_ms=600):
                return
            selected = {key}
        else:
            selected = themed_ask_delete_choice(
                self.root, "Löschen", f"Was für den {date_de} löschen?",
                options, lock_ms=600,
            )
            if not selected:
                return

        entry_action, entry_keep = _delete_action(entry_slots, selected, "entry")
        if entry_action == "delete":
            self.storage.delete(date_str)
        elif entry_action == "save":
            self.storage.save(date_str, entry_keep)

        res_action, res_keep = _delete_action(res_slots, selected, "reservation")
        res_touched = res_action != "none"
        if res_action == "delete":
            self.reservation_store.delete(date_str)
        elif res_action == "save":
            self.reservation_store.save(date_str, res_keep)

        vacation_touched = False
        if vacation is not None and f"vacation:{vacation['id']}" in selected:
            # Nur ein Abgleich nötig, wenn draußen ein Event hing — ohne
            # gcal_event_id gibt es dort nichts aufzuräumen (VacationStore.delete
            # entfernt den Record dann direkt, ohne Tombstone).
            vacation_touched = bool(vacation.get("gcal_event_id"))
            self.vacation_store.delete(vacation["id"])

        _apply_sick_selection(selected, sick, self.sick_store)

        self._refresh()
        if res_touched or vacation_touched:
            self._bg.trigger_reconcile(self._on_reconcile_done)

    def _open_dialog(self, date_str):
        if self._removal.active:
            return  # Entfernen läuft (#50): nichts mehr speichern
        if _stray_click_suppressed(getattr(self.root, "_dialog_closed_at", 0),
                                   time.monotonic()):
            return  # Linksklick schlägt von einem eben geschlossenen Dialog durch (#44).
        if self._open_conflict_dialog(date_str):
            return
        sick = (self.sick_store.block_for(date_str)
                if self.sick_store is not None else None)
        if sick is not None and sick.days.get(date_str, 0):
            # Ein Krankheitstag mit Stunden öffnet den Krankheits-Dialog seines
            # Blocks statt des Tages-Dialogs (Ist-Zeit und Krankheit schließen
            # sich aus); 0-Minuten-Tage bleiben normale Tage.
            self._open_sick_dialog(date_str, sick)
            return
        # Urlaub und Arbeitszeit schließen sich am selben Tag aus: trägt der
        # Tag Urlaubsstunden, öffnet der Tages-Dialog gar nicht erst. Sonst
        # stünden im Bericht beide Zahlen nebeneinander in „Zu vergüten
        # gesamt“ und ein Kalendertag käme auf mehr Stunden, als er hat.
        # Gegenstück beim Anlegen: `vacations.conflicting_days`.
        #
        # Nur Tage MIT Stunden: Wochenenden und Feiertage stehen mit 0 Minuten
        # in der Periode, halten also nur den Zeitraum zusammen und sind kein
        # Urlaubstag — wer am Samstag mitten im Urlaub arbeitet, darf das
        # erfassen. Löschen bleibt über den Rechtsklick erreichbar, der
        # Urlaubstag ist damit keine Sackgasse.
        vacation = (self.vacation_store.period_for_date(date_str)
                    if self.vacation_store is not None else None)
        if vacation is not None and vacation.get("days", {}).get(date_str, 0):
            message = (
                f"Für den {format_iso_date(date_str)} ist Urlaub eingetragen "
                f"(„{vacation.get('name', '')}“). An einem Urlaubstag lässt "
                f"sich keine Arbeitszeit erfassen.\n\nSoll hier doch "
                f"gearbeitet werden, lösche den Urlaub zuerst per Rechtsklick "
                f"auf den Tag.")
            if self.sick_store is None:
                themed_showinfo(self.root, "Urlaub an diesem Tag", message)
            elif themed_ask_action(
                    self.root, "Urlaub an diesem Tag",
                    message + "\n\nWar es ein Krankheitstag im Urlaub, "
                    "trägst du ihn als Krankheit ein.", "Krank melden",
                    lock_ms=int(STRAY_CLICK_GUARD_S * 1000)):
                self._open_sick_dialog(date_str, None)
            return
        # Bei ausgeschalteten Reservierungen KEIN reservation_store an den Dialog
        # geben — dann wird der Reservierungs-Block nicht angezeigt und ist per
        # Linksklick nicht setzbar (open_entry_dialog wertet None entsprechend).
        open_entry_dialog(
            self.root, date_str, self.storage, self.settings,
            on_change=self._refresh,
            reservation_store=self._active_reservation_store(),
            trigger_reconcile=lambda: self._bg.trigger_reconcile(self._on_reconcile_done),
            on_report_sick=((lambda: self._open_sick_dialog(date_str, None))
                            if self.sick_store is not None else None),
        )

    def _open_sick_dialog(self, date_str, block):
        """Krankheits-Dialog: mit `block` bearbeitet er ihn, sonst legt er an
        (Von = Bis = `date_str`). Liegt der Tag schon in einem Block, ist
        dieser gemeint."""
        block = block or self.sick_store.block_for(date_str)
        open_sick_dialog(
            self.root, sick_store=self.sick_store, storage=self.storage,
            settings=self.settings, date_from=date_str, edit_block=block,
            reservation_store=self._active_reservation_store(),
            vacation_store=self.vacation_store, data_lock=self._data_lock,
            on_change=self._refresh,
            on_reservations_deleted=self._on_remote_calendar_data_changed)

    def _send(self):
        open_send_dialog(self.root, self.storage, self.settings, self.base_path,
                         self._bg, reservation_store=self._active_reservation_store(),
                         webhook_store=self._webhook_store,
                         vacation_store=self.vacation_store,
                         smtp_store=self._smtp_store, sick_store=self.sick_store)

    def _share(self):
        from src.dialogs.share_dialog import open_share_dialog
        open_share_dialog(
            self.root, self.storage, self.settings, self.base_path, self._bg,
            reservation_store=self._active_reservation_store(),
            smtp_store=self._smtp_store,
        )

    def _export(self):
        from src.dialogs.export_dialog import open_export_dialog
        open_export_dialog(self.root, self.storage, self.settings, self._bg,
                           vacation_store=self.vacation_store,
                           sick_store=self.sick_store)

    def on_sync_pull_success(self):
        """Public-API für main.py: nach erfolgreichem Pull (UI-Thread)."""
        self._sync.on_pull_success()

    def on_sync_pull_error(self, error, tb=""):
        self._sync.on_pull_error(error, tb)

    def _on_close(self):
        if self._removal.active:
            # Entfernen läuft (#50): weder den regulären Beenden-Pfad (Push,
            # vorbereitetes Update) noch ein Verstecken im Tray — den Abschluss
            # beendet die App selbst.
            return
        # Bei aktivem Minimize-to-Tray klappt der X-Button das Fenster nur weg;
        # der Prozess lebt weiter und ist über das Tray-Icon erreichbar. Sync-
        # Push und Quit passieren erst beim Tray-Menü-„Beenden" bzw. wenn das
        # Feature deaktiviert oder das Tray-Setup fehlgeschlagen ist.
        if self.settings.get("minimize_to_tray") and self._tray is not None:
            self.root.withdraw()
            return
        self._quit_with_sync_push()

    def _quit_with_sync_push(self):
        """Push zum Drive (falls aktiv) und App komplett beenden. Wird vom
        normalen X-Klick (ohne Tray) und vom Tray-Menü-„Beenden" aufgerufen."""
        # Zuerst die API: eine schreibende Route darf nach dem Push-Snapshot keine
        # Daten mehr ändern, die dann nie mehr hochgeladen würden.
        self._api.shutdown()
        if self._mobile is not None:
            self._mobile.shutdown()
        if self._relay is not None:
            self._relay.shutdown()
        self._sync.push_on_quit()
        if self._tray is not None:
            self._tray.stop()
        self._reminders.stop()
        self._send_reminders.stop()
        self._stop_scale_watch()
        self._sync.stop_day_watch()
        if self._single_instance is not None:
            self._single_instance.release()
        # Ein vorbereitetes Update erst hier anwenden (UpdateCoordinator,
        # R11) — die App macht ohnehin zu, der Nutzer verliert keinen
        # angefangenen Eintrag, und der Neustart nach dem Update entfällt.
        try:
            self._updates.apply_pending_on_quit()
        except Exception:
            # Zweiter Gurt zur Zusage im Docstring von
            # `UpdateCoordinator._apply_pending_update`: NICHTS darf zwischen
            # hier und `root.destroy()` das Beenden aufhalten. Die gerufenen
            # Funktionen sind selbst auf "wirft nie" gebaut — bleibt
            # trotzdem etwas durch (ein Settings-Schreibfehler, ein
            # Plattform-Aufruf, den niemand vorhergesehen hat), landet der
            # Nutzer sonst vor einem Fehler-Popup mit einem Fenster, das nicht
            # mehr zugeht. Der Gurt bleibt hier, weil die Zusage dem
            # `destroy()` gilt, und das gehört der App. Geloggt statt
            # geschluckt.
            logging.getLogger(__name__).exception(
                "Vorbereitetes Update konnte nicht angewendet werden")
        self.root.destroy()

    def remove_application(self, with_data):
        """„Zeiterfassung entfernen" (#50): ruhigstellen, aufräumen, beenden.
        Liefert `False`, wenn gerade ein Sync läuft — dann bleibt alles
        unangetastet (der Einstellungen-Dialog schließt in diesem Fall nicht).

        Kein `_quit_with_sync_push`: der Push bräuchte genau die Zugangsdaten,
        die hier gelöscht werden, und ein vorbereitetes Update soll nicht noch
        installiert werden. Ruhiggestellt wird, was Dateien neu schreiben
        könnte: Sync (`RemovalState.begin` nimmt den `sync_guard` und gibt ihn
        nie zurück), Tray, Erinnerungen, Tages-Tick, fremde Callbacks
        (`_marshal_to_ui`), Schließen/Dialoge (`_removal.active`). Laufende
        Hintergrundjobs (Token-Refresh, Kalender-Abgleich) werden abgewartet.
        Der Single-Instance-Port bleibt bis zum Schluss belegt, damit keine
        zweite Instanz mittendrin startet.
        """
        claim = self._removal.claim(self._sync_guard)
        if claim == "running":
            return True  # läuft schon; der Dialog darf schließen, nichts doppelt
        if claim == "sync":
            return False
        # Vor allem anderen: ein spät fertiges Token-Laden würde `api-token`
        # nach dem Aufräumen neu anlegen. `shutdown` sperrt weitere Starts;
        # ein laufender Worker wird unten von `wait_idle` abgewartet.
        self._api.shutdown()
        if self._mobile is not None:
            self._mobile.shutdown()
        if self._relay is not None:
            self._relay.shutdown()
        if self._tray is not None:
            self._tray.stop()
        self._reminders.stop()
        self._send_reminders.stop()
        self._stop_scale_watch()
        self._sync.stop_day_watch()

        base = self.base_path
        system = platform.system()
        pending = self.settings.get("pending_update_path") or ""
        had_token = os.path.exists(os.path.join(base, "token.json"))
        app_file = removal.app_file_hint(
            system, os.environ, sys.executable,
            frozen=getattr(sys, "frozen", False))
        command = removal.app_file_command(system, app_file)
        translocated = removal.is_translocated(system, sys.executable)

        def clear_pending():
            self.settings.set_many({"pending_update_path": "",
                                    "pending_update_sha256": "",
                                    "pending_update_release_id": ""})

        def _done(results):
            try:
                themed_showinfo(self.root, "Zeiterfassung entfernt",
                                removal.format_summary(results, app_file, had_token,
                                                       command, translocated),
                                copyable=True, copy_text=command)
            finally:
                # Ohne finally bliebe die App ruhiggestellt offen, wenn der
                # Dialog an etwas anderem als TclError scheitert.
                if self._single_instance is not None:
                    self._single_instance.release()
                self.root.destroy()

        def _work():
            # `own=1`: dieser Worker läuft selbst über den Runner.
            self._bg.wait_idle(removal.IDLE_WAIT_S, own=1)
            results = removal.execute_removal(base, with_data, system, pending,
                                              clear_pending)
            self._marshal_to_ui(lambda: _done(results), force=True)

        # Der Schlüsselbund-Schritt kann pro Eintrag bis zum 30-s-Watchdog
        # dauern; ohne Rückmeldung wirkte die App eingefroren.
        self.root.config(cursor="watch")
        self._bg.run(_work)
        return True

    def _on_scale_mismatch(self, mismatch):
        """Der Monitor hat eine andere Skalierung als beim Start (oder wieder
        dieselbe). Der Banner zeigt es immer; mit `auto_scale_restart` startet
        die App zusätzlich selbst neu, sobald das gefahrlos geht."""
        self._scale_mismatch = mismatch
        self._scale_banner.set_visible(mismatch)
        self._auto_scale_restart_tick()

    def _dialog_open(self):
        """Ob ein Dialog offen ist (modal per Grab oder als sichtbares
        Toplevel). Ein gerade eingeblendeter Tooltip zählt mit und verschiebt
        den Neustart um einen Tick."""
        if self.root.grab_current() is not None:
            return True
        return any(isinstance(w, tk.Toplevel) and w.winfo_viewable()
                   for w in self.root.winfo_children())

    def _auto_scale_restart_tick(self):
        """Startet bei Abweichung neu, wenn der Schalter an ist und nichts
        offen oder in Arbeit ist; sonst nach 2 s erneut. Ohne Abweichung oder
        Schalter endet die Schleife."""
        if self._scale_retry_id is not None:
            self.root.after_cancel(self._scale_retry_id)
            self._scale_retry_id = None
        enabled = bool(self.settings.get("auto_scale_restart"))
        if not (enabled and self._scale_mismatch):
            return
        if may_auto_restart(
                enabled, self._scale_mismatch, self._dialog_open(),
                not self._bg.wait_idle(0),
                time.monotonic() - self._started_at):
            hidden = self.root.state() in ("withdrawn", "iconic")
            logging.getLogger(__name__).info(
                "Skalierung passt nicht zum Monitor — automatischer Neustart")
            self.restart_for_scaling(keep_hidden=hidden)
            return
        self._scale_retry_id = self.root.after(
            2000, self._auto_scale_restart_tick)

    def _stop_scale_watch(self):
        self._scale_watch.stop()
        if self._scale_retry_id is not None:
            try:
                self.root.after_cancel(self._scale_retry_id)
            except Exception:
                # Die ID kann beim Beenden schon abgelaufen sein; das Ziel,
                # keine weitere Wiederholung, ist so oder so erreicht.
                logging.getLogger(__name__).debug(
                    "after_cancel fehlgeschlagen", exc_info=True)
            self._scale_retry_id = None

    def restart_for_scaling(self, keep_hidden=False):
        """Startet die App neu, damit eine geänderte UI-Skalierung greift
        (tk-scaling wird nur beim Start gesetzt). Erst den neuen Prozess
        spawnen, dann erst das alte Fenster abbauen — schlägt Popen fehl,
        bleibt die laufende App vollständig intakt (Tray läuft, Fenster offen)
        und der Nutzer bekommt einen Hinweis. Kein Sync-Push: der Faktor ist
        lokal, ein 5-s-Push würde den Neustart nur verzögern.

        `keep_hidden` (automatischer Neustart bei Monitorwechsel): war das
        Fenster versteckt, startet die neue Instanz wieder minimiert, statt
        unaufgefordert aufzutauchen."""
        frozen = getattr(sys, "frozen", False)
        cmd = relaunch_command(sys.argv, sys.executable, frozen,
                               appimage=os.environ.get("APPIMAGE"))
        if keep_hidden:
            cmd.append("--minimized")
        # Auch der API-Port muss VOR dem Spawn frei sein, sonst findet die neue
        # Instanz ihn belegt und die API bleibt dort aus.
        self._api.shutdown()
        if self._mobile is not None:
            self._mobile.shutdown()
        if self._relay is not None:
            self._relay.shutdown()
        if self._single_instance is not None:
            self._single_instance.release()
        # Port VOR dem Spawn freigeben, sonst fände die neue Instanz ihn noch
        # belegt, schickte SHOW und beendete sich — die App verschwände beim
        # bloßen Skalierungswechsel.
        try:
            # Umgebung und Kommando kommen aus `paths` (Tk-frei, getestet):
            # frisches Entpacken statt geerbtem _MEIPASS, und in der AppImage
            # die AppImage-Datei statt der Binärdatei im gleich verschwindenden
            # Mount (Begründung in `relaunch_command`/`relaunch_env`).
            subprocess.Popen(cmd, env=relaunch_env(dict(os.environ), frozen))
        except Exception:
            logging.getLogger(__name__).exception(
                "Neustart für UI-Skalierung fehlgeschlagen")
            # N18: Popen ist fehlgeschlagen, der oben freigegebene Single-
            # Instance-Guard würde sonst für den Rest der Session fehlen
            # (ein manueller Zweitstart bliebe unbemerkt). Guard neu binden.
            if self._single_instance is not None:
                from src import single_instance
                self._single_instance = single_instance.acquire(
                    self.base_path, show_requested=False)
                if self._single_instance is not None:
                    self._single_instance.serve(
                        lambda: self._marshal_to_ui(self._restore_from_tray))
            # Popen ist gescheitert, die App läuft weiter: die API zurückholen.
            self._api.reopen()
            self._api.apply()
            if self._mobile is not None:
                self._mobile.reopen()
                self._mobile.apply()
            if self._relay is not None:
                self._relay.reopen()
                self._relay.apply()
            themed_showinfo(
                self.root,
                "Neustart nötig",
                "Die Skalierung wird beim nächsten Start der App wirksam.",
            )
            return
        if self._tray is not None:
            self._tray.stop()
        self._reminders.stop()
        self._send_reminders.stop()
        self._stop_scale_watch()
        self._sync.stop_day_watch()
        self.root.destroy()
