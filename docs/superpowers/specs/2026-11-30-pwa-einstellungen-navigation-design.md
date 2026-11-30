# Web-App: Einstellungen als Liste mit Unterseiten

## Anlass und Ziel

Die Einstellungen der Handy-Web-App haben vier Reiter: *Verbindung*, *Kategorien*, *Updates*, *Debug*. In
„Verbindung“ hat sich seit #461 fast alles gesammelt, was neu dazukam: Zustand der Kopplung,
Speicher-Hinweis, Benachrichtigungen, App-Sperre, Wisch-Schrittweite, Notiz-Anzeige, Datenschutz-Link,
technische Details, „Neu koppeln“ und „Trennen“. Wer die Benachrichtigungen sucht, sucht sie nicht unter
„Verbindung“.

Als Nächstes kommt das **Einchecken** bei Reservierungen (eigenes Vorhaben, danach). Es bringt mindestens
einen Schalter in die Einstellungen mit und braucht einen Platz, an dem er gefunden wird. Deshalb zuerst die
Gliederung.

Ziel: Die Einstellungen sind eine **Übersicht in Gruppen**. Jede Zeile zeigt den aktuellen Zustand ihrer
Gruppe, Antippen öffnet die **Unterseite**. Man sieht auf einen Blick, was an ist und wo etwas zu tun ist.

## Ziele, Nicht-Ziele, Anti-Ziele

**Ziele**
- Jede Einstellung liegt in der Gruppe, in der man sie sucht.
- Die Übersicht zeigt je Gruppe den Zustand in einer Zeile und markiert, wo etwas zu tun ist.
- Platz für künftige Funktionen (Einchecken) ohne neuen Umbau.

**Nicht-Ziele**
- Das Einchecken selbst.
- Neue Einstellungen oder ein geändertes Verhalten bestehender: jede Einstellung tut, was sie heute tut.
- Änderungen an Wochenansicht, Tages-Editor, Abgleich oder Protokoll. Der Vertrag mit dem Desktop bleibt
  unverändert, `PROTOCOL` bleibt 2.
- Seitwärts schiebende Seitenwechsel (bräuchten JavaScript beim Schließen, s. „Übergänge (#461)“).

**Anti-Ziele** (wäre ein Fehlschlag, auch wenn es technisch läuft)
- Eine Einstellung, die es heute gibt, ist danach nicht mehr erreichbar.
- Die Zurück-Geste verlässt aus einer Unterseite die Einstellungen oder braucht zwei Gesten bis zur Übersicht.
- Ungespeicherte Kategorien gehen ohne Nachfrage verloren.
- Rot als Farbe für Symbole oder Zustände: Rot bleibt Hauptknöpfen und Links vorbehalten (`--accent`,
  `--accent-text`).

## Rahmen

- Nur die PWA, reines JavaScript ohne Build und ohne Abhängigkeiten. DOM nur über `createElement`/
  Textknoten, kein `innerHTML` (ein Test verbietet es); SVG entsprechend über `createElementNS`.
- Breiten 280 bis 1024 px und Querformat (667 × 375) müssen gehen; bis 600 px füllen die Einstellungen
  den Schirm, darüber sind sie ein Dialog (wie heute).
- Farben nur über die Tokens in `:root` von `app.css`; `test/contrast.test.js` misst jede neue Fläche
  (Text ≥ 4,5:1, Rahmen und Grafik ≥ 3:1).
- Übergänge höchstens 200 ms, nur `transform`/`opacity`, `prefers-reduced-motion` schaltet ab.
- Jede neue Laufzeitdatei unter `pwa/` gehört in `PRECACHE` (`sw-core.js`).

## Ansätze

**A – Jede Unterseite ist ein eigener Dialog über der Übersicht.** *(gewählt)*
Die Übersicht ist der bisherige `settingsDialog`, ohne Reiter. Eine Unterseite öffnet als weiterer Dialog
über `openDialog`; `dialog-history.js` kann gestapelte Dialoge schon und schließt mit der Zurück-Geste den
obersten. Die Nachfrage bei ungespeicherten Kategorien hängt wie heute am `cancel` des Dialogs. Die
bestehenden Abschnitte ziehen fast unverändert in ihre Unterseite. Preis: Schließen verwirft den Zustand
einer Unterseite. Das betrifft die Kategorien und das halb eingeschaltete Sperren (Passkey angelegt,
„Entsperrung prüfen“ offen); beide fragen nach (s. „Navigation“). Alles andere speichert sofort.

**B – Ein Dialog mit einem Stapel von Seiten.** Seiten einmal gebaut, ein- und ausgeblendet; Eingaben
überleben das Zurückgehen. Dafür müsste `dialog-history.js` Seiten innerhalb eines Dialogs kennen, genau
die Stelle, die in #461 am meisten Zeit gekostet hat. Mehr Aufwand an der heikelsten Stelle für einen
Vorteil, den nur die Kategorien bräuchten.

**C – Einstellungen als eigener Bildschirm** (`screen`, wie Woche und Koppel-Seite). Breit entfiele der
Dialog, die Zurück-Geste bräuchte einen neuen Weg neben den Dialogen. Verworfen.

Entschieden: **A**.

## Entscheidungen

### Übersicht

```
‹ Einstellungen
┌ ● Verbunden · Büro-PC · zuletzt abgeglichen um 08:14 ┐   ← antippen öffnet „Verbindung“
DIESES HANDY
  [🔔] Benachrichtigungen      An                    ›
  [≡ ] Bedienung               Eigene Zeile · 15 min ›
  [🔒] Sicherheit & Speicher   Sperre aus · dauerhaft ›
MIT DEM DESKTOP
  [🏷] Kategorien              3 Kategorien          ›
  [🖥] Verbindung              Büro-PC · über Relay  ›
  [ⓘ] Über die App             12/1.30.0 · aktuell   ›
```

- **Statuskarte** oben wie heute (`connectionSummary`); sie ist ein Knopf und öffnet „Verbindung“.
- **Zwei Gruppen** mit grauer Überschrift: *Dieses Handy* (gerätelokal) und *Mit dem Desktop*. „Über die
  App“ steht als letzte Zeile in der zweiten Gruppe (so im Mockup abgestimmt).
- **Jede Zeile** ist ein Knopf mit Symbol-Kachel, Titel (fett), Zustandszeile (grau) und `›`.
- **Einstieg** bleibt der Knopf „Einstellungen“ unten in der Statusleiste.
- Breit (über 600 px) bleibt unten „Schließen“ wie heute; schmal schließt ‹ in der Kopfzeile.

### Unterseiten

Nur umsortiert, nichts entfällt. Jede Unterseite hat dieselbe Kopfzeile (‹ und Titel) und einen
scrollenden Körper wie die Übersicht.

| Unterseite | Inhalt (in dieser Reihenfolge) |
|---|---|
| **Benachrichtigungen** | Schalter „Erinnerungen auf diesem Handy“, Statuszeile, ggf. Hinweis-Kasten „Desktop sendet noch keine Erinnerungen“, „Testbenachrichtigung senden“, Satz zum Relay mit Link „Datenschutzhinweise“ |
| **Bedienung** | „Notizen in der Wochenliste“ (nur mit `meta.slot_notes`, wie heute), „Wischen auf den Zeitfeldern“ mit Erklärsatz |
| **Sicherheit & Speicher** | App-Sperre (Schalter, Frist, Hinweise; nicht verfügbar: nur der Hinweis, wie heute), dauerhafter Speicher: Zustand und, wenn nicht dauerhaft, der Hinweis-Kasten mit „Dauerhaft sichern“ (`storageNotice`) |
| **Kategorien** | wie der heutige Reiter, mit der Leiste „Änderungen nicht gespeichert“ |
| **Verbindung** | Statuskarte, ggf. Hinweis „Desktop-App ist älter“ (`desktopHint`), bei Relay-Abgleich der Satz zum Relay mit Datenschutz-Link, „QR neu scannen / Neu koppeln“, eingeklappt „Technische Details“ (Desktop-Version, Plattform, Adresse, dauerhafter Speicher, Verlauf mit „Auf 90 Tage zurücksetzen“), unten der Abschnitt „Trennen“ |
| **Über die App** | ggf. Hinweis-Kasten „Neue Version verfügbar“ mit „Jetzt neu laden“, Version der Handy-App, Update-Zustand, „Nach Updates suchen“, Schalter „Updates automatisch einspielen“, Abschnitt „Probleme“ mit „Reparieren“ (samt Erklärsatz) und der Zeile „Debug-Protokoll ›“, Link „Datenschutzhinweise“ |
| **Debug-Protokoll** | der heutige Reiter „Debug“, als dritte Ebene aus „Über die App“; lädt beim Öffnen |

### Hinweise: Regel

Ein Hinweis steht **auf der Unterseite, die er betrifft**, als Kasten (`.hint warn` bzw. `.hint info`). Die
Übersicht zeigt dafür nur einen **Punkt an der Symbol-Kachel** und **färbt die Zustandszeile**: gelb
(`--warn`) heißt „hier ist etwas zu tun“, blau (das `info`-Blau `#60a5fa`, als Token anzulegen) heißt „neue
Version bereit“. Die Hinweise oben in der Wochenansicht (`hintsModel`) bleiben unverändert.

Der Kasten „Desktop sendet noch keine Erinnerungen“ ist neu: heute hängt `pushModel` den Satz an `text` an.
`pushModel` liefert ihn dafür getrennt (etwa `hint`), und der Vergleich in `pushSection`/`watchPush` prüft ihn
mit, sonst zöge der Kasten bei einem Wechsel im Hintergrund nicht nach.

### Zustandszeilen

| Zeile | Normal (grau) | Gelb mit Punkt | Blau mit Punkt |
|---|---|---|---|
| Benachrichtigungen | „An“, „Aus“, „Im Browser gesperrt“, „Nicht unterstützt“ | Abo abgelaufen (`needs_resubscribe`); an, aber der Desktop sendet keinen `reminders`-Block („An · Desktop sendet noch keine“); an mit Fehler des Relays | – |
| Bedienung | „Notizen: Eigene Zeile · Wischen 15 min“; ohne `slot_notes` nur der Wisch-Teil; Schrittweite 0 heißt „Wischen aus“ | – | – |
| Sicherheit & Speicher | „Sperre an“ bzw. „Sperre aus“ bzw. „Sperre nicht verfügbar“ · „Speicher dauerhaft“ (unbekannt: Teil entfällt) | Speicher nicht dauerhaft (`persistent === false`) | – |
| Kategorien | „3 Kategorien“ bzw. „Keine Kategorien“; ohne `settings_writable` dazu „nur am Desktop änderbar“ | vom Desktop abgelehnt (`categories_edit.error`) | – |
| Verbindung | „Büro-PC · im WLAN“ bzw. „· über Relay“ | Desktop-App älter (`desktopHint` nicht leer): „Desktop-App veraltet“ | – |
| Über die App | Kennung der Handy-App · Kurzform des Update-Zustands („aktuell“, „nicht geprüft“, „Suche fehlgeschlagen“ …) | – | neue Version wartet: „Neue Version bereit“ |

Die Statuskarte zeigt wie heute „● Verbunden“ bzw. „● Offline“. *Meine Ergänzung:* ist der letzte Abgleich
gescheitert (`lastError`), steht dort gelb „● Abgleich fehlgeschlagen“; der volle Text bleibt in der Woche.

Die Zeilen entstehen in einem **reinen Modell** (Vorschlag: `settingsOverview(...)` in `view-model.js`,
DOM-frei und in `test/view-model.test.js` getestet), das je Zeile `id`, `title`, `status` und `attention`
(`'warn'`, `'info'` oder `null`) liefert.

### Symbole

- **Einfarbige Kacheln** (im Mockup als Variante 2 abgestimmt): Kachel im Blau der Wochenend-Tage
  (`--weekend`, `#0f3460`), Linien-Symbol hell (Mockup: `#c9d3ee`, als Token anzulegen, ≥ 3:1 gegen die
  Kachel). Kein Emoji: Emojis sehen auf Android, iOS und Windows verschieden aus.
- **Linien-Symbole als Inline-SVG** (24er Raster, Strichstärke 2, runde Enden), gebaut über
  `createElementNS`: Glocke (Benachrichtigungen), Schieberegler (Bedienung), Schloss (Sicherheit & Speicher),
  Etikett (Kategorien), Monitor mit Handy (Verbindung), Info-Kreis (Über die App). Die Formen aus dem
  Mockup (`viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`):

  | Symbol | Elemente |
  |---|---|
  | Glocke | `path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"`, `path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"` |
  | Schieberegler | `path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"` |
  | Schloss | `rect x=3 y=11 width=18 height=11 rx=2`, `path d="M7 11V7a5 5 0 0 1 10 0v4"` |
  | Etikett | `path d="M12.6 2.6A2 2 0 0 0 11.2 2H4a2 2 0 0 0-2 2v7.2a2 2 0 0 0 .6 1.4l8.7 8.7a2.4 2.4 0 0 0 3.4 0l6.6-6.6a2.4 2.4 0 0 0 0-3.4z"`, `circle cx=7.5 cy=7.5 r=1.2` |
  | Monitor mit Handy | `path d="M18 8V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h8"`, `path d="M7 19h5M10 15v4"`, `rect x=16 y=11 width=6 height=10 rx=1.5` |
  | Info-Kreis | `circle cx=12 cy=12 r=10`, `path d="M12 16v-4M12 8h.01"` |
- Symbole sind Schmuck: `aria-hidden="true"`, die Zeile wird über Titel und Zustand vorgelesen.
- Der Punkt sitzt oben rechts an der Kachel, mit einem Ring in der Farbe der Zeile, damit er sich abhebt.

### Navigation

- **Unterseite öffnen:** Antippen einer Zeile öffnet die Unterseite über `openDialog` (Verlaufseintrag).
- **Zurück:** ‹ und die Zurück-Geste schließen die oberste Seite: Debug → Über die App → Übersicht → Woche.
- **Breit (über 600 px):** Übersicht und Unterseiten haben dieselbe feste Breite und Höhe (Vorschlag
  `min(640px, 90vh)`, der Körper scrollt), damit die Unterseite die Übersicht genau abdeckt; ihr `::backdrop`
  ist durchsichtig, damit der Hintergrund nicht doppelt abdunkelt. Leerraum unter einer kurzen Seite wird
  dafür hingenommen. *(meine Entscheidung)*
- **Bedienelement zum Zurück:** Auf Unterseiten ist ‹ in der Kopfzeile **immer** sichtbar, auch breit (ein
  Tablet hat kein Escape); unten steht dort kein „Schließen“. Die Übersicht bleibt wie heute: schmal ‹, breit
  „Schließen“ unten. *(meine Entscheidung)*
- **Nach dem Zurückkommen** baut die Übersicht ihre Zeilen aus dem aktuellen Zustand neu (ein Umschalten auf
  der Unterseite steht danach in der Zeile). Ändert sich der Push-Zustand im Hintergrund, ziehen die offene
  Unterseite (wie heute über `watchPush`) **und** die Zeile der Übersicht nach.
- **Kategorien:** Die Nachfrage „Änderungen verwerfen?“ wandert von der Übersicht auf die Unterseite
  „Kategorien“ (‹, Zurück-Geste, Escape). Die Übersicht selbst hat nichts Ungespeichertes mehr.
- **Sperre halb eingeschaltet:** Ist der Passkey angelegt, aber „Entsperrung prüfen“ noch offen, fragt die
  Unterseite „Sicherheit & Speicher“ beim Verlassen nach („Sperre nicht eingeschaltet. Trotzdem zurück?“),
  nach demselben Muster wie die Kategorien. Heute geht dieser Zwischenstand beim Schließen der Einstellungen
  still verloren; mit einem natürlichen „Zurück“ würde das häufiger. *(meine Entscheidung)*
- **Aktionen, die die Einstellungen verlassen** („Neu koppeln“, „Trennen und lokale Daten löschen“,
  „Auf 90 Tage zurücksetzen“), schließen Unterseite **und** Übersicht und führen dann aus, wie heute
  `closeThen`. Der Verlauf muss danach stimmen (je geschlossenem Dialog ein `history.back()`).
- **Neuladen** („Jetzt neu laden“, „Reparieren“): heute lädt die Seite bei offenem Dialog neu, und ein toter
  Verlaufseintrag bleibt stehen (bekannte Grenze, s. „Zurück-Geste und Vollbild-Einstellungen“). Mit Übersicht
  und „Über die App“ wären es zwei. Ziel: vor dem Neuladen alle Dialoge schließen und das Neuladen erst nach
  dem letzten `popstate` auslösen. Gelingt das nicht verlässlich, bleibt es bei der Grenze, dann mit zwei
  Einträgen, und sie wird so dokumentiert. *(meine Entscheidung)*
- **Fokus:** Beim Zurückkommen landet der Fokus auf der Zeile, von der aus die Unterseite geöffnet wurde.
- **Kein Direkt-Öffnen einer Unterseite.** `openSettings` verliert den Parameter des Reiters (heute ruft ihn
  niemand mit Wert auf). Zwei Dialoge in einer Geste zu öffnen könnte Chrome (CloseWatcher) zu einer Gruppe
  zusammenfassen, und die Zurück-Taste schlösse dann beide. Wer später einen Hinweis direkt zu einer
  Unterseite führen will, prüft das auf Android. *(meine Entscheidung)*

## Texte außerhalb der PWA, die die alten Reiter nennen

| Stelle | Neu |
|---|---|
| `src/dialogs/settings_dialog/tab_rules.py::phone_hint` „(Einstellungen → Verbindung)“ | „(Einstellungen → Benachrichtigungen)“ |
| `docs/datenschutz.md` (Trennen unter Verbindung, „Einstellungen › Debug“, Reiter „Debug“) | „Einstellungen › Verbindung“ bleibt für Trennen richtig; Debug wird „Einstellungen › Über die App › Debug-Protokoll“. Danach `scripts/privacy_fixtures.py` laufen lassen |
| `README.md`: Datenschutz-Link (Z. 88), Wochen-Absatz mit „Zeiten verschieben“ und der Aufzählung der vier Reiter (Z. 460), App-Sperre, Debug, Trennen (Z. 468–472), Push-Schalter und Testbenachrichtigung (Z. 474), Badge-Text „Einstellungen → Updates“, Alt-Text des Screenshots | neue Pfade; `tests/test_readme_pwa_badge.py` prüft „Einstellungen → Updates“ und zieht mit |
| `SECURITY.md` („Einstellungen → Updates („Handy-App“)“) | „Einstellungen → Über die App“ |
| `docs/known-limitations.md` (Updates Z. 591, Sperre Z. 680, Datenschutz-Link Z. 754) | neue Pfade |
| `docs/screenshots/README.md` (Tabelle Z. 23, Desktop-Name „im Reiter Verbindung“ Z. 96) | neue Bilder und Pfade |
| `pwa/messages.js` `TOO_LARGE_ANSWER`, `DESKTOP_SILENT`, Zeitüberschreitung („Einstellungen → Verbindung“ für Verlauf bzw. Neu koppeln) | bleiben richtig, beides steht weiter unter Verbindung |
| Kommentare und Docstrings in `pwa/*.js`, die „Reiter …“ sagen | auf die Unterseite umstellen |
| `pwa/CLAUDE.md`: „Einstellungen und Kategorien“, „Einstellungen › Verbindung (#461)“, „Zurück-Geste und Vollbild-Einstellungen“, Benachrichtigungen, Debug, Updates, „Entwickeln und prüfen“ (prüft „alle vier Reiter“) | neu beschreiben |
| Screenshots: `handy-verbindung-v1.30.0.png`, `handy-kategorien-v1.30.0.png` (zeigen die Reiter) | ersetzen durch die Übersicht und die Seite „Kategorien“ (`…-v--VERSION--.png`, Regeln in `docs/screenshots/README.md`); die README-Tabelle behält vier Zellen |

**Bekannte Lücke:** Der Desktop-Text in `phone_hint` kommt erst mit dem nächsten Desktop-Release beim Nutzer
an, die PWA sofort nach dem Merge. Bis dahin verweist ein älterer Desktop auf „Einstellungen → Verbindung“;
dort führt die Übersicht mit einem Tipp zu „Benachrichtigungen“. Hingenommen.

## Tests und Prüfung

- **Modell:** `settingsOverview` je Zeile und Zustand (Tabelle „Zustandszeilen“), auch Fremddaten (fehlende
  Meta-Felder werfen nicht).
- **Quelltext-Tests** (`test/layout.test.js`): die Reiter-Tests (Breite, Schrift unter 340 px, Anfangsfokus
  auf dem Reiter, `cancel` der Übersicht mit `cats.dirty()`) entfallen bzw. gehen auf die neue Struktur über:
  Unterseiten laufen über `openDialog`, die Kategorien-Seite und die halb eingeschaltete Sperre fragen beim
  `cancel`, ‹ ist auf Unterseiten auch breit sichtbar (der heutige Test auf `.settings-head .back { display:
  none; }` gilt nur noch für die Übersicht), Symbole über `createElementNS`, kein `innerHTML`. `test/push-wiring.test.js` hängt an `settingsDialog({` und
  `notifyPushWatchers` und zieht mit.
- **Kontrast:** Kachel, Symbol, Punkt-Ringe, gelbe und blaue Zustandszeile auf `--cell` in `surfaces()` von
  `test/contrast.test.js`.
- **Desktop:** `tests/` zu `phone_hint` und `test_readme_pwa_badge.py`; danach volle Suite, ruff, pyright.
- **Im Browser** gegen `scripts/pwa_devserver.py` (Fallen: `pwa/CLAUDE.md`, „Entwickeln und prüfen“):
  280, 320, 390, 1024 px und Querformat; Übersicht und jede Unterseite; Zurück-Geste Unterseite → Übersicht
  → Woche (`page.goBack()`, echte Klicks); Kategorien ändern und zurück → Nachfrage; „Neu koppeln“ aus
  „Verbindung“ schließt alles und der Verlauf stimmt; Push umschalten und zurück → Zeile aktualisiert;
  Hinweise (Update wartet, älterer Desktop, Speicher nicht dauerhaft) zeigen Punkt und Farbe.
  iOS bleibt ungeprüft, das gehört in die Grenzen.

## Dem Umsetzer überlassen

- Name und Ort des Modells und der Hilfsfunktion für SVG (`dom.js` oder `views.js`), ob ein eigenes Modul
  (dann `PRECACHE`).
- Genaue Kurzformen der Zustandszeilen, solange sie auf 280 px in eine oder zwei Zeilen passen.
- CSS im Einzelnen (Abstände, Größe der Kachel, Punkt), Fokus beim Öffnen einer Unterseite.
- Ob „Über die App“ die Desktop-Version zusätzlich nennt (im Mockup ja; sie steht ohnehin in Verbindung →
  Technische Details).
