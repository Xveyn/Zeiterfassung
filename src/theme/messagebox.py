# src/theme/messagebox.py
"""Themed Drop-ins für die `tkinter.messagebox`-Familie.

ACHTUNG, bewusste Zweiteilung (Audit N14): diese Dialoge sind für
BEKANNTE, erwartete Fehler. Unerwartete Fehler (die generischen
`except`-Zweige mit Traceback) nutzen weiterhin das ROHE
`tkinter.messagebox.showerror` — ein themed Dialog baut selbst Tk-Widgets
auf und könnte im bereits gestörten Zustand genau die Meldung
verschlucken, die er zeigen soll.
"""

import tkinter as tk
from typing import Literal

from src.theme.palette import BG, CELL_BG, TEXT
from src.theme.fonts import FONT, px
from src.theme.widgets import primary_button, secondary_button, set_primary_button_enabled
from src.theme.geometry import center_dialog_on_parent
from src.theme.chrome import create_dialog, take_modal_grab


def run_modal(dialog):
    """Setzt den modalen Grab und wartet auf den Dialog. Den Grab gibt `chrome.take_modal_grab` beim
    Schließen an den Vorgänger zurück: Tk kennt keinen Grab-Stack, ein bereits modaler Dialog (die
    Einstellungen) wäre nach einer Rückfrage sonst nicht mehr modal."""
    take_modal_grab(dialog)
    dialog.wait_window()


def themed_askyesno(parent, title: str, message: str, lock_ms: int = 0) -> bool:
    """Modaler Ja/Nein-Dialog im App-Theme. Drop-in für `messagebox.askyesno`.

    Eigener Toplevel statt der Tk-Messagebox, damit die DWM-Titelleiste
    (apply_dark_titlebar) und die Theme-Farben angewendet werden können —
    `tkinter.messagebox.*` ist eine Black-Box ohne Customization-Hooks.

    lock_ms: optionaler kurzer Lock nach dem Öffnen, analog zu
    `themed_ask_delete_choice` — verhindert versehentliches Sofort-Bestätigen
    bei Lösch-Rückfragen (z.B. genau eine löschbare Einheit am Tag).
    """
    return _ask_yes_no(parent, title, message, lock_ms, option=None)[0]


def themed_askyesno_with_option(parent, title: str, message: str, option: str,
                                lock_ms: int = 0) -> tuple[bool, bool]:
    """Ja/Nein-Rückfrage wie `themed_askyesno` mit einem Häkchen darunter, das anfangs aus ist.
    Rückgabe `(bestätigt, Häkchen gesetzt)`; Nein, Escape und das Fensterkreuz geben `(False, False)`."""
    return _ask_yes_no(parent, title, message, lock_ms, option=option)


def _ask_yes_no(parent, title: str, message: str, lock_ms: int, *, option: str | None) -> tuple[bool, bool]:
    dialog = create_dialog(parent, title, modal=False, escape_closes=False)

    result = {"value": (False, False)}
    unlock = {"ready": lock_ms <= 0}
    checked = tk.BooleanVar(value=False)

    tk.Label(
        dialog, text=message, font=FONT, bg=BG, fg=TEXT,
        wraplength=px(380), justify="left",
    ).pack(padx=24, pady=(20, 14 if option is None else 10))

    def click_yes():
        if not unlock["ready"]:
            return
        result["value"] = (True, checked.get())
        dialog.destroy()

    def click_no():
        dialog.destroy()

    if option is not None:
        box = tk.Checkbutton(
            dialog, text=option, variable=checked, font=FONT,
            bg=BG, fg=TEXT, selectcolor=CELL_BG,
            activebackground=BG, activeforeground=TEXT, cursor="hand2",
            wraplength=px(360), justify="left",
        )
        box.pack(padx=28, anchor="w")
        # Unter X11 schaltet die Klassenbindung `<Return>` ein fokussiertes Häkchen um, bevor die Bindung des
        # Dialogs bestätigt: Return hieße dort „umschalten und Ja“. Am Häkchen selbst gilt nur „Ja“.
        box.bind("<Return>", lambda e: (click_yes(), "break")[1])

    btn_frame = tk.Frame(dialog, bg=BG)
    btn_frame.pack(pady=(0 if option is None else 14, 18))
    yes_btn = primary_button(btn_frame, "Ja", click_yes)
    yes_btn.pack(side=tk.LEFT, padx=6)
    secondary_button(btn_frame, "Nein", click_no).pack(side=tk.LEFT, padx=6)

    if lock_ms > 0:
        set_primary_button_enabled(yes_btn, False)

        def _unlock():
            unlock["ready"] = True
            set_primary_button_enabled(yes_btn, True)
        dialog.after(lock_ms, _unlock)

    dialog.bind("<Return>", lambda e: click_yes())
    dialog.bind("<Escape>", lambda e: click_no())
    dialog.protocol("WM_DELETE_WINDOW", click_no)

    center_dialog_on_parent(dialog, parent)
    run_modal(dialog)
    return result["value"]


def themed_ask_action(parent, title: str, message: str, action_label: str,
                      close_label: str = "Schließen", lock_ms: int = 0) -> bool:
    """Meldung mit einem zusätzlichen Aktionsknopf. True nur, wenn der Nutzer
    die Aktion wählt; Schließen, Escape und das Fensterkreuz geben False.

    lock_ms: optionaler kurzer Lock des Aktionsknopfs nach dem Öffnen, wie bei
    `themed_askyesno` — öffnet ein Kalenderklick die Meldung, landete der
    zweite Klick eines Doppelklicks sonst auf der Aktion."""
    dialog = create_dialog(parent, title, modal=False, escape_closes=False)
    result = {"value": False}
    unlock = {"ready": lock_ms <= 0}

    tk.Label(
        dialog, text=message, font=FONT, bg=BG, fg=TEXT,
        wraplength=px(380), justify="left",
    ).pack(padx=24, pady=(20, 14))

    def click_action():
        if not unlock["ready"]:
            return
        result["value"] = True
        dialog.destroy()

    btn_frame = tk.Frame(dialog, bg=BG)
    btn_frame.pack(pady=(0, 18))
    action_btn = primary_button(btn_frame, action_label, click_action)
    action_btn.pack(side=tk.LEFT, padx=6)
    secondary_button(btn_frame, close_label, dialog.destroy).pack(
        side=tk.LEFT, padx=6)

    if lock_ms > 0:
        set_primary_button_enabled(action_btn, False)

        def _unlock():
            unlock["ready"] = True
            set_primary_button_enabled(action_btn, True)
        dialog.after(lock_ms, _unlock)

    dialog.bind("<Return>", lambda e: dialog.destroy())
    dialog.bind("<Escape>", lambda e: dialog.destroy())
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)

    center_dialog_on_parent(dialog, parent)
    run_modal(dialog)
    return result["value"]


def themed_ask_delete_choice(parent, title: str, message: str, options, lock_ms: int = 0):
    """Modaler Lösch-Dialog mit Checkboxen — das Gegenstück zu `themed_askyesno`
    für Tage, an denen mehrere löschbare Objekte liegen (Ist-Zeit UND
    Reservierung).

    `options` ist eine Liste von (key, label)-Tupeln; alle Checkboxen sind
    vorausgewählt. Rückgabe: die Menge der angehakten keys, die der User mit
    „Löschen" bestätigt — oder None bei Abbruch (Escape / Schließen /
    „Abbrechen"). Sind alle Checkboxen abgewählt, ist „Löschen" deaktiviert
    (gedämpfter Rotton, nicht klickbar) — so kann der Klick nicht versehentlich
    den Dialog schließen und auf einem Kalendertag dahinter landen.
    """
    dialog = create_dialog(parent, title, modal=False, escape_closes=False)

    result: dict[str, set[str] | None] = {"value": None}
    # Optionaler kurzer Lock nach dem Öffnen: verhindert versehentliches
    # Sofort-Löschen, wenn (wie üblich) alle Optionen vorausgewählt sind.
    unlock = {"ready": lock_ms <= 0}

    tk.Label(
        dialog, text=message, font=FONT, bg=BG, fg=TEXT,
        wraplength=px(380), justify="left",
    ).pack(padx=24, pady=(20, 10))

    checkbuttons = []
    vars_by_key = {}
    for key, label in options:
        var = tk.BooleanVar(value=True)
        vars_by_key[key] = var
        cb = tk.Checkbutton(
            dialog, text=label, variable=var, font=FONT,
            bg=BG, fg=TEXT, selectcolor=CELL_BG,
            activebackground=BG, activeforeground=TEXT, cursor="hand2",
        )
        cb.pack(padx=28, anchor="w")
        checkbuttons.append(cb)

    def click_delete():
        if not unlock["ready"]:
            return
        selected = {key for key, var in vars_by_key.items() if var.get()}
        # Leere Auswahl ist ein No-Op: Dialog NICHT schließen, sonst landet der
        # Klick auf einem Kalendertag dahinter und öffnet den Speichern-Dialog.
        if not selected:
            return
        result["value"] = selected
        dialog.destroy()

    def click_cancel():
        dialog.destroy()

    btn_frame = tk.Frame(dialog, bg=BG)
    btn_frame.pack(pady=(14, 18))
    delete_btn = primary_button(btn_frame, "Löschen", click_delete)
    delete_btn.pack(side=tk.LEFT, padx=6)
    secondary_button(btn_frame, "Abbrechen", click_cancel).pack(side=tk.LEFT, padx=6)

    def _refresh_delete_btn(*_):
        # Löschen nur klickbar, wenn der Lock abgelaufen ist UND mind. eine
        # Option gewählt ist.
        set_primary_button_enabled(
            delete_btn,
            unlock["ready"] and any(var.get() for var in vars_by_key.values()))

    for cb in checkbuttons:
        cb.config(command=_refresh_delete_btn)
        # Wie in `_ask_yes_no` (X11-Klassenbindung): sonst löschte Return die eben umgeschaltete Auswahl.
        cb.bind("<Return>", lambda e: (click_delete(), "break")[1])

    if lock_ms > 0:
        def _unlock():
            unlock["ready"] = True
            _refresh_delete_btn()
        dialog.after(lock_ms, _unlock)
    _refresh_delete_btn()

    dialog.bind("<Return>", lambda e: click_delete())
    dialog.bind("<Escape>", lambda e: click_cancel())
    dialog.protocol("WM_DELETE_WINDOW", click_cancel)

    center_dialog_on_parent(dialog, parent)
    run_modal(dialog)
    return result["value"]


SaveChoice = Literal["save", "discard", "cancel"]


def themed_ask_save_changes(parent, tab_title: str) -> SaveChoice:
    """Rückfrage beim Verlassen eines Tabs mit ungespeicherten Änderungen
    (Einstellungs-Dialog, #132): „Speichern" · „Verwerfen" · „Zurück".

    Rückgabe `"save"`, `"discard"` oder `"cancel"`. Escape, das X und
    „Zurück" sind `"cancel"` — wer nur weg will, verliert dabei nichts.
    Enter ist „Speichern", der hervorgehobene Knopf."""
    dialog = create_dialog(parent, "Ungespeicherte Änderungen",
                           modal=False, escape_closes=False)

    result: dict[str, SaveChoice] = {"value": "cancel"}

    tk.Label(
        dialog,
        text=f"Im Tab „{tab_title}“ gibt es ungespeicherte Änderungen.\nSollen sie gespeichert werden?",
        font=FONT, bg=BG, fg=TEXT, wraplength=px(380), justify="left",
    ).pack(padx=24, pady=(20, 14))

    def choose(value: SaveChoice):
        result["value"] = value
        dialog.destroy()

    btn_frame = tk.Frame(dialog, bg=BG)
    btn_frame.pack(pady=(0, 18))
    primary_button(btn_frame, "Speichern", lambda: choose("save")).pack(
        side=tk.LEFT, padx=6)
    secondary_button(btn_frame, "Verwerfen", lambda: choose("discard")).pack(
        side=tk.LEFT, padx=6)
    secondary_button(btn_frame, "Zurück", lambda: choose("cancel")).pack(
        side=tk.LEFT, padx=6)

    dialog.bind("<Return>", lambda e: choose("save"))
    dialog.bind("<Escape>", lambda e: choose("cancel"))
    dialog.protocol("WM_DELETE_WINDOW", lambda: choose("cancel"))

    center_dialog_on_parent(dialog, parent)
    run_modal(dialog)
    return result["value"]


def _themed_ok_dialog(parent, title: str, message: str,
                      copyable: bool = False,
                      copy_text: str | None = None) -> None:
    """Modaler OK-Dialog im App-Theme — Basis für info/warning/error.

    Eigener Toplevel mit Dark-Theme-Farben und gebrandeter Titelleiste
    (`tkinter.messagebox.*` ist eine Black-Box ohne Customization-Hooks).

    `copyable`: zusätzlicher „Kopieren"-Knopf, der den Meldungstext in die
    Zwischenablage legt — für Texte mit Pfaden/URLs, die sich sonst nur
    abtippen ließen (das `tk.Label` ist nicht markierbar).
    `copy_text`: kopiert statt der ganzen Meldung nur diesen Text (z. B. einen
    Terminal-Befehl) und beschriftet den Knopf entsprechend. Die Rückmeldung
    steht als eigene Zeile, nicht im Knopf — „Kopiert ✓" las sich wie ein
    Knopfname.
    """
    dialog = create_dialog(parent, title, modal=False, escape_closes=False)

    tk.Label(
        dialog, text=message, font=FONT, bg=BG, fg=TEXT,
        wraplength=px(380), justify="left",
    ).pack(padx=24, pady=(20, 14))

    feedback = tk.Label(dialog, text="", font=FONT, bg=BG, fg=TEXT)
    feedback.pack(pady=(0, 6))
    btn_frame = tk.Frame(dialog, bg=BG)
    btn_frame.pack(pady=(0, 18))
    if copyable or copy_text:
        def copy():
            dialog.clipboard_clear()
            dialog.clipboard_append(copy_text or message)
            feedback.config(text="In die Zwischenablage kopiert")
        copy_btn = secondary_button(
            btn_frame, "Befehl kopieren" if copy_text else "Kopieren", copy)
        copy_btn.pack(side=tk.LEFT, padx=6)
    primary_button(btn_frame, "OK", dialog.destroy).pack(side=tk.LEFT, padx=6)

    dialog.bind("<Return>", lambda e: dialog.destroy())
    dialog.bind("<Escape>", lambda e: dialog.destroy())
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)

    center_dialog_on_parent(dialog, parent)
    run_modal(dialog)


def themed_showinfo(parent, title: str, message: str,
                    copyable: bool = False,
                    copy_text: str | None = None) -> None:
    """Modaler Info-Dialog im App-Theme. Drop-in für `messagebox.showinfo`."""
    _themed_ok_dialog(parent, title, message, copyable, copy_text)


def themed_showwarning(parent, title: str, message: str) -> None:
    """Modaler Warn-Dialog im App-Theme. Drop-in für `messagebox.showwarning`."""
    _themed_ok_dialog(parent, title, message)


def themed_showerror(parent, title: str, message: str) -> None:
    """Modaler Fehler-Dialog im App-Theme. Drop-in für `messagebox.showerror`.

    Nur für **bekannte, erwartete** Fehler (Validierung, „Keine Einträge" …);
    für unerwartete mit Traceback bleibt das rohe `messagebox.showerror`
    (s. Modul-Docstring; CLAUDE.md, „UI-Fehler sichtbar machen")."""
    _themed_ok_dialog(parent, title, message)
