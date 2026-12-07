"""Die Zahlen in `docs/datenschutz.md` gegen den Code des Relays (#358).

Das Dokument nennt zwei exakte Werte, die in `relay/src/validate.js` (`LIMITS`) noch einmal stehen:
die Frist der Box im Leerlauf (`boxIdleDays`) und die Größe einer Nachricht (`maxFrame`). Beide werden aus den
Dateien geparst, nicht hier kopiert. Findet ein Muster nichts, ist der Test rot: ein Test, der seine
Erwartung nicht mehr findet und deshalb schweigt, prüft nichts mehr (Muster `test_claude_md_claims.py`).
"""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
VALIDATE_JS = (ROOT / "relay" / "src" / "validate.js").read_text(encoding="utf-8")
DOC = (ROOT / "docs" / "datenschutz.md").read_text(encoding="utf-8")


def _js_limit(name):
    match = re.search(rf"\b{name}:\s*([0-9_]+)", VALIDATE_JS)
    assert match, f"Parser gescheitert: `{name}` steht nicht mehr als Zahl in relay/src/validate.js."
    return int(match.group(1).replace("_", ""))


def _doc_number(pattern, was):
    match = re.search(pattern, DOC)
    assert match, (
        f"Parser gescheitert: docs/datenschutz.md nennt {was} nicht mehr in der erwarteten Form "
        f"(Muster: {pattern!r})."
    )
    return int(match.group(1))


def test_idle_retention_matches_the_relay():
    in_doc = _doc_number(r"Aufbewahrung im Leerlauf:\s*(\d+)\s*Tage", "die Frist im Leerlauf")
    in_code = _js_limit("boxIdleDays")
    assert in_doc == in_code, f"datenschutz.md sagt {in_doc} Tage, validate.js boxIdleDays ist {in_code}."


def test_every_box_retention_in_the_doc_matches_the_relay():
    """Jede „nach N Tagen Leerlauf“ und „Frist von N Tagen“ im Dokument meint die Box (#526); die
    Push-Geräte nennt es nicht so."""
    in_code = _js_limit("boxIdleDays")
    found = [int(a or b) for a, b in re.findall(r"nach (\d+) Tagen Leerlauf|Frist von (\d+) Tagen", DOC)]
    assert len(found) >= 3, (
        "Parser gescheitert: docs/datenschutz.md nennt die Frist der Box nicht mehr dreimal "
        f"(„nach N Tagen Leerlauf“/„Frist von N Tagen“), gefunden: {found}.")
    assert set(found) == {in_code}, f"datenschutz.md nennt {found}, validate.js boxIdleDays ist {in_code}."


def test_message_size_matches_the_relay():
    in_code = _js_limit("maxFrame")
    pattern = r"Größe je Nachricht: höchstens (\d+) KiB \((\d+) Bytes\)"
    match = re.search(pattern, DOC)
    assert match, (
        "Parser gescheitert: docs/datenschutz.md nennt die Größe je Nachricht nicht mehr in der erwarteten "
        f"Form (Muster: {pattern!r}).")
    kib, in_bytes = int(match.group(1)), int(match.group(2))
    assert in_bytes == in_code, f"datenschutz.md sagt {in_bytes} Bytes, validate.js maxFrame ist {in_code}."
    assert kib * 1024 == in_code, f"datenschutz.md sagt {kib} KiB, validate.js maxFrame ist {in_code} Bytes."


def test_the_doc_keeps_its_disclaimer():
    assert "keine Rechtsberatung" in DOC.split("\n\n", 2)[1]
