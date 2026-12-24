# Tests ohne echtes Home: Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jeder Test läuft mit einem leeren Temp-Home und ohne die Pfad-Variablen des Rechners, sodass er Menüeintrag, Autostart, Datenordner und LaunchAgents des echten Homes nicht erreicht.

**Architecture:** Zwei Autouse-Fixtures in `tests/conftest.py`. Eine sitzungsweite setzt `HOME` und `USERPROFILE` auf einen Temp-Ordner der Sitzung und entfernt `XDG_DATA_HOME`, `XDG_CONFIG_HOME` und `ZEITERFASSUNG_DATA_DIR`; sie ist zugleich der Rückfall, wenn ein Test `monkeypatch.undo()` ruft. Eine je Test gibt jedem Test ein eigenes, leeres Home darunter. Ein Wächter-Test hält das auf allen drei Plattformen fest; die zwei lokalen Absicherungen, die dasselbe nur teilweise taten, entfallen.

**Tech Stack:** Python 3.12, pytest (`monkeypatch`, `pytest.MonkeyPatch.context`, `tmp_path_factory`), `tempfile`.

**Spec:** Issue #670; Plan-Review (Fable) vom 24.12. eingearbeitet.

## Global Constraints

- Nur `tests/`, `CLAUDE.md` und dieser Plan ändern sich; nichts unter `src/` (kein Pre-Release nötig).
- Docstrings und Kommentare sagen, was gilt und warum, keine Historie; Anker `(#670)`; höchstens acht Zeilen. Die Begründung steht einmal, im Docstring der sitzungsweiten Fixture; `CLAUDE.md` nennt nur Regel, Grenze und Fundort (CLAUDE.md, „Kommentare und Docstrings“, „Eine Begründung, eine Stelle“).
- `PY` = `.venv/bin/python` des Hauptcheckouts (der Worktree hat keine eigene `.venv`). `ruff check .` (0.15.10) sauber, `pyright` 1.1.411 (`uvx --quiet pyright@1.1.411 --pythonpath $PY`) ohne neue Meldungen.
- `XDG_*` werden **entfernt**, nicht auf Temp gesetzt: genau dieser Zustand lief mit der ganzen Suite grün, und gesetzte Werte brächen Rückfall-Tests wie `tests/test_autostart.py::…test_desktop_path`.
- Kein `tmp_path_factory.mktemp` je Test: es liest bei jedem Aufruf den ganzen basetemp-Ordner und kostete im Review +21 s (+25 %) auf rund 7800 Tests; je Test `tempfile.mkdtemp(dir=<Sitzungs-Home>)`.

## Review Focus

- Ein Test ruft `monkeypatch.undo()` mitten im Test (19 Aufrufe in 13 Dateien, z. B. `tests/test_api_auth.py:118`): danach gilt das Sitzungs-Home, nie das echte (Wächter `test_undo_falls_back_to_a_temp_home`).
- Ein Entwickler hat `XDG_DATA_HOME`, `XDG_CONFIG_HOME` oder `ZEITERFASSUNG_DATA_DIR` in der Shell gesetzt: die Tests sehen keine davon (Task 1, Schritt 4 läuft mit gesetzten Variablen).
- Windows: `expanduser` liest `USERPROFILE`, Git for Windows liest `HOME`. Echte `git`-Aufrufe stehen in `tests/test_claude_md_claims.py:286` (überspringt bei einem git-Fehler **still**) und `tests/test_api_auth.py:255`; im CI-Lauf des PR die Zahl „skipped“ je Job mit dem letzten `master`-Lauf vergleichen.
- Ein Test setzt `HOME`/`USERPROFILE`/`XDG_*` selbst (`test_paths`, `test_autostart`, `test_desktop_entry`, `test_removal`): sein Wert gilt, die Fixtures sind nur Vorgabe (bestehende Tests, Task 2, Schritt 3).
- Der Temp-Ordner liegt unter dem echten Home (`TMPDIR=~/tmp`) oder hinter einem Symlink (macOS `/var` → `/private/var`): der Wächter vergleicht das Home mit `realpath` auf Gleichheit und die Pfade mit `normcase` auf Enthaltensein im selben Home-String.

---

### Task 1: Wächter-Test und Fixtures

**Files:**
- Create: `tests/test_test_isolation.py`
- Modify: `tests/conftest.py` (Fixtures neben `_no_os_keyring`; Importe `os`, `tempfile`)

**Interfaces:**
- Produces: Autouse-Fixture `_session_home(tmp_path_factory)`, `scope="session"`, liefert den Sitzungsordner (`pathlib.Path`).
- Produces: Autouse-Fixture `_temp_home(monkeypatch, _session_home)`, je Test.

- [ ] **Step 1: Wächter-Test schreiben**

`tests/test_test_isolation.py`, kurzer Modul-Docstring mit dem Warum und `(#670)`, ohne `skipif`. Am Modulanfang `REAL_HOME = os.path.realpath(os.path.expanduser("~"))`: ausgewertet beim Sammeln, bevor eine Fixture läuft. Importe: `os`, `from src import autostart, desktop_entry`.

```python
def _contains(home, path):
    home, path = os.path.normcase(home), os.path.normcase(path)
    return os.path.commonpath([home, path]) == home


def test_home_is_a_fresh_temp_dir():
    home = os.path.expanduser("~")
    assert os.path.realpath(home) != REAL_HOME
    assert os.path.isdir(home)
    assert os.listdir(home) == []


def test_path_variables_of_the_machine_are_hidden():
    for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "ZEITERFASSUNG_DATA_DIR"):
        assert name not in os.environ, name


def test_user_paths_lie_in_the_temp_home():
    home = os.path.expanduser("~")
    assert os.path.realpath(home) != REAL_HOME
    for path in (desktop_entry.menu_entry_path(), autostart.linux_desktop_path(),
                 autostart.macos_plist_path()):
        assert _contains(home, path), path


def test_undo_falls_back_to_a_temp_home(monkeypatch):
    monkeypatch.undo()
    assert os.path.realpath(os.path.expanduser("~")) != REAL_HOME
    assert "XDG_DATA_HOME" not in os.environ
```

- [ ] **Step 2: Rot sehen**

Run: `$PY -m pytest tests/test_test_isolation.py -v`
Expected: FAIL in `test_home_is_a_fresh_temp_dir`, `test_user_paths_lie_in_the_temp_home` und `test_undo_falls_back_to_a_temp_home` (Home ist das echte); `test_path_variables_of_the_machine_are_hidden` je nach Shell.

- [ ] **Step 3: Fixtures in `tests/conftest.py`**

`_session_home`: Docstring mit der Begründung (sonst lägen Menüeintrag, Autostart, Datenordner und LaunchAgents im echten Home, und „Entfernen“ löschte den Menüeintrag der installierten App, #670; zugleich Rückfall für `monkeypatch.undo()`; Grenze: die Windows-Registry lässt sich so nicht umbiegen). Körper:

```python
    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as mp:
        for name in ("HOME", "USERPROFILE"):
            mp.setenv(name, str(home))
        for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "ZEITERFASSUNG_DATA_DIR"):
            mp.delenv(name, raising=False)
        yield home
```

`_temp_home`: Docstring „Standard für JEDEN Test: ein eigenes, leeres Home (Begründung: `_session_home`).“ Setzt `HOME` und `USERPROFILE` per `monkeypatch.setenv` auf `tempfile.mkdtemp(dir=_session_home)`. Ein eigener Ordner statt `tmp_path`: ein Test, der `tmp_path` selbst benutzt, bekommt so einen anderen Ordner als sein Home.

- [ ] **Step 4: Grün sehen, auch mit gesetzten Variablen**

Run: `XDG_DATA_HOME=/nonexistent/data XDG_CONFIG_HOME=/nonexistent/cfg ZEITERFASSUNG_DATA_DIR=/nonexistent/z $PY -m pytest -q tests/test_test_isolation.py tests/test_removal.py tests/test_autostart.py tests/test_desktop_entry.py tests/test_paths.py`
Expected: alle PASS.

- [ ] **Step 5: Der Befund aus #670 ist weg**

Run, mit Platzhalter in einem Temp-Ordner (nie im echten Home):
```bash
P=$(mktemp -d); mkdir -p $P/applications; echo "[Desktop Entry]" > $P/applications/Zeiterfassung.desktop
XDG_DATA_HOME=$P $PY -m pytest -q -p no:cacheprovider tests/test_removal.py
test -e $P/applications/Zeiterfassung.desktop && echo "Platzhalter bleibt"
```
Expected: ganze Datei grün, „Platzhalter bleibt“ (vor dem Fix löschten ihn sechs Testfälle).

- [ ] **Step 6: Commit**

```bash
git add tests/conftest.py tests/test_test_isolation.py
git commit -m "test: jeder Test bekommt ein leeres Temp-Home (Refs #670)"
```

### Task 2: Doppelte Absicherungen entfernen, Doku

**Files:**
- Modify: `tests/test_autostart.py` (Fixture `_no_xdg_config_home` am Modulanfang)
- Modify: `tests/test_removal.py` (Fixture `quiet`)
- Modify: `CLAUDE.md` (Abschnitt „Tests / CI“, nach dem Absatz „Lokal: `pytest` aus dem Repo-Root …“)

**Interfaces:**
- Consumes: `_session_home`, `_temp_home` aus Task 1.

- [ ] **Step 1: Lokale Absicherungen entfernen**

- `test_autostart.py`: die Autouse-Fixture `_no_xdg_config_home` ganz entfernen.
- `test_removal.py`, `quiet`: die Zeile `monkeypatch.setenv("XDG_DATA_HOME", …)` und den Halbsatz zum Menüeintrag im Docstring entfernen; `tmp_path_factory` aus der Signatur nehmen. `test_linux_menu_entry_and_icon_removed` setzt `XDG_DATA_HOME` selbst und bleibt.

- [ ] **Step 2: Doku**

`CLAUDE.md`, „Tests / CI“, ein Satz mit Regel, Grenze und Fundort: Jeder Test läuft mit leerem Temp-Home (`HOME`, `USERPROFILE`) und ohne `XDG_DATA_HOME`/`XDG_CONFIG_HOME`/`ZEITERFASSUNG_DATA_DIR` (`_session_home`/`_temp_home` in `tests/conftest.py`, #670); die Windows-Registry erreicht das nicht, Registry-Tests nehmen eigene Testschlüssel.

- [ ] **Step 3: Ganze Suite, Linter, Typprüfung**

Run: `$PY -m pytest -q`, `uvx --quiet ruff@0.15.10 check .`, `uvx --quiet pyright@1.1.411 --pythonpath $PY`
Expected: Suite grün (auch `tests/test_claude_md_claims.py`), Laufzeit etwa wie ohne Fixtures (Review: 86 s); ruff ohne Meldung; pyright nur mit den bekannten `websockets`-Meldungen der lokalen Umgebung.

- [ ] **Step 4: Ende-zu-Ende gegen ein Ersatz-Home**

Run:
```bash
H=$(mktemp -d); mkdir -p $H/.local/share/applications; echo "[Desktop Entry]" > $H/.local/share/applications/Zeiterfassung.desktop
env -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=$H $PY -m pytest -q -p no:cacheprovider
find $H -type f
```
Expected: Suite grün; `find` listet nur den Platzhalter.

- [ ] **Step 5: Commit**

```bash
git add tests/test_autostart.py tests/test_removal.py CLAUDE.md docs/superpowers/plans/2026-12-24-tests-temp-home.md
git commit -m "test: lokale XDG-Absicherungen entfallen, Doku (Refs #670)"
```
