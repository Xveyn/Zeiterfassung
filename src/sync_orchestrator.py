"""Drive-Sync-Orchestrierung für die UI: manueller Sync, Tray-Sync,
Pull-Callbacks, Status-Label, Quit-Push und die Fehler-Aufbereitung.

`import tkinter`/`messagebox` auf Modulebene ist unkritisch (stdlib, kein
Display zum Import nötig). `run_push_blocking` kommt aus `src.sync_runtime`
— früher aus `src.main`, was nur lazy ging (Circular-Import: src.main →
src.ui → src.sync_orchestrator).
"""

import datetime
import logging
import tkinter as tk
import traceback
from tkinter import messagebox

from src.drive import DriveAuthError, DriveNetworkError
from src.oauth_utils import (
    KEYRING_UNAVAILABLE_HINT, KEYRING_UNAVAILABLE_TITLE, REAUTH_REQUIRED_MSG,
    is_keyring_unavailable,
)
from src.sync_runtime import SYNC_TIMEOUT_MSG, run_push_blocking
from src.theme import STATUS_WARN, TEXT_MUTED, set_icon_button_enabled, themed_showinfo
from src.time_utils import format_date, local_date_of_iso


_DAY_WATCH_MS = 60_000  # minütlich — wie der ReminderScheduler.


def classify_sync_error(error):
    """Kategorisiert einen Google-Sync/Reconcile-Fehler als 'auth', 'network',
    'timeout', 'unknown' oder 'keyring'. `error` kann eine Exception oder ein String sein
    (der Push-/Reconcile-Pfad liefert str(e), der Pull-Pfad das
    Exception-Objekt).
    Der abgelaufene/widerrufene Token kommt als invalid_grant durch — sowohl
    bei Drive als auch beim Kalender, da beide denselben OAuth-Token nutzen.
    Ein 403 'insufficient authentication scopes' / 'insufficientPermissions'
    ist ebenfalls ein Auth-Fall (Token deckt einen Scope nicht ab → Re-Consent):
    im String-Pfad fehlt die Typinfo, daher zusätzlich per Textmuster erkannt.
    Den Auth-Fall der Builder ohne Consent-Flow (Xveyn#129) — Drive wie
    Kalender, als Exception wie als Text — erkennt allein der gemeinsame
    `REAUTH_REQUIRED_MSG`; beide Builder werfen ihn mit genau diesem Text."""
    text = str(error)
    if is_keyring_unavailable(error):
        return "keyring"
    if (isinstance(error, DriveAuthError)
            or REAUTH_REQUIRED_MSG in text
            or "invalid_grant" in text
            or "expired or revoked" in text
            or "insufficientPermissions" in text
            or "insufficient authentication scopes" in text):
        return "auth"
    if isinstance(error, DriveNetworkError):
        return "network"
    if text == SYNC_TIMEOUT_MSG:
        return "timeout"
    return "unknown"


def _friendly_sync_message(error, tb=""):
    """Mappt einen Drive-Sync-Fehler auf (Titel, Meldung, known) für die Messagebox."""
    from src.sync import NEWER_REMOTE_VERSION_MSG
    if str(error) == NEWER_REMOTE_VERSION_MSG:
        return ("Update erforderlich", NEWER_REMOTE_VERSION_MSG, True)

    kind = classify_sync_error(error)

    if kind == "auth":
        return (
            "Google-Verbindung erneuern",
            "Die App braucht erneut deine Erlaubnis für Google Drive. Das "
            "passiert, wenn die Verbindung abgelaufen oder widerrufen wurde "
            "oder eine neue Freigabe nötig ist.\n\nBitte öffne die "
            "Einstellungen und klicke auf „Google neu verbinden\" — danach "
            "im Browser die Freigabe bestätigen.",
            True,
        )
    if kind == "keyring":
        return (KEYRING_UNAVAILABLE_TITLE, KEYRING_UNAVAILABLE_HINT, True)
    if kind == "network":
        return (
            "Keine Internetverbindung",
            "Die Synchronisation mit Google Drive ist fehlgeschlagen, weil "
            "keine Verbindung zum Internet besteht.\n\nBitte prüfe deine "
            "Verbindung und versuche es erneut.",
            True,
        )
    if kind == "timeout":
        return (
            "Synchronisation dauert zu lange",
            "Die Synchronisation mit Google Drive hat zu lange gedauert und "
            "wurde abgebrochen.\n\nBitte prüfe deine Verbindung und versuche "
            "es erneut.",
            True,
        )
    detail = f"{error}\n\n{tb}" if tb else str(error)
    return (
        "Synchronisation fehlgeschlagen",
        "Bei der Synchronisation mit Google Drive ist ein unerwarteter "
        f"Fehler aufgetreten:\n\n{detail}",
        False,
    )


def _show_sync_error(parent, error, tb="", suffix=""):
    """Zeigt einen Sync-Fehler im passenden Stil: bekannte Fälle (Token/Netz)
    als themed Info-Dialog, unerwartete Fehler als showerror mit Traceback.
    `suffix` wird optional angehängt."""
    title, message, known = _friendly_sync_message(error, tb)
    if suffix:
        message = f"{message}\n\n{suffix}"
    if known:
        themed_showinfo(parent, title, message)
    else:
        messagebox.showerror(title, message, parent=parent)


def _status_view(n_conflicts, last_pull_at, today=None):
    """(Text, Vordergrundfarbe, Tooltip) fürs Status-Label im Header.

    Der Haken steht für *heute erledigt*, nicht für *irgendwann mal*. Ein
    abgelaufener Google-Token lässt den Start-Pull still scheitern; frisch
    blieb `last_pull_at` dann trotzdem nie, und ein ✓ neben einem drei Tage
    alten Datum behauptete das Gegenteil dessen, was der Fall ist. Alles,
    was nicht heute gelaufen ist — und jeder offene Konflikt — bekommt
    deshalb das Warnzeichen und die Warnfarbe; nur der grüne Normalfall
    bleibt gedimmt, weil er nichts von einem will.

    Verglichen wird das *lokale* Kalenderdatum (s. `local_date_of_iso`),
    `last_pull_at` steht in UTC. `today` ist injizierbar, damit Tests nicht
    an der Uhr des Rechners hängen.
    """
    if n_conflicts > 0:
        plural = "e" if n_conflicts != 1 else ""
        return (
            f"⚠ {n_conflicts} Konflikt{plural}",
            STATUS_WARN,
            f"{n_conflicts} Sync-Konflikt{plural} offen — in den Einstellungen "
            "unter „Google“ auflösen.",
        )

    pulled_on = local_date_of_iso(last_pull_at)
    if pulled_on is None:
        return (
            "⚠ noch nie",
            STATUS_WARN,
            "Noch nie mit Google Drive synchronisiert.",
        )

    shown = format_date(pulled_on)
    if pulled_on == (today or datetime.date.today()):
        return (
            f"✓ {shown}",
            TEXT_MUTED,
            f"Heute synchronisiert ({shown}).",
        )
    return (
        f"⚠ {shown}",
        STATUS_WARN,
        f"Zuletzt synchronisiert: {shown} — heute noch nicht.\n"
        "Über ⟳ erneut versuchen; hält es an, die "
        "Google-Verbindung prüfen.",
    )


def _short_sync_error(error):
    """Kurzfassung eines Sync-Fehlers für den Tray-Toast.

    Der Toast ist flüchtig und hat keinen Knopf, hinter dem noch etwas
    stünde — was dort steht, ist alles, was der Nutzer bekommt. Der rohe
    Fehlertext füllt ihn beim abgelaufenen Token mit dem repr eines
    Google-Tupels (vier Zeilen `invalid_grant`), aus dem nicht hervorgeht,
    was zu tun ist. Der Dialog-Weg kuratiert denselben Fehler längst
    (_friendly_sync_message); hier dieselbe Klassifikation, nur kürzer.

    Der unbekannte Fall behält seinen Text: er ist die einzige Spur, und
    der Toast ist die einzige Stelle, an der der Tray-Sync überhaupt etwas
    meldet.
    """
    kind = classify_sync_error(error)
    if kind == "auth":
        return "Die Google-Verbindung muss erneuert werden."
    if kind == "keyring":
        return "Der Schlüsselbund ist nicht erreichbar."
    if kind == "network":
        return "Keine Internetverbindung."
    if kind == "timeout":
        return "Zeitüberschreitung."
    return str(error)


def _tray_toast(ok, n_conflicts, error):
    """Toast-Meldung nach Tray-Sync."""
    if not ok:
        return f"Sync fehlgeschlagen:\n{_short_sync_error(error)}"
    if n_conflicts == 0:
        return "Synchronisiert."
    return f"Synchronisiert — {n_conflicts} Konflikt{'e' if n_conflicts != 1 else ''} offen."


class SyncOrchestrator:
    """Kapselt den Drive-Sync der UI. Hält stabile Deps; die Header-Widgets
    werden nach dem Build über attach_widgets nachgereicht, das Tray-Objekt
    lazy über get_tray gelesen (einzige Quelle bleibt App._tray)."""

    def __init__(self, root, storage, settings, conflicts_store, base_path,
                 runner, on_refresh, get_tray, data_lock=None, sync_guard=None,
                 sick_store=None):
        self._root = root
        self._storage = storage
        self._settings = settings
        self._conflicts_store = conflicts_store
        self._base_path = base_path
        self._runner = runner          # App._bg, hat .run(fn, on_done)
        self._on_refresh = on_refresh    # App._refresh
        self._get_tray = get_tray        # lambda: App._tray
        self._data_lock = data_lock      # geteilter Store-RLock (Audit H1)
        self._sync_guard = sync_guard    # Sync-Re-Entrancy-Guard (Audit H2)
        self._sick_store = sick_store    # Krankheitstage im Sync-Doc
        self._sync_button = None
        self._status_label = None
        self._next_button = None
        # Re-Entrancy-Flag für den manuellen Sync-Button: der icon_button ist
        # nur OPTISCH deaktivierbar (set_icon_button_enabled, kein echtes
        # -state), die Klick-Bindung bleibt aktiv. Dieses Flag trägt daher den
        # No-op bei bereits laufendem Manual-Sync (der sync_guard schützt die
        # Daten zusätzlich engineseitig; hier geht es um Doppelklick-UX).
        self._sync_in_progress = False
        # Lokales Datum, für das das Status-Label zuletzt gerendert wurde.
        # Läuft die App über Mitternacht, wäre der Haken sonst bis zum
        # nächsten Refresh weiter grün — genau die Falschaussage, gegen die
        # _status_view gebaut ist. _day_watch_id trägt den geplanten Tick.
        self._rendered_day = None
        self._day_watch_id = None

    def attach_widgets(self, sync_button, status_label, next_button):
        self._sync_button = sync_button
        self._status_label = status_label
        self._next_button = next_button

    def start_day_watch(self):
        """Plant den minütlichen Datums-Tick. Idempotent (Muster:
        ReminderScheduler)."""
        if self._day_watch_id is not None:
            return
        self._day_watch_id = self._root.after(_DAY_WATCH_MS, self._day_tick)

    def stop_day_watch(self):
        """Bricht den geplanten Tick ab. Idempotent."""
        if self._day_watch_id is not None:
            try:
                self._root.after_cancel(self._day_watch_id)
            except Exception:
                # Die ID kann längst abgelaufen sein (Tick gefeuert, Root
                # zerstört) — after_cancel wirft dann. Das Ziel (kein
                # geplanter Tick mehr) ist so oder so erreicht.
                logging.getLogger(__name__).debug(
                    "after_cancel des Datums-Ticks fehlgeschlagen", exc_info=True)
            self._day_watch_id = None

    def _day_tick(self):
        try:
            self.poll_day_change()
        except Exception:
            logging.getLogger(__name__).exception("Datums-Tick fehlgeschlagen")
        finally:
            self._day_watch_id = self._root.after(_DAY_WATCH_MS, self._day_tick)

    def poll_day_change(self, today=None):
        """Rendert das Status-Label neu, wenn seit dem letzten Rendern ein
        neuer Tag begonnen hat. Sonst passiert nichts — der Tick läuft
        minütlich und soll nicht minütlich die Konfliktliste zählen."""
        today = today or datetime.date.today()
        if self._rendered_day == today:
            return
        self.update_status_label(today=today)

    def _conflict_count(self):
        if self._conflicts_store is not None:
            return self._conflicts_store.count_unresolved()
        return 0

    def _push(self, guard_timeout=0, timeout_seconds=15):
        return run_push_blocking(
            self._storage, self._settings, self._conflicts_store,
            self._base_path, timeout_seconds=timeout_seconds,
            data_lock=self._data_lock, sync_guard=self._sync_guard,
            guard_timeout=guard_timeout, sick_store=self._sick_store,
        )

    def on_pull_success(self):
        """Aus dem UI-Thread nach erfolgreichem Pull."""
        self._on_refresh()
        self.update_status_label()

    def on_pull_error(self, error, tb=""):
        _show_sync_error(self._root, error, tb)
        self.update_status_label()

    def status_tooltip(self, today=None):
        """Tooltip-Text zum Status-Label. Als Callable an attach_tooltip
        übergeben (Konvention für zustandsabhängigen Text), nicht als
        fertiger String — der Zustand wechselt ohne Neuaufbau des Widgets."""
        if not self._settings.get("sync_enabled"):
            return ""
        _text, _fg, tip = _status_view(
            self._conflict_count(), self._settings.get("last_pull_at"), today)
        return tip

    def update_status_label(self, today=None):
        if self._status_label is None:
            return
        if not self._settings.get("sync_enabled"):
            self._sync_button.pack_forget()
            self._status_label.pack_forget()
            self._status_label.config(text="")
            self._rendered_day = None
            return
        # Sichtbar machen, falls vorher versteckt. Reihenfolge wie Build-Time.
        if not self._sync_button.winfo_ismapped():
            self._sync_button.pack(side=tk.RIGHT, padx=(4, 0),
                                   before=self._next_button)
            self._status_label.pack(side=tk.RIGHT, padx=(8, 4),
                                    before=self._sync_button)
        today = today or datetime.date.today()
        text, fg, _tip = _status_view(
            self._conflict_count(), self._settings.get("last_pull_at"), today)
        self._status_label.config(text=text, fg=fg)
        self._rendered_day = today

    def on_sync_clicked(self):
        if not self._settings.get("sync_enabled"):
            themed_showinfo(
                self._root,
                "Synchronisation",
                "Synchronisation ist deaktiviert. In den Einstellungen aktivierbar.")
            return
        if self._sync_in_progress:
            return  # läuft bereits — Button ist nur optisch gedimmt
        self._sync_in_progress = True
        self._status_label.config(text="Synchronisiere…", fg=TEXT_MUTED)
        if self._sync_button is not None:
            set_icon_button_enabled(self._sync_button, False)
        self._runner.run(self._push, self._on_manual_done)

    def _on_manual_done(self, result):
        self._sync_in_progress = False
        if self._sync_button is not None:
            set_icon_button_enabled(self._sync_button, True)
        if result.get("skipped"):
            # Anderer Sync läuft bereits — dessen Callback aktualisiert die UI.
            self.update_status_label()
            return
        if not result.get("ok"):
            _show_sync_error(self._root, result.get("error", "?"),
                             result.get("tb", ""))
        self._on_refresh()
        self.update_status_label()

    def tray_sync(self):
        if not self._settings.get("sync_enabled"):
            return
        self._runner.run(self._push, self._on_tray_done)

    def _on_tray_done(self, result):
        if result.get("skipped"):
            return  # anderer Sync läuft — kein Toast, nichts hat sich geändert
        self._on_refresh()
        self.update_status_label()
        tray = self._get_tray()
        if tray is None:
            return
        tray.notify(
            _tray_toast(result.get("ok"), self._conflict_count(),
                       result.get("error", "?")),
            title="",
        )

    def push_on_quit(self):
        """Blockierender Push beim Beenden. Wartet per guard_timeout bis 5 s
        auf einen laufenden Sync (Worst Case gesamt ~10 s mit Push-Timeout).
        Kein tray.stop() (bleibt App-Lifecycle)."""
        if not self._settings.get("sync_enabled"):
            return
        try:
            result = self._push(guard_timeout=5, timeout_seconds=10)
        except Exception as e:
            result = {"ok": False, "error": e, "tb": traceback.format_exc()}
        if result.get("skipped"):
            logging.getLogger(__name__).warning(
                "Quit-Push übersprungen — ein anderer Sync läuft noch; "
                "lokale Daten syncen beim nächsten Start.")
            return
        if not result.get("ok"):
            _show_sync_error(
                self._root, result.get("error", "?"), result.get("tb", ""),
                suffix="Lokale Daten bleiben erhalten und werden beim "
                       "nächsten Start synchronisiert.",
            )
