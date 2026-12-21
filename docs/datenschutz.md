# Datenschutz: Datenflüsse der Handy-Erfassung über den Relay

> Beschreibung von Datenflüssen, keine Rechtsberatung.

Dieses Dokument sagt, **wer was bekommt, wo es liegt, wie lange und wie es gelöscht wird**. Es ist die
Quelle für Hinweistexte in der App; der Dialog Einstellungen → App → „Datenschutzhinweise“ und die Seite
„Datenschutzhinweise“ der Web-App zeigen dieses Dokument. Die Frist der Box und die Größe je Nachricht prüft
`tests/test_datenschutz_claims.py` gegen `relay/src/validate.js`.

## 1. Was der Relay sieht, und was nicht

Der Relay sieht: Pfad, Statuscode, `seq`, `n`, Nonce, Feldnamen, Größe, Zeitpunkte, IP, und das
Gerätetoken im Klartext; nie den Inhalt. Im Einzelnen:

- die Rahmen-Metadaten der Nutzlast im Klartext: den Pfad (Kopplung oder Abgleich), den Statuscode der
  Antwort, den Zähler `seq`, das Feld `n` der Antwort (die zurückgegebene Nonce der Anfrage), die Nonce
  und die Feldnamen des Umschlags,
- das Gerätetoken im Klartext der Nutzlast, neben dem Umschlag. Der Relay kann damit nichts entschlüsseln.
  Erneuert wird es nur nach einem **erfolgreichen** Abgleich; bis dahin, und danach bis die nächste Anfrage
  den Slot ersetzt, liegt es im Slot `req` (längstens bis zur Selbstreinigung nach 14 Tagen Leerlauf). Im LAN
  ist dasselbe Token zugleich gültiger Bearer für `GET /v1/ping` (Protokoll, Uhrzeit des Desktops,
  Standardfenster, und damit, ob die Kopplung noch gilt),
- Zeitpunkte der Nachrichten und deren Größen. Größe je Nachricht: höchstens 256 KiB (262144 Bytes),
- die IP-Adresse der Verbindung (Rate-Limit und Cloudflare-Plattform).

Der Relay sieht **nie** den Inhalt: Der Chiffretext `c` des Umschlags verbirgt alle Einträge, Kategorien,
Namen und Einstellungen. Er ist Ende-zu-Ende verschlüsselt, der Relay hält keinen Schlüssel. Es gibt bewusst
keinen Klartext-Pfad für Inhalte (kein Vorschau-Feld, kein Debug-Dump).

Dasselbe gilt für jeden, der das Geheimnis der Box kennt (wer den QR-Code sieht, der Betreiber des Relays):
er sieht die Slots wie der Relay, also auch das Gerätetoken, aber nie den Inhalt.

**Koppeln über das Internet:** der QR-Code des Relay-Koppel-Dialogs trägt das Geheimnis der Box. Wer ihn
fotografiert, kann sich von überall im Internet koppeln, solange der Kopplungscode gilt (fünf Minuten);
der LAN-QR verlangte Zugang zum Netz. Das ist eine Erweiterung des Vertrauens gegenüber dem LAN. Der Dialog
sagt es, solange ein QR-Code steht (`tab_rules.RELAY_PAIR_HINT`), zeigt das Geheimnis nie als Text und der Einschalt-Hinweis
der Handy-Erfassung nennt den Relay. Derselbe Hinweis steht in `known-limitations.md`, Abschnitt „Abgleich über den Relay“.

## 2. Aufbewahrung und Löschung

- Ein Slot liegt höchstens bis zum Ersetzen: jede neue Nachricht überschreibt den Slot ihrer Richtung, es gibt
  keine Historie.
- Aufbewahrung im Leerlauf: 14 Tage. Spätestens 14 Tage nach der letzten Nachricht räumt sich die Box selbst
  auf (Alarm, `boxIdleDays`). Nicht übertragene Einträge behält das Handy, bis ein Abgleich gelingt, und sendet
  sie dann erneut. Übergang: eine Box, deren letzte Nachricht vor dem Ausrollen dieser Regel (26.11.2026) lag,
  behält ihre damals gesetzte 90-Tage-Frist, bis wieder eine Nachricht kommt; spätestens Ende Februar 2027 ist
  auch die letzte solche Box geräumt.
- `DELETE /v1/box` löscht sofort alles und schließt die Verbindungen.
- Das Box-Geheimnis liegt am Desktop gerätelokal in `mobile_box.json`: gehärtet geschrieben (nur für den
  Nutzer lesbar, unter Windows per ACL), **nicht** im Schlüsselbund und nicht per Drive-Sync. Der Desktop
  kann eine Box mit `DELETE /v1/box` löschen (`box_relay.delete_box`, best effort: ist der Relay nicht
  erreichbar, bleibt das Lösen gültig und die Box verfällt von selbst).
- Die App löscht eine Box selbst, sobald sie nicht mehr gebraucht wird:
  - beim **Widerruf** einer Kopplung (die Boxen widerrufener Geräte): mit dem Häkchen „Handy verloren oder
    gestohlen“ sofort, sonst nach 14 Tagen (läuft die App dann nicht, beim nächsten Start). In dieser Frist bleibt die Box
    verbunden, damit das Handy beim nächsten Abgleich erfährt, dass es widerrufen ist; der Relay sieht dabei nur,
    was er bei jedem Abgleich sieht (Abschnitt 1),
  - wenn ein Gerät über den Relay **erneut gekoppelt** wird (seine alte Box; koppelt es im WLAN neu, bleibt sie
    verbunden, bis es widerrufen wird) und wenn ein offener Kopplungscode verfällt
    oder der Koppel-Dialog schließt, ohne dass ein Handy gekoppelt hat (die dafür angelegte Box),
  - wenn sich ein Handy **selbst trennt** (Web-App: Einstellungen → Verbindung → „Trennen und lokale Daten
    löschen“), sobald der Desktop die Abmeldung erhält (über den Relay liegt sie bis dahin in der Box),
  - bei **„Zeiterfassung entfernen“** (macOS/Linux) im Schritt „Relay-Boxen und Push-Geräte“, vor dem Löschen der
    Zugangsdaten,
  - bei der **Deinstallation unter Windows** über `--forget-secrets`, ebenfalls bevor die Dateien gelöscht
    werden.
- Alles davon ist best effort: ist der Relay nicht erreichbar, wird lokal trotzdem aufgeräumt, und eine nicht
  gelöschte Box verfällt nach 14 Tagen Leerlauf von selbst. Der Schritt „Relay-Boxen und Push-Geräte“ nennt die Zahl
  der nicht gelöschten Boxen und Push-Geräte. Löscht der Relay eines davon nicht, versucht der Schritt die übrigen
  nicht mehr einzeln (sonst dauerte das Entfernen bei totem Netz je Eintrag eine volle Wartezeit) und zählt sie mit.
- Die Oberfläche sagt es: der Widerruf-Dialog nennt die Box am Relay, die Frist von 14 Tagen, das Häkchen
  „Handy verloren oder gestohlen“ und was das Handy danach jeweils zeigt; der Koppel-Dialog warnt vor dem
  fotografierten QR-Code.

**Push-Objekte (Erinnerungen, Abschnitt 10)** halten das Abo des Handys und seinen Zeitplan: höchstens 200
Einträge, je mit verschlüsseltem Text. Ein neuer Zeitplan ersetzt den alten, Vergangenes fällt heraus. Ein
Push-Objekt räumt sich selbst auf, wenn es 90 Tage ohne Aktualisierung bleibt (`idleDays`), und sofort, wenn der
Push-Dienst das Abo als erloschen meldet. Gelöscht wird es außerdem (`DELETE /v1/device`, best effort), wenn das
Handy die Benachrichtigungen ausschaltet oder sich trennt, wenn der Desktop das Gerät widerruft und wenn
„Zeiterfassung entfernen“ läuft oder die App unter Windows deinstalliert wird. Sendet das Handy danach noch
einen Zeitplan, legt es sein Push-Objekt neu an; der Schritt „Relay-Boxen und Push-Geräte“ sagt deshalb, am
Handy die Benachrichtigungen auszuschalten oder die Web-App zu trennen.

## 3. Plattform-Logs

Der eigene Code des Relays schreibt nichts mit (kein Geheimnis, keine Query, keine Nutzbytes). Die Plattform
kann von sich aus Aufruf-Logs führen: Cloudflare speichert sie, **wenn sie aktiviert sind**, bis zu 7 Tage
(URL und Metadaten). Im Worker ist `observability` ausdrücklich ausgeschaltet (`relay/wrangler.toml`). Die
Query trägt nur `role` und `have`; das Geheimnis steht im Header `Sec-WebSocket-Protocol`, nicht in der URL.

## 4. Standort

Das Durable Object der Box liegt in der EU-Jurisdiktion von Cloudflare (Ausführung und Speicherung).
**Nicht** davon erfasst ist der Worker selbst: er läuft pro Anfrage am nächstgelegenen Rand, die IP-Adresse
wird dort verarbeitet. Die Jurisdiktion lässt sich nachträglich nicht ändern, deshalb war das eine Entscheidung
von Anfang an. Der Schalter dafür steht in `relay/wrangler.toml` und wird nie im Cloudflare-Dashboard gesetzt:
bis zum nächsten Ausrollen lägen neue Boxen sonst womöglich außerhalb der EU-Jurisdiktion.

Das **Push-Objekt** (Erinnerungen, `Device`) liegt **nicht** in der EU-Jurisdiktion: es entstand vor dieser
Entscheidung, Cloudflare wählt seinen Ort selbst. Ein Umzug hieße neue Objekte für jedes Handy (die Jurisdiktion
gehört zur Identität des Objekts); deshalb bleibt es dabei. Es hält Abo-Endpunkt, Abo-Schlüssel, die Zeitpunkte
der Erinnerungen und ihren verschlüsselten Text, keine Einträge.

## 5. Beteiligte und Drittländer

- Cloudflare: Betrieb des Relays (Worker und Durable Object).
  [Datenschutzerklärung](https://www.cloudflare.com/privacypolicy/),
  [Data Processing Addendum](https://www.cloudflare.com/cloudflare-customer-dpa/).
- GitHub (Microsoft): Auslieferung der Handy-Web-App über GitHub Pages; dabei sieht GitHub die IP-Adresse
  des Handys. [Datenschutzerklärung](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
- Apple, Google, Microsoft, Mozilla: Web-Push-Dienste (nur für Erinnerungen); sie kennen den Abo-Endpunkt
  des Geräts. Welcher Dienst es ist, bestimmt der Browser (Microsoft etwa bei Edge unter Windows).
  [Apple](https://www.apple.com/legal/privacy/), [Google](https://policies.google.com/privacy),
  [Microsoft](https://privacy.microsoft.com/privacystatement), [Mozilla](https://www.mozilla.org/privacy/).

Ob für einen Nutzer ein Auftragsverarbeitungsvertrag nötig ist, hängt davon ab, wer die App wofür einsetzt
(privat, Werkstudent mit eigener Erfassung, Arbeitgeber). Das ist ein Hinweis, keine Zusage und keine
Rechtsberatung; die Verweise oben führen zu den Bedingungen der Anbieter.

## 6. Verantwortlichkeit

Der Betreiber des öffentlichen Relays ist der Maintainer des Repositories. Der Relay verarbeitet zumindest
IP-Adressen und die Metadaten aus Abschnitt 1 (bei Erinnerungen zusätzlich den Abo-Endpunkt und verschlüsselten
Text). Diese Hinweise sind die Datenschutzerklärung dazu; die Web-App und der Koppel-Dialog verweisen auf sie.

**Kontakt** für Fragen, Auskunft und Löschung: über GitHub. Allgemeine Fragen am besten als
[Issue](https://github.com/Xveyn/Zeiterfassung/issues) (öffentlich: bitte keine personenbezogenen Daten,
keine Box-Geheimnisse und keine Adressen angeben). Alles Vertrauliche über die privaten
[Security Advisories](https://github.com/Xveyn/Zeiterfassung/security/advisories/new) („Report a vulnerability“),
wie in `SECURITY.md` beschrieben. Eine Postanschrift oder E-Mail-Adresse nennt dieses Projekt nicht.
Selbst-Hosting ist möglich, aber nicht vorgesehen: den Relay in einem eigenen Cloudflare-Konto zu betreiben
beschreibt `relay/README.md`; die App darauf umzustellen geht heute nicht (`RELAY_URL` ist eine Konstante in
`pwa/relay-client.js` und `src/push_relay.py`).

## 7. Freiwilligkeit und Transparenz

Der Abgleich über den Relay ist **Opt-in je Gerät**: er entsteht nur, wenn der Nutzer am Rechner die
Handy-Erfassung einschaltet (der Einschalt-Hinweis nennt den Relay und was er nicht sieht) und ausdrücklich
„Über Relay koppeln“ wählt (der Koppel-Dialog warnt vor dem fotografierten QR-Code). Ausschalten und Löschen
gehen jederzeit: Handy-Erfassung ausschalten trennt die Verbindungen, Widerruf (sofort oder nach 14 Tagen), erneutes Koppeln
und „Zeiterfassung entfernen“ löschen die Box (Abschnitt 2). Am Handy selbst löscht „Trennen und lokale Daten löschen“ (Einstellungen →
Verbindung) alle Daten der Web-App samt Protokoll, meldet die Benachrichtigungen ab (dabei löscht das Handy sein Push-Objekt,
best effort) und meldet das Handy am Desktop ab. Erhält der Desktop die Abmeldung (im WLAN nur, wenn er gerade
erreichbar ist; über den Relay, wenn er sich verbindet, bevor die Box verfällt), löscht er Box, Push-Objekt und
Geräteschlüssel. Sonst bleibt das Handy dort gekoppelt, bis es widerrufen wird; die Box verfällt dann von selbst. **Auf dem iPhone und iPad ist der Relay Pflicht für die
Handy-Erfassung** (Safari erreicht den Rechner im WLAN nicht): ohne Relay gibt es dort keinen Abgleich. Das steht
so in der README und in den Hinweisen der App; es ist keine Wahl, die als solche getarnt wäre.

## 8. Datensparsamkeit

Nur ein Slot je Richtung (Ersetzen statt Historie), kein Konto, keine Geräte-ID im Klartext außer dem
Gerätetoken im Rahmen der Anfrage. Das Gerätetoken ist ein Authentisierungsmittel, kein Kennzeichen des Menschen,
aber der Relay kann Verbindungen über die Zeit verknüpfen (Metadatenrisiko, Abschnitt 1). Inhalte bleiben
Ende-zu-Ende verschlüsselt; für die Erinnerungen gilt dasselbe mit einem eigenen Schlüssel.

## 9. Schlüssel und Wiederherstellung

Der Relay hält keine Schlüssel, es gibt keine Wiederherstellung durch uns. Die Geräteschlüssel liegen am
Desktop im Schlüsselbund (Datei als Fallback), das Box-Geheimnis in `mobile_box.json` (s. 2.). Wer das
Box-Geheimnis kennt (sieht den QR-Code, Betreiber des Relays), kann den Slot des Gegenübers lesen (Gerätetoken im
Klartext, den versiegelten Umschlag), Slots überschreiben, den Desktop von der Box verdrängen, unversiegelte
Fehler fälschen und `DELETE /v1/box` auslösen. Er kann **nicht** Inhalte lesen oder synchronisieren: das braucht den
Geräteschlüssel. Das ist ein Störer- und Metadatenrisiko, kein Inhaltsleck.
Geht das Handy verloren, widerruft der Nutzer die Kopplung am Desktop und setzt dabei das Häkchen „Handy
verloren oder gestohlen“; die Box wird dann sofort am Relay mit gelöscht (best effort, s. 2.), und wer das Handy
hat, sieht nur „Der Desktop hat nicht geantwortet“. Ohne das Häkchen bleibt sie 14 Tage verbunden: wer das Handy
hat, kann darüber weder lesen noch abgleichen (Gerätetoken und Geräteschlüssel sind widerrufen), erfährt aber,
dass es widerrufen ist. Der Widerruf-Dialog sagt beides vorher.

**Auf dem Handy** liegt das Box-Geheimnis (`box_secret`) wie das Gerätetoken und der Geräteschlüssel in der
IndexedDB der Web-App, derzeit unverschlüsselt (die Verschlüsselung des lokalen Speichers ist vorbereitet, aber
noch ausgeschaltet; die App-Sperre verdeckt nur die Oberfläche). Die PWA zeigt es nie an und schreibt es in kein
Log und keinen Fehlertext. Sie sendet
nur an die Adresse des Relays (`RELAY_URL`) und an den Desktop im eigenen WLAN. Der Koppel-Link trägt
Geheimnis und Kopplungscode im Fragment (`#relay=`); die PWA entfernt es nach dem Lesen aus Adresszeile und
Verlauf. Auf iOS löscht das System den Speicher einer Seite im Browser-Tab nach sieben Tagen ohne Nutzung;
die installierte Web-App ist davon ausgenommen (die PWA weist darauf hin).

Eine laufende Schicht von **Check-in & Check-out** (Tag, Uhrzeiten, Kategorie) liegt ebenso nur in der IndexedDB der
Web-App und wird nicht an den Desktop gesendet; erst nach dem Check-out geht sie als gewöhnlicher Eintrag dorthin. Mit
eingeschalteten Benachrichtigungen kann der Push-Relay aber von ihr erfahren: die Erinnerungen zum Check-in und
Check-out tragen Kategorie, Beginn, Ende und den Text nur verschlüsselt (eigener Schlüssel, s. Abschnitt 8), doch wie
bei jeder Erinnerung sieht der Relay ihren Zeitpunkt (geplanter Beginn bzw. geplantes Ende plus dem gewählten Abstand,
bei „Pünktlich“ genau die geplante Uhrzeit) und ihre Kennung, die hier Tag und Art nennt, beim Check-in auch die
Position des Slots (`r20261207-0-c` zum Check-in, `o20261207` zum Check-out). Weil sich der Zeitplan mit Check-in und
Check-out ändert und sofort neu gesendet wird, kann er daraus auch ablesen, an welchem Tag und ungefähr ab wann eine
Schicht läuft und wann sie endet.

## 10. Push getrennt halten

Push (`Device`) und Abgleich (`Box`) sind getrennte Objekte mit getrennten Geheimnissen (`mobile_relay.json` und
`mobile_box.json` am Rechner, `relay_secret` und `box_secret` auf dem Handy). Wer beides nutzt, gibt dem Relay zwei
unverknüpfte Handles, nicht eines; der Relay kann sie von sich aus nicht einem Handy zuordnen (außer über
Metadaten wie die IP-Adresse).

## 11. Protokoll der Web-App

Die Web-App führt ein kleines Protokoll für die Fehlersuche (Einstellungen › Über die App › Debug-Protokoll). Es liegt nur auf dem Handy,
im Speicher des Browsers (eigene IndexedDB-Datenbank, getrennt von den Einträgen), und wird nirgendwohin
gesendet: es verlässt das Gerät nur, wenn der Nutzer es kopiert oder teilt.

Aufgezeichnet werden nur Fehler (Art und eine Meldung des Browsers) und je Abgleich eine Zusammenfassung:
Ergebnis, Dauer, Zahl der gesendeten und empfangenen Tage, Zahl der Konflikte und die Länge des Lesefensters. Die App übergibt dem Protokoll keine Namen, Kategorien oder
Einträge, nur feste Texte und Fehlermeldungen des Browsers; diese Meldungen werden zusätzlich gefiltert (Adressen,
Schlüssel, Daten, Uhrzeiten und Pfade werden durch Platzhalter ersetzt). Der Filter erkennt Muster und ist
deshalb kein Beweis, dass nichts Persönliches darin steht. Geheimnisse (Abschnitt 9) schreibt die Web-App auch
hier in keinen Text.

Kopieren und Teilen geben außer den Einträgen den technischen Zustand der Web-App mit: Browser und Betriebssystem
mit Hauptversion, ob sie als App installiert ist, Online-Zustand, Sprache, Bildschirmgröße, Build-Kennung, Zustand
des Service Workers, Erlaubnis und Abo für Benachrichtigungen (ja/nein), Speicher (dauerhaft ja/nein, Größe),
Kopplungsweg (LAN oder Relay) und Protokollversion. Gerätemodell, Gerätename, Adressen und Geräte-ID gehören nicht
dazu. Wer das Protokoll in ein Ticket kopiert, gibt diese Angaben weiter.

Einträge werden nach 1, 7 oder 30 Tagen gelöscht (Standard 7 Tage), höchstens 500 bleiben erhalten. Auf der Seite „Debug-Protokoll“
lässt sich das Protokoll jederzeit sofort löschen.

## 12. Krankheitstage

Krankheitstage sind Gesundheitsdaten (Art. 9 DSGVO). Die App erfasst nur den Tag und die Stunden, nie eine
Diagnose oder einen Grund.

- **Wo sie liegen:** am Rechner in `sick.json`. Bei eingeschaltetem Drive-Sync zusätzlich im App-Ordner des
  eigenen Google Drive, bei gekoppeltem Handy zusätzlich auf dem Handy. Die Kopie in Google Drive verschlüsselt
  die App nicht selbst: Google kann sie lesen wie die übrigen synchronisierten Daten.
- **Transport zum Handy:** Ende-zu-Ende verschlüsselt, auch über den Relay. Der Relay sieht keine Krankheitstage,
  genauso wenig wie Einträge (Abschnitt 1). Der lokale Speicher der Web-App auf dem Handy ist derzeit noch
  unverschlüsselt (Abschnitt 9).
- **Ausgabe:** In Bericht (Mail und PDF) und Webhook landen Krankheitstage nur mit dem Häkchen „Krankheit
  ausweisen“. Ohne das Häkchen sind diese Ausgaben unverändert. Die lokale API (standardmäßig aus) liefert
  Krankheitstage und Minuten ohne Häkchen; sie ist, wenn eingeschaltet, nur von diesem Computer und nur mit dem
  Token erreichbar.
- **Nie dabei:** die Teilen-Datei, der Google Kalender und das Protokoll der App (kein Datum, keine Minuten).
- **Löschen:** „Zeiterfassung entfernen“ und die Deinstallation löschen `sick.json` nur, wenn du das Löschen der
  Nutzerdaten wählst. Kopien in Google Drive und auf dem Handy werden dadurch nicht gelöscht.
