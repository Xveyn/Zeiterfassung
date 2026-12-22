# tests/test_messagebox_option.py
"""Die themed Dialoge mit Häkchen (`themed_askyesno_with_option`, #611; `themed_ask_delete_choice`, #654). Tk-Code
läuft hier nicht (entschiedene Scope-Grenze); festgehalten wird am Quelltext, was sich ohne Tk nicht prüfen lässt."""
import ast
import pathlib
import re

import pytest

SOURCE = (pathlib.Path(__file__).resolve().parent.parent / "src" / "theme" / "messagebox.py").read_text(encoding="utf-8")


def _function(name):
    tree = ast.parse(SOURCE)
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


_TOGGLES = {"Checkbutton", "Radiobutton"}            # unter X11 bindet Tk an beiden Klassen <Return> (button.tcl)


def _is_toggle(node):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _TOGGLES


def _return_bindings(source, function):
    """[(Empfänger, Handler)] als Quelltext für jedes `<widget>.bind("<Return>", handler)` der Funktion."""
    return [(ast.get_source_segment(source, node.func.value), ast.get_source_segment(source, node.args[1]))
            for node in ast.walk(function) if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute) and node.func.attr == "bind" and len(node.args) == 2
            and isinstance(node.args[0], ast.Constant) and node.args[0].value == "<Return>"]


def _toggle_problems(source):
    """(geprüfte Funktionen, Befunde) für jede Funktion, die ein Häkchen baut und Return bindet: jedes Häkchen
    trägt einen Namen, bindet Return selbst, gibt `"break"` zurück und ruft, was die übrige Return-Bindung ruft."""
    checked, problems = [], []
    for function in ast.parse(source).body:
        if not isinstance(function, ast.FunctionDef):
            continue
        toggles = [node for node in ast.walk(function) if _is_toggle(node)]
        bindings = _return_bindings(source, function)
        if not toggles or not bindings:
            continue
        checked.append(function.name)
        assigns = [node for node in ast.walk(function) if isinstance(node, ast.Assign) and _is_toggle(node.value)
                   and all(isinstance(target, ast.Name) for target in node.targets)]
        names = {target.id for node in assigns for target in node.targets}
        if len(assigns) != len(toggles):
            problems.append(f"{function.name}: ein Häkchen ohne eigenen Namen")
        confirms = set()
        for receiver, handler in bindings:
            if receiver not in names:
                call = re.search(r"(\w+)\(\)", handler)
                if call is None:
                    problems.append(f"{function.name}: <Return> an {receiver} ruft nichts auf ({handler})")
                else:
                    confirms.add(call.group(1))
        for name in sorted(names):
            own = [handler for receiver, handler in bindings if receiver == name]
            if not own:
                problems.append(f"{function.name}: {name} bindet <Return> nicht")
            elif '"break"' not in own[0]:
                problems.append(f"{function.name}: {name} gibt bei <Return> kein break zurück")
            elif not any(f"{confirm}()" in own[0] for confirm in confirms):
                problems.append(f"{function.name}: {name} bestätigt nicht wie der Dialog")
    return checked, problems


def test_return_on_a_focused_checkbox_confirms_without_toggling_it():
    """Unter X11 bindet Tk `<Return>` an der Klasse Checkbutton auf Umschalten, und die Bindung des Häkchens läuft
    vor der des Dialogs: ohne eigenes `break` am Häkchen hieße Return „umschalten und bestätigen“."""
    checked, problems = _toggle_problems(SOURCE)
    assert problems == []
    assert sorted(checked) == ["_ask_yes_no", "themed_ask_delete_choice"]


_GOOD = """
def ask(parent):
    box = tk.Checkbutton(dialog)
    box.bind("<Return>", lambda e: (click_yes(), "break")[1])
    dialog.bind("<Return>", lambda e: click_yes())
"""


@pytest.mark.parametrize("source", [
    _GOOD.replace('    box.bind("<Return>", lambda e: (click_yes(), "break")[1])\n', ""),
    _GOOD.replace('(click_yes(), "break")[1]', "click_yes()"),
    _GOOD.replace('(click_yes(), "break")[1]', '(click_no(), "break")[1]'),
    _GOOD.replace("dialog.bind", "win.bind").replace('    box.bind("<Return>", lambda e: (click_yes(), "break")[1])\n', ""),
    _GOOD.replace("box = tk.Checkbutton(dialog)", "tk.Checkbutton(dialog).pack()"),
    _GOOD.replace("Checkbutton", "Radiobutton").replace('    box.bind("<Return>", lambda e: (click_yes(), "break")[1])\n', ""),
    _GOOD.replace("lambda e: click_yes())", "on_return)"),
], ids=["ohne Bindung", "ohne break", "anderer Knopf", "Fenster anders benannt", "ohne Namen", "Radiobutton",
        "Handler ohne Aufruf"])
def test_the_check_finds_a_checkbox_that_toggles_on_return(source):
    checked, problems = _toggle_problems(source)
    assert checked == ["ask"] and problems, problems


def test_the_check_accepts_the_right_form():
    assert _toggle_problems(_GOOD) == (["ask"], [])


def test_both_questions_share_one_dialog():
    assert "_ask_yes_no(parent, title, message, lock_ms, option=None)[0]" in ast.get_source_segment(
        SOURCE, _function("themed_askyesno"))
    assert "_ask_yes_no(parent, title, message, lock_ms, option=option)" in ast.get_source_segment(
        SOURCE, _function("themed_askyesno_with_option"))
