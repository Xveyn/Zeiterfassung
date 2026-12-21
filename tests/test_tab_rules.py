"""Tests für tab_rules.py (#132, PR 2): Prüfung und Umrechnung je Tab —
der aufgeteilte Inhalt des früheren `save_settings`."""

import pytest

from src.dialogs.settings_dialog import tab_rules as tr
from src.holidays_de import STATES
from src.settings import WEEKDAY_KEYS
from src.send_reminder import SHIFT_LABELS
from src.updater import FREQUENCY_OPTIONS


def work_raw(**overrides):
    raw = {
        "workweek_only": False,
        "default_pause": "30",
        "pause_warning_enabled": True,
        "reservations_enabled": False,
        "hourly_rate": "15.5",
        "werkstudent_limit_enabled": False,
        "werkstudent_limit_start.year": "2026",
        "werkstudent_limit_start.month": "4",
        "werkstudent_limit_start.day": "1",
        "werkstudent_limit_end.year": "2026",
        "werkstudent_limit_end.month": "9",
        "werkstudent_limit_end.day": "30",
        "werkstudent_limit_max_hours": "20",
        "state": STATES[1][1],
        "show_weekend": True,
        "slot_order_mode": "Nach Uhrzeit",
    }
    for key in WEEKDAY_KEYS:
        raw[f"default_start_{key}"] = "08:00"
        raw[f"default_end_{key}"] = "16:00"
    raw["default_times_mode"] = "Tageweise"
    raw["default_start_all"] = "08:00"
    raw["default_end_all"] = "16:00"
    raw.update(overrides)
    return raw


OLD_WSL = {
    "werkstudent_limit_enabled": False,
    "werkstudent_limit_start": "2025-10-01",
    "werkstudent_limit_end": "2026-03-31",
    "werkstudent_limit_max_hours": 20.0,
}


def test_date_iso():
    assert tr.date_iso("1", "4", "2026") == "2026-04-01"
    assert tr.date_iso("31", "2", "2026") is None
    assert tr.date_iso("", "4", "2026") is None
    assert tr.date_iso("x", "4", "2026") is None


def test_validate_work_ok():
    assert tr.validate_work(work_raw()) is None


def test_validate_work_names_the_weekday():
    raw = work_raw(default_start_wed="17:00", default_end_wed="09:00")
    result = tr.validate_work(raw)
    assert result is not None
    title, msg = result
    assert title == "Standard-Arbeitszeit ungültig"
    assert msg.startswith("Mi: ")


def test_validate_work_checks_period_only_when_enabled():
    backwards = {"werkstudent_limit_end.year": "2025"}
    assert tr.validate_work(work_raw(**backwards)) is None
    result = tr.validate_work(work_raw(werkstudent_limit_enabled=True, **backwards))
    assert result is not None
    title, _ = result
    assert title == "Werkstudenten-Limit-Zeitraum ungültig"


def test_validate_work_rejects_unparseable_date_when_enabled():
    raw = work_raw(werkstudent_limit_enabled=True,
                   **{"werkstudent_limit_start.day": ""})
    result = tr.validate_work(raw)
    assert result is not None
    title, _ = result
    assert title == "Werkstudenten-Limit-Zeitraum ungültig"


def test_work_updates_converts_types():
    upd = tr.work_updates(work_raw(), OLD_WSL)
    assert upd["default_pause"] == 30
    assert upd["hourly_rate"] == 15.5
    assert upd["werkstudent_limit_start"] == "2026-04-01"
    assert upd["werkstudent_limit_end"] == "2026-09-30"
    assert upd["werkstudent_limit_max_hours"] == 20.0
    assert upd["default_start_sat"] == "08:00"
    assert upd["pause_warning_enabled"] is True
    assert upd["workweek_only"] is False


def test_work_updates_falls_back_on_bad_numbers():
    # Wie das frühere save_settings: Stundenlohn tolerant auf 0.0,
    # Wochenlimit auf den bisherigen Wert.
    upd = tr.work_updates(
        work_raw(hourly_rate="abc", werkstudent_limit_max_hours="20,5"), OLD_WSL)
    assert upd["hourly_rate"] == 0.0
    assert upd["werkstudent_limit_max_hours"] == 20.0


def test_work_updates_keeps_old_date_when_unparseable():
    upd = tr.work_updates(
        work_raw(**{"werkstudent_limit_end.day": "x"}), OLD_WSL)
    assert upd["werkstudent_limit_end"] == "2026-03-31"


def test_work_updates_carries_state_and_weekend():
    upd = tr.work_updates(work_raw(), OLD_WSL)
    assert upd["state"] == STATES[1][0]
    assert upd["show_weekend"] is True


def test_work_updates_maps_the_slot_order_label_to_its_code():
    for label, code in (("Nach Uhrzeit", "chrono"), ("Nach Kategorie", "category"),
                        ("Eigene Reihenfolge", "custom")):
        assert tr.work_updates(work_raw(slot_order_mode=label), OLD_WSL)["slot_order_mode"] == code


def test_wsl_snapshot_from_settings_and_updates_agree():
    upd = tr.work_updates(work_raw(), OLD_WSL)
    assert tr.wsl_snapshot(upd) == {
        "enabled": False, "start": "2026-04-01", "end": "2026-09-30",
        "max_hours": 20.0}
    assert tr.wsl_snapshot(OLD_WSL)["start"] == "2025-10-01"


def app_raw(**overrides):
    raw = {
        "autostart": False,
        "always_on_top": False, "minimize_to_tray": True, "ui_scale": 125,
        "auto_scale_restart": False,
    }
    raw.update(overrides)
    return raw


def reminders_raw(**overrides):
    raw = {
        "reminders_enabled": True, "reminder_minutes_before": "15",
        "send_reminder_enabled": True, "send_reminder_day": "28",
        "send_reminder_time": "09:00",
        "send_reminder_weekend_shift": SHIFT_LABELS["backward"],
        "send_reminder_shift_holidays": False,
        "send_reminder_reservations_enabled": True,
        "send_reminder_default_minutes": "30",
        "mobile_push_enabled": True, "mobile_push_reservation": True,
        "mobile_push_send": False, "mobile_push_suppress_toast": False,
    }
    raw.update(overrides)
    return raw


def test_slider_percent_snaps_to_five():
    assert tr.slider_percent(101.3) == 100
    assert tr.slider_percent(103.0) == 105
    assert tr.slider_percent(200.0) == 200


def test_validate_reminders():
    assert tr.validate_reminders(reminders_raw()) is None
    for bad in ("abc", "-5", "121", "7.5", ""):
        result = tr.validate_reminders(reminders_raw(reminder_minutes_before=bad))
        assert result is not None
        title, _ = result
        assert title == "Erinnerungszeit ungültig"


def test_app_updates_converts():
    upd = tr.app_updates(app_raw())
    assert upd["ui_scale"] == 1.25
    assert upd["autostart"] is False


def test_reminders_updates_converts():
    upd = tr.reminders_updates(reminders_raw())
    assert set(upd) == set(tr.REMINDER_KEYS)
    assert upd["reminder_minutes_before"] == 15
    assert upd["send_reminder_day"] == 28
    assert upd["send_reminder_weekend_shift"] == "backward"
    assert upd["send_reminder_default_minutes"] == 30


def test_reminders_updates_carry_the_phone_keys():
    upd = tr.reminders_updates(reminders_raw())
    assert upd["mobile_push_enabled"] is True
    assert upd["mobile_push_reservation"] is True
    assert upd["mobile_push_send"] is False
    assert upd["mobile_push_suppress_toast"] is False


def test_reminders_updates_keeps_values_of_disabled_options():
    # Ausgegraut heißt nicht gelöscht: schaltet man die Erinnerung ab, bleiben
    # Minuten und Tag gespeichert und sind beim Wiedereinschalten da.
    upd = tr.reminders_updates(reminders_raw(
        reminders_enabled=False, send_reminder_enabled=False))
    assert upd["reminders_enabled"] is False
    assert upd["reminder_minutes_before"] == 15
    assert upd["send_reminder_day"] == 28


def test_shift_moves():
    assert tr.shift_moves(SHIFT_LABELS["none"]) is False
    assert tr.shift_moves(SHIFT_LABELS["backward"]) is True
    assert tr.shift_moves(SHIFT_LABELS["forward"]) is True


def test_app_updates_clamps_scale():
    assert tr.app_updates(app_raw(ui_scale=500))["ui_scale"] == 2.0


def sending_raw(**overrides):
    raw = {k: f"<{k}>" for k in tr.MAIL_KEYS}
    raw.update({"send_period_from_last_reminder": True,
                "send_period_anchor_monthly": False})
    raw.update(overrides)
    return raw


def test_sending_updates():
    upd = tr.sending_updates(sending_raw())
    assert set(upd) == set(tr.SENDING_KEYS)
    assert upd["mail_subject"] == "<mail_subject>"
    assert upd["send_period_from_last_reminder"] is True
    assert upd["send_period_anchor_monthly"] is False


def test_google_updates_sanitizes_device_name():
    upd = tr.google_updates({"device_name": "  Laptop\x07 ", "gcal_calendar": "x"})
    assert upd == {"device_name": "Laptop"}


def test_calendar_update():
    cal_map = {"Arbeit": "abc@group", "Privat": "primary"}
    assert tr.calendar_update(cal_map, "Arbeit", "primary", True) == "abc@group"
    assert tr.calendar_update(cal_map, "Privat", "primary", True) is None
    # Liste noch nicht geladen: nie vorschnell "primary" festschreiben.
    assert tr.calendar_update({}, "primary", "abc@group", True) is None
    assert tr.calendar_update(cal_map, "Arbeit", "primary", False) is None


def test_update_tab_updates():
    raw = {"update_check_frequency": FREQUENCY_OPTIONS[1][1],
           "prerelease_updates_enabled": True}
    assert tr.update_tab_updates(raw) == {
        "update_check_frequency": FREQUENCY_OPTIONS[1][0],
        "prerelease_updates_enabled": True}
    raw["auto_update_enabled"] = False
    assert tr.update_tab_updates(raw)["auto_update_enabled"] is False


# Die Schlüssel, die das frühere dialog.save_settings geschrieben hat —
# wörtlich aus dessen `updates`-Dict (plus die Wochentage und die beiden
# Sonderfälle auto_update_enabled und gcal_calendar_id). Speichern je Tab
# darf keinen davon verlieren und keinen dazuerfinden.
def test_work_updates_writes_reservations_enabled():
    assert tr.work_updates(work_raw(reservations_enabled=True), OLD_WSL)[
        "reservations_enabled"] is True
    assert tr.work_updates(work_raw(reservations_enabled=False), OLD_WSL)[
        "reservations_enabled"] is False


def test_validate_work_general_checks_the_single_pair():
    raw = work_raw(default_times_mode="Allgemein",
                   default_start_all="17:00", default_end_all="09:00")
    result = tr.validate_work(raw)
    assert result is not None
    assert result[0] == "Standard-Arbeitszeit ungültig"
    assert "Endzeit" in result[1]


def test_validate_work_general_ignores_stale_day_values():
    # Im Modus Allgemein zählt nur das Paar, nicht das ausgeblendete Raster.
    raw = work_raw(default_times_mode="Allgemein",
                   default_start_wed="17:00", default_end_wed="09:00")
    assert tr.validate_work(raw) is None


def test_validate_work_per_day_ignores_the_general_pair():
    raw = work_raw(default_start_all="17:00", default_end_all="09:00")
    assert tr.validate_work(raw) is None


def test_work_updates_general_spreads_one_pair_over_all_days():
    raw = work_raw(default_times_mode="Allgemein",
                   default_start_all="09:30", default_end_all="17:45",
                   default_start_wed="07:00")
    upd = tr.work_updates(raw, OLD_WSL)
    assert upd["default_times_mode"] == "general"
    for key in WEEKDAY_KEYS:
        assert upd[f"default_start_{key}"] == "09:30"
        assert upd[f"default_end_{key}"] == "17:45"


def test_work_updates_per_day_keeps_each_day():
    raw = work_raw(default_start_wed="07:00", default_end_fri="12:00")
    upd = tr.work_updates(raw, OLD_WSL)
    assert upd["default_times_mode"] == "per_day"
    assert upd["default_start_wed"] == "07:00"
    assert upd["default_end_fri"] == "12:00"
    assert upd["default_start_mon"] == "08:00"


_legacy_keys_base = {
    "autostart", "default_pause", "recipient", "name", "mail_subject",
    "mail_greeting", "mail_content", "mail_closing", "hourly_rate", "state",
    "show_weekend", "always_on_top", "minimize_to_tray", "reminders_enabled",
    "reminder_minutes_before", "send_reminder_enabled", "send_reminder_day",
    "send_reminder_time", "send_reminder_weekend_shift",
    "send_reminder_shift_holidays", "send_reminder_reservations_enabled",
    "send_reminder_default_minutes", "send_period_from_last_reminder",
    "send_period_anchor_monthly", "update_check_frequency",
    "prerelease_updates_enabled", "ui_scale", "werkstudent_limit_enabled",
    "werkstudent_limit_start", "werkstudent_limit_end",
    "werkstudent_limit_max_hours", "pause_warning_enabled", "workweek_only",
    "device_name", "auto_update_enabled", "reservations_enabled", "slot_order_mode",
    "mobile_push_enabled", "mobile_push_reservation", "mobile_push_send",
    "mobile_push_suppress_toast", "default_times_mode", "auto_scale_restart",
}
LEGACY_KEYS = (
    _legacy_keys_base |
    {f"default_start_{k}" for k in WEEKDAY_KEYS} |  # type: ignore[reportGeneralTypeIssues]
    {f"default_end_{k}" for k in WEEKDAY_KEYS}
)


def test_tabs_together_write_exactly_the_legacy_keys():
    written = [
        tr.work_updates(work_raw(), OLD_WSL),
        tr.reminders_updates(reminders_raw()),
        tr.sending_updates(sending_raw()),
        tr.google_updates({"device_name": "", "gcal_calendar": ""}),
        tr.app_updates(app_raw()),
        tr.update_tab_updates({"update_check_frequency": FREQUENCY_OPTIONS[0][1],
                               "prerelease_updates_enabled": False,
                               "auto_update_enabled": True}),
    ]
    keys = [k for upd in written for k in upd]
    assert len(keys) == len(set(keys)), "ein Schlüssel in zwei Tabs"
    assert set(keys) == LEGACY_KEYS


# --- API-Tab (#92, PR 3) ----------------------------------------------------------

from src import single_instance  # noqa: E402
from src.api_service import (  # noqa: E402
    DEFAULT_PORT, REASON_INVALID_PORT, REASON_PORT_IN_USE, REASON_START_FAILED,
    REASON_TOKEN_UNAVAILABLE, STATE_ERROR, STATE_OFF, STATE_RUNNING, STATE_STARTING,
    ApiStatus,
)


def api_raw(**overrides):
    raw = {"api_enabled": True, "api_port": "17653"}
    raw.update(overrides)
    return raw


@pytest.mark.parametrize("port", ["17653", " 8080 ", "1024", "65535"])
def test_validate_api_accepts_valid_ports(port):
    assert tr.validate_api(api_raw(api_port=port)) is None


@pytest.mark.parametrize("port", ["", "abc", "0", "80", "1023", "65536", "70000",
                                  "17653.5", "-5", "٨٠٨٠", "9" * 5000, "0x50", " "])
def test_validate_api_rejects_everything_else(port):
    result = tr.validate_api(api_raw(api_port=port))

    assert result is not None
    title, message = result
    assert title and "1024" in message and "65535" in message


def test_validate_api_checks_the_port_even_when_the_api_is_off():
    # Ein kaputter Port im Feld soll nicht erst beim späteren Einschalten auffallen.
    assert tr.validate_api(api_raw(api_enabled=False, api_port="abc")) is not None


def test_api_updates_converts_the_form_state():
    assert tr.api_updates(api_raw(api_port=" 8080 ")) == {
        "api_enabled": True, "api_port": 8080}
    assert tr.api_updates(api_raw(api_enabled=False)) == {
        "api_enabled": False, "api_port": 17653}


def test_api_updates_falls_back_to_the_default_port_like_the_other_tabs():
    assert tr.api_updates(api_raw(api_port="abc"))["api_port"] == DEFAULT_PORT


def test_api_tab_keys_do_not_collide_with_the_other_tabs():
    assert set(tr.api_updates(api_raw())) & LEGACY_KEYS == set()


@pytest.mark.parametrize("port,expected_fragment", [
    ("20000", "Mehrfachstart"), ("31999", "Mehrfachstart"), ("25000", "Mehrfachstart"),
    ("32768", "32768"), ("60000", "32768"), ("65535", "32768"),
])
def test_port_hint_warns_for_the_busy_ranges(port, expected_fragment):
    assert expected_fragment in tr.port_hint(port)


@pytest.mark.parametrize("port", ["17653", "1024", "19999", "32000", "32767", "abc", "", "0"])
def test_port_hint_is_empty_everywhere_else(port):
    assert tr.port_hint(port) == ""


def test_port_hint_range_matches_the_single_instance_range():
    # Der Hinweis nennt den Bereich des Mehrfachstart-Schutzes; ändert sich der,
    # muss der Hinweis mit.
    assert tr._SINGLE_INSTANCE_FROM == single_instance._PORT_BASE
    assert tr._SINGLE_INSTANCE_TO == single_instance._PORT_BASE + single_instance._PORT_SPAN - 1


def test_status_view_for_every_state():
    assert tr.status_view(ApiStatus(STATE_OFF)) == ("Aus.", "muted")
    assert tr.status_view(ApiStatus(STATE_STARTING, 17653)) == ("Startet …", "muted")
    assert tr.status_view(ApiStatus(STATE_RUNNING, 17653)) == (
        "Läuft auf 127.0.0.1:17653", "ok")


@pytest.mark.parametrize("reason", [REASON_INVALID_PORT, REASON_PORT_IN_USE,
                                    REASON_TOKEN_UNAVAILABLE, REASON_START_FAILED,
                                    "etwas-neues"])
def test_status_view_error_reasons_are_distinct_and_never_empty(reason):
    text, kind = tr.status_view(ApiStatus(STATE_ERROR, 17653, reason))
    assert kind == "error" and text.strip()


def test_status_view_port_in_use_names_the_port():
    text, _ = tr.status_view(ApiStatus(STATE_ERROR, 8080, REASON_PORT_IN_USE))
    assert "8080" in text


def test_status_view_reasons_have_different_texts():
    texts = {tr.status_view(ApiStatus(STATE_ERROR, 8080, r))[0]
             for r in (REASON_INVALID_PORT, REASON_PORT_IN_USE,
                       REASON_TOKEN_UNAVAILABLE, REASON_START_FAILED)}
    assert len(texts) == 4


def test_curl_example_uses_the_port_and_never_a_real_token():
    assert tr.curl_example("8080") == (
        'curl -H "Authorization: Bearer <Token>" http://127.0.0.1:8080/v1/status')
    assert "17653" in tr.curl_example("abc")          # Fallback auf den Standard


# --- API-Tab: Knopfzustände und Token-Zeile (Review-Fixes) -------------------------

@pytest.mark.parametrize("api_on", [True, False])
@pytest.mark.parametrize("token_known", [True, False])
@pytest.mark.parametrize("busy", [True, False])
def test_token_buttons_need_the_api_on_and_no_rotation_copy_also_a_token(api_on, token_known, busy):
    """„Neu erzeugen“ ist der Ausweg, wenn die Datei fehlt (#607): ohne lesbares Token lehnt
    die laufende API jede Anfrage ab."""
    buttons = tr.token_buttons(api_on=api_on, token_known=token_known, busy=busy)
    assert buttons.copy is (api_on and token_known and not busy)
    assert buttons.rotate is (api_on and not busy)


def test_token_label_shows_the_mask_or_the_hint_without_a_notice():
    assert tr.token_label_view(token_known=True, notice=None) == (tr.TOKEN_MASK, "muted")
    assert tr.token_label_view(token_known=False, notice=None) == (tr.TOKEN_MISSING, "muted")
    assert tr.token_label_view(token_known=True, notice="") == (tr.TOKEN_MASK, "muted")


@pytest.mark.parametrize("token_known", [True, False])
def test_a_notice_wins_over_the_mask_so_a_late_reread_cannot_overwrite_it(token_known):
    # Das Nachlesen des Tokens nach „Neu erzeugen“ kommt Millisekunden NACH der
    # Erfolgsmeldung zurück und rendert die Zeile neu — die Meldung muss gewinnen.
    assert tr.token_label_view(token_known=token_known, notice="Token erneuert.") == (
        "Token erneuert.", "ok")


def test_the_mask_never_contains_a_token_like_string():
    assert set(tr.TOKEN_MASK) == {"•"}


def test_leading_zeros_are_accepted_as_the_plain_number():
    # Entscheidung: „08080“ ist 8080 (harmlos, eindeutig) — weder Fehler noch Sonderfall.
    assert tr.validate_api(api_raw(api_port="08080")) is None
    assert tr.api_updates(api_raw(api_port="08080"))["api_port"] == 8080


def test_the_missing_token_text_does_not_promise_a_first_time_creation():
    # Die Maske steht auch, wenn die API läuft und die Datei extern gelöscht wurde.
    assert "ersten" not in tr.TOKEN_MISSING
    assert "lesbar" in tr.TOKEN_MISSING and "Einschalten" in tr.TOKEN_MISSING
    assert "Neu erzeugen" in tr.TOKEN_MISSING


# --- Mobil-Tab (#221, PR 5) -----------------------------------------------------------------

from src.mobile_service import (  # noqa: E402
    REASON_ADDRESS_GONE, REASON_INVALID_PORT, REASON_NO_ADDRESS, REASON_PORT_IN_USE,
    REASON_START_FAILED, MobileStatus,
)
from src.mobile_service import STATE_ERROR as M_ERROR  # noqa: E402
from src.mobile_service import STATE_OFF as M_OFF  # noqa: E402
from src.mobile_service import STATE_RUNNING as M_RUNNING  # noqa: E402
from src.mobile_service import STATE_STARTING as M_STARTING  # noqa: E402


def mobile_raw(**overrides):
    raw = {"mobile_enabled": True, "mobile_port": "17654", "mobile_address": tr.AUTO_ADDRESS,
           "mobile_window_max_days": "365 Tage"}
    raw.update(overrides)
    return raw


def test_address_options_start_with_automatic_and_keep_the_order():
    assert tr.address_options(["192.168.1.20", "10.0.0.5"]) == [
        tr.AUTO_ADDRESS, "192.168.1.20", "10.0.0.5"]
    assert tr.address_options([]) == [tr.AUTO_ADDRESS]


def test_address_choice_round_trips():
    assert tr.address_from_choice(tr.AUTO_ADDRESS) == ""
    assert tr.address_from_choice("192.168.1.20") == "192.168.1.20"
    assert tr.address_to_choice("") == tr.AUTO_ADDRESS
    assert tr.address_to_choice("192.168.1.20") == "192.168.1.20"
    # Müll fällt auf „Automatisch“ zurück (#260); eine gültige, vielleicht verschwundene Adresse nicht.
    for junk in ("123", "٣.٣.٣.٣", "evil.example", "8.8.8.8", " "):
        assert tr.address_to_choice(junk) == tr.AUTO_ADDRESS, junk


def test_valid_mobile_input_passes_and_converts():
    assert tr.validate_mobile(mobile_raw()) is None
    assert tr.mobile_updates(mobile_raw()) == {
        "mobile_enabled": True, "mobile_port": 17654, "mobile_address": "",
        "mobile_window_max_days": 365}
    assert tr.mobile_updates(mobile_raw(mobile_address="10.0.0.5", mobile_enabled=False,
                                        mobile_port=" 8080 ")) == {
        "mobile_enabled": False, "mobile_port": 8080, "mobile_address": "10.0.0.5",
        "mobile_window_max_days": 365}


def test_the_window_cap_choices_are_the_four_offered_values():
    assert tr.window_cap_options() == ["30 Tage", "90 Tage", "180 Tage", "365 Tage"]


@pytest.mark.parametrize("days,label", [(30, "30 Tage"), (365, "365 Tage"), (7, "365 Tage"),
                                        (None, "365 Tage"), ("x", "365 Tage"), (True, "365 Tage")])
def test_the_window_cap_shows_as_a_label_and_falls_back_to_the_maximum(days, label):
    assert tr.window_cap_to_choice(days) == label


@pytest.mark.parametrize("choice,days", [("30 Tage", 30), ("180 Tage", 180), ("365 Tage", 365),
                                         ("", 365), ("abc", 365), (None, 365), ("7 Tage", 365)])
def test_the_window_cap_choice_parses_tolerantly(choice, days):
    assert tr.window_cap_from_choice(choice) == days


def test_mobile_updates_carries_the_window_cap():
    assert tr.mobile_updates(mobile_raw(mobile_window_max_days="180 Tage"))["mobile_window_max_days"] == 180
    assert tr.mobile_updates(mobile_raw(mobile_window_max_days="kaputt"))["mobile_window_max_days"] == 365


@pytest.mark.parametrize("port", ["", "abc", "80", "70000", "17654.5", "٨٠٨٠", "9" * 5000])
def test_an_invalid_port_is_refused_even_when_off(port):
    result = tr.validate_mobile(mobile_raw(mobile_port=port, mobile_enabled=False))
    assert result is not None and "Port" in result[0]


@pytest.mark.parametrize("address", [
    " 192.168.1.20", "192.168.1.20:17654", "8.8.8.8", "127.0.0.1", "0.0.0.0", "::1", "fe80::1",
    "192.168.001.001", "１９２.１６８.１.２０", "localhost", "192.168.1.256",
])
def test_an_address_that_is_not_a_lan_address_is_refused(address):
    result = tr.validate_mobile(mobile_raw(mobile_address=address))
    assert result is not None and "Adresse" in result[0]


def test_mobile_updates_write_exactly_the_four_form_keys():
    assert set(tr.mobile_updates(mobile_raw())) == {
        "mobile_enabled", "mobile_port", "mobile_address", "mobile_window_max_days"}


@pytest.mark.parametrize("status,kind,fragment", [
    (MobileStatus(M_OFF), "muted", "Aus"),
    (MobileStatus(M_STARTING, None, 17654), "muted", "Startet"),
    (MobileStatus(M_RUNNING, "192.168.1.20", 17654), "ok", "192.168.1.20:17654"),
    (MobileStatus(M_ERROR, None, None, REASON_INVALID_PORT), "error", "Port"),
    (MobileStatus(M_ERROR, None, 17654, REASON_NO_ADDRESS), "error", "Netzwerk"),
    (MobileStatus(M_ERROR, "10.9.9.9", 17654, REASON_ADDRESS_GONE), "error", "10.9.9.9"),
    (MobileStatus(M_ERROR, "192.168.1.20", 17654, REASON_PORT_IN_USE), "error", "17654"),
    (MobileStatus(M_ERROR, "192.168.1.20", 17654, REASON_START_FAILED), "error", "Protokoll"),
])
def test_the_status_view(status, kind, fragment):
    text, got_kind = tr.mobile_status_view(status)
    assert got_kind == kind and fragment in text


def test_an_unknown_error_reason_still_gets_a_sentence():
    text, kind = tr.mobile_status_view(MobileStatus(M_ERROR, None, None, "ganz neu"))
    assert kind == "error" and "Protokoll" in text


def test_the_vanished_address_status_offers_the_choice():
    text, _kind = tr.mobile_status_view(
        MobileStatus(M_ERROR, "10.9.9.9", 17654, REASON_ADDRESS_GONE))
    assert "wählen" in text.lower()


NOW_ISO = "2026-10-08T12:00:00Z"


def device(**overrides):
    record = {"id": "phone-0001", "name": "Pixel von Sven", "revoked": False,
              "last_seen": "2026-10-07T09:15:00Z", "expires_at": "2026-11-06T09:15:00Z"}
    record.update(overrides)
    return record


def test_a_device_row_shows_name_last_seen_and_expiry_in_german_format():
    text = tr.device_row_text(device(), NOW_ISO)
    assert "Pixel von Sven" in text and "07.10.2026 09:15" in text and "06.11.2026" in text
    assert "widerrufen" not in text and "abgelaufen" not in text


def test_a_device_row_shows_its_times_in_local_time(monkeypatch):
    # #534: `last_seen`/`expires_at`/`revoked_at` stehen in UTC, die Zeile zeigt Ortszeit und lokales Datum.
    import datetime
    monkeypatch.setattr("src.time_utils.local_zone", lambda: datetime.timezone(datetime.timedelta(hours=1)))
    text = tr.device_row_text(device(last_seen="2026-11-25T17:45:00Z", expires_at="2026-12-25T23:30:00Z"),
                              "2026-11-25T18:00:00Z")
    assert "zuletzt 25.11.2026 18:45" in text and "gültig bis 26.12.2026" in text
    unpaired = tr.device_row_text(device(**{**UNPAIRED, "revoked_at": "2026-11-25T23:10:00Z"}), NOW_ISO)
    assert "vom Handy getrennt am 26.11.2026 00:10" in unpaired


def test_revoked_devices_are_not_listed():
    # Der Datensatz bleibt im Speicher (die Antwort an das Handy lautet `token_revoked`), die Liste
    # im Tab zeigt aber nur Geräte, die noch koppelbar sind.
    active, revoked = device(id="a"), device(id="b", revoked=True)

    assert tr.visible_devices([active, revoked]) == [active]
    assert tr.visible_devices([revoked]) == []
    assert tr.visible_devices([]) == []


def test_visible_devices_keeps_expired_and_malformed_records_and_the_order():
    expired = device(id="a", expires_at="2026-10-01T00:00:00Z")
    odd = {"id": "b"}                                       # ohne `revoked`
    assert tr.visible_devices([expired, odd]) == [expired, odd]


def test_an_expired_device_is_marked_from_the_second_it_expires():
    assert "abgelaufen" not in tr.device_row_text(device(expires_at="2026-10-08T12:00:01Z"), NOW_ISO)
    assert "abgelaufen" in tr.device_row_text(device(expires_at="2026-10-08T12:00:00Z"), NOW_ISO)


def test_a_device_row_survives_missing_fields():
    text = tr.device_row_text({"id": "x", "name": ""}, NOW_ISO)
    assert isinstance(text, str) and text


@pytest.mark.parametrize("seconds,expected", [
    (300, "5:00"), (299, "4:59"), (61, "1:01"), (60, "1:00"), (9, "0:09"), (0, "0:00"),
    (-5, "0:00"),
])
def test_the_countdown(seconds, expected):
    assert tr.format_countdown(seconds) == expected


def test_the_first_enable_notice_names_the_three_things_the_spec_demands():
    notice = tr.FIRST_ENABLE_NOTICE
    assert "Ende-zu-Ende verschlüsselt" in notice
    assert "vertrauenswürdig" in notice
    assert "Autostart" in notice


def test_the_first_enable_notice_does_not_claim_the_connection_is_unencrypted():
    """Seit #249 laufen Kopplung und Abgleich als AES-256-GCM-Umschläge; das Gerätetoken im Header ist
    ohne den Schlüssel wertlos. Der Hinweis darf das nicht mehr als Mitlesegefahr darstellen (#361)."""
    notice = tr.FIRST_ENABLE_NOTICE
    assert "unverschlüsselt" not in notice
    assert "mitlesen" not in notice


def dev(device_id, token_hash, name="P", revoked=False, previous="", count=1):
    # `pair_count` zählt das Koppeln (`issue_device`), nicht den Abgleich (`renew`):
    # nur daran erkennt `pair_changes` ein Ersetzen — Token-Hashes zu deuten täuscht,
    # sobald ein Handy gleich nach dem Koppeln synct.
    return {"id": device_id, "token_hash": token_hash, "name": name, "revoked": revoked,
            "previous_token_hash": previous, "pair_count": count}


def test_pair_changes_finds_a_new_device():
    changes = tr.pair_changes([dev("a", "h1")], [dev("a", "h1"), dev("b", "h2", "Neu")])
    assert [d["name"] for d in changes.added] == ["Neu"] and changes.replaced == []


def test_pair_changes_flags_a_replaced_live_device():
    changes = tr.pair_changes([dev("a", "h1", "Alt")], [dev("a", "h2", "Alt", count=2)])
    assert changes.added == [] and [d["name"] for d in changes.replaced] == ["Alt"]


def test_pair_changes_does_not_warn_when_the_replaced_device_was_revoked():
    changes = tr.pair_changes([dev("a", "h1", "Alt", revoked=True)],
                              [dev("a", "h2", "Alt", count=2)])
    assert changes.replaced == [] and [d["name"] for d in changes.added] == ["Alt"]


def test_pair_changes_ignores_an_unchanged_or_shrunk_list():
    assert tr.pair_changes([dev("a", "h1")], [dev("a", "h1")]).empty
    assert tr.pair_changes([dev("a", "h1")], []).empty


def test_a_normal_sync_renewal_is_not_a_replacement():
    # Jeder Abgleich erneuert das Token (neuer token_hash, gefülltes previous_token_hash).
    # Das darf der offene Koppel-Dialog nie als „Gerät ersetzt" melden.
    changes = tr.pair_changes([dev("a", "h1")], [dev("a", "h2", previous="h1")])
    assert changes.empty


def test_two_renewals_between_two_polls_are_still_not_a_replacement():
    changes = tr.pair_changes([dev("a", "h1")], [dev("a", "h3", previous="h2")])
    assert changes.empty


def test_a_replacement_is_found_even_when_the_new_phone_synced_within_the_same_poll():
    # Der Normalfall: die PWA synct „beim Start", also gleich nach dem Koppeln — das
    # previous_token_hash ist dann schon gefüllt (mit dem Token aus dem Koppeln).
    changes = tr.pair_changes([dev("a", "h1", "Alt")],
                              [dev("a", "h3", "Alt", previous="h2", count=2)])
    assert [d["name"] for d in changes.replaced] == ["Alt"]


def test_a_phone_that_pairs_and_syncs_right_away_is_just_added():
    changes = tr.pair_changes([dev("a", "h1")],
                              [dev("a", "h1"), dev("b", "h5", "Neu", previous="h4")])
    assert [d["name"] for d in changes.added] == ["Neu"] and changes.replaced == []


def test_records_without_a_counter_are_compared_as_zero():
    legacy = {"id": "a", "token_hash": "h1", "name": "Alt", "revoked": False}
    renewed = {**legacy, "token_hash": "h2", "previous_token_hash": "h1"}
    assert tr.pair_changes([legacy], [renewed]).empty
    assert [d["name"] for d in tr.pair_changes([legacy], [{**renewed, "pair_count": 1}]).replaced] == ["Alt"]


def test_junk_counters_do_not_crash_the_comparison():
    junk = {"id": "a", "token_hash": "h1", "name": "J", "revoked": False, "pair_count": "x"}
    assert isinstance(tr.pair_changes([junk], [dev("a", "h9", count=1)]).replaced, list)


@pytest.mark.parametrize("active,left,paired,state,text", [
    (True, 299, False, "counting", "Gültig noch 4:59"),
    (True, 1, False, "counting", "Gültig noch 0:01"),
    (True, 0, False, "counting", "Gültig noch 0:00"),      # aktiv, aber unter einer Sekunde
    (False, 0, False, "expired", "Der Code ist abgelaufen"),
    (False, 0, True, "paired", ""),                           # in der letzten Sekunde gekoppelt
    (True, 120, True, "paired", ""),
])
def test_the_pair_poll_view(active, left, paired, state, text):
    got_state, got_text = tr.pair_poll_view(active=active, seconds_left=left, paired=paired)
    assert got_state == state and text in got_text


def test_a_failed_pairing_is_not_shown_as_an_expired_code():
    # Der Code ist eingelöst (nicht mehr aktiv), das Gerät aber nicht gespeichert.
    state, text = tr.pair_poll_view(active=False, seconds_left=0, paired=False, failed=True)
    assert state == "failed" and "fehlgeschlagen" in text and "Neuer Code" in text


def test_a_pairing_that_did_succeed_wins_over_a_failure_flag():
    assert tr.pair_poll_view(active=False, seconds_left=0, paired=True, failed=True)[0] == "paired"


def test_only_a_counting_code_keeps_the_poll_running():
    assert tr.pair_poll_keeps_running("counting") is True
    assert tr.pair_poll_keeps_running("expired") is False
    assert tr.pair_poll_keeps_running("paired") is False
    assert tr.pair_poll_keeps_running("failed") is False


def test_revoke_outcome_reports_success_and_expected_write_errors():
    from src.mobile_store import MobileStoreReadOnly
    assert tr.revoke_outcome(lambda: 3) == {"ok": True, "result": 3}
    failed = tr.revoke_outcome(lambda: (_ for _ in ()).throw(OSError(28, "Platte voll")))
    assert failed["ok"] is False and isinstance(failed["error"], OSError)
    read_only = tr.revoke_outcome(lambda: (_ for _ in ()).throw(MobileStoreReadOnly("x")))
    assert read_only["ok"] is False and isinstance(read_only["error"], MobileStoreReadOnly)


def test_revoke_outcome_lets_a_programming_error_through():
    with pytest.raises(RuntimeError):
        tr.revoke_outcome(lambda: (_ for _ in ()).throw(RuntimeError("Bug")))


def test_the_revoke_error_text_names_the_consequence():
    text = tr.REVOKE_ERROR_TEXT
    assert "weiterhin" in text and "Datenordner" in text


def test_the_first_enable_notice_uses_real_line_breaks():
    assert "\n\n" in tr.FIRST_ENABLE_NOTICE
    assert "\\n" not in tr.FIRST_ENABLE_NOTICE


# --- Schlüsselspeicher (#249) -------------------------------------------------------------------

def test_the_key_store_summary_says_where_the_device_keys_live():
    from src.dialogs.settings_dialog.tab_rules import keystore_summary
    assert keystore_summary({}) == ""
    assert keystore_summary({"a": "keyring", "b": "keyring"}) == "Schlüsselspeicher: Schlüsselbund des Betriebssystems"
    file_text = keystore_summary({"a": "file"})
    assert "Datei" in file_text and "kein Schlüsselbund" in file_text and "nur für dein Benutzerkonto lesbar" in file_text
    mixed = keystore_summary({"a": "keyring", "b": "file"})
    assert "teils Schlüsselbund, teils Datei" in mixed
    assert len({keystore_summary({"a": "keyring"}), file_text, mixed}) == 3


def test_the_key_store_summary_ignores_unknown_locations():
    from src.dialogs.settings_dialog.tab_rules import keystore_summary
    assert keystore_summary({"a": "wolke"}) == ""


def test_paired_notice_for_a_new_device_is_a_plain_success():
    changes = tr.pair_changes([], [dev("b", "h2", "Pixel 8")])
    notice = tr.paired_notice(changes)
    assert notice.warn is False
    assert notice.title == "Handy gekoppelt"
    assert notice.text == "Mobiles Gerät „Pixel 8“ erfolgreich gekoppelt."


def test_paired_notice_lists_several_devices():
    changes = tr.pair_changes([], [dev("a", "h1", "A"), dev("b", "h2", "B")])
    assert "„A, B“" in tr.paired_notice(changes).text


def test_paired_notice_warns_when_a_live_device_was_replaced():
    changes = tr.pair_changes([dev("a", "h1", "Alt")], [dev("a", "h2", "Alt", count=2)])
    notice = tr.paired_notice(changes)
    assert notice.warn is True
    assert "erfolgreich gekoppelt" in notice.text
    assert "„Alt“" in notice.text and "widerrufe das Gerät" in notice.text


# --- Handy-Erinnerungen (#331) -----------------------------------------------------------------

def test_phone_hint_counts_the_coupled_phones():
    assert "Noch kein Handy gekoppelt" in tr.phone_hint(0)
    assert tr.phone_hint(1).startswith("1 Handy gekoppelt.")
    assert tr.phone_hint(3).startswith("3 Handys gekoppelt.")


def test_phone_hint_always_says_where_the_permission_is_given():
    for count in (0, 1, 2):
        assert "Handy-App" in tr.phone_hint(count)


def test_phone_hint_points_to_the_notifications_page_of_the_web_app():
    assert "(Einstellungen → Benachrichtigungen)" in tr.phone_hint(1)
    assert "Verbindung" not in tr.phone_hint(1)


# --- Testbenachrichtigung (#340) -----------------------------------------------------------------

@pytest.mark.parametrize("kind", ["ok", "no_secret", "no_subscription", "gone", "too_soon", "rate_limited",
                                  "unknown_route", "offline", "push_failed", "unauthorized", "server"])
def test_every_outcome_of_the_test_has_a_text(kind):
    text = tr.test_push_text(kind)
    assert len(text) > 15 and "Q" * 10 not in text


def test_the_known_texts_are_the_agreed_ones():
    assert tr.test_push_text("ok") == "Testbenachrichtigung gesendet. Sie sollte in wenigen Sekunden erscheinen."
    assert tr.test_push_text("no_secret") == (
        "Das Handy hat Benachrichtigungen noch nicht eingeschaltet oder noch nicht abgeglichen.")
    assert tr.test_push_text("too_soon") == "Bitte einen Moment warten und dann erneut versuchen."
    assert tr.test_push_text("etwas Neues") == tr.test_push_text("server")


def test_push_failed_names_what_went_wrong():
    base = "Der Push-Dienst hat die Nachricht nicht angenommen"
    assert tr.test_push_text("push_failed") == base + "."
    assert tr.test_push_text("push_failed:403") == base + " (Antwort 403)."
    assert tr.test_push_text("push_failed:network") == base + " (nicht erreichbar)."
    assert tr.test_push_text("push_failed:build") == base + " (Schlüssel des Relays unbrauchbar)."
    assert tr.test_push_text("push_failed:irgendwas") == base + "."
    assert tr.test_push_text("gone:403") == tr.test_push_text("server")


def test_the_test_outcome_never_raises():
    def boom():
        raise RuntimeError("kaputt")
    assert tr.test_push_outcome(boom) == "server"
    assert tr.test_push_outcome(lambda: "gone") == "gone"


# --- Relay (#358, PR 3c) ---------------------------------------------------------------

RELAY_STATES = ("connecting", "connected", "backoff", "replaced", "stopped", "off")


def test_relay_state_text_covers_every_state():
    texts = [tr.relay_state_text(state) for state in RELAY_STATES]
    assert all(texts)
    assert len(set(texts)) == len(texts)
    assert tr.relay_state_text("irgendwas")           # unbekannt: Ersatztext, kein Fehler


def test_the_replaced_state_names_the_cause_and_both_ways_out():
    """Die Box verbindet nach `1000 replaced` nie von selbst neu (`relay_link`): der Text sagt, was los
    ist und was hilft."""
    text = tr.relay_state_text("replaced")
    assert "steht" in text
    assert "anderer Desktop" in text
    assert "neu gestartet" in text and "neu gekoppelt" in text
    assert "verbinden darf" not in text               # suggerierte ein Neuverbinden von selbst


def test_a_device_row_without_relay_state_is_unchanged():
    assert tr.device_row_text(device(), NOW_ISO) == tr.device_row_text(device(), NOW_ISO, None)
    assert "Relay" not in tr.device_row_text(device(), NOW_ISO)


def test_a_device_row_with_relay_state_appends_it_after_the_expiry():
    text = tr.device_row_text(device(), NOW_ISO, "connected")
    assert text.index("gültig bis") < text.index("Relay")
    assert text.endswith(tr.relay_state_text("connected"))


def test_only_the_device_with_a_box_carries_a_relay_suffix():
    states = {"a": "connected"}
    with_box = tr.device_row_text(device(id="a"), NOW_ISO, states.get("a"))
    without = tr.device_row_text(device(id="b"), NOW_ISO, states.get("b"))
    assert "Relay" in with_box and "Relay" not in without


@pytest.mark.parametrize("saved,has_relay,busy,expected", [
    (True, True, False, True),
    (False, True, False, False),
    (True, False, False, False),
    (True, True, True, False),
    (False, False, False, False),
    (False, True, True, False),
    (True, False, True, False),
    (False, False, True, False),
])
def test_relay_pair_enabled_truth_table(saved, has_relay, busy, expected):
    assert tr.relay_pair_enabled(
        saved_enabled=saved, has_relay=has_relay, busy=busy) is expected


def test_the_relay_pair_hint_warns_about_photographed_qr_and_names_the_limits():
    hint = tr.RELAY_PAIR_HINT
    assert "fotografiert" in hint and "Metadaten" in hint and "Inhalt" in hint
    assert "unverschlüsselt" not in hint


def test_the_refusal_text_names_all_three_causes():
    text = tr.RELAY_PAIR_REFUSED_TEXT
    assert "Handy-Erfassung ist aus" in text
    assert "Gerätedatei ist nicht schreibbar" in text
    assert "frühere Kopplung wird noch abgeschlossen" in text


def test_the_error_text_is_not_the_refusal_text():
    """Eine Ausnahme beim Öffnen hat keine der drei Ursachen der Ablehnung."""
    assert tr.RELAY_PAIR_ERROR_TEXT != tr.RELAY_PAIR_REFUSED_TEXT
    assert "Protokoll" in tr.RELAY_PAIR_ERROR_TEXT


def test_relay_open_view_shows_a_new_code_and_closes_nothing():
    view = tr.relay_open_view(alive=True, code="NEW", failed=False, own_code="OLD")
    assert view.show and view.message is None and view.close_codes == ()


def test_relay_open_view_refusal_closes_the_dialogs_own_old_session():
    view = tr.relay_open_view(alive=True, code=None, failed=False, own_code="OLD")
    assert not view.show and view.message == tr.RELAY_PAIR_REFUSED_TEXT
    assert view.close_codes == ("OLD",)


def test_relay_open_view_refusal_without_an_own_session_closes_nothing():
    view = tr.relay_open_view(alive=True, code=None, failed=False, own_code=None)
    assert view.message == tr.RELAY_PAIR_REFUSED_TEXT and view.close_codes == ()


def test_relay_open_view_failure_shows_the_error_text_and_closes_the_own_session():
    view = tr.relay_open_view(alive=True, code=None, failed=True, own_code="OLD")
    assert not view.show and view.message == tr.RELAY_PAIR_ERROR_TEXT
    assert view.close_codes == ("OLD",)


def test_relay_open_view_after_the_dialog_closed_closes_the_late_session_only():
    late = tr.relay_open_view(alive=False, code="NEW", failed=False, own_code=None)
    assert not late.show and late.message is None and late.close_codes == ("NEW",)
    nothing = tr.relay_open_view(alive=False, code=None, failed=False, own_code=None)
    assert nothing.close_codes == ()


def test_the_relay_state_keys_match_the_link_and_service_constants():
    from src import relay_link, relay_service
    keys = {relay_link.STATE_CONNECTING, relay_link.STATE_CONNECTED, relay_link.STATE_BACKOFF,
            relay_link.STATE_REPLACED, relay_link.STATE_STOPPED, relay_service.STATE_OFF}
    assert keys == set(tr._RELAY_STATE_TEXTS)


def test_the_first_enable_notice_names_the_relay_and_what_it_cannot_see():
    notice = tr.FIRST_ENABLE_NOTICE
    assert "Relay" in notice and "nie den Inhalt" in notice


# --- Widerruf-Hinweis zur Box am Relay (#358) --------------------------------------------------------


def test_revoke_prompt_without_a_box_is_the_old_text():
    text = tr.revoke_prompt("Pixel", has_box=False)
    assert "„Pixel“ wird ausgesperrt" in text
    assert "Relay" not in text and "Box" not in text
    assert text.endswith("Fortfahren?")


def test_revoke_prompt_with_a_box_names_the_grace_and_the_lost_phone():
    """#611: ohne Häkchen bleibt die Box 14 Tage und das Handy meldet „widerrufen“, mit Häkchen geht sie
    sofort und das Handy meldet nur „Der Desktop hat nicht geantwortet“."""
    text = tr.revoke_prompt("iPad", has_box=True)
    assert "„iPad“ wird ausgesperrt" in text
    for fragment in ("in den nächsten 14 Tagen", "während die App hier läuft", "widerrufen ist",
                     "Box am Relay", "Häkchen", "sofort gelöscht", "14 Tagen ohne Nutzung",
                     "Der Desktop hat nicht geantwortet"):
        assert fragment in text, fragment
    assert text.endswith("Fortfahren?")


def test_revoke_all_prompt_counts_the_boxes():
    assert "Relay" not in tr.revoke_all_prompt(boxes=0)
    assert tr.revoke_all_prompt(boxes=0).endswith("Fortfahren?")
    one = tr.revoke_all_prompt(boxes=1)
    assert "Relay" in one and "widerrufen ist" in one and "Der Desktop hat nicht geantwortet" in one
    three = tr.revoke_all_prompt(boxes=3)
    assert "Relay" in three and "3" in three
    assert "14 Tagen ohne Nutzung" in one and "14 Tagen ohne Nutzung" in three
    assert three.endswith("Fortfahren?")


def test_the_revoke_prompts_never_contain_a_secret_shaped_string():
    import re
    shaped = re.compile(r"[A-Za-z0-9_-]{43}")
    for text in (tr.revoke_prompt("iPad", has_box=True), tr.revoke_prompt("x", has_box=False),
                 tr.revoke_all_prompt(boxes=2), tr.revoke_all_prompt(boxes=0)):
        assert shaped.search(text) is None


def test_revoke_all_prompt_uses_the_plural_for_several_boxes():
    several = tr.revoke_all_prompt(boxes=3)
    assert "Gleichen die Handys" in several and "melden sie" in several
    assert "bleiben ihre 3 Boxen" in several and "verfallen sie" in several
    assert "das Handy" not in several and "verfällt sie" not in several
    single = tr.revoke_all_prompt(boxes=1)
    assert "Gleicht das Handy" in single and "bleibt seine Box" in single and "verfällt sie" in single


def test_the_lost_phone_option_only_exists_with_a_box():
    """#611: das Häkchen „Handy verloren“ gibt es nur, wo eine Box steht; ohne macht es keinen Unterschied."""
    assert tr.revoke_lost_option(0) is None
    assert tr.revoke_lost_option(1) == "Handy verloren oder gestohlen: Box sofort löschen"
    assert tr.revoke_lost_option(3) == "Ein Handy ist verloren oder gestohlen: Boxen sofort löschen"


def test_the_relay_pair_dialog_tells_to_scan_inside_the_installed_web_app():
    text = tr.PAIR_INTRO_RELAY
    assert "installierten Web-App" in text
    assert "QR-Code scannen" in text
    assert "Kamera-App" in text and "nicht immer" in text     # die Kamera-App geht (iPhone geprüft), je nach iOS aber nicht immer
    assert "nicht mit der Kamera-App" not in text
    assert "Adresse" not in text                       # kein Abtippen im Relay-Weg


def test_the_lan_pair_dialog_keeps_its_intro():
    assert "Kamera-App" in tr.PAIR_INTRO_LAN and "Adresse" in tr.PAIR_INTRO_LAN


def test_the_first_enable_notice_says_the_relay_is_the_only_way_on_ios_and_names_the_ip():
    notice = tr.FIRST_ENABLE_NOTICE
    assert "einzige Weg" in notice
    assert "IP-Adressen" in notice
    assert "optional" not in notice


def test_api_route_summary_matches_the_readme():
    # Die Kurzfassung im API-Tab darf keine Route nennen, die die README nicht kennt.
    import re
    from pathlib import Path

    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(
        encoding="utf-8")
    for _methods, path, _what in tr.API_ROUTES:
        base = re.search(r"/v1/[a-z]+(?:/[a-z]+)?", path).group(0)
        assert base in readme, path


def test_api_route_summary_names_exactly_the_methods_of_each_route():
    # Die Methoden stehen in einer eigenen Spalte, damit alle Pfade untereinander stehen. Sie müssen
    # die echten sein: eine neue Methode (etwa PUT für Urlaub) fiele sonst nie auf.
    import re

    from src.api_routes import ROUTES

    for methods, path, what in tr.API_ROUTES:
        base = re.search(r"/v1/[a-z]+(?:/[a-z]+)?", path).group(0)
        actual = {r.method for r in ROUTES
                  if r.pattern.pattern == base or r.pattern.pattern.startswith(base + "/")}
        assert actual, path
        assert methods.split() == [m for m in ("GET", "POST", "PUT", "DELETE") if m in actual], path
        assert not path.startswith(("GET", "POST", "PUT", "DELETE")), path
        assert not re.search(r"\b(GET|POST|PUT|DELETE)\b", what), what


# --- Updates-Tab: letzte Prüfung und Changelog-Sichtbarkeit -----------------

def test_last_check_text_shows_the_date_in_german_format():
    assert tr.last_check_text("2026-11-05") == "05.11.2026"


@pytest.mark.parametrize("value", ["", None])
def test_last_check_text_says_never_without_a_date(value):
    assert tr.last_check_text(value) == "noch nie"


def _result(**over):
    base = {"changelog_version": None, "changelog_notes": None}
    base.update(over)
    return base


@pytest.mark.parametrize("result,expected", [
    # Abruf gescheitert: weder Version noch Notes -> keine leere Box zeigen.
    (_result(), False),
    # Echtes Release (neu oder aktuell): der Changelog wird nachgeladen.
    (_result(changelog_version="1.26.0"), True),
    # Pre-Release: die Notes liegen bei.
    (_result(changelog_notes="- fix: x"), True),
    # Pre-Release ohne Text: nichts zu zeigen.
    (_result(changelog_notes=""), False),
])
def test_changelog_expected(result, expected):
    assert tr.changelog_expected(result) is expected


# --- Updates-Tab: Statusart, Darstellung, Knopfrollen -----------------------

@pytest.mark.parametrize("release,show_download,kind", [
    (None, False, "failed"),
    (object(), True, "available"),
    (object(), False, "current"),
])
def test_update_status_kind(release, show_download, kind):
    assert tr.update_status_kind(release, show_download) == kind


@pytest.mark.parametrize("kind,symbol", [
    ("current", "✓"), ("ready", "✓"), ("available", "↑"), ("failed", "⚠"),
])
def test_update_status_text_prefixes_a_symbol(kind, symbol):
    """Das Symbol trägt die Aussage auch ohne Farbe (Farbenblindheit)."""
    assert tr.update_status_text(kind, "Text") == f"{symbol} Text"


def test_update_status_text_leaves_neutral_text_alone():
    assert tr.update_status_text("muted", "Prüfe…") == "Prüfe…"


def test_update_status_symbols_exist_in_common_fonts():
    """Nur Zeichen aus Pfeile/Dingbats/Verschiedene Symbole — sie liegen in
    Segoe UI Symbol, DejaVu Sans und den macOS-Fallbackfonts. Ein exotisches
    Zeichen (z. B. ⬆, U+2B06) wäre unter Linux ein Kästchen."""
    for symbol in tr.UPDATE_STATUS_SYMBOLS.values():
        assert 0x2190 <= ord(symbol) <= 0x27BF


def _views(**kw):
    base = dict(available=False, checking=False, updating=False, download_busy=False)
    base.update(kw)
    return tr.update_button_views(**base)


def test_check_is_the_main_action_without_update():
    check, install = _views()
    assert check == tr.ButtonView(primary=True, enabled=True)
    assert install.primary is False


def test_install_is_the_main_action_when_an_update_is_available():
    check, install = _views(available=True)
    assert install == tr.ButtonView(primary=True, enabled=True)
    assert check == tr.ButtonView(primary=False, enabled=True)


def test_check_is_dimmed_while_checking_or_updating():
    assert _views(checking=True)[0].enabled is False
    assert _views(updating=True)[0].enabled is False
    assert _views(available=True, checking=True)[0].enabled is False


def test_install_is_dimmed_while_updating_or_background_download():
    assert _views(available=True, updating=True)[1].enabled is False
    assert _views(available=True, download_busy=True)[1].enabled is False
    # Ein laufender Check sperrt den Installationsknopf nicht.
    assert _views(available=True, checking=True)[1].enabled is True


# --- Updates-Tab: Changelog-Überschrift, Boxhöhe, Metazeile -----------------

def test_last_check_line_names_the_label():
    assert tr.last_check_line("2026-11-05") == "Zuletzt geprüft: 05.11.2026"
    assert tr.last_check_line("") == "Zuletzt geprüft: noch nie"


class _Rel:
    release_id = "1.26.0"


@pytest.mark.parametrize("result,expected", [
    # Neuere Version: der Changelog gehört zu ihr.
    (_result(changelog_version="1.26.0", latest_release=_Rel()),
     "Neu in 1.26.0:"),
    # Aktuell: der Changelog der installierten Version.
    (_result(changelog_version="1.25.2", latest_release=None),
     "Änderungen in 1.25.2:"),
    # Pre-Release: generierte Notes, kein „Changelog".
    (_result(changelog_notes="- fix: x", latest_release=_Rel()),
     "Enthaltene Änderungen:"),
    # Nichts zu zeigen: die neutrale Vorgabe.
    (_result(latest_release=None), "Changelog:"),
])
def test_changelog_heading_says_whose_changelog_it_is(result, expected):
    assert tr.changelog_heading(result) == expected


@pytest.mark.parametrize("lines,expected", [
    (0, 4), (1, 4), (4, 4), (7, 7), (12, 12), (40, 12),
])
def test_changelog_box_lines_follow_the_content_within_limits(lines, expected):
    assert tr.changelog_box_lines(lines) == expected


def test_autostart_path_hint_names_the_entry_on_linux_only():
    path = "/home/u/.config/autostart/Zeiterfassung.desktop"
    assert tr.autostart_path_hint("Linux", path) == f"Eintrag: {path}"
    assert tr.autostart_path_hint("Windows", path) is None      # Registry-Wert, kein Pfad
    assert tr.autostart_path_hint("Darwin", path) is None       # feste LaunchAgents-Plist, nichts zu verstellen


# --- vom Handy getrennte Geräte (#499) -------------------------------------------------------------

UNPAIRED = dict(revoked=True, revoked_by="device", revoked_at="2026-10-08T11:30:00Z")


def test_is_device_unpaired_only_for_the_device_marker():
    assert tr.is_device_unpaired(device(**UNPAIRED)) is True
    assert tr.is_device_unpaired(device(revoked=True)) is False
    assert tr.is_device_unpaired(device()) is False
    assert tr.is_device_unpaired({"id": "x", "revoked_by": 5}) is False


def test_visible_devices_keeps_device_unpaired_records_but_not_desktop_revoked_ones():
    active, desktop_revoked = device(id="a"), device(id="b", revoked=True)
    unpaired = device(id="c", **UNPAIRED)

    assert tr.visible_devices([active, desktop_revoked, unpaired]) == [active, unpaired]


def test_a_device_unpaired_row_says_so_with_the_date_and_shows_no_validity():
    text = tr.device_row_text(device(**UNPAIRED), NOW_ISO)

    assert "Pixel von Sven" in text and "vom Handy getrennt" in text and "08.10.2026 11:30" in text
    assert "gültig bis" not in text and "Relay" not in text


def test_a_device_unpaired_row_survives_a_broken_timestamp():
    text = tr.device_row_text(device(**{**UNPAIRED, "revoked_at": "kaputt"}), NOW_ISO)

    assert "vom Handy getrennt" in text


def test_the_revoke_button_reads_entfernen_for_a_device_unpaired_row():
    assert tr.revoke_button_label(device(**UNPAIRED)) == "Entfernen"
    assert tr.revoke_button_label(device()) == "Widerrufen"
    assert tr.revoke_button_label(None) == "Widerrufen"


def test_revoke_all_has_something_to_do_only_with_an_active_device():
    assert tr.has_revocable([device(), device(id="b", **UNPAIRED)]) is True
    assert tr.has_revocable([device(id="b", **UNPAIRED)]) is False      # nur vom Handy getrennte: nichts mehr zu widerrufen
    assert tr.has_revocable([]) is False


def test_the_dismiss_error_text_does_not_say_the_device_can_still_sync():
    assert "gekoppelt" not in tr.DISMISS_ERROR_TEXT and tr.DISMISS_ERROR_TEXT
