"""Datenmenge der Sync-Antwort (#250): das Budget schützt vor der Zeitüberschreitung der PWA."""
import datetime
import json

import pytest

from src import mobile_crypto as mc
from src import mobile_sync
from src.mobile_relay_codec import MAX_PAYLOAD, FrameTooLarge, encode_response
from src.mobile_routes import _RENEWAL_RESERVE
from src.relay_adapter import RESPONSE_CAPACITY

TODAY = datetime.date(2026, 10, 8)
NOW = "2026-10-08T12:00:00Z"
DEFAULTS = {"pause": 30, "weekdays": {}, "category_times": {}}
DESKTOP = {"name": "PC", "version": "1.0.0", "platform": "Linux"}
PWA_TIMEOUT_S = 15                      # AbortSignal.timeout in pwa/sync.js
WEAK_WLAN_BYTES_PER_S = 0.6e6 / 8       # 0,6 Mbit/s
MAX_WIRE_BYTES = PWA_TIMEOUT_S * WEAK_WLAN_BYTES_PER_S    # ≈ 1,1 MB


def entries(days, slots, *, every_day=True, category="Projekt"):
    out = {}
    for i in range(days + 1):
        if not every_day and i % 7 >= 5:
            continue
        date = (TODAY - datetime.timedelta(days=i)).isoformat()
        out[date] = {"slots": [{"start": f"{8 + k % 10:02d}:00", "end": f"{9 + k % 10:02d}:00",
                                "pause": 0, "kategorie": category} for k in range(slots)],
                     "modified_at": "2026-10-07T18:30:00Z", "device_id": "DESK", "deleted": False}
    return out


def wire_size(response):
    key = mc.new_device_key()
    _, response_key = mc.device_keys(key)
    envelope = mc.seal(response_key, direction="res", method="POST", path="/v1/sync",
                       device_id="d", seq=1, plaintext=json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return len(json.dumps(envelope).encode())


def build(merged_entries, window_days=365, sent=()):
    return mobile_sync.build_response(
        {"entries": merged_entries, "conflicts": [], "devices": {}}, sent_dates=sent, today=TODAY,
        now=NOW, excluded=False, categories=["Projekt"], defaults=DEFAULTS, desktop=DESKTOP,
        window_days=window_days, window_max_days=365)


def test_a_realistic_year_is_granted_in_full_and_small():
    response = build(entries(365, 2, every_day=False))

    assert response["window_days"] == 365
    assert wire_size(response) < 150 * 1024          # gemessen: ≈ 96 KB


@pytest.mark.parametrize("slots,category", [(6, "Projekt"), (20, "Projekt"), (50, "Projekt"),
                                            (50, "Kategorie-" + "x" * 90)])
def test_heavy_data_never_exceeds_what_the_phone_can_fetch_in_time(slots, category):
    response = build(entries(365, slots, category=category))

    assert wire_size(response) <= MAX_WIRE_BYTES
    assert 90 <= response["window_days"] <= 365


def test_the_trimmed_window_is_what_the_entries_show():
    response = build(entries(365, 50, category="Kategorie-" + "x" * 90))
    first = (TODAY - datetime.timedelta(days=response["window_days"])).isoformat()
    last_inside = (TODAY - datetime.timedelta(days=response["window_days"] - 1)).isoformat()

    assert response["window_days"] < 365
    assert min(response["entries"]) >= first                  # nichts jenseits des gemeldeten Fensters
    assert last_inside in response["entries"]


def test_the_default_window_stays_even_if_it_alone_is_too_big(monkeypatch):
    monkeypatch.setattr(mobile_sync, "MAX_RESPONSE_ENTRY_BYTES", 1000)

    assert build(entries(365, 50))["window_days"] == 90


def test_days_the_phone_sent_come_back_even_outside_the_trimmed_window(monkeypatch):
    monkeypatch.setattr(mobile_sync, "MAX_RESPONSE_ENTRY_BYTES", 1000)
    old = (TODAY - datetime.timedelta(days=300)).isoformat()

    response = build(entries(365, 50), sent=[old])

    assert old in response["entries"] and response["window_days"] == 90


def test_the_budget_counts_bytes_the_way_the_response_is_sealed():
    """`_entry_bytes` misst mit der Serialisierung der Route (`mobile_routes`): Umlaute
    zählen 2 Byte (nicht 6 als `\\u00fc`), Separatoren sind kompakt."""
    clean = {"slots": [{"start": "08:00", "end": "09:00", "pause": 0, "kategorie": "Übung für Ärzte"}],
             "modified_at": "2026-10-07T18:30:00Z", "device_id": "DESK", "deleted": False}
    expected = len(json.dumps({"2026-10-07": clean}, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8"))

    assert mobile_sync._entry_bytes("2026-10-07", clean) == expected


# --- Relay (#538): die Antwort muss in einen Rahmen der Box passen ----------------------------------

PROFILES = {
    "typisch": {"slots": 1, "every_day": False, "note": ""},
    "viel": {"slots": 3, "every_day": False, "note": "Kunde Mustermann, Baustelle Nord 12 ab"},
    "extrem": {"slots": 6, "every_day": True, "note": ("Übergabe Prüfung Ärzte " * 5)[:100]},
}


def history(days, *, slots, every_day, note, ahead=14):
    """Ein Verlauf mit Notizen, von `heute + ahead` bis `heute − days`; Slots im 20-Minuten-Takt."""
    out = {}
    for i in range(-ahead, days + 1):
        day = TODAY - datetime.timedelta(days=i)
        if not every_day and day.weekday() >= 5:
            continue
        starts = [f"{(k * 20) // 60:02d}:{(k * 20) % 60:02d}" for k in range(slots)]
        ends = [f"{(k * 20 + 15) // 60:02d}:{(k * 20 + 15) % 60:02d}" for k in range(slots)]
        entry = {"slots": [{"start": s, "end": e, "pause": 0, "kategorie": "Projekt"}
                           for s, e in zip(starts, ends, strict=True)],
                 "modified_at": "2026-10-07T18:30:00Z", "device_id": "DESK", "deleted": False}
        if note:
            entry["notes"] = {s: note for s in starts}
        out[day.isoformat()] = entry
    return out


def relay_build(merged_entries, *, capacity=RESPONSE_CAPACITY - _RENEWAL_RESERVE, sent=(), conflicts=(),
                window_days=365):
    return mobile_sync.build_response(
        {"entries": merged_entries, "conflicts": list(conflicts), "devices": {}}, sent_dates=sent,
        today=TODAY, now=NOW, excluded=False, categories=["Projekt"], defaults=DEFAULTS, desktop=DESKTOP,
        window_days=window_days, window_max_days=365, capacity=capacity)


def relay_frame(response):
    """Die Antwort so, wie sie über die Box geht: Token der Route dazu, versiegelt, im Rahmen mit dem
    größten Zähler (längste Ziffernfolge). Wirft `FrameTooLarge`, wenn sie nicht passt."""
    final = {**response, "token": "t" * 43, "expires_at": NOW}
    _, response_key = mc.device_keys(mc.new_device_key())
    envelope = mc.seal(response_key, direction="res", method="POST", path="/v1/sync", device_id="d",
                       seq=mc.MAX_SEQ, plaintext=json.dumps(final, ensure_ascii=False,
                                                            separators=(",", ":")).encode("utf-8"))
    return encode_response(200, envelope, mc.MAX_SEQ, envelope["n"])


@pytest.mark.parametrize("profile", ["typisch", "viel"])
def test_over_the_relay_a_normal_year_still_comes_in_full(profile):
    response = relay_build(history(365, **PROFILES[profile]))

    assert response["window_days"] == 365
    assert len(relay_frame(response)) <= MAX_PAYLOAD


def test_over_the_relay_an_extreme_history_is_trimmed_to_the_frame_but_keeps_the_standard_window():
    merged = history(365, **PROFILES["extrem"])

    response = relay_build(merged)

    assert 90 <= response["window_days"] < 365
    assert len(relay_frame(response)) <= MAX_PAYLOAD
    assert relay_build(merged, capacity=None)["window_days"] == 365      # im LAN wie bisher


def test_the_relay_window_uses_the_frame_well():
    """Kein übervorsichtiges Budget: zwei Tage mehr, und die Antwort passte nicht mehr."""
    merged = history(365, **PROFILES["extrem"])
    granted = relay_build(merged)["window_days"]

    wider = relay_build(merged, capacity=None, window_days=granted + 2)

    assert wider["window_days"] == granted + 2
    with pytest.raises(FrameTooLarge):
        relay_frame(wider)


def test_sent_days_and_conflicts_outside_the_window_take_their_share_of_the_frame():
    merged = history(365, **PROFILES["extrem"])
    old = sorted(d for d in merged if d < (TODAY - datetime.timedelta(days=300)).isoformat())[:20]
    conflict_day = (TODAY - datetime.timedelta(days=5)).isoformat()
    conflicts = [{"id": f"c{i}", "kind": "entry", "key": conflict_day, "resolved": False,
                  "candidates": [{**merged[conflict_day], "device_id": "PHONE"}, merged[conflict_day]]}
                 for i in range(5)]
    alone = relay_build(merged)["window_days"]

    response = relay_build(merged, sent=old, conflicts=conflicts)

    assert all(d in response["entries"] for d in old) and len(response["conflicts"]) == 5
    assert 90 <= response["window_days"] < alone
    assert len(relay_frame(response)) <= MAX_PAYLOAD


def test_a_capacity_below_the_standard_window_keeps_the_standard_window():
    """Passt schon das Standardfenster nicht, bleibt es: die Route schickt dann `413 response_too_large`."""
    assert relay_build(history(365, **PROFILES["extrem"]), capacity=1000)["window_days"] == 90



def _fits_over_the_relay(slots, *, every_day, note):
    try:
        relay_frame(relay_build(history(365, slots=slots, every_day=every_day, note=note)))
    except FrameTooLarge:
        return False
    return True


@pytest.mark.parametrize(("every_day", "note", "last_fitting"), [
    (True, PROFILES["extrem"]["note"], 9),
    (False, PROFILES["extrem"]["note"], 13),
    (True, "", 23),
    (False, "", 33),
])
def test_the_documented_slot_counts_where_the_relay_gives_up_still_hold(every_day, note, last_fitting):
    """Die Schwellen unter „Datenmenge“ in docs/known-limitations.md: bis hierhin passt das
    Standardfenster in eine Nachricht, ein Slot mehr nicht."""
    assert _fits_over_the_relay(last_fitting, every_day=every_day, note=note)
    assert not _fits_over_the_relay(last_fitting + 1, every_day=every_day, note=note)


def test_the_documented_relay_window_of_the_extreme_profile_still_holds():
    """„rund 144 Tage“ unter „Datenmenge“ in docs/known-limitations.md."""
    assert 135 <= relay_build(history(365, **PROFILES["extrem"]))["window_days"] <= 155
