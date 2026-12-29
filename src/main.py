# src/main.py
import logging
import os
import platform
import sys
import threading
import time
import tkinter as tk
import uuid
from tkinter import messagebox
from typing import Any

# OAuthlib bricht den Flow ab, wenn die zurückgegebenen Scopes nicht exakt mit
# den angeforderten matchen. Google fügt aber bei Identity-Scopes wie
# userinfo.email automatisch 'openid' hinzu — die Lib wirft dann
# "Scope has changed". Diese Env-Variable lockert den Check; muss VOR dem
# Import von google_auth_oauthlib stehen (frühester Punkt: main.py).
#
# N15 (bewusste, eng begrenzte Sicherheits-Lockerung): entschärft NUR die
# Client-seitige Scope-Gleichheitsprüfung von oauthlib. Welche Scopes tatsächlich
# gewährt wurden, erzwingt weiterhin Google serverseitig; ein echter Scope-Upgrade
# (fehlender Scope im Token) wird separat über discard_token_for_scope_upgrade
# (oauth_utils.py) erkannt und per frischem Consent nachgeholt. Kein Blankoscheck.
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

from src import dpi, startup_failure, sync_history
from src.autostart import migrate_legacy_autostart, refresh_linux_target
from src.conflicts_store import ConflictsStore
from src.desktop_entry import ensure_icon, write_menu_entry
from src.device_id import derive_device_id
from src.devices import default_device_name
from src.logging_setup import active_log_file, setup_logging
from src.paths import get_base_path, get_resource_path
from src.reservations import ReservationStore, migrate_reservations_enabled
from src.settings import Settings, clamp_ui_scale
from src.storage import Storage
from src.sick_days import SickStore
from src.vacations import VacationStore
from src.startup_info import describe_environment, describe_features
from src.sync_runtime import run_pull_in_background
from src.theme import apply_widget_defaults, init_fonts
from src.ui import App
from src.version import build_channel, version_label
from src.webhook_store import WebhookStore
from src.smtp_store import SmtpStore
from src.mobile_keys import MobileKeyStore
from src.mobile_box_cursor import MobileBoxCursor
from src.mobile_box_store import MobileBoxStore
from src.mobile_relay_store import MobileRelayStore
from src.mobile_store import MobileStore

# Muss exakt zum AppMutex-Wert in installer.iss passen. Der Installer prüft
# beim Start, ob dieser Mutex existiert, und bittet den User, die App manuell
# zu schließen, statt (wie der standardmäßige Restart-Manager-Weg,
# CloseApplications) automatisch zu versuchen — Letzteres scheitert bei uns,
# weil ein aktives Minimize-to-Tray den dabei gesendeten WM_CLOSE nur als
# Fenster-Verstecken behandelt (App._on_close), der Prozess also weiterläuft
# und die .exe-Datei blockiert bleibt.
_APP_MUTEX_NAME = "ZeiterfassungAppMutex"


def _hold_app_mutex():
    """Hält für die Lebensdauer des Prozesses einen benannten Win32-Mutex
    (nur installierte Windows-Builds) — reiner Existenz-Marker für
    installer.iss (AppMutex, s. dort). Windows gibt den Handle beim
    Prozessende automatisch frei (auch bei Crash), kein explizites Release
    nötig; der Rückgabewert muss aber am Leben gehalten werden (sonst schließt
    Python das Handle beim GC), s. Aufrufer in main()."""
    if platform.system() != "Windows" or not getattr(sys, "frozen", False):
        return None
    try:
        import ctypes
        return ctypes.windll.kernel32.CreateMutexW(None, False, _APP_MUTEX_NAME)
    except OSError:
        return None


RETRY_DELAY_S = 1.5


def _retry_once(open_store):
    """`open_store()`, nach einem `OSError` und kurzer Pause genau ein zweites Mal (#629): beim Login
    halten Virenscanner, Backup oder Sync-Programm eine Datei oft nur einen Moment fest. Der zweite
    Fehler läuft hoch. `open_store` muss wiederholbar sein; die Stores sind es, ein `OSError` beim
    Laden heißt, dass die Datei unverändert liegt (Lesen oder Beiseitelegen gescheitert)."""
    try:
        return open_store()
    except OSError:
        logging.getLogger(__name__).warning(
            "Datei beim Start nicht zugänglich, neuer Versuch in %.1f s", RETRY_DELAY_S, exc_info=True)
    time.sleep(RETRY_DELAY_S)
    return open_store()


def _open_settings(base, lock):
    """Einstellungen samt Geräte-ID und -Namen. Ein Schritt, damit `_retry_once` sie neu von der
    Platte lädt: `Settings.set` ändert den Speicher vor dem Schreiben, eine neue Geräte-ID gälte
    nach einem gescheiterten Schreiben sonst als gespeichert."""
    settings = Settings(os.path.join(base, "settings.json"), lock=lock)
    settings.device_id_for_sync = _ensure_device_id(settings)
    _ensure_device_name(settings)
    return settings


def _ensure_device_id(settings) -> str:
    """Liefert die garantiert vorhandene Device-ID für den Sync.

    Installierte Builds (frozen): aus einer stabilen, pro OS-Installation
    eindeutigen Hardware-ID abgeleitet (device_id.py) — übersteht damit eine
    Neuinstallation der App, anders als eine rein in settings.json persistierte
    Zufalls-UUID (die beim Reinstall verloren geht). Wird bei jedem Start neu
    abgeleitet und persistiert (statt nur einmalig), damit die Anzeige in
    Einstellungen → Google konsistent bleibt und ein späterer erfolgreicher
    Resolve einen früheren Fallback-Wert wieder korrigiert.

    Repo-/Skript-Modus (`python -m src.main`) UND der Fallback, falls die
    Hardware-ID nicht lesbar ist (fehlende Berechtigung o.ä.): wie bisher eine
    bei Erststart generierte, in settings.json persistierte Zufalls-UUID —
    bewusst NICHT hardware-abgeleitet, sonst hätte eine parallel zu einer
    echten Installation laufende Dev-Instanz auf demselben Rechner dieselbe
    device_id (device_id.py hat die Begründung)."""
    if getattr(sys, "frozen", False):
        derived = derive_device_id()
        if derived:
            settings.set("device_id", derived)
            return derived
    device_id = settings.get("device_id")
    if not device_id:
        device_id = str(uuid.uuid4())
        settings.set("device_id", device_id)
    return device_id


def _ensure_device_name(settings) -> str:
    """Liefert den Anzeigenamen dieses Geräts und belegt ihn beim allerersten
    Start aus dem Hostnamen vor (s. `devices.default_device_name`).

    Die Vorbelegung läuft **genau einmal**, gemerkt über
    `device_name_initialized`: wer den Namen im Einstellungen-Dialog bewusst
    leert, will die Geräte-ID sehen — ein Neustart darf ihm den Hostnamen
    nicht wieder unterschieben. Ein leerer Name ist ein gültiger Zustand, kein
    fehlender Wert."""
    if not settings.get("device_name_initialized"):
        updates: dict[str, Any] = {"device_name_initialized": True}
        if not (settings.get("device_name") or ""):
            updates["device_name"] = default_device_name()
        settings.set_many(updates)
    return settings.get("device_name") or ""


def _sweep_orphan_tombstones(storage, reservation_store, settings, base,
                             sick_store=None) -> int:
    """Verwirft beim Start Tombstones, die nie einen Abnehmer bekommen (N6).

    Storage-Tombstones löst nur ein Drive-Sync ein, Reservierungs-Tombstones
    nur ein Kalender-Reconcile. Ohne das jeweilige Feature bleibt jeder
    gelöschte Tag als Zeile liegen — dauerhaft, weil der einzige GC-Pfad
    (Kompaktierung) am Google-Tab hängt.

    Ob je gesynct/abgeglichen wurde, entscheidet NICHT allein settings.json:
    ein korruptes settings.json setzt `Settings` auf Defaults zurück (M4), ein
    tatsächlich gesyncter Rechner sähe dann per `never_synced`/`never_reconciled`
    wie 'nie gesynct' aus und verlöre hier irreversibel seine Tombstones
    (Resurrection gelöschter Tage). Der persistente `sync_history`-Marker ist
    die dauerhafte Gegenprobe: ist er gesetzt, unterbleibt der jeweilige Sweep
    auch nach einem Settings-Reset (Fail-safe: im Zweifel behalten).

    Liegt noch ein Sync-Apply-Journal, bleiben die Storage-Tombstones ebenfalls: ohne sie
    brächte es einen gelöschten Tag beim nächsten Start zurück (#638).

    Liefert die Gesamtzahl verworfener Tombstones (für Tests/Logging)."""
    from src import reservations_sync, sync, sync_journal
    dropped = 0
    if not (sync_history.ever_synced(base)
            or os.path.exists(os.path.join(base, sync_journal.JOURNAL_FILENAME))):
        dropped += sync.drop_orphan_tombstones(storage, settings,
                                               sick_store=sick_store)
    if not sync_history.ever_reconciled(base):
        dropped += reservations_sync.drop_orphan_reservation_tombstones(
            reservation_store, settings)
    if dropped:
        logging.getLogger(__name__).info(
            "%d verwaiste Tombstone(s) verworfen (nie gesynct/abgeglichen)", dropped)
    return dropped


NO_DISPLAY_MSG = (
    "Kein Display gefunden — Zeiterfassung braucht eine grafische Sitzung. "
    "Bitte aus einem Terminal im Desktop starten (per SSH fehlt das Display; "
    "`ssh -X` zeigt das Fenster, das Tray-Icon aber nicht).")


def _create_root(tk_factory=None):
    """Erzeugt den Tk-Root — oder beendet mit einer verständlichen Meldung.

    Ohne Display (SSH, TTY, Container) scheitert schon dieser Aufruf. Vorher
    stand im Terminal nur PyInstallers „Failed to execute script 'main'", der
    Grund landete allein im Log (#145). Ein Hinweisdialog ist hier unmöglich —
    genau das Display fehlt, das er bräuchte; stderr ist der einzige Kanal.
    Nur dieser eine Aufruf ist abgesichert: ein TclError später im Lauf ist
    ein anderer Fehler und läuft weiter in den globalen Excepthook.
    """
    factory = tk_factory or tk.Tk   # erst beim Aufruf auflösen (Test-Patches)
    try:
        return factory()
    except tk.TclError as exc:
        text = str(exc)
        message = (NO_DISPLAY_MSG if "display" in text.lower()
                   else f"Tk konnte nicht gestartet werden: {text}")
        logging.getLogger(__name__).error(message)
        # --noconsole (Windows): sys.stderr ist None. Der Fall ist dort
        # praktisch ausgeschlossen, darf aber nicht selbst zum Absturz werden.
        if sys.stderr is not None:
            print(message, file=sys.stderr)
        raise SystemExit(1) from exc


def _apply_ui_scaling(root, factor, system_factor=1.0):
    """Legt die per UI-Faktor skalierten App-Fonts an (ersetzt das frühere
    `tk scaling`, das auf macOS/Aqua die Punkt-Fonts nicht skalierte → Slider dort
    wirkungslos). MUSS vor dem Aufbau der App-Widgets laufen, damit
    measure_max_width die skalierten Fonts misst und die Fenstergeometrie pinnt.

    `system_factor` ist die Anzeigeskalierung des Systems
    (`dpi.init_system_scale`: Windows #157, Linux Xveyn#167), `ui_scale` gilt
    zusätzlich. `pin_tk_scaling` hält Tk davon ab, die Punkt-Schriften ein
    zweites Mal zu vergrößern."""
    dpi.pin_tk_scaling(root)
    init_fonts(root, clamp_ui_scale(factor) * system_factor)


def _refresh_linux_integration(base):
    """Linux-Desktop-Integration beim Start nachziehen (best-effort).

    Zwei Selbstheilungen mit derselben Ursache: wer die AppImage von Hand
    herunterlädt, bekommt eine Datei mit der Version im Namen — Menüeintrag
    und Autostart zeigten sonst auf die alte. Der Menüeintrag entsteht auch
    für ein Binary ohne AppImage (Ziel dann `sys.executable`, #298). (Das In-App-Update ersetzt
    dagegen `$APPIMAGE` an Ort und Stelle, dort ändert sich der Pfad nicht.)

    Dazu wird ein `<name>.old` weggeräumt, das das In-App-Update als Rollback
    hinterlassen hat: dass dieser Prozess läuft, IST der Beweis, dass die neue
    Datei startet.

    Fehler sind hier NIE fatal — ein nicht geschriebener Menüeintrag ist der
    Status quo, ein verhinderter Start wäre eine Regression (Muster wie beim
    Logging-Setup in main()).
    """
    try:
        refresh_linux_target(base)
    except Exception:
        logging.getLogger(__name__).warning(
            "Autostart-Pfad konnte nicht nachgezogen werden", exc_info=True)

    if platform.system() != "Linux" or not getattr(sys, "frozen", False):
        return
    appimage = os.environ.get("APPIMAGE")
    if appimage:
        from src.self_update import sweep_appimage_backup
        if sweep_appimage_backup(appimage):
            logging.getLogger(__name__).info(
                "Rollback-Datei des letzten Updates entfernt")

    # Ohne `$APPIMAGE` ist der gefrorene Build die Programmdatei selbst
    # (z. B. ein Binary in ~/.local/bin) — dasselbe Ziel wie beim Autostart
    # (`resolve_autostart_target`), sonst fehlte er im Anwendungsmenü (#298).
    try:
        write_menu_entry(appimage or sys.executable,
                         ensure_icon(get_resource_path(), base))
    except Exception:
        logging.getLogger(__name__).warning(
            "Menüeintrag konnte nicht geschrieben werden", exc_info=True)


def main():
    try:
        base = get_base_path()
    except Exception as exc:
        # Bewusst alles (#620): ohne Datenordner gibt es weder Log noch Daten, mit --noconsole
        # endete der Start sonst spurlos. Kein Schlucken: gemeldet, dann beendet.
        _report_startup_failure(exc, None, None)
        raise SystemExit(1) from exc
    try:
        setup_logging(base)
        logging.getLogger(__name__).info("%s", describe_environment(
            label=version_label(), channel=build_channel(),
            frozen=bool(getattr(sys, "frozen", False)), system=platform.system(),
            platform_text=platform.platform(), machine=platform.machine(),
            python=platform.python_version(), tk=tk.TkVersion, env=os.environ))
    except Exception:
        # N13: bewusst still — schlägt das Logging-Setup selbst fehl, gibt es
        # keinen Kanal, in den man den Fehler schreiben könnte (und --noconsole
        # schluckt stderr). Setup-Fehler sind nicht-fatal, die App läuft weiter.
        pass

    # Deinstallation (installer.iss): Schlüsselbund-Einträge abräumen und
    # sofort beenden — ohne Tk, ohne Single-Instance-Guard, ohne
    # Autostart-Migration (die schriebe sonst den Run-Wert, den der
    # Uninstaller gerade entfernt).
    if "--forget-secrets" in sys.argv:
        try:
            from src import secret_migration
            secret_migration.forget_all(base)
        except Exception:
            logging.getLogger(__name__).exception(
                "Abräumen des Schlüsselbunds fehlgeschlagen")
        return

    from src import single_instance

    try:
        migrate_legacy_autostart(base)
    except Exception:
        logging.getLogger(__name__).warning(
            "Autostart-Migration fehlgeschlagen", exc_info=True)

    _refresh_linux_integration(base)

    guard = None
    try:
        guard = single_instance.acquire(base, show_requested="--minimized" not in sys.argv)
        if guard is None:
            return  # Eine Instanz läuft bereits; sie hat SHOW/PING erhalten.
    except Exception:
        logging.getLogger(__name__).warning(
            "Single-Instance-Guard-Fehler — Start ohne Guard", exc_info=True)
        guard = None

    # Referenz muss für die Prozesslaufzeit gehalten werden (s. _hold_app_mutex).
    _app_mutex = _hold_app_mutex()  # noqa: F841

    progress = _StartProgress()
    try:
        root = _start(base, guard, progress)
    except Exception as exc:
        # Bewusst alles (#620): jeder Fehler bis zur Mainloop endete sonst spurlos (--noconsole
        # schluckt stderr). Kein Schlucken: gemeldet, dann beendet. Eine Datei, die sich weder
        # lesen noch beiseitelegen lässt, verhindert den Start weiterhin (Audit N4). Ab dem
        # Fenster bleibt der Port belegt: lokale API, Handy-Instanz und Tray können schon laufen,
        # eine zweite Instanz schriebe daneben in dieselben Dateien.
        _report_startup_failure(exc, None if progress.window else guard, active_log_file())
        raise SystemExit(1) from exc
    root.mainloop()


class _StartProgress:
    """Wie weit `_start` kam: ab dem Fenster können Tray, lokale API und Handy-Instanz laufen."""

    def __init__(self):
        self.window = False


def _start(base, guard, progress):
    """Lädt Einstellungen und Stores, holt Unvollständiges nach und baut das Fenster; liefert den
    Root für die Mainloop. Scheitert es nach dem Root, wird er zerstört, bevor die Ausnahme
    weiterläuft: ein halb gebautes Fenster liefe sonst hinter der Meldung weiter (Timer, Worker,
    weitere Fehlerdialoge). Tray, lokale API und Handy-Instanz können dann schon laufen; ihre
    Threads sind Daemons und enden mit dem Prozess, bis dahin hält `main` den Port."""
    # Geteilter Daten-Lock über die sechs Daten-Stores (Audit H1/H2) + Sync-Guard.
    # data_lock: RLock (reentrant — der Sync-Apply-Block ruft gelockte
    # Store-Methoden). sync_guard: bewusst plain Lock, NIE RLock — er wird
    # thread-übergreifend acquired/released (Lock erlaubt das, RLock nicht).
    data_lock = threading.RLock()
    sync_guard = threading.Lock()

    settings = _retry_once(lambda: _open_settings(base, data_lock))
    device_id = settings.device_id_for_sync
    try:
        logging.getLogger(__name__).info("%s", describe_features(settings.get))
    except Exception:
        # Reine Diagnose: darf den Start nie verhindern.
        logging.getLogger(__name__).debug(
            "Funktionsübersicht konnte nicht gebaut werden", exc_info=True)

    storage = _retry_once(lambda: Storage(os.path.join(base, "zeiterfassung.json"),
                                          device_id=device_id, lock=data_lock))

    conflicts_store = _retry_once(lambda: ConflictsStore(
        os.path.join(base, "conflicts.json"), lock=data_lock))

    # Der Abgleich-Stand bestimmt den Stempel reparierter Tage (#622).
    reservation_store = _retry_once(lambda: ReservationStore(
        os.path.join(base, "reservations.json"), lock=data_lock,
        calendar_watermark=settings.get("last_calendar_sync_at")))

    # Urlaubsperioden. Am geteilten data_lock, weil reconcile_vacations
    # Snapshot → Apply unter demselben Lock klammert (Audit H1/H2) — anders
    # als webhook_store, der keinen Sync-Flow hat und sich deshalb bewusst
    # einen eigenen anlegt. Der Store reist NICHT per Drive-Sync und ist
    # bewusst NICHT an gcal_enabled gekoppelt: Urlaub funktioniert ohne
    # Google, nur der Kalender-Push nicht.
    vacation_store = _retry_once(lambda: VacationStore(
        os.path.join(base, "vacations.json"), lock=data_lock))

    # Krankheitstage: am geteilten data_lock, weil sie im Sync-Doc reisen und
    # Snapshot → Merge → Apply unter demselben Lock klammern (Audit H1/H2).
    sick_store = _retry_once(lambda: SickStore(
        os.path.join(base, "sick.json"), device_id=device_id, lock=data_lock))

    # BEWUSST OHNE den geteilten data_lock — der Store legt sich seinen eigenen an.
    # Der geteilte Lock (Audit H1/H2) existiert, um Snapshot→Merge→Apply der
    # SYNC-Flows über storage/settings/conflicts/reservations atomar zu klammern.
    # Webhooks nehmen an keinem dieser Flows teil: sie sind gerätelokal, stehen
    # nicht im Sync-Doc, nicht im Merge und nicht im Journal. Es gibt also keine
    # übergreifende Invariante, die sie mitziehen müssten.
    #
    # Ihn trotzdem zu teilen hätte einen realen Preis: `save`/`delete` halten den
    # Lock über den icacls-Subprozess (timeout=15) plus bis zu vier Retries à
    # 200 ms. Auf einem hängenden Netzlaufwerk blockierte das Speichern eines
    # Webhooks damit jeden anderen Store und einen laufenden Drive-Sync — für
    # nichts.
    webhook_store = WebhookStore(os.path.join(base, "webhooks.json"))

    # Kein geteilter Daten-Lock, aus denselben Gründen wie beim webhook_store:
    # SMTP-Konten nehmen an keinem Sync-Flow teil, und save/delete halten den
    # Lock über den icacls-Subprozess.
    smtp_store = SmtpStore(os.path.join(base, "smtp.json"))

    # Gekoppelte Handys (#221): gerätelokal, eigener Lock, nur Token-Hashes. Nimmt an
    # keinem Sync-Flow teil; die Handy-Instanz selbst startet nur bei `mobile_enabled`.
    mobile_store = MobileStore(os.path.join(base, "mobile_devices.json"))
    mobile_keys = MobileKeyStore(os.path.join(base, "mobile_keys.json"))
    mobile_relay_store = MobileRelayStore(os.path.join(base, "mobile_relay.json"))
    mobile_box_store = MobileBoxStore(os.path.join(base, "mobile_box.json"))
    mobile_box_cursor = MobileBoxCursor(os.path.join(base, "mobile_box_cursor.json"))

    # M6: einen abgebrochenen Sync-Apply nachholen, bevor irgendein Sync-Thread startet (noch
    # single-threaded, kein data_lock nötig). Kein Journal → No-op. Bleibt es oder ein Store
    # gesperrt, startet die App trotzdem: das Journal überschreibt nichts (#638) und wartet auf
    # den nächsten Start oder Abgleich.
    from src import sync_journal
    try:
        _retry_once(lambda: sync_journal.recover_pending_apply(
            os.path.join(base, sync_journal.JOURNAL_FILENAME),
            storage, settings, conflicts_store, sick_store=sick_store))
    except OSError:
        logging.getLogger(__name__).warning(
            "Sync-Apply-Journal nicht nachgeholt — es bleibt für den nächsten Start liegen",
            exc_info=True)

    # Temp-Reste abgestürzter Schreibvorgänge (#572): sie tragen den ganzen Stand und blieben sonst
    # bis zum Entfernen liegen. Das Journal selbst passt auf kein Muster. Nicht-fatal.
    try:
        from src import stale_temps
        stale_temps.sweep(base)
    except Exception:
        logging.getLogger(__name__).exception(
            "Aufräumen der Temp-Reste fehlgeschlagen (nicht-fatal)")

    # Reservierungen hingen bis dahin an gcal_enabled (einmalige Umstellung,
    # s. reservations.migrate_reservations_enabled). Nicht-fatal wie die
    # übrigen Startschritte: ein Schreibfehler darf den Start nicht verhindern.
    try:
        migrate_reservations_enabled(settings)
    except Exception:
        logging.getLogger(__name__).exception(
            "Reservierungs-Umstellung fehlgeschlagen (nicht-fatal)")

    # N6: Tombstones ohne Sync-/Kalender-Partner verwerfen. Hier, weil der
    # Prozess noch single-threaded ist (kein data_lock nötig) und der Sweep
    # vor dem ersten Rendern durch sein soll. Nicht-fatal wie die übrigen
    # Startschritte (setup_logging/migrate_legacy_autostart/single_instance):
    # ein Schreibfehler (Platte voll o.ä.) darf den Start nicht verhindern —
    # --noconsole schluckt stderr, ein Crash hier wäre spurlos.
    try:
        _sweep_orphan_tombstones(storage, reservation_store, settings, base,
                                 sick_store=sick_store)
    except Exception:
        logging.getLogger(__name__).exception(
            "Tombstone-Sweep fehlgeschlagen (nicht-fatal)")

    # Vor dem ersten Fenster: danach lässt Windows die DPI-Awareness nicht
    # mehr ändern (#157). Unter Linux der Faktor aus Xft.dpi (Xveyn#167),
    # dort einmalig mit Umrechnung eines bisher ausgleichenden ui_scale.
    # Unter macOS ein No-op mit Faktor 1,0.
    system_factor = dpi.init_system_scale(tk_version=tk.TkVersion)
    dpi.migrate_ui_scale(settings)
    # Tks Schriftbackend skaliert sonst selbst mit Xft.dpi (Xveyn#199).
    dpi.neutralize_xft_dpi()
    root = _create_root()
    progress.window = True
    try:
        _apply_ui_scaling(root, settings.get("ui_scale"), system_factor)
        apply_widget_defaults(root)
        app = App(root, storage, settings, base_path=base, conflicts_store=conflicts_store,
                  reservation_store=reservation_store, single_instance=guard,
                  data_lock=data_lock, sync_guard=sync_guard, webhook_store=webhook_store,
                  vacation_store=vacation_store, sick_store=sick_store,
                  smtp_store=smtp_store,
                  mobile_store=mobile_store, mobile_keys=mobile_keys,
                  mobile_relay_store=mobile_relay_store,
                  mobile_box_store=mobile_box_store,
                  mobile_box_cursor=mobile_box_cursor)

        if "--minimized" in sys.argv:
            root.iconify()

        if guard is not None:
            guard.serve(lambda: app._marshal_to_ui(app._restore_from_tray))

        if settings.get("sync_enabled"):
            def _on_sync_done(ok, error, tb=""):
                def apply():
                    # Der Startup-Sync läuft im Daemon-Thread und marshallt sein
                    # Ergebnis über `_marshal_to_ui` zurück. Schließt der Nutzer das Fenster,
                    # bevor dieser Callback feuert, ist der Tk-Interpreter bereits
                    # zerstört — jeder winfo-/config-Aufruf wirft dann
                    # "application has been destroyed". Der Callback ist dann
                    # gegenstandslos und wird verworfen (vgl. tooltip.py).
                    try:
                        if ok:
                            app.on_sync_pull_success()
                        else:
                            app.on_sync_pull_error(error, tb)
                    except tk.TclError:
                        pass
                app._marshal_to_ui(apply)
            threading.Thread(
                target=run_pull_in_background,
                args=(storage, settings, conflicts_store, base, _on_sync_done),
                kwargs={"data_lock": data_lock, "sync_guard": sync_guard,
                        "sick_store": sick_store},
                daemon=True,
            ).start()
    except BaseException:
        # Aufräumen und weiterwerfen (#620), s. Docstring.
        _discard_window(root)
        raise
    return root


def _discard_window(root):
    """Bricht die Timer des halb gebauten Fensters ab und zerstört es: die Timer liefen sonst in
    der Ereignisschleife der Meldung gegen den zerstörten Interpreter („invalid command name“)."""
    try:
        for timer in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(timer)
    except tk.TclError:
        logging.getLogger(__name__).debug("Timer ließen sich nicht abbrechen", exc_info=True)
    _destroy_quietly(root)


def _destroy_quietly(root):
    try:
        root.destroy()
    except tk.TclError:
        logging.getLogger(__name__).debug("Root ließ sich nicht zerstören", exc_info=True)


def _report_startup_failure(exc, guard, log_path):
    """Meldet einen gescheiterten Start (#620): Log samt Traceback, Single-Instance-Port frei, wenn
    `guard` übergeben ist (ein zweiter Start während der Meldung schickte sonst nur SHOW an diesen
    Prozess, der nie ein Fenster zeigt), Text nach stderr und als native Meldung. Wirft nie;
    beenden muss der Aufrufer."""
    log = logging.getLogger(__name__)
    log.error("Start abgebrochen", exc_info=exc)
    if guard is not None:
        guard.release()
    text = startup_failure.failure_text(exc, log_path)
    if sys.stderr is not None:
        try:
            print(text, file=sys.stderr)
        except (OSError, ValueError):
            log.debug("Startfehler nicht nach stderr geschrieben", exc_info=True)
    try:
        _show_native(startup_failure.TITLE, text)
    except Exception:
        # Bewusst alles: die Meldung ist best effort, der Grund steht schon im Log und auf stderr.
        log.warning("Meldung zum gescheiterten Start nicht angezeigt", exc_info=True)


def _show_native(title, text, tk_factory=None):
    """Native Meldung auf einem eigenen, verborgenen Root (Konvention „unerwartet → nativ“: ein
    themed Dialog braucht das Theme, dessen Aufbau gerade gescheitert sein kann). `-topmost` für
    Windows: ein verborgener Root hat keinen Taskleisten-Eintrag, die Meldung läge beim Autostart
    sonst hinter anderen Fenstern; unter X11 wirkt es nicht, dort ordnet der Fenstermanager. Ohne
    Display bleibt es bei Log und stderr."""
    factory = tk_factory or tk.Tk   # erst beim Aufruf auflösen (Test-Patches)
    try:
        root = factory()
    except tk.TclError:
        logging.getLogger(__name__).warning(
            "Gescheiterter Start ohne Fenster gemeldet (kein Display)", exc_info=True)
        return
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        messagebox.showerror(title, text, parent=root)
    finally:
        _destroy_quietly(root)


if __name__ == "__main__":
    main()
