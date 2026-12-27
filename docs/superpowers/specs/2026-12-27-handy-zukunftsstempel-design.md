# Handy: Tage mit Zukunftsstempel beim Abgleich reparieren – Design

Stand 2026-12-27. Ansatz C ist gewählt.

## Anlass

Geht die Handy-Uhr beim Speichern mehr als 15 Minuten vor, trägt der Ist-Tag einen Stempel in der Zukunft. Ist die Uhr
wieder richtig, lehnt der Desktop den Tag ab (`422`, „modified_at liegt in der Zukunft“). Ändern und Leeren setzen auf dem
alten Stempel auf und helfen nicht; der Tag hängt, bis die Uhrzeit den Stempel eingeholt hat. Das gilt auch für schon
übertragene Tage, die bei falscher Uhr geändert wurden. Jeder Abgleich scheitert außerdem am ersten betroffenen Tag und
hält die übrigen auf.

## Ansätze

- **A: beim nächsten Bearbeiten korrigieren.** Klein, aber jeder Tag muss von Hand gespeichert werden.
- **B: vor jedem Senden korrigieren.** Geht die Uhr gerade nach, würden richtige Stempel zurückgesetzt.
- **C: korrigieren, wenn der Desktop die Uhr bestätigt hat (gewählt).** Er prüft sie vor den Tagen. Eine Ablehnung wegen
  des Stempels heißt also: die Handy-Uhr geht höchstens 15 Minuten falsch.

## Verhalten

- Nach einer solchen Ablehnung bekommen der abgelehnte Tag und alle nicht übertragenen Ist-Tage mit einem Stempel mehr
  als 14 Minuten voraus die aktuelle Zeit; sie gehen im selben Lauf noch einmal hinaus. Jeder Tag höchstens einmal je Lauf, danach bleibt er als abgelehnt sichtbar.
- Der neue Stempel verliert nicht gegen einen unveränderten Stand des Desktops (`last_pull_at + 1 s`). Hat der Desktop den
  Tag auch geändert, entsteht wie sonst ein Konflikt.
- Schon früher als abgelehnt markierte Tage bleiben liegen, bis man sie erneut speichert (auch unverändert). Von selbst
  gesendet, überschriebe die alte Fassung eine inzwischen am Desktop gemachte Eingabe ohne Konflikt (Review-Befund).
- Aus anderem Grund abgelehnte Tage bleiben unberührt. Hat ein anderer Tab den Tag geändert, wird nichts überschrieben.
- Nur die Web-App ändert sich, der Fix wirkt auch mit älteren Desktops.

## Nicht enthalten

- **Reservierungen und Krankheitstage.** Sie kennen keinen Konflikt; eine neu gestempelte Änderung könnte still verlieren.
- **Mögliche Erweiterung: Abgleich nach Ständen** statt nach Uhrzeit. Wird getrennt untersucht.
