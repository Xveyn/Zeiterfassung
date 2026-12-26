# tests/test_mobile_service.py
import dataclasses
import datetime
import errno
import http.client
import json
import logging
import socket
import threading
import time

import pytest

from src import mobile_keys, mobile_pairing, mobile_relay_store, mobile_routes, mobile_service, mobile_store
from src.api_auth import ANONYMOUS
from src.api_routes import ApiRequest
from src.conflicts_store import ConflictsStore
from src.mobile_keys import MobileKeyStore
from src.mobile_pairing import PairingSession
from src.mobile_service import (
    DEFAULT_PORT, REASON_ADDRESS_GONE, REASON_INVALID_PORT, REASON_NO_ADDRESS,
    REASON_PORT_IN_USE, STATE_ERROR, STATE_OFF, STATE_RUNNING, STATE_STARTING, MobileService,
    MobileStatus,
)
from src.mobile_store import MobileStore
from src.settings import DEFAULTS, Settings
from src.storage import Storage
from src.time_utils import utc_now_iso
from tests.mobile_phone import FakeRing, Phone

LONG = "K7M29QXA" * 3 + "K7M2"
SHOWN = "K7M2-9QXA-K7M2-9QXA-K7M2-9QXA-K7M2"
ORIGIN = "https://xveyn.github.io"
LOOPBACK = "127.0.0.1"


@pytest.fixture(autouse=True)
def ring(monkeypatch):
    """Kein Test fasst den echten Schlüsselbund an."""
    fake = FakeRing()
    monkeypatch.setattr(mobile_keys, "keyring_store", fake)
    return fake


def free_port():
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        return sock.getsockname()[1]


def sync_run(fn, on_done=None):
    result = fn()
    if on_done is not None:
        on_done(result)


def make_service(tmp_path, *, enabled=True, port=None, address="", candidates=(LOOPBACK,),
                 run=sync_run, statuses=None, relay_store=None):
    settings = Settings(str(tmp_path / "settings.json"))
    settings.device_id_for_sync = "DESK"
    settings.set_many({"mobile_enabled": enabled, "mobile_port": port or free_port(),
                       "mobile_address": address})
    ctx = mobile_routes.MobileContext(
        pairing=PairingSession(),
        devices=MobileStore(str(tmp_path / "mobile_devices.json")),
        devices_lock=threading.RLock(),
        keys=MobileKeyStore(str(tmp_path / "mobile_keys.json")),
        storage=Storage(str(tmp_path / "zeiterfassung.json"), device_id="DESK"),
        settings=settings,
        conflicts_store=ConflictsStore(str(tmp_path / "conflicts.json")),
        base=str(tmp_path), desktop_name=lambda: "Desktop", relay_store=relay_store)
    on_status = statuses.append if statuses is not None else None
    service = MobileService(settings, ctx, run=run, on_status=on_status,
                            lan_candidates=lambda: list(candidates))
    return service, settings, ctx


def http_call(port, method, path, *, token=None, body=None, origin=ORIGIN, host=None):
    conn = http.client.HTTPConnection(LOOPBACK, port, timeout=5)
    try:
        headers = {}
        if origin:
            headers["Origin"] = origin
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if host:
            headers["Host"] = host
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.putrequest(method, path, skip_host=host is not None, skip_accept_encoding=True)
        for name, value in headers.items():
            conn.putheader(name, value)
        if payload is not None:
            conn.putheader("Content-Length", str(len(payload)))
        conn.endheaders(payload)
        response = conn.getresponse()
        raw = response.read()
        return response, (json.loads(raw) if raw else None)
    finally:
        conn.close()


def port_is_closed(port):
    try:
        socket.create_connection((LOOPBACK, port), timeout=1).close()
    except OSError:
        return True
    return False


@pytest.fixture
def started(tmp_path):
    service, settings, ctx = make_service(tmp_path)
    service.apply()
    yield service, settings, ctx
    service.shutdown()


# --- Defaults -----------------------------------------------------------------------------------------

def test_the_default_port_matches_the_settings_default():
    assert DEFAULT_PORT == DEFAULTS["mobile_port"] == 17654


# --- Zustände -------------------------------------------------------------------------------------------

def test_a_disabled_service_runs_nothing(tmp_path):
    service, _settings, _ctx = make_service(tmp_path, enabled=False)
    service.apply()
    assert service.status == MobileStatus(STATE_OFF)


def test_an_enabled_service_binds_the_chosen_address_and_answers(started):
    service, _settings, ctx = started

    assert service.status.state == STATE_RUNNING and service.status.address == LOOPBACK
    port = service.status.port
    record, token = mobile_pairing.issue_device("phone-0001", "Pixel", utc_now_iso())
    ctx.devices.save(record)
    response, body = http_call(port, "GET", "/v1/ping", token=token)

    assert response.status == 200 and body["protocol"] == 2
    assert response.getheader("Access-Control-Allow-Origin") == ORIGIN


def test_one_phone_address_cannot_hold_more_than_its_share_of_connections(started):
    service, _settings, _ctx = started
    port = service.status.port
    idle = [socket.create_connection((LOOPBACK, port), timeout=5)
            for _ in range(mobile_service.MAX_CONNECTIONS_PER_CLIENT)]
    try:
        time.sleep(0.3)
        extra = socket.create_connection((LOOPBACK, port), timeout=5)
        try:
            extra.settimeout(2)
            assert extra.recv(10) == b""          # der neunte vom selben Absender ist sofort zu
        finally:
            extra.close()
    finally:
        for sock in idle:
            sock.close()


def test_the_server_only_accepts_the_exact_host_and_origin(started):
    service, _settings, _ctx = started
    port = service.status.port

    wrong_host, _b = http_call(port, "GET", "/v1/ping", host="evil.example:80")
    wrong_origin, _b2 = http_call(port, "GET", "/v1/ping", origin="https://evil.example")
    no_token, body = http_call(port, "GET", "/v1/ping")

    assert wrong_host.status == 403 and wrong_origin.status == 403
    assert no_token.status == 401 and body["error"]["code"] == "unauthorized"


def test_the_local_api_surface_is_not_reachable_through_the_phone_server(started):
    service, _settings, ctx = started
    record, token = mobile_pairing.issue_device("phone-0001", "Pixel", utc_now_iso())
    ctx.devices.save(record)

    for path in ("/v1/status", "/v1/entries", "/v1/entries/2026-10-07"):
        response, _body = http_call(service.status.port, "GET", path, token=token)
        assert response.status == 404


def test_pairing_and_syncing_work_end_to_end_over_a_real_socket(started):
    service, _settings, ctx = started
    port = service.status.port
    code = mobile_pairing.normalize_code(service.pairing.open())
    phone = Phone("phone-0001", "Pixel")

    paired, body = http_call(port, "POST", "/v1/pair", body=phone.pair_request(code))
    answer = phone.open_pair_response(code, body)
    token = answer["token"]
    entries = {"2026-10-07": {"slots": [{"start": "08:00", "end": "12:00", "pause": 0,
                                         "kategorie": "Projekt"}],
                              "modified_at": "2026-10-07T18:30:00Z", "deleted": False}}
    synced, sealed = http_call(port, "POST", "/v1/sync", token=token, body=phone.sync_request(
        {"protocol": 2, "client_time": utc_now_iso(), "last_pull_at": "", "entries": entries}))
    renewed = phone.open_sync_response(sealed)["token"]
    still_old, _b = http_call(port, "GET", "/v1/ping", token=token)       # Karenz
    new_ok, _b2 = http_call(port, "GET", "/v1/ping", token=renewed)

    assert paired.status == 200 and synced.status == 200
    assert "Projekt" not in json.dumps(sealed) and token not in json.dumps(sealed)
    assert ctx.storage.get_all_raw()["2026-10-07"]["device_id"] == "phone-0001"
    assert still_old.status == 200 and new_ok.status == 200
    assert paired.getheader("Access-Control-Allow-Origin") == ORIGIN


def test_a_refused_pairing_has_no_token_in_the_answer(started):
    service, _settings, _ctx = started
    service.pairing.open()

    response, body = http_call(service.status.port, "POST", "/v1/pair",
                               body=Phone().pair_request(mobile_pairing.generate_code()))

    assert response.status == 403 and "token" not in json.dumps(body)


def test_switching_off_stops_the_server_and_closes_the_pairing_session(tmp_path):
    service, settings, _ctx = make_service(tmp_path)
    service.apply()
    port = service.status.port
    service.pairing.open()

    settings.set("mobile_enabled", False)
    service.apply()

    assert service.status == MobileStatus(STATE_OFF)
    assert port_is_closed(port) and not service.pairing.is_active()


def test_without_a_lan_address_an_open_pairing_session_stays_open(tmp_path):
    """Kein Server lief (keine LAN-Adresse): die Sitzung gehört dann dem Relay-Weg und bleibt offen."""
    service, _settings, _ctx = make_service(tmp_path, candidates=())
    service.pairing.open()

    service.apply()
    service.apply()

    assert service.status.reason == REASON_NO_ADDRESS
    assert service.pairing.is_active()


def test_losing_the_address_of_a_running_server_closes_the_pairing_session(tmp_path):
    candidates = [LOOPBACK]
    service, _settings, _ctx = make_service(tmp_path, candidates=candidates)
    service.apply()
    port = service.status.port
    service.pairing.open()

    candidates.clear()
    service.apply()

    assert service.status.reason == REASON_NO_ADDRESS
    assert port_is_closed(port) and not service.pairing.is_active()


def test_changing_the_port_restarts_on_the_new_one(tmp_path):
    service, settings, _ctx = make_service(tmp_path)
    service.apply()
    first = service.status.port
    second = free_port()

    settings.set("mobile_port", second)
    service.apply()

    assert service.status.state == STATE_RUNNING and service.status.port == second
    assert port_is_closed(first)
    service.shutdown()


def test_applying_again_without_a_change_keeps_the_server_and_the_code(started):
    service, _settings, _ctx = started
    service.pairing.open()

    service.apply()

    assert service.status.state == STATE_RUNNING and service.pairing.is_active()


@pytest.mark.parametrize("bad", [0, 80, 70000, "abc", None, True, 17654.5])
def test_an_invalid_port_is_an_error(tmp_path, bad):
    service, settings, _ctx = make_service(tmp_path)
    settings.set("mobile_port", bad)

    service.apply()

    assert service.status == MobileStatus(STATE_ERROR, None, None, REASON_INVALID_PORT)


def test_no_lan_address_is_an_error_and_starts_nothing(tmp_path):
    service, _settings, _ctx = make_service(tmp_path, candidates=())

    service.apply()

    assert service.status.state == STATE_ERROR and service.status.reason == REASON_NO_ADDRESS


def test_a_vanished_address_is_an_error_and_never_replaced_silently(tmp_path):
    service, _settings, _ctx = make_service(tmp_path, address="192.168.77.5",
                                            candidates=(LOOPBACK, "10.0.0.5"))

    service.apply()

    assert service.status.state == STATE_ERROR and service.status.reason == REASON_ADDRESS_GONE
    assert service.status.address == "192.168.77.5"


def test_a_running_server_stops_when_its_address_vanishes(tmp_path):
    candidates = [LOOPBACK]
    service, _settings, _ctx = make_service(tmp_path, address=LOOPBACK, candidates=candidates)
    service.apply()
    port = service.status.port
    assert service.status.state == STATE_RUNNING

    candidates[:] = ["10.0.0.5"]                  # die Adresse ist weg (anderes WLAN)
    service.apply()

    assert service.status.reason == REASON_ADDRESS_GONE and port_is_closed(port)


def test_a_busy_port_is_reported(tmp_path):
    port = free_port()
    with socket.socket() as blocker:
        blocker.bind((LOOPBACK, port))
        blocker.listen(1)
        service, _settings, _ctx = make_service(tmp_path, port=port)

        service.apply()

    assert service.status.state == STATE_ERROR and service.status.reason == REASON_PORT_IN_USE


def test_apply_shows_starting_before_the_worker_ran(tmp_path):
    queued = []
    service, _settings, _ctx = make_service(tmp_path, run=lambda fn, done=None: queued.append((fn, done)))

    service.apply()

    assert service.status.state == STATE_STARTING
    assert [fn.__name__ for fn, _done in queued] == ["_reconcile", "_maintain_keys"]


def test_the_status_callback_gets_the_current_status(tmp_path):
    statuses = []
    service, _settings, _ctx = make_service(tmp_path, statuses=statuses)

    service.apply()

    assert statuses and statuses[-1].state == STATE_RUNNING
    service.shutdown()


def test_shutdown_stops_the_server_and_blocks_new_starts_until_reopened(tmp_path):
    service, _settings, _ctx = make_service(tmp_path)
    service.apply()
    port = service.status.port

    service.shutdown()
    service.apply()

    assert port_is_closed(port) and service.status.state == STATE_OFF
    service.reopen()
    service.apply()
    assert service.status.state == STATE_RUNNING
    service.shutdown()


def test_routes_refuse_work_after_shutdown(tmp_path):
    service, _settings, ctx = make_service(tmp_path)
    service.apply()
    code = mobile_pairing.normalize_code(service.pairing.open())
    service.shutdown()
    request = ApiRequest("POST", "/v1/pair", {}, json.dumps(Phone().pair_request(code)).encode())

    response = mobile_routes.dispatch(request, service._context, ANONYMOUS)

    assert response.status == 503 and response.body["error"]["code"] == "shutting_down"


# --- Geräte und Koppel-Link ------------------------------------------------------------------------------

def test_devices_can_be_listed_and_revoked(started):
    service, _settings, ctx = started
    a, token_a = mobile_pairing.issue_device("phone-aaaa", "Zeta", utc_now_iso())
    b, token_b = mobile_pairing.issue_device("phone-bbbb", "Alpha", utc_now_iso())
    ctx.devices.save(a)
    ctx.devices.save(b)

    assert [d["name"] for d in service.list_devices()] == ["Alpha", "Zeta"]
    assert service.revoke("phone-aaaa") is True and service.revoke("unbekannt") is False
    port = service.status.port
    revoked, body = http_call(port, "GET", "/v1/ping", token=token_a)
    other, _b = http_call(port, "GET", "/v1/ping", token=token_b)

    assert revoked.status == 401 and body["error"]["code"] == "token_revoked"
    assert other.status == 200


def test_revoke_all_revokes_every_device_and_counts_them(started):
    service, _settings, ctx = started
    tokens = []
    for index in range(3):
        record, token = mobile_pairing.issue_device(f"phone-000{index}", f"P{index}", utc_now_iso())
        ctx.devices.save(record)
        tokens.append(token)

    assert service.revoke_all() == 3
    for token in tokens:
        response, body = http_call(service.status.port, "GET", "/v1/ping", token=token)
        assert response.status == 401 and body["error"]["code"] == "token_revoked"
    assert service.revoke_all() == 3                          # idempotent, zählt die vorhandenen


def test_the_pair_link_carries_address_port_and_the_canonical_code(started):
    service, _settings, _ctx = started
    port = service.status.port

    assert service.pair_link(SHOWN) == (
        f"https://xveyn.github.io/Zeiterfassung/#pair=127.0.0.1:{port}:{LONG}")
    assert service.pair_link(SHOWN.lower().replace("-", " ")) == service.pair_link(SHOWN)
    assert service.pair_link("kein code") is None
    assert service.pair_link("K7M2-9QXA") is None                         # ein alter 8-Zeichen-Code


def test_there_is_no_pair_link_while_the_server_is_not_running(tmp_path):
    service, _settings, _ctx = make_service(tmp_path, enabled=False)
    service.apply()
    assert service.pair_link(SHOWN) is None


def test_there_is_no_pair_link_for_a_vanished_address(tmp_path):
    # Der Zustand trägt die gewählte Adresse, der Server läuft aber nicht: ein Link
    # (und damit ein QR-Code) auf diese Adresse führte ins Leere.
    service, _settings, _ctx = make_service(tmp_path, address="192.168.77.5",
                                            candidates=(LOOPBACK,))
    service.apply()

    assert service.status.address == "192.168.77.5" and service.status.state == STATE_ERROR
    assert service.pair_link(SHOWN) is None


# --- Schlüssel (#249) -----------------------------------------------------------------------------------

KEY = bytes(range(32))


def add_keyed_device(ctx, device_id="phone-0001", name="Pixel"):
    record, token = mobile_pairing.issue_device(device_id, name, utc_now_iso())
    ctx.devices.save(record)
    ctx.keys.put(device_id, KEY)
    return record, token


def test_revoking_a_device_removes_its_key_from_cache_file_and_keyring(started, ring):
    service, _settings, ctx = started
    add_keyed_device(ctx, "phone-aaaa")
    add_keyed_device(ctx, "phone-bbbb")
    ctx.keys.migrate()
    assert "mobile:phone-aaaa" in ring.items

    assert service.revoke("phone-aaaa") is True

    assert ctx.keys.get("phone-aaaa") is None and "phone-aaaa" not in ctx.keys.where()
    assert "mobile:phone-aaaa" not in ring.items
    assert ctx.keys.get("phone-bbbb") == KEY and "mobile:phone-bbbb" in ring.items       # andere unberührt


def test_revoking_an_unknown_device_touches_no_key(started, ring):
    service, _settings, ctx = started
    add_keyed_device(ctx)
    assert service.revoke("unbekannt") is False
    assert ctx.keys.get("phone-0001") == KEY and not any(call[0] == "remove" for call in ring.calls)


def test_revoke_all_removes_every_key(started, ring):
    service, _settings, ctx = started
    for index in range(3):
        add_keyed_device(ctx, f"phone-000{index}")
    ctx.keys.migrate()

    assert service.revoke_all() == 3

    assert ctx.keys.where() == {} and ring.items == {}


def test_a_revoke_does_not_hold_the_devices_lock_while_the_keyring_works(tmp_path, ring):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx)
    ctx.keys.migrate()
    held = []
    original = ring.remove

    def slow_remove(key):
        held.append(ctx.devices_lock.acquire(blocking=False))      # frei, wenn der Schlüsselbund arbeitet
        if held[-1]:
            ctx.devices_lock.release()
        original(key)
    ring.remove = slow_remove
    service.revoke("phone-0001")
    assert held == [True]


def test_mobile_service_revoke_calls_box_cleanup_outside_lock(tmp_path):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx, "phone-aaaa")
    add_keyed_device(ctx, "phone-bbbb")
    calls = []

    def lock_is_free():
        # Aus einem anderen Thread geprüft: ein RLock, den der Aufrufer hält, wäre für ihn
        # selbst immer wieder erwerbbar.
        free = []

        def probe():
            got = ctx.devices_lock.acquire(blocking=False)
            if got:
                ctx.devices_lock.release()
            free.append(got)
        thread = threading.Thread(target=probe)
        thread.start()
        thread.join()
        return free == [True]

    def cleanup(ids):
        calls.append((None if ids is None else list(ids), lock_is_free(),
                      ctx.devices.get("phone-aaaa")["revoked"]))
    assert service.context is not None and service.context.pairing is ctx.pairing
    service.set_box_cleanup(cleanup)

    assert service.revoke("phone-aaaa") is True
    assert service.revoke("unbekannt") is False                 # kein Gerät, kein Aufräumen
    assert service.revoke_all() == 2

    assert calls == [(["phone-aaaa"], True, True), (None, True, True)]


def test_a_revoke_keeps_the_relay_box_for_the_grace_unless_the_phone_is_lost(tmp_path):
    """#611: der Datensatz trägt die Frist (jetzt + `REVOKED_BOX_GRACE`), mit `lost` keine."""
    _service, _settings, ctx = make_service(tmp_path)
    ctx = dataclasses.replace(ctx, now=lambda: "2026-12-01T08:00:00Z")
    service = MobileService(ctx.settings, ctx, run=sync_run)
    add_keyed_device(ctx, "phone-aaaa")
    add_keyed_device(ctx, "phone-bbbb")

    service.revoke("phone-aaaa")
    service.revoke("phone-bbbb", lost=True)

    assert ctx.devices.get("phone-aaaa")["box_grace_until"] == "2026-12-15T08:00:00Z"
    assert "box_grace_until" not in ctx.devices.get("phone-bbbb")


def test_revoke_all_gives_the_grace_only_to_devices_that_were_active(tmp_path):
    _service, _settings, ctx = make_service(tmp_path)
    ctx = dataclasses.replace(ctx, now=lambda: "2026-12-01T08:00:00Z")
    service = MobileService(ctx.settings, ctx, run=sync_run)
    add_keyed_device(ctx, "phone-aaaa")
    old, _token = add_keyed_device(ctx, "phone-bbbb")
    ctx.devices.save(mobile_pairing.revoke(old))                      # längst widerrufen, ohne Frist

    service.revoke_all()

    assert ctx.devices.get("phone-aaaa")["box_grace_until"] == "2026-12-15T08:00:00Z"
    assert "box_grace_until" not in ctx.devices.get("phone-bbbb")     # bekommt keine neue Frist

    service.revoke_all(lost=True)                                     # ein Handy ist doch verloren
    assert all("box_grace_until" not in r for r in ctx.devices.get_all())


def test_revoking_a_revoked_device_again_neither_extends_nor_adds_a_grace(tmp_path):
    _service, _settings, ctx = make_service(tmp_path)
    clock = ["2026-12-01T08:00:00Z"]
    ctx = dataclasses.replace(ctx, now=lambda: clock[0])
    service = MobileService(ctx.settings, ctx, run=sync_run)
    add_keyed_device(ctx, "phone-aaaa")
    unpaired, _token = add_keyed_device(ctx, "phone-bbbb")
    ctx.devices.save(mobile_pairing.revoke_by_device(unpaired, "2026-11-30T08:00:00Z"))
    service.revoke("phone-aaaa")

    clock[0] = "2026-12-09T08:00:00Z"
    service.revoke("phone-aaaa")
    service.revoke("phone-bbbb")

    assert ctx.devices.get("phone-aaaa")["box_grace_until"] == "2026-12-15T08:00:00Z"
    assert "box_grace_until" not in ctx.devices.get("phone-bbbb")
    service.revoke("phone-aaaa", lost=True)                           # nachträglich verloren
    assert "box_grace_until" not in ctx.devices.get("phone-aaaa")


def test_revoke_all_leaves_a_device_that_unpaired_itself_as_it_was(tmp_path):
    _service, _settings, ctx = make_service(tmp_path)
    ctx = dataclasses.replace(ctx, now=lambda: "2026-12-01T08:00:00Z")
    service = MobileService(ctx.settings, ctx, run=sync_run)
    record, _token = add_keyed_device(ctx, "phone-aaaa")
    unpaired = mobile_pairing.revoke_by_device(record, "2026-11-30T08:00:00Z")
    ctx.devices.save(unpaired)

    service.revoke_all()

    assert ctx.devices.get("phone-aaaa") == unpaired


def test_a_failing_box_cleanup_does_not_fail_the_revoke(tmp_path):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx, "phone-aaaa")

    def broken(ids):
        raise RuntimeError("kaputt")
    service = MobileService(ctx.settings, ctx, run=sync_run, box_cleanup=broken)

    assert service.revoke("phone-aaaa") is True
    assert ctx.devices.get("phone-aaaa")["revoked"]
    assert service.revoke_all() == 1


def test_apply_retains_loads_and_migrates_after_the_server_is_up(tmp_path, ring):
    order = []
    service, _settings, ctx = make_service(tmp_path)
    keys = ctx.keys
    for name in ("retain", "load", "migrate"):
        original = getattr(keys, name)
        setattr(keys, name, (lambda n, f: lambda *a, **k: (order.append((n, service.status.state)), f(*a, **k))[1])(name, original))
    service.apply()
    try:
        assert [name for name, _ in order] == ["retain", "load", "migrate"]
        assert all(state == STATE_RUNNING for _, state in order)        # der Server läuft schon
    finally:
        service.shutdown()


def test_apply_moves_a_file_key_into_the_keyring_and_the_key_keeps_working(tmp_path, ring):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx)
    service.apply()
    try:
        assert ctx.keys.where() == {"phone-0001": "keyring"} and "mobile:phone-0001" in ring.items
        assert ctx.keys.get("phone-0001") == KEY
    finally:
        service.shutdown()


def test_a_blocking_keyring_does_not_delay_the_server_start(tmp_path, ring):
    release = threading.Event()
    original = ring.fetch

    def hanging(key):
        release.wait(5)
        return original(key)
    service, _settings, ctx = make_service(tmp_path, run=lambda fn, on_done=None: threading.Thread(
        target=lambda: (lambda r: on_done(r) if on_done else None)(fn()), daemon=True).start())
    add_keyed_device(ctx)
    ctx.keys.migrate()
    fresh_keys = MobileKeyStore(str(tmp_path / "mobile_keys.json"))
    service._context = __import__("dataclasses").replace(service._context, keys=fresh_keys)
    ring.fetch = hanging
    started = time.time()
    service.apply()
    assert time.time() - started < 1                                  # apply selbst wartet nicht auf den Schlüsselbund
    try:
        deadline = time.time() + 2
        while service.status.state != STATE_RUNNING and time.time() < deadline:
            time.sleep(0.01)
        assert service.status.state == STATE_RUNNING                  # obwohl fetch noch hängt
    finally:
        release.set()
        service.shutdown()


def test_an_unreadable_keyring_leaves_the_service_running(tmp_path, ring):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx)
    ctx.keys.migrate()
    ctx.keys.__init__(str(tmp_path / "mobile_keys.json"))                   # Neustart: Cache leer
    ring.available = False
    service.apply()
    try:
        assert service.status.state == STATE_RUNNING
        assert ctx.keys.get("phone-0001") is None
    finally:
        service.shutdown()


def test_a_pairing_in_the_lan_reaches_the_lan_pair_hook(tmp_path, ring):
    """#653: der Relay-Dienst erfährt das Gerät einer Kopplung im WLAN (`set_lan_pair_hook`)."""
    service, _settings, _ctx = make_service(tmp_path)
    seen = []
    service.set_lan_pair_hook(seen.append)
    code = mobile_pairing.normalize_code(service.pairing.open())
    body = json.dumps(Phone().pair_request(code)).encode()

    response = mobile_routes.dispatch(ApiRequest("POST", "/v1/pair", {}, body), service.context, ANONYMOUS)

    assert response.status == 200 and seen == ["phone-0001"]


def test_a_pairing_starts_the_migration_in_the_worker(tmp_path, ring):
    jobs = []

    def collecting_run(fn, on_done=None):
        jobs.append(fn)
        if fn.__name__ in ("_reconcile", "_maintain_keys"):
            result = fn()
            if on_done:
                on_done(result)
    service, _settings, ctx = make_service(tmp_path, run=collecting_run)
    service.apply()
    try:
        port = service.status.port
        code = mobile_pairing.normalize_code(service.pairing.open())
        phone = Phone()
        http_call(port, "POST", "/v1/pair", body=phone.pair_request(code))
        migrate_jobs = [job for job in jobs if job.__name__ == "_migrate_keys"]
        assert len(migrate_jobs) == 1 and ctx.keys.where() == {"phone-0001": "file"}   # noch nicht umgezogen
        migrate_jobs[0]()
        assert ctx.keys.where() == {"phone-0001": "keyring"}
    finally:
        service.shutdown()


def test_shutdown_does_not_wait_for_a_hanging_keyring(tmp_path, ring):
    release = threading.Event()
    service, _settings, ctx = make_service(tmp_path, run=lambda fn, on_done=None: threading.Thread(
        target=lambda: (lambda r: on_done(r) if on_done else None)(fn()), daemon=True).start())
    add_keyed_device(ctx)
    ctx.keys.migrate()
    ctx.keys.__init__(str(tmp_path / "mobile_keys.json"))
    original = ring.fetch
    ring.fetch = lambda key: (release.wait(5), original(key))[1]
    service.apply()
    time.sleep(0.2)
    started_at = time.time()
    service.shutdown()
    release.set()
    assert time.time() - started_at < 2


def test_a_device_file_that_could_not_be_read_never_costs_the_keys(tmp_path, ring, monkeypatch):
    # Die Gerätedatei hat eine neuere schema_version (Downgrade) oder war gesperrt: der Store startet
    # read-only und leer. Das ist kein „alle Geräte sind weg“ — die Schlüssel dürfen nicht abgeräumt werden,
    # sonst muss nach dem nächsten normalen Start jedes Handy neu koppeln.
    (tmp_path / "mobile_devices.json").write_text(json.dumps({"schema_version": 99, "devices": []}), encoding="utf-8")
    service, _settings, ctx = make_service(tmp_path)
    ctx.keys.put("phone-0001", KEY)
    ctx.keys.migrate()
    assert ctx.devices.read_only and ctx.devices.get_all() == []
    pruned = []
    monkeypatch.setattr(ctx.devices, "prune", pruned.append)

    service._maintain_keys()

    assert pruned == []
    assert ctx.keys.where() == {"phone-0001": "keyring"} and "mobile:phone-0001" in ring.items


def test_keys_of_devices_the_store_no_longer_knows_are_still_cleaned_up(tmp_path, ring):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx, "phone-aaaa")
    ctx.keys.put("phone-orphan", KEY)
    ctx.keys.migrate()

    service._maintain_keys()

    assert set(ctx.keys.where()) == {"phone-aaaa"} and "mobile:phone-orphan" not in ring.items


def test_a_slow_reconcile_that_outlives_shutdown_still_stops_the_server(tmp_path):
    """`shutdown()` gibt nach dem Timeout auf, wenn ein Start den Lock hält. Endet dieser
    Start im „läuft schon“-Zweig, blieb der Server gebunden (#258)."""
    service, _settings, _ctx = make_service(tmp_path)
    service.apply()
    port = service.status.port
    entered, release = threading.Event(), threading.Event()

    def slow_candidates():
        entered.set()
        release.wait(5)
        return [LOOPBACK]

    service._lan_candidates = slow_candidates
    worker = threading.Thread(target=service._reconcile)
    worker.start()
    assert entered.wait(5)

    service.shutdown(lock_timeout=0.05)          # gibt auf: der Worker hält den Lock
    release.set()
    worker.join(5)

    assert port_is_closed(port)
    assert service.status.state == STATE_OFF


# --- Relay-Objekt beim Widerruf (#331) ---------------------------------------------------------------

SECRET_A = "A" * 43
SECRET_B = "B" * 43


@pytest.fixture
def relay(tmp_path, monkeypatch):
    from src.mobile_relay_store import MobileRelayStore
    calls = []
    monkeypatch.setattr(mobile_service.push_relay, "delete_device",
                        lambda secret, **_kw: (calls.append(secret), True)[1])
    store = MobileRelayStore(str(tmp_path / "mobile_relay.json"))
    service, _settings, ctx = make_service(tmp_path, relay_store=store)
    for device_id, secret in (("phone-aaaa", SECRET_A), ("phone-bbbb", SECRET_B)):
        record, _token = mobile_pairing.issue_device(device_id, device_id, utc_now_iso())
        ctx.devices.save(record)
        store.set(device_id, secret)
    return service, ctx, store, calls


def test_revoking_a_device_deletes_its_relay_object_and_its_local_secret(relay):
    service, _ctx, store, calls = relay
    assert service.revoke("phone-aaaa") is True
    assert calls == [SECRET_A]
    assert store.known_ids() == {"phone-bbbb"}


def test_revoking_does_not_hold_the_devices_lock_while_the_relay_is_called(relay, monkeypatch):
    service, ctx, _store, _calls = relay
    held = []
    monkeypatch.setattr(mobile_service.push_relay, "delete_device",
                        lambda secret, **_kw: (held.append(ctx.devices_lock.acquire(blocking=False)),
                                                ctx.devices_lock.release() if held[-1] else None, True)[2])
    service.revoke("phone-aaaa")
    assert held == [True]


def test_a_failing_relay_call_still_revokes_the_device(relay, monkeypatch):
    service, ctx, store, _calls = relay
    monkeypatch.setattr(mobile_service.push_relay, "delete_device", lambda secret, **_kw: False)
    assert service.revoke("phone-aaaa") is True
    assert ctx.devices.get("phone-aaaa")["revoked"] is True
    assert store.get("phone-aaaa") is None


def test_an_unexpected_error_in_the_relay_step_does_not_fail_the_revoke(relay, monkeypatch):
    service, ctx, _store, _calls = relay
    monkeypatch.setattr(mobile_service.push_relay, "delete_device",
                        lambda secret, **_kw: (_ for _ in ()).throw(RuntimeError("kaputt")))
    assert service.revoke("phone-aaaa") is True
    assert ctx.devices.get("phone-aaaa")["revoked"] is True


def test_a_device_without_a_secret_calls_nothing(relay):
    service, ctx, _store, calls = relay
    record, _token = mobile_pairing.issue_device("phone-cccc", "C", utc_now_iso())
    ctx.devices.save(record)
    assert service.revoke("phone-cccc") is True
    assert calls == []


def test_an_unknown_device_calls_nothing(relay):
    service, _ctx, store, calls = relay
    assert service.revoke("unbekannt") is False
    assert calls == [] and store.known_ids() == {"phone-aaaa", "phone-bbbb"}


def test_revoke_all_deletes_every_relay_object(relay):
    service, _ctx, store, calls = relay
    assert service.revoke_all() == 2
    assert sorted(calls) == [SECRET_A, SECRET_B]
    assert store.known_ids() == set()


def test_without_a_relay_store_revoking_works_as_before(tmp_path):
    service, _settings, ctx = make_service(tmp_path)
    record, _token = mobile_pairing.issue_device("phone-aaaa", "A", utc_now_iso())
    ctx.devices.save(record)
    assert service.revoke("phone-aaaa") is True
    assert service.revoke_all() == 1


def test_maintaining_the_keys_drops_secrets_of_devices_that_no_longer_exist(relay):
    service, ctx, store, calls = relay
    store.set("phone-gone", "C" * 43)
    service._maintain_keys()
    assert store.known_ids() == {"phone-aaaa", "phone-bbbb"}
    assert calls == []                      # verwaiste Objekte verfallen am Relay von selbst


def _expire(ctx, device_id, expires_at):
    record = ctx.devices.get(device_id)
    record["expires_at"] = expires_at
    ctx.devices.save(record)


def test_maintaining_the_keys_forgets_long_expired_devices(relay, caplog):
    service, ctx, store, calls = relay
    for device_id in ("phone-aaaa", "phone-bbbb"):
        ctx.keys.put(device_id, bytes(range(32)))
    _expire(ctx, "phone-aaaa", "2026-01-01T00:00:00Z")
    seen_by_box_cleanup = []
    service.set_box_cleanup(
        lambda ids: seen_by_box_cleanup.append((ids, [r["id"] for r in ctx.devices.get_all()])))

    with caplog.at_level(logging.INFO):
        service._maintain_keys()

    assert [r["id"] for r in ctx.devices.get_all()] == ["phone-bbbb"]
    assert ctx.keys.get("phone-aaaa") is None and ctx.keys.get("phone-bbbb") is not None
    assert store.known_ids() == {"phone-bbbb"}
    assert seen_by_box_cleanup == [(None, ["phone-bbbb"])]
    assert calls == []                      # das Objekt am Relay verfällt von selbst
    assert "1 lange abgelaufene" in caplog.text and "phone-aaaa" not in caplog.text


def test_a_recently_expired_device_is_kept(relay):
    service, ctx, store, _calls = relay
    _expire(ctx, "phone-aaaa", mobile_pairing.shift(utc_now_iso(), -datetime.timedelta(days=29)))
    service._maintain_keys()
    assert ctx.devices.get("phone-aaaa") is not None
    assert store.known_ids() == {"phone-aaaa", "phone-bbbb"}


# --- Testbenachrichtigung (#340) ----------------------------------------------------------------

def test_send_test_calls_the_relay_with_the_secret_of_the_device(relay, monkeypatch):
    service, _ctx, _store, _calls = relay
    seen = []
    monkeypatch.setattr(mobile_service.push_relay, "send_test",
                        lambda secret, **_kw: (seen.append(secret), "ok")[1])
    assert service.send_test("phone-aaaa") == "ok"
    assert seen == [SECRET_A]


def test_send_test_passes_the_answer_of_the_relay_on(relay, monkeypatch):
    service, _ctx, _store, _calls = relay
    monkeypatch.setattr(mobile_service.push_relay, "send_test", lambda secret, **_kw: "gone")
    assert service.send_test("phone-bbbb") == "gone"


def test_send_test_without_a_secret_does_not_call_the_relay(relay, monkeypatch):
    service, ctx, _store, _calls = relay
    record, _token = mobile_pairing.issue_device("phone-cccc", "C", utc_now_iso())
    ctx.devices.save(record)
    monkeypatch.setattr(mobile_service.push_relay, "send_test",
                        lambda secret, **_kw: pytest.fail("Relay gerufen"))
    assert service.send_test("phone-cccc") == "no_secret"
    assert service.send_test("unbekannt") == "no_secret"


def test_send_test_without_a_relay_store_is_no_secret(tmp_path):
    service, _settings, _ctx = make_service(tmp_path)
    assert service.send_test("phone-aaaa") == "no_secret"
    assert service.can_test("phone-aaaa") is False


def test_send_test_does_not_hold_the_devices_lock(relay, monkeypatch):
    service, ctx, _store, _calls = relay
    held = []
    monkeypatch.setattr(mobile_service.push_relay, "send_test",
                        lambda secret, **_kw: (held.append(ctx.devices_lock.acquire(blocking=False)),
                                               ctx.devices_lock.release() if held[-1] else None, "ok")[2])
    service.send_test("phone-aaaa")
    assert held == [True]


# --- Der Reiter „Mobil“ wartet nie auf einen Schreibvorgang (#260) ------------------------------------

def _hang_next_write(monkeypatch, module, name):
    """Lässt den nächsten Schreibvorgang über `module.name` hängen, bis `release` gesetzt ist. Der
    Schreiber hält dabei die Sperre seines Stores, wie während `fsync` bzw. `icacls` unter Windows."""
    entered, release = threading.Event(), threading.Event()
    real = getattr(module, name)

    def hanging(*args, **kwargs):
        entered.set()
        release.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, hanging)
    return entered, release


def _within(fn, seconds=2.0):
    """Ruft `fn` in einem Thread; liefert `(fertig, Ergebnis)` nach höchstens `seconds`."""
    result = {}
    thread = threading.Thread(target=lambda: result.setdefault("value", fn()), daemon=True)
    thread.start()
    thread.join(seconds)
    return not thread.is_alive(), result.get("value")


@pytest.mark.parametrize("module, name, write", [
    (mobile_store, "atomic_write_json",
     lambda ctx, store: ctx.devices.save({**ctx.devices.get("phone-aaaa"), "name": "Neu"})),
    (mobile_keys, "write_secret_json", lambda ctx, store: ctx.keys.put("phone-cccc", bytes(32))),
    (mobile_relay_store, "write_secret_json", lambda ctx, store: store.set("phone-aaaa", "D" * 43)),
], ids=["geraete", "schluessel", "relay"])
def test_the_mobile_tab_readers_never_wait_for_a_store_write(relay, monkeypatch, module, name, write):
    service, ctx, store, _calls = relay
    entered, release = _hang_next_write(monkeypatch, module, name)
    writer = threading.Thread(target=write, args=(ctx, store), daemon=True)
    writer.start()
    try:
        assert entered.wait(5)
        for label, read in (("list_devices", service.list_devices),
                            ("key_locations", service.key_locations),
                            ("can_test", lambda: service.can_test("phone-aaaa"))):
            done, _value = _within(read)
            assert done, f"{label} wartet auf den Schreibvorgang"
    finally:
        release.set()
        writer.join(5)


def test_while_a_device_write_hangs_the_list_shows_the_last_written_state(relay, monkeypatch):
    service, ctx, _store, _calls = relay
    entered, release = _hang_next_write(monkeypatch, mobile_store, "atomic_write_json")
    writer = threading.Thread(
        target=ctx.devices.save, args=({**ctx.devices.get("phone-aaaa"), "name": "Neu"},), daemon=True)
    writer.start()
    try:
        assert entered.wait(5)
        done, devices = _within(service.list_devices)
        assert done
        assert [d["name"] for d in devices or []] == ["phone-aaaa", "phone-bbbb"]
    finally:
        release.set()
        writer.join(5)
    assert [d["name"] for d in service.list_devices()] == ["Neu", "phone-bbbb"]


def test_can_test_follows_the_known_secrets(relay):
    service, ctx, _store, _calls = relay
    assert service.can_test("phone-aaaa") is True
    record, _token = mobile_pairing.issue_device("phone-cccc", "C", utc_now_iso())
    ctx.devices.save(record)
    assert service.can_test("phone-cccc") is False
    assert service.can_test("unbekannt") is False


def test_a_revoked_device_cannot_be_tested(relay):
    service, _ctx, _store, _calls = relay
    service.revoke("phone-aaaa")
    assert service.can_test("phone-aaaa") is False
    assert service.send_test("phone-aaaa") == "no_secret"


def test_key_maintenance_waits_for_a_pairing_in_flight(tmp_path, ring):
    # `_pair` legt Schlüssel und Datensatz unter der Gerätesperre ab. Läuft das Aufräumen in diesem Fenster,
    # sah es einen Schlüssel ohne Gerät und löschte ihn: das frisch gekoppelte Handy hatte keinen Schlüssel (#277).
    service, _settings, ctx = make_service(tmp_path)
    key_stored, finish = threading.Event(), threading.Event()

    def pair():
        with ctx.devices_lock:
            ctx.keys.put("phone-new0", KEY)
            key_stored.set()
            assert finish.wait(5)
            record, _token = mobile_pairing.issue_device("phone-new0", "Pixel", utc_now_iso())
            ctx.devices.save(record)

    pairing = threading.Thread(target=pair)
    pairing.start()
    assert key_stored.wait(5)
    maintenance = threading.Thread(target=service._maintain_keys)
    maintenance.start()
    time.sleep(0.2)                                   # das Aufräumen steht an der Gerätesperre
    finish.set()
    pairing.join(5)
    maintenance.join(5)

    assert ctx.keys.get("phone-new0") == KEY
    assert ctx.devices.get("phone-new0") is not None


def test_revoke_all_picks_the_keys_to_drop_under_the_devices_lock(tmp_path, ring):
    service, _settings, ctx = make_service(tmp_path)
    add_keyed_device(ctx, "phone-0001")
    owned = []
    original = ctx.keys.stale_ids

    def spy(device_ids):
        owned.append(ctx.devices_lock._is_owned())
        return original(device_ids)
    ctx.keys.stale_ids = spy

    service.revoke_all()

    assert owned == [True]
    assert ctx.keys.get("phone-0001") is None


def test_retain_without_a_lock_still_takes_a_plain_list(tmp_path, ring):
    store = MobileKeyStore(str(tmp_path / "mobile_keys.json"))
    store.put("a" * 8, KEY)
    store.put("b" * 8, KEY)
    assert sorted(store.stale_ids(["a" * 8])) == ["b" * 8]
    store.retain(lambda: ["a" * 8])
    assert store.get("a" * 8) == KEY and store.get("b" * 8) is None


# --- Testlücken aus dem Review zu Routen und Dienst (#258) -------------------------------------------------

@pytest.mark.parametrize("exc", [
    OSError(errno.EADDRINUSE, "in use"),
    OSError(errno.EACCES, "denied"),
])
def test_port_in_use_recognises_the_errno_codes(exc):
    assert mobile_service._port_in_use(exc) is True


@pytest.mark.parametrize("winerror", [10048, 10013])
def test_port_in_use_recognises_the_windows_codes(winerror):
    exc = OSError("winsock")
    exc.winerror = winerror
    assert mobile_service._port_in_use(exc) is True


@pytest.mark.parametrize("make_exc", [
    lambda: OSError(errno.ENOENT, "no such file"),
    lambda: OSError("no code at all"),
])
def test_port_in_use_ignores_other_errors(make_exc):
    assert mobile_service._port_in_use(make_exc()) is False


def test_port_in_use_ignores_an_unrelated_windows_error():
    exc = OSError("winsock")
    exc.winerror = 10061
    assert mobile_service._port_in_use(exc) is False


@pytest.mark.parametrize("exc, reason", [
    (OSError(errno.EADDRINUSE, "in use"), REASON_PORT_IN_USE),
    (OSError(errno.EACCES, "denied"), REASON_PORT_IN_USE),
    (OSError(errno.ENETDOWN, "network down"), mobile_service.REASON_START_FAILED),
])
def test_a_failed_bind_becomes_the_matching_reason(tmp_path, monkeypatch, exc, reason):
    service, _settings, _ctx = make_service(tmp_path)

    def refuse(self):
        raise exc
    monkeypatch.setattr(mobile_service.ApiServer, "start", refuse)

    service.apply()

    assert service.status.state == STATE_ERROR and service.status.reason == reason


@pytest.mark.parametrize("exc, traceback_logged", [
    (OSError(errno.EADDRINUSE, "in use"), False),
    (OSError(errno.ENETDOWN, "network down"), True),
])
def test_a_busy_port_is_one_log_line_other_failures_keep_the_traceback(
        tmp_path, monkeypatch, caplog, exc, traceback_logged):
    """Ein belegter Port ist ein bekannter Zustand (Xveyn#401): eine Zeile, kein Traceback."""
    service, _settings, _ctx = make_service(tmp_path)

    def refuse(self):
        raise exc
    monkeypatch.setattr(mobile_service.ApiServer, "start", refuse)

    with caplog.at_level(logging.WARNING, logger="src.mobile_service"):
        service.apply()

    [record] = [r for r in caplog.records if "scheitert" in r.getMessage()]
    assert bool(record.exc_info) is traceback_logged
    assert f"errno {exc.errno}" in record.getMessage()      # EADDRINUSE und EACCES bleiben unterscheidbar


def test_the_server_accepts_only_its_own_address_and_the_pages_origin(started):
    service, _settings, _ctx = started
    port = service.status.port

    policy = service._server._policy_for_port(port)

    assert policy.allowed_hosts == frozenset({f"{LOOPBACK}:{port}"})       # kein localhost, kein Platzhalter
    assert policy.allowed_origins == frozenset({ORIGIN})
    assert policy.bind_host == LOOPBACK


def test_a_shutdown_during_the_restart_never_starts_the_new_server(tmp_path, monkeypatch):
    # Läuft schon auf einem anderen Port; das Beenden kommt zwischen Stoppen und Neustart.
    service, settings, _ctx = make_service(tmp_path)
    service.apply()
    new_port = free_port()
    settings.set_many({"mobile_port": new_port})
    original_stop = service._stop_server

    def stop_then_close(**kwargs):
        original_stop(**kwargs)
        service._closed = True
    monkeypatch.setattr(service, "_stop_server", stop_then_close)
    starts = []
    real_start = mobile_service.ApiServer.start
    monkeypatch.setattr(mobile_service.ApiServer, "start",
                        lambda self: (starts.append(1), real_start(self))[1])

    service._reconcile()

    assert starts == [] and port_is_closed(new_port)


def test_an_already_running_server_overwrites_a_stale_starting_status(started):
    # `apply()` schreibt „startet“, bevor der Worker läuft; der „läuft schon“-Zweig muss das zurücknehmen.
    service, _settings, _ctx = started
    port = service.status.port
    service._status = MobileStatus(STATE_STARTING, None, port)

    service._reconcile()

    assert service.status == MobileStatus(STATE_RUNNING, LOOPBACK, port)


def test_pairing_waits_for_the_devices_lock(tmp_path):
    # Koppeln gegen gleichzeitigen Widerruf: Schlüssel und Datensatz entstehen unter der Gerätesperre.
    service, _settings, ctx = make_service(tmp_path)
    service.apply()
    try:
        code = mobile_pairing.normalize_code(service.pairing.open())
        request = ApiRequest("POST", "/v1/pair", {}, json.dumps(Phone().pair_request(code)).encode())
        responses = []
        with ctx.devices_lock:                           # ein Widerruf hält die Sperre
            worker = threading.Thread(
                target=lambda: responses.append(mobile_routes.dispatch(request, service._context, ANONYMOUS)))
            worker.start()
            worker.join(0.3)
            assert worker.is_alive() and responses == []
            assert ctx.devices.get("phone-0001") is None
        worker.join(5)

        assert responses[0].status == 200
        assert ctx.devices.get("phone-0001") is not None
    finally:
        service.shutdown()


def _dispatch_pair(service):
    code = mobile_pairing.normalize_code(service.pairing.open())
    request = ApiRequest("POST", "/v1/pair", {}, json.dumps(Phone().pair_request(code)).encode())
    return mobile_routes.dispatch(request, service._context, ANONYMOUS)


def test_a_pairing_whose_device_cannot_be_saved_is_counted_for_the_dialog(tmp_path, monkeypatch):
    # Der Code ist dann verbraucht; ohne den Zähler zeigte der Koppel-Dialog nur „abgelaufen“ (#258).
    service, _settings, ctx = make_service(tmp_path)
    service.apply()
    try:
        def broken(_record):
            raise OSError("Platte voll")
        monkeypatch.setattr(ctx.devices, "save", broken)
        assert service.pair_failures == 0

        with pytest.raises(OSError):                        # der Server macht daraus die allgemeine 500
            _dispatch_pair(service)

        assert service.pair_failures == 1
        assert not service.pairing.is_active()              # verbraucht
        assert ctx.devices.get("phone-0001") is None
    finally:
        service.shutdown()


def test_a_successful_pairing_does_not_count_as_a_failure(tmp_path):
    service, _settings, _ctx = make_service(tmp_path)
    service.apply()
    try:
        assert _dispatch_pair(service).status == 200
        assert service.pair_failures == 0
    finally:
        service.shutdown()


def test_a_failing_pair_failed_hook_does_not_hide_the_original_error(tmp_path, monkeypatch):
    service, _settings, ctx = make_service(tmp_path)
    service.apply()
    try:
        monkeypatch.setattr(ctx.devices, "save", lambda _r: (_ for _ in ()).throw(OSError("voll")))

        def boom():
            raise RuntimeError("Hook")
        service._on_pair_failed_outer = boom

        with pytest.raises(OSError):
            _dispatch_pair(service)
    finally:
        service.shutdown()


# --- Abmeldung durch das Handy (#499) ---------------------------------------------------------------

def test_an_unpair_releases_the_key_the_relay_secret_and_the_box(relay):
    service, ctx, store, calls = relay
    cleaned = []
    service.set_box_cleanup(lambda ids: cleaned.append(None if ids is None else list(ids)))
    ctx.keys.put("phone-aaaa", bytes(range(32)))

    service.context.on_unpaired("phone-aaaa", "phone-aaaa")

    assert ctx.keys.get("phone-aaaa") is None
    assert calls == [SECRET_A] and store.known_ids() == {"phone-bbbb"}
    assert cleaned == [["phone-aaaa"]]


def test_an_unpair_calls_the_outer_callback_with_id_and_name(tmp_path):
    seen = []
    service, _settings, ctx = make_service(tmp_path)
    outer = dataclasses.replace(ctx, on_unpaired=lambda device_id, name: seen.append((device_id, name)))
    service = MobileService(_settings, outer, run=sync_run, lan_candidates=lambda: [LOOPBACK])

    service.context.on_unpaired("phone-aaaa", "Pixel")

    assert seen == [("phone-aaaa", "Pixel")]


def test_an_unpair_runs_the_cleanup_in_the_worker_not_in_the_caller(tmp_path):
    jobs = []
    service, _settings, ctx = make_service(tmp_path, run=lambda fn, on_done=None: jobs.append(fn))

    service.context.on_unpaired("phone-aaaa", "Pixel")

    assert len(jobs) == 1                               # nur eingereiht, noch nicht gelaufen


def test_a_failing_cleanup_after_an_unpair_stays_a_log_entry(relay, monkeypatch):
    service, _ctx, _store, _calls = relay
    service.set_box_cleanup(lambda ids: (_ for _ in ()).throw(RuntimeError("Relay weg")))

    service.context.on_unpaired("phone-aaaa", "phone-aaaa")           # wirft nicht


def test_dismiss_removes_only_device_revoked_records(relay):
    service, ctx, _store, _calls = relay
    ctx.devices.save(mobile_pairing.revoke_by_device(ctx.devices.get("phone-aaaa"), utc_now_iso()))
    ctx.devices.save(mobile_pairing.revoke(ctx.devices.get("phone-bbbb")))

    assert service.dismiss("phone-bbbb") is False        # vom Desktop widerrufen: bleibt
    assert service.dismiss("unbekannt") is False
    assert service.dismiss("phone-aaaa") is True
    assert ctx.devices.get("phone-aaaa") is None and ctx.devices.get("phone-bbbb") is not None


def test_dismiss_leaves_an_active_device_alone(relay):
    service, ctx, _store, _calls = relay
    assert service.dismiss("phone-aaaa") is False
    assert ctx.devices.get("phone-aaaa")["revoked"] is False


def test_maintaining_the_keys_releases_what_a_device_unpair_left_behind(relay):
    # Räumte der Dienst nach der Abmeldung nicht auf (beendet, Fehler), holt es der nächste Start nach.
    service, ctx, store, calls = relay
    cleaned = []
    service.set_box_cleanup(lambda ids: cleaned.append(None if ids is None else list(ids)))
    ctx.keys.put("phone-aaaa", bytes(range(32)))
    ctx.devices.save(mobile_pairing.revoke_by_device(ctx.devices.get("phone-aaaa"), utc_now_iso()))

    service._maintain_keys()

    assert ctx.keys.get("phone-aaaa") is None
    assert store.known_ids() == {"phone-bbbb"}                  # das Relay-Geheimnis des getrennten Geräts ist weg
    assert cleaned and cleaned[-1] is None                      # Boxen widerrufener Geräte werden abgeräumt


def test_maintaining_the_keys_keeps_the_key_of_an_active_device(relay):
    service, ctx, _store, _calls = relay
    ctx.keys.put("phone-bbbb", bytes(range(32)))

    service._maintain_keys()

    assert ctx.keys.get("phone-bbbb") is not None
