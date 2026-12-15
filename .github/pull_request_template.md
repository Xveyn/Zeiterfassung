## Was ändert sich — und warum?

<!-- Kurz das Verhalten vorher/nachher. Bei Bezug zu einem Issue: „Closes #123". -->

## Checkliste

- [ ] `pytest` lokal grün
- [ ] `ruff check .` und `pyright` ohne neue Meldungen
- [ ] Verhaltensänderung ist durch einen Test abgedeckt (bei Bugfixes: der Test reproduziert den Fehler)
- [ ] Doku mitgezogen, falls nötig (README, `CLAUDE.md`, `src/CLAUDE.md`)

## Im Pre-Release prüfen

<!-- Was CI und lokale Tests nicht abdecken und vor dem Release am gebauten
Programm geprüft werden muss, je Plattform (Windows, Linux mit Desktop-Umgebung,
macOS, Handy). „Nichts“, wenn die Tests alles abdecken. Daraus entsteht die
Checkliste des Release-Issues. Unabhängig vom Abschnitt „Plattform“ unten,
der einen Pre-Release schon vor dem Merge verlangt. -->

## Plattform

- [ ] Die Änderung wirkt sich **nur** auf macOS und/oder Linux aus

Falls angehakt: `platform:macos` / `platform:linux` als Label setzen (bei
KDE- bzw. GNOME-spezifischem Verhalten zusätzlich `platform:kde` / `platform:gnome`)
und vor dem Merge einen **Pre-Release** bauen, damit sie dort getestet
werden kann (Actions → Release → „Run workflow" mit gesetztem `prerelease`-Häkchen,
siehe [`CLAUDE.md`](../CLAUDE.md#pre-releases-plattformübergreifende-test-builds)).

<!--
Release: Versionsbump (src/version.py), CHANGELOG-Eintrag und das release:*-Label
macht der Maintainer im Release-PR — als Contributor nichts zu tun.
-->
