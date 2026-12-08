# pyright: reportOptionalMemberAccess=true
"""Verbindungsschicht zum Relay-Abgleich (#358), Tk-frei.

Hält je Box (= je Box-Geheimnis) eine WebSocket zum Relay und reicht jede Anfrage des Handys an
**einen** Handler im einen Arbeits-Thread weiter; die Antwort legt er über `put` ab. Der Leser je
Box ruft nie Handler, `on_idle` oder Cursor: ein Abgleich dauert Sekunden, der Heartbeat darf nicht
warten. Programmiert nur gegen `ws_client.Socket`/`Connect`. Das Geheimnis steht nie in Log,
Thread-Name oder Status (`short_mark`). Thread-Regeln, Sperren, Schließcodes: `src/CLAUDE.md`,
„Threading-Modell“, „Regeln der Relay-Verbindung“.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Collection
from dataclasses import dataclass
from functools import partial
from typing import TypeVar

from src.mobile_box_cursor import MobileBoxCursor
from src.mobile_relay_codec import FrameError, FrameTooLarge, decode_message, encode_put
from src.time_utils import format_minutes_hm
from src.ws_client import ConnectFailed, Connect, Socket, SocketClosed, SocketTimeout

log = logging.getLogger(__name__)

HEARTBEAT_TEXT = "ping"
CLOSE_NORMAL = 1000
CLOSE_UNSUPPORTED = 1003
CLOSE_POLICY = 1008
CLOSE_TOO_BIG = 1009
REASON_REPLACED = "replaced"
REASON_WIPED = "wiped"

STATE_CONNECTING = "connecting"
STATE_CONNECTED = "connected"
STATE_BACKOFF = "backoff"
STATE_REPLACED = "replaced"
STATE_STOPPED = "stopped"

_OUT_STOPPED = "stopped"
_OUT_REPLACED = "replaced"
_OUT_WIPED = "wiped"
_OUT_THROTTLED = "throttled"
_OUT_ERROR = "error"

_T = TypeVar("_T")


@dataclass(frozen=True)
class LinkTiming:
    heartbeat_s: float = 90.0
    pong_wait_s: float = 30.0
    backoff: tuple[float, ...] = (1, 2, 4, 8, 16, 30, 60)
    throttled_wait_s: float = 60.0
    idle_tick_s: float = 5.0
    join_s: float = 2.0
    # Warnung erst nach so langer Trennung am Stück (`src/CLAUDE.md`, „Regeln der Relay-Verbindung“)
    warn_after_s: float = 30.0


DEFAULT_TIMING = LinkTiming()     # unveränderlich, als Vorgabe von `RelayLink(timing=…)` teilbar

def short_mark(secret: str) -> str:
    """Kurzmarke einer Box für Logs: die ersten 6 Zeichen von sha256(Geheimnis)."""
    return hashlib.sha256(str(secret).encode("utf-8", "replace")).hexdigest()[:6]


def _duration_text(seconds: float) -> str:
    """Dauer eines Ausfalls fürs Log: unter zwei Minuten in Sekunden (mindestens 1), sonst H/min."""
    if seconds < 120:
        return f"{max(1, round(seconds))} s"
    return format_minutes_hm(int(seconds // 60))


def _close_async(sock: Socket) -> threading.Thread:
    """Schließt `sock` auf einem kurzlebigen Daemon-Thread: der Aufrufer wartet nie auf ein
    langsames `close()` (Close-Handshake, ein hängendes `send` hinter der Sperre der Bibliothek)."""
    thread = threading.Thread(target=sock.close, name="relay-close", daemon=True)
    thread.start()
    return thread


def _guarded(what: str, mark: str, fn: Callable[[], _T]) -> _T | None:
    """Ruft `fn`; jede `Exception` wird mit Typ geloggt und ergibt `None`."""
    try:
        return fn()
    except Exception as exc:
        # Thread-Rand: ein Programmfehler im Handler, in `on_idle` oder in einer Verbindung darf den
        # Leser bzw. den einen Arbeits-Thread nicht beenden. Nur der Typ ins Log — der Text einer
        # Ausnahme kann das Geheimnis oder Inhalte tragen, deshalb auch kein `exc_info`.
        log.error("Relay-Box %s: %s scheiterte (%s)", mark, what, type(exc).__name__)
        return None


def _failure_kind(exc: OSError) -> str:
    """Art eines Verbindungsfehlers fürs Log: `ConnectFailed.kind` oder der Typname, nie der Text."""
    kind = exc.kind if isinstance(exc, ConnectFailed) else ""
    return kind or type(exc).__name__


class _PongMissing(Exception):
    """Nach einem `ping` kam in `pong_wait_s` nichts zurück."""


class _Box:
    """Zustand einer Box. Felder außer denen des Logs nur unter `RelayLink._cond` ändern;
    die Felder des Ausfalls (`down_since` … `heard`) gehören allein dem Leser-Thread der Box."""

    def __init__(self, secret: str, predecessors: frozenset[_Box] = frozenset()) -> None:
        self.secret = secret
        # Alle beim Anlegen noch laufenden Leser desselben Geheimnisses; dieser startet erst, wenn
        # keiner davon mehr läuft (`RelayLink._live`).
        self.predecessors = predecessors
        self.mark = short_mark(secret)
        self.stop = threading.Event()
        self.send_lock = threading.Lock()
        self.sock: Socket | None = None
        self.state = STATE_CONNECTING
        self.pending: tuple[int, bytes] | None = None
        self.down_since: float | None = None      # Beginn des laufenden Ausfalls (monotonic)
        self.down_kind = ""                       # Grund seines ersten Fehlschlags
        self.warned = False                       # in diesem Ausfall schon gewarnt
        self.ever_connected = False
        self.connected_at: float | None = None    # Beginn der laufenden Verbindung (monotonic)
        self.heard = False                        # die laufende Verbindung hat etwas empfangen


class RelayLink:
    def __init__(self, connect: Connect, handler: Callable[[str, bytes], None],
                 cursor: MobileBoxCursor, *, on_idle: Callable[[], None] | None = None,
                 timing: LinkTiming = DEFAULT_TIMING) -> None:
        self._connect = connect
        self._handler = handler
        self._cursor = cursor
        self._on_idle = on_idle
        self._timing = timing
        self._cond = threading.Condition()
        self._boxes: dict[str, _Box] = {}
        self._ready: deque[str] = deque()
        self._readers: list[threading.Thread] = []
        # Je Geheimnis die Boxen, deren Leser-Thread noch läuft (auch entfernte). Ein Leser verlässt
        # die Menge erst an seinem tatsächlichen Ende, also nach `connect` und Schließen.
        self._live: dict[str, set[_Box]] = {}
        self._closed = False
        self._worker = threading.Thread(target=self._work, name="relay-worker", daemon=True)
        self._worker.start()

    # --- öffentliche Schnittstelle ------------------------------------------------------

    def set_boxes(self, secrets: Collection[str]) -> None:
        """Gleicht die Boxen ab: startet fehlende Leser, schließt entfernte. Blockiert nicht."""
        wanted = set(secrets)
        closing: list[Socket] = []
        with self._cond:
            if self._closed:
                return
            for secret in [s for s in self._boxes if s not in wanted]:
                box = self._boxes.pop(secret)
                box.stop.set()
                box.pending = None
                if box.sock is not None:
                    closing.append(box.sock)
            self._readers = [t for t in self._readers if t.is_alive()]
            for secret in wanted:
                if secret in self._boxes:
                    continue
                running = self._live.setdefault(secret, set())
                box = _Box(secret, frozenset(running))
                running.add(box)
                self._boxes[secret] = box
                thread = threading.Thread(target=self._read, args=(box,),
                                          name=f"relay-box-{box.mark}", daemon=True)
                self._readers.append(thread)
                # unter der Sperre gestartet: `shutdown` sieht nie einen ungestarteten Thread
                thread.start()
            self._cond.notify_all()           # ein wartender Nachfolger sieht sein `stop`
        for sock in closing:
            _close_async(sock)

    def put(self, secret: str, frame: bytes) -> bool:
        """Legt `frame` als `put` in die Box. `False`, wenn nicht verbunden oder zu groß; wirft nie."""
        mark = short_mark(secret)
        try:
            data = encode_put(frame)
        except FrameTooLarge:
            log.warning("Relay-Box %s: Antwort zu groß (%d Byte), verworfen", mark, len(frame))
            return False
        except FrameError:
            log.warning("Relay-Box %s: ungültige Antwort verworfen", mark)
            return False
        with self._cond:
            box = self._boxes.get(secret)
            sock = box.sock if box is not None and box.state == STATE_CONNECTED else None
        if box is None or sock is None:
            return False
        with box.send_lock:
            try:
                sock.send(data)
            except (SocketClosed, OSError) as exc:
                log.info("Relay-Box %s: Senden scheiterte (%s)", mark, type(exc).__name__)
                return False
        return True

    def states(self) -> dict[str, str]:
        """Zustand je Box (Schlüssel = Geheimnis). Nur intern — nie so ins Log oder in die UI."""
        with self._cond:
            return {secret: box.state for secret, box in self._boxes.items()}

    def shutdown(self) -> None:
        """Beendet alles; idempotent, wartet höchstens `join_s`."""
        with self._cond:
            if self._closed:
                return
            self._closed = True
            sockets: list[Socket] = []
            for box in self._boxes.values():
                box.stop.set()
                box.pending = None
                box.state = STATE_STOPPED
                if box.sock is not None:
                    sockets.append(box.sock)
            self._ready.clear()
            threads = [*self._readers, self._worker]
            self._cond.notify_all()
        threads += [_close_async(sock) for sock in sockets]
        deadline = time.monotonic() + self._timing.join_s
        current = threading.current_thread()
        for thread in threads:
            if thread is current:
                continue
            thread.join(max(0.0, deadline - time.monotonic()))

    # --- Leser-Thread je Box ------------------------------------------------------------

    def _set_state(self, box: _Box, state: str) -> None:
        with self._cond:
            if not self._closed and not box.stop.is_set():
                box.state = state

    def _report_failure(self, box: _Box, kind: str, *, urgent: bool = False) -> None:
        """Höchstens eine Warnung je Ausfall: sofort bei `urgent`, sonst erst nach `warn_after_s`
        am Stück; jeder andere Fehlschlag nur auf DEBUG."""
        now = time.monotonic()
        if box.down_since is None:
            box.down_since, box.down_kind = now, kind
        elapsed = now - box.down_since
        if not box.warned and urgent:
            box.warned = True
            log.warning("Relay-Box %s nicht verbunden (%s), neuer Versuch nach Wartezeit",
                        box.mark, kind)
        elif not box.warned and elapsed >= self._timing.warn_after_s:
            box.warned = True
            log.warning("Relay-Box %s seit %s nicht verbunden (%s), neuer Versuch nach Wartezeit",
                        box.mark, _duration_text(elapsed), kind)
        else:
            log.debug("Relay-Box %s: Versuch gescheitert (%s)", box.mark, kind)

    def _report_ok(self, box: _Box) -> None:
        now = time.monotonic()
        if box.down_since is not None:
            log.info("Relay-Box %s verbunden nach %s (zuvor: %s)", box.mark,
                     _duration_text(now - box.down_since), box.down_kind)
        elif not box.ever_connected:
            log.info("Relay-Box %s verbunden", box.mark)
        box.ever_connected = True
        box.connected_at, box.heard = now, False

    def _end_session(self, box: _Box, *, pong_missing: bool = False) -> None:
        """Beendet den Ausfall erst, wenn sich die Verbindung bewährt hat: sie hat etwas empfangen
        oder `warn_after_s` gehalten, ohne am Heartbeat zu scheitern. Sonst läuft er weiter — eine
        Verbindung, die gleich wieder stirbt oder nie antwortet, warnt so trotzdem."""
        if box.connected_at is None:
            return
        held = time.monotonic() - box.connected_at
        if box.heard or (held >= self._timing.warn_after_s and not pong_missing):
            box.down_since, box.down_kind, box.warned = None, "", False
        box.connected_at = None

    def _read(self, box: _Box) -> None:
        try:
            if self._await_predecessor(box):
                self._run_box(box)
        finally:
            with self._cond:
                running = self._live.get(box.secret)
                if running is not None:
                    running.discard(box)
                    if not running:
                        del self._live[box.secret]
                self._cond.notify_all()

    def _await_predecessor(self, box: _Box) -> bool:
        """Wartet, bis keiner der beim Anlegen laufenden Leser desselben Geheimnisses mehr läuft
        (sonst verdrängte dessen noch laufendes `connect` die neue Verbindung, `1000 replaced`).
        `False` bei `stop`: dann endet dieser Leser sofort, ohne je verbunden zu haben."""
        with self._cond:
            self._cond.wait_for(lambda: box.stop.is_set() or not (
                box.predecessors & self._live.get(box.secret, set())))
            box.predecessors = frozenset()
            return not box.stop.is_set()

    def _run_box(self, box: _Box) -> None:
        timing = self._timing
        steps = timing.backoff or (1.0,)
        attempt = 0
        while not box.stop.is_set():
            self._set_state(box, STATE_CONNECTING)
            result = _guarded("Verbindung", box.mark, partial(self._session, box))
            outcome, was_connected = result if result is not None else (_OUT_ERROR, False)
            if box.stop.is_set():
                break
            if was_connected:
                attempt = 0
            if outcome == _OUT_REPLACED:
                self._set_state(box, STATE_REPLACED)
                log.warning("Relay-Box %s: von einer anderen Verbindung verdrängt, "
                            "kein automatisches Neuverbinden", box.mark)
                return
            step = steps[min(attempt, len(steps) - 1)]
            if outcome == _OUT_THROTTLED:
                delay = max(timing.throttled_wait_s, step)
            elif outcome == _OUT_WIPED:
                delay = step
            else:
                delay = step
                attempt += 1
            self._set_state(box, STATE_BACKOFF)
            box.stop.wait(delay)

    def _session(self, box: _Box) -> tuple[str, bool]:
        """Eine Verbindung von `connect` bis zum Ende. Liefert (Ausgang, war verbunden)."""
        try:
            sock = self._connect(box.secret, self._cursor.get(box.secret))
        except SocketClosed as exc:
            return self._closed_outcome(box, exc), False
        except OSError as exc:
            self._report_failure(box, _failure_kind(exc))
            return _OUT_ERROR, False
        with self._cond:
            stale = box.stop.is_set() or self._closed
            if not stale:
                box.sock = sock
                box.state = STATE_CONNECTED
        if stale:
            sock.close()
            return _OUT_STOPPED, False
        self._report_ok(box)
        try:
            self._read_loop(box, sock)
            outcome = _OUT_STOPPED
        except SocketClosed as exc:
            self._end_session(box)
            outcome = _OUT_STOPPED if box.stop.is_set() else self._closed_outcome(box, exc)
        except _PongMissing:
            self._end_session(box, pong_missing=True)
            self._report_failure(box, "keine Antwort auf ping")
            outcome = _OUT_ERROR
        except OSError as exc:
            self._end_session(box)
            self._report_failure(box, type(exc).__name__)
            outcome = _OUT_ERROR
        finally:
            self._end_session(box)      # nach einer Ausnahme, die `_guarded` fängt; sonst schon geschehen
            with self._cond:
                if box.sock is sock:
                    box.sock = None
            sock.close()
        return outcome, True

    def _closed_outcome(self, box: _Box, exc: SocketClosed) -> str:
        # Der Grund kommt vom Server; geloggt wird nur der Code.
        if exc.code == CLOSE_NORMAL and exc.reason == REASON_REPLACED:
            return _OUT_REPLACED
        if exc.code == CLOSE_NORMAL and exc.reason == REASON_WIPED:
            with self._cond:
                box.pending = None            # ein altes `ver` darf den Cursor nicht wieder anheben
                self._cursor.reset(box.secret)
            log.info("Relay-Box %s wurde geleert, Cursor zurückgesetzt", box.mark)
            return _OUT_WIPED
        if exc.code == CLOSE_POLICY:
            self._report_failure(box, "gedrosselt, Code 1008", urgent=True)
            return _OUT_THROTTLED
        # Ein endgültiges Nein des Relays (Rahmen zu groß, falscher Typ) ist kein Netzwackler.
        self._report_failure(box, f"geschlossen, Code {exc.code}",
                             urgent=exc.code in (CLOSE_UNSUPPORTED, CLOSE_TOO_BIG))
        return _OUT_ERROR

    def _read_loop(self, box: _Box, sock: Socket) -> None:
        timing = self._timing
        awaiting_pong = False
        while not box.stop.is_set():
            try:
                data = sock.recv(timing.pong_wait_s if awaiting_pong else timing.heartbeat_s)
            except SocketTimeout:
                if awaiting_pong:
                    raise _PongMissing() from None
                with box.send_lock:
                    sock.send(HEARTBEAT_TEXT)
                awaiting_pong = True
                continue
            awaiting_pong = False
            box.heard = True
            message = decode_message(data)
            if message is not None and message.kind == "slot":
                self._offer(box, message.ver, message.data)

    def _offer(self, box: _Box, ver: int, payload: bytes) -> None:
        with self._cond:
            if box.stop.is_set() or self._boxes.get(box.secret) is not box:
                return
            if box.pending is None:
                self._ready.append(box.secret)
            box.pending = (ver, payload)
            self._cond.notify_all()

    # --- Arbeits-Thread -----------------------------------------------------------------

    def _take_job(self) -> tuple[str, bytes, str] | None:
        """Unter `_cond`: nächster wartender Slot (Cursor schon vorgerückt) oder `None`."""
        while self._ready:
            secret = self._ready.popleft()
            box = self._boxes.get(secret)
            if box is None or box.pending is None:
                continue
            ver, payload = box.pending
            box.pending = None
            self._cursor.advance(secret, ver)
            return secret, payload, box.mark
        return None

    def _work(self) -> None:
        tick = self._timing.idle_tick_s
        next_idle = time.monotonic() + tick
        while True:
            with self._cond:
                while not self._closed and not self._ready:
                    remaining = next_idle - time.monotonic()
                    if remaining <= 0:
                        break
                    self._cond.wait(remaining)
                if self._closed:
                    return
                job = self._take_job()
            if job is not None:
                secret, payload, mark = job
                _guarded("Handler", mark, partial(self._handler, secret, payload))
            now = time.monotonic()
            if now >= next_idle:
                next_idle = now + tick
                if self._on_idle is not None and not self._closed:
                    _guarded("on_idle", "-", self._on_idle)
