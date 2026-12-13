# pyright: reportOptionalMemberAccess=true
"""Crash-Recovery für `sync.apply_merged_doc` (Audit M6).

`apply_merged_doc` schreibt das Merge-Ergebnis nacheinander in mehrere Stores. Jeder
Write ist atomar, die **Sequenz** nicht: bricht sie ab (Absturz, gesperrte Datei),
passen die Stores nicht zusammen. Deshalb liegt das ganze `merged_doc` vorher durabel
(`fsync`) im Journal und wird nach dem letzten Write gelöscht.

Liegt beim Start noch ein Journal, führt `recover_pending_apply` es mit `sync.merge` in
den lokalen Stand. **Nie ersetzen:** die App kann nach einem abgebrochenen Apply oder
einem nicht löschbaren Journal weitergelaufen sein, und was seither erfasst wurde, ist
neuer als das Journal (#638). Ohne neuere Eingaben ergibt der Merge das Ergebnis des
vollständigen Applys.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
import logging
import os
import tempfile

from src import sync

if TYPE_CHECKING:  # nur für die Signaturen
    from src.conflicts_store import ConflictsStore
    from src.settings import Settings
    from src.sick_days import SickStore
    from src.storage import Storage

_log = logging.getLogger(__name__)

JOURNAL_FILENAME = "sync-apply.journal"

# Ein `last_pull_at` vor jedem Stempel, s. `recover_pending_apply`.
_BEFORE_EVERY_PULL = "0"


def _atomic_write_json(path: str, obj: Any) -> None:
    """Schreibt `obj` als JSON atomar + durable (fsync vor replace). Ohne den
    fsync könnte das Rename durabel sein, der Inhalt aber noch im OS-Cache —
    dann wäre das Journal beim Recovery leer/kurz (der Fall, gegen den es
    schützt)."""
    directory = os.path.dirname(path) or "."
    # Präfix mit dem Zielnamen: bleibt die Temp-Datei nach einem Absturz liegen (sie trägt das ganze
    # Sync-Doc samt Krankheitstagen), finden der nächste Start (`stale_temps`, #572), „Entfernen“ und
    # Uninstaller sie über `<ziel>.*tmp` (#550).
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def apply_merged_doc_journaled(merged_doc: dict[str, Any], storage: Storage,
                               settings: Settings,
                               conflicts_store: ConflictsStore,
                               journal_path: str,
                               sick_store: SickStore | None = None) -> None:
    """Wie `sync.apply_merged_doc`, aber über das Journal abgesichert (M6). Lässt es sich
    danach nicht löschen, ist das kein Fehler: angewandt ist alles, und der nächste Start
    führt es ohne Wirkung noch einmal zusammen."""
    _atomic_write_json(journal_path, merged_doc)
    sync.apply_merged_doc(merged_doc, storage, settings, conflicts_store,
                          sick_store=sick_store)
    _discard(journal_path)


def recover_pending_apply(journal_path: str, storage: Storage, settings: Settings,
                          conflicts_store: ConflictsStore,
                          sick_store: SickStore | None = None) -> bool:
    """Holt einen abgebrochenen Apply nach; `True`, wenn ein Journal eingeflossen ist. Beim
    Start vor den Sync-Threads aufrufen (single-threaded, kein Lock).

    Wirft `OSError`, wenn Journal oder ein Store nicht zugänglich ist; das Journal bleibt
    dann liegen, ein weiterer Aufruf ist gefahrlos. Verworfen wird nur ein Journal, das
    kein Sync-Doc ist."""
    if not os.path.exists(journal_path):
        return False
    try:
        with open(journal_path, "r", encoding="utf-8") as f:
            journal_doc = json.load(f)
    except ValueError:
        ok, reason = False, "kein gültiges JSON"
    else:
        ok, reason = sync.validate_remote_doc(journal_doc)
    if not ok:
        _log.warning("Sync-Apply-Journal unbrauchbar (%s) — verworfen, der nächste Abgleich "
                     "gleicht die Stores an", reason)
        _discard(journal_path)
        return False

    _log.warning("Unvollständiger Sync-Apply gefunden — hole ihn nach (M6-Recovery)")
    local_doc = sync.build_local_doc(storage, settings, conflicts_store, sick_store=sick_store)
    # Der lokale Stand steckt schon im Journal. Fehlt dort ein Tag, der älter ist als das
    # Watermark, ist er gelöscht und keine neue Eingabe: die Self-Heal-Regel des Merges
    # (letzter Pull vor dem Watermark) muss deshalb immer greifen.
    merged = sync.merge(local_doc, journal_doc, _BEFORE_EVERY_PULL)
    # Eine Eingabe nach dem Journal ist kein Konflikt. Was wirklich auseinanderläuft, steht
    # schon im Journal oder fällt beim nächsten Abgleich mit der Gegenseite auf.
    known = {c["id"] for doc in (local_doc, journal_doc) for c in doc.get("conflicts", [])}
    merged["conflicts"] = [c for c in merged["conflicts"] if c["id"] in known]
    sync.apply_merged_doc(merged, storage, settings, conflicts_store, sick_store=sick_store)
    _discard(journal_path)
    return True


def _discard(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        _log.warning("Sync-Apply-Journal nicht löschbar — der nächste Start führt es noch einmal "
                     "zusammen", exc_info=True)
