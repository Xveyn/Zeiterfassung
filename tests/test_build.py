"""Guards für die PyInstaller-Aufrufe in scripts/build.py.

Kein echter Build (das macht die CI) — nur die Kommandozeilen-Konstruktion,
weil an einzelnen Flags eine ganze Fehlerklasse hängt (#118: onefile-Extraktions-
Race). subprocess.run wird gemockt, PyInstaller läuft nie.

Das Skript liegt in `scripts/` und ist damit kein importierbares Modul —
`scripts` ist bewusst kein Package (dort liegen Werkzeuge, keine App-Teile).
Deshalb wird es hier über seinen Pfad geladen statt per `import build`.
Der Pfad wird vom Ort DIESER Datei abgeleitet, nicht vom Arbeitsverzeichnis,
damit der Test unabhängig davon läuft, von wo pytest gestartet wurde.
"""

import importlib.util
import pathlib

import pytest

_BUILD_PY = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "build.py"
_spec = importlib.util.spec_from_file_location("_build_script", _BUILD_PY)
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


def _capture_pyinstaller_cmd(monkeypatch, build_fn):
    """Ruft build_fn() mit gemocktem subprocess.run/Notices/Inno auf und
    liefert das PyInstaller-Kommando (der erste subprocess.run-Call)."""
    calls = []
    monkeypatch.setattr(build.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd))
    monkeypatch.setattr(build, "generate_third_party_notices", lambda: None)
    # Inno/create-dmg/appimagetool nicht suchen — nur der PyInstaller-Teil zählt.
    monkeypatch.setattr(build, "_find_inno_compiler", lambda: None, raising=False)
    monkeypatch.setattr(build.shutil, "which", lambda _name: None)
    build_fn()
    return calls[0]


def test_windows_builds_onedir_not_onefile(monkeypatch):
    """#118: Windows MUSS onedir bauen — onefile entpackt pro Start neu und
    triggert den Bootloader-DLL-Race."""
    cmd = _capture_pyinstaller_cmd(monkeypatch, build.build_windows)
    assert "--onedir" in cmd
    assert "--onefile" not in cmd


def test_windows_stays_noconsole(monkeypatch):
    """--noconsole darf beim Umbau nicht verloren gehen (sonst blitzt ein
    Konsolenfenster auf)."""
    cmd = _capture_pyinstaller_cmd(monkeypatch, build.build_windows)
    assert "--noconsole" in cmd


def test_linux_stays_onefile(monkeypatch):
    """Linux bleibt bewusst onefile — die AppImage mountet selbst, #118 ist
    Windows-spezifisch."""
    cmd = _capture_pyinstaller_cmd(monkeypatch, build.build_linux)
    assert "--onefile" in cmd
    assert "--onedir" not in cmd


def test_all_platforms_keep_mandatory_collect_all(monkeypatch):
    """Vier --collect-all müssen auf jeder Plattform gebündelt sein. Drei macht
    CLAUDE.md für PDF/Feiertage zur Pflicht (xhtml2pdf, reportlab, holidays) —
    ohne sie schlagen PDF-Erzeugung bzw. Feiertags-Lookup im Artefakt stumm
    fehl; pystray kommt fürs Tray/Minimize-to-Tray dazu (eigener Fehlermodus).
    `--collect-all` und der Paketname sind separate Listenelemente, daher
    Element-Test."""
    for build_fn in (build.build_windows, build.build_linux):
        cmd = _capture_pyinstaller_cmd(monkeypatch, build_fn)
        for pkg in ("xhtml2pdf", "reportlab", "holidays", "pystray"):
            assert pkg in cmd, f"{pkg} fehlt im {build_fn.__name__}-Kommando"


def test_all_platforms_bundle_keyring(monkeypatch):
    """Redundant zum PyInstaller-Core-Hook, aber bewusst gesetzt: faellt der
    Hook je weg, findet der gebaute Build seine Backends nicht und legt
    Passwoerter still im Datei-Fallback ab, statt im Schluesselbund. Kein
    Absturz, keine Meldung — nur schwaecherer Schutz. Deshalb hier
    festgehalten, aber getrennt von den vier zwingenden --collect-all."""
    for build_fn in (build.build_windows, build.build_linux):
        cmd = _capture_pyinstaller_cmd(monkeypatch, build_fn)
        assert "keyring" in cmd, f"keyring fehlt im {build_fn.__name__}-Kommando"


def test_linux_bundles_dbus_fast(monkeypatch):
    """Das SNI-Tray importiert dbus_fast lazy — ohne --collect-all fehlt es in
    der AppImage und das Tray stirbt beim Start statt beim Build (#42)."""
    cmd = _capture_pyinstaller_cmd(monkeypatch, build.build_linux)
    assert "dbus_fast" in cmd


def _inno_cmd(monkeypatch, *args):
    """Das ISCC-Kommando von build_windows (letzter subprocess.run-Call)."""
    calls = []
    monkeypatch.setattr(build.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd))
    monkeypatch.setattr(build, "generate_third_party_notices", lambda: None)
    monkeypatch.setattr(build, "_find_inno_compiler", lambda: "ISCC.exe")
    build.build_windows(*args)
    return calls[-1]


def test_installer_gets_label_and_commit(monkeypatch):
    """Der Installer muss Kanal und Commit des Builds kennen — sonst zeigt
    ein CI-/Pre-Release-Setup nur die nackte VERSION."""
    cmd = _inno_cmd(monkeypatch, "1.24.0-pre.2", "abc1234")
    assert cmd[0] == "ISCC.exe" and cmd[-1] == "installer.iss"
    assert f"/DAppVer={build.VERSION}" in cmd
    assert "/DAppLabel=1.24.0-pre.2" in cmd
    assert "/DAppBuild=1.24.0-pre.2 (abc1234)" in cmd


def test_installer_build_text_does_not_repeat_the_commit(monkeypatch):
    """Ein Dev-Label trägt den Commit schon — er steht nicht doppelt da."""
    cmd = _inno_cmd(monkeypatch, "1.24.0-dev (abc1234)", "abc1234")
    assert "/DAppBuild=1.24.0-dev (abc1234)" in cmd


def test_installer_without_stamp_falls_back_to_the_plain_version(monkeypatch):
    cmd = _inno_cmd(monkeypatch)
    assert f"/DAppLabel={build.VERSION}" in cmd
    assert f"/DAppBuild={build.VERSION}" in cmd


def test_generate_build_info_returns_the_label_the_app_will_show(
        monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "src").mkdir()
    monkeypatch.setenv("ZEIT_PRERELEASE", "1")
    monkeypatch.setenv("ZEIT_RELEASE_TAG", "v1.24.0-pre.2")
    monkeypatch.setattr(build.subprocess, "run",
                        lambda cmd, **kw: type("R", (), {"stdout": "abc1234\n"})())

    label, sha = build.generate_build_info()

    assert (label, sha) == ("1.24.0-pre.2", "abc1234")


def test_windows_does_not_bundle_dbus_fast(monkeypatch):
    """dbus_fast ist Linux-only (Marker in requirements.txt) — auf Windows wäre
    das --collect-all ein Build-Fehler."""
    cmd = _capture_pyinstaller_cmd(monkeypatch, build.build_windows)
    assert "dbus_fast" not in cmd


def test_all_platforms_bundle_the_privacy_document(monkeypatch):
    """Der Dialog „Datenschutzhinweise“ liest `docs/datenschutz.md` aus dem gebündelten Ressourcenordner
    (`get_resource_path()/docs/datenschutz.md`). Fehlt `--add-data`, zeigt der gebaute Dialog stumm nur den
    Ersatztext."""
    import os
    wanted = f"docs{os.sep}datenschutz.md{os.pathsep}docs"
    for build_fn in (build.build_windows, build.build_macos, build.build_linux):
        cmd = _capture_pyinstaller_cmd(monkeypatch, build_fn)
        pairs = [cmd[i + 1] for i, part in enumerate(cmd[:-1]) if part == "--add-data"]
        assert wanted in pairs, f"{build_fn.__name__}: {pairs}"
        assert (_BUILD_PY.parent.parent / "docs" / "datenschutz.md").is_file()


@pytest.mark.parametrize("build_fn, icon", [("build_windows", "assets/app-icon.ico"),
                                           ("build_macos", "assets/app-icon.icns")])
def test_pyinstaller_uses_the_generated_icon(monkeypatch, build_fn, icon):
    """Das Icon der Exe bzw. des App-Bundles kommt aus den von `scripts/app_icons.py`
    erzeugten Dateien."""
    cmd = _capture_pyinstaller_cmd(monkeypatch, getattr(build, build_fn))
    assert cmd[cmd.index("--icon") + 1] == icon
    assert (_BUILD_PY.parent.parent / icon).is_file()


def _run_linux_pack(monkeypatch, tmp_path):
    """build_linux() bis zum Pack-Schritt in tmp_path; liefert das appimagetool-Kommando."""
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "Zeiterfassung").write_bytes(b"ELF")
    (tmp_path / build.NOTICES_PATH).write_text("notices", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app-icon.png").write_bytes(b"PNGDATA")
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(build.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    monkeypatch.setattr(build, "generate_third_party_notices", lambda: None)
    monkeypatch.setattr(build.shutil, "which", lambda _name: "/usr/bin/appimagetool")
    build.build_linux()
    assert calls[-1][0] == "appimagetool"
    return calls[-1]


def test_appimage_is_packed_with_the_given_runtime(monkeypatch, tmp_path):
    """`appimagetool` 1.9.1 kennt nur die Option, nicht die Umgebungsvariable."""
    monkeypatch.setenv("APPIMAGETOOL_RUNTIME_FILE", "/opt/runtime")
    cmd = _run_linux_pack(monkeypatch, tmp_path)
    assert cmd[1:3] == ["--runtime-file", "/opt/runtime"]
    assert cmd[-1].endswith(".AppImage")


@pytest.mark.parametrize("value", [None, ""])
def test_appimage_is_packed_without_the_option_when_no_runtime_is_given(monkeypatch, tmp_path, value):
    """Das alte `appimagetool` (AppImageKit) eines lokalen Builds bringt seine Runtime mit."""
    monkeypatch.delenv("ZEIT_RELEASE", raising=False)
    if value is None:
        monkeypatch.delenv("APPIMAGETOOL_RUNTIME_FILE", raising=False)
    else:
        monkeypatch.setenv("APPIMAGETOOL_RUNTIME_FILE", value)
    assert "--runtime-file" not in _run_linux_pack(monkeypatch, tmp_path)


@pytest.mark.parametrize("value", [None, ""])
def test_release_build_stops_without_a_runtime(monkeypatch, tmp_path, value):
    """Sonst packte `appimagetool` still eine ungeprüfte Runtime aus dem Netz ein."""
    monkeypatch.setenv("ZEIT_RELEASE", "1")
    if value is None:
        monkeypatch.delenv("APPIMAGETOOL_RUNTIME_FILE", raising=False)
    else:
        monkeypatch.setenv("APPIMAGETOOL_RUNTIME_FILE", value)
    with pytest.raises(SystemExit, match="APPIMAGETOOL_RUNTIME_FILE"):
        _run_linux_pack(monkeypatch, tmp_path)


def test_appimage_icon_is_named_after_the_app(monkeypatch, tmp_path):
    """Desktop-Integrationen (z. B. appimaged) installieren das AppImage-Icon unter seinem
    Namen ins Icon-Theme: der Name muss die App benennen, nicht generisch sein."""
    _run_linux_pack(monkeypatch, tmp_path)

    appdir = tmp_path / "dist" / "AppDir"
    assert (appdir / "zeiterfassung.png").read_bytes() == b"PNGDATA"
    desktop = (appdir / "Zeiterfassung.desktop").read_text(encoding="utf-8")
    assert "Icon=zeiterfassung\n" in desktop
