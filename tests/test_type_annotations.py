"""Schutztest für die Typannotationen der Tk-freien Module (#72).

Warum ein Test und keine Linter-Regel: `reportMissingParameterType` ließe sich
in `pyproject.toml` nur **global** oder per `executionEnvironments` scharf
schalten — und die sind **verzeichnisgebunden** (`root = "<dir>"`). Die
Tk-freien Module liegen aber flach in `src/` direkt neben `ui.py`/`theme/`,
deren 6 % Annotationsquote eine bewusste Entscheidung ist (Tkinter-Widgets
werden mit `None` initialisiert und später gesetzt, s. `pyproject.toml`).
Global scharf zu schalten färbte die UI-Schicht rot.

Der Test hält stattdessen eine explizite Whitelist: was einmal annotiert ist,
bleibt es — und dieselben Module prüfen `reportOptionalMemberAccess` (s. unten).
Die Liste wächst pro PR mit — Muster wie `test_sync_reexports_settings_whitelist`.

**Ein Modul hier einzutragen ist eine Zusage**, keine Formalie: Rückgabetyp und
alle Parameter, und zwar die *richtigen* — eine falsche Annotation ist
schlimmer als keine, weil sich der nächste Leser darauf verlässt.
"""

import ast
import io
import pathlib
import tokenize

import pytest

# Vollständig annotierte Tk-freie Module. Nur ergänzen, wenn `pytest` danach
# grün ist — und nur für Module ohne Tk-Import.
ANNOTATED_MODULES = [
    "src/time_utils.py",
    "src/ui_queue.py",
    "src/webhook.py",
    "src/smtp.py",
    "src/share.py",
    "src/share_message.py",
    "src/workweek.py",
    "src/slot_order.py",
    "src/sick_plan.py",
    "src/slot_notes.py",
    "src/default_times.py",
    "src/conflict_view.py",
    "src/import_choices.py",
    "src/reminders.py",
    "src/scale_watch.py",
    "src/unpair_notice.py",
    "src/repair_notice.py",
    "src/pause_requirement.py",
    "src/weekly_limit.py",
    "src/send_reminder.py",
    "src/report.py",
    "src/self_update.py",
    "src/auto_update.py",
    "src/update_coordinator.py",
    "src/mime_message.py",
    "src/privacy_doc.py",
    # Infra-/Plattform-Schicht
    "src/paths.py",
    "src/dpi.py",
    "src/version.py",
    "src/device_id.py",
    "src/devices.py",
    "src/secure_file.py",
    "src/keyring_store.py",
    "src/topmost_relief.py",
    "src/updater.py",
    "src/changelog.py",
    "src/desktop_entry.py",
    "src/oauth_utils.py",
    "src/token_store.py",
    "src/sync_journal.py",
    "src/autostart.py",
    "src/single_instance.py",
    "src/removal.py",
    "src/stale_temps.py",
    "src/api_auth.py",
    "src/api_routes.py",
    "src/api_server.py",
    "src/api_service.py",
    "src/api_entry_write.py",
    "src/api_reservation_write.py",
    "src/api_vacation_write.py",
    "src/api_sick_write.py",
    "src/api_summary.py",
    "src/qr.py",
    "src/mobile_routes.py",
    "src/mobile_service.py",
    "src/netinfo.py",
    "src/mobile_reservations.py",
    "src/mobile_sick.py",
    "src/mobile_relay_store.py",
    "src/mobile_box_store.py",
    "src/mobile_box_cursor.py",
    "src/push_relay.py",
    "src/box_relay.py",
    "src/ws_client.py",
    "src/relay_link.py",
    "src/relay_service.py",
    "src/mobile_reminders.py",
    "src/mobile_settings.py",
    "src/mobile_sync.py",
    "src/mobile_crypto.py",
    "src/mobile_relay_codec.py",
    "src/relay_adapter.py",
    "src/pwa_constants.py",
    "src/mobile_keys.py",
    "src/mobile_pairing.py",
    "src/mobile_store.py",
    # Bereits vor #72 vollstaendig annotiert — hier gelistet, damit sie
    # nicht unbemerkt zurueckfallen koennen.
    "src/storage.py",
    "src/settings.py",
    "src/reservations.py",
    "src/absence.py",
    "src/sick_days.py",
    "src/sick_view.py",
    "src/vacations.py",
    "src/vacations_sync.py",
    "src/conflicts_store.py",
    "src/smtp_store.py",
    "src/sync.py",
    "src/sync_history.py",
    "src/startup_info.py",
    "src/startup_failure.py",
    "src/json_store.py",
    "src/webhook_store.py",
    "src/webhook_secrets.py",
    "src/secret_migration.py",
    "src/holidays_de.py",
    "src/platform_open.py",
    # Einstellungs-Dialog-Bausteine (#132)
    "src/theme/form_logic.py",
    "src/theme/grab_chain.py",
    "src/dialogs/settings_dialog/form_model.py",
    "src/dialogs/settings_dialog/fields.py",
    "src/dialogs/settings_dialog/tab_rules.py",
]

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _missing_annotations(path: pathlib.Path):
    """(qualifizierter Name, was fehlt) für jede unvollständige Funktion."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[tuple[str, str]] = []
    stack: list[tuple[ast.AST, str]] = [(tree, "")]
    while stack:
        node, prefix = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = f"{prefix}{child.name}"
                args = child.args
                params = (args.posonlyargs + args.args + args.kwonlyargs
                          + [a for a in (args.vararg, args.kwarg) if a is not None])
                for a in params:
                    if a.arg in ("self", "cls"):
                        continue
                    if a.annotation is None:
                        out.append((name, f"Parameter '{a.arg}'"))
                if child.returns is None:
                    out.append((name, "Rückgabetyp"))
                stack.append((child, f"{name}."))
            elif isinstance(child, ast.ClassDef):
                stack.append((child, f"{child.name}."))
    return out


@pytest.mark.parametrize("module", ANNOTATED_MODULES)
def test_module_is_fully_annotated(module):
    path = REPO_ROOT / module
    assert path.exists(), f"{module} steht in der Whitelist, existiert aber nicht"
    missing = _missing_annotations(path)
    assert not missing, (
        f"{module} steht in ANNOTATED_MODULES, es fehlen aber Annotationen:\n"
        + "\n".join(f"  {name}: {what}" for name, what in sorted(missing))
    )


@pytest.mark.parametrize("module", ANNOTATED_MODULES)
def test_annotated_modules_stay_tk_free(module):
    """Die Whitelist ist für die Tk-freie Schicht gedacht. Zöge ein Modul
    später Tk herein, gehörte es nicht mehr hierher — und der Test soll das
    sagen, statt stumm weiterzulaufen."""
    source = (REPO_ROOT / module).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imported.update(a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module:
            imported.add(n.module.split(".")[0])
    assert "tkinter" not in imported, f"{module} importiert tkinter"


def test_whitelist_has_no_duplicates():
    assert len(ANNOTATED_MODULES) == len(set(ANNOTATED_MODULES))


OPTIONAL_ACCESS_DIRECTIVE = "# pyright: reportOptionalMemberAccess=true"


def _has_directive(source: str) -> bool:
    """Ob die Direktive als **Kommentar** im Quelltext steht. Pyright wertet sie nur dort aus: dieselbe
    Zeile in einem Docstring oder String-Literal schaltet nichts an."""
    return any(tok.type == tokenize.COMMENT and tok.string == OPTIONAL_ACCESS_DIRECTIVE
               for tok in tokenize.generate_tokens(io.StringIO(source).readline))


def test_the_directive_check_counts_comments_only():
    code = "x = 1\n"
    assert _has_directive(f"{OPTIONAL_ACCESS_DIRECTIVE}\n{code}")
    assert _has_directive(f"{code}{OPTIONAL_ACCESS_DIRECTIVE}\n")                 # überall in der Datei
    assert not _has_directive(f'"""Doc.\n\n{OPTIONAL_ACCESS_DIRECTIVE}\n"""\n{code}')
    assert not _has_directive(f's = "{OPTIONAL_ACCESS_DIRECTIVE}"\n')
    assert not _has_directive(f"{OPTIONAL_ACCESS_DIRECTIVE} \n{code}")             # Leerraum am Ende zählt nicht
    assert not _has_directive("# pyright: reportOptionalMemberAccess = true\n")    # andere Schreibweise


@pytest.mark.parametrize("module", ANNOTATED_MODULES)
def test_annotated_modules_check_optional_member_access(module):
    """Das Projekt schaltet `reportOptionalMemberAccess` wegen der Tk-Schicht aus (`pyproject.toml`).
    Die vollständig annotierten Tk-freien Module schalten sie per Direktive in der Datei wieder an:
    `executionEnvironments` sind verzeichnisgebunden, diese Module liegen aber flach neben `ui.py`."""
    source = (REPO_ROOT / module).read_text(encoding="utf-8")
    assert _has_directive(source), (
        f"{module} steht in ANNOTATED_MODULES, es fehlt aber der Kommentar {OPTIONAL_ACCESS_DIRECTIVE!r}")
