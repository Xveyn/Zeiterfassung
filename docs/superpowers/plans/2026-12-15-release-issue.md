# Release-Issue Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jedes Release bekommt ein Issue als Checkliste aus einer Vorlage im Repo; PRs nennen unter fester Überschrift, was im Pre-Release zu prüfen ist; `CLAUDE.md` regelt Anlegen und Befüllen.

**Architecture:** Drei Text-Dateien ohne Wirkung auf die App: Markdown-Issue-Vorlage, ein Abschnitt im PR-Template, ein Unterabschnitt im Release-Prozess von `CLAUDE.md`. Dazu ein angepasster Kommentar in `config.yml`.

**Tech Stack:** GitHub Issue-/PR-Templates (Markdown mit YAML-Front-Matter), Markdown.

**Spec:** `docs/superpowers/specs/2026-12-15-release-issue-design.md`

## Global Constraints

- Sprache Deutsch, Stil wie die übrige Doku (kurze Sätze, keine Historie, s. `CLAUDE.md` „Kommentare und Docstrings“).
- Keine Datei unter `src/`, `pwa/`, `relay/`, `scripts/`, `tests/` ändern.
- Keine Links auf Claude-Code-Sessions (gitleaks-Regel `claude-session-link`).
- Vorlage ist Markdown, kein Formular; Titel `Release X.Y.Z`; kein Label.
- Abschnittsname im PR-Template exakt **„Im Pre-Release prüfen“**; Unterabschnitt in `CLAUDE.md` exakt **„Release-Issue“**.

## Review Focus

- Front-Matter der Vorlage, das GitHub nicht parst: die Vorlage fehlt dann still in der Auswahl „New issue“ → Task 1, Step 2 parst es.
- `Closes #N` im Release-PR: schließt nur beim Merge in den Default-Branch – Release-PRs gehen nach `master`, also passt es; im Text so belassen.
- Externe Melder sehen „Release-Checkliste“ in der Auswahl: das `about` sagt, dass sie für den Maintainer ist → Task 1, Step 2 prüft den Text.
- Umnummerierte Liste „Ablauf vor dem Merge“ bricht einen Verweis in `CLAUDE.md` oder den Claims-Test → Task 2, Step 2.
- `config.yml` zählt als Code (nicht `*.md`), der PR löst also die volle Testmatrix aus – gewollt, nichts zu tun.

---

### Task 1: Vorlage, PR-Abschnitt, `config.yml`

**Files:**
- Create: `.github/ISSUE_TEMPLATE/release.md`
- Modify: `.github/pull_request_template.md` (neuer Abschnitt zwischen „Checkliste“ und „Plattform“)
- Modify: `.github/ISSUE_TEMPLATE/config.yml:1-2` (Kommentar)

**Interfaces:**
- Produces: Vorlagenname `Release-Checkliste`, Abschnitte `Umfang`, `Pre-Release` (Unterabschnitte `Windows`, `Linux (Desktop-Umgebung)`, `macOS (optional)`, `Handy`, `Ohne Gerät`), `Release-PR`, `Nach dem Release fällig`; PR-Abschnitt `Im Pre-Release prüfen`. Task 2 verweist auf genau diese Namen.

- [ ] **Step 1: Dateien schreiben**

`release.md`: Gerüst wortgleich aus der Spec, Abschnitt „Entwurf → 1.“ (Front-Matter `name`, `about`, `title`; kein `labels`). Darüber ein HTML-Kommentar mit zwei Sätzen: leere Abschnitte beim Anlegen entfernen; jeder Punkt nennt seinen PR; Regeln in `CLAUDE.md`, „Release-Issue“.

PR-Template, neuer Abschnitt:

```markdown
## Im Pre-Release prüfen

<!-- Was CI und lokale Tests nicht abdecken und vor dem Release am gebauten
Programm geprüft werden muss, je Plattform (Windows, Linux mit Desktop-Umgebung,
macOS, Handy). „Nichts“, wenn die Tests alles abdecken. Daraus entsteht die
Checkliste des Release-Issues. -->
```

`config.yml`: Kommentar so ändern, dass er weiter stimmt – leere Issues bleiben erlaubt, die beiden Formulare sind für Meldungen von außen, `release.md` ist die Checkliste des Maintainers je Release.

- [ ] **Step 2: Prüfen**

Run:
```bash
python3 -I -c "import sys,re; t=open('.github/ISSUE_TEMPLATE/release.md',encoding='utf-8').read(); m=re.match(r'---\n(.*?)\n---\n', t, re.S); assert m, 'kein Front-Matter'; keys={l.split(':',1)[0] for l in m.group(1).splitlines()}; assert {'name','about','title'}<=keys and 'labels' not in keys, keys; assert 'Maintainer' in m.group(1); print('ok')"
grep -c '^## Im Pre-Release prüfen$' .github/pull_request_template.md
```
Expected: `ok` und `1`.

### Task 2: `CLAUDE.md`, Release-Prozess

**Files:**
- Modify: `CLAUDE.md` – Liste „Ablauf vor dem Merge“ (Abschnitt „Release-Prozess“) und neuer Unterabschnitt `### Release-Issue` direkt vor `### Release-Body = CHANGELOG-Abschnitt`

**Interfaces:**
- Consumes: Namen aus Task 1 (Vorlage `.github/ISSUE_TEMPLATE/release.md`, PR-Abschnitt „Im Pre-Release prüfen“).

- [ ] **Step 1: Text schreiben**

In der Liste: neuer erster Punkt „Release-Issue aus der Vorlage anlegen (s. „Release-Issue“)“, die übrigen rücken nach; beim Punkt „PR mergen“ ergänzen, dass der PR-Text `Closes #<Release-Issue>` trägt.

Unterabschnitt `### Release-Issue` mit den sechs Punkten der Spec, „Entwurf → 3.“ (Wann, Woraus, Nachtragen, Häkchen, Nach dem Release, Bereich → Prüfung), die Tabelle wortgleich aus der Spec. Woraus: PR-Abschnitt „Im Pre-Release prüfen“ zuerst, bei älteren PRs die freien Überschriften. Keine Herleitung, kein „bisher“.

- [ ] **Step 2: Prüfen**

Run:
```bash
grep -n 'Ablauf vor dem Merge' -A3 CLAUDE.md | head -5
grep -c '^### Release-Issue$' CLAUDE.md
grep -rn 'Schritt [0-9]\|Punkt [0-9]' CLAUDE.md src/CLAUDE.md | grep -i release
python -m pytest -q tests/test_claude_md_claims.py tests/test_ci_doc_patterns.py
```
Expected: Liste beginnt mit dem Release-Issue; `1`; kein Treffer, der auf eine alte Nummer der Liste zeigt; Tests grün.

### Task 3: Abschluss

- [ ] **Step 1: Volle Prüfung**

Run: `python -m pytest -q` (aus dem Worktree, `.venv` des Hauptverzeichnisses) und `ruff check .`
Expected: grün bis auf den bekannten lokalen PDF-Fehlalarm (#644), falls `pdftotext` abweicht.

- [ ] **Step 2: Commit nach Rückfrage beim Nutzer**

```bash
git add .github/ISSUE_TEMPLATE/release.md .github/ISSUE_TEMPLATE/config.yml .github/pull_request_template.md CLAUDE.md docs/superpowers/specs/2026-12-15-release-issue-design.md docs/superpowers/plans/2026-12-15-release-issue.md
git commit -m "docs(release): Release-Issue als Checkliste, Abschnitt „Im Pre-Release prüfen“ im PR-Template"
```
