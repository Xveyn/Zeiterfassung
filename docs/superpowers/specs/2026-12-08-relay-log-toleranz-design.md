# Relay-Verbindung: Warnung erst nach einer Toleranz

## Anlass und Ziel

Die WebSocket einer Relay-Box bricht im Alltag rund zwei Mal am Tag ab, unabhängig je Box, und steht
im Median nach 1 s wieder (234 Fälle über fünf Wochen, längster 16 s). Dazu kommen gemeinsame Abbrüche
nach jedem Aufwachen aus dem Standby. Heute erzeugt **jeder** Abbruch sofort eine Warnung
(`Relay-Box … nicht verbunden (…)`) — ein Monat Log trägt so gut 150 Warnungen, von denen keine etwas
Bemerkbares meldet. Eine echte Störung (Internet weg, Relay nicht erreichbar) geht darin unter.

Ziel: Eine Warnung heißt wieder „die Box ist so lange getrennt, dass es auffallen kann“. Kurze
Abbrüche bleiben für die Auswertung sichtbar, aber als Info.

**Nicht-Ziele:** Ursache der Abbrüche beheben (sie liegt außerhalb des Clients), den Standby schneller
erkennen, Verhalten der Verbindung (Backoff, Heartbeat, Neuverbinden) ändern. Geändert wird nur, was
und auf welcher Stufe geloggt wird.

## Ansätze

- **A. Zeitgrenze (gewählt):** Warnung erst, wenn eine Box länger als `warn_after_s` (30 s) am Stück
  getrennt ist. Misst, was zählt: Die Web-App wartet 15 s auf den Desktop, ein Ausfall über 30 s kann
  also eine Handy-Anfrage scheitern lassen; alle beobachteten Wackler (höchstens 16 s) bleiben still.
- **B. Zählgrenze** (Warnung, sobald auch der erste neue Versuch scheitert): einfacher, misst aber das
  Falsche — nach dem Aufwachen braucht das Netz manchmal Sekunden, B warnte dort ohne Folgen.

## Verhalten

- Ein Ausfall beginnt mit dem ersten gescheiterten Versuch bzw. erkannten Abbruch, wenn gerade keiner
  läuft. Sein Grund (`geschlossen, Code …`, `keine Antwort auf ping`, `gaierror` …) ist der des
  **ersten** Fehlschlags.
- **Er endet erst, wenn sich eine Verbindung bewährt hat:** sie hat etwas empfangen (Pong, Slot, `ok`)
  oder `warn_after_s` gehalten, ohne am Heartbeat zu scheitern. Stirbt jede Verbindung gleich nach dem
  Aufbau wieder oder antwortet nie, läuft der Ausfall weiter und warnt (Befund im Review: sonst begänne
  die Zählung bei jedem gelungenen Handshake neu, und eine flatternde Verbindung warnte nie).
- Jeder gescheiterte Versuch prüft die Dauer seit Beginn des Ausfalls. Ab `warn_after_s` gibt es
  **eine** Warnung je Ausfall: `Relay-Box <marke> seit <Dauer> nicht verbunden (<Grund>), neuer Versuch
  nach Wartezeit`, mit dem Grund des **aktuellen** Fehlschlags (er sagt, warum es noch nicht geht).
  Alle übrigen Fehlschläge nur auf DEBUG. Kein eigener Timer: die Wartezeiten des Backoffs
  (1, 2, 4 … 60 s) treffen die Grenze nach rund 31 s.
- **Ausnahme endgültige Absagen des Relays:** Drosselung (Code 1008, 60 Nachrichten je Minute),
  Rahmen zu groß (1009) und falscher Nachrichtentyp (1003) warnen sofort — das sind keine
  Netzwackler.
- Steht die Verbindung wieder: eine Info-Zeile `Relay-Box <marke> verbunden nach <Dauer> (zuvor:
  <Grund>)`, egal ob vorher gewarnt wurde; die Dauer zählt ab Beginn des Ausfalls. Das erste
  Verbinden ohne Fehlschlag bleibt `Relay-Box <marke> verbunden`; ein Neuverbinden ohne Fehlschlag
  (`wiped`) loggt wie bisher nichts Zusätzliches.
- Dauer als Text: unter 2 Minuten in Sekunden (`1 s`, `31 s`), darüber über
  `time_utils.format_minutes_hm` (`4 min`, `2 h 5 min`).
- Unverändert: `replaced` warnt wie bisher, das Geheimnis steht nie im Log (nur `short_mark`), von
  Ausnahmen nur Typ bzw. `ConnectFailed.kind`.

## Umsetzung (Rahmen)

- `LinkTiming.warn_after_s: float = 30.0` — neben Heartbeat und Backoff, damit Tests die Grenze
  verkürzen können.
- Der Zustand des Ausfalls gehört wie heute `reported` allein dem Leser-Thread der Box (Beginn,
  Grund, schon gewarnt), Zeit über `time.monotonic()`.
- `src/CLAUDE.md`, „Regeln der Relay-Verbindung“, Punkt *Geheimnis*: die Log-Regel („eine Warnung je
  Zustandswechsel“) wird durch die neue ersetzt.

## Bekannte Grenzen

- Nach dem Standby zählt der Ausfall erst ab dem Erkennen (Heartbeat bis 90 s plus 30 s Wartezeit),
  nicht ab dem Aufwachen. Für die Warnung ist das richtig — vorher weiß der Client nichts vom Ausfall.
- Gezählt wird mit `time.monotonic()`. Ob die Uhr den Standby mitzählt, hängt von der Plattform ab
  (Linux und macOS nicht); ein Ausfall über einen Standby hinweg kann deshalb je Plattform mit
  anderer Dauer erscheinen. Nicht geprüft.
- Eine flatternde Verbindung schreibt weiter je Runde eine Info-Zeile (vorher Warnung plus Info).
