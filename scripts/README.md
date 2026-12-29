# scripts/

Entwickler-Skripte. **Nicht Teil der App** — nichts hier wird gebündelt oder
zur Laufzeit importiert.

Alle Skripte werden aus dem **Repo-Root** aufgerufen:

| Skript | Zweck |
|---|---|
| `build.py` | Plattform-Dispatcher für den PyInstaller-Build (`python scripts/build.py`) — siehe [`CLAUDE.md`](../CLAUDE.md), Abschnitt Build |
| `release_notes.py` | schneidet den Release-Body aus `CHANGELOG.md` (`--check` im `pre-check`-Job, `--out` im `publish`-Job) — siehe [`CLAUDE.md`](../CLAUDE.md), „Release-Body = CHANGELOG-Abschnitt" |
| `resolve_readme_version.py` | löst die Platzhalter `--VERSION--` in README und Screenshot-Namen auf und räumt alte Marker weg (`--check`/`--prune`) — siehe [`CLAUDE.md`](../CLAUDE.md), „README-Zeilen für Unveröffentlichtes markieren" |
| `archive_changelog.py` | verschiebt alles bis auf die neuesten Versionen aus `CHANGELOG.md` nach `CHANGELOG-archive.md` (`--check` zeigt nur an) — siehe [`CLAUDE.md`](../CLAUDE.md), „CHANGELOG-Archiv" |
| `coverage_gate.py` | Coverage-Untergrenze für die Tk-freien Module aus `coverage.json` (`coverage`-Job in `test.yml`) — siehe [`CLAUDE.md`](../CLAUDE.md), „Tests / CI" |
| `demo_data.py` | legt Demo-Daten (Max Mustermann: Arbeitszeit, Reservierungen, Urlaub, SMTP-Konten, Webhooks) in den Datenordner des Repo-Modus, ohne den Schlüsselbund anzufassen (`python scripts/demo_data.py`, `--force`, `--ohne-kalender`) — Grundlage der [Screenshots](../docs/screenshots/README.md) |
| `app_icons.py` | erzeugt aus `assets/app-icon.svg` alle Icon-Dateien der App und der Web-App samt Prüfsummenliste (Aufruf mit `uv`, steht im Kopf des Skripts) |
| `qr_fixtures.py` | erzeugt die Referenz-Matrizen für den QR-Decoder der Web-App (`pwa/test/fixtures/qr-matrices.json`) |
| `privacy_fixtures.py` | erzeugt die gemeinsamen Testdaten der beiden Datenschutz-Parser (`pwa/test/fixtures/privacy-blocks.json`), nach jeder Änderung an `docs/datenschutz.md` |
| `pwa_devserver.py` | Dev-Server für die Web-App: echte Handy-Instanz auf temporären Daten plus `pwa/` unter `http://localhost:8099/` — siehe [`pwa/CLAUDE.md`](../pwa/CLAUDE.md), „Entwickeln und prüfen“ |
| `pwa_stamp.py` | stempelt die Build-Kennung der Web-App beim Veröffentlichen (`pages.yml`) |
| `webhook_testserver.py` | lokaler Test-Empfänger für den Webhook-Versand (`python scripts/webhook_testserver.py`) |
| `smtp_testserver.py` | lokaler Test-Mailserver für den SMTP-Versand (`python scripts/smtp_testserver.py`) |

`release_notes.py`, `resolve_readme_version.py`, `archive_changelog.py`
(`release.yml`, `resolve_readme_version.py` auch in
`readme-version.yml`), `pwa_stamp.py` (`pages.yml`) und `coverage_gate.py`
(`test.yml`) laufen **auch in der CI**, sind aber trotzdem
Entwickler-Werkzeug: nichts davon landet im Build der App.

`demo_data.py` schreibt in den Datenordner des Repo-Modus (das Projekt-Root,
bzw. `ZEITERFASSUNG_DATA_DIR`); die Dateien dort sind gitignored. Liegen
schon Daten da, bricht es ab — `--force` ersetzt sie.

`build.py` gehört inhaltlich zum Repo-Root: es importiert aus `src/` und
arbeitet mit Pfaden relativ zur Wurzel (`dist/`, `assets/`, `installer.iss`).
Ein Bootstrap am Dateianfang legt deshalb das Repo-Root auf `sys.path` und
wechselt dorthin — der Aufruf funktioniert damit aus jedem Verzeichnis, aber
die Pfade in der Ausgabe beziehen sich immer auf die Wurzel.
