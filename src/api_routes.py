# src/api_routes.py
# pyright: reportOptionalMemberAccess=true
"""Routing und Antworten der lokalen HTTP-API (#92), Tk-frei und ohne Socket.

`handle(request, ctx, principal)` bekommt eine bereits authentifizierte Anfrage
(`api_auth.authorize` läuft davor, im Server) und liefert eine `ApiResponse`.
Jede Route deklariert den Scope, den sie braucht (`api_auth.require_scope`);
Stufe 1 kennt nur `local`.

Lesend: `GET /v1/status`, `GET /v1/entries`, `GET /v1/entries/{date}` (über
`Storage.get_all()`/`get()`, die den geteilten `data_lock` selbst nehmen und
Kopien liefern, ohne eigenen Lock). Schreibend: `PUT`/`DELETE
/v1/entries/{date}`: Prüfen, Konfliktcheck und Speichern laufen unter
`ctx.data_lock`, die Regeln der UI stehen in `api_entry_write`; `ctx.on_change`
kommt danach, und nur bei einer Änderung.
Auswertungen: `GET /v1/summary/week/{YYYY-Www}`, `/v1/summary/month/{YYYY-MM}`,
`/v1/categories`, `/v1/holidays/{YYYY}` (Rechnung in `api_summary`).
Reservierungen (#239): `GET /v1/reservations[/{date}]`, `PUT`/`DELETE
/v1/reservations/{date}` (Regeln in `api_reservation_write`; Schreiben nur mit
eingeschalteten Reservierungen, danach der Kalender-Abgleich der UI).
Urlaub (#239): `GET /v1/vacations[/{id}]`, `POST /v1/vacations`, `DELETE
/v1/vacations/{id}` (Body-Regeln in `api_vacation_write`, gerechnet wird in
`vacation_plan`, derselben Planung wie im Dialog).
Krankheit: `GET /v1/sick`, `POST /v1/sick`, `DELETE /v1/sick/{date}` (Body-Regeln
in `api_sick_write`, gerechnet wird in `sick_plan` wie im Dialog; Reservierungen bleiben).
Wire-Format der Ist-Zeit-Slots: `{start, end, pause, kategorie}` (Share v3), der
Reservierungs-Slots: `{start, end, kategorie, send_reminder_minutes, pause}`.

Ein Programmfehler in einem Handler wirft hier durch; den macht der Server zu
einer 500-Antwort ohne Details.
"""
from __future__ import annotations

import contextlib
import datetime
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from src.api_auth import SCOPE_LOCAL, Principal, require_scope
from src.api_entry_write import (
    MAX_YEAR, MIN_YEAR, WriteError, check_date_range, check_day_writable, parse_day_body,
    warnings_for,
)
from src.api_reservation_write import check_reservation_day, parse_reservation_body
from src.api_sick_write import parse_sick_body
from src.api_vacation_write import parse_vacation_body
from src.api_summary import (
    category_names, holidays_for, parse_month, parse_week, parse_year, summarize,
)
from src.sick_plan import (
    HINT_AVERAGE_FALLBACK, HINT_SICK_ON_VACATION, plan_sick_save, prefill, stored_overrides,
    touches_vacation, vacation_sick_conflicts, work_blocking_days,
    normalize_basis,
)
from src.slot_notes import effective_slots
from src.reservations import inherit_pause, normalize_pause, reservations_active
from src.time_utils import utc_now_iso
from src.vacation_plan import blocking_days, plan_vacation_save

if TYPE_CHECKING:  # nur für die Signaturen
    from src.settings import SettingsLike

_log = logging.getLogger(__name__)

API_VERSION = 1

# Nur YYYY-MM-DD in ASCII-Ziffern: `date.fromisoformat` nimmt seit 3.11 auch
# "20260105" und "2026-W01-1", und `\d` matcht Ziffern anderer Schriften.
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_LIMIT_RE = re.compile(r"[1-9][0-9]{0,8}")
_NAME_ECHO_MAX = 40


class EntryStore(Protocol):
    def get_all(self) -> dict[str, dict[str, Any]]: ...

    def get(self, date_str: str) -> dict[str, Any] | None: ...

    def save(self, date_str: str, slots: list[dict[str, Any]]) -> None: ...

    def delete(self, date_str: str) -> None: ...


@dataclass(frozen=True)
class ApiRequest:
    method: str
    path: str                                   # ohne Query, nicht prozentdekodiert
    query: Mapping[str, list[str]]
    body: bytes = b""
    # Höchste Länge in Bytes, die der Klartext einer versiegelten Handy-Antwort haben darf, wenn der
    # Transport sie begrenzt (Relay, #538); `None`: keine Grenze (LAN, lokale API).
    response_capacity: int | None = None
    # Die Anfrage kam über die Box des Relays (gesetzt nur von `relay_adapter`). Eine Kopplung im WLAN
    # löst eine noch gebundene Box desselben Geräts (#653), eine über den Relay bindet ihre selbst.
    via_relay: bool = False


@dataclass(frozen=True)
class ApiResponse:
    status: int
    body: Any                                   # JSON-serialisierbar
    headers: Mapping[str, str] = field(default_factory=dict)


def _no_change() -> None:
    return None


def _not_closing() -> bool:
    return False


@dataclass(frozen=True)
class ApiContext:
    storage: EntryStore
    settings: SettingsLike
    app_version: Callable[[], str]
    now: Callable[[], str] = utc_now_iso
    # Nur für schreibende Routen. `data_lock` ist der geteilte Store-`RLock`
    # der App (Prüfen, Konfliktcheck und Speichern laufen darunter);
    # `on_change` meldet der UI eine Änderung (App: `_marshal_to_ui(_refresh)`)
    # und läuft NACH dem Lock.
    data_lock: Any = None
    conflicts_store: Any = None
    vacation_store: Any = None
    sick_store: Any = None
    # Reservierungen (#239): der Store, und der Kalender-Abgleich, den die UI nach
    # jedem Speichern oder Löschen anstößt (App: `_marshal_to_ui` →
    # `trigger_reconcile`; das gatet selbst auf `gcal_enabled`). `today` ist das
    # lokale Datum, injizierbar für die Tests.
    reservation_store: Any = None
    on_reservations_change: Callable[[], None] = _no_change
    # Urlaub (#239): derselbe Kalender-Abgleich wie bei den Reservierungen
    # (`App._on_vacation_change` ohne das Neuzeichnen, das `on_change` schon macht).
    on_vacations_change: Callable[[], None] = _no_change
    today: Callable[[], datetime.date] = datetime.date.today
    on_change: Callable[[], None] = _no_change
    # Wahr, sobald die App beendet oder entfernt wird: schreibende Routen
    # lehnen dann (unter dem Lock) mit 503 ab. Der Sync-Push nimmt denselben
    # Lock — so landet nach `shutdown()` nichts mehr hinter dem Push-Snapshot.
    closing: Callable[[], bool] = _not_closing


def error_response(status: int, code: str, message: str,
                   headers: Mapping[str, str] | None = None) -> ApiResponse:
    return ApiResponse(status, {"error": {"code": code, "message": message}},
                       dict(headers or {}))


class _ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def parse_date(raw: str) -> datetime.date | None:
    if not _DATE_RE.fullmatch(raw):
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def _only_params(query: Mapping[str, list[str]], allowed: frozenset[str]) -> None:
    for name, values in query.items():
        if name not in allowed:
            raise _ApiError(400, "unknown_parameter",
                            f"Unbekannter Parameter: {name[:_NAME_ECHO_MAX]}")
        if len(values) != 1:
            raise _ApiError(400, "duplicate_parameter",
                            f"Parameter {name} nur einmal angeben.")


def _query_date(query: Mapping[str, list[str]], name: str) -> datetime.date | None:
    values = query.get(name)
    if values is None:
        return None
    day = parse_date(values[0])
    if day is None:
        raise _ApiError(400, "invalid_date", f"Parameter {name}: erwartet YYYY-MM-DD.")
    return day


def _status(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    return ApiResponse(200, {
        "api_version": API_VERSION,
        "app_version": ctx.app_version(),
        "device_name": ctx.settings.get("device_name") or "",
        "time": ctx.now(),
    })


def _wire_slots(slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Nur die Felder des Protokolls der Ist-Zeiten, `notiz` immer (leer ohne Notiz).
    `sanitize_slot` behält Zusatzschlüssel (Plan-Ruling), und ein gespeichertes
    `NaN`/`-Infinity` darin verließe die API als nicht-striktes JSON. Die Werte hat die
    Lese-Grenze schon bereinigt."""
    return [{**{key: slot[key] for key in ("start", "end", "pause", "kategorie")},
             "notiz": slot.get("notiz", "")} for slot in slots]


def _query_range(query: Mapping[str, list[str]],
                 extra: frozenset[str] = frozenset()) -> tuple[datetime.date | None, datetime.date | None]:
    _only_params(query, frozenset({"from", "to"}) | extra)
    start = _query_date(query, "from")
    end = _query_date(query, "to")
    if start is not None and end is not None and start > end:
        raise _ApiError(400, "invalid_range", "from liegt nach to.")
    return start, end


def _query_limit(query: Mapping[str, list[str]]) -> int | None:
    values = query.get("limit")
    if values is None:
        return None
    if _LIMIT_RE.fullmatch(values[0]) is None:
        raise _ApiError(400, "invalid_limit", "Parameter limit: erwartet eine ganze Zahl von 1 bis 999999999.")
    return int(values[0])


def _in_range(day: datetime.date, start: datetime.date | None, end: datetime.date | None) -> bool:
    return not ((start is not None and day < start) or (end is not None and day > end))


def _entries(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    """Ist-Zeiten nach Datum. Mit `limit` höchstens so viele Tage und dazu `next_from`, der erste
    nicht gelieferte Tag des Zeitraums (`null` am Ende, #608): das `from` der nächsten Abfrage,
    auch wenn der Tag inzwischen gelöscht ist."""
    start, end = _query_range(request.query, frozenset({"limit"}))
    limit = _query_limit(request.query)
    stored = ctx.storage.get_all()
    days: list[str] = []
    for day_key in sorted(stored):
        day = parse_date(day_key)
        if day is not None and _in_range(day, start, end):   # kaputter Schlüssel: nie ausliefern
            days.append(day_key)
    page = days[:limit]
    body: dict[str, Any] = {"entries": {
        day: {**stored[day], "slots": _wire_slots(stored[day]["slots"])} for day in page}}
    if limit is not None:
        body["next_from"] = days[limit] if len(days) > limit else None
    return ApiResponse(200, body)


def _entry(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    day_key = match.group(1)
    if parse_date(day_key) is None:
        raise _ApiError(400, "invalid_date", "Erwartet YYYY-MM-DD.")
    entry = ctx.storage.get(day_key)
    if entry is None:
        raise _ApiError(404, "not_found", "Für diesen Tag gibt es keinen Eintrag.")
    return ApiResponse(200, {"date": day_key, "slots": _wire_slots(entry["slots"])})


def _check_year(year: int) -> None:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise _ApiError(422, "date_out_of_range",
                        f"Nur die Jahre {MIN_YEAR} bis {MAX_YEAR} werden unterstützt.")


def _summary(ctx: ApiContext, span: tuple[datetime.date, datetime.date]) -> dict[str, Any]:
    vacation = ctx.vacation_store.day_minutes() if ctx.vacation_store is not None else {}
    sick = ctx.sick_store.day_minutes() if ctx.sick_store is not None else None
    return summarize(span[0], span[1], ctx.storage.get_all(), ctx.settings, vacation, sick)


def _summary_week(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    raw = match.group(1)
    span = parse_week(raw)
    if span is None:
        raise _ApiError(400, "invalid_week", "Erwartet YYYY-Www, zum Beispiel 2026-W01.")
    _check_year(int(raw[:4]))
    return ApiResponse(200, {"week": raw, **_summary(ctx, span)})


def _summary_month(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    raw = match.group(1)
    span = parse_month(raw)
    if span is None:
        raise _ApiError(400, "invalid_month", "Erwartet YYYY-MM, zum Beispiel 2026-01.")
    _check_year(span[0].year)
    return ApiResponse(200, {"month": raw, **_summary(ctx, span)})


def _categories(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    return ApiResponse(200, {"categories": category_names(ctx.settings)})


def _holidays(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    year = parse_year(match.group(1))
    if year is None:
        raise _ApiError(400, "invalid_year", "Erwartet YYYY, zum Beispiel 2026.")
    _check_year(year)
    return ApiResponse(200, holidays_for(ctx.settings, year))


def _locked(ctx: ApiContext) -> Any:
    return ctx.data_lock if ctx.data_lock is not None else contextlib.nullcontext()


def _refuse_while_closing(ctx: ApiContext) -> None:
    if ctx.closing():
        raise _ApiError(503, "shutting_down", "Die App wird gerade beendet.")


def _call_hook(hook: Callable[[], None], what: str) -> None:
    try:
        hook()
    except Exception:
        # Die Daten sind gespeichert; ein Fehler beim Neuzeichnen oder beim Anstoßen
        # des Kalender-Abgleichs darf daraus keine 500 machen (der Client würde den
        # Schreibzugriff wiederholen).
        _log.exception("Lokale API: %s nach dem Schreiben fehlgeschlagen", what)


def _notify(ctx: ApiContext) -> None:
    _call_hook(ctx.on_change, "on_change")


def _write_day(match: re.Match[str]) -> str:
    day_key = match.group(1)
    day = parse_date(day_key)
    if day is None:
        raise _ApiError(400, "invalid_date", "Erwartet YYYY-MM-DD.")
    check_date_range(day)
    return day_key


def _put_entry(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    day_key = _write_day(match)
    slots = parse_day_body(request.body)
    with _locked(ctx):
        _refuse_while_closing(ctx)
        check_day_writable(day_key, conflicts_store=ctx.conflicts_store,
                           vacation_store=ctx.vacation_store, for_save=True,
                           sick_store=ctx.sick_store)
        existing = ctx.storage.get(day_key)
        effective = effective_slots(slots, existing["slots"] if existing else [])
        changed = existing is None or existing["slots"] != effective
        warnings = warnings_for(ctx.settings, ctx.storage.get_all(), day_key, slots)
        if changed:
            ctx.storage.save(day_key, slots)
        stored = ctx.storage.get(day_key)
    if changed:
        _notify(ctx)
    return ApiResponse(200, {"date": day_key,
                             "slots": _wire_slots(stored["slots"] if stored else effective),
                             "changed": changed, "warnings": warnings})


def _delete_entry(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    day_key = _write_day(match)
    with _locked(ctx):
        _refuse_while_closing(ctx)
        check_day_writable(day_key, conflicts_store=ctx.conflicts_store,
                           vacation_store=ctx.vacation_store, for_save=False)
        if ctx.storage.get(day_key) is None:
            raise _ApiError(404, "not_found", "Für diesen Tag gibt es keinen Eintrag.")
        ctx.storage.delete(day_key)
    _notify(ctx)
    return ApiResponse(200, {"date": day_key, "deleted": True})


# --- Reservierungen (#239) ------------------------------------------------------

_RESERVATIONS_OFF = (
    "Reservierungen sind in der App ausgeschaltet. Einstellungen → Arbeitszeit → "
    "„Reservierungen verwenden“ einschalten und speichern, dann erneut versuchen.")


def _reservation_store(ctx: ApiContext, *, writing: bool) -> Any:
    """Lesen geht, sobald es den Store gibt; Schreiben nur mit eingeschalteten
    Reservierungen — sonst legte ein Skript Tage an, die in der App unsichtbar und
    nicht löschbar wären (`App._reservations_active`)."""
    store = ctx.reservation_store
    if store is None or (writing and not ctx.settings.get("reservations_enabled")):
        raise _ApiError(409, "reservations_disabled", _RESERVATIONS_OFF)
    return store


def _wire_reservation_slots(slots: Any) -> list[dict[str, Any]]:
    """Nur die fünf Felder der API (inkl. `pause`), nie `gcal_event_id`. Gespeicherte Slots sind
    Fremddaten (Kalender-Abgleich, Handbearbeitung): ohne Textzeiten entfällt der
    Slot, ein falscher Typ wird zum Leerwert."""
    out: list[dict[str, Any]] = []
    for slot in slots if isinstance(slots, list) else []:
        if not (isinstance(slot, dict) and isinstance(slot.get("start"), str)
                and isinstance(slot.get("end"), str)):
            continue
        category = slot.get("kategorie")
        reminder = slot.get("send_reminder_minutes")
        out.append({
            "start": slot["start"], "end": slot["end"],
            "kategorie": category if isinstance(category, str) else "",
            "pause": normalize_pause(slot.get("pause")),
            "send_reminder_minutes": (reminder if isinstance(reminder, int)
                                      and not isinstance(reminder, bool) else None),
        })
    return out


def _reservations(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    start, end = _query_range(request.query)
    store = _reservation_store(ctx, writing=False)
    found: dict[str, Any] = {}
    for day_key, entry in store.get_all().items():
        day = parse_date(day_key)
        if day is None or not _in_range(day, start, end):
            continue
        slots = _wire_reservation_slots(entry.get("slots"))
        if slots:
            found[day_key] = {"slots": slots}
    return ApiResponse(200, {"reservations": dict(sorted(found.items()))})


def _reservation(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    day_key = match.group(1)
    if parse_date(day_key) is None:
        raise _ApiError(400, "invalid_date", "Erwartet YYYY-MM-DD.")
    entry = _reservation_store(ctx, writing=False).get(day_key)
    slots = _wire_reservation_slots(entry["slots"]) if entry else []
    if not slots:
        raise _ApiError(404, "not_found", "Für diesen Tag gibt es keine Reservierung.")
    return ApiResponse(200, {"date": day_key, "slots": slots})


def _notify_reservations(ctx: ApiContext) -> None:
    """Neuzeichnen und Kalender-Abgleich, beide nach dem Lock. Die UI stößt nach
    jedem Speichern oder Löschen denselben Abgleich an — die API ist kein Sonderweg."""
    _notify(ctx)
    _call_hook(ctx.on_reservations_change, "Kalender-Abgleich")


def _carry_reminder(slots: list[dict[str, Any]], existing: dict[str, Any] | None) -> None:
    """Nennt der Body `send_reminder_minutes` nirgends, bleibt die Markierung des
    Nutzers: positionsweise vom bisherigen Stand, wie der Store es mit `gcal_event_id`
    hält."""
    old = _wire_reservation_slots(existing["slots"]) if existing else []
    for index, slot in enumerate(slots):
        if index < len(old):
            slot["send_reminder_minutes"] = old[index]["send_reminder_minutes"]


def _put_reservation(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    store = _reservation_store(ctx, writing=True)
    day_key = _write_day(match)
    check_reservation_day(datetime.date.fromisoformat(day_key), ctx.today())
    slots, reminder_given = parse_reservation_body(request.body)
    with _locked(ctx):
        _refuse_while_closing(ctx)
        _check_no_vacation(ctx, day_key)
        existing = store.get(day_key)
        if not reminder_given:
            _carry_reminder(slots, existing)
        # Ohne `pause` im Body erbt der Slot die des bisherigen — vor dem Vergleich,
        # damit ein unveränderter Body keine Änderung ist.
        slots = inherit_pause(existing["slots"] if existing else [], slots)
        existing_slots = _wire_reservation_slots(existing["slots"]) if existing else None
        changed = existing_slots != slots
        if changed:
            store.save(day_key, slots)
        stored = store.get(day_key)
    if changed:
        _notify_reservations(ctx)
    return ApiResponse(200, {"date": day_key,
                             "slots": _wire_reservation_slots(stored["slots"]) if stored else slots,
                             "changed": changed})


def _check_no_vacation(ctx: ApiContext, day_key: str) -> None:
    """Urlaub und Arbeitszeit schließen sich aus; der Tages-Dialog öffnet an einem
    Urlaubstag gar nicht, also auch keine Reservierung. 0-Minuten-Tage einer Periode
    sind kein Urlaubstag."""
    if ctx.vacation_store is None:
        return
    period = ctx.vacation_store.period_for_date(day_key)
    if period is not None and period.get("days", {}).get(day_key, 0):
        raise _ApiError(409, "vacation_day",
                        f"Für diesen Tag ist Urlaub eingetragen („{period.get('name', '')}“). "
                        "An einem Urlaubstag lässt sich nichts reservieren; den Urlaub "
                        "zuerst in der App löschen.")


def _delete_reservation(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    store = _reservation_store(ctx, writing=True)
    day_key = _write_day(match)
    with _locked(ctx):
        _refuse_while_closing(ctx)
        if store.get(day_key) is None:
            raise _ApiError(404, "not_found", "Für diesen Tag gibt es keine Reservierung.")
        store.delete(day_key)
    _notify_reservations(ctx)
    return ApiResponse(200, {"date": day_key, "deleted": True})


# --- Urlaub (#239) --------------------------------------------------------------

_NO_STATE_WARNING = {
    "code": "no_state",
    "message": ("Es ist kein Bundesland eingestellt: Feiertage sind nicht berücksichtigt, "
                "ein Weihnachtsurlaub trägt für den 25./26.12. volle Stunden. Das Bundesland "
                "in der App setzen und den Urlaub neu anlegen."),
}
_NO_STATE_SICK_WARNING = {
    "code": "no_state",
    "message": ("Es ist kein Bundesland eingestellt: Feiertage sind nicht berücksichtigt. "
                "Um nach dem Setzen des Bundeslands neu zu rechnen, die Krankheit löschen "
                "und neu eintragen."),
}
_MAX_LISTED_DAYS = 10


def _vacation_store(ctx: ApiContext) -> Any:
    if ctx.vacation_store is None:
        raise _ApiError(409, "vacations_unavailable", "Urlaub ist in dieser App nicht verfügbar.")
    return ctx.vacation_store


def _wire_vacation(period: Mapping[str, Any]) -> dict[str, Any] | None:
    """Die API-Form einer Periode (Minuten, nie die Kalender-ID) — oder None für
    einen Record, dem Name, Zeitraum oder Tage fehlen (gespeicherte Perioden sind
    Fremddaten)."""
    days = period.get("days")
    if not (isinstance(period.get("id"), str) and isinstance(period.get("from"), str)
            and isinstance(period.get("to"), str) and isinstance(days, dict)):
        return None
    clean = {day: minutes for day, minutes in days.items()
             if isinstance(day, str) and isinstance(minutes, int) and not isinstance(minutes, bool)}
    name = period.get("name")
    return {"id": period["id"], "name": name if isinstance(name, str) else "",
            "from": period["from"], "to": period["to"], "days": dict(sorted(clean.items())),
            "total_minutes": sum(clean.values())}


def _vacations(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    start, end = _query_range(request.query)
    store = _vacation_store(ctx)
    found = []
    for period_id, period in store.get_all().items():
        wire = _wire_vacation({**period, "id": period_id})
        if wire is None:
            continue
        # Überlappung statt „liegt ganz drin“: ein Urlaub über den Monatswechsel
        # gehört in beide Monate.
        if (end is not None and wire["from"] > end.isoformat()) or (
                start is not None and wire["to"] < start.isoformat()):
            continue
        found.append(wire)
    found.sort(key=lambda item: (item["from"], item["id"]))
    return ApiResponse(200, {"vacations": found})


def _vacation(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    period_id = match.group(1)
    period = _vacation_store(ctx).get(period_id)
    wire = _wire_vacation({**period, "id": period_id}) if period else None
    if wire is None:
        raise _ApiError(404, "not_found", "Diesen Urlaub gibt es nicht.")
    return ApiResponse(200, wire)


def _listed(days: list[str]) -> str:
    """Die ersten Tage als Liste, der Rest als Zahl."""
    shown = ", ".join(days[:_MAX_LISTED_DAYS])
    rest = len(days) - _MAX_LISTED_DAYS
    return f"{shown} … und {rest} weitere" if rest > 0 else shown


def _blocked_message(blocked: list[str]) -> str:
    return ("An diesen Tagen ist bereits Arbeitszeit oder eine Reservierung erfasst: "
            f"{_listed(blocked)}. Urlaub und Arbeitszeit schließen sich am selben Tag aus; "
            "zuerst die Einträge löschen oder einen anderen Zeitraum wählen.")


def _sick_blocked_message(blocked: list[str]) -> str:
    # Reservierungen sperren Krankheit nie, sie werden nur beim Vorbelegen gelesen.
    return (f"An diesen Tagen ist bereits Arbeitszeit erfasst: {_listed(blocked)}. "
            "Krankheit und Arbeitszeit schließen sich am selben Tag aus; zuerst die "
            "Einträge löschen oder einen anderen Zeitraum wählen.")


def _sick_vacation_message(days: list[str]) -> str:
    return (f"An diesen Tagen bist du krank gemeldet: {_listed(days)}. Krankheit und Urlaub "
            "schließen sich am selben Tag aus; zuerst die Krankheit in der App löschen "
            "oder einen anderen Zeitraum wählen.")


def _notify_vacations(ctx: ApiContext) -> None:
    _notify(ctx)
    _call_hook(ctx.on_vacations_change, "Kalender-Abgleich")


def _post_vacation(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    store = _vacation_store(ctx)
    parsed = parse_vacation_body(request.body)
    state = ctx.settings.get("state") or ""
    plan = plan_vacation_save(parsed.name, parsed.date_from, parsed.date_to, parsed.mode,
                              parsed.value, parsed.overrides, state)
    if plan["error"]:
        raise _ApiError(422, "invalid_vacation", plan["error"])
    with _locked(ctx):
        _refuse_while_closing(ctx)
        reservations = (ctx.reservation_store.get_all()
                        if reservations_active(ctx.reservation_store, ctx.settings) else None)
        blocked = blocking_days(plan["days"], ctx.storage.get_all(), reservations, ctx.settings)
        if blocked:
            raise _ApiError(409, "work_on_vacation_days", _blocked_message(blocked))
        if ctx.sick_store is not None:
            sick_hits = vacation_sick_conflicts(plan["days"], ctx.sick_store.day_minutes())
            if sick_hits:
                raise _ApiError(409, "sick_on_vacation_days", _sick_vacation_message(sick_hits))
        # Lebende 0-Minuten-Krankheitstage sperren nicht, nehmen dem Urlaub dort
        # aber die Stunden.
        sick_now = ctx.sick_store.day_minutes() if ctx.sick_store is not None else {}
        on_sick = any(minutes > 0 and sick_now.get(day) == 0
                      for day, minutes in plan["days"].items())
        try:
            period_id = store.save(None, parsed.name, parsed.date_from, parsed.date_to,
                                   plan["days"])
        except ValueError as exc:
            raise _ApiError(409, "vacation_overlap", str(exc)) from None
        saved = store.get(period_id)
    _notify_vacations(ctx)
    wire = _wire_vacation({**(saved or {}), "id": period_id}) or {"id": period_id}
    warnings = [] if state else [dict(_NO_STATE_WARNING)]
    if on_sick:
        warnings.append({"code": "vacation_on_sick_day",
                         "message": ("An Tagen, an denen Krankheit ohne Stunden eingetragen ist, "
                                     "zählt der Tag als Krankheit und trägt keine Urlaubsstunden.")})
    return ApiResponse(201, {**wire, "warnings": warnings})


def _delete_vacation(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    store = _vacation_store(ctx)
    period_id = match.group(1)
    with _locked(ctx):
        _refuse_while_closing(ctx)
        period = store.get(period_id)
        if period is None:
            raise _ApiError(404, "not_found", "Diesen Urlaub gibt es nicht.")
        # Wie die UI: ein Abgleich ist nur nötig, wenn draußen ein Event hing.
        had_event = bool(period.get("gcal_event_id"))
        store.delete(period_id)
    if had_event:
        _notify_vacations(ctx)
    else:
        _notify(ctx)
    return ApiResponse(200, {"id": period_id, "deleted": True})


# --- Krankheit ------------------------------------------------------------------

def _sick_store(ctx: ApiContext) -> Any:
    if ctx.sick_store is None:
        raise _ApiError(409, "sick_unavailable", "Krankheit ist in dieser App nicht verfügbar.")
    return ctx.sick_store


def _wire_sick(block: Any) -> dict[str, Any]:
    return {"from": block.date_from, "to": block.date_to, "days": dict(block.days),
            "total_minutes": block.total_minutes}


def _sick(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    start, end = _query_range(request.query)
    store = _sick_store(ctx)
    found = [_wire_sick(block) for block in store.blocks()
             if not ((end is not None and block.date_from > end.isoformat())
                     or (start is not None and block.date_to < start.isoformat()))]
    return ApiResponse(200, {"sick": found})


def _post_sick(request: ApiRequest, ctx: ApiContext, _match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    store = _sick_store(ctx)
    parsed = parse_sick_body(request.body)
    state = ctx.settings.get("state") or ""
    with _locked(ctx):
        _refuse_while_closing(ctx)
        reservations = (ctx.reservation_store.get_all()
                        if reservations_active(ctx.reservation_store, ctx.settings) else None)
        vacation_days = ctx.vacation_store.day_minutes() if ctx.vacation_store is not None else {}
        sick_days = store.day_minutes()
        entries = ctx.storage.get_all()
        basis = normalize_basis(parsed.basis or ctx.settings.get("sick_hours_basis"))
        filled = prefill(parsed.date_from, parsed.date_to, basis=basis, entries=entries,
                         reservations=reservations, vacation_days=vacation_days,
                         sick_days=sick_days, settings=ctx.settings, today=ctx.today())
        overrides = {**stored_overrides(parsed.date_from, parsed.date_to, sick_days),
                     **parsed.overrides}
        plan = plan_sick_save(parsed.date_from, parsed.date_to, filled.days, overrides)
        if plan["error"]:
            raise _ApiError(422, "invalid_sick", plan["error"])
        blocked = work_blocking_days(plan["days"], entries)
        if blocked:
            raise _ApiError(409, "work_on_sick_days", _sick_blocked_message(blocked))
        store.save_range(plan["days"])
        changed = store.day_minutes() != sick_days
        block = store.block_for(parsed.date_from)
        on_vacation = touches_vacation(plan["days"], vacation_days)
    if changed:
        _notify(ctx)
    wire = _wire_sick(block) if block is not None else {
        "from": parsed.date_from, "to": parsed.date_to, "days": plan["days"],
        "total_minutes": sum(plan["days"].values())}
    warnings = [] if state else [dict(_NO_STATE_SICK_WARNING)]
    if on_vacation:
        warnings.append({"code": "sick_on_vacation", "message": HINT_SICK_ON_VACATION})
    for hint in filled.hints:
        if hint == HINT_AVERAGE_FALLBACK:
            warnings.append({"code": "average_fallback", "message": hint})
    return ApiResponse(201, {**wire, "changed": changed, "basis_used": filled.basis_used,
                             "warnings": warnings})


def _delete_sick(request: ApiRequest, ctx: ApiContext, match: re.Match[str]) -> ApiResponse:
    _only_params(request.query, frozenset())
    store = _sick_store(ctx)
    day_key = _write_day(match)
    with _locked(ctx):
        _refuse_while_closing(ctx)
        block = store.block_for(day_key)
        if block is None:
            raise _ApiError(404, "not_found", "Für diesen Tag ist keine Krankheit eingetragen.")
        store.delete_days(list(block.days))
    _notify(ctx)
    return ApiResponse(200, {"from": block.date_from, "to": block.date_to, "deleted": True})


@dataclass(frozen=True)
class Route:
    method: str
    pattern: re.Pattern[str]
    handler: Callable[[ApiRequest, ApiContext, re.Match[str]], ApiResponse]
    scope: str


ROUTES: tuple[Route, ...] = (
    Route("GET", re.compile(r"/v1/status"), _status, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/entries"), _entries, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/entries/([^/]+)"), _entry, SCOPE_LOCAL),
    Route("PUT", re.compile(r"/v1/entries/([^/]+)"), _put_entry, SCOPE_LOCAL),
    Route("DELETE", re.compile(r"/v1/entries/([^/]+)"), _delete_entry, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/reservations"), _reservations, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/reservations/([^/]+)"), _reservation, SCOPE_LOCAL),
    Route("PUT", re.compile(r"/v1/reservations/([^/]+)"), _put_reservation, SCOPE_LOCAL),
    Route("DELETE", re.compile(r"/v1/reservations/([^/]+)"), _delete_reservation, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/vacations"), _vacations, SCOPE_LOCAL),
    Route("POST", re.compile(r"/v1/vacations"), _post_vacation, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/vacations/([^/]+)"), _vacation, SCOPE_LOCAL),
    Route("DELETE", re.compile(r"/v1/vacations/([^/]+)"), _delete_vacation, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/sick"), _sick, SCOPE_LOCAL),
    Route("POST", re.compile(r"/v1/sick"), _post_sick, SCOPE_LOCAL),
    Route("DELETE", re.compile(r"/v1/sick/([^/]+)"), _delete_sick, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/summary/week/([^/]+)"), _summary_week, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/summary/month/([^/]+)"), _summary_month, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/categories"), _categories, SCOPE_LOCAL),
    Route("GET", re.compile(r"/v1/holidays/([^/]+)"), _holidays, SCOPE_LOCAL),
)


def methods_for_path(path: str) -> frozenset[str]:
    """Die Methoden, die ROUTES für genau diesen Pfad kennen (leer = unbekannter Pfad)."""
    return frozenset(route.method for route in ROUTES if route.pattern.fullmatch(path))


def routed_methods() -> frozenset[str]:
    """Die Methoden, die irgendeine Route kennt (für `Allow` bei einem 405, das
    `authorize` vor dem Routing ausspricht)."""
    return frozenset(route.method for route in ROUTES)


def handle(request: ApiRequest, ctx: ApiContext, principal: Principal) -> ApiResponse:
    allowed: set[str] = set()
    chosen: tuple[Route, re.Match[str]] | None = None
    for route in ROUTES:
        match = route.pattern.fullmatch(request.path)
        if match is None:
            continue
        allowed.add(route.method)
        if route.method == request.method and chosen is None:
            chosen = (route, match)
    if chosen is None:
        if allowed:
            return error_response(405, "method_not_allowed", "Methode nicht erlaubt.",
                                  {"Allow": ", ".join(sorted(allowed))})
        return error_response(404, "not_found", "Unbekannter Pfad.")
    route, match = chosen
    denied = require_scope(principal, route.scope)
    if not denied.ok:
        return error_response(denied.status, denied.code, "Dem Token fehlt die Berechtigung.")
    try:
        return route.handler(request, ctx, match)
    except (_ApiError, WriteError) as exc:
        return error_response(exc.status, exc.code, exc.message)
