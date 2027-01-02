"""Der Linux-Build läuft auf einem festen Ubuntu und packt mit einem geprüften `appimagetool`.

Eine AppImage läuft nur auf Systemen mit mindestens der glibc des Build-Rechners.
Als `ubuntu-latest` auf 26.04 (glibc 2.42) wechselte, startete die AppImage von
1.29.0 unter Debian 13 und Ubuntu 24.04 nicht mehr. Ein Wechsel des Images ist
deshalb eine bewusste Entscheidung im Workflow, kein stiller Nebeneffekt.
"""

import pathlib
import re

WORKFLOWS = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows"
PINNED = "ubuntu-24.04"


def _job(workflow: str, job: str) -> str:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    block = re.search(rf"^  {re.escape(job)}:\n(.*?)(?=^  [\w-]+:\n|\Z)", text, re.M | re.S)
    assert block, f"Job {job} fehlt in {workflow}"
    return block.group(1)


def _runner_of_job(workflow: str, job: str) -> str:
    runner = re.search(r"^    runs-on:\s*(\S+)", _job(workflow, job), re.M)
    assert runner, f"Job {job} in {workflow} ohne runs-on"
    return runner.group(1)


def test_release_builds_linux_on_a_pinned_ubuntu():
    assert _runner_of_job("release.yml", "build-linux") == PINNED


def test_manual_build_uses_the_same_linux_image_as_the_release():
    assert _runner_of_job("build.yml", "build-linux") == PINNED


def test_appimagetool_and_runtime_are_checked_against_pinned_sums_before_they_are_installed():
    """Die Runtime ist der Startteil jeder AppImage: sie läuft auf jedem Rechner, der die App startet (#696, #697)."""
    job = _job("release.yml", "build-linux")
    assert re.search(r"^      APPIMAGETOOL_SHA256: [0-9a-f]{64}$", job, re.M)
    assert re.search(r"^      APPIMAGE_RUNTIME_SHA256: [0-9a-f]{64}$", job, re.M)
    assert "continue-on-error" not in job
    # Ganze, aufeinanderfolgende Zeilen: eine auskommentierte oder mit `|| true` entschärfte Prüfung fällt auf.
    assert re.search(r'''^ +curl -sSfL -o appimagetool "https://[^"\n]+"
 +echo "\$\{APPIMAGETOOL_SHA256\}  appimagetool" \| sha256sum -c -
 +curl -sSfL -o appimage-runtime "https://[^"\n]+"
 +echo "\$\{APPIMAGE_RUNTIME_SHA256\}  appimage-runtime" \| sha256sum -c -
 +chmod \+x appimagetool
 +sudo mv appimagetool /usr/local/bin/
 +sudo mv appimage-runtime /usr/local/share/$''', job, re.M)
    assert job.count("curl ") == 2


def test_appimage_downloads_use_fixed_versions():
    """`continuous` ist ein veränderlicher Tag: mit fester Prüfsumme bräche der Build dort grundlos ab."""
    urls = re.findall(r'"(https://[^"\n]+)"', _job("release.yml", "build-linux"))
    assert len(urls) == 2
    assert not [url for url in urls if "/continuous/" in url]


def test_build_step_passes_the_checked_runtime():
    """Ohne den Pfad lädt `appimagetool` beim Packen eine ungeprüfte Runtime nach."""
    build_step = _job("release.yml", "build-linux").split("- name: Build\n", 1)[1]
    assert re.search(r"^          APPIMAGETOOL_RUNTIME_FILE: /usr/local/share/appimage-runtime$",
                     build_step, re.M)
