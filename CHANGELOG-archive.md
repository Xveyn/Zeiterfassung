# Changelog — Archiv

Ältere Versionen, neueste zuerst. Die aktuellen stehen in [CHANGELOG.md](CHANGELOG.md).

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

## 1.29.1 — 2026-11-25

### Behoben
- **Linux: 1.29.0 startete nicht**: Die AppImage von 1.29.0 brach unter Linux-Systemen mit
  glibc vor 2.42 (etwa Debian 13 und Ubuntu 24.04) direkt beim Start ab (`GLIBC_2.42 not
  found`), weil der Build-Rechner von GitHub auf Ubuntu 26.04 gewechselt war. 1.29.1 wird wieder
  auf Ubuntu 24.04 gebaut und läuft wie 1.28.0. Wer 1.29.0 unter Linux bereits installiert hat
  und die App nicht mehr starten kann, lädt die AppImage von 1.29.1 von der Release-Seite und
  ersetzt die alte Datei; die Daten bleiben unberührt. Windows und macOS waren nicht betroffen.

## 1.29.0 — 2026-11-25

Ein Zeitblock kann jetzt eine Notiz tragen, am Rechner und auf dem Handy, und
der Bericht schlüsselt auf Wunsch je Notiz auf. Die Slots eines Tages stehen
chronologisch, nach Kategorie oder in einer eigenen Reihenfolge.

### Hinzugefügt
- **Notiz am Slot**: Jeder Zeitblock der Arbeitszeit kann eine einzeilige Notiz
  tragen, die die Kategorie verfeinert (Kategorie „Montage“, Notiz „Kunde
  Mustermann“), höchstens 200 Zeichen. Im Tages-Dialog steht dafür ein Feld mit
  Vorschlägen aus den bisher benutzten Notizen (die der gewählten Kategorie
  zuerst). Die Notiz erscheint im Tooltip der Kalenderzelle, im Löschen-Dialog,
  im Konfliktdialog und im Bericht (in der Kategorie-Spalte, keine neue Spalte);
  der Webhook trägt sie am Slot (`notiz`, nur wenn vorhanden), die lokale API
  liest und schreibt sie. Reservierungen und das Teilen von Arbeitszeiten bleiben
  ohne Notiz.
- **Bericht: „Nach Notiz aufschlüsseln“**: Unter „Nach Kategorie aufschlüsseln“
  im Senden- und Export-Dialog; die „Summe je Kategorie“ bekommt dann Unterzeilen
  je Notiz. Der Schalter erscheint nur, wenn es überhaupt eine Notiz gibt.
- **Notiz auf dem Handy**: Die Web-App zeigt Notizen in der Woche (als eigene
  Zeile oder hinter der Kategorie, Einstellungen → Verbindung → „Notizen“) und in
  den Konflikten, und im Tages-Editor gibt es dasselbe Feld mit aufklappbarer
  Liste der bisherigen Notizen. Die Web-App bietet das nur an, wenn der Rechner
  diese Version hat; Notizen am Rechner, die das Handy noch nicht kennt, bleiben
  beim Abgleich erhalten.
- **Reihenfolge der Slots**: Einstellungen → Arbeitszeit → „Slots eines Tages“:
  chronologisch (Standard), nach Kategorie oder eigene Reihenfolge, die du im
  Tages-Dialog mit ▲/▼ festlegst. Die Einstellung reist per Drive-Sync, und das
  Handy zeigt die Slots in derselben Reihenfolge. Die Liste der Kategorien lässt sich im Kategorien-Dialog
  ebenfalls mit ▲/▼ ordnen; die Reihenfolge gilt in allen Auswahllisten.
- **Web-App: Zeiten per Wisch verschieben**: Ein waagerechter Zug auf den
  Zeitfeldern eines Slots verschiebt Start und Ende gemeinsam; die Schrittweite
  (oder aus) steht unter Einstellungen → Verbindung.

### Behoben
- **Slots eines Tages**: Ein später angelegter früherer Slot stand bisher hinter
  den vorhandenen; die Slots werden jetzt in der gewählten Reihenfolge angezeigt
  und gespeichert.
- **Web-App: Updates kamen nicht an**: Änderte ein Update nur die Build-Kennung,
  startete Chrome den neuen Service Worker nicht und die Web-App blieb auf dem
  alten Stand. Die Kennung steht jetzt auch im Hauptskript, und die Update-Suche
  umgeht den HTTP-Cache.
- **Web-App: Zeitfelder auf dem iPhone** überlappten in der Slot-Zeile nicht mehr.
- **Web-App: Erinnerung trotz eingetragener Zeit**: Eine am Handy eingetragene
  Ist-Zeit nimmt die zugehörige Erinnerung jetzt sofort heraus, auch wenn der
  Rechner aus ist.

### Bekannte Grenzen
- Notizen und ältere Versionen: Ändert eine ältere App-Version die Startzeit
  eines Slots oder löscht ihn, geht dessen Notiz verloren; in seltenen
  Reihenfolgen mit drei Geräten kann eine gelöschte oder geänderte Notiz
  zurückkommen. Einzelheiten unter
  [Slot-Notizen](docs/known-limitations.md#slot-notizen-519-bekannte-grenzen).
- Geteilte Arbeitszeiten kommen ohne Notizen an.

## 1.28.0 — 2026-11-09

Die Handy-Web-App kann sich jetzt selbst vom Rechner trennen, bekommt eine
App-Sperre, einen Einrichtungs-Screen und ein Debug-Protokoll und ist
überarbeitet. Unter Linux weist die App auf eine geänderte Skalierung hin, wenn
du den Monitor wechselst.

### Hinzugefügt
- **Handy trennen**: Die Web-App hat unter Einstellungen → Verbindung „Trennen
  und lokale Daten löschen“. Nach einer Rückfrage (die zuerst abgleicht und sagt,
  wie viele Änderungen noch nicht am Rechner sind) meldet sich das Handy am
  Rechner ab und löscht alle Daten auf dem Handy; danach steht wieder der
  Einrichtungs-Screen da. Der Rechner widerruft das Gerät, räumt Schlüssel,
  Relay-Box und Push-Objekt ab und meldet es: als Dialog bei sichtbarem Fenster,
  als Toast im Infobereich bei verstecktem, sonst im Log. Einstellungen → Mobil
  führt das Gerät als „vom Handy getrennt“, bis du es mit „Entfernen“ aus der
  Liste nimmst. Über den Relay liegt die Abmeldung in der Box, bis sich der
  Rechner verbindet. Dafür gibt es die neue Route `POST /v1/unpair`; die
  Sync-Antwort nennt die Fähigkeit `unpair`, an der die Web-App einen älteren
  Rechner erkennt (das Protokoll bleibt bei Version 2).
- **Linux: Hinweis bei Monitorwechsel mit anderer Skalierung**: Wechselst du
  zwischen Monitoren mit verschiedener Skalierung (etwa WQHD und 4K), blieb die
  App bisher zu groß oder zu klein, bis zum nächsten Start. Jetzt prüft sie alle
  fünf Sekunden `Xft.dpi` und zeigt bei Abweichung ein Banner „Skalierung passt
  nicht zum Monitor“ mit „Neu starten“. Einstellungen → App → „Skalierung bei
  Monitorwechsel automatisch anpassen“ (Standard: aus) lässt die App stattdessen
  selbst neu starten, sobald kein Dialog offen ist und nichts im Hintergrund
  läuft; ein verstecktes Fenster bleibt dabei versteckt. Windows (#493) und
  macOS folgen nicht.
- **Web-App: App-Sperre**: Optional (Einstellungen → Verbindung) verlangt die
  Web-App nach einer wählbaren Frist die Entsperrung mit der Bildschirmsperre des
  Handys. Ein Neuladen innerhalb der Frist fragt nicht erneut. Eine
  Komfort-Sperre für die Oberfläche: die gespeicherten Daten werden dadurch nicht
  verschlüsselt.
- **Web-App: Einrichtungs-Screen**: Statt eines Formulars zeigt die Web-App vor
  dem Koppeln die Schritte für das jeweilige Gerät (Chrome, Firefox, Safari, auf
  dem iPhone zuerst die Installation).
- **Web-App: Debug-Protokoll**: Einstellungen → Debug zeigt den technischen
  Zustand und ein lokales Protokoll der letzten Fehler und Abgleiche, bereinigt
  um Adressen, Namen und Zeiten aus Einträgen. Kopieren, als Datei teilen,
  löschen, Haltezeit einstellbar; es verlässt das Handy nie von selbst.
- **Web-App: überarbeitete Oberfläche**: Wochenansicht mit schließbarem
  Speicher-Hinweis und Einladung auf leeren Tagen, Tages-Editor mit Netto-Zeit,
  Feldfehlern und Schnellwahl und dem Wochentag im Titel, Einstellungen als
  Vollbild mit Zurück-Geste, Zustandskarte im Reiter Verbindung, kurze
  Übergänge, bessere Kontraste und kein hängendes Hover auf Touch-Geräten. Die
  Pause an Reservierungen (seit 1.27.0 am Rechner) gibt es jetzt auch in der
  Web-App; „Noch ausstehend“ rechnet netto.

### Behoben
- **Autostart unter Linux**: Der Eintrag lag fest unter `~/.config/autostart`.
  Die Desktop-Umgebung liest aber `$XDG_CONFIG_HOME/autostart`; bei abweichendem
  Wert startete die App nie. Der Eintrag liegt jetzt dort (nur absolute Werte,
  sonst `~/.config`), Einstellungen → App zeigt seinen Pfad.
- **Über Relay koppeln**: Der Koppel-Dialog schließt nur noch die eigene
  Sitzung und bleibt bei Ablehnung oder Fehler bedienbar; der Zustand
  „verdrängt“ nennt Ursache und Ausweg.
- **Push über den Relay**: Die Nachricht wird nicht mehr auf 4096 Byte
  aufgefüllt (Mozilla antwortete mit 413); die Testbenachrichtigung nennt bei
  einem Fehler die Ursache. Firefox auf Android ist damit geprüft.
- **Web-App, Neuladen mit App-Sperre**: Wischen zum Aktualisieren verlangte jedes
  Mal die Entsperrung; innerhalb der Frist nicht mehr.

### Bekannte Grenzen
- Trennen im WLAN: Ist der Rechner dabei nicht erreichbar, erfährt er nichts
  davon; das Gerät bleibt in der Liste, bis du es dort widerrufst oder entfernst.
  Die Rückfrage sagt das vorher. Näheres unter
  [Handy trennen](docs/known-limitations.md#handy-trennen-499-bekannte-grenzen).
- Der Toast beim Trennen braucht den Infobereich (Windows, Linux mit
  StatusNotifier); unter macOS ist er bis zum Opt-in `ZEIT_MACOS_TRAY=1` aus,
  dort bleiben Dialog bei sichtbarem Fenster und die Geräteliste.
- Firefox zeigt in der Push-Benachrichtigung kein Logo.

## 1.27.0 — 2026-11-05

Reservierungen tragen jetzt eine Pause. Sie steht im Tages-Dialog, im Tooltip,
im Handy-Abgleich und in der lokalen API; der Google-Kalender-Termin bleibt
dabei brutto.

### Hinzugefügt
- **Pause an Reservierungen**: Jeder Reservierungs-Slot hat eine optionale Pause
  (ganze Minuten, Standard 0, kürzer als die Zeitspanne). Der Tages-Dialog zeigt
  im Reservierungs-Block eine Pausenspalte, der Kalender-Tooltip nennt die Pause
  ab 1 Minute. Neue Zeilen bekommen die Standardpause der Kategorie bzw. die
  allgemeine; der Vorschlag für eine Ist-Zeit aus einer Reservierung übernimmt
  deren Pause.
- **Google-Kalender-Termin bleibt brutto**: Der Termin deckt weiter Start bis
  Ende ab, die Pause wird nicht abgezogen. Die Beschreibung nennt sie
  („Zeitspanne brutto, Pause N min nicht abgezogen“), die Pause selbst liegt in
  einer privaten Eigenschaft des Termins. Gewinnt beim Abgleich der Termin, gilt
  seine Pause; fehlt die Eigenschaft (bestehende Termine) oder ist sie nicht kleiner
  als die Zeitspanne (Termin in Google gekürzt), ist sie 0. Beim ersten
  Abgleich nach dem Update wird kein Termin umgeschrieben.
- **Handy-Abgleich und lokale API**: Beide nehmen `pause` je Reservierungs-Slot
  an und liefern sie immer mit. Die Sync-Antwort trägt die neue Fähigkeit
  `reservation_pause`, an der ein Handy erkennt, dass der Desktop Pausen kennt
  (das Protokoll bleibt bei Version 2). Fehlt `pause` an einem Slot, erbt er die
  bisherige Pause nur, wenn am selben Platz ein Slot mit gleichem Start und Ende
  steht, sonst 0; in der lokalen API ist eine ungültige Pause `422 invalid_pause`
  (im Handy-Abgleich `422 invalid_entry`).

### Bekannte Grenzen
- Eine ältere Handy-Version kennt die Pause nicht: ändert sie Start oder Ende
  einer Reservierung, wird deren Pause auf 0 gesetzt. Bleibt die Zeit gleich,
  bleibt die Pause erhalten. Ebenso verliert die Pause der Slots, die nachrücken,
  wenn eine ältere Handy-Version einen Slot löscht, einfügt oder umsortiert (geerbt
  wird nur am selben Platz bei gleichem Start und Ende).
- Teilen überträgt keine Pause, ein Import setzt die Pause des importierten
  Tages auf 0.
- Ein älterer Desktop gibt die Pause beim Umschreiben von Kalenderterminen nicht
  weiter; wer zwei Desktops in unterschiedlichen Versionen nutzt, sollte beide
  aktualisieren.

## 1.26.0 — 2026-11-05

Die Handy-Web-App läuft jetzt auch auf dem iPhone und iPad: Dort gleicht sie
über einen Relay im Internet mit der App ab, Ende-zu-Ende verschlüsselt, weil
Safari den Zugriff auf eine Adresse im WLAN sperrt. Dazu kommen
Datenschutzhinweise in der App und in der Web-App, Standardzeiten wahlweise
allgemein oder je Wochentag, ein neu gestalteter Konfliktdialog und ein
aufgeräumteres Protokoll.

### Hinzugefügt
- **Handy-Abgleich über einen Relay (iPhone und iPad)**: Die Web-App gleicht
  Ist-Zeiten, Reservierungen und Kategorien über einen Relay im Internet mit der
  App ab. Der Relay reicht nur verschlüsselte Nachrichten weiter (AES-256-GCM,
  Ende-zu-Ende) und sieht keine Inhalte; die App muss dafür laufen. Auf iPhone
  und iPad ist das der einzige Weg, im WLAN bleibt der bisherige Abgleich
  unverändert. Geprüft mit Safari auf iPhone und iPad, als Web-App installiert,
  auch über Mobilfunk, einschließlich Benachrichtigungen auf dem iPhone. Nicht
  geprüft: Ruhezustand des Rechners, Android und Firefox über den Relay.
- **Einstellungen → Mobil: „Über Relay koppeln“**: Der Dialog zeigt einen
  QR-Code, den die installierte Web-App scannt (die Kamera-App geht oft, aber
  nicht immer). Die Geräteliste zeigt bei Geräten am Relay den
  Verbindungszustand. „Widerrufen“ löscht auch die Box am Relay; ohne Netz
  verfällt sie nach 90 Tagen ohne Nutzung.
- **Datenschutzhinweise**: Einstellungen → App → „Datenschutzhinweise“ zeigt,
  welche Daten der Relay verarbeitet und welche nicht. Die Web-App hat dazu eine
  eigene Seite, verlinkt im Koppel-Bildschirm und unter Einstellungen →
  Verbindung. Kontakt läuft über GitHub.
- **Standardzeiten allgemein oder je Wochentag**: Unter Einstellungen →
  Arbeitszeit lässt sich wie bei den Kategorien zwischen „Allgemein“ (ein
  Start–Ende-Paar für alle Tage) und „Tageweise“ wählen. Bestehende
  Wochenpläne bleiben sichtbar; wer von Tageweise auf Allgemein speichert,
  obwohl Tage abweichen, wird vorher gefragt.
- **Einstellungen → App: „Log-Ordner öffnen“**: Der Knopf öffnet den Ordner mit
  `zeiterfassung.log`, etwa für die Fehlersuche in einem Issue.
- **Einstellungen → API: Routenübersicht**: Der Tab erklärt unter „So sprichst
  du sie an“ die Anmeldung per Token und listet die Routen.

### Geändert
- **Konfliktdialog**: Beide Stände stehen als zwei Karten nebeneinander:
  „Dieses Gerät“ links, das andere Gerät rechts mit seinem Namen. Unterschiede
  sind gelb markiert, der jüngere Stand trägt „● neuer“. Die Liste ist in Zeiten
  und Einstellungen gruppiert, Tage mit Wochentag, Einstellungen im Klartext;
  nach dem Auflösen springt die Auswahl zum nächsten Konflikt.
- **Handy-Web-App: Zeiten in 5-Minuten-Schritten**: Start, Ende und Pause rasten
  wie am Desktop auf 5 Minuten. Bereits gespeicherte Werte bleiben, bis das Feld
  geändert wird.
- **Handy-Web-App: Reservierung gilt heute als erledigt**, sobald eine Ist-Zeit
  derselben Kategorie existiert, auch zu anderer Uhrzeit. Wer eine Reservierung
  nur verschiebt, sieht sie nicht mehr als „geplant“ und „noch ausstehend“.
- **Einstellungen**: Dropdowns haben mehr Innenabstand und einen größeren
  Pfeil-Knopf, der Kategorien-Dialog und die Zeilen im Tages-Dialog mehr Luft.
  Der Knopf im API-Tab heißt „Neu erzeugen“.
- **Protokoll**: Fremd-Rauschen und Debug-Reste fehlen, erwartete
  Anmeldefehler im Sync stehen als eine Zeile statt als Traceback. Neu sind
  Erfolg und Dauer von Sync, Kalender-Abgleich, Versand, Teilen, PDF-Export,
  Handy-Abgleich, Update-Check und Update-Download. Die Startzeilen nennen
  Version, Kanal, Plattform, Python und Tk sowie die eingeschalteten
  Funktionen, ohne Namen, Pfade oder Adressen; jede Zeile trägt den
  Thread-Namen.

### Behoben
- **Einstellungen**: Das Formular sprang beim Fokussieren eines Felds ohne
  Übergang nach oben, und die Liste eines Dropdowns löste sich teils vom Feld.
- **Handy-Web-App, Gerätename beim Koppeln**: Vorgeschlagen wurde auf jedem
  Gerät „Android-Handy“. Jetzt erkennt sie iPhone, iPad und das Android-Modell;
  ohne Treffer steht „Handy“ im Feld.
- **Handy-Web-App, Seite hinter einem Dialog**: Bei offenen Einstellungen oder
  dem Zeiteditor ließ sich die Seite dahinter weiter scrollen.
- **Handy-Web-App, schmale Bildschirme**: Im Tages-Editor quetschte der
  ×-Knopf ab zwei Slots die Zeitfelder, in Einstellungen → Verbindung brachen
  Werte Zeichen für Zeichen um, und lange Adressen liefen aus der Karte.
  „Abbrechen“ und „Speichern“ bleiben jetzt auch im Querformat sichtbar.

## 1.25.2 — 2026-10-30

Ein Wartungs-Release: Die Handy-Kopplung ist gegen gleichzeitige Zugriffe
abgesichert, die Handy-Web-App bekommt Wischgeste, ein größeres Lesefenster und
klarere Fehlermeldungen, und der Uninstaller räumt Sicherungskopien der
Zugangsdaten ab.

### Hinzugefügt
- **Handy-Web-App: Woche per Wischgeste wechseln**: In der Wochenansicht blättert
  ein Wisch nach links oder rechts zur nächsten bzw. vorigen Woche.
- **Handy-Web-App: Ist-Zeiten bis 14 Tage nach heute**: Das Handy sieht und
  behält Ist-Zeiten auch für die nächsten 14 Tage, nicht nur bis heute.
- **Handy-Web-App: Netzfehler nennen die Ursache**: Erreicht das Handy den
  Rechner nicht, nennt die Meldung die wahrscheinliche Ursache und wie man sie
  prüft.
- **Handy-Web-App: Service Worker reparieren**: Meldet Chrome bei der
  Update-Suche „ServiceWorker cannot be started“, richtet der Knopf „Reparieren“
  im Reiter „Updates“ nur den Service Worker neu ein. Einträge und Kopplung
  bleiben unberührt.

### Geändert
- **Handy-Web-App: Arbeitszeit außerhalb des Lesefensters gesperrt**: Ein Tag,
  den das Handy vom Rechner nicht kennt, sah leer aus, obwohl dort Einträge
  liegen konnten, und Speichern ersetzte sie ohne Konflikt. Jetzt ist die
  Arbeitszeit dort gesperrt; die Web-App bietet „Ältere Zeiten laden“ an oder
  nennt den Grund.

### Behoben
- **Handy-Kopplung bei gleichzeitigen Zugriffen**: Das Aufräumen von Schlüsseln
  und „Alle widerrufen“ lief nicht abgesichert neben dem Koppeln eines Geräts; ein
  Handy, das in diesem Fenster koppelte, verlor seinen frischen Schlüssel und
  musste neu koppeln. Beides läuft jetzt unter der Gerätesperre.
- **Koppel-Dialog**: Scheitert das Speichern des Geräts, sagt der Dialog es, statt
  ein Handy als gekoppelt zu zeigen, das die App nicht kennt.
- **Handy-Web-App, Abgleich über mehrere Tabs**: Ein zweiter Tab sendete
  denselben Zähler („neu koppeln“) und schrieb Zähler und Token des anderen
  zurück. Der Abgleich läuft jetzt unter einer Sperre und liest den Stand frisch.
- **Handy-Web-App, Fehlerdiagnose**: Bei abgefangenen Fehlern erscheint die
  Ursache und steht im Log; Chromes Update-Fehler wird nicht mehr vor dem Grund
  abgeschnitten.
- **Einstellungen**: Das Mausrad schaltet den Wert einer Combobox, sobald sie
  den Fokus hat; vorher scrollte es stets das Formular. Ohne Fokus scrollt weiter
  das Formular.
- **Deinstallation**: Der Uninstaller entfernt auch die `.corrupt-*`-Kopien der
  Zugangsdaten.

## 1.25.1 — 2026-10-29

Ein Wartungs-Release: Der PDF-Bericht bricht an Seitengrenzen nicht mehr mitten
in Tabellen um, und die Handy-Web-App schlägt die Ist-Zeit aus einer
Reservierung vor, wie es die App am Rechner tut.

### Behoben
- **PDF-Bericht: Summentabellen bleiben zusammen**: Die „Summe je Kategorie“ und
  der Urlaubs-Block konnten am Seitenende zerrissen werden, die Kopfzeile stand
  dann auf der einen, die Zeilen auf der nächsten Seite. Eine solche Tabelle
  beginnt jetzt als Ganzes auf der nächsten Seite, wenn sie nicht mehr passt.
  Die Mail ist unverändert.
- **PDF-Bericht: Wochen bleiben zusammen**: Die Kopfzeile „KW …“, die Tage, die
  „Summe KW“ und die Gesamtzeile konnten an Seitengrenzen von ihren Tagen
  getrennt werden. Jede Kalenderwoche steht jetzt zusammen auf einer Seite, die
  Gesamtzeile in der letzten Woche.
- **Handy-Web-App: Ist-Zeit aus der Reservierung vorschlagen**: Hat ein Tag eine
  Reservierung, aber noch keine Ist-Zeit, ist der Reiter „Arbeitszeit“ daraus
  vorbelegt: Start und Ende vom ersten Slot, die Kategorie bei genau einem Slot.
  Vorher war er leer und ohne Kategorie. Außerdem zeigt die Kategorie wie am
  Rechner ein `*` (`Projekt*`), wenn die Zeiten von den Standardzeiten der
  Kategorie abweichen. Das Sternchen ist nur Anzeige, gespeichert wird der
  Name ohne.

## 1.25.0 — 2026-10-26

Zwei neue Schnittstellen, beide standardmäßig aus: eine lokale HTTP-API für
Skripte und eine Handy-Erfassung per Web-App, die im WLAN mit der App abgleicht
und auf Wunsch Erinnerungen als Push aufs Handy schickt. Reservierungen gehen
jetzt auch ohne Google-Kalender, und beschädigte Zeitdaten bringen die App nicht
mehr zum Absturz. Dazu kommen Korrekturen an „Zeiterfassung entfernen“, am
Einstellungen-Dialog und für Linux ohne AppImage.

### Hinzugefügt
- **Handy-Erfassung per Web-App**: Zeiten unterwegs auf dem Handy nachtragen,
  auch ohne Verbindung, und im selben WLAN mit der App abgleichen. Die Web-App
  läuft im Browser (`https://xveyn.github.io/Zeiterfassung/`, groß geschrieben),
  gekoppelt wird per QR-Code (Einstellungen → Mobil). Abgeglichen werden
  Ist-Zeiten, Reservierungen und die Kategorien samt Standardzeiten, jeweils in
  beide Richtungen; das Handy sieht standardmäßig die letzten 90 Tage und lädt
  ältere bis zu einer Obergrenze nach, die du am Rechner einstellst (höchstens
  365 Tage). Die Wochenansicht zeigt unter „Woche gesamt“ die noch ausstehende
  reservierte Zeit. Die Verbindung ist Ende-zu-Ende verschlüsselt; Geräte sind
  einzeln widerrufbar. **Chrome auf Android ist der unterstützte Weg**: Safari
  und Firefox öffnen die Seite und scannen den Code (auch ohne Barcode-Leser des
  Browsers), erreichen den Rechner danach aber nicht, iOS ist für die Web-App
  noch nicht vollständig funktionsfähig. Das Feature ist standardmäßig aus.
- **Erinnerungen als Push aufs Handy**: Reservierungs- und Sende-Erinnerungen
  kommen auf Wunsch als Benachrichtigung aufs Handy, auch wenn der Rechner aus
  ist (Einstellungen → Erinnerungen → „Handy“). Dafür läuft ein kleiner
  Weiterleitungsdienst im Internet, ein Cloudflare Worker (`relay/`); er kennt
  nur Zeitpunkte und einen Text, den nur das Handy entschlüsselt, keine
  Arbeitszeiten. Nur Chrome auf Android. Eine Testbenachrichtigung (Einstellungen
  → Mobil am Rechner oder in der Web-App) prüft den Weg.
- **Sende-Erinnerung im Kalender sichtbar**: Hängt an einer Reservierung die
  Erinnerung ans Verschicken, trägt die Tageszelle neben dem violetten einen
  bernsteinfarbenen Punkt; der Tooltip nennt Minuten und Uhrzeit.
- **Reservierungen ohne Google-Kalender**: „Reservierungen verwenden“ (Einstellungen
  → Arbeitszeit) schaltet die zukünftigen Soll-Zeiten ein, auch ohne Google.
  Ohne den Schalter sind sie in der App, der API und am Handy unsichtbar.
- **Lokale HTTP-API** (Einstellungen → API): Ein Server nur auf `127.0.0.1`, über
  den Skripte oder Taskplaner Zeiten lesen und eintragen, dazu Reservierungen,
  Urlaub und Auswertungen (Woche, Monat, Kategorien, Feiertage). Zugriff nur mit
  Token, nie aus dem Browser; standardmäßig aus. Beschreibung im README.
- **Hinweis nach Reparatur beschädigter Zeitdaten**: Repariert die App beim Start
  eine beschädigte Zeitdatei, sagt sie es einmal (Dialog, bei minimiertem Start
  ein Tray-Hinweis) und nennt, wo die Sicherungskopie liegt.

### Geändert
- **Tages-Dialog**: Neben „Speichern“ steht „Abbrechen“. Im Kategorien-Dialog
  heißt „Schließen“ jetzt „Abbrechen“, weil es ungespeicherte Änderungen
  verwirft.

### Behoben
- **Beschädigte oder fremde Zeitdaten**: Eine Zeitdatei, die kein JSON-Objekt war
  (Handbearbeitung, fremder Sync), verhinderte den Start; einzelne kaputte
  Einträge ließen Kalender, Berichte und Auswertungen abstürzen. Die App repariert
  beim Laden und legt vorher eine Sicherung ab (`zeiterfassung.json.corrupt-…`,
  die letzten fünf bleiben). Eine Datei aus dem Windows-Editor mit BOM gilt nicht
  mehr als beschädigt, eine kaputte Uhrzeit erscheint als `?-12:00`.
- **Zeiterfassung entfernen**: Unter macOS App Translocation nennt der Hinweis
  keinen unbrauchbaren Pfad mehr; ein vorgemerktes Update bleibt nicht in den
  Einstellungen zurück; der Bestätigungsdialog ist kurz gesperrt wie die
  Lösch-Rückfragen; ein zweiter Aufruf meldet keinen Sync mehr, den es nicht gibt.
- **App-Start**: Hintergrundaufgaben, die vor dem Fenster fertig wurden, gingen
  mit einem `RuntimeError` verloren, etwa der Umzug von Zugangsdaten in den
  Schlüsselbund.
- **Hauptfenster**: Es war rund 60 px zu breit. Die Kopfzeile zentriert sich jetzt
  im freien Platz zwischen den Knopfgruppen; der Titel versetzt sich leicht,
  sobald die Sync-Gruppe erscheint.
- **Einstellungen**: Der Dialog behält seine Breite, wenn sich ein Reiter nach dem
  Öffnen ändert; eine lange Absender-Adresse im Google-Reiter bricht um; das
  Mausrad scrollt das Formular nicht mehr unter einer offenen Auswahlliste.
- **„Update installieren“**: Der Fehlerdialog stürzte beim Anzeigen ab, sodass
  Grund und Browser-Download verloren gingen.
- **Linux ohne AppImage**: Menüeintrag, Hinweis beim Entfernen und Autostart-Pfad
  funktionieren auch mit einer gewöhnlichen Binärdatei.

### Intern
- **Dev-Builds prüfen nie auf Updates**: Ein Start aus dem Quellcode oder ein Build
  aus `build.yml` trägt die Version des letzten Releases, aber neueren Code, und
  bot sonst ein Pre-Release derselben Version als „Update“ an.
- **Zugangsdaten**: Alle Secret-Dateien laufen über einen Schreibpfad, der die
  Datei härtet, bevor das Geheimnis hineinkommt (unter Windows vorher geerbte
  Rechte). Die JSON-Stores schreiben unter Windows LF statt CRLF.
- **Relay**: Wird nach einem Merge auf `master` automatisch ausgerollt
  (`relay-deploy.yml`, Environment `relay-production`).
- **Web-App**: Build-Kennung `N/X.Y.Z (sha)` (Commits unter `pwa/` seit dem letzten
  Release, dessen Version, Commit); Veröffentlichung über GitHub Pages; der
  Dev-Server stempelt die Kennung selbst.
- **Abhängigkeiten und CI**: Pillow 13.0.0, Node 22 im PWA-Job.
- **Doku**: README, `SECURITY.md`, `CONTRIBUTING.md`, `docs/known-limitations.md`
  und die `CLAUDE.md`-Dateien zu Handy-Erfassung, Relay und API; neue Screenshots
  von Desktop und Web-App.

## 1.24.0 — 2026-10-06

Die App folgt jetzt der Anzeigeskalierung des Systems — unter Windows scharf,
unter Linux nicht mehr winzig —, unter macOS und Linux lässt sie sich aus den
Einstellungen heraus vollständig entfernen, und neue Kategorien lassen sich
direkt im Tages-Dialog anlegen. Dazu kommen Korrekturen bei Rundung, Tooltips
und dem Schlüsselbund.

### Hinzugefügt
- **Windows: Anzeigeskalierung ohne Unschärfe**: Die App übernimmt die
  Skalierung von Windows (125 %, 150 % …) und zeichnet ihre Schrift in der
  echten Auflösung, statt das Fenster als Bild zu strecken. Der Regler
  „UI-Skalierung" gilt jetzt *obendrauf*: 100 % heißt „wie Windows". Wer
  vorher einen eigenen Wert eingestellt hat, sieht die App gleich groß wie
  zuvor, nur schärfer. Bei mehreren Bildschirmen mit unterschiedlicher
  Skalierung streckt Windows auf dem zweiten weiterhin; ein Wechsel der
  Windows-Skalierung wirkt erst nach einem Neustart der App.
- **Linux: Desktop-Skalierung wird übernommen**: Auf skalierten Desktops
  (X11/XWayland) erschien die App bisher winzig. Sie folgt jetzt der
  Einstellung des Desktops (`Xft.dpi`), ohne doppelt zu skalieren; wo der
  Desktop selbst streckt, bleibt alles wie bisher. Ein zuvor hochgedrehter
  „UI-Skalierung"-Wert wird beim ersten Start einmalig umgerechnet, damit die
  App nicht doppelt so groß wird.
- **Zeiterfassung entfernen (macOS und Linux)**: Einstellungen → App →
  „Zeiterfassung entfernen" räumt Schlüsselbund, Zugangsdaten, Autostart und
  Menüeintrag ab, auf Wunsch auch Zeiten, Einstellungen und Protokoll, und
  beendet die App. Die Programmdatei löschst du danach selbst — die App nennt
  den Pfad (unter Linux samt Terminal-Befehl) und lässt ihn kopieren. Bleibt
  der Datenordner wegen fremder Dateien stehen, steht das in der
  Zusammenfassung. Unter Windows übernimmt das wie bisher die Deinstallation.
  Eine Schritt-für-Schritt-Anleitung steht im README.
- **Neue Kategorie direkt im Tages-Dialog**: Das Kategorie-Dropdown hat als
  letzten Eintrag „＋ Neue Kategorie". Er öffnet den Kategorien-Dialog; die
  neu angelegte Kategorie ist danach in der Zeile ausgewählt. Das Mausrad
  überspringt den Eintrag, er lässt sich nur anklicken.

### Behoben
- **Wochenlimit und Pausenpflicht: Rundungsfehler**: Beide rechneten mit auf
  0,01 h gerundeten Werten und lösten bei exakt 6:00 h falsch aus — eine
  Wochensumme von genau 6 h über einem Limit von 6 h warnte, und exakt 6 h
  Arbeitszeit verlangten 30 Minuten Pause, obwohl § 4 ArbZG erst *über* 6 h
  greift. Gerechnet wird jetzt in Minuten.
- **Tooltips**: Beim schnellen Überfahren des Kalenders flackerten sie und
  zeigten unter Linux (KDE) weiße Rechtecke; sie erscheinen jetzt nach einer
  kurzen Verzögerung. Am Bildschirmrand werden sie nicht mehr abgeschnitten,
  und ein Feiertag mit Sync-Konflikt zeigt nur noch einen Tooltip statt zwei.
- **Schlüsselbund bei „Immer im Vordergrund"**: Der Passwort-Dialog des
  Systems (KWallet, GNOME Keyring) lag unter dem Hauptfenster und blieb
  unsichtbar, bis die Abfrage ablief. Das Fenster gibt den Vordergrund jetzt
  frei, solange der Schlüsselbund fragt.
- **Webhook-Zugangsdaten beim Start**: Der Umzug in den Schlüsselbund konnte
  mit dem Speichern oder Löschen eines Webhooks zusammenstoßen — ein gelöschter
  Webhook tauchte wieder auf, ein frisch eingegebenes Geheimnis wurde
  überschrieben.
- **Speichern von Webhook und SMTP-Konto**: Ein unerwarteter Fehler ließ den
  Speichern-Knopf dauerhaft gesperrt, ohne Meldung. Jetzt erscheint der Fehler.
- **Sync-Zeitüberschreitung**: Dauerte der Abgleich zu lange, erschien ein
  heller Fehlerdialog mit dem Text „Timeout". Jetzt gibt es eine verständliche
  Meldung im Dunkel-Design.
- **Einstellungen nach Skalierungswechsel**: Nach dem Speichern einer anderen
  Skalierung erschien „Unerwarteter Fehler: TclError", obwohl die App sauber
  neu startete.
- **Einstellungen sprangen auf**: Der Dialog wurde nach dem Öffnen plötzlich
  breiter, sobald die Prüfung der Google-Anmeldung antwortete.
- **Vergrößerte Darstellung**: Reservierungs-Markierung und Lösch-Knopf (✕) in
  den Kalenderzellen wuchsen nicht mit.
- **Urlaub: Kalender-Aufräumen**: Scheiterte das Entfernen der Urlaubstermine
  im Google Kalender, während der Dialog schon zu war, erfuhr man nichts davon.
- **Auto-Update**: Ein vorgemerktes Update gehörte womöglich zu einer älteren
  Version als der, die der Hinweis nannte; beim Beenden wurde dann die ältere
  installiert.

### Intern
- **Logs im Terminal**: Wer die App aus dem Quellcode startet
  (`python -m src.main`), sieht die Log-Zeilen jetzt auch im Terminal;
  `ZEITERFASSUNG_LOG_LEVEL=DEBUG` macht sie ausführlicher.
- **Installer und Test-Builds**: Das Setup zeigt Kanal und Commit des Builds
  (z. B. `1.24.0-pre.2`) im Assistenten und unter „Apps & Features".
- **Coverage**: Für die Tk-freien Module gilt in der CI jetzt eine
  Untergrenze.
- **Plattform-Labels** für Pull Requests (macOS, Linux, KDE, GNOME, Windows)
  und ein Abschnitt zu KI-generiertem Code in `CONTRIBUTING.md`.

## 1.23.3 — 2026-09-23

Ein Wartungs-Release rund um die Einstellungen: der Dialog ist neu
geordnet und speichert tabweise, und bei vergrößerter Darstellung wachsen
Dialoge jetzt auch in die Breite. Dazu kommen einige Korrekturen unter Linux.

### Geändert
- **Einstellungen neu geordnet**: sechs statt sieben Tabs — Arbeitszeit,
  Erinnerungen, Versand, Google, App, Updates —, jeder nach demselben Aufbau
  mit Abschnitten. Optionen, die von einem Schalter abhängen, sind
  eingerückt und grau, solange der Schalter aus ist. Wird der Inhalt zu
  lang, scrollt er, statt dass der Dialog über den Bildschirm hinauswächst.
  Der Gmail-Empfänger steht jetzt unter „Gmail“, denn für SMTP-Konten und
  Webhooks galt er nie. „Sync-Daten kompaktieren“ steht abgesetzt unter
  „Erweitert“, weil es Einträge endgültig entfernt.
- **Speichern je Tab**: „Speichern“ übernimmt nur den gerade offenen Tab,
  und der Dialog bleibt offen. Ohne Änderungen ist der Knopf grau. Wer einen
  geänderten Tab verlässt oder den Dialog schließt, wird gefragt:
  Speichern, Verwerfen oder Zurück. „Abbrechen“ heißt jetzt „Schließen“.
- **„Nur Werktage“ wirkt sofort**: Die Zeilen für Samstag und Sonntag
  verschwinden gleich, nicht erst beim nächsten Öffnen.
- **Teilen**: Der Tooltip sagt jetzt, wofür der Knopf da ist — eine Datei
  zum Import in eine andere Zeiterfassung, egal ob auf dem eigenen zweiten
  Gerät oder bei einer anderen Person.

### Behoben
- **Vergrößerte Darstellung: Dialoge wurden nur höher, nicht breiter.**
  Meldungen brachen bei 200 % in doppelt so viele Zeilen um, statt breiter
  zu werden, und die Abstände in den Knöpfen blieben klein. Jetzt wächst
  beides mit.
- **„Daten importieren“ verwarf ungespeicherte Einstellungen**: Der Dialog
  schloss sich dabei und nahm Änderungen ohne Rückfrage mit. Jetzt bleibt er
  offen.
- **Google-Fehler als Traceback**: Fehlte `credentials.json` oder das Netz,
  zeigten Sync, Kalender und Anmeldung einen technischen Fehlerbericht. Jetzt
  steht dort, was fehlt — mit „Datenordner öffnen“ bei fehlenden
  Zugangsdaten.
- **Senden ohne Ziel**: Die Meldung nennt jetzt auch den Webhook als
  mögliches Ziel.
- **Teilen: falscher Weg in der Mail**: Die Mail zum Teilen verwies auf
  „Einstellungen → Daten importieren“. Der Knopf liegt seit dem Neuschnitt
  unter „Einstellungen → App → Daten importieren“.
- **Linux: Wochentage sprangen beim Blättern**: Die Kopfzeile Mo–So zuckte
  in der Monatsansicht bei jedem Monatswechsel kurz zur Seite.
- **Linux: Start ohne grafische Sitzung** (etwa per SSH) brach mit einer
  nichtssagenden Meldung ab. Jetzt steht im Terminal, dass ein Display fehlt.
- **Sync: gleichzeitige Änderung auf zwei Geräten**: Änderten zwei Geräte
  denselben Tag in derselben Sekunde, behielt jedes vorläufig einen anderen
  Wert. Jetzt ist das Ergebnis auf beiden gleich; der Konflikt wird wie
  bisher gemeldet.

### Intern
- **Gebaut mit Python 3.12** statt 3.10, das im Oktober 2026 ausläuft.
- **Neue Screenshots** im README, aufgenommen mit Demo-Daten
  (`scripts/demo_data.py`).

## 1.23.2 — 2026-09-18

Ein Wartungs-Release: Zugangsdaten liegen nicht mehr im Klartext im
Datenordner, das Infobereich-Icon ist nach dem Test auf KDE Plasma unter Linux
freigeschaltet, und eine Reihe von Fehlern ist behoben — die meisten davon
unter Linux gefunden.

### Geändert
- **Zugangsdaten im Schlüsselbund des Betriebssystems**: Die Google-Anmeldung
  und die Zugangsdaten von Webhooks liegen jetzt in der
  Anmeldeinformationsverwaltung (Windows), im Schlüsselbund (macOS) bzw. im
  Secret Service (Linux: KWallet, GNOME Keyring) — nicht mehr im Klartext in
  `token.json` und `webhooks.json`. Bestehende Zugangsdaten zieht die App beim
  ersten Start nach dem Update selbst um und sagt einmal Bescheid. Ohne
  Schlüsselbund bleibt alles wie bisher.

  Zwei Dinge, die man wissen sollte: Wer danach **auf eine ältere Version
  zurückgeht**, muss Google einmal neu verbinden und Webhook-Zugangsdaten neu
  eingeben — die alte Version findet sie im Schlüsselbund nicht. Und **macOS**
  fragt nach App-Updates womöglich erneut, ob die App auf den Schlüsselbund
  zugreifen darf.
- **Infobereich-Icon unter Linux**: Das Tray-Icon (Minimieren in den
  Infobereich, Menü, Erinnerungen als Benachrichtigung) ist unter Linux nicht
  mehr hinter einer Test-Einstellung versteckt. Es schaltet sich ein, sobald
  der Desktop einen Infobereich für App-Icons hat — KDE Plasma und XFCE von
  Haus aus, GNOME mit der Erweiterung „AppIndicator and KStatusNotifierItem
  Support". Fehlt er, sagt die App beim Einschalten, woran es liegt.
- **Deinstallation (Windows)**: Sie entfernt jetzt auch die Einträge im
  Schlüsselbund und die SMTP-Konten (`smtp.json`), und „Daten löschen" nimmt
  die Urlaubszeiträume mit.

### Behoben
- **Jeder Start öffnete die Google-Anmeldung im Browser**: War die
  Google-Anmeldung abgelaufen, riss der Kalender-Abgleich beim Start jedes Mal
  ein Freigabe-Fenster auf. Ein Freigabe-Fenster erscheint jetzt nur noch als
  Folge eines Klicks.
- **Update wurde doppelt geladen**: Ein Klick auf den Update-Hinweis, während
  die App das Update beim Start schon still herunterlud, startete denselben
  Download ein zweites Mal.
- **Stundenlohn-Hinweis überlappte das Eingabefeld** bei vergrößerter
  Darstellung (Einstellungen → Arbeitszeit).
- **Linux: Neustart nach geänderter Skalierung stürzte ab** — die App kam
  nach dem Ändern der Skalierung nicht wieder hoch.
- **Linux: weißer Rand um Häkchen-Felder** in allen Dialogen.

## 1.23.1 — 2026-09-12

Ein Wartungs-Release: lauter Stellen, an denen die App entweder etwas
Falsches behauptet oder unaufgefordert etwas getan hat.

### Hinzugefügt
- **Zeile „Anmeldung" im Google-Tab**: Die Einstellungen sagen jetzt, ob die
  Google-Anmeldung überhaupt noch trägt — „gültig", „nicht angemeldet",
  „abgelaufen" oder „nicht prüfbar (offline)". Sie ergänzt die Zeile
  „Berechtigungen" darüber, ersetzt sie nicht: die sagt, *welche* Freigaben
  erteilt sind, diese, *ob* die Anmeldung noch funktioniert. Genau diese
  Unterscheidung fehlte — Freigaben vollständig, Anmeldung tot. Geprüft wird
  beim Öffnen, ohne Browser; lässt sich die Anmeldung still erneuern, tut die
  App das dabei und meldet „gültig".

### Behoben
- **Der Haken neben dem Sync-Datum behauptete zu viel**: Im Kopf des Fensters
  stand ein ✓ vor dem Datum der letzten Synchronisation — auch wenn diese
  „noch nie" stattfand oder Wochen zurücklag. Gerade im wichtigen Fall war
  das falsch: Ist die Google-Anmeldung abgelaufen, scheitert der Abgleich
  beim Start stillschweigend, das Datum bleibt stehen, und der Haken
  versicherte weiter, alles sei aktuell. Jetzt steht das ✓ nur noch für
  „heute abgeglichen"; alles andere bekommt ein ⚠ in Bernstein, und ein
  Tooltip sagt, was los ist. Bleibt die App über Mitternacht offen, wechselt
  die Anzeige von selbst.
- **Die Einstellungen rissen ungefragt den Browser auf**: War die
  Google-Anmeldung abgelaufen und der Kalender-Abgleich aktiv, öffnete allein
  das Öffnen der Einstellungen ein Google-Freigabefenster im Browser. Jetzt
  fragt die App dort nicht mehr nach — sie vermerkt in der Kalender-Zeile,
  dass eine Anmeldung nötig ist. Ein Freigabe-Fenster erscheint nur noch als
  Folge eines Klicks.
- **Google-Fehlermeldungen waren roher Maschinentext**: Beim Start konnte ein
  Dialog erscheinen, in dem dreimal „invalid_grant" stand und aus dem nicht
  hervorging, was zu tun ist (nämlich nichts — die App holt die Freigabe beim
  nächsten Senden selbst). Derselbe Text landete im Tray-Hinweis. Beide sagen
  jetzt in einem Satz, was passiert ist.
- **Titelleiste blitzte beim Öffnen von Dialogen hell auf** (Windows): Für
  einen Sekundenbruchteil erschien die helle Standard-Titelleiste, bevor sie
  dunkel wurde. Dialoge werden jetzt unsichtbar aufgebaut und erst gezeigt,
  wenn sie fertig eingefärbt sind. Beim Hauptfenster kann das Aufblitzen
  weiterhin auftreten.

### Intern
- **Release-Notizen kommen aus dem CHANGELOG**: Der Text eines Releases ist
  jetzt dieser Abschnitt statt einer generierten Liste von Pull-Requests. Die
  beschreibt die Arbeit, der CHANGELOG beschreibt die Änderung — und
  geschrieben wird er ohnehin.
- **README auf Nutzer zugeschnitten**, alles Entwicklerische nach
  `CONTRIBUTING.md`.
- **Veraltete Stellen in der Projektdokumentation nachgezogen**, dazu ein
  Test, der die exakten Werte darin gegen den Code hält.

## 1.23.0 — 2026-09-08

### Hinzugefügt
- **SMTP-Versand**: Berichte lassen sich jetzt zusätzlich zur Gmail-API über
  einen eigenen Mail-Server verschicken (Einstellungen → „SMTP“). Mehrere
  Konten mit je eigenem Empfänger sind möglich, jedes einzeln aktivierbar und
  im Sende-Dialog einzeln anwählbar; ein „Verbindung testen“-Button prüft
  Server und Zugangsdaten direkt im Dialog, ohne eine Mail zu verschicken.
  Passwörter liegen im Schlüsselbund des Betriebssystems; steht keiner zur
  Verfügung, fällt die App auf eine lokal gehärtet geschriebene Datei zurück
  und sagt das beim Speichern. Auch der Teilen-Dialog kann wahlweise über ein
  SMTP-Konto statt über Gmail versenden — der im Konto hinterlegte Empfänger
  ist dort vorbelegt und überschreibbar. Gmail muss dadurch nicht mehr
  zwingend eingerichtet sein: wer ausschließlich SMTP nutzt, kommt ohne
  `credentials.json` aus. Nicht möglich sind Microsoft-Konten (Outlook.com,
  Microsoft 365) — Microsoft hat SMTP mit Passwort abgeschaltet; für Gmail
  wird ein App-Passwort gebraucht. SMTP-Konten gelten nur auf diesem Gerät
  und reisen **nicht** über den Drive-Sync mit.
- **Update aus der App** (Windows und Linux): Der Download-Knopf — im
  Updates-Tab, im Banner und im Tray-Toast — installiert das Update jetzt
  selbst, statt nur den Browser zu öffnen. Die App lädt das passende
  Release-Asset, prüft es gegen die `SHA256SUMS`-Datei des Releases und
  installiert es: unter Windows über den stillen Installer, unter Linux durch
  Ersetzen der laufenden AppImage (mit Rollback, falls etwas schiefgeht).
  Danach startet sie neu. Optional erledigt sie das von selbst: ist „Updates
  automatisch installieren“ eingeschaltet, lädt sie ein geprüftes Update im
  Hintergrund und wendet es erst beim nächsten Beenden an — nie mitten in der
  Arbeit, und ohne die App danach unaufgefordert wieder zu öffnen. Unter
  macOS bleibt es beim Download im Browser. Die Prüfsumme schützt gegen
  abgebrochene und verfälschte Übertragung, **nicht** gegen ein
  kompromittiertes Release: die Updates sind an keiner Stelle signiert, der
  Vertrauensanker bleibt die verschlüsselte Verbindung zu GitHub — derselbe
  wie beim Download im Browser.
- **Stundenzeile an Urlaubstagen abschaltbar**: Neuer Schalter „Stunden an
  Urlaubstagen im Kalender anzeigen“ im Dialog „Urlaub verwalten“.
  Abgeschaltet bleibt der Zeitraum als durchgehender Block mit „Urlaub“
  stehen, die Stunden stehen weiterhin im Tooltip. Gerätelokal wie die
  übrigen Urlaubs-Einstellungen.

### Geändert
- **Sendeziele nach Kanal gruppiert**: Der Sende-Dialog listete Gmail,
  SMTP-Konten und Webhooks flach untereinander — ein SMTP-Konto namens „Büro“
  war dort von einem Webhook gleichen Namens nicht zu unterscheiden. Die
  Ziele stehen jetzt unter den Überschriften „Gmail“, „SMTP“ und „Webhooks“.
- **Pre-Releases im Updates-Tab**: Ein Pre-Release hat keinen kuratierten
  Changelog-Eintrag. Statt eines „Changelog:“-Kastens mit dem rohen
  GitHub-Text — samt Autorenangaben und URLs, die im schmalen Feld nur
  umbrachen — stehen dort jetzt unter „Enthaltene Änderungen:“ die reinen
  Titel der enthaltenen Änderungen.

### Behoben
- **Urlaub und Arbeitszeit am selben Tag wurden doppelt vergütet**: Liegt an
  einem Tag beides, zählten Urlaubs- und Ist-Stunden in „Zu vergüten gesamt“
  nebeneinander — der Kalendertag kam damit auf mehr Stunden, als er hat. Die
  App verhindert diese Kombination an den Eingabewegen, über einen Import
  oder einen Sync vom Zweitgerät konnte sie aber trotzdem entstehen (der
  Urlaub ist gerätelokal, der Absender kennt ihn nicht). An solchen Tagen
  wird der Urlaub jetzt um die erfasste Arbeitszeit gekürzt — und beide
  Stellen sagen es: eine Hinweiszeile im Sende- und Export-Dialog und eine
  Fußnote unter dem Urlaubs-Block im Bericht.
- **Falsches Update-Asset auf Intel-Macs und ARM-Linux**: Der Download-Knopf
  bot die Datei der jeweils anderen Architektur an (arm64-DMG auf einem
  Intel-Mac, x86_64-AppImage auf ARM-Linux) — beide laufen dort nicht.
  Passt keine Datei zur Architektur, führt der Knopf jetzt auf die
  Release-Seite.
- **KW-Header verdeckte den „Woche“-Umschalter**: In der Wochenansicht legte
  sich das zentrierte Kalenderwochen-Label über den Umschalter daneben,
  sobald es breit genug wurde.

### Intern
- **Konvention für Catch-all-Handler**: Jeder `except Exception`-Zweig
  loggt, meldet oder trägt eine Begründung im Handler selbst — durchgesetzt
  von einem Test, nicht vom Linter.
- **Harte Angaben in `CLAUDE.md` sind jetzt Assertions**: Exakte Werte, die
  auch im Code stehen (Required Checks, Mutex-Name, Matrix-Spanne,
  Tool-Pins), prüft ein Test gegen den Code, damit sie nicht lautlos
  auseinanderlaufen.
- **Dependabot für GitHub Actions**: Actions-Updates laufen automatisch,
  Python-Abhängigkeiten bleiben bewusst Handarbeit (jede Version muss
  Python 3.10 unterstützen).
- **Versionsmarker der README**: Noch nicht veröffentlichte Features tragen
  auf der Startseite den Platzhalter `--VERSION--` statt einer geratenen
  Versionsnummer; ein Workflow hält den Release-PR an, solange einer offen
  ist, und ein zweiter räumt überholte Marker später wieder weg.

## 1.22.0 — 2026-08-31

### Hinzugefügt
- **Urlaub**: Urlaubszeiträume lassen sich als Einheit eintragen
  (Einstellungen → Arbeitszeit → „Urlaub verwalten“) — mit Namen, Von/Bis und
  wahlweise Stunden pro Tag oder einer Gesamtstundenzahl, die auf die
  Arbeitstage verteilt wird. Einzelne Tage sind nachträglich anpassbar, etwa
  für einen halben Urlaubstag. Wochenenden und Feiertage des gewählten
  Bundeslands bekommen automatisch 0 Stunden, bleiben aber Teil des
  Zeitraums: im Kalender ist der Urlaub ein durchgehender türkiser Block, der
  auch über Feiertag und Wochenende hinweg zusammenhält. Urlaub und
  Arbeitszeit schließen sich am selben Tag aus — ein Urlaubstag nimmt keine
  Arbeitszeit an, und ein Urlaub lässt sich nicht über bereits erfasste Tage
  legen. Gelöscht wird immer die ganze Periode, per Rechtsklick im Kalender
  oder im Verwaltungs-Dialog. Der Urlaub bleibt auf diesem Gerät: er wird
  **nicht** über Google Drive synchronisiert.
- **Urlaub im Bericht**: Sende- und Export-Dialog haben ein Häkchen „Urlaub
  ausweisen“. Ist es gesetzt, bekommt der Bericht — E-Mail, PDF und
  Webhook-JSON — einen eigenen Urlaubs-Block je zusammenhängendem Zeitraum
  plus die Zeile **„Zu vergüten gesamt“**. „Gesamt“ bleibt unverändert die
  reine Arbeitszeit: es kommt eine Zahl dazu, es wird keine umgedeutet. Ohne
  das Häkchen sieht der Bericht aus wie bisher. Ein Monat, in dem nur Urlaub
  liegt, ergibt jetzt ebenfalls einen Bericht.
- **Urlaub im Google-Kalender**: Bei aktivem Kalender-Abgleich landen die
  Zeiträume zusätzlich als Ganztags-Termine im gewählten Kalender —
  abschaltbar im Dialog „Urlaub verwalten“. Wer den Schalter ausmacht, wird
  gefragt, ob die bereits eingetragenen Termine wieder entfernt werden
  sollen. Der Urlaub selbst funktioniert auch ganz ohne Google.
- **Lesbare Gerätenamen im Sync**: Der Konflikt-Dialog zeigt statt der
  gekürzten Geräte-ID einen Namen („Laptop Arbeit · 6800a51a…“). Er wird beim
  ersten Start aus dem Hostnamen vorbelegt, ist unter Einstellungen → Google
  änderbar und reist über die Sync-Datei zu den anderen Geräten. Das Feld
  darf leer bleiben — dann steht dort weiterhin nur die gekürzte ID.
- **Tooltips an allen Buttons des Hauptfensters**: Die vier Header-Icons
  (‹ › ⟳ ⚙) waren unbeschriftet; was sie tun, war nur durch Ausprobieren
  herauszufinden. Sie haben jetzt einen Hover-Tooltip, ebenso die drei
  Footer-Buttons — dort sagt er, was der Klick auslöst, statt den
  Button-Text zu wiederholen.
- **Zeitraum-Filter beim Teilen**: Der Teilen-Dialog exportierte bisher immer
  den kompletten Bestand; einen Zeitraum wählte erst der Empfänger beim
  Import. Jetzt lässt er sich schon beim Versand eingrenzen. Vorbelegt ist
  der gesamte Bestand, ein unveränderter Klick auf „Senden“ verschickt also
  dasselbe wie bisher.

### Behoben
- **Summen im Bericht**: Wochen-, Tages- und Kategoriesummen wurden über
  gerundete Dezimalstunden gebildet und konnten dadurch um einige Minuten von
  der Summe der angezeigten Einzelwerte abweichen. Gerechnet wird jetzt
  durchgehend in Minuten, gerundet erst bei der Anzeige.
- **Deinstallation unter Windows ließ Zugangsdaten zurück**: Der Uninstaller
  entfernte nur, was das Setup installiert hatte — `token.json` mit dem
  langlebigen OAuth-Token blieb liegen, ebenso `credentials.json`,
  `webhooks.json` und `instance-secret`. Wer die App entfernt, darf erwarten,
  dass dieser Zugriff endet; das tut er jetzt.
- **Linux: Menüeintrag und Autostart bei „%“ im Pfad**: In einer
  `.desktop`-Datei leitet `%` einen Feldcode ein. Lag die AppImage in einem
  Pfad mit `%`, zerfiel die Startzeile und die App startete nicht — ohne
  jede Fehlermeldung. Das Zeichen wird jetzt korrekt verdoppelt.
- **Changelog im Updates-Tab**: Markdown-Links standen roh mit Klammern und
  URL im Text; gezeigt wird jetzt nur der Linktext. Zitatblöcke behielten
  ihre `>`-Marker, die nach dem Zeilenumbruch mitten im Satz landeten.
- **Helle Scrollleiste im Import-Dialog**: Sie stand im hellen Systemlook
  mitten im dunklen Fenster.

### Intern
- **Große Aufräumrunde ohne sichtbare Änderung** (R1–R7): Die Sync-Runtime
  ist aus `main.py` heraus, die gemeinsame JSON-Persistenz der Stores steckt
  in einem Modul, `theme.py` (1075 Zeilen) und die Tray-Module sind Pakete,
  der Google-Tab und die Slot-Zeilen des Tages-Dialogs sind entflochten.
- **Typannotationen abgeschlossen** für die Tk-freien Module, abgesichert
  durch einen Schutztest, der Rückschritte verhindert.
- **Repo-Hygiene**: Die Workflow-Tokens sind explizit auf Lesezugriff
  begrenzt, es gibt Issue-Formulare, ein PR-Template und einen
  Verhaltenskodex, und der manuelle Build-Workflow kann auf Wunsch das
  Windows-Setup miterzeugen.

## 1.21.1 — 2026-08-28

**Erstes Release aus diesem Repository.** An der App selbst hat sich gegenüber
1.21.0 nichts geändert — wer 1.21.0 nutzt, muss nicht aktualisieren. Der
Release existiert, um den Veröffentlichungsweg am neuen Ort einmal
vollständig zu durchlaufen.

### Intern
- **Release-Prozess im neuen Repository hergestellt**: Die Labels
  `release:major|minor|patch` fehlten hier — ohne sie wäre ein Release-PR
  durchgelaufen, ohne ein Release zu erzeugen. Zusätzlich standen die
  Actions-Workflow-Permissions auf `read`, womit das Tag-Push und das Anlegen
  des Releases gescheitert wären, und `master` war nicht geschützt.
- **Doku-only-PRs überspringen die Test-Jobs**: Ein neuer Torwächter-Job
  ermittelt, ob eine Änderung überhaupt Code betrifft; ist sie reine
  Dokumentation, entfällt die Test-Matrix. Bewusst über `if:`-Bedingungen
  statt `paths-ignore`, weil ein gar nicht gestarteter Workflow seine
  Required Checks nie meldet und den PR dauerhaft blockieren würde.
- **`CODEOWNERS`** angelegt — dokumentiert Zuständigkeit, ohne die
  Review-Pflicht zu aktivieren.
- **Umzugs-Dokumentation abgeschlossen**: Der Hinweis unter 1.21.0 war aus der
  Perspektive des alten Repositorys geschrieben und behauptete hier gelesen,
  dieses Repository sei aufgegeben. `docs/project-handover.md` führt den
  Umzug jetzt als vollzogen und benennt die verbliebene, rein organisatorische
  Restarbeit.
- **README** mit Screenshots der App.

## 1.21.0 — 2026-08-26

### Hinzugefügt
- **Webhook-Versand**: Der Bericht lässt sich jetzt zusätzlich zur E-Mail an
  eigene HTTP-Endpunkte schicken (Einstellungen → Webhooks). Pro Webhook
  wählbar, ob JSON, PDF oder beides übertragen wird — im Sende-Dialog für
  den einzelnen Versand übersteuerbar. Absicherung wahlweise über einen
  Token-Header oder eine HMAC-SHA256-Signatur; ein Testversand prüft die
  Konfiguration direkt im Dialog. Außerhalb des eigenen Netzwerks ist HTTPS
  Pflicht, im Heimnetz sind auch `http://`-Adressen erlaubt. Mail und alle
  ausgewählten Webhooks laufen unabhängig voneinander: schlägt ein Kanal
  fehl, werden die übrigen trotzdem zugestellt und das Ergebnis pro Kanal
  einzeln gemeldet. Die Konfiguration ist gerätelokal, wird also **nicht**
  über Google Drive synchronisiert — sie enthält Zugangsdaten.
- **Sende-Erinnerung an Reservierungen**: Die Erinnerung, die Arbeitszeiten zu
  verschicken, läuft jetzt über zwei Kanäle. Neben dem monatlichen Termin
  lässt sich sie an einen einzelnen Reservierungs-Slot hängen (Tages-Dialog):
  die Erinnerung kommt dann, wenn dieser Slot ausläuft — praktisch für alle,
  die ihre Zeiten zum Monatsende an einem konkreten Termin abrechnen. Der
  monatliche Termin lässt sich zudem automatisch von Wochenenden und
  Feiertagen weg verschieben (immer innerhalb desselben Monats).
- **Zeitraum-Vorbelegung im Sende-Dialog**: Wird der Dialog nach einer
  Erinnerung geöffnet, ist der Zeitraum bereits auf die Spanne seit der
  letzten Erinnerung gesetzt, statt auf den laufenden Monat.

### Geändert
- **Umzug des Repositorys**: Die Entwicklung wird ab sofort unter
  [Xveyn/Zeiterfassung](https://github.com/Xveyn/Zeiterfassung) fortgeführt.
  **Diese Version ist die Brücke:** Ab 1.21.0 fragt der Update-Check das neue
  Repository ab — einmalig auf 1.21.0 aktualisieren genügt, danach kommen
  neue Versionen automatisch von dort. Wer auf einer älteren Version bleibt,
  bekommt keine Update-Hinweise mehr und muss einmal von Hand wechseln. Das
  alte Repository bleibt als Archiv erreichbar (Releases, Downloads,
  Issue-Historie); Links in der Dokumentation und im Installer zeigen auf den
  neuen Ort.
- **Stundenlohn unter Arbeitszeit**: Das Feld lag bisher unter „Bericht &
  Mail“, obwohl es die Arbeitszeit beschreibt und nicht den Bericht. Es steht
  jetzt im Tab **Arbeitszeit**. Der gespeicherte Wert bleibt unverändert.

### Behoben
- **Changelog im Updates-Tab**: Bei Vorabversionen stand ein technischer
  HTML-Kommentar von GitHub roh über dem Changelog-Text. Er wird jetzt
  herausgefiltert.
- **Release-Notes auf GitHub**: Die automatisch erzeugte Änderungsliste
  führte den Release-PR selbst als Punkt auf, der nur die Versionsnummer
  wiederholte. Er wird jetzt ausgelassen.
- **Einstellungen-Dialog**: Der Dialog wurde durch den neuen Webhooks-Tab
  breiter als nötig; die Breite entspricht wieder der der übrigen Tabs.

### Intern
- **Linux-Tray** (StatusNotifierItem über D-Bus) ist implementiert, bleibt
  aber bis zum manuellen Plasma-Test hinter `ZEIT_LINUX_TRAY=1` deaktiviert —
  keine sichtbare Änderung.
- **`build.py` liegt jetzt unter `scripts/`**, zusammen mit dem lokalen
  Webhook-Testempfänger. Aufruf: `python scripts/build.py`.

## 1.20.0 — 2026-07-29

### Hinzugefügt
- **Nur Werktage**: Wer nie am Wochenende arbeitet, kann Samstag und Sonntag
  jetzt komplett abschalten (Einstellungen → Arbeitszeit). Sa/So verschwinden
  damit aus dem Kalender, aus den Standardzeiten und aus jedem Bericht —
  Vorschau, Mailversand und PDF-Export eingeschlossen. Bereits erfasste
  Wochenend-Einträge bleiben gespeichert und sind sofort wieder da, wenn die
  Einstellung zurückgenommen wird; enthält der gewählte Zeitraum solche
  Einträge, weist ein Hinweis vor dem Senden darauf hin.
- **Google-Berechtigungen einsehen**: Der Google-Tab zeigt jetzt, welche
  Berechtigungen (OAuth-Scopes) das verbundene Konto der App tatsächlich
  gewährt hat — auf einen Blick als „n von m Berechtigungen" (✓ alles da,
  ○ eine zuschaltbare Funktion wartet noch auf ihre Freigabe, ✗ eine
  Grundberechtigung fehlt) und ausführlich über **Anzeigen**. Damit ist ohne
  Umweg über die Google-Kontoeinstellungen erkennbar, warum z.B. der
  Kalender-Abgleich nicht anläuft.
- **Nach Updates suchen im Infobereich**: Läuft die App minimiert im
  Infobereich (Tray), stößt der neue Menüeintrag **„Nach Updates suchen"** die
  Prüfung sofort an — unabhängig vom eingestellten Prüf-Intervall. Das Ergebnis
  kommt in jedem Fall als Toast, auch wenn alles aktuell ist.

### Geändert
- **Zugriffsschutz unter Windows**: `token.json` (OAuth-Refresh-Token) und die
  interne `instance-secret`-Datei bekommen unter Windows jetzt eine eigene
  Dateiberechtigung — geerbte Rechte (u.a. SYSTEM und lokale Administratoren)
  entfallen, Zugriff hat nur noch das eigene Benutzerkonto. Bisher blieb der
  dort wirkungslose Unix-Schutz ohne Effekt. Weiterhin Zugriffsschutz auf
  Dateiebene, keine Verschlüsselung — wer den Datenordner kopiert oder in die
  Cloud synchronisiert, nimmt den Token weiterhin mit.

## 1.19.1 — 2026-07-27

### Hinzugefügt
- **Vorabversionen (Pre-Releases)**: Unter Einstellungen → Updates lässt sich jetzt
  „Auch Vorabversionen (Pre-Releases) anbieten" aktivieren. Wer das einschaltet,
  sieht Test-Builds des kommenden Stands im Updates-Tab und wird darauf
  hingewiesen; normale Nutzer bekommen sie weiterhin nicht angeboten. Die
  Einstellung gilt nur für dieses Gerät.

### Behoben
- **Windows-Start**: Die installierte Windows-App konnte beim Start gelegentlich
  mit „Failed to load Python DLL 'python310.dll'" abbrechen. Das Zeitfenster, das
  diesen Fehler auslöste, entfällt jetzt — die App entpackt sich nicht mehr bei
  jedem Start neu, sondern liegt fertig im Installationsordner.
- **Google-Drive-Sync**: Legten zwei Geräte beim Ersteinrichten gleichzeitig je
  eine Sync-Datei an, konnten ihre Stände dauerhaft auseinanderlaufen oder
  zwischen zwei Synchronisationen hin- und herspringen. Alle Geräte einigen sich
  jetzt eindeutig auf dieselbe Datei.
- **Gelöschte Tage**: Ohne aktivierten Sync bzw. Kalender-Abgleich sammelten sich
  interne Lösch-Markierungen unbegrenzt in der Datendatei; sie werden jetzt beim
  Start aufgeräumt. Zusätzlich abgesichert: ein beschädigtes Einstellungs-File
  hätte einen bereits synchronisierten Rechner fälschlich aufräumen und gelöschte
  Tage beim nächsten Sync zurückbringen können.

## 1.19.0 — 2026-07-22

### Hinzugefügt
- **Stunden je Tag in der Kalenderzelle**: Jede Tageskachel zeigt jetzt zusätzlich
  die Netto-Arbeitszeit und die abgezogene Pause (z.B. `7:30 h · P30`) — die
  Brutto-Zeitspanne steht weiterhin darüber. Damit ist die Gesamtsumme im Footer
  nachrechenbar, und ein Tag mit abweichender Pause ist als solcher erkennbar.
- **Pausenpflicht-Warnung (§4 ArbZG)**: Beim Speichern der Arbeitszeit warnt die
  App, wenn die eingetragene Pause die gesetzliche Mindestpause unterschreitet
  (30 Min ab mehr als 6 h, 45 Min ab mehr als 9 h Netto-Arbeitszeit). Reine
  Warnung — speichern lässt sich trotzdem. Standardmäßig aktiv, abschaltbar unter
  Einstellungen → Arbeitszeit. Gezählt werden nur die eingetragenen Pause-Minuten
  der Zeitblöcke, nicht die Lücke zwischen zwei Blöcken desselben Tages; der
  Warntext sagt das dazu. Grobe Näherung, keine rechtliche Bewertung.

### Geändert
- **Eine Schreibweise für Stunden**: Kalenderzelle (`7:30 h`) und Footer
  (`Gesamt: 52 h 50 min`) zeigen Stunden jetzt einheitlich in Stunden und Minuten
  statt als Dezimalzahl (`52.84h`) — 0,84 h liest niemand als 50 Minuten.
- **Einstellungen**: Das Feld `Name` heißt jetzt `Dein Name`. Direkt unter
  `Empfänger` war nicht erkennbar, dass der eigene Name gemeint ist (der im
  PDF-Bericht und beim Teilen erscheint).

### Behoben
- **Footer-Summe**: Die Gesamtsumme im Footer entspricht jetzt exakt der Summe der
  in den Kacheln angezeigten Stunden. Vorher rundeten Zelle und Footer unabhängig
  voneinander, wodurch die Summe bei einem typischen Monat in rund 83 % der Fälle
  um mindestens eine Minute abwich (bei mehreren Zeitblöcken pro Tag bis zu fünf).
  Der Bruttobetrag stammt jetzt aus derselben Minuten-Summe wie die Stunden-Anzeige.
- **Tages-Dialog**: An einem Tag ohne Arbeitszeit und ohne Reservierung war der
  Dialog deutlich schmaler als sonst und schnitt den Fenstertitel ab.

## 1.18.2 — 2026-07-16

### Hinzugefügt
- **Tages-Dialog**: Hat ein Tag noch keine Arbeitszeit, aber eine Reservierung
  mit genau einem Slot und Kategorie, wird diese Kategorie jetzt bei der neu
  vorgeschlagenen Arbeitszeit-Zeile mitvorbelegt (statt „ohne Kategorie").

### Geändert
- **Geräte-ID (Sync)**: Installierte Builds leiten die Geräte-ID jetzt aus
  einer stabilen, pro Betriebssystem-Installation eindeutigen System-ID ab
  (gehasht) — sie übersteht damit eine Neuinstallation der App, statt sich
  bei jedem Reinstall neu zufällig zu vergeben.

### Behoben
- **UI-Skalierung**: Der Selbst-Neustart nach einer Skalierungsänderung
  konnte in einem kaputten Zustand enden (u.a. „Tcl data directory not
  found" bzw. Google-Drive-Fehler `UnknownApiNameOrVersion` bei jeder
  Synchronisation), weil der neu gestartete Prozess das bereits vom alten
  Prozess aufgeräumte Bundle-Verzeichnis weiterzunutzen versuchte.
- **Installation**: Läuft beim Installieren/Aktualisieren unter Windows noch
  eine ältere Instanz, konnte der Installer sie bisher nicht zuverlässig
  schließen. Er bittet jetzt aktiv darum, die App manuell zu schließen
  (Retry-Dialog), statt einen unzuverlässigen Automatik-Versuch zu machen.

## 1.18.1 — 2026-07-16

### Hinzugefügt
- **Sync-Konflikte**: Linksklick auf einen Kalendertag mit ungelöstem Konflikt
  öffnet jetzt direkt den Konflikt-Dialog, gefiltert auf genau diesen Tag —
  vorher nur über Einstellungen → Google erreichbar.

### Geändert
- **Updates-Tab**: Der Changelog wird jetzt auch ohne verfügbares Update
  angezeigt (für die installierte Version); Markdown wird lesbar formatiert
  (fette Überschriften/Bullet-Titel) statt roh angezeigt.
- **Tages-Dialog**: Arbeitszeit und Reservierung teilen sich jetzt einen
  einzelnen „Speichern"-Button statt je einem eigenen. Das Kategorie-Dropdown
  zeigt ein Sternchen, wenn die Slot-Zeiten manuell vom Kategorie-Standard
  abweichen.

### Behoben
- **Header**: Die Monat/Jahr-Anzeige rutscht nicht mehr, wenn beim
  Synchronisieren der Status-Text rechts wechselt.
- **Drive-Sync**: Verbindungsabbrüche/Timeouts werden jetzt korrekt als
  Netzwerkfehler erkannt und zeigen die passende „Keine Internetverbindung"-
  Meldung statt eines rohen Fehlerdialogs.
- **Sync-Konflikte**: Der Kalender aktualisiert sich jetzt sofort, nachdem ein
  Konflikt aufgelöst wurde (vorher blieb die Zelle auf altem Stand).

## 1.18.0 — 2026-07-15

### Hinzugefügt
- **Updates-Tab**: Der Einstellungen-Dialog hat jetzt einen fünften Tab
  „Updates". Dort lässt sich der Update-Status manuell prüfen, die
  Hintergrund-Häufigkeit auf täglich / wöchentlich / monatlich / nie stellen
  und bei einer neueren Version direkt der passende Changelog-Abschnitt lesen.
- **Monatliche Erinnerung „Arbeitszeiten verschicken"**: Optionaler Toast an
  einem frei wählbaren Tag im Monat plus Uhrzeit. Kürzere Monate werden sauber
  auf den letzten Tag geklemmt.

### Geändert
- **Update-Hinweise**: Läuft ein aktives Infobereich-Icon als Toast-Kanal,
  erscheint ein einmaliger Toast statt eines dauerhaften Banners; ohne aktives
  Tray bleibt das Banner der Fallback. Versionen, die bereits im Updates-Tab
  gesehen wurden, nerven danach nicht noch einmal per Banner oder Toast.
- **Einstellungen**: Der Tab-Satz ist um „Updates" erweitert; dort liegt jetzt
  auch die konfigurierbare Update-Check-Häufigkeit.
- **Senden / Teilen / Export**: Die längeren Mail-/PDF-Aktionen laufen jetzt
  im Hintergrund, statt die Oberfläche währenddessen zu blockieren.

### Behoben
- **Updates-Tab**: Ohne verfügbares Update bleibt kein leeres Changelog-Feld
  mehr sichtbar.
- **Monatlicher Sende-Reminder**: Ungültige `HH:MM`-Werte im Setting werden
  defensiv abgefangen, statt den Scheduler aus dem Tritt zu bringen.
- **Bericht / Sicherheit**: Start- und Endwerte im Bericht werden korrekt
  escaped, statt eingebettetes HTML ungefiltert zu übernehmen.
- **Gmail-Start**: Der initiale Absender-/Profil-Check löst keinen
  `403 insufficientPermissions` mehr aus, wenn nur die tatsächlich benötigten
  Scopes vorliegen.
- **Mail-Empfänger**: Adressen mit CR/LF-Steuerzeichen werden jetzt
  zurückgewiesen, statt still bereinigt weiterzulaufen.
- **Windows-Token-Persistenz**: Transiente `PermissionError` beim Schreiben von
  `token.json` werden abgefangen und erneut versucht, statt den OAuth-Pfad
  unnötig scheitern zu lassen.
- **Fensterbreite**: Der Footer mit Stundenlohn lässt die Fensterbreite nicht
  mehr sichtbar springen; die Breite wächst jetzt stabil auf den Maximalbedarf.
- **Feiertags-Lookup**: Eine transiente `FileNotFoundError` im
  Übersetzungs-Ladepfad wird defensiv abgefangen, statt den Feiertagsabruf zu
  stören.
- **Settings-/Sync-Robustheit**: Korruptes `settings.json` wird in Quarantäne
  verschoben, und die Sync-Apply-Sequenz ist crash-sicherer bzw.
  threadsicherer gegen gleichzeitige Datenzugriffe.
- **Einzelinstanz / Sicherheit**: Der lokale SHOW/PING-Handshake der
  Einzelinstanz ist jetzt per Shared Secret abgesichert.
- **Google-Auth**: Der Token-Info-Check übermittelt das Access-Token jetzt per
  POST-Body statt als URL-Query.
- **Linux-Autostart**: Die `Exec=`-Zeile der `.desktop`-Datei wird
  shell-korrekt gequotet.

### Intern
- `CHANGELOG.md` kann für eine neue Version jetzt zur Laufzeit direkt vom
  GitHub-Tag geladen und abschnittsweise geparst werden.
- Release-nahe Checks sind enger abgesichert: `ruff`/`pyright` decken den
  neuen Updates-Tab samt UI-Routing mit ab.

## 1.17.0 — 2026-07-03

### Hinzugefügt
- **PDF-Export**: Der Bericht für einen frei gewählten Zeitraum lässt sich jetzt
  direkt als PDF lokal speichern — über den neuen „Export"-Eintrag im Footer und
  im Tray-Menü, ohne Mail-Versand.
- **Reservierungs-Erinnerungen**: Optionale Benachrichtigung (Toast), wenn ein für
  heute reservierter Slot fällig wird und dafür noch keine Ist-Zeit erfasst ist —
  mit einstellbarer Vorlaufzeit in Minuten. Das Infobereich-Icon läuft dafür auch
  dann, wenn nur die Erinnerungen aktiv sind (nicht „in den Infobereich
  minimieren").
- **Wochenstunden-Limit** (Werkstudenten): In den Einstellungen lässt sich ein
  maximales Wochenstunden-Kontingent für einen konfigurierbaren Zeitraum
  hinterlegen. Beim Speichern einer Ist-Zeit und nach einem Google-Kalender-Abgleich
  warnt die App, wenn eine Woche das Limit überschreitet (gezählt werden nur
  Ist-Zeiten, keine Reservierungen).
- **UI-Skalierung**: Ein Schieberegler in den Einstellungen skaliert die gesamte
  Oberfläche stufenweise; die Änderung greift nach einem kurzen Neustart und wirkt
  auf allen Plattformen (inklusive macOS). Der Faktor ist gerätelokal und wird
  nicht synchronisiert.
- **Kategorie-Standardzeiten pro Wochentag**: Die Standard-Start/-Endzeit einer
  Kategorie lässt sich jetzt optional pro Wochentag (Mo–So) hinterlegen, umschaltbar
  über einen Modus-Toggle im Kategorien-Dialog. Der Eintrags-Dialog zieht beim
  Anlegen automatisch die passende Zeit für den jeweiligen Wochentag.
- **Kategorie-Aufschlüsselung im Bericht optional**: Die „Summe je Kategorie" im
  Bericht lässt sich beim Senden und Exportieren an- und abschalten; liegen nur
  unkategorisierte Slots vor, entfällt die Tabelle automatisch.

### Geändert
- **Einstellungen in Reitern**: Der Einstellungen-Dialog ist in vier Tabs gegliedert
  (Arbeitszeit / Bericht & Mail / Google / App) — statt einer einzigen langen Liste.
- **Autostart & Einzelinstanz** (Windows): Der Autostart läuft jetzt über einen
  Registry-Eintrag, den App und Installer gemeinsam nutzen — dadurch kann kein
  doppelter Autostart-Eintrag mehr entstehen, der beim Hochfahren zwei Instanzen
  parallel startete. Die Autostart-Checkbox in den Einstellungen zeigt jetzt den
  tatsächlichen Zustand an, auch wenn er über den Installer gesetzt wurde. Eine
  bestehende Alt-Verknüpfung im Autostart-Ordner wird beim ersten Start automatisch
  übernommen. Zusätzlich läuft die App jetzt immer nur einmal: Ein zweiter Start
  holt das vorhandene Fenster nach vorn, statt eine zweite Instanz zu öffnen.
- **Arbeitszeit-Tooltip**: Der Hover-Tooltip im Kalender zeigt die erfasste
  Arbeitszeit schon ab einem einzelnen Slot (vorher erst bei mehreren).

### Behoben
- Reservierungen lassen sich per Linksklick nicht mehr für bereits vergangene Tage
  anlegen.
- Bericht-PDF: Die Stundentabelle kollabiert die linken Spalten nicht mehr.
- Update-Banner: Das Fenster wächst jetzt um die Banner-Höhe, sodass der Footer
  sichtbar bleibt (vorher konnte er abgeschnitten werden).
- Kleinere Dialog-Interaktionen: Die Löschen-Rückfrage ist auch bei nur einer
  betroffenen Einheit einen kurzen Moment gesperrt (gegen versehentliches
  Sofort-Bestätigen), und ein Zellen-Tooltip schließt jetzt zuverlässig, sobald
  sich ein modaler Dialog darüber öffnet.

### Intern
- Natives macOS-Infobereich-Icon (NSStatusItem) als Backend vorbereitet — vorerst
  ruhend und nur per Opt-in (`ZEIT_MACOS_TRAY=1`) aktivierbar, bis das macOS-Gate
  durchlaufen ist; ein Main-Thread-Absturz des macOS-Trays wurde behoben.
- Pre-Release-Builds: Der Release-Workflow kann jetzt plattformübergreifende
  Test-Builds erzeugen (fortlaufender `-pre.N`-Tag, als Pre-Release markiert und vom
  Auto-Updater ignoriert), um Änderungen vor einem echten Release auf allen
  Plattformen zu testen.
- `SYNCED_SETTING_KEYS` als Single Source of Truth in `settings.py`; die
  Save-Pfad-Logik des Einstellungen-Dialogs ist headless testbar extrahiert.

## 1.16.1 — 2026-06-25

### Behoben
- Es wird jetzt zu jedem Zeitpunkt nur **ein Tooltip gleichzeitig** angezeigt —
  beim schnellen Überfahren mehrerer Elemente bleibt kein zweiter mehr stehen.
- Import: Die Erfolgsmeldung erscheint wieder zuverlässig, statt gelegentlich
  mit einem Fehler abzubrechen (der Dialog wurde zu früh geschlossen).
- Info- und Fehler-Dialoge (Senden, Teilen, Einstellungen, Import, Tray-Einrichtung)
  erscheinen jetzt einheitlich im App-Design statt als native System-Dialoge.

### Intern
- Die UI-Schicht (`ui.py`) wurde in eigenständige Komponenten entflochten
  (Kalender-Rendering, Hintergrund-Tasks, Drive-Sync, Update-Banner) — ohne
  funktionale Änderung, für bessere Wartbarkeit. Details: [`src/CLAUDE.md`](src/CLAUDE.md).
- Das OAuth-Token-Handling für Gmail/Drive/Kalender liegt jetzt in einem
  gemeinsamen Helfer (`src/oauth_utils.py`); Token werden atomar geschrieben.

## 1.16.0 — 2026-06-23

### Hinzugefügt
- Mehrere Zeitblöcke pro Tag mit eigenen Kategorien — für Arbeitszeiten und
  Reservierungen. Pro Kategorie lassen sich Standard-Start/-Ende und -Pause
  hinterlegen („Kategorien verwalten"), die beim Anlegen neuer Slots automatisch
  greifen.
- Im Bericht: Kategorie-Spalte, Tages-Summen und eine „Summe je Kategorie".
  Beim Senden und Teilen lässt sich nach Kategorie filtern.
- Reservierungen erzeugen je Slot ein eigenes Google-Kalender-Event (Kategorie
  im Titel).

### Geändert
- Der Footer- und Tray-Eintrag „Monat senden" heißt jetzt „Arbeitszeiten
  senden".
- Bestehende Einträge und Reservierungen werden beim ersten Start automatisch
  ins neue Format übernommen — wer keine Kategorien oder mehrere Slots nutzt,
  merkt nichts.

### Behoben
- Das Setzen einer Kategorie überschreibt gespeicherte Slot-Zeiten nicht mehr.
- Bearbeiten einer Reservierung aktualisiert das bestehende Kalender-Event,
  statt es zu löschen und neu anzulegen.
- Fehlt `credentials.json`, erscheint auch beim Absender-„Anmelden/
  Aktualisieren" der freundliche Hinweis mit „Datenordner öffnen".
- Multi-Geräte-Sync zwischen unterschiedlichen App-Versionen überschreibt keine
  Daten mehr: ein neueres Datenformat wird auf älteren Geräten pausiert
  („Update erforderlich"), ein neueres Gerät übernimmt ein älteres Drive-
  Dokument verlustfrei und zieht es aufs neue Format hoch.

## 1.15.2 — 2026-06-23

### Behoben
- Multi-Geräte-Sync: Beim Hochladen wird der aktuelle Stand aus Google Drive
  jetzt zuerst gelesen und zusammengeführt, statt ihn blind zu überschreiben.
  Dadurch kann ein älteres Gerät die Daten eines Geräts mit neuerem Datenformat
  nicht mehr versehentlich überschreiben, und gleichzeitige Änderungen auf
  mehreren Geräten gehen beim Speichern nicht mehr verloren.

## 1.15.1 — 2026-06-23

### Behoben
- Multi-Geräte-Sync: Nutzt ein Gerät bereits eine neuere App-Version mit einem
  neueren Datenformat, pausiert die Synchronisation auf älteren Geräten jetzt
  mit einem klaren Hinweis („Update erforderlich"), statt mit einem Fehler
  abzubrechen oder Daten zu überschreiben. Das gilt für den Abgleich ebenso wie
  für das Kompaktieren der Sync-Daten. Die vollständige Synchronisation läuft
  wieder, sobald alle Geräte aktualisiert sind.

## 1.15.0 — 2026-06-19

### Hinzugefügt
- Schnellaktionen im Infobereich-Menü (Tray): „Monat senden", „Teilen…" und
  „Mit Google Drive synchronisieren" lassen sich direkt über das Tray-Icon
  auslösen, ohne das Hauptfenster zu öffnen. Das Sync-Ergebnis erscheint als
  Windows-Benachrichtigung (Toast) mit App-Logo. (Der Sync-Eintrag ist nur bei
  aktivierter Synchronisation sichtbar.)
- Veröffentlichte Releases enthalten jetzt eine `SHA256SUMS`-Datei zur
  Integritätsprüfung der heruntergeladenen Dateien.

### Geändert
- Einheitliches Löschen im Kalender: Rechtsklick auf einen Tag löscht – immer
  mit Rückfrage. Liegen Arbeitszeit und Reservierung am selben Tag, fragt ein
  Auswahldialog, was gelöscht werden soll. Der Tages-Dialog (Linksklick) dient
  auf Windows/Linux nur noch dem Anlegen/Bearbeiten; seine Lösch-Schaltflächen
  sind entfallen. Auf macOS bleiben sie erhalten (Rechtsklick ist dort
  systembedingt unzuverlässig).
- Die Dialoge des „Sync-Daten kompaktieren"-Vorgangs erscheinen jetzt im dunklen
  App-Design statt als helle System-Meldungen.
- Selbst gebaute bzw. aus dem Quellcode gestartete Versionen weisen sich im
  Fenstertitel mit „-dev" (samt Commit-Kürzel) aus; offizielle Releases zeigen
  unverändert nur die Versionsnummer.

### Behoben
- Versehentliche Klicks direkt nach dem Schließen eines Dialogs lösen keine
  ungewollte Aktion mehr aus: Der Kalender ignoriert für einen kurzen Moment
  Klicks, sodass der Schließen-Klick nicht auf einer dahinterliegenden Zelle
  „durchschlägt".

## 1.14.1 — 2026-06-15

### Hinzugefügt
- Der heutige Tag wird im Kalender hervorgehoben: Die heutige Zelle erhält in
  Monats- und Wochenansicht einen blauen Rahmen — klar abgesetzt von
  Eintrags- (rot), Feiertags- (grün), Reservierungs- (violett) und
  Konflikt-Markierung (orange).

## 1.14.0 — 2026-06-02

### Hinzugefügt
- Teilen umfasst jetzt auch Reservierungen: Über „Teilen" lassen sich
  Arbeitszeiten, Reservierungen oder beide als JSON-Datei verschicken. Beim
  Import kann der Empfänger jeden Datentyp einzeln an- oder abwählen und für
  jeden die gewohnte Konflikt-Behandlung (alles übernehmen / alles lokal / pro
  Tag) wählen. Bereits verschickte Alt-Dateien (nur Arbeitszeiten) bleiben
  importierbar.
- Schaltfläche „Google neu verbinden" in den Einstellungen: erneuert die
  Google-Berechtigungen (Drive/Gmail/Kalender) per frischer Anmeldung. Nötig,
  wenn der gespeicherte Zugriff eine inzwischen benötigte Berechtigung nicht
  abdeckt — ein bloßes Aus-/Einschalten der Synchronisation hat das vorher
  nicht behoben.

### Behoben
- Synchronisations-Fehlermeldungen: Bei abgelaufenem oder widerrufenem
  Google-Token (oder fehlender Internetverbindung) erscheint jetzt eine
  verständliche, ins App-Theme integrierte Meldung mit Hinweis zum Neuverbinden
  — statt eines rohen Python-Tracebacks im weißen Systemdialog. Greift sowohl
  beim Drive-Sync (Pull, Push, Push beim Schließen) als auch beim
  Google-Kalender-Abgleich. Unerwartete Fehler zeigen weiterhin den Traceback.
- Fehlende Google-Berechtigung (HTTP 403): Eine nicht abgedeckte
  Drive-Berechtigung wurde fälschlich als Netzwerkfehler bzw. als roher
  Traceback angezeigt. Sie erscheint jetzt als verständliche Meldung mit
  Verweis auf „Google neu verbinden".

### Geändert
- Datumsanzeigen durchgehend im deutschen Format: Sync-Status, „Letzte
  Synchronisation", das Export-Datum sowie die Tagesdaten im Pro-Tag-Schritt
  des Import-Dialogs erscheinen als `TT.MM.JJJJ`, Konflikt-Zeitstempel als
  `TT.MM.JJJJ HH:MM` — statt im ISO-Format.

### Intern
- `reservations.json` wird nun von Git ignoriert (persönliche Nutzerdaten).

## 1.13.2 — 2026-06-02

### Behoben
- Wochenansicht: Die Tageszellen sprangen beim Wechsel zwischen Monats- und
  Wochenansicht leicht in der Breite — die Spalten richten sich jetzt in beiden
  Ansichten identisch aus.

### Geändert
- Wochenansicht: Die Zeitzeile der Einträge nutzt dieselbe Schriftgröße wie die
  Monatsansicht, und Tagesziffer/Zeitzeile sitzen vertikal an derselben Position.

## 1.13.1 — 2026-06-02

### Behoben
- Wochenansicht: Die Tageszellen waren höher als in der Monatsansicht. Beide
  Ansichten rendern jetzt gleich hohe Zellen.

### Geändert
- Copyright-Halter in der MIT-Lizenz auf „MargenHeld GmbH" präzisiert.

### Intern
- GitHub-Actions-Workflows auf Node-24-Runtime angehoben (`checkout@v6`,
  `setup-python@v6`, `upload-artifact@v7`, `download-artifact@v8`), bevor
  GitHub Node 20 zum 16.09.2026 von den Runnern entfernt.

## 1.13.0 — 2026-06-01

### Hinzugefügt
- MIT-Lizenz: Das Repository steht jetzt explizit unter der MIT-Lizenz
  (`LICENSE`), README mit Badge und Lizenzabschnitt. Der Build erzeugt zudem
  automatisch eine `THIRD-PARTY-NOTICES.txt` (via `pip-licenses`) und liefert
  sie in jedem Installer mit (Windows-Setup, macOS-App-Bundle, AppImage).

### Geändert
- Beim Anlegen einer Arbeitszeit an einem bereits reservierten Tag werden
  Start/Ende mit den Reservierungszeiten vorbelegt statt mit den Standardzeiten
  des Wochentags — eine Reservierung überschreibt also die Standardzeiten.

### Behoben
- Hover-Tooltip im Kalender blieb sichtbar über allen Fenstern hängen, wenn das
  Hauptfenster ohne Mausbewegung minimiert (bzw. in den Infobereich geklappt)
  oder der Kalender neu gerendert wurde. Das Tooltip schließt jetzt zusätzlich
  bei minimiertem/weggeklapptem Fenster und beim Zerstören der Kalenderzelle.

## 1.12.2 — 2026-06-01

### Dokumentation
- Sicherheitshinweis in der README zu `token.json` (enthält im Klartext einen
  langlebigen OAuth-Refresh-Token; wer den Daten-/Installationsordner kopiert,
  sichert oder cloud-synct, nimmt diesen Token mit — inkl. Widerruf-Anleitung).
- README und `CLAUDE.md` auf den aktuellen Feature-Stand gebracht: Teilen/Import
  und Reservierungen/Google-Kalender in der Feature-Liste, Projektstruktur auf
  den realen `src/`-Stand (kein nicht-existentes `Zeiterfassung.spec` mehr).
- `planned-features.md`: „Teilen + Import" als umgesetzt (v1.12.0) markiert.
- `docs/gmail-setup.md`: `userinfo.email`-Scope ergänzt.
- Spec und Implementierungsplan für das geplante Auto-Update-Feature ergänzt
  (noch keine Implementierung — reine Planung).

_Keine Verhaltensänderung an der App — reiner Doku-Release._

## 1.12.1 — 2026-05-28

### Behoben
- Combobox-Dropdowns: Scrollbar, Popdown-Border und Pfeil-Button im Dark-Theme statt heller System-Standard
- Roter Fokusrand in Eingabefeldern verschwindet beim Klick auf Dialog-Hintergrund — gilt jetzt überall, nicht mehr nur in Settings
- App-Icon (margenheld) in allen Modal-Dialogen — statt Tk-Standard-Feder
- Token-Fehlermeldungen beim App-Start im App-Theme statt heller System-Messagebox

### Geändert
- Escape-Taste schließt alle Modal-Dialoge (Eintrag, Settings, Senden, Teilen, Import, Konflikte)
- Modal-Dialoge zeigen in der Titelleiste nur noch den Close-Button — keine ausgegrauten Min/Max-Schaltflächen mehr (Windows)

## 1.12.0 — 2026-05-14

### Hinzugefügt
- Multi-Device-Sync via Google Drive (opt-in). Zeiteinträge und Mail-Settings
  synchronisieren über einen versteckten Ordner in deinem Drive (`appDataFolder`).
  Pull beim App-Start, Push manuell oder beim Schließen.
- Konflikt-Behandlung: Wenn derselbe Tag auf zwei Geräten offline bearbeitet wird,
  erscheinen beide Versionen in einem Konflikt-Dialog zur manuellen Auswahl.
- Sync-Button und Status-Anzeige im Header (nur sichtbar bei aktivem Sync).
- Geräte-ID wird einmal pro Installation generiert (siehe Einstellungen).
- Absender-E-Mail wird automatisch aus dem authentifizierten Google-Konto übernommen — kein manuelles Eintragen mehr. „Aktualisieren"-Button in den Einstellungen, falls der Scope noch fehlt oder das Konto gewechselt wurde
- Neue Einstellung „Immer im Vordergrund" — App-Fenster bleibt über anderen Anwendungen
- Neue Einstellung „Beim Schließen in den Infobereich minimieren" (Windows + macOS) — Tray-Icon mit Anzeigen-/Beenden-Menü ersetzt das tatsächliche Beenden, bis du es willst
- Themed Success-Popup nach erfolgreichem Mail-Versand (statt System-Messagebox)
- Themed Bestätigungs-Dialog (Ja/Nein) beim Löschen eines Eintrags (statt System-Messagebox)
- Dunkle Titelleiste auf Windows 11 22H2+ (über DWM)
- Tooltip auf truncated Feiertagsnamen — Hover zeigt den vollen Namen
- Arbeitszeiten an eine zweite Person teilen: neuer Footer-Button „Teilen…". Versendet eine JSON-Datei mit den eigenen Einträgen per Mail; der Empfänger wird direkt im Teilen-Dialog eingegeben.
- Arbeitszeiten aus einer Share-Datei importieren: Einstellungen → „Arbeitszeiten importieren…", mit Zeitraum-Filter und drei Konflikt-Modi (alles importieren / alles lokal / pro Tag entscheiden). Anwenden ist atomar — Abbruch im Pro-Tag-Modal hinterlässt keinen Teilzustand.
- Reservierungen: zukünftige Arbeitszeiten lassen sich pro Tag im Tages-Dialog
  reservieren — ein eigenständiges Konzept neben den erfassten Ist-Zeiten.
  Reservierungen werden im Kalender als violetter Eck-Punkt am Tag markiert und
  sind über das Tages-Modal einsehbar.
- Google-Kalender-Anbindung: in den Einstellungen aktivierbar; Reservierungen
  werden mit einem wählbaren Google Kalender abgeglichen. Push überschreibt die
  Remote-Kalender-Einträge — Synchronisierung funktioniert geräteübergreifend
  über den Kalender.

### Geändert
- Kalender-Spaltenbreiten sind jetzt strikt unabhängig vom Zellen-Inhalt — Einträge, Feiertage und leere Tage haben identische Pixel-Breite, kein visueller Versatz mehr je nach Text
- Monatsansicht mit eingeblendeten Wochenenden: Zeit-Schrift in Eintragszellen größer (8pt statt 7pt) für bessere Lesbarkeit; Feiertagsnamen mit kleinerem Font (im 7-Spalten-Modus)
- Wochenansicht: Feiertagsnamen werden enger truncated, sodass „Christi Himmelfahrt" nicht mehr über den Zellrand läuft
- Settings-Dialog: Klick auf nicht-interaktive Bereiche (Labels, Frame-Bg) entfernt den roten Fokusrand vom zuletzt aktiven Eingabefeld
- Dialog-Position wird an die Bildschirmgrenzen geklammert — das Settings-Modal wird nicht mehr unten/oben abgeschnitten, wenn das Hauptfenster nah am Bildschirmrand sitzt (auf Windows respektiert die Klammerung die Taskleiste)
- Fehler beim Sync-Push beim Schließen werden jetzt als Messagebox sichtbar (vorher still verschluckt)
- Tages-Dialog zeigt einen neuen „Reservierung"-Sektor mit Start/Ende-Feldern, unabhängig von den Ist-Arbeitszeiten. Reservierungen können auch gelöscht werden.
- Schlägt „Monat senden" oder „Teilen…" mangels Internetverbindung fehl, erscheint jetzt eine verständliche „Keine Internetverbindung"-Meldung statt eines technischen Tracebacks. Andere Fehler zeigen weiterhin die Detail-Ausgabe.

### Hinweise
- Aktivierung erfordert einen erneuten Google-OAuth-Consent mit erweiterten Scopes
  (`drive.appdata` für Sync, `userinfo.email` für Absender-Auto-Fetch — beide non-sensitive).
- Beim Aufräumen alter Einträge wachsen Tombstone-Marker derzeit unbeschränkt —
  siehe `docs/known-limitations.md`.

## v1.11.1
- Neue Option in den Einstellungen: „Wochenende (Sa/So) im Kalender anzeigen". Wenn deaktiviert, fallen Sa und So aus der Monats- und Wochenansicht weg, das Fenster wird entsprechend schmaler. Bestehende Wochenend-Einträge bleiben gespeichert und werden weiterhin in Mail/PDF exportiert — nur die Kalender-Anzeige ändert sich. Default: angezeigt (kein Verhaltenssprung für Bestandsnutzer)
- Das „Absender"-Feld in den Einstellungen wurde entfernt. Es hatte keine Wirkung — die Absender-Adresse wird zwingend vom Gmail-OAuth-Token bestimmt (`userId=me`), das eingetragene Feld wurde nie als `From:`-Header gesetzt. Ein evtl. vorhandener Wert in `settings.json` wird beim nächsten Settings-Speichern still entfernt

## v1.11.0
- macOS: alle Buttons rendern jetzt im Dark-Theme statt als native Aqua-Buttons (Header `‹ › ⚙`, Monat/Woche-Toggle, Footer „Monat senden", Dialog-Buttons, Update-Banner). Bisher war der Text auf primären und aktiven Buttons unter macOS weiß auf weiß und damit unlesbar — der Grund: das Aqua-Backend ignoriert `bg`/`fg` für `tk.Button` und zeichnet sie nativ. Die App benutzt jetzt Label-basierte Custom-Buttons, die auf allen Plattformen das Theme respektieren
- Font-Familie wird plattformabhängig gewählt: Windows „Segoe UI", macOS „Helvetica Neue", Linux „DejaVu Sans". Verhindert stille Fallback-Drift der Pixel-Metriken in den Kalenderzellen, wenn die Default-Familie nicht installiert ist

## v1.10.3
- Beim Umschalten zwischen Monats- und Wochenansicht schrumpft das Fenster jetzt sofort auf die richtige Höhe (vorher blieb beim ersten Monat→Woche-Wechsel die Monatshöhe stehen, bis ein weiterer Refresh innerhalb der Wochenansicht erfolgte). Hintergrund: der inaktive Double-Buffer-Frame wird beim View-Wechsel komplett ersetzt statt nur ausgeräumt — Tk's reqheight-Cache hielt sonst die alte Höhe trotz Cleanup

## v1.10.2
- Eintrags-Dialog zeigt den „Löschen"-Button nur noch, wenn der Tag tatsächlich einen Eintrag hat — bei leeren Tagen war der Button vorher sichtbar, hatte aber keine Funktion

## v1.10.1
- Monats- und Wochenansicht flackern beim Navigieren nicht mehr: Header (Monatsname / KW-Label), Footer-Stunden und Tageszellen behalten ihre Position, wenn sich der Inhalt zwischen Monaten oder Wochen ändert. Hintergrund: Labels und Zellen haben jetzt fixe Pixel-/Zeichenbreiten, sodass der Pack-Manager bei Text-Wechseln keine Layout-Reflows mehr triggert
- Feiertagsanzeige weitet die Kalenderspalten in der Monatsansicht nicht mehr auf — analog zur Wochenansicht sind Feiertagszellen pixel-fixiert mit Wraplength als Sicherheitsnetz für lange Namen
- Wochenansicht-Header: das KW-Label nutzt jetzt eine kleinere Schrift (12pt bold), damit z.B. „KW 19 · 04.05. – 10.05.2026" auch bei Jahreswechseln vollständig ins Fenster passt — vorher wurde der Text rechts und links abgeschnitten

## v1.10.0
- Standard-Arbeitszeiten lassen sich jetzt **pro Wochentag** konfigurieren — der Settings-Dialog zeigt eine Tabelle Mo–So mit je einem Start- und Endefeld, die der Eintrags-Dialog beim Anlegen eines neuen Tages automatisch zieht. Bestehende globale Werte (`Standard-Start` / `Standard-Ende`) werden beim ersten App-Start auf alle sieben Wochentage übernommen, sodass sich für Bestandsnutzer nichts ändert, bis sie einzelne Tage abweichend einstellen. Pause bleibt eine globale Einstellung

## v1.9.2
- Mail-Templates (Anrede, Inhalt, Gruß, Name) und der Bericht escapen Sonderzeichen jetzt korrekt — `&`, `<`, `>` werden im Mail-HTML und PDF nicht mehr roh ausgegeben. **Behavior-Change:** wer bisher bewusst HTML-Tags wie `<b>` oder `<br>` in den Mail-Templates verwendet hat, sieht diese jetzt als Klartext. Zeilenumbrüche im Inhalt/Gruß werden weiterhin korrekt umgebrochen
- `token.json` wird auf macOS/Linux mit `0600`-Permissions geschrieben — der Refresh-Token mit Gmail-Send-Scope ist auf Multi-User-Systemen nicht mehr für andere User lesbar (Windows ignoriert Unix-Permissions)
- Settings-Speichern macht statt 12 separater Disk-Roundtrips nur noch einen einzigen — minimiert das Risiko verlorener Updates, wenn der Update-Banner-Worker parallel zum Settings-Dialog schreibt
- Neues Logfile unter `<Datenordner>/logs/zeiterfassung.log` (rotierend, max. 4 MB Gesamtvolumen). App-Start, uncaught Exceptions im Tk-Mainloop und alle Sendepfad-Fehler landen dort — bei `--noconsole`-Builds (Windows-Release) gab es bisher keine Spur von Crashes
- `settings.json` wird beim Laden gegen die erwarteten Typen validiert. Ein manuell verändertes Feld mit falschem Typ (z.B. String statt Int) lässt die App nicht mehr abstürzen, sondern fällt auf den Default zurück und schreibt eine Warnung ins Logfile

## v1.9.1
- Multi-Monitor-Fix: Settings-, Eintrags-, Sende- und Credentials-Dialoge öffnen sich jetzt zuverlässig auf demselben Monitor wie das Hauptfenster (vorher landeten sie immer auf dem Primärmonitor). Wenn der Dialog grösser ist als das App-Fenster, wird er an Parent-Top-Left ausgerichtet, damit die Titlebar nicht über den Bildschirmrand rutscht
- `settings.json` wird jetzt atomar geschrieben (temp + replace), damit ein Crash mid-write keine korrupte Datei hinterlassen kann — relevant, weil Settings-Dialog und Update-Banner-Worker parallel schreiben können
- Internes Refactoring: Monats-/Wochenansicht in `ui.py` und HTML-/PDF-Render in `report.py` deduplizieren gemeinsame Render-Helfer

## v1.9.0
- Update-Check beim App-Start: einmal pro Kalendertag wird die GitHub-Releases-API abgefragt. Liegt eine neuere Version vor, erscheint zwischen Header und Kalender ein Banner mit dem Versions-Hinweis und einem **Download**-Button, der direkt das passende Plattform-Asset (`.exe` / `.dmg` / `.AppImage`) im Browser öffnet
- Fallback auf die Release-Page, falls kein Plattform-Asset gefunden wird (z.B. Intel-Mac oder ARM-Linux)
- ✕-Symbol blendet die jeweilige Version dauerhaft aus — Banner kommt erst wieder, wenn eine noch neuere Version released wird (Tooltip: „Diese Version ausblenden")
- Netzwerk-/API-Fehler werden still verschluckt — der Hinweis ist nice-to-have und stört einen Offline-Start nicht. Drosselung und Dismiss werden in `settings.json` persistiert (`last_update_check_at`, `dismissed_version`)

## v1.8.3
- Pfeiltasten `<Left>` / `<Right>` navigieren im Hauptfenster durch Monate bzw. Wochen — analog zu den `‹`/`›` Buttons im Header. Modal-Dialoge fangen die Tasten automatisch ab, sodass `<Left>`/`<Right>` in Eingabefeldern weiterhin den Cursor bewegen

## v1.8.2
- Doppelter Tooltip an Feiertags-/Eintragszellen behoben: `attach_tooltip` wird jetzt nur am äußersten Frame gebunden und erkennt beim Pointer-Übergang in Child-Widgets, dass die Maus weiterhin im Cluster ist (keine Re-Open-Stacking)

## v1.8.1
- Feiertagsnamen erscheinen jetzt korrekt auf Deutsch (z.B. „Tag der Deutschen Einheit" statt „German Unity Day"). `python-holidays` wird mit `language="de"` aufgerufen — vorher griff der englische Default

## v1.8.0
- Gesetzliche Feiertage werden im Monats- und Wochenkalender grün markiert, sobald in den Einstellungen ein Bundesland gewählt ist — Default „— kein Bundesland —" lässt das Verhalten für Bestandsnutzer unverändert
- Tooltip beim Hover zeigt den vollen Feiertagsnamen, sobald der Name in der Zelle truncated ist
- Beim Anlegen eines neuen Eintrags an einem Feiertag erscheint eine Bestätigungs-Warnung mit Datum und Feiertagsname (kein Hinweis beim Bearbeiten bestehender Einträge)
- Tag mit Eintrag und Feiertag: rote Eintragszelle bleibt visuell dominant, Tooltip zeigt zusätzlich den Feiertagsnamen
- Datenquelle: `python-holidays` (offline gebündelt, alle 16 Bundesländer)

## v1.7.0
- Einstellungen: neue Sektion „Gmail-Zugangsdaten" am Anfang des Dialogs mit „Ordner öffnen"-Button und Live-Status (✓/✗) für `credentials.json` — kein Suchen mehr nach `~/Library/Application Support/Zeiterfassung` oder `%LOCALAPPDATA%\Programs\Zeiterfassung`
- Sende-Fehler bei fehlender `credentials.json`: statt der Standard-Messagebox erscheint ein Dialog im Dark-Theme mit zwei Buttons („Datenordner öffnen" / „OK") — ein Klick öffnet das richtige Verzeichnis
- Status-Label aktualisiert sich live alle 500 ms, solange der Settings-Dialog offen ist (kein Neuöffnen mehr nötig nach dem Reinkopieren)
- Monat/Woche-Toggle springt jetzt immer auf den aktuellen Monat / die aktuelle KW (vorher: behielt die zuletzt angezeigte Scroll-Position)

## v1.6.0
- Installer für macOS (DMG, Apple Silicon und Intel) und Linux (AppImage) zusätzlich zum bestehenden Windows-Installer
- Autostart jetzt auch unter macOS (LaunchAgent) und Linux (`.desktop`-Datei unter `~/.config/autostart/`)
- Datenverzeichnisse plattformkonform: macOS unter `~/Library/Application Support/Zeiterfassung`, Linux unter `$XDG_DATA_HOME/Zeiterfassung`, Windows unverändert
- Release-Workflow baut alle vier Artefakte parallel und taggt erst nach erfolgreichem Build aller Plattformen

## v1.5.0
- Gmail-Token wird beim App-Start proaktiv im Hintergrund erneuert, damit beim Senden kein Login-Browser mehr aufpoppt
- Differenzierte Fehlerbehandlung beim Token-Refresh: abgelaufene Anmeldung wird als Messagebox angezeigt, Netzwerkfehler beim Start werden still übergangen

## v1.4.0
- Wochen-Gruppierung im E-Mail- und PDF-Bericht mit Wochenüberschrift und Wochensumme je KW
- UTF-8-Fix: Umlaute und ß im E-Mail-Body und Betreff werden korrekt dargestellt
- Sichtbare Fehlermeldungen beim Mail-Versand (inkl. Traceback), wenn der PDF-/Sende-Schritt fehlschlägt
- PyInstaller-Build bündelt jetzt xhtml2pdf- und reportlab-Submodule, damit die PDF-Erzeugung in der installierten Version funktioniert
- Einstellungen: Feld "E-Mail" heißt jetzt "Absender" (analog zu "Empfänger")

## v1.3.0
- Stundenlohn-Einstellung mit Bruttolohn-Anzeige im Footer (nur lokal sichtbar)
- Rechtsklick auf Tageseintrag zum Löschen
- Versionsnummer im Fenstertitel
- GitHub Actions Workflow für automatische Tests

## v1.2.0
- App-Icon und Taskbar-Integration (Windows & Linux)
- Feste Fenstergröße
- PyInstaller-Build mit gebündelten Assets

## v1.1.0
- PDF-Report-Generierung
- HTML E-Mail-Vorlagen mit Dark-Mode-Styling
- Mail-Einstellungen (Betreff, Anrede, Inhalt, Gruß)
- Datumsbereich-Auswahl für Reports
- Standard-Arbeitszeiten konfigurierbar (Start, Ende, Pause)

## v1.0.0
- Kalenderansicht mit Monatsübersicht
- Zeiterfassung (Start, Ende, Pause)
- Gmail OAuth2 E-Mail-Versand
- Empfänger-Einstellung
- Windows-Autostart
- Dark-Mode UI
