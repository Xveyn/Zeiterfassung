# Changelog

Ältere Versionen stehen im [Archiv](CHANGELOG-archive.md).

## 1.31.1 — 2026-12-16

Die App sagt jetzt Bescheid, wenn sie nicht starten kann, modale Dialoge
bleiben modal, und was man am Handy löscht, bleibt auch nach einem
Verbindungsabbruch gelöscht. Dazu viele kleine Korrekturen beim Reparieren
von Dateien, beim Abgleich und beim Entfernen der App.

### Geändert
- **Lokale API: Zeiten in Teilen abrufen**: `GET /v1/entries` nimmt
  `limit=N` und liefert dann höchstens `N` Tage, dazu `next_from` als Beginn
  der nächsten Abfrage. Ohne `limit` bleibt die Antwort, wie sie war.
- **Lokale API: neues Token ohne Neustart**: Wird die Datei `api-token`
  geändert, gelöscht oder neu erzeugt, gilt das ab der nächsten Anfrage.
  „Neu erzeugen“ geht auch, wenn das bisherige Token unlesbar ist.
- **Handy-Abgleich über den Relay**: Der Relay nimmt höchstens 256 KiB je
  Nachricht an, die Datenschutzhinweise der App nennen jetzt diese Grenze. Ein
  Rechner mit Version 1.30.1 oder älter und sehr vielen Einträgen bekommt über
  den Relay keine Antwort mehr ans Handy, bis er aktualisiert ist.
- **Protokoll**: Kurze Abbrüche der Relay-Verbindung stehen dort als Info,
  eine Warnung kommt erst, wenn die Verbindung länger als 30 s fehlt. Fehler in
  Hintergrund-Threads stehen jetzt ebenfalls im Protokoll.
- **Zeiterfassung entfernen und Deinstallation**: Beide melden jetzt auch die
  Erinnerungen des Handys beim Relay ab. „Zeiterfassung entfernen“ (macOS,
  Linux) sagt dazu, was am Handy noch zu tun ist, und nennt Einträge im
  Schlüsselbund, die sich nicht löschen ließen. Der Windows-Uninstaller
  löscht auch das Protokoll des Update-Helfers.

### Behoben
- **Start bricht ohne Meldung ab**: Ließ sich eine Datei beim Start weder
  lesen noch beiseitelegen, endete die App ohne jede Spur. Jetzt erscheint eine
  Meldung mit Datei, Ordner und Grund. Ist eine Datei nur kurz gesperrt, etwa
  direkt nach der Anmeldung, versucht die App es nach 1,5 s ein zweites Mal.
- **Modale Dialoge**: Schloss sich ein Unterdialog außer der Reihe oder
  während das Fenster im Infobereich lag, ließ sich danach das Hauptfenster
  anklicken, obwohl die Einstellungen noch offen waren. Nach dem Zurückholen
  aus dem Infobereich liegt die Tastatur jetzt im offenen Dialog: Escape
  schließt ihn, und die Pfeiltasten blättern nicht mehr im Kalender.
- **Einträge nach einem Abgleich verloren**: Blieb nach einem Abgleich die
  Zwischendatei liegen, etwa weil eine Datei kurz gesperrt war, ersetzte der
  nächste Start alles, was seitdem erfasst wurde. Jetzt gewinnt der neuere
  Stand.
- **Gelöschter Tag kam zurück**: Nach einer älteren Konfliktauflösung und dem
  Aufräumen durch ein anderes Gerät konnte der Drive-Sync einen gelöschten Tag
  wiederherstellen.
- **Google Kalender**: Ein in Google über Mitternacht gezogener Termin wurde
  zu einer Reservierung, die vor ihrem Beginn endete. Jetzt endet sie um
  23:59.
- **Reparatur beim Start**: Ein verworfener, beschädigter Urlaub ließ seinen
  Termin im Google Kalender für immer stehen; jetzt wird er gelöscht, sobald
  ein neuer Urlaub den Zeitraum berührt oder man die Urlaubstermine entfernen
  lässt. Ein reparierter Reservierungstag setzt sich nicht mehr gegen ältere,
  noch nicht abgeglichene Änderungen vom Handy durch.
- **Löschen am Handy**: Ein entfernter Krankheitstag oder eine gelöschte
  Reservierung konnte nach einem Verbindungsabbruch zurückkommen. Reservierungen,
  die ein Gerät mit vorgehender Uhr gespeichert hatte, lassen sich am Handy
  wieder ändern und löschen. Die Web-App ist seit dem 15.12. so; der Teil am
  Rechner kommt mit dieser Version.
- **Krankheit über das Handy**: Ein Krankheitsblock ließ sich über das Handy
  auf mehr als 366 Tage verlängern. Jetzt lehnt der Rechner das ab, wie im
  Dialog.
- **Zugangsdaten**: Die Sicherungskopie einer beschädigten `webhooks.json`
  enthält keine Secrets mehr im Klartext. Verschwand beim Speichern von
  Zugangsdaten die geschützte Zwischendatei, legte die App sie ungeschützt neu
  an; jetzt scheitert das Speichern, und die bisherige Datei bleibt.

## 1.31.0 — 2026-12-05

In der Web-App lässt sich eine Reservierung jetzt mit Check-in und Check-out
im Moment erfassen. Die Einstellungen der Web-App sind neu geordnet, und
beschädigte Dateien repariert die App am Rechner jetzt beim Start, mit
Sicherung und Hinweis.

### Hinzugefügt
- **Web-App: Check-in & Check-out**: Zu einer Reservierung von heute tippst du
  beim Anfangen auf „Check-in“ und beim Aufhören auf „Check-out“. Daraus wird
  ein normaler Zeiteintrag mit den tatsächlichen Zeiten, der wie jeder andere
  zum Rechner geht. Einschalten lässt es sich unter Einstellungen →
  Check-in & Check-out (dafür muss am Rechner „Reservierungen verwenden“ an
  sein), je Kategorie an oder aus.
  - **Erinnerungen**: Auf Wunsch erinnert das Handy vor, zu oder nach Beginn
    und Ende.
  - **Vergessener Check-out**: Die Schicht bleibt offen, die Woche zeigt einen
    Hinweis, und am nächsten Tag fragt die Web-App beim Start nach. Selbst
    ausgecheckt wird nie.
- **Über Zeiterfassung**: Einstellungen → App am Rechner und „Über die App“ in
  der Web-App verlinken den Quellcode, das Melden von Fehlern und das
  Mitwirken.

### Geändert
- **Web-App: Einstellungen neu geordnet**: Statt vier Reitern gibt es eine
  Übersicht wie in den Einstellungen des Handys, mit Unterseiten: „Dieses
  Handy“ (Benachrichtigungen, Bedienung, Sicherheit & Speicher) und „Mit dem
  Desktop“ (Kategorien, Verbindung, Über die App). Jede Zeile zeigt ihren
  Zustand, ein Punkt markiert, wo etwas zu tun ist.
- **Updates-Tab**: Beim Öffnen steht sofort der letzte Stand samt Changelog da,
  und eine Prüfung ohne neue Version lässt die Anzeige stehen, statt zu
  flackern.
- **Einstellungen → App**: Die drei Knöpfe unter „Daten“ stehen in einer Reihe.
- **Handy-Abgleich über den Relay**: Eine Nachricht ist jetzt höchstens
  256 KiB groß. Bei sehr vielen Einträgen geht der Verlauf deshalb weniger weit
  zurück (nie unter 90 Tage), und die Web-App schickt viele nicht übertragene
  Tage in mehreren Päckchen. Mit sehr vielen Slots an jedem Tag (ab etwa 10 mit
  Notizen, ohne Notizen ab etwa 24) gelingt der Abgleich über den Relay nicht
  mehr; im WLAN gibt es diese Grenze nicht.

### Behoben
- **Beschädigte Dateien**: Waren Reservierungen, Urlaub oder Krankheitstage
  beschädigt, scheiterten Kalender-Abgleich, Dialoge oder Bericht erst beim
  Lesen, und eine Datei mit falscher Form überschrieb das nächste Speichern
  ohne Sicherung. Jetzt repariert die App die Dateien beim Start, sichert sie
  vorher und sagt Bescheid. Ist die Datei der Zeiten unlesbar, legt die App
  sie wie bisher beiseite, sagt das jetzt aber auch; bisher startete sie still
  ohne Einträge.
- **Reste abgestürzter Schreibvorgänge**: Stürzte die App beim Speichern ab,
  blieb eine Temp-Datei mit dem ganzen Stand im Datenordner liegen, bei
  Zugangsdaten im Klartext. Die App räumt solche Reste beim nächsten Start ab,
  ebenso „Zeiterfassung entfernen“ und der Windows-Uninstaller.
- **Einstellungen nicht mehr modal**: Nach dem Schließen eines Unterdialogs
  (Koppeln, SMTP, Webhook, Kategorien, Urlaub, Krankheit …) ließ sich das
  Hauptfenster anklicken, obwohl die Einstellungen noch offen waren.
- **Reiter „Mobil“**: Während ein Handy abglich oder gekoppelt wurde, hing die
  Oberfläche einige Sekunden.
- **Protokoll**: Ein belegter Port steht dort als eine Zeile statt mit
  Fehlerausgabe, und die Startzeile nennt die UI-Skalierung richtig.
- **Web-App: mehrere offene Tabs**: Zwei Tabs überschrieben sich gegenseitig
  Einstellungen, Krankheitstage und Kategorien, und ein Abgleich konnte
  Einträge überschreiben, die ein anderer Tab gerade gespeichert hatte.
- **Web-App: Speichern während des Abgleichs**: Eine Änderung, die genau
  während des Abgleichs gespeichert wurde, konnte verloren gehen.
- **Web-App: gelöschte Reservierung**: Eine nur am Handy angelegte
  Reservierung kam zurück, wenn man sie während eines laufenden Abgleichs
  löschte.
- **Web-App: Erinnerungen nach „Reparieren“**: „Reparieren“ verlor das Abo für
  Benachrichtigungen, und der Schalter stand scheinbar auf aus. Die Web-App
  erneuert das Abo jetzt selbst, die Einstellungen zeigen den neuen Zustand
  sofort.
- **Web-App: Trennen**: Ein Schreibvorgang, der beim Trennen gerade unterwegs
  war, konnte nach dem Löschen der lokalen Daten Reste hinterlassen.

## 1.30.1 — 2026-11-28

### Behoben
- **Tages-Dialog zu breit**: Seit den Notizen war der Tages-Dialog deutlich
  breiter als nötig, auch ganz ohne Slot. Die Notiz steht jetzt in einer
  eigenen Zeile unter ihrem Slot und zeigt dort mehr Text. Jeder Slot steht in
  einem Rahmen, damit klar ist, welche Notiz zu welchem Slot gehört.
- **Kalender: abgeschnittene Zeiten**: Bei mehreren Slots an einem Tag war die
  Zeitzeile ohne eingetragenen Stundenlohn links und rechts abgeschnitten.
  Passt sie nicht in die Zelle, zeigt die Zelle jetzt den Beginn und die Zahl
  der weiteren Slots („08:00 +2“). Alle Slots stehen weiter im Tooltip.
- **Web-App: Krankheitsstunden in der Woche**: Unter „Woche gesamt“ steht jetzt
  eine eigene Zeile „Krankheit“ mit den Krankheitsstunden der Woche.
  „Woche gesamt“ bleibt die Arbeitszeit.

## 1.30.0 — 2026-11-27

Krankheitstage lassen sich jetzt eintragen. Sie gleichen sich zwischen den
Geräten und mit dem Handy ab, und auf Wunsch stehen sie im Bericht. Dazu kommt
ein neues App-Icon.

### Hinzugefügt
- **Krankheitstage**: Krankheit lässt sich als Zeitraum eintragen, über
  „Krank melden“ im Tages-Dialog oder unter Einstellungen → Arbeitszeit →
  „Krankheit verwalten“. Ist ein Tag als Urlaub eingetragen, bietet die Meldung
  dort ebenfalls „Krank melden“ an.
  - **Stunden je Tag**: Die App schlägt sie vor, wahlweise aus der
    Standardzeit des Wochentags oder dem Durchschnitt der letzten drei Monate.
    Liegt am Tag eine Reservierung, zählen deren Stunden. Wochenenden und
    Feiertage zählen 0. Jeder Tag lässt sich anpassen.
  - **Hinweise**: Die App kürzt nichts selbst. Sie weist darauf hin, dass die
    Entgeltfortzahlung in der Regel nach sechs Wochen endet und dass die
    Stunden ein Vorschlag sind.
  - **Kalender**: Krankheit hat dort eine eigene Farbe und gewinnt über Urlaub,
    Feiertag und Wochenende. Ein Linksklick öffnet den Zeitraum, ein Rechtsklick
    löscht ihn.
  - **Sperren**: An einem Krankheitstag lässt sich keine Arbeitszeit erfassen,
    und ein neuer Urlaub lässt sich nicht über Krankheitstage legen.
  - **Reservierungen**: Liegen im Zeitraum Reservierungen, bietet die Meldung
    an, sie zu löschen.
- **Krankheit im Bericht**: Mit dem neuen Häkchen „Krankheit ausweisen“ in
  Senden und Export bekommen Mail, PDF und Webhook einen eigenen
  Krankheits-Block, und „Zu vergüten gesamt“ zählt die Krankheitsstunden mit.
  Liegt Urlaub auf einem Krankheitstag, zählt dort nur die Krankheit. Ohne das
  Häkchen bleiben Bericht, PDF und Webhook genau wie bisher.
- **Krankheitstage auf allen Geräten**: Sie reisen per Drive-Sync zu deinen
  anderen Rechnern und gleichen sich mit dem Handy ab. In der Web-App meldest
  du Krankheit, siehst sie in der Woche und entfernst sie wieder. Die Stunden
  rechnet der Rechner. Ältere Versionen auf anderen Geräten laufen ohne
  Einschränkung weiter, sie sehen die Krankheitstage nur nicht.
- **Lokale API**: Neue Routen `GET`/`POST /v1/sick` und `DELETE /v1/sick/{Datum}`.
  Die Auswertungen enthalten die Krankheitsstunden (`sick_minutes`).

### Geändert
- **Neues App-Icon**: ein Kalenderblatt mit Uhr auf dunkler Kachel, in allen
  Größen scharf, auch in der Web-App. Die Bilder im README sind neu aufgenommen.
- **Datenschutzhinweise**: Ein neuer Abschnitt erklärt, wo Krankheitstage
  gespeichert werden und wann sie das Gerät verlassen.
- **Relay**: Eine Box, die 14 Tage lang nicht benutzt wird, räumt sich selbst
  auf (bisher 90 Tage). Ist der Rechner länger aus, kommen die letzten
  Handy-Änderungen mit dem nächsten Abgleich des Handys an.

### Behoben
- **Zeitpunkte in Ortszeit**: Der Konfliktdialog, Einstellungen → Mobil und der
  Import-Dialog zeigten Zeitpunkte in UTC statt in deiner Ortszeit, im Winter
  eine Stunde und im Sommer zwei Stunden daneben. Das gilt auch für die Web-App.
- **Einstellungen → API**: Die Routenübersicht zeigt die Methoden in einer
  eigenen Spalte. Die Pfade stehen damit sauber untereinander.
- **Web-App: Reservierung vom Rechner löschen**: Eine Reservierung, die vom
  Rechner kam, ließ sich am Handy nicht dauerhaft löschen. Beim nächsten Abgleich
  stand sie wieder da.
- **Protokoll**: Im ausführlichen Protokoll (`ZEITERFASSUNG_LOG_LEVEL=DEBUG`)
  stand beim PDF-Export der Inhalt des Berichts. Er steht dort nicht mehr.
