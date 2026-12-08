# pyright: reportOptionalMemberAccess=true
"""Wer den modalen Grab bekommt, wenn ein Dialog schließt (#260, #602, #603), Tk-frei.

Tk kennt keinen Grab-Stack: `grab_set` merkt sich nicht, wer vorher den Grab hielt. Die Kette
merkt sich zu jedem modalen Dialog (Fensterpfad) seinen Vorgänger. Schließt ein Dialog außer der
Reihe (Fensterkreuz unter X11 trotz Grab), erbt, wer ihn als Vorgänger hatte, dessen Vorgänger.
Ist der Vorgänger beim Schließen verborgen (Tray, minimiert), kann er den Grab nicht nehmen: er
wartet darauf bis zu seinem nächsten `<Map>`. Die Tk-Aufrufe macht `chrome.take_modal_grab`.
"""
from __future__ import annotations


class GrabChain:
    """Nicht thread-sicher: lebt wie alle Tk-Aufrufe im UI-Thread."""

    def __init__(self) -> None:
        self._previous: dict[str, str] = {}     # jeder registrierte Dialog → Vorgänger ("" ohne)
        self._waiting = ""                      # Vorgänger, der den Grab beim nächsten <Map> nimmt

    def opened(self, dialog: str, previous: str) -> None:
        """Registriert einen modalen Dialog mit dem Halter vor seinem `grab_set` (`""` ohne). Ein
        Dialog ohne Halter erbt einen wartenden Vorgänger: der hält den Grab nur noch nicht wieder."""
        if dialog in self._previous:
            return
        if previous == dialog:
            previous = ""
        if not previous and self._waiting:
            previous, self._waiting = self._waiting, ""
        self._previous[dialog] = previous

    def closed(self, dialog: str) -> str:
        """Trägt `dialog` aus und liefert seinen Vorgänger (`""` ohne oder unbekannt). Wer `dialog`
        als Vorgänger hatte oder auf den Grab für ihn wartete, rückt auf dessen Vorgänger nach."""
        previous = self._previous.pop(dialog, "")
        for other, held in self._previous.items():
            if held == dialog:
                self._previous[other] = previous
        if self._waiting == dialog:
            self._waiting = previous if previous in self._previous else ""
        return previous

    def decide(self, dialog: str, target: str, *, holder: str, alive: bool, viewable: bool) -> str:
        """Was mit dem Grab geschieht, nachdem `dialog` geschlossen hat und `target` sein Vorgänger
        war: `"now"` (zurückgeben), `"on_map"` (beim nächsten `<Map>` von `target`) oder
        `"none"`. `holder` ist der Halter jetzt; einer, der nicht `dialog` ist, behält ihn. Warten
        kann nur ein registrierter Dialog: nur an ihm hängt ein `<Map>`-Handler."""
        if not target or (holder and holder != dialog) or not alive:
            return "none"
        if viewable:
            if self._waiting == target:
                self._waiting = ""
            return "now"
        if target not in self._previous:
            return "none"
        self._waiting = target
        return "on_map"

    def mapped(self, window: str, *, holder: str) -> bool:
        """Ob `window` beim `<Map>` den Grab nehmen soll: nur ein wartender Dialog, und nur, wenn kein
        anderer ihn hält. Hält ihn ein anderer, wartet er weiter."""
        if window != self._waiting or (holder and holder != window):
            return False
        self._waiting = ""
        return True
