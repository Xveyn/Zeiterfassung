# tests/test_mobile_reservations.py
import datetime

import pytest

from src import mobile_reservations as mr

TODAY = datetime.date(2026, 10, 13)
NOW = datetime.datetime(2026, 10, 13, 12, 0, 0)
SLOT = {"start": "09:00", "end": "12:00", "kategorie": "Projekt"}
STAMP = "2026-10-13T11:00:00Z"


def parse_utc(text):
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def parse(raw, stored=None):
    return mr.parse_reservations(raw, today=TODAY, now_dt=NOW, parse_utc=parse_utc,
                                 skew_limit=datetime.timedelta(minutes=15), stored_stamps=stored)


def day(*slots, modified_at=STAMP, deleted=False, **extra):
    return {"slots": list(slots), "modified_at": modified_at, "deleted": deleted, **extra}


def test_a_valid_day_is_parsed_to_the_phone_fields():
    out = parse({"2026-10-20": day(SLOT)})

    assert out == {"2026-10-20": {"slots": [SLOT], "modified_at": STAMP, "deleted": False}}


def test_parse_keeps_pause_when_given():
    out = parse({"2026-10-20": day({**SLOT, "pause": 30})})

    assert out == {"2026-10-20": {"slots": [{**SLOT, "pause": 30}],
                                  "modified_at": STAMP, "deleted": False}}


def test_parse_leaves_pause_absent_when_not_given():
    out = parse({"2026-10-20": day(SLOT, {**SLOT, "start": "13:00", "end": "14:00", "pause": 0})})

    first, second = out["2026-10-20"]["slots"]
    assert "pause" not in first
    assert second["pause"] == 0


@pytest.mark.parametrize("bad", [-1, True, 30.0, "30", 180])
def test_parse_rejects_bad_pause(bad):
    with pytest.raises(mr.ReservationError, match=r"^Reservierung 2026-10-20: "):
        parse({"2026-10-20": day({**SLOT, "pause": bad})})


def test_build_always_returns_pause():
    store = {"2026-10-13": {"slots": [dict(SLOT), dict(SLOT, start="13:00", end="14:00", pause=15)],
                            "modified_at": STAMP, "deleted": False}}

    slots = mr.build_reservations(store, today=TODAY)["2026-10-13"]["slots"]

    assert [s["pause"] for s in slots] == [0, 15]


def test_unknown_day_fields_are_dropped():
    out = parse({"2026-10-20": day(SLOT, send_reminder_minutes=15, device_id="x")})

    assert out == {"2026-10-20": {"slots": [SLOT], "modified_at": STAMP, "deleted": False}}


def test_today_and_today_plus_365_are_allowed_and_the_day_after_is_not():
    last = (TODAY + datetime.timedelta(days=365)).isoformat()
    assert last in parse({TODAY.isoformat(): day(SLOT), last: day(SLOT)})
    with pytest.raises(mr.ReservationError):
        parse({(TODAY + datetime.timedelta(days=366)).isoformat(): day(SLOT)})


def test_a_day_before_today_is_dropped_not_rejected():
    # Handy-Uhr/Tagesgrenze: ein schmutziger Tag von gestern darf den Abgleich nicht blockieren.
    out = parse({"2026-10-12": day(SLOT), "2026-10-13": day(SLOT)})

    assert list(out) == ["2026-10-13"]


@pytest.mark.parametrize("entry", [
    day({**SLOT, "send_reminder_minutes": 15}),        # Feld gehört dem Desktop
    day({**SLOT, "gcal_event_id": "x"}),               # ebenso
    day(),                                              # lebender Tag ohne Slots
    day(SLOT, deleted=True),                            # Tombstone mit Slots
    day(SLOT, modified_at="2026-10-13T12:20:00Z"),     # 20 Minuten in der Zukunft
    day(SLOT, modified_at="gestern"),
    day({**SLOT, "start": "25:00"}),
    "kein Objekt",
])
def test_a_bad_day_is_rejected(entry):
    with pytest.raises(mr.ReservationError):
        parse({"2026-10-20": entry})


FAR = "2026-10-13T14:00:00Z"                           # zwei Stunden vor der Uhr des Desktops


@pytest.mark.parametrize("entry", [
    day(SLOT, modified_at="2026-10-13T14:00:01Z"),
    day(modified_at="2026-10-13T14:00:01Z", deleted=True),
    day(SLOT, modified_at="2026-10-13T14:15:00Z"),     # Toleranz über dem gespeicherten Stempel
])
def test_a_stored_stamp_in_the_future_lets_the_next_change_through(entry):
    parsed = parse({"2026-10-20": entry}, {"2026-10-20": FAR})
    assert parsed["2026-10-20"]["modified_at"] == entry["modified_at"]


@pytest.mark.parametrize("stored", [
    None, {}, {"2026-10-20": "2026-10-01T08:00:00Z"}, {"2026-10-20": "gestern"}, {"2026-10-20": None},
    {"2026-10-21": FAR},                                # ein anderer Tag
])
def test_without_a_stored_stamp_in_the_future_the_clock_decides(stored):
    assert "2026-10-20" in parse({"2026-10-20": day(SLOT, modified_at="2026-10-13T12:15:00Z")}, stored)
    with pytest.raises(mr.ReservationError, match="modified_at liegt in der Zukunft"):
        parse({"2026-10-20": day(SLOT, modified_at="2026-10-13T12:15:01Z")}, stored)


def test_more_than_the_tolerance_above_the_stored_stamp_is_rejected():
    with pytest.raises(mr.ReservationError, match="modified_at liegt in der Zukunft"):
        parse({"2026-10-20": day(SLOT, modified_at="2026-10-13T14:15:01Z")}, {"2026-10-20": FAR})


def test_day_stamps_names_the_stored_stamp_of_every_day():
    stored = {"2026-10-20": {"slots": [], "modified_at": FAR, "deleted": True},
              "2026-10-21": {"slots": [SLOT], "modified_at": STAMP, "deleted": False},
              "2026-10-22": {"slots": []}}
    assert mr.day_stamps(stored) == {"2026-10-20": FAR, "2026-10-21": STAMP, "2026-10-22": None}


def test_a_tombstone_carries_no_slots():
    out = parse({"2026-10-20": day(deleted=True)})
    assert out["2026-10-20"] == {"slots": [], "modified_at": STAMP, "deleted": True}


def test_more_than_the_cap_is_rejected():
    raw = {f"k{i}": day(SLOT) for i in range(mr.MAX_RESERVATIONS + 1)}
    with pytest.raises(mr.ReservationError):
        parse(raw)


def test_a_non_object_is_rejected():
    with pytest.raises(mr.ReservationError):
        parse(["2026-10-20"])


def test_build_returns_active_days_from_today_through_the_horizon_only():
    store = {
        "2026-10-12": {"slots": [dict(SLOT, gcal_event_id=None, send_reminder_minutes=None)],
                       "modified_at": STAMP, "deleted": False},          # gestern
        "2026-10-13": {"slots": [dict(SLOT, gcal_event_id="e", send_reminder_minutes=15)],
                       "modified_at": STAMP, "deleted": False},          # heute
        "2026-10-14": {"slots": [], "modified_at": STAMP, "deleted": True},   # Tombstone
        "2027-10-14": {"slots": [dict(SLOT)], "modified_at": STAMP, "deleted": False},  # > 365
    }

    out = mr.build_reservations(store, today=TODAY)

    assert out == {"2026-10-13": {"slots": [{**SLOT, "pause": 0}], "modified_at": STAMP,
                                  "deleted": False}}


def test_build_drops_unusable_slots_and_days_and_never_leaks_desktop_fields():
    store = {
        "2026-10-20": {"slots": [{"start": "09:00", "end": "kaputt", "kategorie": "x"},
                                 {"start": "10:00", "end": "11:00", "kategorie": 5,
                                  "gcal_event_id": "e"}],
                       "modified_at": STAMP, "deleted": False},
        "2026-10-21": {"slots": ["kein Objekt"], "modified_at": STAMP, "deleted": False},
        "kein-datum": {"slots": [dict(SLOT)], "modified_at": STAMP, "deleted": False},
    }

    out = mr.build_reservations(store, today=TODAY)

    assert out == {"2026-10-20": {"slots": [{"start": "10:00", "end": "11:00", "kategorie": "", "pause": 0}],
                                  "modified_at": STAMP, "deleted": False}}
