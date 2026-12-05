# src/stale_temps.py
# pyright: reportOptionalMemberAccess=true
"""Räumt beim Start Temp-Reste abgestürzter Schreibvorgänge im Datenordner ab (#572).

Stirbt ein Schreiber zwischen `mkstemp` und `os.replace`, bleibt seine Temp-Datei mit dem ganzen
Stand liegen (Sync-Doc samt Krankheitstagen, Secrets im Klartext). Die Muster sind die von
„Entfernen“ und Uninstaller (`removal.CREDENTIAL_TEMP_PATTERNS`/`USER_DATA_TEMP_PATTERNS`). Sie sind
breiter als die Namen der Schreiber; weil hier niemand ausdrücklich „löschen“ gesagt hat, zählt nur
ein Name, den ein Schreiber auch anlegt (`*` = die acht Zeichen von `mkstemp`).

Gelöscht wird nur, was älter als `MIN_AGE_SECONDS` ist: ohne Single-Instance-Guard kann eine andere
Instanz gerade schreiben (Skalierungs-Neustart und Beenden geben ihn frei, bevor die alte Instanz
endet; ein fremd belegter Port startet ganz ohne), und unter POSIX ließe sich deren offene Temp-Datei
löschen. Der Name `tmp????????.tmp` des Journals vor #550 ist allgemein (unter Windows ist der
Datenordner der Programmordner); er zählt nur, wenn die Datei wie ein Sync-Doc beginnt.
"""
from __future__ import annotations

import glob
import logging
import os
import re
import stat
import time

from src.removal import CREDENTIAL_TEMP_PATTERNS, LEGACY_JOURNAL_TEMP_PATTERN, USER_DATA_TEMP_PATTERNS

log = logging.getLogger(__name__)

MIN_AGE_SECONDS = 600

_RANDOM_CHAR = "[a-z0-9_]"          # Alphabet der Namen von `tempfile.mkstemp`
# Das Journal schreibt Ergebnisse von `sync.merge`, deren erster Schlüssel `schema_version` ist. Der
# Anfang genügt: auch eine beim Absturz abgebrochene Datei trägt ihn.
_SYNC_DOC_HEAD = re.compile(rb'\A\s*\{\s*"schema_version"\s*:')
_HEAD_BYTES = 64


def sweep(base_path: str, *, now: float | None = None) -> int:
    """Löscht in `base_path` die Temp-Reste, die älter als `MIN_AGE_SECONDS` sind, und liefert ihre
    Zahl. Wirft keinen `OSError`: was sich nicht prüfen oder löschen lässt, bleibt bis zum nächsten
    Start liegen. Das Log nennt Anzahlen, keine Namen."""
    now = time.time() if now is None else now
    removed = failed = 0
    for path, legacy in _candidates(base_path):
        try:
            if not _is_stale(path, legacy, now):
                continue
            os.remove(path)
        except FileNotFoundError:
            continue
        except OSError:
            failed += 1
            continue
        removed += 1
    if removed:
        log.info("%d liegengebliebene Temp-Datei(en) entfernt", removed)
    if failed:
        log.warning("%d liegengebliebene Temp-Datei(en) ließen sich nicht entfernen", failed)
    return removed


def _writer_name(pattern: str) -> re.Pattern[str]:
    """Die Namen, die ein Schreiber hinter `pattern` anlegt: `*` sind die acht Zeichen von `mkstemp`,
    `?` eines davon, und `<datei>.*tmp` deckt zusätzlich den festen Namen `<datei>.tmp` ab."""
    regex = re.escape(pattern)
    regex = regex.replace(r"\.\*tmp", rf"(?:\.{_RANDOM_CHAR}{{8}})?\.tmp")
    regex = regex.replace(r"\*", f"{_RANDOM_CHAR}{{8}}").replace(r"\?", _RANDOM_CHAR)
    return re.compile(regex)


def _candidates(base_path: str) -> list[tuple[str, bool]]:
    """Pfade mit dem Namen eines Schreibers, je mit der Angabe, ob es das Altlast-Muster ist."""
    root = glob.escape(base_path)
    found: dict[str, bool] = {}
    for pattern in (*CREDENTIAL_TEMP_PATTERNS, *USER_DATA_TEMP_PATTERNS):
        name = _writer_name(pattern)
        for path in glob.glob(os.path.join(root, pattern)):
            if name.fullmatch(os.path.basename(path)):
                found.setdefault(path, pattern == LEGACY_JOURNAL_TEMP_PATTERN)
    return sorted(found.items())


def _is_stale(path: str, legacy: bool, now: float) -> bool:
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        return False
    # Eine Änderungszeit in der Zukunft (verstellte Uhr) gilt als jung.
    if now - info.st_mtime <= MIN_AGE_SECONDS:
        return False
    return not legacy or _starts_like_sync_doc(path)


def _starts_like_sync_doc(path: str) -> bool:
    """Ob die Datei wie ein Sync-Doc beginnt. Eine nicht lesbare Datei gilt als fremd: sonst meldete
    jeder Start einen Fehlschlag für eine Datei, die vielleicht gar nicht von der App stammt."""
    try:
        with open(path, "rb") as f:
            head = f.read(_HEAD_BYTES)
    except OSError:
        return False
    return _SYNC_DOC_HEAD.match(head) is not None
