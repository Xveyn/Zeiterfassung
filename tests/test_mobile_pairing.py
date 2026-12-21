# tests/test_mobile_pairing.py
import datetime
import threading

import pytest

from src import mobile_pairing as mp
from src.mobile_pairing import PairingSession, RedeemResult

NOW = "2026-10-08T12:00:00Z"


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


# --- Code -------------------------------------------------------------------------------

def test_the_alphabet_has_31_unambiguous_characters():
    assert len(mp.CODE_ALPHABET) == 31 and len(set(mp.CODE_ALPHABET)) == 31
    assert not set("01ILO") & set(mp.CODE_ALPHABET)


LONG = "K7M29QXA" * 3 + "K7M2"                                       # 28 Zeichen
SHOWN = "K7M2-9QXA-K7M2-9QXA-K7M2-9QXA-K7M2"


def test_a_generated_code_has_28_characters_from_the_alphabet():
    for _ in range(200):
        code = mp.generate_code()
        assert len(code) == mp.CODE_LENGTH == 28 and set(code) <= set(mp.CODE_ALPHABET)


def test_generated_codes_differ():
    assert len({mp.generate_code() for _ in range(200)}) == 200


def test_the_code_has_about_139_bits():
    import math
    assert mp.CODE_LENGTH * math.log2(len(mp.CODE_ALPHABET)) > 128


def test_format_code_groups_by_four():
    assert mp.format_code(LONG) == SHOWN


@pytest.mark.parametrize("raw", [SHOWN, SHOWN.lower(), f" {LONG} ", SHOWN.replace("-", " "),
                                 "K7-M2-9Q-XA-K7-M2-9Q-XA-K7-M2-9Q-XA-K7-M2"])
def test_normalize_accepts_case_dashes_and_spaces(raw):
    assert mp.normalize_code(raw) == LONG


@pytest.mark.parametrize("raw", [
    None, 5, LONG.encode(), "", "K7M2-9QXA", SHOWN[:-1], SHOWN + "A", SHOWN[:-1] + "0", SHOWN[:-1] + "O",
    SHOWN[:-1] + "1", SHOWN[:-1] + "I", SHOWN[:-1] + "L", SHOWN[:-1] + "Ä", "٢" * 28, "A" * 5000, SHOWN[:-1] + "\n",
])
def test_normalize_rejects_anything_that_cannot_be_a_code(raw):
    assert mp.normalize_code(raw) is None


# --- PairingSession ---------------------------------------------------------------------

def opened(session):
    """Öffnet eine Sitzung und liefert (angezeigter Code, kanonischer Code)."""
    shown = session.open()
    return shown, mp.normalize_code(shown)


def test_no_code_is_active_before_open_and_the_attempt_is_never_called():
    session = PairingSession(FakeClock())
    called = []
    assert not session.is_active() and session.seconds_left() == 0
    assert session.try_open(lambda c: called.append(c)) == (RedeemResult.INVALID, None)
    assert called == []


def test_open_returns_a_formatted_code_that_opens_once():
    session = PairingSession(FakeClock())
    shown, code = opened(session)

    assert len(shown) == 34 and shown.count("-") == 6 and shown[4] == "-"
    assert session.is_active()
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.OK, {"code": code})
    assert not session.is_active()
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.INVALID, None)       # verbraucht


def test_a_failed_attempt_consumes_nothing():
    session = PairingSession(FakeClock())
    _, code = opened(session)
    assert session.try_open(lambda c: None) == (RedeemResult.INVALID, None)
    assert session.is_active()
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.OK, {"code": code})


def test_any_number_of_failed_attempts_never_locks_the_session():
    # Der Code hat ≈139 Bit: eine Sperre schützt nicht vor Raten, sie wäre nur ein Hebel, mit dem ein
    # Fremder im WLAN die Kopplung dauerhaft verhindert (fünf Zufalls-Umschläge genügten).
    session = PairingSession(FakeClock())
    _, code = opened(session)
    for _ in range(500):
        assert session.try_open(lambda c: None) == (RedeemResult.INVALID, None)
    assert session.is_active()
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.OK, {"code": code})


def test_the_code_expires_after_five_minutes_exactly():
    clock = FakeClock()
    session = PairingSession(clock)
    session.open()
    clock.advance(299)
    assert session.is_active() and session.seconds_left() == 1
    clock.advance(1)                                                     # 300 s: abgelaufen
    assert not session.is_active() and session.seconds_left() == 0
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.INVALID, None)


def test_close_invalidates_the_code():
    session = PairingSession(FakeClock())
    opened(session)
    session.close()
    assert not session.is_active()
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.INVALID, None)


def test_close_if_closes_only_the_session_with_that_code():
    session = PairingSession(FakeClock())
    code = session.open()

    session.close_if(mp.generate_code())              # ein anderer Code: nichts passiert
    session.close_if(None)
    session.close_if("Müll")
    assert session.is_active()

    session.close_if(code.lower())                    # formatiert oder kanonisch, Schreibweise egal
    assert not session.is_active()
    assert session.try_open(lambda c: {"code": c}) == (RedeemResult.INVALID, None)


def test_close_if_leaves_a_newer_session_alone():
    session = PairingSession(FakeClock())
    old = session.open()
    session.open()                                    # ein anderer Dialog öffnet seine Sitzung

    session.close_if(old)

    assert session.is_active()


def test_reopening_replaces_the_old_code():
    session = PairingSession(FakeClock())
    first = session.open()
    second = session.open()
    assert first != second
    seen = []
    session.try_open(lambda c: seen.append(c))
    assert seen == [mp.normalize_code(second)]


def test_exactly_one_of_many_concurrent_attempts_wins():
    session = PairingSession()
    session.open()
    results = []

    def attempt():
        results.append(session.try_open(lambda c: {"code": c})[0])

    threads = [threading.Thread(target=attempt) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results.count(RedeemResult.OK) == 1


# --- Token --------------------------------------------------------------------------------

def test_tokens_are_long_unique_and_urlsafe():
    tokens = {mp.new_token() for _ in range(100)}
    assert len(tokens) == 100 and all(len(t) == 43 for t in tokens)


def test_the_hash_is_stable_hex_and_differs_per_token():
    assert mp.hash_token("abc") == mp.hash_token("abc")
    assert mp.hash_token("abc") != mp.hash_token("abd")
    assert len(mp.hash_token("abc")) == 64 and int(mp.hash_token("abc"), 16) >= 0


def test_a_lone_surrogate_hashes_without_raising():
    assert len(mp.hash_token("\ud800")) == 64
    assert mp.hash_token("\ud800") != mp.hash_token("\udc00")


# --- Fremddaten vom Handy ---------------------------------------------------------------------

@pytest.mark.parametrize("raw", ["6f1c2b9e-3d4a-4b5c-8d7e-9f0a1b2c3d4e", "ABCDEFGH", "a" * 64])
def test_a_plausible_device_id_is_kept(raw):
    assert mp.normalize_device_id(raw) == raw


@pytest.mark.parametrize("raw", [None, 5, "", "kurz", "a" * 65, "mit leerzeichen!", "ä" * 10,
                                 "٢" * 10, "id\n12345678"])
def test_an_implausible_device_id_is_rejected(raw):
    assert mp.normalize_device_id(raw) is None


def test_a_device_name_is_cleaned():
    assert mp.clean_device_name("  Pixel von Sven ") == "Pixel von Sven"
    assert mp.clean_device_name("Pi\nxel\x00\x07") == "Pixel"
    assert mp.clean_device_name("Pixel\u00a0von\u3000Sven") == "Pixel von Sven"   # Leerraum bleibt Leerraum
    assert mp.clean_device_name("x" * 500) == "x" * mp.MAX_NAME_LENGTH
    for junk in (None, 5, "", "   ", "\n\x00"):
        assert mp.clean_device_name(junk) == mp.DEFAULT_DEVICE_NAME


# --- Zeit ----------------------------------------------------------------------------------------

def test_shift_adds_and_subtracts_in_the_fixed_format():
    assert mp.shift(NOW, datetime.timedelta(days=30)) == "2026-11-07T12:00:00Z"
    assert mp.shift(NOW, -datetime.timedelta(minutes=1)) == "2026-10-08T11:59:00Z"
    assert mp.shift("2026-12-31T23:59:59Z", datetime.timedelta(seconds=1)) == "2027-01-01T00:00:00Z"


# --- Geräte, Erneuerung, Widerruf ----------------------------------------------------------------

def test_issue_device_returns_a_record_without_the_token():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)

    assert token not in repr(record)
    assert record["token_hash"] == mp.hash_token(token)
    assert (record["id"], record["name"], record["revoked"]) == ("device-0001", "Pixel", False)
    assert (record["created_at"], record["last_seen"], record["last_pull_at"]) == (NOW, NOW, "")
    assert record["expires_at"] == "2026-11-07T12:00:00Z"
    assert (record["previous_token_hash"], record["previous_valid_until"]) == ("", "")


def test_pairing_again_keeps_the_sync_identity_and_lifts_a_revocation():
    old, _ = mp.issue_device("device-0001", "Pixel", NOW)
    old["last_pull_at"] = "2026-10-07T09:00:00Z"
    old = mp.revoke(old)

    record, token = mp.issue_device("device-0001", "Pixel neu", "2026-10-09T08:00:00Z", existing=old)

    assert record["created_at"] == NOW and record["last_pull_at"] == "2026-10-07T09:00:00Z"
    assert record["revoked"] is False and record["name"] == "Pixel neu"
    assert mp.authenticate([record], token, "2026-10-09T08:00:00Z").ok


def test_a_valid_token_authenticates_and_an_unknown_one_does_not():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)

    outcome = mp.authenticate([record], token, NOW)
    assert outcome.ok and outcome.record["id"] == "device-0001" and not outcome.via_previous
    assert mp.authenticate([record], token + "x", NOW).status == "unauthorized"
    assert mp.authenticate([], token, NOW).status == "unauthorized"


@pytest.mark.parametrize("junk", [None, 5, "", b"abc", "x" * 5000, ["a"], "\ud800"])
def test_a_junk_token_is_unauthorized_and_never_raises(junk):
    record, _ = mp.issue_device("device-0001", "Pixel", NOW)
    assert mp.authenticate([record], junk, NOW).status == "unauthorized"


def test_the_token_expires_exactly_at_expires_at():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    before = mp.shift(record["expires_at"], -datetime.timedelta(seconds=1))

    assert mp.authenticate([record], token, before).ok
    assert mp.authenticate([record], token, record["expires_at"]).status == "expired"
    assert mp.authenticate([record], token, record["expires_at"]).record["id"] == "device-0001"


def test_a_revoked_device_is_reported_as_revoked_not_as_unknown():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    assert mp.authenticate([mp.revoke(record)], token, NOW).status == "revoked"


def test_revoke_also_cuts_the_grace_of_the_previous_token():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    renewed, _ = mp.renew(record, NOW)
    revoked = mp.revoke(renewed)

    assert mp.authenticate([revoked], token, NOW).status == "unauthorized"


def test_renew_issues_a_new_token_and_extends_the_expiry():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    later = "2026-10-20T08:00:00Z"

    renewed, new_token = mp.renew(record, later)

    assert new_token != token and renewed["token_hash"] == mp.hash_token(new_token)
    assert renewed["expires_at"] == "2026-11-19T08:00:00Z" and renewed["last_seen"] == later
    assert mp.authenticate([renewed], new_token, later).ok
    assert record["token_hash"] == mp.hash_token(token)                    # das Original bleibt unverändert


def test_the_previous_token_works_for_hours_not_just_ten_minutes():
    # Die Antwort mit T2 geht verloren; der nächste Abgleich kommt erst Stunden später (#253).
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    renewed, _ = mp.renew(record, NOW)

    outcome = mp.authenticate([renewed], token, "2026-10-08T23:59:00Z")
    next_day = mp.authenticate([renewed], token, "2026-10-09T12:00:00Z")

    assert outcome.ok and outcome.via_previous and next_day.ok


def test_the_previous_token_ends_after_the_grace_of_seven_days():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    renewed, _ = mp.renew(record, NOW)

    assert renewed["previous_valid_until"] == "2026-10-15T12:00:00Z"
    assert mp.authenticate([renewed], token, "2026-10-15T12:00:00Z").ok
    assert mp.authenticate([renewed], token, "2026-10-15T12:00:01Z").status == "unauthorized"


def test_renewing_via_the_previous_token_does_not_extend_its_deadline():
    record, t1 = mp.issue_device("device-0001", "Pixel", NOW)
    second, _t2 = mp.renew(record, NOW)
    outcome = mp.authenticate([second], t1, "2026-10-14T12:00:00Z")

    third, _t3 = mp.renew(outcome.record, "2026-10-14T12:00:00Z", keep_previous=outcome.via_previous)

    assert third["previous_valid_until"] == "2026-10-15T12:00:00Z"          # die erste Frist, nicht +7 Tage
    assert mp.authenticate([third], t1, "2026-10-15T12:00:01Z").status == "unauthorized"


def test_a_stored_ten_minute_grace_of_an_older_record_is_still_honoured():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    renewed, _ = mp.renew(record, NOW)
    renewed["previous_valid_until"] = "2026-10-08T12:10:00Z"                # Datei von vor #253

    assert mp.authenticate([renewed], token, "2026-10-08T12:10:00Z").ok
    assert mp.authenticate([renewed], token, "2026-10-08T12:10:01Z").status == "unauthorized"


@pytest.mark.parametrize("now", ["", "gestern", "2026-10-08 12:00:00", "2026-10-08T12:00:00"])
def test_authenticate_refuses_everything_without_a_valid_clock_reading(now):
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    renewed, _ = mp.renew(record, NOW)

    assert mp.authenticate([renewed], token, now).status == "unauthorized"
    assert mp.authenticate([record], token, now).status == "unauthorized"


def test_an_overlong_token_is_refused_before_it_is_hashed(monkeypatch):
    record, _ = mp.issue_device("device-0001", "Pixel", NOW)
    hashed = []
    monkeypatch.setattr(mp, "hash_token", lambda t: hashed.append(t) or "0" * 64)

    assert mp.authenticate([record], "a" * 513, NOW).status == "unauthorized"
    assert hashed == []
    mp.authenticate([record], "a" * 512, NOW)
    assert len(hashed) == 1


def test_a_lost_answer_twice_does_not_lock_the_phone_out():
    # T1 -> Antwort mit T2 geht verloren -> Handy sendet weiter mit T1 -> Antwort mit T3 geht verloren
    record, t1 = mp.issue_device("device-0001", "Pixel", NOW)
    second, _t2 = mp.renew(record, NOW)
    outcome = mp.authenticate([second], t1, "2026-10-08T12:05:00Z")
    assert outcome.ok and outcome.via_previous

    third, t3 = mp.renew(outcome.record, "2026-10-08T12:05:00Z", keep_previous=outcome.via_previous)

    assert mp.authenticate([third], t1, "2026-10-08T12:06:00Z").ok         # T1 gilt noch
    assert mp.authenticate([third], t3, "2026-10-08T12:06:00Z").ok


def test_renewing_with_the_current_token_replaces_the_previous_one():
    record, t1 = mp.issue_device("device-0001", "Pixel", NOW)
    second, t2 = mp.renew(record, NOW)
    third, _t3 = mp.renew(second, "2026-10-08T12:01:00Z")                  # normal: keep_previous=False

    assert mp.authenticate([third], t2, "2026-10-08T12:02:00Z").via_previous
    assert mp.authenticate([third], t1, "2026-10-08T12:02:00Z").status == "unauthorized"


def test_the_right_device_is_found_among_several():
    a, ta = mp.issue_device("device-aaaa", "A", NOW)
    b, tb = mp.issue_device("device-bbbb", "B", NOW)

    assert mp.authenticate([a, b], tb, NOW).record["id"] == "device-bbbb"
    assert mp.authenticate([a, b], ta, NOW).record["id"] == "device-aaaa"


def test_every_pairing_counts_up_and_renewal_and_revocation_keep_the_count():
    first, _ = mp.issue_device("device-0001", "Pixel", NOW)
    assert first["pair_count"] == 1

    renewed, _ = mp.renew(first, NOW)
    assert renewed["pair_count"] == 1                          # ein Abgleich ist kein Koppeln
    assert mp.revoke(renewed)["pair_count"] == 1

    again, _ = mp.issue_device("device-0001", "Pixel", NOW, existing=mp.renew(renewed, NOW)[0])
    assert again["pair_count"] == 2                            # auch in derselben Sekunde
    assert mp.issue_device("device-0001", "Pixel", NOW, existing=again)[0]["pair_count"] == 3


def test_a_record_from_before_the_counter_counts_from_zero():
    legacy, _ = mp.issue_device("device-0001", "Pixel", NOW)
    del legacy["pair_count"]

    assert mp.issue_device("device-0001", "Pixel", NOW, existing=legacy)[0]["pair_count"] == 1
    assert mp.issue_device("device-0001", "Pixel", NOW, existing={**legacy, "pair_count": "x"}
                           )[0]["pair_count"] == 1







def test_devices_start_with_sequence_zero_and_with_seq_keeps_everything_else():
    record, _ = mp.issue_device("phone-0001", "Pixel", NOW)
    assert record["last_seq"] == 0
    updated = mp.with_seq(record, 5)
    assert updated["last_seq"] == 5 and {**updated, "last_seq": 0} == record
    renewed, _ = mp.renew(updated, NOW)
    assert renewed["last_seq"] == 5                               # Erneuern ändert den Zähler nicht


def test_pairing_again_resets_the_sequence():
    first, _ = mp.issue_device("phone-0001", "Pixel", NOW)
    again, _ = mp.issue_device("phone-0001", "Pixel", NOW, mp.with_seq(first, 9))
    assert again["last_seq"] == 0


def test_revoke_by_device_marks_who_and_when_and_cuts_the_grace():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)
    renewed, _ = mp.renew(record, NOW, keep_previous=False)

    done = mp.revoke_by_device(renewed, "2026-10-09T08:00:00Z")

    assert done["revoked"] is True and done["previous_token_hash"] == ""
    assert (done["revoked_by"], done["revoked_at"]) == ("device", "2026-10-09T08:00:00Z")
    assert mp.authenticate([done], token, NOW).status in ("revoked", "unauthorized")


def test_pairing_again_after_a_device_unpair_drops_the_marker():
    old, _ = mp.issue_device("device-0001", "Pixel", NOW)
    old = mp.revoke_by_device(old, NOW)

    record, _token = mp.issue_device("device-0001", "Pixel", NOW, existing=old)

    assert record["revoked"] is False
    assert "revoked_by" not in record and "revoked_at" not in record


# --- Box nach dem Widerruf am Desktop (#611) ------------------------------------------------------

def test_a_desktop_revoke_can_keep_the_relay_box_until_a_moment():
    record, token = mp.issue_device("device-0001", "Pixel", NOW)

    done = mp.revoke(record, box_grace_until="2026-10-22T12:00:00Z")

    assert done["revoked"] is True and done["box_grace_until"] == "2026-10-22T12:00:00Z"
    assert mp.authenticate([done], token, NOW).status == "revoked"
    assert mp.box_grace_active(done, "2026-10-22T11:59:59Z") is True
    assert mp.box_grace_active(done, "2026-10-22T12:00:00Z") is False


def test_a_revoke_without_grace_drops_an_earlier_one():
    record, _ = mp.issue_device("device-0001", "Pixel", NOW)
    kept = mp.revoke(record, box_grace_until="2026-10-22T12:00:00Z")

    assert "box_grace_until" not in mp.revoke(kept)                    # „Handy verloren“ danach
    assert "box_grace_until" not in mp.revoke_by_device(kept, NOW)
    assert "box_grace_until" not in mp.issue_device("device-0001", "Pixel", NOW, kept)[0]


@pytest.mark.parametrize("value", [None, "", "morgen", 5, "2026-10-22", "2026-10-22T12:00:00"])
def test_an_unreadable_grace_counts_as_none(value):
    assert mp.box_grace_active({"box_grace_until": value}, NOW) is False
    assert mp.box_grace_active({}, NOW) is False


def test_a_grace_beyond_its_length_counts_as_none():
    """Eine Uhr, die beim Widerruf weit vorging, hält die Box nicht unbegrenzt (#611, Review)."""
    assert mp.box_grace_active({"box_grace_until": mp.shift(NOW, mp.BOX_GRACE)}, NOW) is True
    assert mp.box_grace_active({"box_grace_until": mp.shift(NOW, mp.BOX_GRACE + datetime.timedelta(seconds=1))},
                               NOW) is False
    assert mp.box_grace_active({"box_grace_until": "9999-12-31T23:59:59Z"}, NOW) is False


def test_the_grace_is_as_long_as_the_idle_time_of_a_box():
    from src import box_relay
    assert mp.BOX_GRACE == datetime.timedelta(days=box_relay.BOX_IDLE_DAYS)
