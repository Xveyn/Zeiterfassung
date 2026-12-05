"""Tests der gemeinsamen Store-Mechanik (R2).

Die beiden Invarianten N1 (fsync vor replace) und N4 (Quarantäne statt
stillem Verwerfen) lagen vorher in vier bzw. drei Kopien und wurden je Store
mitgetestet. Sie stehen jetzt an einer Stelle — und werden hier direkt
geprüft, statt nur indirekt über die Stores.
"""

import json
import logging
import os
from unittest import mock

import pytest

from src import json_store
from src.json_store import (
    KEEP_BACKUPS, LoadRepair, RepairNotice, atomic_write_json, backup_corrupt, has_surrogate,
    load_json_or_quarantine, quarantine_corrupt, same_json, scrub_surrogates,
)


# --- atomic_write_json ----------------------------------------------------

def test_write_roundtrip(tmp_path):
    path = str(tmp_path / "t.json")
    atomic_write_json(path, {"a": 1, "text": "Grüße"})
    with open(path, encoding="utf-8") as f:
        assert json.load(f) == {"a": 1, "text": "Grüße"}


def test_write_keeps_umlauts_unescaped(tmp_path):
    """ensure_ascii=False: die Dateien sollen im Support-Fall lesbar sein."""
    path = str(tmp_path / "t.json")
    atomic_write_json(path, {"k": "Zeiterfassung für Mär"})
    assert "für Mär" in (tmp_path / "t.json").read_text(encoding="utf-8")


def test_fsync_happens_before_replace(tmp_path, monkeypatch):
    """N1: Das Rename darf erst durabel werden, wenn die Datenblöcke es sind.
    Geprüft wird die Reihenfolge, nicht nur das Vorkommen beider Aufrufe."""
    calls = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (calls.append("fsync"), real_fsync(fd))[0])
    monkeypatch.setattr(
        os, "replace", lambda a, b: (calls.append("replace"), real_replace(a, b))[0])

    atomic_write_json(str(tmp_path / "t.json"), {"a": 1})

    # Unter POSIX folgt nach dem Rename noch der fsync des Verzeichnisses —
    # entscheidend ist, dass die Datei VOR dem Rename gesynct ist.
    assert calls[:2] == ["fsync", "replace"]


def test_failed_dump_leaves_target_and_no_temp_file(tmp_path):
    """Scheitert schon das Serialisieren, bleibt die alte Datei unangetastet
    und keine halbe Temp-Datei liegen."""
    path = tmp_path / "t.json"
    atomic_write_json(str(path), {"stand": "alt"})
    original = path.read_bytes()

    with pytest.raises(TypeError):
        atomic_write_json(str(path), {"nicht": object()})

    assert path.read_bytes() == original
    assert [p.name for p in tmp_path.iterdir()] == ["t.json"]


def test_temp_name_is_unique_per_write(tmp_path):
    """Kein fester `<ziel>.tmp`: liegt dort etwas (Leiche eines alten Laufs,
    paralleler Schreiber), darf das den Save nicht verhindern."""
    path = tmp_path / "t.json"
    (tmp_path / "t.json.tmp").mkdir()

    atomic_write_json(str(path), {"a": 1})

    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}


@pytest.mark.skipif(os.name == "nt", reason="Verzeichnis-fsync nur unter POSIX")
def test_directory_is_synced_after_replace_on_posix(tmp_path, monkeypatch):
    """Erst der fsync des Verzeichnisses macht das Rename selbst durabel."""
    import stat
    calls = []
    real_fsync, real_replace = os.fsync, os.replace

    def fsync(fd):
        calls.append("fsync-dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "fsync")
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(
        os, "replace", lambda a, b: (calls.append("replace"), real_replace(a, b))[0])

    atomic_write_json(str(tmp_path / "t.json"), {"a": 1})

    assert calls == ["fsync", "replace", "fsync-dir"]


def test_replace_error_removes_tmp_and_reraises(tmp_path):
    """Scheitert das Rename, darf weder eine Temp-Leiche liegenbleiben noch
    der Fehler verschluckt werden — der Aufrufer muss den Save scheitern
    sehen, die alte Datei bleibt unangetastet."""
    path = tmp_path / "t.json"
    atomic_write_json(str(path), {"stand": "alt"})
    original = path.read_bytes()

    with mock.patch("os.replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            atomic_write_json(str(path), {"stand": "neu"})

    assert path.read_bytes() == original
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


# --- quarantine_corrupt ---------------------------------------------------

def test_quarantine_moves_file_and_logs(tmp_path, caplog):
    path = tmp_path / "kaputt.json"
    path.write_text("{ das ist kein JSON", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        target = quarantine_corrupt(str(path))

    assert not path.exists()
    assert os.path.exists(target)
    assert os.path.basename(target).startswith("kaputt.json.corrupt-")
    assert any("Quarantäne" in r.message for r in caplog.records)


def test_quarantine_preserves_content(tmp_path):
    """N4 rettet die Daten — der Nutzer soll die Datei noch retten können."""
    path = tmp_path / "kaputt.json"
    path.write_text("halb geschriebene Nutzdaten", encoding="utf-8")

    target = quarantine_corrupt(str(path))

    with open(target, encoding="utf-8") as f:
        assert f.read() == "halb geschriebene Nutzdaten"

def test_quarantine_names_the_reason_in_the_log(tmp_path, caplog):
    path = tmp_path / "liste.json"
    path.write_text("[]", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        quarantine_corrupt(str(path), "Top-Level ist list, erwartet ein Objekt")

    assert "Top-Level ist list" in caplog.text
    assert "JSON nicht parsebar" not in caplog.text


def test_quarantine_default_reason_is_unchanged(tmp_path, caplog):
    path = tmp_path / "kaputt.json"
    path.write_text("{", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        quarantine_corrupt(str(path))
    assert "JSON nicht parsebar" in caplog.text


# --- backup_corrupt ---------------------------------------------------------

def test_backup_copies_and_keeps_the_original(tmp_path, caplog):
    path = tmp_path / "store.json"
    path.write_text('{"a": null}', encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        target = backup_corrupt(str(path), "1 Eintrag ohne Objektform")

    assert path.read_text(encoding="utf-8") == '{"a": null}'
    assert open(target, encoding="utf-8").read() == '{"a": null}'
    assert os.path.basename(target).startswith("store.json.corrupt-")
    assert "Sicherung" in caplog.text and "1 Eintrag ohne Objektform" in caplog.text


def test_backup_of_a_missing_file_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        backup_corrupt(str(tmp_path / "gibt-es-nicht.json"), "egal")


# --- load_json_or_quarantine ----------------------------------------------

def test_load_missing_file_returns_none(tmp_path):
    assert load_json_or_quarantine(str(tmp_path / "gibtsnicht.json")) is None


def test_load_valid_file_returns_object(tmp_path):
    path = tmp_path / "t.json"
    path.write_text('{"a": 1}', encoding="utf-8")
    assert load_json_or_quarantine(str(path)) == {"a": 1}


def test_load_corrupt_file_quarantines_and_returns_none(tmp_path):
    path = tmp_path / "t.json"
    path.write_text("{ kaputt", encoding="utf-8")

    assert load_json_or_quarantine(str(path)) is None

    assert not path.exists()
    assert [p.name for p in tmp_path.iterdir() if ".corrupt-" in p.name]


def test_load_json_null_returns_none(tmp_path):
    """Datei enthält gültiges JSON `null`. Vorher landete dieses None
    ungeprüft im `_data` des Stores und ließ die Migration mit
    AttributeError auflaufen; jetzt ist es vom Fall 'nicht vorhanden'
    nicht mehr unterscheidbar — und der Store startet leer."""
    path = tmp_path / "t.json"
    path.write_text("null", encoding="utf-8")
    assert load_json_or_quarantine(str(path)) is None


def test_backup_reuses_an_identical_earlier_backup(tmp_path):
    path = tmp_path / "store.json"
    path.write_text('{"a": null}', encoding="utf-8")
    earlier = tmp_path / "store.json.corrupt-20200101-000000"
    earlier.write_text('{"a": null}', encoding="utf-8")

    target = backup_corrupt(str(path), "egal")

    assert target == str(earlier)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["store.json", earlier.name]


def test_backup_still_copies_when_the_earlier_backup_differs(tmp_path):
    path = tmp_path / "store.json"
    path.write_text('{"a": null}', encoding="utf-8")
    (tmp_path / "store.json.corrupt-20200101-000000").write_text("anderer Inhalt", encoding="utf-8")

    target = backup_corrupt(str(path), "egal")

    assert open(target, encoding="utf-8").read() == '{"a": null}'
    assert len(list(tmp_path.glob("store.json.corrupt-*"))) == 2


class _FrozenNow:
    """`datetime.datetime` mit festgehaltener Uhr: dieselbe Sekunde, derselbe Stempel."""
    _real = json_store.datetime.datetime

    @classmethod
    def now(cls):
        return cls._real(2026, 10, 11, 12, 0, 0)


def test_two_different_incidents_in_the_same_second_keep_both_backups(tmp_path, monkeypatch):
    monkeypatch.setattr(json_store.datetime, "datetime", _FrozenNow)
    path = tmp_path / "store.json"
    path.write_text("erster Vorfall", encoding="utf-8")
    first = backup_corrupt(str(path), "egal")
    path.write_text("zweiter Vorfall", encoding="utf-8")

    second = backup_corrupt(str(path), "egal")

    assert first != second
    assert open(first, encoding="utf-8").read() == "erster Vorfall"
    assert open(second, encoding="utf-8").read() == "zweiter Vorfall"


def test_only_the_newest_backups_are_kept(tmp_path, caplog):
    path = tmp_path / "store.json"
    for day in range(1, KEEP_BACKUPS + 3):
        (tmp_path / f"store.json.corrupt-202001{day:02d}-000000").write_text(
            f"alt {day}", encoding="utf-8")
    path.write_text("neu", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        target = backup_corrupt(str(path), "egal")

    kept = sorted(p.name for p in tmp_path.glob("store.json.corrupt-*"))
    assert len(kept) == KEEP_BACKUPS
    assert os.path.basename(target) in kept                    # die frische bleibt
    assert "store.json.corrupt-20200101-000000" not in kept     # die älteste geht
    assert "store.json.corrupt-20200101-000000" in caplog.text  # und das steht im Log


def test_a_bom_file_loads_instead_of_being_quarantined(tmp_path):
    path = tmp_path / "t.json"
    path.write_bytes(b"\xef\xbb\xbf" + b'{"a": 1}')

    assert load_json_or_quarantine(str(path)) == {"a": 1}
    assert not list(tmp_path.glob("*.corrupt-*"))


# --- LoadRepair (#486) ----------------------------------------------------

def _corrupt_backups(tmp_path):
    return sorted(p for p in tmp_path.iterdir() if ".corrupt-" in p.name)


def _refuse_backup(monkeypatch):
    def refuse(*_args):
        raise OSError("Platte voll")
    monkeypatch.setattr(json_store, "backup_corrupt", refuse)


def test_heal_backs_up_the_file_before_writing_the_repair(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = LoadRepair(str(path))

    repair.heal("2 kaputte Tage", lambda: path.write_text("neu", encoding="utf-8"))

    (backup,) = _corrupt_backups(tmp_path)
    assert backup.read_text(encoding="utf-8") == "alt"
    assert path.read_text(encoding="utf-8") == "neu"
    assert repair.notice == RepairNotice("2 kaputte Tage", str(backup))


def test_heal_without_a_backup_writes_nothing_and_leaves_a_notice_without_path(
        tmp_path, monkeypatch, caplog):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = LoadRepair(str(path))
    _refuse_backup(monkeypatch)
    written = []

    with caplog.at_level(logging.WARNING):
        repair.heal("2 kaputte Tage", lambda: written.append(True))

    assert written == []
    assert repair.notice == RepairNotice("2 kaputte Tage", None)
    assert "nicht auf die Platte" in caplog.text


@pytest.mark.parametrize("error", [OSError("schreibgeschützt"), UnicodeEncodeError("utf-8", "x", 0, 1, "surrogate")])
def test_a_failing_write_after_the_backup_does_not_stop_the_start(tmp_path, error, caplog):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = LoadRepair(str(path))

    def write():
        raise error

    with caplog.at_level(logging.WARNING):
        repair.heal("1 kaputter Tag", write)

    (backup,) = _corrupt_backups(tmp_path)
    assert repair.notice == RepairNotice("1 kaputter Tag", str(backup))
    assert "nur im Speicher" in caplog.text


def _heal_without_backup(path, monkeypatch):
    repair = LoadRepair(str(path))
    _refuse_backup(monkeypatch)
    repair.heal("1 kaputter Tag", lambda: None)
    return repair


def test_write_catches_up_on_the_missing_backup_before_writing(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = _heal_without_backup(path, monkeypatch)
    monkeypatch.undo()

    repair.write(lambda: path.write_text("neu", encoding="utf-8"))
    repair.write(lambda: path.write_text("neuer", encoding="utf-8"))

    (backup,) = _corrupt_backups(tmp_path)
    assert backup.read_text(encoding="utf-8") == "alt"
    assert path.read_text(encoding="utf-8") == "neuer"


def test_write_says_once_that_it_writes_without_a_backup(tmp_path, monkeypatch, caplog):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = _heal_without_backup(path, monkeypatch)

    with caplog.at_level(logging.WARNING):
        repair.write(lambda: path.write_text("neu", encoding="utf-8"))
    assert "ohne Sicherung" in caplog.text and "1 kaputter Tag" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        repair.write(lambda: path.write_text("neuer", encoding="utf-8"))
    assert "ohne Sicherung" not in caplog.text
    assert path.read_text(encoding="utf-8") == "neuer"


def test_a_failed_write_keeps_the_missing_backup_pending(tmp_path, monkeypatch):
    """Scheitern Sicherung und Schreiben, steht der Müll noch in der Datei: der nächste
    Schreibvorgang muss die Sicherung erneut versuchen."""
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = _heal_without_backup(path, monkeypatch)

    def fail():
        raise OSError("schreibgeschützt")
    with pytest.raises(OSError):
        repair.write(fail)
    monkeypatch.undo()
    repair.write(lambda: path.write_text("neu", encoding="utf-8"))

    (backup,) = _corrupt_backups(tmp_path)
    assert backup.read_text(encoding="utf-8") == "alt"


def test_after_a_write_without_backup_the_new_state_is_never_backed_up(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = _heal_without_backup(path, monkeypatch)
    repair.write(lambda: path.write_text("neu", encoding="utf-8"))
    monkeypatch.undo()

    repair.write(lambda: path.write_text("neuer", encoding="utf-8"))

    assert _corrupt_backups(tmp_path) == []


def test_write_without_a_repair_only_writes(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("alt", encoding="utf-8")
    repair = LoadRepair(str(path))

    repair.write(lambda: path.write_text("neu", encoding="utf-8"))

    assert _corrupt_backups(tmp_path) == []
    assert path.read_text(encoding="utf-8") == "neu"


@pytest.mark.parametrize("content", ["{kaputt", "[1, 2]", '"text"', "42"])
def test_load_object_quarantines_an_unusable_file_and_leaves_a_notice(tmp_path, content):
    path = tmp_path / "s.json"
    path.write_text(content, encoding="utf-8")
    repair = LoadRepair(str(path))

    assert repair.load_object() is None

    (backup,) = _corrupt_backups(tmp_path)
    assert backup.read_text(encoding="utf-8") == content
    assert not path.exists()
    assert repair.notice == RepairNotice(repair.notice.problems, str(backup))
    assert "nicht lesbar" in repair.notice.problems


def test_load_object_returns_the_object_without_a_notice(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"a": 1}', encoding="utf-8")
    repair = LoadRepair(str(path))

    assert repair.load_object() == {"a": 1}
    assert repair.notice is None


def test_load_object_of_a_missing_or_empty_file_is_none_without_a_notice(tmp_path):
    missing = LoadRepair(str(tmp_path / "fehlt.json"))
    (tmp_path / "null.json").write_text("null", encoding="utf-8")
    null = LoadRepair(str(tmp_path / "null.json"))

    assert missing.load_object() is None and missing.notice is None
    assert null.load_object() is None and null.notice is None
    assert _corrupt_backups(tmp_path) == []


def test_has_surrogate_finds_a_lone_surrogate_only():
    assert has_surrogate("B\ud800ro")
    assert has_surrogate("\udfff")
    assert not has_surrogate("Büro 😀")                  # ein echtes Zeichen außerhalb der BMP
    assert not has_surrogate("")


def test_scrub_surrogates_cleans_texts_and_keys_at_any_depth():
    dirty = {"k\ud800": ["a\udc00b", {"x": "\ud800"}], "n": 5, "f": None, "ok": "Büro"}

    clean = scrub_surrogates(dirty)

    assert clean == {"k": ["ab", {"x": ""}], "n": 5, "f": None, "ok": "Büro"}
    json.dumps(clean, ensure_ascii=False).encode("utf-8")                 # schreibbar
    assert dirty["k\ud800"][0] == "a\udc00b"                               # Kopie, nicht verändert


def test_same_json_compares_like_the_file_not_like_python():
    assert not same_json({"pause": 30.0}, {"pause": 30})
    assert not same_json({"deleted": True}, {"deleted": 1})
    assert same_json({"a": 1, "b": [1, 2]}, {"b": [1, 2], "a": 1})       # Reihenfolge egal
