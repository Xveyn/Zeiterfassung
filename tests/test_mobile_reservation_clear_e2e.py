"""Ende-zu-Ende (#551, #565): eine am Handy gelöschte Reservierung, die der Desktop schon kennt oder gerade annimmt,
und eine, deren Stempel am Desktop in der Zukunft liegt.

Beide Seiten sind echt (wie `test_mobile_reservation_pause_e2e.py`): der Desktop mit `mobile_sync.perform_sync`
und `ReservationStore.merge_phone`, das Handy mit der echten PWA-Logik im Node-Prozess (`mobile_session_probe.mjs`).
`request` und `apply` der Probe sind getrennt: was dazwischen am Handy geschieht, geschieht, während die Anfrage
unterwegs ist. Ohne Node wird übersprungen."""
import datetime
import json
import shutil
import types

import pytest

from src import mobile_reservations, mobile_sync
from src.conflicts_store import ConflictsStore
from src.reservations import ReservationStore
from src.settings import Settings
from src.storage import Storage
from tests.test_mobile_reservation_pause_e2e import DESKTOP, Phone

TODAY = datetime.date(2026, 10, 8)
DAY = "2026-10-20"
R1 = [{"start": "09:00", "end": "12:00", "kategorie": "P"}]
R2 = [{"start": "13:00", "end": "17:00", "kategorie": "P"}]
T1, T2, T3 = "2026-10-08T12:00:00Z", "2026-10-08T12:20:00Z", "2026-10-08T12:40:00Z"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node fehlt")


@pytest.fixture
def world(tmp_path):
    settings = Settings(str(tmp_path / "settings.json"))
    settings.device_id_for_sync = "DESK"
    settings.set("reservations_enabled", True)
    phone = Phone()
    yield types.SimpleNamespace(
        store=ReservationStore(str(tmp_path / "reservations.json")), settings=settings, phone=phone,
        storage=Storage(str(tmp_path / "zeiterfassung.json"), device_id="DESK"),
        conflicts=ConflictsStore(str(tmp_path / "conflicts.json")), base=str(tmp_path), last_pull_at="")
    phone.close()


def at(iso, offset_s):
    """`iso` um `offset_s` Sekunden verschoben: die Uhr eines Handys, die vor- oder nachgeht."""
    moment = datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(seconds=offset_s)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def request(world, phone_now):
    world.phone.call("clock", now=phone_now)
    return world.phone.call("request")


def answer(world, now, sent, client_time, *, old_desktop=False):
    """Der Desktop beantwortet `sent` wie die Route: `last_pull_at` aus seinem Gerätedatensatz, nicht aus der Anfrage.
    `old_desktop`: ein Desktop bis 1.31.0 misst den Stempel nur an seiner Uhr."""
    body = json.dumps({"protocol": 2, "client_time": client_time, "last_pull_at": sent["last_pull_at"], "entries": {},
                       **({"reservations": sent["reservations"]} if sent["reservations"] else {})}).encode()
    stamps = None if old_desktop else mobile_reservations.day_stamps(world.store.get_all_raw())
    parsed = mobile_sync.parse_request(body, now=now, today=TODAY, stored_stamps=stamps)
    response = json.loads(json.dumps(mobile_sync.perform_sync(
        parsed, device_id="phone-0001", device_name="Pixel", last_pull_at=world.last_pull_at,
        categories=["P"], storage=world.storage, settings=world.settings, conflicts_store=world.conflicts,
        base=world.base, now=now, today=TODAY, desktop=DESKTOP, reservation_store=world.store,
        report=mobile_sync.SyncReport())))
    world.last_pull_at = response["last_pull_at"]
    return response


def sync(world, now, phone_now, *, old_desktop=False):
    sent = request(world, phone_now)
    return world.phone.call("apply", response=answer(world, now, sent, phone_now, old_desktop=old_desktop))


def desk_from_the_future(world):
    """Der Desktop hält R1 mit einem Stempel zwei Stunden vor der Uhr, das Handy hat den Tag abgeglichen."""
    world.store.apply_reconciled({DAY: {"slots": R1, "modified_at": "2026-10-08T14:00:00Z", "deleted": False}})
    assert starts(sync(world, T1, T1)["reservations"][DAY]["slots"]) == ["09:00"]


def desk_day(world):
    return world.store.get_all_raw().get(DAY)


def starts(slots):
    return [s["start"] for s in slots]


def test_a_reservation_never_sent_and_cleared_is_discarded_by_the_desktop(world):
    world.phone.call("clock", now=T1)
    world.phone.call("save", date=DAY, slots=R1)
    world.phone.call("clear", date=DAY)

    sent = request(world, T1)
    assert sent["reservations"][DAY]["deleted"] is True
    state = world.phone.call("apply", response=answer(world, T1, sent, T1))

    assert desk_day(world) is None                                     # unbekannter Tag: nichts gespeichert
    assert state["reservations"] == {}
    assert state["dirty_count"] == 0


@pytest.mark.parametrize("offset_s", [0, -600, 600], ids=["uhr-gleich", "handy-geht-nach", "handy-geht-vor"])
def test_cleared_while_in_flight_the_tombstone_follows_and_wins(world, offset_s):
    world.phone.call("clock", now=at(T1, offset_s))
    world.phone.call("save", date=DAY, slots=R1)
    sent = request(world, at(T1, offset_s))
    world.phone.call("clear", date=DAY)                                # während der Anfrage
    state = world.phone.call("apply", response=answer(world, T1, sent, at(T1, offset_s)))
    assert desk_day(world)["deleted"] is False                         # der Desktop hat R1 angenommen
    assert state["reservations"][DAY]["deleted"] is True
    assert state["reservations"][DAY]["dirty"] is True

    state = sync(world, T2, at(T2, offset_s))

    assert desk_day(world)["deleted"] is True
    assert state["reservations"] == {}
    assert state["dirty_count"] == 0


def test_cleared_and_saved_anew_while_in_flight_the_new_slots_reach_the_desktop(world):
    world.phone.call("clock", now=T1)
    world.phone.call("save", date=DAY, slots=R1)
    sent = request(world, T1)
    world.phone.call("clear", date=DAY)
    world.phone.call("clock", now="2026-10-08T12:00:05Z")
    world.phone.call("save", date=DAY, slots=R2)
    state = world.phone.call("apply", response=answer(world, T1, sent, T1))
    assert starts(state["reservations"][DAY]["slots"]) == ["13:00"]
    assert state["reservations"][DAY]["dirty"] is True

    state = sync(world, T2, T2)

    assert starts(desk_day(world)["slots"]) == ["13:00"]
    assert starts(state["reservations"][DAY]["slots"]) == ["13:00"]
    assert state["dirty_count"] == 0


def test_changed_while_in_flight_and_cleared_afterwards_the_tombstone_reaches_the_desktop(world):
    world.phone.call("clock", now=T1)
    world.phone.call("save", date=DAY, slots=R1)
    sent = request(world, T1)
    world.phone.call("clock", now="2026-10-08T12:00:05Z")
    world.phone.call("save", date=DAY, slots=R2)                      # während der Anfrage geändert
    world.phone.call("apply", response=answer(world, T1, sent, T1))
    world.phone.call("clear", date=DAY)                                # danach, vor dem nächsten Abgleich

    state = sync(world, T2, T2)

    assert desk_day(world)["deleted"] is True
    assert state["reservations"] == {}
    assert state["dirty_count"] == 0


def test_a_future_stamp_on_the_desktop_does_not_undo_the_clearing(world):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    world.phone.call("clear", date=DAY)
    for now in (T2, T3):
        state = sync(world, now, now)
        assert desk_day(world)["deleted"] is True
        assert (state["reservations"], state["dirty_count"]) == ({}, 0)


@pytest.mark.parametrize("steps", [["save"], ["clear", "save"], ["clear", "sync", "save"]])
def test_new_times_over_a_future_stamp_reach_the_desktop(world, steps):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    for step in steps:
        if step == "sync":
            sync(world, T2, T2)
        else:
            world.phone.call(step, date=DAY, **({"slots": R2} if step == "save" else {}))
    for now in (T3, "2026-10-08T12:50:00Z"):
        state = sync(world, now, now)
        assert starts(desk_day(world)["slots"]) == ["13:00"]
        assert starts(state["reservations"][DAY]["slots"]) == ["13:00"]
        assert state["dirty_count"] == 0


def test_a_desktop_before_the_release_rejects_visibly_and_nothing_stays_stuck(world):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    world.phone.call("clear", date=DAY)
    sent = request(world, T2)
    with pytest.raises(mobile_sync.SyncError, match="modified_at liegt in der Zukunft") as rejected:
        answer(world, T2, sent, T2, old_desktop=True)

    state = world.phone.call("reject", date=DAY, message=rejected.value.message)
    assert (state["reservations"][DAY]["deleted"], state["dirty_count"]) == (True, 0)
    assert request(world, T2)["reservations"] == {}                    # die abgelehnte Löschung geht nicht erneut hinaus

    state = sync(world, T3, T3, old_desktop=True)
    assert state["reservations"][DAY]["deleted"] is False
    assert desk_day(world)["deleted"] is False


@pytest.mark.parametrize("old_desktop", [True, False], ids=["bis-1.31.0", "neuer"])
def test_new_times_after_a_rejected_clearing_are_never_lost_silently(world, old_desktop):
    desk_from_the_future(world)
    world.phone.call("clock", now=T2)
    world.phone.call("clear", date=DAY)
    sent = request(world, T2)
    with pytest.raises(mobile_sync.SyncError) as rejected:
        answer(world, T2, sent, T2, old_desktop=True)
    world.phone.call("reject", date=DAY, message=rejected.value.message)

    world.phone.call("save", date=DAY, slots=R2)

    if old_desktop:
        with pytest.raises(mobile_sync.SyncError, match="modified_at liegt in der Zukunft"):
            sync(world, T3, T3, old_desktop=True)                      # sichtbar abgelehnt statt still verloren
    else:
        state = sync(world, T3, T3)                                    # der Desktop wurde inzwischen aktualisiert
        assert starts(desk_day(world)["slots"]) == ["13:00"]
        assert starts(state["reservations"][DAY]["slots"]) == ["13:00"]
        assert state["dirty_count"] == 0


def test_an_own_reservation_rejected_for_a_fast_clock_goes_through_once_the_clock_is_right(world):
    world.phone.call("clock", now="2026-10-08T14:00:00Z")
    world.phone.call("save", date=DAY, slots=R1)
    sent = request(world, "2026-10-08T14:00:00Z")
    with pytest.raises(mobile_sync.SyncError, match="modified_at liegt in der Zukunft") as rejected:
        answer(world, T1, sent, T1)
    world.phone.call("reject", date=DAY, message=rejected.value.message)

    world.phone.call("clock", now=T2)
    world.phone.call("save", date=DAY, slots=R1)
    state = sync(world, T2, T2)

    assert starts(desk_day(world)["slots"]) == ["09:00"]
    assert (state["reservations"][DAY]["dirty"], state["dirty_count"]) == (False, 0)
