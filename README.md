<h1>
  <img src="assets/app-icon.png" alt="" height="32" align="bottom">
  Zeiterfassung
</h1>

> [!NOTE]
> **Hier wird die Zeiterfassung weiterentwickelt.** Bis einschließlich `1.21.0`
> lag das Projekt unter
> [margenheld/Zeiterfassung](https://github.com/margenheld/Zeiterfassung); dort
> bleiben die älteren Releases samt Downloads und die Issue-Historie dauerhaft
> erreichbar.
>
> **Wer noch eine Version vor `1.21.0` nutzt, aktualisiert einmalig über das
> alte Repository** — ab `1.21.0` meldet die App neue Versionen automatisch von
> hier. Neue Releases erscheinen ausschließlich in diesem Repository.

Desktop-App zur Erfassung von Arbeitszeiten: im Kern Kalenderansicht und PDF-Bericht, dazu optional Versand per Gmail, SMTP oder Webhook, Sync zwischen mehreren Geräten über Google Drive und ein Abgleich mit dem Google Kalender.

[![Release](https://img.shields.io/github/v/release/Xveyn/Zeiterfassung?label=Release&color=success&logo=github)](https://github.com/Xveyn/Zeiterfassung/releases/latest) ![Python](https://img.shields.io/badge/Python-3.12+-blue) ![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

![Monatsansicht der Zeiterfassung mit erfassten Arbeitszeiten, Krankheitstagen, Urlaub und den Punkten für Reservierung und Sende-Erinnerung](docs/screenshots/kalender-v1.30.1.png)

<sub>Aus welcher Version ein Screenshot stammt, steht in seinem Dateinamen (`…-v<version>.png`), siehe [`docs/screenshots/`](docs/screenshots/).</sub>

## Inhalt

[Features](#features) · [Installation](#installation) ·
[Gmail API](#gmail-api-einrichten) · [SMTP](#e-mail-versand-ohne-google-smtp) · [Multi-Device-Sync](#multi-device-sync-einrichten-optional) ·
[Google-Kalender](#google-kalender-für-reservierungen-einrichten-optional) ·
[Lokale API](#lokale-http-api-optional) · [Handy-Erfassung](#handy-erfassung-optional) ·
[Einstellungen](#einstellungen) · [Plattform-Kompatibilität](#plattform-kompatibilität) ·
[Datenspeicherung](#datenspeicherung) · [Entfernen](#vollständig-entfernen) · [Mitentwickeln](#mitentwickeln) · [Lizenz](#lizenz)

## Features

<sub>Diese Seite beschreibt den Stand auf `master`. *(ab X.Y.Z)* nennt die Version, mit der ein Feature erscheint — liegt sie über dem [neuesten Release](https://github.com/Xveyn/Zeiterfassung/releases/latest), ist es fertig, aber noch nicht ausgeliefert. Steht dort statt einer Zahl `--VERSION--`, ist das Feature fertig, aber die Release-Version noch nicht festgelegt. Was die installierte Version kann, steht im [CHANGELOG](CHANGELOG.md).</sub>

### Zeiten erfassen

- **Kalenderansicht** — Monats- und Wochenansicht mit Tageseinträgen (Start, Ende, Pause) und Netto-Stunden je Tag; Stunden durchgehend in Stunden/Minuten statt dezimal
- **Kategorien** — Mehrere Zeitblöcke pro Tag mit eigenen Kategorien; Standard-Start/-Ende pro Kategorie, optional pro Wochentag
- **Reservierungen & Google-Kalender** — Zukünftige Arbeitszeiten pro Tag reservieren (in den Einstellungen einschaltbar, auch ohne Google, eigenes Konzept neben den Ist-Zeiten, im Kalender als violetter Eck-Punkt markiert, mit Sende-Erinnerung zusätzlich ein bernsteinfarbener; Reservierungen tragen eine Pause, die der Tages-Dialog zeigt und die im Kalender-Termin nicht abgezogen wird); optionaler Abgleich mit einem wählbaren Google Kalender
- **Reservierungs-Erinnerungen** — Optionale Toast-Benachrichtigung, wenn ein für heute reservierter Slot fällig wird und noch keine Ist-Zeit erfasst ist (konfigurierbare Vorlaufzeit); auf Wunsch zusätzlich als Push aufs Handy, auch wenn der Rechner aus ist, siehe [Handy-Erfassung](#handy-erfassung-optional)
- **Urlaub** — Urlaubszeiträume als Einheit eintragen (Name, Von/Bis, Stunden pro Tag oder Gesamtstunden auf die Arbeitstage verteilt); im Kalender ein durchgehender türkiser Block über Wochenenden und Feiertage hinweg, einzelne Tage nachträglich anpassbar (halbe Urlaubstage). Urlaub und Arbeitszeit schließen sich am selben Tag aus — ein Urlaubstag nimmt keine Arbeitszeit an, und ein Urlaub lässt sich nicht über bereits erfasste Tage legen. Die Stundenzeile in der Kalenderzelle („4:00 h") lässt sich im Dialog „Urlaub verwalten" abschalten — der Zeitraum bleibt dann als Block mit „Urlaub" stehen, die Stunden stehen weiterhin im Tooltip. Optional als Ganztags-Termine im Google Kalender — im Dialog „Urlaub verwalten" ein- und ausschaltbar; beim Ausschalten räumt die App ihre Termine auf Wunsch wieder weg. Gerätelokal — Urlaub reist **nicht** über den Drive-Sync mit
- **Krankheitstage** *(ab 1.30.0)* — Krankheit als Zeitraum eintragen (Einstellungen → Arbeitszeit → „Krankheit verwalten“ oder „Krank melden“ im Tages-Dialog); die Stunden je Tag schlägt die App aus der Standardzeit des Wochentags oder dem Durchschnitt der letzten drei Monate vor. Im Kalender eigene Farbe, die über Urlaub, Feiertag und Wochenende gewinnt; ein Urlaub lässt sich nicht über Krankheitstage legen. Rechtsklick löscht den ganzen Zeitraum. Auch am Handy (Web-App) lässt sich Krankheit melden, anzeigen und entfernen; zwischen den Geräten gleicht sie sich ab.
- **Feiertage** — Feiertage des gewählten Bundeslands sind im Kalender markiert und werden beim Anlegen eines Eintrags nachgefragt
- **Nur Werktage** — Optional lässt sich das Wochenende komplett deaktivieren: Sa/So verschwinden aus Kalender, Standardzeiten, Bericht, Mailversand und PDF-Export. Vorhandene Wochenend-Einträge bleiben gespeichert und sind sofort wieder da, wenn die Einstellung zurückgenommen wird
- **Notiz am Slot** — Optionale, einzeilige Notiz je Zeitblock, die eine Kategorie verfeinert (Kategorie „Montage“, Notiz „Kunde Mustermann“), mit Vorschlägen aus bereits benutzten Notizen. Erscheint in Tooltip, Bericht und Webhook; der Bericht kann die Summe je Kategorie zusätzlich je Notiz aufschlüsseln. Reist mit Drive-Sync und Handy-Abgleich, beim Teilen bleibt sie zurück
- **Reihenfolge der Slots** — Die Slots eines Tages stehen standardmäßig chronologisch; in Einstellungen → Arbeitszeit lässt sich stattdessen nach Kategorie sortieren oder eine eigene Reihenfolge festlegen (Pfeile im Tages-Dialog). Gilt für Kalender, Tages-Dialog, Bericht und Handy-App und wird zwischen den Geräten synchronisiert. Auch die Kategorien selbst lassen sich im Kategorien-Dialog mit Pfeilen sortieren; die Reihenfolge gilt in der Auswahl überall
- **Stundenlohn** — Optional: der Kalender zeigt neben der Stundensumme den Betrag; nur für dich sichtbar, im Bericht steht er nicht
- **Wochenstunden-Limit** — Optionales Werkstudenten-Limit über einen konfigurierbaren Zeitraum mit Warnung beim Überschreiten
- **Pausenpflicht-Warnung** — Hinweis beim Speichern, wenn die eingetragene Pause die gesetzliche Mindestpause nach § 4 ArbZG unterschreitet (30 Min ab >6 h, 45 Min ab >9 h); standardmäßig aktiv, abschaltbar. Grobe Näherung, keine rechtliche Bewertung

![Tages-Dialog mit Arbeitszeit samt Notiz, Reservierung und Erinnerung](docs/screenshots/tagesdialog-v1.30.1.png)

*Ein Tag im Detail: erfasste Ist-Zeit, geplante Reservierung und die Erinnerung ans Verschicken. Linksklick auf einen Kalendertag öffnet den Dialog; gelöscht wird im Kalender selbst (Rechtsklick, unter macOS über das ✕ in der Tageszelle).*

### Berichten & verschicken

- **PDF-Report** — Automatische Generierung als druckfreundliches PDF, gruppiert pro ISO-Kalenderwoche; Kategorie-Aufschlüsselung optional
- **E-Mail-Versand** — HTML-E-Mail mit PDF-Anhang über Gmail API (OAuth2)
- **SMTP-Versand** — Berichte über einen eigenen Mail-Server statt über die Gmail-API verschicken; mehrere Konten mit je eigenem Empfänger möglich, im Sende-Dialog einzeln anwählbar (die Ziele stehen dort nach Kanal gruppiert: Gmail, SMTP, Webhooks)
- **Webhook-Versand** — Der Bericht lässt sich zusätzlich zur E-Mail an konfigurierbare HTTP-Endpunkte senden (JSON und/oder PDF, optional mit Token oder HMAC-Signatur); gerätelokal konfiguriert
- **PDF-Export** — Bericht für einen frei gewählten Zeitraum direkt als PDF lokal speichern (ohne Mail-Versand)
- **Urlaub im Bericht** — Optionales Häkchen „Urlaub ausweisen“: der Bericht bekommt einen eigenen Urlaubs-Block je Zeitraum und die Zeile „Zu vergüten gesamt“. „Gesamt“ bleibt die reine Ist-Zeit. Liegt an einem Tag ausnahmsweise doch beides — Urlaub *und* erfasste Arbeitszeit, etwa nach einem Import oder einem Sync vom Zweitgerät —, zählt der Tag nicht doppelt: der Urlaub wird dort um die erfassten Stunden gekürzt, und eine Zeile im Sende-/Export-Dialog sowie eine Fußnote im Bericht sagen, an welchem Tag das passiert ist
- **Krankheit im Bericht** *(ab 1.30.0)* — Optionales Häkchen „Krankheit ausweisen“ für Bericht, PDF und Webhook (es erscheint, sobald ein Krankheitstag mit Stunden eingetragen ist): der Bericht bekommt einen eigenen Krankheits-Block, „Zu vergüten gesamt“ zählt die Krankheitsstunden mit, und das Webhook-Dokument trägt sie zusätzlich (`sick`, `sick_minutes`). Liegt Urlaub auf einem Krankheitstag, zählt dort nur die Krankheit. Ohne das Häkchen bleiben Bericht, PDF und Webhook unverändert
- **Zeitraumwahl** — Flexibler Datumsbereich für Reports, mit Filter auf einzelne Kategorien
- **Sende-Erinnerung** — Optionale Toast-Erinnerung, die Arbeitszeiten zu verschicken: monatlich an einem frei wählbaren Tag (auf Wunsch von Wochenenden und Feiertagen weg verschoben) und/oder tagesbezogen, wenn ein dafür markierter Reservierungs-Slot ausläuft. Der Sende-Dialog schlägt den Zeitraum seit der letzten Erinnerung vor
- **Teilen & Importieren** — Eigene Arbeitszeiten als JSON-Anhang per Mail an eine zweite Person teilen — wahlweise über Gmail oder ein SMTP-Konto, dessen hinterlegter Empfänger dann vorbelegt und überschreibbar ist; der Empfänger importiert sie mit Zeitraum-Filter und drei Konflikt-Modi (alles importieren / alles lokal / pro Tag entscheiden)

![Sende-Dialog mit Zeitraum- und Kategorieauswahl, Aufschlüsselung nach Kategorie und Notiz](docs/screenshots/senden-v1.31.0.png)

*Der Sende-Dialog: Zeitraum, Kategorie-Filter und die Gesamtstunden vor dem Absenden.*

![Erzeugter PDF-Bericht, Notizen in der Kategorie-Spalte](docs/screenshots/bericht-v1.30.0.png)

![Summe je Kategorie im PDF-Bericht, aufgeschlüsselt nach Notiz](docs/screenshots/bericht-summe-v1.30.0.png)

*Der erzeugte PDF-Bericht — pro ISO-Kalenderwoche gruppiert, mit Tages- und Wochensummen.*

### App & Umgebung

- **Multi-Device-Sync** — Optionale Synchronisation von Zeiteinträgen, Mail-Vorlagen, Kategorien und einigen Einstellungen über Google Drive (`appDataFolder`), inklusive Konflikt-Auflösung wenn dasselbe Datum offline auf mehreren Geräten bearbeitet wurde — per Linksklick direkt auf den betroffenen Kalendertag oder gesammelt in den Einstellungen
- **Einstellungen** — In Tabs gegliedert (Arbeitszeit / Erinnerungen / Versand / Google / API / Mobil / App / Updates); Standardzeiten (allgemein oder je Wochentag) und Pause, Erinnerungen, E-Mail-Vorlagen mit Platzhaltern, Empfänger, SMTP-Konten und Webhooks, Update-Einstellungen
- **Lokale HTTP-API** — Optional (Standard: aus): ein Server nur auf `127.0.0.1`, über den Skripte, Taskplaner oder andere Programme auf diesem Rechner deine Zeiten lesen und eintragen können — nur mit Token (Einstellungen → API), nie aus dem Browser; siehe [Lokale HTTP-API](#lokale-http-api-optional)
- **Handy-Erfassung** — Optional (Standard: aus): Zeiten unterwegs auf dem Handy nachtragen — auch ohne Verbindung — und im selben WLAN mit der App abgleichen. Läuft als Web-App (PWA) im Browser des Handys, gekoppelt per QR-Code; keine App-Installation aus einem Store. Im WLAN gleicht Chrome auf Android ab; für iPhone und iPad läuft der Abgleich **über einen Relay im Internet**, weil Safari den Zugriff auf eine Adresse im WLAN sperrt (dort der einzige Weg; Firefox geht denselben Weg, auf Android geprüft). Beide Wege sind **Ende-zu-Ende verschlüsselt**, die Desktop-App muss laufen; siehe [Handy-Erfassung](#handy-erfassung-optional)
- **Schutz vor beschädigten Zeitdaten** — Ist die Zeitdatei beschädigt (Handbearbeitung, fremder Sync), repariert die App sie beim Start: Unbrauchbares wird verworfen, vorher liegt eine Kopie als `zeiterfassung.json.corrupt-<Zeitstempel>` daneben (die letzten fünf bleiben), und ein einmaliger Hinweis sagt, was passiert ist und wo die Kopie liegt
- **Autostart & Einzelinstanz** — Optionaler minimierter Start bei Anmeldung (Windows, macOS, Linux); es läuft immer nur eine Instanz — ein zweiter Start holt das vorhandene Fenster nach vorn
- **Infobereich (Tray)** — Auf Wunsch minimiert die App beim Schließen in den Infobereich und läuft dort weiter (Windows und Linux; unter macOS noch nicht freigeschaltet)
- **Immer im Vordergrund** — Optional bleibt das Hauptfenster über anderen Fenstern
- **Datenschutzhinweise** — Einstellungen → App → „Datenschutzhinweise“ zeigt, was die Handy-Erfassung über den Relay weitergibt und wo es liegt; dieselben Hinweise erreicht die Web-App über den Link „Datenschutzhinweise“ auf der Koppel-Seite und unter Einstellungen → Benachrichtigungen und Über die App. Quelle: [`docs/datenschutz.md`](docs/datenschutz.md)
- **Entfernen aus der App** — Unter macOS und Linux räumt „Zeiterfassung entfernen“ (Einstellungen → App) Schlüsselbund, Zugangsdaten, Autostart und Menüeintrag ab und löscht am Relay die Boxen und Push-Geräte gekoppelter Handys, auf Wunsch auch Zeiten und Einstellungen; die Programmdatei löschst du danach selbst
- **Update-Check** — Konfigurierbare Hintergrund-Prüfung auf neue Releases; Updates-Tab mit manuellem Check, Changelog und Direkt-Download, bei aktivem Tray als einmaliger Toast statt Banner. Läuft die App im Infobereich, stößt **„Nach Updates suchen"** im Tray-Menü die Prüfung direkt an — das Ergebnis kommt als Toast, auch wenn alles aktuell ist. Optional lassen sich auch Vorabversionen (Pre-Releases) anbieten — Testbuilds vor dem echten Release
- **Update aus der App** — Unter Windows und Linux lädt die App ein Update selbst, prüft es gegen die Prüfsummen des Releases und installiert es; auf Wunsch automatisch beim nächsten Beenden. Unter macOS öffnet der Knopf weiterhin den Download im Browser
- **Dark Mode UI** — Modernes dunkles Design, für alle Dialoge einheitlich
- **UI-Skalierung** — Stufenloser Skalierungsfaktor für die Oberfläche (gerätelokal). Unter Windows und Linux folgt die App zusätzlich der Anzeigeskalierung des Systems — unter Windows bleibt sie dabei scharf, unter Linux ist sie auf skalierten X11-Desktops nicht mehr winzig; der Faktor gilt dann obendrauf. Wechselst du unter Linux den Monitor und ändert sich dabei die Skalierung des Desktops, weist ein Banner „Skalierung passt nicht zum Monitor“ mit „Neu starten“ darauf hin; auf Wunsch startet die App selbst neu
- **Cross-Platform-Installer** — Per PyInstaller gebaut, als Setup-Exe (Windows), DMG (macOS) und AppImage (Linux) paketierbar

![Einstellungs-Dialog, Tab Arbeitszeit mit der Reihenfolge der Slots](docs/screenshots/einstellungen-v1.30.0.png)

*Die Einstellungen, hier der Tab „Arbeitszeit" mit Standardzeiten, Pausenpflicht und Werkstudenten-Limit.*

![Einstellungs-Dialog, Tab Erinnerungen mit dem Abschnitt Handy](docs/screenshots/einstellungen-erinnerungen-v1.31.0.png)

*Tab „Erinnerungen“: Toast am Rechner, Erinnerung ans Verschicken und, mit eingeschalteter Handy-Erfassung, der Abschnitt „Handy“ für Push-Erinnerungen aufs Handy. Screenshots stammen aus Demo-Daten.*

## Installation

Vorgefertigte Installer für alle drei Plattformen gibt es unter [Releases](../../releases):

**Windows**
Lade `Zeiterfassung_Setup.exe` und führe den Installer aus. App installiert nach `%LOCALAPPDATA%\Programs\Zeiterfassung\`.

**macOS** (Apple Silicon)
Lade `Zeiterfassung-<ver>-arm64.dmg` herunter. Öffne das DMG und ziehe die App in den Applications-Ordner. Beim ersten Start: Rechtsklick auf die App → „Öffnen" (Gatekeeper-Warnung bestätigen), oder im Terminal:

```bash
xattr -dr com.apple.quarantine /Applications/Zeiterfassung.app
```

Der Build ist nicht signiert — dieser Schritt ist einmalig nötig.

> **Hinweis:** Die macOS-Version wird derzeit nicht von Hand getestet, weil kein Mac zur Verfügung steht (s. [Plattform-Kompatibilität](#plattform-kompatibilität)).

**Linux**
Lade `Zeiterfassung-<ver>-x86_64.AppImage` herunter:

```bash
chmod +x Zeiterfassung-<ver>-x86_64.AppImage
./Zeiterfassung-<ver>-x86_64.AppImage
```

Voraussetzungen: FUSE (`fusermount3` aus dem Paket `fuse3`, auf den meisten Desktops schon vorhanden; sonst `sudo apt install fuse3` unter Debian/Ubuntu) und glibc 2.39 oder neuer (etwa Ubuntu 24.04, Debian 13); die AppImage wird auf Ubuntu 24.04 gebaut. Versionen bis 1.31.2 brauchen zusätzlich `libfuse2` (`sudo apt install libfuse2`). Neuere starten nicht, wenn AppImageLauncher 2.2.0 installiert ist ([Ausweg](docs/known-limitations.md#linux-appimagelauncher-220-verhindert-den-start)).

Beim ersten Start legt die App einen Eintrag im Anwendungsmenü an
(`~/.local/share/applications/Zeiterfassung.desktop`) und hält ihn danach
automatisch aktuell. Dasselbe gilt für den Autostart, falls aktiviert: beide
zeigen nach einem Update von selbst auf die neue AppImage — vorausgesetzt, du
startest die neue Datei einmal. Ein Integrationswerkzeug wie `appimaged` wird
nicht gebraucht.

## Gmail API einrichten

Damit die App E-Mails über Gmail versenden kann, muss einmalig ein Google Cloud Projekt mit Gmail API eingerichtet werden. Wer keinen Google-Account als Absender nutzen will oder kein Cloud-Projekt anlegen möchte, kann stattdessen auf einen eigenen SMTP-Server ausweichen — siehe [E-Mail-Versand ohne Google (SMTP)](#e-mail-versand-ohne-google-smtp) weiter unten.

### 1. Google Cloud Projekt erstellen

1. [Google Cloud Console](https://console.cloud.google.com/) öffnen
2. Projekt-Dropdown → **Neues Projekt** → Name: "Zeiterfassung" → **Erstellen**

### 2. Gmail API aktivieren

1. **APIs & Dienste** → **Bibliothek**
2. Nach "Gmail API" suchen → **Aktivieren**

### 3. OAuth-Zustimmungsbildschirm (Google Auth Platform)

Google hat die OAuth-Konfiguration 2025 unter **Google Auth Platform** zusammengezogen (früher „OAuth-Zustimmungsbildschirm" unter APIs & Dienste).

1. **Menü ☰ → Google Auth Platform** öffnen (oder direkt [console.cloud.google.com/auth/overview](https://console.cloud.google.com/auth/overview))
2. Falls noch nicht konfiguriert: **Jetzt starten** / **Get Started** klicken
3. **Branding**: App-Name "Zeiterfassung" + Support-E-Mail (deine Gmail-Adresse)
4. **Zielgruppe / Audience**: Nutzertyp **Extern** wählen
5. **Kontaktinformationen**: deine E-Mail-Adresse für Benachrichtigungen
6. Datenschutzbedingungen akzeptieren → **Erstellen / Finish**
7. Anschließend unter **Zielgruppe / Audience → Testnutzer → Nutzer hinzufügen**: deine Gmail-Adresse eintragen

Die Scopes werden nicht hier, sondern unter **Data Access** vergeben — entweder fügt sie der Consent-Flow beim ersten Versand automatisch hinzu, oder du trägst sie manuell ein (siehe Hinweis unten und den Sync-/Kalender-Abschnitt). Für reinen Gmail-Versand reichen `gmail.send` und `userinfo.email`.

- `userinfo.email` wird benötigt, damit die App die Absender-E-Mail-Adresse automatisch aus dem Google-Konto übernehmen kann (non-sensitive, keine Verifizierung nötig)

### 4. OAuth2 Client-ID erstellen

1. **Menü ☰ → Google Auth Platform → Clients** → **Client erstellen** (alternativ weiterhin unter **APIs & Dienste → Anmeldedaten → Anmeldedaten erstellen → OAuth-Client-ID**)
2. Anwendungstyp: **Desktop-App** → Name: "Zeiterfassung" → **Erstellen**
3. **JSON herunterladen** → als `credentials.json` speichern:
   - **Entwicklung (aus dem Source):** im Projekt-Root
   - **Windows (installiert):** `%LOCALAPPDATA%\Programs\Zeiterfassung\`
   - **macOS (installiert):** `~/Library/Application Support/Zeiterfassung/`
   - **Linux (AppImage):** `~/.local/share/Zeiterfassung/` (oder `$XDG_DATA_HOME/Zeiterfassung/`)

### 5. Erster Versand

1. App starten
2. Unter **Einstellungen** (⚙) → **Versand** → **Gmail** den Empfänger eintragen (der Absender ist das Google-Konto)
3. **Arbeitszeiten senden** klicken
4. Browser öffnet sich → mit Google anmelden → Zugriff erlauben (bei unverifizierter App: **Erweitert → „Zu Zeiterfassung (unsicher)"**)
5. `token.json` wird automatisch erstellt

### Hinweise

- **Test-Modus läuft alle 7 Tage ab:** Solange das Cloud-Projekt den Veröffentlichungsstatus **„Testing"** hat und Scopes über `userinfo.email`/`profile` hinaus anfordert (Gmail, Drive, Kalender — also bei dieser App immer), widerruft Google den Refresh-Token nach **7 Tagen** ([Google-Doku](https://developers.google.com/identity/protocols/oauth2)). Folge: ungefähr wöchentlich ist die Anmeldung abgelaufen. Die App weist beim Start darauf hin und öffnet den Anmelde-Browser beim nächsten Senden erneut.
  - **Abhilfe:** Unter **Google Auth Platform → Zielgruppe / Audience** den Status auf **„In Produktion"** setzen. Dann bleibt der Refresh-Token langlebig. Für rein **private** Nutzung ist **keine** Google-Verifizierung nötig — die App bleibt „nicht verifiziert" (Warnscreen beim ersten Login, Limit 100 Nutzer), funktioniert aber dauerhaft ohne wöchentliche Neuanmeldung.
- Im Test-Modus können sich nur eingetragene **Testnutzer** authentifizieren (deine eigene Gmail-Adresse zählt mit)
- Innerhalb der Token-Gültigkeit wird der Access-Token automatisch erneuert; läuft der Refresh-Token ab, öffnet sich der Browser beim nächsten Senden oder Teilen über Gmail oder sofort über **Einstellungen → Google → „Google neu verbinden“** (fragt dabei auch die Drive-Berechtigung für den Sync ab). Beim Start, beim Sync und beim Kalender-Abgleich im Hintergrund öffnet er sich nie von selbst
- Welche Berechtigungen dein Konto der App tatsächlich gewährt hat, zeigt die App unter **Einstellungen → Google → Berechtigungen** — die Kontrolle nach dem Setup und nach jedem Zuschalten von Sync oder Kalender
- `credentials.json` und `token.json` gehören **nicht** ins Repository

## E-Mail-Versand ohne Google (SMTP)

Statt der Gmail-API kann die App Berichte über einen ganz normalen
Mail-Server verschicken — dann wird kein Google-Cloud-Projekt und keine
`credentials.json` gebraucht.

Einstellungen → **Versand** → **SMTP-Konten** → **Hinzufügen**:

| Feld | Bedeutung |
|------|-----------|
| Name | Frei wählbar, erscheint so im Sende-Dialog |
| Server / Port | z. B. `mail.gmx.net` / `587` |
| Verschlüsselung | STARTTLS (Port 587) oder SSL/TLS (Port 465) |
| Benutzer / Passwort | Zugangsdaten des Postfachs; darf bei internen Relays ohne Anmeldung leer bleiben |
| Absender | Die Adresse, die als Absender erscheint |
| Empfänger | Wohin dieses Konto den Bericht schickt; im Teilen-Dialog ist diese Adresse vorbelegt und überschreibbar |

**Verbindung testen** prüft Server und Zugangsdaten, ohne eine Mail zu
verschicken.

Das Passwort wird im Schlüsselbund des Betriebssystems abgelegt (Windows
Credential Manager, macOS Keychain, Linux Secret Service). Steht keiner zur
Verfügung, wird es lokal in `smtp.json` gespeichert — die App sagt das dann
beim Speichern. Der Schlüsselbund bindet den Zugriff an die installierte
App; wird die App aus dem Repo heraus gestartet (`python -m src.main`), hängt
er dagegen am Python-Interpreter und schützt entsprechend weniger.

**Was nicht geht:** Microsoft-Konten (Outlook.com, Microsoft 365). Microsoft
hat SMTP mit Passwort 2026 abgeschaltet; auch App-Passwörter funktionieren
dort nicht mehr. Für **Gmail** wird ein
[App-Passwort](https://support.google.com/accounts/answer/185833) benötigt —
nicht das Kontopasswort —, das eine aktive Zwei-Faktor-Anmeldung voraussetzt.

SMTP-Konten gelten **nur auf diesem Gerät** und reisen nicht per
Multi-Device-Sync.

## Multi-Device-Sync einrichten (optional)

Wer die App auf mehreren Geräten (z. B. Büro-PC und Privat-Laptop) mit demselben Google-Konto nutzt, kann Zeiteinträge, Mail-Vorlagen, Kategorien und einige Einstellungen automatisch synchronisieren (Liste unten unter „Was synchronisiert wird“). Die Sync-Datei liegt in einem **versteckten App-Ordner** in deinem Google Drive (`appDataFolder`) — sie taucht nicht in der normalen Drive-Ansicht auf und ist nur für diese App lesbar.

**Voraussetzung:** Gmail API ist bereits eingerichtet (siehe Abschnitt oben). Die Sync-Funktion erweitert das bestehende OAuth-Setup nur um einen zusätzlichen Scope.

### 1. Google Drive API aktivieren

1. [Google Cloud Console](https://console.cloud.google.com/) öffnen, dein bestehendes Zeiterfassungs-Projekt wählen
2. **APIs & Dienste** → **Bibliothek**
3. Nach "Google Drive API" suchen → **Aktivieren**

### 2. drive.appdata-Scope hinzufügen

Google hat die OAuth-Konfiguration 2025 unter **Google Auth Platform** zusammengezogen. Direkt-Link zur Scope-Seite:

```
https://console.cloud.google.com/auth/scopes
```

Oder manuell: **Menü ☰ → Google Auth Platform → Data Access**.

1. **Bereiche hinzufügen oder entfernen** klicken
2. Im Filter `drive.appdata` eintippen
3. Häkchen bei `.../auth/drive.appdata` (Google Drive API) setzen — Beschreibung: „Eigene Konfigurationsdaten in Google Drive abrufen, erstellen und löschen"
4. **Aktualisieren** klicken → der Scope landet unter „Nicht vertrauliche Bereiche" (keine Verifizierung nötig — `drive.appdata` ist Non-Sensitive)

### 3. Bestehendes Token verwerfen

Solange die alte `token.json` (nur mit `gmail.send`-Scope) existiert, läuft kein neuer Consent-Flow.

**Empfohlener Weg**: Einstellungen → Google → „Google neu
verbinden" — das räumt dabei auch einen eventuellen Schlüsselbund-Eintrag des
Refresh-Tokens mit ab.

Alternativ die Datei direkt löschen. Ein Schlüsselbund-Eintrag des
Refresh-Tokens bleibt dann verwaist stehen — die nächste Anmeldung legt einen
neuen an; den alten (Name beginnt mit `Zeiterfassung:google-oauth:`) bei Bedarf
von Hand in der Anmeldeinformationsverwaltung bzw. Schlüsselbundverwaltung
entfernen:

- **Windows (installiert):** `%LOCALAPPDATA%\Programs\Zeiterfassung\token.json`
- **macOS (installiert):** `~/Library/Application Support/Zeiterfassung/token.json`
- **Linux (AppImage):** `~/.local/share/Zeiterfassung/token.json`
- **Entwicklung (Source):** `token.json` im Projekt-Root

### 4. Sync in der App aktivieren

1. App starten → Einstellungen (⚙) öffnen
2. Reiter **Google** → Abschnitt **Synchronisation** → Checkbox **„Mit Google Drive synchronisieren"** anhaken
3. Hast du in Schritt 3 „Google neu verbinden“ benutzt, ist die Freigabe schon erteilt. Sonst öffnet sich jetzt der Browser → mit Google anmelden → der Consent-Screen zeigt **zwei** Berechtigungen:
   - „E-Mails über dein Konto senden" (Gmail, bestehend)
   - „Eigene Konfigurationsdaten in deinem Google Drive einsehen und verwalten" (Drive appdata, neu)
4. Beiden zustimmen, falls gefragt → im Header erscheint rechts ein `⟳`-Button und ein Status-Label

Wiederhole Schritte 3-4 auf jedem weiteren Gerät mit demselben Google-Konto.

### Wie der Sync funktioniert

- **Pull beim App-Start** — sobald Sync aktiv und Netz da ist, werden Drive-Änderungen anderer Geräte im Hintergrund eingespielt
- **Push beim App-Schließen** — lokale Änderungen werden vor dem Beenden hochgeladen (insgesamt höchstens 10 s, davon bis zu 5 s Warten auf einen laufenden Sync)
- **Manueller Sync** — der `⟳`-Button im Header triggert sofortigen Push
- **Konflikte** — wird ein Tag offline auf zwei Geräten unterschiedlich bearbeitet, erscheint nach dem Sync ein Warn-Icon auf dem Tag und ein „⚠ N Konflikte"-Status. Klick auf **Konflikte ansehen** in den Einstellungen öffnet einen Dialog, der beide Stände als zwei Karten nebeneinander zeigt — „Dieses Gerät“ und das andere Gerät mit seinem Namen, Unterschiede gelb markiert, der jüngere Stand mit „● neuer“ —; du behältst einen der beiden Stände

![Konfliktdialog mit zwei Karten: Dieses Gerät und ein anderes Gerät, die unterschiedliche Notiz gelb markiert](docs/screenshots/konflikte-v1.30.0.png)

*Der Konfliktdialog — beide Stände nebeneinander, Unterschiede gelb, der jüngere mit „● neuer“.*

### Hinweise zum Sync

- **Geräte-ID** — jede Installation bekommt beim ersten Start eine eindeutige ID. Installierte Builds leiten sie aus einer stabilen System-ID des Rechners ab (gehasht, siehe `src/device_id.py`) — sie übersteht damit eine Neuinstallation der App; im Repo-/Skript-Modus bleibt es bei einer in `settings.json` gespeicherten Zufalls-UUID. Im Konflikt-Dialog siehst du, von welchem Gerät die jeweilige Version kommt.
- **Gerätename** — weil die Geräte-ID nur ein Hex-Wert ist, trägt jedes Gerät zusätzlich einen lesbaren Namen (Einstellungen → Google, beim ersten Start aus dem Hostnamen vorbelegt). Er reist über die Sync-Datei mit, sodass der Konflikt-Dialog „Laptop Arbeit · 6800a51a…" statt nur der ID zeigt. Das Feld darf leer bleiben — dann steht dort weiter nur die gekürzte ID; dasselbe gilt für Geräte, die seit dem Update noch nicht gesynct haben.
- **Was synchronisiert wird:** Zeiteinträge; die Mail-Vorlagen-Settings (Empfänger, Name, Betreff, Anrede, Inhalt, Gruß); der Stundenlohn; die Kategorien samt ihren Standardzeiten; der gewählte Google-Kalender; das Werkstudenten-Limit (an/aus, Zeitraum, Höchststunden); die Pausenpflicht-Warnung; „Nur Werktage“; die Reihenfolge der Slots eines Tages; die Krankheitstage und die Einstellung „Grundlage der Krankheitsstunden“ *(ab 1.30.0)*. Gerätespezifisches (Autostart, die globalen Standardzeiten, Urlaub, Update-Einstellungen/-Status) bleibt lokal.
- **Wo die Sync-Datei liegt:** Im versteckten `appDataFolder` deines Google Drives — nicht über `drive.google.com` einsehbar, nur diese App kommt dran.
- **Test-Modus:** Solange dein Cloud-Projekt im Test-Modus bleibt, müssen alle Nutzer (deine eigenen Geräte zählen mit deiner E-Mail) als Testnutzer eingetragen sein. Verifizierung durch Google ist für rein private Nutzung nicht nötig.
- **Tombstones wachsen bei aktivem Sync** — gelöschte Einträge bleiben als Marker im Sync-File, damit Löschungen sich gegen veraltete Speicherungen anderer Geräte durchsetzen. Aufgeräumt werden sie erst durch die Aktion **„Sync-Daten kompaktieren"** (Einstellungen → Google); bei normalem Gebrauch ist das über Jahre unproblematisch. Auf Geräten, die **nie** gesynct haben, räumt die App diese Marker seit 1.19.1 beim Start automatisch weg. Details: [`docs/known-limitations.md`](docs/known-limitations.md).

## Google-Kalender für Reservierungen einrichten (optional)

Die Reservierungs-Funktion (zukünftige Soll-Zeiten) kann optional mit einem wählbaren Google Kalender abgeglichen werden. Reservierungen funktionieren auch ohne Google; der Kalender gleicht sie (und Urlaub) nur zusätzlich ab und synchronisiert damit mehrere Geräte. Dafür braucht die App zwei zusätzliche Scopes — analog zum Drive-Sync.

**Voraussetzung:** Gmail API ist bereits eingerichtet (siehe Abschnitt oben).

### 1. Google Calendar API aktivieren

1. [Google Cloud Console](https://console.cloud.google.com/) öffnen, dein bestehendes Zeiterfassungs-Projekt wählen
2. **APIs & Dienste** → **Bibliothek**
3. Nach "Google Calendar API" suchen → **Aktivieren**

### 2. Kalender-Scopes hinzufügen

**Menü ☰ → Google Auth Platform → Data Access** → **Bereiche hinzufügen oder entfernen**. Zwei Scopes setzen:

- `.../auth/calendar.events` — Reservierungs-Events im gewählten Kalender lesen/schreiben
- `.../auth/calendar.calendarlist.readonly` — Liste deiner Kalender zur Auswahl abrufen

Beide sind **sensitive** Scopes (im Gegensatz zu `drive.appdata`). Für rein private Nutzung gilt dasselbe wie beim Versand: kein Verifizierungs-Review nötig, aber siehe den 7-Tage-Hinweis oben — bei aktivem Kalender-Abgleich greift er erst recht.

### 3. Bestehendes Token

Von Hand ist nichts zu tun: fehlen dem gespeicherten Token die Kalender-Scopes, erkennt die App das beim Einschalten des Kalender-Abgleichs (nächster Schritt) und öffnet den Browser zur Freigabe. Ist der Schalter schon an und die Kalenderliste lädt nicht, hilft Einstellungen → Google → „Google neu verbinden“. Der Start der App fordert keine Anmeldung an.

### 4. Abgleich einschalten und Kalender wählen

Einstellungen (⚙) → Reiter **Google** → Abschnitt **Kalender** → **„Mit Google Kalender abgleichen (Reservierungen und Urlaub)“** anhaken. Beim ersten Mal zeigt der Browser die beiden Kalender-Berechtigungen zusätzlich an. Danach den Kalender aus der Liste wählen.

Löschst du einen Reservierungs-Termin direkt im Google Kalender, verschwindet die Reservierung beim nächsten Abgleich auch in der App — es sei denn, du hast den Tag dort inzwischen geändert, dann legt sie den Termin neu an.

## Lokale HTTP-API (optional)

**Lokale HTTP-API** — Eine kleine Schnittstelle nur auf deinem Rechner (`127.0.0.1`), über die Skripte, Taskplaner oder andere Programme deine Zeiten lesen und eintragen können. Standardmäßig **aus**.

1. Einstellungen → **API** → „Lokale API aktivieren“, speichern. Der Standard-Port ist 17653; die Statuszeile zeigt, ob die API läuft.
2. **Token kopieren** — jeder Zugriff braucht es als `Authorization: Bearer <Token>`. „Neu erzeugen“ sperrt alle Programme aus, die das alte Token benutzen.
3. Abfragen, zum Beispiel:

~~~
curl -H "Authorization: Bearer <Token>" http://127.0.0.1:17653/v1/status
curl -H "Authorization: Bearer <Token>" "http://127.0.0.1:17653/v1/entries?from=2026-10-01&to=2026-10-31"
curl -H "Authorization: Bearer <Token>" http://127.0.0.1:17653/v1/entries/2026-10-06
curl -H "Authorization: Bearer <Token>" http://127.0.0.1:17653/v1/summary/month/2026-10
~~~

| Pfad | Antwort |
|------|---------|
| `GET /v1/status` | App-Version, Gerätename, API-Version, Zeit |
| `GET /v1/entries?from=…&to=…` | Ist-Zeiten im Zeitraum (ohne Angabe: alle), je Tag die Slots `{start, end, pause, kategorie, notiz}` (`notiz` leer ohne Notiz). Mit `limit=N` *(ab 1.31.1)* höchstens `N` Tage und dazu `next_from`: diesen Tag als `from` der nächsten Abfrage nehmen, bis er `null` ist |
| `GET /v1/entries/{YYYY-MM-DD}` | ein Tag (404, wenn es keinen Eintrag gibt) |
| `PUT /v1/entries/{YYYY-MM-DD}` | Tag **ersetzen**, Body `{"slots": [...]}`; Antwort mit `changed` (ein identischer Tag wird nicht neu geschrieben) und `warnings` (Wochenlimit, Pausenpflicht — blockieren nie) |
| `DELETE /v1/entries/{YYYY-MM-DD}` | Tag löschen (404, wenn es keinen Eintrag gibt) |
| `GET /v1/reservations?from=…&to=…` | Reservierungen (zukünftige Soll-Zeiten) im Zeitraum, je Tag die Slots `{start, end, kategorie, pause, send_reminder_minutes}` |
| `GET /v1/reservations/{YYYY-MM-DD}` | ein Tag (404, wenn es keine Reservierung gibt) |
| `PUT /v1/reservations/{YYYY-MM-DD}` | Tag **ersetzen**, Body `{"slots": [...]}`; stößt wie die App den Google-Kalender-Abgleich an |
| `DELETE /v1/reservations/{YYYY-MM-DD}` | Reservierung des Tages löschen (404, wenn es keine gibt) |
| `GET /v1/vacations?from=…&to=…` | Urlaubsperioden dieses Geräts, die den Zeitraum berühren: `{id, name, from, to, days, total_minutes}` mit den Tagesminuten (ungekappt) |
| `GET /v1/vacations/{id}` | eine Periode (404, wenn es sie nicht gibt) |
| `POST /v1/vacations` | Urlaub anlegen (`201`), Body siehe unten; stößt wie die App den Kalender-Abgleich an |
| `DELETE /v1/vacations/{id}` | die **ganze** Periode löschen (404, wenn es sie nicht gibt) |
| `GET /v1/sick?from=…&to=…` *(ab 1.30.0)* | Krankheitsblöcke dieses Geräts, die den Zeitraum berühren: `{from, to, days, total_minutes}` (ungekappt) |
| `POST /v1/sick` *(ab 1.30.0)* | Krankheit eintragen (`201`), Body siehe unten |
| `DELETE /v1/sick/{YYYY-MM-DD}` *(ab 1.30.0)* | den **ganzen** Block löschen, in dem der Tag liegt (404, wenn es keinen gibt) |
| `GET /v1/summary/week/{YYYY-Www}` | Auswertung einer ISO-Woche (z. B. `2026-W41`) |
| `GET /v1/summary/month/{YYYY-MM}` | Auswertung eines Monats (z. B. `2026-10`) |
| `GET /v1/categories` | die in den Einstellungen konfigurierten Kategorien |
| `GET /v1/holidays/{YYYY}` | Feiertage des eingestellten Bundeslands (leer, solange keins gesetzt ist) |

Einen Tag eintragen (ersetzt den ganzen Tag; `pause` in Minuten, `kategorie` und `notiz` sind optional; eine Kategorie darf nicht auf `*` enden und nicht „(ohne Kategorie)“ heißen — die App zeigt beides anders an, als sie es speichert, die API lehnt es mit `422 invalid_category` ab):

~~~
curl -X PUT -H "Authorization: Bearer <Token>" -H "Content-Type: application/json" \
     -d '{"slots": [{"start": "08:00", "end": "12:00", "pause": 0, "kategorie": "Projekt"}]}' \
     http://127.0.0.1:17653/v1/entries/2026-10-07
~~~

Fehler: `400` kaputtes JSON oder falsche Form, `422` ungültiger Slot oder Datum (Jahr 2000–2100, höchstens 50 Slots, Zeiten genau `HH:MM`), `409` der Tag hat einen ungelösten Sync-Konflikt oder Urlaub (dann in der App lösen). Eine leere Slot-Liste speichert nichts — zum Löschen `DELETE` benutzen.

Die Antwort enthält `warnings`, die **nie** blockieren: `{"code": "weekly_limit", "iso_year", "iso_week", "total_minutes", "limit_minutes"}` (Werkstudenten-Limit) und `{"code": "pause_requirement", "worked_minutes", "actual_pause_minutes", "required_pause_minutes"}` (§ 4 ArbZG). `kategorie` ist frei (höchstens 100 Zeichen, ohne Steuer- und ungültige Unicode-Zeichen, umgebende Leerzeichen werden entfernt), `pause` muss eine ganze Zahl sein (`30.0` ist ein Fehler). Die oben genannte `notiz` ist eine einzeilige Notiz zum Slot (höchstens 200 Zeichen, ohne Steuerzeichen, umgebende Leerzeichen werden entfernt, sonst `422 invalid_note`); `GET` liefert sie immer (`""` ohne Notiz), ein `PUT` ohne `notiz` behält die vorhandene Notiz des Slots mit derselben Startzeit, `"notiz": ""` entfernt sie. Der Body muss UTF-8 sein, ein BOM ist erlaubt. `DELETE` entfernt nur die **Ist-Zeit** des Tages, keine Reservierung und keinen Urlaub.

**Reservierungen** — Lesen geht immer, **Schreiben nur, wenn Reservierungen in der App eingeschaltet sind** (Einstellungen → Arbeitszeit → „Reservierungen verwenden“); sonst antwortet die API `409 reservations_disabled` mit genau diesem Hinweis, statt Tage anzulegen, die die App nicht zeigt. Der Body gleicht dem der Ist-Zeiten: `{"slots": [{"start": "08:00", "end": "12:00", "kategorie": "Projekt"}]}`. `pause` (ganze Minuten, kürzer als die Spanne) ist optional; GET und PUT-Antwort nennen sie je Slot immer. Eine ungültige Pause (negativ, `true`, `30.0`, `"30"`) ist `422 invalid_pause`, eine Pause ab der Länge des Slots `422 invalid_slots`. **Lässt der Body `pause` an einem Slot weg, erbt er die des bisherigen Slots an derselben Position, wenn `start` und `end` unverändert sind, sonst 0**; ein ausdrückliches `0` löscht sie. Erlaubt sind heute bis 365 Tage voraus (`422 date_in_past` / `date_too_far`); `DELETE` räumt auch vergangene Tage auf. An einem Urlaubstag mit Stunden gibt es `409 vacation_day`. `send_reminder_minutes` (0–120 oder `null`, an höchstens einem Slot je Tag) ist die Sende-Erinnerung: **nennt der Body das Feld nirgends, bleibt die bisherige Markierung des Tages erhalten** (positionsweise), ein ausdrückliches `null` löscht sie. Ein `PUT` mit anderer Slot-Reihenfolge ordnet die Kalender-Events anders zu (der Abgleich aktualisiert sie statt neue anzulegen). Die Kalender-IDs selbst erscheinen nie in der API.

**Urlaub** — Ein Urlaub ist ein Zeitraum, kein Tag; die App berechnet die Tagesminuten selbst (Arbeitstage, Feiertage des eingestellten Bundeslands und Wochenenden mit 0, Verteilung von Gesamtstunden) — die API liefert genau dieselben Werte wie der Dialog. Body von `POST`: `name`, `from`, `to` und **genau eines** von `hours_per_day` (Stunden je Arbeitstag) oder `total_hours` (auf die Arbeitstage verteilt, auf die Minute genau), dazu optional `day_hours` (`{"2026-07-10": 4}`, einzelne Tage überschreiben den berechneten Wert; Tage außerhalb des Zeitraums sind ein Fehler):

~~~
curl -X POST -H "Authorization: Bearer <Token>" -H "Content-Type: application/json" \
     -d '{"name": "Sommer", "from": "2026-07-06", "to": "2026-07-17", "hours_per_day": 8}' \
     http://127.0.0.1:17653/v1/vacations
~~~

Fehler: `422 invalid_vacation` mit der Meldung der App (mehr als 24 h je Tag, Bis vor Von, kein Arbeitstag im Zeitraum …), `409 vacation_overlap` (der Zeitraum schneidet einen anderen Urlaub), `409 work_on_vacation_days` (an Tagen mit Urlaubsstunden liegt schon Ist-Zeit oder eine eingeschaltete Reservierung — Urlaub und Arbeitszeit schließen sich aus; Wochenenden und Feiertage mit 0 Minuten zählen nicht), `422 period_too_long` (höchstens 366 Tage). Ist **kein Bundesland** eingestellt, kennt die App keine Feiertage: die Antwort trägt dann `warnings: [{"code": "no_state", …}]`, und ein Weihnachtsurlaub bekommt für den 25./26.12. volle Stunden. Löschen entfernt immer die ganze Periode; zum Ändern löschen und neu anlegen. Urlaub ist **gerätelokal** (reist nicht per Drive-Sync) — die Antwort gilt nur für dieses Gerät.

**Krankheit** *(ab 1.30.0)* — Body von `POST /v1/sick`: `from`, `to`, optional `basis` (`standard` oder `average_3m`, sonst gilt die Einstellung) und `day_hours` (`{"2026-07-08": 4}`). Die App belegt die Stunden wie im Dialog vor; bereits eingetragene Tage behalten ihre Minuten, außer `day_hours` nennt sie. Reservierungen bleiben bestehen. Die Antwort ist der **ganze entstandene Block** (er kann vor `from` beginnen, wenn der Zeitraum einen Block berührt) mit `changed`, `basis_used` und `warnings` (`no_state`, `sick_on_vacation`, `average_fallback`; zusätzlich wird ein neuer Urlaub über einem Krankheitstag ohne Stunden mit `vacation_on_sick_day` gewarnt). Fehler: `409 work_on_sick_days` (am Tag liegt Ist-Zeit), `422 invalid_sick`, `invalid_basis`, `invalid_day_hours`, `period_too_long` (höchstens 366 Tage), `409 sick_unavailable`. `PUT /v1/entries/{date}` an einem Krankheitstag mit Stunden ist `409 sick_day`, `POST /v1/vacations` über einem solchen Tag `409 sick_on_vacation_days`. Krankheit reist per Drive-Sync zu anderen Geräten.

Die Auswertungen rechnen wie die App in **ganzen Minuten**: `total_minutes` (Ist-Zeit), `days[]` (je Tag mit Ist-Zeit), `by_category[]` (absteigend; `""` heißt „ohne Kategorie“), `weeks[]` (jede ISO-Woche, die der Zeitraum berührt, mit der Summe der **ganzen** Woche und `limit_minutes` (`null` ohne aktives Werkstudenten-Limit) und `exceeded`) und `pause_warnings[]`. Dazu der **Urlaub dieses Geräts**: `vacation_minutes` (um die am selben Tag erfasste Ist-Zeit gekappt, die betroffenen Tage stehen in `vacation_capped_days`) und `payable_minutes` („Zu vergüten gesamt“, Ist-Zeit plus Urlaub plus Krankheit *(ab 1.30.0)*). Krankheit *(ab 1.30.0)*: `sick_minutes`, `sick_capped_days` (um die Ist-Zeit gekappt) und `sick_on_vacation_days` (Urlaubsminuten, die an einem Krankheitstag entfallen: Krankheit gewinnt, Urlaub zählt dort 0). Anders als der Bericht kennt die API keinen Kategorie-Filter, wendet `workweek_only` nicht an und weist Krankheit immer aus. Es gelten die Jahre 2000–2100: Jahre außerhalb davon sind `422`, ungültige Pfade `400` (bei Wochen und Monaten gehören Jahr `0000` und `9999` dazu; `/v1/holidays/0000` und `/9999` sind `422`). Bei einem Monat kann `weeks[]` eine Woche des Vorjahres enthalten (KW 52/1999 bei `2000-01`), die `/v1/summary/week/…` selbst ablehnt.

Unter Windows PowerShell heißt der Aufruf `curl.exe` statt `curl`: dort ist `curl` ein Alias für `Invoke-WebRequest`, und `-H` funktioniert nicht. In Windows PowerShell 5.1 den JSON-Body am besten aus einer Datei übergeben (`-d @tag.json`), die Anführungszeichen in `-d '…'` gehen dort verloren, und den Aufruf in eine Zeile schreiben (`\` ist dort kein Zeilenumbruch).

Die API läuft nur, solange die App läuft (Autostart hilft), nimmt nur Anfragen von diesem Rechner mit Token an und keine Browser-Anfragen. Grenzen: [`docs/known-limitations.md`](docs/known-limitations.md#lokale-api-92-bekannte-grenzen).

## Handy-Erfassung (optional)

**Handy-Erfassung** — Du trägst Arbeitszeiten auf dem Handy ein, auch unterwegs ohne Verbindung. Im selben WLAN — oder, für iPhone, iPad und Firefox, über einen Relay im Internet — gleicht das Handy sie mit dieser App ab. Standardmäßig **aus**.

Die optionale **Notiz** zu einem Zeitblock lässt sich auch auf dem Handy eingeben (mit Vorschlägen aus bisherigen Notizen) und wird in der Wochenliste angezeigt, auf Wunsch hinter der Kategorie statt in eigener Zeile.

**Voraussetzungen:** die Desktop-App läuft. Im WLAN: Handy und Rechner im selben Netz und auf dem Handy ein aktueller Chrome (Android). Über den Relay: iPhone oder iPad (Safari, als Web-App installiert) oder Firefox (auf Android geprüft) und eine Internetverbindung. Die Web-App liegt unter `https://xveyn.github.io/Zeiterfassung/` — genau so geschrieben, der Pfad unterscheidet **Groß- und Kleinschreibung** (`…/zeiterfassung/` liefert eine 404-Seite von GitHub). Der Rechner stellt nur die Abgleich-Schnittstelle bereit, nicht die Seite.

**Version der Web-App:** ![Aktuelle Kennung der Web-App](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fxveyn.github.io%2FZeiterfassung%2Fmanifest.webmanifest&query=%24.version&label=Web-App&color=blue) — Die Web-App hat keine eigene Versionsnummer, ihre Kennung hat die Form `N/X.Y.Z (Commit)`: `X.Y.Z` ist das letzte Desktop-Release, `N` die Zahl der Änderungen an der Web-App seitdem (ein Release setzt `N` auf 0), dahinter steht der Commit. Dieselbe Kennung zeigt die Web-App unter Einstellungen → Über die App; das Badge liest sie live von der veröffentlichten Seite (über shields.io, beim Anzeigen dieser Seite, nicht in der App). Die Web-App kommt sofort bei jedem an, die Desktop-App nur mit einem Release; deshalb kann die Web-App neuer sein als der Desktop (die Web-App zeigt es an, wenn der Desktop älter ist).

**Welcher Browser was kann:**

| | Chrome (Android) | Safari (iPhone/iPad) | Firefox |
|---|---|---|---|
| Web-App öffnen | ✓ | ✓ (iPhone geprüft) | ✓ (Android geprüft) |
| Als App installieren | ✓ | ✓ (iPhone und iPad geprüft) | nicht geprüft |
| QR-Code in der Web-App scannen | ✓ | ✓, auf iPhone und iPad geprüft | nicht geprüft |
| Abgleich im WLAN | ✓ | ✗ | ✗ (aus demselben Grund erwartet, nicht ausprobiert) |
| Abgleich über den Relay | nicht geprüft | ✓ (iPhone und iPad geprüft, auch über Mobilfunk) | ✓ (Android geprüft) |
| Push-Erinnerungen | ✓ | ✓ (iPhone geprüft, als Web-App installiert) | ✓ (Android geprüft, die Benachrichtigung zeigt dort kein Logo) |

Im WLAN scheitert der Abgleich in Safari (in Firefox aus demselben Grund erwartet, nicht ausprobiert), weil der Browser den Zugriff einer `https`-Seite auf eine `http://`-Adresse im WLAN sperrt („Mixed Content“). Daran ändern weder der Code noch die Adresse etwas. Für iPhone, iPad und Firefox gibt es deshalb den **Relay-Weg** ([#358](https://github.com/Xveyn/Zeiterfassung/issues/358)): siehe „Über den Relay koppeln“ unten. Push-Erinnerungen kommen auf dem iPhone an (geprüft, dort als installierte Web-App; Web-Push braucht auf iOS die installierte Web-App).

1. Einstellungen → **Mobil** → „Handy-Erfassung aktivieren". Beim ersten Einschalten erklärt die App die Folgen (kein HTTPS, aber Ende-zu-Ende verschlüsselt; die App muss laufen). Unter Windows fragt die Firewall nach; erlaube den Zugriff für dein WLAN (stuft Windows es als „öffentlich“ ein, muss es dafür freigegeben sein — auf echter Windows-Hardware ist das noch nicht abschließend geprüft, [#267](https://github.com/Xveyn/Zeiterfassung/issues/267)). Der Standard-Port ist 17654; die Adresse wählt die App aus deinen Netzwerken („Automatisch“), du kannst sie fest vorgeben. Danach **speichern**: „Gerät koppeln“ ist erst aktiv, wenn der Server läuft.
2. **„Gerät koppeln"** zeigt einen QR-Code und darunter Adresse und **Kopplungscode** (28 Zeichen, in Gruppen zu vier) als Text. Scanne den QR-Code mit dem Handy (Kamera-App oder in der Web-App) oder tippe Adresse und Kopplungscode ein. Der Scan in der Web-App geht in jedem Browser mit Kamera, auch ohne den Barcode-Leser des Browsers (Firefox, Safari). Der Code ist **fünf Minuten** gültig, gilt einmal und verschlüsselt die Verbindung — zeige ihn nur dem eigenen Handy.
3. Auf dem Handy erscheint die Wochenansicht. Tag antippen → Zeiten, Pause und Kategorie eintragen → „Speichern". Der Abgleich läuft beim Start, beim Zurückkehren in die App, bei wiederhergestellter Verbindung, kurz nach dem Speichern und auf Knopfdruck („Jetzt abgleichen"). Die Statuszeile zeigt, ob Änderungen noch nicht übertragen sind.
4. Optional zur Startseite hinzufügen (Chrome-Menü → „App installieren“): dann startet die Web-App wie eine App und lässt sich auch ohne Verbindung öffnen. Installation als App und QR-Scan in der Web-App sind in Chrome auf Android und in Safari auf iPhone und iPad geprüft, in Firefox noch nicht ([#267](https://github.com/Xveyn/Zeiterfassung/issues/267)). Die Kamera-App des Handys und die Eingabe von Adresse und Code funktionieren unabhängig davon.

**Über den Relay koppeln (iPhone, iPad, Firefox)** — Das iPhone oder iPad (ebenso Firefox) erreicht den Rechner nicht im WLAN, sondern über einen kleinen Vermittlungsdienst im Internet (den **Relay**, ein Cloudflare Worker). Alles bleibt **Ende-zu-Ende verschlüsselt**: der Relay sieht nie Einträge, Kategorien oder Namen, nur dass und wann ein Handy abgleicht, wie groß die Daten sind und IP-Adressen.

1. Am iPhone oder iPad die Web-App in Safari öffnen und über „Teilen → Zum Home-Bildschirm“ **installieren**; ab jetzt immer von dort öffnen. (Safari-Tab und installierte Web-App haben getrennten Speicher, und iOS löscht den Speicher im Tab nach sieben Tagen ohne Nutzung.)
2. Am Rechner: Einstellungen → **Mobil** → „Handy-Erfassung aktivieren“ und speichern, dann **„Über Relay koppeln (iPhone)“**. Es erscheint ein QR-Code (ohne Adresse und Code zum Abtippen).
3. In der **installierten Web-App** „QR-Code scannen“ wählen und den QR-Code scannen. Die Kamera-App geht auf einem aktuellen iPhone ebenfalls, je nach iOS-Version öffnet sie den Link aber im Browser, dessen Speicher nicht zur installierten Web-App gehört; der sichere Weg ist der Scan in der Web-App. Namen bestätigen, „Koppeln“.
4. Der Rechner zeigt das Handy mit „Relay: verbunden“ in der Geräteliste. Danach gleicht die Web-App wie im WLAN ab (Start, Zurückkehren in die App, nach dem Speichern, auf Knopfdruck).

**Achtung:** Wer den QR-Code fotografiert, kann sich von überall im Internet koppeln, solange der Code gilt (fünf Minuten); zeige ihn nur dem eigenen Handy. Ist der Rechner aus oder im Ruhezustand, meldet die Web-App nach kurzer Zeit „Desktop hat nicht geantwortet“; die Änderungen bleiben auf dem Handy erhalten und gehen beim nächsten Abgleich hinaus. Wird das Handy am Rechner widerrufen, meldet es beim nächsten Abgleich in den folgenden 14 Tagen, dass es widerrufen ist, und braucht eine neue Kopplung. Ist es verloren oder gestohlen, setze beim Widerruf das Häkchen **Handy verloren oder gestohlen** *(ab 1.31.2)*: dann löscht die App die Box am Relay sofort, und das Handy meldet nur noch „Desktop hat nicht geantwortet“.

**Was abgeglichen wird:** Ist-Zeiten (samt Notiz), Reservierungen und die Kategorien samt Standardzeiten, jeweils in beide Richtungen; dazu vom Rechner zum Handy die Reihenfolge der Slots. Krankheitstage *(ab 1.30.0)* reisen ebenfalls in beide Richtungen: das Handy meldet Krankheit und entfernt sie, die Stunden je Tag rechnet der Rechner. Reservierungen erscheinen am Handy nur, wenn „Reservierungen verwenden“ am Rechner an ist (heute bis 365 Tage voraus, vergangene entfallen). Urlaub, Zugangsdaten und die übrigen Einstellungen (auch die Grundlage der Krankheitsstunden) bleiben auf dem Rechner. Das Handy sieht standardmäßig die letzten 90 Tage; ältere Zeiten lädt es auf Antippen nach („Ältere Zeiten laden“), bis zur Obergrenze, die du unter Einstellungen → Mobil einstellst (höchstens 365 Tage). Über den Relay *(ab 1.31.0)* kann der Verlauf bei sehr vielen Slots je Tag kürzer ausfallen, weil jede Nachricht dort höchstens 256 KiB groß sein darf (Zahlen je Nutzung: [bekannte Grenzen](docs/known-limitations.md#abgleich-über-den-relay-358-ein-zweiter-vertrauens-ort)). Dasselbe Zusammenführen wie beim Drive-Sync: hat nur eine Seite einen Tag geändert, gilt ihr Stand; haben beide ihn geändert, entsteht ein Konflikt in der Konfliktliste der App (Einstellungen → Google → „Konflikte ansehen (n)“, erscheint nur bei offenen Konflikten), bis zur Auflösung gilt der neuere Stand. Die Web-App zeigt Konflikte nur an.

<table>
<tr>
<td><img src="docs/screenshots/handy-woche-v1.30.0.png" alt="Wochenansicht der Web-App mit Notizen unter den Slots, heutigem Tag, einer Reservierung und der Zeile Noch ausstehend" width="200"></td>
<td><img src="docs/screenshots/handy-editor-v1.31.0.png" alt="Tages-Editor der Web-App, Reiter Arbeitszeit mit Notizfeld und aufgeklappter Liste der bisherigen Notizen" width="200"></td>
<td><img src="docs/screenshots/handy-einstellungen-v1.31.0.png" alt="Einstellungen der Web-App als Übersicht: Zustandskarte, darunter die Gruppen Dieses Handy (mit Check-in &amp; Check-out) und Mit dem Desktop, je Seite eine Zeile mit ihrem Zustand" width="200"></td>
<td><img src="docs/screenshots/handy-kategorien-v1.31.0.png" alt="Einstellungen der Web-App, Seite Kategorien mit drei Kategorien und ihren Standardzeiten" width="200"></td>
</tr>
</table>

*Die Web-App im Browser (von links): Woche mit Notizen unter den Slots, dem heutigen Tag, einer Reservierung und „Noch ausstehend“, Tages-Editor (Reiter „Arbeitszeit“ mit Notizfeld und aufgeklappter Liste der bisherigen Notizen), die Einstellungen als Übersicht (Benachrichtigungen, Check-in & Check-out, Bedienung, Sicherheit & Speicher, Kategorien, Verbindung, Über die App; jede Zeile mit ihrem Zustand, Antippen öffnet die Seite), Einstellungen → Kategorien. Aufgenommen in Chrome am Rechner mit Demo-Daten.*

![Einstellungen am Rechner, Tab Mobil mit einem gekoppelten Demo-Handy](docs/screenshots/einstellungen-mobil-v1.30.0.png)

*Der Tab „Mobil“ am Rechner: Handy-Erfassung ein- und ausschalten, Port und Adresse, gekoppelte Geräte, Koppeln und Widerrufen.*

**Auf dem Handy** — Die Wochenansicht zeigt je Tag die Zeiten und die Tagessumme, unten die Wochensumme der Arbeitszeit, darunter in Wochen mit Krankheitsstunden eine eigene Zeile „Krankheit“; liegen Reservierungen in der Woche, steht darunter „Noch ausstehend“: die reservierte Zeit, die noch nicht erledigt ist (an künftigen Tagen die ganze Reservierung; heute erledigt ein Ist-Slot derselben Kategorie je einen Reservierungs-Slot, gleich zu welcher Zeit, und die Zeile „geplant …“ entfällt dann; die Reservierung selbst bleibt unverändert, auch am Rechner — Näheres unter [bekannte Grenzen](docs/known-limitations.md)). Ein Tag antippen öffnet den Editor (Ist-Zeit, ab morgen standardmäßig die Reservierung); er zeigt die Netto-Zeit je Slot und für den ganzen Tag, bietet für das Ende (+30 min bis +8 h) und die Pause eine Schnellwahl und nennt bei einem unvollständigen Slot das fehlende Feld. Ein waagerechter Wisch auf den Zeitfeldern eines Slots verschiebt Start und Ende gemeinsam (Schrittweite unter Einstellungen → Bedienung → „Zeiten verschieben“, Standard 10 Minuten, abschaltbar). Leere Tage laden mit „Eintragen“ ein. „Tag leeren“ löscht einen Tag beim nächsten Abgleich auch am Rechner. Ein am Rechner gelöschter Tag erscheint am Handy als leerer Tag. Unter „Einstellungen“ (Knopf unten links) öffnet sich eine Übersicht: oben der Zustand der Verbindung, darunter in zwei Gruppen je Seite eine Zeile mit ihrem Zustand. „Dieses Handy“: Benachrichtigungen (Schalter und Testbenachrichtigung), Check-in & Check-out (nur mit Reservierungen), Bedienung (Zeiten verschieben, Notizen in der Wochenliste) und Sicherheit & Speicher (App-Sperre, dauerhafter Speicher). „Mit dem Desktop“: Kategorien, Verbindung (Neu koppeln, Trennen; Adresse, Version und Verlauf eingeklappt unter „Technische Details“) und Über die App (Build-Kennung der Web-App, Updates, Reparieren, Debug-Protokoll). Auf dem Handy füllen die Einstellungen den Bildschirm. Zurück geht es mit ‹ oder der Zurück-Geste (Android: Zurück, iPhone: Wisch vom linken Rand; auf dem iPhone noch nicht geprüft). Die Geste schließt auch den Editor und Rückfragen. Der Hinweis, dass der Browser die Daten nicht dauerhaft sichert, lässt sich schließen (er kehrt nach sieben Tagen zurück) und bietet „Dauerhaft sichern“.

**Kategorien am Handy** — Kategorien samt Standardzeiten lassen sich auch auf dem Handy verwalten (Einstellungen → Kategorien); sie werden beim nächsten Abgleich zur App zurückgeschrieben.

**Einrichtung** — Solange das Handy nicht gekoppelt ist, zeigt die Web-App einen kleinen Einrichtungs-Screen mit den Schritten für das jeweilige Gerät: Chrome mit „QR-Code scannen“ und, hinter „Andere Möglichkeiten“, der Eingabe von Adresse und Code im WLAN; Firefox und Safari mit dem Relay-Weg (dort sperrt der Browser das WLAN); auf dem iPhone zuerst die Installation als Web-App.

<img src="docs/screenshots/handy-einrichtung-v1.30.0.png" alt="Einrichtungs-Screen der Web-App mit App-Icon und drei Schritten" width="200">

**App-Sperre** — Optional (Einstellungen → Sicherheit & Speicher → „App mit Geräte-Entsperrung sperren“): Die Web-App verlangt nach einer wählbaren Frist (sofort, nach 1 oder 5 Minuten) die Entsperrung mit der Bildschirmsperre des Handys (Fingerabdruck, Gesicht oder PIN). Ein Neuladen innerhalb der Frist fragt nicht noch einmal. Das ist eine Komfort-Sperre für die Oberfläche; sie verschlüsselt die gespeicherten Daten nicht. Sie braucht eine sichere Verbindung (https) und eine eingerichtete Bildschirmsperre.

**Debug-Protokoll** — Einstellungen → Über die App → Debug-Protokoll zeigt den technischen Zustand der Web-App und ein lokales Protokoll der letzten Fehler und Abgleiche, ohne Adressen, Namen und Zeiten aus Einträgen. Du kannst es kopieren, als Datei teilen und löschen; die Haltezeit ist einstellbar. Es verlässt das Handy nie von selbst.

**Trennen** — Einstellungen → Verbindung → „Trennen und lokale Daten löschen“ meldet das Handy am Rechner ab und löscht alle Daten auf dem Handy; danach steht wieder der Einrichtungs-Screen da. Vorher fragt die Web-App nach, gleicht ab und nennt, wie viele Änderungen noch nicht am Rechner sind. Die Abmeldung läuft im WLAN direkt, über den Relay liegt sie bereit, bis sich der Rechner verbindet. Im WLAN erfährt der Rechner sie nur, wenn er gerade erreichbar ist; sonst bleibt das Gerät dort in der Liste, bis du es entfernst. Grenzen: [bekannte Grenzen](docs/known-limitations.md#handy-trennen-499-bekannte-grenzen).

**Erinnerungen aufs Handy** — Die Erinnerungen (Reservierung, monatliche und tagesbezogene Sende-Erinnerung) kommen auf Wunsch als Push-Benachrichtigung aufs Handy, **auch wenn der Rechner aus ist**. Einschalten: Einstellungen → Erinnerungen → „Auch aufs Handy senden“, danach in der Web-App (Einstellungen → Benachrichtigungen) den Schalter „Erinnerungen auf diesem Handy“ einschalten. Ob alles ankommt, prüfst du mit „Testbenachrichtigung“ (Einstellungen → Mobil am Rechner oder Einstellungen → Benachrichtigungen in der Web-App). Dafür läuft ein kleiner Weiterleitungsdienst im Internet (der **Push-Relay**, ein Cloudflare Worker, Quelltext in `relay/`). Er kennt nur Zeitpunkte, das Abo deines Browsers und einen Text, den nur dein Handy entschlüsseln kann — keine Arbeitszeiten, Kategorien oder Namen. Fällt er aus, kommen keine Push-Erinnerungen; alles andere läuft weiter. Bekannt: Unter Android/Chrome zeigt die Benachrichtigung neben dem Logo der Web-App rechts einen grauen Kreis mit einem „X“ (vermutlich ein Platzhalter von Chrome, siehe [#357](https://github.com/Xveyn/Zeiterfassung/issues/357)). Geprüft sind Chrome auf Android, Safari auf dem iPhone (dort als installierte Web-App) und Firefox auf Android (siehe Tabelle oben); Details, was der Relay sieht, und die Grenzen: [Bekannte Einschränkungen](docs/known-limitations.md#push-relay-331-ein-neuer-vertrauens-ort). Wer den Relay selbst betreiben möchte (eigenes Cloudflare-Konto, kostenloser Plan), findet die Einrichtung in [`relay/README.md`](relay/README.md).

**Check-in & Check-out** *(ab 1.31.0)* — Optional (in der Web-App: Einstellungen → Check-in & Check-out; die Seite gibt es, wenn am Rechner „Reservierungen verwenden“ an ist): Zu einer Reservierung von heute tippst du im Tages-Editor unter „Geplant“ auf „Check-in“, wenn du anfängst, und später auf „Check-out“; daraus wird ein normaler Zeitblock mit den tatsächlichen Zeiten, der wie jeder andere zum Rechner geht. Start und Ende lassen sich dabei korrigieren (auch per Wisch auf dem Zeitfeld), „Check-in verwerfen“ nimmt ein versehentliches Einchecken zurück. Auf Wunsch erinnert das Handy zum Beginn und zum Ende (von 15 Minuten vorher bis 15 Minuten danach), ein Tipp auf die Benachrichtigung öffnet gleich Check-in bzw. Check-out. Diese Erinnerungen brauchen nur die Benachrichtigungen der Web-App, nicht „Auch aufs Handy senden“ am Rechner. Einzelne Kategorien lassen sich ausnehmen; Reservierungen ohne Kategorie sind nicht eincheckbar. Wer das Auschecken vergisst, sieht danach in der Woche einen Hinweis, und die Web-App öffnet beim Start den Check-out. Die laufende Schicht bleibt auf dem Handy, der Rechner sieht erst den fertigen Zeitblock.

<img src="docs/screenshots/handy-checkout-v1.31.0.png" alt="Check-out-Dialog der Web-App: Kategorie Projekt, Start 08:00, Ende 12:35, Pause 30 Minuten und eine Notiz, darunter Check-in verwerfen, Abbrechen und Speichern" width="200">

**Geräte verwalten:** Einstellungen → Mobil zeigt die gekoppelten Handys mit „zuletzt …“ und „gültig bis …“. Ein Gerät ist 30 Tage ab seinem letzten Abgleich gekoppelt, danach koppelst du neu (die Einträge auf dem Handy bleiben dabei erhalten). „Widerrufen" und „Alle widerrufen" sperren Handys sofort aus; widerrufene Geräte verschwinden aus der Liste (das Handy meldet beim nächsten Abgleich, dass es neu gekoppelt werden muss). Hat sich ein Handy selbst getrennt, zeigt der Rechner das als Hinweis (Dialog, bei verstecktem Fenster ein Toast im Infobereich) und führt es in der Liste als „vom Handy getrennt“, bis du es mit „Entfernen“ aus der Liste nimmst.

**Sicherheit in Kürze:** Die Verbindung im WLAN ist nicht per HTTPS gesichert, aber **Ende-zu-Ende verschlüsselt** (AES-256-GCM): wer im selben WLAN mitliest, sieht weder Einträge noch Kategorien noch das Gerätetoken im Klartext und kann Anfragen weder fälschen noch wiedereinspielen. Sichtbar bleibt, dass ein Handy mit deinem Rechner spricht, wann und wie viel. Der Schlüssel entsteht beim Koppeln und liegt nur auf Handy und Rechner — am Rechner im Schlüsselbund des Betriebssystems, ohne Schlüsselbund in einer nur für dein Benutzerkonto lesbaren Datei. Der Rechner speichert vom Gerätetoken nur einen Hash, lauscht nur auf der gewählten Adresse, und die Funktion lässt sich jederzeit ausschalten. Die Push-Erinnerungen und der Relay-Weg für iPhone, iPad und Firefox sind eine Ausnahme vom „bleibt im WLAN“: dafür spricht dein Handy mit dem Relay im Internet (Cloudflare) — er sieht bei den Push-Erinnerungen Zeitpunkte und verschlüsselten Text, beim Abgleich Metadaten (dass und wann, wie groß, IP-Adressen), nie Arbeitszeiten. Datenflüsse im Einzelnen: [`docs/datenschutz.md`](docs/datenschutz.md). Grenzen: [`docs/known-limitations.md`](docs/known-limitations.md#handy-erfassung-221-bekannte-grenzen) und für den Relay-Weg [`docs/known-limitations.md`](docs/known-limitations.md#abgleich-über-den-relay-358-ein-zweiter-vertrauens-ort).

## Einstellungen

Über das Zahnrad-Symbol (⚙) im Header konfigurierbar:

| Einstellung | Beschreibung |
|-------------|-------------|
| **Absender** | Eigene Gmail-Adresse — kommt aus dem Google-Konto (Tab Google), nicht einzutragen |
| **Empfänger** | E-Mail-Adresse für den Report über Gmail (Tab Versand); SMTP-Konten tragen je einen eigenen |
| **Dein Name** | Eigener vollständiger Name (erscheint im PDF-Bericht und beim Teilen) |
| **Standard-Pause** | Standardmäßige Pausendauer in Minuten |
| **Pausenpflicht-Warnung** | Warnen, wenn die Pause die Mindestpause nach § 4 ArbZG unterschreitet (Standard: an) |
| **Nur Werktage** | Wochenende (Sa/So) überall ausblenden — Kalender, Standardzeiten und Bericht. Überstimmt „Wochenende (Sa/So) im Kalender anzeigen"; Daten bleiben erhalten |
| **Vorabversionen anbieten** | Auch Pre-Releases als Update anbieten und melden (Standard: aus, gerätelokal) |
| **Betreff** | E-Mail-Betreff mit Platzhaltern |
| **Anrede** | Anrede im E-Mail-Text |
| **Inhalt** | E-Mail-Body mit Platzhaltern |
| **Gruß** | Abschluss der E-Mail (mehrzeilig, Zeilenumbruch mit Enter) |
| **Autostart** | App minimiert bei Systemanmeldung starten (Windows/macOS/Linux) |
| **Skalierung bei Monitorwechsel automatisch anpassen** | Nur Linux (Tab „App“): startet die App bei geänderter Desktop-Skalierung selbst neu, wenn gerade nichts offen ist und nichts läuft (Standard: aus, gerätelokal); ohne den Schalter weist nur ein Banner mit „Neu starten“ darauf hin |
| **Lokale API** | Tab „API“: lokale HTTP-API ein-/ausschalten, Port, Status, Token kopieren oder neu erzeugen (Standard: aus, gerätelokal) |
| **Erinnerungen** | Tab „Erinnerungen“: Toast bei fälligen Reservierungen (Vorlaufzeit) und Erinnerung ans Verschicken; im Abschnitt „Handy“ „Auch aufs Handy senden“ (Push über den Relay, nur mit eingeschalteter Handy-Erfassung) und optional „Toast am Desktop unterdrücken“ |
| **Reservierungen verwenden** | Tab „Arbeitszeit“: schaltet die zukünftigen Soll-Zeiten ein (auch ohne Google-Kalender); ohne den Schalter sind Reservierungen in der App, der API und am Handy unsichtbar |
| **Mobil** | Tab „Mobil“: Handy-Erfassung ein-/ausschalten, Port, Adresse, Obergrenze des Verlaufs („Verlauf bis zu“, höchstens 365 Tage), Status, gekoppelte Geräte, Koppeln und Widerrufen, Testbenachrichtigung ans gewählte Handy (Standard: aus, gerätelokal) |
| **Synchronisation** | Multi-Device-Sync via Google Drive aktivieren (siehe Abschnitt oben) |
| **Berechtigungen** | Zeigt, welche Google-Berechtigungen (OAuth-Scopes) das Konto der App gewährt hat — inkl. solcher, die noch gewährt, aber zurzeit ungenutzt sind. Daneben steht auf einen Blick „n von m Berechtigungen": ✓ alles da, ○ eine zuschaltbare Funktion wartet noch auf ihre Freigabe, ✗ eine Grundberechtigung fehlt (dann klappt auch der Mail-Versand nicht) |
| **Anmeldung** | Ob die Google-Anmeldung noch trägt: ✓ gültig, „nicht angemeldet", ⚠ abgelaufen (dann „Google neu verbinden") oder „nicht prüfbar (offline)". Ergänzt die Zeile darüber: die sagt, *welche* Freigaben erteilt sind, diese, *ob* die Anmeldung noch funktioniert — beides kann auseinanderfallen. Wird beim Öffnen geprüft, ohne Browser; lässt sich die Anmeldung still erneuern, passiert das dabei |

### Platzhalter in E-Mail-Vorlagen

| Platzhalter | Wird ersetzt durch |
|-------------|-------------------|
| `{zeitraum}` | Datumsbereich, z.B. "01.03.2026 – 31.03.2026" |
| `{gesamt}` | Gesamtstunden, z.B. "168.5h" |

## Plattform-Kompatibilität

Die App läuft auf **Windows, macOS und Linux**. Plattformspezifische Features werden automatisch erkannt:

> **macOS ohne Gewähr:** Für macOS steht derzeit kein Testgerät zur Verfügung. Jedes Release enthält einen macOS-Build, und die automatischen Tests laufen auch auf macOS, sofern GitHub dafür einen Rechner bereitstellt. Bedienung und Darstellung prüft dort aber niemand von Hand; ein ✓ in der Spalte macOS heißt deshalb „umgesetzt“, nicht „auf einem Mac geprüft“. Fehlerberichte sind willkommen: [Issue anlegen](../../issues/new/choose).

| Feature | Windows | macOS | Linux |
|---------|---------|-------|-------|
| Kalender & Zeiterfassung | ✓ | ✓ | ✓ |
| PDF-Report & E-Mail-Versand | ✓ | ✓ | ✓ |
| Einstellungen & Vorlagen | ✓ | ✓ | ✓ |
| Taskbar-Icon (AppUserModelID) | ✓ | — (nicht nötig) | — (nicht nötig) |
| Window-Icon | ✓ (`.ico`) | ✓ (`.png` Fallback) | ✓ (`.png` Fallback) |
| Autostart bei Anmeldung | ✓ (Registry HKCU Run) | ✓ (LaunchAgent plist) | ✓ (`.desktop`-Datei) |
| Eintrag im Anwendungsmenü | ✓ (Startmenü, vom Setup) | ✓ (`Zeiterfassung.app` in `/Applications`) | ✓ (`.desktop` in `~/.local/share/applications/`, von der App beim Start geschrieben) |
| Infobereich-Icon (Tray) | ✓ (pystray) | ○ (NSStatusItem, Opt-in `ZEIT_MACOS_TRAY=1`) | ✓ (StatusNotifierItem) |
| Standalone-Binary (PyInstaller) | ✓ (`.exe`) | ✓ (`.app` Bundle) | ✓ (AppImage) |
| Update aus der App | ✓ (lädt, prüft, installiert; per Knopf mit Neustart, beim Beenden ohne) | — (Download im Browser) | ✓ (lädt, prüft, ersetzt die AppImage; per Knopf mit Neustart, beim Beenden ohne) |
| Handy-Erfassung (Server in der App) | ✓ (Firewall fragt beim ersten Einschalten) | ✓ | ✓ |

○ = implementiert, aber bis zum manuellen Plattform-Test dormant. Das Linux-Tray
spricht StatusNotifierItem über D-Bus (KDE Plasma, XFCE, GNOME mit
AppIndicator-Extension) und schaltet sich ein, sobald die Sitzung einen
Infobereich dafür hat; ohne ihn bleibt es aus, und die App sagt beim Einschalten,
woran es liegt. Unter Wayland holt ein Klick das Fenster zurück, das Anheben in den
Vordergrund darf der Compositor aber verweigern.

## Datenspeicherung

Alle Daten liegen lokal in einem Ordner (Pfad je nach Plattform, siehe unten).
Das meiste sind JSON-Dateien — `instance-secret`, `api-token` und das Protokoll sind es nicht.

**Deine Daten:**

- **zeiterfassung.json** — Zeiteinträge (Schlüssel: ISO-Datum `YYYY-MM-DD`)
- **reservations.json** — Reservierungen, also zukünftige Soll-Zeiten (eigenes Konzept neben den Ist-Zeiten)
- **vacations.json** — Urlaubszeiträume. Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **sick.json** *(ab 1.30.0)* — Krankheitstage mit den Stunden je Tag (Gesundheitsdaten). Reist über den Drive-Sync und zum gekoppelten Handy, nie in eine Teilen-Datei oder den Google Kalender
- **settings.json** — Benutzereinstellungen
- **conflicts.json** — Lokaler Spiegel der Sync-Konflikte (nur vorhanden bei mindestens einem registrierten Konflikt — aus dem Drive-Sync oder der Handy-Erfassung)
- **sync_history.json** — Marker „wurde auf diesem Gerät je synchronisiert/abgeglichen"; schützt gelöschte Tage davor, nach einer beschädigten `settings.json` zurückzukehren
- **sync-apply.journal** — Write-Ahead-Journal des Sync-Abgleichs; existiert normalerweise nur währenddessen. Bleibt es liegen (Absturz, gesperrte Datei), führt der nächste Start es mit dem aktuellen Stand zusammen; neuere Eingaben bleiben dabei erhalten
- **logs/zeiterfassung.log** — Protokoll: Einstellungen → App → „Log-Ordner öffnen“ führt direkt hin

Neben diesen Dateien kann `<datei>.corrupt-<Zeitstempel>` liegen: die Sicherung vor einer Reparatur beschädigter Zeitdaten (es bleiben die neuesten fünf je Datei). Sie ist eine volle Kopie deiner Zeiten, behandle sie wie die Hauptdatei; Deinstallation und „Zeiterfassung entfernen“ räumen sie mit ab. Unter Windows liegt nach einem Update aus der App außerdem `update.log` dort, das Protokoll des Update-Helfers (Zeitpunkte, Ergebnis des Installers).

**Zugangsdaten** (siehe Sicherheitshinweis unten):

- **credentials.json** — dein OAuth-Client aus der Google Cloud Console; legst du selbst dort ab (siehe Gmail-Einrichtung oben)
- **token.json** — OAuth-Token für Gmail, Drive und ggf. Kalender (wird automatisch erneuert)
- **webhooks.json** — Webhook-Konfiguration **inklusive** Zugangstoken bzw. HMAC-Schlüssel. Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **smtp.json** — SMTP-Kontokonfiguration; das Passwort liegt darin nur, wenn kein Schlüsselbund verfügbar war (Datei-Fallback, dann im Klartext). Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **instance-secret** — schützt den lokalen Kanal, über den eine zweite Instanz das vorhandene Fenster nach vorn holt
- **api-token** — Zugriffstoken der lokalen HTTP-API; nur vorhanden, wenn die API einmal eingeschaltet war. Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **mobile_devices.json** — die gekoppelten Handys der Handy-Erfassung: Name, Zeitpunkte und nur ein **Hash** des Gerätetokens, nie das Token selbst. Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **mobile_keys.json** — wo der Schlüssel eines gekoppelten Handys liegt: im Schlüsselbund des Betriebssystems oder, wenn keiner verfügbar ist, in dieser Datei selbst (dann nur für dein Benutzerkonto lesbar). Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **mobile_relay.json** — je gekoppeltem Handy das Zufallsgeheimnis, mit dem der Push-Relay das Handy erkennt (nur vorhanden, wenn Push-Erinnerungen eingerichtet wurden; nur für dein Benutzerkonto lesbar). Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **mobile_box.json** — die Box-Geheimnisse der Handy-Erfassung über den Relay (je gekoppeltem Handy eines, dazu ein offenes beim Koppeln); getrennt von `mobile_relay.json`, nur für dein Benutzerkonto lesbar. Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit
- **mobile_box_cursor.json** — je Relay-Box der zuletzt gelesene Stand, damit nach einem Neustart keine Nachricht doppelt ankommt; enthält nur Hashes der Box-Geheimnisse, kein Geheimnis. Gerätelokal: reist bewusst **nicht** über den Drive-Sync mit

Bei aktivem Sync liegt zusätzlich in deinem Google Drive eine versteckte Datei `zeiterfassung-sync.json` im `appDataFolder` — nicht über die Drive-Web-Oberfläche sichtbar, nur die App kommt dran.

Speicherort je nach Plattform:

| Plattform | Pfad |
|-----------|------|
| Windows (installiert) | `%LOCALAPPDATA%\Programs\Zeiterfassung\` |
| macOS (installiert) | `~/Library/Application Support/Zeiterfassung/` |
| Linux (AppImage) | `$XDG_DATA_HOME/Zeiterfassung/` (Fallback `~/.local/share/Zeiterfassung/`) |
| Entwicklung (Source) | Projekt-Root |

> **Sicherheitshinweis:** Mehrere Dateien im Datenordner sind Geheimnisse, keine
> Nutzerdaten. `token.json` enthält einen langlebigen
> OAuth-Refresh-Token, der laufenden Zugriff auf dein Google-Konto
> (Gmail-Versand, Drive-Sync, ggf. Kalender) gewährt. `webhooks.json` enthält
> die Zugangstoken bzw. HMAC-Schlüssel deiner Webhook-Ziele. `smtp.json`
> enthält die SMTP-Kontodaten und, nur im Datei-Fallback, das Mail-Passwort.
> `instance-secret` schützt den lokalen Single-Instance-Kanal. `api-token` ist der
> Zugang zur lokalen API, `mobile_keys.json` (nur im Datei-Fallback) enthält die
> Schlüssel der gekoppelten Handys, `mobile_relay.json` deren Relay-Geheimnisse und `mobile_box.json` deren Box-Geheimnisse.
>
> **Mit verfügbarem Schlüsselbund** (Windows
> Anmeldeinformationsverwaltung / macOS-Schlüsselbund / Linux Secret Service)
> liegen Refresh-Token,
> Webhook-Secrets, SMTP-Passwort und die Geräteschlüssel der gekoppelten Handys
> dort statt im Klartext in diesen Dateien —
> sie tragen dann nur noch einen Verweis auf den Schlüsselbund-Eintrag. Ist
> kein Schlüsselbund verfügbar, bleibt es wie oben beschrieben: das jeweilige
> Secret steht im Klartext in der Datei.
>
> Diese Dateien werden gleich gehärtet: unter macOS/Linux per `chmod 0600`
> nur für deinen Benutzer lesbar; unter Windows setzt die App per `icacls` eine
> eigene ACL — geerbte Rechte (SYSTEM, lokale Administratoren) entfallen,
> Zugriff hat nur dein Benutzerkonto. Beides ist Zugriffsschutz auf
> Dateiebene, keine Verschlüsselung, und gilt unverändert für alle Werte, die
> (im Datei-Fallback oder im Alt-Format) dort stehen. **Wer den
> Daten-/Installationsordner kopiert, sichert oder in die Cloud
> synchronisiert, nimmt die dort verbliebenen Klartext-Secrets mit** —
> behandle den Ordner entsprechend vertraulich und gib ihn nicht weiter. Für
> `credentials.json` gilt dasselbe Weitergabe-Verbot; sie gewährt für sich
> genommen aber keinen Zugriff auf dein Konto und wird deshalb nicht gehärtet.
>
> Bei Verdacht auf Kompromittierung: den Zugriff in den
> [Google-Kontoeinstellungen](https://myaccount.google.com/permissions) entziehen
> und `token.json` löschen (die App startet beim nächsten Versand einen neuen
> Anmelde-Flow); Webhook-Secrets beim jeweiligen Zielsystem neu vergeben.
>
> Die Windows-Deinstallation entfernt diese Dateien automatisch und räumt
> zuvor auch die zugehörigen Schlüsselbund-Einträge ab. Das beendet den
> Zugriff auf diesem Rechner — die erteilte Freigabe im Google-Konto bleibt
> bestehen, bis du sie dort zurückziehst.

## Vollständig entfernen

**Windows:** Unter „Apps & Features" deinstallieren. Der Uninstaller räumt Zugangsdaten,
Schlüsselbund-Einträge und den Autostart-Eintrag ab, löscht am Relay die Boxen und
Push-Geräte gekoppelter Handys und fragt, ob auch deine Daten (Zeiten, Einstellungen,
Protokoll) weg sollen.

**macOS und Linux** haben keinen Uninstaller — das Löschen der App räumt weder
den Datenordner noch den Autostart noch den Schlüsselbund auf. Ab 1.24.0
erledigt das der Button „Zeiterfassung entfernen“ (Einstellungen → App →
Daten) in einem Schritt, bis auf die Programmdatei selbst. Von Hand, in
dieser Reihenfolge (der Schlüsselbund-Schritt muss **vor** dem Löschen des
Datenordners laufen, denn die Schlüssel stehen in den Dateien dort):

1. **Autostart ausschalten:** Einstellungen → App → „Autostart", dann App beenden.
2. **Schlüsselbund abräumen**, einmal von Hand:
   - macOS: `/Applications/Zeiterfassung.app/Contents/MacOS/Zeiterfassung --forget-secrets`
   - Linux: `./Zeiterfassung-*.AppImage --forget-secrets`

   Der Aufruf öffnet kein Fenster; ist der Relay nicht erreichbar, wartet er bis zu 10 Sekunden.
   Er entfernt Refresh-Token, Webhook-Secrets, SMTP-Passwörter und die Geräteschlüssel der
   gekoppelten Handys und löscht am Relay deren Boxen und Push-Geräte.
3. **App löschen:** macOS `/Applications/Zeiterfassung.app` in den Papierkorb,
   Linux die AppImage-Datei.
4. **Datenordner löschen** (enthält Zeiten samt Sicherungskopien, Einstellungen, `token.json`,
   `webhooks.json`, `smtp.json`, `api-token`, `mobile_*.json`, Protokoll und auf Linux das Menü-Icon):
   - macOS: `~/Library/Application Support/Zeiterfassung/`
   - Linux: `$XDG_DATA_HOME/Zeiterfassung/` (Fallback `~/.local/share/Zeiterfassung/`)
5. **Reste prüfen**, falls Schritt 1 ausgelassen wurde:
   - macOS: `~/Library/LaunchAgents/com.margenheld.zeiterfassung.plist` — vorher
     `launchctl unload` darauf ausführen, sonst bleibt der Dienst bis zur nächsten
     Abmeldung geladen.
   - Linux: `$XDG_CONFIG_HOME/autostart/Zeiterfassung.desktop` (Fallback
     `~/.config/autostart/`, Autostart; der genaue Ort steht in Einstellungen → App unter
     „Autostart“) und `$XDG_DATA_HOME/applications/Zeiterfassung.desktop` (Fallback
     `~/.local/share/applications/`, Anwendungsmenü). Wer `appimaged` oder
     AppImageLauncher nutzt, findet dort zusätzlich einen Eintrag
     `appimagekit_<hash>-Zeiterfassung.desktop`.

Die Einträge im Schlüsselbund, falls `--forget-secrets` nicht lief, stehen in der
„Schlüsselbundverwaltung" (macOS) bzw. „Passwörter und Schlüssel" (Linux) unter
dem Namen `Zeiterfassung` (SMTP-Passwörter) und `Zeiterfassung:<Schlüssel>`
(Refresh-Token, Webhook-Secrets) bzw. `Zeiterfassung:mobile:<Geräte-ID>` (Geräteschlüssel der Handys).

**Auf allen Plattformen:** Die Freigabe im Google-Konto bleibt bestehen, bis du
sie unter [myaccount.google.com/permissions](https://myaccount.google.com/permissions)
zurückziehst. Mit aktivem Drive-Sync liegt dort außerdem die versteckte
Sync-Datei im `appDataFolder`. Der Entzug der Freigabe löscht sie nicht
zwingend; in Google Drive unter Einstellungen → „Apps verwalten" lassen sich
die ausgeblendeten App-Daten gezielt löschen. Hast du Erinnerungen aufs Handy
eingerichtet, schalte in der Web-App die Benachrichtigungen aus oder trenne sie:
sonst meldet sie sich beim nächsten Speichern am Relay neu an.

## Mitentwickeln

Die App aus dem Quellcode starten, Tests laufen lassen, selbst bauen oder einen
Pull Request aufmachen: Das steht in **[CONTRIBUTING.md](CONTRIBUTING.md)** —
Voraussetzungen und Setup, Projektstruktur, Build je Plattform, Tests und die
Konventionen des Projekts.

## Lizenz

Veröffentlicht unter der [MIT-Lizenz](LICENSE) — frei nutz-, änder- und weiterverbreitbar bei Erhalt des Copyright-Hinweises.

Die App bündelt im Installer Drittanbieter-Bibliotheken mit eigenen Lizenzen (u.a. pystray unter LGPL-3.0 sowie die Google-API- und xhtml2pdf-Pakete unter Apache-2.0). Deren Lizenztexte gelten unverändert fort. `scripts/build.py` erzeugt dafür beim Bauen automatisch eine `THIRD-PARTY-NOTICES.txt` (via `pip-licenses`) und liefert sie in jedem Artefakt mit — im Windows-Setup und der AppImage neben der Anwendung, unter macOS in `Zeiterfassung.app/Contents/Resources/`.
