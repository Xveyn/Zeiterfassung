# src/api_auth.py
# pyright: reportOptionalMemberAccess=true
"""Authentifizierung der lokalen HTTP-API (#92, Stufe 1). Tk-frei, ohne Socket.

Dieses Modul kennt weder Server noch Routen: es erzeugt und speichert das
Token (Datei `api-token`, gehärtet wie `instance-secret`) und beantwortet
EINE Frage — darf diese Anfrage (Methode + Header) durch? `authorize` ist
die einzige Stelle dafür, damit später genau eine Stelle aufgeht (LAN,
mobile Tokens, #221).

Fail-closed: lässt sich das Token nicht lesen oder schreiben, gibt es keins,
und die API bleibt aus. Anders als `single_instance` (dort läuft der Handshake
im Zweifel unauthentifiziert weiter) wäre ein offener Schreibzugang auf
Arbeitszeitdaten der falsche Fallback.
"""
from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import stat
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping

from src.secure_file import harden_windows_acl, write_secret_bytes

_log = logging.getLogger(__name__)

TOKEN_FILENAME = "api-token"
_TOKEN_BYTES = 32
# token_urlsafe(32) liefert genau 43 Zeichen. Alles andere ist kein Token dieser
# App (leer, abgeschnitten, von Hand gesetzt) und wird ersetzt: ein kürzerer,
# selbst gewählter Wert wäre kein 256-Bit-Geheimnis mehr.
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
_MAX_FILE_BYTES = 1024
_UTF8_BOM = b"\xef\xbb\xbf"
# Laden/Anlegen und Erneuern sind innerhalb des Prozesses Prüfen-dann-Schreiben: ohne diese
# Sperre liefern zwei gleichzeitige Erststarts verschiedene Tokens, von denen nur eines in der
# Datei steht. Über Prozesse hinweg verhindert das `single_instance`.
_TOKEN_LOCK = threading.RLock()


def generate_token() -> str:
    return secrets.token_urlsafe(_TOKEN_BYTES)


def _valid_token(data: bytes) -> str | None:
    """Das Token aus einem Dateiinhalt, oder `None`, wenn es keines ist (zu
    groß, falsches Format). Ein Zeilenumbruch am Ende und ein UTF-8-BOM am Anfang
    werden toleriert; UTF-16 (Windows PowerShell 5.1 `>`) nicht — die Datei gilt
    dann als ungültig (jede Anfrage 401) und wird beim nächsten Einschalten der API
    durch ein frisches Token ersetzt."""
    if len(data) > _MAX_FILE_BYTES:
        return None
    if data.startswith(_UTF8_BOM):          # Windows-Editor, PowerShell 7 `>`
        data = data[len(_UTF8_BOM):]
    candidate = data.strip().decode("ascii", errors="replace")
    return candidate if _TOKEN_RE.fullmatch(candidate) else None


def _write_token_atomic(path: str, token: str) -> None:
    """Schreibt das Token über `secure_file.write_secret_bytes` (atomar, gehärtet, bevor
    geschrieben wird, `PermissionError`-Retry; Issue #135, Audit M8). Das Präfix
    `.api-token-` erwartet `removal._credential_paths` für liegengebliebene Temp-Dateien."""
    write_secret_bytes(path, token.encode("ascii"), prefix=f".{TOKEN_FILENAME}-")


def _harden_existing(path: str) -> None:
    """Zieht eine vorhandene Token-Datei auf Besitzer-only nach (0600, unter
    Windows die ACL). Eine von Hand angelegte oder kopierte Datei trägt sonst
    die Rechte ihres Erzeugers (typisch 0644) — und der Loopback-Port steht
    jedem lokalen Nutzer offen. Best-effort wie `secure_file`: scheitert das
    (fremder Besitzer), ist der Zustand der von vorher, nie ein Startabbruch."""
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        _log.debug("chmod 0600 auf %s fehlgeschlagen", path, exc_info=True)
    harden_windows_acl(path)


def load_or_create_token(base_path: str) -> str | None:
    """Lädt das Token aus `<base_path>/api-token` oder erzeugt es.

    **Blockiert** (Windows: `icacls`-Subprozess bis 15 s, dazu der Retry von
    `os.replace`) — nie im UI-Thread aufrufen, nur über
    `BackgroundTaskRunner.run`.

    `None` heißt: kein Token, die API bleibt aus. Das gilt, wenn die Datei
    nicht lesbar ist (sie wird dann NICHT überschrieben — es könnte das Token
    sein, das ein Client gerade benutzt) oder das Schreiben scheitert.
    Eine vorhandene, aber ungültige Datei (leer, abgeschnitten, Müll) wird
    durch ein frisches Token ersetzt; ein Zeilenumbruch am Ende wird
    toleriert (Hand-Bearbeitung, Kopieren)."""
    with _TOKEN_LOCK:
        return _load_or_create_locked(base_path)


def _load_or_create_locked(base_path: str) -> str | None:
    path = os.path.join(base_path, TOKEN_FILENAME)
    try:
        with open(path, "rb") as f:
            data = f.read(_MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        data = None
    except OSError:
        _log.warning("API-Token nicht lesbar — API bleibt aus", exc_info=True)
        return None
    if data is not None:
        candidate = _valid_token(data)
        if candidate is not None:
            _harden_existing(path)
            return candidate
        _log.warning("API-Token-Datei ungültig — wird neu erzeugt")
    token = generate_token()
    try:
        _write_token_atomic(path, token)
    except OSError:
        _log.warning("API-Token nicht schreibbar — API bleibt aus", exc_info=True)
        return None
    return token


def _read_token_bytes(path: str) -> bytes:
    """Der Inhalt der Token-Datei, höchstens ein Byte über der Grenze (`_valid_token`)."""
    with open(path, "rb") as f:
        return f.read(_MAX_FILE_BYTES + 1)


def read_token(base_path: str) -> str | None:
    """Liest das Token, **ohne etwas anzulegen, zu ändern oder zu härten** —
    für „Token kopieren" im Settings-Tab. `None`, wenn die Datei fehlt, nicht
    lesbar oder ungültig ist."""
    try:
        data = _read_token_bytes(os.path.join(base_path, TOKEN_FILENAME))
    except OSError:
        _log.debug("API-Token nicht lesbar", exc_info=True)
        return None
    return _valid_token(data)


def rotate_token(base_path: str) -> str:
    """Ersetzt das Token durch ein neues (Settings-Tab „Token neu erzeugen").
    Wirft `OSError`, wenn das Schreiben scheitert — der Aufrufer zeigt das an;
    das alte Token bleibt dann gültig.

    **Blockiert** wie `load_or_create_token` — nur über
    `BackgroundTaskRunner.run`, nie im UI-Thread."""
    with _TOKEN_LOCK:
        token = generate_token()
        _write_token_atomic(os.path.join(base_path, TOKEN_FILENAME), token)
        return token


SCOPE_LOCAL = "local"
SCOPE_MOBILE = "mobile-sync"
ALLOWED_METHODS = frozenset({"GET", "PUT", "POST", "DELETE"})
_BODY_METHODS = frozenset({"POST", "PUT"})   # tragen einen Body → JSON Pflicht
_MAX_BEARER_LEN = 512


@dataclass(frozen=True)
class Principal:
    """Wer da anfragt und was er darf. Stufe 1 kennt nur `local`; #221
    ergänzt `mobile-sync` mit eingeschränkten Routen."""
    name: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class Denied:
    """Der Prüfer kennt das Token, lässt es aber nicht zu (`token_expired`,
    `token_revoked`). `None` heißt dagegen „unbekannt" (`unauthorized`); ohne
    diese Unterscheidung könnte die PWA nicht zwischen „neu koppeln" und
    „Token falsch" unterscheiden."""
    code: str


TokenVerifier = Callable[[str], "Principal | Denied | None"]

# Wer an einer öffentlichen Route (ohne Token) anfragt: keine Rechte.
ANONYMOUS = Principal("anonymous", frozenset())


_LOCAL = Principal("local", frozenset({SCOPE_LOCAL}))


def _matches(candidate: str, token: str) -> bool:
    # errors="replace": Zeichen außerhalb von UTF-8 (lone surrogates) dürfen
    # hier nicht werfen; das Token-Alphabet enthält kein "?".
    return hmac.compare_digest(candidate.encode("utf-8", errors="replace"), token.encode("utf-8"))


def single_token_verifier(token: str) -> TokenVerifier:
    """Prüfer für ein festes Token. Der Server der lokalen API nimmt
    `file_token_verifier`; #221 liefert einen Prüfer über gespeicherte
    Geräte-Token-Hashes — `authorize` merkt den Unterschied nicht."""
    if not token:
        raise ValueError("leeres Token: der Prüfer würde jeden leeren Wert zulassen")

    def verify(candidate: str) -> Principal | None:
        return _LOCAL if _matches(candidate, token) else None

    return verify


# Eine Datei, deren Änderungszeit jünger ist, wird bei der nächsten Anfrage erneut gelesen: ein
# Dateisystem mit grober Zeitauflösung zeigt zwei Schreibvorgänge gleicher Größe an Ort und Stelle
# sonst mit derselben Signatur.
_RECHECK_NS = 2_000_000_000
_TOKEN_STATE_TEXT = {"missing": "fehlt", "invalid": "ist ungültig", "unreadable": "ist nicht lesbar"}


def _signature(st: os.stat_result) -> tuple[int, int, int, int]:
    # ctime, weil sich die Änderungszeit zurückstellen lässt (`touch -r`, `rsync -t`). Unter
    # Windows ist es die Erstellzeit: dort fällt ein solches Zurückstellen nicht auf.
    return (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


class _TokenFile:
    """Das Token der Datei `api-token`, neu gelesen, sobald sich ihre Signatur ändert (#607).
    Läuft in den Verbindungs-Threads des Servers: kein Anlegen, kein `icacls`; unter POSIX nur
    ein `chmod` auf 0600, wenn die Datei für andere lesbar ist (ein Skript mit umask 022).
    Fehlt die Datei, ist sie ungültig oder nicht lesbar, gibt es kein Token (fail-closed).
    Gemerkt wird ein Stand nur, wenn die Signatur vor und nach dem Lesen gleich ist; ein
    Lesefehler nie (Virenscanner, `os.replace` einer Rotation unter Windows). Thread-sicher."""

    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._signature: tuple[int, int, int, int] | None = None
        self._token: str | None = None
        self._recheck = False
        self._state: str | None = None

    def current(self) -> str | None:
        with self._lock:
            try:
                before = os.stat(self._path)
            except OSError as exc:
                return self._forget(exc)
            signature = _signature(before)
            if signature == self._signature and not self._recheck:
                return self._token
            try:
                data = _read_token_bytes(self._path)
                after = os.stat(self._path)
            except OSError as exc:
                return self._forget(exc)
            token = _valid_token(data)
            if _signature(after) == signature:
                self._signature, self._token = signature, token
                self._recheck = time.time_ns() - before.st_mtime_ns < _RECHECK_NS
            else:
                self._signature = None
            self._note("ok" if token is not None else "invalid")
            if token is not None:
                self._tighten(before)
            return token

    def _tighten(self, st: os.stat_result) -> None:
        """Zieht eine für andere lesbare Datei auf 0600 (POSIX; unter Windows erbt die Datei die
        ACL des Datenordners, das Härten folgt beim nächsten Einschalten). Das ändert die ctime:
        die nächste Anfrage liest die Datei einmal neu."""
        if os.name == "nt" or not st.st_mode & 0o077:
            return
        try:
            os.chmod(self._path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            _log.debug("chmod 0600 auf das API-Token fehlgeschlagen", exc_info=True)
            return
        _log.info("Lokale API: das Token war für andere lesbar — Rechte auf 0600 gesetzt")

    def _forget(self, exc: OSError) -> None:
        self._signature = self._token = None
        self._note("missing" if isinstance(exc, FileNotFoundError) else "unreadable", exc)

    def _note(self, state: str, exc: OSError | None = None) -> None:
        """Loggt nur Zustandswechsel: ein Client mit totem Token schriebe sonst je Anfrage
        eine Zeile. Nie das Token, nie der Pfad (auch nicht über den Text der Ausnahme)."""
        previous, self._state = self._state, state
        if state == previous:
            return
        if state == "ok":
            if previous is not None:
                _log.info("Lokale API: das Token ist wieder lesbar")
            return
        cause = f" ({type(exc).__name__}, errno {exc.errno})" if exc is not None else ""
        _log.warning("Lokale API: das Token %s%s — jede Anfrage wird abgelehnt",
                     _TOKEN_STATE_TEXT[state], cause)


def file_token_verifier(base_path: str) -> TokenVerifier:
    """Prüfer der lokalen API gegen die Datei `<base_path>/api-token` (#607): eine extern
    geänderte, gelöschte oder rotierte Datei wirkt bei der nächsten Anfrage, ohne Neustart.
    Fehlt die Datei oder ist sie ungültig, wird jede Anfrage abgelehnt; neu angelegt wird sie
    nur beim Einschalten der API (`load_or_create_token`, im Worker)."""
    source = _TokenFile(os.path.join(base_path, TOKEN_FILENAME))

    def verify(candidate: str) -> Principal | None:
        token = source.current()
        return _LOCAL if token is not None and _matches(candidate, token) else None

    return verify


@dataclass(frozen=True)
class Policy:
    """Was `authorize` zulässt. Stufe 1: nur Loopback, keine Browser-Origin.
    #221 füllt `allowed_hosts`/`allowed_origins` und setzt `bind_host`."""
    allowed_hosts: frozenset[str]
    allowed_origins: frozenset[str] = frozenset()
    bind_host: str = "127.0.0.1"

    @classmethod
    def loopback(cls, port: int) -> Policy:
        return cls(allowed_hosts=frozenset({f"127.0.0.1:{port}", f"localhost:{port}"}))


@dataclass(frozen=True)
class AuthResult:
    status: int
    code: str
    principal: Principal | None = None

    @property
    def ok(self) -> bool:
        # Ein 200 ohne Principal ist kein Zugang: `handle` bekäme `None`.
        return self.status == 200 and self.principal is not None


def _bearer_principal(value: str | None,
                      verifier: TokenVerifier) -> Principal | Denied | None:
    if not value:
        return None
    scheme, _, token = value.strip().partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token or len(token) > _MAX_BEARER_LEN:
        return None
    return verifier(token)


def _is_json(content_type: str | None) -> bool:
    if not content_type:
        return False
    return content_type.split(";", 1)[0].strip().lower() == "application/json"


def check_host_origin(h: Mapping[str, str], policy: Policy, *,
                      require_origin: bool) -> AuthResult | None:
    """Host- und Origin-Prüfung, die einzige Kopie: `_gate` (Anfragen) und der
    Preflight des Servers rufen sie. `h` hat kleingeschriebene Namen; `None`
    heißt: durch. Eine Anfrage ohne `Origin` ist ein Nicht-Browser und darf
    durch; ein Preflight kommt immer von einem Browser und verlangt sie
    (`require_origin`)."""
    # Nur HTTP-OWS (Leerzeichen, Tab) abschneiden: `str.strip()` nähme auch NBSP,
    # U+2028 und \x85.
    if h.get("host", "").strip(" \t").lower() not in policy.allowed_hosts:
        return AuthResult(403, "bad_host")
    origin = h.get("origin")
    if origin is None:
        if require_origin:
            return AuthResult(403, "bad_origin")
    elif origin not in policy.allowed_origins:
        return AuthResult(403, "bad_origin")
    return None


def _gate(method: str, h: Mapping[str, str], policy: Policy) -> AuthResult | None:
    """Die Tore vor dem Token, gemeinsam für `authorize` und `authorize_public`;
    `h` hat kleingeschriebene Namen. `None` heißt: durch."""
    # Methoden sind case-sensitive (RFC 9110): kein `.upper()`. Das Routing
    # vergleicht exakt; eine großgeschriebene Sicht hier und eine rohe dort wären
    # zwei Wahrheiten über dieselbe Anfrage.
    if method not in ALLOWED_METHODS:
        return AuthResult(405, "method_not_allowed")
    refused = check_host_origin(h, policy, require_origin=False)
    if refused is not None:
        return refused
    if "sec-fetch-site" in h:
        return AuthResult(403, "browser_request")
    return None


def authorize_public(method: str, headers: Mapping[str, str],
                     policy: Policy) -> AuthResult:
    """Dieselben Tore wie `authorize`, aber ohne Token: für Routen, die ein Gerät
    erst koppeln (`/v1/pair`). Ein `Authorization`-Header wird ignoriert."""
    h = {name.lower(): value for name, value in headers.items()}
    refused = _gate(method, h, policy)
    if refused is not None:
        return refused
    if method in _BODY_METHODS and not _is_json(h.get("content-type")):
        return AuthResult(415, "unsupported_media_type")
    return AuthResult(200, "ok", ANONYMOUS)


def authorize(method: str, headers: Mapping[str, str], policy: Policy,
              verifier: TokenVerifier) -> AuthResult:
    """Die vier Tore, in dieser Reihenfolge — ein Browser-Angriff scheitert
    an Host/Origin/Sec-Fetch-Site, bevor der Token überhaupt verglichen wird,
    und ein unauthentifizierter Aufrufer erfährt nichts über Content-Types.

    `headers` darf beliebige Schreibweise der Namen haben. Doppelte Host-/
    Authorization-Header kann ein Mapping nicht darstellen; die Server-Schicht
    lehnt sie vorher ab.

    `Sec-Fetch-Site` hilft nur auf Loopback: über `http://<LAN-IP>` sendet
    Chrome es nicht (Spike #221). Es ist ein zweiter Marker, nie der
    tragende Schutz — Origin und Token tragen."""
    h = {name.lower(): value for name, value in headers.items()}
    refused = _gate(method, h, policy)
    if refused is not None:
        return refused
    found = _bearer_principal(h.get("authorization"), verifier)
    if isinstance(found, Denied):
        return AuthResult(401, found.code)
    if found is None:
        return AuthResult(401, "unauthorized")
    if method in _BODY_METHODS and not _is_json(h.get("content-type")):
        return AuthResult(415, "unsupported_media_type")
    return AuthResult(200, "ok", found)


def require_scope(principal: Principal, scope: str) -> AuthResult:
    """Scope-Prüfung pro Route (nach dem Routing, das die Server-Schicht macht)."""
    if scope in principal.scopes:
        return AuthResult(200, "ok", principal)
    return AuthResult(403, "insufficient_scope")
