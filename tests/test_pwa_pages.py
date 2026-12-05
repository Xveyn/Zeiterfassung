# tests/test_pwa_pages.py
"""Der Pages-Workflow und die Laufzeitdateien der PWA müssen zusammenpassen: ohne den
Platzhalter in `sw-core.js` oder ohne den `sed`-Aufruf bekäme jeder Deploy denselben Cache,
und neue Versionen kämen nie auf den Handys an."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")


def test_the_build_placeholder_is_replaced_by_the_workflow():
    core = (ROOT / "pwa" / "sw-core.js").read_text(encoding="utf-8")
    assert core.count("__BUILD__") == 1
    main = (ROOT / "pwa" / "sw.js").read_text(encoding="utf-8")
    assert main.count("__BUILD__") == 1, "sw.js muss sich bei jedem Deploy ändern (Chrome startet sonst keinen neuen Worker)"
    assert "scripts/pwa_stamp.py _site" in WORKFLOW
    assert "fetch-depth: 0" in WORKFLOW, "die Zählung seit dem letzten Release braucht die ganze Historie"
    assert re.search(r'grep -rq "__BUILD__" _site', WORKFLOW), "der Workflow muss prüfen, dass der Platzhalter ersetzt wurde"


def test_the_page_registers_the_worker_past_the_http_cache():
    app = (ROOT / "pwa" / "app.js").read_text(encoding="utf-8")
    assert re.search(r"register\('\./sw\.js',\s*\{[^}]*updateViaCache:\s*'none'", app)


def test_only_runtime_files_are_published():
    assert re.search(r"--exclude\s+'?test/'?", WORKFLOW)
    assert re.search(r"--exclude\s+'?package\.json'?", WORKFLOW)
    assert re.search(r"--exclude\s+'?memory-adapter\.js'?", WORKFLOW)   # Testhilfe, nicht im PRECACHE
    assert "path: _site" in WORKFLOW


def test_the_workflow_triggers_on_pwa_changes_and_manually_and_pushes_nothing():
    assert re.search(r"branches:\s*\[master\]", WORKFLOW)
    assert "'pwa/**'" in WORKFLOW
    assert "workflow_dispatch" in WORKFLOW
    assert "git push" not in WORKFLOW


def _job(name):
    """Der Text eines Jobs unter `jobs:`, bis zum nächsten Job. Ohne YAML-Parser: PyYAML steht nicht in
    requirements-test.txt."""
    jobs = WORKFLOW.split("\njobs:\n", 1)[1]
    match = re.search(rf"^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", jobs, re.M | re.S)
    assert match, f"Job {name} fehlt"
    return match.group(1)


def test_the_deploy_runs_in_its_own_job_after_the_build():
    # Im selben Job findet deploy-pages das eben hochgeladene Artefakt zeitweise nicht (actions/deploy-pages#458),
    # und ein Wiederholungslauf des einen Jobs lüde ein zweites hoch (#592).
    build, deploy = _job("build"), _job("deploy")
    assert "actions/upload-pages-artifact@" in build and "actions/deploy-pages@" not in build
    assert "actions/deploy-pages@" in deploy and "actions/upload-pages-artifact@" not in deploy
    assert re.search(r"^    needs: build$", deploy, re.M)
    assert "name: github-pages" in deploy and "environment:" not in build
    assert "url: ${{ steps.deployment.outputs.page_url }}" in deploy
    assert "actions/checkout@" not in deploy, "mit den Rechten zum Veröffentlichen läuft kein Code aus dem Repo"


def test_the_permissions_are_minimal():
    top = WORKFLOW.split("\njobs:\n")[0]
    assert "contents: read" in top
    for line in ("pages: write", "id-token: write"):
        assert line not in top, f"{line} gehört nur in den Deploy-Job"
        assert line not in _job("build"), f"{line} gehört nur in den Deploy-Job"
        assert line in _job("deploy"), line
    assert "contents: write" not in WORKFLOW


def test_deploys_do_not_overlap():
    assert "concurrency:" in WORKFLOW and "group: pages" in WORKFLOW
    assert "cancel-in-progress: false" in WORKFLOW


def test_the_desktop_knows_the_address_the_workflow_publishes():
    # Die Seite erscheint unter https://<owner>.github.io/<repo>/; der Desktop trägt dieselbe
    # Origin als einzig erlaubte und denselben Pfad im Koppel-Link.
    from src import mobile_routes
    assert mobile_routes.PWA_ORIGIN == "https://xveyn.github.io"
    assert mobile_routes.PWA_URL == "https://xveyn.github.io/Zeiterfassung/"


def test_the_service_worker_precaches_past_the_http_cache():
    # GitHub Pages liefert mit max-age=600; ohne cache: 'reload' könnte ein neuer Worker Dateien
    # der vorigen Installation einsammeln und eine Version-Mischung festschreiben.
    worker = (ROOT / "pwa" / "sw.js").read_text(encoding="utf-8")
    assert "cache: 'reload'" in worker
