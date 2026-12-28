# tests/test_check_focus_ring.py
"""Häkchen und Optionsknöpfe zeigen den Tastaturfokus (Xveyn#669).

Der Fokusrahmen kommt app-weit aus `theme.apply_widget_defaults`. Eine Angabe
am einzelnen Widget überstimmt die Option-Datenbank und nähme ihm die
Fokusanzeige wieder."""

import ast
from pathlib import Path

from src.theme import apply_widget_defaults
from src.theme.palette import ACCENT, BG

SRC = Path(__file__).resolve().parent.parent / "src"
CLASSES = {"Checkbutton", "Radiobutton"}
RING_OPTIONS = {"highlightthickness", "highlightbackground", "highlightcolor"}


class FakeRoot:
    def __init__(self):
        self.options = {}

    def option_add(self, pattern, value):
        self.options[pattern] = value


def _check_calls(tree):
    """Aufrufe von `tk.Checkbutton`/`tk.Radiobutton` (nicht `ttk`)."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (isinstance(func, ast.Attribute) and func.attr in CLASSES
                and isinstance(func.value, ast.Name) and func.value.id == "tk"):
            yield node


def test_focus_ring_is_invisible_without_focus_and_accent_with_it():
    root = FakeRoot()
    apply_widget_defaults(root)
    for cls in CLASSES:
        assert root.options[f"*{cls}.highlightThickness"] == 1
        assert root.options[f"*{cls}.highlightBackground"] == BG
        assert root.options[f"*{cls}.highlightColor"] == ACCENT


def test_no_check_or_radiobutton_overrides_the_ring():
    calls, offenders = 0, []
    for path in sorted(SRC.rglob("*.py")):
        for call in _check_calls(ast.parse(path.read_text(encoding="utf-8"))):
            calls += 1
            keywords = {kw.arg: kw.value for kw in call.keywords}
            where = f"{path.relative_to(SRC)}:{call.lineno}"
            if RING_OPTIONS & keywords.keys():
                offenders.append(f"{where}: eigene highlight-Angabe")
            # Der Rahmen ist ohne Fokus nur auf BG unsichtbar.
            bg = keywords.get("bg")
            if not (isinstance(bg, ast.Name) and bg.id == "BG"):
                offenders.append(f"{where}: Hintergrund ist nicht BG")
    assert calls, "keine Häkchen gefunden: das Suchmuster passt nicht mehr"
    assert not offenders, "\n".join(offenders)


def test_defaults_are_set_before_the_app_builds_widgets():
    """Die Option-Datenbank wirkt nur auf später erzeugte Widgets."""
    tree = ast.parse((SRC / "main.py").read_text(encoding="utf-8"))
    start = next(n for n in ast.walk(tree)
                 if isinstance(n, ast.FunctionDef) and n.name == "_start")
    lines = {n.func.id: n.lineno for n in ast.walk(start)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id in ("apply_widget_defaults", "App")}
    assert lines["apply_widget_defaults"] < lines["App"]
