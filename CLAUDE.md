# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Zeiterfassung – Projekthinweise

Desktop-Tool zur Zeiterfassung (Tkinter + Python) für Windows, macOS und Linux — schlank im Kern (Zeiten erfassen, PDF-Bericht), alles Weitere optional: Versand per Gmail, SMTP oder Webhook, Drive-Sync zwischen Geräten, Google Kalender, Selbst-Update.

## Entwicklung

```
pip install -r requirements.txt
python -m src.main          # App aus dem Repo starten
pytest                      # alle Tests
pytest tests/test_storage.py             # eine Datei
pytest tests/test_storage.py::test_name  # einzelner Test
```

Die App muss als Modul gestartet werden (`python -m src.main`), nicht als Script — die Imports innerhalb von `src/` sind absolut (`from src...`).

## Release-Prozess

Releases werden automatisch von `.github/workflows/release.yml` erzeugt, sobald ein PR nach `master` gemerged wird, der ein `release:major`, `release:minor` oder `release:patch` Label trägt.

Ablauf vor dem Merge:
1. Release-Issue aus der Vorlage anlegen, sobald das Release ansteht (s.
   „Release-Issue“), und den Pre-Release bauen und prüfen, solange
   `src/version.py` noch die Version des letzten Releases trägt (sonst bricht
   der `pre-check` ab, s. „Pre-Releases“). Der Release-PR ändert danach nichts,
   was im Build landet (s. „Release-Issue“, „Nachtragen“), außer `src/version.py`;
   CHANGELOG, README, Screenshots und übrige Doku dürfen mit. So ist der geprüfte
   Stand der veröffentlichte.
2. `src/version.py` im PR auf die neue Version setzen (z.B. `VERSION = "1.5.0"`).
   Die Handy-PWA hat keine eigene Versionsnummer, hier ist nichts zu bumpen: ihre
   Build-Kennung ist `N/X.Y.Z (sha)` (N = Commits unter `pwa/` seit dem letzten
   echten Release, X.Y.Z = dessen Version), und ein Release setzt N zurück.
   Nach dem Release stößt der `publish`-Job `pages.yml` neu an, damit die
   Kennung sofort stimmt (der Release-PR deployt beim Merge noch mit altem Anker,
   und ein mit `GITHUB_TOKEN` gepushter Tag löst selbst nichts aus).
3. `CHANGELOG.md` im PR aktualisieren. **Pflicht, nicht Kür:** dieser Abschnitt
   *ist* der Body des GitHub-Releases (s. „Release-Body = CHANGELOG-Abschnitt"),
   der `pre-check`-Job bricht ohne ihn ab.
4. `python scripts/resolve_readme_version.py` laufen lassen — ersetzt die
   README-Platzhalter `--VERSION--` durch die eben gesetzte Version (s.
   „README-Zeilen für Unveröffentlichtes markieren") und benennt Screenshots
   mit Platzhalter im Namen um (`docs/screenshots/README.md`). Vergisst man es, hält
   der `readme-version`-Check den PR an. Die Screenshots selbst gegen die
   Änderungen prüfen.
5. Passendes `release:*` Label am PR setzen (Label steuert nur den Trigger, nicht die Versionsnummer).
6. PR mergen — der PR-Text trägt `Closes #<Release-Issue>`. Der Workflow liest die Version aus `src/version.py`, bricht ab falls der Tag `vX.Y.Z` bereits existiert, baut das Installer-Exe und veröffentlicht das Release.

Der Workflow pusht **nichts** nach `master`. Versionsbump gehört in den PR.

### Release-Issue

Jedes echte Release hat ein Issue als Checkliste, aus der Vorlage
`.github/ISSUE_TEMPLATE/release.md`. Claude legt es an, sobald ein Release
zeitnah ansteht; der Release-PR schließt es. Pre-Releases bekommen keines, sie
sind Teil der Prüfung.

- **Woraus:** alle PRs seit dem letzten echten Release-Tag. Zuerst ihr
  Abschnitt „Im Pre-Release prüfen“ (PR-Template), dazu die Plattform-Labels
  und PR-Kommentare; bei PRs ohne diesen Abschnitt die freien Überschriften
  wie „Ungeprüft“, „Offen, manuell“, „Nach dem Merge“ oder „Für den nächsten
  Release-PR“. Geprüft wird **nur, was ein PR anfasst** — kein fester
  Grundstock. Jeder Punkt nennt seinen PR, Abschnitte ohne Punkte entfallen.
- **Jeder PR trägt den Abschnitt „Im Pre-Release prüfen“**, notfalls mit
  „Nichts“ — auch wenn er per `gh pr create --body` entsteht, wo das
  PR-Template nicht greift.
- **Nachtragen:** Wird nach dem Anlegen ein weiterer PR gemergt, trägt Claude
  seine Punkte nach. Ändert er, was im Build landet (`src/`, `assets/`,
  `requirements.txt`, `scripts/build.py`, `installer.iss`, `docs/datenschutz.md`),
  braucht es einen neuen Pre-Release, und der erste Punkt unter „Pre-Release“
  nennt dessen Tag und Commit. PWA- und Relay-PRs sind mit dem Merge live und
  brauchen keinen; Doku- und Template-PRs auch nicht. Abgehakte Punkte gelten
  weiter; neu zu prüfen ist, was der nachgetragene PR anfasst, auch wenn ein
  Punkt dazu schon abgehakt ist.
- **Häkchen** setzt, wer geprüft hat: der Maintainer bei den Prüfungen an den
  Geräten, Claude bei dem, was es selbst geprüft hat (CI, Smoke-Test).
- **Nach dem Release:** Das Issue endet mit dem Merge des Release-PRs. Was erst
  danach fällig wird, bekommt beim Anlegen ein eigenes Issue, auf das „Nach dem
  Release fällig“ verweist. Die Aufräum-PRs der CI (CHANGELOG-Archiv,
  README-Marker) brauchen keinen Punkt, sie stehen in der PR-Liste.
- **Spiegel:** Die Punkte unter „Release-PR“ in der Vorlage folgen der Liste
  „Ablauf vor dem Merge“ oben. Wer die Liste ändert, zieht die Vorlage nach.

Aus dem, was ein PR anfasst, folgt die Prüfung im Pre-Release:

| Bereich | Prüfung im Pre-Release |
|---|---|
| Drive-Sync | zwei Geräte mit dem Pre-Release: Eintrag auf einem erscheint auf dem anderen, nichts geht verloren |
| Schema-Wechsel (Store-Dateien, Sync-Doc, Settings) | Pre-Release über die Vorversion mit echten Daten installieren (vorher sichern), Start, Daten vollständig; bei einem Sprung von `SCHEMA_VERSION` Drive-Sync dabei aus, sonst pausieren ältere Geräte (`remote_is_newer`) |
| Tray | je Plattform bzw. Desktop-Umgebung: ins Tray, zurückholen, Menü, Beenden |
| Start (`main.py`) | normaler Start und `--minimized` (wie Autostart) |
| Abhängigkeiten, Build (`requirements.txt`, `scripts/build.py`) | je Plattform: Start, PDF erzeugen, Feiertage im Kalender sichtbar (s. „Build“) |
| Installer (`installer.iss`) | Windows: Installation über die Vorversion, Deinstallation in einer Sandbox |
| Selbst-Update (Update-Code: `self_update`, `auto_update`, `updater`) | den geänderten Code führt der **alte** Build aus: von einem Pre-Release, der die Änderung schon enthält, auf einen danach gebauten updaten (notfalls einen zweiten bauen), Vorabversionen an (Windows, Linux) |
| Selbst-Update (Installer, Build, Assets) | vom letzten Release oder vorigen Pre-Release auf den neuen updaten, Vorabversionen an (Windows, Linux) |
| Handy-Abgleich, Relay | echtes Handy, im LAN und über den Relay |
| Google Kalender | Abgleich mit echtem Konto: nichts gelöscht, nichts doppelt |
| Skalierung, Fenster, Dialoge | an der betroffenen Plattform von Hand |

### Release-Body = CHANGELOG-Abschnitt

Der Body eines **echten** Releases ist der kuratierte `CHANGELOG.md`-Abschnitt
dieser Version — nicht die von GitHub generierte PR-Liste. Die beschreibt die
Arbeit („fix(urlaub): …"), der CHANGELOG beschreibt die Änderung; und
geschrieben wird er für jedes Release ohnehin. Er stand nur bisher im Repo,
wo ihn auf der Release-Seite niemand suchte.

Gebaut wird er von **`scripts/release_notes.py`**, an zwei Stellen in
`release.yml`:

- `--check` im **`pre-check`**-Job: bricht ab, wenn `CHANGELOG.md` keinen (oder
  einen leeren) Abschnitt zur Version hat. Bewusst dort und nicht im
  `publish`-Job — dort wären die drei Plattform-Builds bereits gelaufen.
- `--out release-notes.md` im **`publish`**-Job, **vor** `git tag`: scheitert
  die Extraktion doch noch, ist kein Tag gepusht, den der Rollback wieder
  abräumen müsste.

Der Ausschnitt kommt aus `src.changelog.extract_version_section` — derselben
Funktion, mit der die App den Eintrag im Updates-Tab anzeigt. Ein zweiter
Parser für dieselbe Datei liefe lautlos auseinander. Die
`## X.Y.Z — Datum`-Überschrift fällt weg: der Release-Titel nennt die Version
schon, das Datum zeigt GitHub selbst.

Zwei Dinge, die daran hängen:

- **`--notes-file` statt `--generate-notes`.** Damit entfällt neben der
  PR-Liste auch die `**Full Changelog**`-Zeile darunter — die erzeugt
  `--generate-notes`, und sie lässt sich nicht einzeln abschalten. Wer die
  Liste wiederhaben will, bekommt die Zeile also mit.
- **Pre-Releases bleiben bei `--generate-notes`** (samt `--notes-start-tag`).
  Sie haben per Definition keinen kuratierten Eintrag, und für sie **ist** der
  generierte Body die Changelog-Quelle der App (s. „Pre-Releases"). Damit
  betrifft auch `.github/release.yml` — die Konfiguration der generierten
  Notes — nur noch diesen Zweig.

Die App ist davon unberührt: bei einem echten Release lädt der Updates-Tab
`CHANGELOG.md` vom Tag, nicht den Release-Body.

### CHANGELOG-Archiv

`CHANGELOG.md` behält nur die neuesten **`KEEP_RELEASES`** Versionen (derzeit
**3**, Konstante in `scripts/archive_changelog.py`); alles Ältere steht
wortgleich und neueste zuerst in **`CHANGELOG-archive.md`**, auf das der
Vorspann von `CHANGELOG.md` verlinkt. Die Datei war nach 46 Versionen bei
rund 800 Zeilen — gelesen wird fast immer nur der Anfang.

Umgelagert wird **nicht von Hand**, sondern vom Job `changelog-archive` in
`release.yml`: nach jedem echten Release (nicht bei Pre-Releases, die haben
keinen Abschnitt), nach `publish`, als **PR** statt Push nach `master` — mit
denselben Gründen wie `readme-marker-cleanup`. Der Release-PR selbst trägt
also weiter nur den neuen Abschnitt oben.

**Beide Jobs brauchen eine Repo-Einstellung**, die nicht im Code steht:
Settings → Actions → General → „Allow GitHub Actions to create and approve
pull requests" (API: `actions/permissions/workflow`,
`can_approve_pull_request_reviews: true`). Ohne sie pusht der Job seinen
Branch und scheitert erst an `gh pr create` mit „GitHub Actions is not
permitted to create or approve pull requests" — so geschehen beim ersten
echten Lauf nach v1.23.2. Die Genehmigungs-Hälfte der Einstellung erweitert
nichts: das Ruleset verlangt 0 Reviews. Scheitert der Job trotzdem, liegt der
Branch schon auf `origin`; den PR legt man dann von Hand daraus an.

Warum das niemandem etwas wegnimmt: der Updates-Tab lädt `CHANGELOG.md` vom
Tag **seiner** Version und sucht dort nur deren Abschnitt — an ihrem Tag
steht sie immer oben. `release_notes.py` liest ebenfalls nur den aktuellen
Abschnitt, und zwar vor dem Archivieren. Zerlegt wird die Datei über
`src.changelog.split_version_sections`, denselben Parser, auf dem
`extract_version_section` aufbaut. Der Archiv-Hinweis steht deshalb bewusst
**nicht** als `## `-Überschrift im Vorspann — die hielte der Parser für eine
Version.

### README-Zeilen für Unveröffentlichtes markieren

`master` ist der Default-Branch, die README ist damit **die Startseite des
Repositories** — und sie beschreibt den Stand von `master`, nicht den des
letzten Releases. Zwischen dem Merge eines Features und seinem Release liest
dort also jeder von etwas, das er nach dem Download nicht findet (beim Urlaub
waren das rund 50 README-Zeilen über 87 Commits hinweg).

Deshalb: **Wer die README um ein Feature ergänzt, das noch nicht released
ist, hängt `*(ab --VERSION--)*` an den fetten Namen** — den Platzhalter, nicht
die geratene Zahl:

```markdown
- **Urlaub** *(ab --VERSION--)* — Urlaubszeiträume als Einheit eintragen …
```

**Warum ein Platzhalter und keine Versionsnummer.** Wer beim Schreiben die
kommende Version einträgt, rät sie: kommt vor dem Feature-Release noch ein
Patch dazwischen, oder wird aus dem geplanten Minor ein Major, steht die
falsche Zahl dauerhaft auf der Startseite — und niemandem fällt es auf, weil
sie plausibel aussieht. `--VERSION--` kann nicht falsch raten. Als
Nebeneffekt sagt der Platzhalter auf der gerenderten Startseite **sichtbar**
„noch nicht released", was die geratene Zahl gerade nicht tut.

**Aufgelöst wird im Release-PR**, wo `src/version.py` ohnehin auf die
Zielversion gesetzt wird:

```
python scripts/resolve_readme_version.py
```

Der Workflow `readme-version.yml` hält jeden PR mit `release:*`-Label an,
solange noch ein Platzhalter drinsteht (`--check`-Modus desselben Skripts).
Er läuft in einer **eigenen** Workflow-Datei, weil `test.yml` als
`on: [push, pull_request]` getriggert ist und diese Kurzform `labeled` nicht
abdeckt — ein nachträglich gesetztes Label löste den Check sonst nie aus.
Absichtlich **kein** Required Check: auf PRs ohne Release-Label meldet er
seinen Context gar nicht.

Aufgelöste Marker müssen beim Release **nicht** entfernt werden: „ab 1.22.0"
liest sich davor wie danach richtig, und die README nennt Versionen an zwei
älteren Stellen schon im Fließtext („seit 1.19.1"). Genau deshalb erklärt die
Zeile unter „Features" den Marker als Versionsangabe und nicht als
„unveröffentlicht" — sonst müsste sie mit jedem Release nachgezogen werden.

**Alte Marker räumt die CI selbst weg.** Nach jedem echten Release entfernt
der Job `readme-marker-cleanup` (in `release.yml`) alle Marker, deren Version
mindestens `KEEP_RELEASES` echte Releases zurückliegt — der Wert steht in
`scripts/resolve_readme_version.py` und ist derzeit **5**. Ohne das trüge die
README nach zwanzig Releases auf fast jeder Zeile einen Marker, und die
Startseite ersöffe in Klammern.

Gemessen wird in **Releases, nicht in Versionssprüngen**: zwischen 1.22.0 und
1.23.0 können mehrere Patches liegen, „drei Minor weiter" wäre also kein
verlässliches Alter. Pre-Releases zählen dabei **nicht** mit — sie tragen die
Version des vorangegangenen echten Releases (s. `version.parse_release_id`),
und mehrere Pres würden das Alter sonst künstlich hochtreiben.

Der Job **öffnet einen PR**, statt nach `master` zu pushen. Das Ruleset
„Protect master" greift nur auf `~DEFAULT_BRANCH`, ein Feature-Branch wäre
technisch frei — aber die Regel „Der Workflow pusht nichts nach `master`"
bleibt so unangetastet, und ein Mensch sieht die Änderung vorher: entfernt
wird Text von der Startseite. Der PR trägt bewusst **kein** `release:*`-Label.

Bewusst **kein** eigener `releases`-Default-Branch, obwohl das dasselbe
Problem löst: GitHub setzt die Base neuer PRs (und `gh pr create` ohne
`--base`) auf den Default-Branch, ein übersehener Feature-PR landete also
direkt im Release-Branch und hebelte genau die Regel aus, für die er
existiert. Dazu käme eine zweite Ruleset-Stelle (s. „Branch Protection": es
soll genau **eine** geben), und `workflow_dispatch` hängt am Default-Branch —
ein neuer Workflow wäre erst nach dem nächsten Release-Merge über „Run
workflow" erreichbar, also ausgerechnet `build.yml` und der Pre-Release.

### Pre-Releases (plattformübergreifende Test-Builds)

Für plattformübergreifendes Testen des Stands **nach** dem letzten echten Release gibt es Pre-Releases:
Actions → Workflow **Release** → „Run workflow" mit gesetztem Häkchen
**prerelease** (Branch egal, gebaut wird der gewählte Ref). Ablauf:

- Baut dieselben drei Artefakte (Windows/macOS-arm/Linux) wie ein echtes Release,
  aber gestempelt mit `CHANNEL=prerelease` → In-App-Titel zeigt `X.Y.Z-pre.N`
  (Nummer aus dem Build-Stempel, s.u.).
- Tag ist **fortlaufend** `vX.Y.Z-pre.N` (N automatisch hochgezählt je Zielversion,
  aus `src/version.py`). Das echte `vX.Y.Z` existiert zu diesem Zeitpunkt bereits:
  der Pre-Release trägt die Version des **letzten** Releases und enthält den Stand
  danach (siehe Reihenfolge-Regel unten). Kollidieren kann er mit ihr nicht.
- GitHub-Release wird als **Pre-Release** markiert (`--prerelease`): der Auto-Updater
  liest `/releases/latest` und **ignoriert** Pre-Releases → normale Nutzer bekommen
  sie nicht als Update angeboten.
- **Opt-in im Updates-Tab:** Wer die Einstellung „Auch Vorabversionen
  (Pre-Releases) anbieten" aktiviert, bekommt Pre-Releases im Updates-Tab
  angezeigt und als Toast/Banner gemeldet (`updater.check_for_update` fragt
  dann `/releases` statt `/releases/latest`). Die Einstellung ist gerätelokal
  (nicht in `SYNCED_SETTING_KEYS`).
- **Dev-Builds (`build.yml`, Start aus dem Quellcode) prüfen nie auf Updates**
  (`version.updates_supported`: nur Kanal `release`/`prerelease`). Ihre
  `VERSION` ist die des letzten Releases, der Code aber neuer; gegen ein
  Pre-Release derselben Version (Rang 0 < `pre.N`) böten sie sonst einen
  Rückschritt an. Der Updates-Tab zeigt statt Knöpfen und Changelog einen
  Hinweis, der Hintergrund-Check kehrt sofort zurück, der Tray-Eintrag
  „Nach Updates suchen" toastet den Hinweis. Tests setzen den Kanal per
  Autouse-Fixture auf `release` (`tests/conftest.py`; `real_channel` schaltet
  das ab).
- **Reihenfolge-Regel (wichtig, vom Workflow erzwungen):** Ein Pre-Release wird
  **immer nach** dem gleichnamigen echten Release gebaut, aus neuerem Code. Die
  App ordnet entsprechend `X.Y.Z < X.Y.Z-pre.1 < X.Y.Z-pre.2 < X.Y.Z+1`
  (`version.parse_release_id`) — die Umkehrung der Semver-Regel, aber die Praxis
  hier. Der `pre-check`-Job bricht deshalb ab, wenn `v<VERSION>` aus
  `src/version.py` **noch nicht** existiert: erst `version.py` bumpen und dann
  einen Pre-Release bauen würde die Annahme umdrehen — die App böte
  Opt-in-Nutzern nach dem echten Release dauerhaft den älteren Pre an, ohne
  Selbstheilung. Wer die Reihenfolge künftig bewusst ändert, muss beides
  mitziehen: die Ordnung in `version.parse_release_id` **und** dieses Gate.
- **Build-Stempel:** `release.yml` reicht den berechneten Tag als
  `ZEIT_RELEASE_TAG` an die Build-Jobs; `scripts/build.py` schreibt ihn als
  `RELEASE_TAG` nach `src/build_info.py`. Daraus kennt die App ihre exakte
  Identität (`version.installed_release_id()`) und zeigt im Titel
  `X.Y.Z-pre.N` statt nur `X.Y.Z-pre`. Fehlt der Stempel (Alt-Build, Dev-Modus),
  gilt die reine `VERSION`.
- **Kein Versionsbump, kein CHANGELOG, kein Label** nötig. Die Release-Notes
  werden automatisch aus den PRs generiert (`--generate-notes`), kumulativ seit
  dem letzten **echten** Release. Das ist der Unterschied zum echten Release:
  dessen Body ist der kuratierte CHANGELOG-Abschnitt (s. „Release-Body =
  CHANGELOG-Abschnitt"), den es hier gerade nicht gibt.
- **Anzeige im Updates-Tab:** Weil es keinen kuratierten CHANGELOG-Eintrag gibt,
  zeigt der Tab für ein Pre-Release den generierten Notes-Body — aber
  aufbereitet durch `changelog.release_notes_for_display` (nur die PR-Titel,
  ohne Links, Autorenangaben und „Full Changelog"-Zeile) und unter dem Label
  „Enthaltene Änderungen:" statt „Changelog:". Den CHANGELOG.md-Abschnitt vom
  Pre-Tag zu laden wäre falsch: dort steht die zuletzt veröffentlichte Version,
  also genau das, was der Nutzer schon hat (`updater.resolve_check_result`).

Manuelles „Run workflow" **ohne** das prerelease-Häkchen baut wie bisher ein echtes
Voll-Release (Tag `vX.Y.Z`).

## Recovery bei teilweise fehlgeschlagenem Release

Scheitert `gh release create` selbst (Netzwerkproblem, Rate-Limit), räumt der
`publish`-Job seit Audit N26 **automatisch auf**: ein eventuell halb angelegtes
Release wird entfernt, dann der bereits gepushte Tag gelöscht, dann bricht der
Job ab. Ein „Re-run all jobs" läuft danach sauber durch — der Pre-Check findet
keinen Tag mehr vor.

Von Hand nachräumen muss man nur, wenn der Job **zwischen** Tag-Push und
Rollback stirbt (Runner-Abbruch, Cancel, Timeout) — dann blockiert der
Pre-Check den Re-Run wegen „tag already exists":

1. Tag lokal und remote löschen:
   ```
   git tag -d v<ver>
   git push origin :refs/tags/v<ver>
   ```
2. Workflow im PR unter Actions → „Re-run all jobs" erneut starten.

Alternative: `src/version.py` auf die nächste Patch-Version bumpen und einen neuen Release-PR mergen.

## Branch Protection

`master` ist protected: direkte Pushes erfordern Admin-Bypass. Im Normalfall über PR arbeiten. Für Notfall-Fixes am CI kann der Repo-Owner direkt pushen.

Durchgesetzt wird das über das **Ruleset „Protect master"**, nicht über die
klassische Branch Protection — die ist bewusst entfernt, damit es nur **eine**
Stelle gibt. Wer den Schutz prüfen will, schaut also unter Settings → Rules,
nicht unter Settings → Branches; die REST-Route
`branches/master/protection` liefert entsprechend `404 Branch not protected`,
obwohl der Branch geschützt ist. Was tatsächlich greift, zeigt
`gh api repos/Xveyn/Zeiterfassung/rules/branches/master`.

Das Ruleset erzwingt: kein Löschen, kein Force-Push, PR-Pflicht (0 Reviews —
ein Solo-Maintainer kann den eigenen PR nicht approven) und diese Required
Checks:

    changes, test, lint, typecheck, coverage, test-windows, typecheck-js, gitleaks

**`test-macos` steht bewusst nicht darin (Xveyn#678).** Der Job läuft weiter,
bekommt auf GitHub aber oft keinen Runner und wird dann nach rund 15 Minuten
abgebrochen; als Required Check blockierte er Merges ohne Bezug zum Code. Ist er
rot, zuerst nachsehen, ob er überhaupt lief:

    gh api repos/Xveyn/Zeiterfassung/actions/jobs/<id> --jq '.conclusion, (.steps|length)'

`cancelled` mit 0 Schritten heißt „kein Runner“ und hält den Merge nicht auf.
Liefen Schritte, ist es ein echter Fehler und wird vor dem Merge behoben —
GitHub erzwingt das nicht mehr. **Releases bleiben an macOS gebunden:** `publish`
in `release.yml` braucht `build-macos-arm`. Bekommt der keinen Runner, erscheint
nichts; dann später „Re-run failed jobs“, kein Release ohne DMG.

**Das Ruleset liegt außerhalb des Repos und driftet lautlos.**
`tests/test_claude_md_claims.py` prüft die Liste nur gegen
die Jobs in `test.yml` und `gitleaks.yml`, nicht gegen GitHub. Wer die Liste oder das Ruleset
ändert, gleicht beides mit dem `gh api`-Aufruf oben ab.

**Keine `test-matrix (…)`-Contexts in die Liste aufnehmen.** Sie standen dort
bis 2026-08-28 und sind genau die Falle, gegen die der `test`-Sammel-Job
existiert (siehe Tests/CI): ein Matrix-Job meldet seine Contexts nur mit
Suffix, und der Suffix hängt an der Matrix. Wer Python 3.10 herausnimmt oder
3.14 ergänzt, hinterlässt einen Required Check, der nie wieder gemeldet wird —
und blockiert damit **jeden** PR dauerhaft. `test` deckt die ganze Matrix ab
und ist gegen solche Änderungen stabil.

## Plattformspezifische PRs — Pre-Release vorschlagen

Entwickelt wird primär unter Windows; macOS und Linux (inkl. Desktop-Umgebungs-
Spezialfälle wie KDE, siehe margenheld/Zeiterfassung#42) sind vollwertige
Zielplattformen, aber auf der Windows-Dev-Maschine nicht direkt verifizierbar.
**Für macOS steht derzeit gar kein Testgerät zur Verfügung:** ein Pre-Release
belegt dort nur, dass der Build durchläuft, solange ihn niemand mit einem Mac
ausprobiert. Was an macOS ungeprüft ist, steht so im PR (s.
`docs/known-limitations.md`, „macOS: derzeit nicht von Hand geprüft“).
Betrifft ein PR Code, der sich nur auf macOS, Linux oder eine bestimmte Linux-
Desktop-Umgebung auswirkt (z. B. `src/tray/mac.py`, plattformspezifische Zweige
in `theme/chrome.py`/`grid_renderer.py`/`autostart.py`), soll vorgeschlagen werden,
vor dem Merge einen Pre-Release zu triggern, damit die Änderung dort getestet
werden kann — statt das erst beim nächsten regulären, für diese Plattform dann
faktisch ungetesteten Release zu bemerken. Vorbild: das manuelle macOS-Gate in
margenheld/Zeiterfassung#96. Der Pre-Release-Workflow selbst ist seit
margenheld/Zeiterfassung#99 umgesetzt (siehe „Pre-Releases" oben) — das
Triggern ist also ein Handgriff. PR-Plattform-Labels gibt es seit Xveyn#32 (s. u.).

### Plattform-Labels am PR

| Label | Wann |
|-------|------|
| `platform:macos` | Änderung wirkt nur auf macOS (`tray/mac.py`, macOS-Zweige in `autostart.py` …) |
| `platform:linux` | Änderung wirkt auf Linux allgemein (`tray/linux.py`, AppImage, `dpi.py`-Xft-Zweig …) |
| `platform:kde` | **Zusätzlich** zu `platform:linux`, wenn das Verhalten an KDE Plasma hängt (z. B. KWin-Effekte, KWallet, Plasma-Tray; margenheld/Zeiterfassung#42) |
| `platform:gnome` | **Zusätzlich** zu `platform:linux`, wenn es an GNOME hängt (z. B. fehlender StatusNotifierWatcher, GNOME Keyring, Wayland-Skalierung) |
| `platform:windows` | Nur Windows-spezifisch (`dpi.py`-Awareness, Registry-Autostart, Inno-Installer); meist implizit, da Dev-Plattform |

- **`kde`/`gnome` sind Sonderfälle von Linux, kein Ersatz:** sie stehen immer
  *neben* `platform:linux`. Ein weiteres Desktop-Label (Xfce, Cinnamon …) kommt
  erst, wenn es dort einen echten Sonderfall gibt.
- **Gesetzt wird manuell** (PR-Autor oder Maintainer). Eine Pfad-Heuristik
  wäre unscharf — ein generischer `ui.py`-Change kann plattformspezifisch
  wirken, ohne eine Plattform-Datei zu berühren —, deshalb gibt es keine
  automatische Vergabe.
- **Wirkung:** bei `platform:macos`/`linux`/`kde`/`gnome` schlägt Claude vor dem
  Merge einen Pre-Release vor (s. o.). Kein Merge-Block, keine Required
  Checks: das Label ist ein Hinweis, keine Schranke.

## Build

```
python scripts/build.py
```

`scripts/build.py` ist ein Plattform-Dispatcher und ruft PyInstaller je nach `platform.system()` unterschiedlich auf. Auf allen drei Plattformen sind `--collect-all xhtml2pdf --collect-all reportlab --collect-all holidays` zwingend — ohne sie schlagen PDF-Erzeugung bzw. Feiertags-Lookup im gebauten Artefakt stumm fehl.

**Windows und macOS bauen `--onedir`, Linux `--onefile`.** Onefile entpackt bei
jedem Start alle DLLs frisch in einen `_MEIxxxxxx`-Tempordner; dieses
Zeitfenster war die Wurzel einer intermittierenden Fehlerklasse (Bootloader
lädt `python310.dll` transient nicht → margenheld/Zeiterfassung#118; `holidays`
fand `de.mo` transient nicht → margenheld/Zeiterfassung#116; der Skalierungs-
Neustart musste den `_MEIPASS`-Erbgang per `PYINSTALLER_RESET_ENVIRONMENT`
umgehen, siehe `paths.relaunch_env`). Onedir legt Exe + `_internal\` einmalig entpackt ab —
kein Extraktions-Race pro Start. `installer.iss` shippt entsprechend den ganzen
`dist\Zeiterfassung\`-Ordner (nicht nur die Exe); die Exe bleibt
`{app}\Zeiterfassung.exe`, `get_base_path()=dirname(exe)` und alle
Autostart-/Single-Instance-Pfade bleiben damit unverändert. Linux bleibt
onefile, weil die AppImage ohnehin selbst mountet (onefile darin wäre
Doppelpackung) und margenheld/Zeiterfassung#118 Windows-spezifisch ist.

**Der Linux-Build läuft auf `ubuntu-24.04`, nicht auf `ubuntu-latest`** (`release.yml` und
`build.yml`, `tests/test_linux_build_runner.py`). Eine AppImage läuft nur auf Systemen mit
mindestens der glibc des Build-Rechners. Als `ubuntu-latest` auf 26.04 (glibc 2.42) wechselte,
startete die AppImage von 1.29.0 unter Debian 13 und Ubuntu 24.04 nicht mehr (`GLIBC_2.42 not
found`); 1.29.1 baut wieder auf 24.04 (glibc 2.39). Wer das Image anhebt, hebt damit die
Mindest-glibc der Nutzer an: das ist eine Entscheidung über unterstützte Distributionen, kein
Wartungsschritt.

**`appimagetool` und die Runtime sind in `release.yml` mit fester Version und Prüfsumme
eingetragen (#697).** Die Runtime ist der Startteil jeder AppImage; `appimagetool` lädt sie sonst
beim Packen selbst, vom veränderlichen Tag `continuous` und ungeprüft. Der Workflow nennt die
geprüfte Datei in `APPIMAGETOOL_RUNTIME_FILE`, `scripts/build.py` reicht sie als `--runtime-file`
weiter (Version 1.9.1 liest die Variable nicht selbst) und bricht einen Release-Build ohne sie ab.
Nutzer brauchen `fusermount3` (oder `fusermount`), aber kein `libfuse2`; mit AppImageLauncher 2.2.0
startet die App nicht (`docs/known-limitations.md`). Ein Wechsel einer der beiden Versionen gehört unter Linux in einen Pre-Release.

**Wer die AppImage neu startet, startet `$APPIMAGE`, nie `sys.executable`.**
`sys.executable` zeigt in den temporären Mount `/tmp/.mount_…`, den die
AppImage-Runtime aushängt, sobald die startende Instanz endet — ein daraus
gestarteter Prozess verliert seine eigene Programmdatei und stirbt lautlos per
Signal, ohne Spur im Log. Autostart, Self-Update und Skalierungs-Neustart
(`paths.relaunch_command`) halten sich daran; der Skalierungs-Neustart tat es
bis zum Linux-Test von `1.23.1-pre.2` nicht.

## Cross-Platform Builds

`scripts/build.py` ist plattformabhängig:

| Plattform | Voraussetzung | Ausgabe |
|-----------|---------------|---------|
| Windows | Inno Setup 6 (`ISCC` auf dem `PATH`, unter `%ProgramFiles%`/`%ProgramFiles(x86)%` oder `%LOCALAPPDATA%\Programs\Inno Setup 6\`) | `dist/Zeiterfassung_Setup.exe` |
| macOS | `brew install create-dmg` | `dist/Zeiterfassung-<ver>-arm64.dmg` (CI baut nur Apple Silicon; Intel-Runner `macos-13` hat de-facto unbrauchbare Queue-Zeiten) |
| Linux | `apt install fuse3` + [`appimagetool`](https://github.com/AppImage/appimagetool) auf `$PATH` | `dist/Zeiterfassung-<ver>-<arch>.AppImage` |

**Der Windows-Installer kennt Kanal und Commit seines Builds.** `build.py`
reicht neben `/DAppVer` (reine `VERSION`) `/DAppLabel` und `/DAppBuild` an Inno
durch: `AppVersion` ist das Label des Fenstertitels (`src.version.build_label`,
also `1.24.0-pre.2` bzw. `1.24.0-dev (abc1234)`) und erscheint im
Setup-Assistenten und unter „Apps & Features"; die Produktversion in den
Datei-Eigenschaften der Setup.exe trägt zusätzlich den Commit. Ohne die
Defines (ISCC von Hand) gelten Defaults in `installer.iss`. Der Dateiname
`Zeiterfassung_Setup.exe` bleibt fest — `self_update` sucht danach.

Fehlt das Pack-Tool lokal, überspringt `scripts/build.py` den Pack-Schritt mit Warnung — der PyInstaller-Build läuft trotzdem durch. Das ist für Local-Dev gewollt.

## Manueller CI-Build ohne Release (`build.yml`)

Für einen reinen Test-Build eines Branches — **ohne** Tag, Release oder
Auto-Update-Effekt — gibt es den Workflow **Build** (`.github/workflows/build.yml`):
Actions → **Build** → „Run workflow". Er baut in **CI-identischer Umgebung**
(Python 3.12 + gepinnte `requirements.txt`), sodass man einen Stand verifizieren
kann, ohne eine lokale venv zu pflegen, die zur CI divergiert (Vorbild für das
Divergenz-Problem: der lokale Frozen-Build scheiterte auf Python 3.13/3.14 an
fehlenden gebündelten Datendateien — die CI auf 3.12 spiegelt die echte
Release-Umgebung).

- **Inputs:** `windows`/`macos`/`linux` als Häkchen (mindestens eins, maximal
  alle; Default nur Windows) + optionaler `ref` (Branch/Tag/SHA; leer = der
  Branch, aus dem der Lauf startet) + `installer` (s.u.).
- **`installer`-Häkchen (nur Windows):** installiert Inno Setup im Job, sodass
  derselbe `build.py`-Aufruf zusätzlich `Zeiterfassung_Setup.exe` erzeugt und
  als eigenes Artefakt (`zeiterfassung-windows-setup`) hochlädt. Gedacht für
  Änderungen an `installer.iss` — die lassen sich sonst nirgends prüfen: lokal
  fehlt Inno meist, und ein Release nur zum Testen des Uninstallers wäre grob
  unverhältnismäßig. Das Setup liegt bewusst in einem **eigenen** Artefakt, damit
  die App auch dann herunterladbar bleibt, wenn der Pack-Schritt scheitert; sein
  `if-no-files-found: error` ist Absicht — wurde das Häkchen gesetzt und fehlt die
  Datei, hat `build.py` den Schritt still übersprungen, und das soll auffallen.
  macOS/Linux bleiben ohne Pack-Schritt (`create-dmg`/`appimagetool` sind nicht
  installiert); wer DMG oder AppImage testen will, nimmt den Pre-Release.
- **Ausgabe sonst = reine App** (kein Installer): `scripts/build.py` läuft ohne
  create-dmg / appimagetool, überspringt also den Pack-Schritt und lädt die
  nackte PyInstaller-Ausgabe als **Workflow-Artefakt** hoch — Windows den
  `dist\Zeiterfassung\`-Ordner (onedir: Exe + `_internal\`, von `upload-artifact`
  gezippt), macOS `Zeiterfassung.app` und Linux-Binary als `.tar.gz`
  (tar bewahrt Symlinks/Exec-Bits, die ein Zip zerstören würde). `retention-days: 14`.
- **Kanal-Stempel:** kein `ZEIT_RELEASE`/`ZEIT_PRERELEASE` → `scripts/build.py` stempelt
  `CHANNEL=dev` + Commit-SHA; der In-App-Titel zeigt damit den exakt gebauten Commit.
- **Abgrenzung zum (Pre-)Release:** `build.yml` erzeugt **keinen** Tag und
  **kein** GitHub-Release. Wer testbare, installierbare Artefakte (Setup.exe/DMG/
  AppImage) oder einen plattformübergreifenden Vorab-Stand für andere Nutzer will,
  nimmt weiter den **Pre-Release** aus `release.yml` (s. „Release-Prozess").

**Default-Branch-Eigenheit:** `workflow_dispatch` ist erst dispatchbar, wenn
`build.yml` auf dem **Default-Branch** (`master`) liegt — vorher liefert
`gh workflow run build.yml …` ein `HTTP 404: workflow not found on the default
branch`, und der „Run workflow"-Knopf fehlt. Solange der Workflow nur auf einem
Feature-Branch existiert, lässt er sich ausschließlich aus diesem Branch heraus
starten (in der Actions-UI den Branch im „Run workflow"-Dropdown wählen). Der
`ref`-Input entfaltet seinen Nutzen — einen *beliebigen* Branch bauen, der
`build.yml` selbst nicht trägt — daher erst nach dem Merge nach `master`.

## Abhängigkeiten & Pinning

Die **direkten** Abhängigkeiten in `requirements.txt` sind exakt (`==`) auf
known-good Versionen gepinnt — für reproduzierbare Release-Builds (Audit M17).
Jede gepinnte Version muss **Python 3.12** unterstützen (CI- und Release-Python;
per PyPI `requires_python` prüfen, bei C-Erweiterungen zusätzlich, ob es
cp312-Wheels für Windows, macOS arm64 und Linux x86_64 gibt). Beim Bump also die
neue Version gegen 3.12 gegenchecken, nicht blind auf „latest" gehen. Bis 1.23.2
war es 3.10 — mit dessen Lebensende (Oktober 2026) umgestellt (Xveyn#141).

**Transitive** Deps (u. a. `reportlab` via `xhtml2pdf`) sind bewusst **nicht**
gepinnt — kein Lockfile, keine Hashes. Wer eine direkte Dep hinzufügt, pinnt sie
`==` und ergänzt sie in der Abhängigkeiten-Tabelle in
[`CONTRIBUTING.md`](CONTRIBUTING.md) (bis 1.23.0 stand sie in der README — die
ist seither auf den Nutzer zugeschnitten, alles Entwicklerische liegt in
`CONTRIBUTING.md`).

Bewusste Ausnahme von dieser Regel: `jaraco.functools`/`jaraco.context`/
`importlib_metadata` (Transitive von `keyring`) sind einzeln gepinnt — sie
folgen der Python-Unterstützung als Erste (heute schon ≥3.10). Mit 3.12 als
CI-/Release-Python ist zwar Puffer da, das Risiko aber dasselbe: zöge jaraco auf
≥3.13, bräche der Build still über eine Dep, die niemand angefasst hat.
Begründung im Kommentar über den drei Zeilen in `requirements.txt`. Kein
Freibrief, weitere Transitive zu pinnen — nur diese drei tragen dasselbe Risiko.

`release.yml` installiert `-r requirements.txt` plus das reine Build-Tooling
`pip-licenses==5.5.5` (erzeugt `THIRD-PARTY-NOTICES.txt`). PyInstaller kommt
gepinnt aus `requirements.txt` — **nicht** zusätzlich auf die Install-Zeile
setzen (sonst floatet es wieder).

**Änderungen an der Dependency-Auflösung des Release-Builds** (Pins, Install-
Zeilen) sind auf der Windows-Dev-Maschine nur für Windows verifizierbar → vor
dem nächsten echten Release einen **Pre-Release** über alle drei Plattformen
bauen (siehe „Plattformspezifische PRs — Pre-Release vorschlagen").

### Dependabot: Actions ja, pip nein

`.github/dependabot.yml` führt **ausschließlich** `github-actions`. Der Grund
ist die 3.12-Regel oben: Version-Updates gehen per Definition auf „latest",
also genau auf den Bump, den die Regel verbietet. Ein PR, der eine Dep auf eine
3.13-only-Version hebt, bräche den Release-Build still — dieselbe Fehlerklasse,
vor der der `jaraco`-Kommentar in `requirements.txt` warnt. **Dep-Bumps bleiben
Handarbeit mit 3.12-Gegencheck.** Actions dagegen haben keinen Python-Bezug,
laufen aber mit dem Repo-Token und sind damit die höchste Supply-Chain-Fläche
im Repo.

Davon getrennt sind die **Dependabot security updates** (Repo-Einstellung, nicht
diese Datei) bewusst **an**, auch für pip: bei einer echten CVE schlägt
Sicherheit die Pin-Stabilität. Solche PRs brauchen den 3.12-Gegencheck von Hand.

Damit Dependabot dabei überhaupt die richtige Zielversion kennt, liegt
**`.python-version` mit `3.12`** im Root. Ohne die Datei deklariert das Repo
seine Python-Version nirgends (kein `[project] requires-python`, kein
`setup.py`) — Dependabot nähme sein eigenes Default-Python an und schlüge
Versionen vor, die 3.12 längst fallengelassen haben. Zwei Nebenwirkungen, beide
gewollt: `uv` benutzt im Repo dann ebenfalls 3.12 statt der System-Python
(spiegelt die Release-Umgebung, s. „Manueller CI-Build ohne Release"), und
`actions/setup-python` bleibt unberührt, weil **alle** 16 Aufrufe in den
Workflows ihr `python-version` explizit setzen. Wer das ändert, zieht die Datei
mit. Die Zahl hält `tests/test_claude_md_claims.py` fest — sie war schon einmal
stehengeblieben, während neue Workflows dazukamen.

## Installation & Daten

Installierte App und Benutzerdaten liegen je nach Plattform:

| Plattform | Installation | Benutzerdaten (Entries, Settings, `token.json`, `credentials.json`, `smtp.json`) |
|-----------|--------------|-----------------------------------------------------------------------------------|
| Windows | `%LOCALAPPDATA%\Programs\Zeiterfassung\` | Gleiches Verzeichnis wie die Exe |
| macOS | `/Applications/Zeiterfassung.app` | `~/Library/Application Support/Zeiterfassung/` |
| Linux | Beliebige AppImage-Datei | `$XDG_DATA_HOME/Zeiterfassung/` (Fallback `~/.local/share/Zeiterfassung/`) |

`src/paths.py::get_base_path` dispatched über `platform.system()` und unterscheidet zwischen Frozen- und Repo-Modus.

Mit verfügbarem Schlüsselbund (#101) enthalten `token.json` und `webhooks.json`
keinen Refresh-Token bzw. keine Webhook-Secrets mehr im Klartext — beide liegen
dann im OS-Schlüsselbund statt im Datenverzeichnis.

## Update-Weg

Aus dem Download-Knopf (Updates-Tab, Banner, Tray-Toast) wird auf **Windows
und Linux** ein „Update installieren": die App lädt das passende Release-Asset
selbst (`src/self_update.py`), prüft es gegen das `SHA256SUMS`-Asset des
Releases und installiert. **macOS bleibt** beim reinen Browser-Download — der
Knopf öffnet weiterhin nur die Release-URL. Begründung und der Grund, das
später nachzuziehen: `docs/known-limitations.md`, Abschnitt „macOS: kein
Selbst-Update".

- **Windows:** Ein Helfer-Skript (nicht der Installer selbst) übernimmt den
  Ablauf. Es wartet auf das Verschwinden der laufenden App-PID und ruft dann
  `Zeiterfassung_Setup.exe /SILENT /NORESTART`. Ob die App danach wieder
  startet, entscheidet der Parameter `restart` (s.u.).
  Der Helfer-Prozess läuft mit `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`
  (`apply_windows` in `src/self_update.py`) — entkoppelt, damit er das Ende
  der App überlebt, ohne eigenes Konsolenfenster. **Bewusst ohne**
  `DETACHED_PROCESS`, s.u.
- **Linux:** Die laufende AppImage wird im laufenden Betrieb ersetzt
  (`os.replace` auf `$APPIMAGE`, alte Datei als `.old` für den Rollback) und
  die App startet per `os.execv` neu — derselbe Mechanismus wie
  AppImageUpdate.
- **macOS:** kein Selbst-Update, s.o.

**Neu gestartet wird nur der Sofort-Weg.** Klickt der Nutzer „Update
installieren", will er danach weiterarbeiten — Windows startet die Exe über
den Helfer neu (`apply_windows(..., restart=True)`), Linux `exec`t sich
selbst. Wird ein still vorbereitetes Update dagegen **beim Beenden**
angewendet (`UpdateCoordinator._apply_pending_update`), bleibt die App zu:
`restart=False`, und Linux ersetzt nur die Datei ohne `os.execv`. Wer die App
beendet, will sie beendet haben; sie eine Minute später unaufgefordert wieder
auf dem Bildschirm zu haben, wäre das Gegenteil der Zusage „nie mitten in der
Arbeit".

**Jeder Download-Lauf bekommt einen eigenen Zielnamen**
(`self_update.download_dest`). Es gibt zwei Wege, die laden — den Ein-Klick-Weg
im Updates-Tab und den stillen Automatik-Pfad (`src/auto_update.py`) —, und
mit einem festen Namen könnten sie in dieselbe Datei schreiben, während der
Sofort-Weg den Prozess unmittelbar nach seiner Hash-Prüfung beendet. Eine
weitere Prüfung schlösse dieses Fenster nicht (sie läge wieder davor); ein
eigener Name lässt es nicht entstehen. Der Preis: jeder Fehlerpfad räumt seine
Datei selbst weg — es gibt keinen festen Namen mehr, den ein späterer Lauf
überschriebe.

**Und es lädt immer nur einer.** Den stillen Download lösen zwei Stellen
aus: der Update-Check der App beim Start und der Check des Updates-Tabs. Bis
R9 (Xveyn#123) entschied jede selbst, mit eigenem Laufguard — ein Klick
auf den Banner während des Start-Downloads öffnete den Tab, und der lud
dieselben ~65 MB ein zweites Mal. Seither liegt die Policy **einmal** in
`auto_update.AutoUpdater`, das der `UpdateCoordinator` besitzt und die App
an den Tab durchreicht, mit **einem** Guard für jeden Update-Download:
ein zweiter stiller Auslöser hängt sich an den laufenden an (Fortschritt
und Ausgang), und „Update installieren" startet währenddessen keinen
Download daneben. Wer einen dritten Auslöser baut, ruft `maybe_start`
— keinen eigenen Ablauf.

**`installer.iss` bleibt bei alldem unangetastet.** Zwei Gründe, beide zwingen
zum Helfer-Skript statt zu einem Umbau des Installers:
`AppMutex=ZeiterfassungAppMutex` lässt Inno eine laufende Instanz erkennen und
bricht den Silent-Lauf ab bzw. zeigt einen Retry-Dialog, solange die App noch
läuft — der Helfer wartet deshalb erst das Prozessende ab, statt gegen dieses
Race anzutreten. Und der `[Run]`-Eintrag trägt `skipifsilent`: der Installer
startet die App nach einer stillen Installation nicht selbst, das übernimmt
ebenfalls der Helfer. Dazu kommt ein praktischer Grund: `installer.iss` ist
die am schwersten lokal zu prüfende Datei im Repo (Inno fehlt auf der
Windows-Dev-Maschine, testbar nur über den Workflow **Build** mit gesetztem
`installer`-Häkchen) — ein Umbau dort wäre entsprechend riskant zu verifizieren.

**Wichtig für das Helfer-Skript: `DETACHED_PROCESS` (0x8) bewusst NICHT
setzen.** Das Flag entzieht dem Prozess seine Konsole — ohne Konsole liefert
`tasklist /FI "PID eq …"` keine Ausgabe mehr, die Warteschleife auf das
Prozessende (`:wait` im Helfer-Skript) läuft dadurch blind über das Ende der
App hinweg und springt sofort zu `:install`, während der `AppMutex` noch
gehalten wird — der Installer startet dann gegen die noch laufende App. Das
war der teuerste Fehler bei der Umsetzung dieses Features — über mehrere
Runden hinweg gefunden und behoben; das Flag nicht „zur Sicherheit" wieder
einbauen. Verwendet werden stattdessen
`CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW` (s.o.) — die entkoppeln den
Helfer ebenso, ohne ihm die Konsole zu nehmen.

**Was die Hash-Prüfung leistet — und was nicht.** `SHA256SUMS` schützt gegen
abgebrochene und verfälschte Übertragung: eine unvollständige oder
beschädigte Datei wird erkannt und gelöscht, bevor sie installiert wird. Sie
schützt **nicht** gegen ein kompromittiertes Release — die Summen-Datei ist
selbst unsigniert und liegt neben genau den Assets, die sie beschreibt; wer
die Assets ersetzen kann, ersetzt die Summen gleich mit. Der Vertrauensanker
bleibt TLS zu GitHub, derselbe wie beim bisherigen Browser-Download. Die
Updates dieser App sind an keiner Stelle **signiert** — das darf so in Code
und Doku nirgends anders klingen.

**`auto_update_enabled` ist gerätelokal** (nicht in `SYNCED_SETTING_KEYS`):
ein Wert, den sich ein Mac und ein Windows-Rechner über den Sync teilen,
wäre auf dem Mac systematisch falsch — er kann den Schalter gar nicht
einlösen, weil er nicht selbst updaten kann. Ist die Automatik an,
installiert die App ein verifiziertes Update **nicht sofort**, sondern
merkt es sich vor (`pending_update_path`/`pending_update_sha256`/
`pending_update_release_id`, ebenfalls gerätelokal — ein Pfad im `%TEMP%`
eines anderen Rechners wäre dort sinnlos) und wendet es erst beim nächsten
regulären Beenden an — nie mitten in der Arbeit. Installiert wird dabei nur,
wenn die Automatik noch an ist und die vorgemerkte Kennung neuer ist als die
installierte Version; sonst wird die Datei verworfen.

**Die vorgemerkte Datei trägt ihre Release-Kennung** (Xveyn#176):
`AutoUpdater.maybe_start` meldet „bereit" nur, wenn `pending_update_release_id`
zum gerade gefundenen Release passt. Sonst — neueres Release erschienen, oder
Kennung fehlt, weil vor dem Fix vorgemerkt — lädt es das aktuelle; die alte
Datei bleibt bis zum erfolgreichen Ersatz vorgemerkt (scheitert der Download,
bleibt ein gültiges Update) und wird dann weggeräumt. Ohne die Kennung zeigte
der Banner „1.24.0 bereit", während beim Beenden die Datei von 1.23.5 lief.

## UI-Fehler sichtbar machen

`--noconsole` unterdrückt stderr. Fehler aus dem Sendepfad (Gmail, PDF-Erzeugung) **müssen** per `messagebox.showerror` mit `traceback.format_exc()` angezeigt werden — sonst klickt der Nutzer auf „Senden", nichts passiert, und es gibt keine Spur.

### Bekannt-themed / unerwartet-nativ (bewusste Zweiteilung, Audit N14)

Für Fehlerdialoge gilt eine bewusste Aufteilung:

- **Bekannte, erwartete Fehler** (Validierung, „Keine Einträge", „Ungültiger
  Zeitraum", ein gehandhabter Speicher-`OSError`) → die **themed** Drop-ins
  aus `theme/messagebox.py` (`themed_showerror`/`themed_showinfo`/…). Kurze, kuratierte
  Meldung, konsistentes Dark-Theme.
- **Unerwartete Fehler** (die generischen `except`-Zweige, die
  `traceback.format_exc()` bzw. ein `result["tb"]` mitzeigen) →
  **rohes `tkinter.messagebox.showerror`**. Bewusst nativ und nicht themed:
  ein themed Dialog baut selbst Tk-Toplevels/Widgets auf und könnte im bereits
  gestörten Zustand seinerseits scheitern und damit genau die Fehlermeldung
  verschlucken, die er zeigen soll. Der native Dialog ist die robuste
  Fallback-Schicht (siehe auch die `messagebox.showerror`-Pflicht oben).

Neue Fehlerpfade dieser Konvention folgen: kuratierte Meldung → themed;
Traceback-/Catch-all-Ausgabe → nativ.

### Ein Catch-all loggt, meldet oder trägt eine Begründung (Xveyn#73)

`src/` hält rund 185 Handler auf `except Exception` / `except BaseException`.
Die **Dichte ist unkritisch und gewollt**: sie sitzen im Bootstrap, an
Threading-Rändern und an Best-Effort-Plattformaufrufen — genau dort, wo ein
Catch-all hingehört. Eine Bestandsaufnahme über alle Handler ergab, dass 96 %
eine Spur hinterlassen oder den Fehler als Wert weiterreichen. Wer die Zahl
beim nächsten Review wiedersieht: sie ist gemessen, nicht übersehen.

Was auffallen muss, ist nicht die Zahl, sondern ein Handler, der **schweigt,
ohne zu sagen warum** — `--noconsole` unterdrückt stderr, ein stummes `pass`
ist damit endgültig. Also:

- **Jeder Catch-all loggt, meldet oder trägt eine Begründung im Handler
  selbst.** Eine Erklärung zwölf Zeilen weiter oben im Docstring zählt nicht:
  der Leser steht an der Fundstelle.
- **Nicht das `except` verengen, sondern das `try`.** Die Breite, auf die es
  ankommt, ist die des `try`-Blocks. Ein Catch-all um drei Zeilen ist eine
  präzise Aussage („dieser eine Aufruf darf scheitern"); einer um 40 Zeilen
  gemischte Logik ist eine Wette darauf, dass niemand später eine fünfte
  Zeile hineinschiebt.
- **`except BaseException` nur zum Aufräumen-und-Weiterwerfen** (die
  `os.replace`-Pfade in `secure_file`/`json_store`/`sync_journal` und den
  Stores, ein halb geöffnetes Socket in `api_server`/`smtp`, das Zurückrollen von Speicherzustand in
  `api_service`/`mobile_keys`, das halb gebaute Fenster in `main._start`) oder zur
  Weitergabe über eine Thread-Grenze (`keyring_store`). Sonst schluckte es
  auch Strg+C.
- **Best-Effort heißt nicht spurlos.** Schlägt Win32-Fensterchrome fehl, sieht
  der Dialog nur nativ aus — das rechtfertigt kein `pass`, sondern ein
  `log.debug(..., exc_info=True)`. Beide Aufrufer prüfen vorher
  `platform.system() != "Windows"`, ein Fehler dort ist also ein echter
  Windows-Fehler und keine Plattform-Unverträglichkeit.

Durchgesetzt wird das von **`tests/test_catch_all_handlers.py`**, nicht vom
Linter: `ruff`s `BLE001` meckerte jeden Catch-all an, also auch die rund 175
korrekten — reines Rauschen mit anschließender `noqa`-Flut. Der Test prüft
stattdessen genau die vier Punkte oben. Muster wie
`tests/test_type_annotations.py`.

## Kommentare und Docstrings: das Warum, nicht die Geschichte

Ein Kommentar oder Docstring sagt, **was heute gilt und warum**. Wie der Code
dorthin kam, steht in Commit, PR und Spec — nicht im Code. Ein Text, der
Historie erzählt, veraltet beim nächsten Refactoring lautlos und kostet bei
jedem Lesen Zeit (Sammelissue Xveyn#414).

**Behalten:**

- das **Warum**, das der Code nicht zeigt: Plattform-Fallen, Races,
  Invarianten, Sicherheitsbegründungen, bewusst akzeptierte Trade-offs;
- den **Vertrag** einer öffentlichen Funktion: was sie liefert, wann sie
  wirft, in welchem Thread sie läuft, welches Lock sie nimmt.

**Nicht schreiben:**

- Historie („bis R1 lag das in `main.py`", „vorher", „früher") und Prozess
  („Task 8", „Stufe 2"). Der Anker bleibt als ein kurzes `(Xveyn#NNN)` an der
  Stelle, ohne die Erzählung dazu.
- Verweise auf Testdateien („getestet in `tests/…`"). Der Test findet sich über
  den Namen; im Docstring veraltet der Verweis beim ersten Umbenennen.
- Was der Code selbst ausdrückt, und Randfälle, die ein Test festhält.
- Inhaltsverzeichnisse im Modul-Docstring (Nachbarmodule, Testdateien). Die
  Modul-Liste steht unter „Struktur".

**Länge.** Ein Docstring ist in der Regel nicht länger als acht Zeilen. Ist er
länger als sein Rumpf, ist das der Anlass nachzusehen, ob er Historie oder eine
Doppelung trägt — kein Verbot, wenn dort ein echter Vertrag oder Trade-off
steht. Eine Quote gibt es bewusst nicht: sie ließe sich erfüllen, indem man
gute Kommentare löscht.

**Eine Begründung, eine Stelle.** Steht sie schon in dieser Datei oder in
`src/CLAUDE.md`, verweist der Docstring darauf, statt sie zu wiederholen — und
umgekehrt. Wertvolles, aber Langes gehört nach `docs/known-limitations.md`
oder in eine Spec unter `docs/superpowers/specs/`, nicht in einen Docstring.

**Nicht kürzen:**

- die Begründung in einem Catch-all-Handler (s. oben, der Test verlangt sie),
- `# noqa`, `# type:`, `# pyright:` und Encoding-Kopfzeilen,
- Docstrings, die zur Laufzeit gelesen werden (`__doc__`, etwa als
  `--help`-Text eines Skripts): ihre Kürzung ändert die Ausgabe,
- Docstrings, auf die diese Datei oder `src/CLAUDE.md` ausdrücklich zeigen
  (Beispiel: die Begründung des Push-Fensters in `drive.py::upload`). Vor dem
  Kürzen in beiden Dateien nach dem Funktionsnamen suchen.

Eine reine Text-Änderung lässt sich mechanisch belegen: der AST ohne
Docstrings ist vor und nach dem PR identisch (`__doc__`-Nutzer erkennt das
nicht, s. o.). PRs, die Kommentare straffen,
ändern **nur** Text — kein Umbenennen, kein Umsortieren, keine Logik.

## UTF-8 im Mail-Pipeline

Damit Umlaute/ß nicht als Mojibake ankommen, gelten drei Pflichten:
- HTML-Body: `<meta charset="utf-8">` im `<head>`
- `MIMEText(html, "html", _charset="utf-8")`
- Betreff: `Header(subject, "utf-8")`

Die letzten beiden liegen seit dem SMTP-Feature gebündelt in
`src/mime_message.py::build_message` — **einmal**, für **beide** Mailwege
(Gmail-API und SMTP bauen ihre Nachricht beide darüber). Die erste Pflicht
(`<meta charset="utf-8">`) liegt weiterhin bei den HTML-Erzeugern selbst
(`report.py`, `share_message.py`) und ist damit **nicht** an derselben Stelle
gebündelt wie die anderen beiden — ein künftiger Mail-Kanal, der sein HTML
selbst baut, kann diese dritte Pflicht also weiterhin still verletzen, ohne
dass `mime_message.py` das verhindert.

Diese drei Pflichten gelten nur für den Mail-Kanal (jetzt Gmail **und**
SMTP) — Webhooks transportieren das Berichts-JSON/PDF direkt, ohne
HTML-Body. Alle Kanäle laufen über denselben Dispatcher:
`src/dialogs/send_task.py::perform_send` feuert Gmail, beliebig viele
SMTP-Konten und beliebig viele Webhooks unabhängig voneinander und liefert
je Kanal ein Result-Dict zurück, statt zu werfen (siehe `src/CLAUDE.md`,
Abschnitt „Threading-Modell").

## Datumsformat: intern ISO, in der UI deutsch

Gespeichert und intern verarbeitet wird **immer ISO** (`YYYY-MM-DD`,
Timestamps `…THH:MM…`): Storage-Keys, Filter, Sync-Doc, gcal-Payloads,
Update-Throttle. Nicht anfassen — daran hängen Vergleiche und Persistenz.

In der **UI** wird **immer deutsch** angezeigt: Datum `TT.MM.JJJJ`,
Zeitstempel `TT.MM.JJJJ HH:MM`. Dafür gibt es die zentralen Helfer
`src/time_utils.py::format_iso_date` / `format_iso_datetime` (reine
Anzeige-Formatierung, ISO bleibt die Quelle). Neue datumsanzeigende
UI-Stellen über diese Helfer formatieren, nicht roh `isoformat()`/`str()`
ausgeben.

**Drei Arten von Werten, und nur eine wird umgerechnet** (#534):

- **Kalendertag** (`YYYY-MM-DD`, ohne Zone): der Tag, an dem gearbeitet wurde
  (Storage-Keys, Urlaub, Reservierungen, Werkstudenten-Zeitraum). Wird **nie**
  umgerechnet.
- **Uhrzeit** (`HH:MM`): Wanduhr der Slots, ebenfalls nie umgerechnet.
- **Zeitpunkt** (UTC, `YYYY-MM-DDTHH:MM:SSZ` aus `utc_now_iso`): `modified_at`,
  `last_pull_at`, `last_seen`, `expires_at`, `exported_at` … Die Helfer zeigen ihn
  in **Ortszeit** (Datum und Uhrzeit), `local_date_of_iso` liefert sein lokales
  Datum zum Vergleichen mit „heute“. Ein Zeitpunkt ohne Zone gilt als UTC (nur
  Fremddaten tragen keine). Gespeichert und verglichen (LWW) wird weiter der
  UTC-String; umgerechnet wird nur zur Anzeige.

Die Zone liefert `time_utils.local_zone()` (`None` = System); `tests/conftest.py`
setzt sie für jeden Test auf UTC (Muster `_release_channel`), wer umrechnet,
setzt sie im Test selbst. Die PWA hält dieselbe Regel (`view-model.js`:
`localTime`, `localDateDe`, Zeitpunkt ohne Zone = UTC).

## Stunden: intern dezimal, angezeigt in Minuten — Summen NUR über Minuten

`calculate_hours` liefert **Dezimalstunden** und rundet dabei **pro Slot** auf
2 Nachkommastellen. Das ist gröber als eine Minute (0,01 h = 0,6 min) — solche
Werte sind als Zwischenergebnis brauchbar, als Grundlage einer *angezeigten
Summe* aber nicht.

Angezeigt wird **immer** über die Minuten-Auflösung: `hours_to_minutes` ist die
einzige Stelle, an der Dezimalstunden auf Minuten gerundet werden;
`format_minutes_hm` (`7 h 30 min`) und `format_hours_colon` (`7:30`) bauen
darauf auf.

**Die Regel:** Wer mehrere angezeigte Werte aufsummiert, summiert deren
**Minuten** — niemals die Dezimalstunden, um erst am Ende zu runden. Sonst
rundet man an zwei Stellen unabhängig voneinander, und die Summe weicht von
dem ab, was der Nutzer in den Einzelposten sieht (bei einem typischen Monat in
~83 % der Fälle um mindestens eine Minute; genau dieser Bug steckte im Footer,
s. `GridRenderer._display_minutes`). Geldbeträge aus derselben Minuten-Summe
ableiten, nicht aus den Dezimalstunden — sonst widersprechen sich Stunden- und
Euro-Anzeige.

`src/report.py` hält sich seit der Urlaubs-Erweiterung durchgehend daran:
`_week_block`, `_build_table`, `total_hours` und `_build_category_summary`
führen ihre Summen als ganze Minuten und wandeln erst über `_minutes_as_hours`
zur Anzeige um — vorher summierte `_build_table` Dezimalstunden. Erst dadurch
addieren sich Arbeitszeit, Urlaub und „Zu vergüten gesamt" auf derselben
Berichtsseite exakt (s. „Urlaub: Periode als Einheit, Stunden pro Tag" unten).

Ebenso `src/weekly_limit.py` seit Xveyn#171: `week_ist_minutes` summiert
Minuten und vergleicht sie mit dem auf Minuten gerundeten Limit, die Warnung
zeigt `format_minutes_hm`. Vorher summierte es Dezimalstunden — drei Slots
über exakt 6:00 h ergaben 6,01 und bei einem Limit von 6 h eine falsche
Warnung.
Dasselbe galt für `src/pause_requirement.py` (Xveyn#172): exakt 6:00 h
Netto-Arbeitszeit lösten dort eine Pflichtpause aus, die §4 ArbZG erst
**über** 6 h vorsieht. `required_pause_minutes` nimmt seither Minuten, die
Schwellen liegen exakt auf 360/540.

## Kalender-Interaktion: Linksklick speichert, Rechtsklick löscht

Im Kalender gilt ein striktes Modell: **Linksklick** öffnet den Tages-Dialog
zum Anlegen/Bearbeiten (Ist-Zeit *und* Reservierung), **Rechtsklick** löscht.
Rechtsklick löscht nie ohne Bestätigung; liegt an einem Tag mehr als eine
löschbare Einheit (Ist-Slots, Reservierungs-Slots, ein Urlaub, ein Krankheitsblock), fragt ein
Checkbox-Dialog (`themed_ask_delete_choice`), was gelöscht wird. Gebunden an `<Button-3>` auf allen Zelltypen
(`src/ui.py::_delete_day`, für Eintrags-, Leer- und Feiertagszellen).
Hat der Tag einen ungelösten Sync-Konflikt, öffnen Links- wie Rechtsklick stattdessen den
Konfliktdialog (`App._open_conflict_dialog`).

Der Tages-Dialog (`src/dialogs/entry_dialog.py`) ist deshalb bewusst **rein
zum Speichern** — er hat **keine** Lösch-Buttons.

Das gilt auch für die Multi-Slot-Zeilen: das per-Zeile-**×** erscheint **nur an
neu hinzugefügten, noch nicht gespeicherten** Slots (über „+ Slot"). Bereits
gespeicherte Ist-/Reservierungs-Slots tragen **kein ×** — sie lassen sich im
Dialog editieren/überschreiben, aber **nicht löschen**. Löschen gespeicherter
Slots läuft ausschließlich über den Rechtsklick im Kalender (mit Slot-Auswahl).
Gesteuert über den `removable`-Parameter von `SlotRowList.add`
(`src/dialogs/slot_rows.py` — beide Blöcke teilen sich seit R5 dieselbe
Zeilenklasse). Derselbe Parameter entscheidet auch, ob eine Kategorie-Auswahl
die hinterlegten Standardzeiten in die Zeile zieht: bei gespeicherten Slots
sind die Zeiten bewusst gesetzt und bleiben unangetastet.

**Krankheit** ist eine weitere löschbare Einheit: gelöscht wird immer der ganze Block
(Schlüssel `sick:<Anfang>`, auch von einem 0-Minuten-Tag aus). Ein Linksklick auf einen
Krankheitstag mit Stunden öffnet den Krankheits-Dialog seines Blocks, ein 0-Minuten-Tag
den normalen Tages-Dialog.

**Plattform-Ausnahme macOS:** Tkinters Maustasten-Nummerierung macht den
Rechtsklick (`<Button-3>`) auf macOS unzuverlässig (Sekundärklick ist je nach
Tk-Version `<Button-2>` bzw. Control-Klick). Damit Löschen auf dem Mac
erreichbar bleibt, zeigt die Tageszelle **dort** ein kleines ✕ oben links,
sobald der Tag löschbare Einheiten hat (Ist-Zeit, aktive Reservierung, Urlaub oder Krankheit).
Der ✕-Button löst denselben Lösch-Pfad wie der Rechtsklick aus
(`App._delete_day` inkl. Bestätigung/Slot-Auswahl). Gesteuert über
`_should_show_delete_button` (`theme/geometry.py`) + `GridRenderer._add_delete_button` (`grid_renderer.py`).
Der Tages-Dialog hat auf **allen** Plattformen keine Lösch-Buttons. Auf
Windows/Linux ist Löschen ausschließlich der Rechtsklick.

Neue Lösch-/Rechtsklick-Stellen müssen dieses Modell einhalten (kein zweiter
Lösch-Pfad im Linksklick-Dialog auf Win/Linux). Zwei bewusste Ausnahmen, beide nur
mit dem ausdrücklichen „Speichern“ des Krankheits-Dialogs (Linksklick auf einen
Krankheitstag): er löscht auf Wunsch (Häkchen, vorbelegt an) die Reservierungen der
Tage, die er neu krank meldet (an schon kranken Tagen nie), und macht Tage, die beim
Bearbeiten aus dem Block fallen, zu Tombstones.

## Urlaub: Periode als Einheit, Stunden pro Tag

Urlaub ist ein Zeitraum A–B, kein Tag. Gespeichert wird er trotzdem
tagesgenau: die **Periode** trägt die Identität (Name, Kalender-Event,
Löschen als Einheit), die **Tagesminuten** liegen in ihr. Daraus folgen fünf
Regeln:

- **Urlaub gewinnt im Kalender** — er färbt die Zelle auch über Feiertag und
  Wochenende hinweg, damit der Zeitraum ein durchgehender Block bleibt. Der
  Feiertagsname geht nicht verloren, er wandert in den kombinierten Tooltip.
  **Krankheit gewinnt über Urlaub:** an einem Krankheitstag zeigt die Zelle die
  Krankheitsfarbe, der Urlaub steht im Tooltip. Einen neuen Urlaub über
  Krankheitstage mit Minuten > 0 legt der Urlaubs-Dialog nicht an
  (`vacation_dialog.sick_blocked_message`); beim Bearbeiten sperren nur die Tage, die
  der Urlaub neu abdeckt — Krankheit im Urlaub bleibt erlaubt und zählt als Krankheit
  (`absence.cut_absences`).
- **Urlaub und Arbeitszeit schließen sich am selben Tag aus.** Trägt ein Tag
  Urlaubsstunden, öffnet der Tages-Dialog gar nicht erst
  (`ui.App._open_dialog`); die Meldung dort trägt den Knopf „Krank melden“
  (`themed_ask_action`), der den Krankheits-Dialog für diesen Tag öffnet — sonst
  wäre „krank im Urlaub“ vom Kalender aus nicht erreichbar. Und ein Urlaub lässt sich nicht über Tage legen,
  an denen bereits Ist-Zeit oder eine aktive Reservierung liegt
  (`vacations.conflicting_days`, geprüft in `vacation_dialog._save` über
  `vacation_dialog.blocking_days`). „Aktiv" heißt: Reservierungen sind
  eingeschaltet (`reservations_enabled`, beim Speichern ausgewertet) —
  unabhängig vom Google-Kalender; ausgeschaltet sind sie unsichtbar und nicht
  löschbar, eine Sperre durch sie wäre eine Sackgasse. Der
  Grund ist eine Zahl, keine Ästhetik: beide Werte landeten im Bericht
  nebeneinander in „Zu vergüten gesamt", ein Kalendertag käme also auf mehr
  Stunden, als er hat. **Ausgenommen sind die 0-Minuten-Tage** einer Periode
  (Wochenende, Feiertag): sie halten den Zeitraum als Block zusammen, sind
  aber kein Urlaubstag — wer am Samstag mitten im Urlaub arbeitet, darf das
  erfassen. Beide Sperren prüfen deshalb auf `minutes > 0`, nicht auf
  „Tag liegt in einer Periode". Die Sperre räumt den Zustand aber nicht auf,
  und sie ist auch nicht dicht — deshalb baut `grid_renderer` die
  Eintragszelle auf Urlaubs-Untergrund weiterhin (s. nächster Punkt).
- **Trotzdem gewinnt der Urlaub auch in der Abrechnung: `cap_by_worktime`.**
  Die Sperre oben sitzt an den **UI-Eingängen**, nicht im Store — `Storage`
  kennt den Urlaub nicht. Drei Wege schreiben deshalb weiterhin Ist-Zeit auf
  einen Urlaubstag: der **Import** geteilter Arbeitszeiten (der Absender
  kennt den Urlaub des Empfängers nicht, Urlaub steht nicht im Share-Doc),
  der **Drive-Sync** eines zweiten Geräts (Urlaub ist gerätelokal) und der
  **Abgleich mit dem Handy** (`mobile_sync`; das Handy kennt keinen Urlaub). Das
  an diesen Stellen zu verbieten hieße, in einen LWW-Merge eine Ablehnung
  einzubauen — LWW hat dafür kein Konzept. Also wird der Zustand
  **behandelt statt verhindert**: `absence.cap_by_worktime` kappt die
  Urlaubsminuten eines Tages um die dort erfasste Ist-Zeit (Untergrenze 0),
  bevor der Wert in eine Summe geht. Ein Kalendertag kommt damit nie auf mehr
  Stunden, als er hat (Xveyn#97).

  Gekappt wird **zugunsten des Urlaubs** — der Tag bleibt bei seinem
  Urlaubswert, die Arbeitszeit wird darin aufgezehrt. Die App entscheidet
  damit bewusst *nicht*, welche der beiden Zahlen die richtige ist: der Tag
  ist falsch erfasst, und das muss sichtbar sein. Deshalb ist die Kappung an
  **beiden** Stellen beschriftet, wortgleich aus `absence.cap_notice`:
  als Hinweiszeile in der Live-Vorschau des Zeitraum-Pickers
  (`period_picker.absence_preview`, im Stil der `weekend_hint` daneben) und
  als Fußnote unter dem Urlaubs-Block im Bericht (`report._cap_footnote`).
  Eine stille Kappung wäre schlimmer als der Bug: der Urlaubs-Block wiche
  ohne Erklärung von dem ab, was der Verwaltungs-Dialog für dieselbe Periode
  zeigt.

  Dasselbe gilt für Krankheit: mit dem Häkchen „Krankheit ausweisen“ (Vorgabe
  aus, nur gebaut, wenn ein Krankheitstag mit Minuten > 0 existiert) läuft die
  Rechnung über `absence.cut_absences` — „Krankheit gewinnt“ gegen Urlaub und
  beide gegen die Ist-Zeit; ohne Häkchen bleibt es beim Urlaubs-Weg und die
  Ausgabe bitgleich. Welcher Weg gilt, entscheidet an jeder Ausgabe dieselbe
  Funktion, `absence.cut_for_output` (`None` = Häkchen aus). Krankheitstage
  laufen durch denselben Wochentags-Filter (`workweek.filter_for_report`) wie
  Urlaub.

  Gerufen wird `cap_by_worktime` an den **vier** Ausgabewegen — `report.generate_report`,
  `report.generate_pdf`, `webhook.build_json_payload` (diese drei über
  `absence.cut_for_output`) und den Auswertungen der lokalen
  API (`api_summary`, `/v1/summary/…`) — jeweils gegen den bereits zeitraum- **und**
  kategoriegefilterten Ausschnitt (die API filtert nur nach Zeitraum; sie wendet
  „Krankheit gewinnt“ immer an und liefert Krankheitstage ohne Häkchen, anders als
  Bericht und Webhook); dazu die Vorschau des Zeitraum-Pickers
  (`period_picker.absence_preview`) und die Leer-Prüfung
  (`send_dialog.period_has_no_content`), beide ebenfalls über `cut_for_output`. Das ist kein
  Detail: filtert jemand auf eine Kategorie, zehrt nur die dort *sichtbare*
  Arbeitszeit den Urlaub auf, sonst gingen Ist-Zeit, Urlaub und „Zu vergüten
  gesamt" auf derselben Seite nicht auf. Die 0-Minuten-Tage bleiben auch hier
  ausgenommen. Wer einen weiteren Ausgabeweg baut, ruft die Funktion mit.
- **Gelöscht wird immer die ganze Periode.** Einzelne Tage aus der Mitte
  herauszubrechen würde die `days`-Invariante (lückenlos von `from` bis `to`)
  verletzen; Korrekturen laufen über den Verwaltungs-Dialog.
- **Gerechnet wird in Minuten.** Eine im Dialog eingegebene Gesamtstundenzahl
  wird **einmalig beim Anlegen** über `apportion_minutes` auf die Arbeitstage
  verteilt; der Store hält nie eine Gesamtzahl. Damit schneidet ein Bericht
  über den Monatswechsel exakt — ohne anteilige Rundung.

Im Bericht bleibt **„Gesamt" reine Ist-Zeit**. Die abrechnungsrelevante Zahl
kommt als zusätzliche Zeile „Zu vergüten gesamt" dazu, statt eine bestehende
je nach Häkchen umzudeuten. Ohne Urlaub im Zeitraum ist die Ausgabe bitgleich
zu vorher.

`weekly_limit` (Werkstudenten-Limit) und `pause_requirement` sehen den Urlaub
per Konstruktion nicht: er liegt in einem eigenen Store und trägt keine Slots.
Das ist Absicht, und der Grund ist inhaltlich: **Urlaub ist keine geleistete
Arbeitszeit.** Das 20-Stunden-Privileg begrenzt geleistete Stunden — würden
Urlaubsstunden mitzählen, schlüge die Warnung in einer Urlaubswoche an, in der
gar nicht gearbeitet wurde. Dass „Zu vergüten gesamt" die Grenze überschreiten
kann, während das Limit schweigt, ist damit kein Widerspruch, sondern die
Folge zweier verschiedener Fragen.

**Zwei bekannte Grenzen, die man kennen muss:**

- **Ohne gesetztes Bundesland** (`settings["state"] == ""`, der Default eines
  frischen Nutzers) kennt `holidays_de` keine Feiertage — ein Weihnachtsurlaub
  trägt dann für den 25./26.12. volle Stunden. Der Anlege-Dialog weist darauf
  hin; die `days` werden **einmalig beim Anlegen** berechnet, ein späterer
  Bundesland-Wechsel korrigiert bestehende Perioden also nicht.
- **Urlaub ist gerätelokal.** Bei aktivem Drive-Sync zeigen zwei Geräte
  identische Ist-Zeiten, aber jedes nur seinen eigenen Urlaub. Derselbe Monat,
  vom Laptop statt vom Desktop gesendet, weist deshalb ein anderes „Zu
  vergüten gesamt" aus.

Der Google-Kalender-Push ist ein **Zusatz**, keine Voraussetzung: Urlaub
hängt weder an den Reservierungen noch am Kalender — nur der Push braucht
`gcal_enabled`. Für den
**Push** selbst gelten dagegen zwei Bedingungen: `gcal_enabled`
(`_calendar_push_active` in `ui.py`; `trigger_reconcile`/`reconcile_on_start`
kehren sonst früh zurück) **und** der eigene Schalter
`vacation_gcal_enabled`. Von den Reservierungen
(`reservations_enabled`) ist der Urlaubs-Push unabhängig: ohne sie läuft der
Abgleich ohne Reservierungs-Store und pusht nur Urlaub.

**Der Schalter ist umkehrbar, und das ist die eigentliche Arbeit daran.** Er
sitzt im Dialog „Urlaub verwalten" und wird nur gebaut, wenn der Kalender
überhaupt nutzbar ist (aktiviert **und** einer gewählt). Einschalten stößt den
normalen Abgleich an. Ausschalten fragt, ob die bereits eingetragenen Termine
weg sollen, und fährt dann `vacations_sync.purge_vacation_events` über
`BackgroundTaskRunner.purge_vacations` — ohne diesen Weg blieben gepushte
Zeiträume für immer im Kalender stehen, weil die App sie bei abgeschaltetem
Push nie wieder anfasst. Gefragt wird nur, wenn lokal überhaupt eine
`gcal_event_id` steht; das kostet keinen Netzaufruf. Der Aufräum-Lauf leert
diese IDs, sonst hielte `plan_vacation_sync` die Perioden beim späteren
Wiedereinschalten für bereits gepusht und legte keine Events mehr an.

## UI-Skalierung: Zeichen skalieren, Pixel nicht

Die UI-Skalierung hat **einen** Hebel: `theme/fonts.py::init_fonts` setzt beim
Start die Punktgrößen aller benannten Fonts auf `basis × faktor` (und merkt den
Faktor für `px()`). Kein `tk scaling` als Hebel — das skalierte auf macOS/Aqua
die Punkt-Fonts nicht, und rohe Ints waren auch dort immer Pixel. Geändert wird der
Faktor nur über einen Neustart (`ui.App.restart_for_scaling`).

**Unter Windows folgt die App der Anzeigeskalierung (#157).** Der Prozess ist
seither **system-aware** (`src/dpi.py`, vor dem ersten Fenster in `main.py`):
Windows streckt das Fenster nicht mehr als Bitmap, die Schrift bleibt scharf.
In den Hebel geht deshalb `systemfaktor × ui_scale` — `ui_scale` ist ein
Faktor **obendrauf**, 100 % heißt „wie Windows". Wer vorher einen eigenen
Wert hatte, sieht die App gleich groß wie zuvor (Windows hat dasselbe Produkt
gestreckt), nur scharf; eine Migration gibt es deshalb nicht.
Die Skalierungswarnung rechnet mit demselben Produkt. Drei Dinge daran:

- **`tk scaling` wird unter Windows auf 96 dpi festgenagelt**
  (`dpi.pin_tk_scaling`). In einem DPI-aware Prozess leitet Tk den Wert aus
  der echten Auflösung ab und vergrößerte Punkt-Schriften sonst selbst — die
  App wäre doppelt skaliert. Das ist keine zweite Stellschraube, sondern hält
  den einen Hebel allein. **Nicht auf macOS**: dort wirkt `tk scaling` auf
  Pixel- statt Punkt-Schriften.
- **system-aware, nicht per-monitor.** Tk 8.6 kennt keinen DPI-Wechsel
  zwischen Bildschirmen; auf einem zweiten Monitor mit anderer Skalierung
  streckt Windows weiter, wie bisher. Ein Wechsel der Windows-Skalierung
  wirkt erst nach einem Neustart der App. Einen Hinweis beim Monitorwechsel
  gibt es hier **nicht** (anders als unter Linux): `GetDpiForSystem` ändert
  sich bis zum Login nicht, ein Neustart liest denselben Wert (Xveyn#493).
- **Ohne gesetzte Awareness bleibt der Systemfaktor 1,0** — sonst streckte
  Windows und die App skalierte obendrauf. macOS löst Retina selbst, dort ist
  der Weg ein No-op.

**Unter Linux folgt die App `Xft.dpi` (Xveyn#167).** Tk 8.6 ignoriert unter
X11 die Desktop-Skalierung; die Folge ist dort nicht Unschärfe, sondern eine
**winzige** App. `Xft.dpi` ist das passende Signal, weil es genau dann über
96 steht, wenn niemand sonst skaliert: wo der Compositor XWayland-Fenster
streckt (GNOME Wayland, KDE „Skalierung durch das System"), bleibt es bei 96
und der Faktor bei 1,0 — keine Doppelskalierung. Systemfaktor ist
`max(1,0; Xft.dpi / 96)`, er geht in denselben Hebel wie unter Windows.
Fünf Dinge daran:

- **Gelesen über libX11** (`XResourceManagerString` per `ctypes`, vor der
  Root-Erzeugung). **Nicht** über Tks Ressourcen-Datenbank: die gleicht
  Einträge gegen den eigenen App-Namen ab, `Xft.*` passt dort nie (auf
  Plasma 6 gemessen: `option get` leer, `xrdb -query` zeigt den Wert). Und
  nicht über `xrdb`, das nicht überall installiert ist. Kein Display, keine
  libX11, kein Eintrag → Faktor 1,0, alles wie vorher.
- **Nur unter Tk 8.** Tk 9 wertet `Xft.dpi` selbst aus (`tk::scalingPct`),
  ein Faktor obendrauf skalierte doppelt. Die Version reicht `main.py` als
  `tkinter.TkVersion` herein, `dpi.py` bleibt Tk-frei; ohne Angabe bleibt der
  Faktor 1,0.
- **`tk scaling` wird auch hier festgenagelt**, sobald ein `Xft.dpi` gefunden
  wurde — auch bei 96. Tk leitet den Wert sonst aus den Bildschirmmaßen ab,
  die der X-Server meldet, und die sind nicht immer 96 dpi. Ohne `Xft.dpi`
  bleibt Linux unberührt.
- **Tks Schriftbackend rechnet selbst mit `Xft.dpi`** (Xveyn#199): auch
  Pixelgrößen, `tk scaling` ändert daran nichts (gemessen: 10 pt = 17 px bei
  96 dpi, 39 px bei 240). Ohne Gegenmittel wäre die Schrift mit dem Faktor
  aus `init_fonts` doppelt skaliert (4K @ 250 %: Hauptfenster 3340×2828
  statt 591×580, der Regler käme nie unter Faktor × 75 %).
  `dpi.neutralize_xft_dpi` lässt Tk `Xft.dpi` nur im eigenen Prozess als 96
  sehen — eine Datei mit `Xft.dpi: 96` in `XENVIRONMENT`, die Xlib über die
  Server-Ressourcen legt; eine vorhandene Nutzer-Datei bleibt erhalten. Vor
  der Root-Erzeugung, und nur, wenn `Xft.dpi` gefunden wurde.
- **Hier gibt es eine Migration**, anders als unter Windows: niemand hat die
  App bisher gestreckt, wer sie lesbar wollte, hat `ui_scale` hochgedreht —
  mit dem Systemfaktor obendrauf wäre sie doppelt so groß. Beim ersten Start
  mit gefundenem `Xft.dpi` rechnet `dpi.migrate_ui_scale` einen Wert **über**
  100 % einmalig um (geteilt durch den Faktor, aufs 25-%-Raster;
  150 % bei Faktor 1,5 → 100 %) und setzt den gerätelokalen Marker
  `linux_system_scale_migrated` — auch ohne Umrechnung, damit ein später
  bewusst gewählter Wert nie geteilt wird. 100 % und weniger bleiben stehen:
  sie waren kein Ausgleich.

Grenzen: die X11-Themes von Tk sind nicht HiDPI-fähig (Häkchen, Scrollbalken
bleiben klein), GNOME auf Xorg meldet bei gebrochenen Stufen teils 200 %, und
ein Wechsel der Desktop-Skalierung wirkt erst nach einem Neustart der App.
Beim **Monitorwechsel** bei laufender App erkennt das `dpi.system_scale_changed`
(`Xft.dpi` neu lesen, Vergleich mit dem Startfaktor, Poll alle 5 s über
`scale_watch.ScaleWatcher`, nur unter Linux gestartet) und `scale_banner.ScaleBanner`
zeigt „Skalierung passt nicht zum Monitor" mit Neustart-Knopf
(`App.restart_for_scaling`). Standard ist **nie automatisch**; wer in
Einstellungen → App „Skalierung bei Monitorwechsel automatisch anpassen“
(`auto_scale_restart`, gerätelokal, nur unter Linux sichtbar) einschaltet,
bekommt zusätzlich den Neustart von selbst — aber nur, wenn
`scale_watch.may_auto_restart` es erlaubt: kein Dialog offen (Grab oder
sichtbares Toplevel), kein Hintergrundjob (`BackgroundTaskRunner.wait_idle(0)`),
mindestens `MIN_UPTIME_S` (15 s) nach dem Start (Schutz vor einer Schleife bei
flatterndem `Xft.dpi`). Sonst wiederholt `App._auto_scale_restart_tick` alle
2 s. War das Fenster versteckt (Tray), startet die neue Instanz mit
`--minimized` (`restart_for_scaling(keep_hidden=True)`). Xveyn#201;
Windows: Xveyn#493, macOS ungeprüft (kein Testgerät).

Daraus folgt die Regel, an der jede Layout-Angabe hängt:

> Was in **Zeichen oder Zeilen** angegeben ist, skaliert mit.
> Was in **Pixeln** angegeben ist, steht still.

`Entry(width=35)` und `Listbox(height=8)` zählen Zeichen bzw. Zeilen und wachsen
mit der Schrift; gemessene Werte (`winfo_reqwidth`, so macht es `grid_renderer`)
ebenso. `wraplength=380`, `Canvas(height=320)` und `Scale(length=200)` zählen
Pixel und bleiben, was sie sind.

**Pixelangaben gehören deshalb durch `theme.px()`** — `wraplength=px(380)`. Bei
100 % steht dort exakt der Wert aus dem Quelltext, darüber wächst er mit.
`px()` darf **nicht zur Import-Zeit** ausgewertet werden (`WRAP = px(380)` als
Modul-Konstante bliebe für immer unskaliert): `init_fonts` läuft erst nach der
Root-Erzeugung, der Aufruf gehört an den Ort des Widget-Baus.

Warum das eine Regel und kein Einzelfall ist: die Fehlerklasse kam mehrfach
wieder. Xveyn#133 war ein festes `padx=120` neben einem in Zeichen bemessenen
Feld; bei den themed Meldungsdialogen bestimmt der Hinweistext die ganze
Dialogbreite, die damit komplett einfror — dieselbe Meldung wurde bei 200 % nur
höher statt größer. Durchgesetzt wird die Regel von
**`tests/test_pixel_scaling.py`**, das den AST nach `wraplength=`/`length=` mit
Zahlen-Literal absucht. Bewusst nur diese beiden Optionen: bei `width`/`height`
entscheidet die Widget-Klasse über die Einheit (Entry zählt Zeichen, Canvas
Pixel), das wäre aus dem AST heraus geraten — dort bleibt es Handarbeit.

**Zwei Dinge skalieren an zentraler Stelle**, nicht beim Aufrufer:
`theme/widgets.py::label_button` skaliert seine Innenabstände selbst (alle
Buttons der App laufen darüber, **kein** direkter `tk.Button`), und
`apply_notebook_style` die Maße der Reiter.

**Schrift gehört in einen benannten Font, nie in ein Tupel.** Nur die Fonts aus
`theme/fonts.py` skaliert `init_fonts` mit; ein rohes `font=(Familie, 9)` blieb
bei jeder Skalierung auf 9 pt (so geschehen beim Tooltip, `FONT_TOOLTIP`).
`tests/test_pixel_scaling.py` verbietet Font-Tupel im Quelltext. Das Tooltip
skaliert außerdem Innenabstand, Einrückung und Abstand über `px()`.

**Passt die Skalierung auf den Bildschirm?** Das Hauptfenster ist
`resizable(False, False)` und wird von `grid_renderer.repin_geometry` auf seine
angeforderte Größe gepinnt — die Bildschirmgröße sieht diese Funktion nie an.
Unter Linux braucht die Monatsansicht bei 200 % rund 1000 px (bei 100 % 570), auf einem
kleineren Schirm ist die Fußzeile damit abgeschnitten. Verhindert wird das **nicht**: der
Einstellungen-Dialog rechnet beim Speichern über `theme.scaled_window_height`,
ob die *größere* Skalierung noch passt, und fragt sonst nach. Die Entscheidung
gehört dem Nutzer, und sie ist umkehrbar — das Zahnrad sitzt im Header, die
Einstellungen bleiben also erreichbar. Gerechnet wird **nicht proportional** (#668):
Punktgrößen runden, eine Zeile wächst unter Linux von 100 auf 125 % nur von 17 auf 19 px.
Deshalb misst `theme.line_height` die Zeilenhöhen der neuen Größe, und nur der
Unterschied kommt auf die jetzige Höhe, immer die der Monatsansicht
(`GridRenderer.month_height`), auch wenn die Woche offen ist. Wer Zeilen im
Hauptfenster ergänzt, zieht `theme/geometry._scaling_height` nach. Einen
Toleranzzuschlag gibt es nicht. Grenzen der Arbeitsfläche: `docs/known-limitations.md`.

**Bewusst nicht skaliert:** die rund 450 `padx`/`pady` in `src/` (rund 350 davon in den Dialogen) und
die 1-px-Ränder (`highlightthickness`). Rein optisch, mechanisch über die halbe
UI verteilt, und UI wird hier nicht automatisiert getestet (s. „Getestet wird
Logik, nicht UI") — das Verhältnis aus Risiko und Gewinn stimmt nicht. Seit der
Windows-Awareness gilt das auch für die Systemskalierung: bei 150 % sind diese
Abstände physisch kleiner als früher, als Windows sie mitstreckte.

## Dialog-Styling: ein gemeinsames Theme

Alle Dialoge (modal wie nicht-modal) teilen sich dasselbe Dark-Theme aus
`src/theme/` — Drop-ins für die `tkinter.messagebox`-Familie
(`themed_showinfo`/`themed_showwarning`/`themed_showerror`,
`themed_askyesno`, `themed_askyesno_with_option`, `themed_ask_action`, `themed_ask_delete_choice`) sowie die Fenster-Chrome-
Helfer (`apply_dark_titlebar`, `disable_min_max`, `apply_app_icon`,
`center_dialog_on_parent`). Neue Dialoge nutzen diese Helfer statt
`tkinter.messagebox`/eigenem Ad-hoc-Styling, und bekommen **keine**
dialogspezifischen Stil-Extras (Farbakzente, abweichende Fonts o.ä.) ohne
Rücksprache — das Theme bleibt bewusst einheitlich über alle Dialoge hinweg,
nicht pro Dialog individualisiert.

Neue Dialoge entstehen über `theme.create_dialog(parent, title, …)` —
nicht über handgebaute `Toplevel`-Boilerplate; der Helfer setzt die
komplette Fenster-Chrome (BG, dunkle Titelleiste, disable_min_max,
App-Icon, modal/Escape) konventionskonform. `center_dialog_on_parent`
nach dem Widget-Aufbau bleibt Aufgabe des Dialogs.

**Formulare bauen auf `theme.Form`** (`src/theme/form.py`, #132): ein Raster
mit Beschriftungs- und Feldspalte, linksbündige Abschnitte mit Trennlinie,
abhängige Optionen über `form.depends_on(var)` (eingerückt, ausgegraut
solange der Schalter aus ist) und auf Wunsch ein scrollbarer Körper
(`scroll=True`), der den Dialog nie über den Bildschirm wachsen lässt.
Ausgegraut wird über `set_enabled`, leere Listen zeigen `empty_state` — nicht
über eigene Farben je Dialog.

**Häkchen und Optionsknöpfe liegen auf `BG` und tragen keine eigene
`highlight*`-Angabe** (#669). Ihr 1-px-Rahmen ist die Fokusanzeige und kommt
app-weit aus `theme.apply_widget_defaults` (ohne Fokus `BG`, also unsichtbar, mit
Fokus `ACCENT`); eine Angabe am Widget überstimmt das, und der Tastaturfokus wäre
dort nicht mehr zu sehen. Durchgesetzt von `tests/test_check_focus_ring.py`.

**Dialoge werden verborgen aufgebaut — und das ist keine Kosmetik.**
`create_dialog` ruft `withdraw()` direkt nach dem `Toplevel`, sichtbar macht
den Dialog erst `center_dialog_on_parent` (über `reveal_dialog`). Daraus
folgt eine **Paarungs-Regel**: wer `create_dialog` ruft, MUSS
`center_dialog_on_parent` rufen — sonst baut sich der Dialog vollständig auf
und ist nie zu sehen, ohne Fehlermeldung. `tests/test_dialog_reveal.py`
prüft das pro Funktion.

Der Grund ist ein **Handle-Wechsel**: Tk erzeugt das Win32-Fenster während
des Dialog-Aufbaus neu — messbar am wechselnden HWND, zuletzt bei
`transient()`, das `center_dialog_on_parent` setzt. Ein vorher gesetztes
DWM-Farbattribut hängt danach an einem toten Fenster. Genau das meinte der
frühere Hinweis, Tk-Property-Calls würden das Attribut „clobbern"; deshalb
stand dort ein `window.after(100, …)` — ein **Rateversuch** auf den
Zeitpunkt, zu dem Tk fertig ist. In diesem Ratefenster stand der Dialog
bereits sichtbar mit heller Titelleiste da (gemessen: ~56 ms). Verborgen
aufgebaut gibt es nichts zu raten: beim Sichtbarmachen ist der Handle
endgültig, `_apply_dark_titlebar_now`/`disable_min_max` laufen **synchron**,
danach erst `deiconify`. `grab_set`/`focus_set` wandern mit ins
Sichtbarmachen — ein verborgenes Fenster kann keinen Grab nehmen.

**Ein modaler Dialog gibt den Grab beim Schließen zurück.** Tk kennt keinen
Grab-Stack: `grab_set` merkt sich nicht, wer vorher den Grab hielt, und das
Schließen gibt ihn ersatzlos frei. Ohne Rückgabe wären die Einstellungen nach
jedem Unterdialog (Koppeln, SMTP, Kategorien, Urlaub …) nicht mehr modal, ein
Klick ginge aufs Hauptfenster durch (#260). Jeder modale Dialog nimmt den Grab
deshalb über `chrome.take_modal_grab` (`reveal_dialog` und die blockierenden
themed Dialoge über `messagebox.run_modal`), das einzige `grab_set` der App:
die Tk-freie `theme/grab_chain` merkt sich zu jedem Dialog seinen Vorgänger.
Schließt ein Dialog außer der Reihe (unter X11 kommt das Fensterkreuz trotz
Grab durch), rückt der nächste in der Kette nach (#602); ist der Vorgänger beim
Schließen verborgen (Tray, minimiert), nimmt er den Grab bei seinem nächsten
`<Map>` (#603). Ein `grab_set` an anderer Stelle hätte keinen Vorgänger in der
Kette; `tests/test_grab_chain.py` lässt es nicht zu.

**Den Fokus bekommt der Dialog mit dem Grab, nicht das Hauptfenster.** Wer die
App nach vorn holt (Tray, Zweitstart), ruft `chrome.restore_app_focus` statt
`focus_force` auf dem Hauptfenster (#630): sonst gingen die Tasten trotz
modalem Dialog ans Hauptfenster, Escape am Dialog wirkte nicht. Das `<Map>` des
Dialogs reicht dafür nicht, unter X11 kommt es vor dem Fokus — `deiconify`
wartet auf das Map, die App hat dann noch keinen Fokus.

`apply_dark_titlebar` behält seinen `after(100, …)`-Aufschub, hat aber nur
noch **einen** Aufrufer: das Hauptfenster in `ui.py`. Das ist von Anfang an
sichtbar und hat diese Klammer nicht.

**Der `-alpha`-Weg ist tot, und zwar breiter als bisher notiert.** Ein
Toplevel, das `-alpha 0.0` **vor** dem `geometry()`-Aufruf bekommt, ignoriert
die Positionierung dauerhaft — direkt nach der Erzeugung landet es bei
`+0+0`, nach einem ersten `update_idletasks` an einem anderen falschen
Offset. Beides auf Tk 8.6.15 reproduziert. Wer es erneut versucht, misst
zuerst die Geometrie, nicht das Flackern.

## Tooltips: alle Buttons des Hauptfensters, sonst nach Bedarf

Jeder Button im **Hauptfenster** trägt einen Hover-Tooltip über
`src/tooltip.py::attach_tooltip` — die vier Header-Icons (`‹`, `›`, `⟳`, `⚙`)
und die drei Footer-Buttons („Arbeitszeiten senden", „Export", „Teilen").
Bei icon-only Buttons ist das die einzige Beschriftung, die es gibt; bei den
Footer-Buttons sagt der Tooltip, *was* der Klick auslöst, nicht bloß wie der
Button heißt.

**Bewusst ohne Tooltip:** der Monat/Woche-Umschalter. Er ist beschriftet, sein
aktiver Zustand ist eingefärbt, und der Text würde nur die Beschriftung
wiederholen.

**Dialoge bekommen keine flächendeckenden Tooltips.** Dort erklärt der
Dialogtext den Kontext; ein Tooltip an „Speichern"/„Abbrechen" wäre Rauschen.
Einzelne Dialog-Elemente dürfen einen bekommen, wenn ohne ihn etwas unklar
bleibt (Vorbild: das ✕ im Update-Banner, `update_banner.py`).

**Tooltips erscheinen verzögert** (`tooltip.SHOW_DELAY_MS`, 400 ms) — der
erste nach dem Hovern, jeder weitere sofort, solange schon einer offen ist.
Ohne Verzögerung erzeugte jede Kalenderzelle, über die der Zeiger huschte, ein
eigenes Fenster; KWin blendete jedes davon aus (Effekt „fadingpopups"), noch
ungemalte als fast weiße Rechtecke im Tk-Default-Hintergrund. Das
Tooltip-Fenster trägt deshalb auch selbst `TIP_BG`, nicht nur sein Label.
Aus demselben Grund gibt es beim Weiterfahren **ein** wanderndes Fenster: das
neue Tooltip übernimmt das Fenster des offenen (`_claim_active`), statt es
schließen und ein eigenes anlegen zu lassen. Das Fenster hängt am Toplevel,
nicht an der Zelle — sonst nähme ein Re-Render der Zelle, die es angelegt
hat, es mit, während es längst einer anderen gehört.

Zwei Regeln beim Ergänzen:

- **Genau ein `attach_tooltip` pro Widget.** Mehrfachaufruf erzeugt mehrere
  unabhängige Tooltip-Instanzen am selben Widget, die sich gegenseitig
  überlagern (dokumentiert in `attach_tooltip`; die Kalenderzellen halten das
  in `grid_renderer.py` mit einem einzigen kombinierten Text ein). Gehören
  Container und Kind-Label als ein Element zusammen, kommen sie als Gruppe in
  **einen** Aufruf.
- **Zustandsabhängiger Text wird als Callable übergeben**, nicht nachgepflegt.
  `attach_tooltip` akzeptiert für `text` ein `Callable[[], str]` und wertet es
  bei jedem Anzeigen aus. So machen es die Header-Pfeile: derselbe Button
  blättert im Monatsmodus Monate und im Wochenmodus Wochen.

## Ansprache: die Oberfläche duzt

Texte, die den Nutzer ansprechen, duzen: Dialoge und Meldungen am Desktop,
Tray-Toasts und die Web-App („deine nicht übertragenen Einträge“, „Nutze die
Funktion …“, „wenn du „Über Relay koppeln“ wählst“). Wo niemand angesprochen
wird, bleibt der Text unpersönlich („Die Box wird sofort gelöscht“).

**Ausnahme: Text an Dritte.** Die Mail an den Empfänger des Berichts siezt
(`settings.py`, `mail_greeting`/`mail_content`); sie spricht nicht den Nutzer an.

Festgehalten von `tests/test_du_address.py` (alle Texte in `src/`, ohne
Docstrings) und einem Test in `pwa/test/layout.test.js` (alle Laufzeitdateien
der Web-App). Beide suchen nur die eindeutigen Formen der höflichen Anrede
(„Ihre“, „Ihrem“ …, „Nutzen Sie“, „wenn Sie“): „Sie“ am Satzanfang meint oft
„sie“ (die Daten, die Benachrichtigung), ein breiteres Muster schlüge dort an.

## Tests / CI

`.github/workflows/test.yml` installiert gezielt nur die Pakete, die die Tests brauchen — gepinnt in **`requirements-test.txt`** (`pytest`, `holidays`, `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `segno`, `cryptography`, `websockets`, nur unter Linux `dbus-fast`), **nicht** `requirements.txt`. Grund: `pycairo` (transitive Dep von `xhtml2pdf`) braucht Cairo-Systemheader auf Ubuntu und bricht sonst den CI-Build. Der Import von `xhtml2pdf` in `src/report.py::generate_pdf` ist lazy, daher laufen die Report-Tests ohne die Lib. `holidays` und die Google-Libs sind pure Python ohne C-Deps und problemlos installierbar — letztere sind nötig, weil Tests `src.ui` importieren (z.B. `tests/test_ui_delete.py`), dessen Importkette die Google-Wrapper zieht.

Die Test-Deps sind **exakt gepinnt** (Audit N25) — beim Bump gegen Python 3.12 gegenchecken (rein Python oder mit fertigen Wheels für 3.12–3.14 — `cryptography`, `websockets`, `dbus-fast` —, daher auf jedem Matrix-Python installierbar). Jobs (die Python-Jobs mit `cache: pip` auf `requirements-test.txt`):

- **changes** — Torwächter: ermittelt, ob der Lauf überhaupt Code betrifft.
  Alle folgenden Jobs hängen per `if: needs.changes.outputs.code == 'true'`
  daran (Details unten, „Doku-only-PRs überspringen die Tests").
- **test-matrix** — Matrix über **Python 3.12–3.14** (README: „3.12+"), `fail-fast: false`.
- **test** — schlankes Sammel-Gate über `test-matrix`, das **nur** der Branch
  Protection dient: ein Matrix-Job meldet seine Check-Contexts ausschließlich
  mit Suffix (`test-matrix (3.12)` …), ein Context namens `test` entstünde nie mehr —
  der Required Check bliebe ewig „pending" und jeder PR dauerhaft blockiert.
  Nicht entfernen oder umbenennen, ohne die Required Checks mitzuziehen. Prüft
  `needs.test-matrix.result` explizit unter `if: always()`, weil ein
  übersprungener Required Check GitHub sonst als erfüllt gilt.
- **coverage** — `pytest --cov=src` (ubuntu/3.12) und danach
  `scripts/coverage_gate.py`: Untergrenze **nur für die Tk-freien Module**
  (Details unten, „Coverage-Untergrenze: nur Tk-frei"). Die Gesamtzahl bleibt
  Reporting, **kein** `fail_under` (Config: `pyproject.toml [tool.coverage]`,
  Audit N24).
- **test-macos** / **test-windows** — Plattform-Verifikation (je 3.12; macOS zieht zusätzlich `pyobjc-framework-Cocoa`). `test-macos` ist **kein** Required Check (s. „Branch Protection“).
- **lint** — `ruff check .`. **typecheck** — `pyright` (gepinnt `1.1.411`).
- **lint-js** — `biome lint --error-on-warnings` über `pwa/`, `relay/src`, `relay/test`, `relay/scripts` und `tests/*.mjs` (Xveyn#501). Biome kommt als gepinntes Release-Binary mit SHA256-Prüfung (wie gitleaks), nicht als npm-Paket: die PWA bleibt ohne Abhängigkeiten; beim Bump Version, Summe und `$schema` in `biome.json` zusammen ändern. `biome.json` im Root schaltet Formatierung und Import-Sortierung aus und die Stil-Regeln ab, die keinen Fehler finden; an sind die empfohlenen Regeln plus `noUndeclaredVariables`, `noUnusedVariables`, `noUnusedImports`, `noFloatingPromises` und `noMisusedPromises`. Ein bewusst nicht abgewartetes Versprechen trägt `void` davor. Ebenfalls **nicht** in der Liste der Required Checks (Aufnahme entscheidet der Maintainer, dann beides abgleichen). Lokal: Binary laden und `biome lint` im Repo-Root.
- **typecheck-js** — `tsc --noEmit` per JSDoc (Xveyn#513), kein Build, die Dateien bleiben `.js`. In `pwa/` prüft nur, wer `// @ts-check` am Dateianfang trägt (`checkJs` ist aus): die Liste wächst pro PR, Muster `tests/test_type_annotations.py`; heute `pwa/store.js` (`@typedef Meta`: die `null`-Felder stehen als `X | null`, `null` heißt dort „älterer Desktop“). Dazu kommen `pwa/sync.js` und `pwa/view-model.js` (Fremddaten-Grenze und Anzeigemodell) sowie `pwa/slot-order.js`, `pwa/sick.js`, `pwa/write-guard.js` und `pwa/checkin.js`; Optionsobjekte mit Vorgabe `= {}` brauchen ein `@param`, sonst leitet `tsc` den Typ `{}` ab. In `relay/` wird `src/` vollständig geprüft (nicht `test/` und `scripts/`, `relay/tsconfig.json`); die `Env`-Typen erzeugt `wrangler types --strict-vars false` aus `wrangler.toml` (Datei gitignored, `npm run typecheck` erzeugt sie), die Secrets `VAPID_PRIVATE`/`VAPID_SUBJECT` stehen von Hand in `relay/env.d.ts`. TypeScript ist in `pwa/` die einzige devDependency, in `relay/` steht daneben `wrangler`; beide exakt gepinnt (`npm ci` im Job); zur Laufzeit bleibt die PWA ohne Abhängigkeiten, `pages.yml` veröffentlicht weder `package-lock.json` noch `tsconfig.json`. **Required Check** (seit der Aufnahme ins Ruleset). Lokal: `npm run typecheck` in `pwa/` bzw. `relay/` (Node ≥ 22).
- **pwa** — `node --test` im Ordner `pwa/` (Node 22, `actions/setup-node`), hinter `changes` wie die übrigen Jobs. Bewusst **nicht** in der Liste der Required Checks oben: das Ruleset liegt außerhalb des Repos, die Aufnahme entscheidet der Maintainer (dann beides abgleichen, s. „Branch Protection"). `pwa/**` zählt als Code (nicht als Doku) und löst die ganze Matrix aus.
- **relay** — `npm ci` und `node --test` im Ordner `relay/` (Node 22, `actions/setup-node`), hinter `changes` wie `pwa`. Ebenfalls **nicht** in der Liste der Required Checks (Aufnahme entscheidet der Maintainer, dann beides abgleichen). `relay/**` zählt als Code und löst die ganze Matrix aus. Der Job prüft zusätzlich die Konfiguration mit `wrangler deploy --dry-run` (ohne Token). Ausgerollt wird nicht hier, sondern von **`relay-deploy.yml`** nach dem Merge auf `master` (Environment `relay-production` mit den Cloudflare-Secrets, nur `master`, ohne zweite Freigabe — der Merge ist das Gate; Einrichtung in `relay/README.md`).

- **gitleaks** — eigene Datei **`gitleaks.yml`** (Secret-Scan über die ganze Historie, `--redact`, damit Fundstellen nie im Log stehen). Eigene Datei statt Job in `test.yml`, weil `changes` dort reine Doku-PRs überspringt — ein Secret in einer Markdown-Datei ist trotzdem eins. Gepinntes Release-Binary mit SHA256-Prüfung statt `gitleaks-action` (die verlangt für Organisations-Repos eine Lizenz); beim Bump Version und Summe zusammen ändern. Ausnahmen stehen eng gefasst in **`.gitleaks.toml`** (Fixtures der PWA, Pläne mit denselben erfundenen Tokens, öffentlicher VAPID-Schlüssel) — jede nur für `generic-api-key` und einen Pfad bzw. Wert, damit ein echtes Token anderswo weiter auffällt. Dazu kommt die eigene Regel `claude-session-link`: ein Link auf eine Claude-Code-Session (`claude.ai/code/session_…`) gehört nicht ins Repo, auch nicht in Commit-Nachrichten oder PR-Texte. Ein zweiter Schritt prüft deshalb die Nachrichten der neuen Commits sowie Titel und Text des PRs (`gitleaks stdin`, der Workflow läuft dafür auch bei `edited`). Ältere Nachrichten auf `master` tragen solche Links noch und bleiben ungeprüft; die vier Commits, die welche in Pläne schrieben, stehen als Ausnahme in der Regel. **Required Check**; sein Job steht in `gitleaks.yml`, nicht in `test.yml` — der Claims-Test sucht deshalb in beiden. Lokal: `gitleaks git --redact`.

Lokal: `pytest` aus dem Repo-Root (Coverage: `pytest --cov=src --cov-report=term-missing`). Alle Tests müssen vor dem PR-Merge grün sein.

Jeder Test läuft mit einem leeren Temp-Home (`HOME`, `USERPROFILE`) und ohne `XDG_DATA_HOME`, `XDG_CONFIG_HOME` und `ZEITERFASSUNG_DATA_DIR` des Rechners (`_session_home`/`_temp_home` in `tests/conftest.py`, Begründung dort, #670). Registry und `%APPDATA%` unter Windows erreicht das nicht; die Tests dort nehmen eigene Testschlüssel und patchen den Startup-Ordner.

### Doku-only-PRs überspringen die Tests

Ein PR, der ausschließlich Dokumentation anfasst, läuft ohne Test-Matrix
durch. Entschieden wird das im Job **`changes`**: er ermittelt die geänderten
Dateien und setzt `code=true|false`; alle übrigen Jobs hängen per `if:` an
diesem Output. Der Vergleichsbereich hängt am Event — bei `pull_request` die
Netto-Änderung gegen den Base-Branch, bei `push` der Bereich seit
`github.event.before`. Beide Wege sind nötig: der Workflow läuft auf
`[push, pull_request]`, ein Doku-Commit auf einem Feature-Branch zöge sonst
über den Push-Lauf weiterhin die volle Matrix.

Als Dokumentation gilt: `*.md` (überall), `docs/**`, `.superpowers/**`,
`LICENSE`. **Alles andere ist Code** — insbesondere `.github/**` (außer `*.md`
dort, etwa die Release-Vorlage): eine Workflow-Änderung muss sich selbst testen. **Ausnahmen, die ebenfalls als Code zählen:**
`CLAUDE.md`, `pwa/CLAUDE.md`, `README.md`, `CHANGELOG.md` und `CHANGELOG-archive.md`,
weil Tests ihren Inhalt prüfen (#696), und `docs/datenschutz.md`: diese Datei
bündelt die App (`scripts/build.py`), der Dialog „Datenschutzhinweise“ zeigt sie, und
`tests/test_privacy_doc.py` prüft den Parser gegen die echte Datei;
ein PR nur auf eine dieser Dateien läuft deshalb mit Tests (`tests/test_ci_doc_patterns.py`
hält die Ausnahmen am Workflow fest).

Zwei Dinge daran sind nicht verhandelbar:

- **Kein `paths-ignore` am Trigger.** Startet ein Workflow wegen Path-Filtern
  gar nicht erst, meldet er seine Check-Contexts **nie** — die Required Checks
  bleiben ewig „pending" und der PR dauerhaft blockiert. Das ist dieselbe
  Falle wie beim `test`-Sammel-Gate, nur aus der anderen Richtung. Ein per
  `if:` **übersprungener** Job meldet dagegen „skipped", und das gilt der
  Branch Protection als erfüllt. Deshalb läuft der Workflow immer, und die
  Jobs schalten sich selbst ab.
- **`changes` steht selbst in den Required Checks.** Fällt er aus, werden alle
  abhängigen Jobs übersprungen — und übersprungen gilt als erfüllt. Ohne ihn
  als eigenes Gate wäre ein PR in dem Fall grün, ohne dass je ein Test lief.

Die Erkennung ist **fail-safe gebaut**: `code=true` ist die Vorgabe, `false`
wird nur gesetzt, wenn das Diff sauber ermittelt wurde *und* ausschließlich
Doku-Pfade enthält. Jeder Sonderfall (Push statt PR, fehlender Base-Ref,
git-Problem) endet im vollen Testlauf, nie im stillen Überspringen.

Wer die Doku-Muster erweitert, prüft vorher: kann eine Datei unter dem neuen
Muster jemals das Verhalten der App ändern? Dann gehört sie nicht dazu.

### Coverage-Untergrenze: nur Tk-frei

Die Gesamt-Coverage liegt bei rund 73 % und bleibt **ohne** Gate: Tk-Code wird
bewusst nicht automatisiert getestet (s. „Getestet wird Logik, nicht UI"), sein
Anteil drückt die Zahl. Ein `fail_under` darauf färbte den Build dauerhaft rot
oder läge so tief, dass es nichts mehr misst — deshalb Audit N24.

Gemessen wird stattdessen genau der Teil, für den diese Scope-Grenze die Tests
verspricht: **alle Module unter `src/`, die `tkinter` nicht importieren.**
`scripts/coverage_gate.py` liest `coverage.json` und teilt über den AST ein,
nicht über eine Liste — ein neues Tk-freies Modul fällt ohne Zutun unter das
Gate. `fail_under` kann das nicht, es kennt nur Pfade.

- **Ausgenommen sind die drei Tray-Backends** (`EXEMPT` im Skript): Tk-frei,
  aber an pystray/PyObjC/D-Bus gebunden und nur in einer echten Sitzung ihrer
  Plattform ausführbar; ihre Logik liegt getrennt in `tray/model.py` und
  `MenuState`. Eine Ausnahme, deren Datei verschwindet, macht das Gate rot.
- **`FLOOR` ist an der CI gemessen**, nicht lokal: plattformabhängige Zweige
  (`dpi.py`, Autostart, Pfade) laufen auf ubuntu anders als unter Windows.
- **Eine Ratsche.** Liegt die Messung
  zwei Punkte oder mehr über `FLOOR`,
  meldet der Job das als Hinweis — dann wird der Wert nachgezogen. Gesenkt
  wird er nur mit Begründung im PR.
- **`coverage` ist Required Check** (s. „Branch Protection"): ein
  Unterschreiten blockiert den Merge. Auf Doku-PRs meldet der Job
  „skipped", das gilt als erfüllt.

### Typannotationen: Tk-freie Module vollständig, UI-Schicht bewusst nicht

Die Tk-freien Module bekommen **vollständige** Annotationen (Rückgabetyp *und*
alle Parameter); die Tk-/UI-Schicht bleibt bewusst unannotiert (Widgets werden
mit `None` initialisiert und später gesetzt — s. die Pyright-Begründung in
`pyproject.toml`). Festgenagelt wird das über eine Whitelist in
**`tests/test_type_annotations.py`**: was einmal annotiert ist, bleibt es, und
die Liste wächst pro PR mit (#72).

Ein Linter-Gate ginge dafür **nicht**: `reportMissingParameterType` lässt sich
nur global oder per `executionEnvironments` scharf schalten, und die sind
verzeichnisgebunden — die Tk-freien Module liegen aber flach in `src/` neben
`ui.py`/`theme/`. Ein Modul in die Whitelist einzutragen ist eine Zusage: die
Annotationen müssen **richtig** sein, eine falsche ist schlimmer als keine.

**Dieselbe Whitelist schaltet `reportOptionalMemberAccess` wieder an** (Xveyn#143).
Das Projekt hat die Regel wegen der Tk-Schicht aus; jedes Whitelist-Modul trägt
deshalb die Zeile `# pyright: reportOptionalMemberAccess=true` — eine
Direktive in der Datei braucht kein Verzeichnis, `standard` allein brächte hier
nichts (gemessen: dieselben Treffer wie `basic`). `reportAttributeAccessIssue`
bleibt bewusst eine Warnung: fast alles dort sind Windows-APIs (`winreg`,
`windll`), die auf dem Linux-Runner unbekannt sind. Ein Modul in die Whitelist
aufzunehmen heißt also auch, die Zeile zu setzen und die Treffer zu beheben;
der Test verlangt sie.

### Harte Behauptungen dieser Datei sind Assertions (Xveyn#110)

Einige Stellen hier nennen **exakte** Werte, die woanders im Repo noch einmal
stehen: die Required-Check-Liste, der Mutex-String aus `installer.iss`, die
Spanne der Test-Matrix, die beiden Tool-Pins der Workflows und die zwei
Schema-Konstanten. Solche Doppelungen driften lautlos — auffallen würde es
erst dem, der sich darauf verlässt. **`tests/test_claude_md_claims.py`** hält
sie deshalb gegen den Code.

Der Test ist eine **Ratsche gegen künftige Drift**, kein Bugfix: die Messung
in Xveyn#109 fand über ~180 maschinell prüfbare Referenzen keine einzige echte
Drift. Warum ein Test und kein eigener CI-Job: dasselbe Muster wie
`test_catch_all_handlers.py` und `test_type_annotations.py` — dokumentierte
Konvention als Assertion, läuft in der bestehenden Matrix mit, reine stdlib.

Drei Dinge, die beim Ändern dieser Datei zu wissen sind:

- **Die Erwartungswerte werden aus dieser Datei geparst**, nicht im Test
  kopiert — sonst prüfte er seine eigene Kopie. Wer eine der genannten
  Behauptungen **umformuliert**, macht den Test rot: das Muster im Test
  gehört dann nachgezogen. Wer sie **entfernt**, entfernt auch die Assertion.
- **Ein gescheiterter Parser ist rot, nicht grün.** Ein Test, der seine
  Erwartung nicht mehr findet und deshalb schweigt, prüft nichts mehr.
- **Zahlen mit „rund" werden mit Toleranz geprüft**, nicht auf Gleichheit —
  sonst würde die Größenordnung im Text zur Wartungslast bei jedem neuen
  Handler.

Die `.spec`-Behauptung prüft die **versionierten** Dateien, nicht das
Dateisystem: PyInstaller legt die Datei bei jedem Build im Root ab
(`.gitignore` führt sie), ein Dateisystem-Check wäre auf jeder Entwickler-
Maschine dauerhaft rot und in der CI grün.

### Getestet wird Logik, nicht UI (entschiedene Scope-Grenze)

Tk-gebundener Code — Dialog-Aufbau, Grid-Rendering, Event-Bindings — wird
**nicht** automatisiert getestet, auch nicht per `xvfb`. Die Gegenmaßnahme ist
nicht der UI-Test, sondern der **Zuschnitt**: Verhalten wird konsequent Tk-frei
in pure Module gezogen (`time_utils`, `sync`, `workweek`, `weekly_limit`,
`pause_requirement`, `reminders`, `send_reminder`, `*_task`-Kerne der Dialoge)
und dort getestet. Wer ein Feature baut, dessen Logik nur im Widget lebt, hat
sie am falschen Ort — nicht einen fehlenden UI-Test.

Das ist eine **getroffene Entscheidung**, kein Rückstand: Audit-Finding M16
(im Sammel-Issue margenheld/Zeiterfassung#131 abgehakt) und dessen Verfeinerung
margenheld/Zeiterfassung#148 (geschlossen) sind mit genau dieser Begründung erledigt. Was
das kostet und was stattdessen greift, steht in
[`docs/known-limitations.md`](docs/known-limitations.md). Neue Specs müssen M16
nicht mehr als „offen" führen — der Verweis lautet auf diese Grenze.

## Struktur

> Detaillierte Architektur-Referenz (Schichten, App-Komponenten, Verträge,
> Threading-Modell): **`src/CLAUDE.md`** — bei Verantwortlichkeits-Änderungen
> mitpflegen.

- `src/main.py` — Einstiegspunkt, **reiner Bootstrap**; baut `Tk`-Root, instanziert `Storage`/`Settings`/`App`, behandelt `--minimized`. Fachliche Sync-Flows gehören nach `sync_runtime.py` (R1, margenheld/Zeiterfassung#181 bzw. Xveyn#49). Der Aufbau bis zur Mainloop steht in `_start`; Einstellungen und die fünf Stores, deren Fehler den Start verhindert, öffnet er über `_retry_once` (nach einem `OSError` ein zweiter Versuch nach 1,5 s, #629). Scheitert er (oder schon `get_base_path`), meldet `_report_startup_failure` das nativ und beendet mit Exit-Code 1 (#620): die Meldung auf einem eigenen verborgenen Root, ohne Protokoll mit dem Ende des Tracebacks. Den Single-Instance-Port gibt es vorher frei, solange noch kein Fenster gebaut war; danach können lokale API, Handy-Instanz und Tray laufen, dann bleibt er belegt, bis die Meldung bestätigt ist. Ein schon gebautes Fenster zerstört `_start` vorher selbst, samt seiner Timer
- `src/startup_failure.py` — Text der Meldung bei gescheitertem Start (#620), Tk-frei: Datei (der Temp-Name eines Schreibers als die Datei, die er ersetzen wollte), Ordner und Grund, sonst Fehlerart und Text, gekürzt; den Protokollpfad nur, wenn wirklich eines geschrieben wird (`logging_setup.active_log_file`)
- `src/ui.py` — Tkinter-GUI; `App` ist schlanker Koordinator über `GridRenderer`/`BackgroundTaskRunner`/`SyncOrchestrator`/`UpdateBanner`/`UpdateCoordinator` (siehe `src/CLAUDE.md`)
- `src/grid_renderer.py` — `GridRenderer`: Monats-/Wochenansicht, Zellen, Tooltips der Zellen, Fenstergeometrie (`repin_geometry`); `src/background_tasks.py` — `BackgroundTaskRunner`, der eine Thread-Helfer (`run`) samt Start-Tasks; `src/sync_orchestrator.py` — `SyncOrchestrator`, Bedienung des Drive-Syncs (Status, Fehler, Quit-Push); `src/update_banner.py` — `UpdateBanner` über dem Kalender. Verträge der vier: `src/CLAUDE.md`, „Die fünf App-Komponenten“
- `src/dialogs/` — Modal-Dialoge; Beschreibung, Verträge und Reihenfolge der Settings-Tabs in `src/CLAUDE.md`, Abschnitt „Dialoge“. Module: `entry_dialog` (Tages-Dialog; der Knopf „Krank melden“ öffnet den Krankheits-Dialog), `sick_dialog` (Krankheit eintragen und verwalten; `src/sick_view.py` trägt die Anzeigetexte), `slot_rows` (Slot-Zeilenliste; jede Ist-Zeile trägt ein Notizfeld mit Vorschlägen, die Reservierung keines), `category_dialog` (Kategorien samt Standardzeiten; die Reihenfolge der Liste ordnen ▲/▼, gespeichert wird in Zeilenreihenfolge, sie gilt in der Auswahl der Dialoge und am Handy; „Speichern“ ist erst aktiv, wenn sich etwas ändern würde, `rows_changed`), `conflicts_dialog` (Sync-Konflikte; die gewählte Karte reicht ihre Notizen über `conflict_view.entry_choice` an `sync.resolve_conflict`), `date_row` (Tag/Monat/Jahr-Widget), `period_picker` (Zeitraum-Auswahl mit Vorschau; der Schalter „Nach Notiz aufschlüsseln“ erscheint nur, wenn der Bestand eine Notiz hat, der Schalter „Krankheit ausweisen“ nur mit einem Krankheitstag mit Minuten > 0 im Bestand; ob Krankheit mitgeht, entscheidet für Senden und Export `report_sick_days`), `send_dialog` + `send_task` (Versand, Worker-Kern Tk-frei), `export_dialog` + `export_task` (PDF-Export), `share_dialog` + `share_task` (Teilen), `import_dialog` (Import), `mail_task` (gemeinsamer Fehler-Klassifikator der Mail-Kerne), `smtp_dialog`, `webhook_dialog`, `vacation_dialog` (Urlaub verwalten), `scopes_dialog` (gewährte OAuth-Scopes), `mobile_pair_dialog` (Koppel-Dialog Handy), `removal_dialog` (Rückfrage „Zeiterfassung entfernen“), `privacy_dialog` (Datenschutzhinweise, Einstellungen → App), `settings_dialog/` (Paket, ein Modul je Tab)
- `src/json_store.py` — gemeinsame Mechanik der lokalen JSON-Stores und einziger Ort der beiden Regeln N1 (`atomic_write_json`: fsync vor `os.replace`) und N4 (`load_json_or_quarantine`: korrupte Datei nach `.corrupt-<stamp>` statt stillem Verwerfen). Neue Stores nutzen die beiden Funktionen, statt die Mechanik zu kopieren. Dazu die Reparatur beim Laden (`LoadRepair`, #486: erst sichern, dann zurückschreiben, ohne Sicherung nie schreiben), die `Storage`, `ReservationStore`, `VacationStore` und `SickStore` teilen
- `src/storage.py` — JSON-Persistenz der Zeiteinträge (Schlüssel: ISO-Datum). Gelesen wird nur bereinigt (`sanitize_slot`), eine beschädigte Datei wird beim Laden mit Sicherung repariert (s. `src/CLAUDE.md`). Die Slot-Notiz (Xveyn#519) liegt auf der Platte am Eintrag (`notes`), `get`/`get_all` liefern sie als `notiz` am Slot (App-Form, s. `src/slot_notes.py`)
- `src/settings.py` — Benutzereinstellungen mit Defaults
- `src/report.py` — HTML-Mail und PDF (dark/light Theme), gruppiert pro ISO-Kalenderwoche; `xhtml2pdf`-Import ist **lazy** in `generate_pdf` (siehe Tests/CI). Die Notiz steht in der Kategorie-Zelle („Montage · Kunde Mustermann“, keine neue Spalte); `note_breakdown` hängt in „Summe je Kategorie“ Unterzeilen je Notiz an (nur zusammen mit `category_breakdown`, Summen in Minuten, „(ohne Notiz)“ zuletzt)
- `src/mail.py` — Gmail-API-Wrapper (OAuth2, `token.json` / `credentials.json`)
- `src/drive.py` — Google-Drive-API-Wrapper für den Multi-Device-Sync (`appDataFolder`, Scope `drive.appdata`)
- `src/token_store.py` — lädt/speichert die OAuth-Credentials (#101). `token.json`
  bleibt am bisherigen Ort liegen — Speichern behält den Ort bei, umziehen darf
  nur `secret_migration`. Im Schlüsselbund-Modus trägt die Datei nur noch den
  Schlüssel (`refresh_token_key`), nicht den Refresh-Token selbst. Scheitert
  dort das Schreiben in den Schlüsselbund, landet der Token vollständig in der
  Datei, **der Schlüssel bleibt aber stehen** (ohne `refresh_token_location`):
  unter ihm liegt noch der alte Eintrag, und nur so finden ihn der nächste
  Umzug, `oauth_utils.forget_token` und `--forget-secrets` wieder. Eine Datei
  ohne Schlüssel wird unverändert byte-gleich zu `write_token` geschrieben.
  Speichern, Umzug und `forget_token` laufen unter `TOKEN_LOCK` (liegt in
  `oauth_utils`, hier re-exportiert); `load_credentials` nimmt ihn bewusst
  nicht, liest aber nach einem `ValueError` einmal neu, falls der Umzug die
  Datei gerade umgeschrieben hat
- `src/oauth_utils.py` — gemeinsame OAuth-Helfer der Google-Wrapper, ohne Fremdbibliothek: `TOKEN_LOCK`, der Schreibpfad `write_token_json` (gehärtet über `secure_file`), `forget_token` (Datei und Schlüsselbund-Eintrag), Scope-Upgrade-Erkennung und die Fehlertexte `REAUTH_REQUIRED_MSG` (Anmeldung erforderlich) bzw. `KEYRING_UNAVAILABLE_MSG` (Schlüsselbund nicht erreichbar). `run_consent_flow` ist der einzige Aufruf der Browser-Anmeldung: Zeitlimit 5 Minuten bis zur Rückmeldung des Browsers, abgelehnt oder abgelaufen wirft `ConsentAborted` (themed, ohne Traceback)
- `src/sync.py` — Sync-Engine (pure Logik: LWW-Merge der Entries/Settings, Konflikterkennung); importiert `SYNCED_SETTING_KEYS` aus `settings.py` (Single Source of Truth, nicht hier neu definieren); `validate_remote_doc` prüft ein Remote-Doc auf die Merge-Invarianten vor dem Merge (Audit M5)
- `src/sync_runtime.py` — Sync-/Kompaktierungs-/Reconcile-**Runtime**: `run_pull_in_background`, `run_push_blocking`, `run_compaction_blocking`, `run_calendar_reconcile`, `run_vacation_purge`. Die Flows über der Engine `sync.py`; Google-Wrapper lazy in den Funktionen (CI). Aufrufer: `main.py`, `sync_orchestrator.py`, `background_tasks.py`, `tab_google.py`
- `src/sync_journal.py` — Crash-Recovery für `sync.apply_merged_doc` via Write-Ahead-Journal (`sync-apply.journal`); beim Start holt `recover_pending_apply` einen abgebrochenen Apply nach (Audit M6), per `sync.merge` statt durch Ersetzen: was seither erfasst wurde, bleibt (#638)
- `src/sync_history.py` — persistenter „hat je gesynct/abgeglichen"-Marker (`sync_history.json`, write-once, stdlib-only); vetoed den N6-Startup-Sweep gegen einen settings.json-Reset (M4), damit ein gesyncter Rechner nicht fälschlich seine Tombstones verliert (Resurrection)
- `src/conflicts_store.py` — lokale JSON-Persistenz der Sync-Konfliktliste
- `src/share.py` — Export/Import von Arbeitszeiten als Share-JSON (Teilen per Mail-Anhang). Der Export projiziert ausdrücklich auf die vier Slot-Felder: `notiz` verlässt die App hier nie, die Datei bleibt v3
- `src/share_message.py` — die Mail zum Teilen (R10): Betreff, HTML-Body und
  Anhangsname aus Häkchen, Absender, Zeitraum und `exported_at`. Tk-frei; trägt
  für den Teilen-Weg die `<meta charset="utf-8">`-Pflicht (s. „UTF-8 im
  Mail-Pipeline") und escapet den Absendernamen im HTML wie `report.py`
- `src/webhook.py` — pure Logik des Webhook-Versands (Tk-frei, stdlib-only; der Slot trägt `notiz` nur, wenn sie nicht leer ist, ohne Notiz ist das Dokument bitgleich zu vorher, kein Schema-Bump):
  URL-Regel (https außerhalb des lokalen Netzes), Auth-Header, HMAC-Signatur,
  JSON-Dokument (`kind: zeiterfassung-report`, Slot-Shape wie Share v3),
  Request-Body (JSON / PDF / multipart), POST (folgt **keinem** Redirect) und
  eigener Fehlerklassifikation. **Eigener** Klassifikator statt
  `mail_task.classify_mail_error`: der kennt nur `filenotfound`/`offline`/
  `error`, während der Webhook-Pfad `auth`/`notfound`/`redirect`/`client`/
  `server` unterscheiden muss. Ohne den HTTPError-Zweig käme jede
  HTTP-Fehlerantwort als *unerwarteter Fehler mit Traceback* beim Nutzer an
  statt als „Der Server hat mit 500 geantwortet". `PAYLOAD_SCHEMA_VERSION`
  steht seit dem Urlaubs-Feature auf `2`: das Dokument trägt zusätzlich
  `vacation` (`{ISO: minutes}` der Urlaubstage im Berichtszeitraum, oder
  `null` ohne Häkchen) und `vacation_minutes` (Summe daraus, `0` ohne
  Urlaub) — ohne gesetztes Häkchen bleiben beide Felder auf ihrem Leerwert,
  ein bestehender Empfänger läuft also unverändert weiter. Beide Werte sind
  über `absence.cap_by_worktime` gekappt wie in Mail-HTML und PDF (s.
  „Urlaub"): ein Empfänger, der `total_minutes` und `vacation_minutes`
  addiert, bekommt für einen Kalendertag nie mehr Stunden, als er hat. Die
  Shape ändert sich dadurch nicht — **kein** Schema-Bump. Mit dem Häkchen
  „Krankheit ausweisen“ kommen `sick` und `sick_minutes` dazu (gekappt, Krankheit
  gewinnt gegen Urlaub); auf dem Draht stehen sie wie alle Schlüssel in der
  Reihenfolge von `sort_keys=True` (`send_task`), nicht an einer festen Stelle.
  Ohne das Häkchen fehlen beide Schlüssel und das Dokument ist bitgleich zu
  vorher, die Version bleibt `2`.
- `src/webhook_store.py` — gerätelokaler Store der Webhook-Konfiguration
  (`webhooks.json`). Enthält Konfiguration **und** Secrets und wird deshalb wie
  `token.json` gehärtet geschrieben; reist bewusst **nicht** per Drive-Sync. Eine kaputte Datei
  geht in Quarantäne, die Secret-Felder der Kopie werden geschwärzt (#604).
- `src/webhook_secrets.py` — Webhook-Secrets im Schlüsselbund (#101), das
  SMTP-Muster auf `webhooks.json` übertragen: `auth.value`/`auth.secret`
  wandern in den Schlüsselbund, im Datensatz bleibt `auth.secret_location =
  "keyring"`. `persist` legt das Secret ab und liefert zusätzlich einen
  eventuell abzuräumenden alten Schlüssel — abgeräumt wird der aber erst vom
  Aufrufer **nach** `store.save`, sonst zeigte der Datensatz bei einem
  gescheiterten Schreibvorgang auf einen bereits gelöschten Eintrag. Ablegen
  und Speichern laufen unter `SECRETS_LOCK`, den auch der Start-Umzug nimmt;
  der Dialog-Kern ist `save_with_secret` (Xveyn#173), der einen inzwischen
  gelöschten Webhook nicht wieder anlegt
- `src/mime_message.py` — Aufbau der Mail-Nachricht, gemeinsam für Gmail-API
  und SMTP. Hier liegen **zwei der drei** UTF-8-Pflichten (MIMEText-Charset,
  Betreff-Header) und die Steuerzeichen-Abwehr gegen Header-Injection
  (Audit N11) — jeweils genau einmal; `mail.send_email` und `smtp.send` bauen
  ihre Nachricht beide hierüber
- `src/smtp.py` — SMTP-Versand (`smtplib`/`ssl`), Verbindungstest ohne Mail
  und **eigene** Fehlerklassifikation (`auth`/`recipient`/`tls`/`server`/
  `offline`). Eigener Klassifikator wie bei `webhook.py`: die drei Kinds aus
  `mail_task` würden jede Serverantwort zu „unerwarteter Fehler mit
  Traceback" verschmelzen. TLS immer mit Zertifikatsprüfung, und
  **fail-closed**: ein unbekannter `security`-Wert wirft, statt still
  unverschlüsselt zu verbinden
- `src/smtp_store.py` — gerätelokaler Store der SMTP-Konten (`smtp.json`),
  Mechanik wie `webhook_store.py`; prüft `security` schon beim Laden. Reist
  **nicht** per Drive-Sync. Fasst den Schlüsselbund nicht an — das Secret
  eines gelöschten Kontos räumt der Aufrufer ab
- `src/mobile_pairing.py` — Kopplungscode (28 Zeichen, ≈139 Bit, zugleich Schlüsselmaterial der Kopplung) und Gerätetoken der Handy-Erfassung per PWA (#221): rein, ohne I/O, Uhr als Parameter; Fremddaten vom Handy werden normalisiert (s. `src/CLAUDE.md`). `PairingSession.try_open` benutzt den Code, statt ihn zu vergleichen (der Code steht nie im Netz); der Datensatz trägt `last_seq` (Replay-Schutz)
- `src/mobile_store.py` — gerätelokale Datei `mobile_devices.json` der gekoppelten Handys (nur Token-**Hashes** und der Zähler `last_seq`, kein Geheimnis; reist nicht per Drive-Sync); Mechanik und eigener Lock wie `smtp_store.py`, aber ohne ACL-Härtung — sie wird bei jedem Abgleich geschrieben. Die Geräteschlüssel stehen **nicht** hier, sondern in `mobile_keys.py`
- `src/mobile_crypto.py` — Ende-zu-Ende-Verschlüsselung der Handy-Erfassung (#249), Tk-frei, ohne I/O: AES-256-GCM und HKDF-SHA-256 (`cryptography`, gepinnt), Umschlag `{v: 2, seq, n, c}`, AAD aus Richtung, Methode, Pfad, Geräte-ID und Zähler, Anfrage- und Antwortschlüssel getrennt, je Nachricht zufällige Nonce. Gleichlauf mit `pwa/crypto.js` hält `pwa/test/fixtures/crypto-vectors.json`; **wer eine Konstante, die AAD oder die Ableitung ändert, ändert beide Seiten und erzeugt die Vektoren neu**
- `src/mobile_keys.py` — Geräteschlüssel `k_dev` der Handy-Erfassung (#249): OS-Schlüsselbund (`mobile:<device_id>`), Datei `mobile_keys.json` nur als Fallback (gehärtet über `secure_file.write_secret_json`, 0600/ACL) und als Ablage der **Orte**. `get` liest nur den Speicher-Cache — ein Schlüsselbund-Zugriff blockiert bis zum 30-s-Watchdog und darf nie unter der Gerätesperre oder in einem Server-Thread laufen; `load`/`migrate`/`remove`/`retain` blockieren und laufen nur im Worker (`MobileService._maintain_keys`). Koppeln legt den Schlüssel zuerst in die Datei, `migrate` zieht ihn danach in den Schlüsselbund (Zurücklesen vor dem Umschreiben, Muster `secret_migration`); `secret_migration.forget_all` räumt `mobile:<id>` bei der Deinstallation ab
- `src/mobile_sync.py` — fachlicher Kern von `POST /v1/sync` der Handy-Erfassung (#221): `parse_request` prüft den Body (Fremddaten, Regeln der lokalen API), `perform_sync` merged das Handy als `local` über `sync.merge` und wendet über `sync_journal` an, `build_response` baut Lesefenster und Konflikte und trägt additiv (`PROTOCOL` bleibt 2, #288) `defaults` (`build_defaults`: Wochentag-Standards, Pause und `category_times` der bekannten Kategorien, bereinigt) und `desktop` (`desktop_info`: Name, Version, Plattform; nur im verschlüsselten Abgleich, nicht im Klartext-Ping); dazu der Einstellungs-Teil (`settings`: `categories`/`category_times` vom Handy, Merge über `sync.merge`, Antwort nach dem Anwenden). Ebenso additiv die Krankheitstage: `sick` in der Anfrage (`mobile_sick`, die fehlenden Minuten rechnet der Desktop vor dem Merge), in der Antwort die Fähigkeit `sick_days: true` und der Block `sick`, beides nur mit Krankheits-Store (`MobileContext.sick_store`). Tk-frei; Token und Gerätedatensatz gehören der Route (s. `src/CLAUDE.md`)
- `src/mobile_sick.py` — Krankheitstage im Handy-Abgleich, Tk-frei, ohne I/O: `parse_sick` prüft den Teil `sick` der Anfrage als Fremddaten (`{modified_at, deleted, minutes?}`, Minuten 0–1440 oder fehlend, unbekannte Felder abgelehnt; Meldung `Krankheit <Datum>: …`, daraus macht `mobile_sync` `422 invalid_entry`), `fill_minutes`/`phone_records` bauen die Datensätze des Handys (ohne Minuten: die des lebenden Desktop-Tags, sonst `sick_plan.prefill` je Folge in Datumsreihenfolge wie im Dialog; unveränderte Tage und Tombstones für Tage, die der Desktop nicht kennt, bleiben weg (der Desktop-Datensatz behält Stempel und Gerät, kein Gesundheitsdatum reist ohne Anlass mit dem Drive-Sync); Stempel auf `last_pull_at + 1 s`; Ist-Zeiten und Reservierungen derselben Anfrage zählen in der Vorbelegung mit, `prefill_entries`/`prefill_reservations`), `keep_phone_deletions` hält eine Löschung des Handys unter dem Watermark, `check_block_length` lehnt Handy-Tage ab, die einen Block über 366 Tage wachsen lassen (wie Dialog und API), `build_sick` den Block der Antwort. Loggt nichts (Gesundheitsdaten)
- `src/mobile_reservations.py` — Reservierungen im Handy-Abgleich: `parse_reservations` prüft den Teil `reservations` der Anfrage als Fremddaten (bis heute + 365, vergangene Tage entfallen, Slot-Regeln der Ist-Zeiten, nie `gcal_event_id`/`send_reminder_minutes`; `pause` optional, fehlt sie, erbt sie `reservations.inherit_pause` nur bei gleichem Index und gleichem `start`/`end`), `build_reservations` baut das Antwortfeld aus dem Store (`pause` immer, die Fähigkeit `reservation_pause` steht in der Sync-Antwort, `PROTOCOL` bleibt 2), `day_stamps` die gespeicherten Stempel je Tag (`stored_stamps`: ein Stempel darf höchstens 15 Minuten nach dem späteren Wert aus Desktop-Uhr und gespeichertem Stempel liegen, #565). Tk-frei; der Merge selbst ist `ReservationStore.merge_phone`, das Gegenstück in der PWA `pwa/reservations.js`
- `src/mobile_settings.py` — Einstellungen im Handy-Abgleich: `parse_settings` prüft den Teil `settings` der Anfrage als Fremddaten (nur `categories`, `category_times` und `slot_order_mode` — eines der Modi aus `slot_order.MODES` —, Grenzen für Anzahl, Namen, Uhrzeiten und Pause, `check_times_names`), dazu die Bereinigungs-Helfer (`clock`, `pause`, `clean_category_times`) für die Standardzeiten der Antwort. Tk-frei; Gegenstück der PWA ist `pwa/categories.js`; den Merge macht `sync.merge`
- `src/mobile_reminders.py` — Erinnerungen auf dem Handy (#331), Tk-frei: `build_block` baut den Block `reminders` der Abgleich-Antwort (immer vorhanden, ausgeschaltet leer; Reservierungs-Minuten, Sende-Zeitpunkte der nächsten 62 Tage aus `send_reminder.upcoming_send_times`), `parse_push` liest das Relay-Geheimnis der Anfrage als Fremddaten, `phone_covers` entscheidet, ob ein Desktop-Toast entfallen darf (nur mit Sicherheit). Gegenstück der PWA: `pwa/reminders-plan.js`; Vertrag `pwa/test/fixtures/reminders-contract.json`
- `src/mobile_relay_codec.py` — Codec des Relay-Abgleichs (#358), Tk-frei, ohne I/O: Nachrichtenrahmen der Box (`put`/`slot`/`ok`), Nutzlast `{v, path, token, envelope}` bzw. `{v, status, seq, n, body}` (`n` = zurückgegebene Nonce der Anfrage) mit Größenwächter (gesendet höchstens `MAX_FRAME` = 256 KiB, empfangen bis `MAX_RECEIVE_FRAME` = 1 MiB, #538; `FrameTooLarge`, Ersatzantwort `encode_too_large_response` = `413 response_too_large`), Kopplungs-Link `#relay=…` und `should_answer`. Gegenstück `pwa/relay-frame.js`; den Gleichlauf hält `pwa/test/fixtures/relay-frames.json`
- `src/mobile_relay_store.py` — Relay-Geheimnisse der gekoppelten Handys (`mobile_relay.json`, #331): gehärtet über `secure_file.write_secret_json`, nur bei einer Änderung geschrieben (nie je Abgleich), eigener Lock; Datei in `removal.CREDENTIAL_FILES`, `installer.iss` und `.gitignore`
- `src/mobile_box_store.py` — Box-Geheimnisse der Handy-Erfassung über den Relay (`mobile_box.json`, #358): ein offenes Geheimnis beim Koppeln (`open_pending`/`bind`) und je Gerät eines, gehärtet über `secure_file.write_secret_json`, nur bei einer Änderung geschrieben, eigener Lock, reist nicht per Drive-Sync, getrennt vom Push-Speicher `mobile_relay.json`; Datei in `removal.CREDENTIAL_FILES`, `installer.iss` und `.gitignore`
- `src/pwa_constants.py` — `PWA_ORIGIN`/`PWA_URL` der gehosteten Handy-PWA an einer Stelle, ohne Importe aus `src` (Routenebene und Relay-Codec teilen sie)
- `src/box_relay.py` — `delete_box(secret)`: löscht die Box eines Handys am Relay (`DELETE /v1/box`), best effort, wirft nie, Tk-frei und stdlib-only; Aufrufer: `relay_service` und `secret_migration.forget_relay` (Entfernen, Deinstallation)
- `src/relay_adapter.py` — `RelayAdapter.handle`: beantwortet die Nutzlast einer Relay-Anfrage über `mobile_routes.dispatch` (jede Antwort trägt `n`, `seq <= last_seq` und `409 replay` bleiben ohne Antwort, die Kopplungsantwort wird kurz zwischengespeichert); Tk-frei, ohne I/O, von `relay_service` verdrahtet (Details in `src/CLAUDE.md`)
- `src/ws_client.py` — WebSocket-Adapter zum Relay (#358): die einzige Stelle der Bibliothek `websockets` (gepinnt, sync-Client), `connect(secret, have)` → `Socket`; übersetzt jede Bibliotheksausnahme mit festem Text (das Box-Geheimnis steht nie in Log oder Meldung), eigener Logger auf WARNING, harter Abbruch hängender Verbindungen
- `src/relay_link.py` — Verbindungsschicht zum Relay (#358): je Box ein Leser-Thread, ein gemeinsamer Arbeits-Thread (nacheinander, „neuester gewinnt“), Heartbeat, Backoff, Schließcodes `replaced`/`wiped`/1008; Tk-frei, kennt keine App. Thread-Regeln in `src/CLAUDE.md`, „Threading-Modell“
- `src/relay_service.py` — Regeln und Lebenszyklus über dem Link (`apply`/`shutdown`/`reopen` wie `MobileService`): welche Boxen verbunden sind, Binden des offenen Geheimnisses, Abräumen, Löschen ersetzter Boxen; von `ui.App` an denselben drei Stellen wie die Handy-Instanz beendet. Oberfläche: „Über Relay koppeln“ im Reiter „Mobil“ (`tab_mobile`) und der Koppel-Dialog im Modus „relay“ (`mobile_pair_dialog`)
- `src/mobile_box_cursor.py` — `have` je Box, dauerhaft in `mobile_box_cursor.json` (nur Hashes, kein Geheimnis; Datei in `removal.py`, `installer.iss` und `.gitignore`)
- `src/push_relay.py` — spricht den Push-Relay an: räumt beim Widerruf eines Geräts, beim Entfernen der App und bei der Deinstallation dessen Objekt ab (`delete_device`, `DELETE /v1/device`; `PUSH_IDLE_DAYS` ist die Frist, nach der es am Relay von selbst verfällt) und schickt die Testbenachrichtigung aus Einstellungen → Mobil (`send_test`, `POST /v1/test`, liefert genau eine Art wie `ok`/`gone`/`too_soon`/`unknown_route`; die Texte dazu stehen in `tab_rules.test_push_text`). Beides best effort, wirft nie, loggt das Geheimnis nie; `RELAY_URL` muss zu `pwa/relay-client.js` passen (ein Test hält beide zusammen)
- `src/keyring_store.py` — Passwörter im OS-Schlüsselbund, mit Datei-Fallback
  wenn keiner verfügbar ist. `import keyring` lazy in den Funktionen (CI),
  und **jeder Zugriff hinter einem 30-s-Watchdog**: `keyring` ruft auf Linux
  `collection.unlock()` ohne Timeout, und ein hängender Worker bedeutet, dass
  `BackgroundTaskRunner` `on_done` nie ruft. `get_secret` liefert `None`, wenn
  sich das Vorhandensein eines Passworts nicht ermitteln ließ (Timeout/Fehler
  ohne lokale Fallback-Kopie) — Aufrufer dürfen sich damit nicht anmelden.
  `delete_secret` und `remove` liefern, ob der Eintrag danach fehlt (auch: fehlte schon;
  nach einem Fehler entscheidet ein Nachlesen), `False` heißt „kann stehen geblieben sein“ (#605).
  Daneben, unverändert an den SMTP-Funktionen (#101): `put`/`fetch`/`remove`
  für schlüsselbasierte Secrets (Token, Webhooks) — jeder Eintrag unter einem
  **eigenen** Service-Namen (`service_for(key)`), nicht dem gemeinsamen
  `SERVICE` der SMTP-Konten, weil WinVaultKeyring mehrere Nutzernamen unter
  einem Service nicht threadsicher umschichtet. Ein Prozess-Cache (`_known`)
  spart unveränderte Schreibzugriffe; fehlt ein Schlüssel darin (erstes `put`
  nach dem Start), liest `put` zuerst und schreibt nur bei abweichendem Wert —
  unter macOS wird aus Löschen-und-neu-Anlegen so ein Lesen. Hängt schon
  dieses Lesen bis zum Watchdog, gibt `put` ohne Schreibversuch auf (sonst
  zweimal 30 s pro Eintrag). `fetch` füllt den
  Cache **nie** und liest immer direkt: ein extern gelöschter Eintrag fällt
  beim nächsten Laden auf (→ neu anmelden) und verwirft dabei den Cache
- `src/topmost_relief.py` — hebt „Immer im Vordergrund" kurz auf, solange ein
  Schlüsselbund-Zugriff länger als 300 ms läuft (Xveyn#186): der Passwort-Dialog
  des Systems (KWallet/GNOME Keyring) liegt sonst **unter** dem `-topmost`-Hauptfenster,
  man sieht ihn nicht, und nach dem 30-s-Watchdog gilt das Secret als nicht
  lesbar. Tk-frei, Zeitplanung und Setzen des Attributs kommen als Callables
  herein; `keyring_store` meldet über `set_activity_hook` nur den Übergang
  „erster Zugriff beginnt" / „letzter ist fertig" (mehrere Worker greifen
  gleichzeitig zu), die App (`ui.py`) übergibt per `_marshal_to_ui` an den
  UI-Thread. `App._apply_always_on_top` fragt `effective()`, damit ein Speichern
  der Einstellungen mitten im Prompt das Topmost nicht zurückholt; das
  Tooltip-Fenster folgt dem tatsächlichen Zustand des Hauptfensters. Betrifft
  Linux (macOS-SecurityAgent liegt auf dem Shielding-Level über Tk-Fenstern,
  Windows fragt nicht); andere verdeckte Fenster (Task Manager) löst das **nicht**
  — Topmost heißt, über allen Nicht-Topmost-Fenstern zu liegen.
- `src/secret_migration.py` — zieht beim Start Klartext-Secrets in den
  Schlüsselbund (Token, Webhooks) und liefert den Uninstaller-Weg zurück
  (`forget_all`, s. `installer.iss`). Idempotent bei jedem Start geprüft, kein
  Versionsvergleich: pro Secret in den Schlüsselbund schreiben, zurücklesen,
  nur bei Übereinstimmung die Datei umschreiben — jeder Abbruch davor lässt die
  Datei gültig, der nächste Start holt nach. Trägt `token.json` schon einen
  `refresh_token_key` (Datei-Fallback), nimmt der Umzug denselben Schlüssel
  statt eines neuen; `forget_all` räumt jeden Schlüssel ab, den die Datei
  trägt, unabhängig von `refresh_token_location`, und liefert die Zahl der Einträge, die stehen
  geblieben sein können (#605). `forget_relay(base_path)` löscht am Relay
  die Boxen der Handy-Erfassung (`box_relay.delete_box`) und danach die Push-Geräte
  (`push_relay.delete_device`, #606; bei nicht erreichbarem Relay ohne zweite Wartezeit) und
  liefert die Zahl der nicht gelöschten und der Push-Geräte überhaupt (`RelayCleanup`);
  `forget_all(relay=…)` ruft es mit.
  Einmaliger Hinweis danach
  (`ui.App._on_secrets_migrated`, Dialog/Toast/Log je nach Fenstersichtbarkeit)
- `src/removal.py` — „Zeiterfassung entfernen" (macOS/Linux, #50): Dateilisten
  (Spiegel von `installer.iss`, `tests/test_removal.py` hält sie zusammen),
  `plan_removal`/`run_removal`/`execute_removal` (**wirft nie** — `on_done` des
  Runners feuert bei einer Exception nie) und die Hinweise für den Abschluss.
  Reihenfolge: Schlüsselbund (nennt nicht gelöschte Einträge, #605) → Relay-Boxen und Push-Geräte (`RELAY_STEP`, `secret_migration.forget_relay`,
  best effort; nicht gelöschte Boxen verfallen nach 14 Tagen, Push-Geräte nach 90 ohne Aktualisierung, der
  Schritt nennt ihre Zahl und, sobald es Push-Geräte gab, was am Handy zu tun ist: die Web-App meldet sich
  sonst beim nächsten Zeitplan neu an) → Autostart/Menüeintrag → Zugangsdaten →
  (nur mit Häkchen) Nutzerdaten, `settings.json` zuletzt → Datenordner nur
  wenn leer. Die App löscht ihre Programmdatei nicht, sie nennt sie
  — außer unter macOS App Translocation (`is_translocated`): der Pfad dort ist
  schreibgeschützt und unbekannt, der Hinweis bleibt allgemein.
  Eintrittspunkt `ui.App.remove_application`: `RemovalState.begin` nimmt den
  `sync_guard` und gibt ihn nie zurück (läuft ein Sync, bleibt alles
  unangetastet), danach verwirft `_marshal_to_ui` fremde Callbacks, und
  `BackgroundTaskRunner.wait_idle` wartet laufende Jobs ab. Beendet wird ohne
  Sync-Push und ohne Update-Anwendung; der Single-Instance-Port bleibt bis
  zum Schluss belegt. **macOS: nur die plist löschen, kein `launchctl
  unload`** — das beendete den per RunAtLoad gestarteten App-Prozess selbst.
- `src/stale_temps.py` — räumt beim Start Temp-Reste abgestürzter Schreibvorgänge im
  Datenordner ab (#572), mit den Mustern aus `removal.py`, aber nur Namen, die ein
  Schreiber auch anlegt (die acht Zeichen von `mkstemp`), und nur Dateien älter als
  `MIN_AGE_SECONDS` (10 Minuten): Skalierungs-Neustart und Beenden geben den
  Single-Instance-Guard frei, bevor die alte Instanz endet. Den allgemeinen Namen
  `tmp????????.tmp` des Journals vor #550 nur, wenn die Datei wie ein Sync-Doc beginnt.
  Tk-frei, wirft keinen `OSError`, das Log nennt nur Anzahlen; aufgerufen in `main.py`
  nach `recover_pending_apply`
- `src/dialogs/smtp_dialog.py` — Anlegen/Bearbeiten eines SMTP-Kontos inkl.
  Verbindungstest
- `src/reservations.py` — Reservierungen (zukünftige Soll-Zeiten, eigenes Konzept
  neben Ist-Zeiten). Slot-Schema `{start, end, kategorie, pause, gcal_event_id,
  send_reminder_minutes}` (`pause`: optionale ganze Minuten, Default 0; der
  Google-Kalender-Termin bleibt brutto, Teilen trägt keine Pause und ein Import
  setzt 0); `send_reminder_minutes` markiert den Slot, an dem die
  Sende-Erinnerung hängt (höchstens einer pro Tag, gerätelokal — der Kalender
  kennt das Feld nicht) und wird in `share.py` bewusst aus dem Share-Doc
  projiziert, weil dessen Validator unbekannte Felder ablehnt.
- `src/reservations_sync.py` — Abgleich der Reservierungen mit einem Google Kalender
- `src/absence.py` — gemeinsamer Zeitraum-Kern von Urlaub und Krankheit, Tk-frei: `date_range`, `holiday_dates`, `apportion_minutes`, `CappedDay`/`cap_by_worktime`/`cap_notice(kind)` (Kappung gegen erfasste Ist-Zeit, Wortlaut je Art), `AbsenceCut`/`cut_absences` („Krankheit gewinnt“ über Urlaub), `cut_for_output` (die eine Entscheidung für Bericht, Webhook, Vorschau und Leer-Prüfung: `sick_days=None` nur die Urlaubs-Kappung, sonst `cut_absences`), `sick_on_vacation_notice` und `format_day_list`. `vacations` und `vacation_plan` re-exportieren die Namen
- `src/vacations.py` — Urlaubsperioden (eigenes Konzept neben Ist-Zeiten und
  Reservierungen). Die **Periode** ist der Record mit Identität
  (`{id: {name, from, to, days: {ISO: minutes}, gcal_event_id, modified_at,
  deleted}}`), die Tagesminuten liegen in ihr; `days` deckt jeden Kalendertag
  von `from` bis `to` lückenlos ab, Wochenenden und Feiertage mit 0. Enthält
  auch die reinen Regeln (`expand_days`,
  `periods_overlap`, `conflicting_days`). Gerätelokal — reist **nicht** per Drive-Sync und steht
  **nicht** im Share-Doc. Ein Tombstone mit `keep_event: true` (ohne Zeitraum) hält nach einer
  Lade-Reparatur nur den Kalendertermin einer verworfenen Periode fest (#621, Regeln in
  `src/CLAUDE.md`).
- `src/vacations_sync.py` — Einwegs-Push der Urlaubsperioden als
  Ganztags-Events in den Google Kalender. Eigener Marker-Wert
  (`zeiterfassung=vacation`), damit der Reservierungs-Reconcile die Events
  serverseitig gar nicht erst sieht. `purge_vacation_events` ist der Weg
  zurück: alle App-Urlaubs-Events löschen und die `gcal_event_id` lokal
  leeren, wenn `vacation_gcal_enabled` abgeschaltet wird
- `src/sick_days.py` — Krankheitstage (`sick.json`, `SickStore` am geteilten
  `data_lock`): je Kalendertag ein Datensatz `{minutes, modified_at, device_id,
  deleted}`, ein Block ist nur die Ableitung aus lückenlosen lebenden Tagen.
  Reist additiv als Bereich `sick` im Sync-Doc (kein Schema-Bump), steht **nie**
  im Share-Doc oder im Google-Kalender. Gesundheitsdaten: Logs nennen höchstens
  Anzahlen
- `src/sick_view.py` — Anzeigetexte der Krankheitstage, Tk-frei: Blockbeschriftung,
  Löschschlüssel `sick:<Anfang>`, Zell-Tooltip (mit Urlaub und Feiertag), Reihenfolge und
  Zeilen der Verwaltung. `src/dialogs/sick_dialog.py` — Krankheits-Dialog (`open_sick_dialog`,
  bearbeitet nur mit ausdrücklich übergebenem `edit_block`) und Verwaltung
  (`open_sick_manager`, Einstellungen → Arbeitszeit → „Krankheit verwalten“)
- `src/sick_plan.py` — Planung der Krankheitstage, Tk-frei:
  Grundlage der Stunden (`sick_hours_basis`: Standardzeit des Wochentags oder
  Durchschnitt der letzten drei Monate), Vorbelegung (ein bestehender lebender
  Krankheitstag im Zeitraum behält seine Minuten, `stored_overrides`), Sperre gegen
  Ist-Zeit und gegen Urlaub über Krankheitstagen, Hinweise (Sechs-Wochen-Grenze über den
  Block nach dem Speichern, Vorschlag, Attest). Rein bis auf `commit_sick_block`: das
  schreibt über die übergebenen Stores den Block und löscht danach die Reservierungen
  der Tage, die vorher kein Krankheitstag waren (`reservation_dates_to_offer`)
- `src/dialogs/vacation_dialog.py` — Verwaltung der Perioden (Einstieg:
  Einstellungen → Arbeitszeit → „Urlaub verwalten"). Die Entscheidungen des
  Bearbeiten-Dialogs sind Tk-frei und getestet: `prune_overrides` (welche
  Tageswerte eine Zeitraum-Änderung überleben) und `parse_hours` (R13) auf
  Modulebene des Dialogs, `plan_vacation_save` (Tagesminuten aus der Eingabe)
  und `blocking_days` (Sperre durch Ist-Zeit/Reservierung) in
  `src/vacation_plan.py`, vom Dialog unter denselben Namen importiert
- `src/reminders.py` — pure Fälligkeits-Logik für Reservierungs-Erinnerungen (Tk-frei); `src/reminder_scheduler.py` — periodischer Reminder-Poll (root.after) → Toast über Tray
- `src/send_reminder.py` — pure Logik des Sende-Reminders (Tk-frei): monatlicher
  Termin (Tag im Monat auf die Monatslänge geclamped, optional von Wochenenden/
  Feiertagen weg verschoben — die Verschiebung bleibt immer im Zielmonat),
  tagesbezogene Fälligkeit an einem markierten Reservierungs-Slot
  (`due_day_reminder`) und die Anker-Suche für die Zeitraum-Vorbelegung
  (`previous_anchor_date`/`default_send_period`); `src/send_reminder_scheduler.py`
  — periodischer Poll (root.after) über beide Kanäle → Toast über Tray. Der
  Monats-Kanal persistiert seinen Fired-Zustand in den Settings (einmal pro
  Monat, auch über Neustarts), der tagesbezogene dedupliziert nur im Speicher
  (ein persistierter Marker würde `modified_at` der Reservierung anfassen und
  einen gcal-Push auslösen).
- `src/weekly_limit.py` — Wochenstunden-Limit für einen konfigurierbaren Zeitraum (Werkstudenten-Privileg, margenheld/Zeiterfassung#98); pure Logik, zählt nur Ist-Zeiten (nicht Reservierungen)
- `src/workweek.py` — Nur-Werktage-Modus (`workweek_only`, synchronisiert): blendet Sa/So aus Kalender, Standardzeiten und Bericht aus, ohne Daten zu löschen; pure Logik (Details: `src/CLAUDE.md`)
- `src/slot_order.py` — Reihenfolge der Slots eines Tages (#520), Einstellung `slot_order_mode` (synchronisiert, Default `chrono`; Einstellungen → Arbeitszeit → „Slots eines Tages“): `chrono` (Start, Ende, Kategorie, Listenposition), `category` (Kategoriename gefaltet — Groß-/Kleinschreibung egal, ä/ö/ü wie a/o/u, ß wie ss —, ohne Kategorie zuletzt, dann Zeit) und `custom` (Listenreihenfolge, im Tages-Dialog mit ▲/▼ ordnen); ohne lesbare Startzeit ans Ende. Unbrauchbare Werte (auch aus dem Sync) gelten als `chrono` (`normalize_mode`). Pure Logik, Tk-frei. **Gespeichert wird bei `chrono`/`category` sortiert, bei `custom` in der Reihenfolge der Zeilen; sortiert wird außerdem bei Anzeige und Ausgabe** (`ordered` liefert den Index der gespeicherten Liste mit — die Lösch-Schlüssel `entry:<index>` beziehen sich darauf) und beim Speichern der Ist-Zeiten im Tages-Dialog und in der PWA. **Reservierungen bleiben in Zeilenreihenfolge**: `ReservationStore.save`/`merge_phone` übernehmen `gcal_event_id` und `send_reminder_minutes` positionsweise, ein Umsortieren im Speicher ließe sie auf andere Slots wandern. Der Modus reist additiv im Handy-Abgleich (`slot_order` der Antwort, `PROTOCOL` bleibt 2); lokale API (`GET`) und Sync-Doc liefern die gespeicherte Reihenfolge. Gegenstück der PWA `pwa/slot-order.js`, den Gleichlauf hält `pwa/test/fixtures/slot-order-cases.json` (alle drei Modi)
- `src/slot_notes.py` — Regeln der optionalen, einzeiligen Notiz an Ist-Zeit-Slots (Xveyn#519), Tk-frei, ohne Importe aus `src`: `check_note` (Eingaben, wirft `NoteError`), `clean_note` (gespeicherte Daten, bereinigt nie ablehnend; Klassen `Cc`/`Cs`/`Zl`/`Zp`, getrimmt wie JavaScripts `trim()` samt U+FEFF, höchstens `MAX_NOTE_LEN` = 200 Code Points), `group_key` (`lower`, nicht `casefold`) und die Hilfen für den Sync (`supplement`, `bump_stamp`, `resolution_notes`). Für die Anzeige: `label` „Kategorie · Notiz“ mit unveränderter Kategorie, `shorten`, `suggestions` für das Notizfeld (die Notizen der Kategorie zuerst, dann alle übrigen, je neueste zuerst und je Gruppenschlüssel einmal) und `has_notes`. **Format:** am Slot heißt das Feld `notiz` (App-intern und auf dem Draht, nur vorhanden, wenn nicht leer); auf der Platte und im Sync-Doc stehen die Notizen am Eintrag unter `notes`, Schlüssel ist die Startzeit des Slots. Slots behalten dort exakt `start`, `end`, `pause`, `kategorie`. **Warum nicht im Slot:** eine ältere App (≤ 1.28) behält unbekannte Slot-Felder (`sanitize_slot`) und baute damit aus einem per Sync erhaltenen Slot eine Teilen-Datei mit unbekanntem Feld, die jeder Empfänger ablehnte; unbekannte Felder am Eintrag verlassen eine alte App nie (`_user_shape` reicht nur `{slots}` weiter). **`notes` ist klebrig:** ein Schreiber setzt den Schlüssel, sobald der Tag Notizen hat oder der überschriebene Stand ihn trug, auch ein Tombstone (dann `{}`); ein Tombstone behält ihn als `{}`, wenn der gelöschte Stand ihn trug, und ein ohne Schlüssel neu angelegter Tag (Handy, altes Gerät) bekommt ihn im Merge von dort. Fehlt er, hat eine alte Version geschrieben oder der Tag trug ihn nie; `{}` heißt bewusst entfernt (Grenzen bei alten Geräten: `docs/known-limitations.md`). Ein Tag, der nie eine Notiz hatte, wird byte-gleich zu vorher geschrieben, keine Versionssprünge (`sync.SCHEMA_VERSION` 4, `share.SCHEMA_VERSION` 3, `mobile_sync.PROTOCOL` 2, `webhook.PAYLOAD_SCHEMA_VERSION` 2). Merge-, Auflösungs- und Handy-Regeln: `src/CLAUDE.md` (`storage.py`, `sync.py`, `mobile_sync.py`). Die gemeinsamen Fälle der Notiz-Regeln stehen in `pwa/test/fixtures/note-cases.json`; das Gegenstück der PWA, `pwa/notes.js`, liest dieselbe Datei
- `src/pause_requirement.py` — Pausenpflicht-Warnung nach §4 ArbZG (30 Min ab >6h, 45 Min ab >9h Netto-Arbeitszeit); pure Logik, zählt nur die `pause`-Felder der Slots eines Tages (keine Lücken zwischen mehreren Slots); Default aktiv (`pause_warning_enabled`, im Gegensatz zum Werkstudenten-Limit kein Sonderfall-Opt-in, da die Pflicht für praktisch alle Angestellten in DE gilt)
- `src/gcal.py` — Google-Calendar-API-Wrapper (lazy Imports wie `drive.py`, wegen CI ohne `requirements.txt`)
- `src/tray/` — Infobereich-Icon (Minimize-to-Tray) als Paket (R7): `__init__.py` ist die Plattform-Fassade (`TrayIcon`, `is_supported`, Opt-in-Gates) und behält den Importpfad `src.tray`; `model.py` das backend-agnostische Menü-Modell; je ein Backend in `windows.py` (pystray), `mac.py`, `linux.py`. Die Backends werden **nur lazy** in `_select_backend` geladen, damit `src.ui → src.tray` auf jeder Plattform importierbar bleibt
- `src/tray/mac.py` — natives macOS-Tray (NSStatusItem, Main-Thread); dormant bis zum Mac-Gate (Opt-in `ZEIT_MACOS_TRAY=1`, margenheld/Zeiterfassung#88)
- `src/tray/linux.py` — Linux-Tray über StatusNotifierItem + `com.canonical.dbusmenu` (D-Bus via `dbus-fast`, kein GTK/GI); seit 1.23.2 an, sobald die Sitzung einen StatusNotifierWatcher hat (`watcher_available`, Plasma-Gate bestanden, margenheld/Zeiterfassung#42). Menü-Logik D-Bus-frei in `MenuState`
- `src/time_utils.py` — Stundenberechnung, KW-Labels
- `src/conflict_view.py` — Anzeige-Modell des Konfliktdialogs (`dialogs/conflicts_dialog.py`), Tk-frei: `build_cards` macht aus einem Konflikt zwei Karten („Dieses Gerät“ zuerst, das andere Gerät mit seinem Namen aus der Registry, sonst „Anderes Gerät“ plus gekürzte ID; „● neuer“ am jüngeren Stand), markiert je Feld, was sich unterscheidet (auch `SlotView.note`; `None`, wenn keine Karte an der Position eine Notiz hat), und trägt den Kandidaten-`index` mit — gewählt wird über ihn, nicht über die Kartenposition; `entry_choice(cand)` liefert die Wahl samt den Notizen der Karte (eine Karte ohne `notes`-Schlüssel zeigt die Notizen, die sie beim Auflösen erbt). Dazu Titel mit Wochentag, die gruppierte Liste (`group_conflicts`: Zeiten nach Datum, Einstellungen nach Beschriftung) und `SETTING_LABELS` (Klartext statt Schlüssel; ein Test verlangt einen Eintrag für jeden `SYNCED_SETTING_KEYS`-Schlüssel). Alle Eingaben sind Fremddaten und ergeben bei Unlesbarem einen Platzhalter, nie eine Ausnahme. Der Dialog nutzt nur Palette-Farben (`STATUS_WARN` für Unterschiede, `STATUS_OK` für „neuer“, `TODAY_ACCENT` als Rahmen des eigenen Geräts) und springt nach dem Auflösen zum nächsten Konflikt
- `src/import_choices.py` — Pro-Tag-Wahl beim Import („Pro Tag entscheiden“, #686), Tk-frei: `DayChoices` hält die Wahl je Konflikttag (Vorgabe lokal), liefert die Texte des Dialogs (eine Zeile je Slot, Pause nur bei Ist-Zeiten) und die Entscheidungen für `share.apply_import`/`apply_reservation_import`
- `src/default_times.py` — pure Logik der Darstellung der globalen Standardzeiten (Einstellungen → Arbeitszeit): „Allgemein“ (ein Start–Ende-Paar) oder „Tageweise“ (Raster Mo–So), Moduswahl und die Werte-Übernahme beim Umschalten. **Gespeichert werden in beiden Modi die 14 Schlüssel `default_start_<tag>`/`default_end_<tag>`** — „Allgemein“ schreibt dasselbe Paar in alle sieben Tage, `default_times_mode` (`general`/`per_day`, gerätelokal wie die Zeiten, nicht in `SYNCED_SETTING_KEYS`) merkt sich nur die Darstellung; leer = aus den Zeiten abgeleitet (alle gleich → Allgemein). Leser (Tages-Dialog, Handy-Abgleich, Kategorien-Referenzzeile) bleiben dadurch unberührt. Der Rückwechsel von Tageweise nach Allgemein fragt beim Speichern nach, wenn Tage abweichen (wie im Kategorien-Dialog). Tk-frei
- `src/category_defaults.py` — pure Logik der Per-Kategorie-Standardzeiten (`category_times`: ein Satz für alle Wochentage oder `mode: per_day`; fehlende Felder fallen je Feld auf den globalen Standard zurück). Tk-frei
- `src/desktop_entry.py` — Freedesktop-`.desktop`-Dateien: schreibt den Menüeintrag (`write_menu_entry`, `ensure_icon`) und besitzt die `Exec=`-Quoting-Regel (`exec_line`), die auch `autostart.py` benutzt. Tk-frei, stdlib-only
- `src/ui_queue.py` — Tk-freie, thread-sichere Übergabe von Callbacks aus Worker-Threads an den UI-Thread (`UiQueue`, Poll alle 50 ms per `root.after`); `App._marshal_to_ui` läuft darüber, weil `root.after` vor der Mainloop nicht aus Workern kommen darf (Xveyn#244; s. `src/CLAUDE.md`, „Threading-Modell“)
- `src/holidays_de.py` — Feiertags-Lookup (über `holidays`-Lib)
- `src/paths.py` — `get_base_path()` dispatched über `platform.system()` und Frozen- vs. Repo-Modus; `relaunch_command()` baut das Neustart-Kommando (Exe im Frozen-Build, `python -m src.main` im Repo)
- `src/dpi.py` — Systemfaktor der UI-Skalierung: Windows-DPI-Awareness (#157)
  und Linux-`Xft.dpi` samt einmaliger `ui_scale`-Umrechnung (Xveyn#167; s.
  „UI-Skalierung"). Tk-frei, die Plattform-Aufrufe kommen als Argumente
  herein; unter macOS ein No-op mit Faktor 1,0
- `src/scale_watch.py` — `ScaleWatcher`: periodischer Check (5 s, `root.after`), ob `dpi.system_scale_changed` einen Monitorwechsel meldet; meldet nur Zustandswechsel, Tk-frei. Nur unter Linux gestartet (Xveyn#201, Windows Xveyn#493); `src/scale_banner.py` — der Banner „Skalierung passt nicht zum Monitor" mit Neustart-Knopf
- `src/autostart.py` — plattformabhängiger Autostart (Windows-**Registry** HKCU Run, gleicher Wertname `Zeiterfassung` wie `installer.iss` → strukturell ein Eintrag; macOS-LaunchAgent / Linux `.desktop`). `is_autostart_enabled()` liest den echten Zustand, `migrate_legacy_autostart()` überführt Alt-Startup-Shortcuts frozen-gated in die Registry
- `src/secure_file.py` — Zugriffsschutz für die lokal abgelegten Secrets (`token.json`, `instance-secret`, `webhooks.json`, `smtp.json`, `api-token`, `mobile_keys.json`, `mobile_relay.json`, `mobile_box.json`; alle über `write_secret_bytes`): unter Windows `icacls`-ACL statt des dort wirkungslosen `chmod 0600` (Audit M8); best-effort, scheitert nie den Schreibvorgang. Mit verfügbarem Schlüsselbund (#101) tragen diese Dateien den Refresh-Token bzw. die Webhook-Secrets ohnehin nicht mehr im Klartext — die Härtung bleibt für den Datei-Fallback und die übrigen Felder (Konfiguration, `instance-secret`) unverändert nötig
- `src/api_auth.py` — Token und Zugangsprüfung der lokalen HTTP-API (#92): Datei
  `api-token` (ACL-gehärtet wie `instance-secret`, fail-closed: ohne lesbares
  Token startet die API nicht, eine laufende lehnt dann jede Anfrage ab) und
  `authorize` als Stelle der Auth-Tore
  (Methode → Host → Origin → `Sec-Fetch-Site` → Bearer → Content-Type); für die
  Handy-Instanz (#221) kommen `authorize_public` (dieselben Tore ohne Token, für
  `/v1/pair`) und `Denied` (`token_expired`/`token_revoked`) dazu. Der Server der lokalen API prüft
  über `file_token_verifier` gegen die Datei und folgt jeder Änderung ohne Neustart (#607). Tk-frei.
- `src/mobile_routes.py` — die Routen der Handy-Instanz (#221, `POST /v1/pair` öffentlich, `GET /v1/ping`, `POST /v1/sync`, `POST /v1/unpair` seit #499; `/v1/categories` entfiel mit #249), Kopplung und Abgleich als verschlüsselte Umschläge (Klartext ist `400 invalid_protocol`; Fehler nach dem Entschlüsseln gehen verschlüsselt zurück), der Prüfer über die gekoppelten Geräte (`make_verifier` → `MobilePrincipal`/`Denied`) und `surface(ctx)` für den `ApiServer`. Tk-frei; Koppeln und Abgleich samt Tokenerneuerung laufen unter `devices_lock` (s. `src/CLAUDE.md`)
- `src/mobile_service.py` — Lebenszyklus der Handy-Instanz (Muster `ApiService`): bindet nur die gewählte LAN-Adresse, Statusgründe (`address_gone`, `no_address`, `port_in_use` …), Geräteverwaltung und Koppel-Link. Von `ui.App` gebaut (nur mit `mobile_store`), an denselben Stellen wie die lokale API gestartet und gestoppt
- `src/repair_notice.py` — der eine Hinweis nach einer Lade-Reparatur (#242, #486), Tk-frei: `collect_repairs` sammelt die `RepairNotice` der vier Stores, `repair_notice_text`/`repair_toast_text`/`repair_log_text` liefern Dialog, Tray-Toast und Logzeile (nur Anzahlen und Sicherungspfade, nie Inhalte); verdrahtet in `App._notify_repairs`
- `src/unpair_notice.py` — der Hinweis, wenn sich ein Handy selbst getrennt hat (#499), Tk-frei: `unpair_notice_channel` (Dialog/Toast/Log aus Fensterstatus und Tray) und die Texte (nur der Gerätename, nie Token oder Geheimnisse); verdrahtet in `App._on_mobile_unpaired`
- `src/qr.py` — QR-Code für den Koppel-Dialog (`segno`, lazy importiert): Matrix, Maße samt Ruhezone, dunkle Module als zusammengefasste Rechtecke für den Canvas. Tk-frei
- `src/dialogs/mobile_pair_dialog.py` — Koppel-Dialog: QR-Code (weiße Fläche mit Ruhezone, unabhängig vom Dark-Theme), im LAN-Modus Adresse und Kopplungscode (28 Zeichen in Vierergruppen) immer auch als Text, Countdown; erkennt das Koppeln am Gerätebestand und warnt, wenn ein vorhandenes, nicht widerrufenes Gerät ersetzt wurde (#258) — ausdrücklich über den `pair_count` des Datensatzes, den nur `issue_device` hochzählt (Token-Hashes ändern sich bei jedem Abgleich und ein Handy synct gleich nach dem Koppeln). Schließt beim Verlassen die Kopplungssitzung. Im Modus „relay“ (#358) nur der QR-Code mit dem `#relay=`-Link, nie Adresse, Code oder Box-Geheimnis als Text, dazu der Warntext zum fotografierten QR; `open_pairing`/`close_pairing` des `RelayService` laufen im Worker
- `src/dialogs/settings_dialog/tab_mobile.py` — Reiter „Mobil": Schalter (erstes Einschalten fragt nach), Port, Adresse, Status, Geräteliste (je Gerät mit Relay-Box deren Verbindungszustand), Koppeln (LAN) und „Über Relay koppeln“ (nur mit `relay_service`)/Widerrufen (mit Relay-Box samt Häkchen „Handy verloren oder gestohlen“: ohne bleibt die Box 14 Tage verbunden, damit das Handy „widerrufen“ erfährt, #611); Regeln Tk-frei in `tab_rules.py`
- `src/netinfo.py` — LAN-Adressen für die Handy-Erfassung (#221): nur die drei RFC-1918-Netze (nicht `ipaddress.is_private`: das zählt auch das Benchmark-Netz der VPN-Tunnel mit), Aufzählung ohne Zusatzbibliothek (Routen-Adresse per UDP-Socket ohne Senden, Hostname-Auflösung), `pick_address` ersetzt eine verschwundene Adresse nie still. Tk-frei, die Socket-Aufrufe kommen als Parameter herein
- `src/api_routes.py`, `src/api_server.py`, `src/api_service.py` — lokale HTTP-API
  (#92), Tk-frei: Routing mit Scope pro Route (`GET /v1/status`, `/v1/entries`, `/v1/summary/…`),
  Server im Daemon-Thread (die lokale Instanz nur Loopback, `authorize` vor dem Routing,
  nie ein CORS-Header; die Handy-Instanz über eine eigene `Surface`) und Lebenszyklus über `api_enabled`/`api_port` (gerätelokal,
  Default aus) mit Statusgrund. Beschreibung und Verträge: `src/CLAUDE.md`.
- `src/api_entry_write.py` — Schreibpfad der Ist-Zeiten-Routen der lokalen API (#92): nimmt Fremddaten und bildet die Regeln nach, die die UI an ihren Eingängen durchsetzt (Slot-Validierung über `time_utils.validate_slots`, Sperren bei ungelöstem Sync-Konflikt, Urlaubsminuten > 0 und Krankheitsminuten > 0 (`409 sick_day`, zuerst geprüft), Warnungen zu Wochenlimit und Pausenpflicht); Verträge in `src/CLAUDE.md`.
- `src/api_reservation_write.py` — Schreibpfad der Reservierungs-Routen der lokalen API (#239): Body-Parser und Datumsregeln, optionales `pause` je Slot (fehlt es, erbt der Slot es bei gleichem Index und gleichem `start`/`end`, sonst 0); Verträge in `src/CLAUDE.md`.
- `src/api_sick_write.py` — Krankheits-Routen der lokalen API: Body-Parser von `POST /v1/sick` (gerechnet wird in `sick_plan`); Verträge in `src/CLAUDE.md`.
- `src/api_vacation_write.py`, `src/vacation_plan.py` — Urlaubs-Routen der lokalen API (#239): Body-Parser bzw. die aus dem Dialog gezogene Tk-freie Planung (`plan_vacation_save`, `blocking_days`); Verträge in `src/CLAUDE.md`.
- `src/api_summary.py` — Rechnung der Auswertungen der lokalen API (rein, über Minuten je Slot; s. `src/CLAUDE.md`).
- `src/single_instance.py` — Tk-freier Single-Instance-Guard (pro-Nutzer-Localhost-Port, `acquire`/`serve`/`release`); verhindert parallele Instanzen und holt bei manuellem Zweitstart das vorhandene Fenster nach vorn (SHOW), beim Autostart-Doppelfeuer ohne Fenster-Pop (PING)
- `src/devices.py` — lesbare **Gerätenamen** für die Sync-Anzeige (Konfliktdialog): Ableitung aus dem Hostnamen, Sanitizing (Fremddaten!) und die Registry `{device_id: {name, updated_at}}`, die im Sync-Doc unter `devices` mitreist. Bewusst **ohne** Schema-Bump additiv — `SCHEMA_VERSION` bleibt 4, sonst pausierte `remote_is_newer` den Sync jedes älteren Geräts wegen eines Anzeigefelds. Fehlt oder bricht die Registry, zeigt der Dialog die gekürzte ID wie zuvor. Der eigene Name ist **kein** synchronisierter Setting-Key (der wäre ein einziger globaler Wert, die Geräte würden ihn sich gegenseitig überschreiben) — er lebt gerätelokal in `device_name`, der Spiegel der anderen in `known_devices`
- `src/device_id.py` — stabile, hardware-abgeleitete Geräte-ID für den Sync (Windows `MachineGuid` / macOS `IOPlatformUUID` / Linux `/etc/machine-id`, SHA-256-gehasht); nur für installierte Builds (`main.py::_ensure_device_id`, gated auf `sys.frozen`) — Repo-/Skript-Modus bleibt bei der alten, in `settings.json` persistierten Zufalls-UUID, damit eine parallel laufende Dev-Instanz nie dieselbe device_id wie eine echte Installation auf demselben Rechner bekommt
- `src/updater.py` — GitHub-Releases-Check (stdlib-only, Check-Häufigkeit über `update_check_frequency` konfigurierbar, Default 1×/Tag; Pre-Releases optional über `prerelease_updates_enabled`, s. Release-Prozess). Ein gescheiterter Abruf trägt seine Art (`CheckOutcome.failure`: offline/rate_limited/server/other); Updates-Tab und Tray-Toast zeigen dafür den Nutzertext aus `FAILURE_TEXTS` (ohne Statuscode), das Log die technische Zeile. Der letzte erfolgreiche Stand samt Changelog liegt gerätelokal in `update_cache` (#579, beim Lesen als Fremddaten geprüft, Status nie gespeichert, sondern neu berechnet): der Updates-Tab zeigt ihn beim Öffnen sofort, der Changelog einer Version wird einmal geladen; `src/changelog.py` — lädt und parst den Changelog-Abschnitt einer Release-Version vom GitHub-Tag (stdlib-only)
- `src/auto_update.py` — die Auto-Update-**Policy**, genau einmal (R9,
  Xveyn#123): `AutoUpdater.maybe_start` entscheidet (Häkchen, Plattform,
  vorbereitete Datei, Guard, `plan_update`), lädt still und merkt das Update
  für das nächste Beenden vor; `acquire_manual`/`release_manual` teilen
  denselben Guard mit dem Ein-Klick-Weg, `manual_outcome` entscheidet dessen
  Ausgang. Tk-frei, der `UpdateCoordinator` besitzt das eine Exemplar, die App
  reicht es an den Updates-Tab weiter (s. „Update-Weg")
- `src/update_coordinator.py` — der Update-**Lebenszyklus** als fünfte
  App-Komponente (R11): Start-Check, Toast-vs.-Banner-Routing, Tray-Check
  „Nach Updates suchen", Anwenden eines vorbereiteten Updates beim Beenden.
  Tk-frei, baut den `AutoUpdater`; der Gurt vor `root.destroy()` bleibt in
  `App` (s. `src/CLAUDE.md`)
- `src/self_update.py` — lädt das Release-Asset, prüft es gegen `SHA256SUMS` und wendet es an (`apply_windows` über ein Helfer-Skript, `apply_linux` durch Ersetzen der laufenden AppImage). Tk-frei, stdlib-only; die Regeln dazu — kein `DETACHED_PROCESS`, eigener Zielname je Download, was die Hash-Prüfung leistet — stehen oben unter „Update-Weg"
- `src/platform_open.py` — `os.startfile`/`open`/`xdg-open`-Wrapper
- `src/startup_info.py` — die zwei Startzeilen des Logs (Xveyn#401): Build/Kanal/Plattform/Python/Tk (`describe_environment`, vor den Stores) und die an/aus-Schalter (`describe_features`, nach dem Laden der Settings). Tk-frei, alles als Argument; nie Namen, Pfade oder Adressen im Log
- `src/logging_setup.py` — File-Logging + globale Excepthooks (Hauptthread, Tk-Callbacks, Threads; Setup-Fehler sind **nicht-fatal**, siehe `main.py`); ein abgestürzter Thread steht nur mit Fehlertyp und Stack im Log, weil der Text der Ausnahme ein Geheimnis tragen kann (#639); aus dem Quellcode (`python -m src.main`, nicht frozen) loggt es zusätzlich nach stderr; `ZEITERFASSUNG_LOG_LEVEL=DEBUG` hebt das Level an (Konsole und Logfile); `xhtml2pdf` bleibt auch dann bei WARNING (`PRIVATE_LOGGERS`: es schriebe auf DEBUG das Quell-HTML jeder PDF ins Log, mit „Krankheit ausweisen“ also Gesundheitsdaten), ebenso `oauthlib`, `requests_oauthlib` und `google_auth_oauthlib` (Google-Tokens und Auth-Code im Klartext)
- `src/privacy_doc.py` — die Datenschutzhinweise der App, Tk-frei: parst die gebündelte `docs/datenschutz.md` in anzeigefertige Blöcke (Titel, Überschriften, Absätze, Listen, Zitat, fett, Code, Links; Unbekanntes bleibt lesbarer Text), Links nur für `http(s)` (`is_web_url`), `load_privacy_doc` (wirft nie, `None` bei fehlender Datei) und `fallback_blocks` (Ersatztext mit Link auf das Dokument im Projekt). Die Datei geht per `--add-data` in jeden Build; Anzeige: `src/dialogs/privacy_dialog.py`
- `src/theme/` — Dark-Theme als Paket (R3): `palette` (Konstanten), `fonts` (benannte Tk-Fonts + Skalierung), `widgets` (Widget-Fabriken, ttk-Styles), `geometry` (Zentrierung + die Tk-freien Prädikate `_stray_click_suppressed`/`_should_show_delete_button`), `chrome` (Win32-Fensterchrome, `create_dialog`, `take_modal_grab`, `restore_app_focus`) mit der Tk-freien Grab-Kette in `grab_chain` (s. „Dialog-Styling“), `messagebox` (themed Drop-ins), `form` (Formular-Bausteine `Form`/`set_enabled`/`empty_state`, #132) mit der Tk-freien Logik in `form_logic`. `__init__.py` re-exportiert die Oberfläche — Aufrufer importieren unverändert `from src.theme import …`, nicht aus den Teilmodulen
- `src/tooltip.py` — Hover-Tooltips (`attach_tooltip`, verzögert um `SHOW_DELAY_MS`; s. „Tooltips“)
- `src/version.py` — Einzige Quelle für die App-Version (von Workflow & `installer.iss` gelesen); ordnet Release-Kennungen (`parse_release_id`, `X.Y.Z[-pre.N]`) und kennt die Build-Identität (`installed_release_id` aus dem `RELEASE_TAG`-Stempel)
- `pwa/` — die Handy-PWA der Handy-Erfassung (#221), reines JavaScript ohne Build, wird **nicht** in die App gebündelt und von keinem Python-Modul importiert. Module (u. a. Kategorien-Verwaltung `categories.js`), Vertrag gegen Drift (Fixtures), Verschlüsselung, Veröffentlichung über Pages und Dev-Server stehen in **`pwa/CLAUDE.md`**; die Serverseite in `src/CLAUDE.md`. Den Vertrag gegen die PWA hält `tests/test_mobile_contract.py`.
- `pwa/relay-frame.js` — Gegenstück der PWA zu `src/mobile_relay_codec.py` (Rahmen, Nutzlast, `isCurrentResponse` über die Nonce `n`); Fixture `pwa/test/fixtures/relay-frames.json`, vom Relay-Test ebenfalls gelesen.
- `relay/` — der Push-Relay (#331): ein Cloudflare Worker mit einem Durable Object je Handy, der Erinnerungen zur Fälligkeit als Web-Push an die PWA sendet, auch wenn der Desktop aus ist. Reines JavaScript, wird **nicht** in die App gebündelt und von keinem Python-Modul importiert. Modell, Regeln (kein Logging, Abo-Ziel nur bei bekannten Push-Diensten) und Einrichtung stehen in **`relay/CLAUDE.md`** und `relay/README.md`; das Design in `docs/superpowers/specs/2026-10-21-pwa-push-erinnerungen-design.md`.
- `installer.iss` — Inno Setup Script, Version wird per `/DAppVer=...` übergeben (`scripts/build.py::_inno_defines`, s. „Cross-Platform Builds“).
  `AppMutex=ZeiterfassungAppMutex` (muss exakt zu `main.py::_APP_MUTEX_NAME` passen) lässt Setup
  eine laufende Instanz erkennen und den User per Retry-Dialog zum manuellen Schließen auffordern;
  `CloseApplications=no` schaltet bewusst den Default-Weg (Restart Manager) ab, der bei aktivem
  Minimize-to-Tray scheitert (`App._on_close` behandelt das dabei gesendete `WM_CLOSE` nur als
  Fenster-Verstecken, der Prozess läuft weiter und blockiert die .exe-Datei). Ruft beim
  Deinstallieren zuerst `Zeiterfassung.exe --forget-secrets` (räumt den Schlüsselbund ab, #101,
  und am Relay Boxen und Push-Geräte, `secret_migration.forget_relay`), BEVOR `[UninstallDelete]`
  `token.json`, `webhooks.json`, `smtp.json`, `mobile_keys.json`, `mobile_box.json` und
  `mobile_relay.json` löscht — aus ihnen stammen Schlüssel und Geheimnisse. Das Protokoll des
  Update-Helfers (`update.log`, `self_update.HELPER_LOG_NAME`) löscht er immer und ohne Rückfrage (#571)

Hinweis: Es gibt **keine** `Zeiterfassung.spec`-Datei — Build läuft komplett über `scripts/build.py` mit expliziten PyInstaller-Args.

## `scripts/` — Entwickler-Werkzeuge

Alles unter `scripts/` gehört **nicht** zur App: nichts davon wird gebündelt
oder zur Laufzeit importiert. `scripts` ist bewusst **kein** Package — wer ein
Skript von außen ansprechen muss (etwa `tests/test_build.py`), lädt es über
seinen Pfad, nicht per Import.

- `scripts/build.py` — der Build-Dispatcher (s.o.). Er gehört inhaltlich zum
  Repo-Root: importiert aus `src/`, arbeitet mit Pfaden relativ zur Wurzel
  (`dist/`, `assets/`, `installer.iss`, `src/build_info.py`). Ein Bootstrap am
  Dateianfang legt deshalb das Root auf `sys.path` und wechselt dorthin —
  ohne ihn scheitert schon `from src.version import VERSION`. Wer weitere
  Skripte mit Root-Bezug hinzufügt, braucht denselben Bootstrap.
- `scripts/release_notes.py` — schneidet den Release-Body eines echten
  Releases aus `CHANGELOG.md` (`--check` im `pre-check`-Job, `--out` im
  `publish`-Job; s. „Release-Body = CHANGELOG-Abschnitt"). Zwei Modi
  (`--check`, `--out`), derselbe Root-Bootstrap wie `resolve_readme_version.py`. Reine stdlib —
  der `publish`-Job richtet bewusst kein `setup-python` ein und ruft
  `python3`.
- `scripts/resolve_readme_version.py` — pflegt die Versionsmarker der README
  (s. „README-Zeilen für Unveröffentlichtes markieren"): ohne Flag löst es
  `--VERSION--` zur Version aus `src/version.py` auf (auch in Screenshot-Namen),
  `--check` prüft nur (Workflow `readme-version.yml`), `--prune` räumt Marker,
  die `KEEP_RELEASES` echte Releases alt sind (Job `readme-marker-cleanup`).
- `scripts/archive_changelog.py` — verschiebt alles bis auf die neuesten
  `KEEP_RELEASES` Versionen aus `CHANGELOG.md` nach `CHANGELOG-archive.md`
  (Job `changelog-archive` in `release.yml`; s. „CHANGELOG-Archiv"). Ohne
  Flag schreibt es, `--check` zeigt nur an. Idempotent, derselbe
  Root-Bootstrap, reine stdlib.
- `scripts/pwa_stamp.py` — stempelt die Build-Kennung der Handy-PWA
  `N/X.Y.Z (sha)` (#280, #359) in `sw.js`, `sw-core.js` und Manifest (`pages.yml`):
  N = Commits unter `pwa/` seit dem letzten echten Release-Tag,
  X.Y.Z = dessen Version (vom Tag, nicht aus `src/version.py`; Pre-Releases
  zählen nicht). Keine eigene PWA-Version, kein Bump im Release-PR. Braucht
  den Checkout mit ganzer Historie und Tags. Reine stdlib.
- `scripts/coverage_gate.py` — Coverage-Untergrenze der Tk-freien Module aus
  `coverage.json` (`coverage`-Job in `test.yml`; s. „Coverage-Untergrenze: nur
  Tk-frei"). Reine stdlib, braucht keinen Root-Bootstrap: es importiert nichts
  aus `src/`, sondern liest die Quelltexte als Text.
- `scripts/qr_fixtures.py` — erzeugt `pwa/test/fixtures/qr-matrices.json`, die Referenz-Matrizen
  für den QR-Decoder der Handy-PWA (#326), mit `segno` (Versionen 1–10, alle EC-Stufen und
  Masken, der Koppel-Link, nicht unterstützte Modi). Deterministisch; `tests/test_qr_fixtures.py`
  hält die Datei gegen `src.qr.qr_matrix` und gegen das Skript.
- `scripts/privacy_fixtures.py` — erzeugt `pwa/test/fixtures/privacy-blocks.json`, die Blöcke des
  echten `docs/datenschutz.md` und einige Grenzfälle, den Gleichlauf der beiden Markdown-Parser
  (`src/privacy_doc.py`, `pwa/privacy-doc.js`). Nach jeder Änderung an `docs/datenschutz.md` neu
  erzeugen; `tests/test_privacy_doc.py` und `pwa/test/privacy-doc.test.js` lesen die Datei.
- `scripts/pwa_devserver.py` — Dev-Server für die Handy-PWA: startet die echte Handy-Instanz (`MobileService`) auf einer temporären Datenablage und serviert `pwa/` unter `http://localhost:8099/` (Option `--address`); druckt Adresse, einen Koppel-Link mit frischem Code und den Ordner der Desktop-Daten. Auch für Browser-Tests; Details in `pwa/CLAUDE.md`, „Entwickeln und prüfen“. Reine stdlib plus App-Module.
- `scripts/app_icons.py` — erzeugt aus der Quelle `assets/app-icon.svg` alle Icon-Dateien: `assets/app-icon.png` (512), `.ico`, `.icns` und `pwa/icons/` (`icon-192.png`, `icon-512.png`, `icon-maskable-512.png`), jede Größe direkt aus der SVG gerendert; das maskierbare Icon aus einer randlosen Variante (`maskable_svg`, braucht das Rechteck `id="tile"` in der SVG). Zuletzt schreibt es die Prüfsummenliste `assets/app-icon.sha256sums` (Format von `sha256sum`) über SVG, Skript und alle Ausgaben, die `tests/test_app_icons.py` nachrechnet: wer SVG oder Skript ändert, führt das Skript aus und committet alle Ausgaben mit, auch die unter `pwa/icons/`. Der Renderer `resvg-py` steht in keiner `requirements*.txt`, der Aufruf bringt ihn mit: `uv run --no-project --with resvg-py==0.5.0 --with Pillow==13.0.0 python scripts/app_icons.py`.
- `scripts/webhook_testserver.py` — lokaler Test-Empfänger für den
  Webhook-Versand: zeigt Content-Type, Auth-Header, HMAC-Prüfung und den Body
  (JSON/PDF/multipart aufgetrennt), und kann Fehlerfälle simulieren
  (`--status`, `--redirect`). Reine stdlib.
- `scripts/smtp_testserver.py` — lokaler Test-Mailserver für den
  SMTP-Versand: zeigt Umschlag, Kopfzeilen (Betreff roh **und** dekodiert),
  die MIME-Teile einzeln und den PDF-Anhang, und löst über je einen Schalter
  **jeden** Zweig von `smtp.classify_smtp_error` aus (`--reject-auth`,
  `--no-auth`, `--no-starttls`, `--reject-sender`, `--reject-recipient`,
  `--status`, `--hang`). Reine stdlib; nur `--security starttls|ssl` braucht
  `cryptography` für das selbst erzeugte Zertifikat.

  **Zu TLS gehört ein Handgriff:** `smtp._tls_context()` prüft voll und hat
  bewusst keinen Schalter dagegen, ein selbstsigniertes Zertifikat wird also
  abgelehnt. Der Server druckt beim Start die Zeile, mit der die App es
  akzeptiert (`SSL_CERT_FILE=<pfad> python -m src.main`) — die Variable
  **ergänzt** den System-Zertifikatsspeicher, sie ersetzt ihn nicht, Drive-Sync
  und Update-Prüfung laufen also weiter. Wer den Weg abkürzen will, testet mit
  `--security none`: Versand, MIME-Aufbau und alle Fehlercodes gehen auch
  unverschlüsselt durch.
- `scripts/demo_data.py` — legt Demo-Daten (Max Mustermann) in den
  Datenordner des Repo-Modus (`paths.get_base_path()`, also das Projekt-Root
  bzw. `ZEITERFASSUNG_DATA_DIR`): zwei Monate Arbeitszeit relativ zu heute,
  Reservierungen, ein Urlaub im laufenden Monat, zwei SMTP-Konten, zwei
  Webhooks, Einstellungen. Geschrieben wird über die Stores der App, nicht
  als handgebautes JSON; liegen schon Daten da, bricht es ohne `--force` ab.
  Grundlage der Screenshots (`docs/screenshots/README.md`).

  **Fasst den Schlüsselbund nicht an** — auch nicht beim nächsten App-Start:
  SMTP-Passwörter liegen im Datensatz (`password_location="file"`), Webhooks
  haben keine Authentifizierung (sonst zöge `secret_migration` ein Secret
  beim Start um), und es gibt kein `token.json`. `tests/test_demo_data.py`
  hält das fest, indem es jeden `keyring_store`-Weg auf einen Fehler legt.
  Den Schlüsselbund berühren nur Handgriffe in der App: ein Demo-Konto oder
  einen Demo-Webhook löschen, oder im SMTP-Dialog ein Passwort eintippen und
  speichern. Reservierungen sind eingeschaltet (`reservations_enabled`) und
  der Kalender-Abgleich ist an; ohne Google-Anmeldung meldet die App dann nach dem Speichern einer
  Reservierung „Google-Verbindung abgelaufen" — `--ohne-kalender` schaltet
  ihn aus.
