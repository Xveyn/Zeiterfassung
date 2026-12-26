import datetime
from unittest.mock import MagicMock

import pytest

from src import gcal
from src.mail import get_scopes
from tests.conftest import (
    FakeGoogleCreds as _FakeCreds,
    fake_google_build as _fake_build,
    forbid_consent_flow as _forbid_consent_flow,
    install_existing_token as _existing_token,
    revoked_google_creds,
)


def test_event_payload_has_summary_and_marker():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "", "2026-05-20T10:00:00Z")
    assert body["summary"] == gcal.EVENT_SUMMARY
    private = body["extendedProperties"]["private"]
    assert private[gcal.APP_MARKER_KEY] == gcal.APP_MARKER_VALUE
    assert private["kategorie"] == ""
    assert private["modified_at"] == "2026-05-20T10:00:00Z"


def test_event_payload_summary_includes_kategorie():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "Büro", "2026-05-20T10:00:00Z")
    assert body["summary"] == f"{gcal.EVENT_SUMMARY} — Büro"
    assert body["extendedProperties"]["private"]["kategorie"] == "Büro"


def test_event_payload_datetime_encodes_date_and_time():
    body = gcal.event_payload("2026-06-01", "09:30", "17:45", "", "2026-05-20T10:00:00Z")
    assert body["start"]["dateTime"].startswith("2026-06-01T09:30:00")
    assert body["end"]["dateTime"].startswith("2026-06-01T17:45:00")


def test_parse_event_roundtrips_payload_with_kategorie():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "Büro", "2026-05-20T10:00:00Z")
    body["id"] = "ev-42"
    parsed = gcal.parse_event(body)
    assert parsed == {
        "date": "2026-06-01", "start": "09:00", "end": "17:00",
        "kategorie": "Büro", "modified_at": "2026-05-20T10:00:00Z", "event_id": "ev-42",
        "pause": 0,
    }


def test_event_payload_with_pause_stays_gross_and_notes_pause():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "Büro",
                              "2026-05-20T10:00:00Z", pause=30)
    assert "Zeitspanne brutto, Pause 30 min nicht abgezogen" in body["description"]
    assert body["extendedProperties"]["private"]["pause"] == "30"
    assert body["summary"] == f"{gcal.EVENT_SUMMARY} — Büro"
    assert body["start"]["dateTime"].startswith("2026-06-01T09:00:00")
    assert body["end"]["dateTime"].startswith("2026-06-01T17:00:00")


def test_event_payload_without_pause_has_no_pause_property():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "", "2026-05-20T10:00:00Z")
    assert body["description"] == gcal.EVENT_DESCRIPTION
    assert "pause" not in body["extendedProperties"]["private"]


def test_parse_event_reads_pause_roundtrip():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "", "x", pause=45)
    body["id"] = "e"
    assert gcal.parse_event(body)["pause"] == 45


@pytest.mark.parametrize("raw", [None, "", "abc", "-5", "1.5", "9" * 5000, "12345"],
                         ids=["none", "empty", "abc", "neg", "float", "huge", "5digits"])
def test_parse_event_missing_or_invalid_pause_is_zero(raw):
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "", "x")
    body["id"] = "e"
    if raw is not None:
        body["extendedProperties"]["private"]["pause"] = raw
    assert gcal.parse_event(body)["pause"] == 0


def test_create_and_update_event_send_pause():
    recorder = []
    service = _FakeService(recorder)
    gcal.create_event(service, "c", "2026-06-01", "09:00", "17:00", "", "m", 30)
    gcal.update_event(service, "c", "e", "2026-06-01", "09:00", "17:00", "", "m", 20)
    assert recorder[0][1]["body"]["extendedProperties"]["private"]["pause"] == "30"
    assert recorder[1][1]["body"]["extendedProperties"]["private"]["pause"] == "20"


def test_parse_event_missing_kategorie_defaults_empty():
    # Event ohne kategorie-Property (z.B. von einer älteren App-Version)
    body = {
        "id": "ev-1",
        "start": {"dateTime": "2026-06-01T09:00:00+02:00"},
        "end": {"dateTime": "2026-06-01T17:00:00+02:00"},
        "extendedProperties": {"private": {
            gcal.APP_MARKER_KEY: gcal.APP_MARKER_VALUE,
            "modified_at": "2026-05-20T10:00:00Z",
        }},
    }
    assert gcal.parse_event(body)["kategorie"] == ""


def _moved_event(start, end):
    """App-Termin, wie ihn Google liefert, nachdem jemand ihn dort verschoben hat."""
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "", "x")
    return {**body, "id": "e", "start": {"dateTime": start.astimezone().isoformat()},
            "end": {"dateTime": end.astimezone().isoformat()}}


@pytest.mark.parametrize(("start", "end", "expected"), [
    (datetime.datetime(2026, 6, 1, 22), datetime.datetime(2026, 6, 2, 2), ("22:00", "23:59")),
    (datetime.datetime(2026, 6, 1, 22), datetime.datetime(2026, 6, 2, 0), ("22:00", "23:59")),
    (datetime.datetime(2026, 6, 1, 10), datetime.datetime(2026, 6, 3, 12), ("10:00", "23:59")),
    (datetime.datetime(2026, 6, 1, 10), datetime.datetime(2026, 6, 1, 10), ("10:00", "10:01")),
])
def test_parse_event_clips_an_event_that_is_no_slot_of_one_day(start, end, expected):
    """#623: in Google lässt sich ein Termin über Mitternacht ziehen; als Slot 22:00–02:00
    scheiterte der nächste Push des Tages."""
    parsed = gcal.parse_event(_moved_event(start, end))

    assert (parsed["date"], parsed["start"], parsed["end"]) == ("2026-06-01", *expected)


@pytest.mark.parametrize(("start", "end", "expected"), [
    ((2, 45, 2), (2, 15, 1), ("02:45", "03:15")),        # echte Dauer 30 Minuten
    ((2, 30, 2), (2, 30, 1), ("02:30", "03:30")),        # eine Stunde
    ((1, 0, 2), (5, 0, 1), ("01:00", "05:00")),          # Wanduhr stimmt: bleibt
])
def test_an_event_in_the_repeated_hour_keeps_its_duration(start, end, expected):
    """Zeitumstellung im Herbst: das Ende liegt auf der Wanduhr vor dem Beginn, aber am selben Tag."""
    def at(hour, minute, offset):
        return datetime.datetime(2026, 10, 25, hour, minute,
                                 tzinfo=datetime.timezone(datetime.timedelta(hours=offset)))

    assert gcal._slot_times(at(*start), at(*end)) == expected


def test_parse_event_ignores_non_app_events():
    foreign = {"id": "x", "start": {"dateTime": "2026-06-01T09:00:00+02:00"},
               "end": {"dateTime": "2026-06-01T17:00:00+02:00"}}
    assert gcal.parse_event(foreign) is None


def test_parse_event_ignores_all_day_events():
    all_day = {
        "id": "x",
        "start": {"date": "2026-06-01"}, "end": {"date": "2026-06-02"},
        "extendedProperties": {"private": {gcal.APP_MARKER_KEY: gcal.APP_MARKER_VALUE}},
    }
    assert gcal.parse_event(all_day) is None


def test_parse_event_ignores_event_with_null_extended_properties():
    ev = {"id": "x", "extendedProperties": None,
          "start": {"dateTime": "2026-06-01T09:00:00+02:00"},
          "end": {"dateTime": "2026-06-01T17:00:00+02:00"}}
    assert gcal.parse_event(ev) is None


class _FakeExec:
    def __init__(self, result):
        self._result = result

    def execute(self):
        return self._result


class _FakeEvents:
    def __init__(self, recorder, list_result):
        self._recorder = recorder
        self._list_result = list_result

    def list(self, **kwargs):
        self._recorder.append(("list", kwargs))
        return _FakeExec(self._list_result)

    def insert(self, **kwargs):
        self._recorder.append(("insert", kwargs))
        return _FakeExec({"id": "created-id"})

    def update(self, **kwargs):
        self._recorder.append(("update", kwargs))
        return _FakeExec({"id": kwargs.get("eventId")})

    def delete(self, **kwargs):
        self._recorder.append(("delete", kwargs))
        return _FakeExec({})


class _FakeService:
    def __init__(self, recorder, list_result=None):
        self._recorder = recorder
        self._events = _FakeEvents(recorder, list_result or {"items": []})

    def events(self):
        return self._events


def test_list_app_events_filters_and_parses():
    body = gcal.event_payload("2026-06-01", "09:00", "17:00", "", "2026-05-20T10:00:00Z")
    body["id"] = "ev-1"
    foreign = {"id": "ev-2", "start": {"dateTime": "2026-06-02T09:00:00+02:00"},
               "end": {"dateTime": "2026-06-02T17:00:00+02:00"}}
    recorder = []
    service = _FakeService(recorder, {"items": [body, foreign]})

    events = gcal.list_app_events(service, "cal-1")

    assert len(events) == 1
    assert events[0]["event_id"] == "ev-1"
    _, kwargs = recorder[0]
    assert kwargs["privateExtendedProperty"] == "zeiterfassung=reservation"
    assert kwargs["calendarId"] == "cal-1"


def test_create_event_returns_event_id():
    recorder = []
    service = _FakeService(recorder)
    event_id = gcal.create_event(
        service, "cal-1", "2026-06-01", "09:00", "17:00", "Büro", "2026-05-20T10:00:00Z")
    assert event_id == "created-id"
    assert recorder[0][0] == "insert"
    assert recorder[0][1]["body"]["extendedProperties"]["private"]["kategorie"] == "Büro"


def test_update_event_sends_kategorie():
    recorder = []
    service = _FakeService(recorder)
    gcal.update_event(
        service, "cal-1", "ev-1", "2026-06-01", "09:00", "17:00", "HO", "2026-05-20T10:00:00Z")
    assert recorder[0][0] == "update"
    assert recorder[0][1]["eventId"] == "ev-1"
    assert recorder[0][1]["body"]["extendedProperties"]["private"]["kategorie"] == "HO"


def test_delete_event_swallows_already_gone():
    class _GoneResp:
        status = 410

    class _GoneService:
        def events(self):
            class _E:
                def delete(self, **kwargs):
                    class _Boom:
                        def execute(self_):  # pyright: ignore[reportSelfClsParameterName]  # self_ bewusst gegen Shadowing
                            err = Exception("gone")
                            err.resp = _GoneResp()
                            raise err
                    return _Boom()
            return _E()

    gcal.delete_event(_GoneService(), "cal-1", "ev-x")


def test_list_app_vacations_filters_on_the_vacation_marker():
    """Der serverseitige Filter ist die Trennung: bekäme der Reservierungs-
    Pull Urlaubs-Events zurück, könnte sein Reconcile sie als verwaiste
    App-Events löschen."""
    service = MagicMock()
    service.events.return_value.list.return_value.execute.return_value = {
        "items": [], "nextPageToken": None}
    gcal.list_app_vacations(service, "cal-1")
    kwargs = service.events.return_value.list.call_args.kwargs
    assert kwargs["privateExtendedProperty"] == "zeiterfassung=vacation"


def test_reservation_parser_rejects_a_vacation_event():
    ev = {**gcal.vacation_event_payload("a", "2026-07-01", "2026-07-03",
                                        "2026-08-30T10:00:00Z"), "id": "x"}
    assert gcal.parse_event(ev) is None


def test_vacation_parser_rejects_a_reservation_event():
    ev = {**gcal.event_payload("2026-07-01", "08:00", "16:00", "",
                               "2026-08-30T10:00:00Z"), "id": "x"}
    assert gcal.parse_vacation_event(ev) is None


# --- get_calendar_service: interactive=False startet keinen Browser -------

def test_calendar_service_non_interactive_without_token_raises_auth_error(tmp_path):
    """Ohne brauchbaren Token gibt es im nicht-interaktiven Modus nur den
    Fehler — kein `flow.run_local_server`, das ungefragt den Browser aufreißt."""
    with pytest.raises(gcal.CalendarAuthError):
        gcal.get_calendar_service(
            str(tmp_path / "credentials.json"),
            str(tmp_path / "token.json"),
            interactive=False,
        )


def test_calendar_service_non_interactive_never_starts_the_oauth_flow(monkeypatch, tmp_path):
    """Scharfe Variante: credentials.json IST da (der FileNotFoundError greift
    also nicht) und der Flow würde sofort auffliegen, wenn er liefe."""
    creds = tmp_path / "credentials.json"
    creds.write_text("{}", encoding="utf-8")

    import google_auth_oauthlib.flow as flow_mod

    class _Tripwire:
        @staticmethod
        def from_client_secrets_file(*a, **k):
            raise AssertionError("OAuth-Flow gestartet — genau das soll nicht passieren")

    monkeypatch.setattr(flow_mod, "InstalledAppFlow", _Tripwire)

    with pytest.raises(gcal.CalendarAuthError):
        gcal.get_calendar_service(str(creds), str(tmp_path / "token.json"),
                                  interactive=False)


def test_calendar_service_interactive_still_runs_the_flow(monkeypatch, tmp_path):
    """Wer den Flow ausdrücklich anfordert, bekommt ihn — der
    Kalender-Schalter lebt davon."""
    creds = tmp_path / "credentials.json"
    creds.write_text("{}", encoding="utf-8")

    import google_auth_oauthlib.flow as flow_mod
    import googleapiclient.discovery as disc
    from src import oauth_utils

    started = []

    class _Flow:
        @staticmethod
        def from_client_secrets_file(*a, **k):
            started.append(True)
            return _Flow()

        def run_local_server(self, port=0, timeout_seconds=None):
            return "CREDS"

    monkeypatch.setattr(flow_mod, "InstalledAppFlow", _Flow)
    monkeypatch.setattr(oauth_utils, "write_token", lambda *a, **k: None)
    monkeypatch.setattr(gcal, "save_credentials", lambda *a, **k: None)
    monkeypatch.setattr(disc, "build", lambda *a, **k: "SERVICE")

    assert gcal.get_calendar_service(str(creds), str(tmp_path / "token.json"),
                                     interactive=True) == "SERVICE"
    assert started == [True]


def test_calendar_service_defaults_to_no_consent_flow(monkeypatch, tmp_path):
    """Xveyn#129, beobachtet: bei widerrufenem Token startete der
    Kalender-Abgleich beim App-Start den Browser-Consent — er rief den Builder
    ohne `interactive` auf und erbte damit den Flow. Den Flow bekommt nur, wer
    ihn ausdrücklich anfordert; jeder andere Aufrufer ist sicher."""
    creds_path, token_path = _existing_token(
        monkeypatch, tmp_path, revoked_google_creds(), _CALENDAR_SCOPES)
    _forbid_consent_flow(monkeypatch)
    _fake_build(monkeypatch)

    with pytest.raises(gcal.CalendarAuthError):
        gcal.get_calendar_service(creds_path, token_path)


def test_calendar_service_non_interactive_keeps_a_token_missing_a_scope(
        monkeypatch, tmp_path):
    """Xveyn#129: das Verwerfen eines scope-armen Tokens ist nur sinnvoll,
    wenn der Consent unmittelbar folgt. Ohne Flow bliebe danach GAR kein
    Token — und der Drive-Sync, der mit dem alten weiterlief, stünde still."""
    creds = _FakeCreds(valid=True, expired=False)
    gmail_only = get_scopes(False, gcal_enabled=False)
    creds_path, token_path = _existing_token(monkeypatch, tmp_path, creds, gmail_only)
    _forbid_consent_flow(monkeypatch)
    _fake_build(monkeypatch)

    with pytest.raises(gcal.CalendarAuthError):
        gcal.get_calendar_service(creds_path, token_path, interactive=False)

    assert (tmp_path / "token.json").exists()


def test_calendar_service_interactive_replaces_a_token_missing_a_scope(
        monkeypatch, tmp_path):
    """Die Gegenseite: auf Klick muss ein scope-armer Token weiterhin einem
    frischen Consent weichen, sonst bekäme ihn der Kalender-Schalter nie."""
    import google_auth_oauthlib.flow as flow_mod

    creds = _FakeCreds(valid=True, expired=False)
    gmail_only = get_scopes(False, gcal_enabled=False)
    creds_path, token_path = _existing_token(monkeypatch, tmp_path, creds, gmail_only)
    _fake_build(monkeypatch)
    started = []

    class _Flow:
        @staticmethod
        def from_client_secrets_file(path, scopes):
            started.append(scopes)
            return _Flow()

        def run_local_server(self, port=0, timeout_seconds=None):
            return _FakeCreds(valid=True, expired=False)

    monkeypatch.setattr(flow_mod, "InstalledAppFlow", _Flow)
    monkeypatch.setattr(gcal, "save_credentials", lambda c, path: None)

    assert gcal.get_calendar_service(creds_path, token_path, interactive=True) == "SERVICE"
    assert started == [_CALENDAR_SCOPES]


# --- get_calendar_service: vorhandener, aber nicht (mehr) tragender Token ---
#
# Die Tests oben decken "kein token.json". Der Fall aus Xveyn#124 war aber
# ein token.json, das DA ist und nicht mehr trägt — widerrufen, abgelaufen
# oder mit zu wenigen Scopes. Genau diese Zweige laufen vor der
# interactive-Weiche und entscheiden, ob sie überhaupt erreicht wird.

_CALENDAR_SCOPES = get_scopes(False, gcal_enabled=True)


def test_calendar_service_non_interactive_with_revoked_refresh_token_raises_auth_error(
        monkeypatch, tmp_path):
    """Widerrufener Refresh-Token: `RefreshError` wird zum Auth-Fall — und der
    darf beim bloßen Öffnen der Einstellungen keinen Browser starten."""
    from google.auth.exceptions import RefreshError

    creds = _FakeCreds(valid=False, expired=True,
                       refresh_error=RefreshError("invalid_grant"))
    creds_path, token_path = _existing_token(monkeypatch, tmp_path, creds,
                                             _CALENDAR_SCOPES)
    _forbid_consent_flow(monkeypatch)
    _fake_build(monkeypatch)

    with pytest.raises(gcal.CalendarAuthError):
        gcal.get_calendar_service(creds_path, token_path, interactive=False)


def test_calendar_service_refreshes_expired_token_without_consent(monkeypatch, tmp_path):
    """Trägt der Refresh-Token noch, erneuert der Service still, schreibt
    den erneuerten Token zurück und baut mit genau diesen Credentials."""
    creds = _FakeCreds(valid=False, expired=True)
    creds_path, token_path = _existing_token(monkeypatch, tmp_path, creds,
                                             _CALENDAR_SCOPES)
    _forbid_consent_flow(monkeypatch)
    built = _fake_build(monkeypatch)
    written = []
    monkeypatch.setattr(gcal, "save_credentials",
                        lambda c, path: written.append((c, path)))

    service = gcal.get_calendar_service(creds_path, token_path, interactive=False)

    assert service == "SERVICE"
    assert creds.refreshed is True
    assert built == {"name": "calendar", "version": "v3", "credentials": creds}
    assert written == [(creds, token_path)]


def test_calendar_service_network_error_during_refresh_propagates_without_flow(
        monkeypatch, tmp_path):
    """Offline ist kein Auth-Problem: ein `TransportError` beim Refresh fliegt
    durch, statt selbst im interaktiven Modus einen Consent-Flow zu starten,
    der ohne Netz ohnehin scheitert."""
    from google.auth.exceptions import TransportError

    creds = _FakeCreds(valid=False, expired=True,
                       refresh_error=TransportError("no route to host"))
    creds_path, token_path = _existing_token(monkeypatch, tmp_path, creds,
                                             _CALENDAR_SCOPES)
    _forbid_consent_flow(monkeypatch)
    _fake_build(monkeypatch)

    with pytest.raises(TransportError):
        gcal.get_calendar_service(creds_path, token_path, interactive=True)


def test_calendar_service_non_interactive_token_without_calendar_scope_raises_auth_error(
        monkeypatch, tmp_path):
    """Ein gültiger Token ohne Kalender-Scope trägt für den Kalender nicht:
    ohne die Scope-Prüfung käme ein Service zurück, dessen erster Aufruf mit
    403 scheitert — statt des Auth-Falls, den die Statuszeile anzeigen kann."""
    creds = _FakeCreds(valid=True, expired=False)
    gmail_only = get_scopes(False, gcal_enabled=False)
    creds_path, token_path = _existing_token(monkeypatch, tmp_path, creds, gmail_only)
    _forbid_consent_flow(monkeypatch)
    _fake_build(monkeypatch)

    with pytest.raises(gcal.CalendarAuthError):
        gcal.get_calendar_service(creds_path, token_path, interactive=False)
