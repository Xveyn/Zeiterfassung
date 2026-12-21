# tests/test_du_address.py
"""Die Oberfläche duzt (Wurzel-`CLAUDE.md`, „Ansprache“). Gesucht werden nur die eindeutigen Formen der
höflichen Anrede in den Texten von `src/` (ohne Docstrings): „Sie“ am Satzanfang kann auch „sie“ meinen."""
import ast
import pathlib
import re

from src.settings import DEFAULTS

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"
FORMAL = re.compile(r"\b(Ihre|Ihren|Ihrem|Ihrer|Ihnen)\b|\b(solange|wenn|bitte|Bitte|Nutzen|Wählen|Tippen|"
                    r"Klicken|widerrufen|erhalten) Sie\b")
# Text an Dritte, nicht an den Nutzer: die Mail an den Empfänger des Berichts siezt.
TO_OTHERS = {DEFAULTS["mail_content"], DEFAULTS["mail_greeting"]}


def _texts(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                  and node.body and isinstance(node.body[0], ast.Expr)
                  and isinstance(node.body[0].value, ast.Constant)}
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


def test_the_app_addresses_the_user_with_du_never_with_the_formal_sie():
    found = [f"{path.relative_to(SRC)}: {text[:70]!r}"
             for path in sorted(SRC.rglob("*.py")) for text in _texts(path)
             if text not in TO_OTHERS and FORMAL.search(text)]
    assert found == []


def test_the_check_finds_the_formal_forms():
    for text in ("Ihre Einträge bleiben", "Nutzen Sie die Funktion", "wenn Sie koppeln", "mit Ihrem Rechner"):
        assert FORMAL.search(text), text
    for text in ("Sie lassen sich nicht mehr lesen.", "deine Einträge", "wenn du koppelst"):
        assert not FORMAL.search(text), text
