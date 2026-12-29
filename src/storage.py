# pyright: reportOptionalMemberAccess=true
from __future__ import annotations

import datetime
import logging
import os
import threading
from typing import Any

from src.json_store import LoadRepair, RepairNotice, atomic_write_json, has_surrogate, scrub_surrogates
from src.slot_notes import bump_stamp, effective_slots, has_key, notes_from_slots, notes_of, with_notes
from src.time_utils import is_utc_stamp, utc_now_iso

# JSON-getragene Records (Audit N8): ein Slot {start, end, pause, kategorie};
# ein Entry {slots, modified_at, device_id, deleted}, dazu `notes` ({start: Notiz}),
# wenn der Tag Notizen hat oder hatte, bei einem Tombstone als `{}`; der Store hält
# {ISO-Datum: Entry}. Werte sind heterogen (str/int/bool/list/dict) → Any.
Slot = dict[str, Any]
Entry = dict[str, Any]

REQUIRED_ENTRY_KEYS = frozenset({"slots", "modified_at", "device_id", "deleted"})

log = logging.getLogger(__name__)

# Eine Pause über einen ganzen Tag hinaus ist kein Wert, sondern Müll.
MAX_PAUSE_MINUTES = 24 * 60

# So weit darf der bisherige Stempel eines Tages vorausliegen, damit eine Änderung ihn überbietet
# (dieselbe Spanne wie `mobile_sync.CLOCK_SKEW_LIMIT`).
MAX_CLOCK_LEAD = datetime.timedelta(minutes=15)


def _normalize_slot(slot: Slot) -> Slot:
    """Vervollständigt einen Ist-Zeit-Slot auf {start, end, pause, kategorie}.

    Fehlende `pause` → 0, fehlende `kategorie` → "" (= keine Kategorie,
    Verhalten wie vor der Migration). Storage validiert die Zeitwerte
    bewusst nicht (wie bisher) — das ist Sache der UI/Validierung (AP3)."""
    return {
        "start": slot.get("start"),
        "end": slot.get("end"),
        "pause": slot.get("pause", 0),
        "kategorie": slot.get("kategorie", ""),
    }


def sanitize_slot(slot: Any) -> Slot | None:
    """Ein wohlgeformter Ist-Zeit-Slot aus einem gespeicherten, oder `None`.

    Gespeicherte Slots sind Fremddaten: der Sync prüft nur, dass `slots` eine
    Liste ist, und eine Datei lässt sich von Hand ändern. Alles, was die Datei
    hergibt, läuft hier durch, bevor UI, Berichte und API es sehen:
    - Kein Objekt → `None` (der Slot entfällt).
    - `start`/`end` nur als Text, sonst `None` (`calculate_hours` zählt das 0).
    - `kategorie` nur als Text, sonst `""`.
    - `pause` eine ganze Zahl von 0 bis `MAX_PAUSE_MINUTES` (`30.0` zählt als 30),
      sonst `0`: `None`, Bool, Text, negativ, `inf`/`nan` und Riesen-Ints
      brächten sonst jede Rechnung damit zum Absturz.
    Weitere Schlüssel bleiben erhalten; das Original wird nie verändert."""
    if not isinstance(slot, dict):
        return None
    pause = slot.get("pause", 0)
    if isinstance(pause, float) and pause.is_integer():
        pause = int(pause)
    if isinstance(pause, bool) or not isinstance(pause, int) or not 0 <= pause <= MAX_PAUSE_MINUTES:
        pause = 0
    start, end, kategorie = slot.get("start"), slot.get("end"), slot.get("kategorie", "")
    clean = dict(slot)
    clean.update({
        "start": start if isinstance(start, str) else None,
        "end": end if isinstance(end, str) else None,
        "pause": pause,
        "kategorie": kategorie if isinstance(kategorie, str) else "",
    })
    return clean


def _change_stamp(previous: Any, now: str) -> str:
    """Stempel einer Änderung: `now`, mindestens aber eine Sekunde über dem bisherigen Stand
    des Tages, solange der höchstens `MAX_CLOCK_LEAD` voraus ist. Sonst verlöre die spätere
    Änderung, wenn die eigene Uhr gegenüber dem anderen Gerät nachgeht.

    Die Grenze fehlt bei den Reservierungen (`reservations._change_stamp`) und ist hier nötig:
    ein weit vorausliegender Stempel bliebe sonst über jede Änderung hinweg erhalten, und jede
    Änderung am Handy meldete bis dahin einen falschen Konflikt."""
    stamp = previous.get("modified_at") if isinstance(previous, dict) else None
    if not isinstance(stamp, str) or not is_utc_stamp(stamp) or not is_utc_stamp(now):
        return now
    limit = datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") + MAX_CLOCK_LEAD
    if stamp > limit.strftime("%Y-%m-%dT%H:%M:%SZ"):
        return now
    return max(now, bump_stamp(stamp) or "")


class Storage:
    def __init__(self, filepath: str = "zeiterfassung.json", device_id: str = "",
                 lock: threading.RLock | None = None) -> None:
        self.filepath = filepath
        self.device_id = device_id
        # Geteilter Daten-Lock (Audit H1/H2): main._start injiziert EINEN RLock in
        # die sechs Daten-Stores; ohne Injektion (Tests, Alt-Aufrufer) eigener Lock.
        # _load()/Migration laufen vor dem Teilen (single-threaded Boot) —
        # bewusst ungelockt.
        self._lock = lock if lock is not None else threading.RLock()
        self._data: dict[str, Entry] = {}
        self._repair = LoadRepair(filepath)
        self._load()

    @property
    def repair_notice(self) -> RepairNotice | None:
        """Gesetzt, wenn `_load` etwas repariert hat; die App zeigt das einmal an (#242)."""
        return self._repair.notice

    def _load(self) -> None:
        # Unparsebar oder kein Objekt (Liste, Text, Zahl): Quarantäne mit Hinweis, sonst
        # stürbe schon der Start in der Migration (`LoadRepair.load_object`).
        data = self._repair.load_object()
        if data is None:
            self._data = {}
            return
        self._data = data
        dropped = self._drop_non_object_entries()
        self._migrate_legacy_entries()
        repaired = self._repair_slot_structure()
        repaired_values = self._repair_entry_values()
        if dropped or repaired or repaired_values:
            self._repair.heal(f"{dropped} Eintrag/Einträge ohne Objektform, "
                              f"{repaired} Eintrag/Einträge mit kaputter Slot-Liste, "
                              f"{repaired_values} Eintrag/Einträge mit unbrauchbaren Metadaten/Zeichen",
                              self._save_to_disk)

    def _drop_non_object_entries(self) -> int:
        """Entfernt Tage, deren Wert kein Objekt ist (`null`, Text, Liste)."""
        bad = [day for day, entry in self._data.items() if not isinstance(entry, dict)]
        for day in bad:
            del self._data[day]
        return len(bad)

    def _repair_slot_structure(self) -> int:
        """Macht aus einer Nicht-Liste als `slots` eine leere Liste und wirft
        Nicht-Objekte aus der Liste. Nur die STRUKTUR: ungewöhnliche Werte in einem
        Slot (`pause: null`) bleiben roh liegen und werden an der Lese-Grenze
        (`sanitize_slot`) bereinigt, damit der Sync keine spontanen Änderungen sieht."""
        fixed = 0
        for entry in self._data.values():
            slots = entry.get("slots")
            if not isinstance(slots, list):
                entry["slots"] = []
                fixed += 1
                continue
            objects = [slot for slot in slots if isinstance(slot, dict)]
            if len(objects) != len(slots):
                entry["slots"] = objects
                fixed += 1
        return fixed

    def _repair_entry_values(self) -> int:
        """Metadaten und Zeichen, an denen spätere Schritte scheitern (#254):
        - `modified_at`/`device_id` kein Text → `""` (der Merge vergleicht sie mit
          `>`/`<`; `None` darin wirft einen `TypeError`, im Drive-Sync wie im
          Handy-Abgleich). `""` ist die kleinste Marke: der Eintrag verliert gegen jede
          andere Version, statt den Merge abzubrechen.
        - `deleted` vorhanden, aber kein Bool → nur ein echtes `True` löscht.
        - Lone Surrogate (JSON-Escape `\\ud800`) lädt als `str`, lässt sich aber nicht als
          UTF-8 schreiben: jeder spätere Schreibvorgang scheiterte. In Texten werden sie
          entfernt; ein Tag, dessen Schlüssel eines trägt, entfällt."""
        fixed = 0
        for day in [d for d in self._data if has_surrogate(d)]:
            del self._data[day]
            fixed += 1
        for entry in self._data.values():
            changed = False
            for key in ("modified_at", "device_id"):
                if key in entry and not isinstance(entry[key], str):
                    entry[key] = ""
                    changed = True
            if "deleted" in entry and not isinstance(entry["deleted"], bool):
                entry["deleted"] = entry["deleted"] is True
                changed = True
            scrubbed = scrub_surrogates(entry)
            if scrubbed != entry:
                entry.clear()
                entry.update(scrubbed)
                changed = True
            fixed += changed
        return fixed

    def _migrate_legacy_entries(self) -> None:
        """Rüstet Sync-Metadaten nach UND wrappt alte Ein-Eintrag-Tage in eine
        Slot-Liste. Idempotent: Einträge mit `slots` bleiben unangetastet,
        Einträge mit `modified_at` behalten ihre Metadaten.
        modified_at wird (für ganz alte Einträge ohne Metadaten) aus der
        File-mtime abgeleitet (best lower bound)."""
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
            # 1. Sync-Metadaten für ganz alte Einträge nachrüsten.
            if "modified_at" not in entry:
                entry["modified_at"] = fallback_modified_at
                entry["device_id"] = self.device_id
                entry.setdefault("deleted", False)
            # 2. Slot-Wrapping für Einträge im alten Ein-Eintrag-Schema.
            if "slots" not in entry:
                if entry.get("deleted"):
                    entry["slots"] = []
                else:
                    entry["slots"] = [{
                        "start": entry.get("start"),
                        "end": entry.get("end"),
                        "pause": entry.get("pause", 0),
                        "kategorie": "",
                    }]
                entry.pop("start", None)
                entry.pop("end", None)
                entry.pop("pause", None)
                entry.setdefault("device_id", self.device_id)
                entry.setdefault("deleted", False)

    def _save_to_disk(self) -> None:
        self._repair.write(lambda: atomic_write_json(self.filepath, self._data))

    @staticmethod
    def _user_shape(entry: Any) -> dict[str, Any]:
        """Reduziert ein Roh-Entry auf {slots: [...]} für UI-Caller.
        Liefert frische, bereinigte Kopien (`sanitize_slot`), damit Caller den
        internen Stand nicht mutieren und nie auf Fremddaten treffen, die ihre
        Rechnung zum Absturz bringen."""
        slots = entry.get("slots") if isinstance(entry, dict) else None
        if not isinstance(slots, list):
            return {"slots": []}
        clean = [c for c in map(sanitize_slot, slots) if c is not None]
        return {"slots": with_notes(clean, notes_of(entry))}

    def get_all(self) -> dict[str, dict[str, Any]]:
        """Liefert {date: {slots: [...]}} ohne Tombstones."""
        with self._lock:
            return {
                date: self._user_shape(entry)
                for date, entry in self._data.items()
                if isinstance(entry, dict) and not entry.get("deleted")
            }

    def get_all_raw(self) -> dict[str, Entry]:
        """Liefert die kompletten Eintragsobjekte inkl. Metadaten und Tombstones.
        Nur für den Sync-Pfad."""
        with self._lock:
            return dict(self._data)

    def get(self, date_str: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._data.get(date_str)
            if not isinstance(entry, dict) or entry.get("deleted"):
                return None
            return self._user_shape(entry)

    def _restore_day(self, date_str: str, previous: Entry | None) -> None:
        if previous is None:
            self._data.pop(date_str, None)
        else:
            self._data[date_str] = previous

    def _live_entry(self, slots: list[Slot], previous: Any, stamp: str,
                    notes_known: bool = False) -> Entry:
        """Der zu schreibende Eintrag: vier Felder je Slot, Notizen unter `notes`.

        Ein Slot ohne `notiz` erbt die des bisherigen lebenden Slots mit gleichem
        `start`. `notes` steht, wenn es Notizen gibt, der bisherige Eintrag den
        Schlüssel trug (auch ein Tombstone; Notizen vererbt er nicht) oder
        `notes_known` gesetzt ist."""
        alive = isinstance(previous, dict) and not previous.get("deleted")
        old = self._user_shape(previous)["slots"] if alive else []
        eff = effective_slots(slots, old)
        notes = notes_from_slots(eff)
        entry: Entry = {
            "slots": [_normalize_slot(s) for s in eff],
            "modified_at": stamp,
            "device_id": self.device_id,
            "deleted": False,
        }
        if notes or notes_known or has_key(previous):
            entry["notes"] = notes
        return entry

    def save(self, date_str: str, slots: list[Slot], *, notes_known: bool = False) -> None:
        """Speichert einen Tag. `notes_known` schreibt den Schlüssel `notes` auch dann,
        wenn der bisherige Stand ihn nicht trug (`sync.resolve_conflict`: Auflösung und
        gespeicherter Tag müssen im Schlüssel übereinstimmen)."""
        with self._lock:
            previous = self._data.get(date_str)
            self._data[date_str] = self._live_entry(slots, previous,
                                                    _change_stamp(previous, utc_now_iso()),
                                                    notes_known)
            try:
                self._save_to_disk()
            except BaseException:
                # Scheitert das Schreiben (Platte voll, Rechte, nicht kodierbares
                # Zeichen), darf der Speicher dem Stand der Platte nicht vorauslaufen:
                # sonst hält ein Retry den Tag für gespeichert, und jeder spätere
                # Save schriebe ihn unbemerkt mit.
                self._restore_day(date_str, previous)
                raise

    def delete(self, date_str: str, *, notes_known: bool = False) -> None:
        """Schreibt einen Tombstone; `notes_known` wie bei `save`."""
        with self._lock:
            if date_str not in self._data:
                return
            # Tombstone: behält die Zeile mit deleted=true, damit der Sync ein
            # Delete gegen ein veraltetes Save eines anderen Geräts durchsetzen kann.
            previous = self._data[date_str]
            tombstone: Entry = {
                "slots": [],
                "modified_at": _change_stamp(previous, utc_now_iso()),
                "device_id": self.device_id,
                "deleted": True,
            }
            # Der Schlüssel `notes` überlebt das Löschen: ein später neu angelegter
            # Tag trägt ihn dann, und der Merge liest ihn nicht als Stand eines
            # Schreibers, der nichts von Notizen weiß (sonst erbte er die alte Notiz).
            if notes_known or has_key(previous):
                tombstone["notes"] = {}
            self._data[date_str] = tombstone
            try:
                self._save_to_disk()
            except BaseException:
                self._restore_day(date_str, previous)   # Begründung: siehe save()
                raise

    def apply_merge(self, merged_entries: dict[str, Entry]) -> None:
        """Ersetzt den kompletten Storage-Stand durch das Merge-Ergebnis.
        merged_entries: {date: {slots, modified_at, device_id, deleted}}.
        Wirft ValueError, wenn ein Eintrag Pflichtfelder vermissen lässt."""
        with self._lock:
            for date, entry in merged_entries.items():
                missing = REQUIRED_ENTRY_KEYS - entry.keys()
                if missing:
                    raise ValueError(
                        f"apply_merge: entry {date!r} missing keys {sorted(missing)}"
                    )
            previous_data = self._data
            self._data = dict(merged_entries)
            try:
                self._save_to_disk()
            except BaseException:
                self._data = previous_data              # Begründung: siehe save()
                raise

    def save_many(self, updates: dict[str, dict[str, Any]]) -> None:
        """Mehrere Einträge in einem einzigen Disk-Write speichern.

        updates: {date_str: {"slots": [...]}}. Jeder Eintrag bekommt
        frische modified_at/device_id/deleted=False. Existierende Tombstones
        am selben Datum werden überschrieben.

        Leeres Dict ist No-op (kein Disk-Roundtrip).
        """
        if not updates:
            return
        with self._lock:
            previous_data = dict(self._data)
            now = utc_now_iso()
            for date_str, payload in updates.items():
                previous = self._data.get(date_str)
                self._data[date_str] = self._live_entry(
                    payload.get("slots", []), previous, _change_stamp(previous, now)
                )
            try:
                self._save_to_disk()
            except BaseException:
                self._data = previous_data              # Begründung: siehe save()
                raise
