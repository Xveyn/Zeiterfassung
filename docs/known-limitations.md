# Known Limitations

Persistente, bewusst (noch) nicht umgesetzte Limitierungen. Wird ergänzt, wenn neue dazukommen.

## Sync: Tombstone-Kompaktierung ist manuell

Mit dem Multi-Device-Sync-Feature (Design: [`superpowers/specs/2026-05-14-multi-device-sync-design.md`](superpowers/specs/2026-05-14-multi-device-sync-design.md)) entstehen drei Arten von Tombstones:

- **Eintrags-Tombstones:** Gelöschte Tageseinträge bleiben als `{"deleted": true, "modified_at": ...}` im Sync-File, damit ein Delete sich gegen ein veraltetes Save eines anderen Geräts durchsetzt (Last-Write-Wins).
- **Konflikt-Tombstones:** Aufgelöste Konflikte (`resolved: true`) bleiben in der `conflicts`-Liste, damit andere Geräte die Resolution propagieren bzw. nicht versehentlich denselben Konflikt erneut anlegen.
- **Reservierungs-Tombstones:** Gelöschte Reservierungen bleiben als Marker liegen, bis der Kalender-Abgleich sie einlöst — sie steuern, dass das zugehörige Google-Kalender-Event beim nächsten Reconcile mit gelöscht wird (`reservations_sync._merge_one_date`, Fall 3).

**Praktische Auswirkung:** Bei normalem Gebrauch ist das viele Jahre unproblematisch — Größenordnung Kilobyte pro Jahr.

### Automatisch aufgeräumt: Geräte, die nie gesynct/abgeglichen haben

Seit 1.19.1 (Audit N6) verwirft die App beim Start Tombstones, die nie einen
Abnehmer bekommen können: `sync.drop_orphan_tombstones` (Eintrags-Tombstones)
und `reservations_sync.drop_orphan_reservation_tombstones`
(Reservierungs-Tombstones), gebündelt in `main._sweep_orphan_tombstones`. Ohne
Drive-Sync bzw. Kalender-Abgleich gibt es niemanden, gegen den ein Tombstone je
wirken könnte — und die Kompaktierung als einziger anderer GC-Pfad hängt am
Google-Tab, ist ohne Sync also gar nicht erreichbar.

Die Bedingung ist bewusst eng: Das jeweilige Feature muss **nie** aktiv gewesen
sein (`never_synced` / `never_reconciled`), nicht bloß gerade aus. Wer den Sync
abschaltet, dessen Remote kennt die gelöschten Tage weiter — fiele der Tombstone
hier, kämen sie beim Wiedereinschalten zurück.

Gegen einen Settings-Reset ist der Sweep zusätzlich abgesichert (Audit M4): ein
korruptes `settings.json` setzt `Settings` auf Defaults zurück, ein tatsächlich
gesyncter Rechner sähe dann wie „nie gesynct" aus und verlöre irreversibel seine
Tombstones (Resurrection gelöschter Tage). Die dauerhafte Gegenprobe ist ein
eigener, write-once geschriebener Marker neben den Nutzerdaten
(`sync_history.json`) — ist er gesetzt, unterbleibt der jeweilige Sweep. Die
Semantik ist durchgängig fail-safe: im Zweifel Tombstones behalten.

**Für Geräte, die am Sync teilnehmen, ändert das nichts** — dort wachsen die
Tombstones weiter, bis die Kompaktierung einmal ausgelöst wird.

### Manuelle Kompaktierung

In den Einstellungen steht im Tab **Google** die Aktion **„Sync-Daten kompaktieren"**: Sie entfernt alle Eintrags- und Konflikt-Tombstones fleet-weit endgültig. Einmal ausführen genügt — alle anderen Geräte übernehmen die Bereinigung beim nächsten normalen Sync automatisch (über das `meta.gc_watermark`-Feld im Sync-Doc, Schema v2).

**Warum manuell statt automatisch:** In einem verteilten LWW-System ist sicheres automatisches GC ein bekannt hartes Problem. Sobald ein Tombstone weg ist, ist die Information „dieser Tag wurde gelöscht" verloren. Ein Gerät, das den Delete nie gesehen hat und noch einen lebenden Eintrag desselben Tages hält, würde ihn wieder auferstehen lassen (Resurrection). Die einzig vollständig sichere Vorbedingung — „alle Geräte haben den Tombstone gesehen" — lässt sich nicht zuverlässig automatisch ableiten. Die Kompaktierung wird daher zu einer bewussten, vom Nutzer ausgelösten Einmal-Aktion, die erfordert, dass alle Geräte aktuell und synchronisiert sind. Ausführliche Begründung: [`superpowers/specs/2026-06-09-tombstone-gc-design.md`](superpowers/specs/2026-06-09-tombstone-gc-design.md).

**Bedingung vor dem Ausführen:** Alle Geräte müssen auf einer Version mit Kompaktierungs-Support laufen und kürzlich synchronisiert haben. Ein älteres Remote-Doc hebt die Aktion vor dem Kompaktieren aufs aktuelle Schema; abgebrochen wird nur, wenn ein Gerät ein **neueres** Schema geschrieben hat, das diese Version nicht versteht (`sync_runtime.run_compaction_blocking`, Grund `newer_version`).

### Akzeptierte Restrisiken

- **Altes Gerät offline während der Kompaktierung:** Ein Gerät auf einer Version ohne Kompaktierungs-Support, das beim Kompaktieren offline ist und danach mit veralteten, lebenden Daten zurückkehrt, kann Resurrection auslösen, weil es die Self-Heal-Suppression nicht kennt. Mitigation: die Bestätigung vor dem Ausführen; ein solches Gerät erkennt die App nicht — bewusst akzeptiert.
- **v2-Gerät mit Offline-Edit vor dem Watermark:** Ein v2-Gerät, das beim Kompaktieren offline war und einen lebenden Eintrag mit `modified_at` vor dem Watermark hält, verliert diesen Eintrag beim Zurückkehren (Regel 2 — Self-Heal-Suppression). Extrem selten in der Praxis (offline gewesene Geräte haben typischerweise keine alten unbewegten Einträge).
- **Clock-Skew:** Wie im bestehenden Sync — bei grob synchronen Uhren vernachlässigbar.

## Sync: Last-Write-Wins hängt an den Geräte-Uhren

Welcher von zwei Ständen gewinnt, entscheidet der Zeitstempel der Änderung —
eine Wanduhr-Zeit, sekundengenau, als Text verglichen (`sync._lww_key`). Das
setzt halbwegs synchrone Uhren voraus: geht die Uhr eines Geräts deutlich vor,
gewinnen seine Änderungen, auch wenn sie in Wahrheit älter sind; geht sie nach,
verliert es. Bei den üblichen, per NTP gestellten Uhren ist das
vernachlässigbar; ein Gerät mit falsch gestellter Uhr ist die bekannte Grenze.
Kennt das Gerät den früheren Stand schon und geht seine Uhr höchstens 15 Minuten nach,
gewinnt bei Arbeitszeiten trotzdem die spätere Änderung: ihr Stempel liegt dann eine
Sekunde über dem früheren. Einen unnötigen Konflikt kann es dabei weiterhin geben.

Ändern zwei Geräte denselben Tag **in derselben Sekunde** unterschiedlich,
gewinnt vorläufig der Stand mit der größeren Geräte-ID (danach entscheidet der
Wert selbst) — auf beiden Geräten derselbe, sodass die Stände nicht
auseinanderlaufen (#142; vorher gewann die jeweils fremde Seite). Der Konflikt
wird trotzdem erkannt und im Konfliktdialog zur Entscheidung vorgelegt; die
Wahl nach Geräte-ID ist nur der Platzhalter bis dahin.

## Windows: Aufblitzen der hellen Titelleiste — behoben, mit Rest

Dialoge blitzten beim Öffnen kurz mit heller Titelleiste auf (gemessen
~56 ms), weil `apply_dark_titlebar` die Umfärbung per `window.after(100, …)`
aufschob, der Dialog aber schon vorher sichtbar war.

**Behoben:** Dialoge werden seit [Xveyn#34] verborgen aufgebaut
(`create_dialog` → `withdraw`) und erst von `center_dialog_on_parent`
sichtbar gemacht, wenn die Titelleiste bereits dunkel ist. Begründung und
die daran hängende Paarungs-Regel: [`CLAUDE.md`](../CLAUDE.md), Abschnitt
„Dialog-Styling".

**Was bleibt:** das **Hauptfenster**. Es ist von Anfang an sichtbar und hat
die Klammer aus `create_dialog`/`center_dialog_on_parent` nicht — beim Start
und beim Wiederherstellen aus dem Tray kann die Titelleiste weiterhin kurz
hell erscheinen. Derselbe Trick ginge dort nicht ohne Weiteres: ein
verborgen gestartetes Hauptfenster müsste sein `deiconify` mit dem
Tray-/`--minimized`-Pfad abstimmen.

**Sackgasse, die man nicht zweimal gehen muss:** das Fenster stattdessen per
`-alpha 0.0` unsichtbar zu halten. Ein Toplevel, das `-alpha` **vor** dem
`geometry()`-Aufruf bekommt, ignoriert die Positionierung dauerhaft (direkt
nach der Erzeugung: `+0+0`; nach einem ersten `update_idletasks`: ein
anderer falscher Offset). Auf Tk 8.6.15 reproduziert.

[Xveyn#34]: https://github.com/Xveyn/Zeiterfassung/issues/34

## Dialoge: Grab bei nativen Dialogen unter X11

Tk kennt keinen Grab-Stack. Jeder modale Dialog merkt sich deshalb seinen
Vorgänger (`chrome.take_modal_grab`, `theme/grab_chain`, [Xveyn#260];
Begründung in [`CLAUDE.md`](../CLAUDE.md), Abschnitt „Dialog-Styling“).
Schließt er, bekommt der Vorgänger den Grab zurück, auch wenn dazwischen ein
Dialog außer der Reihe geschlossen wurde (#602) oder der Vorgänger gerade im
Tray oder minimiert ist (dann bei seinem nächsten Anzeigen, #603). Wird die
App aus dem Tray zurückgeholt, bekommt der Dialog mit dem Grab auch den
Tastaturfokus (#630). Unter X11 nachgeprüft (Xvfb mit openbox), unter Windows
der Grab nach dem Minimieren und der Fokus, unter KDE Plasma (Wayland) der Fokus
nach dem Tray; unter macOS ungeprüft.

- **Native Dialoge unter X11 merken sich ihren Halter selbst.** Jede native
  Meldung (`tkinter.messagebox`, etwa bei einem unerwarteten Fehler) und der
  Dateidialog sind Tk-eigene Fenster außerhalb der Kette und geben den Grab
  beim Schließen an den Halter zurück, den sie beim Öffnen sahen. Schließt der
  Dialog darunter, solange sie offen sind, geht der Grab an ein totes Fenster;
  wird währenddessen ein verborgener Dialog wieder angezeigt, nimmt er den
  Grab nicht, weil sie ihn halten, und wartet weiter. In beiden Fällen sind die
  Einstellungen danach nicht mehr modal, bis der nächste modale Dialog
  geöffnet und geschlossen wird.

[Xveyn#260]: https://github.com/Xveyn/Zeiterfassung/issues/260

## Tests: die Tk-/UI-Schicht ist bewusst nicht automatisiert getestet

Getestet wird **Logik, nicht UI**. Dialog-Aufbau, Grid-Rendering und
Event-Bindings (auch das Rechtsklick-Löschmodell) haben keine automatisierten
Tests — weder headless-simuliert noch per `xvfb` mit echtem Tk.

**Warum:** Der Nutzen trägt die Kosten nicht. Widget-Tests sind die brüchigste
Testsorte — sie brechen bei Layout-Umbauten, ohne dass ein Verhalten kaputt
wäre, und erzeugen damit genau die Sorte Rot, die man wegklickt statt liest.
Dazu käme dauerhaft ein `xvfb`-Pfad in der CI, den sonst nichts braucht. Und
das, was wirklich nur auf der echten Plattform bricht — macOS-Sekundärklick
(`<Button-2>`/Control-Klick, ✕-Delete-Gate), Fenster-Chrome und die Darstellung
des Linux-Trays in Plasma (margenheld/Zeiterfassung#42) — deckt ein
Linux-Framebuffer strukturell ohnehin nicht ab. Beim Linux-Tray zeigt sich
dabei genau der Zuschnitt-Gedanke: die dbusmenu-Logik liegt D-Bus-frei in
`tray.linux.MenuState` und wird überall getestet, die Wire-Ebene gegen einen
echten `dbus-daemon` — offen bleibt nur, was Plasma daraus zeichnet.

**Was stattdessen greift** — das ist der eigentliche Punkt, nicht ein Verzicht
ohne Ersatz:

1. **Zuschnitt statt Testabdeckung.** Verhalten wird konsequent Tk-frei
   herausgezogen und dort getestet: `time_utils`, `sync`, `workweek`,
   `weekly_limit`, `pause_requirement`, `reminders`, `send_reminder`, die
   `*_task`-Kerne der Dialoge. Die kritische Schicht (Persistenz/Sync/Report)
   liegt damit bei ~90 % Abdeckung. Lebt Logik nur im Widget, ist sie am
   falschen Ort — der Fix ist das Herausziehen, nicht ein UI-Test.
2. **Plattform-Verifikation über den Pre-Release** (siehe `CLAUDE.md`,
   „Plattformspezifische PRs"), weil dort echte Fenster auf echten Systemen
   entstehen.

**Was das kostet — offen benannt:** Reine Verdrahtungs- und Crash-Fehler
(„Dialog wirft beim Öffnen", „Speichern liest die falsche Tk-Variable") fallen
erst beim manuellen Test auf. Das ist der akzeptierte Preis; wer eine
Dialog-Verdrahtung umbaut, verifiziert sie von Hand.

**Herkunft:** Audit-Finding **M16** (margenheld/Zeiterfassung#131) stellte die
Grundsatzfrage („schließen oder als akzeptierte Lücke dokumentieren"),
**margenheld/Zeiterfassung#148** schlug den engen `xvfb`-Ausschnitt vor. M16 ist
im Sammel-Issue #131 mit dieser Entscheidung abgehakt, #148 ist geschlossen —
die Entscheidung ist damit getroffen, nicht vertagt. Ältere Specs, die „Audit M16 offen" schreiben, sind an dieser Stelle
überholt.

## Linux: Reste nach dem Löschen der AppImage

Löscht der Nutzer die AppImage, bleiben Menüeintrag und Autostart-Datei
zurück und zeigen ins Leere. Die App kann nicht aufräumen, wenn sie nicht
mehr startet, und das AppImage-Format kennt keinen Deinstallations-Hook.
Gilt gleichermaßen für die zurückbleibenden Nutzerdaten inkl. `token.json`
und `webhooks.json` (#50).

**Ausweg:** vor dem Löschen der AppImage Einstellungen → App →
„Zeiterfassung entfernen“ (seit 1.24.0). Das räumt Schlüsselbund,
Zugangsdaten, Autostart und Menüeintrag ab, auf Wunsch auch Zeiten,
Einstellungen und Protokoll, und nennt danach die AppImage samt Löschbefehl
(unter Linux am 2026-11-26 geprüft, #50). Die Grenzen dieses Wegs stehen
unter „macOS/Linux haben keinen Uninstaller“.

Der Autostart heilt außerdem erst, **nachdem** die neue AppImage einmal
gestartet wurde. Wer die neue Version herunterlädt und nie öffnet, startet
weiter die alte — ohne Hinweis.

Ist zusätzlich `appimaged` oder AppImageLauncher installiert, schreibt eines
dieser Tools beim ersten Start einen eigenen Menüeintrag
(`appimagekit_<hash>-Zeiterfassung.desktop`) neben unserem eigenen. Ergebnis:
zwei Einträge im Anwendungsmenü für dieselbe AppImage. Kein Datenverlust, rein
kosmetisch — die App schreibt ihren eigenen Eintrag unabhängig davon, weil sie
ohne eines dieser Tools sonst gar keinen bekäme.

## Linux: AppImageLauncher 2.2.0 verhindert den Start

Versionen nach 1.31.2 starten nicht, solange AppImageLauncher 2.2.0 installiert ist (#697). Es öffnet jede AppImage
mit einem eigenen, alten Startteil, der die neue Runtime nicht lesen kann. In der Konsole steht
`fuse: memory allocation failed`; beim Start aus dem Menü oder nach einem Selbst-Update erscheint gar nichts.
Im Build lässt sich das nicht umgehen, es betrifft jede AppImage mit der neuen Runtime.

**Ausweg:** AppImageLauncher deinstallieren (die App legt Menüeintrag und Autostart selbst an) oder auf 3.0 aktualisieren,
geprüft mit 3.0.0-beta-3. Nach einem
„Update installieren“ liegt die vorige Version noch als `<Name>.AppImage.old` daneben und startet nach dem Umbenennen.

## Linux (KDE Plasma): nach dem Tray an anderer Stelle

Schließt man das Fenster mit „In den Infobereich minimieren“ ins Tray und holt es
zurück, legt KWin es nach seiner Platzierungsregel neu ab statt an die alte
Stelle (Debian 13, Plasma in der Wayland-Sitzung, im Test rund 230 Pixel höher).
Ins Tray heißt `withdraw()`: der Fenstermanager gibt das Fenster ab und
behandelt es beim Zurückholen wie ein neues. Normales Minimieren behält die
Stelle.

Die alte Position beim Zurückholen selbst zu setzen hilft nicht: KWin legt eine
von Tk gesetzte Position als Ecke des Rahmens aus, Tk merkt sich die Ecke des
Inhalts, und das Fenster wanderte im Test bei jedem Zyklus um eine Titelleiste
tiefer (dieselbe Ursache wie #666, s. `theme.pin_window_size`). Unter Windows ist
das nicht beobachtet; GNOME und macOS sind ungeprüft.

## Linux: Systemskalierung nur über `Xft.dpi`

Die App folgt der Desktop-Skalierung über `Xft.dpi` (Xveyn#167; Begründung in
`CLAUDE.md`, „UI-Skalierung"). Drei Grenzen bleiben:

- **Häkchen, Radiobuttons und Scrollbalken bleiben klein.** Die X11-Themes
  von Tk sind nicht HiDPI-fähig; Schrift und Abstände wachsen, diese
  Elemente nicht. Daran ändert auch Tk 9 nichts.
- **Unscharf, wo der Compositor streckt.** Unter GNOME Wayland und bei KDE
  „Skalierung durch das System" bleibt `Xft.dpi` bei 96; die richtige Größe
  kommt dort vom Compositor, der das XWayland-Fenster als Bitmap streckt. Die
  App skaliert dann bewusst nicht selbst — sonst wäre sie doppelt so groß.
  Scharf wird sie nur mit „Anwendungen skalieren sich selbst" (KDE) oder in
  einer X11-Sitzung.
- **GNOME auf Xorg meldet bei gebrochenen Stufen (125/150/175 %) teils
  200 %**, die App wird dann entsprechend zu groß — über den
  Skalierungsregler in den Einstellungen ausgleichbar.

Der Faktor wird beim Start gelesen. Wechselt man bei laufender App den Monitor
(etwa WQHD @ 100 % ↔ 4K @ 250 %), liest `dpi.system_scale_changed` `Xft.dpi`
alle 5 s neu (`scale_watch.ScaleWatcher`) und blendet bei Abweichung einen
Banner mit „Neu starten" ein (Xveyn#201). Neu gestartet wird nur von selbst, wenn „Skalierung bei Monitorwechsel
automatisch anpassen“ (Einstellungen → App) an ist, und dann erst, wenn
kein Dialog offen ist und nichts im Hintergrund läuft.
Greift nur, wo `Xft.dpi` sich beim Monitorwechsel tatsächlich ändert; ohne
gefundenes `Xft.dpi` beim Start (und unter Tk 9) bleibt der Check aus.

## Skalierungswarnung: knappe Fälle bleiben unerkannt

Die Warnung „Passt nicht auf den Bildschirm“ (Einstellungen → App) vergleicht die
gerechnete Höhe des Fensterinhalts mit der Arbeitsfläche (#668):

- **Unter Linux ist die Arbeitsfläche zu groß angesetzt.** Tk 8.6.16 meldet die
  Bildschirmhöhe minus 30 px, ohne die Leiste des Desktops zu kennen. Die App fragt sie nicht
  selbst ab: `_NET_WORKAREA` gilt nicht je Monitor. Neuere Tk-Stände werten sie selbst aus.
- **Die Titelzeile zählt nicht mit**, auf keiner Plattform.
- **Ein sichtbarer Banner** zählt mit seiner jetzigen Höhe, nicht mit der größeren.
- **Nach einem Monitorwechsel bei laufender App (Linux)** rechnet die Warnung bis zum
  Neustart mit der Systemskalierung und der Arbeitsfläche vom Start.

Fehlen nur wenige Pixel, warnt die App deshalb nicht; nach einem Monitorwechsel kann sie
auch deutlich danebenliegen.

## Windows und macOS: kein Hinweis beim Monitorwechsel

Der Banner aus Xveyn#201 gibt es nur unter Linux.

- **Windows:** system-aware, nicht per-monitor. `GetDpiForSystem` ändert sich
  bis zum nächsten Login nicht, ein Neustart der App läse denselben Wert — ein
  Banner brächte dort nichts. Auf einem Monitor mit anderer Skalierung streckt
  Windows das Fenster weiter als Bitmap. Offen in Xveyn#493.
- **macOS:** Retina löst das System selbst, der Systemfaktor ist 1,0. Ein
  Monitorwechsel mit unterschiedlicher Skalierung ist nicht untersucht — es
  steht kein macOS-Gerät zum Testen zur Verfügung.

## Webhooks: Split-Horizon-DNS gilt als öffentliche Adresse

Der Webhook-Versand erlaubt unverschlüsseltes `http://` nur für Adressen im
lokalen Netz: private IP-Literale (Loopback, RFC 1918, CGNAT, Link-Local,
IPv6-ULA), den Hostnamen `localhost` selbst (eigener Sonderfall, geprüft
**vor** der Suffix- und IP-Prüfung), die Suffixe
`.local`/`.lan`/`.home.arpa`/`.internal`/`.localhost` sowie sonstige
Single-Label-Namen. Für alles andere ist `https://` Pflicht — sonst gingen
Arbeitszeiten und, je nach Konfiguration, ein Bearer-Token im Klartext durchs
Netz.

Entschieden wird **allein an der Adresse in der URL**, ohne DNS-Auflösung.
Ein öffentlicher Name, der per Split-Horizon-DNS intern auf eine private
Adresse zeigt (`erp.firma.de` → `10.0.0.5`), gilt deshalb als öffentlich und
verlangt https, obwohl der Verkehr das lokale Netz nie verlässt.

**Warum nicht auflösen:** ein DNS-Lookup beim Speichern wäre langsam, offline
unmöglich und könnte später still anders ausgehen, ohne dass die App es
bemerkt — die Adresse wäre dann nach der einmaligen Prüfung dauerhaft als
„privat" eingestuft, auch wenn sie längst nach außen zeigt.

**Umgehung:** die interne Adresse direkt eintragen (`http://10.0.0.5/hook`).

Design: [`superpowers/specs/2026-08-26-webhook-versand-design.md`](superpowers/specs/2026-08-26-webhook-versand-design.md)

## Webhooks: urllib normalisiert die Schreibweise der Header-Namen

`urllib.request.Request.add_header` wendet `key.capitalize()` an,
`AbstractHTTPHandler.do_open` anschließend `name.title()`. Ein als
`X-API-Key` konfigurierter Header geht damit als `X-Api-Key` über die
Leitung.

HTTP-Header sind laut RFC case-insensitiv, das ist also regelkonform.
Empfänger, die den Namen per exaktem String-Vergleich prüfen (etwa
handgeschriebener Code in n8n oder Make), finden ihn trotzdem nicht.

**Bewusst nicht umgangen:** Die Schreibweise zu erhalten hieße, an urllibs
Header-Pfad vorbeizuschreiben — Eigenbau an einer Stelle, die sonst
zuverlässig funktioniert. **Umgehung:** beim Empfänger case-insensitiv
vergleichen, oder einen Header-Namen wählen, den `title()` unverändert
lässt (`X-Api-Key`, `Authorization`, `X-Hub-Signature-256`).

## SMTP: keine Microsoft-Konten

Der SMTP-Versand meldet sich mit Benutzer und Passwort an. Für Outlook.com
(private Konten) verlangt Microsoft seit dem 16.09.2024 in fremden
Mail-Programmen eine Anmeldung über OAuth2
([Outlook-Blog](https://techcommunity.microsoft.com/blog/outlook/keeping-our-outlook-personal-email-users-safe-reinforcing-our-commitment-to-secu/4164184));
auf die Anmeldung mit Passwort ist dort kein Verlass mehr. Für Microsoft 365 (Exchange Online)
hat Microsoft den Zeitplan im Januar 2026 geändert
([Exchange-Team-Blog](https://techcommunity.microsoft.com/blog/exchange/updated-exchange-online-smtp-auth-basic-authentication-deprecation-timeline/4489835)):
bis Ende Dezember 2026 bleibt die Anmeldung mit Passwort für SMTP AUTH
unverändert, danach ist sie in bestehenden Tenants standardmäßig aus
(Administratoren können sie wieder einschalten), in neuen Tenants von Anfang
an; den endgültigen Termin will Microsoft in der zweiten Hälfte 2027
nennen. Ein Microsoft-365-Postfach geht als SMTP-Konto also nur, solange
der Tenant das erlaubt; dauerhaft tragfähig ist es nicht. Wer ein
Microsoft-Postfach nutzen will, geht besser über die Gmail-API oder einen
anderen Anbieter.

Ein eigener OAuth2-Flow für SMTP (XOAUTH2) würde das lösen, wäre aber ein
zweiter vollständiger Auth-Flow neben dem bestehenden — bewusst nicht gebaut.

## SMTP-Konten sind gerätelokal

Wie Webhooks und Urlaub reisen SMTP-Konten nicht per Drive-Sync: sie enthalten
Zugangsdaten, und die haben im Sync-Doc nichts verloren. Auf einem zweiten
Gerät müssen die Konten deshalb neu eingerichtet werden.

## Schlüsselbund (#101): bekannte Grenzen

Seit #101 liegen der OAuth-Refresh-Token und Webhook-Secrets (und, seit dem
SMTP-Feature, das SMTP-Passwort) im OS-Schlüsselbund statt im Klartext im
Datenordner, mit Datei-Fallback ohne verfügbaren Schlüsselbund. Daraus ergeben
sich sieben bekannte Grenzen.

### macOS fragt nach jedem App-Update erneut nach dem Schlüsselbund

Auf macOS hängt die Zugriffsberechtigung eines Keychain-Eintrags am
*Designated Requirement* des zugreifenden Programms. PyInstaller signiert die
`.app` per Default ad-hoc, und dabei ist dieses Requirement der `cdhash` —
der sich mit **jedem** Build ändert. „Immer erlauben" gilt deshalb nur für
genau den Build, für den es geklickt wurde; nach einem Update fragt macOS
erneut. Das ließe sich nur mit einer echten Developer-ID-Signatur beheben.

Zusätzlich schreibt `keyring` ein geändertes Passwort als Löschen-und-neu-
Anlegen statt als Update und verwirft dabei die Berechtigung — auch ohne
Update erscheint der Dialog also nach jeder Passwortänderung einmal wieder.

Der Zugriff läuft hinter einem 30-Sekunden-Watchdog (`keyring_store.py`) —
genug, um den Dialog in Ruhe zu lesen und das Anmeldepasswort zu tippen. Wer
innerhalb dieser Zeit bestätigt, sendet normal weiter; wer ihn abbricht,
bekommt eine Fehlermeldung statt eines stillen Fehlschlags. Antwortet der
Schlüsselbund auch nach 30 Sekunden nicht — der Dialog blieb unbeantwortet,
oder der Prompt kam aus einem anderen Grund gar nicht erst —, meldet die App
das ausdrücklich als „Passwort konnte nicht aus dem Schlüsselbund gelesen
werden" statt sich mit einem leeren Passwort anzumelden: eine leere Anmeldung
würde der Server mit „Zugangsdaten abgelehnt" quittieren, und der Nutzer
suchte das Problem beim Passwort statt beim Schlüsselbund.

### Downgrade: eine ältere Version liest den Refresh-Token nicht

Eine ältere App-Version kennt das Schlüsselbund-Format von `token.json` nicht
und übergibt sie ohne `refresh_token` an google-auth — die Bibliothek bricht
dann mit `ValueError: … missing fields refresh_token` ab. Abhilfe: einmal
Einstellungen → Google → „Google neu verbinden", das schreibt `token.json`
wieder im Format der installierten Version. Die ältere Version löscht dabei
allerdings nur die Datei: der Schlüsselbund-Eintrag bleibt verwaist, und weil
die neu geschriebene `token.json` keinen Schlüssel mehr trägt, findet ihn
danach auch der Uninstaller nicht mehr. Gleiches gilt für Webhooks mit
aktivierter Authentifizierung: eine ältere Version sendet dort ohne Wert im
Header bzw. signiert mit leerem HMAC-Secret, statt den Schlüsselbund zu lesen.

### Datenordner auf einen anderen Rechner kopiert

Der Schlüsselbund-Eintrag bleibt auf dem Ursprungsrechner — eine kopierte
`token.json`/`webhooks.json` trägt auf dem neuen Rechner nur noch den
Schlüssel, nicht das Secret. Google muss dort neu verbunden, Webhook-Secrets
müssen neu eingegeben werden.

### Windows-Größenlimit

Der Windows Credential Manager fasst höchstens 1280 Zeichen (UTF-16) pro
Eintrag. Google-Access-Tokens reservieren bis zu 2048 Byte — deshalb liegt nur
der Refresh-Token im Schlüsselbund, `token.json` behält Access-Token, Scopes,
Client und Ablauf unverändert als Datei (s. `src/CLAUDE.md`, Abschnitt
„Google-Integration").

### Klartext-Reste außerhalb des Umzugs

Zwei Dateiarten können trotz Schlüsselbund kurzzeitig Klartext-Secrets
enthalten, ohne dass das ein Bug ist:

- Eine korrupte `webhooks.json` wird nach `webhooks.json.corrupt-<stamp>`
  quarantäniert statt stillschweigend verworfen (N4) — auch während
  `--forget-secrets` beim Deinstallieren. Ein Secret aus dem Alt-Format wird
  in der Kopie geschwärzt (`"value"`/`"secret"` werden `"***"`, auch in einer
  abgeschnittenen Datei, #604). Im Klartext bleibt es nur, wenn das Schwärzen
  selbst scheitert (Schreibfehler, dann steht eine Warnung im Log) oder die
  Datei so zerstört ist, dass der Feldname nicht mehr zu erkennen ist. Die
  Kopie bleibt im Datenordner, solange die App installiert ist, gehärtet wie
  das Original; „Zeiterfassung entfernen“ und der Windows-Uninstaller räumen
  sie ab (#286).
- Nach einem harten Prozessabbruch (Absturz, Kill) mitten im Schreiben von
  `token.json` kann eine Temp-Datei `.token-*.tmp` im Datenordner
  zurückbleiben (`oauth_utils.write_token_json`, vor dem atomaren
  `os.replace`); ebenso bei den anderen Secret-Dateien und den Nutzerdaten
  (Journal, `sick.json` …). Der nächste Start räumt sie ab, sobald sie älter
  als 10 Minuten ist (#572); wer gleich nach dem Absturz neu startet, behält
  sie bis zum Start danach. „Entfernen“ und der Uninstaller räumen sie
  ebenfalls ab (#550).

### Deinstallation wartet auf den Schlüsselbund

Der Windows-Uninstaller ruft `Zeiterfassung.exe --forget-secrets` und wartet
auf dessen Ende (`ewWaitUntilTerminated`), bevor er die Dateien löscht — aus
ihnen stammen die Schlüssel. Antwortet der Schlüsselbund nicht, greift pro
Eintrag der 30-Sekunden-Watchdog, und die Zeiten summieren sich (Token, jeder
Webhook, jedes SMTP-Konto und jeder Geräteschlüssel eines Handys
`mobile:<id>` im Schlüsselbund) — die Deinstallation steht dann
entsprechend lange ohne sichtbaren Fortschritt, läuft danach aber normal weiter;
die betroffenen Einträge bleiben stehen. Dazu löscht `--forget-secrets`
die Relay-Boxen und die Push-Geräte der Handys (#606); ist der Relay nicht
erreichbar, wartet es dafür einmal bis zu 10 Sekunden und versucht die übrigen
nicht mehr (sie verfallen am Relay von selbst). Ein Handy, das danach noch einen
Zeitplan sendet, legt sein Push-Objekt neu an.

### macOS/Linux haben keinen Uninstaller

`--forget-secrets` räumt der Windows-Uninstaller auf; macOS (`.app` in
`/Applications`) und Linux (AppImage) kennen keinen Deinstallations-Hook, der
das automatisch auslösen könnte (s. „Linux: Reste nach dem Löschen der
AppImage" oben). `--forget-secrets` funktioniert dort aber genauso — **vor**
dem Löschen der App und ihres Datenordners einmal von Hand starten, denn die
Schlüssel stehen in den Dateien:

- macOS: `/Applications/Zeiterfassung.app/Contents/MacOS/Zeiterfassung --forget-secrets`
- Linux: `./Zeiterfassung-*.AppImage --forget-secrets`

Wer die Schlüsselbund-Einträge stattdessen von Hand entfernen will, findet sie
in der „Schlüsselbundverwaltung" (macOS) bzw. „Passwörter und Schlüssel"
(Linux, GNOME Keyring/Seahorse — abhängig vom installierten
Secret-Service-Backend), und zwar unter **zwei** Service-Namen:
`Zeiterfassung:<Schlüssel>` (Refresh-Token, Webhook-Secrets, Geräteschlüssel
der Handys als `Zeiterfassung:mobile:<id>`) und exakt
`Zeiterfassung` (SMTP-Passwörter, Konto-ID als Benutzername;
`keyring_store.SERVICE`). Eine Suche nur nach dem Präfix `Zeiterfassung:`
übersähe die SMTP-Passwörter.

Die vollständige Schritt-für-Schritt-Anleitung steht in der README unter
„Vollständig entfernen".

Seit 1.24.0 gibt es „Zeiterfassung entfernen" (Einstellungen → App). Drei
Grenzen:

- Der Schritt „Schlüsselbund-Einträge" läuft Eintrag für Eintrag durch und
  hält bei einem Fehler nicht an. Ließ sich ein Eintrag nicht löschen
  (Timeout, gesperrter oder nicht erreichbarer Schlüsselbund), nennt der
  Schritt ihre Zahl und die Namen, unter denen man sie von Hand findet (#605).
  Nicht erfasst sind Einträge, deren Datei sich nicht mehr lesen ließ
  (`webhooks.json`, `smtp.json`, `mobile_keys.json` beschädigt): die App kennt
  ihre Schlüssel dann nicht. Deshalb steht unter der Zusammenfassung weiter
  der Hinweis, dass der Schlüsselbund nicht nachgeprüft wird.
- Die Programmdatei löscht die App nicht (Linux: `$APPIMAGE`, macOS: `.app`).
  Unter Linux ist der Ablauf geprüft (2026-11-26, abgeschottet neben einer
  echten Installation, #50), unter macOS nicht auf einem Mac.
- Push-Objekte am Relay (Erinnerungen) sind nur weg, wenn der Relay das
  Löschen bestätigt (#606, ebenso die Deinstallation unter Windows); antwortet
  er nicht oder mit einem Fehler, versucht der Schritt die übrigen nicht mehr,
  nennt ihre Zahl, und sie verfallen am Relay nach 90 Tagen ohne
  Aktualisierung. Bis dahin kann das Handy weiter Erinnerungen bekommen. Ein
  Handy, das danach noch einen Zeitplan sendet (Web-App geöffnet, Eintrag
  gespeichert), legt sein Objekt neu an; dauerhaft weg ist es erst, wenn am
  Handy die Benachrichtigungen aus sind oder die Web-App getrennt ist. Der
  Schritt sagt das, sobald es Push-Geräte gab. Die Deinstallation unter
  Windows sagt es nicht (sie zeigt keine Zusammenfassung).

## macOS: derzeit nicht von Hand geprüft

Für macOS steht kein Testgerät zur Verfügung (Stand Dezember 2026). Dass dort
alles funktioniert, lässt sich deshalb nicht garantieren (Xveyn#678).

- **Automatisch geprüft:** Jedes Release enthält ein DMG; ohne erfolgreichen
  macOS-Build erscheint es nicht. Der CI-Job `test-macos` lässt die Test-Suite
  auf macOS laufen, blockiert aber keinen Merge: GitHub stellt oft keinen
  macOS-Runner bereit. Ein Stand kann also ohne macOS-Testlauf in `master` und
  in ein Release kommen.
- **Nicht geprüft:** alles, was die Test-Suite nicht abdeckt (s. „Tests: die
  Tk-/UI-Schicht ist bewusst nicht automatisiert getestet“), also Fenster und
  Dialoge, Löschen über das ✕ in der Tageszelle, Autostart nach der Anmeldung,
  Rückfragen des Schlüsselbunds, die Installation aus dem DMG und „Zeiterfassung
  entfernen“. Das Infobereich-Icon bleibt deshalb hinter `ZEIT_MACOS_TRAY=1`.

Wer einen Mac hat, hilft mit einem Fehlerbericht oder einer Rückmeldung zu einem
Pre-Release.

## macOS: kein Selbst-Update

Windows und Linux laden ein Update in der App, prüfen es gegen die
Prüfsummen des Releases und installieren es (Details: `CLAUDE.md`, Abschnitt
„Update-Weg"). Auf macOS bleibt der Knopf beim heutigen Verhalten — er öffnet
den Download im Browser.

**Gründe:**

- **Das Bundle ist weder signiert noch notarisiert** — `scripts/build.py`
  enthält kein `codesign`. Ein Selbst-Update müsste das DMG mounten, nach
  `/Applications` schreiben und dabei mit Gatekeeper umgehen.
- **Nicht verifizierbar auf der Windows-Entwicklungsmaschine.** Die
  CLAUDE.md-Regel „Plattformspezifische PRs — Pre-Release vorschlagen" trägt
  hier allein nicht weit genug: ein Selbst-Updater ist genau die Fehlerklasse,
  die sich nicht per Update reparieren lässt, wenn sie einmal ausgeliefert ist.
- **CI baut nur arm64** — kein Intel-Artefakt zum Testen oder Ausliefern.

**Warum das später trotzdem lohnt:** Ausgerechnet macOS hätte den größten
Gewinn. Der heutige Browser-Download setzt beim Speichern der Datei das
Attribut `com.apple.quarantine`, und genau daran hängt die Gatekeeper-Warnung,
die Nutzer per Rechtsklick → Öffnen wegklicken müssen. Ein Download per
`urllib`, wie ihn Windows und Linux verwenden, setzt dieses Attribut **nicht**
— das erledigt LaunchServices beim Sichern aus dem Browser, nicht der
Netzwerk-Socket. Ein Selbst-Update auf dem Mac würde die Gatekeeper-Hürde
also nicht umgehen müssen, sondern schlicht nie auslösen. Das ist der
eigentliche Grund, die Lücke später zu schließen — nicht bloß Komfort auf
Augenhöhe mit den anderen beiden Plattformen.

## Lokale API (#92): bekannte Grenzen

- **Das Token liegt in einer Datei.** `api-token` (wie `instance-secret`) ist für
  jeden Prozess lesbar, der **als derselbe Nutzer** läuft. Auf einem Desktop-
  Betriebssystem nicht zu ändern — direkt daneben liegt `token.json`, das mehr
  wert ist. Bewusst kein Schlüsselbund: Skripte müssen das Token lesen können.
  Die API verschiebt diese Grenze nicht.
- **Kein TLS.** Auf Loopback bedeutungslos. Die Handy-Instanz im LAN (#221)
  verschlüsselt stattdessen die Nutzdaten Ende-zu-Ende (s. „Handy-Erfassung“
  unten).
- **Nur solange die App läuft.** Der Server lebt im App-Prozess (Single-Writer,
  siehe #92); ohne laufende App ist die API nicht erreichbar. Wer sie praktisch
  braucht, schaltet Autostart ein.
- **Port belegt oder gesperrt.** Ein belegter Port lässt die API aus; der Grund
  steht im Status (`port_in_use`), die App läuft normal weiter. Unter Windows bindet
  die App den Port exklusiv (`SO_EXCLUSIVEADDRUSE`); ein anderer Prozess, der ihn
  vorher belegt, ist von dort aus nicht zu verdrängen. Unter Linux und macOS bindet die
  App nicht exklusiv: auch dort kann ein anderer Nutzer desselben Rechners den Port vor
  der App belegen (`port_in_use`), oder ein fremder Prozess antwortet unter dem Port.
  Clients verbinden mit `127.0.0.1`, nicht mit `localhost` (gebunden ist nur IPv4).
- **Ein gelöschtes oder ungültiges Token sperrt die API, legt aber nicht von selbst ein neues an.**
  Ein extern geändertes oder rotiertes `api-token` gilt ab der nächsten Anfrage (#607). Fehlt
  die Datei oder ist sie ungültig, lehnt die laufende API jede Anfrage ab (401), der Status
  zeigt aber weiter „läuft“; ein neues Token entsteht mit „Neu erzeugen“ im Tab, beim Aus- und
  Wiedereinschalten der API oder beim nächsten Start der App. Ist die Datei nur kurz nicht
  lesbar (Virenscanner), scheitert nur die Anfrage in diesem Moment.
  Die Datei muss ASCII sein (ein UTF-8-BOM und ein Zeilenumbruch werden
  toleriert); UTF-16, wie ihn Windows PowerShell 5.1 mit `>` schreibt, gilt als ungültig und
  wird erst mit „Neu erzeugen“ oder beim nächsten Einschalten durch ein neues Token ersetzt.
  Ein BOM bleibt in der Datei stehen: ein Skript, das
  sie roh einliest (`cat`), schickt es mit und bekommt 401 — BOM-fähig lesen oder im Tab
  „Neu erzeugen“ (das schreibt die Datei sauber).
- **Wer das Token per Skript schreibt, schreibt es mit eingeschränkten Rechten.** Unter Linux
  und macOS zieht die App eine für andere lesbare Datei beim nächsten Lesen auf 0600; unter
  Windows erbt die Datei die Rechte des Datenordners, die eigene ACL setzt die App erst beim
  nächsten Einschalten der API. Ersetzt ein Skript die Datei unter Windows genau in dem
  Moment, in dem die App sie liest, scheitert das Ersetzen (Datei in Benutzung): das Skript
  sollte es wiederholen. Nach jeder Änderung liest die App die Datei zwei Sekunden lang bei
  jeder Anfrage neu, danach nur noch nach einer Änderung. Unter Windows bemerkt sie eine Datei,
  die an Ort und Stelle mit gleicher Länge neu geschrieben und deren Änderungszeit danach
  zurückgesetzt wurde, erst bei der nächsten Änderung (die Zustandsänderungszeit ist dort die
  Erstellzeit); ein Skript, das die Datei ersetzt statt überschreibt, ist davon nicht betroffen.
- **Last.** Höchstens 32 gleichzeitige Verbindungen, jede mit 15 s Gesamtfrist;
  weitere werden sofort geschlossen. Ein lokaler Prozess kann damit die **API**
  zeitweise blockieren (angenommen wird vor der Auth), nicht aber die App.
  `GET /v1/entries` liefert ohne Zeitraum und ohne `limit` alle Einträge auf einmal
  (#608). `limit` verkleinert die Antwort, nicht die Arbeit der App: sie liest je
  Abfrage den ganzen Bestand. Wer seitenweise liest, bekommt keine Momentaufnahme:
  ein Tag, der vor `next_from` inzwischen dazukommt oder sich ändert, fehlt bzw. ist
  veraltet. Reservierungen, Urlaub und Krankheit kennen kein `limit`.
- **Schreiben ist Last-Write-Wins.** `PUT`/`DELETE /v1/entries/{date}` schreiben wie der Tages-Dialog: ist der Tag in der App gleichzeitig geöffnet, gewinnt, wer zuletzt speichert. Es gibt kein Rückgängig; wer sichergehen will, liest den Tag vorher. Wochenlimit und Pausenpflicht kommen nur als Warnung.
- **Auswertungen sind eine Momentaufnahme dieses Geräts.** Ist-Zeit und Urlaub werden nacheinander gelesen, ein gleichzeitiges Speichern in der App kann dazwischen liegen. Der Urlaub ist gerätelokal (reist nicht per Drive-Sync): dieselbe Woche liefert auf dem Laptop und auf dem Desktop dieselbe Ist-Zeit, aber nur den eigenen Urlaub und damit ein anderes `payable_minutes`. Das Wochenlimit zählt nur Ist-Zeit (Urlaub ist keine geleistete Arbeit). `workweek_only` wirkt hier nicht: die API liefert alle Daten.
- **Reservierungen und Urlaub in der API (#239).** Beides ist wie die Ist-Zeit Last-Write-Wins. **Urlaub ist gerätelokal:** `GET /v1/vacations` zeigt nur den Urlaub dieses Geräts, und ein Urlaub, den ein Skript hier anlegt, existiert auf dem zweiten Gerät nicht. Die Perioden erscheinen **ungekappt** (`days` sind die Urlaubsminuten); `cap_by_worktime` greift erst in Bericht, Webhook und Auswertungen. Ohne gesetztes Bundesland kennt die App keine Feiertage — die Antwort auf `POST /v1/vacations` trägt dann die Warnung `no_state`, und spätere Bundesland-Wechsel korrigieren bestehende Perioden nicht. Ein Urlaub lässt sich über die API nicht ändern, nur löschen und neu anlegen, und umfasst höchstens 366 Tage. Reservierungen schreibt die API nur bei eingeschalteten Reservierungen (`409 reservations_disabled`); ein `PUT` ordnet die Kalender-Events positionsweise zu, eine andere Slot-Reihenfolge verschiebt sie also.
- **Gerätelokal.** `api_enabled` und `api_port` reisen nicht per Drive-Sync.
- **Kein Brute-Force-Schutz.** 256 Bit sind nicht zu erraten, und gegen lokale
  Codeausführung wäre eine Sperre wirkungslos.

## Handy-Erfassung (#221): bekannte Grenzen

- **Verschlüsselt, aber nicht über HTTPS.** Die Verbindung zwischen Handy und App ist
  `http://`, die Nutzdaten sind aber Ende-zu-Ende verschlüsselt (#249): Kopplung und Abgleich
  laufen als AES-256-GCM-Umschläge, Anfrage und Antwort mit getrennten Schlüsseln, je Nachricht
  eine zufällige Nonce; Methode, Pfad, Geräte-ID und ein streng steigender Zähler sind gebunden
  (Schutz gegen Fälschen, Umleiten und Wiedereinspielen, ohne die Handy-Uhr). Der Kopplungscode
  (28 Zeichen, ≈139 Bit) steht nie im Netz; der Abgleich läuft mit einem eigenen, zufälligen
  Geräteschlüssel, den die Kopplungsantwort verschlüsselt mitbringt — ein später abfotografierter
  QR-Code öffnet keinen Abgleich. **Sichtbar bleibt**, dass ein Handy mit dem Rechner spricht,
  wann und wie viel (Adressen, Zeitpunkte, Größen), und `GET /v1/ping` (Protokollversion, Serverzeit,
  Standardfenster).
  **Keine Forward Secrecy:** wer später den Geräteschlüssel erbeutet, kann Mitschnitte von vorher
  lesen. Wer die Verbindung aktiv stört (Pakete verwerfen), kann den Abgleich verhindern, aber
  nichts lesen oder schreiben. Das Gerätetoken steht weiter im Klartext-Header, ist aber ohne den
  Schlüssel wertlos. Weitere Maßnahmen: Funktion standardmäßig aus, Bindung nur an die gewählte
  Adresse, Token pro Gerät (nur als Hash gespeichert, widerrufbar, 30 Tage ab letztem Abgleich),
  kurzlebiger, einmaliger Kopplungscode. Im WLAN nicht möglich sind Safari (iPhone, iPad) und vermutlich Firefox (Mixed Content, s. u.);
  dafür gibt es den Weg über den Relay (Abschnitt „Abgleich über den Relay“ unten, #358). HTTPS direkt vom
  Desktop (die frühere Alternative aus #249) ist nicht geplant: der Relay ist der Weg dafür.
- **Wo der Geräteschlüssel am Rechner liegt.** Im Schlüsselbund des Betriebssystems (Windows
  Credential Manager, macOS Keychain, Linux Secret Service). **Nur ohne Schlüsselbund** (Linux
  ohne Secret Service, gesperrt oder nicht antwortend) steht er in `mobile_keys.json` im
  Klartext, lesbar für Prozesse desselben Nutzers (`chmod 0600` bzw. ACL unter Windows, wie
  `api-token`); der Tab „Mobil" sagt, welcher Fall zutrifft. Gleich nach dem Koppeln liegt der
  Schlüssel für wenige Sekunden in der Datei, bis der Umzug in den Schlüsselbund fertig ist (die
  Kopplungsantwort soll nie auf einen Passwort-Prompt warten). Ein gesperrter Schlüsselbund lässt
  Abgleiche mit `503 key_unavailable` scheitern („Schlüsselbund am Rechner antwortet gerade
  nicht"), bis er entsperrt ist; macOS fragt nach einem App-Update erneut (vgl. „Schlüsselbund
  (#101)"). Geht ein Schlüsselbund-Eintrag verloren (anderer Rechner, gelöscht), muss das Handy
  neu koppeln.
- **Die erlaubte Origin gilt für alle GitHub-Pages-Seiten des Kontos.** Der Server lässt
  `https://xveyn.github.io` zu, ohne Pfad; jede andere Pages-Seite unter diesem Nutzernamen
  könnte ihn per Browser ansprechen. Sie bräuchte dafür den Kopplungscode des gerade offenen Koppel-Dialogs (die Kopplung ist verschlüsselt, ohne den Code geht nichts) oder ein gültiges Gerätetoken **und** den Geräteschlüssel.
  **Aber:** Browser-Speicher gehört zur ganzen Origin, nicht zum Pfad `/Zeiterfassung/`. Die
  Daten der PWA sind damit für Skripte anderer Seiten dieser Origin grundsätzlich erreichbar,
  die Pfadtrennung schützt dagegen nicht. Geprüft am 2026-10-21 (Stand `main`, gelesen, nicht
  ausgeführt): die beiden anderen Projekte der Origin (`mathe-tools`, `BaluHost-Plugin-Market`)
  laden nichts von Dritten und nutzen weder IndexedDB noch localStorage; der Markt
  veröffentlicht nur `index.json` und Archive, keine Seiten. Heute besteht diese Grenze also
  nur in der Theorie, auch eine Kollision beim DB-Namen `zeiterfassung` gibt es nicht.
  **Regel:** unter `xveyn.github.io` kein Projekt veröffentlichen, das Fremdcode (CDN, Pakete)
  lädt, ohne vorher diese Grenze neu zu bewerten. Entfällt sie, ist die eigene Origin für die
  PWA die einzige strukturelle Lösung (`PWA_ORIGIN`/`PWA_URL` in `src/pwa_constants.py`, dazu
  `PAGES_ORIGIN` in `relay/src/worker.js`; alle Handys müssten neu koppeln); ein anderer DB-Name
  allein schützt nicht.
- **Verbindungsplätze.** Die Handy-Instanz nimmt höchstens 32 gleichzeitige Verbindungen an, davon höchstens 8 je
  Absender-Adresse; weitere werden sofort geschlossen (angenommen wird vor der Anmeldung). Das bremst ein einzelnes
  Gerät im WLAN, das Plätze belegt. Wer mehrere Adressen im Netz nutzt, kann trotzdem alle 32 halten (je Verbindung
  höchstens 15 s): der Abgleich vom Handy scheitert dann zeitweise und gelingt beim nächsten Versuch. Betroffen ist
  nur die Verfügbarkeit, kein Datenzugriff, und die Desktop-App bleibt bedienbar.
- **Nur solange die App läuft** und Handy und Rechner im selben Netz sind. Wechselt die
  Adresse des Rechners (anderes WLAN, DHCP), meldet die App bei **fest gewählter** Adresse
  `address_gone` und tauscht sie nicht still aus; bei „Automatisch“ nimmt sie beim nächsten
  Start (oder Speichern) die neue Adresse. In beiden Fällen muss das Handy neu gekoppelt werden
  (eine feste Adresse im Router hilft).
- **Im WLAN gleicht nur Chrome auf Android ab; iPhone und iPad brauchen den Relay, Firefox vermutlich ebenso (#358).**
  Entwickelt und geprüft wird im WLAN auf Android mit Chrome. **Safari und Firefox** erreichen den Rechner
  im WLAN nicht: sie sperren den Zugriff einer `https`-Seite auf eine `http://`-Adresse („Mixed Content“);
  auf einem iPhone mit Safari am 2026-10-26 beobachtet, bei Firefox aus demselben Mechanismus geschlossen,
  nicht ausprobiert. Ein Netzfehler verrät der Seite den Grund nicht (Rechner aus oder Browser sperrt). Die
  Web-App meldet deshalb nach einem Fehlschlag im WLAN „Desktop nicht erreichbar“ und nennt in Firefox,
  Safari und auf dem iPhone zusätzlich die vermutliche Ursache samt dem Ausweg „Über Relay koppeln“ (#275);
  in jedem Browser steht ein Test dabei (`http://<Adresse>/v1/ping` im Browser des Handys öffnen — ein
  Fehlercode wie 401 heißt: Netz in Ordnung). Vorab gewarnt wird nicht. **Der Weg über den Relay** steht im
  Abschnitt „Abgleich über den Relay“ weiter unten. Geprüft: Safari auf einem iPad als installierte Web-App
  (Kopplung, Abgleich von Einträgen und Einstellungen, 2026-11-04) und auf einem aktuellen iPhone (Einträge und
  Reservierungen in beide Richtungen, Benachrichtigungen, dauerhafter Speicher, auch über Mobilfunk). Was erst ein Test mit echtem Gerät
  klärt — Berechtigung für Zugriffe im lokalen Netz, Verhalten bei abgelehnter Berechtigung, Installation
  als App auf Android —, steht in der Prüfliste vor dem Release (#267).
- **Die Adresse der Web-App unterscheidet Groß- und Kleinschreibung.** Sie lautet
  `https://xveyn.github.io/Zeiterfassung/` mit großem „Z“. `…/zeiterfassung/` oder die Domain
  ohne Pfad liefert die Seite „There isn't a GitHub Pages site here“ (404). Der Koppel-QR-Code
  trägt die richtige Adresse; Probleme macht nur Abtippen oder ein von Hand angelegtes Lesezeichen.
- **QR-Scan in der Web-App ohne `BarcodeDetector`.** Wo der Browser keinen Barcode-Leser hat
  (Firefox, Safari), liest ein eigener Decoder (`pwa/qr-decode.js`, #326) Bilder aus dem Video.
  Er ist überwiegend mit gerenderten Bildern geprüft; mit einer echten Kamera ist er bisher
  einmal gelaufen (iPhone, Safari, 2026-10-26: erkannt). **Eine breite Prüfung auf echten Kameras
  steht aus (#267)**: bei Moiré vom
  Abfilmen eines Bildschirms, Reflexen und Modulen unter etwa 4 Kamerapixeln kann der Scan
  scheitern. Dann hilft näher heran, anderer Winkel, der Desktop-Dialog (größerer QR-Code)
  oder das Abtippen von Adresse und Code. Dass der Scan geht, heißt nicht, dass das Handy den
  Desktop danach erreicht — das entscheidet der Browser (Safari und Firefox: s. o.). Die Taste
  „QR-Code scannen“ erscheint nur, wenn der Browser `getUserMedia` anbietet; eine alte, noch
  gecachte Fassung der Web-App (vor #326) zeigt sie in Safari nicht — „Neu laden“ in den
  Einstellungen → Über die App holt den neuen Stand.
- **Lokaler Speicher kann verloren gehen.** Löscht du die Website-Daten oder räumt Android
  bei Platzmangel auf, sind nicht übertragene Einträge weg. Die Web-App bittet um
  dauerhaften Speicher, zeigt einen Zähler „n Änderungen nicht übertragen" und warnt, wenn
  der Speicher nicht dauerhaft ist.
- **Die Uhr des Handys zählt.** Bei gleichzeitigen Änderungen am selben Tag gewinnt der
  neuere Zeitstempel (bei Änderungen auf beiden Seiten zunächst als Konflikt). Weicht die Uhr um mehr als 2 Minuten ab, warnt die Web-App; bei mehr
  als 15 Minuten lehnt der Abgleich ab.
  Arbeitszeit, die bei vorgehender Uhr gespeichert wurde, bekommt beim ersten Abgleich mit richtiger Uhr die aktuelle
  Zeit als Stempel. Hat der Desktop den Tag seit dem letzten Abgleich auch geändert, entsteht wie sonst ein Konflikt.
  Ein Tag, den eine ältere Web-App deswegen schon als abgelehnt markiert hat, geht erst nach erneutem Speichern hinaus.
  Eine schon übertragene Reservierung, die bei vorgehender Uhr geändert wurde, bleibt dagegen als abgelehnt stehen, bis
  die Uhrzeit ihren Stempel eingeholt hat: neu gestempelt könnte sie still verlieren, Reservierungen kennen keinen
  Konflikt.
- **Das Handy kennt standardmäßig die letzten 90 Tage und die nächsten 14.** Es kann bis zur
  Obergrenze, die der Desktop vorgibt (Einstellungen → Mobil, höchstens 365 Tage), ältere Zeiten
  nachladen. Tage vor dem geladenen Fenster und mehr als 14 Tage nach heute wirken dort leer, auch
  wenn die App Einträge hat; die Arbeitszeit solcher Tage ist im Editor **gesperrt**, damit ein
  Speichern keinen unsichtbaren Desktop-Eintrag ersetzt (#273), mit „Ältere Zeiten laden“ als
  Ausweg vor dem Fenster. Nicht gesperrt ist ein Tag, zu dem das Handy schon einen Datensatz
  hält. Ein älterer Desktop ohne `window_ahead_days` liefert nichts nach heute; das Handy lässt dann noch morgen bearbeiten (Spielraum für die Uhr), und ein Speichern dort kann einen Desktop-Eintrag von morgen ohne Konflikt ersetzen (#265, #250). Bei sehr großen Beständen (viele Slots je Tag) kürzt der
  Desktop das Fenster auf ein Datenbudget von 768 KiB; die Wochenansicht sagt dann „wegen der
  Datenmenge“. Über den Relay ist das Budget kleiner (Zahlen je Nutzung unter „Abgleich über den
  Relay“, „Datenmenge“). Mehr als 365 Tage gibt es nur am Desktop.
- **Mehr als 400 nicht übertragene Tage** gehen in Päckchen zu höchstens 400 innerhalb eines
  Abgleichs hinaus (`MAX_DAYS_PER_REQUEST`, neueste zuerst); der Server lehnt mehr als 400 je
  Anfrage weiter ab. Scheitert ein späteres Päckchen, bleiben die vorherigen angewendet und der
  Rest „nicht übertragen“ bis zum nächsten Lauf. Ist eine Anfrage oder ihre Antwort zu groß, sendet
  das Handy die halbe Zahl Tage erneut (#538); über den Relay heißt das bei sehr vollen Tagen mehrere
  Anfragen statt einer (s. „Abgleich über den Relay“, „Datenmenge“). Bei einer zu großen Antwort hat
  der Desktop die Tage schon übernommen, das erneute Senden ändert dort nichts. Ein Desktop bis 1.30.1
  kennt diese Sicherung nicht: ändern dort Handy und Desktop dieselbe Reservierung, kann beim erneuten
  Senden der ältere Stand des Handys gewinnen (wie nach einer verlorenen Antwort).
- **Geräteverwaltung und Urlaub sind gerätelokal.** Die Liste der gekoppelten Handys
  und der Urlaub reisen nicht per Drive-Sync; das Handy zeigt keinen Urlaub. Reservierungen
  zeigt und bearbeitet es, sofern „Reservierungen verwenden“ am Rechner an ist.
- **Konflikte löst nur die App.** Das Handy zeigt beide Fassungen an, die Auswahl trifft
  man am Rechner.
- **Mehrere Tabs der PWA.** Spielt ein Tab ein Update ein („Neu laden“, `SKIP_WAITING`), übernimmt
  der neue Service Worker alle offenen Tabs. Die übrigen laufen mit ihrem schon geladenen Code
  weiter, bis sie beim nächsten sicheren Moment selbst neu laden (kein Dialog offen, kein Abgleich,
  keine Kopplung), auch wenn „Updates automatisch einspielen“ aus ist: das Update wurde im anderen
  Tab bestätigt (#609). Ein verborgener Tab mit App-Sperre lädt erst neu, wenn er wieder sichtbar
  ist, nach der Abfrage, falls die Frist abgelaufen ist. Nicht von selbst neu laden Tabs, die noch
  mit einem Stand vor #609 laufen, und Seiten, die ohne Service Worker geladen wurden (hartes
  Neuladen). Der Preis: ein zweites, sichtbares Fenster lädt ohne Rückfrage neu, und steht es auf
  der Koppel-Seite, gehen die Eingaben dort verloren (sie liegen in keinem Dialog). Steht die Sperre
  auf „Sofort“, fragt ein solcher Tab nach dem Neuladen erneut nach der Entsperrung, ein gesperrter
  also ein zweites Mal. Mit eingeschalteter Automatik gilt das alles schon für den Tab, der selbst
  einspielt. Der Ablauf mit zwei Tabs ist in Chromium von Hand geprüft, nicht automatisiert.
  Der Editor warnt, wenn sich ein Tag seit dem Öffnen geändert hat (Abgleich im Hintergrund oder
  anderer Tab): erst das zweite Speichern überschreibt. Trägt ein Tag einen Stempel, der auch der
  Uhr des Desktops voraus ist, und speichern zwei Tabs ihn kurz nacheinander, bekommen beide denselben
  Stempel; der nächste Abgleich meldet dann einen Konflikt, den der Konfliktdialog am Desktop
  löst (#642).
- **Keine Sperre bei Fehlversuchen.** Der Kopplungscode hat ≈139 Bit und gilt fünf Minuten und
  einmal; Gerätetoken und Geräteschlüssel haben 256 Bit. Eine Sperre schützte vor nichts und
  wäre nur ein Hebel, mit dem jemand im selben WLAN die Kopplung dauerhaft verhindern könnte.
  Ein Fremder kann den Server mit Fehlversuchen beschäftigen, nicht aber koppeln.
- **„Geplant“ verschwindet am Handy, die Reservierung bleibt.** Heute erledigt ein Ist-Slot derselben
  Kategorie je einen Reservierungs-Slot, **gleich zu welcher Zeit** — das `*` an der Kategorie zeigt die
  Abweichung, die Kategorie ist die einzige Verknüpfung. Gemeint ist: wer reserviert, tut das bewusst.
  Daraus folgt:
  - **Nur die Anzeige der Web-App ändert sich.** Die Zeile „geplant …“ und „Noch ausstehend“ entfallen,
    gelöscht oder umgeschrieben wird nichts. Die Reservierung bleibt gespeichert, am Desktop als Marker an der
    Zelle stehen und im Kalender. Wer sie los sein will, löscht sie wie bisher (Rechtsklick im Kalender).
  - **Dieselbe Verknüpfung gilt schon bei den Reservierungs-Erinnerungen** (Desktop und Handy): Ist-Zeit der
    Kategorie am Tag unterdrückt die Erinnerung für den Slot, gleich zu welcher Zeit. Dort zählt die Kategorie
    am Tag, nicht je Slot — bei zwei Reservierungen derselben Kategorie schweigt die Erinnerung für beide,
    die Anzeige am Handy lässt den zweiten Slot offen.
  - **Zu kurz oder ganz woanders zählt trotzdem als erledigt.** Es gibt keine Prüfung von Dauer oder
    Uhrzeit und keine Rückfrage: eine halbe Stunde Kategorie X erledigt eine Reservierung über vier Stunden.
  - **Ohne Kategorie keine Verknüpfung**, und eine andere Kategorie erledigt nichts.
  - **Ein Slot je Ist-Slot:** bei zwei Reservierungen derselben Kategorie und einer Ist-Zeit bleibt die
    spätere offen. Künftige Tage zählen nie, dort steht die Reservierung, bis der Tag heute ist.
- **Ein Desktop bis 1.31.0 lehnt Änderungen an einer Reservierung ab, deren Stempel mehr als 15 Minuten in der
  Zukunft liegt** (die Uhr eines Geräts ging beim Speichern vor, #565). Neue Zeiten markiert die Web-App als
  abgelehnt. Eine abgelehnte Löschung verwirft sie: die Reservierung erscheint nach dem nächsten Abgleich wieder und
  lässt sich am Desktop löschen. Ab 1.31.1 nimmt der Desktop beides an.
- **Eine neue Reservierung vom Handy verliert ohne Hinweis, wenn der Tag am Desktop gelöscht wurde und der gelöschte
  Stand einen Stempel in der Zukunft trägt** (#565). Die Antwort nennt gelöschte Tage nicht, das Handy kennt den
  Stempel also nicht und stempelt mit seiner Uhr; die Reservierung verschwindet nach dem Abgleich vom Handy. Mit einem
  Desktop bis 1.31.0 gilt das für jeden Stempel in der Zukunft, ab 1.31.1 nur, solange er höchstens 15 Minuten voraus
  liegt und die Uhrzeit ihn noch nicht eingeholt hat; liegt er weiter voraus, gewinnt die neue Reservierung. Einen
  solchen Stempel behält auch ein Löschen am Desktop bei, wenn der Tag ihn vorher trug (#641).
- **Eine zweite Änderung an einer so angelegten Reservierung kann nach einer verlorenen Antwort ohne Hinweis verloren
  gehen** (#642, #662). Der Desktop stempelt sie eine Sekunde über den gelöschten Stand, also ebenfalls in die Zukunft. Geht
  die Antwort darauf verloren und ändert man die Reservierung am Handy erneut, kennt das Handy diesen Stempel nicht: die
  Änderung verliert, und die erste Fassung kommt zurück, bis die Uhrzeit den Stempel eingeholt hat. Kommt die Antwort an,
  während die zweite Änderung schon gespeichert ist, überbietet die Web-App den Stempel aus der Antwort, auch mit jeder
  weiteren Änderung bis zum nächsten Abgleich.
- **Mit einem Desktop bis 1.31.1 kann eine dort gelöschte oder geänderte Reservierung mit Google-Kalender zurückkommen,
  wenn ihr Termin einen Stempel in der Zukunft trägt.** Der Desktop stempelte die Änderung mit der aktuellen Zeit;
  der Kalender-Abgleich hielt den Termin dann für neuer und holte den alten Stand zurück, bis die Uhrzeit den Stempel
  eingeholt hatte. Spätere Versionen überbieten den Stempel am Desktop um eine Sekunde, wie am Handy (#565, #641);
  ein solcher Stempel bleibt damit in der Zukunft, bis die Uhrzeit ihn eingeholt hat.

## Handy trennen (#499): bekannte Grenzen

„Trennen und lokale Daten löschen“ in der Handy-Web-App meldet das Handy am Desktop ab und löscht seine lokalen Daten.

- **Im WLAN gibt es keinen Zwischenspeicher.** Ist der Desktop beim Trennen nicht erreichbar, erfährt er nichts; das
  Gerät bleibt in Einstellungen → Mobil als gekoppelt stehen, bis es dort widerrufen wird. Die Rückfrage am Handy sagt das
  vorher. Über den Relay liegt die Abmeldung in der Box, bis sich der Desktop verbindet (verbindet er sich nicht binnen
  rund zwei Wochen, 13 bis 14 Tage nach der Abmeldung, verfällt die Box samt Abmeldung, und es gilt dasselbe
  wie im WLAN).
- **Ältere Desktops kennen die Abmeldung nicht** (`404`); die Rückfrage warnt vorab, wenn die Sync-Antwort die Fähigkeit
  `unpair` nicht trägt.
- **Nicht übertragene Einträge gehen verloren**, wenn der Abgleich vor dem Löschen scheitert und der Nutzer trotzdem
  bestätigt; die Rückfrage nennt die Zahl.
- **Der Toast am Desktop hängt am Tray.** Windows und Linux (mit StatusNotifierWatcher) zeigen ihn nur, solange das Tray-Icon
  läuft (`minimize_to_tray` oder Erinnerungen an); macOS hat das Tray noch hinter `ZEIT_MACOS_TRAY=1`, dort gibt es ohne
  Opt-in keinen Toast. Ohne Toast bleibt ein sichtbares Fenster (Dialog), sonst ein Logeintrag, und das getrennte Gerät
  steht in der Geräteliste.
- **Die Zusage der Rückfrage gilt für den Moment der Prüfung.** Fällt der Relay zwischen Rückfrage und Bestätigung aus
  oder ist das Token seit 30 Tagen abgelaufen (der Desktop beantwortet es mit `token_expired`, ohne zu widerrufen),
  erfährt der Desktop nichts; das Gerät bleibt dann dort stehen, bis es entfernt wird.
- **Mehrere Tabs derselben Web-App.** Trennen läuft unter der Sperre des Abgleichs, und nach dem Löschen schreibt kein
  Tab seinen alten Stand zurück; die übrigen laden neu (#590). **Ungespeicherte Eingaben in einem anderen Tab** gehen
  dabei ohne Rückfrage verloren. Offen bleibt:
  - Ein **Browser ohne Web Locks** kann aus einem anderen Tab zwischen Abmeldung und Löschen noch einen Abgleich in die
    Box legen und die Abmeldung ersetzen. Dasselbe gilt überall, wenn das **Löschen scheitert** und ein anderer Tab
    danach abgleicht.
  - Sendet ein anderer Tab genau während des Trennens seinen **Erinnerungs-Zeitplan**, kann das Push-Objekt am Relay neu
    entstehen; es verfällt dort nach 90 Tagen.
  - Ein Tab, der noch mit einem **Stand vor #590** läuft, kennt die Löschkennung nicht und schreibt weiter wie bisher.
- **Die Wartezeit auf den Schlüssel ist begrenzt.** Kommt die Abmeldung über den Relay kurz nach dem Start an, wartet der
  Desktop bis zu 5 Sekunden auf den Schlüssel aus dem Schlüsselbund (`mobile_routes.KEY_WAIT_SECONDS`); danach `503`, und
  die Abmeldung geht verloren. Beim nächsten Start räumt `MobileService._maintain_keys` liegengebliebene Reste getrennter
  Geräte ab.
- **Passkeys der App-Sperre** bleiben auf dem Handy: aus dem Web lässt sich ein Passkey nicht löschen.
- **iOS:** Safari-Tab und installierte App haben getrennten Speicher; gelöscht wird nur der, in dem man gerade ist.

## App-Sperre der Web-App (#490): bekannte Grenzen

Die Web-App lässt sich mit der Geräte-Entsperrung sperren (Einstellungen → Sicherheit & Speicher, Abschnitt „Sperre“).

- **Eine Komfort-Sperre, kein Schutz der gespeicherten Daten.** Sie verdeckt die Oberfläche. Die Daten
  liegen weiter im Speicher des Browsers, und zwar **unverschlüsselt**: die Verschlüsselung des lokalen
  Speichers ist vorbereitet, aber noch ausgeschaltet (`pwa/vault.js`, `ENCRYPT_AT_REST`). Dazu gehören auch
  Gerätetoken, Geräteschlüssel und Box-Geheimnis. Wer an den Speicher des Browsers kommt (Kopie des Geräts,
  Entwicklerwerkzeuge), liest ihn ohne die Sperre.
- **Die Signatur der Entsperrung wird nicht geprüft.** Ohne Server gäbe es niemanden, dem sie etwas belegte,
  und Skript im selben Ursprung umgeht die Sperre ohnehin. Geprüft werden Challenge, Typ, Herkunft des
  Authenticators, Credential-ID und die Flags „Anwesenheit“ und „Verifizierung“ (`pwa/lock.js`).
- **Die Vorschau im App-Wechsler** wird nicht verdeckt.
- **Notausgang ist nur „Neu koppeln“:** er löscht alle lokalen Daten der Web-App, nicht übertragene Tage
  gehen verloren. Ein „Sperre zurücksetzen, Daten bleiben“ gibt es bewusst nicht: Browser melden „abgebrochen“
  und „Passkey nicht gefunden“ gleich, und wer das Handy in der Hand hat, käme so an die Einträge.
- **Der Passkey hängt am Host** (`xveyn.github.io`): zieht die Web-App um, ist er unbrauchbar und die Sperre
  muss neu eingerichtet werden.
- **Geprüft** in Chromium (virtueller Authenticator); auf iOS und in Firefox noch nicht.

## Push-Relay (#331): ein neuer Vertrauens-Ort

Die Handy-Erfassung kennt bisher nur GitHub Pages (statische PWA) und die LAN-Verbindung zum
Desktop. Erinnerungen als Push auf dem Handy brauchen einen Dienst im Internet, den **Relay**
(`relay/`, ein Cloudflare Worker). Das ist die erste Stelle, an der etwas außerhalb des eigenen Netzes
läuft.

- **Was der Relay sieht:** den Endpoint des Push-Dienstes (und damit den Browser-Anbieter), die
  Abo-Schlüssel, das Zufallsgeheimnis des Handys (gespeichert nur als Hash, der Worker sieht es aber bei jeder Anfrage im Klartext), die Zeitpunkte der Erinnerungen und ein
  verschlüsseltes Blob. Das genügt für „es gibt ein Gerät, das zu diesen Zeiten benachrichtigt wird".
- **Was er nicht sieht:** Arbeitszeiten, Kategorien, Namen. Der Text der Benachrichtigung ist mit einem
  Schlüssel verschlüsselt, den nur Handy und Service Worker kennen. Die Push-Dienste (Google, Mozilla,
  Apple, Microsoft) sehen zusätzlich Metadaten, den Inhalt nicht.
- **Eine am Handy eingetragene Zeit nimmt die Erinnerung nur heraus, wenn der neue Plan den Relay erreicht.**
  Die Web-App sendet ihn sofort nach dem Speichern (auch ohne Desktop, #507) und wiederholt bei einem Fehler. Ist
  das Handy dabei ohne Netz und wird die App geschlossen, bevor es wieder Netz hat, kommt die Erinnerung trotzdem;
  beim nächsten Öffnen wird der Plan nachgezogen. Die Erinnerung entfällt außerdem nur bei einer Ist-Zeit
  **derselben Kategorie** wie die Reservierung, wie am Desktop.
- **Abhängigkeit:** Cloudflare (Free-Plan: 100.000 Anfragen/Tag, 10 ms CPU je Anfrage) und der Betreiber,
  der den Worker veröffentlicht. Fällt der Relay aus, kommen keine Push-Erinnerungen; alles andere läuft wie
  bisher (Desktop-Toasts, Erfassung, Abgleich).
- **Keine Konten:** das Geheimnis erzeugt das Handy. Es gibt kein Passwort, das man verlieren könnte, aber
  auch keinen Weg, ein verlorenes Gerät vom Relay aus zu sperren; der Desktop löscht beim Widerruf eines
  Geräts dessen Relay-Objekt (best effort), ebenso beim Entfernen der App und bei der Deinstallation
  (#606); sonst räumt es sich nach 90 Tagen selbst auf. Das gilt nicht für Geräte, die der Desktop nach
  30 Tagen über den Ablauf hinaus (also 60 Tage nach dem letzten Abgleich) beim Start der App oder beim Speichern der
  Einstellungen vergisst (nur mit eingeschalteter Handy-Erfassung): ihr Geheimnis wird lokal entfernt, das Objekt verfällt am Relay nach 90 Tagen. Geht die Uhr des Rechners dabei
  um Wochen vor, trifft das auch gültige Handys; sie müssen neu koppeln.
- **Missbrauch ist begrenzt, nicht verhindert:** jede Absender-Adresse darf höchstens 30 Anfragen pro
  Minute stellen (Rate-Limit-Binding, zählt je Cloudflare-Standort und großzügig). Das hält Einzelne vom
  Massenanlegen von Geräten ab. Viele verteilte Adressen können das Tageslimit von 100.000 Anfragen trotzdem
  aufbrauchen; dann antwortet der Relay nicht mehr, bis der Tag um ist. Ein Gerät belegt höchstens rund
  235 KB (200 Einträge mit vollem Text, `relay/src/validate.js`), verwaiste verfallen nach 90 Tagen.
- **Push ist auf iOS und in Firefox für Android geprüft, in Firefox am Desktop nicht.** Der Zeitplan entsteht
  in der PWA aus dem Abgleich mit dem Desktop (Reservierungen, Sende-Zeitpunkte). Im WLAN geht der Abgleich
  dort nicht (Mixed Content); über den Relay (s. u.) entsteht ein Plan. Auf einem aktuellen iPhone kommen die
  Benachrichtigungen an (als Web-App installiert; Web-Push braucht dort die installierte Web-App). In Firefox
  auf Android funktionieren Koppeln, Abgleich und Push über den Relay (2026-11-09, dieselbe Web-App wie in
  Chrome); die Benachrichtigung zeigt dort **kein Logo**. Wie Safari sie darstellt, ist offen (#357).
- **Eine Reservierung, die am Desktop als Ist-Zeit erfasst wurde, meldet sich noch einmal**, bis der nächste
  Abgleich den Plan korrigiert (das Handy weiß es vorher nicht). Die Erlaubnis für Benachrichtigungen
  gilt je Gerät und Browser.
- **Der Desktop-Toast entfällt nur mit Sicherheit:** „Toast am Desktop unterdrücken“ greift nur, wenn das
  Handy die Erinnerung haben kann (Schalter an, Art angehakt, ein gekoppeltes Gerät mit bekanntem Relay-Geheimnis,
  letzter Abgleich höchstens 14 Tage her und nach der letzten Änderung der Reservierung und der Ist-Zeit des Tages).
  Im Zweifel melden sich beide, etwa wenn du am Desktop Arbeitszeit einträgst und am selben Tag noch eine weitere
  Reservierung hast, oder wenn die Uhr des Handys beim Anlegen einer Reservierung vorging.
  Ob der Zeitplan den Relay erreicht hat und das Handy die Meldung wirklich anzeigt (Energiesparmodus,
  Berechtigung seit dem letzten Abgleich entzogen), weiß der Desktop nicht; deshalb ist das Unterdrücken
  standardmäßig aus. Geänderte Erinnerungs-Einstellungen am Desktop kennt das Handy erst nach dem nächsten Abgleich,
  und was mit einem älteren Stempel nachkommt (Reservierung aus dem Kalender-Abgleich, Ist-Zeit aus dem Drive-Sync),
  gilt als bekannt; ebenso eine Änderung in derselben Sekunde wie der Abgleich.
- **Die Testbenachrichtigung prüft nur die Zustellung:** sie zeigt, dass Relay, Push-Dienst und Service Worker das Handy erreichen, nicht dass ein Zeitplan angekommen ist. Pro Gerät höchstens alle 10 Sekunden. Gegen einen Relay, der noch nicht neu ausgerollt wurde, meldet sie „Der Relay kennt den Test noch nicht“ — erst `wrangler deploy`, dann Web-App und Desktop.
- **Nur Push-Dienste der Browser:** der Relay sendet nur an FCM, Mozilla, Apple und Windows (Liste in
  `relay/src/validate.js`). Ein neuer Dienst wird dort eingetragen.

## Abgleich über den Relay (#358): ein zweiter Vertrauens-Ort

Safari (iPhone, iPad) erreicht den Rechner im WLAN nicht (Mixed Content, s. „Handy-Erfassung“); bei Firefox
wird derselbe Mechanismus erwartet, ist aber nicht ausprobiert. Für iPhone und iPad läuft der Abgleich deshalb
über die **Box** desselben Relays wie die Push-Erinnerungen (`relay/`,
ein Cloudflare Worker): das Handy legt die verschlüsselte Anfrage dort ab, der Desktop holt sie ab und legt
die Antwort ab. Verschlüsselung, Zähler und Abgleich sind dieselben wie im WLAN; neu ist nur der Transport.
Spec: `docs/superpowers/specs/2026-11-02-ios-relay-abgleich-design.md`; Datenflüsse im Einzelnen und Kontakt
für Fragen: `docs/datenschutz.md` (die Web-App verlinkt es im Koppel-Bildschirm und unter Einstellungen → Benachrichtigungen und Über die App, der Desktop zeigt es unter Einstellungen → App).

- **Was der Relay sieht:** Pfad, Statuscode, Zähler, Nonce, Feldnamen, Größe, Zeitpunkte, die IP-Adresse
  und das Gerätetoken im Klartext. **Nie** Einträge, Kategorien, Namen oder Einstellungen: sie liegen
  Ende-zu-Ende verschlüsselt im Umschlag, der Relay hält keinen Schlüssel. Er kann Verbindungen über die
  Zeit verknüpfen (Metadatenrisiko).
- **Ein fotografierter QR-Code erlaubt das Koppeln von überall im Internet**, solange der Kopplungscode
  gilt (fünf Minuten). Der LAN-QR verlangte Zugang zum Netz. Das Geheimnis der Box im QR-Code gilt, bis die
  Box gelöscht wird (Widerruf: mit „Handy verloren“ sofort, sonst nach 14 Tagen; erneutes Koppeln,
  „Zeiterfassung entfernen“, 14 Tage Leerlauf); wer es kennt,
  kann Slots überschreiben, den Desktop verdrängen, unversiegelte Fehler fälschen und die Box löschen —
  Inhalte lesen oder synchronisieren kann er nicht (das braucht den Geräteschlüssel). Der Koppel-Dialog zeigt
  das Geheimnis nie als Text, nur als QR-Code, und warnt.
- **Der Desktop muss laufen.** Ist er aus oder im Ruhezustand, meldet die Web-App nach höchstens 15 s
  „Desktop hat nicht geantwortet“ (die Box hat die Anfrage angenommen, es kam keine Antwort); automatische
  Abgleiche pausieren dann 30 s. Die Anfrage bleibt in der Box und wird beim nächsten Verbinden des Desktops
  zugestellt; die Änderungen bleiben auf dem Handy, bis ein Abgleich gelingt. Die Box hält sie rund zwei
  Wochen (13 bis 14 Tage nach der letzten Nachricht des Handys): ist der Desktop länger aus, leert sie sich,
  und die Änderungen kommen erst mit dem nächsten Abgleich des Handys an, sofern sie dort noch liegen (iOS
  löscht den Speicher eines Browser-Tabs nach sieben Tagen ohne Nutzung, s. unten). Wer den Desktop nur
  selten startet, etwa zum Monatsende, öffnet vor dem Bericht einmal die Web-App.
- **„Widerrufen“ erfährt das Handy nur in den 14 Tagen nach dem Widerruf** (#611), und nur, wenn es in
  dieser Zeit abgleicht, während der Desktop läuft: so lange bleibt seine Box verbunden, und der Desktop
  antwortet wie im WLAN mit `token_revoked`. Danach, und sofort beim Widerruf mit dem Häkchen „Handy
  verloren oder gestohlen“, löscht der Desktop die Box; das Handy meldet dann wie bei einem ausgeschalteten
  Desktop „Der Desktop hat nicht geantwortet“ (der Text nennt den Widerruf als mögliche Ursache). Nach Ablauf
  der Frist wird gelöscht, sobald die App mit eingeschalteter Handy-Erfassung läuft, sonst beim nächsten Start.
  Ein vergessenes Häkchen lässt sich nicht nachholen: widerrufene Geräte stehen nicht mehr in der Liste, die
  Box bleibt bis zum Ende der Frist (lesen oder abgleichen kann darüber niemand). Ein Gerät, das vor #611
  widerrufen wurde, hat keine Frist.
- **Eine Relay-Box kann nach einer Kopplung im WLAN verbunden bleiben** (#653). Koppelt ein Handy im WLAN neu, löst
  der Desktop seine Box. Scheitert das (Datei nicht schreibbar, App wird gerade beendet) oder wurde das Handy schon
  mit einer früheren Version im WLAN neu gekoppelt, bleibt sie verbunden, bis das Gerät erneut gekoppelt oder
  widerrufen wird; die Geräteliste zeigt so lange „Relay: verbunden“. Das Handy benutzt die Box nicht, sie trägt
  nichts.
- **Grenzen:** höchstens 256 KiB je Nachricht (#538), höchstens 60 Nachrichten je Minute und Verbindung, je Rolle
  eine Verbindung (zwei Tabs der Web-App verdrängen sich, die Meldung nennt es), ein Handy je Kopplung.
- **Datenmenge** (#538): jede Antwort trägt den ganzen geladenen Verlauf und muss in eine Nachricht passen. Der
  Desktop kürzt deshalb den Verlauf, den das Handy sieht, bis die Antwort passt (die Wochenansicht sagt dann
  „wegen der Datenmenge“), nie unter das Standardfenster von 90 Tagen. Gesendete Tage kommen in der Antwort
  zurück, auch ältere: sind mehr Tage nicht übertragen, als in eine Anfrage oder ihre Antwort passen, schickt das
  Handy sie in kleineren Päckchen. Gemessen mit einem gewünschten Verlauf von 365 Tagen:

  | Nutzung | Verlauf über den Relay | im WLAN | 400 nicht übertragene Tage über den Relay |
  |---|---|---|---|
  | 1 Slot je Arbeitstag (Mo–Fr), ohne Notiz | 365 Tage | 365 Tage | 1 Anfrage |
  | 3 Slots je Arbeitstag, Notiz mit rund 40 Zeichen | 365 Tage | 365 Tage | 1 Anfrage |
  | 6 Slots an jedem Tag, Notiz mit 100 Zeichen | rund 144 Tage | 365 Tage | 8 bis 9 Anfragen, Päckchen zu 50 bis 100 Tagen |

  Bei wenigen nicht übertragenen Tagen (etwa nach ein paar Tagen ohne Netz) bleibt es in allen drei Fällen bei
  einer Anfrage. Nahe an der Grenze unten werden die Päckchen klein: bei 9 Slots an jedem Tag mit Notizen brauchen
  150 nicht übertragene Tage der letzten Monate rund 20 Anfragen, 400 rund 110, und schon 60 ältere Tage rund 25.
  Der Relay nimmt je Adresse höchstens 30 Verbindungen in der Minute an, und jede Anfrage der Web-App ist eine;
  darüber endet der Abgleich mit „Relay nicht erreichbar“. Was bis dahin übertragen ist, bleibt übertragen, der
  nächste Abgleich macht mit dem Rest weiter.

  **Gar nicht mehr über den Relay** geht der Abgleich, wenn schon 90 Tage nicht in eine Nachricht passen: mit
  einer Notiz von 100 Zeichen an jedem Slot ab 14 Slots je Arbeitstag oder ab 10 Slots an jedem Tag, ohne Notizen
  ab 34 bzw. 24. Das Handy meldet dann, die Antwort sei für den Relay zu groß, und nennt als Ausweg den Abgleich im
  WLAN (Android mit Chrome, neu gekoppelt), der keine solche Grenze kennt; was mit einem Desktop bis 1.30.1 gilt,
  steht im nächsten Punkt. **Das ist ein Rückschritt** gegenüber 1.30.1, wo eine Nachricht 1 MiB groß sein durfte:
  mit auf 90 Tage zurückgesetztem Verlauf ging der Abgleich dort bis 39 Slots an jedem Tag mit Notizen, sonst bis
  zur Obergrenze von 50 Slots je Tag. Wer dazwischen liegt, gleicht über den Relay nicht mehr ab. Der Preis ist
  bewusst gezahlt: jede Box belegt beim Relay Speicher bis zu ihrer Nachrichtengröße, und dieser Speicher ist für
  alle Nutzer zusammen begrenzt (s. „Speicher für alle zusammen“).
- **Desktop bis 1.30.1** (#538): er kürzt den Verlauf nur auf sein eigenes Budget und sendet Antworten bis 1 MiB,
  der Relay nimmt aber höchstens 256 KiB je Nachricht an. Ist eine Antwort größer, schließt der Relay die Verbindung
  des Desktops (sein Protokoll sagt „Relay-Box … nicht verbunden (geschlossen, Code 1009)“), und beim Handy kommt
  nichts an: es meldet nach 15 Sekunden, der Desktop habe nicht geantwortet, und jeder weitere Abgleich endet
  genauso. Eine Antwort über 1 MiB ersetzt ein solcher Desktop durch den kleinen Hinweis „zu groß“; das Handy
  halbiert dann die Zahl der Tage, bis die Antwort darunter liegt, und liegt sie noch über 256 KiB, endet es wie
  eben. Die gesendeten Tage hat der Desktop jedes Mal übernommen; das Handy schickt sie trotzdem erneut, mit
  demselben Risiko für Reservierungen wie nach einer verlorenen Antwort. Hält das sieben Tage an, gilt das Token
  des Handys nicht mehr, und es muss neu gekoppelt werden. Abhilfe: den Desktop aktualisieren (ab 1.31.0 kürzt er
  den Verlauf, bis die Antwort in eine Nachricht passt). Den Verlauf am Handy auf 90 Tage zurückzusetzen hilft nur,
  wenn 90 Tage samt den nicht übertragenen Tagen in eine Nachricht passen: bleibt die Antwort aus, schickt das
  Handy nicht von selbst weniger Tage. Betroffen ist, wo ein neuerer Desktop über den Relay den Verlauf kürzen oder
  die Tage auf mehrere Anfragen verteilen würde (in der Tabelle unter „Datenmenge“ die dritte Zeile, nicht die
  ersten beiden).
- **Web-App mit einem Stand vor dem Abend des 5.12.2026** (#538): sie schickt Anfragen bis 1 MiB. Eine über
  256 KiB lehnt der Relay ab, und sie meldet, die App-Versionen von Handy und Desktop passten nicht zusammen. Nach
  dem Update („Neue Version verfügbar“ → „Jetzt neu laden“, oder die Web-App ganz schließen und neu öffnen)
  halbiert sie die Zahl der Tage selbst.
- **Kontingent:** der kostenlose Cloudflare-Plan erlaubt 100 000 Worker-Anfragen am Tag **für alle Nutzer
  zusammen** (wie beim Push); je Austausch fällt eine Verbindung an. Ist es aufgebraucht, antwortet der
  Relay nicht mehr, bis der Tag um ist. Zahlen des `Box`-Objekts im Dashboard (CPU je `put` voller Größe, GB-s
  im Leerlauf) sind **nicht gemessen**.
- **Speicher für alle zusammen** (#526): der kostenlose Plan hat 5 GB für alle Boxen und Push-Geräte. Jeder
  kann sich ein Geheimnis ausdenken, also Boxen anlegen und mit Nachrichten bis 256 KiB füllen; ist der Speicher
  voll, scheitert jeder Abgleich über den Relay, für alle. Verhindern lässt sich das auf dem kostenlosen Plan
  nicht, nur begrenzen: eine Box räumt sich spätestens **14 Tage** nach ihrer letzten Nachricht selbst auf.
  Das begrenzt, wie lange Müll **nach dem Ende eines Angriffs** liegen bleibt; wer weiter sendet, hält seine
  Boxen beliebig lange. Push-Geräte teilen denselben Speicher und räumen sich erst nach 90 Tagen auf; über
  sie füllt er sich knapp halb so schnell, dafür bleibt der Müll länger (#540). Eine kürzere Frist nur für Boxen, an
  denen erst eine Seite angemeldet war, hülfe nicht: wer das Geheimnis erfindet, kann beide Seiten spielen.
  Die Höchstgröße von 256 KiB je Nachricht (#538) begrenzt, wie schnell er sich füllt. **Übergang:** eine Box,
  deren letzte Nachricht vor dem Ausrollen der 14-Tage-Regel (26.11.2026) lag, behält ihre damals gesetzte
  90-Tage-Frist, bis wieder eine Nachricht kommt (dann gilt die neue); spätestens Ende Februar 2027 ist auch der
  letzte solche Rest geräumt.
- **iOS-Eigenheit:** Safari-Tab und installierte Web-App haben getrennten Speicher, und iOS löscht den Speicher
  im Tab nach sieben Tagen ohne Nutzung. Auf einem aktuellen iPhone hat das Koppeln mit der Kamera-App
  funktioniert; je nach iOS-Version öffnet sie den QR-Link aber im Browser statt in der installierten Web-App.
  Der sichere Weg ist „QR-Code scannen“ **in** der Web-App. Die Web-App weist darauf hin.
- **Nicht geprüft:** Safari im Hintergrund (schließt es die WebSocket sauber, Wiederverbinden), Neustart der
  installierten Web-App, der Desktop unter macOS (#421; Windows und Linux sind bestätigt),
  Chrome auf Android über den Relay. Firefox auf Android ist geprüft: Koppeln, Abgleich und Push
  (2026-11-09).

## Reservierungen im Google Kalender: bekannte Grenzen

- **Je Tag gilt der neuere Stand, nicht je Reservierung.** Trägst du auf Gerät B eine weitere
  Reservierung an einem Tag ein und löschst danach auf Gerät A, das sie noch nicht kennt, eine andere
  Reservierung desselben Tages, gewinnt der Tag von A: die neue Reservierung verschwindet auch auf B.
- **Eine Änderung während eines laufenden Abgleichs** gilt beim nächsten Abgleich als schon bekannt.
  Wurde der Termin derselben Reservierung zugleich im Kalender gelöscht, entfällt sie samt Änderung.
  Das Zeitfenster sind die Sekunden des Abgleichs.

## Slot-Notizen (#519): bekannte Grenzen

Die Notiz liegt am Tag je Startzeit (`notes`, s. `CLAUDE.md`, `src/slot_notes.py`) und
reist mit dem Tag durch Sync und Konflikte. Ältere Versionen kennen den Schlüssel nicht; was
daraus folgt, ist in einer gemischten Flotte nicht ganz zu schließen.

- **Eine alte Version ändert die Startzeit eines Slots oder löscht ihn: die Notiz geht
  verloren,** die Zuordnung hängt an der Startzeit. Tauscht sie die Zeiten zweier Slots, wandern die
  Notizen mit den Zeiten. Zwischen zwei neuen Geräten gibt es das nicht: sie schreiben `notes` an
  jedem Tag mit, der Notizen hat oder hatte, auch über das Löschen des Tages hinweg (s. unten).
- **Eine gelöschte oder geänderte Notiz kann in einer gemischten Flotte zurückkommen.** Dafür
  braucht es drei Geräte in dieser Reihenfolge: ein neues Gerät entfernt oder ändert die Notiz und
  synchronisiert, ein altes speichert denselben Tag danach neu (im Sync-Doc fehlt der Schlüssel), und
  ein drittes neues Gerät, das noch den Stand mit der alten Notiz hält, synchronisiert vor dem
  ersten. Es erbt die alte Notiz und macht sie zum neuesten Stand; am Ende haben alle Geräte die alte
  Notiz, ohne Konflikt, und die Änderung des ersten Geräts ist spurlos weg. Synchronisiert das erste
  Gerät zuerst, bleibt seine Fassung. Schließen ließe sich das nur mit eigenen Zeitstempeln je Notiz.
- **Ein altes Gerät braucht dafür keine Bedienung.** Solange für den Tag ein gelöster Konflikt in der
  Liste steht (bis zur Kompaktierung), baut seine Schleife über die Auflösungen den Tag bei jedem Sync
  aus vier Schlüsseln neu; das zählt wie ein Neuspeichern ohne `notes`.
- **Welche Löschungen den Schlüssel behalten.** Ein Tombstone trägt `notes: {}`, wenn der gelöschte
  Stand den Schlüssel trug: beim Löschen am neuen Desktop und beim Löschen am Handy (der Desktop setzt
  den Schlüssel nach seinem Eintrag). Eine als „gelöscht“ gelöste Konflikt-Auflösung schreibt ihn,
  wenn der gespeicherte Stand oder einer der beiden Kandidaten ihn trägt (oder die Wahl eine Notiz
  hat); Tombstone und Auflösung tragen ihn dann beide. Ein Tombstone eines **alten** Geräts hat nur
  vier Schlüssel, ebenso einer, den die Auflösungs-Schleife eines alten Geräts neu baut (er gewinnt
  bei gleichem Stempel über die Textform); ein danach neu angelegter Tag ohne Schlüssel kann dann von
  einem Gerät, das noch einen Stand mit Notiz hält, die alte Notiz zurückbekommen.
- **Welche Neuanlagen den Schlüssel tragen.** Legt ein neuer Desktop einen Tag über einem Tombstone
  mit Schlüssel neu an, trägt der neue Tag ihn sofort und erbt nichts. Eine PWA, die für den Tag kein
  `notiz` sendet (älterer, noch gecachter Stand oder ein Tag ohne Notizwissen, s. `pwa/CLAUDE.md`), und
  ein altes Gerät legen den Tag ohne Schlüssel an; er bekommt ihn im Merge,
  sobald das mergende Gerät den Tombstone mit Schlüssel hält (`notes: {}`, Stempel + 1 s). Beim
  Handy ist das immer der Fall, der Desktop hält den Tombstone selbst. **Grenze:** synchronisiert ein
  Gerät, das noch den Stand mit Notiz von vor dem Löschen hält, den ohne Schlüssel neu angelegten Tag
  **bevor** ein Gerät mit dem Tombstone es tut, erbt er die alte Notiz, und sie kommt zurück
  (dieselbe Reihenfolge-Abhängigkeit wie in der Drei-Geräte-Grenze oben).
- **Nach der Kompaktierung fehlt die Markierung.** Die Kompaktierung entfernt abgeschlossene
  Tombstones samt `notes: {}`. Ein danach neu angelegter Tag wird ohne Schlüssel geschrieben (es gibt
  keinen Vorgänger mehr, der ihn trug), und ein Gerät, das seit **vor** dem Löschen offline war und
  den Stand mit Notiz hält, erbt beim nächsten Sync die alte Notiz in den neuen Tag.
- **Die Anhebung um eine Sekunde macht den ergänzten Stand zum neuesten.** Dafür reicht schon eine
  Sekunde Uhrabweichung: zeigt die Uhr eines Handys etwa eine Sekunde mehr als die des Desktops (oder
  läuft der Abgleich in derselben Sekunde wie das Speichern), ist der Stempel des gespeicherten Tages
  mit Notiz danach jünger als der Abgleich-Zeitpunkt (`last_pull_at`), den der Desktop sich merkt.
  Ändert eine PWA, die kein `notiz` sendet, denselben Tag erneut, gelten beide Seiten als seither
  geändert, und es entsteht ein unnötiger Konflikt „Handy gegen Handy“; Daten gehen nicht verloren
  (s. „Last-Write-Wins hängt an den Geräte-Uhren“).
- **Eine alte Version löst einen Konflikt, dessen Stände sich nur in der Notiz unterscheiden:** sie
  sieht zwei gleiche Karten, es gilt der jüngere Stand.
- **Ein Konflikt zwischen zwei alten Ständen zeigt keine Notiz.** Tragen beide Stände eines Tages den
  Schlüssel `notes` nicht (beide von einer älteren Version geschrieben), zeigen die Karten im
  Konfliktdialog keine Notiz. Hat der Tag auf diesem Gerät eine Notiz zur selben Startzeit, bleibt sie
  beim Auflösen trotzdem erhalten; die Karte zeigt sie nur nicht. Das ist hinnehmbar: es geht keine
  Notiz verloren, und der Fall braucht zwei Schreiber in einer älteren Version.
- **Geteilte Arbeitszeiten kommen ohne Notizen an.** Die Teilen-Datei bleibt bewusst bei den vier
  Slot-Feldern (v3).
- **Eine Auflösung kann von einem alten Schreiber überholt werden.** Schreibt ein Gerät in der alten
  Version einen Tag genau eine Sekunde, bevor der Nutzer auf einem anderen Gerät den Konflikt für
  diesen Tag auflöst, kann die Anhebung um eine Sekunde den alten Stand auf den Stempel der Auflösung
  heben. Dann entscheidet die Geräte-ID, und der alte Wert kann den aufgelösten in den Einträgen
  ersetzen (der Konflikt-Datensatz bleibt erhalten; ohne Notizen hätte die Auflösung gewonnen). Das
  geschieht auf einem neuen Gerät, das den alten Stand im selben Merge sieht, in dem es die Auflösung
  erst anwendet. Schreibt das alte Gerät in **derselben** Sekunde wie die Auflösung, entscheidet ohne
  Notizen die Geräte-ID; mit Notizen liegt der angehobene alte Stand eine Sekunde nach ihr und gewinnt
  immer. Das ist symmetrisch und stabil und braucht eine gemischte Flotte mit Notizen am Tag.
  Möglicher Fix: die Anhebung erst nach den Auflösungen anwenden und nur, wenn der Eintrag danach noch
  der Gewinner ist.
- **Handy: eine Notiz entfernt eine Desktop-Notiz, die das Handy nie sah.** Hat das Handy einen Tag geändert, bevor es
  Notizen kannte oder dessen Notizwissen das Handy verworfen hat, und ihn noch nicht gesendet, und speichert ihn dann
  mit einer Notiz, gehen die übrigen Slots mit `""` hinaus. Hatte der Desktop dort eine Notiz, ist sie danach weg.
- **Handy: nach einem Desktop-Downgrade verschwinden die Notizen vom Handy.** Die erste Antwort ohne `slot_notes` ersetzt
  jeden Tag im Fenster durch den Stand ohne `notiz`; nur Tage, die das Handy lokal behält (nicht übertragen), behalten ihre.
  Das Notizfeld im Editor fehlt, bis der Desktop wieder `slot_notes` nennt. Am Desktop bleiben die Notizen erhalten.
- **Handy: nach einem Downgrade oder einer Kopplung an einen älteren Desktop werden Tage „abgelehnt“.** Ein Desktop vor
  #527 lehnt `notiz` als unbekanntes Slot-Feld ab (`422`). Bis seine erste Antwort angekommen ist, sendet das Handy bekannte,
  nicht übertragene Tage noch mit `notiz`; jeder davon wird als „abgelehnt“ markiert und geht erst nach erneutem Speichern
  (dann ohne `notiz`) hinaus.
- **Handy: eine Notiz, die während eines laufenden Abgleichs getippt wurde, kann verloren gehen.** Speichert man einen Tag,
  während die Anfrage unterwegs ist (oder ist der Tag „abgelehnt“), und trägt die Antwort des Desktops eine Fassung dieses
  Tages, die anders ist als die in dieser Anfrage gesendete (der Desktop hat ihn seit dem letzten Abgleich geändert),
  vergisst das Handy sein Notizwissen für diesen Tag und sendet ihn ohne `notiz`: der Desktop behält so seine Notizen,
  statt sie still zu löschen. Eine in genau dieser Fassung getippte Notiz geht dabei nicht hinaus und
  verschwindet vom Handy.

## Slot-Reihenfolge (#520): bekannte Grenzen

Die Slots eines Tages stehen chronologisch, nach Kategorie oder in einer eigenen Reihenfolge
(Einstellungen → Arbeitszeit → „Slots eines Tages“, `slot_order_mode`, synchronisiert).

- **Reservierungen bleiben in Zeilenreihenfolge.** Kalender-Termin und Sende-Erinnerung hängen positionsweise
  an ihren Slots; ein Umsortieren im Speicher ließe sie auf andere Slots wandern. Die Anzeige sortiert trotzdem.
- **Das Handy liest den Modus nur.** Ändern lässt er sich am Desktop.
- **Eine noch gecachte Web-App von vor der Slot-Reihenfolge** speichert einen Tag beim Bearbeiten
  chronologisch: eine eigene Reihenfolge dieses Tages geht dann verloren, bis das Update der Web-App ankommt
  (kein Konflikt, kein Datenverlust an den Zeiten selbst).
- **Lokale API und Sync-Doc** liefern die gespeicherte Reihenfolge, nicht die angezeigte.

## Krankheitstage: bekannte Grenzen

- **Der Durchschnitt der letzten 3 Monate zählt unerfasste Tage als 0 Minuten.** Die App unterscheidet „noch nicht
  erfasst“ nicht von „nicht gearbeitet“; und er enthält Mehrarbeit, weil sie die vertragliche Arbeitszeit nicht kennt.
  Bei einem Zeitraum in der Zukunft endet das Fenster heute.
- **Ein gelöschter Krankheitstag kann zurückkehren.** Es gibt keinen Self-Heal (ein fehlender Tag beweist keine Löschung,
  ältere Geräte lassen den Bereich beim Push fallen): hat ein Gerät den Tombstone vor der Kompaktierung nicht erhalten,
  weil es offline war oder weil ein älteres Gerät den Bereich `sick` gerade fallen ließ, bringt es den Tag zurück.
- **Ein zu langer Block fällt am Handy erst beim Abgleich auf.** Dialog, lokale API und Handy-Abgleich lehnen einen
  Block über 366 Tage ab. Die Web-App prüft beim Melden aber nur den gemeldeten Zeitraum, nicht die angrenzenden
  Krankheitstage des Desktops: grenzt eine Meldung an einen langen Block, erscheint am Handy der erste Tag, der ihn
  über 366 Tage verlängern würde, als abgelehnt; die übrigen Tage gehen beim nächsten Abgleich hinaus. Ein Block, der
  schon länger ist (etwa aus einer älteren Version), bleibt bearbeitbar: Minuten ändern und Tage entfernen verlängern
  ihn nicht.
- **Eine Reservierung, die nur am Handy lebte und im selben Abgleich gelöscht ankommt, kennt der Desktop nicht.** Legt
  jemand am Handy eine Reservierung an, löscht sie vor dem nächsten Abgleich wieder und meldet sich für den Tag krank,
  kommt nur ihr Tombstone an: der Tag wird aus der Standardzeit bzw. dem Durchschnitt vorbelegt, nicht aus der
  Reservierung. Eine Reservierung, die das Handy lebend mitschickt, zählt dagegen schon, ebenso die Ist-Zeiten derselben
  Anfrage.
- **Ein Krankheitstag mit einem Stempel mehr als 14 Minuten in der Zukunft lässt sich am Handy vorerst nicht ändern oder
  entfernen.** Trägt er
  am Desktop einen solchen Stempel (die Uhr eines Geräts ging beim Speichern vor), verliert die Änderung am Handy beim
  Abgleich ohne Hinweis, und der Tag steht wieder da, bis die Uhrzeit den Stempel eingeholt hat. Am Desktop lässt er
  sich ändern; mit Drive-Sync kann ihn dort ein anderes Gerät aus demselben Grund zurückbringen.
- **Mit einem Desktop bis 1.31.0 hinterlässt ein am Handy gemeldeter und vor dem Abgleich wieder entfernter
  Krankheitstag einen Löschvermerk.** Die Web-App sendet das Entfernen auch für einen Tag, den der Desktop nie
  bestätigt hat (#566); ein Desktop bis 1.31.0 legt dafür einen Löschvermerk an (Datum, „gelöscht“, keine Stunden),
  der bis zur nächsten Kompaktierung mit dem Drive-Sync zu den anderen Geräten reist. Ab 1.31.1 verwirft der Desktop
  ihn.
- **„Krankheit entfernen“ in der Web-App entfernt nur die Tage, die das Handy kennt.** Das Handy hält Krankheitstage nur
  in seinem Lesefenster (standardmäßig die letzten 90 Tage, dazu 14 Tage voraus). Beginnt ein Block vor dem Fenster
  (oder endet er dahinter), entfernt das Handy nur den Teil darin; die Tage davor bzw. danach bleiben am Desktop krank
  gemeldet. Die Rückfrage am Handy nennt genau die Tage, die es entfernt; den Rest löscht der Desktop (Rechtsklick auf
  den Block).
- **Das Bis-Datum von „Krank melden“ in der Web-App ist auf iOS ungeprüft.** Der Dialog nutzt ein natives
  `<input type="date">`; Safari zeichnet solche Felder mit eigener Breite (bei der Zeitauswahl führte das zu #511). Das
  Feld steht allein in voller Breite, Überlappen ist daher unwahrscheinlich. Zu prüfen im Pre-Release auf einem
  iOS-Gerät.

## Beschädigte oder fremde Daten (lokale Stores)

### Zeiterfassungsdaten (`zeiterfassung.json`)

- **Ungültige Slot-Werte werden beim Lesen ersetzt, nicht repariert.** Eine gespeicherte Pause, die keine ganze Zahl von 0 bis 1440 ist (`null`, Text, `30.5`, negativ, `inf`), zählt `0`; `start`/`end` ohne Text zählen als leer, eine Kategorie ohne Text als „ohne Kategorie“. Die Datei behält den Originalwert, bis der Tag neu gespeichert wird.
- **Was beim Laden nicht Objekt-förmig ist, wird verworfen.** Das betrifft nur Einträge und Slots, die kein JSON-Objekt sind (Handbearbeitung, Fremd-Sync). Außerdem wird ein `slots`, das keine Liste ist, zu `[]`, und ein Top-Level, das kein Objekt ist, wird wie eine unparsebare Datei quarantäniert: die App startet ohne diese Daten und sagt das beim Start, mit dem Ort der Kopie. Vorher liegt eine Kopie als `zeiterfassung.json.corrupt-<Zeitstempel>` neben der Datei; es bleiben die neuesten fünf Sicherungen. Scheitert die Kopie, bleibt die Datei unverändert und der reparierte Stand gilt zunächst nur im Speicher; beim nächsten Speichern wird die Sicherung noch einmal versucht, und gelingt sie auch dann nicht, steht im Log „Schreiben ohne Sicherung“ und die verworfenen Einträge sind weg. Die Sicherungen sind volle Kopien der Nutzerdaten: „Meine Daten löschen“ im Uninstaller und „Zeiterfassung entfernen“ räumen sie mit ab.
- **Ein Remote-Doc mit einem Nicht-Objekt in `slots` ist ungültig** und wird wie andere Strukturfehler behandelt (Remote quarantänen, lokaler Stand wird neue Wahrheit).
- **Lässt sich eine Datei im Datenordner weder lesen noch beiseitelegen, startet die App nicht.** Den Start verhindern `zeiterfassung.json`, `conflicts.json`, `reservations.json`, `vacations.json` und `sick.json`, wenn sie unlesbar sind oder kaputt und nicht umzubenennen (gesperrt, Ordner schreibgeschützt), dazu `settings.json`, wenn sie sich nicht lesen lässt, und ein nicht beschreibbarer Datenordner (der installierte Build schreibt `settings.json` bei jedem Start). So wird keine Datei beim nächsten Speichern ohne Kopie überschrieben (Audit N4). Die übrigen Dateien (Webhooks, SMTP, Handy-Erfassung) starten leer oder schreibgeschützt. Eine Meldung nennt Datei, Ort und Grund und, wenn eines geschrieben wird, das Protokoll, sonst das Ende des Tracebacks (#620); danach beendet sich die App, erneut starten hilft, sobald die Datei frei ist. Vorher versucht es die App bei diesen Dateien nach 1,5 Sekunden genau einmal erneut (#629): eine nur kurz gesperrte Datei (Virenscanner, Backup, Sync-Programm beim Login) hält den Start so nicht auf, eine länger gesperrte verzögert die Meldung um diese Zeit. Ohne Display gibt es die Meldung nur im Terminal und im Protokoll (#145); still bleibt ein Fehler, bevor `main.py` überhaupt geladen ist (fehlende Bibliothek im Build). Geprüft unter Linux/X11 und unter Windows, dort auch mit `--minimized` wie beim Autostart (die Meldung liegt vor allen Fenstern); wie sie unter macOS erscheint, ist ungeprüft.

### Reservierungen, Urlaub und Krankheitstage (#486)

Die drei Stores reparieren eine beschädigte Datei beim Laden nach demselben Muster wie `zeiterfassung.json`: erst eine Kopie `<datei>.corrupt-<Zeitstempel>` (die neuesten fünf bleiben), dann der reparierte Stand zurück in die Datei. Der Hinweis beim Start nennt nur Anzahlen und den Ort der Kopie, nie Inhalte. Scheitert die Kopie, gilt dasselbe wie oben. Auch diese Sicherungen räumen der Uninstaller („Meine Daten löschen“) und „Zeiterfassung entfernen“ mit ab; die von `sick.json` sind Gesundheitsdaten.

- **Eine verworfene Urlaubsperiode muss man neu eintragen.** Eine Periode ohne gültigen Zeitraum (Datum fehlt, liegt außerhalb der Jahre 2000–2100 oder `from` nach `to`) entfällt. Ihr Termin im Google Kalender bleibt als Erinnerung stehen (#621) und wird gelöscht, sobald ein neuer Urlaub seinen Zeitraum berührt oder man beim Abschalten des Urlaubs-Pushs die Termine entfernen lässt; wer den Urlaub nicht neu eintragen will, löscht ihn in Google von Hand. Das setzt voraus, dass die Periode ihre Termin-ID noch trägt: ist auch die unlesbar oder die ganze Periode kein Objekt, löscht der nächste Abgleich den Termin wie bisher, und der Zeitraum steht nur noch in der Kopie. Ebenso nach einem Wechsel zurück auf eine ältere Version, die den Merker nicht kennt.
- **Ein verworfener Reservierungs-Slot kommt nur zurück, wenn sein ganzer Tag entfällt.** Ein Slot ohne lesbare Uhrzeit (fehlt oder ist kein `HH:MM`) wird verworfen, ebenso einer ohne Kalendertermin, dessen Ende nicht nach dem Beginn liegt (#623). Bleibt dem Tag damit kein Slot, entfällt der ganze Tag, und der nächste Abgleich übernimmt seine Termine wieder aus dem Google Kalender. Behält der Tag andere Slots, gilt er als aktueller Stand, und der Abgleich löscht den Termin des verworfenen Slots. Ohne Kalendertermin steht der Slot nur noch in der Kopie.
- **Ein reparierter Reservierungstag mit unbrauchbarem Zeitstempel gilt als zuletzt beim Kalender-Abgleich geändert.** Ohne Kalendertermin bekommt er einen Stempel eine Sekunde nach dem letzten Abgleich (#622); eine seither gemachte Änderung desselben Tags vom Handy gewinnt, eine noch ältere, nicht abgeglichene verliert. Ohne je einen Abgleich gilt er als ältester Stand, ebenso mit Kalendertermin (dann entscheidet der Kalender). Ist der gespeicherte Zeitpunkt des Abgleichs selbst unbrauchbar, bekommt der Tag die Zeit der Reparatur.
- **Ein Kalendertermin über Mitternacht wird in der App gekürzt.** Die App kennt nur Slots innerhalb eines Tages. Hat jemand einen Termin der App in Google über Mitternacht gezogen, übernimmt ihn ein Gerät, das den Tag noch nicht kennt, bis 23:59, einen Termin ohne Dauer mit einer Minute (#623); eine Pause, die nicht mehr in den Slot passt, entfällt. Der Termin in Google bleibt dabei, wie er ist, bis dieser Slot in der App geändert wird; dann schreibt sie ihre Zeiten. Ein Gerät, das den Tag schon hat, übernimmt in Google geänderte Uhrzeiten nicht, sondern setzt den Termin beim nächsten Abgleich auf seine eigenen zurück. Einen schon so gespeicherten Slot kürzt die Reparatur beim Laden genauso, wenn er einen Kalendertermin hat.
- **Verlorene Urlaubsminuten werden 0.** Die Reparatur schneidet `days` auf `from`–`to` zu, ein fehlender Tag zählt 0, ebenso Tagesminuten, die keine ganze Zahl von 0 bis 1440 sind (auch `"480"` als Text). Der Hinweis nennt, wie viele Tage das betrifft, nicht welche; nachtragen lassen sie sich in „Urlaub verwalten“.
- **Andere Fachregeln prüft die Reparatur nicht.** Zwei Reservierungs-Slots, die sich überschneiden, oder zwei überlappende Urlaube bleiben stehen, bis jemand sie ändert. Lehnt Google einen Termin aus einem anderen Grund ab, scheitert weiterhin der ganze Kalender-Abgleich: den Termin zu überspringen reicht nicht, der nächste Abgleich hielte den Tag für im Kalender gelöscht.
