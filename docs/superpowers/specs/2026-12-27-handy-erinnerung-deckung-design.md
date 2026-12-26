# Desktop-Toast nur unterdrücken, wenn das Handy die Erinnerung haben kann – Design

Stand 2026-12-27. Ansatz B ist gewählt, C als mögliche Erweiterung festgehalten.

## Anlass

Mit „Toast am Desktop unterdrücken“ (Vorgabe: aus) entfällt der Toast, sobald ein nicht widerrufenes
Handy je sein Relay-Geheimnis geschickt hat (`App._phone_covers`). Wann das war und ob das Handy die
Erinnerung kennt, zählt nicht. In vier Fällen meldet sich deshalb niemand:

1. **Handy verloren oder nicht mehr benutzt.** `MobileStore.prune` hat keinen Aufrufer: Datensatz,
   Schlüssel und Relay-Geheimnis bleiben für immer.
2. **Benachrichtigungen am Handy ausgeschaltet.** Die Web-App schickt das Geheimnis weiter mit
   (`pwa/sync.js`), auch wenn sie nur im Browser gesperrt wurden.
3. **Web-App länger als 14 Tage nicht geöffnet.** Weiter als 14 Tage voraus plant das
   Handy nicht (`HORIZON_DAYS`).
4. **Reservierung am Desktop nach dem letzten Abgleich angelegt oder geändert.** Das Handy kennt sie nicht.

## Ziel

Es gilt die Zusage aus `phone_covers`: schlimmstenfalls zwei Meldungen, nie keine. Im Zweifel kommt der Toast.

## Ansätze

- **A: nur Fall 1 und 2.** Kleinster Umbau; Fall 3 und 4 bleiben, `prune` greift erst 60 Tage nach dem
  letzten Abgleich.
- **B: A plus Frische-Prüfung am Desktop (gewählt).** Braucht nur Werte, die der Desktop schon hat
  (`last_pull_at` des Geräts, `modified_at` der Reservierung). Preis: gelegentlich eine doppelte Meldung.
- **C: das Handy bestätigt jeden Termin.** Genauer, aber neue Daten auf beiden Seiten; s. „Mögliche Erweiterung“.

## Verhalten

### 1. Frische am Desktop

Ein Handy deckt eine Erinnerung nur ab, wenn alle bisherigen Bedingungen gelten und zusätzlich:

- der letzte Abgleich (`last_pull_at`) höchstens `COVER_DAYS` = 14 Kalendertage zurückliegt, gerechnet in Ortszeit;
- bei Erinnerungen, die an einer Reservierung hängen (Reservierungs-Erinnerung, Sende-Erinnerung am
  markierten Slot): `modified_at` der Reservierung nicht nach dem letzten Abgleich liegt, bei der
  Reservierungs-Erinnerung ebenso das der Ist-Zeit des Tages (eine erfasste Kategorie nimmt ihre Erinnerung
  heraus). Unverändertes Speichern hebt den Stempel nicht. Gleichstand zählt als bekannt: eine vom Handy übertragene Änderung trägt denselben Zeitpunkt wie der Abgleich.

Ein unlesbarer oder in der Zukunft liegender Zeitpunkt gilt als „nicht abgedeckt“. Bei mehreren Handys
genügt eines, das alles erfüllt. Die 14 Tage gelten auch für die monatliche Sende-Erinnerung, obwohl deren
Zeitpunkte 62 Tage voraus reisen: eine Regel statt zweier.

Die Entscheidung bleibt Tk-frei in `mobile_reminders.phone_covers`, mit den
Abgleichszeiten der Geräte, der Uhrzeit und den Stempeln als Argumenten. Die Scheduler reichen den Tag durch. Gelesen
wird weiter nur Speicher (UI-Thread). Ein abgedeckter Termin gilt wie bisher als gefeuert.

### 2. Das Handy meldet „aus“

- Der Teil `push` der Abgleich-Anfrage ist `{relay_secret}`, wenn Benachrichtigungen wirklich aktiv sind
  (Zustand `on`: eingeschaltet, erlaubt, Abo vorhanden), sonst `{enabled: false}`. Lässt sich der Zustand
  nicht ermitteln, gilt „aus“. Wie bisher nur im ersten Päckchen und nur an einen Desktop, der `reminders` sendet.
- Der Zustand hängt an Browser-Schnittstellen; `SyncClient` bekommt ihn deshalb als Funktion von `app.js`.
- Der Desktop löscht bei `{enabled: false}` das lokale Geheimnis des Geräts. Fehlt `push` oder ist es
  unbrauchbar, ändert sich nichts. Das Objekt am Relay löscht wie bisher das Handy selbst.
- Das Ausschalten auf der Seite „Benachrichtigungen“ stößt danach einen Abgleich an, wie das Einschalten.
  Beim Trennen nicht: dort darf nach der Abmeldung kein Abgleich mehr laufen.
- Folge am Desktop: ohne Geheimnis ist auch die Testbenachrichtigung für das Gerät nicht mehr verfügbar.

### 3. Abgelaufene Handys vergessen

`MobileService._maintain_keys` ruft `prune` als erste Stufe unter der Gerätesperre, vor dem Aufräumen von
Schlüsseln, Geheimnissen und Boxen, die dadurch gleich mitgehen. Bei nicht gelesener Gerätedatei
(`read_only`) entfällt die Stufe. Das Log nennt nur die Anzahl. Das betrifft Geräte, deren Kopplung seit
mehr als 30 Tagen abgelaufen ist, also 60 Tage nach dem letzten Abgleich; auch widerrufene.

Meldet sich ein vergessenes Handy doch noch, muss es neu koppeln. Das müsste es schon seit dem Ablauf;
seine nicht übertragenen Einträge bleiben erhalten.

### 4. Verträglichkeit

`PROTOCOL` bleibt 2, alle Felder sind additiv.

| Web-App | Desktop | Ergebnis |
|---|---|---|
| alt | neu | schickt das Geheimnis wie bisher; Frische und Vergessen wirken, „aus“ kommt nicht an |
| neu | alt | `{enabled: false}` wird ignoriert, Verhalten wie heute |

## Tests

- `phone_covers`: Tag 14 und 15, Sommerzeit, Stempel vor/gleich/nach dem Abgleich, unlesbar, Zukunft, mehrere Geräte.
- Scheduler: der Stempel der richtigen Reservierung kommt an; monatlich ohne Stempel.
- `parse_push`: Geheimnis, „aus“, fehlend, unbrauchbar (auch beides zugleich: gilt als „aus“).
- Route: „aus“ entfernt das Geheimnis nur dieses Geräts; ein Fehler dabei lässt den Abgleich gelingen.
- `MobileService`: vergessenes Gerät verliert Datensatz, Schlüssel, Geheimnis und Box; nicht bei `read_only`.
- PWA: `push` je Zustand, nur im ersten Päckchen; Ausschalten löst einen Abgleich aus, Trennen nicht.
- Vertrag: `reminders-contract.json` um die Anfrage `{enabled: false}` ergänzen, von beiden Seiten gelesen.

## Doku

`docs/known-limitations.md` (Abschnitt zum Relay und „Der Desktop-Toast entfällt nur mit Sicherheit“),
`src/CLAUDE.md` („Erinnerungen reisen additiv mit“), `pwa/CLAUDE.md` („Benachrichtigungen“).

## Bleibende Grenzen

- Geänderte Erinnerungs-Einstellungen am Desktop kennt das Handy erst nach dem nächsten Abgleich.
- Der Abgleich belegt nicht, dass der Zeitplan den Relay erreicht hat oder das Handy die Meldung anzeigt.
- Eine Reservierung, die der Kalender-Abgleich mit einem älteren Stempel nach dem letzten Handy-Abgleich
  einträgt, gilt als bekannt.
- Geht die Uhr des Rechners beim Start um Wochen vor, kann er gültige Handys vergessen; sie müssen neu koppeln.

## Mögliche Erweiterung (Ansatz C, nicht Teil davon)

Das Handy schickt im Abgleich mit, welche Termine der Relay angenommen hat: die Kennungen und Zeitpunkte
seines Plans samt Sendezeit. Der Desktop unterdrückt dann genau diese Toasts. Das schlösse die ersten drei
Grenzen bis auf die Anzeige am Handy selbst. Offen wären:

- Der Zeitplan geht erst **nach** dem Abgleich an den Relay, die Bestätigung käme also erst mit dem
  nächsten Abgleich oder bräuchte einen zweiten.
- Kennungen hängen am Slot-Index (`r<Datum>-<Index>`); der Desktop müsste sie nachbilden.

Sinnvoll, falls trotz B Erinnerungen ausbleiben oder doppelte Meldungen stören. B steht dem nicht im Weg:
die Entscheidung bleibt in `phone_covers`.

## Umfang

Ein PR über `src/` und `pwa/`. Die Web-App geht mit dem Merge live, der Desktop mit dem nächsten Release;
dazwischen gilt die Zeile „neu / alt“. Im Pre-Release zu prüfen: Benachrichtigungen am Handy ausschalten,
danach kommt der Toast am Desktop; am Desktop eine Reservierung für gleich anlegen, ohne abzugleichen,
der Toast kommt.
