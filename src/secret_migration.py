# pyright: reportOptionalMemberAccess=true
"""Umzug der Zugangsdaten in den Schlüsselbund beim Start (#101) — und das
Abräumen bei der Deinstallation (`forget_all`).

Idempotent und bei jedem Start geprüft — kein Versionsvergleich nötig: der
erste Start nach dem Update zieht um, ebenso ein Linux-System, das erst
später einen Secret Service bekommt. Pro Secret: in den Schlüsselbund
schreiben, zurücklesen, NUR bei Übereinstimmung die Datei neu schreiben.
Jeder Abbruch davor lässt die Datei gültig; der nächste Start holt nach.

Einzige Stelle, die umzieht — `token_store.save_credentials` behält den Ort
bei. Der Schlüsselbund wird nur gefragt, wenn es etwas umzuziehen gibt
(sonst löste jeder Start auf macOS einen Keychain-Dialog aus, Spec R4).
Tk-frei; läuft im BackgroundTaskRunner, nie vor dem Tk-Aufbau.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Callable

from src import box_relay, keyring_store, push_relay, webhook_secrets
from src.oauth_utils import (
    REFRESH_TOKEN_KEY, REFRESH_TOKEN_LOCATION, new_token_keyring_key,
    read_token_meta, token_in_keyring, write_token_json,
)
from src.mobile_box_store import MobileBoxStore
from src.mobile_relay_store import MobileRelayStore
from src.smtp_store import SmtpStore
from src.token_store import TOKEN_LOCK
from src.webhook_store import WebhookStore, WebhookStoreReadOnly

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class MigrationReport:
    token_moved: bool = False
    webhooks_moved: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()

    @property
    def moved_anything(self) -> bool:
        return self.token_moved or bool(self.webhooks_moved)


def _plaintext_refresh_token(token_path: str) -> str:
    meta = read_token_meta(token_path)
    if meta is None or token_in_keyring(meta):
        return ""
    token = meta.get("refresh_token")
    return token if isinstance(token, str) else ""


def _stored_and_verified(key: str, secret: str) -> bool:
    if not keyring_store.put(key, secret):
        return False
    if keyring_store.fetch(key) != secret:
        log.warning("Schlüsselbund liefert nach dem Schreiben einen anderen "
                    "Wert — Umzug unterbleibt")
        # Der Eintrag ist nicht verlässlich; stehen lassen hieße, ein
        # ungeprüftes Secret im Schlüsselbund zu hinterlassen.
        keyring_store.remove(key)
        return False
    return True


def _move_token(token_path: str, secret: str) -> bool:
    with TOKEN_LOCK:
        # Trägt die Datei schon einen Schlüssel (Datei-Fallback nach einem
        # gescheiterten Schreiben), liegt darunter womöglich noch der alte
        # Eintrag — ihn überschreiben statt einen zweiten anzulegen. Scheitert
        # der Umzug, geht er unten mit: ungeprüft bzw. überflüssig, denn die
        # Datei behält den Klartext-Token.
        known = read_token_meta(token_path) or {}
        key = known.get(REFRESH_TOKEN_KEY)
        if not isinstance(key, str) or not key:
            key = new_token_keyring_key()
        if not _stored_and_verified(key, secret):
            return False
        meta = read_token_meta(token_path)
        if meta is None or meta.get("refresh_token") != secret:
            # Zwischendurch neu geschrieben (Refresh, Rotation): der nächste
            # Start zieht den dann gültigen Token um.
            log.info("token.json hat sich während des Umzugs geändert")
            keyring_store.remove(key)
            return False
        meta.pop("refresh_token")
        meta[REFRESH_TOKEN_LOCATION] = "keyring"
        meta[REFRESH_TOKEN_KEY] = key
        try:
            write_token_json(json.dumps(meta), token_path)
        except OSError:
            log.warning("token.json ließ sich nach dem Umzug nicht schreiben",
                        exc_info=True)
            keyring_store.remove(key)
            return False
        return True


def _move_webhook(store: Any, record: dict[str, Any]) -> bool:
    """Zieht das Secret eines Webhooks um — race-frei gegen Bearbeiten und
    Löschen (Xveyn#173).

    Unter `SECRETS_LOCK` wird der Datensatz VOR dem `put` neu gelesen: hat der
    Dialog ihn geändert, bleibt der Schlüsselbund unberührt (sonst
    überschriebe der Umzug das neue Secret mit dem alten). Gespeichert wird
    nur über `save_if_unchanged` — ein zwischendurch gelöschter Webhook
    lebt nicht wieder auf. Abgeräumt wird nur, wo der Eintrag sicher dem
    Umzug gehört: der Dialog-Weg ist durch die Sperre ausgeschlossen."""
    secret = webhook_secrets.plaintext_secret(record)
    key = webhook_secrets.keyring_key(record["id"])
    with webhook_secrets.SECRETS_LOCK:
        current = next((r for r in store.get_all() if r.get("id") == record["id"]), None)
        if current is None or webhook_secrets.plaintext_secret(current) != secret:
            log.info("Ein Webhook hat sich vor dem Umzug geändert")
            return False
        if not _stored_and_verified(key, secret):
            return False
        try:
            saved = store.save_if_unchanged(
                current, webhook_secrets.stored_in_keyring(current))
        except (WebhookStoreReadOnly, OSError):
            log.warning("webhooks.json ließ sich nach dem Umzug nicht schreiben",
                        exc_info=True)
            keyring_store.remove(key)
            return False
        if not saved:
            log.info("Ein Webhook wurde während des Umzugs gelöscht oder geändert")
            keyring_store.remove(key)
            return False
        return True


def migrate(token_path: str, webhook_store: Any | None) -> MigrationReport:
    """Zieht Klartext-Secrets um. Ohne Funde bleibt der Schlüsselbund
    unberührt und der Bericht leer."""
    token_secret = _plaintext_refresh_token(token_path)
    records = webhook_store.get_all() if webhook_store is not None else []
    pending = [r for r in records if webhook_secrets.plaintext_secret(r)]
    if not token_secret and not pending:
        return MigrationReport()

    failures: list[str] = []
    token_moved = False
    if token_secret:
        token_moved = _move_token(token_path, token_secret)
        if not token_moved:
            failures.append("Google-Anmeldung")
    moved: list[str] = []
    for record in pending:
        if _move_webhook(webhook_store, record):
            moved.append(str(record.get("name", "")))
        else:
            name = record.get("name", "")
            failures.append(f"Webhook „{name}“")
    return MigrationReport(token_moved, tuple(moved), tuple(failures))


def notice(report: MigrationReport, system: str) -> tuple[str, str]:
    """Titel und Text des einmaligen Hinweises nach einem Umzug."""
    parts = []
    if report.token_moved:
        parts.append("deine Google-Anmeldung")
    n = len(report.webhooks_moved)
    if n:
        parts.append(f"die Zugangsdaten von {n} Webhook" + ("s" if n > 1 else ""))
    what = " und ".join(parts)
    # „liegt" nur, wenn allein die Google-Anmeldung umgezogen ist —
    # „Zugangsdaten" ist Plural.
    verb = "liegt" if parts == ["deine Google-Anmeldung"] else "liegen"
    text = (f"{what[:1].upper()}{what[1:]} {verb} jetzt im Schlüsselbund des "
            "Betriebssystems statt im Klartext im Datenordner.")
    if system == "Darwin":
        text += ("\n\nmacOS kann nach App-Updates erneut fragen, ob Zeiterfassung "
                 "auf den Schlüsselbund zugreifen darf.")
    return "Zugangsdaten im Schlüsselbund", text


def toast_text(report: MigrationReport) -> str:
    """Kurzform für den Tray-Toast (Autostart mit --minimized)."""
    return "Zugangsdaten liegen jetzt im Schlüsselbund."


def _forget_mobile_keys(path: str) -> int:
    """Die Geräteschlüssel der Handy-Erfassung (#249) aus dem Schlüsselbund räumen: jedes
    Gerät mit Ort `keyring` in `mobile_keys.json` hat dort einen Eintrag `mobile:<id>`. Liest
    die Datei defensiv (kein `MobileKeyStore`: der legte Cache und Datei an) und wirft nie.
    Liefert die Zahl der Einträge, die stehen geblieben sein können."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return 0
    except Exception:
        # Bewusst alles: kaputte/fremde Datei — die übrigen Quellen sind schon abgeräumt.
        log.warning("mobile_keys.json beim Abräumen nicht lesbar", exc_info=True)
        return 0
    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, dict):
        return 0
    return sum(not keyring_store.remove(f"mobile:{device_id}")
               for device_id, entry in keys.items()
               if isinstance(entry, dict) and entry.get("location") == "keyring"
               and isinstance(device_id, str))


@dataclass(frozen=True)
class RelayCleanup:
    """Ergebnis von `forget_relay`: nicht gelöschte Boxen (verfallen nach
    `box_relay.BOX_IDLE_DAYS` Tagen) und Push-Geräte (nach `push_relay.PUSH_IDLE_DAYS` ohne
    Aktualisierung), dazu die Zahl der Push-Geräte überhaupt."""
    missed_boxes: int
    missed_devices: int
    devices: int


def _read_secrets(path: str, read: Callable[[str], list[str]]) -> list[str]:
    """Die Geheimnisse einer Datei, leer, wenn sie fehlt oder nicht lesbar ist. Eine kaputte
    Datei legt der Store beiseite wie beim Start (`.corrupt-…`); sonst wird nichts geschrieben."""
    if not os.path.exists(path):
        return []
    try:
        return read(path)
    except Exception:
        # Bewusst alles: kaputte/fremde Datei — die übrigen Quellen trotzdem.
        log.warning("%s beim Abräumen nicht lesbar", os.path.basename(path), exc_info=True)
        return []


def _delete_each(secrets: list[str], delete: Callable[[str], bool], what: str) -> tuple[int, bool]:
    """Löscht nacheinander; liefert die Zahl der nicht gelöschten und ob abgebrochen wurde. Nach
    der ersten Antwort ohne Erfolg (kein 2xx oder gar keine) keine weitere: bei totem Netz
    kostete jede eine volle Frist (`TIMEOUT_S`), die übrigen zählen gleich als nicht gelöscht."""
    missed, aborted = 0, False
    for index, secret in enumerate(secrets):
        try:
            ok = delete(secret)
        except Exception as exc:
            # Bewusst alles: eines darf scheitern, die übrigen laufen weiter. Nur der Typ, der
            # Text einer Ausnahme könnte das Geheimnis tragen.
            log.warning("%s am Relay löschen: %s", what, type(exc).__name__)
            missed += 1
            continue
        if not ok:
            missed += len(secrets) - index
            aborted = True
            break
    if missed:
        log.info("%s: %d von %d am Relay nicht gelöscht", what, missed, len(secrets))
    return missed, aborted


def forget_relay(base_path: str) -> RelayCleanup:
    """Löscht am Relay die Boxen der Handy-Erfassung (#358, aus `mobile_box.json`, offenes
    eingeschlossen) und danach die Push-Geräte der Erinnerungen (#606, aus `mobile_relay.json`).
    Beide liegen auf demselben Relay: bricht das Löschen der Boxen ab, wird für die Push-Geräte
    nicht erneut gewartet, sie zählen gleich als nicht gelöscht. Best effort: ein gelöschtes
    Push-Gerät legt das Handy beim nächsten Zeitplan neu an (`pwa/relay-client.js`). Wirft nie.
    Blockiert (Netz): nur im Worker bzw. im Deinstaller. Loggt nie ein Geheimnis."""
    boxes = _read_secrets(os.path.join(base_path, "mobile_box.json"),
                          lambda path: MobileBoxStore(path).all_secrets())
    devices = _read_secrets(os.path.join(base_path, "mobile_relay.json"),
                            lambda path: MobileRelayStore(path).all_secrets())
    missed_boxes, aborted = _delete_each(boxes, box_relay.delete_box, "Boxen")
    if aborted:
        if devices:
            log.info("Push-Geräte: %d übersprungen, der Relay hat die Boxen nicht gelöscht",
                     len(devices))
        return RelayCleanup(missed_boxes, len(devices), len(devices))
    missed_devices, _ = _delete_each(devices, push_relay.delete_device, "Push-Geräte")
    return RelayCleanup(missed_boxes, missed_devices, len(devices))


def forget_all(base_path: str, relay: bool = True) -> int:
    """Deinstallation (#101): alle Schlüsselbund-Einträge dieses
    Datenverzeichnisses abräumen — Refresh-Token, Webhook- und SMTP-Secrets.

    Gerufen vom Uninstaller (`Zeiterfassung.exe --forget-secrets`) BEVOR er
    die Dateien löscht: aus ihnen stammen die Schlüssel. Wirft nie — jede
    Quelle einzeln, ein Fehler in einer hält die übrigen nicht auf. Löscht auch Boxen und
    Push-Geräte am Relay (`forget_relay`); `relay=False` lässt sie aus, wo der Aufrufer
    sie selbst abräumt und das Ergebnis braucht („Zeiterfassung entfernen“).

    Liefert die Zahl der Schlüsselbund-Einträge, die stehen geblieben sein können (#605:
    gesperrt, nicht erreichbar, Timeout); Einträge aus einer unlesbaren Datei kennt es nicht.
    """
    meta = read_token_meta(os.path.join(base_path, "token.json"))
    # Jeder Schlüssel in der Datei, auch im Datei-Modus: nach einem
    # Datei-Fallback liegt darunter noch der alte Eintrag. Der Schlüssel ist
    # eine App-eigene uuid — nur diese App schreibt ihn.
    key = meta.get(REFRESH_TOKEN_KEY) if meta is not None else None
    missed = 0
    if isinstance(key, str) and key:
        missed += not keyring_store.remove(key)
    try:
        hooks = WebhookStore(os.path.join(base_path, "webhooks.json")).get_all()
    except Exception:
        # Bewusst alles: kaputte/fremde Datei — die übrigen Quellen trotzdem.
        log.warning("webhooks.json beim Abräumen nicht lesbar", exc_info=True)
        hooks = []
    for record in hooks:
        if webhook_secrets.in_keyring(record):
            missed += not keyring_store.remove(webhook_secrets.keyring_key(record["id"]))
    try:
        accounts = SmtpStore(os.path.join(base_path, "smtp.json")).get_all()
    except Exception:
        # Bewusst alles, s. o.
        log.warning("smtp.json beim Abräumen nicht lesbar", exc_info=True)
        accounts = []
    for account in accounts:
        if account.get("password_location") == "keyring":
            missed += not keyring_store.delete_secret(account["id"])
    missed += _forget_mobile_keys(os.path.join(base_path, "mobile_keys.json"))
    if missed:
        log.warning("Schlüsselbund: %d Einträge blieben womöglich stehen", missed)
    if relay:
        forget_relay(base_path)
    return missed
