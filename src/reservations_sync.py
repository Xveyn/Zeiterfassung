# src/reservations_sync.py
"""Reservierungs-Abgleich mit dem Google Kalender (Slot-Modell).

Jeder Reservierungs-Slot ↔ ein Kalender-Event (Matching über gcal_event_id).
`merge_reservations()` ist eine pure LWW-Merge-Funktion (kein I/O): pro Datum
entscheidet `modified_at` (App autoritativ bei Gleichstand), ob die lokalen
Slots oder die Remote-Events gewinnen. `reconcile_reservations()` orchestriert
pull → merge → push und schreibt neue event_ids pro Slot zurück.
"""

import contextlib

from src.reservations import UNKNOWN_STAMP, fit_pause, normalize_pause
from src.time_utils import is_utc_stamp, utc_now_iso


def _slot_from_event(ev, reminder_minutes=None):
    """Reservierungs-Slot aus einem geparsten Kalender-Event.

    `reminder_minutes` kommt aus dem lokalen Slot mit derselben event_id — der
    Kalender kennt das Feld nicht, es würde beim Remote-gewinnt-Merge sonst
    verloren gehen. Die Pause kommt aus dem Event (fehlende Property = 0; eine Pause, die
    die Zeitspanne nicht unterschreitet, wird 0).
    """
    return {
        "start": ev["start"], "end": ev["end"],
        "kategorie": ev.get("kategorie", ""), "gcal_event_id": ev["event_id"],
        "send_reminder_minutes": reminder_minutes,
        "pause": fit_pause(ev.get("pause"), ev["start"], ev["end"]),
    }


def _plan_fields(date, s, modified_at):
    """Gemeinsame Felder eines create/update-Plan-Eintrags. `pause` steht nur
    bei > 0 darin (Pause 0 = Eigenschaft fehlt am Termin)."""
    item = {
        "date": date, "start": s["start"], "end": s["end"],
        "kategorie": s.get("kategorie", ""), "modified_at": modified_at,
    }
    pause = normalize_pause(s.get("pause"))
    if pause > 0:
        item["pause"] = pause
    return item


def _reminders_by_event_id(local):
    """{event_id: send_reminder_minutes} aus den lokalen Slots.

    Zuordnung über die Event-ID und NICHT über die Position: in _adopt_remote
    entsteht die neue Slot-Liste in der Reihenfolge, in der Google die Events
    liefert — die hat mit der lokalen Slot-Reihenfolge nichts zu tun.
    """
    if local is None:
        return {}
    out = {}
    for slot in local.get("slots", []):
        event_id = slot.get("gcal_event_id")
        minutes = slot.get("send_reminder_minutes")
        if event_id and minutes is not None:
            out[event_id] = minutes
    return out


def _adopt_remote(date, remotes, merged, imported_dates, local=None):
    """Remote gewinnt: die Slots des Tages = die Remote-Events. Ein lokal
    gesetzter Erinnerungs-Marker wandert über die event_id mit. Die Pause
    nicht: der Termin ist maßgeblich, eine fehlende Property heißt 0 (jede
    lokale Pause-Änderung stempelt neu, ein neuerer Termin ohne Property ist
    also ein neuerer Stand ohne Pause)."""
    reminders = _reminders_by_event_id(local)
    merged[date] = {
        "slots": [_slot_from_event(ev, reminders.get(ev["event_id"]))
                  for ev in remotes],
        # Ein Termin ohne gültige Property `modified_at` hat unbekanntes Alter; der
        # Tag hielte sonst einen Stempel, den die Lade-Reparatur für beschädigt hielte.
        "modified_at": max((ev["modified_at"] for ev in remotes if is_utc_stamp(ev["modified_at"])),
                           default=UNKNOWN_STAMP),
        "deleted": False,
    }
    imported_dates.add(date)


def _drops_missing(local, remotes, watermark, event_ids):
    """True, wenn ein schon übertragener Slot dieses Tages ohne Termin am Tag entfällt, statt
    ihn neu anzulegen (Fälle 4 und 5): der Kalender ist neuer, oder der Tag ist seit dem letzten
    Abgleich unverändert und es fehlen alle Termine oder nur einzelne. Trägt der Tag Termine,
    aber keiner seiner Slots findet seinen (auch an keinem anderen Tag, `event_ids`), spricht
    das nicht für eine einzelne Löschung."""
    if remotes and max(ev["modified_at"] for ev in remotes) > local["modified_at"]:
        return True
    if local["modified_at"] > watermark:
        return False
    return not remotes or any(s.get("gcal_event_id") in event_ids for s in local["slots"])


def _moved_event_ids(local_raw, remote_by_date, watermark):
    """Termine, die in Google auf einen anderen Tag verschoben wurden und deren Slot seinen
    alten Tag verlässt: am neuen Tag wird er übernommen, sonst verschwände er ganz."""
    day_of = {ev["event_id"]: date for date, evs in remote_by_date.items() for ev in evs}
    return {
        s["gcal_event_id"]
        for date, local in local_raw.items() if not local.get("deleted")
        for s in local["slots"]
        if s.get("gcal_event_id") and day_of.get(s["gcal_event_id"], date) != date
        and _drops_missing(local, remote_by_date.get(date, []), watermark, day_of)
    }


def _merge_one_date(date, local, remotes, watermark, merged, plan, imported_dates,
                    event_ids, moved_ids):
    """Mergt einen einzelnen Tag (Slot-Ebene). Mutiert `merged`/`plan`/`imported_dates`.

    local   — Reservierungs-Record {slots, modified_at, deleted} oder None
    remotes — Liste geparster Kalender-Events dieses Tages (evtl. leer)
    event_ids — Termine aller Tage
    moved_ids — Termine, die von einem anderen Tag hierher verschoben wurden
    """
    is_tombstone = local is not None and local.get("deleted")
    local_mod = local["modified_at"] if local is not None else None
    remote_mod = max((ev["modified_at"] for ev in remotes), default=None)

    # Fall 1: nichts vorhanden.
    if local is None and not remotes:
        return

    # Fall 2: nur remote → als Slots übernehmen.
    if local is None:
        _adopt_remote(date, remotes, merged, imported_dates)
        return

    # Fall 3: lokaler Tombstone.
    if is_tombstone:
        if not remotes:
            return  # Tombstone fällt weg.
        # Garantiert gesetzt: Tombstone -> local vorhanden -> local_mod; remotes
        # nicht leer -> remote_mod nicht None.
        assert local_mod is not None and remote_mod is not None
        if local_mod >= remote_mod:
            for ev in remotes:
                plan["delete"].append({"event_id": ev["event_id"]})
            return  # Löschung gewinnt.
        _adopt_remote(date, remotes, merged, imported_dates, local)  # Remote-Update jünger.
        return

    # Fall 4: lokal (echt), keine Remote-Events.
    if not remotes:
        # Ohne Termin-ID kennt der Tag keinen Termin, den jemand im Kalender gelöscht haben
        # könnte (die ID entsteht erst beim Übertragen). Allein am Watermark gemessen ginge er
        # verloren, wenn der letzte Abgleich mit vorgehender Uhr lief (#657).
        never_pushed = (bool(local["slots"])
                        and not any(s.get("gcal_event_id") for s in local["slots"]))
        if local_mod > watermark or never_pushed:
            merged[date] = {
                "slots": [dict(s) for s in local["slots"]],
                "modified_at": local_mod, "deleted": False,
            }
            for i, s in enumerate(local["slots"]):
                plan["create"].append({
                    "slot_index": i, **_plan_fields(date, s, local_mod),
                })
        # sonst: war beim letzten Sync da, remote jetzt weg → verwerfen.
        return

    # Fall 5: lokal (echt) + Remote-Events.
    # Garantiert gesetzt: Fall 2 hat local=None abgefangen -> local_mod; Fall 4
    # hat leere remotes abgefangen -> remote_mod nicht None.
    assert local_mod is not None and remote_mod is not None
    if remote_mod > local_mod:
        _adopt_remote(date, remotes, merged, imported_dates, local)
        return

    # Lokal gewinnt (inkl. Gleichstand — App autoritativ): Slots ↔ Events über
    # gcal_event_id matchen.
    remote_by_id = {ev["event_id"]: ev for ev in remotes}
    matched_ids = set()
    merged_slots = []
    # Fehlt der Termin eines schon übertragenen Slots und ist der Tag seit dem letzten Abgleich
    # unverändert, wurde er im Kalender gelöscht (dort oder von einem anderen Gerät): der Slot
    # entfällt wie in Fall 4 der ganze Tag. Neu angelegt löschte ihn das andere Gerät wieder,
    # endlos.
    drop_missing = _drops_missing(local, remotes, watermark, event_ids)
    for s in local["slots"]:
        eid = s.get("gcal_event_id")
        slot_copy = dict(s)
        if eid and eid in remote_by_id:
            matched_ids.add(eid)
            ev = remote_by_id[eid]
            # Die Pause des Termins so lesen wie `_slot_from_event`: passt sie nicht in den
            # (evtl. gekürzten) Slot, ist die lokale 0 keine Änderung.
            if (s["start"] != ev["start"] or s["end"] != ev["end"]
                    or s.get("kategorie", "") != ev.get("kategorie", "")
                    or normalize_pause(s.get("pause"))
                    != fit_pause(ev.get("pause"), ev["start"], ev["end"])):
                plan["update"].append({
                    "event_id": eid, **_plan_fields(date, s, local_mod),
                })
        elif eid and drop_missing:
            continue
        else:
            # Neuer Slot (noch kein Event oder verwaiste id) → create.
            slot_copy["gcal_event_id"] = None
            plan["create"].append({
                "slot_index": len(merged_slots), **_plan_fields(date, s, local_mod),
            })
        merged_slots.append(slot_copy)

    # Remote-Events ohne lokalen Slot → löschen, außer sie wurden hierher verschoben.
    for ev in remotes:
        if ev["event_id"] in matched_ids:
            continue
        if ev["event_id"] in moved_ids:
            merged_slots.append(_slot_from_event(ev))
            imported_dates.add(date)
        else:
            plan["delete"].append({"event_id": ev["event_id"]})

    merged[date] = {"slots": merged_slots, "modified_at": local_mod, "deleted": False}


def merge_reservations(local_raw, remote_events, watermark):
    """Pure Merge zwischen lokalen Reservierungs-Records und Kalender-Events.

    local_raw:     {date: {slots: [{start,end,kategorie,gcal_event_id}],
                           modified_at, deleted}}
    remote_events: Liste von {date, start, end, kategorie, modified_at, event_id}
    watermark:     last_calendar_sync_at (ISO-String, "" beim Erststart)

    Liefert {"merged": {...}, "plan": {"create": [...], "update": [...],
    "delete": [...]}, "imported_dates": [...]}.
    imported_dates: sortierte Liste der Daten, an denen Remote-Events lokal
    übernommen wurden (echter Kalender-Import, siehe _adopt_remote) — für
    den nachgelagerten Wochenlimit-Check (weekly_limit.py, #98). Lokal-
    gewinnt-Fälle (pushen nur zu Google) zählen NICHT als Import, ein hierher
    verschobener Termin schon.
    """
    plan = {"create": [], "update": [], "delete": []}
    imported_dates = set()

    remote_by_date = {}
    for ev in remote_events:
        remote_by_date.setdefault(ev["date"], []).append(ev)

    event_ids = {ev["event_id"] for ev in remote_events}
    moved_ids = _moved_event_ids(local_raw, remote_by_date, watermark)
    merged = {}
    for date in set(local_raw.keys()) | set(remote_by_date.keys()):
        _merge_one_date(
            date, local_raw.get(date), remote_by_date.get(date, []),
            watermark, merged, plan, imported_dates, event_ids, moved_ids,
        )
    return {"merged": merged, "plan": plan, "imported_dates": sorted(imported_dates)}


def never_reconciled(settings):
    """True, wenn dieser Rechner nie mit einem Google Kalender abgeglichen hat:
    gcal ist aus UND es gab nie einen Reconcile."""
    return (not settings.get("gcal_enabled")
            and not (settings.get("last_calendar_sync_at") or ""))


def drop_orphan_reservation_tombstones(store, settings):
    """Verwirft Reservierungs-Tombstones ohne Kalender-Partner. Liefert die
    Anzahl (0 = No-op).

    Gegenstück zu sync.drop_orphan_tombstones (Audit N6). Ein Reservierungs-
    Tombstone steuert genau eine Sache: dass der Reconcile das zugehörige
    Kalender-Event löscht (`_merge_one_date`, Fall 3 — ohne Remote-Events
    fällt er dort auch weg). Ohne gcal läuft dieser Reconcile nie, der
    Tombstone bleibt also für immer liegen und wird nie eingelöst.

    Eng bedingt wie beim Storage: gcal AUS reicht nicht — wer den Abgleich
    abschaltet, dessen Kalender enthält die Events weiter, und der Tombstone
    ist die einzige Spur, dass sie beim Wiedereinschalten weg müssen.
    """
    if not never_reconciled(settings):
        return 0
    raw = store.get_all_raw()
    kept = {k: v for k, v in raw.items() if not v.get("deleted")}
    dropped = len(raw) - len(kept)
    if dropped:
        store.apply_reconciled(kept)
    return dropped


def reconcile_reservations(service, calendar_id, store, settings, data_lock=None):
    """Voller Kalender-Abgleich: pull → merge → push.

    Mutiert store und settings. Wirft bei Netz-/API-Fehlern weiter — der Caller
    entscheidet, ob still geloggt oder als Messagebox gezeigt wird.

    data_lock: optionaler geteilter Store-Lock (Audit H1/H2, angrenzend) —
    klammert Rebase → apply_reconciled → Watermark atomar gegen parallele
    UI-Saves. Die gcal-Netzwerk-Calls davor laufen bewusst ungelockt.

    Liefert {"imported_dates": [...]} — die Daten, an denen in diesem Lauf
    Reservierungs-Slots aus dem Kalender importiert wurden (siehe
    merge_reservations), für den nachgelagerten Wochenlimit-Check (#98).
    """
    from src import gcal

    watermark = settings.get("last_calendar_sync_at") or ""
    local_snapshot = store.get_all_raw()
    remote_events = gcal.list_app_events(service, calendar_id)
    result = merge_reservations(local_snapshot, remote_events, watermark)
    merged, plan, imported_dates = result["merged"], result["plan"], result["imported_dates"]

    for item in plan["delete"]:
        gcal.delete_event(service, calendar_id, item["event_id"])

    for item in plan["update"]:
        gcal.update_event(
            service, calendar_id, item["event_id"],
            item["date"], item["start"], item["end"],
            item["kategorie"], item["modified_at"], item.get("pause", 0),
        )

    for item in plan["create"]:
        event_id = gcal.create_event(
            service, calendar_id,
            item["date"], item["start"], item["end"],
            item["kategorie"], item["modified_at"], item.get("pause", 0),
        )
        merged[item["date"]]["slots"][item["slot_index"]]["gcal_event_id"] = event_id

    # Rebase: Reservierungen, die seit dem Snapshot lokal gespeichert/geändert
    # wurden (paralleler Reconcile / User-Save während des Netzwerkteils),
    # dürfen nicht durch den apply_reconciled-Replace verloren gehen.
    # Rebase + Replace + Watermark laufen atomar unter dem Daten-Lock —
    # zwischen Rebase-Read und Replace kann so kein weiterer Save landen.
    with (data_lock if data_lock is not None else contextlib.nullcontext()):
        for date, entry in store.get_all_raw().items():
            snap = local_snapshot.get(date)
            if snap is None or entry.get("modified_at", "") > snap.get("modified_at", ""):
                merged[date] = entry

        store.apply_reconciled(merged)
        settings.set("last_calendar_sync_at", utc_now_iso())
    return {"imported_dates": imported_dates}
