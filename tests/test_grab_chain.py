"""Wer bekommt den modalen Grab, wenn ein Dialog schließt (#260, #602, #603)?

Die Folgen unten sind die, die unter X11 gemessen wurden (Tk 8.6.16): Kinder bekommen `<Destroy>`
vor dem Elter; beim Tcl-`destroy` des Elters lebt er im Handler des Kindes schon nicht mehr, beim
Python-`destroy()` noch; ein Grab bleibt auf einem verborgenen Fenster stehen; `<Map>` kommt
auch für Kind-Widgets am Toplevel an (das filtert die Verdrahtung in `chrome.py`).
"""

import ast
import pathlib
import tkinter as tk
from types import SimpleNamespace

import pytest

from src.theme import chrome
from src.theme.grab_chain import GrabChain

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"


def chain(*dialogs):
    """Öffnet die Dialoge nacheinander, jeder mit dem vorigen als Halter."""
    grabs = GrabChain()
    previous = ""
    for dialog in dialogs:
        grabs.opened(dialog, previous)
        previous = dialog
    return grabs


def close(grabs, dialog, *, holder, alive=True, viewable=True):
    target = grabs.closed(dialog)
    return target, grabs.decide(dialog, target, holder=holder, alive=alive, viewable=viewable)


def test_closing_returns_the_grab_to_the_previous_dialog():
    grabs = chain(".s", ".s.a")

    assert close(grabs, ".s.a", holder=".s.a") == (".s", "now")


def test_a_dialog_closed_out_of_order_hands_its_place_down_the_chain():
    """#602: der untere Dialog geht über das Fensterkreuz (X11), der obere hielt ihn als Halter."""
    grabs = chain(".s", ".s.a", ".s.b")

    assert close(grabs, ".s.a", holder=".s.b") == (".s", "none")   # .s.b hält den Grab
    assert close(grabs, ".s.b", holder=".s.b") == (".s", "now")


def test_a_released_grab_counts_as_held_by_the_closing_dialog():
    """Tk gibt den Grab beim Zerstören eines Kindes frei: im Handler des Elters ist er leer."""
    grabs = chain(".s", ".s.a")

    assert close(grabs, ".s.a", holder="") == (".s", "now")


def test_children_close_before_their_parent_with_tcl_destroy():
    """Tcl-`destroy` von `.s.a`: im Handler des Kindes lebt der Elter schon nicht mehr."""
    grabs = chain(".s", ".s.a", ".s.a.b")

    assert close(grabs, ".s.a.b", holder=".s.a.b", alive=False) == (".s.a", "none")
    assert close(grabs, ".s.a", holder="") == (".s", "now")


def test_children_close_before_their_parent_with_python_destroy():
    """Python-`destroy()`: der Elter lebt im Handler des Kindes noch und bekommt kurz den Grab."""
    grabs = chain(".s", ".s.a", ".s.a.b")

    assert close(grabs, ".s.a.b", holder=".s.a.b") == (".s.a", "now")
    assert close(grabs, ".s.a", holder=".s.a") == (".s", "now")


def test_someone_else_holding_the_grab_keeps_it():
    grabs = chain(".s", ".s.a")

    assert close(grabs, ".s.a", holder=".x") == (".s", "none")


def test_a_hidden_previous_dialog_takes_the_grab_when_it_is_shown_again():
    """#603: der Unterdialog schließt sich selbst, während die App im Tray oder minimiert ist."""
    grabs = chain(".s", ".s.a")

    assert close(grabs, ".s.a", holder=".s.a", viewable=False) == (".s", "on_map")
    assert grabs.mapped(".s", holder="") is True
    assert grabs.mapped(".s", holder="") is False        # nur einmal


def test_the_grab_still_on_the_hidden_dialog_counts_as_free():
    """Tk lässt den Grab auf einem verborgenen Fenster stehen."""
    grabs = chain(".s", ".s.a")
    close(grabs, ".s.a", holder=".s.a", viewable=False)

    assert grabs.mapped(".s", holder=".s") is True


def test_only_the_waiting_dialog_takes_the_grab_on_map():
    grabs = chain(".s", ".s.a")
    close(grabs, ".s.a", holder=".s.a", viewable=False)

    assert grabs.mapped(".t", holder="") is False
    assert grabs.mapped(".s", holder="") is True


def test_a_waiting_dialog_does_not_take_the_grab_from_another_holder_and_keeps_waiting():
    grabs = chain(".s", ".s.a")
    close(grabs, ".s.a", holder=".s.a", viewable=False)

    assert grabs.mapped(".s", holder=".m") is False
    assert grabs.mapped(".s", holder="") is True


def test_a_dialog_opened_while_one_waits_inherits_it_as_previous():
    """Tray-Aktion öffnet einen Dialog, während die Einstellungen verborgen auf den Grab warten:
    `grab current` ist leer, gemerkt war der Halter nur als Wartender."""
    grabs = chain(".s", ".s.a")
    close(grabs, ".s.a", holder=".s.a", viewable=False)

    grabs.opened(".d", "")
    assert grabs.mapped(".s", holder=".d") is False
    assert close(grabs, ".d", holder=".d") == (".s", "now")


def test_returning_the_grab_now_ends_the_wait():
    grabs = chain(".s", ".s.a")
    close(grabs, ".s.a", holder=".s.a", viewable=False)        # .s wartet
    grabs.opened(".d", ".s")                                    # .s hielt den Grab wieder

    assert close(grabs, ".d", holder=".d") == (".s", "now")
    assert grabs.mapped(".s", holder="") is False


def test_a_waiting_dialog_that_closes_passes_the_wait_to_its_previous():
    grabs = chain(".s", ".s.a", ".s.a.b")
    close(grabs, ".s.a.b", holder=".s.a.b", viewable=False)    # .s.a wartet

    assert close(grabs, ".s.a", holder="", viewable=False) == (".s", "on_map")
    assert grabs.mapped(".s", holder="") is True


def test_a_waiting_dialog_closed_under_another_holder_hands_the_wait_on():
    """Die Einstellungen warten verborgen, darüber hält ein fremder Halter den Grab; schließt der
    Wartende, wartet sein Vorgänger weiter."""
    grabs = chain(".s", ".s.a", ".s.a.b")
    close(grabs, ".s.a.b", holder=".s.a.b", viewable=False)    # .s.a wartet
    grabs.opened(".n", ".x")

    assert close(grabs, ".s.a", holder=".n", viewable=False) == (".s", "none")
    assert grabs.mapped(".s", holder="") is True


def test_a_waiting_dialog_whose_previous_is_unregistered_ends_the_wait_when_it_closes():
    """Auf ein Tk-eigenes Fenster kann niemand warten: an ihm hängt kein `<Map>`-Handler."""
    grabs = GrabChain()
    grabs.opened(".a", ".__tk__messagebox")
    grabs.opened(".a.b", ".a")
    close(grabs, ".a.b", holder=".a.b", viewable=False)        # .a wartet
    grabs.opened(".n", ".x")

    close(grabs, ".a", holder=".n", viewable=False)
    assert grabs.mapped(".__tk__messagebox", holder="") is False


def test_a_window_without_registration_gets_the_grab_only_while_visible():
    """Tk-eigene Fenster (natives `showerror`, Dateidialog) sind nicht registriert: ein `<Map>`
    von ihnen käme nie an."""
    grabs = GrabChain()
    grabs.opened(".a", ".__tk__messagebox")

    assert close(grabs, ".a", holder=".a") == (".__tk__messagebox", "now")
    grabs.opened(".b", ".__tk__messagebox")
    assert close(grabs, ".b", holder=".b", viewable=False) == (".__tk__messagebox", "none")


def test_a_dead_previous_gets_nothing():
    grabs = chain(".s", ".s.a")

    assert close(grabs, ".s.a", holder=".s.a", alive=False) == (".s", "none")


def test_the_first_modal_dialog_has_no_one_to_return_to():
    grabs = chain(".s")

    assert close(grabs, ".s", holder=".s") == ("", "none")


def test_unknown_or_repeated_closes_change_nothing():
    grabs = chain(".s", ".s.a")

    assert grabs.closed(".fremd") == ""
    assert close(grabs, ".s.a", holder=".s.a") == (".s", "now")
    assert grabs.closed(".s.a") == ""


def test_a_second_registration_and_a_self_reference_are_ignored():
    grabs = chain(".s", ".s.a")

    grabs.opened(".s.a", ".x")                  # zweimal derselbe Dialog
    grabs.opened(".s.b", ".s.b")                # der eigene Pfad als Halter

    assert close(grabs, ".s.a", holder=".s.a") == (".s", "now")
    assert close(grabs, ".s.b", holder=".s.b") == ("", "none")


GRAB_READERS = {"current", "release", "status"}      # `grab <pfad>` ohne Unterbefehl setzt


def _grab_places():
    """(Datei, innerste Funktion) jeder Stelle, die einen Grab setzt oder `grab_set` auch nur
    weiterreicht (`command=d.grab_set`, `after(0, d.grab_set)`)."""
    places = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        owner = {}
        for func in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            for node in ast.walk(func):
                owner[node] = func.name                   # innere Funktionen überschreiben später
        for node in ast.walk(tree):
            sets = isinstance(node, ast.Attribute) and node.attr in ("grab_set", "grab_set_global")
            if isinstance(node, ast.Call):
                args = [a.value if isinstance(a, ast.Constant) else None for a in node.args]
                sets = sets or (args[:1] == ["grab"] and len(args) > 1 and args[1] not in GRAB_READERS)
            if sets:
                places.append((path.relative_to(SRC).as_posix(), owner.get(node, "<Modul>")))
    return sorted(set(places))


def test_the_grab_is_set_in_one_place_only():
    """Jeder modale Dialog geht durch `chrome.take_modal_grab`: nur dort entsteht der Eintrag in der
    Kette. Ein `grab_set` daneben hätte keinen Vorgänger, die Rückgabe (#260) wäre wieder weg."""
    assert _grab_places() == [("theme/chrome.py", "restore_grab"),
                              ("theme/chrome.py", "take_modal_grab")]


def test_both_modal_paths_go_through_take_modal_grab():
    for path, name in (("theme/chrome.py", "reveal_dialog"), ("theme/messagebox.py", "run_modal")):
        tree = ast.parse((SRC / path).read_text(encoding="utf-8"))
        (func,) = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
        called = {n.func.id for n in ast.walk(func)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert "take_modal_grab" in called, f"{path}::{name}"


# --- Verdrahtung in chrome.take_modal_grab, ohne echtes Tk --------------------------------------

class FakeTk:
    """Der Teil von Tk, den die Handler benutzen: Grab, `winfo exists`/`viewable`."""

    def __init__(self):
        self.holder = ""
        self.alive = set()
        self.visible = set()
        self.broken = False

    def call(self, *args):
        if self.broken:
            raise tk.TclError("Interpreter weg")
        if args[:2] == ("grab", "current"):
            return self.holder
        if args[:2] == ("grab", "set"):
            self.holder = args[2]
            return ""
        if args[:2] == ("winfo", "exists"):
            return int(args[2] in self.alive)
        if args[:2] == ("winfo", "viewable"):
            return int(args[2] in self.visible)
        raise AssertionError(f"unerwarteter Tk-Aufruf {args}")

    def getboolean(self, value):
        return bool(value)


class FakeDialog:
    def __init__(self, path, interp):
        self.path, self.tk, self.bindings = path, interp, {}
        interp.alive.add(path)
        interp.visible.add(path)

    def __str__(self):
        return self.path

    def bind(self, sequence, handler, add=None):
        assert add == "+", "fremde Bindungen dürfen nicht verloren gehen"
        self.bindings.setdefault(sequence, []).append(handler)

    def grab_set(self):
        self.tk.holder = self.path

    def fire(self, sequence, widget=None):
        for handler in self.bindings.get(sequence, []):
            handler(SimpleNamespace(widget=self if widget is None else widget))

    def destroy(self):
        """Wie Tk: der Grab des Fensters ist weg, bevor die Handler laufen."""
        if self.tk.holder == self.path:
            self.tk.holder = ""
        self.tk.alive.discard(self.path)
        self.tk.visible.discard(self.path)
        self.fire("<Destroy>")


@pytest.fixture
def interp(monkeypatch):
    monkeypatch.setattr(chrome, "_GRABS", GrabChain())
    return FakeTk()


def open_modal(interp, path):
    dialog = FakeDialog(path, interp)
    chrome.take_modal_grab(dialog)
    return dialog


def test_closing_a_modal_dialog_returns_the_grab(interp):
    settings = open_modal(interp, ".s")
    sub = open_modal(interp, ".s.a")
    assert interp.holder == ".s.a"

    sub.destroy()

    assert interp.holder == str(settings)


def test_the_destroy_of_a_child_widget_changes_nothing(interp):
    open_modal(interp, ".s")
    sub = open_modal(interp, ".s.a")

    sub.fire("<Destroy>", widget=object())

    assert interp.holder == ".s.a"


def test_a_hidden_previous_dialog_takes_the_grab_on_its_map(interp):
    settings = open_modal(interp, ".s")
    sub = open_modal(interp, ".s.a")
    interp.visible.clear()                          # Tray: alles verborgen

    sub.destroy()
    assert interp.holder == ""

    interp.visible.add(".s")
    settings.fire("<Map>", widget=object())         # ein Kind-Widget zählt nicht
    assert interp.holder == ""
    settings.fire("<Map>")
    assert interp.holder == ".s"


def test_tk_errors_in_the_handlers_do_not_escape(interp):
    settings = open_modal(interp, ".s")
    sub = open_modal(interp, ".s.a")
    interp.broken = True

    sub.destroy()
    settings.fire("<Map>")
