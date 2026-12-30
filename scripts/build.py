# scripts/build.py
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone

# Liegt in scripts/, gehört aber zum Repo-Root: alle Pfade (`dist/`, `assets/`,
# `installer.iss`, `src/build_info.py`) sind relativ zur Wurzel. Ohne den
# sys.path-Eintrag scheitert der Import von `src`; der `chdir` macht den Build
# unabhängig vom Aufrufort (sonst „dist not found").
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.chdir(_ROOT)

from src.version import VERSION, build_label  # noqa: E402  (erst nach dem Bootstrap möglich)

NOTICES_PATH = os.path.join("dist", "THIRD-PARTY-NOTICES.txt")

_NOTICES_HEADER = (
    "Zeiterfassung — Third-Party Software Notices\n"
    "============================================\n\n"
    "Diese Anwendung bündelt die unten aufgeführten Open-Source-Bibliotheken.\n"
    "Ihre Lizenzbedingungen und Copyright-Hinweise gelten unverändert fort und\n"
    "sind nachstehend im vollständigen Wortlaut wiedergegeben.\n\n"
    "Der eigene Quellcode der Zeiterfassung steht unter der MIT-Lizenz "
    "(siehe LICENSE).\n\n"
    "============================================\n\n"
)

_NOTICES_FALLBACK = (
    "THIRD-PARTY-NOTICES konnten beim Build nicht automatisch erzeugt werden\n"
    "(pip-licenses war nicht verfügbar). Die gebündelten Bibliotheken sind in\n"
    "requirements.txt aufgeführt; ihre Lizenztexte liegen den jeweiligen Paketen\n"
    "auf PyPI bei.\n"
)


def generate_third_party_notices():
    """Erzeugt dist/THIRD-PARTY-NOTICES.txt aus den im aktuellen Environment
    installierten Paketen (inkl. transitiver Deps) via pip-licenses.

    Fehlt pip-licenses lokal, wird — analog zum übersprungenen Pack-Schritt —
    nur gewarnt und ein Hinweis-Stub geschrieben, damit das Bündeln nie an einer
    fehlenden Datei scheitert. Im CI ist pip-licenses installiert, dort entsteht
    die echte Liste. Aufruf von print() im Child würde unter Windows an der
    cp1252-Konsole an Nicht-Latin1-Namen scheitern (z.B. „Grönholm"), daher
    PYTHONUTF8/PYTHONIOENCODING setzen und die Ausgabe selbst als UTF-8 schreiben.
    """
    os.makedirs("dist", exist_ok=True)
    cmd = [
        sys.executable, "-m", "piplicenses",
        "--format=plain-vertical",
        "--with-license-file", "--with-notice-file", "--no-license-path",
        "--with-authors", "--with-urls",
        # Reines Build-/Notices-Tooling, das nicht ins Artefakt gebündelt wird.
        "--ignore-packages", "pip-licenses", "prettytable", "wcwidth", "tomli",
    ]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", env=env,
        )
    except OSError as exc:
        result = None
        print(f"pip-licenses konnte nicht gestartet werden ({exc}) — schreibe Stub.")

    if result is not None and result.returncode == 0 and result.stdout.strip():
        body = _NOTICES_HEADER + result.stdout
        print(f"Third-Party-Notices erzeugt: {NOTICES_PATH}")
    else:
        if result is not None:
            print("pip-licenses nicht verfügbar oder fehlgeschlagen — schreibe Stub. "
                  "Für vollständige Notices: pip install pip-licenses")
        body = _NOTICES_HEADER + _NOTICES_FALLBACK

    with open(NOTICES_PATH, "w", encoding="utf-8") as f:
        f.write(body)


def _pyinstaller_common(extra_args):
    """Return the PyInstaller command with the mandatory flags prepended."""
    # PyInstaller's --add-data separator: ';' on Windows, ':' elsewhere.
    # os.pathsep happens to match, so we use it.
    add_data = f"assets{os.pathsep}assets"
    # Die Datenschutzhinweise der App (Dialog Einstellungen → App) lesen diese Datei aus dem
    # Ressourcenordner; ohne sie zeigt der gebaute Dialog nur den Ersatztext.
    privacy_data = f"docs{os.sep}datenschutz.md{os.pathsep}docs"
    return [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--name", "Zeiterfassung",
        # build_info wird in einem function-/try-Import (src/version.py) geladen
        # und von PyInstaller sonst evtl. nicht erfasst — explizit einbündeln,
        # damit der Release-Kanal-Stempel im Artefakt landet.
        "--hidden-import", "src.build_info",
        "--add-data", add_data,
        "--add-data", privacy_data,
        "--collect-all", "xhtml2pdf",
        "--collect-all", "reportlab",
        "--collect-all", "holidays",
        "--collect-all", "pystray",
        # Redundant zum PyInstaller-Core-Hook (hook-keyring.py bündelt
        # keyring.backends samt Metadata; das keyring-Wheel selbst bringt
        # KEINEN Hook mit). Steht hier als Absicherung, falls dieser Hook
        # wegfällt — ohne die Backends findet der gebaute Build seinen
        # Schlüsselbund nicht und fiele still auf den Datei-Fallback zurück.
        "--collect-all", "keyring",
        *extra_args,
        "src/main.py",
    ]


def _find_inno_compiler():
    """Return the path to ISCC.exe, or None if Inno Setup is not installed."""
    on_path = shutil.which("ISCC")
    if on_path:
        return on_path
    for candidate in (
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Inno Setup 6", "ISCC.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Inno Setup 6", "ISCC.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"),
    ):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _inno_defines(label, sha):
    """Die /D-Defines für `installer.iss`.

    `AppVer` bleibt die reine VERSION; `AppLabel` ist das Label des
    Fenstertitels (`1.24.0-pre.2`, `1.24.0-dev (abc1234)`), das Setup-Assistent
    und „Apps & Features" als Version anzeigen; `AppBuild` trägt zusätzlich den
    Commit (Datei-Eigenschaften der Setup.exe)."""
    label = label or VERSION
    build = f"{label} ({sha})" if sha and sha not in label else label
    return [f"/DAppVer={VERSION}", f"/DAppLabel={label}", f"/DAppBuild={build}"]


def build_windows(label=None, sha=""):
    print(f"Building Zeiterfassung v{VERSION} (Windows) ...")
    # --onedir statt --onefile (#118): Onefile entpackt bei JEDEM Start alle
    # DLLs in einen _MEIxxxxxx-Tempordner; in diesem Zeitfenster lud der
    # Bootloader python310.dll bzw. `holidays` de.mo transient nicht (#118,
    # #116). Onedir legt Exe + _internal/ einmalig entpackt ab; installer.iss
    # shippt entsprechend den ganzen Ordner.
    cmd = _pyinstaller_common([
        "--onedir",
        "--noconsole",
        "--icon", "assets/app-icon.ico",
    ])
    subprocess.run(cmd, check=True)
    generate_third_party_notices()

    inno_compiler = _find_inno_compiler()
    if not inno_compiler:
        print("Inno Setup not found on PATH or in standard locations — skipping installer.")
        return
    print(f"Building installer v{label or VERSION} with {inno_compiler} ...")
    subprocess.run([inno_compiler, *_inno_defines(label, sha), "installer.iss"],
                   check=True)
    print("Installer created: dist/Zeiterfassung_Setup.exe")


def build_macos():
    print(f"Building Zeiterfassung v{VERSION} (macOS) ...")
    cmd = _pyinstaller_common([
        "--windowed",
        "-D",
        "--icon", "assets/app-icon.icns",
        "--osx-bundle-identifier", "com.margenheld.zeiterfassung",
        # tray/mac.py importiert AppKit/Foundation lazy → explizit bündeln,
        # sonst fehlt PyObjC im DMG und das native Tray fällt still aus (#88).
        "--collect-all", "objc",
        "--collect-all", "AppKit",
        "--collect-all", "Foundation",
    ])
    subprocess.run(cmd, check=True)
    generate_third_party_notices()

    # Notices in das App-Bundle legen, damit sie mit dem DMG ausgeliefert werden.
    app_resources = os.path.join("dist", "Zeiterfassung.app", "Contents", "Resources")
    if os.path.isdir(app_resources):
        shutil.copy2(NOTICES_PATH, os.path.join(app_resources, "THIRD-PARTY-NOTICES.txt"))

    arch = platform.machine()
    dmg_name = f"Zeiterfassung-{VERSION}-{arch}.dmg"
    dmg_path = os.path.join("dist", dmg_name)

    if shutil.which("create-dmg") is None:
        print("create-dmg not found on PATH — install with 'brew install create-dmg'. Skipping DMG.")
        return

    if os.path.exists(dmg_path):
        os.remove(dmg_path)

    print(f"Building DMG: {dmg_name} ...")
    subprocess.run([
        "create-dmg",
        "--volname", "Zeiterfassung",
        "--window-size", "500", "300",
        "--icon", "Zeiterfassung.app", "125", "150",
        "--app-drop-link", "375", "150",
        dmg_path,
        "dist/Zeiterfassung.app",
    ], check=True)
    print(f"DMG created: {dmg_path}")


def build_linux():
    print(f"Building Zeiterfassung v{VERSION} (Linux) ...")
    cmd = _pyinstaller_common([
        "--onefile",
        # tray/linux.py importiert dbus_fast lazy → explizit bündeln, sonst
        # fehlt es in der AppImage und das SNI-Tray startet nicht (#42).
        "--collect-all", "dbus_fast",
    ])
    subprocess.run(cmd, check=True)
    generate_third_party_notices()

    if shutil.which("appimagetool") is None:
        print("appimagetool not found on PATH — skipping AppImage.")
        return

    appdir = os.path.join("dist", "AppDir")
    if os.path.exists(appdir):
        shutil.rmtree(appdir)
    os.makedirs(os.path.join(appdir, "usr", "bin"))

    shutil.copy2("dist/Zeiterfassung", os.path.join(appdir, "usr", "bin", "Zeiterfassung"))
    os.chmod(os.path.join(appdir, "usr", "bin", "Zeiterfassung"), 0o755)

    # Der Icon-Name landet bei der Desktop-Integration (z. B. appimaged) im Icon-Theme; ein
    # generischer Name wie „app-icon“ kollidierte dort mit anderen Programmen.
    shutil.copy2("assets/app-icon.png", os.path.join(appdir, "zeiterfassung.png"))
    shutil.copy2(NOTICES_PATH, os.path.join(appdir, "THIRD-PARTY-NOTICES.txt"))

    desktop = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Zeiterfassung\n"
        "Exec=Zeiterfassung\n"
        "Icon=zeiterfassung\n"
        "Categories=Office;\n"
    )
    with open(os.path.join(appdir, "Zeiterfassung.desktop"), "w", encoding="utf-8") as f:
        f.write(desktop)

    apprun = os.path.join(appdir, "AppRun")
    with open(apprun, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\nHERE="$(dirname "$(readlink -f "${0}")")"\nexec "$HERE/usr/bin/Zeiterfassung" "$@"\n')
    os.chmod(apprun, 0o755)

    arch = platform.machine()
    appimage_name = f"Zeiterfassung-{VERSION}-{arch}.AppImage"
    appimage_path = os.path.join("dist", appimage_name)
    if os.path.exists(appimage_path):
        os.remove(appimage_path)

    print(f"Building AppImage: {appimage_name} ...")
    env = os.environ.copy()
    env["ARCH"] = arch
    # Ohne `--runtime-file` lädt appimagetool ab 1.9 die Runtime (den Startteil der AppImage)
    # ungeprüft aus dem Netz; release.yml gibt deshalb eine geprüfte Datei vor.
    runtime = os.environ.get("APPIMAGETOOL_RUNTIME_FILE")
    if not runtime and os.environ.get("ZEIT_RELEASE") == "1":
        sys.exit("Release-Build ohne APPIMAGETOOL_RUNTIME_FILE: die Runtime wäre ungeprüft.")
    runtime_args = ["--runtime-file", runtime] if runtime else []
    subprocess.run(["appimagetool", *runtime_args, appdir, appimage_path], check=True, env=env)
    print(f"AppImage created: {appimage_path}")


def generate_build_info():
    """Schreibt src/build_info.py mit dem Build-Kanal-Stempel (#45). Die Datei
    ist gitignored und wird von PyInstaller mitgebündelt — daher VOR dem Build
    aufrufen.

    ZEIT_RELEASE=1 → CHANNEL='release'; zusätzlich ZEIT_PRERELEASE=1 →
    'prerelease' (Vorrang). Ohne Flag → 'dev' + Commit-Hash. Der Release-Tag
    taugt nicht zur Kanal-Erkennung (er wird erst nach dem Build gepusht);
    für die Update-Prüfung reicht der Workflow ihn als ZEIT_RELEASE_TAG durch,
    ohne die Variable bleibt RELEASE_TAG leer.

    Liefert `(label, sha)` für die Beschriftung des Windows-Installers."""
    if os.environ.get("ZEIT_PRERELEASE") == "1":
        channel = "prerelease"
    elif os.environ.get("ZEIT_RELEASE") == "1":
        channel = "release"
    else:
        channel = "dev"

    release_tag = os.environ.get("ZEIT_RELEASE_TAG", "")

    def _git(args):
        try:
            return subprocess.run(
                ["git", *args], capture_output=True, text=True, check=True,
            ).stdout.strip()
        except (subprocess.CalledProcessError, OSError):
            return ""

    sha = _git(["rev-parse", "--short", "HEAD"])
    dirty = bool(_git(["status", "--porcelain"]))
    build_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    path = os.path.join("src", "build_info.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            "# Generiert von build.py — NICHT committen (s. .gitignore).\n"
            f'CHANNEL = "{channel}"\n'
            f'GIT_SHA = "{sha}"\n'
            f'RELEASE_TAG = "{release_tag}"\n'
            f"GIT_DIRTY = {dirty}\n"
            f'BUILD_TIME = "{build_time}"\n'
        )
    print(f"build_info: CHANNEL={channel} TAG={release_tag or '-'} SHA={sha or '-'} DIRTY={dirty}")
    return build_label(channel, sha, release_tag), sha


def main():
    label, sha = generate_build_info()
    system = platform.system()
    if system == "Windows":
        build_windows(label, sha)
    elif system == "Darwin":
        build_macos()
    elif system == "Linux":
        build_linux()
    else:
        sys.exit(f"Unsupported platform: {system}")


if __name__ == "__main__":
    main()
