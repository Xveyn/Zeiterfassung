import tkinter as tk
from tkinter import ttk

from src.dialogs.settings_dialog.form_model import SaveCoordinator
from src.dialogs.settings_dialog.tab_api import ApiTab
from src.dialogs.settings_dialog.tab_app import AppTab
from src.dialogs.settings_dialog.tab_google import GoogleTab
from src.dialogs.settings_dialog.tab_mobile import MobileTab
from src.dialogs.settings_dialog.tab_reminders import RemindersTab
from src.dialogs.settings_dialog.tab_sending import SendingTab
from src.dialogs.settings_dialog.tab_updates import UpdatesTab
from src.dialogs.settings_dialog.tab_work import WorkTab
from src.theme import (
    BG,
    apply_combobox_style, apply_notebook_style, attach_unfocus_on_click,
    center_dialog_on_parent, create_dialog, pin_notebook_width,
    primary_button, secondary_button, set_primary_button_enabled,
    themed_ask_save_changes, themed_showerror, themed_showinfo,
)


def open_settings_dialog(parent, settings, base_path, on_change, *,
                         runner, auto_updater, month_height, conflicts_store=None,
                         storage=None,
                         reservation_store=None, on_request_restart=None,
                         data_lock=None, sync_guard=None, webhook_store=None,
                         smtp_store=None,
                         vacation_store=None, on_vacation_change=None,
                         on_vacation_display_change=None, initial_tab=None,
                         on_request_removal=None, api_service=None,
                         mobile_service=None, relay_service=None, sick_store=None,
                         on_sick_change=None, on_reservations_deleted=None):
    """Modaler Dialog zum Bearbeiten der App-Einstellungen, aufgeteilt auf acht
    Tabs (Arbeitszeit / Erinnerungen / Versand / Google / API / Mobil / App / Updates).

    Gespeichert wird je Tab (#132): „Speichern" schreibt nur den aktiven Tab;
    wer einen geänderten Tab verlässt oder den Dialog schließt, wird gefragt
    (`form_model.SaveCoordinator`).

    on_change wird nach jedem erfolgreichen Speichern eines Tabs aufgerufen
    (der Dialog bleibt offen), damit der Kalender sich aktualisiert. conflicts_store und storage sind optional; sind sie
    gesetzt, erscheint im Google-Tab der Sync-Block mit Konflikte-Button.
    data_lock/sync_guard: geteilter Store-Lock + Sync-Guard für die Kompaktierung
    (Audit H1/H2) — von App durchgereicht.
    runner: der App-BackgroundTaskRunner (App._bg); alle Hintergrund-Worker des
    Dialogs laufen über runner.run(fn, on_done) (Audit H5).
    auto_updater: der `auto_update.AutoUpdater` der App — derselbe, den ihr
    Start-Check benutzt, damit beide Auslöser einen Guard teilen (R9).
    month_height: liefert die Höhe des Hauptfensters in der Monatsansicht, für die
    Warnung vor einer zu großen Skalierung (`GridRenderer.month_height`).
    vacation_store/on_vacation_change: optional; sind sie gesetzt, erscheint
    im Arbeitszeit-Tab der Knopf „Urlaub verwalten".
    on_vacation_display_change: reines Neuzeichnen des Kalenders für die
    Anzeige-Schalter jenes Dialogs — ohne den Kalender-Abgleich, den
    on_vacation_change mitbringt.
    initial_tab: optionaler Schlüssel aus `tabs` (unten: `work`/`reminders`/
    `sending`/`google`/`api`/`mobile`/`app`/`updates`), auf den der Dialog direkt aufspringt — Default `None` lässt es beim bisherigen Verhalten
    (erster Tab „Arbeitszeit"). Für Aufrufer, die gezielt zu einem Tab wollen
    (das Update-Banner zu „updates"), statt dass der Nutzer ihn selbst sucht.
    on_request_removal: Rückruf(with_data) für „Zeiterfassung entfernen" (#50);
    der Dialog schließt dafür ohne Speichern.
    api_service: der `api_service.ApiService` der App (#92); ohne ihn gibt es
    keinen Tab „API".
    mobile_service: der `mobile_service.MobileService` der App (#221); ohne ihn gibt es
    keinen Tab „Mobil".
    relay_service: der `relay_service.RelayService` der App (#358); ohne ihn fehlt im Tab
    „Mobil" der Knopf „Über Relay koppeln".
    sick_store: der `SickStore` der App; die Kompaktierung im Google-Tab räumt damit
    auch erledigte Krankheits-Tombstones ab, und mit ihm erscheint im
    Arbeitszeit-Tab der Knopf „Krankheit verwalten“ (zusammen mit `storage`).
    on_sick_change/on_reservations_deleted: Neuzeichnen bzw. Kalender-Abgleich
    nach Änderungen im Krankheits-Dialog.
    """
    dialog = create_dialog(parent, "Einstellungen", escape_closes=False)

    apply_combobox_style(dialog)
    apply_notebook_style(dialog)

    notebook = ttk.Notebook(dialog, style="Dark.TNotebook")
    notebook.pack(fill="both", expand=True, padx=8, pady=(8, 0))

    frame_keys = ["work", "reminders", "sending", "google"]
    if api_service is not None:
        frame_keys.append("api")
    if mobile_service is not None:
        frame_keys.append("mobile")
    frame_keys += ["app", "updates"]
    frames = {key: tk.Frame(notebook, bg=BG) for key in frame_keys}

    work = WorkTab(frames["work"], dialog, settings, vacation_store,
                   on_vacation_change, storage, reservation_store, runner,
                   on_vacation_display_change, sick_store=sick_store,
                   data_lock=data_lock, on_sick_change=on_sick_change,
                   on_reservations_deleted=on_reservations_deleted)
    reminders = RemindersTab(frames["reminders"], settings, mobile_service)
    sending = SendingTab(frames["sending"], dialog, settings, webhook_store,
                         smtp_store, runner, parent)
    google = GoogleTab(
        frames["google"], dialog, settings, base_path, on_change, runner,
        storage, conflicts_store, reservation_store, data_lock, sync_guard,
        sick_store=sick_store)
    api = None
    if api_service is not None:
        api = ApiTab(frames["api"], dialog, settings, api_service, runner)
    mobile = None
    if mobile_service is not None:
        mobile = MobileTab(frames["mobile"], dialog, settings, mobile_service, runner,
                           relay_service)
    def _remove(with_data):
        if on_request_removal is None:
            return
        # Erst die App fragen, dann schließen: läuft gerade ein Sync, bleibt der
        # Dialog samt ungespeicherten Änderungen stehen und nichts wird entfernt.
        if on_request_removal(with_data) is False:
            themed_showinfo(
                dialog, "Sync läuft",
                "Gerade läuft ein Sync. Bitte in einem Moment erneut versuchen.")
            return
        # Ohne Rückfrage nach ungespeicherten Änderungen schließen: ein Speichern
        # nach dem Aufräumen legte settings.json neu an (#50). Wie `_restart`
        # unten: der Dialog geht, dann übernimmt die App.
        dialog.destroy()

    app = AppTab(frames["app"], settings, dialog, parent, base_path,
                 month_height=month_height,
                 storage=storage, reservation_store=reservation_store,
                 on_change=on_change, on_request_removal=_remove)
    updates_tab = UpdatesTab(frames["updates"], settings, runner, auto_updater)

    # Vor dem initialen select deklariert und gebunden (wie bisher): der
    # Banner-Weg (initial_tab="updates") startet so seinen Live-Check über
    # <<NotebookTabChanged>>. on_tab_selected ist idempotent (self._checked).
    coordinator = None
    save_btn = None

    def _refresh_save_button():
        # `closed` vor `winfo_exists`: nach dem Skalierungs-Neustart ist der
        # Interpreter zerstört, und winfo_exists wirft dann statt False.
        if (coordinator is None or save_btn is None or coordinator.closed
                or not dialog.winfo_exists()):
            return
        set_primary_button_enabled(save_btn, coordinator.dirty())

    def _on_tab_changed(_event):
        if notebook.select() == str(updates_tab.frame):
            updates_tab.on_tab_selected()
        _refresh_save_button()

    notebook.bind("<<NotebookTabChanged>>", _on_tab_changed)

    # ===================== Speichern / Buttons =====================
    # Reihenfolge = Reiterreihenfolge: der Reiter-Klick unten rechnet über
    # den Index auf den Schlüssel um. Die Reitertexte kommen aus `tab.title`
    # — eine zweite Liste mit Namen, die auseinanderlaufen könnte, gibt es
    # nicht.
    tabs = {
        "work": work,
        "reminders": reminders,
        "sending": sending,
        "google": google,
    }
    if api is not None:
        tabs["api"] = api
    if mobile is not None:
        tabs["mobile"] = mobile
    tabs["app"] = app
    tabs["updates"] = updates_tab
    for tab in tabs.values():
        notebook.add(tab.frame, text=tab.title)
    keys = list(tabs)

    # Springt direkt auf den gewünschten Tab, statt den Nutzer beim Default
    # ("Arbeitszeit") suchen zu lassen. Läuft vor dem ersten Edit — der
    # Coordinator braucht hier nicht zu fragen.
    current = initial_tab if initial_tab in tabs else "work"
    notebook.select(tabs[current].frame)

    def _restart():
        # Der Neustart nimmt den Dialog mit; der Coordinator liefert danach
        # False, damit niemand mehr an diesem Fenster etwas tut.
        dialog.destroy()
        if on_request_restart is not None:
            on_request_restart()

    coordinator = SaveCoordinator(
        tabs, current,
        ask=lambda title: themed_ask_save_changes(dialog, title),
        show_error=lambda title, msg: themed_showerror(dialog, title, msg),
        on_change=on_change,
        on_restart=_restart,
    )

    def _save():
        # Ein grauer Knopf ist nur optisch gesperrt (set_primary_button_enabled)
        # — ohne Änderungen ist save_current ein No-op.
        coordinator.save_current()
        _refresh_save_button()

    def _close():
        if coordinator.request_close() and dialog.winfo_exists():
            dialog.destroy()

    btn_frame = tk.Frame(dialog, bg=BG)
    btn_frame.pack(pady=12)
    save_btn = primary_button(btn_frame, "Speichern", _save)
    save_btn.pack(side=tk.LEFT, padx=5)
    secondary_button(btn_frame, "Schließen", _close).pack(side=tk.LEFT, padx=5)

    for tab in tabs.values():
        tab.fields.on_edit(_refresh_save_button)

    def _on_calendars_loaded():
        coordinator.rebaseline("google", ["gcal_calendar"])
        _refresh_save_button()

    google.on_calendars_loaded = _on_calendars_loaded

    def _on_tab_click(event):
        """Fängt den Reiter-Klick VOR dem Wechsel ab: ttk.Notebook kennt kein
        Veto, `<<NotebookTabChanged>>` käme erst danach. Die Widget-Bindung
        läuft vor der Klassenbindung des Notebooks; "break" verhindert den
        Wechsel. Tastatur-Traversal (enable_traversal) ist nicht aktiv."""
        try:
            index = notebook.index(f"@{event.x},{event.y}")
        except tk.TclError:
            return None   # Klick neben die Reiter: das Notebook tut nichts
        target = keys[index]
        if target == coordinator.current:
            return None
        if coordinator.request_switch(target) and dialog.winfo_exists():
            notebook.select(tabs[target].frame)
        return "break"

    notebook.bind("<Button-1>", _on_tab_click)
    _refresh_save_button()

    attach_unfocus_on_click(dialog)
    dialog.protocol("WM_DELETE_WINDOW", _close)
    dialog.bind("<Escape>", lambda _e: _close())
    pin_notebook_width(notebook)
    center_dialog_on_parent(dialog, parent)
