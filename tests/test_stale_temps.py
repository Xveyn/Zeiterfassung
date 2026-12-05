"""Temp-Reste abgestürzter Schreibvorgänge werden beim Start abgeräumt (#572)."""

import ast
import logging
import os
import pathlib
import tempfile

import pytest

from src import removal, stale_temps

NOW = 1_800_000_000.0
OLD = NOW - stale_temps.MIN_AGE_SECONDS - 1
FRESH = NOW - stale_temps.MIN_AGE_SECONDS + 60

SYNC_DOC_HEAD = b'{"schema_version": 4, "entries": {"2026-11-03": {"slots": ['   # abgebrochen, wie nach einem Absturz
RANDOM = "x1y2z3_q"   # wie `mkstemp`: acht Zeichen aus [a-z0-9_]


def _make(path: pathlib.Path, mtime: float, content: bytes = b"{}") -> pathlib.Path:
    path.write_bytes(content)
    os.utime(path, (mtime, mtime))
    return path


def _example(pattern: str) -> str:
    """Ein Name, wie ihn der Schreiber hinter dem Muster anlegt (`<datei>.<zufall>.tmp`, `.<stamm>-<zufall>.tmp`)."""
    return pattern.replace(".*tmp", f".{RANDOM}.tmp").replace("*", RANDOM)


WRITER_PATTERNS = [p for p in (*removal.CREDENTIAL_TEMP_PATTERNS, *removal.USER_DATA_TEMP_PATTERNS)
                   if p != removal.LEGACY_JOURNAL_TEMP_PATTERN]


@pytest.mark.parametrize("pattern", WRITER_PATTERNS)
def test_an_old_leftover_of_every_writer_is_removed(tmp_path, pattern):
    leftover = _make(tmp_path / _example(pattern), OLD)

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 1
    assert not leftover.exists()


def test_the_fixed_temp_name_of_sync_history_is_covered(tmp_path):
    leftover = _make(tmp_path / "sync_history.json.tmp", OLD)

    stale_temps.sweep(str(tmp_path), now=NOW)

    assert not leftover.exists()


@pytest.mark.parametrize("name", [".mobile-keys-x1y2z3_q.tmp", ".mobile-relay-x1y2z3_q.tmp"])
def test_the_secret_prefixes_of_1_25_are_covered(tmp_path, name):
    # Bis 1.25.2 schrieben Geräteschlüssel und Relay-Geheimnis mit Bindestrich im Präfix.
    leftover = _make(tmp_path / name, OLD)

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 1
    assert not leftover.exists()


@pytest.mark.parametrize("mtime", [NOW - stale_temps.MIN_AGE_SECONDS, FRESH, NOW, NOW + 3600],
                         ids=["grenze", "jung", "eben", "zukunft"])
def test_a_leftover_that_may_still_be_written_stays(tmp_path, mtime):
    # Ohne Single-Instance-Guard (Skalierungs-Neustart, Beenden, belegter Port) kann eine andere Instanz
    # gerade schreiben; eine Änderungszeit in der Zukunft (verstellte Uhr) gilt ebenso als jung.
    leftover = _make(tmp_path / f"sync-apply.journal.{RANDOM}.tmp", mtime)
    legacy = _make(tmp_path / "tmpa1b_9z3k.tmp", mtime, SYNC_DOC_HEAD)

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert leftover.exists() and legacy.exists()


def test_the_data_files_and_their_backups_stay(tmp_path):
    names = (*removal.CREDENTIAL_FILES, *removal.USER_DATA_FILES, removal.SETTINGS_FILE,
             "zeiterfassung.json.corrupt-20261205-101010", "sick.json.corrupt-20261205-101010-1")
    for name in names:
        _make(tmp_path / name, OLD)

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(names)


def test_names_no_writer_makes_stay_even_if_a_pattern_matches(tmp_path):
    # Die Muster von „Entfernen“ sind breiter als die Namen der Schreiber. Beim Start zählt nur, was
    # `mkstemp` (acht Zeichen aus [a-z0-9_]) oder `sync_history` (`<datei>.tmp`) anlegt.
    keep = ("zeiterfassung.json.bak.tmp", "zeiterfassung.json.backuptmp", "zeiterfassung.json.kopie-tmp",
            "settings.json.old_tmp", "token.json.bak.tmp", ".credentials-meins.tmp",
            "zeiterfassung.json.corrupt-20261205-101010.tmp", "sick.json.x1y2z3.tmp",
            "sick.json.x1y2z3_q9.tmp", "sick.json.x1-2z3_q.tmp", "token.json.tmp")
    for name in keep:
        _make(tmp_path / name, OLD)

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(keep)


def test_an_old_journal_leftover_without_prefix_goes_only_if_it_starts_like_a_sync_doc(tmp_path):
    # Vor #550 hieß die Temp-Datei des Journals `tmp` plus acht Zeichen. Der Name ist allgemein, unter
    # Windows liegt der Datenordner im Programmordner: der Anfang der Datei entscheidet.
    gone = _make(tmp_path / "tmpa1b_9z3k.tmp", OLD, SYNC_DOC_HEAD)
    keep = {
        "tmpq8w7e6r5.tmp": b'{"anything": 1}',
        "tmpz9y8x7w6.tmp": b"",
        "tmpm5n4b3v2.tmp": b"\xff\xfe\x00{",
        "tmpa2b_9z3k.tmp": b'[{"schema_version": 4}]',
        "tmpa3b_9z3k.tmp": b'x{"schema_version": 4}',
        "tmpa4b-9z3k.tmp": SYNC_DOC_HEAD,      # Bindestrich: kein Name von `mkstemp`
        "tmp1234.tmp": SYNC_DOC_HEAD,
        "tmpabcdefgh.tmpl": SYNC_DOC_HEAD,
    }
    for name, content in keep.items():
        _make(tmp_path / name, OLD, content)

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 1
    assert not gone.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(keep)


def test_the_sync_doc_check_tolerates_whitespace(tmp_path):
    gone = _make(tmp_path / "tmpa1b_9z3k.tmp", OLD, b'{\n  "schema_version" : 4')

    stale_temps.sweep(str(tmp_path), now=NOW)

    assert not gone.exists()


def test_an_unreadable_old_style_name_is_not_ours_and_no_failure(tmp_path, monkeypatch, caplog):
    # Ein fremdes, gesperrtes `tmpXXXXXXXX.tmp` im Windows-Programmordner: nie als unseres erkannt,
    # also auch keine Warnung bei jedem Start.
    foreign = _make(tmp_path / "tmpa1b_9z3k.tmp", OLD, SYNC_DOC_HEAD)

    def locked(*args, **kwargs):
        raise PermissionError(13, "gesperrt")

    monkeypatch.setattr(stale_temps, "open", locked, raising=False)
    with caplog.at_level(logging.DEBUG, logger=stale_temps.__name__):
        assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert foreign.exists()
    assert not any(r.levelno >= logging.WARNING for r in caplog.records)


def test_a_directory_matching_a_pattern_is_left_alone(tmp_path, caplog):
    folder = tmp_path / f"token.json.{RANDOM}.tmp"
    folder.mkdir()
    os.utime(folder, (OLD, OLD))

    with caplog.at_level(logging.DEBUG, logger=stale_temps.__name__):
        assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert folder.is_dir()
    assert caplog.records == []     # nicht versucht, also auch kein Fehlschlag


def test_a_symlink_with_a_leftover_name_is_left_alone(tmp_path):
    target = _make(tmp_path / "ziel.json", OLD)
    link = tmp_path / f"sick.json.{RANDOM}.tmp"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks lassen sich hier nicht anlegen")

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert link.is_symlink() and target.exists()


def test_glob_characters_in_the_data_folder_are_literal(tmp_path):
    base = tmp_path / "Daten [Sven]"
    base.mkdir()
    leftover = _make(base / f"sick.json.{RANDOM}.tmp", OLD)

    assert stale_temps.sweep(str(base), now=NOW) == 1
    assert not leftover.exists()


def test_a_missing_data_folder_is_no_error(tmp_path):
    assert stale_temps.sweep(str(tmp_path / "fehlt"), now=NOW) == 0


def test_a_file_that_cannot_be_removed_does_not_stop_the_rest(tmp_path, monkeypatch, caplog):
    locked = _make(tmp_path / f"sick.json.{RANDOM}.tmp", OLD)
    other = _make(tmp_path / f".token-{RANDOM}.tmp", OLD)
    real_remove = os.remove

    def remove(path):
        if os.path.basename(path) == locked.name:
            raise PermissionError(13, "gesperrt", path)
        real_remove(path)

    monkeypatch.setattr(stale_temps.os, "remove", remove)
    with caplog.at_level(logging.INFO, logger=stale_temps.__name__):
        assert stale_temps.sweep(str(tmp_path), now=NOW) == 1

    assert locked.exists() and not other.exists()
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert "sick.json" not in caplog.text and "token" not in caplog.text


def test_a_failing_stat_is_counted_not_raised(tmp_path, monkeypatch, caplog):
    leftover = _make(tmp_path / f"sick.json.{RANDOM}.tmp", OLD)

    def lstat(path):
        raise PermissionError(13, "kein Zugriff", path)

    monkeypatch.setattr(stale_temps.os, "lstat", lstat)
    with caplog.at_level(logging.INFO, logger=stale_temps.__name__):
        assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert leftover.exists()
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_a_file_gone_before_removal_is_neither_counted_nor_a_failure(tmp_path, monkeypatch, caplog):
    _make(tmp_path / f"sick.json.{RANDOM}.tmp", OLD)

    def remove(path):
        raise FileNotFoundError(2, "weg", path)

    monkeypatch.setattr(stale_temps.os, "remove", remove)
    with caplog.at_level(logging.DEBUG, logger=stale_temps.__name__):
        assert stale_temps.sweep(str(tmp_path), now=NOW) == 0
    assert caplog.records == []


def test_the_log_names_counts_not_files(tmp_path, caplog):
    for name in (f"sick.json.{RANDOM}.tmp", "sync-apply.journal.a9b8c7_d.tmp"):
        _make(tmp_path / name, OLD)

    with caplog.at_level(logging.INFO, logger=stale_temps.__name__):
        stale_temps.sweep(str(tmp_path), now=NOW)

    assert "2" in caplog.text
    assert "sick" not in caplog.text and "journal" not in caplog.text


def test_nothing_to_do_logs_nothing(tmp_path, caplog):
    with caplog.at_level(logging.DEBUG, logger=stale_temps.__name__):
        stale_temps.sweep(str(tmp_path), now=NOW)

    assert caplog.records == []


def test_a_crashed_journal_write_is_removed_and_the_journal_stays(tmp_path, monkeypatch):
    from src import sync_journal
    journal = tmp_path / sync_journal.JOURNAL_FILENAME
    _make(journal, OLD, b'{"schema_version": 4, "entries": {}}')
    created = []
    real = tempfile.mkstemp

    def crash(*args, **kwargs):
        # Der Prozess „stirbt“, sobald die Temp-Datei angelegt ist: sie bleibt liegen wie nach einem Absturz.
        fd, path = real(*args, **kwargs)
        os.close(fd)
        created.append(path)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(tempfile, "mkstemp", crash)
        with pytest.raises(KeyboardInterrupt):
            sync_journal._atomic_write_json(str(journal), {"schema_version": 4, "entries": {}})
    (leftover,) = created
    os.utime(leftover, (OLD, OLD))

    assert stale_temps.sweep(str(tmp_path), now=NOW) == 1
    assert not os.path.exists(leftover)
    assert journal.exists()


def test_the_default_clock_is_now(tmp_path):
    leftover = _make(tmp_path / f"sick.json.{RANDOM}.tmp", 0)   # 1970: sicher alt

    assert stale_temps.sweep(str(tmp_path)) == 1
    assert not leftover.exists()


def test_main_sweeps_the_data_folder_after_the_journal_recovery_and_never_fails_the_start():
    tree = ast.parse((pathlib.Path(__file__).resolve().parent.parent / "src" / "main.py")
                     .read_text(encoding="utf-8"))
    (main,) = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"]

    def holds(stmt, attr):
        return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == attr
                   for n in ast.walk(stmt))

    (recover_at,) = [i for i, stmt in enumerate(main.body) if holds(stmt, "recover_pending_apply")]
    (sweep_at,) = [i for i, stmt in enumerate(main.body) if holds(stmt, "sweep")]
    guard = main.body[sweep_at]
    assert sweep_at > recover_at
    # Direkt im Rumpf von `main`, ohne Bedingung, im eigenen `try` mit Catch-all.
    assert isinstance(guard, ast.Try)
    assert [ast.unparse(h.type) for h in guard.handlers if h.type is not None] == ["Exception"]
    (call,) = [s.value for s in guard.body if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)]
    assert ast.unparse(call) == "stale_temps.sweep(base)"
