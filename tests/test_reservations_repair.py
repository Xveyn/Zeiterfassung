"""Beschädigte `reservations.json` (#486): sichern, reparieren, nie den Start oder einen Leser kosten.

Muster wie `test_storage_hardening.py`: Unbrauchbares wird nach einer Sicherung
(`<datei>.corrupt-<stamp>`) verworfen bzw. repariert und zurückgeschrieben. Anders als
dort werden auch die Werte schon beim Laden repariert: Reservierungen reisen nicht
per Drive-Sync, es gibt kein anderes Gerät, das eine spontane Änderung sähe."""

import datetime
import json
import os

import pytest

from src import mobile_reservations, reservations_sync
from src.json_store import RepairNotice
from src.reservations import ReservationStore
from src.time_utils import is_utc_stamp, utc_now_iso

DAY = "2030-01-07"
OTHER = "2030-01-08"
STAMP = "2029-12-01T10:00:00Z"


def slot(**over):
    return {"start": "09:00", "end": "12:00", "kategorie": "", "gcal_event_id": None,
            "send_reminder_minutes": None, "pause": 0, **over}


def day(**over):
    return {"slots": [slot()], "modified_at": STAMP, "deleted": False, **over}


def write(tmp_path, content):
    path = tmp_path / "reservations.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return str(path)


def backups(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir() if ".corrupt-" in p.name)


def on_disk(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --- Struktur ------------------------------------------------------------------------------------

@pytest.mark.parametrize("content", ["[]", "[1, 2]", '"text"', "42", "true", "{kaputt"])
def test_a_non_object_top_level_is_quarantined_and_the_store_starts_empty(tmp_path, content):
    path = write(tmp_path, content)

    store = ReservationStore(path)

    assert store.get_all() == {}
    assert not os.path.exists(path)
    (name,) = backups(tmp_path)
    assert (tmp_path / name).read_text(encoding="utf-8") == content
    assert store.repair_notice.backup_path == str(tmp_path / name)          # nicht still
    store.save(DAY, [slot()])
    assert ReservationStore(path).get(DAY) is not None


def test_days_without_object_form_or_date_are_dropped_with_a_backup(tmp_path):
    original = {DAY: day(), OTHER: None, "2030-01-09": [1, 2], "abc": day(),
                "2030-02-30": day(), "20300110": day(), "0001-01-01": day(), "9999-12-31": day(),
                "1999-12-31": day(), "2101-01-01": day()}
    path = write(tmp_path, original)

    store = ReservationStore(path)

    assert list(store.get_all()) == [DAY]
    (name,) = backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original
    assert list(on_disk(path)) == [DAY]                                       # geheilt


@pytest.mark.parametrize("slots", [5, None, "x", {"start": "09:00"}, ["x"], [{"start": "9h", "end": "17:00"}]])
def test_a_live_day_left_without_slots_is_dropped(tmp_path, slots):
    """Ein lebender Tag ohne Slots wäre in der Zelle markiert, aber nicht löschbar, und der
    Kalender-Abgleich löschte seine Termine. Ohne ihn übernimmt der Abgleich den Termin."""
    path = write(tmp_path, {DAY: day(slots=slots), OTHER: day()})

    store = ReservationStore(path)

    assert DAY not in store.get_all_raw()
    assert list(on_disk(path)) == [OTHER]
    assert len(backups(tmp_path)) == 1


def test_a_live_day_saved_without_slots_is_no_repair(tmp_path):
    content = json.dumps({DAY: day(slots=[])})
    path = write(tmp_path, content)

    store = ReservationStore(path)

    assert store.get(DAY) == {"slots": []}
    assert store.repair_notice is None
    assert (tmp_path / "reservations.json").read_text(encoding="utf-8") == content


def test_a_day_dropped_by_the_repair_is_adopted_from_the_calendar(tmp_path):
    path = write(tmp_path, {DAY: day(slots=[slot(start="9h", end="17:00", gcal_event_id="evA")])})
    event = {"date": DAY, "start": "09:00", "end": "17:00", "kategorie": "", "modified_at": STAMP,
             "event_id": "evA"}

    result = reservations_sync.merge_reservations(ReservationStore(path).get_all_raw(), [event], STAMP)

    assert result["plan"]["delete"] == []
    assert [(s["start"], s["gcal_event_id"]) for s in result["merged"][DAY]["slots"]] == [("09:00", "evA")]


def test_dropped_slots_are_named_in_the_notice(tmp_path):
    path = write(tmp_path, {DAY: day(slots=[slot(start="9h"), slot(start="13:00", end="14:00")])})

    assert "1 Slot(s) ohne lesbare Zeiten" in ReservationStore(path).repair_notice.problems


def test_slots_without_object_form_are_dropped(tmp_path):
    path = write(tmp_path, {DAY: day(slots=["x", 5, None, slot(start="13:00", end="14:00")])})

    store = ReservationStore(path)

    assert [s["start"] for s in store.get(DAY)["slots"]] == ["13:00"]


@pytest.mark.parametrize(("field", "bad"), [
    ("start", 5), ("start", None), ("end", ["12:00"]), ("start", "9 Uhr"), ("end", "25:00"),
])
def test_a_slot_without_readable_times_is_dropped(tmp_path, field, bad):
    """Der Kalender-Abgleich rechnet `int()` über `start`/`end` (`gcal._event_body`): ein
    solcher Slot ließe jeden Abgleich scheitern, und der Tages-Dialog speicherte den Tag nie."""
    path = write(tmp_path, {DAY: day(slots=[slot(**{field: bad}), slot(start="13:00", end="14:00")])})

    store = ReservationStore(path)

    assert [s["start"] for s in store.get(DAY)["slots"]] == ["13:00"]
    assert len(backups(tmp_path)) == 1


@pytest.mark.parametrize(("start", "end"), [("17:00", "09:00"), ("09:00", "09:00")])
def test_a_slot_ending_before_it_begins_is_dropped_without_an_event(tmp_path, start, end):
    """#623: lesbar, aber kein Slot. Google lehnte den Termin ab, der Abgleich scheiterte."""
    path = write(tmp_path, {DAY: day(slots=[slot(start=start, end=end),
                                            slot(start="18:00", end="19:00")])})

    store = ReservationStore(path)

    assert [s["start"] for s in store.get(DAY)["slots"]] == ["18:00"]
    assert "1 Slot(s) ohne lesbare Zeiten oder mit Ende nicht nach dem Beginn" in store.repair_notice.problems
    assert len(backups(tmp_path)) == 1


def test_an_overnight_slot_with_an_event_is_clipped_so_the_event_survives(tmp_path):
    """Der Kalender-Abgleich hat solche Slots selbst angelegt (Termin in Google über
    Mitternacht gezogen). Verworfen gälte der Termin neben einem zweiten Slot als verwaist."""
    path = write(tmp_path, {DAY: day(slots=[
        slot(start="08:00", end="10:00", gcal_event_id="evA"),
        slot(start="22:00", end="02:00", gcal_event_id="evB", pause=200)])})
    events = [{"date": DAY, "start": "08:00", "end": "10:00", "kategorie": "", "modified_at": STAMP,
               "event_id": "evA"},
              {"date": DAY, "start": "22:00", "end": "23:59", "kategorie": "", "modified_at": STAMP,
               "event_id": "evB", "pause": 200}]                     # der Termin trägt sie weiter

    store = ReservationStore(path)
    result = reservations_sync.merge_reservations(store.get_all_raw(), events, STAMP)

    assert store.get(DAY)["slots"][1] == {"start": "22:00", "end": "23:59", "kategorie": "",
                                          "send_reminder_minutes": None, "pause": 0}
    assert result["plan"] == {"create": [], "update": [], "delete": []}
    assert ReservationStore(path).repair_notice is None                       # geheilt


def test_a_slot_with_a_one_digit_hour_is_kept(tmp_path):
    path = write(tmp_path, {DAY: day(slots=[slot(start="9:00", end="12:00")])})

    store = ReservationStore(path)

    assert store.get(DAY)["slots"][0]["start"] == "9:00"
    assert store.repair_notice is None


@pytest.mark.parametrize(("field", "bad", "repaired"), [
    ("kategorie", 7, ""),
    ("kategorie", None, ""),
    ("pause", "x", 0),
    ("pause", -5, 0),
    ("pause", 5000, 0),
    ("pause", True, 0),
    ("pause", None, 0),
    ("pause", 30.0, 30),
    ("gcal_event_id", 5, None),
    ("send_reminder_minutes", "x", None),
    ("send_reminder_minutes", 500, None),
    ("send_reminder_minutes", 15.0, 15),
])
def test_unusable_slot_values_are_repaired_on_disk(tmp_path, field, bad, repaired):
    path = write(tmp_path, {DAY: day(slots=[slot(**{field: bad})])})

    ReservationStore(path)

    assert on_disk(path)[DAY]["slots"][0][field] == repaired
    assert len(backups(tmp_path)) == 1


def test_missing_slot_keys_of_an_older_file_are_no_repair(tmp_path):
    """Vor #455 trugen Slots weder `pause` noch `send_reminder_minutes`: kein Befund."""
    content = json.dumps({DAY: {"slots": [{"start": "09:00", "end": "12:00", "kategorie": "",
                                           "gcal_event_id": "ev-1"}],
                                "modified_at": STAMP, "deleted": False}})
    path = write(tmp_path, content)

    store = ReservationStore(path)

    assert store.repair_notice is None
    assert backups(tmp_path) == []
    assert (tmp_path / "reservations.json").read_text(encoding="utf-8") == content
    assert store.get(DAY)["slots"][0]["pause"] == 0


def test_a_clean_file_is_neither_backed_up_nor_rewritten(tmp_path):
    content = json.dumps({DAY: day(), OTHER: {"slots": [], "modified_at": STAMP, "deleted": True}})
    path = write(tmp_path, content)

    store = ReservationStore(path)

    assert store.repair_notice is None
    assert backups(tmp_path) == []
    assert (tmp_path / "reservations.json").read_text(encoding="utf-8") == content


# --- Metadaten ----------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [None, 5, "abc", "", "2029-12-01 10:00:00"])
def test_an_unusable_modified_at_without_an_event_becomes_the_time_of_the_repair(tmp_path, bad):
    """Nicht `""`: das gälte beim nächsten Laden wieder als Schaden."""
    path = write(tmp_path, {DAY: day(modified_at=bad)})
    before = utc_now_iso()

    store = ReservationStore(path)

    stamp = store.get_all_raw()[DAY]["modified_at"]
    assert is_utc_stamp(stamp) and stamp >= before


def test_a_missing_modified_at_becomes_the_time_of_the_repair(tmp_path):
    entry = day()
    del entry["modified_at"]
    path = write(tmp_path, {DAY: entry})
    before = utc_now_iso()

    stamp = ReservationStore(path).get_all_raw()[DAY]["modified_at"]

    assert is_utc_stamp(stamp) and stamp >= before


WATERMARK = "2029-12-05T08:00:00Z"                              # letzter Kalender-Abgleich


def test_with_a_calendar_watermark_the_stamp_lies_just_above_it(tmp_path):
    """#622: knapp über dem letzten Kalender-Abgleich statt der Reparaturzeit: ein reparierter
    Tombstone schlägt so noch seinen Termin, und eine seither gemachte Änderung vom Handy schlägt
    den Tag."""
    path = write(tmp_path, {DAY: day(modified_at="kaputt")})

    store = ReservationStore(path, calendar_watermark=WATERMARK)

    assert store.get_all_raw()[DAY]["modified_at"] == "2029-12-05T08:00:01Z"


def test_a_tombstone_repaired_above_the_watermark_still_deletes_its_event(tmp_path):
    """Mit einem Stempel unter dem des Termins holte der Abgleich die gelöschte Reservierung zurück."""
    path = write(tmp_path, {DAY: {"slots": [], "modified_at": "kaputt", "deleted": True}})
    event = {"date": DAY, "start": "09:00", "end": "12:00", "kategorie": "", "modified_at": STAMP,
             "event_id": "ev1", "pause": 0}

    raw = ReservationStore(path, calendar_watermark=WATERMARK).get_all_raw()
    result = reservations_sync.merge_reservations(raw, [event], WATERMARK)

    assert DAY not in result["merged"]
    assert result["plan"]["delete"] == [{"event_id": "ev1"}]


PAST_WATERMARK = "2020-06-01T08:00:00Z"                         # Abgleich vor der Reparatur


def test_a_phone_change_since_the_last_reconcile_beats_the_repaired_day(tmp_path):
    """Die Handy-Änderung liegt nach dem letzten Abgleich, aber vor der Reparatur: mit der
    Reparaturzeit als Stempel verlöre sie (#622)."""
    path = write(tmp_path, {DAY: day(modified_at="kaputt")})
    store = ReservationStore(path, calendar_watermark=PAST_WATERMARK)

    changed = store.merge_phone({DAY: {"slots": [slot(start="14:00", end="16:00")],
                                       "modified_at": "2021-01-01T09:30:00Z", "deleted": False}})

    assert changed is True
    assert store.get(DAY)["slots"][0]["start"] == "14:00"


def test_a_phone_change_before_the_last_reconcile_loses_against_the_repaired_day(tmp_path):
    path = write(tmp_path, {DAY: day(modified_at="kaputt")})
    store = ReservationStore(path, calendar_watermark=PAST_WATERMARK)

    changed = store.merge_phone({DAY: {"slots": [slot(start="14:00", end="16:00")],
                                       "modified_at": "2020-05-01T09:30:00Z", "deleted": False}})

    assert changed is False
    assert store.get(DAY)["slots"][0]["start"] == "09:00"


def test_without_any_reconcile_the_stamp_is_the_unknown_one(tmp_path):
    """Watermark `""` (nie abgeglichen, oder `settings.json` zurückgesetzt): jeder Stempel
    liegt darüber, der älteste verliert gegen jede Änderung vom Handy."""
    path = write(tmp_path, {DAY: day(modified_at="kaputt")})

    raw = ReservationStore(path, calendar_watermark="").get_all_raw()
    result = reservations_sync.merge_reservations(raw, [], "")

    assert raw[DAY]["modified_at"] == "1970-01-01T00:00:00Z"
    assert DAY in result["merged"]


@pytest.mark.parametrize("watermark", [5, "abc", "2029-13-45T08:00:00Z", "2029-12-5T08:00:00Z",
                                       "9999-12-31T23:59:59Z"])
def test_an_unusable_watermark_falls_back_to_the_time_of_the_repair(tmp_path, watermark):
    """Der Watermark kommt aus `settings.json` (Fremddaten). Ein Wurf hier bräche den Start
    vor dem ersten Fenster ab."""
    path = write(tmp_path, {DAY: day(modified_at="kaputt")})
    before = utc_now_iso()

    stamp = ReservationStore(path, calendar_watermark=watermark).get_all_raw()[DAY]["modified_at"]

    assert is_utc_stamp(stamp) and stamp >= before


def test_a_valid_stamp_stays_untouched_with_a_watermark(tmp_path):
    path = write(tmp_path, {DAY: day()})

    store = ReservationStore(path, calendar_watermark=WATERMARK)

    assert store.get_all_raw()[DAY]["modified_at"] == STAMP
    assert store.repair_notice is None


def test_a_day_with_an_event_counts_as_oldest_with_a_watermark_too(tmp_path):
    entry = day(slots=[slot(gcal_event_id="evA")], modified_at="kaputt")
    path = write(tmp_path, {DAY: entry})

    raw = ReservationStore(path, calendar_watermark=WATERMARK).get_all_raw()

    assert raw[DAY]["modified_at"] == "1970-01-01T00:00:00Z"


def test_main_passes_the_calendar_watermark_to_the_store():
    """Nur `main.py` baut den Store mit dem Abgleich-Stand; Dev-Server, Demo-Daten und Tests
    bleiben bei der Reparaturzeit."""
    import ast
    import pathlib
    main_py = pathlib.Path(__file__).resolve().parents[1] / "src" / "main.py"
    tree = ast.parse(main_py.read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "ReservationStore"]
    assert len(calls) == 1
    keywords = {k.arg: ast.unparse(k.value) for k in calls[0].keywords}
    assert keywords.get("calendar_watermark") == "settings.get('last_calendar_sync_at')"


@pytest.mark.parametrize("bad", [None, "", "MISSING"])
def test_an_unusable_modified_at_with_an_event_counts_as_oldest(tmp_path, bad):
    """Der Termin im Kalender trägt den Stand: ein Tag unbekannten Alters darf eine neuere
    Änderung dort nicht überschreiben."""
    entry = day(slots=[slot(start="09:00", end="17:00", gcal_event_id="evA")], modified_at=bad)
    if bad == "MISSING":
        del entry["modified_at"]
    path = write(tmp_path, {DAY: entry})
    event = {"date": DAY, "start": "10:00", "end": "18:00", "kategorie": "", "modified_at": STAMP,
             "event_id": "evA"}

    raw = ReservationStore(path).get_all_raw()
    result = reservations_sync.merge_reservations(raw, [event], STAMP)

    assert raw[DAY]["modified_at"] == "1970-01-01T00:00:00Z"
    assert result["plan"]["update"] == []
    assert result["merged"][DAY]["slots"][0]["start"] == "10:00"


@pytest.mark.parametrize(("bad", "deleted"), [("ja", True), (1, True), (None, False), (0, False), ("", False)])
def test_deleted_becomes_a_real_boolean_that_keeps_its_meaning(tmp_path, bad, deleted):
    """Vorher galt jeder wahre Wert als gelöscht (`get_all`, Kalender-Abgleich): ein
    gelöschter Tag darf durch die Reparatur nicht wieder aufleben."""
    path = write(tmp_path, {DAY: day(deleted=bad)})

    store = ReservationStore(path)

    assert store.get_all_raw()[DAY]["deleted"] is deleted
    assert (store.get(DAY) is None) is deleted


def test_a_missing_deleted_flag_is_filled_so_the_calendar_reconcile_can_write_back(tmp_path):
    entry = day()
    del entry["deleted"]
    path = write(tmp_path, {DAY: entry})

    store = ReservationStore(path)

    assert store.get_all_raw()[DAY]["deleted"] is False
    store.apply_reconciled(store.get_all_raw())                     # wirft ohne `deleted`


def test_a_tombstone_stays_a_tombstone(tmp_path):
    path = write(tmp_path, {DAY: {"slots": [], "modified_at": STAMP, "deleted": True}})

    store = ReservationStore(path)

    assert store.get(DAY) is None
    assert store.get_all_raw()[DAY]["deleted"] is True
    assert store.repair_notice is None


# --- Surrogate ----------------------------------------------------------------------------------

def test_a_lone_surrogate_is_scrubbed_so_saving_works_again(tmp_path):
    path = write(tmp_path, '{"%s": {"slots": [{"start": "09:00", "end": "10:00", "kategorie": '
                           '"B\\ud800ro", "gcal_event_id": "ev\\udc00", "send_reminder_minutes": null, '
                           '"pause": 0}], "modified_at": "%s", "deleted": false}}' % (DAY, STAMP))

    store = ReservationStore(path)
    store.save(OTHER, [slot()])                                     # warf UnicodeEncodeError

    assert store.get(DAY)["slots"][0]["kategorie"] == "Bro"
    assert on_disk(path)[DAY]["slots"][0]["gcal_event_id"] == "ev"


# --- Migration, Sicherung, Hinweis --------------------------------------------------------------

def test_legacy_entries_are_still_migrated_next_to_broken_ones(tmp_path):
    path = write(tmp_path, {DAY: {"start": "09:00", "end": "17:00", "modified_at": STAMP,
                                  "deleted": False, "gcal_event_id": "ev-1"},
                            OTHER: None})

    store = ReservationStore(path)

    assert store.get_all_raw()[DAY]["slots"] == [
        {"start": "09:00", "end": "17:00", "kategorie": "", "gcal_event_id": "ev-1",
         "send_reminder_minutes": None, "pause": 0}]
    assert OTHER not in store.get_all_raw()


def test_without_a_backup_nothing_is_written_until_the_next_save_backs_up(tmp_path, monkeypatch):
    original = {DAY: day(), OTHER: None}
    path = write(tmp_path, original)

    def refuse(*_args):
        raise OSError("Platte voll")
    monkeypatch.setattr("src.json_store.backup_corrupt", refuse)
    store = ReservationStore(path)

    assert list(store.get_all()) == [DAY]                                   # der Start gelingt
    assert on_disk(path) == original                                        # Datei unberührt
    assert store.repair_notice == RepairNotice(store.repair_notice.problems, None)

    monkeypatch.undo()
    store.save("2030-01-09", [slot()])

    (name,) = backups(tmp_path)                                             # vor dem Schreiben
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original


@pytest.mark.parametrize("write_way", ["save", "delete", "apply_reconciled", "merge_phone"])
def test_every_way_of_writing_backs_up_first_after_a_failed_backup(tmp_path, monkeypatch, write_way):
    original = {DAY: day(), OTHER: None}
    path = write(tmp_path, original)
    monkeypatch.setattr("src.json_store.backup_corrupt", lambda *_a: (_ for _ in ()).throw(OSError()))
    store = ReservationStore(path)
    monkeypatch.undo()

    {"save": lambda: store.save("2030-01-09", [slot()]),
     "delete": lambda: store.delete(DAY),
     "apply_reconciled": lambda: store.apply_reconciled(store.get_all_raw()),
     "merge_phone": lambda: store.merge_phone(
         {"2030-01-09": {"slots": [slot()], "modified_at": STAMP, "deleted": False}}),
     }[write_way]()

    (name,) = backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original


def test_a_repair_leaves_a_notice_pointing_at_the_backup_once(tmp_path):
    path = write(tmp_path, {DAY: day(), OTHER: None})

    notice = ReservationStore(path).repair_notice

    assert notice is not None
    (name,) = backups(tmp_path)
    assert notice.backup_path == str(tmp_path / name)
    assert "ohne Objektform" in notice.problems
    assert ReservationStore(path).repair_notice is None                     # geheilt


# --- Leser --------------------------------------------------------------------------------------

def test_after_the_repair_no_reader_of_a_broken_file_fails(tmp_path):
    path = write(tmp_path, {
        DAY: day(slots=["x", slot(start=None, end=5), slot(pause="x", kategorie=7, send_reminder_minutes="x")],
                 modified_at=None),
        OTHER: day(slots=5, deleted="ja"),
        "2030-01-09": [1, 2],
        "2030-01-10": None,
        "abc": day(),
    })

    store = ReservationStore(path)

    store.get_all()
    store.get(DAY)
    mobile_reservations.build_reservations(store.get_all_raw(), today=datetime.date(2030, 1, 1))
    reservations_sync.merge_reservations(store.get_all_raw(), [], "2029-01-01T00:00:00Z")
    reservations_sync.drop_orphan_reservation_tombstones(store, {"gcal_enabled": False})
    store.save("2030-01-11", [slot()])
    store.merge_phone({"2030-01-12": {"slots": [slot()], "modified_at": utc_now_iso(),
                                      "deleted": False}})
    store.delete(DAY)


@pytest.mark.parametrize("stamp", ["", "abc"])
def test_a_day_adopted_from_an_event_without_a_valid_stamp_is_no_repair_later(tmp_path, stamp):
    """Ein App-Termin ohne (gültige) Property `modified_at` darf beim nächsten Start nicht als
    beschädigte Datei gelten."""
    event = {"date": DAY, "start": "09:00", "end": "17:00", "kategorie": "", "modified_at": stamp,
             "event_id": "evA"}
    merged = reservations_sync.merge_reservations({}, [event], "")["merged"]
    path = str(tmp_path / "reservations.json")
    ReservationStore(path).apply_reconciled(merged)

    assert is_utc_stamp(merged[DAY]["modified_at"])
    assert ReservationStore(path).repair_notice is None
