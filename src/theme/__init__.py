# src/theme/__init__.py
"""Dark-Theme der App — Palette, Fonts, Widget-Fabriken, Fenster-Chrome,
themed Messageboxen und Dialog-Geometrie.

Dieses `__init__` re-exportiert die Oberfläche der Teilmodule; Aufrufer
importieren `from src.theme import ...`, nicht aus den Teilmodulen.

Schichtung — zyklenfrei und in dieser Reihenfolge importierbar:

    palette      nur Konstanten, hängt an nichts
      └ fonts        benannte Tk-Fonts + Skalierung
          └ widgets      Widget-Fabriken, ttk-Styles
              └ form         Formular-Bausteine (Form, set_enabled, empty_state)
    form_logic   Tk-freie Entscheidungen der Formular-Bausteine, hängt an nichts
    geometry     Zentrierung + zwei Tk-freie Prädikate
    chrome       Win32-Fensterchrome, create_dialog
      └ messagebox   themed Drop-ins (nutzt chrome, widgets, geometry)

Wer etwas ergänzt, legt es in das passende Teilmodul und trägt es unten nach —
hier wird nichts definiert.

Re-exportiert werden die öffentlichen Namen plus **genau drei** private, die
echte externe Aufrufer haben: `_stray_click_suppressed` (ui.py),
`_should_show_delete_button` (grid_renderer.py) und `_click_keeps_focus`
(Test). Die übrigen `_`-Namen bleiben bewusst in ihrem Teilmodul — allen voran
`chrome._app_icon_ref`: ein hier gebundener Alias auf ein Modul-Global, das
`apply_app_icon` per `global` neu setzt, würde stillschweigend veralten.
"""

from src.theme.palette import (  # noqa: F401
    ACCENT,
    ACCENT_DISABLED,
    ACCENT_HOVER,
    BG,
    CELL_BG,
    CELL_BG_HOVER,
    ENTRY_BG,
    ENTRY_BG_HOVER,
    HOLIDAY_ACCENT,
    HOLIDAY_BG,
    HOLIDAY_BG_HOVER,
    PAUSE_VALUES,
    REMINDER_ACCENT,
    RESERVATION_ACCENT,
    SEPARATOR,
    STATUS_OK,
    STATUS_WARN,
    TEXT,
    TEXT_DISABLED,
    TEXT_MUTED,
    TIME_VALUES,
    TODAY_ACCENT,
    SICK_ACCENT,
    SICK_BG,
    SICK_BG_HOVER,
    VACATION_ACCENT,
    VACATION_BG,
    VACATION_BG_HOVER,
    WEEKEND_BG,
    WEEKEND_BG_HOVER,
    WEEKEND_ENTRY_BG,
    WEEKEND_ENTRY_BG_HOVER,
    WEEKEND_FG,
)
from src.theme.fonts import (  # noqa: F401
    FONT,
    FONT_BOLD,
    FONT_FAMILY,
    FONT_FOOTER,
    FONT_HEADER,
    FONT_HEADER_SMALL,
    FONT_LINK,
    FONT_SMALL,
    FONT_TOOLTIP,
    FONT_TINY,
    current_scale,
    init_fonts,
    line_height,
    px,
    scaled_px,
    scaled_size,
)
from src.theme.widgets import (  # noqa: F401
    _click_keeps_focus,
    apply_combobox_style,
    apply_notebook_style,
    apply_widget_defaults,
    attach_unfocus_on_click,
    dark_combo,
    dark_entry,
    dark_text,
    icon_button,
    label_button,
    link_label,
    primary_button,
    secondary_button,
    set_button_text,
    set_icon_button_enabled,
    set_button_style,
    set_primary_button_enabled,
    set_secondary_button_enabled,
    set_toggle_active,
    toggle_button,
)
from src.theme.form import (  # noqa: F401
    Form,
    empty_state, pin_notebook_width,
    set_enabled,
)
from src.theme.geometry import (  # noqa: F401
    _should_show_delete_button,
    _stray_click_suppressed,
    LineHeights,
    STRAY_CLICK_GUARD_S,
    center_dialog_on_parent,
    pin_window_size,
    scaled_window_fits,
    scaled_window_height,
    workarea_for,
)
from src.theme.chrome import (  # noqa: F401
    apply_app_icon,
    apply_dark_titlebar,
    create_dialog,
    reveal_dialog,
    disable_min_max,
    restore_app_focus,
)
from src.theme.messagebox import (  # noqa: F401
    run_modal,
    themed_ask_action,
    themed_ask_delete_choice,
    themed_ask_save_changes,
    themed_askyesno,
    themed_askyesno_with_option,
    themed_showerror,
    themed_showinfo,
    themed_showwarning,
)

__all__ = [
    # palette
    "ACCENT", "ACCENT_DISABLED", "ACCENT_HOVER", "BG", "CELL_BG", "CELL_BG_HOVER",
    "ENTRY_BG", "ENTRY_BG_HOVER", "HOLIDAY_ACCENT", "HOLIDAY_BG", "HOLIDAY_BG_HOVER",
    "PAUSE_VALUES", "REMINDER_ACCENT", "RESERVATION_ACCENT", "SEPARATOR", "STATUS_OK", "STATUS_WARN", "TEXT",
    "SICK_ACCENT", "SICK_BG", "SICK_BG_HOVER", "TEXT_DISABLED", "TEXT_MUTED",
    "TIME_VALUES", "TODAY_ACCENT", "VACATION_ACCENT",
    "VACATION_BG", "VACATION_BG_HOVER", "WEEKEND_BG", "WEEKEND_BG_HOVER",
    "WEEKEND_ENTRY_BG", "WEEKEND_ENTRY_BG_HOVER", "WEEKEND_FG",
    # fonts
    "FONT", "FONT_BOLD", "FONT_FAMILY", "FONT_FOOTER", "FONT_HEADER",
    "FONT_HEADER_SMALL", "FONT_LINK", "FONT_SMALL", "FONT_TINY", "current_scale", "init_fonts",
    "line_height", "px", "scaled_px",
    "scaled_size",
    # widgets
    "apply_combobox_style", "apply_notebook_style", "attach_unfocus_on_click",
    "dark_combo", "dark_entry", "dark_text", "icon_button", "label_button", "link_label",
    "primary_button", "secondary_button", "set_button_text", "set_icon_button_enabled",
    "set_button_style", "set_primary_button_enabled", "set_secondary_button_enabled",
    "set_toggle_active",
    "toggle_button", "_click_keeps_focus",
    # form
    "Form", "empty_state", "pin_notebook_width", "set_enabled",
    # geometry
    "LineHeights", "STRAY_CLICK_GUARD_S", "center_dialog_on_parent", "pin_window_size",
    "scaled_window_fits", "scaled_window_height", "workarea_for", "_should_show_delete_button",
    "_stray_click_suppressed",
    # chrome
    "apply_app_icon", "apply_dark_titlebar", "create_dialog", "disable_min_max",
    "reveal_dialog", "restore_app_focus",
    # messagebox
    "run_modal", "themed_ask_action", "themed_ask_delete_choice", "themed_ask_save_changes", "themed_askyesno", "themed_askyesno_with_option",
    "themed_showerror", "themed_showinfo", "themed_showwarning",
]
