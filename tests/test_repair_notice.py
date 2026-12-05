"""Der einmalige Hinweis nach einer Lade-Reparatur (#242, #486): ein Hinweis für alle Stores."""

import ast
import pathlib
from types import SimpleNamespace
from unittest import mock

from src import repair_notice
from src.json_store import RepairNotice
from src.repair_notice import (
    collect_repairs, repair_log_text, repair_notice_text, repair_toast_text,
)

WITH = RepairNotice("1 Eintrag/Einträge ohne Objektform", "/d/zeiterfassung.json.corrupt-1")
WITHOUT = RepairNotice("2 Urlaub(e) ohne Objektform oder gültigen Zeitraum", None)


def store(notice):
    return SimpleNamespace(repair_notice=notice)


def test_collect_keeps_the_order_and_skips_stores_without_a_repair():
    repairs = collect_repairs([
        (repair_notice.STORAGE, store(WITH)),
        (repair_notice.RESERVATIONS, None),
        (repair_notice.VACATIONS, store(None)),
        (repair_notice.SICK, store(WITHOUT)),
    ])

    assert repairs == [(repair_notice.STORAGE, WITH), (repair_notice.SICK, WITHOUT)]


def test_collect_ignores_values_that_are_no_notice():
    """Ein Test-Double ohne echten Store liefert für jedes Attribut ein Mock-Objekt."""
    assert collect_repairs([(repair_notice.STORAGE, mock.MagicMock())]) == []


def test_one_repair_names_its_data_in_the_title_and_points_at_the_backup():
    title, text = repair_notice_text([(repair_notice.STORAGE, WITH)])

    assert title == "Zeiterfassungsdaten repariert"
    assert "ohne Objektform" in text and "/d/zeiterfassung.json.corrupt-1" in text
    assert "Sicherung noch drin" in text


def test_a_repair_without_backup_says_the_file_stays_until_the_next_save():
    _title, text = repair_notice_text([(repair_notice.VACATIONS, WITHOUT)])

    assert "nicht möglich" in text and "nächste Speicherung" in text
    assert "Sicherung noch drin" not in text


def test_several_repairs_share_one_notice_with_one_block_each():
    title, text = repair_notice_text([(repair_notice.STORAGE, WITH), (repair_notice.VACATIONS, WITHOUT)])

    assert title == "Gespeicherte Daten repariert"
    assert "Zeiterfassungsdaten: 1 Eintrag" in text and "Urlaub: 2 Urlaub(e)" in text
    assert "/d/zeiterfassung.json.corrupt-1" in text and "nicht möglich" in text


def test_toast_for_one_repair_names_the_backup_file():
    assert repair_toast_text([(repair_notice.STORAGE, WITH)]) == (
        "Zeiterfassungsdaten repariert, Sicherung: zeiterfassung.json.corrupt-1")
    assert "ohne Sicherung" in repair_toast_text([(repair_notice.VACATIONS, WITHOUT)])


def test_toast_for_several_repairs_lists_the_data_and_warns_about_a_missing_backup():
    both = repair_toast_text([(repair_notice.STORAGE, WITH), (repair_notice.SICK, WITH)])
    mixed = repair_toast_text([(repair_notice.STORAGE, WITH), (repair_notice.VACATIONS, WITHOUT)])

    assert "Zeiterfassungsdaten, Krankheitstage" in both and "nicht alle" not in both
    assert "Zeiterfassungsdaten, Urlaub" in mixed and "nicht alle mit Sicherung" in mixed


def test_log_text_names_each_store_and_its_backup():
    text = repair_log_text([(repair_notice.STORAGE, WITH), (repair_notice.VACATIONS, WITHOUT)])

    assert "Zeiterfassungsdaten (Sicherung: /d/zeiterfassung.json.corrupt-1)" in text
    assert "Urlaub (ohne Sicherung)" in text


def test_a_mixed_notice_promises_nothing_about_a_missing_backup():
    _title, text = repair_notice_text([(repair_notice.STORAGE, WITH), (repair_notice.VACATIONS, WITHOUT)])

    assert "Sicherung noch drin" not in text


def _app_source():
    path = pathlib.Path(__file__).resolve().parent.parent / "src" / "ui.py"
    return ast.parse(path.read_text(encoding="utf-8"))


def test_the_app_collects_the_notices_of_all_four_stores():
    tree = _app_source()
    (func,) = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_notify_repairs"]
    names = {n.id for n in ast.walk(func) if isinstance(n, ast.Name)}
    stores = {n.attr for n in ast.walk(func) if isinstance(n, ast.Attribute)
              and isinstance(n.value, ast.Name) and n.value.id == "self"}

    assert {"STORAGE", "RESERVATIONS", "VACATIONS", "SICK", "collect_repairs"} <= names
    assert {"storage", "reservation_store", "vacation_store", "sick_store"} <= stores


def test_the_app_shows_the_notice_after_the_start():
    calls = [n for n in ast.walk(_app_source()) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "after"
             and any(isinstance(a, ast.Attribute) and a.attr == "_notify_repairs" for a in n.args)]

    assert calls
