# tests/test_mobile_sync.py
import dataclasses
import datetime
import json
import os
import threading
import types
from pathlib import Path

import pytest

from src import mobile_sync, sync, sync_history, sync_journal
from src import storage as storage_module
from src.conflicts_store import ConflictsStore
from src.mobile_sync import SyncError
from src.reservations import ReservationStore
from src.settings import Settings
from src.storage import Storage

NOW = "2026-10-08T12:00:00Z"
TODAY = datetime.date(2026, 10, 8)
SLOT = {"start": "08:00", "end": "12:00", "pause": 0, "kategorie": "Projekt"}


def body(entries=None, **over):
    doc = {"protocol": 2, "client_time": NOW, "last_pull_at": "", "entries": {} if entries is None else entries}
    doc.update(over)
    return json.dumps(doc).encode()


def day(*, slots=(SLOT,), modified_at="2026-10-07T18:30:00Z", deleted=False, **extra):
    return {"slots": list(slots), "modified_at": modified_at, "deleted": deleted, **extra}


def tomb(modified_at="2026-10-07T18:30:00Z"):
    return day(slots=(), modified_at=modified_at, deleted=True)


def parse(entries=None, **over):
    return mobile_sync.parse_request(body(entries, **over), now=NOW)


def rejected(raw_body):
    with pytest.raises(SyncError) as excinfo:
        mobile_sync.parse_request(raw_body, now=NOW)
    return excinfo.value


# --- Form des Requests ------------------------------------------------------------------------

def test_a_valid_request_is_parsed_without_a_device_id():
    request = parse({"2026-10-07": day(device_id="evil"), "2026-10-06": tomb()})

    assert request.client_time == NOW
    assert request.entries["2026-10-07"] == {
        "slots": [SLOT], "modified_at": "2026-10-07T18:30:00Z", "deleted": False}
    assert request.entries["2026-10-06"] == {
        "slots": [], "modified_at": "2026-10-07T18:30:00Z", "deleted": True}


def test_a_request_without_entries_is_fine():
    doc = json.loads(body())
    del doc["entries"]
    assert mobile_sync.parse_request(json.dumps(doc).encode(), now=NOW).entries == {}


@pytest.mark.parametrize("raw", [
    b"{kaputt", b"[]", b'"text"', b"\xff", b'{"protocol": NaN}', pytest.param(b"[" * 100000, id="deep-nesting"),
    body(client_time="gestern"), body(client_time=None), body(client_time="2026-10-08 12:00:00"),
    body(entries=[]), body(entries="x"),
    b'{"protocol":2,"client_time":"' + NOW.encode() + b'","entries":{"2026-10-07":{},"2026-10-07":{}}}',
])
def test_a_malformed_request_is_400_invalid_json(raw):
    error = rejected(raw)
    assert (error.status, error.code) == (400, "invalid_json") and error.message


@pytest.mark.parametrize("protocol", [None, 0, 1, 3, "2", 2.0, True, [2]])
def test_a_wrong_protocol_is_400_invalid_protocol(protocol):
    error = rejected(body(protocol=protocol))
    assert (error.status, error.code) == (400, "invalid_protocol")


def test_a_missing_protocol_is_400_invalid_protocol():
    doc = json.loads(body())
    del doc["protocol"]
    assert rejected(json.dumps(doc).encode()).code == "invalid_protocol"


# --- Uhr ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("client_time,ok", [
    ("2026-10-08T12:15:00Z", True), ("2026-10-08T11:45:00Z", True),
    ("2026-10-08T12:15:01Z", False), ("2026-10-08T11:44:59Z", False),
])
def test_the_clock_skew_limit_is_fifteen_minutes(client_time, ok):
    if ok:
        assert parse(client_time=client_time).client_time == client_time
    else:
        error = rejected(body(client_time=client_time))
        assert (error.status, error.code) == (409, "clock_skew")


def test_a_skewed_clock_is_reported_as_skew_not_as_an_invalid_entry():
    late = "2026-10-08T13:00:00Z"
    error = rejected(body({"2026-10-08": day(modified_at=late)}, client_time=late))
    assert (error.status, error.code) == (409, "clock_skew")


def test_the_wording_of_a_future_stamp_is_a_contract_with_the_web_app():
    # `pwa/sync-errors.js` (`isStampRejection`) erkennt den Grund am Wortlaut und stempelt den Tag dann neu.
    error = rejected(body({"2026-10-08": day(modified_at="2026-10-08T12:15:01Z")}))
    assert error.message == "2026-10-08: modified_at liegt in der Zukunft."
    source = (Path(__file__).parent.parent / "pwa" / "sync-errors.js").read_text(encoding="utf-8")
    assert "endsWith(': modified_at liegt in der Zukunft.')" in source


@pytest.mark.parametrize("modified_at,ok", [
    ("2026-10-08T12:15:00Z", True), ("2026-10-08T12:15:01Z", False),
])
def test_a_modified_at_in_the_future_is_rejected(modified_at, ok):
    entries = {"2026-10-08": day(modified_at=modified_at)}
    if ok:
        assert parse(entries).entries["2026-10-08"]["modified_at"] == modified_at
    else:
        assert rejected(body(entries)).code == "invalid_entry"


# --- Einträge ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", [
    "2026-02-30", "20261007", "2026-10-7", "٢٠٢٦-١٠-٠٧", "1999-12-31", "2101-01-01",
    "2026-10-07 ", "", "\ud800", "x" * 5000,
])
def test_a_bad_date_key_is_422_with_the_date_in_the_message(key):
    error = rejected(body({key: day()}))
    assert (error.status, error.code) == (422, "invalid_entry")
    error.message.encode("utf-8")                       # nie ein Surrogat in der Antwort
    assert len(error.message) < 200


@pytest.mark.parametrize("entry", [
    5, None, [], "x",
    {"slots": [SLOT], "modified_at": "2026-10-07T18:30:00Z"},                              # deleted fehlt
    day(deleted="nein"), day(deleted=1),
    day(modified_at="2026-10-07 18:30:00"), day(modified_at="2026-10-07T18:30:00+00:00"),
    day(modified_at="٢026-10-07T18:30:00Z"), day(modified_at=None), day(modified_at="2026-13-07T18:30:00Z"),
    {"slots": "x", "modified_at": "2026-10-07T18:30:00Z", "deleted": False},
    day(slots=()),                                                  # lebender Tag ohne Slots
    day(slots=(SLOT,), deleted=True),                               # Tombstone mit Slots
    day(slots=({"start": "09:00", "end": "08:00"},)),
    day(slots=({"start": "08:00", "end": "12:00", "pause": "x"},)),
    day(slots=({"start": "08:00", "end": "12:00", "kategorie": "a\x00b"},)),
    day(slots=({"start": "08:00", "end": "12:00", "extra": 1},)),
    day(slots=({"start": "08:00", "end": "10:00"}, {"start": "09:00", "end": "11:00"})),
    day(slots=({"start": "00:00", "end": "00:01"},) * 51),
])
def test_a_bad_entry_is_422_invalid_entry(entry):
    error = rejected(body({"2026-10-07": entry}))
    assert (error.status, error.code) == (422, "invalid_entry")
    assert error.message.startswith("2026-10-07:")


def test_one_bad_day_rejects_the_whole_request():
    error = rejected(body({"2026-10-07": day(), "2026-10-06": day(slots=())}))
    assert error.code == "invalid_entry"


def test_at_most_400_days_per_request():
    dates = [(TODAY - datetime.timedelta(days=i)).isoformat() for i in range(401)]
    assert len(parse({d: day() for d in dates[:400]}).entries) == 400
    error = rejected(body({d: day() for d in dates}))
    assert (error.status, error.code) == (422, "invalid_entry")


# --- build_response ----------------------------------------------------------------------------

def _entry(date, *, slots=(SLOT,), modified_at="2026-10-01T10:00:00Z", device="DESK", deleted=False):
    return {"slots": [dict(s) if isinstance(s, dict) else s for s in slots], "modified_at": modified_at,
            "device_id": device, "deleted": deleted}


def _iso(offset):
    return (TODAY + datetime.timedelta(days=offset)).isoformat()


DEFAULTS = {"pause": 30, "weekdays": {}, "category_times": {}}
DESKTOP = {"name": "PC", "version": "1.0.0", "platform": "Linux"}


def respond(merged, *, sent=(), excluded=False, categories=("Projekt",), window_days=90,
            window_max_days=365):
    merged = {"entries": {}, "conflicts": [], "devices": {}, **merged}
    return mobile_sync.build_response(merged, sent_dates=sent, today=TODAY, now=NOW,
                                      excluded=excluded, categories=list(categories),
                                      defaults=DEFAULTS, desktop=DESKTOP,
                                      window_days=window_days, window_max_days=window_max_days)


def test_the_response_carries_the_protocol_fields_and_no_token():
    response = respond({})

    assert response == {
        "protocol": 2, "server_time": NOW, "last_pull_at": NOW, "excluded": False,
        "window_days": 90, "window_ahead_days": 14, "window_max_days": 365, "entries": {},
        "conflicts": [], "categories": ["Projekt"],
        "defaults": DEFAULTS, "desktop": DESKTOP,
        "writable_settings": ["categories", "category_times", "slot_order_mode"], "unpair": True,
        "slot_notes": True, "slot_order": "chrono"}


def test_the_window_is_today_minus_90_days_through_today_plus_14_days():
    merged = {"entries": {
        _iso(-91): _entry(_iso(-91)), _iso(-90): _entry(_iso(-90)),
        _iso(0): _entry(_iso(0)), _iso(1): _entry(_iso(1)),
        _iso(14): _entry(_iso(14)), _iso(15): _entry(_iso(15)),
        _iso(-30): _entry(_iso(-30), slots=(), deleted=True)}}

    response = respond(merged)

    assert sorted(response["entries"]) == sorted([_iso(-90), _iso(-30), _iso(0), _iso(1), _iso(14)])
    assert response["entries"][_iso(-30)]["deleted"] is True    # Tombstones im Fenster reisen mit
    assert response["window_ahead_days"] == mobile_sync.WINDOW_AHEAD_DAYS == 14


def test_future_days_do_not_count_against_the_byte_budget():
    # Das Budget kürzt den Verlauf nach hinten; die 14 Tage nach vorn sind klein und fest.
    big = tuple({"start": "08:00", "end": "09:00", "pause": 0, "kategorie": "K" * 100} for _ in range(50))
    merged = {"entries": {_iso(offset): _entry(_iso(offset), slots=big) for offset in range(1, 15)}}

    response = respond(merged)

    assert len(response["entries"]) == 14 and response["window_days"] == 90


def test_a_conflict_on_a_future_day_inside_the_forward_window_is_visible():
    merged = {"entries": {_iso(5): _entry(_iso(5))},
              "conflicts": [{"kind": "entry", "id": "c1", "key": _iso(5), "candidates": [
                  {"device_id": "DESK", "modified_at": "2026-10-01T10:00:00Z", "slots": [dict(SLOT)]}]}]}

    assert [c["date"] for c in respond(merged)["conflicts"]] == [_iso(5)]


def test_days_the_phone_sent_are_included_outside_the_window():
    merged = {"entries": {"2025-01-15": _entry("2025-01-15"), _iso(-200): _entry(_iso(-200))}}

    entries = respond(merged, sent=["2025-01-15"])["entries"]

    assert sorted(entries) == ["2025-01-15"]


def test_entries_are_sorted_and_use_only_the_four_entry_fields():
    merged = {"entries": {_iso(0): _entry(_iso(0)), _iso(-1): _entry(_iso(-1))}}

    entries = respond(merged)["entries"]

    assert list(entries) == [_iso(-1), _iso(0)]
    assert set(entries[_iso(0)]) == {"slots", "modified_at", "device_id", "deleted"}


def test_foreign_slot_values_are_sanitised_in_the_response():
    dirty = {"start": "08:00", "end": "12:00", "pause": "abc", "kategorie": 5, "send_reminder_minutes": 10}
    merged = {"entries": {_iso(0): _entry(_iso(0), slots=(dirty, "kein Objekt"))}}

    slots = respond(merged)["entries"][_iso(0)]["slots"]

    assert slots == [{"start": "08:00", "end": "12:00", "pause": 0, "kategorie": "", "notiz": ""}]


def test_keys_that_are_not_a_date_are_left_out_of_the_response():
    merged = {"entries": {_iso(0): _entry(_iso(0)), _iso(0) + "x": _entry(_iso(0)),
                          "": _entry(_iso(0)), 5: _entry(_iso(0))}}

    assert list(respond(merged)["entries"]) == [_iso(0)]


def test_a_living_day_without_usable_slots_is_left_out_of_the_response():
    broken = {"slots": "nope", "modified_at": NOW, "device_id": "DESK", "deleted": False}
    merged = {"entries": {_iso(-1): broken, _iso(-2): _entry(_iso(-2), slots=("kein Objekt",)),
                          _iso(0): _entry(_iso(0))}}

    assert list(respond(merged)["entries"]) == [_iso(0)]


@pytest.mark.parametrize("flag", [0, "false", "yes", None, 1])
def test_deleted_is_true_only_for_the_boolean_true(flag):
    merged = {"entries": {_iso(0): _entry(_iso(0), deleted=flag)}}

    entry = respond(merged)["entries"][_iso(0)]

    assert entry["deleted"] is False and entry["slots"] == [{**SLOT, "notiz": ""}]


def test_a_tombstone_never_carries_slots():
    merged = {"entries": {_iso(0): _entry(_iso(0), deleted=True)}}

    assert respond(merged)["entries"][_iso(0)] == {
        "slots": [], "modified_at": "2026-10-01T10:00:00Z", "device_id": "DESK", "deleted": True}


def test_a_sent_day_older_than_the_window_is_included_only_when_sent():
    old = "2025-01-15"
    merged = {"entries": {old: _entry(old)}}

    assert respond(merged)["entries"] == {}
    assert list(respond(merged, sent=[old])["entries"]) == [old]


def test_conflict_candidates_use_the_cleaned_slots():
    dirty = {"start": "08:00", "end": "12:00", "pause": "abc", "kategorie": 5, "send_reminder_minutes": 3}
    conflict = _conflict(_iso(-1))
    conflict["candidates"][0]["slots"] = [dirty, "kein Objekt"]

    versions = respond({"conflicts": [conflict]})["conflicts"][0]["versions"]

    assert versions[0]["slots"] == [{"start": "08:00", "end": "12:00", "pause": 0, "kategorie": "",
                                     "notiz": ""}]


def test_conflicts_are_sorted_by_date():
    merged = {"conflicts": [_conflict(_iso(0)), _conflict(_iso(-2)), _conflict(_iso(-1))]}

    assert [c["date"] for c in respond(merged)["conflicts"]] == [_iso(-2), _iso(-1), _iso(0)]


def _conflict(key, *, resolved=False, kind="entry"):
    return {"id": f"c-{key}", "kind": kind, "key": key, "resolved": resolved,
            "candidates": [
                _entry(key, modified_at="2026-10-07T18:30:00Z", device="PHONE-0001"),
                _entry(key, slots=({"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""},),
                       modified_at="2026-10-07T20:00:00Z", device="DESK")]}


def test_a_conflict_whose_key_is_not_a_date_is_left_out():
    merged = {"conflicts": [_conflict(_iso(-1) + "x"), _conflict(_iso(-1))]}

    assert [c["date"] for c in respond(merged)["conflicts"]] == [_iso(-1)]


def test_open_entry_conflicts_in_the_window_are_listed_with_device_names():
    merged = {"conflicts": [_conflict(_iso(-1))],
              "devices": {"PHONE-0001": {"name": "Pixel", "updated_at": NOW}}}

    conflicts = respond(merged)["conflicts"]

    assert conflicts == [{"id": f"c-{_iso(-1)}", "date": _iso(-1), "versions": [
        {"device": "PHONE-0001", "name": "Pixel", "modified_at": "2026-10-07T18:30:00Z",
         "slots": [{**SLOT, "notiz": ""}]},
        {"device": "DESK", "name": "", "modified_at": "2026-10-07T20:00:00Z",
         "slots": [{"start": "09:00", "end": "13:00", "pause": 0, "kategorie": "", "notiz": ""}]}]}]


def test_resolved_setting_and_out_of_window_conflicts_are_left_out():
    merged = {"conflicts": [
        _conflict(_iso(-1), resolved=True), _conflict("recipient", kind="setting"),
        _conflict(_iso(-200)), _conflict("2025-01-15"), "kein Objekt", {"kind": "entry", "key": 5}]}

    assert [c["date"] for c in respond(merged, sent=["2025-01-15"])["conflicts"]] == ["2025-01-15"]


def test_the_excluded_flag_and_categories_are_passed_through():
    response = respond({}, excluded=True, categories=["A", "B"])
    assert response["excluded"] is True and response["categories"] == ["A", "B"]


# --- Reservierungen -------------------------------------------------------------------------------

RES = {"start": "09:00", "end": "12:00", "kategorie": "Projekt"}


def res_day(*, slots=(RES,), modified_at="2026-10-08T11:00:00Z", deleted=False):
    return {"slots": list(slots), "modified_at": modified_at, "deleted": deleted}


def test_reservations_are_parsed_next_to_the_entries():
    request = mobile_sync.parse_request(
        body({}, reservations={"2026-10-20": res_day()}), now=NOW, today=TODAY)

    assert request.reservations == {"2026-10-20": res_day()}


def test_a_request_without_reservations_has_none():
    assert parse({}).reservations == {}


def test_a_bad_reservation_is_422_invalid_entry_and_names_the_day():
    error = rejected(body({}, reservations={"2027-12-01": res_day()}))   # mehr als 365 Tage voraus

    assert (error.status, error.code) == (422, "invalid_entry")
    assert "2027-12-01" in error.message


def test_the_clock_check_comes_before_the_reservations():
    error = rejected(body({}, client_time="2026-10-08T13:00:00Z",
                          reservations={"2027-12-01": res_day()}))

    assert error.code == "clock_skew"


def test_reservations_are_ignored_not_rejected_when_the_feature_is_off():
    request = mobile_sync.parse_request(
        body({}, reservations={"2026-10-01": res_day(), "x": 1}), now=NOW, today=TODAY,
        accept_reservations=False)

    assert request.reservations == {}


# --- perform_sync ---------------------------------------------------------------------------------

PHONE = "phone-0001"


@pytest.fixture
def env(tmp_path):
    settings = Settings(str(tmp_path / "settings.json"))
    settings.device_id_for_sync = "DESK"
    return types.SimpleNamespace(
        storage=Storage(str(tmp_path / "zeiterfassung.json"), device_id="DESK"),
        settings=settings,
        conflicts=ConflictsStore(str(tmp_path / "conflicts.json")),
        base=str(tmp_path))


def put_desktop(env, date, *, slots=(SLOT,), modified_at, device="DESK", deleted=False):
    raw = dict(env.storage.get_all_raw())
    raw[date] = {"slots": [dict(s) for s in slots], "modified_at": modified_at,
                 "device_id": device, "deleted": deleted}
    env.storage.apply_merge(raw)


def run(env, entries, *, last_pull_at="", now=NOW, wish=None, **over):
    extra = {} if wish is None else {"window_days": wish}
    request = mobile_sync.parse_request(body(entries, **extra), now=now)
    kwargs = dict(device_id=PHONE, device_name="Pixel", last_pull_at=last_pull_at,
                  categories=["Projekt"], storage=env.storage, settings=env.settings,
                  conflicts_store=env.conflicts, base=env.base, now=now, today=TODAY,
                  desktop=DESKTOP)
    kwargs.update(over)
    return mobile_sync.perform_sync(request, **kwargs)


def test_a_new_day_from_the_phone_is_stored_under_the_device_of_the_token(env):
    response = run(env, {"2026-10-07": day(device_id="evil")})

    stored = env.storage.get_all_raw()["2026-10-07"]
    assert stored["device_id"] == PHONE and stored["slots"] == [SLOT] and not stored["deleted"]
    assert response["entries"]["2026-10-07"]["device_id"] == PHONE


def test_the_phone_appears_with_its_name_in_the_device_registry(env):
    run(env, {"2026-10-07": day()})
    assert env.settings.get("known_devices")[PHONE]["name"] == "Pixel"


def test_a_newer_phone_change_wins_without_a_conflict(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-01T10:00:00Z")

    run(env, {"2026-10-07": day(slots=({"start": "07:00", "end": "11:00"},),
                                modified_at="2026-10-07T18:30:00Z")},
        last_pull_at="2026-10-05T00:00:00Z")

    assert env.storage.get("2026-10-07")["slots"][0]["start"] == "07:00"
    assert env.conflicts.get_all() == []


def test_a_phone_tombstone_deletes_an_older_desktop_day(env):
    put_desktop(env, "2026-10-05", modified_at="2026-10-05T10:00:00Z")

    response = run(env, {"2026-10-05": tomb("2026-10-07T18:30:00Z")},
                   last_pull_at="2026-10-06T00:00:00Z")

    assert env.storage.get("2026-10-05") is None
    assert env.storage.get_all_raw()["2026-10-05"]["deleted"] is True
    assert response["entries"]["2026-10-05"]["deleted"] is True


def test_a_change_on_both_sides_becomes_a_conflict(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-07T20:00:00Z",
                slots=({"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""},))

    response = run(env, {"2026-10-07": day(modified_at="2026-10-07T18:30:00Z")},
                   last_pull_at="2026-10-06T00:00:00Z")

    stored = env.conflicts.get_all()
    assert len(stored) == 1 and stored[0]["key"] == "2026-10-07" and not stored[0]["resolved"]
    assert [c["date"] for c in response["conflicts"]] == ["2026-10-07"]
    assert {v["device"] for v in response["conflicts"][0]["versions"]} == {PHONE, "DESK"}
    assert response["entries"]["2026-10-07"]["slots"][0]["start"] == "09:00"    # LWW: der jüngere


def test_the_first_sync_turns_every_differing_day_into_a_conflict(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-01T10:00:00Z",
                slots=({"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""},))

    run(env, {"2026-10-07": day(modified_at="2026-10-07T18:30:00Z")}, last_pull_at="")

    assert len(env.conflicts.get_all()) == 1


def test_the_same_request_twice_changes_nothing_and_adds_no_conflict(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-07T20:00:00Z",
                slots=({"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""},))
    entries = {"2026-10-07": day(modified_at="2026-10-07T18:30:00Z"), "2026-10-06": day()}

    first = run(env, entries, last_pull_at="")
    stored = dict(env.storage.get_all_raw())
    second = run(env, entries, last_pull_at="")

    assert len(env.conflicts.get_all()) == 1
    assert env.storage.get_all_raw() == stored
    assert second["entries"] == first["entries"]


def test_a_phone_offline_longer_than_the_last_compaction_cannot_resurrect_a_day(env):
    env.settings.set("gc_watermark", "2026-10-01T00:00:00Z")

    response = run(env, {"2026-08-15": day(modified_at="2026-08-15T10:00:00Z")},
                   last_pull_at="2026-09-01T00:00:00Z")

    assert response["excluded"] is True
    assert "2026-08-15" not in env.storage.get_all_raw()
    assert "2026-08-15" not in response["entries"]


def test_excluded_is_false_without_or_after_the_watermark(env):
    env.settings.set("gc_watermark", "2026-10-01T00:00:00Z")
    assert run(env, {}, last_pull_at="")["excluded"] is False
    assert run(env, {}, last_pull_at="2026-10-02T00:00:00Z")["excluded"] is False


def test_a_successful_sync_leaves_no_journal_and_marks_the_machine_as_synced(env):
    assert not sync_history.ever_synced(env.base)

    run(env, {"2026-10-07": day()})

    assert sync_journal.JOURNAL_FILENAME not in os.listdir(env.base)
    assert sync_history.ever_synced(env.base)


def test_a_busy_guard_is_503_and_nothing_is_applied(env):
    guard = threading.Lock()
    guard.acquire()

    with pytest.raises(SyncError) as excinfo:
        run(env, {"2026-10-07": day()}, sync_guard=guard)

    assert (excinfo.value.status, excinfo.value.code) == (503, "busy")
    assert env.storage.get_all_raw() == {} and not sync_history.ever_synced(env.base)
    assert guard.locked()                                      # der fremde Halter bleibt Halter


def test_the_guard_is_released_after_success_and_after_an_error(env, monkeypatch):
    guard = threading.Lock()
    run(env, {"2026-10-07": day()}, sync_guard=guard)
    assert guard.acquire(blocking=False)
    guard.release()

    def boom(*args, **kwargs):
        raise RuntimeError("Platte voll")
    monkeypatch.setattr(sync_journal, "apply_merged_doc_journaled", boom)
    with pytest.raises(RuntimeError):
        run(env, {"2026-10-06": day()}, sync_guard=guard)
    assert guard.acquire(blocking=False)


def test_snapshot_merge_and_apply_run_under_the_data_lock(env, monkeypatch):
    lock = threading.RLock()
    seen = {}
    real = sync_journal.apply_merged_doc_journaled

    def spy(*args, **kwargs):
        seen["owned"] = lock._is_owned()
        return real(*args, **kwargs)
    monkeypatch.setattr(sync_journal, "apply_merged_doc_journaled", spy)

    run(env, {"2026-10-07": day()}, data_lock=lock)

    assert seen == {"owned": True}
    assert lock.acquire(blocking=False)                        # und danach wieder frei


def test_the_response_has_the_window_and_the_categories(env):
    put_desktop(env, "2026-10-01", modified_at="2026-10-01T10:00:00Z")
    put_desktop(env, "2025-01-15", modified_at="2025-01-15T10:00:00Z")

    response = run(env, {}, last_pull_at="2026-10-02T00:00:00Z")

    assert sorted(response["entries"]) == ["2026-10-01"]
    assert response["categories"] == ["Projekt"] and response["last_pull_at"] == NOW


def test_perform_sync_overrides_a_device_id_that_slipped_into_the_request(env):
    # Zweite Linie hinter parse_request: selbst ein von Hand gebauter Request kann
    # nicht als anderes Gerät schreiben.
    request = mobile_sync.SyncRequest(NOW, {"2026-10-07": {
        "slots": [SLOT], "modified_at": "2026-10-07T18:30:00Z", "deleted": False,
        "device_id": "evil"}})

    mobile_sync.perform_sync(
        request, device_id=PHONE, device_name="Pixel", last_pull_at="", categories=[],
        storage=env.storage, settings=env.settings, conflicts_store=env.conflicts,
        base=env.base, now=NOW, today=TODAY, desktop=DESKTOP)

    assert env.storage.get_all_raw()["2026-10-07"]["device_id"] == PHONE


@pytest.mark.parametrize("phone_stamp", [
    pytest.param("2026-10-07T11:54:00Z", id="slow-phone-clock"),
    pytest.param("2026-10-07T12:00:00Z", id="same-second-as-last-pull"),
])
def test_a_phone_edit_after_the_last_pull_wins_even_with_a_stamp_before_it(env, phone_stamp):
    # Das Handy schickt nur Tage, die es seit dem letzten Abgleich geändert hat. Sein
    # Stempel stammt von der Handy-Uhr, last_pull_at von der des Desktops: bei einer
    # nachgehenden Uhr läge er sonst vor last_pull_at und verlöre still gegen die
    # Desktop-Version, ohne Konflikt.
    put_desktop(env, "2026-10-07", modified_at="2026-10-07T11:57:00Z",
                slots=({"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""},))
    corrected = {"start": "07:00", "end": "11:00", "pause": 0, "kategorie": ""}

    response = run(env, {"2026-10-07": day(slots=(corrected,), modified_at=phone_stamp)},
                   last_pull_at="2026-10-07T12:00:00Z")

    assert env.storage.get("2026-10-07")["slots"][0]["start"] == "07:00"
    assert env.conflicts.get_all() == []
    assert response["entries"]["2026-10-07"]["slots"] == [{**corrected, "notiz": ""}]
    assert response["entries"]["2026-10-07"]["device_id"] == PHONE


def test_a_sent_day_older_than_the_window_comes_back_from_perform_sync(env):
    old = "2026-01-15"                      # TODAY - 90 Tage liegt davor
    response = run(env, {old: day(modified_at="2026-10-07T18:30:00Z")})

    assert list(response["entries"]) == [old]


def test_perform_sync_sends_defaults_from_the_settings_and_the_desktop_info(env):
    env.settings.set("default_pause", 20)

    response = run(env, {})

    assert response["defaults"]["pause"] == 20 and response["desktop"] == DESKTOP


def test_the_window_follows_the_granted_days_not_the_constant():
    merged = {"entries": {_iso(-100): _entry(_iso(-100)), _iso(-10): _entry(_iso(-10))}}

    assert sorted(respond(merged, window_days=90)["entries"]) == [_iso(-10)]
    wide = respond(merged, window_days=180)
    assert sorted(wide["entries"]) == [_iso(-100), _iso(-10)] and wide["window_days"] == 180


def test_perform_sync_grants_the_wish_up_to_the_setting(env):
    env.settings.set("mobile_window_max_days", 180)

    assert run(env, {}, wish=365)["window_days"] == 180         # Wunsch über der Obergrenze
    assert run(env, {}, wish=120)["window_days"] == 120
    assert run(env, {})["window_days"] == 90                    # kein Wunsch
    assert run(env, {})["window_max_days"] == 180


def test_perform_sync_reads_the_setting_on_every_call(env):
    assert run(env, {}, wish=365)["window_days"] == 365
    env.settings.set("mobile_window_max_days", 30)
    assert run(env, {}, wish=365)["window_days"] == 30


# --- perform_sync mit Reservierungen --------------------------------------------------------------

def run_res(env, store, reservations, *, report=None, data_lock=None, accept=True):
    request = mobile_sync.parse_request(
        body({}, reservations=reservations), now=NOW, today=TODAY, accept_reservations=accept)
    return mobile_sync.perform_sync(
        request, device_id=PHONE, device_name="Pixel", last_pull_at="", categories=["Projekt"],
        storage=env.storage, settings=env.settings, conflicts_store=env.conflicts,
        base=env.base, now=NOW, today=TODAY, desktop=DESKTOP, data_lock=data_lock,
        reservation_store=store, report=report)


@pytest.fixture
def res_store(env):
    return ReservationStore(os.path.join(env.base, "reservations.json"))


def test_perform_sync_merges_reservations_and_returns_the_active_days(env, res_store):
    env.settings.set_many({"reservations_enabled": True})
    report = mobile_sync.SyncReport()

    response = run_res(env, res_store, {"2026-10-20": res_day()}, report=report)

    assert report.reservations_changed is True
    # Der Tag trägt den Empfangszeitpunkt als Stempel (NOW), nicht den älteren des Handys.
    expected = res_day(modified_at=NOW)
    expected["slots"] = [{**slot, "pause": 0} for slot in expected["slots"]]   # Antwort trägt immer `pause`
    assert response["reservations"] == {"2026-10-20": expected}
    assert response["reservation_pause"] is True
    assert res_store.get("2026-10-20") is not None


def test_perform_sync_repeating_the_same_request_reports_no_change(env, res_store):
    env.settings.set_many({"reservations_enabled": True})
    run_res(env, res_store, {"2026-10-20": res_day()})
    report = mobile_sync.SyncReport()

    run_res(env, res_store, {"2026-10-20": res_day()}, report=report)

    assert report.reservations_changed is False


@pytest.mark.parametrize("stamp, taken", [
    ("2026-10-08T14:00:00Z", True),
    ("2026-10-08T12:15:00Z", False),                                  # noch in der Toleranz: gewöhnliches LWW
])
def test_a_new_reservation_over_a_desktop_tombstone_from_the_future_is_taken(env, res_store, stamp, taken):
    env.settings.set_many({"reservations_enabled": True})
    res_store.apply_reconciled({"2026-10-20": {"slots": [], "modified_at": stamp, "deleted": True}})

    response = run_res(env, res_store, {"2026-10-20": res_day()})

    assert ("2026-10-20" in response["reservations"]) is taken
    assert res_store.get_all_raw()["2026-10-20"]["deleted"] is not taken


def test_perform_sync_leaves_reservations_alone_when_the_feature_is_off(env, res_store):
    report = mobile_sync.SyncReport()

    response = run_res(env, res_store, {"2026-10-20": res_day()}, report=report)

    assert "reservations" not in response
    assert report.reservations_changed is False
    assert res_store.get_all_raw() == {}


def test_perform_sync_with_the_feature_off_does_not_reject_garbage(env, res_store):
    response = run_res(env, res_store, {"2026-10-01": "kaputt"}, accept=False)

    assert "reservations" not in response


def test_perform_sync_without_a_store_has_no_reservations_field(env):
    env.settings.set_many({"reservations_enabled": True})

    assert "reservations" not in run(env, {})


def test_perform_sync_writes_reservations_inside_the_data_lock(env, res_store):
    env.settings.set_many({"reservations_enabled": True})
    inside = []
    real = res_store.merge_phone

    class Spy:
        def __init__(self):
            self.depth = 0

        def __enter__(self):
            self.depth += 1

        def __exit__(self, *exc):
            self.depth -= 1

    spy = Spy()

    def merge(days, **kwargs):
        inside.append(spy.depth)
        return real(days, **kwargs)

    res_store.merge_phone = merge
    run_res(env, res_store, {"2026-10-20": res_day()}, data_lock=spy)

    assert inside == [1]


# --- Einstellungen --------------------------------------------------------------------------------

SET_STAMP = "2026-10-08T11:00:00Z"


def setting(value, modified_at=SET_STAMP):
    return {"value": value, "modified_at": modified_at}


def desktop_setting(env, key, value, modified_at):
    env.settings.apply_synced({key: {"value": value, "modified_at": modified_at, "device_id": "DESK"}})


def run_settings(env, settings, *, last_pull_at="", **over):
    request = mobile_sync.parse_request(body({}, settings=settings), now=NOW, today=TODAY)
    kwargs = dict(device_id=PHONE, device_name="Pixel", last_pull_at=last_pull_at,
                  storage=env.storage, settings=env.settings, conflicts_store=env.conflicts,
                  base=env.base, now=NOW, today=TODAY, desktop=DESKTOP)
    kwargs.update(over)
    return mobile_sync.perform_sync(request, **kwargs)


def test_the_response_names_the_settings_the_phone_may_write(env):
    response = run_settings(env, {})
    assert response["writable_settings"] == ["categories", "category_times", "slot_order_mode"]


def test_settings_are_parsed_next_to_the_entries():
    request = mobile_sync.parse_request(body({}, settings={"categories": setting(["A"])}), now=NOW, today=TODAY)
    assert request.settings == {"categories": {"value": ["A"], "modified_at": SET_STAMP}}


def test_a_request_without_settings_has_none():
    assert parse({}).settings == {}


def test_a_forbidden_setting_key_is_422_invalid_entry_and_names_the_key():
    error = rejected(body({}, settings={"hourly_rate": setting(100)}))
    assert (error.status, error.code) == (422, "invalid_entry")
    assert "hourly_rate" in error.message


def test_the_clock_check_comes_before_the_settings():
    error = rejected(body({}, client_time="2026-10-08T13:00:00Z", settings={"hourly_rate": setting(1)}))
    assert error.code == "clock_skew"


def test_a_phone_change_wins_and_the_response_has_the_state_after_applying(env):
    desktop_setting(env, "categories", ["Alt"], "2026-10-01T10:00:00Z")

    response = run_settings(env, {"categories": setting(["Neu", "Intern"]),
                                  "category_times": setting({"Neu": {"start": "09:00", "pause": 30}})},
                            last_pull_at="2026-10-05T00:00:00Z")

    assert env.settings.get("categories") == ["Neu", "Intern"]
    assert response["categories"] == ["Neu", "Intern"]
    assert response["defaults"]["category_times"] == {"Neu": {"start": "09:00", "pause": 30}}


def test_a_slow_phone_clock_still_wins_against_an_older_desktop_value(env):
    desktop_setting(env, "categories", ["Alt"], "2026-10-04T10:00:00Z")

    # Das Handy hat nach dem letzten Abgleich (10-05) geändert, seine Uhr geht nach.
    run_settings(env, {"categories": setting(["Neu"], modified_at="2026-10-03T00:00:00Z")},
                 last_pull_at="2026-10-05T00:00:00Z")

    assert env.settings.get("categories") == ["Neu"]


def test_a_change_on_both_sides_becomes_a_setting_conflict_and_the_newer_wins(env):
    desktop_setting(env, "categories", ["Desktop"], "2026-10-06T10:00:00Z")

    response = run_settings(env, {"categories": setting(["Handy"], modified_at="2026-10-08T10:00:00Z")},
                            last_pull_at="2026-10-05T00:00:00Z")

    conflicts = env.conflicts.get_all()
    assert [(c["kind"], c["key"]) for c in conflicts] == [("setting", "categories")]
    assert env.settings.get("categories") == ["Handy"]
    assert response["conflicts"] == []                     # das Handy zeigt nur Einträge


def test_the_same_request_twice_changes_nothing_and_makes_no_second_conflict(env):
    desktop_setting(env, "categories", ["Alt"], "2026-10-01T10:00:00Z")
    first = run_settings(env, {"categories": setting(["Neu"])}, last_pull_at="2026-10-05T00:00:00Z")
    before = (env.settings.get("categories"), len(env.conflicts.get_all()))

    again = run_settings(env, {"categories": setting(["Neu"])}, last_pull_at="2026-10-05T00:00:00Z")

    assert (env.settings.get("categories"), len(env.conflicts.get_all())) == before
    assert again["categories"] == first["categories"]


def test_a_retry_after_a_lost_response_adds_no_conflict_and_keeps_the_value(env):
    desktop_setting(env, "categories", ["Alt"], "2026-10-01T10:00:00Z")
    run_settings(env, {"categories": setting(["Neu"])}, last_pull_at="2026-10-05T00:00:00Z")
    stored = (env.settings.get("categories"), len(env.conflicts.get_all()))

    # Die erste Antwort ging verloren, die Route hat aber `last_pull_at` schon vorgerückt: das Handy
    # schickt denselben Block noch einmal, jetzt mit dem neuen Abgleichstand.
    again = run_settings(env, {"categories": setting(["Neu"])}, last_pull_at="2026-10-08T11:59:00Z")

    assert (env.settings.get("categories"), len(env.conflicts.get_all())) == stored
    assert again["categories"] == ["Neu"]


def test_a_per_day_category_the_phone_sends_back_stays_bit_identical(env):
    times = {"Support": {"mode": "per_day", "pause": 15,
                         "days": {"fri": {"start": "07:00", "end": "11:00"}}},
             "Projekt": {"start": "09:00", "end": "17:00", "pause": 45}}
    desktop_setting(env, "categories", ["Support", "Projekt"], "2026-10-01T10:00:00Z")
    desktop_setting(env, "category_times", times, "2026-10-01T10:00:00Z")

    run_settings(env, {"categories": setting(["Support", "Projekt", "Neu"]), "category_times": setting(times)},
                 last_pull_at="2026-10-05T00:00:00Z")

    assert env.settings.get("category_times") == times


def test_category_times_alone_with_an_unknown_name_is_422_and_applies_nothing(env):
    desktop_setting(env, "categories", ["A"], "2026-10-01T10:00:00Z")
    request = mobile_sync.parse_request(
        body({"2026-10-07": day()}, settings={"category_times": setting({"Fremd": {"pause": 5}})}),
        now=NOW, today=TODAY)

    with pytest.raises(SyncError) as excinfo:
        mobile_sync.perform_sync(request, device_id=PHONE, device_name="Pixel", last_pull_at="",
                                 storage=env.storage, settings=env.settings, conflicts_store=env.conflicts,
                                 base=env.base, now=NOW, today=TODAY, desktop=DESKTOP)

    assert (excinfo.value.status, excinfo.value.code) == (422, "invalid_entry")
    assert env.storage.get("2026-10-07") is None
    assert env.settings.get("category_times") == {}


def test_without_a_categories_argument_the_response_reads_the_settings(env):
    desktop_setting(env, "categories", ["Aus den Einstellungen"], "2026-10-01T10:00:00Z")
    assert run_settings(env, {})["categories"] == ["Aus den Einstellungen"]


# --- Erinnerungen (#331) --------------------------------------------------------------------------

SECRET = "Q" * 43


def test_push_switched_off_wins_over_a_secret():
    request = parse(push={"enabled": False, "relay_secret": SECRET})
    assert request.push_disabled is True and request.relay_secret is None
    assert parse().push_disabled is False


def test_a_valid_relay_secret_is_read_from_the_push_part():
    assert parse(push={"relay_secret": SECRET}).relay_secret == SECRET


@pytest.mark.parametrize("push", [None, 5, "x", [], {}, {"relay_secret": 5}, {"relay_secret": "kurz"},
                                  {"relay_secret": "Q" * 44}])
def test_an_unusable_push_part_is_discarded_without_failing_the_request(push):
    assert parse(push=push).relay_secret is None


def test_a_request_without_a_push_part_has_no_secret():
    assert parse().relay_secret is None


def test_the_response_carries_the_reminders_block_even_when_everything_is_off(env):
    response = run(env, {})
    assert response["reminders"] == {
        "reservation": {"enabled": False, "minutes_before": 15}, "send": {"enabled": False, "at": []}}


def test_the_reminders_block_follows_the_settings_after_applying(env):
    env.settings.set("mobile_push_enabled", True)
    env.settings.set("send_reminder_enabled", True)
    env.settings.set("send_reminder_day", 28)
    response = run(env, {}, local_now=datetime.datetime(2026, 10, 8, 8, 0))
    assert response["reminders"]["send"]["enabled"] is True
    assert response["reminders"]["send"]["at"]


def test_build_response_leaves_the_block_out_when_none_is_given():
    assert "reminders" not in respond({})


def test_every_response_announces_the_unpair_capability(env):
    assert run(env, {})["unpair"] is True


def test_the_response_names_the_slot_order_and_defaults_to_chronological(env):
    assert respond({})["slot_order"] == "chrono"
    assert run(env, {})["slot_order"] == "chrono"


def test_the_response_carries_the_configured_slot_order(env):
    env.settings.set("slot_order_mode", "category")
    assert run(env, {})["slot_order"] == "category"
    env.settings.set("slot_order_mode", "kaputt")          # Fremdwert aus dem Sync: gilt als chrono
    assert run(env, {})["slot_order"] == "chrono"


def test_a_slot_order_from_the_phone_is_applied_and_named_in_the_response(env):
    desktop_setting(env, "slot_order_mode", "chrono", "2026-10-01T10:00:00Z")

    response = run_settings(env, {"slot_order_mode": setting("custom")}, last_pull_at="2026-10-05T00:00:00Z")

    assert env.settings.get("slot_order_mode") == "custom"
    assert response["slot_order"] == "custom"


def test_an_invalid_slot_order_is_422_invalid_entry_and_changes_nothing(env):
    error = rejected(body({}, settings={"slot_order_mode": setting("alphabetisch")}))
    assert (error.status, error.code) == (422, "invalid_entry")
    assert "slot_order_mode" in error.message
    assert env.settings.get("slot_order_mode") == "chrono"


# --- Notizen (#519) ---------------------------------------------------------------------------

NOTE_SLOT = {**SLOT, "notiz": "Kunde Mustermann"}
LATE = {"start": "13:00", "end": "17:00", "pause": 30, "kategorie": "Büro"}


def test_a_day_whose_slots_all_carry_a_note_gets_entry_notes_and_four_field_slots():
    parsed = parse({"2026-10-07": day(slots=(NOTE_SLOT, {**LATE, "notiz": "  "}))})

    entry = parsed.entries["2026-10-07"]
    assert entry["notes"] == {"08:00": "Kunde Mustermann"}
    assert entry["slots"] == [SLOT, LATE]


def test_a_day_without_any_note_has_no_notes_key():
    entry = parse({"2026-10-07": day(slots=(SLOT, LATE))}).entries["2026-10-07"]
    assert "notes" not in entry
    assert all("notiz" not in slot for slot in entry["slots"])


def test_a_day_with_empty_notes_on_all_slots_carries_an_empty_notes_key():
    entry = parse({"2026-10-07": day(slots=({**SLOT, "notiz": ""},))}).entries["2026-10-07"]
    assert entry["notes"] == {}


def test_notes_on_only_some_slots_of_a_day_is_422_invalid_entry():
    error = rejected(body({"2026-10-07": day(slots=(NOTE_SLOT, LATE))}))
    assert (error.status, error.code) == (422, "invalid_entry")
    assert "notiz" in error.message and "2026-10-07" in error.message


@pytest.mark.parametrize("note", ["x" * 201, "a\nb", 5, None])
def test_an_invalid_note_is_422_invalid_entry(note):
    error = rejected(body({"2026-10-07": day(slots=({**SLOT, "notiz": note},))}))
    assert (error.status, error.code) == (422, "invalid_entry")


def put_desktop_notes(env, date, notes, *, slots=(SLOT,), modified_at="2026-10-01T10:00:00Z"):
    raw = dict(env.storage.get_all_raw())
    raw[date] = {"slots": [dict(s) for s in slots], "notes": dict(notes), "modified_at": modified_at,
                 "device_id": "DESK", "deleted": False}
    env.storage.apply_merge(raw)


def test_an_old_pwa_editing_a_day_keeps_the_desktop_note(env):
    put_desktop_notes(env, "2026-10-07", {"08:00": "Kunde Mustermann"})

    response = run(env, {"2026-10-07": day(slots=({**SLOT, "pause": 15},))},
                   last_pull_at="2026-10-05T00:00:00Z")

    stored = env.storage.get_all_raw()["2026-10-07"]
    assert stored["slots"] == [{**SLOT, "pause": 15}]
    assert stored["notes"] == {"08:00": "Kunde Mustermann"}
    assert response["entries"]["2026-10-07"]["slots"] == [{**SLOT, "pause": 15, "notiz": "Kunde Mustermann"}]
    assert env.conflicts.get_all() == []


def test_a_new_pwa_removes_the_note_with_empty_notes(env):
    put_desktop_notes(env, "2026-10-07", {"08:00": "Kunde Mustermann"})

    response = run(env, {"2026-10-07": day(slots=({**SLOT, "notiz": ""},))},
                   last_pull_at="2026-10-05T00:00:00Z")

    assert env.storage.get_all_raw()["2026-10-07"]["notes"] == {}
    assert response["entries"]["2026-10-07"]["slots"] == [{**SLOT, "notiz": ""}]


@pytest.mark.parametrize("desktop", ["none", "plain", "tombstone"])
def test_empty_notes_on_a_day_the_desktop_never_noted_are_not_written(env, desktop):
    if desktop == "plain":
        put_desktop(env, "2026-10-07", modified_at="2026-10-01T10:00:00Z")
    elif desktop == "tombstone":
        put_desktop(env, "2026-10-07", slots=(), deleted=True, modified_at="2026-10-01T10:00:00Z")

    run(env, {"2026-10-07": day(slots=({**SLOT, "notiz": ""},))}, last_pull_at="2026-10-05T00:00:00Z")

    stored = env.storage.get_all_raw()["2026-10-07"]
    assert "notes" not in stored and stored["slots"] == [SLOT]


def put_desktop_tombstone(env, date, *, notes=None, modified_at="2026-10-01T10:00:00Z"):
    raw = dict(env.storage.get_all_raw())
    raw[date] = {"slots": [], "modified_at": modified_at, "device_id": "DESK", "deleted": True}
    if notes is not None:
        raw[date]["notes"] = notes
    env.storage.apply_merge(raw)


@pytest.mark.parametrize("desktop", ["live", "tombstone"])
def test_a_phone_tombstone_keeps_the_notes_key_of_the_desktop_day(env, desktop):
    if desktop == "live":
        put_desktop_notes(env, "2026-10-07", {"08:00": "Kunde Mustermann"})
    else:
        put_desktop_tombstone(env, "2026-10-07", notes={})

    run(env, {"2026-10-07": tomb()}, last_pull_at="2026-10-05T00:00:00Z")

    stored = env.storage.get_all_raw()["2026-10-07"]
    assert stored["deleted"] is True and stored["slots"] == []
    assert stored["notes"] == {}


def test_a_phone_tombstone_on_a_day_without_the_key_has_four_keys(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-01T10:00:00Z")

    run(env, {"2026-10-07": tomb()}, last_pull_at="2026-10-05T00:00:00Z")

    assert set(env.storage.get_all_raw()["2026-10-07"]) == {"slots", "modified_at", "device_id", "deleted"}


def test_empty_notes_from_the_phone_stay_on_a_desktop_tombstone_with_the_key(env):
    put_desktop_tombstone(env, "2026-10-07", notes={})

    run(env, {"2026-10-07": day(slots=({**SLOT, "notiz": ""},))}, last_pull_at="2026-10-05T00:00:00Z")

    stored = env.storage.get_all_raw()["2026-10-07"]
    assert stored["deleted"] is False and stored["notes"] == {}


def test_phone_deletes_a_noted_day_and_a_stale_state_does_not_bring_the_note_back(env):
    put_desktop_notes(env, "2026-10-07", {"08:00": "Kunde Mustermann"})
    stale = dict(env.storage.get_all_raw()["2026-10-07"])

    run(env, {"2026-10-07": tomb()}, last_pull_at="2026-10-05T00:00:00Z")
    env.storage.save("2026-10-07", [{**SLOT, "notiz": ""}])
    recreated = env.storage.get_all_raw()["2026-10-07"]
    assert recreated["notes"] == {}

    doc = {"schema_version": 4, "entries": {"2026-10-07": stale}, "settings": {}, "conflicts": []}
    mine = {"schema_version": 4, "entries": {"2026-10-07": recreated}, "settings": {}, "conflicts": []}
    for merged in (sync.merge(mine, doc, "2026-10-05T00:00:00Z"),
                   sync.merge(doc, mine, "2026-10-05T00:00:00Z")):
        assert merged["entries"]["2026-10-07"] == recreated


@pytest.mark.parametrize("noted", [True, False])
def test_a_day_the_phone_recreates_without_notiz_takes_the_key_of_the_desktop_tombstone(
        env, noted, monkeypatch):
    """Die ausgelieferte PWA schickt kein `notiz`. Ein Tag, den der Desktop mit Notiz gelöscht hat,
    bekommt beim Neuanlegen `notes: {}`; sonst füllte ein Gerät mit dem alten Stand die Notiz nach."""
    if noted:
        put_desktop_notes(env, "2026-10-07", {"08:00": "Kunde Mustermann"})
    else:
        put_desktop(env, "2026-10-07", modified_at="2026-10-01T10:00:00Z")
    monkeypatch.setattr(storage_module, "utc_now_iso", lambda: "2026-10-06T10:00:00Z")
    env.storage.delete("2026-10-07")

    run(env, {"2026-10-07": day()}, last_pull_at="2026-10-05T00:00:00Z")

    stored = env.storage.get_all_raw()["2026-10-07"]
    assert stored["deleted"] is False and stored["slots"] == [SLOT]
    if noted:
        assert stored["notes"] == {}
    else:
        assert "notes" not in stored


def test_a_new_pwa_sets_a_note(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-01T10:00:00Z")

    response = run(env, {"2026-10-07": day(slots=(NOTE_SLOT, {**LATE, "notiz": ""}))},
                   last_pull_at="2026-10-05T00:00:00Z")

    assert env.storage.get_all_raw()["2026-10-07"]["notes"] == {"08:00": "Kunde Mustermann"}
    assert env.storage.get("2026-10-07")["slots"][0]["notiz"] == "Kunde Mustermann"
    assert response["entries"]["2026-10-07"]["slots"] == [NOTE_SLOT, {**LATE, "notiz": ""}]


def test_every_response_announces_slot_notes(env):
    assert respond({})["slot_notes"] is True
    assert run(env, {})["slot_notes"] is True


def test_conflict_versions_carry_the_notes_of_their_candidate():
    conflict = _conflict(_iso(-1))
    conflict["candidates"][1]["notes"] = {"09:00": "Kunde", "10:00": "ohne Slot"}

    versions = respond({"conflicts": [conflict]})["conflicts"][0]["versions"]

    assert versions[0]["slots"] == [{**SLOT, "notiz": ""}]
    assert versions[1]["slots"] == [{"start": "09:00", "end": "13:00", "pause": 0, "kategorie": "",
                                     "notiz": "Kunde"}]


def test_stored_notes_and_starts_that_are_foreign_data_do_not_break_the_response():
    weird = [{"start": ["08:00"], "end": "12:00", "pause": 0, "kategorie": ""},
             {"start": "13:00", "end": "17:00", "pause": 0, "kategorie": ""}]
    for notes in ({"13:00": "a\x00b" + "x" * 300}, ["kein Objekt"], {"13:00": 5}, None):
        entry = {**_entry(_iso(0), slots=weird), "notes": notes}

        slots = respond({"entries": {_iso(0): entry}})["entries"][_iso(0)]["slots"]

        assert all(isinstance(s["notiz"], str) and len(s["notiz"]) <= 200 for s in slots)
        assert slots[-1]["notiz"] in ("", "ab" + "x" * 198)


# --- Krankheitstage ------------------------------------------------------------------------------

from src import api_summary  # noqa: E402
from src.sick_days import SickStore  # noqa: E402
from tests import test_mobile_routes as mr  # noqa: E402


@pytest.fixture
def sick_store(env):
    return SickStore(os.path.join(env.base, "sick.json"), device_id="DESK")


def sick_day(minutes=None, *, modified_at="2026-10-07T18:30:00Z", deleted=False):
    day = {"modified_at": modified_at, "deleted": deleted}
    if minutes is not None:
        day["minutes"] = minutes
    return day


def desk_sick(minutes, *, modified_at="2026-10-01T10:00:00Z", deleted=False, device="DESK"):
    return {"minutes": minutes, "modified_at": modified_at, "device_id": device, "deleted": deleted}


def run_sick(env, store, sick, *, entries=None, last_pull_at="", res_store=None, reservations=None,
             vacation_store=None, wish=None):
    extra = {} if reservations is None else {"reservations": reservations}
    if wish is not None:
        extra["window_days"] = wish
    request = mobile_sync.parse_request(body(entries or {}, sick=sick, **extra), now=NOW, today=TODAY)
    return mobile_sync.perform_sync(
        request, device_id=PHONE, device_name="Pixel", last_pull_at=last_pull_at,
        categories=["Projekt"], storage=env.storage, settings=env.settings,
        conflicts_store=env.conflicts, base=env.base, now=NOW, today=TODAY, desktop=DESKTOP,
        reservation_store=res_store, sick_store=store, vacation_store=vacation_store)


@pytest.mark.parametrize("day", [
    {"modified_at": "2026-10-07T18:30:00Z", "deleted": False, "minutes": 1441},
    {"modified_at": "2026-10-07T18:30:00Z", "deleted": False, "minutes": -5},
    {"modified_at": "2026-10-08T12:15:01Z", "deleted": False},
    {"modified_at": "2026-10-07T18:30:00Z", "deleted": False, "device_id": "evil"},
])
def test_parse_sick_rejects_bad_minutes_future_stamp_and_unknown_field(day):
    error = rejected(body({}, sick={"2026-10-05": day}))

    assert (error.status, error.code) == (422, "invalid_entry")
    assert error.message.startswith("Krankheit 2026-")


def test_a_request_without_sick_has_none():
    assert parse({}).sick == {}


def test_a_section_that_is_no_object_is_422():
    error = rejected(body({}, sick=[]))
    assert (error.status, error.code) == (422, "invalid_entry")


def test_the_clock_check_comes_before_the_sick_days():
    error = rejected(body({}, client_time="2026-10-08T13:00:00Z",
                          sick={"2026-10-05": sick_day(modified_at="2026-10-08T13:00:00Z")}))
    assert error.code == "clock_skew"


def test_desktop_fills_missing_minutes_from_standard(env, sick_store):
    # Standard Mo–Fr 08:00–16:00 mit 30 min Pause; Sa/So zählen 0.
    response = run_sick(env, sick_store, {"2026-10-02": sick_day(), "2026-10-03": sick_day(),
                                          "2026-10-05": sick_day()})

    stored = sick_store.get_all_raw()
    assert {date: rec["minutes"] for date, rec in stored.items()} == {
        "2026-10-02": 450, "2026-10-03": 0, "2026-10-05": 450}
    assert all(rec["device_id"] == PHONE and rec["deleted"] is False for rec in stored.values())
    assert response["sick"]["2026-10-05"] == {"minutes": 450, "modified_at": "2026-10-07T18:30:00Z",
                                              "deleted": False}


def test_prefill_runs_once_per_gap_free_run_with_the_desktop_date(env, sick_store, monkeypatch):
    calls = []
    real = mobile_sync.prefill

    def spy(first, last, **kwargs):
        calls.append((first, last, kwargs["today"], kwargs["basis"]))
        return real(first, last, **kwargs)

    monkeypatch.setattr(mobile_sync, "prefill", spy)
    env.settings.set("sick_hours_basis", "kaputt")
    sick_store.apply_merge({"2026-10-06": desk_sick(300)})

    run_sick(env, sick_store, {"2026-10-01": sick_day(), "2026-10-02": sick_day(),
                               "2026-10-05": sick_day(), "2026-10-06": sick_day(),
                               "2026-10-07": sick_day(120), "2026-10-09": sick_day(deleted=True)})

    # Die Folge 05.–06. schließt den Tag mit Desktop-Minuten ein (er behält sie); 07. bringt
    # eigene Minuten mit, 09. ist ein Tombstone.
    assert calls == [("2026-10-01", "2026-10-02", TODAY, "standard"),
                     ("2026-10-05", "2026-10-06", TODAY, "standard")]
    assert sick_store.day_minutes()["2026-10-06"] == 300


EIGHT_HOURS = {"start": "08:00", "end": "16:00", "pause": 0, "kategorie": ""}


def _workdays(first, last, skip=()):
    out = []
    day = first
    while day <= last:
        if day.weekday() < 5 and day.isoformat() not in skip:
            out.append(day.isoformat())
        day += datetime.timedelta(days=1)
    return out


def _average_desktop(env, sick_days, *, until=TODAY):
    """Ist-Zeit 08:00–16:00 an jedem Werktag vom 1.6. bis `until` außer an `sick_days`: der
    Durchschnitt der letzten drei Monate ist überall genau 480 Minuten."""
    env.settings.set("sick_hours_basis", "average_3m")
    raw = {}
    day = datetime.date(2026, 6, 1)
    while day <= until:
        iso = day.isoformat()
        if day.weekday() < 5 and iso not in sick_days:
            raw[iso] = {"slots": [{"start": "08:00", "end": "16:00", "pause": 0, "kategorie": ""}],
                        "modified_at": "2026-10-01T10:00:00Z", "device_id": "DESK", "deleted": False}
        day += datetime.timedelta(days=1)
    env.storage.apply_merge(raw)


def test_average_counts_the_phones_earlier_runs_as_sick(env, sick_store):
    days = ["2026-09-28", "2026-09-29", "2026-10-01", "2026-10-02"]
    _average_desktop(env, days)

    run_sick(env, sick_store, {day: sick_day() for day in days})

    assert sick_store.day_minutes() == {day: 480 for day in days}


def test_average_sees_the_entries_of_the_same_request(env, sick_store):
    # Der Desktop war fünf Wochen aus: die Ist-Zeit dieser Wochen kommt erst mit der Krankmeldung.
    days = ["2026-10-05", "2026-10-06", "2026-10-07"]
    _average_desktop(env, days, until=datetime.date(2026, 8, 30))
    phone = {date: day(slots=(EIGHT_HOURS,))
             for date in _workdays(datetime.date(2026, 8, 31), datetime.date(2026, 10, 2))}

    run_sick(env, sick_store, {date: sick_day() for date in days}, entries=phone)

    assert sick_store.day_minutes() == {date: 480 for date in days}


def test_a_phone_tombstone_of_the_same_request_counts_as_a_day_without_work(env, sick_store):
    _average_desktop(env, ["2026-10-05"])
    # Referenzzeitraum 05.07.–04.10.: Werktage ohne Feiertage (kein Bundesland gesetzt).
    workdays = len(_workdays(datetime.date(2026, 7, 5), datetime.date(2026, 10, 4)))

    run_sick(env, sick_store, {"2026-10-05": sick_day()}, entries={"2026-09-30": tomb()})

    assert "2026-09-30" not in env.storage.get_all()
    assert sick_store.day_minutes() == {"2026-10-05": 480 * (workdays - 1) // workdays}


def test_average_runs_over_a_day_the_desktop_already_has(env, sick_store):
    days = ["2026-10-05", "2026-10-06", "2026-10-07"]
    _average_desktop(env, days)
    sick_store.apply_merge({"2026-10-06": desk_sick(480)})

    run_sick(env, sick_store, {day: sick_day() for day in days})

    assert sick_store.day_minutes() == {day: 480 for day in days}
    assert sick_store.get_all_raw()["2026-10-06"] == desk_sick(480)


def test_no_prefill_when_every_day_brings_or_keeps_its_minutes(env, sick_store, monkeypatch):
    monkeypatch.setattr(mobile_sync, "prefill", lambda *a, **k: pytest.fail("prefill gerufen"))
    sick_store.apply_merge({"2026-10-06": desk_sick(300)})

    run_sick(env, sick_store, {"2026-10-06": sick_day(), "2026-10-07": sick_day(60),
                               "2026-10-02": sick_day(deleted=True)})

    assert sick_store.day_minutes() == {"2026-10-06": 300, "2026-10-07": 60}


def test_desktop_keeps_minutes_of_existing_sick_day(env, sick_store):
    sick_store.apply_merge({"2026-10-05": desk_sick(300), "2026-10-06": desk_sick(300),
                            "2026-10-07": desk_sick(300)})

    response = run_sick(env, sick_store, {"2026-10-05": sick_day(), "2026-10-06": sick_day(90),
                                          "2026-10-07": sick_day(300)},
                        last_pull_at="2026-10-08T09:00:00Z")

    stored = sick_store.get_all_raw()
    # ohne Minuten vom Handy oder mit denselben: der Desktop-Datensatz bleibt samt Stempel und Gerät
    assert stored["2026-10-05"] == desk_sick(300)
    assert stored["2026-10-07"] == desk_sick(300)
    # andere Minuten ausdrücklich gesendet: gelten
    assert stored["2026-10-06"] == desk_sick(90, modified_at="2026-10-08T09:00:01Z", device=PHONE)
    # die Antwort nennt die gesendeten Tage trotzdem
    assert response["sick"]["2026-10-05"] == {"minutes": 300, "modified_at": "2026-10-01T10:00:00Z",
                                              "deleted": False}
    assert "2026-10-07" in response["sick"]


def test_an_unchanged_phone_day_does_not_beat_a_later_deletion_elsewhere(env, sick_store):
    sick_store.apply_merge({"2026-10-05": desk_sick(300, modified_at="2026-10-08T08:00:00Z")})

    run_sick(env, sick_store, {"2026-10-05": sick_day()}, last_pull_at="2026-10-08T09:00:00Z")
    elsewhere = sync.merge(
        {"schema_version": sync.SCHEMA_VERSION, "entries": {}, "settings": {}, "conflicts": [],
         "devices": {}, "meta": {"gc_watermark": ""},
         "sick": {"2026-10-05": desk_sick(0, modified_at="2026-10-08T08:30:00Z", deleted=True,
                                          device="LAPTOP")}},
        sync.build_local_doc(env.storage, env.settings, env.conflicts, sick_store=sick_store),
        "2026-10-08T00:00:00Z")

    assert elsewhere["sick"]["2026-10-05"]["deleted"] is True


def _desk_blocks(store, *ranges, minutes=480):
    """Lebende Desktop-Krankheitstage je `(first, last)` (ISO, einschließlich), in einem
    `apply_merge`: es ersetzt den ganzen Bestand."""
    days = {}
    for first, last in ranges:
        start, end = datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
        days.update({(start + datetime.timedelta(days=n)).isoformat(): desk_sick(minutes)
                     for n in range((end - start).days + 1)})
    store.apply_merge(days)


def test_phone_days_that_grow_a_block_past_366_days_are_rejected(env, sick_store):
    # 2025-10-08 bis 2026-10-05 sind 363 Tage; vier Handy-Tage dazu ergeben 367.
    _desk_blocks(sick_store, ("2025-10-08", "2026-10-05"))
    before = sick_store.get_all_raw()

    with pytest.raises(SyncError) as excinfo:
        run_sick(env, sick_store, {date: sick_day() for date in
                                   ("2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09")})

    assert (excinfo.value.status, excinfo.value.code) == (422, "invalid_entry")
    assert excinfo.value.message.startswith("Krankheit 2026-10-06:")   # die PWA ordnet den Tag zu
    assert sick_store.get_all_raw() == before                          # nichts angewendet


def test_phone_days_that_make_a_block_exactly_366_days_long_are_accepted(env, sick_store):
    _desk_blocks(sick_store, ("2025-10-08", "2026-10-05"))                 # 363 Tage

    run_sick(env, sick_store, {date: sick_day(480) for date in
                               ("2026-10-06", "2026-10-07", "2026-10-08")})

    assert len(sick_store.day_minutes()) == 366


def test_a_phone_day_bridging_two_blocks_past_366_days_is_rejected(env, sick_store):
    _desk_blocks(sick_store, ("2025-10-01", "2026-03-31"),              # 182 Tage
                 ("2026-04-02", "2026-10-02"))                          # 184 Tage

    with pytest.raises(SyncError) as excinfo:
        run_sick(env, sick_store, {"2026-04-01": sick_day(480)})        # zusammen 367

    assert excinfo.value.message.startswith("Krankheit 2026-04-01:")
    assert "2026-04-01" not in sick_store.day_minutes()


def test_a_block_already_longer_than_366_days_stays_editable_from_the_phone(env, sick_store):
    # Ohne Handy entstanden (etwa ein älterer Stand): Minuten ändern und Tage entfernen
    # verlängern ihn nicht und bleiben erlaubt.
    _desk_blocks(sick_store, ("2025-09-01", "2026-10-01"))                 # 396 Tage

    run_sick(env, sick_store, {"2026-06-01": sick_day(60, modified_at="2026-10-08T09:00:00Z"),
                               "2025-09-01": sick_day(deleted=True,
                                                      modified_at="2026-10-08T09:00:00Z")})

    minutes = sick_store.day_minutes()
    assert minutes["2026-06-01"] == 60
    assert "2025-09-01" not in minutes


def test_sick_minutes_come_from_reservation_deleted_in_same_request(env, sick_store, res_store):
    env.settings.set_many({"reservations_enabled": True})
    res_store.merge_phone({"2026-10-12": {
        "slots": [{"start": "09:00", "end": "13:00", "kategorie": "Projekt"}],
        "modified_at": "2026-10-08T10:00:00Z", "deleted": False}}, now="2026-10-08T10:00:00Z")
    assert res_store.get("2026-10-12") is not None

    run_sick(env, sick_store, {"2026-10-12": sick_day(modified_at="2026-10-08T11:00:00Z")},
             res_store=res_store,
             reservations={"2026-10-12": res_day(slots=(), modified_at="2026-10-08T11:00:00Z",
                                                 deleted=True)})

    assert sick_store.day_minutes() == {"2026-10-12": 240}
    assert res_store.get("2026-10-12") is None


def test_sick_minutes_come_from_a_reservation_only_the_phone_has(env, sick_store, res_store):
    env.settings.set_many({"reservations_enabled": True})

    run_sick(env, sick_store, {"2026-10-12": sick_day()}, res_store=res_store,
             reservations={"2026-10-12": res_day()})

    assert sick_store.day_minutes() == {"2026-10-12": 180}          # 09:00–12:00, keine Pause
    assert res_store.get("2026-10-12") is not None


def test_a_desktop_reservation_counts_before_the_phones_change_of_it(env, sick_store, res_store):
    # Die Minuten kommen aus dem Stand vor `merge_phone`, auch wenn das Handy den Tag ändert.
    env.settings.set_many({"reservations_enabled": True})
    res_store.merge_phone({"2026-10-12": {
        "slots": [{"start": "09:00", "end": "13:00", "kategorie": "Projekt"}],
        "modified_at": "2026-10-08T10:00:00Z", "deleted": False}}, now="2026-10-08T10:00:00Z")

    run_sick(env, sick_store, {"2026-10-12": sick_day(modified_at="2026-10-08T11:00:00Z")},
             res_store=res_store, reservations={"2026-10-12": res_day()})

    assert sick_store.day_minutes() == {"2026-10-12": 240}
    assert res_store.get("2026-10-12")["slots"][0]["end"] == "12:00"


def test_reservations_do_not_count_when_the_feature_is_off(env, sick_store, res_store):
    res_store.merge_phone({"2026-10-12": {
        "slots": [{"start": "09:00", "end": "13:00", "kategorie": "Projekt"}],
        "modified_at": "2026-10-08T10:00:00Z", "deleted": False}}, now="2026-10-08T10:00:00Z")

    run_sick(env, sick_store, {"2026-10-12": sick_day()}, res_store=res_store)

    assert sick_store.day_minutes() == {"2026-10-12": 450}   # Standardzeit, nicht die Reservierung


def test_phone_reservations_do_not_count_when_the_feature_is_off(env, sick_store, res_store):
    run_sick(env, sick_store, {"2026-10-12": sick_day()}, res_store=res_store,
             reservations={"2026-10-12": res_day()})

    assert sick_store.day_minutes() == {"2026-10-12": 450}


def test_entries_vacation_and_sick_days_reach_the_prefill(env, sick_store, monkeypatch):
    seen = {}
    real = mobile_sync.prefill

    def spy(first, last, **kwargs):
        seen.update(kwargs)
        return real(first, last, **kwargs)

    monkeypatch.setattr(mobile_sync, "prefill", spy)
    vacation = types.SimpleNamespace(day_minutes=lambda: {"2026-09-01": 450})
    put_desktop(env, "2026-09-02", modified_at="2026-09-02T10:00:00Z")
    sick_store.apply_merge({"2026-09-03": desk_sick(450)})

    run_sick(env, sick_store, {"2026-10-05": sick_day()}, vacation_store=vacation)

    assert seen["vacation_days"] == {"2026-09-01": 450}
    assert "2026-09-02" in seen["entries"]
    assert seen["sick_days"] == {"2026-09-03": 450}
    assert seen["reservations"] is None


def test_phone_stamp_raised_to_last_pull_plus_one(env, sick_store):
    run_sick(env, sick_store, {"2026-10-05": sick_day(modified_at="2026-10-07T18:30:00Z")},
             last_pull_at="2026-10-08T09:00:00Z")

    assert sick_store.get_all_raw()["2026-10-05"]["modified_at"] == "2026-10-08T09:00:01Z"


def test_phone_stamp_is_not_raised_when_the_phone_is_excluded(env, sick_store):
    env.settings.set("gc_watermark", "2026-10-08T10:00:00Z")

    response = run_sick(env, sick_store, {"2026-10-05": sick_day(modified_at="2026-10-07T18:30:00Z")},
                        last_pull_at="2026-10-08T09:00:00Z")

    assert response["excluded"] is True
    assert sick_store.get_all_raw()["2026-10-05"]["modified_at"] == "2026-10-07T18:30:00Z"


def test_a_newer_desktop_sick_day_beats_an_older_phone_tombstone(env, sick_store):
    sick_store.apply_merge({"2026-10-05": desk_sick(300, modified_at="2026-10-08T11:00:00Z")})

    response = run_sick(env, sick_store, {"2026-10-05": sick_day(deleted=True)},
                        last_pull_at="2026-10-08T09:00:00Z")

    assert sick_store.day_minutes() == {"2026-10-05": 300}
    assert response["sick"]["2026-10-05"]["deleted"] is False


def test_a_phone_tombstone_deletes_an_older_desktop_sick_day(env, sick_store):
    sick_store.apply_merge({"2026-10-05": desk_sick(300)})

    response = run_sick(env, sick_store, {"2026-10-05": sick_day(deleted=True)},
                        last_pull_at="2026-10-02T00:00:00Z")

    assert sick_store.day_minutes() == {}
    assert response["sick"]["2026-10-05"] == {"minutes": 0, "modified_at": "2026-10-07T18:30:00Z",
                                              "deleted": True}


@pytest.mark.parametrize("last_pull_at", [
    pytest.param("2026-10-06T00:00:00Z", id="excluded"),
    pytest.param("", id="first-sync-after-re-pairing"),
])
def test_a_phone_tombstone_below_the_watermark_still_deletes(env, sick_store, last_pull_at):
    # Der Tombstone gewinnt im LWW, liegt aber unter dem Watermark: ohne Gegenmittel entfernte
    # ihn der Merge als erledigt, und das Anwenden stellte den lebenden Desktop-Tag wieder her.
    env.settings.set("gc_watermark", "2026-10-08T10:00:00Z")
    sick_store.apply_merge({"2026-10-05": desk_sick(300, modified_at="2026-09-01T10:00:00Z")})

    response = run_sick(env, sick_store, {"2026-10-05": sick_day(deleted=True)},
                        last_pull_at=last_pull_at)

    assert sick_store.day_minutes() == {}
    # Stempel = Watermark: `_is_settled_entry` vergleicht mit `<`, der Tombstone bleibt bis zur
    # nächsten Kompaktierung und erreicht so die anderen Geräte.
    assert sick_store.get_all_raw()["2026-10-05"] == desk_sick(
        0, modified_at="2026-10-08T10:00:00Z", deleted=True, device=PHONE)
    assert response["sick"]["2026-10-05"] == {"minutes": 0, "modified_at": "2026-10-08T10:00:00Z",
                                              "deleted": True}
    # dieselbe Anfrage noch einmal: nichts ändert sich
    first = sick_store.get_all_raw()
    run_sick(env, sick_store, {"2026-10-05": sick_day(deleted=True)}, last_pull_at=NOW)
    assert sick_store.get_all_raw() == first


def test_an_old_phone_tombstone_leaves_nothing_where_the_desktop_had_no_live_day(env, sick_store):
    env.settings.set("gc_watermark", "2026-10-08T10:00:00Z")
    sick_store.apply_merge({"2026-10-04": desk_sick(300, modified_at="2026-10-08T11:00:00Z")})

    run_sick(env, sick_store, {"2026-10-03": sick_day(deleted=True),
                               "2026-10-04": sick_day(deleted=True)}, last_pull_at="")

    # 03.: unbekannt, der erledigte Tombstone entfällt; 04.: der neuere Desktop-Tag gewinnt.
    assert sick_store.get_all_raw() == {
        "2026-10-04": desk_sick(300, modified_at="2026-10-08T11:00:00Z")}


def test_the_same_sick_request_twice_changes_nothing_the_second_time(env, sick_store):
    # Die Antwort ging verloren: das Handy schickt dieselben Tage noch einmal, der Desktop hat
    # sein `last_pull_at` schon weitergesetzt.
    sick = {"2026-10-05": sick_day(), "2026-10-03": sick_day(deleted=True)}
    run_sick(env, sick_store, sick, last_pull_at="2026-10-08T09:00:00Z")
    first = sick_store.get_all_raw()

    run_sick(env, sick_store, sick, last_pull_at=NOW)

    assert sick_store.get_all_raw() == first


def test_phone_sick_day_over_worktime_is_accepted_and_capped(tmp_path):
    route = mr.make_env(tmp_path)
    store = SickStore(str(tmp_path / "sick.json"), device_id="DESK")
    route.ctx = dataclasses.replace(route.ctx, sick_store=store)
    _record, token = mr.add_device(route, mr.PHONE, "Pixel")
    route.ctx.storage.apply_merge({"2026-10-05": {
        "slots": [{"start": "08:00", "end": "10:00", "pause": 0, "kategorie": "Projekt"}],
        "modified_at": "2026-10-05T18:00:00Z", "device_id": "DESK", "deleted": False}})

    response = mr.sync(route, token, sick={"2026-10-05": sick_day()})

    assert response.status == 200
    minutes = store.day_minutes()["2026-10-05"]
    assert minutes == 450
    summary = api_summary.summarize(datetime.date(2026, 10, 1), datetime.date(2026, 10, 31),
                                    route.ctx.storage.get_all(), route.ctx.settings, {},
                                    sick_days=store.day_minutes())
    assert summary["sick_capped_days"] == [{"date": "2026-10-05", "sick_minutes": minutes,
                                            "work_minutes": 120, "counted_minutes": minutes - 120}]


def test_the_route_hands_the_vacation_store_to_the_sync(tmp_path):
    route = mr.make_env(tmp_path)
    store = SickStore(str(tmp_path / "sick.json"), device_id="DESK")
    asked = []
    vacation = types.SimpleNamespace(day_minutes=lambda: asked.append(1) or {})
    route.ctx = dataclasses.replace(route.ctx, sick_store=store, vacation_store=vacation)
    _record, token = mr.add_device(route, mr.PHONE, "Pixel")

    response = mr.sync(route, token, sick={"2026-10-05": sick_day()})

    assert response.status == 200 and response.body["sick_days"] is True
    assert asked


def test_response_carries_capability_and_window_days(env, sick_store):
    # Fenster: heute − 90 (2026-07-10) bis heute + 14 (2026-10-22), dazu die gesendeten Tage.
    sick_store.apply_merge({
        "2026-07-09": desk_sick(480),
        "2026-07-10": desk_sick(480),
        "2026-09-15": desk_sick(0, deleted=True),
        "2026-10-22": desk_sick(450),
        "2026-10-23": desk_sick(450)})

    response = run_sick(env, sick_store, {"2026-06-01": sick_day(300)})

    assert response["sick_days"] is True
    assert list(response["sick"]) == ["2026-06-01", "2026-07-10", "2026-09-15", "2026-10-22"]
    assert response["sick"]["2026-09-15"] == {"minutes": 0, "modified_at": "2026-10-01T10:00:00Z",
                                              "deleted": True}
    assert response["sick"]["2026-06-01"]["minutes"] == 300


def test_the_sick_window_is_the_window_the_response_reports(env, sick_store, monkeypatch):
    sick_store.apply_merge({"2026-04-01": desk_sick(480), "2026-07-01": desk_sick(480),
                            "2026-07-15": desk_sick(480)})

    assert list(run_sick(env, sick_store, {})["sick"]) == ["2026-07-15"]
    assert list(run_sick(env, sick_store, {}, wish=365)["sick"]) == [
        "2026-04-01", "2026-07-01", "2026-07-15"]

    # Kürzt das Mengenbudget das Fenster auf 90 Tage, folgt der Block; gesendete Tage bleiben.
    put_desktop(env, _iso(-1), modified_at="2026-10-07T10:00:00Z")
    monkeypatch.setattr(mobile_sync, "MAX_RESPONSE_ENTRY_BYTES", 1)
    response = run_sick(env, sick_store, {"2026-04-02": sick_day(60)}, wish=365)

    assert response["window_days"] == 90
    assert list(response["sick"]) == ["2026-04-02", "2026-07-15"]


def test_build_response_keeps_sent_sick_days_outside_the_window():
    block = {_iso(-200): {"minutes": 60, "modified_at": NOW, "deleted": False},
             _iso(-150): {"minutes": 60, "modified_at": NOW, "deleted": False},
             _iso(-1): {"minutes": 450, "modified_at": NOW, "deleted": False}}
    merged = {"entries": {}, "conflicts": [], "devices": {}}

    response = mobile_sync.build_response(
        merged, sent_dates=(), today=TODAY, now=NOW, excluded=False, categories=["Projekt"],
        defaults=DEFAULTS, desktop=DESKTOP, window_days=90, window_max_days=365, sick=block,
        sick_sent=[_iso(-200)])

    assert list(response["sick"]) == [_iso(-200), _iso(-1)]


def test_an_empty_store_still_announces_the_capability(env, sick_store):
    response = run_sick(env, sick_store, {})

    assert response["sick_days"] is True and response["sick"] == {}
    assert not os.path.exists(os.path.join(env.base, "sick.json"))


def test_response_without_sick_store_has_no_capability(env):
    response = run_sick(env, None, {"2026-10-05": sick_day()})

    assert "sick_days" not in response and "sick" not in response
    assert respond({}).keys().isdisjoint({"sick_days", "sick"})


def test_build_response_adds_the_block_and_the_capability():
    block = {_iso(-1): {"minutes": 450, "modified_at": NOW, "deleted": False}}
    merged = {"entries": {}, "conflicts": [], "devices": {}}

    response = mobile_sync.build_response(
        merged, sent_dates=(), today=TODAY, now=NOW, excluded=False, categories=["Projekt"],
        defaults=DEFAULTS, desktop=DESKTOP, window_days=90, window_max_days=365, sick=block)

    assert response["sick_days"] is True and response["sick"] == block


def test_sick_days_never_reach_the_log(env, sick_store, caplog):
    caplog.set_level("DEBUG")
    sick_store.apply_merge({"2026-10-06": desk_sick(301)})

    run_sick(env, sick_store, {"2026-10-05": sick_day(), "2026-10-06": sick_day(deleted=True)})

    assert "2026-10-05" not in caplog.text and "2026-10-06" not in caplog.text
    assert "301" not in caplog.text and "450" not in caplog.text


# --- Stempel des Handys nie nach der Uhr des Desktops ---

LATER = "2026-10-08T12:00:20Z"
_EARLY = {"start": "07:00", "end": "11:00", "pause": 0, "kategorie": ""}


def test_two_edits_from_a_phone_clock_slightly_ahead_are_no_conflict_with_itself(env):
    run(env, {"2026-10-07": day(modified_at="2026-10-08T12:00:05Z")})
    run(env, {"2026-10-07": day(slots=(_EARLY,), modified_at="2026-10-08T12:00:25Z")},
        last_pull_at=NOW, now=LATER)

    assert env.conflicts.get_all() == []
    stored = env.storage.get_all_raw()["2026-10-07"]
    assert stored["slots"][0]["start"] == "07:00" and stored["modified_at"] == LATER


def test_two_category_edits_from_a_phone_clock_slightly_ahead_are_no_conflict(env):
    run_settings(env, {"categories": setting(["A"], modified_at="2026-10-08T12:00:05Z")})
    run_settings(env, {"categories": setting(["B"], modified_at="2026-10-08T12:00:25Z")},
                 last_pull_at=NOW, now=LATER)

    assert env.conflicts.get_all() == []
    assert env.settings.get("categories") == ["B"]


def test_a_change_on_both_sides_stays_a_conflict_with_a_phone_clock_ahead(env):
    run(env, {"2026-10-07": day(modified_at="2026-10-08T12:00:05Z")})
    put_desktop(env, "2026-10-07", modified_at="2026-10-08T12:00:10Z",
                slots=({"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""},))
    edit = {"2026-10-07": day(slots=(_EARLY,), modified_at="2026-10-08T12:00:25Z")}

    run(env, edit, last_pull_at=NOW, now=LATER)
    assert [c["key"] for c in env.conflicts.get_all()] == ["2026-10-07"]

    # Antwort verloren: das Handy schickt denselben Tag noch einmal.
    run(env, edit, last_pull_at=LATER, now="2026-10-08T12:00:40Z")
    assert len(env.conflicts.get_all()) == 1


def test_an_edit_in_the_second_of_the_last_pull_still_lies_after_it(env):
    put_desktop(env, "2026-10-07", modified_at="2026-10-08T11:00:00Z")
    run(env, {"2026-10-07": day(slots=(_EARLY,), modified_at=NOW)}, last_pull_at=NOW)

    assert env.conflicts.get_all() == []
    assert env.storage.get("2026-10-07")["slots"][0]["start"] == "07:00"


def test_an_edit_above_a_desktop_day_with_a_stamp_ahead_still_wins(env):
    """Das Handy überbietet den abgeholten Stempel bewusst (F + 1 s); die Obergrenze lässt das zu."""
    put_desktop(env, "2026-10-07", modified_at="2026-10-08T12:05:00Z")
    run(env, {"2026-10-07": day(slots=(_EARLY,), modified_at="2026-10-08T12:05:01Z")}, last_pull_at=NOW, now=LATER)

    assert env.storage.get("2026-10-07")["slots"][0]["start"] == "07:00"


def test_a_setting_above_a_desktop_value_with_a_stamp_ahead_still_wins(env):
    desktop_setting(env, "categories", ["Alt"], "2026-10-08T12:05:00Z")
    run_settings(env, {"categories": setting(["Neu"], modified_at="2026-10-08T12:05:01Z")},
                 last_pull_at=NOW, now=LATER)

    assert env.settings.get("categories") == ["Neu"]


def test_a_repeated_request_with_the_same_last_pull_adds_no_second_conflict(env):
    """`413 response_too_large`: angewendet, aber `last_pull_at` bleibt stehen. Der Desktop gewinnt."""
    put_desktop(env, "2026-10-07", modified_at="2026-10-08T12:05:00Z")
    edit = {"2026-10-07": day(slots=(_EARLY,), modified_at="2026-10-08T12:04:00Z")}
    run(env, edit, last_pull_at=NOW, now=LATER)
    run(env, edit, last_pull_at=NOW, now="2026-10-08T12:00:40Z")

    assert len(env.conflicts.get_all()) == 1


@pytest.mark.parametrize("desktop_stamp", ["2026-10-08T12:16:00Z", "", "kaputt"])
def test_an_unusable_desktop_stamp_does_not_lift_the_ceiling(env, desktop_stamp):
    doc = mobile_sync._phone_doc(
        mobile_sync.parse_request(body({"2026-10-07": day(modified_at="2026-10-08T12:00:05Z")}), now=NOW),
        PHONE, "Pixel", NOW, desktop_entries={"2026-10-07": {"slots": [], "modified_at": desktop_stamp}})

    assert doc["entries"]["2026-10-07"]["modified_at"] == NOW
