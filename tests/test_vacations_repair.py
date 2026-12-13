"""Beschädigte `vacations.json` (#486): sichern, reparieren, nie den Start oder einen Leser kosten.

Muster wie `test_reservations_repair.py`. Eine Periode, die nach der Reparatur nicht mehr als
Zeitraum taugt, entfällt ganz; einzelne Tageswerte werden 0, damit der Zeitraum lückenlos bleibt.
Ein Tombstone ist für den Kalender entbehrlich: `plan_vacation_sync` löscht jedes App-Event ohne
lebende Periode ohnehin."""

import json
import os

import pytest

from src import vacations_sync
from src.absence import cap_by_worktime
from src.json_store import RepairNotice
from src.time_utils import is_utc_stamp, utc_now_iso
from src.vacations import VacationStore

PID = "abcd1234"
DAY = "2030-01-07"
NEXT = "2030-01-08"
STAMP = "2029-12-01T10:00:00Z"


def period(**over):
    return {"name": "Sommer", "from": DAY, "to": NEXT, "days": {DAY: 480, NEXT: 480},
            "gcal_event_id": None, "modified_at": STAMP, "deleted": False, **over}


def write(tmp_path, content):
    path = tmp_path / "vacations.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return str(path)


def backups(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir() if ".corrupt-" in p.name)


def on_disk(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --- Struktur ------------------------------------------------------------------------------------

@pytest.mark.parametrize("content", ["[]", "[1, 2]", '"text"', "42", "true", "{kaputt"])
def test_a_non_object_top_level_is_quarantined_instead_of_overwritten(tmp_path, content):
    path = write(tmp_path, content)

    store = VacationStore(path)

    assert store.get_all() == {}
    assert not os.path.exists(path)
    (name,) = backups(tmp_path)
    assert (tmp_path / name).read_text(encoding="utf-8") == content
    assert store.repair_notice.backup_path == str(tmp_path / name)          # nicht still
    store.save(None, "Neu", "2031-01-01", "2031-01-01", {"2031-01-01": 480})
    assert len(VacationStore(path).get_all()) == 1


def test_periods_without_object_form_are_dropped_with_a_backup(tmp_path):
    original = {PID: period(), "b": None, "c": [1], "d": "x"}
    path = write(tmp_path, original)

    store = VacationStore(path)

    assert list(store.get_all()) == [PID]
    (name,) = backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original
    assert list(on_disk(path)) == [PID]                                       # geheilt


@pytest.mark.parametrize("over", [
    {"from": "abc"}, {"to": None}, {"from": "2030-02-30"}, {"from": NEXT, "to": DAY},
    {"from": "0001-01-01", "to": "0001-01-02"}, {"to": "9999-12-31"}, {"from": "1999-12-31"},
    {"days": [DAY]}, {"days": None}, {"days": "x"},
])
def test_a_live_period_without_a_usable_range_is_dropped(tmp_path, over):
    path = write(tmp_path, {PID: period(**over), "keep": period(**{"from": "2030-03-02", "to": "2030-03-02",
                                                                  "days": {"2030-03-02": 480}})})

    store = VacationStore(path)

    assert list(store.get_all_raw()) == ["keep"]
    assert len(backups(tmp_path)) == 1


@pytest.mark.parametrize("missing", ["from", "to", "days"])
def test_a_live_period_missing_its_range_is_dropped(tmp_path, missing):
    broken = period()
    del broken[missing]
    path = write(tmp_path, {PID: broken})

    assert VacationStore(path).get_all_raw() == {}


@pytest.mark.parametrize("over", [{"to": "kaputt"}, {"from": None}, {"days": None}])
def test_a_dropped_period_with_an_event_leaves_a_marker_so_the_event_stays(tmp_path, over):
    """#621: ohne Spur löschte der nächste Abgleich den Termin als verwaist."""
    path = write(tmp_path, {PID: period(gcal_event_id="ev-1", **over)})

    store = VacationStore(path)

    assert store.get_all() == {}
    assert store.day_minutes() == {}
    assert on_disk(path)[PID] == {"name": "Sommer", "from": "", "to": "", "days": {},
                                  "gcal_event_id": "ev-1", "modified_at": STAMP, "deleted": True,
                                  "keep_event": True}
    assert "1 Urlaub(e) ohne Objektform oder gültigen Zeitraum verworfen" in store.repair_notice.problems
    assert "1 Termin(e) davon bleiben im Google Kalender" in store.repair_notice.problems
    assert VacationStore(path).repair_notice is None                           # geheilt


def test_a_deleted_period_without_a_range_leaves_no_marker(tmp_path):
    """Gelöscht hatte sie der Nutzer: ihr Termin soll weg."""
    path = write(tmp_path, {PID: period(deleted=True, to="kaputt", gcal_event_id="ev-1")})

    assert VacationStore(path).get_all_raw() == {}


def test_a_new_vacation_may_cover_a_dropped_one(tmp_path):
    path = write(tmp_path, {PID: period(to="kaputt", gcal_event_id="ev-1")})
    store = VacationStore(path)

    store.save(None, "Neu", DAY, NEXT, {DAY: 480, NEXT: 480})

    assert store.day_minutes() == {DAY: 480, NEXT: 480}


def test_a_tombstone_without_usable_days_keeps_its_event_id_with_empty_days(tmp_path):
    path = write(tmp_path, {PID: period(deleted=True, days=None, gcal_event_id="ev-1")})

    store = VacationStore(path)

    assert store.get_all_raw()[PID]["days"] == {}
    assert store.get_all_raw()[PID]["gcal_event_id"] == "ev-1"
    assert store.get_all() == {}


@pytest.mark.parametrize(("bad", "repaired"), [
    ("acht", 0), (-60, 0), (5000, 0), (480.5, 0), (True, 0), (None, 0), (480.0, 480),
])
def test_unusable_day_minutes_become_zero_so_the_range_stays_complete(tmp_path, bad, repaired):
    path = write(tmp_path, {PID: period(days={DAY: bad, NEXT: 480})})

    store = VacationStore(path)

    assert on_disk(path)[PID]["days"] == {DAY: repaired, NEXT: 480}
    assert store.day_minutes() == {DAY: repaired, NEXT: 480}
    assert len(backups(tmp_path)) == 1


@pytest.mark.parametrize("key", ["abc", "2030-02-30", "20300107", "1999-12-31", "9999-12-31"])
def test_day_keys_that_are_no_date_are_dropped(tmp_path, key):
    path = write(tmp_path, {PID: period(days={DAY: 480, NEXT: 480, key: 480})})

    assert VacationStore(path).day_minutes() == {DAY: 480, NEXT: 480}


def test_days_outside_the_range_are_dropped(tmp_path):
    """#623: sie zählten in den Summen mit, obwohl der Zeitraum sie nicht nennt."""
    path = write(tmp_path, {PID: period(days={DAY: 480, NEXT: 480, "2030-01-20": 480})})

    store = VacationStore(path)

    assert store.day_minutes() == {DAY: 480, NEXT: 480}
    assert "1 Tag(e) außerhalb des Zeitraums verworfen" in store.repair_notice.problems


def test_missing_days_are_filled_with_zero(tmp_path):
    """Ohne `days` war eine lebende Periode im Kalender unsichtbar, sperrte aber Überschneidungen."""
    path = write(tmp_path, {PID: period(days={})})

    store = VacationStore(path)

    assert on_disk(path)[PID]["days"] == {DAY: 0, NEXT: 0}
    assert store.period_for_date(DAY)["name"] == "Sommer"
    assert "2 Tageswert(e) auf 0 gesetzt" in store.repair_notice.problems
    assert VacationStore(path).repair_notice is None                           # geheilt


def test_a_tombstone_gets_no_days(tmp_path):
    content = json.dumps({PID: period(deleted=True, days={}, gcal_event_id="ev-1")})
    path = write(tmp_path, content)

    assert VacationStore(path).repair_notice is None
    assert (tmp_path / "vacations.json").read_text(encoding="utf-8") == content


@pytest.mark.parametrize(("field", "bad", "repaired"), [
    ("name", 5, ""), ("name", None, ""), ("gcal_event_id", 5, None), ("gcal_event_id", ["x"], None),
    ("deleted", "x", True), ("deleted", 1, True), ("deleted", None, False), ("deleted", 0, False),
])
def test_unusable_fields_are_repaired(tmp_path, field, bad, repaired):
    """`deleted` behält seine Bedeutung: jeder wahre Wert löschte schon vorher."""
    path = write(tmp_path, {PID: period(**{field: bad})})

    store = VacationStore(path)

    assert store.get_all_raw()[PID][field] == repaired
    assert len(backups(tmp_path)) == 1


@pytest.mark.parametrize(("field", "filled"), [("name", ""), ("gcal_event_id", None), ("deleted", False)])
def test_missing_fields_are_filled_so_the_calendar_reconcile_can_write_back(tmp_path, field, filled):
    broken = period()
    del broken[field]
    path = write(tmp_path, {PID: broken})

    store = VacationStore(path)

    assert store.get_all_raw()[PID][field] == filled
    store.apply_reconciled(store.get_all_raw())                     # wirft bei fehlendem Pflichtfeld


@pytest.mark.parametrize("bad", [None, 5, "abc", "", "MISSING"])
def test_an_unusable_modified_at_becomes_the_time_of_the_repair(tmp_path, bad):
    broken = period(modified_at=bad)
    if bad == "MISSING":
        del broken["modified_at"]
    path = write(tmp_path, {PID: broken})
    before = utc_now_iso()

    stamp = VacationStore(path).get_all_raw()[PID]["modified_at"]

    assert is_utc_stamp(stamp) and stamp >= before


def test_a_clean_file_is_neither_backed_up_nor_rewritten(tmp_path):
    content = json.dumps({PID: period(), "gone": period(**{"from": "2030-03-02", "to": "2030-03-02",
                                                          "days": {}, "deleted": True,
                                                          "gcal_event_id": "ev-1"})})
    path = write(tmp_path, content)

    store = VacationStore(path)

    assert store.repair_notice is None
    assert backups(tmp_path) == []
    assert (tmp_path / "vacations.json").read_text(encoding="utf-8") == content


def test_zeroed_day_values_are_named_in_the_notice(tmp_path):
    path = write(tmp_path, {PID: period(days={DAY: "acht", NEXT: 480})})

    assert "1 Tageswert(e) auf 0 gesetzt" in VacationStore(path).repair_notice.problems


# --- Surrogate ----------------------------------------------------------------------------------

def test_a_period_with_a_lone_surrogate_in_its_id_is_dropped(tmp_path):
    path = write(tmp_path, '{"ab\\ud800": %s, "%s": %s}' % (json.dumps(period()), PID, json.dumps(period(
        **{"from": "2030-03-02", "to": "2030-03-02", "days": {"2030-03-02": 480}}))))

    store = VacationStore(path)
    store.save(None, "Neu", "2031-01-01", "2031-01-01", {"2031-01-01": 480})   # warf UnicodeEncodeError

    assert PID in store.get_all() and len(store.get_all()) == 2

def test_a_lone_surrogate_is_scrubbed_so_saving_works_again(tmp_path):
    path = write(tmp_path, '{"%s": {"name": "So\\ud800mmer", "from": "%s", "to": "%s", '
                           '"days": {"%s": 480}, "gcal_event_id": null, "modified_at": "%s", '
                           '"deleted": false}}' % (PID, DAY, DAY, DAY, STAMP))

    store = VacationStore(path)
    store.save(None, "Neu", "2031-01-01", "2031-01-01", {"2031-01-01": 480})   # warf UnicodeEncodeError

    assert store.get(PID)["name"] == "Sommer"


# --- Sicherung, Hinweis -------------------------------------------------------------------------

def test_without_a_backup_nothing_is_written_until_the_next_save_backs_up(tmp_path, monkeypatch):
    original = {PID: period(), "b": None}
    path = write(tmp_path, original)

    def refuse(*_args):
        raise OSError("Platte voll")
    monkeypatch.setattr("src.json_store.backup_corrupt", refuse)
    store = VacationStore(path)

    assert list(store.get_all()) == [PID]
    assert on_disk(path) == original
    assert store.repair_notice == RepairNotice(store.repair_notice.problems, None)

    monkeypatch.undo()
    store.save(None, "Neu", "2031-01-01", "2031-01-01", {"2031-01-01": 480})

    (name,) = backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original


@pytest.mark.parametrize("write_way", ["save", "delete", "apply_reconciled"])
def test_every_way_of_writing_backs_up_first_after_a_failed_backup(tmp_path, monkeypatch, write_way):
    original = {PID: period(gcal_event_id="ev-1"), "b": None}
    path = write(tmp_path, original)
    monkeypatch.setattr("src.json_store.backup_corrupt", lambda *_a: (_ for _ in ()).throw(OSError()))
    store = VacationStore(path)
    monkeypatch.undo()

    {"save": lambda: store.save(None, "Neu", "2031-01-01", "2031-01-01", {"2031-01-01": 480}),
     "delete": lambda: store.delete(PID),
     "apply_reconciled": lambda: store.apply_reconciled(store.get_all_raw()),
     }[write_way]()

    (name,) = backups(tmp_path)
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == original


def test_a_repair_leaves_a_notice_pointing_at_the_backup_once(tmp_path):
    path = write(tmp_path, {PID: period(), "b": None})

    notice = VacationStore(path).repair_notice

    assert notice is not None
    (name,) = backups(tmp_path)
    assert notice.backup_path == str(tmp_path / name)
    assert "ohne Objektform" in notice.problems
    assert VacationStore(path).repair_notice is None


# --- Leser --------------------------------------------------------------------------------------

def test_after_the_repair_no_reader_of_a_broken_file_fails(tmp_path):
    path = write(tmp_path, {
        PID: period(days={DAY: "acht", NEXT: 480, "abc": 1}, name=5, modified_at=None),
        "b": [1], "c": None, "d": period(days=[DAY], **{"from": "2030-04-01", "to": "2030-04-02"}),
        "e": {"name": "ohne alles"},
    })
    entries = {DAY: {"slots": [{"start": "09:00", "end": "10:00", "pause": 0, "kategorie": ""}]}}

    store = VacationStore(path)

    store.get_all()
    store.get(PID)
    cap_by_worktime(store.day_minutes(), entries)
    store.period_for_date(DAY)
    vacations_sync.plan_vacation_sync(store.get_all_raw(), [])
    store.save(None, "Neu", "2031-01-01", "2031-01-02", {"2031-01-01": 480, "2031-01-02": 480})
    store.apply_reconciled(store.get_all_raw())
    store.delete(PID)
