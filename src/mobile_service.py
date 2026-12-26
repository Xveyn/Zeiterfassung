# src/mobile_service.py
# pyright: reportOptionalMemberAccess=true
"""Lebenszyklus der Handy-Instanz (#221), Tk-frei.

`MobileService.apply()` liest `mobile_enabled`/`mobile_port`/`mobile_address` aus den
Settings und bringt den Server in den passenden Zustand — im Worker, nie im
UI-Thread (`netinfo` löst einen Hostnamen auf und kann blockieren). Das Ergebnis ist
ein `MobileStatus` samt Grund, den der Tab „Mobil" (PR 5) anzeigt.

Gebunden wird nur auf die gewählte LAN-Adresse (`netinfo.pick_address`), nie auf
`0.0.0.0`. Fehlt die gewählte Adresse (DHCP, anderes WLAN), ist der Zustand `error`
mit dem Grund `address_gone` und es läuft nichts: die Adresse wird nie still durch
eine andere ersetzt. Wird ein laufender Server gestoppt (oder die Handy-Erfassung
ausgeschaltet), schließt das die offene Kopplungssitzung — der QR-Code nannte dessen
Adresse. Lief keiner, bleibt sie offen: sie kann dem Relay-Weg gehören.

Die Geräteverwaltung (`list_devices`, `revoke`, `revoke_all`) und `pair_link` liegen
hier, weil sie sich den `devices_lock` mit den Routen teilen müssen. `revoke` und
`revoke_all` schreiben (Datei): im Worker aufrufen. `list_devices`, `key_locations` und
`can_test` lesen die Lesestände der Stores ohne Sperre (`MobileStore.view`,
`MobileKeyStore.where`, `MobileRelayStore.get`) und dürfen im UI-Thread laufen: die Schreiber
halten ihre Sperre über `fsync` bzw. `icacls`, und der Reiter „Mobil“ liest alle 500 ms (#260).
"""
from __future__ import annotations

import dataclasses
import errno
import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src import mobile_pairing, mobile_routes, netinfo, push_relay
from src.api_auth import Policy
from src.api_server import ApiServer
from src.api_service import parse_port

if TYPE_CHECKING:
    from src.mobile_store import Record

_log = logging.getLogger(__name__)

DEFAULT_PORT = 17654

STATE_OFF = "off"
STATE_RUNNING = "running"
STATE_STARTING = "starting"
STATE_ERROR = "error"

REASON_INVALID_PORT = "invalid_port"
REASON_NO_ADDRESS = "no_address"
REASON_ADDRESS_GONE = "address_gone"
REASON_PORT_IN_USE = "port_in_use"
REASON_START_FAILED = "start_failed"
REASON_CLOSED = "closed"

# Anteil der 32 Verbindungsplätze (api_server._MAX_CONNECTIONS), den eine einzelne
# Absender-IP belegen darf: ein Gerät im WLAN soll nicht ohne Token alle Plätze halten.
# Bremst ein Gerät, keinen Angreifer mit mehreren Adressen (docs/known-limitations.md).
MAX_CONNECTIONS_PER_CLIENT = 8

# Windows meldet einen belegten Port mit WSAEADDRINUSE (10048), einen mit
# SO_EXCLUSIVEADDRUSE fremd gebundenen mit WSAEACCES (10013).
_WINERRORS_IN_USE = (10048, 10013)


BoxCleanup = Callable[[Iterable[str] | None], None]


@dataclass(frozen=True)
class MobileStatus:
    state: str
    address: str | None = None
    port: int | None = None
    reason: str = ""


def _port_in_use(exc: OSError) -> bool:
    return (exc.errno in (errno.EADDRINUSE, errno.EACCES)
            or getattr(exc, "winerror", None) in _WINERRORS_IN_USE)


class MobileService:
    def __init__(self, settings: Any, context: mobile_routes.MobileContext, *,
                 run: Callable[..., None],
                 on_status: Callable[[MobileStatus], None] | None = None,
                 lan_candidates: Callable[[], list[str]] = netinfo.lan_candidates,
                 box_cleanup: BoxCleanup | None = None) -> None:
        self._settings = settings
        # Räumt nach einem Widerruf die Relay-Boxen ab (`RelayService.forget_devices`, #358);
        # gesetzt über `set_box_cleanup`, weil der Relay-Dienst erst mit `context` gebaut wird.
        self._box_cleanup = box_cleanup
        # Löst nach einer Kopplung im WLAN die Relay-Box des Geräts (`RelayService.release_after_lan_pairing`,
        # #653); gesetzt über `set_lan_pair_hook`, aus demselben Grund wie der Aufräumer.
        self._lan_pair_hook: Callable[[str], None] | None = None
        # Die Routen fragen `closing` unter dem Lock: nach `shutdown()` (Beenden,
        # Entfernen, Neustart) koppelt und gleicht keine Route mehr ab.
        self._on_paired_outer = context.on_paired
        self._on_pair_failed_outer = context.on_pair_failed
        self._on_unpaired_outer = context.on_unpaired
        self._on_lan_paired_outer = context.on_lan_paired
        self._pair_failures = 0
        self._context = dataclasses.replace(context, closing=lambda: self._closed,
                                            on_paired=self._on_paired,
                                            on_pair_failed=self._on_pair_failed,
                                            on_unpaired=self._on_unpaired,
                                            on_lan_paired=self._on_lan_paired)
        self._run = run
        self._on_status = on_status
        self._lan_candidates = lan_candidates
        self._lock = threading.Lock()
        self._server: ApiServer | None = None
        self._running: tuple[str, int] | None = None
        self._status = MobileStatus(STATE_OFF)
        self._closed = False

    @property
    def status(self) -> MobileStatus:
        return self._status

    @property
    def pairing(self) -> mobile_pairing.PairingSession:
        return self._context.pairing

    @property
    def context(self) -> mobile_routes.MobileContext:
        """Der Kontext der Routen, mit `closing`/`on_paired`/`on_pair_failed`/`on_unpaired`/`on_lan_paired`
        dieses Dienstes — derselbe, den der Relay-Abgleich (`RelayService`) seinem Adapter gibt."""
        return self._context

    def set_box_cleanup(self, cleanup: BoxCleanup | None) -> None:
        """Setzt den Aufräumer der Relay-Boxen: `revoke(id)` ruft ihn mit `[id]`, `revoke_all()`
        mit `None`, jeweils nach der Gerätesperre (Worker)."""
        self._box_cleanup = cleanup

    def set_lan_pair_hook(self, hook: Callable[[str], None] | None) -> None:
        """Setzt, wer nach einer Kopplung im WLAN die Geräte-ID erfährt (Server-Thread, außerhalb der
        Sperren; darf nicht blockieren)."""
        self._lan_pair_hook = hook

    def apply(self) -> None:
        """Bringt den Server in den Zustand der Settings. Im UI-Thread aufrufen; die
        Arbeit läuft im Worker, `on_status` kommt zurück. Sofort sichtbar wird
        „startet": die Adressauflösung kann dauern."""
        if self._closed:
            return
        port = parse_port(self._settings.get("mobile_port"))
        if (self._settings.get("mobile_enabled") and port is not None
                and (self._running is None or self._running[1] != port)):
            self._status = MobileStatus(STATE_STARTING, None, port)
        self._run(self._reconcile, self._publish)
        # Die Geräteschlüssel (#249) in einem eigenen Worker: ein hängender Schlüsselbund
        # (gesperrt, Prompt) darf weder den Serverstart noch den Statuswechsel aufhalten.
        self._run(self._maintain_keys)

    def _maintain_keys(self) -> None:
        """Vergisst lange abgelaufene Geräte, räumt Schlüssel unbekannter Geräte ab, lädt die Schlüsselbund-Schlüssel in den Cache
        und zieht Datei-Schlüssel in den Schlüsselbund um. Blockiert (Worker). Jede Stufe für
        sich: ein Ausfall hält weder die übrigen noch den Dienst auf; was nicht geladen werden
        konnte, antwortet `503 key_unavailable` und wird beim nächsten Anfrage-Versuch
        nachgeladen."""
        if self._closed or not self._settings.get("mobile_enabled"):
            return
        keys = self._context.keys
        steps: list[tuple[str, Callable[[], Any]]] = [("load", keys.load), ("migrate", keys.migrate)]
        if self._context.devices.read_only:
            # Eine nicht gelesene Gerätedatei ist leer, aber nicht „alle Geräte sind weg“: ein
            # Aufräumen gegen diese Liste löschte jeden Schlüssel (und mit ihm jede Kopplung).
            _log.warning("Handy-Erfassung: Gerätedatei nicht gelesen — Schlüssel werden nicht aufgeräumt")
        else:
            # Geräteliste und Abräum-Liste unter der Gerätesperre: ein Handy, das gerade koppelt
            # (Schlüssel vor Datensatz, ebenfalls unter ihr), verliert sonst seinen frischen Schlüssel (#277).
            # Nur aktive Geräte behalten ihren Schlüssel: der eines widerrufenen ist nutzlos, und blieb er nach
            # einer Abmeldung durch das Handy liegen (Dienst beendet, Fehler), holt dieser Lauf das Aufräumen nach.
            steps.insert(0, ("retain", lambda: keys.retain(
                lambda: [r["id"] for r in self._context.devices.get_all() if not r.get("revoked")],
                snapshot_lock=self._context.devices_lock)))
            relay_store = self._context.relay_store
            if relay_store is not None:
                # Geheimnisse vergessener Geräte lokal weg; ihre Relay-Objekte verfallen dort nach 90 Tagen.
                steps.append(("relay", lambda: relay_store.retain(
                    [r["id"] for r in self._context.devices.get_all() if not r.get("revoked")])))
            steps.append(("boxes", lambda: self._clean_boxes(None)))
            # Vor allen anderen Stufen: sie räumen ab, was zu keinem Datensatz mehr gehört.
            steps.insert(0, ("forget", self._forget_expired))
        for name, step in steps:
            if self._closed:
                return
            try:
                step()
            except Exception:
                _log.warning("Handy-Erfassung: Schlüssel (%s) nicht bearbeitet", name, exc_info=True)

    def _forget_expired(self) -> None:
        """Entfernt Geräte, deren Kopplung seit mehr als `mobile_store.FORGET_AFTER` abgelaufen ist."""
        with self._context.devices_lock:
            removed = self._context.devices.prune(self._context.now())
        if removed:
            _log.info("Handy-Erfassung: %d lange abgelaufene Kopplung(en) vergessen", removed)

    @property
    def pair_failures(self) -> int:
        """Wie oft ein Koppeln scheiterte, nachdem der Code verbraucht war (Gerätedatei nicht
        schreibbar). Der Koppel-Dialog merkt sich den Stand beim Öffnen eines Codes und zeigt
        es bei einem Anstieg."""
        return self._pair_failures

    def _on_pair_failed(self) -> None:
        self._pair_failures += 1                       # nur Server-Threads, ein Zähler genügt
        self._on_pair_failed_outer()

    def _on_paired(self) -> None:
        """Nach einer Kopplung (Server-Thread, außerhalb der Sperren): der Schlüssel liegt
        schon in der gehärteten Datei; der Umzug in den Schlüsselbund läuft im Worker."""
        try:
            self._on_paired_outer()
        finally:
            self._run(self._migrate_keys)

    def _on_lan_paired(self, device_id: str) -> None:
        try:
            self._on_lan_paired_outer(device_id)
        finally:
            hook = self._lan_pair_hook
            if hook is not None:
                hook(device_id)

    def _migrate_keys(self) -> None:
        if self._closed:
            return
        try:
            self._context.keys.migrate()
        except Exception:
            _log.warning("Handy-Erfassung: Schlüsselumzug fehlgeschlagen", exc_info=True)

    def _publish(self, _result: MobileStatus) -> None:
        # Der aktuelle Stand, nicht das Ergebnis dieses Workers: kommen zwei Worker
        # vertauscht zurück, würde die UI sonst einen veralteten Status zeigen.
        if self._on_status is not None:
            self._on_status(self._status)

    def _reconcile(self) -> MobileStatus:
        with self._lock:
            try:
                return self._reconcile_locked()
            except Exception:
                # Der Runner würde den Fehler nur loggen und `on_done` nie rufen — der
                # Status bliebe stehen. Hier wird er zum Zustand.
                _log.exception("Handy-Instanz: Start/Stopp fehlgeschlagen")
                self._stop_server()
                self._status = MobileStatus(STATE_ERROR, None, None, REASON_START_FAILED)
                return self._status
            finally:
                self._stop_if_closed()

    def _stop_if_closed(self) -> None:
        """Hat `shutdown()` auf den Lock nur bis zum Timeout gewartet und aufgegeben, stoppt
        den Server der, der ihn hielt — auf **jedem** Ausgang, auch dem „läuft schon“-Zweig
        (sonst bliebe der Port offen und der Skalierungs-Neustart träfe `port_in_use`).
        Der Aufrufer hält `_lock`."""
        if self._closed:
            self._stop_server(close_pairing=True)
            self._status = MobileStatus(STATE_OFF)

    def _reconcile_locked(self) -> MobileStatus:
        if self._closed:
            return self._status
        if not self._settings.get("mobile_enabled"):
            self._stop_server(close_pairing=True)       # Handy-Erfassung ganz aus: auch der Relay-Weg
            self._status = MobileStatus(STATE_OFF)
            return self._status
        port = parse_port(self._settings.get("mobile_port"))
        if port is None:
            self._stop_server()
            self._status = MobileStatus(STATE_ERROR, None, None, REASON_INVALID_PORT)
            return self._status
        configured = self._settings.get("mobile_address")
        configured = configured if isinstance(configured, str) else ""
        address = netinfo.pick_address(configured, self._lan_candidates())
        if address is None:
            self._stop_server()
            reason = REASON_ADDRESS_GONE if configured else REASON_NO_ADDRESS
            self._status = MobileStatus(STATE_ERROR, configured or None, port, reason)
            return self._status
        if self._running == (address, port) and self._server is not None:
            # Läuft schon. RUNNING setzen statt `_status` durchzureichen: `apply` kann
            # dazwischen „startet" geschrieben haben.
            self._status = MobileStatus(STATE_RUNNING, address, port)
            return self._status
        self._stop_server()
        if self._closed:                          # Beenden/Entfernen kam dazwischen
            return self._status
        context = self._context

        def policy_for_port(bound: int) -> Policy:
            return Policy(allowed_hosts=frozenset({f"{address}:{bound}"}),
                          allowed_origins=frozenset({mobile_routes.PWA_ORIGIN}),
                          bind_host=address)

        server = ApiServer(None, mobile_routes.make_verifier(context.devices, context.now),
                           port=port, policy_for_port=policy_for_port,
                           surface=mobile_routes.surface(context),
                           max_per_client=MAX_CONNECTIONS_PER_CLIENT)
        try:
            server.start()
        except OSError as exc:
            reason = REASON_PORT_IN_USE if _port_in_use(exc) else REASON_START_FAILED
            # Ein belegter Port ist ein bekannter Zustand: eine Zeile, der Traceback nur
            # für unbekannte Fehler (Xveyn#401).
            _log.warning("Handy-Instanz: Start auf %s:%s scheitert (%s, errno %s)", address,
                         port, reason, exc.errno, exc_info=reason != REASON_PORT_IN_USE)
            self._status = MobileStatus(STATE_ERROR, address, port, reason)
            return self._status
        self._server = server
        self._running = (address, server.port)
        self._status = MobileStatus(STATE_RUNNING, address, server.port)
        return self._status

    def _stop_server(self, *, close_pairing: bool = False) -> None:
        """Stoppt einen laufenden Server. Die Kopplungssitzung schließt es nur, wenn wirklich ein
        Server lief (der QR-Code nannte dessen Adresse und Port) oder `close_pairing` es verlangt:
        ohne LAN-Server gehört eine offene Sitzung dem Relay-Weg (`RelayService.open_pairing`)."""
        server, self._server = self._server, None
        self._running = None
        if server is not None:
            server.stop()
        if server is not None or close_pairing:
            self._context.pairing.close()

    def shutdown(self, lock_timeout: float = 1.0) -> None:
        """Stoppt den Server und sperrt weitere Starts. Blockiert höchstens
        `lock_timeout`: läuft gerade ein Start (der Worker hält den Lock), wird nicht
        gewartet — der Start prüft `_closed` und bricht selbst ab."""
        self._closed = True
        if not self._lock.acquire(timeout=lock_timeout):
            _log.warning("Handy-Instanz: Beenden wartet nicht auf einen laufenden Start")
            return
        try:
            self._stop_server(close_pairing=True)
            self._status = MobileStatus(STATE_OFF)
        finally:
            self._lock.release()

    def reopen(self) -> None:
        """Macht `shutdown` rückgängig (Skalierungs-Neustart ist gescheitert, die App
        läuft weiter). Der nächste `apply()` startet wieder."""
        self._closed = False

    # --- Geräte ---------------------------------------------------------------------------------

    def list_devices(self) -> list[Record]:
        """Die gekoppelten Geräte nach Name, im Stand des letzten gelungenen Schreibens. Ohne Sperre
        und ohne Dateizugriff: darf im UI-Thread laufen, auch während ein Abgleich schreibt."""
        return sorted(self._context.devices.view(),
                      key=lambda record: (record["name"].lower(), record["id"]))

    def key_locations(self) -> dict[str, str]:
        """`{device_id: "keyring" | "file"}` der Geräteschlüssel (#249). Ohne Sperre und ohne
        Schlüsselbund-Aufruf (`MobileKeyStore.where`) — darf im UI-Thread laufen."""
        return self._context.keys.where()

    def revoke(self, device_id: str, *, lost: bool = False) -> bool:
        """Widerruft ein Gerät (der Datensatz bleibt, die Antwort wird `token_revoked`).
        `False`, wenn es das Gerät nicht gibt. Ohne `lost` bleibt eine Relay-Box noch
        `mobile_pairing.BOX_GRACE` verbunden, mit `lost` (Handy verloren) geht sie sofort (#611). Ein schon
        widerrufenes Gerät bekommt keine neue Frist, mit `lost` verliert es seine."""
        with self._context.devices_lock:
            record = self._context.devices.get(device_id)
            if record is None:
                return False
            if lost or not record.get("revoked"):
                self._context.devices.save(mobile_pairing.revoke(record, box_grace_until=self._box_grace(lost)))
        self._release_device(device_id)
        return True

    def _box_grace(self, lost: bool) -> str:
        return "" if lost else mobile_pairing.shift(self._context.now(), mobile_pairing.BOX_GRACE)

    def _release_device(self, device_id: str) -> None:
        """Gibt ab, was ein widerrufenes Gerät noch hält: Schlüssel, Relay-Objekt samt lokalem
        Geheimnis, Relay-Box. Außerhalb der Gerätesperre: der Schlüsselbund kann blockieren (Worker)."""
        self._context.keys.remove(device_id)
        self._drop_relay_objects(lambda store: {device_id: secret}
                                 if (secret := store.remove(device_id)) else {})
        self._clean_boxes([device_id])

    def _on_unpaired(self, device_id: str, name: str) -> None:
        """Nach einer Abmeldung durch das Handy (Server-/Relay-Thread, außerhalb der Sperren): das
        Aufräumen läuft im Worker, die Meldung an die UI gleich. Der Widerruf ist geschrieben und
        die Antwort gebaut; ein Fehler hier bleibt ein Logeintrag."""
        self._run(lambda: self._release_after_unpair(device_id))
        self._on_unpaired_outer(device_id, name)

    def _release_after_unpair(self, device_id: str) -> None:
        if self._closed:
            return
        try:
            self._release_device(device_id)
        except Exception as exc:
            # Nur der Typ: der Text könnte ein Geheimnis tragen.
            _log.warning("Handy-Abmeldung: Aufräumen fehlgeschlagen (%s)", type(exc).__name__)

    def dismiss(self, device_id: str) -> bool:
        """Entfernt den Eintrag eines Geräts, das sich selbst getrennt hat (#499). Nur solche:
        ein vom Desktop widerrufener Datensatz bleibt, an ihm erkennt das Koppel-Fenster eine
        Neukopplung. `False`, wenn es das Gerät nicht gibt oder es nicht so getrennt wurde."""
        with self._context.devices_lock:
            records = self._context.devices.get_all()
            if not any(r["id"] == device_id and r.get("revoked_by") == "device" for r in records):
                return False
            self._context.devices.replace_all([r for r in records if r["id"] != device_id])
        return True

    def revoke_all(self, *, lost: bool = False) -> int:
        """Widerruft alle Geräte in **einem** Schreibvorgang; liefert die Zahl der
        vorhandenen Geräte (auch bereits widerrufene). Die Frist der Relay-Boxen (#611) bekommen
        nur Geräte, die bis eben aktiv waren; mit `lost` entfällt sie für alle."""
        grace = self._box_grace(lost)
        with self._context.devices_lock:
            records = self._context.devices.get_all()
            self._context.devices.replace_all([
                r if r.get("revoked") and not lost else mobile_pairing.revoke(r, box_grace_until=grace)
                for r in records])
            # Die Abräum-Liste noch unter der Sperre: ein Handy, das danach koppelt, steht nicht
            # darin und behält seinen Schlüssel (#277).
            stale = self._context.keys.stale_ids(())
        # Außerhalb der Gerätesperre: der Schlüsselbund kann blockieren (Worker).
        for device_id in stale:
            self._context.keys.remove(device_id)
        self._drop_relay_objects(lambda store: store.retain([]))
        self._clean_boxes(None)
        return len(records)

    def _clean_boxes(self, ids: Iterable[str] | None) -> None:
        """Ruft den Aufräumer der Relay-Boxen, best effort und außerhalb der Gerätesperre: das Gerät
        ist schon widerrufen, ein Fehler hier bleibt ein Logeintrag."""
        cleanup = self._box_cleanup
        if cleanup is None:
            return
        try:
            cleanup(ids)
        except Exception as exc:
            # Der Widerruf ist geschrieben; eine nicht gelöschte Box verfällt am Relay von selbst.
            # Nur der Typ: der Text könnte ein Geheimnis tragen.
            _log.warning("Handy-Erfassung: Relay-Boxen nicht abgeräumt (%s)", type(exc).__name__)

    def can_test(self, device_id: str) -> bool:
        """Kann an dieses Gerät eine Testbenachrichtigung gehen? Nur wenn es gekoppelt, nicht
        widerrufen ist und sein Relay-Geheimnis bekannt ist. Liest die Lesestände ohne Sperre
        (UI-Thread)."""
        store = self._context.relay_store
        if store is None:
            return False
        record = next((r for r in self._context.devices.view() if r["id"] == device_id), None)
        return record is not None and not record.get("revoked") and store.get(device_id) is not None

    def send_test(self, device_id: str) -> str:
        """Schickt eine Testbenachrichtigung an das Handy (`push_relay.send_test`); `no_secret`,
        wenn es keins gibt (nicht gekoppelt, widerrufen, Benachrichtigungen nicht eingeschaltet oder
        noch nicht abgeglichen). Netz: im Worker aufrufen, nie unter der Gerätesperre."""
        if not self.can_test(device_id):
            return "no_secret"
        secret = self._context.relay_store.get(device_id)
        return push_relay.send_test(secret) if secret else "no_secret"

    def _drop_relay_objects(self, take: Callable[[Any], dict[str, str]]) -> None:
        """Räumt die Relay-Objekte widerrufener Geräte ab: erst die lokalen Geheimnisse
        herausnehmen (`take` liefert `{id: Geheimnis}`), dann je Geheimnis `DELETE` am Relay.
        Best effort — außerhalb der Gerätesperre (Netz, Datei) und ohne den Widerruf je zu
        gefährden: das Gerät ist schon widerrufen, ein Fehler hier bleibt ein Logeintrag, das
        Objekt verfällt am Relay nach 90 Tagen von selbst."""
        store = self._context.relay_store
        if store is None:
            return
        try:
            secrets = take(store)
        except Exception:
            _log.warning("Handy-Erfassung: Relay-Geheimnisse nicht abgelegt", exc_info=True)
            return
        for secret in secrets.values():
            try:
                push_relay.delete_device(secret)
            except Exception:
                # `delete_device` wirft nie; dieser Zweig fängt nur, was künftig dazukäme.
                _log.warning("Handy-Erfassung: Relay-Objekt nicht gelöscht", exc_info=False)

    def pair_link(self, code: str) -> str | None:
        """Der Link im QR-Code: `<PWA>#pair=<ip>:<port>:<code>`. Das Fragment geht nie
        an einen Server und trägt nur Adresse und Kopplungscode (28 Zeichen), kein Token. `None`,
        solange der Server nicht läuft oder der Code keine Form eines Codes hat."""
        status = self._status
        canonical = mobile_pairing.normalize_code(code)
        if status.state != STATE_RUNNING or status.address is None or canonical is None:
            return None
        return f"{mobile_routes.PWA_URL}#pair={status.address}:{status.port}:{canonical}"
