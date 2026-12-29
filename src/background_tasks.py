"""Hintergrund-Tasks der App (Token-Refresh, Sender-Email, Update-Check,
Kalender-Reconcile) und die gemeinsame Thread-Mechanik.

Tk-frei und ohne Google-Imports auf Modulebene: `run_calendar_reconcile` kommt
aus `src.sync_runtime`, das seine Google-Wrapper selbst lazy zieht. UI-Arbeit
(Dialoge, Banner, Refresh) macht die Klasse nicht selbst, sondern liefert
Ergebnisse über `marshal` an Callbacks der App.
"""

import logging
import os
import threading
import time
import traceback

from src.mail import fetch_user_email, refresh_token_if_needed, TokenAuthError, TokenNetworkError
from src.oauth_utils import TokenKeyringUnavailable
from src import secret_migration
from src.sync_runtime import run_calendar_reconcile, run_vacation_purge
from src.changelog import fetch_changelog_entry
from src.updater import (
    REPO, UPDATE_CACHE_KEY, check_for_update, fetch_missing_changelog, is_newer,
    remember_check, should_check,
)
from src.version import installed_release_id, updates_supported

log = logging.getLogger(__name__)


class BackgroundTaskRunner:
    def __init__(self, marshal, settings, base_path, reservation_store,
                 calendar_active, storage=None, data_lock=None,
                 vacation_store=None):
        self._marshal = marshal                          # App._marshal_to_ui
        self._settings = settings
        self._base_path = base_path
        self._reservation_store = reservation_store
        self._calendar_active = calendar_active  # callable -> bool (Google-Kalender aktiv)
        self._storage = storage
        self._data_lock = data_lock                      # geteilter Store-RLock
        # vacation_store: letzter Parameter mit Default — `App` übergibt die
        # vorderen Argumente POSITIONAL. Ein Einfügen "neben reservation_store"
        # würde die nachfolgenden Positional-Args (calendar_active, storage)
        # stumm verschieben; kein Test fängt das ab, weil test_background_tasks.py
        # per **kw konstruiert (s. Docstring von run_calendar_reconcile).
        self._vacation_store = vacation_store
        # Zählt laufende `run`-Jobs, damit „Zeiterfassung entfernen“ (#50) sie
        # abwarten kann, bevor es Dateien löscht (`wait_idle`).
        self._active = 0
        self._idle = threading.Condition()

    def wait_idle(self, timeout: float, own: int = 0) -> bool:
        """Wartet, bis höchstens `own` Jobs laufen (`own=1`: der Aufrufer ist
        selbst einer). `False`, wenn die Zeit vorher abläuft."""
        deadline = time.monotonic() + timeout
        with self._idle:
            while self._active > own:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._idle.wait(remaining)
            return True

    def post(self, fn):
        """Gibt `fn` aus einem laufenden Worker an den UI-Thread, für Zwischenstände
        wie einen Fortschritt. Läuft durch dieselbe Queue wie `on_done`: was der Job
        selbst meldet, kommt vor seinem Ergebnis an."""
        self._marshal(fn)

    def run(self, fn, on_done=None):
        """Führt fn() in einem Daemon-Thread aus und liefert dessen Rückgabe
        via marshal an on_done auf dem UI-Thread."""
        def body():
            try:
                result = fn()
            except Exception:
                # N19: Auffangnetz. Ohne dieses stirbt der Worker bei einem
                # unerwarteten fn()-Fehler, und on_done feuert nie — ein Status-Label
                # bliebe z.B. auf "Synchronisiere…" hängen. Die Aufrufer gaten
                # ihre fn zwar selbst, der Runner verlässt sich aber nicht darauf.
                log.exception("Hintergrund-Task fehlgeschlagen")
                return
            if on_done is not None:
                # Lokale Bindung: Pyright trägt das None-Narrowing sonst nicht
                # in die Closure (reportOptionalCall-FP).
                done = on_done
                self._marshal(lambda: done(result))

        def worker():
            try:
                body()
            finally:
                with self._idle:
                    self._active -= 1
                    self._idle.notify_all()

        with self._idle:
            self._active += 1
        threading.Thread(target=worker, daemon=True).start()

    def refresh_token(self, on_auth_error, on_error, on_finished=None):
        """Erneuert den Gmail-Token beim Start im Hintergrund. Auth-Fehler ->
        on_auth_error(msg); unerwartete Fehler -> on_error(traceback);
        Netzwerkfehler werden still übergangen (Offline-Start).

        `on_finished()` kommt nach JEDEM Ausgang (UI-Thread), und zwar erst
        NACHDEM `on_auth_error`/`on_error` zurückgekehrt sind. Diese zeigen
        modale Dialoge, der Umzug der Zugangsdaten (#101) startet also erst
        nach dem Wegklicken. So schreibt er token.json nicht parallel zum
        Start-Refresh."""
        token_path = os.path.join(self._base_path, "token.json")

        def fn():
            try:
                refresh_token_if_needed(
                    token_path,
                    sync_enabled=self._settings.get("sync_enabled"),
                    gcal_enabled=self._settings.get("gcal_enabled"),
                )
                return None
            except TokenAuthError as e:
                return ("auth", str(e))
            except TokenNetworkError:
                return None
            except TokenKeyringUnavailable:
                # Nicht ungültig, nur gerade nicht lesbar — still wie ein
                # Netzfehler beim Offline-Start.
                log.warning("Token-Refresh: Schlüsselbund nicht erreichbar")
                return None
            except Exception:
                log.exception("Token-Refresh fehlgeschlagen")
                return ("error", traceback.format_exc())

        def on_done(outcome):
            if outcome is not None:
                kind, payload = outcome
                if kind == "auth":
                    on_auth_error(payload)
                else:
                    on_error(payload)
            if on_finished is not None:
                on_finished()

        self.run(fn, on_done)

    def migrate_secrets(self, webhook_store, on_done):
        """Zieht Klartext-Zugangsdaten in den Schlüsselbund (#101). Im Worker
        (der Schlüsselbund kann bis zum Watchdog blockieren); `on_done(report)`
        im UI-Thread. Ein unerwarteter Fehler wird geloggt und verschluckt —
        der Umzug ist ein Zusatz, nichts hängt von ihm ab, und der nächste
        Start versucht es erneut."""
        token_path = os.path.join(self._base_path, "token.json")

        def fn():
            try:
                return secret_migration.migrate(token_path, webhook_store)
            except Exception:
                log.exception("Umzug der Zugangsdaten fehlgeschlagen")
                return None

        def done(report):
            if report is not None:
                on_done(report)

        self.run(fn, done)

    def fetch_sender_email(self):
        """Holt einmalig pro Start die authentifizierte E-Mail über OAuth2-
        Userinfo und cached sie in settings.sender_email. Still bei fehlendem
        Token/Netz/Scope (der nächste Send-Dialog triggert den Re-Consent)."""
        token_path = os.path.join(self._base_path, "token.json")
        if not os.path.exists(token_path):
            return

        def fn():
            try:
                email = fetch_user_email(
                    token_path,
                    sync_enabled=self._settings.get("sync_enabled"),
                    gcal_enabled=self._settings.get("gcal_enabled"),
                )
            except Exception:
                log.exception("sender_email-Fetch fehlgeschlagen")
                return None
            return email

        def on_done(email):
            if email and email != self._settings.get("sender_email"):
                self._settings.set("sender_email", email)

        self.run(fn, on_done)

    def check_update(self, on_result):
        """Fragt laut `update_check_frequency`-Setting nach einer neueren
        Version (Default: 1x pro Kalendertag). Der Kanal hängt an
        `prerelease_updates_enabled`: ohne Opt-in nur echte Releases.
        `is_newer` wird bereits im Worker ausgewertet, damit
        on_result(release, newer) im UI-Thread keine ungeschützte Logik mehr
        ausführt. Jeder Ausgang hinterlässt eine eigene Logzeile (Drossel,
        ausgeschaltet, Abruf fehlgeschlagen, nichts gefunden, Ergebnis); kein
        Fehler erreicht den Nutzer. Dev-/Source-Builds prüfen nie
        (`version.updates_supported`)."""
        if not updates_supported():
            log.debug("Update-Check übersprungen: Dev-/Source-Build")
            return
        frequency = self._settings.get("update_check_frequency")
        last_check = self._settings.get("last_update_check_at")
        if not should_check(last_check, frequency):
            # Zwei verschiedene Gründe, die im Log unterscheidbar sein müssen:
            # ausgeschaltet vs. heute schon geprüft (ein Release nach dem
            # Check wird so erst am nächsten Intervall gefunden).
            if frequency == "never":
                log.info("Update-Check übersprungen: ausgeschaltet (Frequenz 'never')")
            else:
                log.info("Update-Check übersprungen: Drossel, Frequenz '%s', "
                         "zuletzt geprüft %s", frequency, last_check)
            return
        include_prereleases = bool(self._settings.get("prerelease_updates_enabled"))
        cache = self._settings.get(UPDATE_CACHE_KEY)

        def fn():
            try:
                release = check_for_update(REPO, include_prereleases)
                if release is None:
                    log.info("Update-Check: keine Veröffentlichung gefunden")
                    return None
                newer = is_newer(installed_release_id(), release.release_id)
                log.info("Update-Check: installiert %s, neueste %s (%s)",
                         installed_release_id(), release.release_id,
                         "neuer" if newer else "aktuell")
            except Exception:
                log.exception("Update-Check fehlgeschlagen")
                return None
            # Den Changelog gleich mitladen, damit der Updates-Tab beim Öffnen
            # vollständig ist (#579); einmal je Version. Ein Fehler dabei darf
            # Toast und Banner nicht verhindern.
            try:
                changelog = fetch_missing_changelog(
                    cache, release, installed_release_id(),
                    lambda version: fetch_changelog_entry(REPO, version))
            except Exception:
                log.warning("Update-Check: Changelog nicht geladen", exc_info=True)
                changelog = None
            return (release, newer, changelog)

        def on_done(result):
            if result is None:
                return
            release, newer, changelog = result
            on_result(release, newer)
            remember_check(self._settings, release, include_prereleases, changelog)

        self.run(fn, on_done)

    def _reconcile_store(self):
        """Reservierungs-Store für den Kalender-Abgleich — `None`, wenn
        Reservierungen aus sind: der Abgleich darf dann nichts in einen Store
        importieren, den die App nicht zeigt. Der Urlaub-Push läuft trotzdem."""
        if self._settings.get("reservations_enabled"):
            return self._reservation_store
        return None

    def reconcile_on_start(self, on_ok):
        """Gleicht beim Start den Google Kalender ab (Reservierungen, sofern an, und Urlaub).
        Fehler werden STILL geloggt (Offline-Start nicht stören); bei Erfolg
        on_ok(result) im UI-Thread (result enthält u.a. limit_warnings, #98)."""
        if not self._calendar_active():
            return

        def fn():
            return run_calendar_reconcile(
                self._reconcile_store(), self._settings, self._base_path,
                self._storage, data_lock=self._data_lock,
                vacation_store=self._vacation_store)

        def on_done(result):
            if result.get("ok"):
                on_ok(result)

        self.run(fn, on_done)

    def purge_vacations(self, on_done):
        """Räumt die Urlaubs-Events aus dem Kalender — Gegenstück zum
        Abschalten von `vacation_gcal_enabled` im Urlaubs-Dialog.

        Bewusst NICHT an `_calendar_active` gehängt wie
        `trigger_reconcile`: dort ist die Frage „soll ich pushen", hier „ist
        draußen etwas von mir liegengeblieben". Die Bedingungen prüft
        `run_vacation_purge` selbst und meldet ohne aktiven Kalender einen
        stillen Erfolg.
        """
        def fn():
            return run_vacation_purge(
                self._settings, self._base_path, self._vacation_store,
                data_lock=self._data_lock)

        self.run(fn, on_done)

    def trigger_reconcile(self, on_done):
        """Stößt nach einer Reservierungs- oder Urlaubsänderung den
        Abgleich an. Das Ergebnis geht IMMER an on_done(result) (User hat
        aktiv gespeichert und erwartet Feedback)."""
        if not self._calendar_active():
            return

        def fn():
            return run_calendar_reconcile(
                self._reconcile_store(), self._settings, self._base_path,
                self._storage, data_lock=self._data_lock,
                vacation_store=self._vacation_store)

        self.run(fn, on_done)
