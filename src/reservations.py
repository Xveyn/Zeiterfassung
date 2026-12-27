# pyright: reportOptionalMemberAccess=true
"""JSON-Persistenz der Reservierungen (geplante Arbeitszeiten).

Reservierungen sind ein eigenständiges Konzept neben den erfassten Ist-Zeiten
(`storage.py`). Sie werden über `gcal.py` / `reservations_sync.py` mit einem
Google Kalender abgeglichen — NICHT über die Drive-Multi-Device-Sync. Daher
fehlt hier (anders als bei `Storage`) das `device_id`-Feld.

Schema pro Tag (ISO-Datum als Schlüssel):
    {slots: [{start, end, kategorie, gcal_event_id, send_reminder_minutes, pause}],
     modified_at, deleted}
`gcal_event_id` ist None, bis der Slot erstmals in den Kalender gepusht wurde.
`send_reminder_minutes` ist None oder die Minuten vor Slot-Ende, zu denen an
das Verschicken der Arbeitszeiten erinnert wird — höchstens ein Slot pro Tag
trägt einen Wert.
`pause` ist die Pause in Minuten (ganze Zahl 0–1440, Default 0); ein fehlender
Schlüssel an einem eingehenden Slot heißt „nicht angegeben“, nicht 0 (s. `inherit_pause`).
Eine gelöschte Reservierung bleibt als Tombstone (deleted=True, slots=[])
erhalten, bis der Reconcile die zugehörigen Events entfernt hat.

Eine beschädigte Datei wird beim Laden gesichert und repariert (#486, `_load`).
"""

from __future__ import annotations

import datetime
import json
import os
import threading
from typing import Any

from src.json_store import LoadRepair, RepairNotice, atomic_write_json, same_json, scrub_surrogates
from src.slot_notes import bump_stamp
from src.time_utils import (
    clip_to_day, is_app_day, is_utc_stamp, parse_time, utc_now_iso, validate_entry,
)

# JSON-getragene Records (Audit N8): ein Slot {start, end, kategorie,
# gcal_event_id, send_reminder_minutes, pause}; ein Reservierungs-Record {slots, modified_at, deleted};
# der Store hält {ISO-Datum: Reservation}. Werte sind heterogen → Any.
Slot = dict[str, Any]
Reservation = dict[str, Any]

_REQUIRED_RESERVATION_KEYS = frozenset({"slots", "modified_at", "deleted"})

# Stempel eines Tages unbekannten Alters: verliert gegen jeden echten (Kalender, Handy).
UNKNOWN_STAMP = "1970-01-01T00:00:00Z"


def _normalize_reminder_minutes(value: Any) -> int | None:
    """Erinnerungs-Minuten am Reservierungs-Slot: int in [0, 120] oder None.

    Alles andere (bool, String, Ausreißer) wird zu None — dieselbe Toleranz,
    mit der der Store auch sonst korrupte Werte wegnormalisiert, statt beim
    Laden zu werfen.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= 120 else None


def normalize_pause(value: Any) -> int:
    """Pause in Minuten: int in [0, 1440]. Alles andere (bool, float, String,
    negativ, zu groß) wird zu 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 0 <= value <= 1440 else 0


def fit_pause(pause: Any, start: Any, end: Any) -> int:
    """`normalize_pause`, aber 0, wenn die Pause die Zeitspanne nicht unterschreitet.

    Für Pausen, die nicht aus einer geprüften Eingabe stammen (Kalendertermin,
    vererbter Wert): ein gekürzter Slot darf keine Pause tragen, die ihn für
    `validate_slots` ungültig macht."""
    value = normalize_pause(pause)
    if value == 0:
        return 0
    try:
        h1, m1 = (int(x) for x in str(start).split(":"))
        h2, m2 = (int(x) for x in str(end).split(":"))
    except ValueError:
        return value
    return value if value < (h2 * 60 + m2) - (h1 * 60 + m1) else 0


def inherit_pause(old_slots: list[Slot], new_slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Füllt `pause` an neuen Slots OHNE `pause`-Schlüssel: vom alten Slot
    gleichen Index, wenn `start` und `end` übereinstimmen, sonst 0. Slots mit
    `pause`-Schlüssel (auch 0) bleiben unverändert. Gibt neue Dicts zurück."""
    result: list[dict[str, Any]] = []
    for i, slot in enumerate(new_slots):
        if "pause" in slot:
            result.append(slot)
            continue
        pause = 0
        if i < len(old_slots):
            old = old_slots[i]
            if old.get("start") == slot.get("start") and old.get("end") == slot.get("end"):
                pause = fit_pause(old.get("pause"), slot.get("start"), slot.get("end"))
        result.append({**slot, "pause": pause})
    return result


def _integral(value: Any) -> Any:
    """`30.0` → `30`; alles andere unverändert (eine von Hand bearbeitete Datei)."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _repaired_slot(slot: Slot) -> Slot | None:
    """Ein gespeicherter Slot mit brauchbaren Werten, oder `None`, wenn er entfällt.

    Ohne lesbare Zeiten oder mit Ende nicht nach Beginn entfällt er: ein solcher Termin ließe
    den ganzen Kalender-Abgleich scheitern, und der Tages-Dialog speicherte den Tag nicht mehr.
    Liegt nur das Ende falsch und hat der Slot einen Kalendertermin, wird er gekürzt wie beim
    Import (`clip_to_day`, #623); ohne ihn löschte der Abgleich den Termin. Ein Wert falschen
    Typs wird zu seinem Leerwert; ein fehlender Schlüssel bleibt fehlend (ältere Dateien kennen
    `pause` und `send_reminder_minutes` nicht)."""
    if parse_time(slot.get("start")) is None or parse_time(slot.get("end")) is None:
        return None
    out = dict(slot)
    event_id = out.get("gcal_event_id")
    clipped = not validate_entry(out["start"], out["end"])[0]
    if clipped:
        if not (isinstance(event_id, str) and event_id):
            return None
        out["start"], out["end"] = clip_to_day(out["start"], out["end"])
    if "kategorie" in out and not isinstance(out["kategorie"], str):
        out["kategorie"] = ""
    if out.get("gcal_event_id") is not None and not isinstance(out["gcal_event_id"], str):
        out["gcal_event_id"] = None
    if "send_reminder_minutes" in out:
        out["send_reminder_minutes"] = _normalize_reminder_minutes(
            _integral(out["send_reminder_minutes"]))
    if "pause" in out:
        pause = _integral(out["pause"])
        out["pause"] = fit_pause(pause, out["start"], out["end"]) if clipped else normalize_pause(pause)
    return out


def _repair_stamp(watermark: object, now: str) -> str:
    """Stempel eines reparierten Tags ohne Kalendertermin (#622): knapp über dem letzten
    Kalender-Abgleich. So schlägt ein reparierter Tombstone seinen Termin noch (`_merge_one_date`,
    Fall 3), und eine seither gemachte Änderung vom Handy schlägt ihn, statt gegen die
    Reparaturzeit zu verlieren. `""` (nie abgeglichen): `UNKNOWN_STAMP`, jeder Stempel liegt
    darüber. `None` (Aufrufer ohne Abgleich-Stand) und ein unbrauchbarer Watermark — er kommt
    aus `settings.json` — ergeben `now`."""
    if watermark == "":
        return UNKNOWN_STAMP
    bumped = bump_stamp(watermark) if is_utc_stamp(watermark) else None
    return bumped if bumped is not None else now


def _change_stamp(previous: Reservation | None) -> str:
    """Stempel einer Änderung am Desktop: jetzt, mindestens aber eine Sekunde über dem bisherigen
    Stand des Tages (#641). Ging eine Uhr beim Speichern vor, liegt dieser Stand in der Zukunft, und
    mit „jetzt“ verlöre die Änderung im Kalender-Abgleich gegen seinen Termin. Wie am Handy (#565);
    ein unlesbarer Stempel zählt nicht."""
    now = utc_now_iso()
    stamp = (previous or {}).get("modified_at")
    bumped = bump_stamp(stamp) if is_utc_stamp(stamp) else None
    return max(now, bumped or "")


def _repaired_day(entry: Reservation, stamp: str) -> tuple[Reservation | None, int]:
    """(Tag, an dem kein Leser mehr scheitert, oder `None`; Zahl der verworfenen Slots).

    Ein lebender Tag, dem die Reparatur alle Slots nimmt, entfällt: markiert, aber nicht
    löschbar, und der Kalender-Abgleich löschte seine Termine (ohne ihn übernimmt er sie).
    `deleted` behält seine Bedeutung (ein wahrer Wert löschte schon vorher). `modified_at`
    ohne gültigen Stempel: mit Kalendertermin `UNKNOWN_STAMP` (der Termin trägt den Stand),
    sonst `stamp` (`_repair_stamp`) — nicht `""`, das gälte beim nächsten Laden wieder als Schaden."""
    out = scrub_surrogates(entry)
    slots = out.get("slots")
    if isinstance(slots, list):
        kept = [r for r in (_repaired_slot(s) for s in slots if isinstance(s, dict)) if r is not None]
        lost = len(slots) - len(kept)
    else:
        kept, lost = [], 0
    out["slots"] = kept
    out["deleted"] = bool(out.get("deleted"))
    if not out["deleted"] and not kept and (lost or not isinstance(slots, list)):
        return None, lost
    if not is_utc_stamp(out.get("modified_at")):
        has_event = any(isinstance(s.get("gcal_event_id"), str) and s["gcal_event_id"] for s in kept)
        out["modified_at"] = UNKNOWN_STAMP if has_event else stamp
    return out, lost


def _normalize_slot(slot: Slot) -> Slot:
    """Vervollständigt einen Reservierungs-Slot auf
    {start, end, kategorie, gcal_event_id, send_reminder_minutes, pause}.
    Fehlende `kategorie` → "", fehlende `gcal_event_id` → None, fehlende/
    ungültige `send_reminder_minutes` → None, fehlende/ungültige `pause` → 0."""
    return {
        "start": slot.get("start"),
        "end": slot.get("end"),
        "kategorie": slot.get("kategorie", ""),
        "gcal_event_id": slot.get("gcal_event_id"),
        "send_reminder_minutes": _normalize_reminder_minutes(
            slot.get("send_reminder_minutes")),
        "pause": normalize_pause(slot.get("pause")),
    }


class ReservationStore:
    def __init__(self, filepath: str = "reservations.json",
                 lock: threading.RLock | None = None, *,
                 calendar_watermark: object = None) -> None:
        """`calendar_watermark`: `last_calendar_sync_at` aus den Einstellungen, nur für den
        Stempel reparierter Tage beim Laden (`_repair_stamp`)."""
        self.filepath = filepath
        # Geteilter Daten-Lock (Audit H1/H2) — siehe storage.py.
        self._lock = lock if lock is not None else threading.RLock()
        self._data: dict[str, Reservation] = {}
        self._repair = LoadRepair(filepath)
        self._load(calendar_watermark)

    @property
    def repair_notice(self) -> RepairNotice | None:
        """Gesetzt, wenn `_load` etwas repariert hat; die App zeigt das einmal an."""
        return self._repair.notice

    def _load(self, calendar_watermark: object = None) -> None:
        """Lädt und repariert (#486): eine unbrauchbare Datei kommt in Quarantäne
        (`LoadRepair.load_object`); Tage ohne Objektform oder Datum der Jahre 2000–2100
        entfallen, die übrigen werden repariert (`_repaired_day`). Danach sichern und
        zurückschreiben (`LoadRepair.heal`)."""
        data = self._repair.load_object()
        if data is None:
            self._data = {}
            return
        self._data = {d: e for d, e in data.items() if is_app_day(d) and isinstance(e, dict)}
        dropped_days = len(data) - len(self._data)
        self._migrate_legacy_reservations()
        stamp = _repair_stamp(calendar_watermark, utc_now_iso())
        repaired = dropped_slots = 0
        for date, entry in list(self._data.items()):
            clean, lost = _repaired_day(entry, stamp)
            dropped_slots += lost
            if clean is None:
                del self._data[date]
                dropped_days += 1
            elif not same_json(clean, entry):
                self._data[date] = clean
                repaired += 1
        if dropped_days or dropped_slots or repaired:
            self._repair.heal(
                f"{dropped_days} Tag(e) ohne Objektform, gültiges Datum oder lesbaren Slot verworfen, "
                f"{dropped_slots} Slot(s) ohne lesbare Zeiten oder mit Ende nicht nach dem Beginn verworfen, "
                f"{repaired} Tag(e) mit unbrauchbaren Werten repariert", self._save_to_disk)

    def _migrate_legacy_reservations(self) -> None:
        """Wrappt alte Ein-Reservierung-Tage in eine Slot-Liste. Idempotent:
        Einträge mit `slots` bleiben unangetastet. modified_at/deleted werden
        nur gesetzt, falls sie fehlen (alte Dateien tragen sie i.d.R. bereits);
        Fallback ist die File-mtime (best lower bound)."""
        try:
            mtime = os.path.getmtime(self.filepath)
        except OSError:
            mtime = None
        fallback_modified_at = (
            datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ")
            if mtime is not None
            else utc_now_iso()
        )
        for _date, entry in list(self._data.items()):
            if not isinstance(entry, dict):
                continue
            if "slots" in entry:
                continue
            if entry.get("deleted"):
                entry["slots"] = []
            else:
                entry["slots"] = [{
                    "start": entry.get("start"),
                    "end": entry.get("end"),
                    "kategorie": "",
                    "gcal_event_id": entry.get("gcal_event_id"),
                    "send_reminder_minutes": None,
                    "pause": 0,
                }]
            entry.pop("start", None)
            entry.pop("end", None)
            entry.pop("gcal_event_id", None)
            entry.setdefault("modified_at", fallback_modified_at)
            entry.setdefault("deleted", False)

    def _save_to_disk(self) -> None:
        self._repair.write(lambda: atomic_write_json(self.filepath, self._data))

    @staticmethod
    def _user_shape(entry: Reservation) -> dict[str, Any]:
        """User-Shape: Slots ohne das interne Feld gcal_event_id.

        `send_reminder_minutes` ist dagegen Teil der User-Shape: der
        Tages-Dialog zeigt es an, und der Teil-Lösch-Pfad in ui.py speichert
        die verbleibenden Slots aus genau dieser Shape zurück — fehlte das
        Feld hier, ginge die Markierung beim Löschen eines anderen Slots
        verloren. Gleiches gilt für `pause`.
        """
        return {"slots": [
            {"start": s.get("start"), "end": s.get("end"),
             "kategorie": s.get("kategorie", ""),
             "send_reminder_minutes": s.get("send_reminder_minutes"),
             "pause": normalize_pause(s.get("pause"))}
            for s in entry.get("slots", [])
        ]}

    def get_all(self) -> dict[str, dict[str, Any]]:
        """{date: {slots: [...]}} ohne Tombstones — für die UI."""
        with self._lock:
            return {
                date: self._user_shape(entry)
                for date, entry in self._data.items()
                if not entry.get("deleted")
            }

    def get_all_raw(self) -> dict[str, Reservation]:
        """Komplette Objekte inkl. Metadaten, gcal_event_id und Tombstones —
        für den Reconcile."""
        with self._lock:
            return dict(self._data)

    def get(self, date_str: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._data.get(date_str)
            if entry is None or entry.get("deleted"):
                return None
            return self._user_shape(entry)

    def stamp(self, date_str: str) -> str:
        """`modified_at` eines lebenden Tages, sonst `""`."""
        with self._lock:
            entry = self._data.get(date_str)
            if entry is None or entry.get("deleted"):
                return ""
            return str(entry.get("modified_at") or "")

    def save(self, date_str: str, slots: list[Slot]) -> None:
        """Legt die Reservierungs-Slots eines Tages an oder überschreibt sie.

        Dialog-Edits liefern Slots OHNE gcal_event_id. Damit der Reconcile die
        zugehörigen Kalender-Events aktualisiert statt sie zu löschen und neu
        anzulegen, übernehmen wir bestehende event_ids positionsweise vom
        vorherigen Stand. Eine explizit mitgelieferte gcal_event_id hat Vorrang;
        Zeilen über den Altbestand hinaus bleiben ohne id (→ neues Event).

        Ein unveränderter Tag behält seinen Stempel: der Tages-Dialog speichert die Reservierung
        bei jedem Speichern der Ist-Zeit mit, und ein neuer Stempel hieße „das Handy kennt sie nicht“."""
        with self._lock:
            previous = self._data.get(date_str)
            existing_slots = (previous or {}).get("slots", [])
            new_slots = []
            for i, s in enumerate(slots):
                ns = _normalize_slot(s)
                if ns["gcal_event_id"] is None and i < len(existing_slots):
                    ns["gcal_event_id"] = existing_slots[i].get("gcal_event_id")
                new_slots.append(ns)
            stamp = _change_stamp(previous)
            if (previous is not None and not previous.get("deleted")
                    and is_utc_stamp(previous.get("modified_at"))
                    and new_slots == [_normalize_slot(s) for s in existing_slots]):
                stamp = previous["modified_at"]
            self._data[date_str] = {
                "slots": new_slots,
                "modified_at": stamp,
                "deleted": False,
            }
            self._save_to_disk()

    def delete(self, date_str: str) -> None:
        """Tombstone schreiben (slots=[]). Der Reconcile entfernt die
        zugehörigen Kalender-Events über den vollständigen Event-Pull (AP7)."""
        with self._lock:
            if date_str not in self._data:
                return
            self._data[date_str] = {
                "slots": [],
                "modified_at": _change_stamp(self._data[date_str]),
                "deleted": True,
            }
            self._save_to_disk()

    @staticmethod
    def _phone_key(entry: Reservation) -> tuple[str, str]:
        """Ordnung für den LWW-Vergleich mit dem Handy: Zeitstempel, dann der Inhalt.
        Ohne den zweiten Teil entschiede bei gleicher Sekunde die Reihenfolge der
        Aufrufe (vgl. `sync._lww_key`). Nur Felder, die das Handy kennt (inkl. `pause`; ein fehlender
        Schlüssel zählt als 0): `gcal_event_id`
        und `send_reminder_minutes` gehören dem Desktop und zählen nicht."""
        slots = [{"start": s.get("start"), "end": s.get("end"),
                  "kategorie": s.get("kategorie", ""),
                  "pause": normalize_pause(s.get("pause"))} for s in entry.get("slots", [])]
        content = json.dumps({"slots": slots, "deleted": entry.get("deleted") is True},
                             sort_keys=True, ensure_ascii=False)
        return (str(entry.get("modified_at") or ""), content)

    def merge_phone(self, days: dict[str, Reservation], *, floor: str = "", ceiling: str = "",
                    now: str | None = None) -> bool:
        """Übernimmt vom Handy gesendete Tage per LWW. `days` ist bereits geprüft
        (`mobile_reservations.parse_reservations`). Ein Tag gewinnt nur mit einem
        **größeren** Schlüssel als der Desktop-Stand: dieselbe Anfrage zweimal mit demselben
        `floor` ist damit ein No-op, ohne Schreiben und ohne Kalender-Abgleich.

        Zwei Uhren, zwei Korrekturen (Review, wie `mobile_sync._phone_doc` bei den
        Ist-Zeiten): `floor` (das `last_pull_at` des Handys + 1 s) hebt einen älteren
        Stempel an — das Handy schickt nur Tage, die es seit dem Abgleich geändert hat,
        eine nachgehende Handy-Uhr darf die Änderung nicht gegen eine frühere
        Desktop-Version verlieren. Und ein gewonnener Tag bekommt mindestens den
        Empfangszeitpunkt (`now`) als Stempel: der Kalender-Abgleich verwirft einen schon
        übertragenen Tag ohne Termin, dessen Stempel nicht über seinem Watermark liegt
        (`reservations_sync._merge_one_date`, Fall 4), und eine offline gemachte Änderung
        käme sonst mit altem Stempel und ginge dort verloren.

        Ein **gelöschter** Tag mit einem Stempel hinter `ceiling` (Empfangszeit plus Toleranz;
        eine Uhr ging vor) sperrt den Tag nicht: eine neue Reservierung überbietet ihn um eine
        Sekunde. Die Antwort nennt gelöschte Tage nicht, das Handy kennt den Stempel also nicht
        und verlöre sonst still (#565). Einen lebenden Tag kennt es und überbietet ihn selbst.

        Slots erben `gcal_event_id` und `send_reminder_minutes` per Index (wie
        `save`); `pause` erbt ein Slot ohne `pause`-Schlüssel nur bei gleichem
        `start`/`end` (`inherit_pause`, vor dem LWW-Vergleich) — ein älteres Handy
        kennt die Pause nicht und darf sie nicht löschen. Ein Tombstone für einen unbekannten Tag wird verworfen: es gibt
        draußen nichts aufzuräumen. Geschrieben wird erst auf die Platte, dann in den
        Speicher — scheitert das Schreiben, bleibt der Stand unverändert.
        Liefert, ob sich etwas geändert hat."""
        with self._lock:
            merged = dict(self._data)
            changed = False
            received = now or utc_now_iso()
            for date, incoming in days.items():
                incoming = {**incoming, "modified_at": max(incoming["modified_at"], floor)}
                current = merged.get(date)
                if incoming.get("deleted") is not True:
                    incoming["slots"] = inherit_pause(
                        (current or {}).get("slots", []), incoming["slots"])
                if incoming.get("deleted") is True and current is None:
                    continue
                if (ceiling and current is not None and current.get("deleted") is True
                        and incoming.get("deleted") is not True
                        and is_utc_stamp(current["modified_at"]) and current["modified_at"] > ceiling):
                    outbid = bump_stamp(current["modified_at"])
                    incoming["modified_at"] = max(incoming["modified_at"], outbid or "")
                if current is not None and self._phone_key(incoming) <= self._phone_key(current):
                    continue
                if incoming.get("deleted") is True:
                    merged[date] = {"slots": [], "modified_at": max(incoming["modified_at"], received),
                                    "deleted": True}
                else:
                    old_slots = (current or {}).get("slots", [])
                    new_slots = []
                    for i, slot in enumerate(incoming["slots"]):
                        normalized = _normalize_slot(slot)
                        if i < len(old_slots):
                            normalized["gcal_event_id"] = old_slots[i].get("gcal_event_id")
                            normalized["send_reminder_minutes"] = _normalize_reminder_minutes(
                                old_slots[i].get("send_reminder_minutes"))
                        new_slots.append(normalized)
                    merged[date] = {"slots": new_slots, "modified_at": max(incoming["modified_at"], received),
                                    "deleted": False}
                changed = True
            if changed:
                self._repair.write(lambda: atomic_write_json(self.filepath, merged))
                self._data = merged
            return changed

    def apply_reconciled(self, reconciled: dict[str, Reservation]) -> None:
        """Ersetzt den kompletten Stand durch das Reconcile-Ergebnis.
        Wirft ValueError, wenn ein Eintrag Pflichtfelder vermissen lässt —
        analog zu Storage.apply_merge."""
        with self._lock:
            for date, entry in reconciled.items():
                missing = _REQUIRED_RESERVATION_KEYS - entry.keys()
                if missing:
                    raise ValueError(
                        f"apply_reconciled: entry {date!r} missing keys {sorted(missing)}"
                    )
            self._data = dict(reconciled)
            self._save_to_disk()


def reservations_active(store: Any, settings: Any) -> bool:
    """True, wenn Reservierungen angezeigt und bearbeitet werden dürfen: ein
    Store existiert UND der Nutzer hat sie eingeschaltet. Unabhängig vom
    Google-Kalender — der ist nur ein optionaler Abgleich."""
    return store is not None and bool(settings.get("reservations_enabled"))


def migrate_reservations_enabled(settings: Any) -> None:
    """Einmalige Umstellung beim Start: wer den Kalender-Abgleich an hatte, sah
    bisher Reservierungen und behält sie. Der Marker wird auch ohne
    Umstellung gesetzt — ein später bewusst ausgeschalteter Schalter wird nie
    wieder überschrieben."""
    if settings.get("reservations_migrated"):
        return
    updates: dict[str, Any] = {"reservations_migrated": True}
    if settings.get("gcal_enabled"):
        updates["reservations_enabled"] = True
    settings.set_many(updates)
