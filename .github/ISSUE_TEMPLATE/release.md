---
name: Release-Checkliste
about: Für den Maintainer – legt Claude an, sobald ein Release ansteht. Der Release-PR schließt es.
title: "Release X.Y.Z"
---

<!-- Abschnitte ohne Punkte beim Anlegen entfernen. Jeder Punkt nennt seinen PR.
Regeln zum Befüllen: CLAUDE.md, Abschnitt „Release-Issue“; die Punkte unter
„Release-PR“ folgen dort der Liste „Ablauf vor dem Merge“.
Beim Anlegen per `gh issue create` nur den Text ab „## Umfang“ als Body
übernehmen und den Titel über `--title` setzen. -->

## Umfang

Release **X.Y.Z** (Patch | Minor | Major). PRs seit `vA.B.C`: #…, #…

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
- [ ] CHANGELOG-Abschnitt nennt jeden PR mit Wirkung für Nutzer aus „Umfang“
- [ ] `python scripts/resolve_readme_version.py`
- [ ] Screenshots gegen die Änderungen geprüft
- [ ] Label `release:patch`, `release:minor` bzw. `release:major`
- [ ] PR-Text enthält `Closes #<dieses Issue>`

## Nach dem Release fällig

Eigene Issues: #… (oder: keine)
