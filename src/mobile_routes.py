# src/mobile_routes.py
# pyright: reportOptionalMemberAccess=true
"""Routen der Handy-Instanz (#221), Tk-frei und ohne Socket.

Die zweite `ApiServer`-Instanz (LAN, Gerätetoken) liefert nur diese vier Routen:
`POST /v1/pair` (öffentlich, solange ein Code aktiv ist), `GET /v1/ping`,
`POST /v1/sync` und `POST /v1/unpair`. Auth, Host- und Origin-Tore und CORS macht der Server (`api_server`,
`api_auth`); hier liegen Prüfer, Routing und Handler. Alle Pfade sind exakte
Zeichenketten, keine kennt Query-Parameter.

**Verschlüsselt (#249):** `/v1/pair`, `/v1/sync` und `/v1/unpair` tragen ihre Nutzdaten als Umschlag
(`mobile_crypto`); Klartext ist `400 invalid_protocol`. Was **vor** dem Entschlüsseln
entschieden wird (Tore, Token, Umschlagform, Code, Zähler), antwortet im Klartext und
verrät nur den Grund; Fehler **nach** erfolgreichem Entschlüsseln gehen als Umschlag
zurück (sie nennen den Tag). Der Gerätezähler `seq` ist der Replay-Schutz und wird bei
jedem entschlüsselten Paket gespeichert, auch bei einem Folgefehler. Den Schlüssel liefert
`ctx.keys.get` — nur aus dem Speicher, nie aus dem Schlüsselbund (`503 key_unavailable`,
solange er nicht geladen ist).

Der Prüfer (`make_verifier`) läuft **vor** dem Handler und liest nur. Jede Folge
„Datensatz lesen → ändern → speichern" (Koppeln, Abgleich samt Tokenerneuerung, Abmeldung)
läuft im Handler unter `ctx.devices_lock`, und Abgleich und Abmeldung lesen den
Datensatz dort neu: zwischen Prüfer und Handler kann ein Widerruf liegen.
Sperrreihenfolge: `devices_lock` → `sync_guard` → `data_lock`.
"""
from __future__ import annotations

import datetime
import json
import logging
import platform
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src import mobile_crypto as mc
from src import mobile_pairing, mobile_reservations, mobile_sync
from src.api_auth import SCOPE_MOBILE, Denied, Principal, TokenVerifier, require_scope
from src.api_entry_write import WriteError, load_json_body
from src.api_routes import ApiRequest, ApiResponse, error_response
from src.api_server import Surface
from src.mobile_relay_codec import TOO_LARGE_CODE, TOO_LARGE_MESSAGE
from src.mobile_sync import SyncError, grant_window, window_cap
from src.reservations import reservations_active
from src.pwa_constants import PWA_ORIGIN as _PWA_ORIGIN
from src.pwa_constants import PWA_URL as _PWA_URL
from src.time_utils import utc_now_iso
from src.version import version_label

if TYPE_CHECKING:
    from src.mobile_keys import MobileKeyStore
    from src.mobile_pairing import PairingSession
    from src.mobile_store import MobileStore

_log = logging.getLogger(__name__)

# Die gehostete PWA: Werte in src/pwa_constants.py, hier unter den alten Namen
# erhalten (das Dev-Skript und die Tests ueberschreiben sie auf diesem Modul).
PWA_ORIGIN = _PWA_ORIGIN
PWA_URL = _PWA_URL


def _no_change() -> None:
    return None


# So lange wartet eine Abmeldung auf einen noch nicht geladenen Schlüsselbund-Schlüssel. Über den Relay
# bekommt sie keine zweite Chance (der Cursor rückt vor dem Handler vor, das Handy ist gelöscht).
KEY_WAIT_SECONDS = 5.0

# Was `_sync` nach dem Zuschnitt des Fensters noch an die Antwort hängt (`token`, `expires_at`, rund
# 90 Byte): so viel bleibt von der Kapazität eines begrenzten Transports frei (Relay, #538).
_RENEWAL_RESERVE = 128


def _no_unpaired(device_id: str, name: str) -> None:
    return None


def _no_lan_paired(device_id: str) -> None:
    return None


def _never_closing() -> bool:
    return False


@dataclass(frozen=True)
class MobilePrincipal(Principal):
    """Ein authentifiziertes Handy: der Datensatz, mit dem der Prüfer das Token
    zugeordnet hat, und ob es das *vorherige* Token war (Karenzfenster)."""
    record: dict[str, Any]
    via_previous: bool = False


@dataclass(frozen=True)
class MobileContext:
    pairing: PairingSession
    devices: MobileStore
    devices_lock: threading.RLock
    keys: MobileKeyStore
    storage: Any
    settings: Any
    conflicts_store: Any
    base: str
    desktop_name: Callable[[], str]
    now: Callable[[], str] = utc_now_iso
    today: Callable[[], datetime.date] = datetime.date.today
    data_lock: Any = None
    sync_guard: Any = None
    reservation_store: Any = None
    # Krankheitstage im Abgleich; ohne Store meldet die Antwort die Fähigkeit `sick_days` nicht.
    # Den Urlaub braucht nur die Vorbelegung fehlender Minuten (`sick_plan.prefill`).
    sick_store: Any = None
    vacation_store: Any = None
    # `on_change` meldet der UI einen angewendeten Abgleich und läuft nach der Freigabe
    # aller Sperren. `closing` ist wahr, sobald die App beendet oder entfernt wird.
    on_change: Callable[[], None] = _no_change
    # Nach einem Abgleich, der Reservierungen verändert hat, außerhalb aller Sperren: die UI
    # stößt damit den Kalender-Abgleich an (falls aktiv).
    on_reservations_change: Callable[[], None] = _no_change
    closing: Callable[[], bool] = _never_closing
    # Nach einer erfolgreichen Kopplung, außerhalb der Sperren: der Dienst zieht den Schlüssel
    # damit im Worker in den Schlüsselbund um (`MobileKeyStore.migrate`).
    on_paired: Callable[[], None] = _no_change
    # Nach einer Kopplung im WLAN (nicht über den Relay), nach `on_paired`: die Geräte-ID. Der Dienst
    # löst damit eine noch gebundene Relay-Box des Geräts (#653); das Handy benutzt sie nicht mehr.
    on_lan_paired: Callable[[str], None] = _no_lan_paired
    # Beim Koppeln ging etwas schief, nachdem der Code verbraucht war (Gerätedatei nicht
    # schreibbar), außerhalb der Sperren: der Koppel-Dialog zeigt es, sonst sähe der Nutzer
    # nur einen Code, der „abgelaufen“ ist.
    on_pair_failed: Callable[[], None] = _no_change
    # Ablage der Relay-Geheimnisse der Handys (`MobileRelayStore`, #331); `None` ohne Push.
    # Geschrieben wird erst nach der Freigabe der Gerätesperre: die Datei wird gehärtet
    # (unter Windows `icacls`) und darf `devices_lock` nicht halten.
    relay_store: Any = None
    # Nach einer Abmeldung durch das Handy (`POST /v1/unpair`, #499), außerhalb der Sperren:
    # `(device_id, name)`. Der Dienst räumt damit im Worker auf, die UI meldet es dem Nutzer.
    on_unpaired: Callable[[str, str], None] = _no_unpaired


class _MobileError(Exception):
    def __init__(self, status: int, code: str, message: str,
                 extra: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = dict(extra or {})


def make_verifier(devices: MobileStore, now: Callable[[], str]) -> TokenVerifier:
    """Prüfer für den Server: ordnet ein Token einem Gerät zu. `Denied` für
    abgelaufen und widerrufen (die PWA zeigt dann „Neu koppeln"), `None` für alles
    Unbekannte."""
    def verify(token: str) -> Principal | Denied | None:
        outcome = mobile_pairing.authenticate(devices.get_all(), token, now())
        if outcome.status == "ok" and outcome.record is not None:
            return MobilePrincipal(outcome.record["id"], frozenset({SCOPE_MOBILE}),
                                   outcome.record, outcome.via_previous)
        if outcome.status == "expired":
            return Denied("token_expired")
        if outcome.status == "revoked":
            return Denied("token_revoked")
        return None
    return verify


def _no_query(request: ApiRequest) -> None:
    if request.query:
        raise _MobileError(400, "unknown_parameter", "Diese Route kennt keine Query-Parameter.")


def _standard_window(ctx: MobileContext) -> int:
    """Das Fenster ohne Wunsch (Ping und Kopplung): Standardfenster, gedeckelt auf die Obergrenze."""
    return grant_window(None, window_cap(ctx.settings.get("mobile_window_max_days")))


def _ping(request: ApiRequest, ctx: MobileContext, principal: Principal) -> ApiResponse:
    _no_query(request)
    return ApiResponse(200, {"protocol": mc.PROTOCOL, "server_time": ctx.now(),
                             "window_days": _standard_window(ctx)})


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        data = load_json_body(body)
    except WriteError as exc:
        raise _MobileError(400, "invalid_json", exc.message) from None
    if not isinstance(data, dict):
        raise _MobileError(400, "invalid_json", "Erwartet wird ein JSON-Objekt.")
    return data


def _refuse_while_closing(ctx: MobileContext) -> None:
    if ctx.closing():
        raise _MobileError(503, "shutting_down", "Die App wird gerade beendet.")


def _envelope(body: bytes) -> dict[str, Any]:
    """Der Body als Umschlag. Klartext (oder ein Umschlag der falschen Version) ist
    `invalid_protocol`: die PWA zeigt dann „Versionen passen nicht zusammen“."""
    data = _json_object(body)
    if "c" not in data or data.get("v") != mc.PROTOCOL:
        # Die Protokollnummer im Klartext-Fehler: so kann die PWA sagen, welche Seite die ältere
        # ist (#290). Mehr als ein Hinweistext hängt nicht daran.
        raise _MobileError(400, "invalid_protocol",
                           f"Unterstützt wird protocol {mc.PROTOCOL} (verschlüsselt).",
                           {"supported_protocol": mc.PROTOCOL})
    if not mc.is_envelope(data):
        raise _MobileError(400, "invalid_envelope", "Ungültiger Umschlag.")
    return data


def _sealed(key: bytes, *, path: str, device_id: str, seq: int, payload: Mapping[str, Any],
            status: int = 200) -> ApiResponse:
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return ApiResponse(status, mc.seal(key, direction="res", method="POST", path=path,
                                       device_id=device_id, seq=seq, plaintext=plaintext))


def _pair(request: ApiRequest, ctx: MobileContext, principal: Principal) -> ApiResponse:
    """Koppelt ein Handy. Der Body ist ein Umschlag, mit dem aus dem Kopplungscode
    abgeleiteten Schlüssel verschlüsselt; der Code selbst steht nie im Netz. Was sich damit
    nicht öffnen lässt — falscher, abgelaufener, verbrauchter Code, „kein Code aktiv“, auch
    ein ungültiger Inhalt —, ist dieselbe `403 invalid_code`; es gibt keine Sperre (der Code hat ≈139 Bit, eine Sperre wäre nur ein DoS-Hebel für Fremde im WLAN).
    Die Antwort trägt Token und den frischen Geräteschlüssel, verschlüsselt."""
    _no_query(request)
    envelope = _envelope(request.body)
    _refuse_while_closing(ctx)

    def attempt(code: str) -> dict[str, str] | None:
        request_key, _ = mc.pair_keys(code)
        try:
            plain = mc.open_envelope(request_key, envelope, direction="req", method="POST",
                                     path="/v1/pair", device_id="-", seq=1)
            data = load_json_body(plain)
        except (mc.CryptoError, WriteError):
            return None
        if not isinstance(data, dict):
            return None
        protocol = data.get("protocol")
        if not isinstance(protocol, int) or isinstance(protocol, bool) or protocol != mc.PROTOCOL:
            return None
        device_id = mobile_pairing.normalize_device_id(data.get("device_id"))
        if device_id is None:
            return None
        return {"code": code, "device_id": device_id,
                "name": mobile_pairing.clean_device_name(data.get("device_name"))}

    result, opened = ctx.pairing.try_open(attempt)
    if result is not mobile_pairing.RedeemResult.OK or opened is None:
        # Falsch, abgelaufen, verbraucht und „kein Code aktiv“ sind dieselbe Antwort.
        raise _MobileError(403, "invalid_code", "Der Code ist ungültig oder abgelaufen.")
    key = mc.new_device_key()
    try:
        with ctx.devices_lock:
            # Cache und gehärtete Datei, schnell; der Umzug in den Schlüsselbund folgt im Worker.
            ctx.keys.put(opened["device_id"], key)
            record, token = mobile_pairing.issue_device(
                opened["device_id"], opened["name"], ctx.now(), ctx.devices.get(opened["device_id"]))
            ctx.devices.save(record)
    except Exception:
        # Der Code ist verbraucht (Ruling aus #258), das Handy bekommt die allgemeine 500. Der
        # Schlüssel ohne Gerät bleibt bis zum nächsten Aufräumen (`_maintain_keys`) liegen.
        _log.exception("Handy-Kopplung: Gerät nicht gespeichert")
        _notify_pair_failed(ctx)
        raise
    _log.info("Handy gekoppelt: %s (%s)", record["id"], record["name"])
    _notify_paired(ctx)
    if not request.via_relay:
        _notify_lan_paired(ctx, record["id"])
    _, response_key = mc.pair_keys(opened["code"])
    return _sealed(response_key, path="/v1/pair", device_id=opened["device_id"], seq=1, payload={
        "token": token, "expires_at": record["expires_at"], "window_days": _standard_window(ctx),
        "desktop_name": ctx.desktop_name(), "protocol": mc.PROTOCOL, "key": mc.b64e(key)})


def _notify_paired(ctx: MobileContext) -> None:
    try:
        ctx.on_paired()
    except Exception:
        # Die Kopplung ist gespeichert; der Umzug des Schlüssels in den Schlüsselbund holt
        # der nächste Start nach. Ein Fehler hier darf sie nicht zur 500 machen.
        _log.exception("Handy-Kopplung: on_paired fehlgeschlagen")


def _notify_lan_paired(ctx: MobileContext, device_id: str) -> None:
    try:
        ctx.on_lan_paired(device_id)
    except Exception:
        # Die Kopplung ist gespeichert; eine nicht gelöste Box bleibt verbunden, bis das Gerät
        # widerrufen oder erneut gekoppelt wird. Ein Fehler hier darf sie nicht zur 500 machen.
        _log.exception("Handy-Kopplung: on_lan_paired fehlgeschlagen")


def _notify_pair_failed(ctx: MobileContext) -> None:
    try:
        ctx.on_pair_failed()
    except Exception:
        _log.exception("Handy-Kopplung: on_pair_failed fehlgeschlagen")


def _notify(ctx: MobileContext) -> None:
    try:
        ctx.on_change()
    except Exception:
        # Der Abgleich ist angewendet und gespeichert; ein Fehler beim Neuzeichnen
        # darf daraus keine 500 machen (das Handy wiederholte den Abgleich).
        _log.exception("Handy-Abgleich: on_change fehlgeschlagen")


def _notify_reservations(ctx: MobileContext) -> None:
    try:
        ctx.on_reservations_change()
    except Exception:
        # Der Abgleich ist angewendet und gespeichert; ein Fehler beim Anstoßen des
        # Kalender-Abgleichs darf daraus keine 500 machen (das Handy wiederholte ihn).
        _log.exception("Handy-Abgleich: on_reservations_change fehlgeschlagen")


def _still_valid(principal: MobilePrincipal, record: Mapping[str, Any], now: str) -> bool:
    """Das Token, mit dem diese Anfrage kam, gegen den **frisch gelesenen** Datensatz.
    Der Prüfer lief vor dem Handler und ohne Lock: dazwischen kann eine Erneuerung, ein
    erneutes Koppeln oder der Ablauf liegen. Liefert, ob das Token jetzt das *vorherige*
    ist (dann bleibt es beim Erneuern erhalten); wirft, wenn es weder aktuell noch
    vorherig ist oder abgelaufen. Der Hash stammt aus dem Datensatz, den der Prüfer
    seinerzeit zugeordnet hat — das Token selbst kennt der Handler nicht."""
    presented = (principal.record["previous_token_hash"] if principal.via_previous
                 else principal.record["token_hash"])
    if str(record["expires_at"]) <= now:
        raise _MobileError(401, "token_expired",
                           "Das Token ist abgelaufen. Das Gerät muss neu gekoppelt werden.")
    if presented == record["token_hash"]:
        return False
    if (presented and presented == record["previous_token_hash"]
            and str(record["previous_valid_until"]) >= now):
        return True
    raise _MobileError(401, "unauthorized", "Das Token ist nicht mehr gültig.")


def _sync(request: ApiRequest, ctx: MobileContext, principal: Principal) -> ApiResponse:
    """Der Abgleich. Unter `devices_lock`: den Datensatz neu lesen (ein Widerruf kann
    zwischen Prüfer und Handler liegen), den Geräteschlüssel holen, Zähler prüfen, den
    Umschlag öffnen, `perform_sync`, danach Token erneuern und `last_pull_at` speichern.
    Erneuert wird nur nach einem erfolgreichen Abgleich; scheitert er, bleiben Token und
    `last_pull_at` unverändert — der Zähler dagegen wird nach jedem **entschlüsselten**
    Paket gespeichert (ein mitgeschnittenes Paket lässt sich nicht noch einmal einspielen).
    Ebenso, wenn die fertige Antwort nicht in `request.response_capacity` passt (Relay, #538):
    angewendet ist dann schon, die Antwort ist ein versiegeltes `413 response_too_large`."""
    _no_query(request)
    if not isinstance(principal, MobilePrincipal):
        raise _MobileError(403, "insufficient_scope", "Dem Token fehlt die Berechtigung.")
    _refuse_while_closing(ctx)
    envelope = _envelope(request.body)
    now = ctx.now()
    notify = False
    started = time.monotonic()
    with ctx.devices_lock:
        # Die Prüfung oben lief vor dem Lock: ein hier wartender Abgleich darf nach dem
        # finalen Quit-Push nicht mehr anwenden (die Daten blieben lokal, bis zum nächsten Start).
        _refuse_while_closing(ctx)
        record = ctx.devices.get(principal.name)
        if record is None or record.get("revoked"):
            raise _MobileError(401, "token_revoked",
                               "Das Token wurde widerrufen. Das Gerät muss neu gekoppelt werden.")
        key = ctx.keys.get(record["id"])
        if key is None:
            if record["id"] in ctx.keys.where():
                # Der Schlüssel liegt im Schlüsselbund und ist noch nicht geladen. Nie hier
                # blockieren: Nachladen im Hintergrund anstoßen, das Handy versucht es später.
                ctx.keys.request_load(record["id"])
                raise _MobileError(503, "key_unavailable",
                                   "Der Schlüsselbund am Rechner antwortet gerade nicht.")
            raise _MobileError(401, "encryption_required",
                               "Diese Kopplung ist nicht verschlüsselt. Das Gerät muss neu koppeln.")
        keep_previous = _still_valid(principal, record, now)
        seq = mc.envelope_seq(envelope)
        if seq <= int(record.get("last_seq", 0)):
            raise _MobileError(409, "replay", "Die Anfrage wurde bereits verarbeitet.")
        request_key, response_key = mc.device_keys(key)
        try:
            plain = mc.open_envelope(request_key, envelope, direction="req", method="POST",
                                     path="/v1/sync", device_id=record["id"])
        except mc.CryptoError:
            raise _MobileError(400, "decrypt_failed",
                               "Die Nachricht konnte nicht entschlüsselt werden.") from None
        seen = mobile_pairing.with_seq(record, seq)
        report = mobile_sync.SyncReport()
        try:
            store = ctx.reservation_store if reservations_active(ctx.reservation_store, ctx.settings) else None
            parsed = mobile_sync.parse_request(
                plain, now=now, today=ctx.today(), accept_reservations=store is not None,
                stored_stamps=None if store is None else mobile_reservations.day_stamps(store.get_all_raw()))
            response = mobile_sync.perform_sync(
                parsed, device_id=record["id"], device_name=record["name"],
                last_pull_at=record["last_pull_at"],
                storage=ctx.storage, settings=ctx.settings, conflicts_store=ctx.conflicts_store,
                base=ctx.base, now=now, today=ctx.today(), data_lock=ctx.data_lock,
                desktop=mobile_sync.desktop_info(ctx.desktop_name(), version_label(), platform.system()),
                sync_guard=ctx.sync_guard, reservation_store=ctx.reservation_store, report=report,
                sick_store=ctx.sick_store, vacation_store=ctx.vacation_store,
                capacity=(None if request.response_capacity is None
                          else request.response_capacity - _RENEWAL_RESERVE))
        except (_MobileError, SyncError) as exc:
            ctx.devices.save(seen)                       # nur der Zähler: Token bleibt unverändert
            return _sealed(response_key, path="/v1/sync", device_id=record["id"], seq=seq,
                           payload={"error": {"code": exc.code, "message": exc.message}},
                           status=exc.status)
        except Exception:
            # Unerwartet (Platte voll …): der Server antwortet 500, der entschlüsselte Umschlag
            # darf aber nicht noch einmal einspielbar sein — den Zähler trotzdem festhalten.
            ctx.devices.save(seen)
            raise
        renewed, token = mobile_pairing.renew(seen, now, keep_previous=keep_previous)
        renewed["last_pull_at"] = response["last_pull_at"]
        response["token"] = token
        response["expires_at"] = renewed["expires_at"]
        # Angewendet, aber nicht zustellbar (#538): Token und `last_pull_at` bleiben wie bei einer Ablehnung.
        # Das Handy sendet dieselben Tage in kleineren Päckchen erneut; gegen dasselbe `last_pull_at` ist das
        # idempotent (`perform_sync`), ein neues höbe die Stempel des Handys über inzwischen geänderte Stände.
        too_large = _exceeds(response, request.response_capacity)
        ctx.devices.save(seen if too_large else renewed)
        notify = True
    # Nur die ID und Zählwerte, nie Namen oder Inhalte (Xveyn#401).
    _log.info("Handy-Abgleich %s (Gerät %s): %d Tage, %d Reservierungen, %d Einstellungen "
              "empfangen in %.1f s", "angewendet, Antwort für den Relay zu groß" if too_large else "ok",
              record["id"], len(parsed.entries), len(parsed.reservations), len(parsed.settings),
              time.monotonic() - started)
    _file_relay_secret(ctx, record["id"], parsed.relay_secret, disabled=parsed.push_disabled)
    if notify:
        _notify(ctx)
        if report.reservations_changed:
            _notify_reservations(ctx)
    if too_large:
        return _sealed(response_key, path="/v1/sync", device_id=record["id"], seq=seq, status=413,
                       payload={"error": {"code": TOO_LARGE_CODE, "message": TOO_LARGE_MESSAGE}})
    return _sealed(response_key, path="/v1/sync", device_id=record["id"], seq=seq, payload=response)


def _exceeds(payload: Mapping[str, Any], capacity: int | None) -> bool:
    """Ob `payload`, so serialisiert wie in `_sealed`, mehr als `capacity` Bytes hat (`None`: keine Grenze)."""
    if capacity is None:
        return False
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > capacity


def _unpair(request: ApiRequest, ctx: MobileContext, principal: Principal) -> ApiResponse:
    """Die Abmeldung durch das Handy (#499): dieselbe Prüfung wie `_sync` (Token gegen den frisch
    gelesenen Datensatz, Zähler, Entschlüsseln), dann Widerruf mit Vermerk. Der Vorspann ist
    bewusst nicht mit `_sync` geteilt: dessen Reihenfolge (erst Zähler festhalten, dann Erneuern)
    unterscheidet sich im Detail, und ein gemeinsamer Helfer risse beide Pfade an."""
    _no_query(request)
    if not isinstance(principal, MobilePrincipal):
        raise _MobileError(403, "insufficient_scope", "Dem Token fehlt die Berechtigung.")
    _refuse_while_closing(ctx)
    envelope = _envelope(request.body)
    now = ctx.now()
    _await_key(ctx, principal.name)                  # vor der Sperre: das Warten darf sie nicht halten
    with ctx.devices_lock:
        _refuse_while_closing(ctx)
        record = ctx.devices.get(principal.name)
        if record is None or record.get("revoked"):
            raise _MobileError(401, "token_revoked",
                               "Das Token wurde widerrufen. Das Gerät muss neu gekoppelt werden.")
        key = ctx.keys.get(record["id"])
        if key is None:
            if record["id"] in ctx.keys.where():
                raise _MobileError(503, "key_unavailable",
                                   "Der Schlüsselbund am Rechner antwortet gerade nicht.")
            raise _MobileError(401, "encryption_required",
                               "Diese Kopplung ist nicht verschlüsselt. Das Gerät muss neu koppeln.")
        _still_valid(principal, record, now)
        seq = mc.envelope_seq(envelope)
        if seq <= int(record.get("last_seq", 0)):
            raise _MobileError(409, "replay", "Die Anfrage wurde bereits verarbeitet.")
        request_key, response_key = mc.device_keys(key)
        try:
            mc.open_envelope(request_key, envelope, direction="req", method="POST",
                             path="/v1/unpair", device_id=record["id"])
        except mc.CryptoError:
            raise _MobileError(400, "decrypt_failed",
                               "Die Nachricht konnte nicht entschlüsselt werden.") from None
        ctx.devices.save(mobile_pairing.revoke_by_device(mobile_pairing.with_seq(record, seq), now))
        device_id, name = record["id"], record["name"]
    _log.info("Handy abgemeldet: %s", device_id)
    # Die Antwort ist schon gebaut, bevor das Aufräumen den Schlüssel entfernt.
    response = _sealed(response_key, path="/v1/unpair", device_id=device_id, seq=seq,
                       payload={"ok": True})
    _notify_unpaired(ctx, device_id, name)
    return response


def _await_key(ctx: MobileContext, device_id: str) -> None:
    """Stößt das Nachladen eines Schlüssels aus dem Schlüsselbund an und wartet höchstens
    `KEY_WAIT_SECONDS` darauf. Kurz nach dem Start läuft der Relay-Abgleich vor dem Laden der
    Schlüssel; eine Abmeldung würde sonst beantwortet, aber nie wieder zugestellt."""
    if ctx.keys.get(device_id) is not None or device_id not in ctx.keys.where():
        return
    ctx.keys.request_load(device_id)
    deadline = time.monotonic() + KEY_WAIT_SECONDS
    # Nur warten, solange wirklich geladen wird: ein gedrosselter Versuch kommt nicht, und der Relay-Thread gehört allen Boxen.
    while ctx.keys.is_loading(device_id) and ctx.keys.get(device_id) is None and time.monotonic() < deadline:
        time.sleep(0.02)


def _notify_unpaired(ctx: MobileContext, device_id: str, name: str) -> None:
    try:
        ctx.on_unpaired(device_id, name)
    except Exception:
        # Der Widerruf ist geschrieben und die Antwort gebaut; ein Fehler beim Aufräumen oder
        # beim Hinweis darf daraus keine 500 machen.
        _log.exception("Handy-Abmeldung: on_unpaired fehlgeschlagen")


def _file_relay_secret(ctx: MobileContext, device_id: str, secret: str | None, *,
                       disabled: bool) -> None:
    """Legt das Relay-Geheimnis des Handys beim Gerät ab (nur bei einer Änderung schreibt der
    Speicher) oder entfernt es, wenn dort keine Benachrichtigungen mehr ankommen (`disabled`): ohne
    Geheimnis deckt das Gerät keinen Desktop-Toast ab. Das Objekt am Relay löscht das Handy selbst.
    Der Abgleich ist angewendet und darf an der Ablage nicht scheitern; der nächste holt sie nach."""
    if ctx.relay_store is None or not (secret or disabled):
        return
    try:
        if disabled:
            ctx.relay_store.remove(device_id)
        else:
            ctx.relay_store.set(device_id, secret)
    except Exception:
        # Ohne Geheimnis im Log: es steht nur im Ausnahmetext des Speichers, nicht hier.
        _log.warning("Relay-Geheimnis von Gerät %s konnte nicht %s werden", device_id,
                     "entfernt" if disabled else "abgelegt",
                     exc_info=False)


@dataclass(frozen=True)
class _Route:
    method: str
    path: str
    handler: Callable[[ApiRequest, MobileContext, Principal], ApiResponse]
    public: bool = False


ROUTES: tuple[_Route, ...] = (
    _Route("POST", "/v1/pair", _pair, public=True),
    _Route("GET", "/v1/ping", _ping),
    _Route("POST", "/v1/sync", _sync),
    _Route("POST", "/v1/unpair", _unpair),
)


def methods_for_path(path: str) -> frozenset[str]:
    return frozenset(route.method for route in ROUTES if route.path == path)


def routed_methods() -> frozenset[str]:
    return frozenset(route.method for route in ROUTES)


def dispatch(request: ApiRequest, ctx: MobileContext, principal: Principal) -> ApiResponse:
    """Eine bereits authentifizierte Anfrage (an einer öffentlichen Route mit dem
    anonymen Principal) → Antwort. Ein Programmfehler wirft durch; der Server macht
    daraus eine `500` ohne Details."""
    same_path = [route for route in ROUTES if route.path == request.path]
    if not same_path:
        return error_response(404, "not_found", "Unbekannter Pfad.")
    route = next((r for r in same_path if r.method == request.method), None)
    if route is None:
        return error_response(405, "method_not_allowed", "Methode nicht erlaubt.",
                              {"Allow": ", ".join(sorted(r.method for r in same_path))})
    if not route.public:
        denied = require_scope(principal, SCOPE_MOBILE)
        if not denied.ok:
            return error_response(denied.status, denied.code, "Dem Token fehlt die Berechtigung.")
    try:
        return route.handler(request, ctx, principal)
    except (_MobileError, SyncError) as exc:
        response = error_response(exc.status, exc.code, exc.message)
        extra = getattr(exc, "extra", None)
        if extra:
            response.body["error"].update(extra)
        return response


def surface(ctx: MobileContext) -> Surface:
    return Surface(
        dispatch=lambda request, principal: dispatch(request, ctx, principal),
        methods=routed_methods(), route_methods=methods_for_path,
        public=frozenset((route.method, route.path) for route in ROUTES if route.public),
        cors=True)
