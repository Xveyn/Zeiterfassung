# pyright: reportOptionalMemberAccess=true
"""Pro-Tag-Wahl beim Import („Pro Tag entscheiden“, #686), Tk-frei: die Wahl je
Konflikttag, ihre Anzeigetexte und die Entscheidungen für `share.apply_import`
bzw. `share.apply_reservation_import`. Der Dialog steht in
`dialogs/import_dialog.py`."""

import datetime
from typing import Any

from src.time_utils import DAYS_DE, WEEKDAYS_DE_FULL, format_iso_date

LOCAL = "L"
IMPORT = "I"

_CHOICE_TEXT = {LOCAL: "lokal", IMPORT: "Import"}

_MIN_LINES = 3
_MAX_LINES = 8


def text_lines(needed: int) -> int:
    """Höhe eines Stand-Felds in Zeilen. Begrenzt, damit beide Felder auch bei
    großer Skalierung auf den Bildschirm passen; was darüber liegt, scrollt."""
    return max(_MIN_LINES, min(needed, _MAX_LINES))


class DayChoices:
    """Wahl je Konflikttag eines `share._diff_records`-Ergebnisses, angesprochen
    über die Position in `diff["conflicts"]`. Vorbelegt ist der lokale Stand:
    ohne ausdrückliche Wahl wird nichts überschrieben.

    `has_pause`: Reservierungen tragen in der Share-Datei keine Pause."""

    def __init__(self, diff: dict[str, Any], has_pause: bool) -> None:
        self._additions: list[tuple[str, dict[str, Any]]] = diff["additions"]
        self._conflicts: list[tuple[str, dict[str, Any], dict[str, Any]]] = (
            diff["conflicts"])
        self._has_pause = has_pause
        self._choices = [LOCAL] * len(self._conflicts)

    def __len__(self) -> int:
        return len(self._conflicts)

    def get(self, pos: int) -> str:
        return self._choices[pos]

    def set(self, pos: int, choice: str) -> None:
        self._choices[pos] = choice

    def set_all(self, choice: str) -> None:
        self._choices = [choice] * len(self._conflicts)

    def row_label(self, pos: int) -> str:
        date = self._conflicts[pos][0]
        weekday = DAYS_DE[datetime.date.fromisoformat(date).weekday()]
        return (f"{weekday}, {format_iso_date(date)} · "
                f"{_CHOICE_TEXT[self._choices[pos]]}")

    def title(self, pos: int) -> str:
        date = self._conflicts[pos][0]
        weekday = WEEKDAYS_DE_FULL[datetime.date.fromisoformat(date).weekday()]
        return f"{weekday}, {format_iso_date(date)}"

    def texts(self, pos: int) -> tuple[str, str]:
        """Lokaler und importierter Stand des Tages, eine Zeile je Slot."""
        _date, local, shared = self._conflicts[pos]
        return self._record_text(local), self._record_text(shared)

    def max_lines(self) -> int:
        """Slots des vollsten Tages über beide Stände (ohne Zeilenumbruch)."""
        return max((len(rec.get("slots") or [])
                    for _date, *recs in self._conflicts for rec in recs),
                   default=0)

    def decisions(self) -> list[dict[str, Any]]:
        """Neue Tage und die Konflikttage, für die der Import gewählt ist."""
        chosen = [(date, shared) for (date, _local, shared), choice
                  in zip(self._conflicts, self._choices, strict=True)
                  if choice == IMPORT]
        return [{"date": d, "entry": e} for d, e in [*self._additions, *chosen]]

    def _record_text(self, rec: dict[str, Any]) -> str:
        return "\n".join(
            self._slot_text(s) for s in rec.get("slots") or []) or "—"

    def _slot_text(self, slot: dict[str, Any]) -> str:
        parts = [f"{slot['start']} – {slot['end']}"]
        if self._has_pause:
            parts.append(f"Pause {slot.get('pause', 0)} min")
        if slot.get("kategorie"):
            parts.append(slot["kategorie"])
        return " · ".join(parts)
