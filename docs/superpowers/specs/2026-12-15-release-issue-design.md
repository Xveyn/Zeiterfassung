# Release-Issue: Checkliste je Release

## Anlass und Ziel

Vor einem Release lagen die offenen Prüfungen verstreut: in den PR-Texten unter wechselnden Überschriften
(„Ungeprüft“, „Nicht geprüft“, „Offen, manuell“, „Nach dem Merge“, „Für den nächsten Release-PR“), in einem
PR-Kommentar mit einem Sandbox-Test und in Claudes Notizen. Vor 1.31.1 mussten dafür neun PR-Texte gelesen werden.

Ziel: Jedes Release bekommt ein Issue als Checkliste. Claude legt es an, sobald ein Release zeitnah ansteht; der
Release-PR schließt es (`Closes #N`). Im Mittelpunkt stehen die Prüfungen im Pre-Release, je Plattform: Windows und
Linux, macOS optional, dazu das Handy, wenn der Abgleich betroffen ist.

**Nicht-Ziele:**
- Kein fester Grundstock an Prüfungen. Geprüft wird nur, was die PRs seit dem letzten Release anfassen (Sync,
  Schema-Wechsel, Tray …), vom Nutzer so entschieden.
- Kein Skript und kein Workflow, die das Issue anlegen oder befüllen.
- Keine Erzwingung: kein Check, ob der Release-PR ein Issue schließt.

**Anti-Ziel:** eine Liste, die Prüfungen aufzählt, die niemand ausführt. Lieber fünf Punkte, die zählen, als
zwanzig, die abgehakt werden, ohne geprüft zu sein.

## Ansätze

- **A. Vorlage im Repo, Regeln in `CLAUDE.md`, fester Abschnitt im PR-Template (gewählt).** Drei Dateien, keine
  Wirkung auf die App. Der PR-Abschnitt behebt die Ursache der verstreuten Punkte: jede PR nennt unter derselben
  Überschrift, was im Pre-Release zu prüfen ist.
- **B. Wie A, dazu `scripts/release_issue.py`**, das PRs, Labels und Abschnitte sammelt und einen Entwurf erzeugt.
  Verworfen: bricht an jeder abweichenden Überschrift, braucht eigene Tests, und was zu prüfen ist, muss ohnehin
  jemand beurteilen.
- **C. Ein Workflow legt das Issue an** (etwa beim Pre-Release-Build). Verworfen: widerspricht dem Ablauf (Claude
  legt an, wenn ein Release ansteht) und kann nicht beurteilen, was zu prüfen ist.

## Entwurf

### 1. Vorlage `.github/ISSUE_TEMPLATE/release.md`

Markdown-Vorlage, kein Formular: ein Formular erzwingt Felder beim Anlegen, hier zählt die Liste zum Abhaken
danach. Gerüst:

```markdown
---
name: Release-Checkliste
about: Für den Maintainer – legt Claude an, sobald ein Release ansteht. Der Release-PR schließt es.
title: "Release X.Y.Z"
---

## Umfang

Release **X.Y.Z** (Patch | Minor). PRs seit `vA.B.C`: #…, #…

## Pre-Release

- [ ] `vA.B.C-pre.N` aus dem Stand gebaut, der released wird (Commit `…`)

### Windows
- [ ] … (#PR)

### Linux (Desktop-Umgebung)
- [ ] … (#PR)

### macOS (optional)
- [ ] … (#PR)

### Handy
- [ ] … (#PR)

### Ohne Gerät
- [ ] … (#PR) – etwa Smoke-Test gegen den ausgerollten Relay

## Release-PR

- [ ] `src/version.py` auf X.Y.Z
- [ ] CHANGELOG-Abschnitt deckt alle PRs aus „Umfang“ ab
- [ ] `python scripts/resolve_readme_version.py`
- [ ] Screenshots gegen die Änderungen geprüft
- [ ] Label `release:patch` bzw. `release:minor`
- [ ] PR-Text enthält `Closes #<dieses Issue>`

## Nach dem Release fällig

Eigene Issues: #… (oder: keine)
```

Abschnitte ohne Punkte entfallen beim Anlegen. Jeder Punkt nennt seinen PR.

### 2. Abschnitt im PR-Template

`pull_request_template.md` bekommt nach „Checkliste“ den Abschnitt **„Im Pre-Release prüfen“**: was CI und lokale
Tests nicht abdecken und vor dem Release am gebauten Programm geprüft werden muss, je Plattform; „nichts“, wenn die
Tests alles abdecken. Der bestehende Abschnitt „Plattform“ bleibt: er betrifft einen Pre-Release **vor dem Merge**
eines plattformspezifischen PRs, der neue Abschnitt die Prüfung **vor dem Release**.

### 3. Regeln in `CLAUDE.md`, Abschnitt „Release-Prozess“

Neuer Unterabschnitt **„Release-Issue“** und ein Schritt 0 in der Liste „Ablauf vor dem Merge“ (Issue anlegen), dazu
`Closes #N` beim Release-PR. Der Unterabschnitt sagt:

- **Wann:** sobald ein Release zeitnah ansteht, angelegt von Claude aus der Vorlage.
- **Woraus:** alle PRs seit dem letzten echten Release-Tag – Abschnitt „Im Pre-Release prüfen“, Plattform-Labels,
  bei älteren PRs die freien Überschriften (s. Anlass), dazu PR-Kommentare. Nur was ein PR anfasst.
- **Nachtragen:** Wird nach dem Anlegen ein weiterer PR gemergt, trägt Claude dessen Punkte nach. Ein PR mit Wirkung
  auf die App verlangt dann einen neuen Pre-Release; reine Doku- oder Template-PRs nicht.
- **Häkchen:** setzt, wer geprüft hat – der Nutzer an den Geräten, Claude bei dem, was es selbst geprüft hat
  (CI, Smoke-Test).
- **Nach dem Release:** Das Issue endet mit dem Merge. Was erst danach fällig wird, bekommt beim Anlegen ein eigenes
  Issue, auf das „Nach dem Release fällig“ verweist. Die Aufräum-PRs der CI (CHANGELOG-Archiv, README-Marker) brauchen
  keinen Punkt: sie erscheinen in der PR-Liste.
- **Bereich → Prüfung:** eine Tabelle, aus der Claude die Punkte ableitet. Vom Nutzer genannt: Sync, Schema-Wechsel,
  Tray. Von Claude ergänzt (Vorschlag):

  | Bereich | Prüfung im Pre-Release |
  |---|---|
  | Drive-Sync | zwei Geräte mit dem Pre-Release: Eintrag auf einem erscheint auf dem anderen, nichts geht verloren |
  | Schema-Wechsel (Store-Dateien, Sync-Doc, Settings) | Pre-Release über die Vorversion mit echten Daten installieren (vorher sichern), Start, Daten vollständig |
  | Tray | je Desktop-Umgebung: ins Tray, zurückholen, Menü, Beenden |
  | Start (`main.py`) | normaler Start und `--minimized` (wie Autostart) |
  | Installer (`installer.iss`) | Windows: Installation über die Vorversion, Deinstallation in einer Sandbox |
  | Selbst-Update | Update vom vorigen Pre-Release mit Vorabversionen an (Windows, Linux) |
  | Handy-Abgleich, Relay | echtes Handy, im LAN und über den Relay |
  | Google Kalender | Abgleich mit echtem Konto: nichts gelöscht, nichts doppelt |
  | Skalierung, Fenster, Dialoge | an der betroffenen Plattform von Hand |

## Dem Umsetzer überlassen

- Genauer Wortlaut von Vorlage, PR-Abschnitt und `CLAUDE.md`-Text.
- Ob `config.yml` einen angepassten Kommentar braucht (er sagt heute, eigene Aufgaben-Issues entstehen formlos).

## Calls von Claude

- Kein eigenes Label für Release-Issues; der Titel `Release X.Y.Z` reicht zum Finden.
- Kein Test für Vorlage und PR-Template: beides lesen Menschen und Claude, eine Abweichung fällt beim Anlegen auf.
- Für diese Änderung selbst kein eigenes Issue; der PR beschreibt sie.
- Erste Anwendung: das Issue für das anstehende Release (pre.2 läuft), sobald `gh` wieder angemeldet ist.
