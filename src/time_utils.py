# pyright: reportOptionalMemberAccess=true
from __future__ import annotations

import datetime
import re
from typing import Any, TypeVar

# Slot-Dicts kommen aus storage/reservations. Der Typ wird hier lokal
# geschrieben statt importiert: `storage.py` importiert `time_utils`, ein
# Import zurück wäre ein Zyklus. Werte sind heterogen (str/int) → Any (N8).
Slot = dict[str, Any]

# validate_period wird real mit BEIDEN Typen aufgerufen: mit `datetime.date`
# aus den Zeitraum-Pickern (send/export) und mit ISO-Strings aus dem
# Settings-Dialog. Beides funktioniert, weil `>` innerhalb eines Typs
# konsistent vergleicht — gemischt wäre es ein TypeError. Der constrained
# TypeVar hält genau das fest: beide Argumente, aber derselbe Typ.
_DateLike = TypeVar("_DateLike", datetime.date, str)

DAYS_DE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
WEEKDAYS_DE_FULL = [
    "Montag", "Dienstag", "Mittwoch", "Donnerstag",
    "Freitag", "Samstag", "Sonntag",
]
MONTHS_DE = [
    "", "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
]


_UTC_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def is_utc_stamp(value: object) -> bool:
    """Ein Zeitstempel in der Form von `utc_now_iso`. Nur in dieser Form vergleicht der
    LWW-Merge Stempel richtig als Strings."""
    return isinstance(value, str) and _UTC_STAMP.fullmatch(value) is not None


def is_iso_day(value: object) -> bool:
    """Ein echter Kalendertag als `YYYY-MM-DD`: nicht `20260105` (nimmt `fromisoformat`
    auch), nicht `2025-12-32`."""
    if not isinstance(value, str):
        return False
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


MIN_YEAR = 2000      # die Jahre, die die App unterstützt (lokale API, Lade-Reparatur)
MAX_YEAR = 2100


def is_app_day(value: object) -> bool:
    """Ein echter Kalendertag (`is_iso_day`) in den Jahren `MIN_YEAR`–`MAX_YEAR`."""
    return is_iso_day(value) and MIN_YEAR <= int(str(value)[:4]) <= MAX_YEAR


def utc_now_iso() -> str:
    """Aktueller UTC-Zeitstempel als ISO-String 'YYYY-MM-DDTHH:MM:SSZ'.

    Z-Suffix statt +00:00 (JS/Drive-Konvention), Sekunden-Auflösung, kein
    Millisekunden-Anteil. Single Source of Truth für alle Sync-/Persistenz-
    Timestamps — war früher 6× privat als `_utc_now_iso` in
    storage/reservations/reservations_sync/settings/share/sync dupliziert
    (Audit N17). An dieser Sekunden-Auflösung + Wanduhr-Abhängigkeit hängt das
    LWW-Tie-Break im Sync (vgl. sync.py), daher nicht ohne Bedacht ändern.
    """
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(time_str: str | None) -> tuple[int, int] | None:
    """Parse HH:MM string. Returns (hours, minutes) or None if invalid."""
    if time_str is None:
        return None
    try:
        parts = time_str.split(":")
        if len(parts) != 2:
            return None
        h, m = int(parts[0]), int(parts[1])
        if not (0 <= h <= 23 and 0 <= m <= 59):
            return None
        return (h, m)
    except (ValueError, AttributeError):
        # AttributeError: gespeicherte Fremddaten ohne Text, z. B. eine Zahl.
        return None

def calculate_hours(start_str: str | None, end_str: str | None,
                    pause_minutes: int = 0) -> float:
    """Calculate decimal hours between two HH:MM strings, minus pause."""
    start = parse_time(start_str)
    end = parse_time(end_str)
    if start is None or end is None:
        return 0.0
    start_min = start[0] * 60 + start[1]
    end_min = end[0] * 60 + end[1]
    return max(0.0, round((end_min - start_min - pause_minutes) / 60, 2))

def hours_to_minutes(hours: float) -> int:
    """Dezimalstunden → ganze Minuten. DIE Anzeige-Auflösung.

    Einzige Stelle, an der Dezimalstunden auf Minuten gerundet werden. Wer
    einen angezeigten Wert aufsummieren will, summiert diese Minuten — nicht
    die Dezimalstunden. Grund: calculate_hours rundet bereits pro Slot auf 2
    Dezimalstellen (0,01 h = 0,6 min, also gröber als eine Minute). Rundet
    man solche Zwischenwerte an zwei Stellen unabhängig voneinander (Zelle
    pro Tag, Footer über die Summe), laufen beide auseinander — bei einem
    typischen Monat in ~83 % der Fälle um mindestens eine Minute.
    """
    return round(hours * 60)


def format_minutes_hm(total_min: int) -> str:
    """Ganze Minuten → 'H h M min'. Glatte Werte lassen den jeweils leeren
    Teil weg ('7 h', '30 min'); 0 → '0 h'."""
    h, m = divmod(total_min, 60)
    if m == 0:
        return f"{h} h"
    if h == 0:
        return f"{m} min"
    return f"{h} h {m} min"


def format_hours_hm(hours: float) -> str:
    """Dezimalstunden → 'H h M min' für die Anzeige.

    Reine Anzeige-Formatierung; Dezimalstunden bleiben die interne Quelle
    (calculate_hours). Grund: '52.84h' liest niemand als 52 h 50 min — die
    Dezimalstelle ist der Verständnis-Killer im Footer.

    Für Summen über mehrere angezeigte Werte NICHT die Dezimalstunden
    addieren und hier hineingeben, sondern hours_to_minutes je Posten
    summieren und format_minutes_hm nutzen (s. dort).
    """
    return format_minutes_hm(hours_to_minutes(hours))


def format_hours_colon(hours: float) -> str:
    """Dezimalstunden → kompaktes 'H:MM' für enge Stellen (Kalenderzelle).

    Gleiche Minuten-Rundung wie format_hours_hm, nur kürzer geschrieben —
    in der Zelle konkurriert die Zeile mit 'HH:MM-HH:MM' um die Spaltenbreite.
    Füllt anders als format_hours_hm IMMER auf H:MM auf ('7:00', nicht '7'),
    damit die Spalte nicht je nach Tag springt.
    """
    h, m = divmod(hours_to_minutes(hours), 60)
    return f"{h}:{m:02d}"


def validate_entry(start_str: str | None, end_str: str | None,
                   pause_minutes: int = 0) -> tuple[bool, str]:
    """Validate a time entry. Returns (ok, error_message)."""
    start = parse_time(start_str)
    if start is None:
        return False, "Startzeit ungültig (Format: HH:MM)"
    end = parse_time(end_str)
    if end is None:
        return False, "Endzeit ungültig (Format: HH:MM)"
    start_min = start[0] * 60 + start[1]
    end_min = end[0] * 60 + end[1]
    if end_min <= start_min:
        return False, "Endzeit muss nach Startzeit liegen"
    working_min = end_min - start_min
    if pause_minutes < 0:
        return False, "Pause darf nicht negativ sein"
    if pause_minutes >= working_min:
        return False, f"Pause ({pause_minutes} Min) muss kleiner als die Arbeitszeit ({working_min} Min) sein"
    return True, ""


def clip_to_day(start: str, end: str, *, next_day: bool = False) -> tuple[str, str]:
    """Macht aus lesbaren Zeiten, die kein Slot eines Tages sind, einen gültigen (#623).

    Über Mitternacht (`next_day`, oder das Ende liegt vor dem Beginn) endet er um 23:59, ohne
    Dauer nach einer Minute. Gültige Zeiten bleiben unverändert. Für Termine, die jemand im
    Google Kalender verschoben hat; Eingaben lehnt `validate_entry` ab."""
    h1, m1 = parse_time(start) or (0, 0)
    h2, m2 = parse_time(end) or (0, 0)
    begin, finish = h1 * 60 + m1, h2 * 60 + m2
    if finish > begin and not next_day:
        return start, end
    last = 24 * 60 - 1
    finish = last if next_day or finish < begin else min(begin + 1, last)
    begin = min(begin, finish - 1)
    return f"{begin // 60:02d}:{begin % 60:02d}", f"{finish // 60:02d}:{finish % 60:02d}"


def validate_period(date_from: _DateLike, date_to: _DateLike) -> tuple[bool, str]:
    """Validiert einen Datums-Zeitraum für Bericht/Export. Liefert
    (ok, fehlermeldung). von > bis ist ungültig; von == bis ist erlaubt
    (Ein-Tages-Bericht)."""
    if date_from > date_to:
        return False, "Das Von-Datum muss vor dem Bis-Datum liegen."
    return True, ""

def get_week_dates(iso_year: int, iso_week: int) -> list[datetime.date]:
    """Return list of 7 datetime.date objects (Mon-Sun) for the given ISO week."""
    monday = datetime.date.fromisocalendar(iso_year, iso_week, 1)
    return [monday + datetime.timedelta(days=i) for i in range(7)]


def format_date(d: datetime.date) -> str:
    """date/datetime → 'TT.MM.JJJJ' für die Anzeige (deutsches UI-Format).

    Objekt-Pendant zu format_iso_date (das einen ISO-String erwartet):
    zentralisiert das über Dialoge und Report verstreute
    `d.strftime('%d.%m.%Y')` (Audit N20). ISO bleibt die Speicher-/interne
    Quelle — dies ist reine Anzeige-Formatierung.
    """
    return d.strftime("%d.%m.%Y")


def get_week_label(iso_year: int, iso_week: int) -> str:
    """Return display label like 'KW 14 · 30.03. – 05.04.2026'."""
    dates = get_week_dates(iso_year, iso_week)
    monday = dates[0]
    sunday = dates[6]
    if monday.year != sunday.year:
        return f"KW {iso_week} · {format_date(monday)} – {format_date(sunday)}"
    return f"KW {iso_week} · {monday.strftime('%d.%m.')} – {format_date(sunday)}"


def week_spans_months(iso_year: int, iso_week: int) -> bool:
    """Return True if the week spans two different months."""
    dates = get_week_dates(iso_year, iso_week)
    return dates[0].month != dates[6].month


def local_zone() -> datetime.tzinfo | None:
    """Zone, in der Zeitpunkte angezeigt und mit „heute" verglichen werden: `None` heißt die des
    Systems (Vorgabe von `astimezone`). Eine Funktion statt `None` an jeder Stelle, damit die Tests
    eine feste Zone einsetzen können."""
    return None


def _local_stamp(iso: str, tz: datetime.tzinfo | None) -> datetime.datetime | None:
    """Ein Zeitpunkt (`YYYY-MM-DDTHH:MM…` mit `Z`, `±HH:MM` oder ohne Zone, auch mit Leerzeichen
    statt `T`) in Ortszeit, sonst `None`: reines Datum, unlesbar oder nicht umrechenbar.

    Ohne Zone gilt er als UTC: `utc_now_iso` schreibt immer `Z`, ein Wert ohne Zone kommt nur aus
    Fremddaten, und für Zeitpunkte gilt im Modul genau eine Regel. Ein Kalendertag wird nie
    umgerechnet: er trägt keine Uhrzeit, eine Verschiebung wäre geraten."""
    if len(iso) < 16 or iso[10] not in ("T", " "):
        return None
    text = iso[:-1] + "+00:00" if iso[-1] in ("Z", "z") else iso
    try:
        stamp = datetime.datetime.fromisoformat(text)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=datetime.timezone.utc)
        return stamp.astimezone(tz if tz is not None else local_zone())
    except (ValueError, OverflowError, OSError):
        # Unlesbar oder am Rand des Datumsbereichs (unter Windows wirft die Systemzone vor 1970 und
        # nach 3000 `OSError`): der Aufrufer zeigt den Text roh.
        return None


def format_iso_date(iso: str | None, fallback: str = "—",
                    tz: datetime.tzinfo | None = None) -> str:
    """ISO-Datum oder -Zeitstempel → 'TT.MM.JJJJ' für die Anzeige.

    Ein reines Datum ('2026-06-02') bleibt, wie es ist; ein Zeitstempel
    ('2026-06-02T14:30:00Z') zeigt sein Datum in Ortszeit (`_local_stamp`, #534).
    Leere Werte und Nicht-Texte liefern `fallback`, unlesbare die ersten zehn Zeichen.
    `tz=None` heißt `local_zone()`.
    """
    if not isinstance(iso, str) or len(iso) < 10:
        return fallback
    local = _local_stamp(iso, tz)
    if local is not None:
        return format_date(local)
    try:
        return format_date(datetime.date.fromisoformat(iso[:10]))
    except ValueError:
        return iso[:10]


def local_date_of_iso(iso: str | None,
                      tz: datetime.tzinfo | None = None) -> datetime.date | None:
    """ISO-Datum oder -Zeitstempel → lokales Kalenderdatum, oder None wenn unbrauchbar.

    Zum *Vergleichen* mit „heute": `last_pull_at` steht in UTC, „heute" ist die
    lokale Wanduhr des Nutzers. Ein Sync um 01:30 MESZ liegt als 23:30 UTC am
    Vortag — ohne Umrechnung gälte er als „gestern gesynct". Ein reines Datum
    wird unverändert übernommen. `tz=None` heißt `local_zone()`.
    """
    if not isinstance(iso, str) or len(iso) < 10:
        return None
    if len(iso) == 10:
        try:
            return datetime.date.fromisoformat(iso)
        except ValueError:
            return None
    local = _local_stamp(iso, tz)
    return local.date() if local is not None else None


def format_iso_weekday_date(iso: str | None, fallback: str = "—",
                            tz: datetime.tzinfo | None = None) -> str:
    """ISO-Datum oder -Zeitstempel → 'Wochentag - TT.MM.JJJJ' für die Anzeige
    (z.B. 'Montag - 13.07.2026'). Datum und Fallback wie `format_iso_date`.
    """
    if not isinstance(iso, str) or len(iso) < 10:
        return fallback
    local = _local_stamp(iso, tz)
    if local is not None:
        day = local.date()
    else:
        try:
            day = datetime.date.fromisoformat(iso[:10])
        except ValueError:
            return iso[:10]
    return f"{WEEKDAYS_DE_FULL[day.weekday()]} - {format_date(day)}"


def format_iso_datetime(iso: str | None, fallback: str = "—",
                        tz: datetime.tzinfo | None = None) -> str:
    """ISO-Zeitstempel → 'TT.MM.JJJJ HH:MM' für die Anzeige, in Ortszeit (#534).

    Fehlt der Zeitanteil, wird nur das Datum gezeigt (unverändert, s.
    `format_iso_date`). Leere Werte und Nicht-Texte liefern `fallback`; ein Zeitstempel, der sich
    nicht lesen oder umrechnen lässt, erscheint roh. `tz=None` heißt `local_zone()`.
    """
    if not isinstance(iso, str) or len(iso) < 10:
        return fallback
    local = _local_stamp(iso, tz)
    if local is not None:
        return f"{format_date(local)} {local.hour:02d}:{local.minute:02d}"
    date_part = format_iso_date(iso, fallback, tz)
    if len(iso) >= 16 and iso[10] in ("T", " "):
        return f"{date_part} {iso[11:16]}"
    return date_part


def slots_overlap(slots: list[Slot]) -> bool:
    """True, wenn sich zwei Slots zeitlich überlappen.

    `slots`: Liste von Dicts mit 'start'/'end' (HH:MM). Slots mit unparsbarer
    Zeit werden übersprungen (Format-Fehler fängt validate_slots separat ab).
    Angrenzend (Ende == Start des nächsten) gilt NICHT als Überlappung.
    """
    intervals = []
    for s in slots:
        start = parse_time(s.get("start"))
        end = parse_time(s.get("end"))
        if start is None or end is None:
            continue
        intervals.append((start[0] * 60 + start[1], end[0] * 60 + end[1]))
    intervals.sort()
    for (_prev_start, prev_end), (next_start, _next_end) in zip(intervals, intervals[1:], strict=False):
        if next_start < prev_end:
            return True
    return False


def validate_slots(slots: list[Slot], with_pause: bool = True) -> tuple[bool, str]:
    """Validiert eine Slot-Liste: jeden Slot einzeln (validate_entry) und die
    zeitliche Überlappungsfreiheit. Liefert (ok, fehlermeldung).

    with_pause=False (Reservierungen): das Pause-Feld wird ignoriert (als 0
    behandelt). Eine leere Liste ist gültig (ok, "")."""
    for s in slots:
        if with_pause:
            try:
                pause = int(s.get("pause", 0))
            except (TypeError, ValueError):
                return False, "Pause muss eine ganze Zahl (Minuten) sein."
        else:
            pause = 0
        ok, msg = validate_entry(s.get("start"), s.get("end"), pause_minutes=pause)
        if not ok:
            return False, msg
    if slots_overlap(slots):
        return False, "Zeitslots dürfen sich zeitlich nicht überlappen."
    return True, ""
