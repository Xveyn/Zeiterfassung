# tests/test_mobile_contract.py
"""Vertrag zwischen Desktop (Python) und Handy-PWA (JavaScript).

Die Beispiele unter `pwa/test/fixtures/` lesen **beide** Seiten: die JS-Tests
(`pwa/test/*.test.js`) und dieser Test. Wer eine Regel auf einer Seite ändert, ohne die
andere nachzuziehen, macht eine der beiden Seiten rot — das ist der Zweck.
"""
import dataclasses
import datetime
import json
import pathlib

import pytest

from src.api_entry_write import WriteError, parse_slots
from src.category_defaults import resolve_slot_defaults
from src.dialogs.entry_dialog import reservation_block_visible
from src.time_utils import calculate_hours, hours_to_minutes, validate_slots

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "pwa" / "test" / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# --- Minuten und Validierung ----------------------------------------------------------------

@pytest.mark.parametrize("row", load("minutes-cases.json")["slot_minutes"],
                         ids=lambda r: f"{r['start']}-{r['end']}-p{r['pause']}")
def test_slot_minutes_match_the_python_calculation(row):
    hours = calculate_hours(row["start"], row["end"], row["pause"])
    assert hours_to_minutes(hours) == row["minutes"]


@pytest.mark.parametrize("row", load("minutes-cases.json")["validation"], ids=lambda r: r["name"])
def test_validation_matches_the_server(row):
    try:
        parse_slots(row["slots"])
        accepted = True
    except WriteError:
        accepted = False
    assert accepted == row["ok"]


@pytest.mark.parametrize(
    "row", [r for r in load("minutes-cases.json")["validation"] if "message" in r],
    ids=lambda r: r["name"])
def test_time_rule_messages_are_word_for_word_those_of_validate_slots(row):
    ok, message = validate_slots(row["slots"])
    assert not ok and message == row["message"]


@pytest.mark.parametrize("row", load("minutes-cases.json")["iso_weeks"], ids=lambda r: r["date"])
def test_iso_weeks_match(row):
    year, week, _weekday = datetime.date.fromisoformat(row["date"]).isocalendar()
    assert (year, week) == (row["year"], row["week"])


# --- Koppeln: Code, Adresse, Link -------------------------------------------------------------

from src import mobile_pairing, netinfo  # noqa: E402
from src.mobile_service import STATE_RUNNING, MobileService, MobileStatus  # noqa: E402


@pytest.mark.parametrize("row", load("pairing-cases.json")["codes"], ids=lambda r: repr(r["raw"]))
def test_code_normalisation_matches(row):
    assert mobile_pairing.normalize_code(row["raw"]) == row["code"]


@pytest.mark.parametrize("row", load("pairing-cases.json")["lan_addresses"],
                         ids=lambda r: repr(r["address"]))
def test_the_lan_address_rule_matches(row):
    assert netinfo.is_lan_address(row["address"]) is row["lan"]


@pytest.mark.parametrize(
    "row", [r for r in load("pairing-cases.json")["fragments"] if r.get("python_link")],
    ids=lambda r: r["hash"])
def test_the_link_the_desktop_builds_is_the_fragment_the_pwa_parses(row):
    service = MobileService.__new__(MobileService)           # nur pair_link, ohne Server
    service._status = MobileStatus(STATE_RUNNING, row["host"], row["port"])

    link = service.pair_link(row["code"])

    assert link is not None and "#" in link
    assert "#" + link.split("#", 1)[1] == row["hash"]


# --- Sync, Koppeln und Fehlercodes ------------------------------------------------------------

import re  # noqa: E402

from src import mobile_crypto as mc  # noqa: E402
from src import mobile_reservations, mobile_routes, mobile_sync  # noqa: E402
from src.sick_days import SickStore  # noqa: E402
from src.api_auth import ANONYMOUS  # noqa: E402
from src.api_routes import ApiRequest  # noqa: E402
from tests import test_mobile_routes as mr  # noqa: E402

DATE_KEY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def shape(value):
    """Die Form eines JSON-Werts: Schlüssel und Typen, nicht die Werte. Eine Liste hat die Form
    ihres ersten Elements, ein Objekt mit lauter Datumsschlüsseln die seines ersten Werts."""
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, dict):
        if value and all(DATE_KEY.match(key) for key in value):
            return {"<date>": shape(next(iter(value.values())))}
        return {key: shape(value[key]) for key in sorted(value)}
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if value is None:
        return "null"
    return "string"


def test_the_request_example_is_accepted_by_the_server_parser():
    example = load("sync-request.json")

    parsed = mobile_sync.parse_request(json.dumps(example).encode(), now=example["client_time"])

    assert sorted(parsed.entries) == sorted(example["entries"])


def test_the_response_example_lists_the_writable_settings():
    example = load("sync-response.json")
    assert example["writable_settings"] == ["categories", "category_times", "slot_order_mode"]


def test_the_response_example_has_the_shape_the_server_really_sends(tmp_path):
    example = load("sync-response.json")
    env = mr.make_env(tmp_path)
    env.ctx.settings.set("categories", ["Projekt", "Intern"])
    env.ctx.settings.set("category_times", {"Projekt": {"start": "09:00", "end": "17:00", "pause": 45}})
    _record, token = mr.add_device(env, mr.PHONE, "Pixel")
    # Der Desktop kennt 2026-10-05 anders: der Erstabgleich macht daraus einen Konflikt.
    env.ctx.storage.apply_merge({"2026-10-05": {
        "slots": [{"start": "09:00", "end": "13:00", "pause": 0, "kategorie": ""}],
        "modified_at": "2026-10-07T20:00:00Z", "device_id": "DESK", "deleted": False}})
    entries = {"2026-10-07": mr.day(), "2026-10-06": mr.day(slots=(), deleted=True),
               "2026-10-05": mr.day(modified_at="2026-10-07T18:30:00Z")}
    mr.with_reservations(env, tmp_path)         # Schalter an: erst dann trägt die Antwort das Feld
    reservations = {"2026-10-15": mr.RES_DAY}
    env.ctx.settings.set("mobile_push_enabled", True)       # sonst bliebe `reminders.send.at` leer
    env.ctx.settings.set("send_reminder_enabled", True)
    env.ctx = dataclasses.replace(env.ctx, sick_store=SickStore(str(tmp_path / "sick.json"),
                                                                device_id="DESK"))
    sick = {"2026-10-01": {"modified_at": "2026-10-07T18:50:00Z", "deleted": False}}

    raw = mr.call(env, "POST", "/v1/sync",
                  body=mr.sync_body(env, entries, reservations=reservations, sick=sick), token=token)
    response = mr.opened(env, raw)

    assert raw.status == 200
    assert set(raw.body) == {"v", "seq", "n", "c"}                      # auf dem Draht nur der Umschlag
    assert shape(response.body) == shape(example)
    assert response.body["protocol"] == example["protocol"] == 2


def test_the_response_carries_reservation_pause_only_with_reservations_enabled(tmp_path):
    env = mr.make_env(tmp_path)
    _record, token = mr.add_device(env, mr.PHONE, "Pixel")
    off = mr.sync(env, token)
    assert "reservations" not in off.body and "reservation_pause" not in off.body

    mr.with_reservations(env, tmp_path)
    on = mr.sync(env, token)
    assert on.body["reservation_pause"] is True
    assert "reservations" in on.body


def test_old_pwa_request_keeps_desktop_pause(tmp_path):
    env = mr.make_env(tmp_path)
    _record, token = mr.add_device(env, mr.PHONE, "Pixel")
    store, _calls = mr.with_reservations(env, tmp_path)
    store.merge_phone({"2026-10-20": {
        "slots": [{"start": "09:00", "end": "12:00", "kategorie": "Projekt", "pause": 30}],
        "modified_at": "2026-10-08T10:00:00Z", "deleted": False}}, now="2026-10-08T10:00:00Z")
    old = load("compat/sync-request-pre-pause.json")
    slot = next(iter(old["reservations"].values()))["slots"][0]
    assert "pause" not in slot
    day = {"slots": [{"start": "09:00", "end": "12:00", "kategorie": "Projekt"}],
           "modified_at": "2026-10-08T11:30:00Z", "deleted": False}

    response = mr.sync(env, token, reservations={"2026-10-20": day})

    assert store.get_all_raw()["2026-10-20"]["slots"][0]["pause"] == 30
    assert response.body["reservations"]["2026-10-20"]["slots"][0]["pause"] == 30


def test_the_sync_request_example_has_the_shape_the_phone_sends(tmp_path):
    example = load("sync-request.json")
    env = mr.make_env(tmp_path)
    mr.add_device(env)
    sent = mr.sync_doc(env, {"2026-10-07": mr.day(), "2026-10-06": mr.day(slots=(), deleted=True)})
    sent["last_pull_at"] = example["last_pull_at"]

    # `reservations`/`settings`/`sick` sendet die PWA nur mit nicht übertragenen Reservierungen, geändertem
    # Kategorien-Block bzw. geänderten Krankheitstagen; die Form prüft der JS-Test (`sync.test.js`), und dass
    # der Desktop sie liest, `test_the_live_request_example_carries_…`.
    assert (set(sent) == set(example) - {"push", "reservations", "settings", "sick"}
            and sent["protocol"] == example["protocol"] == 2)


def test_the_live_request_example_carries_settings_the_server_reads():
    example = load("sync-request.json")
    assert example["settings"]

    parsed = mobile_sync.parse_request(
        json.dumps(example).encode(), now=example["client_time"],
        today=datetime.date.fromisoformat(example["client_time"][:10]))

    assert sorted(parsed.settings) == ["categories", "category_times"]


def test_the_pair_examples_have_the_shape_the_server_expects_and_sends(tmp_path):
    request = load("pair-request.json")
    example = load("pair-response.json")
    env = mr.make_env(tmp_path)
    code = mobile_pairing.normalize_code(env.ctx.pairing.open())
    phone = mr.Phone(request["device_id"], request["device_name"])
    envelope = phone.pair_request(code)
    request_key, _ = mc.pair_keys(code)
    plain = json.loads(mc.open_envelope(request_key, envelope, direction="req", method="POST",
                                        path="/v1/pair", device_id="-", seq=1))

    assert shape(plain) == shape(request)                                  # der Klartext der Anfrage
    assert "code" not in plain                                              # der Code ist nur der Schlüssel
    response = mobile_routes.dispatch(
        ApiRequest("POST", "/v1/pair", {}, json.dumps(envelope).encode()), env.ctx, ANONYMOUS)
    answer = phone.open_pair_response(code, response.body)

    assert response.status == 200 and set(response.body) == {"v", "seq", "n", "c"}
    assert shape(answer) == shape(example)
    assert answer["window_days"] == example["window_days"]
    assert answer["protocol"] == example["protocol"] == 2
    assert len(mc.b64d(answer["key"])) == 32 and len(mc.b64d(example["key"])) == 32


def test_the_fixture_errors_include_the_encryption_codes_with_the_expected_repair_flags():
    rows = {(row["status"], row["code"]): row for row in load("errors.json")}
    for status, code, kind, repair in ((400, "decrypt_failed", "crypto", True), (409, "replay", "crypto", True),
                                       (401, "encryption_required", "encryption", True),
                                       (400, "invalid_envelope", "protocol", False),
                                       (503, "key_unavailable", "transient", False)):
        assert rows[(status, code)]["kind"] == kind and rows[(status, code)]["needs_repair"] is repair


_EMITTED = re.compile(
    r'(?:SyncError|_MobileError|AuthResult|error_response)\(\s*(\d{3}),\s*"([a-z_]+)"')
_DENIED = re.compile(r'Denied\("([a-z_]+)"\)')
_SOURCES = ("mobile_routes.py", "mobile_sync.py", "api_server.py", "api_auth.py")


def test_the_pwa_classifies_every_error_the_server_can_send():
    src = pathlib.Path(__file__).resolve().parent.parent / "src"
    emitted = set()
    for name in _SOURCES:
        text = (src / name).read_text(encoding="utf-8")
        emitted |= {(int(status), code) for status, code in _EMITTED.findall(text)}
        if name == "mobile_routes.py":
            emitted |= {(401, code) for code in _DENIED.findall(text)}
    assert emitted, "Parser gescheitert: keine Fehlercodes im Quelltext gefunden"
    emitted = {(status, code) for status, code in emitted if status >= 400}     # (200, "ok") ist kein Fehler
    known = {(row["status"], row["code"]) for row in load("errors.json")}

    missing = sorted(emitted - known)

    assert not missing, (
        f"Der Server kann diese (Status, Code)-Paare senden, die pwa/test/fixtures/errors.json "
        f"nicht kennt — die PWA wüsste nicht, wie sie sie einordnet: {missing}")


@pytest.mark.parametrize("case", load("category-defaults-cases.json"), ids=lambda case: case["name"])
def test_the_desktop_resolves_the_shared_default_cases_like_the_phone_expects(case):
    # Gleichlauf mit `pwa/defaults.js`: dieselben Fälle prüft der JS-Test.
    defaults = case["defaults"]
    day = defaults["weekdays"][case["weekday"]]

    start, end, pause = resolve_slot_defaults(
        defaults["category_times"], case["kategorie"], case["weekday"],
        day["start"], day["end"], defaults["pause"])

    assert {"start": start, "end": end, "pause": pause} == case["expected"]


def test_the_desktop_still_accepts_the_frozen_request_of_an_older_phone():
    # `fixtures/compat/` ist eingefroren (pwa/CLAUDE.md, „Kompatibilität“): ein Handy mit älterer PWA muss
    # weiter abgleichen können, auch wenn sich das Live-Beispiel `sync-request.json` ändert.
    example = load("compat/sync-request-pre-288.json")

    parsed = mobile_sync.parse_request(json.dumps(example).encode(), now=example["client_time"])

    assert sorted(parsed.entries) == sorted(example["entries"])


def test_the_desktop_still_accepts_the_request_of_a_phone_without_the_window_wish():
    example = load("compat/sync-request-pre-250.json")
    assert "window_days" not in example

    parsed = mobile_sync.parse_request(json.dumps(example).encode(), now=example["client_time"])

    assert parsed.window_days is None
    assert sorted(parsed.entries) == sorted(example["entries"])


def test_the_live_request_example_carries_the_wish_the_server_reads():
    example = load("sync-request.json")

    parsed = mobile_sync.parse_request(json.dumps(example).encode(), now=example["client_time"])

    assert parsed.window_days == example["window_days"]


def test_the_desktop_still_accepts_the_request_of_a_phone_without_reservations():
    example = load("compat/sync-request-pre-reservations.json")
    assert "reservations" not in example

    parsed = mobile_sync.parse_request(json.dumps(example).encode(), now=example["client_time"])

    assert sorted(parsed.entries) == sorted(example["entries"])
    assert parsed.reservations == {}


def test_pre_pause_request_still_accepted():
    # Eingefrorener Stand vor `pause` an Reservierungs-Slots: nie ändern.
    example = load("compat/sync-request-pre-pause.json")

    parsed = mobile_sync.parse_request(
        json.dumps(example).encode(), now=example["client_time"],
        today=datetime.date.fromisoformat(example["client_time"][:10]))

    assert parsed.reservations
    for rec in parsed.reservations.values():
        for slot in rec["slots"]:
            assert "pause" not in slot


def test_pre_pause_fixtures_are_really_pre_pause():
    request = load("compat/sync-request-pre-pause.json")
    response = load("compat/sync-response-pre-pause.json")

    for reservations in (request["reservations"], response["reservations"]):
        slots = [s for rec in reservations.values() for s in rec["slots"]]
        assert slots
        assert all("pause" not in s for s in slots)
    assert "reservation_pause" not in response


def test_pre_notes_response_is_really_pre_notes():
    response = load("compat/sync-response-pre-notes.json")

    slots = [s for rec in response["entries"].values() for s in rec["slots"]]
    slots += [s for c in response["conflicts"] for v in c["versions"] for s in v["slots"]]
    assert slots
    assert all("notiz" not in s for s in slots)
    assert "slot_notes" not in response


def test_the_live_response_example_carries_notes_on_every_slot():
    response = load("sync-response.json")

    slots = [s for rec in response["entries"].values() for s in rec["slots"]]
    slots += [s for c in response["conflicts"] for v in c["versions"] for s in v["slots"]]
    assert slots and all(isinstance(s.get("notiz"), str) for s in slots)
    assert any(s["notiz"] for s in slots)
    assert response["slot_notes"] is True


def test_the_live_request_example_carries_notes_on_all_slots_of_a_day_or_none():
    example = load("sync-request.json")

    noted = [[("notiz" in s) for s in rec["slots"]] for rec in example["entries"].values() if rec["slots"]]
    assert noted and all(all(day) or not any(day) for day in noted)
    assert any(all(day) for day in noted)


def test_the_desktop_stores_the_note_of_the_live_request_example(tmp_path):
    example = load("sync-request.json")
    env = mr.make_env(tmp_path)
    _record, token = mr.add_device(env, mr.PHONE, "Pixel")

    response = mr.sync(env, token, example["entries"])

    assert response.status == 200
    stored = env.ctx.storage.get_all_raw()["2026-10-07"]
    assert stored["notes"] == {"08:00": "Kunde Mustermann"}
    assert all("notiz" not in slot for slot in stored["slots"])


def test_pre_notes_request_is_really_pre_notes_and_stored_without_notes(tmp_path):
    # Eingefrorener Stand vor `notiz` an Ist-Zeit-Slots: nie ändern.
    example = load("compat/sync-request-pre-notes.json")
    slots = [s for rec in example["entries"].values() for s in rec["slots"]]
    assert slots and all("notiz" not in s for s in slots)
    env = mr.make_env(tmp_path)
    _record, token = mr.add_device(env, mr.PHONE, "Pixel")

    response = mr.sync(env, token, example["entries"])

    assert response.status == 200
    stored = env.ctx.storage.get_all_raw()["2026-10-07"]
    assert "notes" not in stored
    assert stored["slots"] == example["entries"]["2026-10-07"]["slots"]


def test_the_live_response_example_has_the_shape_build_reservations_emits():
    example = load("sync-response.json")
    today = datetime.date.fromisoformat(example["server_time"][:10])

    rebuilt = mobile_reservations.build_reservations(example["reservations"], today=today)

    assert rebuilt == example["reservations"]


@pytest.mark.parametrize("case", load("reservation-visibility-cases.json"), ids=lambda case: case["name"])
def test_the_desktop_shows_the_reservation_block_like_the_phone_does(case):
    # Gleichlauf mit `pwa/reservations.js`: dieselben Fälle prüft der JS-Test.
    day = datetime.date.fromisoformat(case["day"])
    today = datetime.date.fromisoformat(case["today"])

    assert reservation_block_visible(day, today) is case["visible"]


def test_the_live_request_example_carries_reservations_the_server_reads():
    example = load("sync-request.json")
    assert example["reservations"]

    parsed = mobile_sync.parse_request(
        json.dumps(example).encode(), now=example["client_time"],
        today=datetime.date.fromisoformat(example["client_time"][:10]))

    assert sorted(parsed.reservations) == sorted(example["reservations"])


def test_request_without_sick_is_accepted():
    # Eingefrorener Stand vor den Krankheitstagen: nie ändern.
    example = load("compat/sync-request-pre-sick.json")
    assert "sick" not in example

    parsed = mobile_sync.parse_request(
        json.dumps(example).encode(), now=example["client_time"],
        today=datetime.date.fromisoformat(example["client_time"][:10]))

    assert parsed.sick == {}
    assert sorted(parsed.entries) == sorted(example["entries"])
    assert sorted(parsed.reservations) == sorted(example["reservations"])


def test_pre_sick_response_is_really_pre_sick():
    response = load("compat/sync-response-pre-sick.json")
    assert "sick_days" not in response and "sick" not in response


def test_the_live_response_example_carries_the_sick_capability_and_days():
    response = load("sync-response.json")

    assert response["sick_days"] is True
    assert response["sick"] and all(DATE_KEY.match(date) for date in response["sick"])
    assert all(set(day) == {"minutes", "modified_at", "deleted"} for day in response["sick"].values())
    assert any(day["deleted"] for day in response["sick"].values())
    assert any(not day["deleted"] and day["minutes"] > 0 for day in response["sick"].values())


def test_the_live_request_example_carries_sick_days_the_server_reads():
    example = load("sync-request.json")
    assert example["sick"]
    assert all("minutes" not in day for day in example["sick"].values())      # die Minuten rechnet der Desktop

    parsed = mobile_sync.parse_request(
        json.dumps(example).encode(), now=example["client_time"],
        today=datetime.date.fromisoformat(example["client_time"][:10]))

    assert parsed.sick == {date: {"modified_at": day["modified_at"], "deleted": day["deleted"]}
                           for date, day in example["sick"].items()}


def test_the_desktop_still_accepts_the_request_of_a_phone_without_settings():
    example = load("compat/sync-request-pre-settings.json")
    assert "settings" not in example

    parsed = mobile_sync.parse_request(json.dumps(example).encode(), now=example["client_time"])

    assert sorted(parsed.entries) == sorted(example["entries"])
    assert parsed.settings == {}


# --- Erinnerungen: Zeitplan der PWA gegen die Fälligkeit am Desktop ---------------------------

def _logged_categories(entry):
    if not entry or entry.get("deleted"):
        return set()
    return {(s.get("kategorie") or "").strip() for s in entry.get("slots", [])} - {""}


@pytest.mark.parametrize("case", load("reminder-plan-cases.json"), ids=lambda c: c["name"])
def test_reminder_plan_matches_due_reminders(case):
    """Jeder Eintrag des JS-Plans wird am Desktop genau zu seinem Zeitpunkt fällig, eine Minute
    davor nicht (`src/reminders.py::due_reminders` ist die Quelle der Regeln)."""
    from src.reminders import due_reminders

    def due_at(slots, logged, moment):
        found = due_reminders(slots, logged, moment, case["minutes_before"], set())
        return {(r.kind, r.kategorie, r.end) for r in found}

    for item in case["expected"]:
        slots = case["reservations"][item["date"]]["slots"]
        logged = _logged_categories(case["entries"].get(item["date"]))
        fire = datetime.datetime.fromisoformat(item["fire"])
        wanted = (item["kind"], item["category"], item["end"])
        assert wanted in due_at(slots, logged, fire)
        assert wanted not in due_at(slots, logged, fire - datetime.timedelta(minutes=1))


# --- Erinnerungen: der Block der Antwort und das Geheimnis der Anfrage (#331) ----------------

def test_reminders_block_has_the_shape_the_phone_reads(tmp_path):
    from src.mobile_reminders import build_block
    from src.settings import Settings

    example = load("reminders-contract.json")["response_reminders"]
    settings = Settings(str(tmp_path / "settings.json"))
    settings.set("mobile_push_enabled", True)
    settings.set("send_reminder_enabled", True)
    built = build_block(settings, None, datetime.datetime(2026, 10, 22, 8, 0),
                        tz=datetime.timezone.utc)
    assert set(built) == set(example)
    assert set(built["reservation"]) == set(example["reservation"])
    assert set(built["send"]) == set(example["send"])
    assert built["send"]["at"] and all(
        isinstance(stamp, str) and len(stamp) == len("2026-11-02T07:00:00Z") and stamp.endswith("Z")
        for stamp in built["send"]["at"])


def test_the_relay_secret_of_the_example_request_is_accepted():
    from src.mobile_reminders import parse_push

    example = load("reminders-contract.json")["request_push"]
    assert parse_push(example) == example["relay_secret"]


def test_the_example_request_with_push_switched_off_is_understood():
    from src.mobile_reminders import push_disabled

    assert push_disabled(load("reminders-contract.json")["request_push_off"]) is True


# --- Relay-Abgleich (#358): Naht zwischen Codec und dispatch -------------------------------------

def test_the_relay_request_decoder_yields_what_dispatch_expects():
    from src import mobile_relay_codec as codec
    from src import mobile_routes
    from src.api_routes import ApiRequest

    rows = [r for r in load("relay-frames.json")["requests"]
            if r["ok"] and r["seq"] is not None and r["n"] is not None]
    assert rows  # Umschläge mit ungültigem seq oder n lehnt dispatch selbst ab (400)
    for row in rows:
        assert codec.decode_request(row["json"].encode()).n == row["n"]
    for row in rows:
        request = codec.decode_request(row["json"].encode())
        api_request = ApiRequest("POST", request.path, {}, json.dumps(request.envelope).encode())
        assert mobile_routes._envelope(api_request.body) == request.envelope


# --- Abmeldung (#499) --------------------------------------------------------------------------------

def test_the_unpair_examples_are_what_the_phone_sends_and_the_server_answers(tmp_path):
    request = load("unpair-request.json")
    example = load("unpair-response.json")
    env = mr.make_env(tmp_path)
    record, token = mobile_pairing.issue_device("phone-0001", "Pixel", env.ctx.now())
    env.ctx.devices.save(record)
    env.ctx.keys.put("phone-0001", mr.DEVICE_KEY)
    phone = mr.Phone("phone-0001", "Pixel")
    phone.key = mr.DEVICE_KEY
    envelope = phone.unpair_request()
    request_key, _ = mc.device_keys(mr.DEVICE_KEY)
    plain = json.loads(mc.open_envelope(request_key, envelope, direction="req", method="POST",
                                        path="/v1/unpair", device_id="phone-0001"))
    principal = mobile_routes.make_verifier(env.ctx.devices, env.ctx.now)(token)

    response = mobile_routes.dispatch(
        ApiRequest("POST", "/v1/unpair", {}, json.dumps(envelope).encode()), env.ctx, principal)
    answer = phone.open_sync_response(response.body, "/v1/unpair")

    assert plain == request
    assert response.status == 200 and answer == example
