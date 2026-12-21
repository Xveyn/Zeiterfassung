# pyright: reportOptionalMemberAccess=true
"""Prüfung und Umrechnung des Formularstands je Einstellungs-Tab (#132).

Der Inhalt des früheren `dialog.save_settings`, aufgeteilt auf die Tabs,
die ihn tragen. Jeder Tab liefert seinen **rohen** Formularstand
(`FieldSet.values()` — Text aus Entries/Comboboxen, Bools aus Häkchen);
hier wird er geprüft (`validate_*` → `(Titel, Meldung)` oder `None`) und in
Settings-Werte umgerechnet (`*_updates` → Dict für `Settings.apply_updates`).

Tk-frei und getestet. Die Umrechnung ist so tolerant wie vorher: was
das frühere `save_settings` still auf einen Fallback setzte, tut es hier auch.
"""

import datetime
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

from src.changelog import release_notes_for_display
from src.updater import cached_changelog, read_update_cache, resolve_check_result
from src.default_times import MODE_GENERAL, mode_code, spread
from src.devices import sanitize_device_name
from src.box_relay import BOX_IDLE_DAYS
from src.api_service import (
    DEFAULT_PORT, MAX_PORT, MIN_PORT, REASON_INVALID_PORT, REASON_PORT_IN_USE,
    REASON_TOKEN_UNAVAILABLE, STATE_ERROR, STATE_RUNNING, STATE_STARTING,
    ApiStatus, parse_port,
)
from src.holidays_de import code_for_state_label
from src.slot_order import mode_for_label
from src.mobile_service import (
    DEFAULT_PORT as MOBILE_DEFAULT_PORT, REASON_ADDRESS_GONE, REASON_NO_ADDRESS,
    REASON_INVALID_PORT as MOBILE_INVALID_PORT, REASON_PORT_IN_USE as MOBILE_PORT_IN_USE,
    STATE_ERROR as MOBILE_ERROR, STATE_RUNNING as MOBILE_RUNNING,
    STATE_STARTING as MOBILE_STARTING, MobileStatus,
)
from src.mobile_pairing import pair_count
from src.mobile_sync import WINDOW_CAP_CHOICES, window_cap
from src.mobile_store import MobileStoreReadOnly
from src.netinfo import is_lan_address
from src.send_reminder import shift_for_label
from src.settings import (
    WEEKDAY_KEYS, clamp_ui_scale, parse_hourly_rate, parse_reminder_minutes,
    resolve_calendar_id,
)
from src.time_utils import (
    DAYS_DE, format_iso_date, format_iso_datetime, validate_entry, validate_period,
)
from src.updater import frequency_for_label

_log = logging.getLogger(__name__)

WSL_KEYS = (
    "werkstudent_limit_enabled", "werkstudent_limit_start",
    "werkstudent_limit_end", "werkstudent_limit_max_hours",
)


def date_iso(day: str, month: str, year: str) -> str | None:
    """ISO-Datum aus den drei Combobox-Werten, `None` bei Unsinn/31.02."""
    try:
        return datetime.date(int(year), int(month), int(day)).isoformat()
    except (TypeError, ValueError):
        return None


def _wsl_date(raw: Mapping[str, Any], which: str) -> str | None:
    prefix = f"werkstudent_limit_{which}"
    return date_iso(raw[f"{prefix}.day"], raw[f"{prefix}.month"],
                    raw[f"{prefix}.year"])


def validate_work(raw: Mapping[str, Any]) -> tuple[str, str] | None:
    if mode_code(raw["default_times_mode"]) == MODE_GENERAL:
        ok, msg = validate_entry(raw["default_start_all"], raw["default_end_all"])
        if not ok:
            return "Standard-Arbeitszeit ungültig", msg
    else:
        for key, label in zip(WEEKDAY_KEYS, DAYS_DE, strict=True):
            ok, msg = validate_entry(raw[f"default_start_{key}"],
                                     raw[f"default_end_{key}"])
            if not ok:
                return "Standard-Arbeitszeit ungültig", f"{label}: {msg}"
    # Der Zeitraum zählt nur, wenn das Limit an ist — wie bisher.
    if raw["werkstudent_limit_enabled"]:
        start, end = _wsl_date(raw, "start"), _wsl_date(raw, "end")
        if start is None or end is None:
            return ("Werkstudenten-Limit-Zeitraum ungültig",
                    "Bitte ein gültiges Datum wählen.")
        ok, msg = validate_period(start, end)
        if not ok:
            return "Werkstudenten-Limit-Zeitraum ungültig", msg
    return None


def work_updates(raw: Mapping[str, Any],
                 old: Mapping[str, Any]) -> dict[str, Any]:
    """Settings-Werte des Arbeitszeit-Tabs. `old` trägt die bisherigen
    `WSL_KEYS`-Werte: ein nicht lesbares Wochenlimit oder Datum behält den
    gespeicherten Wert, statt zu werfen."""
    try:
        max_hours = float(raw["werkstudent_limit_max_hours"])
    except (TypeError, ValueError):
        max_hours = old["werkstudent_limit_max_hours"]
    updates: dict[str, Any] = {
        "default_pause": int(raw["default_pause"]),
        "pause_warning_enabled": bool(raw["pause_warning_enabled"]),
        "reservations_enabled": bool(raw["reservations_enabled"]),
        "hourly_rate": parse_hourly_rate(raw["hourly_rate"]),
        "werkstudent_limit_enabled": bool(raw["werkstudent_limit_enabled"]),
        "werkstudent_limit_start": (_wsl_date(raw, "start")
                                    or old["werkstudent_limit_start"]),
        "werkstudent_limit_end": (_wsl_date(raw, "end")
                                  or old["werkstudent_limit_end"]),
        "werkstudent_limit_max_hours": max_hours,
        "workweek_only": bool(raw["workweek_only"]),
        "slot_order_mode": mode_for_label(raw["slot_order_mode"]),
        "state": code_for_state_label(raw["state"]),
        "show_weekend": bool(raw["show_weekend"]),
    }
    mode = mode_code(raw["default_times_mode"])
    updates["default_times_mode"] = mode
    if mode == MODE_GENERAL:
        # Ein Paar für alle sieben Tage — auch für die bei „Nur Werktage"
        # ausgeblendeten, damit kein Tag einen alten Wert behält.
        updates.update(spread(raw["default_start_all"], raw["default_end_all"]))
    else:
        # Alle sieben Tage, auch Sa/So bei „Nur Werktage": die Werte bleiben
        # so erhalten und sind sofort wieder da, wenn der Modus zurückgenommen
        # wird.
        for key in WEEKDAY_KEYS:
            updates[f"default_start_{key}"] = raw[f"default_start_{key}"]
            updates[f"default_end_{key}"] = raw[f"default_end_{key}"]
    return updates


def wsl_snapshot(values: Mapping[str, Any]) -> dict[str, Any]:
    """Die Form, die `weekly_limit.period_scan_needed` vergleicht — aus
    Settings-Werten oder aus `work_updates`."""
    return {
        "enabled": values["werkstudent_limit_enabled"],
        "start": values["werkstudent_limit_start"],
        "end": values["werkstudent_limit_end"],
        "max_hours": values["werkstudent_limit_max_hours"],
    }


# ---- Versand -------------------------------------------------------------

MAIL_KEYS = ("recipient", "name", "mail_subject", "mail_greeting",
             "mail_content", "mail_closing")
SENDING_KEYS = MAIL_KEYS + ("send_period_from_last_reminder",
                            "send_period_anchor_monthly")


def sending_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    updates: dict[str, Any] = {key: raw[key] for key in MAIL_KEYS}
    updates["send_period_from_last_reminder"] = bool(
        raw["send_period_from_last_reminder"])
    updates["send_period_anchor_monthly"] = bool(raw["send_period_anchor_monthly"])
    return updates


# ---- Google --------------------------------------------------------------

def google_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    # Am Rand saniert (Länge, Steuerzeichen): der Name reist über die
    # Sync-Registry zu anderen Geräten und landet dort in einem Label.
    return {"device_name": sanitize_device_name(raw["device_name"])}


def calendar_update(cal_map: Mapping[str, str], selected: str,
                    stored_id: str | None, gcal_enabled: bool) -> str | None:
    """Neue Kalender-ID, falls sie sich ändert, sonst `None`.

    Nur mit geladener Liste (`cal_map` gefüllt): davor steht in der Combobox
    die gespeicherte ID statt eines Klarnamens, und ein vorschnelles
    Speichern schriebe über `resolve_calendar_id` "primary" fest."""
    if not gcal_enabled or not cal_map:
        return None
    new_id = resolve_calendar_id(dict(cal_map), selected, stored_id or "")
    return new_id if new_id != stored_id else None


# ---- Erinnerungen --------------------------------------------------------

REMINDER_KEYS = (
    "reminders_enabled", "reminder_minutes_before",
    "send_reminder_enabled", "send_reminder_day", "send_reminder_time",
    "send_reminder_weekend_shift", "send_reminder_shift_holidays",
    "send_reminder_reservations_enabled", "send_reminder_default_minutes",
    "mobile_push_enabled", "mobile_push_reservation", "mobile_push_send",
    "mobile_push_suppress_toast",
)


def shift_moves(label: str) -> bool:
    """Verschiebt die gewählte Wochenend-Regel den Termin überhaupt? Nur
    dann hat „auch Feiertage" eine Wirkung (und ist bedienbar)."""
    return shift_for_label(label) != "none"


def validate_reminders(raw: Mapping[str, Any]) -> tuple[str, str] | None:
    if parse_reminder_minutes(raw["reminder_minutes_before"]) is None:
        return ("Erinnerungszeit ungültig",
                "Bitte eine ganze Zahl zwischen 0 und 120 Minuten angeben.")
    return None


def reminders_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Settings-Werte des Erinnerungen-Tabs. Setzt `validate_reminders`
    voraus. Ausgegraute Optionen werden mitgeschrieben — ihr Wert bleibt
    erhalten, bis der Schalter wieder an ist."""
    minutes = parse_reminder_minutes(raw["reminder_minutes_before"])
    if minutes is None:
        raise ValueError("reminders_updates ohne vorheriges validate_reminders")
    return {
        "reminders_enabled": bool(raw["reminders_enabled"]),
        "reminder_minutes_before": minutes,
        "send_reminder_enabled": bool(raw["send_reminder_enabled"]),
        "send_reminder_day": int(raw["send_reminder_day"]),
        "send_reminder_time": raw["send_reminder_time"],
        "send_reminder_weekend_shift": shift_for_label(
            raw["send_reminder_weekend_shift"]),
        "send_reminder_shift_holidays": bool(raw["send_reminder_shift_holidays"]),
        "send_reminder_reservations_enabled": bool(
            raw["send_reminder_reservations_enabled"]),
        "send_reminder_default_minutes": int(raw["send_reminder_default_minutes"]),
        "mobile_push_enabled": bool(raw["mobile_push_enabled"]),
        "mobile_push_reservation": bool(raw["mobile_push_reservation"]),
        "mobile_push_send": bool(raw["mobile_push_send"]),
        "mobile_push_suppress_toast": bool(raw["mobile_push_suppress_toast"]),
    }


def phone_hint(device_count: int) -> str:
    """Die Zeile unter dem Handy-Schalter im Reiter „Erinnerungen“ (#331): wie viele Handys
    gekoppelt sind und wo die Erlaubnis für Benachrichtigungen erteilt wird. Die gilt je Gerät
    und Browser und lässt sich vom Desktop aus nicht setzen."""
    where = "Benachrichtigungen erlaubt man in der Handy-App (Einstellungen → Benachrichtigungen)."
    if device_count <= 0:
        return f"Noch kein Handy gekoppelt (Reiter „Mobil“). {where}"
    noun = "Handy" if device_count == 1 else "Handys"
    return f"{device_count} {noun} gekoppelt. {where}"


# ---- App -----------------------------------------------------------------

def slider_percent(value: float) -> int:
    """Skalierungs-Regler auf 5er-Schritte (ttk.Scale kennt kein
    `resolution`)."""
    return round(value / 5) * 5


def app_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Settings-Werte des App-Tabs."""
    return {
        "autostart": bool(raw["autostart"]),
        "always_on_top": bool(raw["always_on_top"]),
        "minimize_to_tray": bool(raw["minimize_to_tray"]),
        "ui_scale": clamp_ui_scale(slider_percent(float(raw["ui_scale"])) / 100),
        "auto_scale_restart": bool(raw.get("auto_scale_restart", False)),
    }


# Ziele von „Über Zeiterfassung“. Die Seite „Über die App“ der Handy-App verweist auf
# dieselben (`PROJECT_LINKS` in `pwa/settings-overview.js`); ein Test hält beide und
# `updater.REPO` zusammen.
PROJECT_URL = "https://github.com/Xveyn/Zeiterfassung"
ISSUES_URL = f"{PROJECT_URL}/issues"
CONTRIBUTING_URL = f"{PROJECT_URL}/blob/master/CONTRIBUTING.md"


# ---- Updates -------------------------------------------------------------

def update_tab_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    updates: dict[str, Any] = {
        "update_check_frequency": frequency_for_label(raw["update_check_frequency"]),
        "prerelease_updates_enabled": bool(raw["prerelease_updates_enabled"]),
    }
    # Fehlt, wo die Plattform kein Selbst-Update kann (der Tab baut den
    # Schalter dann gar nicht) — der gespeicherte Wert bleibt unangetastet.
    if "auto_update_enabled" in raw:
        updates["auto_update_enabled"] = bool(raw["auto_update_enabled"])
    return updates


def last_check_text(last_check: str | None) -> str:
    """Anzeige der letzten erfolgreichen Update-Prüfung (`last_update_check_at`,
    nur ein Datum): „TT.MM.JJJJ" bzw. „noch nie"."""
    return format_iso_date(last_check, fallback="noch nie")


# Symbol je Statusart. Bewusst nur Zeichen aus Pfeile/Dingbats/Verschiedene
# Symbole (U+2190–27BF): Segoe UI Symbol, DejaVu Sans und die macOS-
# Fallbackfonts haben sie; das Symbol trägt die Aussage auch ohne Farbe.
UPDATE_STATUS_SYMBOLS = {
    "current": "✓",
    "ready": "✓",
    "available": "↑",
    "failed": "⚠",
}


def update_status_kind(release: Any, show_download: bool) -> str:
    """Art des Prüfergebnisses für die Statuszeile: `failed` (kein Release),
    `available` (neuere Version) oder `current`."""
    if release is None:
        return "failed"
    return "available" if show_download else "current"


def update_status_text(kind: str, text: str) -> str:
    """Statustext mit Symbol; neutrale Texte (`muted`: Prüfe…, Fortschritt)
    bleiben ohne."""
    symbol = UPDATE_STATUS_SYMBOLS.get(kind)
    return f"{symbol} {text}" if symbol else text


@dataclass(frozen=True)
class ButtonView:
    primary: bool    # Hauptaktion (rot) oder Nebenaktion
    enabled: bool    # sonst gedämpft


def update_button_views(*, available: bool, checking: bool, updating: bool,
                        download_busy: bool) -> tuple[ButtonView, ButtonView]:
    """Rolle und Zustand von (Prüfen-, Installieren-/Download-)Knopf.

    Die Hauptaktion folgt dem Zustand: ist ein Update da, ist es das
    Installieren, sonst das Prüfen. Gedämpft ist der Prüfen-Knopf während
    eines Checks oder Updates, der andere während Update oder stillem
    Download. (Die Knöpfe sperren nur optisch — die Callbacks tragen ihre
    eigenen Guards.)"""
    check = ButtonView(primary=not available,
                       enabled=not (checking or updating))
    install = ButtonView(primary=available,
                         enabled=not (updating or download_busy))
    return check, install


def last_check_line(last_check: str | None) -> str:
    """Metazeile unter den Knöpfen: „Zuletzt geprüft: 05.11.2026"."""
    return f"Zuletzt geprüft: {last_check_text(last_check)}"


CHANGELOG_DEFAULT_HEADING = "Changelog:"

# Höhe der Changelog-Box in Zeilen: folgt dem Inhalt, aber nie kürzer als
# MIN (eine fast leere Box wirkt kaputt) und nie höher als MAX (darüber
# scrollt sie).
CHANGELOG_MIN_LINES = 4
CHANGELOG_MAX_LINES = 12


def changelog_heading(result: Mapping[str, Any]) -> str:
    """Überschrift der Changelog-Box: sagt, zu welcher Version der Text
    gehört. Pre-Releases tragen generierte Notes und behaupten deshalb keinen
    „Changelog"."""
    if result["changelog_notes"] is not None:
        return "Enthaltene Änderungen:"
    release = result.get("latest_release")
    if release is not None and result["changelog_version"]:
        return f"Neu in {release.release_id}:"
    if result["changelog_version"]:
        return f"Änderungen in {result['changelog_version']}:"
    return CHANGELOG_DEFAULT_HEADING


def changelog_box_lines(content_lines: int) -> int:
    """Sichtbare Zeilen der Changelog-Box zu `content_lines` Anzeigezeilen."""
    return max(CHANGELOG_MIN_LINES, min(CHANGELOG_MAX_LINES, content_lines))


def changelog_expected(result: Mapping[str, Any]) -> bool:
    """Ob zu einem Prüfergebnis (`updater.resolve_check_result`) überhaupt ein
    Changelog angezeigt werden kann. Nach einem gescheiterten Abruf gibt es
    weder eine Version zum Nachladen noch Release-Notes — die Box bliebe leer
    und wird dann ausgeblendet."""
    return bool(result["changelog_version"] or result["changelog_notes"])


CHANGELOG_UNAVAILABLE = "Changelog konnte nicht geladen werden."


@dataclass(frozen=True)
class UpdatesView:
    """Was der Updates-Tab zeigt (#579). Zwei gleiche Modelle heißen: nichts
    neu zeichnen — so bleibt der Tab bei unveränderter Antwort still."""
    status_text: str
    status_kind: str           # current | available | failed
    heading: str
    changelog: str | None      # None: Box ausgeblendet
    show_download: bool
    latest_release: Any        # Release für „Update installieren" oder None


def updates_view(release: Any, result: Mapping[str, Any],
                 changelog_text: str | None) -> UpdatesView:
    """Modell zu einem Prüfergebnis (`updater.resolve_check_result` über
    `release`). `changelog_text` ist der Abschnitt aus CHANGELOG.md für
    `result["changelog_version"]` (geladen oder zwischengespeichert), None,
    wenn er nicht zu bekommen war. Pre-Releases zeigen ihre Notes."""
    if not changelog_expected(result):
        changelog = None
    elif result["changelog_notes"] is not None:
        changelog = release_notes_for_display(result["changelog_notes"])
    else:
        changelog = changelog_text or CHANGELOG_UNAVAILABLE
    return UpdatesView(
        status_text=result["status_text"],
        status_kind=update_status_kind(release, result["show_download"]),
        heading=changelog_heading(result),
        changelog=changelog,
        show_download=bool(result["show_download"]),
        latest_release=result["latest_release"],
    )


def cached_updates_view(raw: Any, include_prereleases: bool,
                        installed_id: str) -> UpdatesView | None:
    """Anzeige aus dem gespeicherten Stand (`updater.read_update_cache`): nur
    bei passendem Kanal, und nicht, wenn der gebrauchte Changelog fehlt — dann
    stünde „konnte nicht geladen werden“ da, obwohl nichts geladen wurde. Der
    Status wird aus Release und installierter Version neu berechnet."""
    cache = read_update_cache(raw, include_prereleases)
    if cache is None:
        return None
    result = resolve_check_result(installed_id, cache.release)
    version = result["changelog_version"]
    text = cached_changelog(raw, version) if version else None
    if version and text is None:
        return None
    return updates_view(cache.release, result, text)


@dataclass(frozen=True)
class RenderChanges:
    """Was der Tab beim Zeigen einer Ansicht anfassen muss (`render_changes`)."""
    status: bool                # Statuszeile neu setzen
    box: str | None             # "show" | "hide" | None (unverändert)
    heading: bool               # Überschrift neu setzen
    text: bool                  # Changelog-Text neu setzen (und Höhe anpassen)
    download: str | None        # "pack" | "forget" | None (unverändert)


def render_changes(previous: UpdatesView | None, view: UpdatesView,
                   status_shown: tuple[str, str] | None,
                   download_shown: bool) -> RenderChanges:
    """Vergleicht `view` mit dem, was angezeigt wird: der zuletzt gezeigten
    Ansicht, der Statuszeile (die schreiben auch Auto- und Selbst-Update) und
    dem Installieren-Knopf. Eine gleiche Antwort fasst nichts an (#579)."""
    changelog_changed = previous is None or previous.changelog != view.changelog
    heading_changed = previous is None or previous.heading != view.heading
    box = None
    if view.changelog is None:
        if previous is None or previous.changelog is not None:
            box = "hide"
    elif previous is None or previous.changelog is None:
        box = "show"
    if view.show_download == download_shown:
        download = None
    else:
        download = "pack" if view.show_download else "forget"
    return RenderChanges(
        status=status_shown != (view.status_text, view.status_kind),
        box=box,
        heading=view.changelog is not None and heading_changed,
        text=view.changelog is not None and changelog_changed,
        download=download,
    )


def failed_view(previous: UpdatesView | None, status_text: str) -> UpdatesView:
    """Eine gescheiterte Prüfung warnt in der Statuszeile; Changelog und
    Installieren-Knopf behalten den letzten Stand (ein Netzausfall macht ein
    gefundenes Update nicht ungültig)."""
    if previous is None:
        return UpdatesView(status_text=status_text, status_kind="failed",
                           heading=CHANGELOG_DEFAULT_HEADING, changelog=None,
                           show_download=False, latest_release=None)
    return replace(previous, status_text=status_text, status_kind="failed")


# ---- API (#92) --------------------------------------------------------------

# Bereich, aus dem `single_instance` den Port je Installationsordner ableitet
# (20000–31999); `tests/test_tab_rules.py` hält ihn gegen Drift fest.
_SINGLE_INSTANCE_FROM = 20000
_SINGLE_INSTANCE_TO = 31999
# Ab hier vergeben Betriebssysteme kurzlebig Ports an andere Programme (Linux
# 32768+, Windows 49152+).
_EPHEMERAL_FROM = 32768

_API_ERRORS = {
    REASON_INVALID_PORT: "Ungültiger Port — die API ist aus.",
    REASON_PORT_IN_USE: ("Port {port} ist belegt. Einen anderen Port wählen oder das "
                         "andere Programm beenden."),
    REASON_TOKEN_UNAVAILABLE: ("Das Token ist nicht les- oder schreibbar "
                               "(Zugriffsrechte des Datenordners?)."),
}


def validate_api(raw: Mapping[str, Any]) -> tuple[str, str] | None:
    """Der Port muss gültig sein — auch bei ausgeschalteter API, damit ein
    kaputter Wert nicht erst beim späteren Einschalten auffällt."""
    if parse_port(raw["api_port"]) is None:
        return ("Ungültiger Port",
                f"Der Port muss eine Zahl zwischen {MIN_PORT} und {MAX_PORT} sein.")
    return None


def api_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Settings-Werte des API-Tabs. Tolerant wie die anderen Tabs: ein
    ungültiger Port fällt auf den Standard (`validate_api` fängt ihn vorher)."""
    return {
        "api_enabled": bool(raw["api_enabled"]),
        "api_port": parse_port(raw["api_port"]) or DEFAULT_PORT,
    }


def port_hint(raw_port: Any) -> str:
    """Hinweis zum eingegebenen Port, leer wenn es nichts zu sagen gibt."""
    port = parse_port(raw_port)
    if port is None:
        return ""
    if _SINGLE_INSTANCE_FROM <= port <= _SINGLE_INSTANCE_TO:
        return ("Dieser Bereich wird auch vom Mehrfachstart-Schutz der App genutzt "
                "(je Installationsordner ein Port). Bei einem Konflikt einen anderen "
                "Port wählen.")
    if port >= _EPHEMERAL_FROM:
        return (f"Ab {_EPHEMERAL_FROM} vergibt das Betriebssystem kurzlebig Ports an "
                "andere Programme; ist der Port beim Start belegt, bleibt die API aus.")
    return ""


def status_view(status: ApiStatus) -> tuple[str, str]:
    """(Text, Art) für die Statuszeile; Art ist `ok`, `muted` oder `error`."""
    if status.state == STATE_RUNNING:
        return f"Läuft auf 127.0.0.1:{status.port}", "ok"
    if status.state == STATE_STARTING:
        return "Startet …", "muted"
    if status.state == STATE_ERROR:
        text = _API_ERRORS.get(status.reason,
                               "Start fehlgeschlagen. Details im Protokoll.")
        return text.format(port=status.port), "error"
    return "Aus.", "muted"


def curl_example(raw_port: Any) -> str:
    """Beispielaufruf für die Hinweiszeile; mit Platzhalter statt echtem Token."""
    port = parse_port(raw_port) or DEFAULT_PORT
    return f'curl -H "Authorization: Bearer <Token>" http://127.0.0.1:{port}/v1/status'


# Kurzfassung der Routen für den API-Tab: (Methoden, Pfad, was dahinter liegt), je
# in einer eigenen Spalte, damit die Pfade untereinander stehen (#542). Die
# vollständige Tabelle samt Bodies steht in der README („Lokale HTTP-API“); Tests
# halten Pfade und Methoden gegen README und `api_routes.ROUTES`. Platzhalter sind
# deutsch: JJJJ-MM-TT, JJJJ-Www, …
API_ROUTES: tuple[tuple[str, str, str], ...] = (
    ("GET", "/v1/status", "Version, Gerätename"),
    ("GET PUT DELETE", "/v1/entries[/JJJJ-MM-TT]", "Ist-Zeiten"),
    ("GET PUT DELETE", "/v1/reservations[/JJJJ-MM-TT]", "Reservierungen"),
    ("GET POST DELETE", "/v1/vacations[/id]", "Urlaub"),
    ("GET", "/v1/summary/week/JJJJ-Www", "Auswertung einer Woche"),
    ("GET", "/v1/summary/month/JJJJ-MM", "Auswertung eines Monats"),
    ("GET", "/v1/categories", "Kategorien"),
    ("GET", "/v1/holidays/JJJJ", "Feiertage"),
)
API_AUTH_HINT = (
    "Jede Anfrage braucht den Kopf Authorization: Bearer <Token> "
    "(Token kopieren). Antworten und Bodies sind JSON. Alle Pfade mit "
    "Beispielen: README, Abschnitt „Lokale HTTP-API“."
)


TOKEN_MASK = "•" * 24
TOKEN_MISSING = ("Kein lesbares Token — „Neu erzeugen“ oder das Einschalten der API "
                 "legt eines an.")


class TokenButtons(NamedTuple):
    copy: bool
    rotate: bool


def token_buttons(*, api_on: bool, token_known: bool, busy: bool) -> TokenButtons:
    """Ob „Token kopieren“ und „Neu erzeugen“ bedienbar sind: nur bei eingeschalteter API
    (Häkchen im Formular) und ohne laufende Rotation; Kopieren braucht dazu ein lesbares
    Token. „Neu erzeugen“ ist der Ausweg, wenn die Datei fehlt oder ungültig ist: die
    laufende API lehnt dann jede Anfrage ab (#607). Eine Stelle für beide Knöpfe —
    `set_secondary_button_enabled` dämpft nur die Optik, der Callback bleibt gebunden."""
    usable = api_on and not busy
    return TokenButtons(copy=usable and token_known, rotate=usable)


def token_label_view(*, token_known: bool, notice: str | None) -> tuple[str, str]:
    """(Text, Art) der Token-Zeile; Art ist `ok` oder `muted`. Eine Rückmeldung
    (`notice`) geht vor der Maske: das Nachlesen des Tokens nach „Neu erzeugen“
    kommt Millisekunden nach der Erfolgsmeldung zurück und würde sie sonst
    überschreiben."""
    if notice:
        return notice, "ok"
    return (TOKEN_MASK if token_known else TOKEN_MISSING), "muted"


# --- Mobil-Tab (#221) ---------------------------------------------------------------------------

AUTO_ADDRESS = "Automatisch"

FIRST_ENABLE_NOTICE = (
    "Die Handy-Erfassung öffnet einen Server in Ihrem WLAN/LAN. Die Verbindung zum Handy "
    "läuft nicht über HTTPS, die Daten sind aber Ende-zu-Ende verschlüsselt: wer im selben "
    "Netz mitliest, sieht keine Arbeitszeiten, erkennt aber, dass ein Handy mit Ihrem "
    "Rechner spricht, und kann den Abgleich stören. Nutzen Sie die Funktion trotzdem nur "
    "in einem vertrauenswürdigen Netz.\n\n"
    "Die App muss laufen, damit sich das Handy abgleichen kann; ein Autostart "
    "(Tab „App“) wird empfohlen. Unter Windows fragt die Firewall beim ersten Mal, ob "
    "die App im privaten Netz Verbindungen annehmen darf.\n\n"
    "Auf iPhone und iPad ist der Abgleich über einen Relay-Dienst im Internet der einzige Weg (Safari "
    "erreicht den Rechner im WLAN nicht). Der Relay sieht, dass und wann ein Handy abgleicht, wie groß "
    "die Daten sind und IP-Adressen, nie den Inhalt. Dazu wird erst gekoppelt, wenn Sie „Über Relay "
    "koppeln“ wählen.\n\n"
    "Jetzt einschalten?")

_MOBILE_ERRORS = {
    MOBILE_INVALID_PORT: "Der Port ist ungültig (1024 bis 65535).",
    REASON_NO_ADDRESS: ("Keine passende Netzwerkadresse gefunden. Mit einem WLAN oder "
                        "LAN verbinden und die Einstellungen erneut speichern."),
    REASON_ADDRESS_GONE: ("Die gewählte Adresse {address} gibt es nicht mehr (anderes "
                          "Netz?). Bitte eine Adresse wählen oder „Automatisch“ einstellen."),
    MOBILE_PORT_IN_USE: "Port {port} ist belegt. Einen anderen Port wählen.",
}


def address_options(candidates: list[str]) -> list[str]:
    """Die Auswahl der Adress-Combobox: „Automatisch“ (der Vorschlag der aktiven
    Verbindung) und die gefundenen LAN-Adressen."""
    return [AUTO_ADDRESS, *candidates]


def address_from_choice(choice: str) -> str:
    """Der Settings-Wert zu einer Auswahl: „Automatisch“ ist die leere Adresse."""
    return "" if choice == AUTO_ADDRESS else choice


def address_to_choice(address: str) -> str:
    """Die Auswahl zu einem Settings-Wert. Ein Müllwert (handbearbeitete `settings.json`,
    z. B. `123`) zeigt „Automatisch“, statt unverändert in der readonly-Combobox zu stehen
    und `validate_mobile` auch bei ausgeschaltetem Schalter zu stören. Eine gültige, aber
    gerade nicht vorhandene LAN-Adresse bleibt stehen (der Status meldet `address_gone`)."""
    return address if address and is_lan_address(address) else AUTO_ADDRESS


def window_cap_options() -> list[str]:
    """Die Auswahl der Combobox „Verlauf bis zu“ (Obergrenze des Lesefensters, #250)."""
    return [f"{days} Tage" for days in WINDOW_CAP_CHOICES]


def window_cap_to_choice(days: object) -> str:
    return f"{window_cap(days)} Tage"


def window_cap_from_choice(choice: object) -> int:
    """Die Obergrenze zu einer Auswahl; alles Unlesbare ist das Maximum."""
    head = str(choice or "").split(" ", 1)[0]
    return window_cap(int(head)) if head.isdigit() else window_cap(None)


def validate_mobile(raw: Mapping[str, Any]) -> tuple[str, str] | None:
    """Port und Adresse müssen gültig sein — auch bei ausgeschaltetem Schalter, damit ein
    kaputter Wert nicht erst beim späteren Einschalten auffällt."""
    if parse_port(raw["mobile_port"]) is None:
        return ("Ungültiger Port",
                f"Der Port muss eine Zahl zwischen {MIN_PORT} und {MAX_PORT} sein.")
    address = address_from_choice(str(raw["mobile_address"]))
    if address and not is_lan_address(address):
        return ("Ungültige Adresse",
                "Die Adresse muss eine private IPv4-Adresse sein (10.x.x.x, 172.16–31.x.x "
                "oder 192.168.x.x) oder „Automatisch“.")
    return None


def mobile_updates(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Settings-Werte des Mobil-Tabs. Tolerant wie die anderen Tabs: ein ungültiger Port
    fällt auf den Standard (`validate_mobile` fängt ihn vorher)."""
    return {
        "mobile_enabled": bool(raw["mobile_enabled"]),
        "mobile_port": parse_port(raw["mobile_port"]) or MOBILE_DEFAULT_PORT,
        "mobile_address": address_from_choice(str(raw["mobile_address"])),
        "mobile_window_max_days": window_cap_from_choice(raw["mobile_window_max_days"]),
    }


def mobile_status_view(status: MobileStatus) -> tuple[str, str]:
    """(Text, Art) für die Statuszeile; Art ist `ok`, `muted` oder `error`."""
    if status.state == MOBILE_RUNNING:
        return f"Läuft auf {status.address}:{status.port}", "ok"
    if status.state == MOBILE_STARTING:
        return "Startet …", "muted"
    if status.state == MOBILE_ERROR:
        text = _MOBILE_ERRORS.get(status.reason,
                                  "Start fehlgeschlagen. Details im Protokoll.")
        return text.format(address=status.address, port=status.port), "error"
    return "Aus.", "muted"


def is_device_unpaired(record: Mapping[str, Any]) -> bool:
    """Das Handy hat sich selbst getrennt (`POST /v1/unpair`, #499)."""
    return record.get("revoked_by") == "device"


def visible_devices(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Die Geräte, die der Tab zeigt: ohne die widerrufenen. Deren Datensatz bleibt im Speicher
    (die Antwort an das Handy lautet `token_revoked`, und das Koppel-Fenster erkennt an ihm eine
    Neukopplung), in der Liste hat er aber nichts mehr verloren. Ausnahme: ein vom Handy getrenntes
    Gerät bleibt sichtbar, bis der Nutzer es entfernt — sonst ginge die Meldung verloren, wenn
    kein Toast zu sehen war (macOS ohne Tray)."""
    return [record for record in records
            if not record.get("revoked") or is_device_unpaired(record)]


def has_revocable(records: list[dict[str, Any]]) -> bool:
    """Gibt es ein Gerät, das „Alle widerrufen“ noch erreicht? Vom Handy getrennte stehen nur noch in der
    Liste, bis sie entfernt werden; widerrufen ist an ihnen nichts mehr."""
    return any(not is_device_unpaired(record) for record in records)


def revoke_button_label(record: Mapping[str, Any] | None) -> str:
    """Beschriftung des Knopfes unter der Liste: ein getrenntes Gerät gibt es nur noch zu entfernen."""
    return "Entfernen" if record is not None and is_device_unpaired(record) else "Widerrufen"


# Zustände der Relay-Box (`relay_link.STATE_*`, dazu `relay_service.STATE_OFF`) als Text. Die
# Schlüssel sind Literale: dieses Modul darf `relay_link` (und damit die WebSocket-Bibliothek)
# nicht importieren; ein Test hält sie gegen die Konstanten.
_RELAY_STATE_TEXTS = {
    "connecting": "verbindet …",
    "connected": "verbunden",
    "backoff": "keine Verbindung, neuer Versuch folgt",
    "replaced": ("verdrängt (ein anderer Desktop nutzt diese Box) — der Abgleich steht, "
                 "bis die App neu gestartet oder das Handy neu gekoppelt wird"),
    "stopped": "angehalten",
    "off": "getrennt",
}

PAIR_INTRO_LAN = (
    "Kamera-App des Handys öffnen und den QR-Code scannen — oder die Adresse im Browser öffnen und den "
    "Kopplungscode eintippen.")

# Die Kamera-App funktioniert auf einem aktuellen iPhone, je nach iOS-Version öffnet sie den Link aber im
# Browser; dessen Speicher gehört nicht zur installierten Web-App. Der sichere Weg ist der Scan in der Web-App.
PAIR_INTRO_RELAY = (
    "In der installierten Web-App „QR-Code scannen“ wählen und den QR-Code scannen. Die Kamera-App geht oft "
    "auch, aber nicht immer: je nach iOS-Version öffnet sie den Link im Browser, dessen Speicher nicht zur "
    "installierten Web-App gehört.")

RELAY_PAIR_HINT = (
    "Der Abgleich läuft über den Relay-Dienst im Internet. Er sieht Metadaten (dass und wann "
    "ein Handy abgleicht, Größen, IP-Adressen), nie den Inhalt: der bleibt Ende-zu-Ende "
    "verschlüsselt. Wer den QR-Code fotografiert, kann sich von überall im Internet koppeln, "
    "solange der Code gilt — nur dem eigenen Handy zeigen.")

RELAY_PAIR_REFUSED_TEXT = (
    "Das Koppeln über den Relay ist gerade nicht möglich: die Handy-Erfassung ist aus, die "
    "Gerätedatei ist nicht schreibbar oder eine frühere Kopplung wird noch abgeschlossen. "
    "Später erneut versuchen („Neuer Code“).")

RELAY_PAIR_ERROR_TEXT = (
    "Beim Öffnen der Kopplung ist ein unerwarteter Fehler aufgetreten. Details stehen im "
    "Protokoll. Später erneut versuchen („Neuer Code“).")


@dataclass(frozen=True)
class RelayOpenView:
    """Was der Koppel-Dialog mit dem Ergebnis von `open_pairing` tut: `show` zeichnet den QR-Code,
    `message` ist der Text bei Ablehnung oder Fehler, `close_codes` sind die Sitzungen, die er im
    Worker schließt."""
    show: bool
    message: str | None
    close_codes: tuple[str, ...]


def relay_open_view(*, alive: bool, code: str | None, failed: bool,
                    own_code: str | None) -> RelayOpenView:
    """Entscheidet über das Ergebnis von `RelayService.open_pairing` (UI-Thread). `code` ist der
    Code der neuen Sitzung (`None`: abgelehnt oder `failed`), `own_code` der der bisherigen Sitzung
    dieses Dialogs. Geschlossen wird nur, was dieser Dialog selbst geöffnet hat: eine
    Ablehnung lässt eine alte Sitzung sonst neben dem Ablehnungstext weiterlaufen (der QR-Code ist
    weg, das Handy könnte ihn noch einlösen), und ein Dialog, der inzwischen zu ist, räumt die
    gerade geöffnete Sitzung ab."""
    if not alive:
        return RelayOpenView(False, None, (code,) if code else ())
    old = (own_code,) if own_code else ()
    if code is not None and not failed:
        return RelayOpenView(True, None, ())
    return RelayOpenView(False, RELAY_PAIR_ERROR_TEXT if failed else RELAY_PAIR_REFUSED_TEXT, old)


def autostart_path_hint(system: str, path: str) -> str | None:
    """Zeile unter dem Autostart-Schalter: wo der Eintrag liegt bzw. angelegt wird. Nur Linux: dort
    hängt der Ort an `XDG_CONFIG_HOME`; unter Windows ist es ein Registry-Wert, unter macOS eine
    feste Plist."""
    return f"Eintrag: {path}" if system == "Linux" else None


def relay_state_text(state: str) -> str:
    """Kurztext zum Zustand der Relay-Box eines Geräts; Unbekanntes bekommt einen Ersatztext."""
    return _RELAY_STATE_TEXTS.get(state, "Zustand unbekannt")


def relay_pair_enabled(*, saved_enabled: bool, has_relay: bool, busy: bool) -> bool:
    """Ob „Über Relay koppeln“ greift: der gespeicherte Stand zählt (der Dienst liest die
    Settings), nicht das ungespeicherte Formular, und der LAN-Status spielt keine Rolle."""
    return saved_enabled and has_relay and not busy


def device_row_text(record: Mapping[str, Any], now: str, relay_state: str | None = None) -> str:
    """Eine Zeile der Geräteliste: Name, zuletzt gesehen, gültig bis; abgelaufen ist markiert.
    Widerrufene Geräte kommen hier nicht an (`visible_devices`). `relay_state` (nur Geräte mit
    Box) hängt den Zustand der Relay-Verbindung an."""
    name = str(record.get("name") or record.get("id") or "?")
    if is_device_unpaired(record):
        return f"{name}  —  vom Handy getrennt am {format_iso_datetime(record.get('revoked_at'))}"
    mark = ""
    if str(record.get("expires_at") or "9999") <= now:
        mark = "  (abgelaufen)"
    seen = format_iso_datetime(record.get("last_seen"))
    until = format_iso_date(record.get("expires_at"))
    text = f"{name}{mark}  —  zuletzt {seen}, gültig bis {until}"
    if relay_state is not None:
        text += f"  —  Relay: {relay_state_text(relay_state)}"
    return text


def keystore_summary(where: Mapping[str, str]) -> str:
    """Wo die Geräteschlüssel der gekoppelten Handys liegen (#249), für eine Zeile im Tab. Leer,
    solange kein Gerät einen Schlüssel hat. Nur lesen: kein Schlüsselbund-Aufruf im UI-Thread."""
    locations = {location for location in where.values() if location in ("keyring", "file")}
    if not locations:
        return ""
    if locations == {"keyring"}:
        return "Schlüsselspeicher: Schlüsselbund des Betriebssystems"
    if locations == {"file"}:
        return ("Schlüsselspeicher: Datei (kein Schlüsselbund verfügbar) — "
                "nur für dein Benutzerkonto lesbar")
    return "Schlüsselspeicher: teils Schlüsselbund, teils Datei (der Umzug steht noch aus)"


def format_countdown(seconds: int) -> str:
    """`299` → `4:59`. Negative Werte zeigen `0:00`."""
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


@dataclass(frozen=True)
class PairChanges:
    added: list[dict[str, Any]]
    replaced: list[dict[str, Any]]      # vorhandene, nicht widerrufene Geräte mit neuem Token

    @property
    def empty(self) -> bool:
        return not self.added and not self.replaced


def pair_changes(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> PairChanges:
    """Was ein Koppeln am Gerätebestand geändert hat. Neu = unbekannte ID **oder** ein
    widerrufenes Gerät, das neu gekoppelt wurde. `replaced` = ein vorhandenes, nicht
    widerrufenes Gerät wurde neu gekoppelt (jemand hat sich mit seiner `device_id`
    gekoppelt): der Besitzer soll das sehen.

    Neu gekoppelt heißt: der `pair_count` des Datensatzes ist gestiegen — den zählt nur
    `issue_device` hoch. Token-Hashes taugen nicht dafür: jeder Abgleich erneuert das
    Token (ein gewöhnlicher Abgleich darf nie als Ersetzen gelten), und ein Handy synct
    gleich nach dem Koppeln, sodass sich beides in einem Poll vermischt."""
    known = {record["id"]: record for record in before}
    added: list[dict[str, Any]] = []
    replaced: list[dict[str, Any]] = []
    for record in after:
        old = known.get(record["id"])
        if old is None:
            added.append(record)
        elif pair_count(record) != pair_count(old):
            (added if old.get("revoked") else replaced).append(record)
    return PairChanges(added, replaced)


@dataclass(frozen=True)
class PairedNotice:
    title: str
    text: str
    warn: bool          # ein vorhandenes Gerät wurde ersetzt: Warn- statt Info-Dialog


def paired_notice(changes: PairChanges) -> PairedNotice:
    """Die Meldung, die nach dem Koppeln den Koppel-Dialog ablöst. Wurde dabei ein
    vorhandenes, nicht widerrufenes Gerät ersetzt, trägt sie zusätzlich die Warnung."""
    names = ", ".join(d["name"] for d in changes.added + changes.replaced)
    text = f"Mobiles Gerät „{names}“ erfolgreich gekoppelt."
    if not changes.replaced:
        return PairedNotice("Handy gekoppelt", text, False)
    old = ", ".join(d["name"] for d in changes.replaced)
    text += (f"\n\nAchtung: dabei wurde das vorhandene Gerät „{old}“ ersetzt "
             "(jemand hat sich mit dessen Kennung gekoppelt). Gehörte der Code "
             "nicht zu Ihrem eigenen Handy, widerrufen Sie das Gerät im Reiter.")
    return PairedNotice("Handy gekoppelt", text, True)


PAIR_FAILED_TEXT = (
    "Das Koppeln ist fehlgeschlagen: das Gerät ließ sich nicht speichern (Zugriffsrechte oder "
    "freier Platz im Datenordner?). Der Code ist verbraucht — „Neuer Code“.")


def pair_poll_view(*, active: bool, seconds_left: int, paired: bool,
                   failed: bool = False) -> tuple[str, str]:
    """Was der Koppel-Dialog bei einem Poll zeigt: `(Zustand, Text)` mit dem Zustand
    `paired`, `failed`, `counting` oder `expired`. Ein Koppeln geht vor: es kann in der letzten
    Sekunde geschehen, wenn der Code schon nicht mehr aktiv ist. `failed` heißt: der Code wurde
    eingelöst, aber das Gerät ließ sich nicht speichern — ohne den Zustand zeigte der Dialog nur
    „abgelaufen“. Solange der Code aktiv ist, läuft der Countdown — auch bei `0:00`
    (`seconds_left` schneidet Sekundenbruchteile ab), sonst bliebe „0:01“ stehen und
    „abgelaufen“ käme nie."""
    if paired:
        return "paired", ""
    if failed:
        return "failed", PAIR_FAILED_TEXT
    if active:
        return "counting", f"Gültig noch {format_countdown(seconds_left)}"
    return "expired", "Der Code ist abgelaufen — „Neuer Code“."


def pair_poll_keeps_running(state: str) -> bool:
    """Nur ein laufender Countdown braucht den nächsten Poll."""
    return state == "counting"


DISMISS_ERROR_TEXT = (
    "Der Eintrag konnte nicht entfernt werden: die Gerätedatei ist nicht schreibbar. "
    "Das Gerät hat sich getrennt und kann sich nicht mehr abgleichen; der Eintrag bleibt nur in der Liste."
)

REVOKE_ERROR_TEXT = (
    "Das Gerät konnte nicht widerrufen werden (Zugriffsrechte des Datenordners?). Es "
    "bleibt weiterhin gekoppelt und kann sich abgleichen.")

_BOX_NOTICE_ONE = (
    f"Gleicht das Handy in den nächsten {BOX_IDLE_DAYS} Tagen ab, während die App hier läuft, meldet es, dass es "
    "widerrufen ist; so lange bleibt seine Box am Relay bestehen. Mit dem Häkchen wird sie dagegen sofort gelöscht "
    f"(ist der Relay nicht erreichbar, verfällt sie nach {BOX_IDLE_DAYS} Tagen ohne Nutzung), und das Handy meldet "
    "nur „Der Desktop hat nicht geantwortet“.")


def _box_notice_many(boxes: int) -> str:
    return (
        f"Gleichen die Handys in den nächsten {BOX_IDLE_DAYS} Tagen ab, während die App hier läuft, melden sie, dass "
        f"sie widerrufen sind; so lange bleiben ihre {boxes} Boxen am Relay bestehen. Mit dem Häkchen werden sie "
        f"dagegen sofort gelöscht (ist der Relay nicht erreichbar, verfallen sie nach {BOX_IDLE_DAYS} Tagen ohne "
        "Nutzung), und die Handys melden nur „Der Desktop hat nicht geantwortet“.")


def revoke_prompt(name: str, *, has_box: bool) -> str:
    """Rückfrage vor dem Widerruf eines Geräts. Mit Relay-Box (`has_box`) sagt sie, was das Handy danach zeigt:
    in der Frist `token_revoked` über die Box, mit dem Häkchen „Handy verloren“ (`revoke_lost_option`) nur
    „Der Desktop hat nicht geantwortet“ (#611)."""
    text = f"„{name}“ wird ausgesperrt und muss neu gekoppelt werden."
    if has_box:
        text += f"\n\n{_BOX_NOTICE_ONE}"
    return text + "\n\nFortfahren?"


def revoke_all_prompt(*, boxes: int) -> str:
    """Rückfrage vor „Alle widerrufen“; `boxes` ist die Zahl der Geräte mit Relay-Box."""
    text = "Alle gekoppelten Handys werden ausgesperrt und müssen neu gekoppelt werden."
    if boxes == 1:
        text += f"\n\n{_BOX_NOTICE_ONE}"
    elif boxes > 1:
        text += f"\n\n{_box_notice_many(boxes)}"
    return text + "\n\nFortfahren?"


def revoke_lost_option(boxes: int) -> str | None:
    """Text des Häkchens „Handy verloren“ im Widerruf-Dialog (#611); `None` ohne Relay-Box, dort macht es keinen
    Unterschied."""
    if boxes <= 0:
        return None
    if boxes == 1:
        return "Handy verloren oder gestohlen: Box sofort löschen"
    return "Ein Handy ist verloren oder gestohlen: Boxen sofort löschen"


_TEST_PUSH_TEXTS = {
    "ok": "Testbenachrichtigung gesendet. Sie sollte in wenigen Sekunden erscheinen.",
    "no_secret": "Das Handy hat Benachrichtigungen noch nicht eingeschaltet oder noch nicht abgeglichen.",
    "no_subscription": "Der Relay kennt dieses Gerät nicht (mehr). Am Handy die Benachrichtigungen "
                       "aus- und wieder einschalten.",
    "gone": "Das Abo des Handys ist abgelaufen. Am Handy die Benachrichtigungen neu erlauben.",
    "too_soon": "Bitte einen Moment warten und dann erneut versuchen.",
    "rate_limited": "Zu viele Anfragen an den Relay, später erneut versuchen.",
    "unknown_route": "Der Relay kennt den Test noch nicht (muss neu ausgerollt werden).",
    "offline": "Der Relay ist nicht erreichbar.",
    "push_failed": "Der Push-Dienst hat die Nachricht nicht angenommen.",
    "unauthorized": "Der Relay hat das Gerät nicht erkannt. Am Handy die Benachrichtigungen "
                    "aus- und wieder einschalten.",
    "server": "Der Relay antwortet gerade nicht.",
}


_PUSH_CAUSE_TEXTS = {"network": "nicht erreichbar", "build": "Schlüssel des Relays unbrauchbar"}


def test_push_text(kind: str) -> str:
    """Der Text zum Ergebnis von „Testbenachrichtigung“ (`MobileService.send_test`); eine unbekannte
    Art (ein künftiger Relay) wird zu „antwortet nicht“. `push_failed:<Ursache>` nennt, woran es lag
    (Status des Push-Dienstes, `network`, `build`). Dieselben Texte nutzt die Web-App."""
    base, _, cause = kind.partition(":")
    text = _TEST_PUSH_TEXTS.get(base if not cause or base == "push_failed" else kind, _TEST_PUSH_TEXTS["server"])
    if base != "push_failed" or not cause:
        return text
    detail = f"Antwort {cause}" if cause.isascii() and cause.isdigit() else _PUSH_CAUSE_TEXTS.get(cause)
    return text if detail is None else f"{text[:-1]} ({detail})."


def test_push_outcome(action: Callable[[], str]) -> str:
    """Der Worker hinter „Testbenachrichtigung“: liefert die Art, wirft nie. Ohne diese Hülle ruft
    der Runner bei einer Ausnahme `on_done` nie, und der Reiter bliebe gesperrt."""
    try:
        return action()
    except Exception:
        _log.warning("Testbenachrichtigung fehlgeschlagen", exc_info=True)
        return "server"


def revoke_outcome(action: Callable[[], Any]) -> dict[str, Any]:
    """Der Worker hinter „Widerrufen": `{"ok": True, "result": …}` oder
    `{"ok": False, "error": e}` für die erwarteten Schreibfehler (Schreibschutz,
    `OSError`); alles andere ist ein Bug und fliegt durch. Ohne diese Hülle ruft der
    Runner bei einer Ausnahme `on_done` nie, und der Reiter bliebe gesperrt, ohne dass
    der Nutzer erfährt, dass das Gerät noch aktiv ist."""
    try:
        return {"ok": True, "result": action()}
    except (MobileStoreReadOnly, OSError) as exc:
        _log.warning("Widerruf fehlgeschlagen", exc_info=True)
        return {"ok": False, "error": exc}
