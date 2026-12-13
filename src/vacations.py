# pyright: reportOptionalMemberAccess=true
"""Urlaubsperioden: reine Regeln und JSON-Persistenz.

Urlaub ist ein eigenständiges Konzept neben Ist-Zeiten (`storage.py`) und
Reservierungen (`reservations.py`). Gespeichert wird die **Periode** als
Record mit Identität — sie trägt einen (nur lokal sichtbaren) Namen, ein
Kalender-Event und wird als Einheit gelöscht. Die Tagesminuten liegen in ihr:

    {period_id: {name, from, to, days: {ISO: minutes},
                 gcal_event_id, modified_at, deleted}}

`days` deckt JEDEN Kalendertag von `from` bis `to` ab, lückenlos — daraus
folgt „Urlaub gewinnt" im Kalender ohne weitere Rangfolge-Regel. Wochenenden
und Feiertage stehen mit 0 Minuten darin: sichtbar als Urlaub, aber ohne
Stunden.

Werte sind **Minuten** (CLAUDE.md: Summen nie über Dezimalstunden). Der Store
reist NICHT per Drive-Sync und trägt daher — wie `reservations.py` — kein
`device_id`-Feld.

Eine beschädigte Datei wird beim Laden gesichert und repariert (#486, `_load`). Ein Tombstone mit
`keep_event: true` stammt von dort (`_event_marker`).
"""

from __future__ import annotations

import logging
import secrets
import threading
from typing import Any, Collection, NamedTuple

# Redundante Aliase: bewusster Re-Export unter den alten Namen.
from src.absence import CappedDay as CappedDay
from src.absence import apportion_minutes as apportion_minutes
from src.absence import cap_by_worktime as cap_by_worktime
from src.absence import cap_notice as cap_notice
from src.absence import date_range, holiday_dates
from src.json_store import (
    LoadRepair, RepairNotice, atomic_write_json, has_surrogate, same_json, scrub_surrogates,
)
from src.time_utils import is_app_day, is_utc_stamp, utc_now_iso

_log = logging.getLogger(__name__)

# JSON-getragener Record (Audit N8): Werte sind heterogen → Any.
Vacation = dict[str, Any]


def expand_days(date_from: str, date_to: str, minutes_per_day: int,
                state: str) -> dict[str, int]:
    """Baut {ISO: minutes} über ALLE Kalendertage von `date_from` bis
    `date_to`.

    Wochenenden (Sa/So) und Feiertage des Bundeslands `state` bekommen 0 —
    sie sind ohnehin frei und sollen keine Urlaubsstunden tragen. Sie bleiben
    aber im Dict, damit der Kalender den Zeitraum durchgehend einfärben kann.
    """
    days = date_range(date_from, date_to)
    holidays = holiday_dates(days, state)
    return {
        d.isoformat(): (
            0 if (d.weekday() >= 5 or d in holidays) else minutes_per_day
        )
        for d in days
    }


def periods_overlap(periods: dict[str, Vacation], period_id: str | None,
                    date_from: str, date_to: str) -> str | None:
    """Prüft, ob [date_from, date_to] eine bestehende Periode schneidet.

    Datums-Pendant zu `time_utils.slots_overlap`. Liefert den Namen der
    kollidierenden Periode oder None. `period_id` ist die gerade bearbeitete
    Periode — sie darf sich nicht mit sich selbst überschneiden. Tombstones
    zählen nicht mit.
    """
    for pid, period in periods.items():
        if pid == period_id or period.get("deleted"):
            continue
        if period.get("from", "") <= date_to and date_from <= period.get("to", ""):
            return period.get("name", "")
    return None


def conflicting_days(days: dict[str, int], entry_dates: Collection[str],
                     reservation_dates: Collection[str]) -> list[str]:
    """Die Tage einer Periode, an denen bereits Ist-Zeit oder eine
    Reservierung liegt. Sortiert, jeder Tag höchstens einmal.

    Urlaub und Arbeitszeit schließen sich am selben Tag aus: eine Zahl kann
    nicht gleichzeitig „an diesem Tag nicht gearbeitet, aber bezahlt“ und
    „an diesem Tag gearbeitet“ bedeuten — im Bericht landeten sonst beide
    nebeneinander in „Zu vergüten gesamt“, ein Kalendertag käme also auf mehr
    Stunden, als er hat.

    Gezählt werden NUR Tage mit Urlaubsstunden. Wochenenden und Feiertage
    stehen mit 0 Minuten in der Periode — sie halten den Zeitraum als Block
    zusammen, sind aber kein Urlaubstag. Wer am Samstag mitten im Urlaub
    arbeitet, soll den Urlaub trotzdem über dieses Wochenende legen können;
    `ui.App._open_dialog` gibt denselben Tagen aus demselben Grund den
    Tages-Dialog frei.
    """
    blocked = set(entry_dates) | set(reservation_dates)
    return sorted(d for d, minutes in days.items() if minutes and d in blocked)


def total_minutes(day_minutes: dict[str, int]) -> int:
    """Summe über Minuten — die einzige erlaubte Summenbildung (CLAUDE.md)."""
    return sum(day_minutes.values())


def period_for_day(periods: dict[str, Vacation], date_str: str) -> Vacation | None:
    """Die Periode, die diesen Tag abdeckt, um ihre `id` ergänzt — oder None.

    Perioden überschneiden sich nicht (siehe VacationStore.save), es kann also
    höchstens eine sein. Tombstones tragen ein leeres `days` und matchen daher
    nie.
    """
    for pid, period in periods.items():
        if date_str in period.get("days", {}):
            return {**period, "id": pid, "days": dict(period["days"])}
    return None


_REQUIRED_VACATION_KEYS = frozenset(
    {"name", "from", "to", "days", "gcal_event_id", "modified_at", "deleted"})

# Merker an einem Tombstone, s. `_event_marker`.
KEEP_EVENT = "keep_event"

_MAX_DAY_MINUTES = 24 * 60


def _day_value(value: Any) -> int:
    """Tagesminuten 0–1440 (`480.0` zählt als 480), sonst 0: der Tag bleibt im
    Zeitraum, trägt aber keine Stunden."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 0 <= value <= _MAX_DAY_MINUTES else 0


class _Repaired(NamedTuple):
    """Ergebnis von `_repaired_period`. `period`: wie sie weiter gespeichert wird, `None` = entfällt."""
    period: Vacation | None
    dropped: bool = False               # für den Nutzer weg, auch wenn ein Merker bleibt
    zeroed: int = 0                     # Tageswerte, die 0 wurden
    outside: int = 0                    # Tage außerhalb des Zeitraums


def _repaired_period(period: Vacation, now: str) -> _Repaired:
    """Eine gespeicherte Periode, an der kein Leser mehr scheitert.

    Sie entfällt ohne gültigen Zeitraum (`from` ≤ `to`, Jahre 2000–2100), lebend auch ohne
    `days` als Objekt; mit Kalendertermin bleibt `_event_marker`. Lebend deckt `days` danach
    genau `from`–`to` ab, unbrauchbare und fehlende Minuten werden 0 (#623). `deleted` behält
    seine Bedeutung (ein wahrer Wert löschte schon vorher); `modified_at` ohne gültigen
    Stempel wird `now`, fehlende Pflichtfelder werden gefüllt."""
    out = scrub_surrogates(period)
    out["deleted"] = bool(out.get("deleted"))
    if not isinstance(out.get("name"), str):
        out["name"] = ""
    if not isinstance(out.get("gcal_event_id"), str):
        out["gcal_event_id"] = None
    if not is_utc_stamp(out.get("modified_at")):
        out["modified_at"] = now
    if out["deleted"] and out.get(KEEP_EVENT) is True and out["gcal_event_id"]:
        return _Repaired(_event_marker(out))
    date_from, date_to, days = out.get("from"), out.get("to"), out.get("days")
    valid = is_app_day(date_from) and is_app_day(date_to) and date_from <= date_to
    if not valid or (not isinstance(days, dict) and not out["deleted"]):
        keep = not out["deleted"] and out["gcal_event_id"]
        return _Repaired(_event_marker(out) if keep else None, dropped=True)
    days = {d: m for d, m in days.items() if is_app_day(d)} if isinstance(days, dict) else {}
    outside = 0
    if not out["deleted"]:
        span = [d.isoformat() for d in date_range(date_from, date_to)]
        outside = len(days.keys() - set(span))
        days = {d: days.get(d) for d in span}           # fehlt einer: None, wird unten 0
    out["days"] = {d: _day_value(m) for d, m in days.items()}
    zeroed = sum(1 for d, m in days.items() if out["days"][d] == 0 and m != 0)
    return _Repaired(out, zeroed=zeroed, outside=outside)


def _event_marker(period: Vacation) -> Vacation:
    """Tombstone einer verworfenen Periode, dessen Termin im Google Kalender stehen bleibt
    (#621): er ist dort die letzte Spur des Zeitraums. Gelöscht wird er, sobald ein neuer
    Urlaub ihn überdeckt (`plan_vacation_sync`)."""
    return {"name": period["name"], "from": "", "to": "", "days": {},
            "gcal_event_id": period["gcal_event_id"], "modified_at": period["modified_at"],
            "deleted": True, KEEP_EVENT: True}


class VacationStore:
    def __init__(self, filepath: str = "vacations.json",
                 lock: threading.RLock | None = None) -> None:
        self.filepath = filepath
        # Geteilter Daten-Lock (Audit H1/H2) — siehe storage.py.
        self._lock = lock if lock is not None else threading.RLock()
        self._data: dict[str, Vacation] = {}
        self._repair = LoadRepair(filepath)
        self._load()

    @property
    def repair_notice(self) -> RepairNotice | None:
        """Gesetzt, wenn `_load` etwas repariert hat; die App zeigt das einmal an."""
        return self._repair.notice

    def _load(self) -> None:
        """Lädt und repariert (#486): eine unbrauchbare Datei kommt in Quarantäne
        (`LoadRepair.load_object`; sonst überschriebe das nächste Speichern sie ohne
        Sicherung); unbrauchbare Perioden entfallen, die übrigen werden repariert
        (`_repaired_period`). Danach sichern und zurückschreiben (`LoadRepair.heal`)."""
        data = self._repair.load_object()
        if data is None:
            self._data = {}
            return
        now = utc_now_iso()
        self._data = {}
        dropped = kept = repaired = zeroed = outside = 0
        for pid, period in data.items():
            result = (_repaired_period(period, now)
                      if isinstance(period, dict) and not has_surrogate(pid)
                      else _Repaired(None, dropped=True))
            if result.period is not None:
                self._data[pid] = result.period
            if result.dropped:
                dropped += 1
                kept += result.period is not None
                continue
            zeroed += result.zeroed
            outside += result.outside
            repaired += not same_json(result.period, period)
        if dropped or repaired:
            events = f" ({kept} Termin(e) davon bleiben im Google Kalender)" if kept else ""
            self._repair.heal(f"{dropped} Urlaub(e) ohne Objektform oder gültigen Zeitraum "
                              f"verworfen{events}, "
                              f"{zeroed} Tageswert(e) auf 0 gesetzt, "
                              f"{outside} Tag(e) außerhalb des Zeitraums verworfen, "
                              f"{repaired} Urlaub(e) mit unbrauchbaren Werten repariert",
                              self._save_to_disk)

    def _save_to_disk(self) -> None:
        self._repair.write(lambda: atomic_write_json(self.filepath, self._data))

    @staticmethod
    def _copy(period: Vacation) -> Vacation:
        """Kopie mit eigenem `days`-Dict.

        Eine flache `dict(period)`-Kopie teilte das verschachtelte `days` mit
        dem Store — der Urlaubs-Dialog bearbeitet genau dieses Dict, und eine
        Mutation am zurückgegebenen Record landete damit direkt im Speicher
        des Stores, ohne `_save_to_disk`: Speicher und Platte liefen
        auseinander.
        """
        return {**period, "days": dict(period.get("days", {}))}

    def get_all(self) -> dict[str, Vacation]:
        """Lebende Perioden — für die UI."""
        with self._lock:
            return {pid: self._copy(p) for pid, p in self._data.items()
                    if not p.get("deleted")}

    def get_all_raw(self) -> dict[str, Vacation]:
        """Komplette Objekte inkl. gcal_event_id und Tombstones — für den
        Reconcile."""
        with self._lock:
            return {pid: self._copy(p) for pid, p in self._data.items()}

    def get(self, period_id: str) -> Vacation | None:
        with self._lock:
            period = self._data.get(period_id)
            if period is None or period.get("deleted"):
                return None
            return self._copy(period)

    def save(self, period_id: str | None, name: str, date_from: str,
             date_to: str, days: dict[str, int]) -> str:
        """Legt eine Periode an oder überschreibt sie. Liefert die period_id.

        Wirft ValueError, wenn der Zeitraum eine andere lebende Periode
        schneidet — zwei überlappende Urlaube wären im Kalender nicht mehr
        eindeutig einer Periode zuzuordnen (`period_for_date`).

        Wirft ValueError bei `date_to < date_from`. Der Store schützt sich
        hier selbst, statt sich auf die Dialog-Validierung zu verlassen: ein
        Record mit vertauschtem Bereich hätte ein leeres `days` (siehe
        `expand_days`), wäre im Kalender unsichtbar (`period_for_date` matcht
        nie) und ließe sich nur noch über die Verwaltungsliste finden — ein
        stiller Zombie.

        Eine bereits vergebene `gcal_event_id` wird übernommen: das Bearbeiten
        soll das vorhandene Kalender-Event verschieben, nicht ein zweites
        anlegen.
        """
        with self._lock:
            if date_to < date_from:
                raise ValueError("Das Bis-Datum liegt vor dem Von-Datum.")
            collision = periods_overlap(self._data, period_id, date_from, date_to)
            if collision is not None:
                raise ValueError(
                    f"Der Zeitraum überschneidet sich mit dem Urlaub "
                    f"„{collision}“. Bearbeite stattdessen diesen Urlaub, "
                    f"wenn du ihn verlängern willst.")
            pid = period_id
            if pid is None:
                # Nur für NEUE Perioden würfeln. Auch gegen Tombstones
                # prüfen — deren ID ist noch vergeben, bis der Reconcile sie
                # einlöst.
                pid = secrets.token_hex(4)
                while pid in self._data:
                    pid = secrets.token_hex(4)
            existing = self._data.get(pid) or {}
            self._data[pid] = {
                "name": name,
                "from": date_from,
                "to": date_to,
                "days": {d: int(m) for d, m in days.items()},
                "gcal_event_id": existing.get("gcal_event_id"),
                "modified_at": utc_now_iso(),
                "deleted": False,
            }
            self._save_to_disk()
            return pid

    def delete(self, period_id: str) -> None:
        """Löscht eine Periode.

        Ein Tombstone entsteht NUR, wenn die Periode ein Kalender-Event trägt
        — nur dann gibt es draußen etwas aufzuräumen, und nur dann kann ihn
        jemand einlösen (`reconcile_vacations`). Ohne `gcal_event_id` wird der
        Record direkt entfernt.

        Das ist der Unterschied zu `reservations.py`, das immer einen
        Tombstone schreibt: Reservierungen SIND an den Kalender-Sync
        gekoppelt, Urlaub ist es bewusst nicht. Ein bedingungsloser Tombstone
        wäre auf jedem Rechner ohne Google unsterblich — `vacations.json`
        wüchse mit jedem gelöschten Urlaub monoton weiter, ohne dass je ein
        Pfad ihn einlöst. `src/CLAUDE.md` verlangt für jeden neuen
        Tombstone-Erzeuger genau diese Unterscheidung.

        Rest-Risiko, bewusst akzeptiert und in `src/CLAUDE.md` dokumentiert:
        wurde eine Periode gepusht und der Kalender-Sync danach abgeschaltet,
        bleibt ihr Tombstone liegen, bis der Sync wieder läuft.
        """
        with self._lock:
            existing = self._data.get(period_id)
            if existing is None:
                return
            if not existing.get("gcal_event_id"):
                del self._data[period_id]
            else:
                self._data[period_id] = {
                    **existing,
                    "days": {},
                    "modified_at": utc_now_iso(),
                    "deleted": True,
                }
            self._save_to_disk()

    def apply_reconciled(self, reconciled: dict[str, Vacation]) -> None:
        """Ersetzt den kompletten Stand durch das Reconcile-Ergebnis. Wirft
        ValueError, wenn ein Eintrag Pflichtfelder vermissen lässt — analog
        Storage.apply_merge."""
        with self._lock:
            for pid, period in reconciled.items():
                missing = _REQUIRED_VACATION_KEYS - period.keys()
                if missing:
                    raise ValueError(
                        f"apply_reconciled: entry {pid!r} missing keys "
                        f"{sorted(missing)}")
            self._data = {pid: dict(p) for pid, p in reconciled.items()}
            self._save_to_disk()

    def day_minutes(self) -> dict[str, int]:
        """Flache Sicht {ISO: minutes} über alle lebenden Perioden.

        DIE Schnittstelle zum Bericht: darauf läuft `report.filter_period`
        unverändert, weil sie dieselbe Form hat wie der Entries-Snapshot.
        Wird bei jedem Aufruf neu gebaut — bei realistischen Datenmengen
        billiger als ein zu pflegender Cache, und der Store bleibt gegenüber
        der UI zustandsfrei.
        """
        with self._lock:
            out: dict[str, int] = {}
            for period in self._data.values():
                if period.get("deleted"):
                    continue
                days = period.get("days")
                if not isinstance(days, dict):
                    # Beschädigte Datei (z.B. von Hand bearbeitet): die Periode
                    # liefert keine Tage, statt jeden Bericht und jede
                    # Auswertung der API mit einem 500 zu sprengen.
                    _log.warning("Urlaub: Periode %r ohne lesbare Tage übersprungen",
                                 period.get("id"))
                    continue
                for day, minutes in days.items():
                    out[day] = minutes
            return out

    def period_for_date(self, date_str: str) -> Vacation | None:
        """Die Periode, die diesen Tag abdeckt, um ihre `id` ergänzt — oder
        None. Perioden überschneiden sich nicht (siehe `save`), es kann also
        höchstens eine sein."""
        with self._lock:
            return period_for_day(
                {pid: p for pid, p in self._data.items() if not p.get("deleted")},
                date_str)
