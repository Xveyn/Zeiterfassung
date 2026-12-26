# pyright: reportOptionalMemberAccess=true
"""Gemeinsame OAuth-Helfer für die Google-API-Wrapper (mail/drive/gcal).

Token-Persistenz mit restriktiven Permissions und die Scope-Upgrade-Erkennung,
zentral statt je Wrapper (#47).

Reine stdlib — **keine** Google-Imports auf Modulebene. Damit bleibt die
Lazy-Import-Konvention der Wrapper erhalten (CI installiert kein
`requirements.txt`, siehe CLAUDE.md); `creds` wird nur über `creds.to_json()`
angefasst, was die aufrufende Seite ohnehin schon hält.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Collection
import os
import threading

from src.secure_file import write_secret_text
from src import keyring_store

log = logging.getLogger(__name__)

# Speichern, Umzug und Verwerfen sind Lesen-Prüfen-Schreiben an token.json;
# beim Start erneuern Refresh, Absender-Abruf, Sync-Pull und Kalender-Abgleich
# parallel. Liegt hier und nicht in `token_store`, weil `forget_token` ihn
# braucht und `token_store` dieses Modul importiert (andersherum ein Zyklus);
# `token_store.TOKEN_LOCK` ist derselbe Lock.
TOKEN_LOCK = threading.RLock()


def write_token_json(json_text: str, token_path: str) -> None:
    """Persistiert fertigen JSON-Text (von `write_token` und
    `token_store.save_credentials`) atomar mit restriktiven Permissions.

    Der Ablauf (Temp-Datei, härten, dann erst schreiben, ersetzen) steht in
    `secure_file.write_secret_bytes`: ein abgebrochener Schreibvorgang
    hinterlässt nie eine halbe Token-Datei, `chmod 0600` bzw. unter Windows
    die ACL schützen sie.
    """
    write_secret_text(os.fspath(token_path), json_text, prefix=".token-")


def write_token(creds: Any, token_path: str) -> None:
    """Persistiere Credentials vollständig (inkl. Refresh-Token) als Datei —
    der Datei-Modus, byte-gleich zum Verhalten vor #101."""
    write_token_json(creds.to_json(), token_path)


def read_granted_scopes(token_path: str) -> list[str] | None:
    """Die im `token.json` tatsächlich gewährten OAuth-Scopes.

    Liefert die Liste, oder `None`, wenn die Datei fehlt, nicht lesbar ist,
    kaputtes JSON enthält oder ein `scopes`-Feld trägt, das keine Liste ist.
    Eine leere Liste heißt dagegen: Datei war lesbar, es sind keine Scopes
    vermerkt. Die Unterscheidung braucht die Anzeige im Google-Tab, um
    „noch nicht angemeldet" von „nicht lesbar" zu trennen (#120).

    Konservativ wie der ganze Token-Pfad: bei Zweifeln lieber `None` als eine
    falsche Behauptung über die gewährten Rechte.
    """
    try:
        with open(token_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    # json.load wirft nicht ValueError für non-dict-Wurzeln — z.B. [] oder "x"
    # sind syntaktisch gültig und zurückgegeben (plausibel bei
    # Teilschreibvorgängen, Plattenfehlern oder manueller Bearbeitung).
    # .get() wirft auf ihnen AttributeError; das konservativ abfangen.
    if not isinstance(data, dict):
        return None
    scopes = data.get("scopes")
    if scopes is None:
        return []
    if not isinstance(scopes, list):
        return None
    return scopes


REAUTH_REQUIRED_MSG = "Kein gültiger Google-Token — Anmeldung erforderlich."
"""Fehlertext der Service-Builder, wenn sie ohne Klick keinen Consent starten
dürfen (Xveyn#129). Ein Wert für beide Builder, weil die Sync-Flows den Fehler
teils nur als `str(e)` weiterreichen — `sync_orchestrator.classify_sync_error`
erkennt den Auth-Fall dann allein an diesem Text."""

KEYRING_UNAVAILABLE_MSG = (
    "Der Schlüsselbund des Betriebssystems ist nicht erreichbar — dort liegt "
    "die Google-Anmeldung.")
"""Fehlertext, wenn der Refresh-Token im Schlüsselbund liegt, dieser aber
nicht antwortet. Wie `REAUTH_REQUIRED_MSG` als Text erkennbar, weil
Sync-Flows Fehler teils nur als `str(e)` weiterreichen."""

REFRESH_TOKEN_LOCATION = "refresh_token_location"
"""Feld in token.json: `"keyring"`, wenn der Refresh-Token im Schlüsselbund
liegt. Fehlt es (Alt-Format), liegt er in der Datei (#101)."""

REFRESH_TOKEN_KEY = "refresh_token_key"
"""Feld in token.json: Schlüssel des Eintrags im Schlüsselbund. In der Datei
statt aus dem Pfad abgeleitet — ein verschobener Datenordner (Junction,
8.3-Name, Backup) behält so seinen Token."""


class TokenKeyringUnavailable(Exception):
    """Der Refresh-Token liegt im Schlüsselbund, der aber nicht antwortet.

    Kein Auth-Fehler: der Token ist nicht ungültig, nur gerade nicht lesbar.
    Aufrufer starten deshalb KEINEN Consent-Flow (Xveyn#129) und fassen
    token.json nicht an."""

    def __init__(self) -> None:
        super().__init__(KEYRING_UNAVAILABLE_MSG)


KEYRING_UNAVAILABLE_TITLE = "Schlüsselbund nicht erreichbar"
KEYRING_UNAVAILABLE_HINT = (
    "Die Google-Anmeldung liegt im Schlüsselbund des Betriebssystems, und der "
    "antwortet gerade nicht (gesperrt oder nicht gestartet).\n\nBitte "
    "entsperre ihn und versuche es erneut.")
"""Titel und Text der themed Meldung für `TokenKeyringUnavailable` — ein
bekannter Fehler, also kurz und ohne Traceback (Konvention „bekannt-themed /
unerwartet-nativ"). Eine Quelle für Sync-Meldungen und Einstellungsdialog."""


CONSENT_TIMEOUT_SECONDS = 300
CONSENT_ABORTED_TITLE = "Anmeldung nicht abgeschlossen"
CONSENT_ABORTED_MSG = (
    "Die Google-Anmeldung im Browser wurde nicht abgeschlossen. "
    "Bitte versuche es erneut.")


class ConsentAborted(Exception):
    """Die Google-Anmeldung im Browser wurde abgelehnt oder nicht innerhalb
    von `CONSENT_TIMEOUT_SECONDS` abgeschlossen."""

    def __init__(self) -> None:
        super().__init__(CONSENT_ABORTED_MSG)


def run_consent_flow(flow: Any) -> Any:
    """Führt den Consent-Flow im Browser aus und liefert die Credentials.

    Wartet höchstens `CONSENT_TIMEOUT_SECONDS` auf die erste Verbindung des
    Browsers, gehört also in einen Worker. Ohne Zeitlimit wartete ein
    geschlossenes Browserfenster für immer.
    Wirft `ConsentAborted`, wenn die Anmeldung nicht zustande kam."""
    from google_auth_oauthlib.flow import WSGITimeoutError
    from oauthlib.oauth2 import AccessDeniedError

    try:
        return flow.run_local_server(
            port=0, timeout_seconds=CONSENT_TIMEOUT_SECONDS)
    # Nicht `AttributeError`, von dem `WSGITimeoutError` erbt: ein echter
    # Programmfehler soll sichtbar bleiben.
    except (WSGITimeoutError, AccessDeniedError) as e:
        raise ConsentAborted() from e


def is_keyring_unavailable(error: object) -> bool:
    """Ist `error` (Exception oder deren Text) der Schlüsselbund-Ausfall?

    Auch am Text erkennbar, weil die Kompaktierung und Sync-Flows Fehler nur
    als `str(e)` weiterreichen."""
    return (isinstance(error, TokenKeyringUnavailable)
            or (error is not None and KEYRING_UNAVAILABLE_MSG in str(error)))


def new_token_keyring_key() -> str:
    """Neuer, eindeutiger Schlüssel für den Refresh-Token. Eindeutig statt
    fest: zwei Datenverzeichnisse desselben OS-Nutzers (Dev-Instanz neben
    der Installation) dürfen sich keinen Eintrag teilen."""
    return f"google-oauth:{uuid.uuid4().hex}"


def read_token_meta(token_path: str) -> dict[str, Any] | None:
    """Inhalt von token.json als Dict, oder None (fehlt/unlesbar/kein Dict)."""
    try:
        with open(token_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def token_in_keyring(meta: dict[str, Any] | None) -> bool:
    """Liegt der Refresh-Token laut `meta` im Schlüsselbund?"""
    return isinstance(meta, dict) and meta.get(REFRESH_TOKEN_LOCATION) == "keyring"


def forget_token(token_path: str) -> None:
    """Löscht token.json und — sobald die Datei einen `refresh_token_key`
    trägt — den Eintrag im Schlüsselbund. Ohne das zweite blieben nach
    „Google neu verbinden" oder einem Scope-Upgrade verwaiste Einträge stehen.

    Maßgeblich ist der Schlüssel, nicht `refresh_token_location`: nach einem
    Datei-Fallback (`token_store.save_credentials`, Schlüsselbund fiel beim
    Schreiben aus) steht der Token wieder in der Datei, unter dem Schlüssel
    liegt aber noch der alte Eintrag. Der Schlüssel ist eine App-eigene uuid —
    nur diese App schreibt ihn.

    Der Eintrag geht auch dann, wenn die Datei sich nicht löschen lässt
    (gesperrt): sie zeigt danach auf einen fehlenden Eintrag, was
    `token_store.load_credentials` als „neu anmelden" liest — genau das,
    was beide Aufrufer ohnehin wollen. Der Löschfehler selbst wird
    weitergereicht."""
    with TOKEN_LOCK:
        meta = read_token_meta(token_path)
        key = meta.get(REFRESH_TOKEN_KEY) if meta is not None else None
        try:
            os.remove(token_path)
        except FileNotFoundError:
            pass
        finally:
            if isinstance(key, str) and key:
                keyring_store.remove(key)


def token_lacks_scopes(token_path: str, scopes: Collection[str]) -> bool:
    """True, wenn `token.json` lesbar ist und nicht alle `scopes` gewährt.

    Bei Lesefehlern (kein/defektes JSON) konservativ `False`: ein womöglich
    gültiger Token gilt nicht als unzureichend."""
    granted = read_granted_scopes(token_path)
    if granted is None:
        return False
    return not set(scopes).issubset(set(granted))


def discard_token_for_scope_upgrade(token_path: str,
                                    scopes: Collection[str]) -> bool:
    """Erzwinge einen frischen OAuth-Flow, wenn der gespeicherte Token nicht
    alle angeforderten `scopes` abdeckt (typisch nach einem Feature-Update).

    Deckt der Token die Scopes nicht ab, wird die Token-Datei gelöscht und
    `True` geliefert — die aufrufende Seite setzt dann `creds = None` und
    durchläuft den vollen Consent. Andernfalls `False`.

    Nur aufrufen, wenn der Consent **unmittelbar** folgt: ohne ihn bliebe gar
    kein Token zurück (Xveyn#129). Nicht-interaktive Pfade fragen
    `token_lacks_scopes` und melden den Auth-Fall.

    Bei Lesefehlern (kein/defektes JSON) konservativ `False`: der Token bleibt
    unangetastet, statt einen womöglich gültigen Token wegzuwerfen.
    """
    if not token_lacks_scopes(token_path, scopes):
        return False

    try:
        forget_token(token_path)
    except OSError:
        # Wie zuvor: ein Löschfehler (gesperrte Datei) darf den Consent, der
        # unmittelbar folgt, nicht verhindern — der schreibt token.json neu.
        log.debug("token.json ließ sich nicht löschen", exc_info=True)
    return True
