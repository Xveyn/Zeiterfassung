# src/theme/form_logic.py
# pyright: reportOptionalMemberAccess=true
"""Tk-freie Entscheidungen der Formular-Bausteine (`theme/form.py`, #132).

Was hier liegt, braucht kein Fenster und ist deshalb testbar: welche
abhängigen Optionen aktiv sind, wohin ein Mausrad-Schritt geht und wie hoch
ein scrollbarer Tab-Körper werden darf.
`form.py` ruft nur noch hierher und setzt das Ergebnis in Tk um.

Unterste Schicht neben `palette`: reine stdlib, hängt an nichts.
"""

import math
from collections.abc import Mapping, Sequence
from typing import Literal

# Höhe eines scrollbaren Formular-Körpers bei 100 % Skalierung (unter Windows
# etwa der Tab-Körper des alten App-Tabs).
BODY_MAX_HEIGHT = 600
# Abstand, den der Körper zum Bildschirmrand lassen muss, in zwei Teilen:
# `SCREEN_MARGIN` für Titelleiste und Taskleiste — die wachsen NICHT mit der
# App-Skalierung —, `DIALOG_CHROME` (mitskaliert) für Reiterleiste und
# Knopfreihe des Dialogs. Ein einziger skalierter Wert wäre bei 100 % auf einem
# 768p-Schirm zu knapp (der Dialog ragte unter die Taskleiste) und bei 200 %
# doppelt so groß wie nötig.
SCREEN_MARGIN = 100
DIALOG_CHROME = 110
# Untergrenze auf winzigen Bildschirmen — darunter wäre der Körper nicht
# mehr bedienbar, selbst mit Scrollleiste.
MIN_BODY_HEIGHT = 200
# Scroll-Schrittweite eines Formulars bei 100 % (`yscrollincrement`, px,
# mitskaliert). Ohne feste Schrittweite rechnet der Canvas in Zehnteln der
# sichtbaren Höhe — auf einem macOS-Trackpad, das viele kleine Deltas
# schickt, sprang die Seite dadurch.
WHEEL_STEP = 20
# Schritte je Raste eines klassischen Mausrads (Windows, X11): drei mal
# `WHEEL_STEP` fühlt sich an wie in anderen Anwendungen.
NOTCH_UNITS = 3

WheelRoute = Literal["widget", "form", "form_block"]

# Widgets, die das Mausrad selbst auswerten (eigene Klassen-Bindings).
_SELF_SCROLLING = frozenset({"Text", "Listbox"})
# Widgets, die beim Rad ihren WERT ändern — beim Scrollen des Formulars
# verstellte man sie sonst versehentlich. Spinbox/TSpinbox ändern ihren Wert
# beim Rad genau wie die Combobox, auch wenn `form.py` heute keine Spinbox
# baut — die Falle träfe den nächsten, der eine ergänzt.
_VALUE_ON_WHEEL = frozenset({"TCombobox", "TSpinbox", "Spinbox"})


def enabled_states(
    parents: Mapping[str, str | None], values: Mapping[str, bool],
) -> dict[str, bool]:
    """Welche Gruppen abhängiger Optionen aktiv sind.

    `parents` ordnet jeder Gruppe ihre übergeordnete Gruppe zu (None = oberste
    Ebene), `values` den Zustand ihres Schalters. Aktiv ist eine Gruppe genau
    dann, wenn ihr eigener Schalter UND alle Schalter darüber an sind — ein
    eingeschalteter Unterpunkt unter einem ausgeschalteten Hauptpunkt bleibt
    grau. Fehlt ein Schalterwert, gilt er als aus. Ein Zyklus ist ein
    Programmierfehler und wirft ValueError."""
    result: dict[str, bool] = {}

    def resolve(group: str, seen: frozenset[str]) -> bool:
        if group in result:
            return result[group]
        if group in seen:
            raise ValueError(f"Zyklus in den Abhängigkeiten bei {group!r}")
        parent = parents.get(group)
        active = bool(values.get(group, False))
        if parent is not None:
            active = resolve(parent, seen | {group}) and active
        result[group] = active
        return active

    for group in parents:
        resolve(group, frozenset())
    return {group: result[group] for group in parents}


def wheel_units(system: str, delta: int, num: int | None) -> int:
    """Scrollschritte (`yview_scroll`-Einheiten, positiv = nach unten) aus
    einem Mausrad-Event.

    X11 meldet das Rad als Taste 4 (hoch) / 5 (runter), Windows als `delta`
    in Vielfachen von 120, macOS als kleine Rohwerte. Touchpads unter Windows
    liefern Bruchteile von 120 — die zählen als ein Schritt statt als null,
    sonst stünde das Formular beim sanften Wischen still."""
    if num == 4:
        return -1
    if num == 5:
        return 1
    if delta == 0:
        return 0
    if system == "Darwin":
        return -delta
    steps = int(delta / 120)
    if steps == 0:
        steps = 1 if delta > 0 else -1
    return -steps


def scroll_units(system: str, delta: int, num: int | None) -> int:
    """`yview_scroll`-Einheiten (à `WHEEL_STEP`) aus einem Mausrad-Event.

    Eine Raste (Windows, X11) zählt `NOTCH_UNITS` Einheiten. macOS liefert
    Rohwerte, die schon fein genug sind — die bleiben, wie `wheel_units` sie
    liest."""
    units = wheel_units(system, delta, num)
    if system == "Darwin" and num is None:
        return units
    return units * NOTCH_UNITS


def scroll_target(item_top: int, item_height: int, first: float, last: float,
                  total: int, step: int = 1) -> float | None:
    """Wohin gescrollt werden muss, damit ein Feld sichtbar ist.

    `item_top`/`item_height` in px relativ zum Formularkörper, `first`/`last`
    der sichtbare Bereich als Anteil (`canvas.yview()`), `total` die volle
    Körperhöhe. Liefert den neuen `yview_moveto`-Wert oder `None`, wenn das
    Feld schon ganz sichtbar ist. Liegt es darüber (oder ist es höher als der
    Sichtbereich), kommt seine Oberkante an den oberen Rand, sonst seine
    Unterkante an den unteren.

    `step` ist das `yscrollincrement` des Canvas: Tk rundet jedes Ziel auf das
    nächste Vielfache und schnitte das Feld sonst um bis zu eine halbe
    Schrittweite an (Xveyn#669). Im Zweifel bleibt die Oberkante sichtbar."""
    if total <= 0:
        return None
    view_top = first * total
    view_height = (last - first) * total
    item_bottom = item_top + item_height
    if item_top >= view_top and item_bottom <= view_top + view_height:
        return None
    top_aligned = item_top // step * step
    if item_top < view_top or item_height >= view_height:
        target = top_aligned
    else:
        # `view_height` trägt Fließkomma-Reste, die sonst einen Schritt zu viel ergäben.
        bottom_aligned = math.ceil(round(item_bottom - view_height, 3) / step) * step
        target = min(bottom_aligned, top_aligned)
    return round(max(0.0, target / total), 6)


def wheel_route(widget_class: str, can_scroll: bool = True) -> WheelRoute:
    """Wohin ein Mausrad-Schritt über einem Widget dieser Klasse geht:
    `"widget"` — das Widget scrollt selbst, das Formular bleibt stehen;
    `"form_block"` — das Formular scrollt, das Widget darf den Schritt NICHT
    sehen; `"form"` — das Formular scrollt.

    `can_scroll=False` meldet ein Text/eine Listbox ohne Überlauf: das Rad
    ginge dort ins Leere, das Formular stünde still. Dann scrollt es."""
    if widget_class in _SELF_SCROLLING:
        return "widget" if can_scroll else "form"
    if widget_class in _VALUE_ON_WHEEL:
        return "form_block"
    return "form"


def in_popdown(path: str) -> bool:
    """True, wenn der Tk-Pfad in der Auswahlliste einer Combobox liegt.

    Die Liste (`<combobox>.popdown`) ist ein eigenes Fenster, hängt im Pfad aber
    UNTER der Combobox und damit unter dem Formular — `is_descendant` hielte sie
    für einen Teil davon. Ein Mausrad-Schritt dort darf das Formular nicht
    scrollen: die offene Liste bliebe stehen, und das Feld rutschte unter ihr weg
    (bei einer Liste ohne Überlauf, die das Rad nach `wheel_route` ans Formular
    abgäbe — Erinnerungen, „Fällt er aufs Wochenende")."""
    return "popdown" in path.split(".")


def focus_scrolls(path: str, body: str) -> bool:
    """Ob ein FocusIn auf `path` das Formular zum Feld scrollen darf.

    Nur für echte Kinder des Körpers `body`. Der Körper selbst bekommt beim
    Fokuswechsel ebenfalls ein FocusIn (Oberkante 0, Höhe = Gesamthöhe) —
    `scroll_target` spränge dafür ohne Übergang nach oben. Die Auswahlliste
    einer Combobox hängt im Pfad unter dem Körper, ist aber ein eigenes Fenster
    (s. `in_popdown`)."""
    return path != body and is_descendant(path, body) and not in_popdown(path)


def is_descendant(path: str, ancestor: str) -> bool:
    """True, wenn der Tk-Pfad `path` das Widget `ancestor` selbst oder eines
    seiner Kinder bezeichnet. Verglichen wird komponentenweise — `.!canvas2`
    ist kein Kind von `.!canvas`, auch wenn der String so beginnt."""
    if ancestor == ".":
        return path.startswith(".")
    return path == ancestor or path.startswith(ancestor + ".")


def body_height(natural: int, scale: float, screen_height: int) -> int:
    """Sichtbare Höhe eines scrollbaren Formular-Körpers.

    Höchstens `BODY_MAX_HEIGHT` (mitskaliert) und höchstens so viel, wie der
    Bildschirm abzüglich `SCREEN_MARGIN` und `DIALOG_CHROME` (mitskaliert)
    hergibt — aber nie weniger als
    `MIN_BODY_HEIGHT`. Kurze Formulare behalten ihre natürliche Höhe; die
    Untergrenze polstert sie nicht auf."""
    cap = round(BODY_MAX_HEIGHT * scale)
    room = screen_height - SCREEN_MARGIN - round(DIALOG_CHROME * scale)
    limit = max(MIN_BODY_HEIGHT, min(cap, room))
    return min(natural, limit)


def pane_width(tab_bar: int, tabs: Sequence[tuple[int, bool]],
               scrollbar: int) -> int:
    """Feste Breite der Reiterfläche eines Dialogs mit `Form`-Reitern (#206).

    `tabs` sind die natürlichen Breiten der Reiter, jeweils mit der Angabe, ob
    der Reiter scrollt: ein scrollender Reiter bekommt `scrollbar` dazu, und
    zwar von Anfang an — erschiene die Leiste erst später, verschöbe sie die
    Breite. Nie schmaler als die Tab-Leiste. Der Dialog setzt das Ergebnis
    einmal als `-width` des Notebooks; danach kann kein Reiter die Breite
    mehr ändern."""
    widest = max((w + (scrollbar if scrolls else 0) for w, scrolls in tabs),
                 default=0)
    return max(tab_bar, widest)


def hint_wrap(pane: int, indent: int, edge: int, floor: int) -> int:
    """Umbruchbreite eines Hinweises in einer Reiterfläche der Breite `pane`:
    abzüglich seiner Einrückung und des rechten Rands, nie unter `floor`."""
    return max(floor, pane - indent - edge)
