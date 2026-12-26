# src/logging_setup.py
"""Logging-Setup mit Logfile + globalen Excepthooks.

Single Purpose: einmal in main() aufrufen, danach landen alle uncaught
Exceptions und alle expliziten log.*-Calls im Logfile. Tkinter-Callback-
Crashes bekommen zusätzlich eine kurze Messagebox; der volle Traceback
geht ins Log. Aus Threads kommen nur Fehlertyp und Stack (s. `_thread_hook`).
"""

import logging
import os
import sys
import threading
import tkinter as tk
import traceback
from logging.handlers import RotatingFileHandler


LOGFILE_NAME = "zeiterfassung.log"
LOG_SUBDIR = "logs"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3
DEFAULT_LEVEL = logging.INFO
LEVEL_ENV = "ZEITERFASSUNG_LOG_LEVEL"
# Mit Thread-Namen: die Worker laufen nebenläufig (Sync, Versand, Handy-Server).
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s"

# Fremd-Logger, die das Logfile ohne Erkenntnis fluten (Xveyn#401): der
# discovery_cache meldet bei jedem `build()` „file_cache is only supported
# with oauth2client<4.0.0" (1800 Zeilen in rund 500 Starts). Unter DEBUG bleibt
# es sichtbar. `googleapiclient.http` ist bewusst NICHT hier: seine 403-Warnungen
# sind das Signal für einen fehlenden Scope (#45).
QUIET_LOGGERS = {
    "googleapiclient.discovery_cache": logging.ERROR,
}

# Fremd-Logger, die auch unter DEBUG gedeckelt bleiben: der Inhalt eines
# Berichts (mit „Krankheit ausweisen“ auch Gesundheitsdaten) darf nie ins Log.
# `xhtml2pdf.document` schreibt auf DEBUG das ganze Quell-HTML der PDF; die
# Kinder-Logger erben den Deckel vom Paket-Logger. Die OAuth-Bibliotheken
# schreiben auf DEBUG Refresh-Token und Access-Token im Klartext, der Flow auf
# INFO die Autorisierungs-URL und die Antwort des Browsers samt Auth-Code.
PRIVATE_LOGGERS = {
    "google_auth_oauthlib": logging.WARNING,
    "oauthlib": logging.WARNING,
    "requests_oauthlib": logging.WARNING,
    "xhtml2pdf": logging.WARNING,
}


def _resolve_level() -> int:
    """Log-Level: `ZEITERFASSUNG_LOG_LEVEL` (z.B. `DEBUG`) überschreibt den
    Default für Konsole **und** Logfile. Ein unbekannter Wert fällt auf den
    Default zurück — Logging-Setup darf den Start nie verhindern."""
    name = os.environ.get(LEVEL_ENV, "").strip().upper()
    level = logging.getLevelName(name) if name else None
    return level if isinstance(level, int) else DEFAULT_LEVEL


def get_log_dir(base_path: str) -> str:
    """Ordner mit dem Logfile und seinen Rotations-Backups, ohne ihn anzulegen."""
    return os.path.join(base_path, LOG_SUBDIR)


def get_log_path(base_path: str) -> str:
    """Pfad zum Logfile, ohne das Verzeichnis anzulegen."""
    return os.path.join(get_log_dir(base_path), LOGFILE_NAME)


def active_log_file() -> str | None:
    """Pfad des Logfiles, in das gerade geschrieben wird, sonst `None` (Setup gescheitert, etwa
    im nicht beschreibbaren Datenordner). Für Meldungen, die aufs Protokoll verweisen (#620)."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, RotatingFileHandler):
            return handler.baseFilename
    return None


def _console_wanted() -> bool:
    """Konsolenausgabe nur im Quellcode-Betrieb (`python -m src.main`).

    Der gebaute Build ist `--noconsole`, dort gibt es keinen sinnvollen stderr
    (unter Windows ist `sys.stderr` dann `None`); er bleibt beim Logfile.
    """
    return not getattr(sys, "frozen", False) and sys.stderr is not None


def setup_logging(base_path: str, console: bool | None = None) -> str:
    """Konfiguriert Root-Logger und Excepthooks. Returns Logfile-Pfad.

    `console`: zusätzlich nach stderr loggen. `None` = automatisch (nur wenn
    die App aus dem Quellcode läuft, s. `_console_wanted`).

    `ZEITERFASSUNG_LOG_LEVEL=DEBUG` hebt die Ausführlichkeit an (Konsole und
    Logfile), außer für `PRIVATE_LOGGERS`.

    Idempotent: ein zweiter Aufruf addiert keinen weiteren Handler.
    """
    log_dir = os.path.join(base_path, LOG_SUBDIR)
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, LOGFILE_NAME)

    root = logging.getLogger()
    root.setLevel(_resolve_level())
    if root.level > logging.DEBUG:
        for name, level in QUIET_LOGGERS.items():
            logging.getLogger(name).setLevel(level)
    for name, level in PRIVATE_LOGGERS.items():
        logging.getLogger(name).setLevel(level)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        handler = RotatingFileHandler(
            log_path,
            maxBytes=MAX_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(
            LOG_FORMAT,
        ))
        root.addHandler(handler)

    # `type(h) is`, nicht isinstance: RotatingFileHandler ist selbst ein
    # StreamHandler und würde den Konsolen-Handler sonst vortäuschen.
    if (_console_wanted() if console is None else console) and not any(
            type(h) is logging.StreamHandler for h in root.handlers):
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter(
            LOG_FORMAT,
        ))
        root.addHandler(console_handler)

    _install_excepthooks()
    return log_path


def _install_excepthooks() -> None:
    log = logging.getLogger("zeiterfassung.uncaught")

    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):    # gewollt beendet, kein Fehler
            log.info("Mit Strg+C beendet")
            return
        log.error("Uncaught exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        # Ohne den Text der Ausnahme: er kann ein Geheimnis tragen (Schlüsselbund- und
        # Relay-Threads, vgl. `relay_link._guarded`). Den Thread nennt LOG_FORMAT.
        if issubclass(args.exc_type, SystemExit):     # gewollt beendet, wie im Standard-Hook
            return
        log.error("Thread unerwartet beendet: %s\n%s", args.exc_type.__name__,
                  "".join(traceback.format_tb(args.exc_traceback)).rstrip())

    threading.excepthook = _thread_hook

    def _tk_hook(self, exc_type, exc, tb):
        # tkinter reicht hierher alles außer SystemExit; Strg+C geht an die Mainloop
        # weiter und endet in `_hook`, statt als Fehlerdialog die App weiterlaufen zu lassen.
        if issubclass(exc_type, KeyboardInterrupt):
            raise exc
        log.error("Tk callback exception", exc_info=(exc_type, exc, tb))
        try:
            from tkinter import messagebox
            messagebox.showerror(
                "Unerwarteter Fehler",
                f"{exc_type.__name__}: {exc}\n\nDetails im Logfile.",
            )
        except Exception:
            log.exception(
                "Messagebox für uncaught Tk exception konnte nicht angezeigt werden",
            )

    tk.Tk.report_callback_exception = _tk_hook  # pyright: ignore[reportAttributeAccessIssue]
