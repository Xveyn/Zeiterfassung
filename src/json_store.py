# src/json_store.py
# pyright: reportOptionalMemberAccess=true
"""Gemeinsame Persistenz-Mechanik der lokalen JSON-Stores.

Zwei Regeln stehen hier, und zwar nur hier — als Kopien in jedem Store
vergäße die nächste irgendwann das `fsync`:

- **N1 (Durability):** `fsync` VOR `os.replace`. Ohne den fsync kann das
  Rename durabel sein, während die Datenblöcke noch im OS-Cache stehen — nach
  einem Stromausfall läge dann eine leere oder halbe Datei am Zielnamen.
- **N4 (Quarantäne):** eine unparsebare Datei wird nicht kommentarlos
  verworfen, sondern nach `<name>.corrupt-<stamp>` verschoben und geloggt.
  Der Nutzer verliert seine Daten damit nicht unwiederbringlich. Von den
  `.corrupt-*`-Dateien einer Datei bleiben die neuesten `KEEP_BACKUPS`.

Dazu die Reparatur beim Laden (`LoadRepair`, #486): erst sichern, dann den
reparierten Stand zurückschreiben, ohne Sicherung nie schreiben.

**Bewusst NICHT hier:**

- `settings.py::_quarantine_corrupt` bleibt eigen: es quarantäniert auch bei
  einem nicht-Dict-Toplevel und **schluckt** einen fehlgeschlagenen Rename,
  damit der Start mit Defaults weiterläuft. Die Stores hier lassen den
  `OSError` bewusst hochlaufen.
- `sync_journal.py::_atomic_write_json` ist die Crash-Recovery-Schicht selbst
  (`tempfile.mkstemp`, Aufräumen bei `BaseException`) und wird nicht mit
  umgestellt.
- `webhook_store.py`/`oauth_utils.py`/`single_instance.py` schreiben Secrets und
  brauchen zusätzlich ACL-Härtung plus Rename-Retry (siehe `secure_file.py`).
"""

import datetime
import filecmp
import glob
import json
import logging
import os
import shutil
import tempfile
from typing import Any, Callable, NamedTuple

KEEP_BACKUPS = 5     # so viele `<datei>.corrupt-*` bleiben liegen, ältere räumt `backup_corrupt` weg

log = logging.getLogger(__name__)


def atomic_write_json(path: str, obj: Any) -> None:
    """Schreibt `obj` als JSON atomar und durable nach `path`.

    Temp-Datei neben dem Ziel → `flush` + `fsync` (N1) → `os.replace`.
    Scheitert das Rename, wird die Temp-Datei entfernt und der `OSError`
    weitergereicht: der Aufrufer soll den fehlgeschlagenen Save sehen, und die
    bestehende Zieldatei bleibt unangetastet.

    `indent=2` ist bewusst fest verdrahtet: alle vier Stores schreiben
    menschenlesbar (die Dateien liegen im Datenverzeichnis des Nutzers und
    werden im Support-Fall gelesen). Wer eine kompakte Variante braucht,
    ergänzt sie mit dem ersten echten Aufrufer.

    Die Temp-Datei hat einen eigenen Namen je Aufruf (`mkstemp`), kein festes
    `<ziel>.tmp`: eine liegengebliebene Leiche oder ein paralleler Schreiber
    kann den Save so nicht blockieren. Unter POSIX legt `mkstemp` sie mit
    0600 an, die Zieldatei erbt das — für Nutzerdaten gewollt.
    """
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(
        dir=directory, prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
            # N1: fsync vor os.replace — sonst kann das Rename durabel sein, die
            # Datenblöcke aber noch im OS-Cache (Stromausfall → leere/halbe Datei).
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        # Aufräumen und weiterwerfen — auch wenn schon json.dump scheitert
        # (nicht serialisierbarer Wert) oder der Nutzer abbricht. Die
        # Zieldatei ist in jedem dieser Fälle unangetastet.
        try:
            os.remove(tmp)
        except OSError:
            log.debug("Temp-Datei ließ sich nicht entfernen", exc_info=True)
        raise
    _fsync_directory(directory)


def _fsync_directory(directory: str) -> None:
    """Macht unter POSIX das Rename selbst durabel: erst ein fsync auf das
    Verzeichnis schreibt den neuen Verzeichniseintrag weg. Windows kennt
    kein fsync auf Verzeichnis-Handles (NTFS journalisiert das Rename).
    Best-Effort — manche Dateisysteme lehnen das ab; der Save ist dann so
    durabel wie zuvor, gescheitert ist er nicht."""
    if os.name == "nt":
        return
    try:
        dir_fd = os.open(directory, os.O_RDONLY)
    except OSError:
        log.debug("Verzeichnis für fsync nicht zu öffnen", exc_info=True)
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        log.debug("fsync auf das Verzeichnis abgelehnt", exc_info=True)
    finally:
        os.close(dir_fd)


def quarantine_corrupt(path: str, reason: str = "JSON nicht parsebar") -> str:
    """Verschiebt eine unbrauchbare Datei nach `<name>.corrupt-<stamp>` (N4)
    und loggt das. Liefert den Zielpfad. `reason` steht in der Logzeile (Standard:
    unparsebar; „Top-Level ist eine Liste“ ist ebenso gültiges JSON, aber kein
    Store). Ein fehlschlagender Rename läuft als `OSError` hoch — hier ist er
    nicht harmlos: die Datei bliebe unlesbar liegen und der nächste Start liefe
    erneut hinein.
    """
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = f"{path}.corrupt-{stamp}"
    os.replace(path, target)
    logging.getLogger(__name__).warning(
        "%s korrupt (%s) — nach %s in Quarantäne verschoben, starte leer",
        os.path.basename(path), reason, os.path.basename(target),
    )
    return target


def backup_corrupt(path: str, reason: str) -> str:
    """Kopiert eine Datei, die gleich repariert wird, nach `<name>.corrupt-<stamp>`
    (anders als `quarantine_corrupt` bleibt das Original liegen) und loggt das.
    Liefert den Zielpfad. `OSError` läuft hoch: ohne Sicherung repariert der
    Aufrufer nicht, damit nichts still verloren geht. Liegt schon eine Sicherung mit
    **gleichem Inhalt** daneben, wird sie wiederverwendet: gelingt das Zurückschreiben der
    Reparatur nicht, fände sonst jeder Start dasselbe vor und legte jedes Mal eine volle
    Kopie des Stores an."""
    for existing in sorted(glob.glob(glob.escape(path) + ".corrupt-*")):
        if filecmp.cmp(path, existing, shallow=False):
            logging.getLogger(__name__).warning(
                "%s enthält Unbrauchbares (%s) — identische Sicherung %s liegt schon da",
                os.path.basename(path), reason, os.path.basename(existing),
            )
            return existing
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = f"{path}.corrupt-{stamp}"
    # Zwei verschiedene Vorfälle in derselben Sekunde dürfen sich nicht überschreiben.
    counter = 1
    while os.path.exists(target):
        target = f"{path}.corrupt-{stamp}-{counter}"
        counter += 1
    shutil.copy2(path, target)
    logging.getLogger(__name__).warning(
        "%s enthält Unbrauchbares (%s) — Sicherung nach %s, der Rest wird repariert",
        os.path.basename(path), reason, os.path.basename(target),
    )
    _rotate_backups(path, keep=target)
    return target


def _rotate_backups(path: str, keep: str) -> None:
    """Behält die neuesten `KEEP_BACKUPS` Dateien `<path>.corrupt-*` (Stempel sortieren
    lexikografisch = zeitlich), `keep` immer. Ohne Obergrenze sammelten sich volle
    Kopien des Stores an. Jede entfernte Datei steht im Log: Quarantäne-Dateien
    (`quarantine_corrupt`) tragen dasselbe Muster, und nichts darf ohne Spur gehen."""
    found = sorted(glob.glob(glob.escape(path) + ".corrupt-*"))
    for old in [f for f in found if f != keep][:max(0, len(found) - KEEP_BACKUPS)]:
        try:
            os.remove(old)
        except OSError:
            logging.getLogger(__name__).warning(
                "Alte Sicherung %s ließ sich nicht entfernen", os.path.basename(old), exc_info=True)
        else:
            logging.getLogger(__name__).warning(
                "Alte Sicherung %s entfernt (es bleiben die neuesten %d)",
                os.path.basename(old), KEEP_BACKUPS)


def has_surrogate(text: str) -> bool:
    """Ein Lone Surrogate (JSON-Escape `\\ud800`) lädt als `str`, lässt sich aber nicht als
    UTF-8 schreiben: jeder spätere Schreibvorgang des Stores scheiterte daran."""
    return any("\ud800" <= ch <= "\udfff" for ch in text)


def scrub_surrogates(value: Any) -> Any:
    """Kopie von `value` ohne Lone Surrogate in Texten (auch in Schlüsseln)."""
    if isinstance(value, str):
        return "".join(ch for ch in value if not "\ud800" <= ch <= "\udfff") if has_surrogate(value) else value
    if isinstance(value, list):
        return [scrub_surrogates(item) for item in value]
    if isinstance(value, dict):
        return {scrub_surrogates(k): scrub_surrogates(v) for k, v in value.items()}
    return value


def same_json(a: Any, b: Any) -> bool:
    """Gleich, wie sie in der Datei stünden: anders als `==` unterscheidet das `30.0` von `30`
    und `true` von `1`. Für die Frage, ob eine Reparatur etwas geändert hat."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class RepairNotice(NamedTuple):
    """Was eine Lade-Reparatur verworfen hat und wo die unveränderte Kopie liegt
    (`None`: keine Sicherung möglich). Die App zeigt das einmal an."""
    problems: str
    backup_path: str | None


class LoadRepair:
    """Laden, Sichern und Zurückschreiben einer Store-Datei, je Store ein Exemplar.

    `load_object` lädt und legt eine unbrauchbare Datei (unparsebar, Top-Level kein
    Objekt) mit Hinweis in Quarantäne. `heal` sichert eine beim Laden reparierte Datei
    und schreibt dann über `write` zurück — sonst fände jeder Start dasselbe vor. Ohne
    Sicherung schreibt es nicht (nichts geht still verloren); der reparierte Stand gilt
    dann nur im Speicher, und jeder Schreibvorgang des Stores läuft über `write`, das
    die Sicherung zuerst nachholt. Läuft im single-threaded Boot (`load_object`,
    `heal`) bzw. unter dem Lock des Stores (`write`)."""

    def __init__(self, path: str) -> None:
        self._path = path
        self._pending: str | None = None      # Grund der noch fehlenden Sicherung
        self._warned = False
        self.notice: RepairNotice | None = None

    def load_object(self) -> dict[str, Any] | None:
        """Das Objekt der Datei, oder `None` (fehlt, `null`, oder unbrauchbar und dann
        nach `<name>.corrupt-<stamp>` verschoben, mit Hinweis). Ein gescheitertes
        Verschieben läuft als `OSError` hoch (`quarantine_corrupt`)."""
        data, target = _read_or_quarantine(self._path)
        if data is not None and not isinstance(data, dict):
            target = quarantine_corrupt(
                self._path, f"Top-Level ist {type(data).__name__}, erwartet ein Objekt")
            data = None
        if target is not None:
            self.notice = RepairNotice(
                "Datei nicht lesbar, vollständig zur Seite gelegt; gestartet ohne diese Daten",
                target)
        return data

    def heal(self, problems: str, write: Callable[[], None]) -> None:
        name = os.path.basename(self._path)
        try:
            backup_path = backup_corrupt(self._path, problems)
        except OSError:
            self.notice = RepairNotice(problems, None)
            self._pending = problems
            log.warning("%s: Reparatur nicht auf die Platte geschrieben (keine Sicherung "
                        "möglich), der Stand gilt nur im Speicher", name, exc_info=True)
            return
        self.notice = RepairNotice(problems, backup_path)
        try:
            write()
        except (OSError, ValueError):
            # ValueError: ein Wert, der sich nicht als UTF-8 schreiben lässt
            # (UnicodeEncodeError) — das darf den Start nicht kosten.
            log.warning("%s: Reparatur nicht auf die Platte geschrieben, der Stand "
                        "gilt nur im Speicher", name, exc_info=True)

    def write(self, do_write: Callable[[], None]) -> None:
        """Schreibt über `do_write`. Hat beim Laden die Sicherung gefehlt, steht der Müll
        noch in der Datei und würde ohne Spur überschrieben: Sicherung vorher erneut
        versuchen, sonst einmal im Log sagen, dass ohne geschrieben wird. Offen bleibt
        sie, bis gesichert oder die Datei tatsächlich überschrieben ist."""
        if self._pending is not None:
            try:
                backup_corrupt(self._path, self._pending)
                self._pending = None
            except OSError:
                if not self._warned:
                    self._warned = True
                    log.warning("%s: Schreiben ohne Sicherung — verworfen wird: %s",
                                os.path.basename(self._path), self._pending, exc_info=True)
        do_write()
        self._pending = None


def _read_or_quarantine(path: str) -> tuple[Any, str | None]:
    """(Inhalt, Quarantäne-Pfad): `(None, None)` ohne Datei, `(None, Pfad)` bei
    unparsebarer Datei, die dorthin verschoben wurde."""
    if not os.path.exists(path):
        return None, None
    try:
        with open(path, "r", encoding="utf-8-sig") as f:    # BOM: Windows-Editor
            return json.load(f), None
    except (json.JSONDecodeError, ValueError):
        return None, quarantine_corrupt(path)


def load_json_or_quarantine(path: str) -> Any:
    """Lädt `path` als JSON.

    Liefert `None`, wenn die Datei fehlt oder unparsebar war (dann wurde sie
    über `quarantine_corrupt` weggeräumt). Der Aufrufer setzt daraufhin seinen
    leeren Startzustand — welcher das ist, weiß nur er (`{}`, `[]`, Defaults).

    `None` deckt auch den Fall ab, dass die Datei gültiges JSON, aber `null`
    enthält — sonst landete es ungeprüft im Store.
    """
    return _read_or_quarantine(path)[0]
