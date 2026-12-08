"""Text der Meldung, wenn der Start scheitert (#620)."""

import errno
import os

from src import startup_failure as sf

FOLDER = os.path.join("daten", "Zeiterfassung")
LOG = os.path.join(FOLDER, "logs", "zeiterfassung.log")


def test_a_locked_file_is_named_with_its_folder_and_reason():
    exc = PermissionError(errno.EACCES, "Zugriff verweigert", os.path.join(FOLDER, "zeiterfassung.json"))

    text = sf.failure_text(exc, LOG)

    assert text.startswith("Zeiterfassung kann nicht starten.")
    assert "„zeiterfassung.json“" in text
    assert FOLDER in text
    assert "Zugriff verweigert" in text
    assert "anderen Programm" in text


def test_the_temp_name_of_a_writer_becomes_the_real_file():
    exc = PermissionError(errno.EACCES, "Zugriff verweigert",
                          os.path.join(FOLDER, "settings.json.ellwaa7a.tmp"))

    text = sf.failure_text(exc, LOG)

    assert "„settings.json“" in text
    assert ".tmp" not in text


def test_a_failed_set_aside_names_the_source_not_the_target():
    source = os.path.join(FOLDER, "zeiterfassung.json")
    exc = PermissionError(errno.EACCES, "Zugriff verweigert", source,
                          None, source + ".corrupt-20261208-101500")

    text = sf.failure_text(exc, LOG)

    assert "„zeiterfassung.json“" in text
    assert "corrupt" not in text


def test_a_bytes_file_name_is_decoded():
    exc = PermissionError(errno.EACCES, "Zugriff verweigert",
                          os.fsencode(os.path.join(FOLDER, "sick.json")))

    assert "„sick.json“" in sf.failure_text(exc, LOG)


def test_a_file_error_without_a_name_still_gives_the_reason():
    exc = OSError(errno.ENOSPC, "Kein Platz mehr")

    text = sf.failure_text(exc, LOG)

    assert "Kein Platz mehr" in text
    assert "„" not in text


def test_any_other_error_shows_type_and_text():
    text = sf.failure_text(KeyError("kaputt"), LOG)

    assert text.startswith("Zeiterfassung kann nicht starten.")
    assert "KeyError" in text and "kaputt" in text


def test_an_exception_whose_text_fails_still_gives_a_message():
    class Nasty(Exception):
        def __str__(self):
            raise RuntimeError("kein Text")

    text = sf.failure_text(Nasty(), LOG)

    assert "Nasty" in text


def test_a_long_text_is_cut_so_the_message_fits_on_screen():
    text = sf.failure_text(ValueError("x" * 5000), LOG)

    assert "x" * sf.MAX_DETAIL not in text
    assert "…" in text
    assert len(text) < 1000


def test_the_log_is_named_only_when_one_is_written():
    exc = PermissionError(errno.EACCES, "Zugriff verweigert", os.path.join(FOLDER, "settings.json"))

    assert LOG in sf.failure_text(exc, LOG)
    assert "Protokoll" not in sf.failure_text(exc, None)


def test_a_nameless_file_error_names_its_kind():
    assert "TimeoutError" in sf.failure_text(TimeoutError(errno.ETIMEDOUT, "Zeit um"), LOG)
    assert "OSError" in sf.failure_text(OSError(), LOG)


def test_the_hint_about_other_programs_only_comes_with_missing_rights():
    """Eine fehlende Programmdatei (`icacls`) ist weder gesperrt noch eine Frage der Rechte."""
    text = sf.failure_text(FileNotFoundError(errno.ENOENT, "nicht gefunden", "icacls"), LOG)

    assert "„icacls“" in text and "nicht gefunden" in text
    assert "anderen Programm" not in text


def test_a_multi_line_text_becomes_one_line():
    text = sf.failure_text(ValueError("a\n" * 50), LOG)

    assert len(text.splitlines()) < 12


def test_an_undecodable_bytes_name_does_not_break_the_message():
    exc = PermissionError(errno.EACCES, "Zugriff verweigert", b"/daten/\xff\xfe.json")

    assert ".json“" in sf.failure_text(exc, LOG)


def _failing_inner_step():
    raise RuntimeError("tief drin")


def test_without_a_log_the_message_carries_the_end_of_the_traceback():
    """Mit --noconsole und ohne Protokoll wäre der Typ sonst die einzige Spur."""
    try:
        _failing_inner_step()
    except RuntimeError as exc:
        caught = exc

    assert "_failing_inner_step" in sf.failure_text(caught, None)
    assert "_failing_inner_step" not in sf.failure_text(caught, LOG)
