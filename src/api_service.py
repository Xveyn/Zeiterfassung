# src/api_service.py
# pyright: reportOptionalMemberAccess=true
"""Lebenszyklus der lokalen HTTP-API (#92), Tk-frei.

`ApiService.apply()` liest `api_enabled`/`api_port` aus den Settings und bringt
den Server in den passenden Zustand — im Worker, nie im UI-Thread: das
Token-Laden blockiert (Windows: `icacls` bis 15 s). Das Ergebnis ist ein
`ApiStatus` samt Grund, den der Settings-Tab anzeigt.

Beenden, Entfernen und Skalierungs-Neustart rufen `shutdown()`; das wartet nie
länger als `lock_timeout` auf einen laufenden Start (nichts darf das Beenden
aufhalten) und sperrt danach jeden weiteren Start — wichtig beim Entfernen, wo
ein spät fertiges Token-Laden die Datei neu anlegen würde.
"""
from __future__ import annotations

import dataclasses
import errno
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.api_auth import (
    file_token_verifier, load_or_create_token, rotate_token,
)
from src.api_auth import read_token as read_token_file
from src.api_routes import ApiContext
from src.api_server import ApiServer

if TYPE_CHECKING:  # nur für die Signaturen
    from src.settings import SettingsLike

_log = logging.getLogger(__name__)

DEFAULT_PORT = 17653
MIN_PORT = 1024
MAX_PORT = 65535

STATE_OFF = "off"
STATE_RUNNING = "running"
STATE_STARTING = "starting"
STATE_ERROR = "error"

REASON_INVALID_PORT = "invalid_port"
REASON_PORT_IN_USE = "port_in_use"
REASON_TOKEN_UNAVAILABLE = "token_unavailable"
REASON_START_FAILED = "start_failed"
REASON_CLOSED = "closed"
REASON_ROTATE_FAILED = "rotate_failed"

_MAX_PORT_DIGITS = 5
# Windows meldet einen belegten Port mit WSAEADDRINUSE (10048), einen mit
# SO_EXCLUSIVEADDRUSE fremd gebundenen mit WSAEACCES (10013).
_WINERRORS_IN_USE = (10048, 10013)


@dataclass(frozen=True)
class ApiStatus:
    state: str
    port: int | None = None
    reason: str = ""


@dataclass(frozen=True)
class RotateResult:
    ok: bool
    reason: str = ""


class RefreshCoalescer:
    """Bündelt viele `request()`-Aufrufe zu **einem** ausstehenden Lauf.

    Die API meldet jede Änderung; ein Skript, das 365 Tage nachträgt, würde sonst
    365 volle Grid-Refreshs queuen (je rund 0,3–0,9 s) und die UI minutenlang
    lähmen. `schedule` bringt die Aktion in den UI-Thread (`App._marshal_to_ui`),
    `action` ist das Neuzeichnen. Thread-sicher: `request()` kommt aus Server-
    Threads. Schlägt `schedule` fehl, wird „steht an“ zurückgesetzt, sonst käme nie
    wieder ein Refresh."""

    def __init__(self, schedule: Callable[[Callable[[], None]], None],
                 action: Callable[[], None]) -> None:
        self._schedule = schedule
        self._action = action
        self._lock = threading.Lock()
        self._pending = False

    def request(self) -> None:
        with self._lock:
            if self._pending:
                return
            self._pending = True
        try:
            self._schedule(self._run)
        except BaseException:
            with self._lock:
                self._pending = False
            raise

    def _run(self) -> None:
        with self._lock:
            self._pending = False       # zuerst: ein Fehler in `action` darf nichts blockieren
        self._action()


def parse_port(value: Any) -> int | None:
    """Gültiger Port (1024–65535) oder `None`. Bools, Floats, Text mit Nicht-
    ASCII-Ziffern und absurd lange Zahlen sind ungültig."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        port = value
    elif isinstance(value, str):
        text = value.strip()
        if not (text.isascii() and text.isdigit()) or len(text) > _MAX_PORT_DIGITS:
            return None
        port = int(text)
    else:
        return None
    return port if MIN_PORT <= port <= MAX_PORT else None


def _port_in_use(exc: OSError) -> bool:
    return (exc.errno in (errno.EADDRINUSE, errno.EACCES)
            or getattr(exc, "winerror", None) in _WINERRORS_IN_USE)


class ApiService:
    def __init__(self, settings: SettingsLike, base_path: str, context: ApiContext, *,
                 run: Callable[..., None],
                 on_status: Callable[[ApiStatus], None] | None = None) -> None:
        self._settings = settings
        self._base_path = base_path
        # Die schreibenden Routen fragen `closing` unter dem Lock: nach `shutdown()`
        # (Beenden, Entfernen, Neustart) schreibt keine Route mehr.
        self._context = dataclasses.replace(context, closing=lambda: self._closed)
        self._run = run
        self._on_status = on_status
        self._lock = threading.Lock()
        self._server: ApiServer | None = None
        self._status = ApiStatus(STATE_OFF)
        self._closed = False

    @property
    def status(self) -> ApiStatus:
        return self._status

    def apply(self) -> None:
        """Bringt den Server in den Zustand der Settings. Im UI-Thread
        aufrufen; die Arbeit läuft im Worker, `on_status` kommt zurück.

        Sofort sichtbar wird „startet": das Token-Laden blockiert unter
        Windows bis 15 s, bis dahin stünde sonst „aus" da."""
        if self._closed:
            return
        port = parse_port(self._settings.get("api_port"))
        if (self._settings.get("api_enabled") and port is not None
                and self._running_port() != port):
            self._status = ApiStatus(STATE_STARTING, port)
        self._run(self._reconcile, self._publish)

    def _running_port(self) -> int | None:
        server = self._server
        if server is None:
            return None
        try:
            return server.port
        except RuntimeError:                     # gerade gestoppt
            return None

    def _publish(self, _result: ApiStatus) -> None:
        # Der aktuelle Stand, nicht das Ergebnis dieses Workers: kommen zwei
        # Worker vertauscht zurück, würde die UI sonst einen veralteten
        # Status zeigen.
        if self._on_status is not None:
            self._on_status(self._status)

    def _reconcile(self) -> ApiStatus:
        with self._lock:
            return self._reconcile_guarded()

    def _reconcile_guarded(self, token: str | None = None) -> ApiStatus:
        """`_reconcile_locked`, aber ein Fehler wird zum Status. Der Aufrufer hält
        `_lock`. `token`: ein gerade geschriebenes Token (`rotate`), das nicht erneut
        gelesen und gehärtet werden muss."""
        try:
            return self._reconcile_locked(token)
        except Exception:
            # Der Runner würde den Fehler nur loggen und `on_done` nie
            # rufen — der Status bliebe stehen. Hier wird er zum Zustand.
            _log.exception("Lokale API: Start/Stopp fehlgeschlagen")
            self._stop_server()
            self._status = ApiStatus(STATE_ERROR, None, REASON_START_FAILED)
            return self._status

    def _reconcile_locked(self, fresh_token: str | None = None) -> ApiStatus:
        if self._closed:
            return self._status
        if not self._settings.get("api_enabled"):
            self._stop_server()
            self._status = ApiStatus(STATE_OFF)
            return self._status
        port = parse_port(self._settings.get("api_port"))
        if port is None:
            self._stop_server()
            self._status = ApiStatus(STATE_ERROR, None, REASON_INVALID_PORT)
            return self._status
        if self._server is not None and self._server.port == port:
            # Läuft schon. RUNNING setzen statt `_status` durchzureichen: `apply`
            # kann dazwischen „startet" geschrieben haben.
            self._status = ApiStatus(STATE_RUNNING, port)
            return self._status
        self._stop_server()
        token = fresh_token or load_or_create_token(self._base_path)    # blockiert: nur im Worker
        if token is None:
            self._status = ApiStatus(STATE_ERROR, None, REASON_TOKEN_UNAVAILABLE)
            return self._status
        if self._closed:                         # Beenden/Entfernen kam dazwischen
            return self._status
        # Der Prüfer liest die Datei selbst und folgt jeder Änderung (#607); `token` sagt nur,
        # dass es eines gibt.
        server = ApiServer(self._context, file_token_verifier(self._base_path), port=port)
        try:
            server.start()
        except OSError as exc:
            reason = REASON_PORT_IN_USE if _port_in_use(exc) else REASON_START_FAILED
            # Ein belegter Port ist ein bekannter Zustand: eine Zeile, der Traceback nur
            # für unbekannte Fehler (Xveyn#401).
            _log.warning("Lokale API: Start auf Port %s scheitert (%s, errno %s)", port, reason,
                         exc.errno, exc_info=reason != REASON_PORT_IN_USE)
            self._status = ApiStatus(STATE_ERROR, port, reason)
            return self._status
        self._server = server
        self._status = ApiStatus(STATE_RUNNING, server.port)
        return self._status

    def _stop_server(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.stop()

    def shutdown(self, lock_timeout: float = 1.0) -> None:
        """Stoppt den Server und sperrt weitere Starts. Blockiert höchstens
        `lock_timeout`: läuft gerade ein Start (der Worker hält den Lock),
        wird nicht gewartet — der Start prüft `_closed` und bricht selbst ab,
        und ein Daemon-Thread stirbt mit dem Prozess. Dasselbe gilt für eine
        laufende Rotation: sie stoppt den Server am Ende (`_stop_if_closed`)."""
        self._closed = True
        if not self._lock.acquire(timeout=lock_timeout):
            _log.warning("Lokale API: Beenden wartet nicht auf einen laufenden Start")
            return
        try:
            self._stop_server()
            self._status = ApiStatus(STATE_OFF)
        finally:
            self._lock.release()

    def rotate(self) -> RotateResult:
        """Erneuert das Token und tauscht den Prüfer des laufenden Servers aus.

        **Blockiert** (Dateizugriff, unter Windows `icacls`): nur im Worker.
        Läuft unter demselben Lock wie der Start — nach jeder Verschränkung
        akzeptiert der Server genau das Token, das in der Datei steht.
        Scheitert das Schreiben, bleibt das alte Token gültig."""
        with self._lock:
            if self._closed:
                return RotateResult(False, REASON_CLOSED)
            try:
                token = rotate_token(self._base_path)
            except Exception:
                # Nicht nur OSError: der Runner ruft bei einer anderen Ausnahme
                # `on_done` nie, der Tab bliebe mit toten Knöpfen und ohne Meldung stehen.
                _log.warning("Lokale API: Token konnte nicht erneuert werden",
                             exc_info=True)
                self._stop_if_closed()
                return RotateResult(False, REASON_ROTATE_FAILED)
            if self._server is not None:
                # Frischer Prüfer ohne gemerkten Stand: das neue Token gilt ab sofort.
                self._server.set_verifier(file_token_verifier(self._base_path))
            elif self._status.reason == REASON_TOKEN_UNAVAILABLE:
                # Das Token war der Grund, warum die API nicht lief: jetzt gibt es
                # eines, also starten (sonst stünde der Fehler bis zum nächsten apply()).
                self._reconcile_guarded(token)
            self._stop_if_closed()
            return RotateResult(True)

    def _stop_if_closed(self) -> None:
        """Hat `shutdown()` auf den Lock nur bis zum Timeout gewartet und aufgegeben,
        stoppt den Server der, der ihn hielt — auf **jedem** Ausgang von `rotate()`,
        auch dem gescheiterten. Der Aufrufer hält `_lock`."""
        if self._closed:
            self._stop_server()
            self._status = ApiStatus(STATE_OFF)

    def read_token(self) -> str | None:
        """Token zum Kopieren (Settings-Tab). Rein lesend: legt nichts an.
        Dateizugriff — über den Worker aufrufen."""
        return read_token_file(self._base_path)

    def reopen(self) -> None:
        """Macht `shutdown` rückgängig (Skalierungs-Neustart ist gescheitert,
        die App läuft weiter). Der nächste `apply()` startet wieder."""
        self._closed = False
