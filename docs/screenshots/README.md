# Screenshots

Die Bilder in diesem Ordner werden vom [README](../../README.md) eingebunden.

**Namensschema: `<motiv>-v<version>.png`** — die Versionsnummer im Dateinamen
sagt, aus welchem Stand der App das Bild stammt (`src/version.py` zum Zeitpunkt
der Aufnahme). Ohne sie ließe sich später nicht mehr sagen, ob ein Bild die
aktuelle Oberfläche zeigt oder eine drei Releases alte.

| Datei | Motiv |
|-------|-------|
| `kalender-v1.30.1.png` | Monatsansicht (Hero-Bild) mit Krankheitstagen (Mi–Fr), Urlaub, violettem Punkt (Reservierung) und bernsteinfarbenem Punkt (Sende-Erinnerung) |
| `tagesdialog-v1.30.1.png` | Tages-Dialog: Ist-Zeit mit Notiz unter dem Slot, Reservierung, Erinnerung |
| `senden-v1.31.0.png` | Sende-Dialog mit Zeitraum- und Kategoriewahl, „Nach Kategorie“ und „Nach Notiz aufschlüsseln“ angehakt, darunter „Urlaub ausweisen“ und „Krankheit ausweisen“ |
| `bericht-v1.30.0.png` | Erzeugter PDF-Bericht, Seite 1 (Notizen in der Kategorie-Spalte) |
| `bericht-summe-v1.30.0.png` | Ausschnitt der letzten Berichtsseite: „Summe je Kategorie“, aufgeschlüsselt nach Notiz (die Tabelle steht nie auf Seite 1, xhtml2pdf hält jede Woche zusammen) |
| `einstellungen-v1.30.0.png` | Einstellungen, Tab „Arbeitszeit" mit „Slots eines Tages" und der Moduswahl der Standardzeiten |
| `konflikte-v1.30.0.png` | Konfliktdialog: zwei Karten, die sich nur in der Notiz unterscheiden, links die gruppierte Liste |
| `einstellungen-erinnerungen-v1.31.0.png` | Einstellungen, Tab „Erinnerungen" mit dem Abschnitt „Handy" |
| `einstellungen-mobil-v1.30.0.png` | Einstellungen, Tab „Mobil" mit einem gekoppelten Demo-Handy |
| `handy-woche-v1.30.0.png` | Handy-Web-App: Woche mit Notizen als eigene Zeile, heutigem Tag, Reservierung und „Noch ausstehend" |
| `handy-editor-v1.31.0.png` | Handy-Web-App: Tages-Editor, Reiter „Arbeitszeit" mit Notizfeld, aufgeklappter Liste und „Krank melden“; 390 × 1636 Pixel, damit der ganze Dialog im Bild steht |
| `handy-einstellungen-v1.31.0.png` | Handy-Web-App: Einstellungen als Übersicht (Zustandskarte, Gruppen „Dieses Handy“ mit „Check-in & Check-out“ und „Mit dem Desktop“, je Zeile der Zustand) |
| `handy-checkout-v1.31.0.png` | Handy-Web-App: Check-out-Dialog einer laufenden Schicht (Projekt seit 08:00, Ende jetzt, Pause, Notiz) über der Woche |
| `handy-kategorien-v1.31.0.png` | Handy-Web-App: Einstellungen → Kategorien |
| `handy-einrichtung-v1.30.0.png` | Handy-Web-App: Einrichtungs-Screen vor dem Koppeln (Chrome auf Android, User-Agent per CDP gesetzt) |

## Neue Screenshots aufnehmen

Veraltet ein Bild, wird es **nicht überschrieben**, sondern unter neuem Namen
hinzugefügt und die Referenz im README umgehängt; das alte Bild kann im selben
Zug gelöscht werden — die Historie steckt in git.

Aufgenommen wird meist **vor** dem Release, die Version steht dann noch nicht
fest. Der neue Name trägt deshalb an der Stelle der Versionsnummer denselben
Platzhalter wie die README-Marker (`--VERSION--`), ebenso jeder Verweis darauf.
Im Release-PR löst `python scripts/resolve_readme_version.py` beides auf —
benennt die Dateien um und zieht die Pfade in `README.md` und dieser Datei
nach; `--check` hält den Release-PR an, solange ein Platzhalter übrig ist.

Aufgenommen wird mit **Demo-Daten**, nie mit echten Nutzerdaten. Die legt
`scripts/demo_data.py` an — Max Mustermann, zwei Monate Arbeitszeit relativ
zu heute, Reservierungen, eine Folge Krankheitstage (Mi–Fr) und ein Urlaub im
laufenden Monat, SMTP-Konten und Webhooks, Adressen nur aus den Beispiel-Domains (`…@example.com`):

```
python scripts/demo_data.py          # in den Datenordner des Repo-Modus
python -m src.main
```

Die Daten liegen im Repo-Modus im Projekt-Root und sind alle gitignored; ein
zweiter Lauf bricht ab, `--force` ersetzt sie. Der Schlüsselbund des
Betriebssystems bleibt dabei unberührt (Details im Docstring des Skripts).

**Eigener Datenordner statt Projekt-Root.** Wer die echte Installation auf demselben
Rechner hat, nimmt besser einen eigenen Ordner: `ZEITERFASSUNG_DATA_DIR=<ordner>
python scripts/demo_data.py` und danach `ZEITERFASSUNG_DATA_DIR=<ordner> python -m src.main`.
Für den Tab „Mobil“ ein Demo-Handy in `mobile_devices.json` des Demo-Ordners anlegen
(`mobile_pairing.issue_device` + `MobileStore.save`, ohne den Server einzuschalten) und für
den Abschnitt „Handy“ in `settings.json` `mobile_push_enabled` setzen — nur im Demo-Ordner.
Was `demo_data.py` nicht anlegt, ergänzt ein kleines Skript im Demo-Ordner über die Stores:
Notizen an Slots (`Storage.save` mit `notiz`; Kundentermine und Montage im Büro), für heute
zwei Ist-Slots mit Notiz (Motiv des Tages-Dialogs), und für den Konfliktdialog drei Montage und
eine Einstellung, deren Konflikte `sync._merge_one` aus einem eigenen und einem zweiten Stand
(anderes Gerät, nur die Notiz verschieden) erzeugt und `ConflictsStore.save_all` ablegt; dazu
`device_id`, `device_name` samt `device_name_initialized` (sonst zieht die App den Hostnamen)
und `known_devices` mit dem zweiten Gerät. Das Kalender-Bild entsteht aus einer Kopie des
Ordners **ohne** `conflicts.json`: sonst tragen die Konflikt-Tage den orangen Rand, und der
Fenstertitel wird vor der Aufnahme auf „Zeiterfassung“ gesetzt (ohne Dev-Kennung).
Dialoge lassen sich ohne Mausklicks über ein kleines Skript öffnen, das `App._open_dialog`
bzw. `App._open_settings(initial_tab=…)` ruft und das Fenster aufnimmt (unter Wayland mit
`spectacle -b -n -a -o <datei>`, danach den transparenten Schattenrand mit
`convert … -channel A -threshold 98% +channel -trim +repage` abschneiden).

**Handy-Ansichten** entstehen im Browser am Rechner, nicht auf einem Handy:
`python scripts/pwa_devserver.py --reservations --api-port <frei>` startet die echte Handy-Instanz und die
Web-App, der ausgegebene Koppel-Link koppelt einen Chrome mit **390×844 Pixeln** Fenstergröße. Alle Bilder
sind 390 Pixel breit und zeigen den Zustand ohne Dialog-Animation (Playwright: `animations: 'disabled'`).
Der Koppel-Link braucht eine LAN-Adresse (die Web-App lehnt `127.0.0.1` ab); sie steht in keinem Bild.

Die Demo-Woche stammt nicht von `--seed-days` (das legt gleichförmige Ein-Stunden-Tage an), sondern von einem kleinen
Skript, das `pwa_devserver.running(...)` startet und mit `dev.storage.apply_merge(...)` Einträge für Montag bis
heute schreibt, Notizen unter `notes` am Eintrag (Mo `08:00–16:00` Projekt; Di zwei Slots Projekt/Intern; Mi Support;
Do `08:00–16:00`; heute `08:00–12:00` Projekt). Die Reservierung für heute (`13:00–17:00`, Support, 30 min Pause)
legt das Skript vorher mit `ReservationStore.save` in `reservations.json` des Datenordners, den der Dev-Server beim
Start liest. Heute sollte ein Werktag mit Ist-Zeit am Vormittag sein, damit „heute“ und „Noch ausstehend“ im Bild
stehen. Fällt heute auf Donnerstag oder Freitag, kurze Tage nehmen (wie oben): fünf volle Tage passen nicht in
844 Pixel, „Noch ausstehend“ läge dann hinter der Fußleiste.

Was sich beim Aufnehmen ändert, ohne dass es im Bild stehen soll:

- **Speicher-Hinweis:** der Test-Browser bekommt keinen dauerhaften Speicher, die Web-App zeigt dann ihre Warnung.
  Vor dem Laden `navigator.storage.persist` und `navigator.storage.persisted` auf „gewährt“ setzen (`page.addInitScript`),
  dann erscheint sie nicht, und die Übersicht der Einstellungen zeigt „Speicher dauerhaft“ ohne gelben Punkt.
- **App-Sperre:** ohne Plattform-Authenticator zeigt die Übersicht „Sperre nicht verfügbar“. Ein virtueller
  Authenticator vor dem Laden (CDP `WebAuthn.addVirtualAuthenticator` mit `transport: 'internal'` und
  `hasUserVerification`) macht daraus „Sperre aus“ wie auf einem Handy mit Bildschirmsperre.
- **Build-Kennung:** der Dev-Server stempelt `dev-<Hash>`; in der Zeile „Über die App“ der Übersicht vor der Aufnahme
  durch die Kennung ersetzen, die `scripts/pwa_stamp.py` für den aufgenommenen Stand bildet (`N/X.Y.Z (sha)`).
- **Scrollleiste:** `html { scrollbar-gutter: stable }` hält in einem Desktop-Browser rechts 15 Pixel frei, die
  Kopfzeile der Einstellungen endet dann vor dem Bildrand. Ein Browser-Kontext mit `isMobile: true` (überlagernde
  Leisten wie am Handy) vermeidet das.
- **Check-in & Check-out:** mit ausgeschalteten Benachrichtigungen trägt die Zeile in der Übersicht einen blauen
  Hinweispunkt („Erinnerungen brauchen Benachrichtigungen“). Für die Übersicht beide Erinnerungen auf „Aus“ stellen.
- **Uhrzeit:** Motive zu einer bestimmten Tageszeit (der Check-out mitten am Tag) brauchen dieselbe vorgestellte Uhr auf
  beiden Seiten, sonst lehnt der Desktop den Abgleich ab („Uhr weicht ab“, mehr als 15 Minuten). Im Aufnahme-Skript
  vor `pwa_devserver.running(...)` `mobile_routes.MobileContext` durch `functools.partial(..., now=…, today=…)` mit
  demselben Versatz ersetzen, im Browser vor dem Laden `page.clock.install({ time })`.
- **Mobil-Darstellung im Playwright-MCP:** dessen Browser-Kontext lässt sich nicht mit `isMobile` neu anlegen. Dieselbe
  Wirkung (überlagernde Scrollleiste) hat CDP `Emulation.setDeviceMetricsOverride` mit `mobile: true`; die Einstellung
  geht zwischen zwei Aufrufen verloren und gehört in denselben Aufruf wie die Aufnahme.
- **Fokusrahmen:** ein Dialog setzt beim Öffnen den Fokus auf den ersten Knopf, im Bild steht dann ein gelber
  Rahmen. Per eingeschleustem CSS ausblenden (`:focus, :focus-visible { outline: none !important }`); `blur()` am
  fokussierten Knopf lässt den Screenshot in Playwright hängen.
- **Desktop-Name:** der Dev-Server nennt den Desktop „Desktop (Dev)“; in der Übersicht (Statuskarte und Zeile „Verbindung“) vor der Aufnahme durch
  „Arbeitsrechner“ ersetzen. Die LAN-Adresse steht nur unter „Technische Details“ (eingeklappt, also nicht im Bild);
  wer sie aufklappt, ersetzt sie durch eine Beispiel-Adresse.
- **Service Worker:** Worker und Caches vor dem Koppeln abmelden/leeren, sonst zeigt der Browser eine ältere Fassung der Seite.

Den Kopplungscode zeigt kein Bild.
