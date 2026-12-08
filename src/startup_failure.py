# pyright: reportOptionalMemberAccess=true
"""Text der Meldung, wenn die App beim Start scheitert (#620), Tk-frei.

Der Start bricht bei einer Datei, die sich weder lesen noch beiseitelegen lässt, bewusst ab (Audit
N4: das nächste Speichern überschriebe sie sonst ohne Kopie). Die Meldung sagt, welche Datei, wo
und warum; angezeigt wird sie von `main._report_startup_failure`.
"""
from __future__ import annotations

import os
import re
import traceback

TITLE = "Zeiterfassung kann nicht starten"
MAX_DETAIL = 300                    # Zeichen je Fehlertext: die native Meldung wächst sonst über den Schirm
TRACEBACK_LINES = 6                 # nur ohne Protokoll: mit --noconsole die einzige Spur

# Die JSON-Schreiber (`json_store`, `sync_journal`) legen `<datei>.<acht Zeichen von mkstemp>.tmp`
# an und ersetzen damit die Datei.
_TEMP_NAME = re.compile(r"\.[a-z0-9_]{8}\.tmp$")


def failure_text(exc: BaseException, log_path: str | None) -> str:
    """Die Meldung zu `exc`. `log_path` nur, wenn wirklich ein Protokoll geschrieben wird (im
    nicht beschreibbaren Datenordner gibt es keins); ohne Protokoll trägt die Meldung bei einem
    unerwarteten Fehler das Ende des Tracebacks. Wirft nie."""
    parts = [f"{TITLE}."]
    if not isinstance(exc, OSError):
        parts.append(f"Unerwarteter Fehler: {type(exc).__name__}: {_shorten(_text_of(exc))}")
    elif (path := _file_of(exc)) is None:
        parts.append(f"Ein Dateizugriff ist gescheitert ({type(exc).__name__}): {_reason(exc)}")
    else:
        parts.append(f"„{os.path.basename(path)}“ ließ sich nicht öffnen oder verändern: "
                     f"{_reason(exc)}")
        parts.append(f"Ort: {os.path.dirname(path) or '.'}")
        if isinstance(exc, PermissionError):
            parts.append("Ist die Datei in einem anderen Programm geöffnet, oder fehlen "
                         "Schreibrechte für den Ordner? Danach Zeiterfassung erneut starten.")
    if log_path:
        parts.append(f"Details im Protokoll:\n{log_path}")
    elif not isinstance(exc, OSError) and (tail := _traceback_tail(exc)):
        parts.append(f"Details:\n{tail}")
    return "\n\n".join(parts)


def _file_of(exc: OSError) -> str | None:
    """Die betroffene Datei: `filename` (bei `os.replace` die Quelle, nicht das Ziel), der Temp-Name
    eines Schreibers als die Datei, die er ersetzen wollte."""
    name = exc.filename
    if isinstance(name, bytes):
        name = name.decode("utf-8", "replace")      # `fsdecode` würfe unter Windows bei ungültigen Bytes
    if not isinstance(name, str) or not name:
        return None
    return _TEMP_NAME.sub("", name)


def _reason(exc: OSError) -> str:
    text = exc.strerror if isinstance(exc.strerror, str) and exc.strerror else _text_of(exc)
    return _shorten(text) or "ohne Angabe"


def _text_of(exc: BaseException) -> str:
    try:
        return str(exc)
    except Exception:
        # Bewusst alles: ein kaputtes `__str__` darf die Meldung nicht verhindern, der Typ reicht.
        return ""


def _traceback_tail(exc: BaseException) -> str:
    try:
        lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
    except Exception:
        # Bewusst alles: der Traceback ist Zugabe, die Meldung steht auch ohne ihn.
        return ""
    return "\n".join("".join(lines).strip().splitlines()[-TRACEBACK_LINES:])


def _shorten(text: str) -> str:
    """Eine Zeile, höchstens `MAX_DETAIL` Zeichen."""
    text = " ".join(text.split())
    return text if len(text) <= MAX_DETAIL else text[:MAX_DETAIL - 1] + "…"
