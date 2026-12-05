# pyright: reportOptionalMemberAccess=true
"""Der einmalige Hinweis nach einer Lade-Reparatur der Stores (#242, #486), Tk-frei.

Ein Hinweis für alle Stores, die beim Start etwas verworfen oder repariert haben,
mit dem Ort der Sicherung je Datei. Die Texte nennen nur Anzahlen und Pfade, nie
Inhalte (Krankheitstage sind Gesundheitsdaten)."""
from __future__ import annotations

import os
from typing import Any, Final, Iterable

from src.json_store import RepairNotice

STORAGE: Final = "Zeiterfassungsdaten"
RESERVATIONS: Final = "Reservierungen"
VACATIONS: Final = "Urlaub"
SICK: Final = "Krankheitstage"

Repair = tuple[str, RepairNotice]       # (welche Daten, was die Reparatur hinterlassen hat)


def collect_repairs(stores: Iterable[tuple[str, Any]]) -> list[Repair]:
    """Die Reparaturen der übergebenen Stores in ihrer Reihenfolge. Ein fehlender Store
    (`None`) und ein Wert, der kein `RepairNotice` ist, zählen nicht."""
    repairs: list[Repair] = []
    for label, store in stores:
        notice = getattr(store, "repair_notice", None)
        if isinstance(notice, RepairNotice):
            repairs.append((label, notice))
    return repairs


def repair_notice_text(repairs: list[Repair]) -> tuple[str, str]:
    """(Titel, Text) des Dialogs: je Store, was verworfen wurde und wo die
    unveränderte Kopie liegt."""
    title = f"{repairs[0][0]} repariert" if len(repairs) == 1 else "Gespeicherte Daten repariert"
    blocks = []
    for label, notice in repairs:
        if notice.backup_path:
            where = f"Sicherung: {notice.backup_path}"
        else:
            where = ("Eine Sicherung war nicht möglich. Die Datei bleibt unverändert, "
                     "bis die nächste Speicherung sie überschreibt.")
        blocks.append(f"{label}: {notice.problems}\n{where}")
    text = ("Beim Start waren Teile der gespeicherten Daten unbrauchbar und wurden "
            "verworfen bzw. repariert.\n\n" + "\n\n".join(blocks))
    if all(notice.backup_path for _label, notice in repairs):
        text += "\n\nFehlt etwas, steht es in der Sicherung noch drin."
    return title, text


def repair_toast_text(repairs: list[Repair]) -> str:
    """Kurzform für den Tray-Toast (Start mit --minimized)."""
    if len(repairs) == 1:
        label, notice = repairs[0]
        if notice.backup_path:
            return f"{label} repariert, Sicherung: {os.path.basename(notice.backup_path)}"
        return f"{label} repariert, aber ohne Sicherung (siehe Log)."
    labels = ", ".join(label for label, _notice in repairs)
    if all(notice.backup_path for _label, notice in repairs):
        return f"Gespeicherte Daten repariert ({labels}), Sicherungen im Datenordner."
    return f"Gespeicherte Daten repariert ({labels}), nicht alle mit Sicherung (siehe Log)."


def repair_log_text(repairs: list[Repair]) -> str:
    """Eine Logzeile, wenn weder Fenster noch Tray den Hinweis zeigen können."""
    parts = [f"{label} (Sicherung: {notice.backup_path})" if notice.backup_path
             else f"{label} (ohne Sicherung)" for label, notice in repairs]
    return "Gespeicherte Daten repariert: " + ", ".join(parts)
