# src/gcal.py
"""Google-Calendar-API-Wrapper für die Reservierungs-Anbindung.

Google-Imports liegen LAZY in den I/O-Funktionen — die CI installiert kein
requirements.txt, `import src.gcal` muss aber funktionieren (analog mail.py).
Die pure Helper `event_payload` / `parse_event` haben keine Google-Abhängigkeit.
"""

import datetime

from src.mail import get_scopes
from src.oauth_utils import (
    REAUTH_REQUIRED_MSG, discard_token_for_scope_upgrade, run_consent_flow,
    token_lacks_scopes,
)
from src.time_utils import clip_to_day
from src.token_store import load_credentials, save_credentials

# Marker in extendedProperties.private — über diesen findet der Pull "seine"
# Events; manuell angelegte Termine bleiben dadurch unangetastet.
APP_MARKER_KEY = "zeiterfassung"
APP_MARKER_VALUE = "reservation"

EVENT_SUMMARY = "Arbeitszeit (reserviert)"
EVENT_DESCRIPTION = "Von der Zeiterfassung verwaltete Reservierung."

# Zweiter Marker-Wert für Urlaubs-Events. ZWINGEND verschieden von
# APP_MARKER_VALUE: `list_app_events` filtert serverseitig auf
# `zeiterfassung=reservation` und bekommt Urlaubs-Events damit gar nicht
# erst zurück — der Reservierungs-Reconcile kann sie also weder adoptieren
# noch als verwaiste App-Events löschen. Mit demselben Wert hinge das
# Verhalten daran, dass `parse_event` für Ganztags-Events None liefert; ein
# Detail, das jederzeit kippen könnte.
APP_MARKER_VALUE_VACATION = "vacation"

VACATION_SUMMARY = "Urlaub"
VACATION_DESCRIPTION = "Von der Zeiterfassung verwalteter Urlaub."


class CalendarAuthError(Exception):
    """Der vorhandene Token trägt nicht (fehlend, widerrufen, Scope-Upgrade)
    und ein Consent-Flow ist nicht erlaubt — siehe `get_calendar_service`
    mit `interactive=False`. Eigener Typ wie `DriveAuthError` in `drive.py`,
    damit der Aufrufer diesen Fall von einem Netz- oder API-Fehler
    unterscheiden kann."""


def event_payload(date_str, start, end, kategorie, modified_at, pause=0):
    """Baut den Calendar-API-Event-Body aus einem Reservierungs-Slot.

    date_str ISO ('YYYY-MM-DD'), start/end 'HH:MM'. Die dateTime-Werte tragen
    den lokalen UTC-Offset (`astimezone()`) — kein IANA-Zeitzonenname nötig.
    Die Kategorie steht im Titel (für die Kalender-Anzeige) UND als private
    Property (damit parse_event sie verlustfrei zurückliest).

    Der Termin bleibt BRUTTO (start–end, die Pause wird nicht abgezogen). Eine
    Pause > 0 reist als private Property `pause` (String) und als Hinweis in
    der Beschreibung; ohne Pause fehlt beides.
    """
    day = datetime.date.fromisoformat(date_str)
    sh, sm = (int(p) for p in start.split(":"))
    eh, em = (int(p) for p in end.split(":"))
    start_dt = datetime.datetime(day.year, day.month, day.day, sh, sm).astimezone()
    end_dt = datetime.datetime(day.year, day.month, day.day, eh, em).astimezone()
    summary = f"{EVENT_SUMMARY} — {kategorie}" if kategorie else EVENT_SUMMARY
    private = {
        APP_MARKER_KEY: APP_MARKER_VALUE,
        "kategorie": kategorie,
        "modified_at": modified_at,
    }
    description = EVENT_DESCRIPTION
    if pause > 0:
        private["pause"] = str(pause)
        description = (f"{EVENT_DESCRIPTION}\n"
                       f"Zeitspanne brutto, Pause {pause} min nicht abgezogen.")
    return {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start_dt.isoformat()},
        "end": {"dateTime": end_dt.isoformat()},
        "extendedProperties": {"private": private},
    }


def _parse_pause(raw):
    """Pause-Property → ganze Minuten ≥ 0; fehlend/ungültig → 0.

    Höchstens 4 Ziffern: Fremddaten, und `int()` wirft ab ~4300 Stellen."""
    if (not isinstance(raw, str) or len(raw) > 4
            or not (raw.isascii() and raw.isdigit())):
        return 0
    return int(raw)


def _slot_times(start_dt, end_dt):
    """(Beginn, Ende) eines Termins als Slot eines Tages, gekürzt über `clip_to_day` (#623).

    In der doppelten Stunde der Zeitumstellung liegt das Ende auf der Wanduhr vor dem Beginn,
    obwohl der Termin am selben Tag endet: dann zählt seine echte Dauer."""
    if (end_dt.date() == start_dt.date() and end_dt > start_dt
            and end_dt.time() <= start_dt.time()):
        end_dt = end_dt.astimezone(start_dt.tzinfo)
    return clip_to_day(start_dt.strftime("%H:%M"), end_dt.strftime("%H:%M"),
                       next_day=end_dt.date() > start_dt.date())


def parse_event(event):
    """Wandelt ein Calendar-API-Event in die Reservierungs-Form um.

    Liefert {date, start, end, kategorie, modified_at, event_id, pause} oder None, wenn das Event
    nicht den App-Marker trägt oder kein dateTime-Event ist (Ganztags-Events
    haben nur `date`). Ein Termin, den jemand im Kalender über Mitternacht gezogen
    oder auf Dauer 0 gesetzt hat, wird auf seinen ersten Tag gekürzt (`_slot_times`).
    """
    private = (event.get("extendedProperties") or {}).get("private") or {}
    if private.get(APP_MARKER_KEY) != APP_MARKER_VALUE:
        return None
    start_raw = (event.get("start") or {}).get("dateTime")
    end_raw = (event.get("end") or {}).get("dateTime")
    if not start_raw or not end_raw:
        return None
    # Die Calendar-API liefert dateTime evtl. in einem anderen Offset (z.B. UTC)
    # zurück als gesendet — vor dem strftime auf lokale Zeit normalisieren.
    start_dt = datetime.datetime.fromisoformat(start_raw).astimezone()
    end_dt = datetime.datetime.fromisoformat(end_raw).astimezone()
    start, end = _slot_times(start_dt, end_dt)
    return {
        "date": start_dt.date().isoformat(),
        "start": start,
        "end": end,
        "kategorie": private.get("kategorie", ""),
        "modified_at": private.get("modified_at", ""),
        "event_id": event.get("id", ""),
        "pause": _parse_pause(private.get("pause")),
    }


def get_calendar_service(credentials_path="credentials.json",
                         token_path="token.json", sync_enabled=False,
                         interactive=False):
    """Authentifiziert gegen die Calendar API und liefert ein Service-Objekt.

    Fordert die VEREINIGUNG aller App-Scopes an (Gmail, Drive falls Sync,
    Calendar) — sonst verdrängte ein Calendar-Re-Consent die Gmail-/Drive-
    Scopes aus dem gemeinsamen token.json. Spiegelt get_gmail_service inkl.
    Scope-Upgrade-Erkennung. Google-Imports lazy (CI ohne requirements.txt).

    **Ohne `interactive=True` startet nie ein Consent-Flow.** Reicht der
    vorhandene Token nicht (fehlend, widerrufen, Scope fehlt), fliegt ein
    `CalendarAuthError`, und der Token bleibt, wie er ist. Den Flow fordert
    nur an, wer ihn als Folge eines Klicks braucht: der Kalender-Schalter.

    Der Default war früher `True`, und genau das war der Fehler aus
    Xveyn#129: der Kalender-Abgleich beim App-Start rief den Builder ohne
    Flag, erbte den Flow und öffnete bei widerrufenem Token bei jedem Start
    den Browser — `run_local_server` wartete dann unbegrenzt, der Abgleich
    kam nie zurück. #124 hatte das nur für den Einstellungsdialog abgestellt.
    """
    import os

    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    scopes = get_scopes(sync_enabled, gcal_enabled=True)

    creds = None
    if os.path.exists(token_path):
        creds = load_credentials(token_path, scopes, Credentials)
        # Scope-Upgrade-Erkennung: hat der Token nicht alle Scopes, braucht es
        # einen frischen Consent. Verworfen wird er nur, wenn der sofort folgt
        # — ohne Flow bliebe gar kein Token, und der Drive-Sync, der mit dem
        # alten weiterlief, stünde still (Xveyn#129).
        if not interactive:
            if token_lacks_scopes(token_path, scopes):
                raise CalendarAuthError(REAUTH_REQUIRED_MSG)
        elif discard_token_for_scope_upgrade(token_path, scopes):
            creds = None

    if creds and creds.expired and creds.refresh_token:
        # Spiegelt get_gmail_service: ein ungültiger Refresh-Token (RefreshError)
        # führt zum frischen OAuth-Flow; ein Netzwerkfehler (TransportError)
        # propagiert, statt einen aussichtslosen Browser-Flow zu starten.
        from google.auth.exceptions import RefreshError
        try:
            creds.refresh(Request())
            save_credentials(creds, token_path)
        except RefreshError:
            creds = None

    if not creds or not creds.valid:
        if not interactive:
            # Vor dem credentials.json-Check: ohne Flow wird die Datei gar
            # nicht gebraucht, und der Aufrufer soll den Auth-Fall als
            # solchen sehen (Statuszeile) statt als fehlende Datei.
            raise CalendarAuthError(REAUTH_REQUIRED_MSG)
        if not os.path.exists(credentials_path):
            raise FileNotFoundError(
                f"credentials.json nicht gefunden unter:\n{credentials_path}"
            )
        flow = InstalledAppFlow.from_client_secrets_file(credentials_path, scopes)
        creds = run_consent_flow(flow)
        save_credentials(creds, token_path)

    return build("calendar", "v3", credentials=creds)


def list_calendars(service):
    """Liefert [{"id", "summary"}] aller Kalender des Users — für das Dropdown.
    Paginiert, damit auch Accounts mit sehr vielen Kalendern vollständig
    erfasst werden (analog list_app_events)."""
    calendars = []
    page_token = None
    while True:
        resp = service.calendarList().list(pageToken=page_token).execute()
        for c in resp.get("items", []):
            calendars.append({"id": c["id"], "summary": c.get("summary", c["id"])})
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return calendars


def list_app_events(service, calendar_id):
    """Listet alle von der App angelegten Events des Kalenders.

    Serverseitiger Filter über das App-Marker-Property. Liefert eine Liste
    geparster Reservierungs-Dicts ({date, start, end, modified_at, event_id}).
    """
    events = []
    page_token = None
    while True:
        resp = service.events().list(
            calendarId=calendar_id,
            privateExtendedProperty=f"{APP_MARKER_KEY}={APP_MARKER_VALUE}",
            singleEvents=True,
            maxResults=2500,
            pageToken=page_token,
        ).execute()
        for ev in resp.get("items", []):
            parsed = parse_event(ev)
            if parsed is not None:
                events.append(parsed)
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return events


def create_event(service, calendar_id, date_str, start, end, kategorie, modified_at,
                 pause=0):
    """Legt ein Event an und liefert dessen event_id."""
    body = event_payload(date_str, start, end, kategorie, modified_at, pause)
    created = service.events().insert(calendarId=calendar_id, body=body).execute()
    return created["id"]


def update_event(service, calendar_id, event_id, date_str, start, end, kategorie,
                 modified_at, pause=0):
    """Überschreibt ein bestehendes Event mit den Reservierungs-Werten."""
    body = event_payload(date_str, start, end, kategorie, modified_at, pause)
    service.events().update(
        calendarId=calendar_id, eventId=event_id, body=body,
    ).execute()


def delete_event(service, calendar_id, event_id):
    """Löscht ein Event. Ein bereits gelöschtes Event (404/410) ist kein Fehler."""
    try:
        service.events().delete(
            calendarId=calendar_id, eventId=event_id,
        ).execute()
    except Exception as e:
        status = getattr(getattr(e, "resp", None), "status", None)
        if status in (404, 410):
            return
        raise


def vacation_event_payload(period_id, date_from, date_to, modified_at):
    """Ganztags-Event-Body für eine Urlaubsperiode.

    `end.date` ist bei der Calendar-API EXKLUSIV — ein Urlaub bis zum 03.
    endet im Event am 04., sonst fehlte der letzte Tag. Der lokale Name der
    Periode geht bewusst NICHT mit: er ist gerätelokal, im Kalender steht
    schlicht „Urlaub".
    """
    end_exclusive = (datetime.date.fromisoformat(date_to)
                     + datetime.timedelta(days=1))
    return {
        "summary": VACATION_SUMMARY,
        "description": VACATION_DESCRIPTION,
        "start": {"date": date_from},
        "end": {"date": end_exclusive.isoformat()},
        "extendedProperties": {
            "private": {
                APP_MARKER_KEY: APP_MARKER_VALUE_VACATION,
                "period_id": period_id,
                "modified_at": modified_at,
            },
        },
    }


def parse_vacation_event(event):
    """Calendar-Event → {period_id, event_id, modified_at, from, to} oder
    None, wenn es nicht den Urlaubs-Marker trägt.

    `from`/`to` werden zurückgerechnet (end.date ist exklusiv), damit
    plan_vacation_sync eine Verschiebung im Google-Kalender erkennt: deren
    private modified_at bleibt unverändert, ein reiner Zeitstempel-Vergleich
    sähe den Unterschied also nie.
    """
    private = (event.get("extendedProperties") or {}).get("private") or {}
    if private.get(APP_MARKER_KEY) != APP_MARKER_VALUE_VACATION:
        return None
    start = (event.get("start") or {}).get("date")
    end = (event.get("end") or {}).get("date")
    to = None
    if end:
        to = (datetime.date.fromisoformat(end)
              - datetime.timedelta(days=1)).isoformat()
    return {
        "period_id": private.get("period_id", ""),
        "event_id": event.get("id", ""),
        "modified_at": private.get("modified_at", ""),
        "from": start,
        "to": to,
    }


def list_app_vacations(service, calendar_id):
    """Alle von der App angelegten Urlaubs-Events. Serverseitiger Filter über
    den Urlaubs-Marker — Reservierungs-Events und manuelle Termine bleiben
    unangetastet."""
    events = []
    page_token = None
    while True:
        resp = service.events().list(
            calendarId=calendar_id,
            privateExtendedProperty=f"{APP_MARKER_KEY}={APP_MARKER_VALUE_VACATION}",
            singleEvents=True,
            maxResults=2500,
            pageToken=page_token,
        ).execute()
        for ev in resp.get("items", []):
            parsed = parse_vacation_event(ev)
            if parsed is not None:
                events.append(parsed)
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return events


def create_vacation_event(service, calendar_id, period_id, date_from, date_to,
                          modified_at):
    """Legt ein Urlaubs-Event an und liefert dessen event_id."""
    body = vacation_event_payload(period_id, date_from, date_to, modified_at)
    created = service.events().insert(calendarId=calendar_id, body=body).execute()
    return created["id"]


def update_vacation_event(service, calendar_id, event_id, period_id, date_from,
                          date_to, modified_at):
    """Überschreibt ein bestehendes Urlaubs-Event."""
    body = vacation_event_payload(period_id, date_from, date_to, modified_at)
    service.events().update(
        calendarId=calendar_id, eventId=event_id, body=body,
    ).execute()
