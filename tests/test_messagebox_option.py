# tests/test_messagebox_option.py
"""Die Rückfrage mit Häkchen (`themed_askyesno_with_option`, #611). Tk-Code läuft hier nicht (entschiedene
Scope-Grenze); festgehalten wird am Quelltext, was sich ohne Tk nicht prüfen lässt."""
import ast
import pathlib

SOURCE = (pathlib.Path(__file__).resolve().parent.parent / "src" / "theme" / "messagebox.py").read_text(encoding="utf-8")


def _function(name):
    tree = ast.parse(SOURCE)
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


def test_return_on_the_focused_box_confirms_without_toggling_it():
    """Unter X11 bindet Tk `<Return>` an der Klasse Checkbutton auf Umschalten; ohne eigenes `break` am Häkchen
    hieße Return „umschalten und Ja“ — „Handy verloren“ kippte unbemerkt (Review zu #611)."""
    body = ast.get_source_segment(SOURCE, _function("_ask_yes_no"))
    assert 'box.bind("<Return>", lambda e: (click_yes(), "break")[1])' in body


def test_both_questions_share_one_dialog():
    assert "_ask_yes_no(parent, title, message, lock_ms, option=None)[0]" in ast.get_source_segment(
        SOURCE, _function("themed_askyesno"))
    assert "_ask_yes_no(parent, title, message, lock_ms, option=option)" in ast.get_source_segment(
        SOURCE, _function("themed_askyesno_with_option"))
