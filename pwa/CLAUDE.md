# pwa/ — die Handy-PWA der Handy-Erfassung

Reines JavaScript ohne Build und ohne Abhängigkeiten (#221). Die PWA wird
**nicht** in die Desktop-App gebündelt und von keinem Python-Modul importiert;
sie läuft im Browser des Handys und spricht per HTTP mit der Handy-Instanz des
Desktops (`src/mobile_routes.py`, `src/mobile_service.py`; deren Verträge
stehen in `src/CLAUDE.md`). Diese Datei beschreibt die PWA-Seite und den
Vertrag zwischen beiden.

## Module

ES-Module flach im Ordner:

- `minutes.js` — Zeiten, Minuten, Validierung, ISO-Wochen. Summen nur über
  ganze Minuten. `snapTime`/`TIME_STEP_MINUTES`: die Zeitauswahl rastet auf **5 Minuten** wie die Auswahl am
  Desktop (`theme.palette.TIME_VALUES`): `step` 300 am `<input type="time">`, gerundet wird beim Übernehmen
  (`change`), nicht beim Tippen; bereits gespeicherte Zeiten (z. B. 08:03 vom Desktop) bleiben unverändert, bis das
  Feld geändert wird. Die Pause rastet ebenso (`snapPause`, `step` 5, Desktop: `PAUSE_VALUES`). Dazu `WEEKDAYS`
  (Kurznamen Mo–So) und `slotText` (ein Slot als Text, „08:00–12:00 · 30 min Pause · Projekt“), geteilt von
  `view-model.js` und `checkin.js`.
- `checkin.js` — Check-in & Check-out bei Reservierungen (#582), DOM-frei, mit `// @ts-check`, s. „Check-in & Check-out“:
  Einstellungen und Abstände (`checkinSettings`, `CHECKIN_OFFSETS`), die laufende Schicht (`cleanShift`, `buildShift`,
  `shiftPause`, `shiftStandsFor`), wann ein Slot eincheckbar ist (`checkinRows`), die Modelle von Rückfrage, Check-out,
  Seite und Übersicht sowie die Eingabe des Erinnerungsplans (`checkinPlanInput`).
- `defaults.js` — Vorbelegung der Zeiten aus den Standardzeiten des Desktops
  (#288). `resolveSlotDefaults` ist das Gegenstück zu
  `category_defaults.resolve_slot_defaults`; der **Gleichlauf** hängt an
  `test/fixtures/category-defaults-cases.json`, das JS- und Python-Test lesen.
  Fehlt `defaults` in der Antwort (älterer Desktop), bleibt der Editor leer.
  Überschrieben werden nur Felder, die noch auf dem zuletzt vorbelegten Wert
  stehen, gespeicherte Slots nie.
- `slot-order.js` — Reihenfolge der Slots eines Tages (#520), Gegenstück zu `src/slot_order.py`: `sortedSlots(slots, mode)` kennt `chrono` (Start, Ende, Kategorie, Position), `category` (Kategoriename gefaltet, ohne Kategorie zuletzt) und `custom` (gespeicherte Reihenfolge); den Modus liefert der Desktop als `slot_order` der Sync-Antwort (Meta `slot_order`, Feature-Erkennung nach Regel 2: fehlt das Feld, gilt `chrono`, eingefroren als `compat/sync-response-pre-slot-order.json`). Wochenliste und Tages-Editor zeigen nach dem Modus, `Store.saveDay` speichert so (`custom`: wie eingegeben); Konfliktversionen sind immer chronologisch. Das Handy liest den Modus bisher nur: der Desktop nimmt `slot_order_mode` im Teil `settings` des Abgleichs schon an (`writable_settings` nennt ihn), ein Desktop davor lehnt unbekannte Schlüssel mit 422 ab — die PWA darf ihn deshalb erst senden, wenn die Antwort ihn in `writable_settings` nennt (Feature-Erkennung); Reservierungen bleiben in Zeilenreihenfolge. **Bekannte Grenze:** ein Handy mit noch gecachter PWA vor `slot_order` (#522) speichert einen Tag beim Bearbeiten chronologisch — eine „Eigene Reihenfolge“ dieses Tages geht dann verloren, bis das PWA-Update ankommt (kein Konflikt, kein Datenverlust). Gleichlauf: `test/fixtures/slot-order-cases.json` (Python und JavaScript lesen dieselbe Datei).
- `notes.js` — Regeln der Notiz am Ist-Zeit-Slot (#519), Gegenstück zu `src/slot_notes.py`: `cleanNote` (gespeicherte
  Daten, bereinigt, lehnt nie ab), `checkNote` (Eingabe: `{ok: true, note}` mit getrimmter Notiz oder `{ok: false, message}`, wirft nie), `groupKey` (`toLowerCase`, nicht
  Unicode-Faltung), `noteSuggestions` (Vorschläge fürs Notizfeld) und `MAX_NOTE_LEN` (200 Zeichen als Code Points).
  Gleichlauf: `test/fixtures/note-cases.json` (Python und JavaScript lesen dieselbe Datei, auch den Block `suggestions`).
  Verhalten und Regeln des Handys: Abschnitt „Notiz am Slot“.
- `reservations.js` — Reservierungen (zukünftige Soll-Zeiten) ohne DOM: wann der
  Block erscheint (`reservationBlockVisible`, Gleichlauf mit
  `reservation_block_visible` über `test/fixtures/reservation-visibility-cases.json`),
  Slot-Normalisierung und -Prüfung samt Pause (ganze Zahl ≥ 0, sonst 0; geprüft wie bei Ist-Zeiten),
  Signatur und die Netto-Rechnung für „Noch ausstehend“ (s. „Reservierungen“).
- `sick.js` — Krankheitstage ohne DOM: der Block `sick` der Antwort als Fremddaten (`parseSickBlock`, wie
  `clean_record` am Desktop), Zeiträume (`sickRange`; `Store.markSick` nimmt höchstens `MAX_SICK_BLOCK_DAYS` Tage), der Block um einen Tag
  (`blockOf`) und die lokale Sperre durch Ist-Zeit (`workBlockedDates`, `reservationDatesIn`). Gespeichert wird in der
  Meta (`sick`, `sick_capable`), die Minuten rechnet der Desktop.
- `categories.js` — Kategorien-Verwaltung ohne DOM: Zeilen aus `categories` +
  `category_times` (`categoryRows`), zurück in den Block (`rowsToBlock`),
  Prüfung (`validateCategoryRows`), Kurzfassung der Zeiten (`timesSummary`),
  Sortieren (`moveRow`) und die Signatur zum Vergleichen (`blockSignature`).
  `per_day`-Kategorien laufen als `raw` durch und werden nie verändert (s.
  „Einstellungen und Kategorien“).
- `pairing.js` — Kopplungscode, Koppel-Link, Adressregel. `parsePairLink` erkennt beide Links: den LAN-Link
  (`#pair=…`, delegiert an `parseQrText`, Ergebnis `kind: 'lan'`) und den Relay-Link
  (`#relay=<43 Base64url>:<28 Zeichen Code>`, `kind: 'relay'`; Code schon in Großbuchstaben, kein Leerraum,
  der ganze Text höchstens 512 Zeichen). `parseQrText` bleibt unverändert und liefert für einen Relay-Link `null`.
- `relay-frame.js` — reiner Codec des Relay-Abgleichs: Nachrichtenrahmen, Nutzlast, Regeln (`isCurrentResponse`
  vergleicht die zurückgegebene Nonce `n`, nicht `seq`). Gegenstück
  `src/mobile_relay_codec.py`; der Gleichlauf hängt an `test/fixtures/relay-frames.json`.
- `store.js` — lokaler Zustand: erfasste Tage und Reservierungen (zwei
  Sammlungen), `dirty_version`/`synced_version`, Anwenden der Sync-Antwort,
  Lesefenster. Mit
  `memory-adapter.js` (Tests) und `db.js` (IndexedDB-Adapter, eine Transaktion
  je `batch`). **Adapter-Vertrag:** `getAll(store)` merkt sich die gelesenen Datensätze als Bezugspunkte (roher
  gespeicherter Wert, nicht gelesene Schlüssel gelten als nicht vorhanden); `read(store, key)` liefert
  `{value, baseline}` frisch, ohne die gemerkten Bezugspunkte zu bewegen; `baseline(store, key)` ist synchron;
  `batch(ops, {expect})` vergleicht in **einer** Transaktion die gespeicherten Werte mit den erwarteten Bezugspunkten und
  schreibt bei einer Abweichung nichts, sondern wirft `StaleWriteError`. `createMemoryBackend()` mit mehreren
  `createMemoryAdapter(backend)` stellt in Tests mehrere Tabs nach. Die Meta schreibt nur `updateMeta(fn)` (und
  `applyResponse`): frisch lesen, normalisieren, `fn` auf dem frischen Stand, bedingt schreiben, bei Abweichung bis zu
  `MAX_WRITE_ATTEMPTS` (5) Versuche, vor jedem Neuversuch eine kurze gestreute Pause (`retryPause`, 5 bis 40 ms Obergrenze,
  `setTimeout`), damit ein Stoß in der Warteschlange eines Tabs den anderen nicht aushungert; je Store eine Warteschlange, die Schreibvorgänge eines Tabs laufen in
  Aufrufreihenfolge. `setMeta(patch)` setzt den Patch sofort in den Speicher (synchrone Leser) und hält ihn, bis er
  geschrieben ist; gibt `updateMeta` auf, entspricht der Speicher dem zuletzt gespeicherten Stand.
- `write-guard.js` — die Bezugspunkte des bedingten Schreibens: `sameRaw` (Vergleich roher gespeicherter Werte) und
  `StaleWriteError`, die Adapter (`db.js`, `memory-adapter.js`) und `vault.js` teilen; dazu die Löschkennung `WIPE_KEY`
  und `WipedError` (s. „Trennen“, #590). Mit `// @ts-check`.
- `sync.js` — Client: Koppeln (`pair` im LAN, `pairRelay` über die Box), Ping, Abgleich; schickt jede
  verschlüsselte Anfrage über einen Transport. `sync-errors.js` — `SyncError` und die Einordnung der
  Server-Fehler in `SyncError.kind` (`sync.js` führt die Namen weiter aus). `transport.js` — `LanTransport`
  (HTTP im WLAN) sowie `endpointOf(meta, {onHave})`/`isPaired(meta)`: wohin eine Kopplung spricht und ob es sie gibt.
  `relay-transport.js` — `RelayTransport`, der Weg über die Box (s. „Relay-Abgleich“).
- `lock.js` — App-Sperre über die Geräte-Entsperrung (#490, Stufe 2), DOM-frei und getestet, s. „App-Sperre“: Frist
  (`shouldLock`, `normalizeLockDelay`), WebAuthn (`lockSupport`, `createLockCredential`, `unlockWithCredential`), der Ablauf ohne
  Oberfläche (`createLockController` mit `openDay`/`openAction`, `enableLock`, `disableLock`), Text und Modell des Abschnitts
  (`lockErrorText`, `lockModel`).
- `unpair.js` — Ablauf von „Trennen und lokale Daten löschen“ (#499), DOM-frei und getestet, s. „Trennen“:
  `createUnpairRunner` (Reihenfolge der Schritte, Fehlerregeln, ein geteilter Lauf).
- `wipe-signal.js` — `createWipeSignal`: meldet den anderen Tabs über `BroadcastChannel`, dass alles gelöscht ist (#590).
  Mit `// @ts-check`.
- `vault.js` — Verschlüsselung der lokalen IndexedDB-Inhalte (#490, Stufe 1), DOM-frei und getestet, s. „Lokale
  Verschlüsselung“: `createVaultAdapter` legt sich um den Adapter des Stores, dazu `idbVaultKeyStore`/`memoryVaultKeyStore`,
  `VaultError`, `isSealed`.
- `crypto.js` — Gegenstück zu `src/mobile_crypto.py` (WebCrypto), s.
  „Verschlüsselung“.
- `window-policy.js` — Lesefenster (#250): Stufen, Wunsch, die Entscheidung der Wochenansicht
  am Fensterrand (s. „Lesefenster“).
- `swipe-policy.js` — Wisch nach links/rechts wechselt die Woche (#381): `swipeDirection` entscheidet aus
  Start, Ende und Dauer (nur Finger/Stift, waagerecht mindestens doppelt so stark wie senkrecht, ≥ 60 px
  oder Flick ≥ 30 px in ≤ 150 ms, Start im 24-px-Randstreifen zählt nie — der gehört der System-Zurück-Geste).
  `app.js` (`watchSwipe`) bindet Pointer-Events einmal am `main`, `touch-action: pan-y` lässt das senkrechte
  Scrollen beim Browser; nur auf dem Wochen-Screen ohne offenen Dialog, ein Klick direkt nach dem Wisch wird
  verworfen. Wechsel beim Loslassen, die Woche folgt dem Finger nicht. Auf iOS noch nicht geprüft.
- `shift-policy.js` — ein waagerechter Zug auf den Zeitfeldern eines Slots verschiebt Start und Ende gemeinsam (#500),
  s. „Zeiten verschieben“: `mayStartShift`, `stepsForDistance`, `shiftWindow`, `shiftLabel`, dazu die Schrittweite
  (`SHIFT_STEPS`, `normalizeShiftStep`, `shiftOptions`). `shiftTime` verschiebt eine einzelne Zeit (Check-in, Check-out).
- `browser-policy.js` — Engine hinter dem Browser (`browserKind`: chromium / firefox / ios / safari / unknown;
  jeder Browser auf dem iPhone ist WebKit) und `blocksLan` (sperrt eine https-Seite den Zugriff auf
  `http://<LAN-IP>`?). Nur dazu, die Meldung „Desktop nicht erreichbar“ **nach** einem Fehlschlag um die
  wahrscheinliche Ursache und den Test `http://<Adresse>/v1/ping` zu ergänzen (#275, `messages.describeError(error,
  { browser, address })`); ein `fetch`-Fehler verrät den Grund nicht, vorab gewarnt wird nie.
- `sw-repair.js` — „Reparieren“ auf der Seite „Über die App“ (#390): den Service Worker neu einrichten, wenn Chrome ihn
  nicht starten kann („ServiceWorker cannot be started“). `repairServiceWorker` prüft **zuerst** (online, `sw.js`
  abrufbar — sonst wird nichts verändert, denn ein abgemeldeter Worker ohne Cache heißt: offline startet die
  Web-App nicht mehr), meldet dann alle Registrierungen ab, löscht nur die eigenen Caches (`zeiterfassung-pwa-*`)
  und registriert neu; danach lädt die Seite neu. Ein Warten auf den neuen Worker vor dem Neuladen brächte nichts: bei
  einer kontrollierten Seite liefert Chromium nach dem Abmelden dieselbe Registrierung mit dem alten, aktiven Worker
  zurück, installiert wird erst nach dem Neuladen (in Chromium 153/156 gemessen). Einträge und Kopplung liegen in
  IndexedDB und bleiben unberührt. Das **Push-Abo** hängt an der Registrierung und geht mit; die App legt es danach
  still neu an (s. „Benachrichtigungen“, verlorenes Abo). Fehlerarten `offline`/`unreachable`/`unsupported`/`failed`, Texte in
  `describeRepair`.
- `diagnose.js` — Ursache statt nur „fehlgeschlagen“ (#383): `errorDetail` (Name + Meldung, eine Zeile,
  höchstens 240 Zeichen, Chromes Standardtext vor dem Grund eines fehlgeschlagenen `registration.update()` verdichtet), `withDetail` (Meldungstext mit der Ursache dahinter) und `logFailure`
  (`console.warn`, am Handy über `chrome://inspect` lesbar). Nur für Fehler der Browser-Schnittstellen
  (Service Worker, Push-Abo, Kamera, Speicher); `SyncError`/`RelayError` haben eigene kuratierte Texte und
  gehen hier nicht hinein — einzige Ausnahme: `relay-transport.js` loggt damit eine übergangene Relay-Antwort
  (`RelayFrameError`, nur der feste Text, nie Geheimnis oder Inhalt). Wer einen neuen Catch-all in `app.js` baut,
  loggt oder zeigt die Ursache.
- `log-scrub.js`, `debug-log.js`, `log-store.js`, `debug-info.js` — das Debug-Protokoll (#477), DOM-frei und
  getestet, s. „Debug-Protokoll“: `scrubText` (Adressen, Schlüssel, Daten, Uhrzeiten, Pfade → Platzhalter, höchstens
  240 Zeichen), `createDebugLog` (Ereignisse `error`/`sync`, Haltezeit, Export), `idbLogStore` (Datenbank
  `zeiterfassung-log`) und `describeEnvironment` (technischer Zustand aus Parametern, nie aus `navigator`).
- `view-model.js`, `messages.js`, `sync-policy.js`, `update-policy.js` —
  Anzeige- und Entscheidungslogik, DOM-frei und getestet.
- `reminders-plan.js`, `push-blob.js`, `push-message.js`, `relay-client.js`, `push-policy.js`, `push-sync.js`,
  `push-scheduler.js` — Benachrichtigungen (#331), DOM-frei und getestet, s. „Benachrichtigungen“.
- `qr-decode.js` — QR-Decoder in reinem JavaScript (#326), DOM-frei: Graubild rein, Text oder
  `null` raus (s. „QR-Decoder“). `scanner.js` nutzt ihn, wo der `BarcodeDetector` fehlt.
- `dom.js`, `views.js`, `scanner.js`, `app.js` — die DOM-Schicht. Sie baut
  Elemente **nur** über `createElement` und Textknoten (ein Test verbietet
  `innerHTML` & Co.; Namen, Kategorien und Fehlertexte sind Fremddaten).
- `dialog-history.js` — hängt jeden Dialog an den Browser-Verlauf, die Zurück-Geste schließt den obersten
  (s. „Zurück-Geste und Vollbild-Einstellungen“). `settled()` (in `views.js` als `historySettled()`) wartet, bis die eigenen
  `history.back()` gelaufen sind, höchstens 1 s; `reloadForUpdate` braucht es vor dem Neuladen.
- `settings-overview.js` — Modell der Einstellungs-Übersicht, DOM-frei: `SETTINGS_ROWS` (die sieben Seiten in zwei Gruppen),
  `PAGE_TITLES`, `settingsCard`, `settingsOverview` (Zeilen mit Statustext und Markierung `warn`/`info`) und die Adressen
  der Seite „Über die App“ (`PROJECT_URL`, `ISSUES_URL`, `CONTRIBUTING_URL`; dieselben wie „Über Zeiterfassung“ am Desktop,
  `tab_rules.py`, ein Test hält beide zusammen). `symbols.js` — die
  Symbole der Zeilen (SVG über `createElementNS`).
- `datenschutz.html`, `privacy-view.js`, `privacy-doc.js` — die Datenschutzseite der Web-App: `privacy-doc.js`
  zerlegt `docs/datenschutz.md` (Gegenstück zu `src/privacy_doc.py`), `privacy-view.js` baut die Seite
  (s. „Datenschutzseite“).
- `index.html`, `app.css`, `manifest.webmanifest`, `icons/` (erzeugt von
  `scripts/app_icons.py` aus `assets/app-icon.svg`).
- `sw.js` — Service Worker (ES-Modul) mit dem getesteten Kern `sw-core.js`:
  Cache-Name, Vorab-Cache-Liste `PRECACHE`, `shouldHandle` (nur eigene, vorab
  gecachte GET-Anfragen). **API-Antworten und Anfragen an den Desktop gehen nie
  durch den Service Worker.** Seit #331 trägt `sw.js` auch die Handler für `push`
  (zeigt **immer** eine Benachrichtigung) und `notificationclick` (öffnet die App mit der
  Aktion der Benachrichtigung), s. „Benachrichtigungen“. `sw.js` selbst ist nicht in `PRECACHE`.

`PRECACHE` und die Dateien unter `pwa/` müssen übereinstimmen: der Test
`test/shell.test.js` verlangt, dass jede Laufzeitdatei gelistet ist. Nicht
dazu zählen `test/`, `package.json`, `package-lock.json`, `tsconfig.json`, `sw.js`,
`memory-adapter.js` und Markdown-Dateien wie diese.

## Tests

**Linter (#501):** `biome lint` im Repo-Root (Konfiguration im Repo-Root, CI-Job `lint-js`). Nur Lint, keine Formatierung. Ein Versprechen, auf das bewusst nicht gewartet wird, bekommt `void` davor (`void this.runSync();`), sonst meldet `noFloatingPromises` es als vergessenes `await`.

```
cd pwa && node --test
```

Der CI-Job `pwa` (`.github/workflows/test.yml`) läuft mit Node 22.

**Typprüfung (#513):** `npm run typecheck` (`tsc --noEmit` über JSDoc, CI-Job `typecheck-js`, Required Check). Geprüft
wird nur, was `// @ts-check` am Dateianfang trägt: heute `store.js`, `sync.js`, `view-model.js`, `slot-order.js`, `sick.js`, `write-guard.js`, `wipe-signal.js` und `checkin.js`. Die
Liste wächst pro PR; TypeScript ist die einzige devDependency, zur Laufzeit bleibt die PWA ohne Abhängigkeiten.

## Vertrag gegen Drift

Die JSON-Beispiele in `test/fixtures/` lesen die JS-Tests **und**
`tests/test_mobile_contract.py`: Validierung/Minuten, Code- und Adressregel,
Request/Response von `/v1/pair` und `/v1/sync`, die Liste aller Fehlercodes
(der Python-Test scannt die Server-Quellen nach `(Status, Code)`-Paaren und
verlangt sie in `errors.json`). Den Relay-Abgleich (#358) hält
`test/fixtures/relay-frames.json` zusammen: Nachrichtenrahmen, Anfrage
`{v, path, token, envelope}` und Antwort `{v, status, seq, n, body}`, Koppel-Links;
Zeilen mit `"canonical": true` sind byte-genaue Kodierer-Vektoren. Drei
Implementierungen lesen sie: `relay-frame.js` (`test/relay-frame.test.js`),
`src/mobile_relay_codec.py` (`tests/test_mobile_relay_codec.py`) und der Relay
(`relay/test/frames-contract.test.js`).

Regeln, die nur in der PWA gelten:

- Ein Koppel-Link wird nur mit privater IPv4-Adresse akzeptiert (das Fragment
  kommt aus einem QR-Code).
- `401 unauthorized` heißt ebenfalls „neu koppeln“.
- Ein `422` blockiert nur den betroffenen Tag. Mehr als 400 nicht übertragene Tage gehen in
  Päckchen zu höchstens 400 (`MAX_DAYS_PER_REQUEST`, neueste zuerst) innerhalb **eines**
  Abgleichs hinaus; scheitert ein späteres Päckchen, bleiben die vorherigen angewendet und der
  Rest „nicht übertragen“ bis zum nächsten Lauf. **Zu groß** (#538: `request_too_large` über den Relay,
  `413 payload_too_large` im LAN, `413 response_too_large` vom Desktop über den Relay) geht die halbe Zahl der
  anstehenden Tage erneut hinaus, der Rest des Laufs in dieser Größe; erst ein einzelner Tag, der nicht passt,
  endet im Fehler. Das `413` im LAN kommt, bevor der Desktop den Body liest; Chrome liest eine solche frühe
  Antwort (im echten Chromium mit einer frühen `401` bei 0,9 bis 4 MB geprüft, 2026-12-05). Nach
  `response_too_large` hat der Desktop die Tage schon übernommen, `last_pull_at` und Token aber behalten: das
  erneute Senden ist dort idempotent. Ein Desktop bis 1.30.1 schickt den Ersatzrahmen im Klartext und hat
  `last_pull_at` schon vorgerückt; wie nach einer verlorenen Antwort kann dann eine inzwischen am Desktop
  geänderte Reservierung desselben Tages dem älteren Stand des Handys unterliegen.
- Fehlende Tage werden nur im **inneren** Lesefenster lokal gelöscht (Randtage
  gehören dem Desktop).
- **Ein gelöschter Tag sieht aus wie ein leerer Tag** (#353). Am Desktop gelöscht oder am Handy
  geleert ist ein Tombstone (`deleted: true`), der im Lesefenster bis zur Kompaktierung am Desktop
  stehen bleibt; `weekModel` macht daraus `state: 'empty'`, ohne Text und Durchstreichung. Der
  Datensatz bleibt für den Sync unverändert.

## Kompatibilität zu älteren und neueren Desktops

Die PWA kommt per Pages sofort bei jedem an, der Desktop hängt hinterher
(macOS hat kein Selbst-Update, Nutzer lassen Updates liegen). Der häufige Fall
ist also **neue PWA, alter Desktop**; der umgekehrte (gecachte alte PWA, neuer
Desktop) ist seltener, kommt aber vor. Sieben Regeln:

1. **Zwei Arten von Änderungen.** *Additiv* (ein neues Feld in Antwort oder
   Anfrage) ändert `PROTOCOL` nicht: beide Seiten ignorieren Unbekanntes und
   tolerieren Fehlendes. *Brechend* (Feld entfällt, Bedeutung ändert sich,
   Verschlüsselung) hebt `PROTOCOL`. Aktuell steht es auf `PROTOCOL` 2 —
   `pwa/pairing.js`, `pwa/crypto.js`, `src/mobile_sync.py` und `src/mobile_crypto.py` müssen
   übereinstimmen.
2. **Feature-Erkennung statt Versionsvergleich.** Die PWA fragt „ist `defaults`
   da?“, nicht „ist der Desktop ≥ 1.25?“. `desktop.version` ist nur Anzeige.
   Ein Feature, das ein neues Feld braucht, fällt ohne das Feld still auf das
   alte Verhalten zurück (so macht es `parseDefaults`: `null` statt Fehler).
3. **Brechende Änderungen nur als Expand/Contract:** erst ein Desktop-Release,
   das alt **und** neu spricht, dann die PWA mit dem Neuen, später das Alte
   entfernen. Umgekehrt ginge es nicht, weil sich der Desktop-Bestand nicht
   zwingen lässt.
4. **Eingefrorene Vorgänger.** (Das Live-Beispiel `sync-request.json` zeigt den aktuellen Vertrag inkl. `pause` an Reservierungen; was die PWA ohne die Fähigkeit `reservation_pause` schickt, steht in `compat/sync-request-pre-pause.json`.) `test/fixtures/compat/` enthält Kopien der
   Vertragsbeispiele zu dem Zeitpunkt, an dem die Form galt. Sie werden **nie**
   mitgezogen, wenn sich das Live-Beispiel ändert: die PWA muss die alte Antwort
   weiter verstehen (`test/compat.test.js`), der Desktop die alte Anfrage
   (`tests/test_mobile_contract.py`). Wer den Vertrag erweitert, friert die
   Form **vor** der Änderung ein. Der erste eingefrorene Stand ist das
   Protokoll 2 vor #288 (ohne `defaults`/`desktop`); Protokoll 1 war nie in
   einem echten Release. Dazu kommt der Stand vor dem Lesefenster
   (`compat/*-pre-250.json`, ohne `window_days`/`window_max_days`) und der Stand vor den
   Reservierungen (`compat/*-pre-reservations.json`, ohne `reservations`) der Stand vor den
   Einstellungen (`compat/*-pre-settings.json`, ohne `settings`) und der Stand vor der Slot-Reihenfolge (`compat/sync-response-pre-slot-order.json`, ohne `slot_order`) und der Stand vor dem Fenster nach
   vorn (`compat/sync-response-pre-ahead.json`, ohne `window_ahead_days`) und der Stand vor der Pause an
   Reservierungen (`compat/*-pre-pause.json`, ohne `reservation_pause` und ohne `pause` an Reservierungs-Slots;
   die PWA muss die Antwort verstehen, `test/compat.test.js`; dass ohne Flag keine `pause` auf den Draht geht, prüfen
   `test/sync.test.js` und `test/store.test.js`, den ganzen Zyklus mit der echten Handy-Instanz
   `tests/test_mobile_reservation_pause_e2e.py` über `tests/mobile_session_probe.mjs`).
   Die Fähigkeit `reservation_pause` ist Feature-Erkennung nach Regel 2: nicht „Desktop ≥ 1.27“, sondern
   „steht das Feld in der Antwort“. Dazu der Stand vor den Slot-Notizen (Xveyn#519): `compat/sync-response-pre-notes.json`
   (ohne `slot_notes` und ohne `notiz` an Slots; die PWA muss die Antwort verstehen) und
   `compat/sync-request-pre-notes.json` (die Anfrage ohne `notiz`, die der Desktop weiter annehmen muss); das
   Live-Beispiel `sync-request.json` trägt `notiz` an einem Tag. Dazu der Stand vor den Krankheitstagen
   (`compat/sync-request-pre-sick.json`, `compat/sync-response-pre-sick.json`, ohne `sick` und `sick_days`); das
   Live-Beispiel trägt `sick`, die PWA sendet es nur, wenn die Antwort die Fähigkeit `sick_days` trug (ohne sie bleibt
   die Meta-Fähigkeit aus, `test/compat.test.js`).
5. **Neue PWA, alter Desktop.** Ein Desktop vor #311 ignoriert `settings` in der
   Anfrage und kennt `writable_settings` nicht. Die PWA bietet das Bearbeiten
   der Kategorien deshalb nur an, wenn die Antwort `writable_settings` mit
   `categories` und `category_times` nennt; sonst sind die Kategorien lesbar,
   aber nicht bearbeitbar (Hinweis „Desktop aktualisieren“). Das Feld statt
   „Antwort ohne `category_times`“, weil `defaults.category_times` schon seit
   #288 existiert und ein Desktop davor/danach nichts über das Schreiben sagte.
   Die IndexedDB-`VERSION` bleibt 2: der Block liegt in der Meta, kein neuer
   Object Store.
6. **Die Meldung nennt die ältere Seite.** Antwortet der Desktop auf einen
   falschen Umschlag mit `invalid_protocol`, steht im Klartext-Fehler
   `supported_protocol`; daraus macht `messages.js` „Desktop-App ist älter“
   (Desktop aktualisieren) bzw. „Desktop-App ist neuer“ (Seite neu laden). Die
   Zahl kommt im Klartext und ist nur ein Hinweis, kein Beleg. Fehlt sie
   (Desktop vor dieser Änderung), bleibt der allgemeine Text.
7. **Ein älterer Desktop wird angezeigt.** Schickt er weder `desktop` noch
   `defaults`, sagt die Seite „Verbindung“ der Einstellungen das (`desktopHint`).

## Reservierungen

Reservierungen sind zukünftige Soll-Zeiten, eine **eigene Sammlung** neben den
Ist-Zeiten (Object Store `reservations`, IndexedDB `VERSION` 2; Schlüssel =
Datum, gleiche Felder `dirty_version`/`synced_version`/`error`). Der Desktop
bietet sie nur an, wenn „Reservierungen verwenden“ an ist.

- **Feature-Erkennung.** Trägt die Antwort ein Feld `reservations`, ist die
  Funktion an (Meta `reservations_enabled`); fehlt es (Reservierungen am
  Desktop aus, oder ein Desktop vor #309), bleibt alles verborgen — **lokale
  Reservierungen werden dabei nie gelöscht**, nicht übertragene gehen beim
  Wiedereinschalten hinaus. `parseReservations` liefert dafür `null`.
- **Form auf dem Draht** wie in der Anfrage des Desktops:
  `{ISO: {slots: [{start, end, kategorie, pause}], modified_at, deleted}}`, ohne
  `device_id`; `pause` sind Minuten (#455). Gesendet wird im ersten Päckchen eines
  Abgleichs und nur, wenn welche nicht übertragen sind.
- **Pause nur mit Fähigkeit** (#455). Die Antwort trägt `reservation_pause: true`, wenn der Desktop
  `pause` an Reservierungs-Slots versteht (Meta `reservation_pause`, nur von einer Antwort mit `reservations` neu gesetzt;
  `PROTOCOL` bleibt 2). Ein älterer Desktop lehnt `pause` nicht ab, **verwirft sie aber still**
  (er liest nur `start`/`end`/`kategorie`), und der pausenlose Echo-Stand ersetzt danach den Slot der PWA;
  deshalb lässt `Store.snapshotReservations` `pause` ohne das Flag weg und bietet das Eingabefeld nicht an.
  Das Flag ist erst nach der ersten Antwort bekannt: auf einer **frischen Installation** geht die erste Anfrage
  noch ohne Pause hinaus (`pairingMeta` setzt das Flag bei einer erneuten Kopplung nicht zurück, dort gilt der alte Stand).
  **Nur eine Antwort mit `reservations` ändert das Flag** (ohne `reservation_pause: true` darin: aus); fehlt der
  Block, weil Reservierungen am Desktop vorübergehend aus sind, bleibt das Flag stehen — sonst ginge eine
  nicht übertragene Pause beim Wiedereinschalten ohne Pause hinaus und käme als 0 zurück. Ehrlich zum
  Downgrade (Reservierungen an, Flag fehlt): ein noch nicht gesendeter Tag behält seine Pause lokal (nicht gesendet,
  weiter netto gerechnet), aber das nächste Echo eines pausenlosen Desktops ersetzt saubere Reservierungen durch
  Pause 0. Fehlt `pause` an einem Slot der Antwort, ist es 0.
- **Netto-Rechnung.** „Noch ausstehend“ zählt je offenem Slot Spanne minus Pause
  (`pendingReservationMinutes`, nie negativ: eine Pause ab der Spanne aus Fremddaten zählt 0); die
  Tageszeile zeigt `08:00–15:30 · 30 min Pause`. Der **Google-Kalendertermin** bleibt brutto (volle
  Spanne), darauf weist unter dem Reservierungsblock ein Hinweis hin
  (`RESERVATION_CALENDAR_NOTE`, nur mit Flag; bewusst bedingt formuliert „Falls dein Desktop mit dem Google-Kalender abgleicht …“, weil die PWA nicht weiß, ob der Abgleich an ist — anders als die Desktop-Konstante).
- **Eingabefeld.** Das Feld „Pause (Min)“ erscheint im Reiter „Reservierung“ nur mit dem Flag
  (`pauseEnabled`); eine neue Zeile bekommt nur dann die Standardpause, ohne Flag steht sie auf 0 und
  geht nie in einen Slot (`reservationRows`/`reservationRowsToSlots`).
- **Anwenden** (`Store._applyReservations`, in derselben Transaktion wie der
  Rest der Antwort): ein gesendeter, unveränderter Tag wird vom Desktop-Stand
  ersetzt, ein inzwischen geänderter bleibt lokal. Ein sauberer Tag, den die
  Antwort nicht kennt, wird entfernt — das gilt bis heute + 365; dahinter
  gehört er dem Desktop nicht. Ein gesendeter, unveränderter Tag ohne Antwort
  ist erledigt (Tombstone eingelöst, oder vergangen und vom Desktop still
  verworfen).
- **Nur heute und Zukunft.** Marker in der Wochenansicht („geplant …“) und der
  Reiter im Tages-Editor erscheinen nur dann; vergangene Tage zeigen nichts,
  auch keine vorhandene Reservierung. Der Editor öffnet an Tagen **nach heute**
  bei der Reservierung (die Ist-Zeilen sind mit Standardzeiten vorbelegt, ein
  Speichern dort legte sonst still eine Ist-Zeit an), heute bei der Arbeitszeit; an einem Krankheitstag immer bei der
  Arbeitszeit, dort steht „Krankheit entfernen“ (`editorStartTab`).
  Reservierungen zählen nicht in die Wochensumme; stattdessen zeigt der Wochenfuß unter
  „Woche gesamt“ eine Zeile **„Noch ausstehend“** (#329, `pendingLabel` in `view-model.js`): die
  reservierte Zeit, die noch nicht erledigt ist — an künftigen Tagen die ganze Reservierung,
  heute nur die offenen Slots (`openReservationSlots`, `pendingReservationMinutes`): ein Ist-Slot derselben
  Kategorie erledigt je einen Reservierungs-Slot, **gleich zu welcher Zeit** (die Kategorie, im Editor als
  `Kategorie*` bei Abweichung, ist die Verknüpfung; ohne Kategorie keine). Erledigte Slots verschwinden aus
  „geplant …“; gelöscht wird nichts, die Reservierung bleibt im Speicher und am Desktop unverändert. Der
  frühere Slot einer Kategorie wird zuerst erledigt. An künftigen Tagen zählt Ist-Zeit nie.
- **Nur, was der Desktop annimmt.** Der Desktop lehnt hinter heute + 365 die **ganze**
  Anfrage ab (auch die Ist-Zeiten). Die PWA lässt deshalb nur bis heute + 364 zu
  (`reservationEditable`, ein Tag Reserve für eine vorgehende Handy-Uhr); `saveReservation` wirft
  sonst. Ein abgelehnter Tag, der inzwischen vergangen ist, wird aufgeräumt; ist die Funktion
  verborgen, zählen Reservierungen weder als „nicht übertragen“ noch als „abgelehnt“.
- **Vorschlag für die Ist-Zeit** (#376, wie `entry_dialog` am Desktop): hat ein Tag eine Reservierung, aber noch
  keine Ist-Zeit, ist die Zeile im Reiter „Arbeitszeit“ daraus vorbelegt — Start/Ende vom ersten Slot, Pause aus dem
  Standard — oder die geplante Pause, wenn der erste Slot eine > 0 trägt (#455) —, die Kategorie nur bei
  **genau einem** Slot (`suggest_ist_category`). `editorRows(…, reservation)` in
  `view-model.js`; gespeicherte Ist-Zeiten gewinnen immer.
- **Override-Sternchen** (#376): das Kategorie-Label trägt ein `*` (`Projekt*`), wenn Start/Ende (bei Ist-Zeit auch
  die Pause) von den Standardzeiten der Kategorie abweichen (`categoryDisplay`, Gegenstück zu
  `slot_category_display`). Reine Anzeige, `row.kategorie` und das Gespeicherte bleiben der Klarname; ohne
  `defaults` (älterer Desktop) nie ein Sternchen. Die Pause einer **Reservierung** setzt nie ein `*`
  (`withPause` ist dort falsch). `views.js` zieht das Label bei jeder Zeiteingabe nach.
- **„Speichern“ sichert beide Reiter** (#693): den offenen immer (auch unverändert, so übernimmt man die Vorbelegung), den anderen,
  wenn er geändert ist (`saveEditorTabs` in `view-model.js`). Geprüft wird alles, bevor etwas geschrieben wird; bei einem Fehler
  springt der Editor zu dem Reiter. Scheitert das Schreiben des zweiten, bleibt der Editor dort offen, der erste ist gesichert.
  Die Rückfrage vor dem Löschen nennt ungespeicherte Änderungen im anderen Reiter (`otherTabWarning`).
- **Löschen** wie bei den Ist-Zeiten: „Tag leeren“ (am Reiter „Reservierung“
  mit eigener Bestätigung) schreibt einen Tombstone, auch wenn der Desktop den Tag nie bestätigt hat
  (`synced_version` 0, #551). Er kann ihn trotzdem kennen: die Anfrage mit dem Tag ist gerade unterwegs, oder eine
  frühere Fassung wurde angenommen. Lokal verworfen, brächte die Antwort ihn zurück, und ein neu angelegter Tag
  begänne wieder bei der gesendeten Version und würde durch den Stand des Desktops ersetzt. Einen Tombstone für einen
  unbekannten Tag verwirft der Desktop (`merge_phone`), die Antwort nennt den Tag nicht, die PWA räumt ihn auf; bis
  dahin zählt er als „nicht übertragen“. Das gilt auch für einen abgelehnten Tag (#610).
  **Eine abgelehnte Löschung gilt als erledigt** (`markReservationError`): gelöschte Tage zeigt die PWA nicht, der
  Tombstone hinge unsichtbar als „abgelehnt“ fest. Der nächste Abgleich bringt den Stand des Desktops zurück, man kann
  erneut löschen (Grenze: `docs/known-limitations.md`). Bis dahin bleibt der Tombstone eines bestätigten Tags sauber
  liegen: legt man den Tag neu an, überbietet die Reservierung so weiter den Stempel des Desktops und wird angenommen
  oder sichtbar abgelehnt, statt still zu verlieren. Ein nie bestätigter entfällt ganz.
  Ein Tag aus einer Antwort trägt Version ≥ 1 (`_applyReservations`, auch ein gespeicherter Desktop-Tag mit 0): eine
  ältere PWA (offener Tab, Rollback von Pages) verwirft jeden Tag mit 0 nur lokal, er käme zurück, und die Regel für den
  Stempel (nächster Punkt) liest daran ab, wessen Stempel es ist.
- **Stempel** (`_reservationStamp`, #565). Eine Änderung an einer Reservierung, die der Desktop bestätigt hat, trägt immer
  mindestens den bisherigen Stempel + 1 s, auch wenn der in der Zukunft liegt (eine Uhr ging vor): der Desktop nimmt sie
  an oder lehnt sie sichtbar ab. Begrenzt verlöre sie gegen seinen Stand still, einen Konflikt gibt es bei Reservierungen
  nicht. Nie bestätigt (`synced_version` 0) stammt der Stempel von diesem Handy: läge er mehr als 14 Minuten voraus, gilt
  die aktuelle Zeit. Das gilt auch, wenn eine abgelehnte Reservierung unverändert erneut gespeichert wird. Wurde eine
  gesendete Reservierung nach dem Senden geändert (hier oder in einem zweiten Tab), hebt `_applyReservations` ihren
  Stempel über den, den der Desktop jetzt hält (`_outbid`, #642): den aus der Antwort, sonst den gesendeten, jeweils
  + 1 s. Bei gleichem Stempel entschiede am Desktop der Inhalt, und die Änderung verlöre still. Eine in dieser Anfrage
  nicht gesendete Reservierung behält ihren Stempel. Nennt die Antwort einen so behaltenen Tag, rückt eine nie bestätigte
  Reservierung auf Version 1 (der Desktop kennt den Tag): sonst begrenzte `_reservationStamp` die nächste Änderung wieder
  auf die Uhr des Handys, und sie verlöre gegen den eben überbotenen Stempel.
- **Ablehnung je Tag.** Der Desktop nennt den Tag vorn in der Meldung
  (`Reservierung <Datum>: …`); `SyncError.dayKind` unterscheidet das von einem
  Ist-Tag, und nur dieser Tag wird als abgelehnt markiert.
- **Zwei Uhren.** Der Desktop hebt den Stempel eines Handy-Tags auf
  `last_pull_at + 1 s` und stempelt einen übernommenen Tag mindestens mit dem
  Empfangszeitpunkt (`ReservationStore.merge_phone`); die Antwort kann daher
  einen neueren `modified_at` tragen als gesendet.

## Krankheitstage: Abgleich

- **Fähigkeit `sick_days`.** Nur wenn die Antwort sie nennt, sendet die PWA den Bereich `sick`, zeigt Krankheit an und
  bietet sie an; ohne sie löscht sie auch nie einen lokalen Datensatz (ein älterer Desktop kennt den Bereich nicht
  und ließe ihn fallen).
- **Speicher in der Meta** (`sick`, `sick_capable`): kein IndexedDB-Upgrade. Die Meta wird feldweise und
  bedingt geschrieben (`updateMeta`, s. „Mehrere Tabs (#277)“): Krankheit melden und entfernen rechnen ihren Patch auf
  dem frischen Stand, ein veralteter zweiter Tab schreibt `sick` nicht mehr zurück.
- **Kein `minutes` auf dem Draht.** Die PWA sendet nur Tage. Die Minuten rechnet der Desktop: bei einem schon bekannten
  Tag behält er seine, sonst nimmt er die Reservierung (in dem Stand, den sie vor derselben Anfrage hatte), die Regel
  für Wochenende und Feiertag oder die synchronisierte Grundlage (`sick_hours_basis`).
- **Reservierungen gehen im selben ersten Paket hinaus.** Das Häkchen bietet nur Tage an, die vorher kein Krankheitstag
  waren; die Tombstones der gelöschten Reservierungen reisen in der Regel mit der Krankheit in einer Anfrage. Zugesagt ist
  die Reihenfolge: `markSick` speichert die Krankheit vor dem ersten Löschen, die Löschung einer Reservierung erreicht den
  Desktop also nie vor der Krankheit. Läuft ein Abgleich genau dazwischen, kommt die Krankheit allein an und die Löschung
  mit dem nächsten Abgleich; der Desktop rechnet die Minuten dann schon mit der noch lebenden Reservierung.
- **Die Antwort gilt für gesendete Tage.** Der Desktop darf seinen unveränderten Datensatz behalten, der Stempel in der
  Antwort kann deshalb älter sein als der gesendete.
- **Fehler** mit Präfix „Krankheit YYYY-MM-DD:“ ordnet die PWA dem Tag mit `dayKind 'sick'` zu.
- **Entfernen schreibt immer einen Tombstone** (#566), wie bei den Reservierungen (dort Punkt „Löschen“), auch für einen nie
  bestätigten Tag: `synced_version` 0 beweist nicht, dass der Desktop ihn nicht kennt (Antwort verloren, Anfrage
  unterwegs). Einen unbekannten Tag verwirft der Desktop ab 1.31.1 (`phone_records`; ein Desktop bis 1.31.0 speichert den
  Tombstone, er reist mit dem Drive-Sync), ein abgelehntes Entfernen die PWA (`markSickError`).
- **Version ab 1.** Vom Desktop stammende Reservierungen und Krankheitstage tragen `synced_version` ≥ 1: eine ältere PWA
  verwirft einen Datensatz mit 0 beim Löschen nur lokal.
- **Bekannte Grenze.** Trägt ein Krankheitstag am Desktop einen Stempel in der Zukunft, verliert eine Änderung am Handy
  still, bis die Zeit ihn eingeholt hat (`docs/known-limitations.md`).
- **Außerhalb des Lesefensters gesperrt** wie die Arbeitszeit (#273), siehe „Krank melden“ unten.
- **Kein Krankheitsdatum im Debug-Protokoll** (s. „Datenschutz“ unten).
- **Ende-zu-Ende geprüft** in `tests/test_mobile_sick_e2e.py` über `tests/mobile_sick_probe.mjs`: die echte PWA-Logik gegen
  `mobile_sync.perform_sync` (Melden mit Reservierung und Häkchen, zweiter Abgleich ohne Änderung, Entfernen des Blocks,
  Desktop ohne Fähigkeit). `MAX_SICK_PER_REQUEST` (`store.js`) hält `tests/test_mobile_sick.py` gleich `MAX_SICK_DAYS`.

## Krankheitstage: Oberfläche

Logik und Abgleich: `sick.js` und `store.js` (Meta `sick`, `sick_capable`). Die Anzeige- und Entscheidungslogik
liegt DOM-frei in `view-model.js`, `views.js` und `app.js` verdrahten nur. Ohne Fähigkeit `sick_days` zeigt die PWA
nichts davon (Woche, Sperre, Knopf), sendet nichts und löscht nichts (`markSick` und `clearSick` werfen).

- **Woche.** `weekModel(…, sickDays, sickEnabled)` gibt je Tag `sick: {minutes, label, dirty, error} | null`; nur
  lebende Tage. Zeile in `--sick` (`#4c1d3d`, wie `SICK_BG` am Desktop) mit Streifen links, darin „krank“ in
  `--sick-text` (`sickLabel`: mit Stunden erst, wenn der Desktop sie gerechnet hat und der Tag welche trägt). Krankheit
  gewinnt die Farbe der Zeile und zählt nicht in „Woche gesamt“, das wie „Gesamt“ im Bericht reine Ist-Zeit bleibt;
  darunter steht eine eigene Zeile **„Krankheit“** (`sickMinutes`/`sickLabel`, nur mit Stunden > 0 und nur mit Minuten,
  die der Desktop schon gerechnet hat). Ein Krankheitstag trägt keine Einladung „Eintragen“, und seine Reservierung
  bleibt zu sehen, zählt aber nicht in „Noch ausstehend“.
  `test/contrast.test.js` misst die Fläche.
- **Sperre.** `editLock` sperrt die Arbeitszeit an einem Krankheitstag vor allen anderen Regeln (auch mit gehaltenem Tag
  und außerhalb des Fensters): „An diesem Tag bist du krank gemeldet.“ mit dem Knopf „Krankheit entfernen“. Der fragt
  nach (`sickRemovalText`) und ruft `clearSick` für den ganzen Block (`blockOf`), soweit das Handy ihn kennt
  (`docs/known-limitations.md`). „Speichern“ der Arbeitszeit prüft die Sperre mit dem Stand von jetzt, nicht mit dem vom
  Öffnen: ein Abgleich bei offenem Editor kann den Tag krank gemacht haben. Auch die Reservierung ist an einem
  Krankheitstag gesperrt (`reservationLock`, gleicher Hinweis und Ausweg; Zeilen sichtbar, nicht bedienbar, Speichern
  prüft erneut): der Desktop lässt dort keine zu, sie löste Erinnerungen und ein „verpasst“ aus. Bestehende löscht das
  Häkchen beim Krankmelden.
- **Krank melden.** Der Knopf steht unter beiden Reitern des Tages-Editors, nur wenn `canReportSick` es erlaubt: mit
  Fähigkeit, nicht an einem Krankheitstag und nur im Fenster. Außerhalb ist Krankheit gesperrt wie die Arbeitszeit
  (#273), auch wenn das Handy den Ist-Tag hält. Der Dialog (`sickDialogModel`) fragt nur das Bis-Datum ab, höchstens
  bis zum Fensterende und höchstens 366 Tage. Ein Tag mit Ist-Zeit sperrt das Melden (`workBlockedDates`), die Meldung
  nennt die Tage.
- **Reservierungen löschen.** Das Häkchen erscheint (Vorgabe an) nur mit `reservations_enabled` und nur, wenn im
  Zeitraum an heute oder später Tage Reservierungen tragen, die vorher kein Krankheitstag waren (wie
  `sick_plan.reservation_dates_to_offer`). War ein Tag im Zeitraum schon krank, heißt es „Reservierungen an den neu krank
  gemeldeten Tagen löschen“, sonst „Reservierungen in diesem Zeitraum löschen“. Gemeldet wird erst die Krankheit
  (`markSick`), dann `clearReservation` je Tag; beides geht im nächsten Abgleich hinaus. Welche Tage gelöscht werden,
  steht vor `markSick` fest (danach sind sie krank und würden nicht mehr angeboten). Scheitert erst das Löschen, steht
  die Krankheit schon: der Dialog zeigt die Meldung und kann nur noch schließen (`sickSaveResult`, `final`).
- **Datenschutz.** Kein Datum und keine Minuten eines Krankheitstags gehen ins Debug-Protokoll; die Wege in `app.js`
  rufen weder `logFailure` noch das Protokoll (`test/layout.test.js` hält das am Quelltext fest).

## Wochenansicht: Hinweise und leere Tage (#461)

- **Der Speicher-Hinweis ist schließbar** (`dismissible`, ✕-Knopf) und bleibt danach 7 Tage weg
  (`STORAGE_HINT_QUIET_MS`, Meta `storage_hint_dismissed_at`, gerätelokal). Eine Uhr, die hinter den Zeitpunkt des
  Schließens zurückgestellt wird, verbirgt ihn nicht für immer. Andere Hinweise sind nicht schließbar.
- **„Dauerhaft sichern“** fragt `navigator.storage.persist()` aus einer Nutzergeste erneut an (`App.askPersistentStorage`).
  Lehnt der Browser ab, ersetzt ein Text ohne Knopf den Hinweis („App zum Startbildschirm hinzufügen“).
- **Leere Tage laden ein** (`weekModel` → `day.addHint`): „Eintragen“, mit Reservierungen „Eintragen oder planen“, dazu ein „+“.
  Nicht auf Tagen außerhalb des Fensters (dort ist die Arbeitszeit gesperrt, `editLock`) und nicht auf Tagen mit Reservierung.
- **Der heutige Tag trägt das Label „heute“** in der Datumsspalte (die Spalte ist 48 px breit, daneben ist kein Platz).
  „Zur aktuellen Woche“ gab es schon und bleibt der Sprung zurück.

## Tages-Editor (#461)

Die Logik liegt DOM-frei in `view-model.js`, `views.js` verdrahtet sie: `rowNetMinutes`/`dayNetMinutes` (Netto je Zeile
und „Tag gesamt“, nur über ganze Minuten; ohne Pausenfeld zählt die Pause nicht), `rowProblems` (welches Feld fehlt:
„Start fehlt“, „Ende fehlt“, „Ende muss nach dem Start liegen“), `addToTime` und `QUICK_END_MINUTES`/`QUICK_PAUSES`
(Schnellwahl, Ende höchstens 23:55), `editorTitle` (Typ hinter dem Datum, nur mit zwei Reitern).

- **„Speichern“ bleibt anklickbar**, außer bei der Sperre außerhalb des Fensters (#273). Ein ungültiger Stand zeigt
  beim Klick die Fehler am Feld und unten die ausführliche Meldung, ohne zu speichern; vorher erscheint ein Feldfehler
  erst, wenn das Zeitfeld verlassen wurde.
- **Eine Schnellwahl schreibt in die Zeile und baut neu** — wie die Kategorie-Wahl; Fehler, Netto und Pressed-Zustand
  folgen jeder Eingabe über `update()`, ohne die Zeilen neu zu bauen (der Fokus bliebe sonst nicht).
- **`display: flex` überstimmt `hidden`**: Zeilen, die per `hidden` verschwinden sollen, brauchen ein eigenes `[hidden]`-Rechteck in `app.css`.
- **Der Slot-Kasten ist ein `<fieldset>` und braucht `min-width: 0`:** Browser geben ihm sonst `min-inline-size: min-content`,
  bei 280 px ragte er 20 px über den Dialogrand. Allein drückte das die Zeitfelder auf 87 px („08:0“); deshalb bekommt der
  Dialog bis 340 px seine volle Breite (`max-width: calc(100vw - 24px)`, der Browser-Standard deckelt `<dialog>` auf
  `100% - 6px - 2em`, also schmaler als `width` verlangt) und der Kasten 6 statt 10 px Rand. Die Zeitfelder bleiben so bei
  ~98 px. Gemessen in der Chromium-Emulation (mit Uhr-Symbol im Feld), nicht auf einem Gerät dieser Breite.
- **Zeitfelder tragen `appearance: none`** (#511): Safari auf iOS zeichnet `<input type="time">` sonst nativ mit eigener
  Mindestbreite und ignoriert `width`/`min-width`; „von“ und „bis“ überlappten in der zweispaltigen Zeile. Auf einem iOS-Gerät
  gemessen: weder eine logische Mindestbreite noch `display: block; max-width: 100%` noch Abschneiden half, nur diese Regel.
  Das Zeitrad und der Wisch (#500) funktionieren damit weiter; in Chromium ändert sie das Aussehen nicht. Firefox auf
  Android ist ungeprüft.
- **Fußzeile mit Löschen** (`footerButtons`, auch „Kategorie bearbeiten“): „Tag leeren“/„Reservierung löschen“/„Löschen“ links
  (`.destructive`), „Abbrechen“ und der Hauptknopf als **eine** Gruppe (`.button-group`) rechts. Bei Platzmangel (390 px, langer Text)
  bricht die Gruppe als Ganzes um; als einzelne Flex-Kinder stand „Speichern“ allein unter „Abbrechen“.

## Notiz am Slot (#519)

Jeder Ist-Zeit-Slot kann eine einzeilige Notiz tragen (Feld `notiz`, Regeln in `notes.js`; Reservierungen haben keine).

- **Feature-Erkennung nach Regel 2:** das Feld `slot_notes` der Antwort (Meta `slot_notes`). Ohne es zeigt der Editor kein
  Notizfeld und die Anfrage trägt kein `notiz`; ein älterer Desktop bekäme sonst ein unbekanntes Slot-Feld.
- **`notes_known` je Tag** (`store.js`, `_wireSlots`): `notiz` geht nur für Tage auf den Draht, deren Notizen das Handy
  kennt, dann an **jedem** Slot (`""` = keine), sonst an keinem. Grund: `""` löscht am Desktop eine Notiz, ein Slot ohne
  das Feld lässt sie dagegen stehen — ein Tag, den das Handy ohne Notizwissen geändert hat, darf nicht pauschal löschen.
  Bekannt ist ein Tag, wenn er aus einer Antwort mit `slot_notes` kam oder mit Notizwissen gespeichert wurde; ein Speichern,
  dessen Slots kein `notiz` tragen, setzt es zurück, `clearDay` behält es. `Store.saveDay` lehnt eine ungültige Notiz ab,
  `notiz` gehört zur Änderungssignatur. **Gespeichert** wird `notiz` nur an einem Tag mit Notizwissen (getrimmt), sonst an
  keinem Slot: ein noch offener Tab mit einer PWA vor den Notizen (oder ein Rollback von Pages) sendet gespeicherte Slots
  unverändert, ein `notiz: ""` von dort löschte am Desktop.
- **Das Wissen hängt am Stand des Desktops** (`notes_base`, der `modified_at` des zuletzt übernommenen Desktop-Stands; liegt
  am Datensatz, nicht im `entry`, und bleibt bei `saveDay`/`clearDay` stehen). Bleibt ein Tag in `applyResponse` lokal stehen
  (während der Anfrage gespeichert, oder „abgelehnt“), übernimmt die PWA den neueren Stand des Desktops nicht. Trägt die
  Antwort den Tag mit anderem `modified_at` als `notes_base` (oder fehlt der Stempel, Datensatz einer älteren PWA), anders als die
  in dieser Anfrage gesendete Fassung, und nennt sie `slot_notes`, gilt das Wissen nicht mehr: `notes_known` wird falsch, `notiz` fällt aus den gespeicherten Slots, der Tag geht
  ohne `notiz` hinaus und der Desktop behält seine Notizen. Sonst sähe der Desktop keinen Konflikt (seine Änderung liegt vor
  `last_pull_at`) und löschte eine inzwischen dort ergänzte Notiz still. Ist der Stand der Antwort genau die gesendete Fassung
  (gleiche Slots samt `notiz`, gleiches `deleted`; die eigene Rückmeldung mit neuem Stempel), wird ihr `modified_at` die neue
  Basis und das Wissen bleibt. **Preis:** eine Notiz, die genau in dieser lokal
  behaltenen Fassung getippt wurde, geht nicht hinaus.
- **Editor:** Feld „Notiz“ mit ▾, standardmäßig zu. Die Liste öffnet unter dem Feld bei ▾, Tippen oder ↓, filtert nach Text
  über alle bisherigen Notizen, zeigt höchstens 20, die der eigenen Kategorie zuerst, dann „Weitere Notizen“. Escape schließt
  nur die Liste. Gespeichert wird ausschließlich über `daySave` (`view-model.js`), dort sitzt die Regel für `notes_known`;
  `noteListModel`/`noteChoices` bauen die Liste.
- **Anzeige:** Wochenliste und Konfliktversionen zeigen die Notiz (`slotEntry`, `span.slot-note`). Einstellung `note_display`
  (`line` = eigene Zeile, Vorgabe; `inline` = hinter der Kategorie), gerätelokal, in Einstellungen › Bedienung, Abschnitt
  „Notizen“, nur mit `slot_notes`.
- **Desktop-Downgrade** (oder neu gekoppelt an einen älteren Desktop): die erste Antwort ohne `slot_notes` ersetzt jeden Tag
  im Fenster durch den Stand ohne `notiz`, die Notizen verschwinden vom Handy; nur Datensätze, die sie nicht ersetzt (lokal
  behaltene Tage), behalten sie. Bis diese Antwort ankommt, gilt `slot_notes` noch: ein Desktop vor #527 lehnt `notiz` als
  unbekanntes Slot-Feld ab (`422`), jeder bekannte, nicht übertragene Tag wird also nacheinander „abgelehnt“, bis er erneut
  gespeichert wird (dann ohne `notiz`, weil der Editor ohne `slot_notes` kein Notizwissen mehr meldet).

## Zeiten verschieben (#500)

Im Tages-Editor verschiebt ein waagerechter Zug auf den Zeitfeldern eines Slots **Start und Ende gemeinsam**: nach
rechts später, nach links früher; Dauer, Pause und Kategorie bleiben. Gedacht für den Fall, dass die Ist-Zeit aus der
Reservierung vorbelegt ist und nur ihre Lage abweicht. Die Regeln stehen DOM-frei in `shift-policy.js`,
`views.js::bindShiftGesture` sammelt die Pointer-Events (im Editor über `slotSection`, in den Dialogen über
`shiftTimeField`); beide Reiter (Arbeitszeit, Reservierung) haben die Geste. Rückfrage zum Check-in und Check-out-Dialog
nutzen dieselbe Einstellung, dort verschiebt ein Zug aber nur die berührte Zeit (s. „Check-in & Check-out“).

- **Die Zeit läuft beim Ziehen mit**, alle `STEP_PX` (28 px) ein Schritt; ein kurzer Wisch ist ein Schritt. Bricht der
  Browser die Geste ab (`pointercancel`), bleibt stehen, was bis dahin verschoben war (WebKit wechselt mitunter mitten im
  Zug zum Scrollen).
- **`touch-action: pan-y` auf Zeile und Feldern ist Voraussetzung** (`.slot .row.shiftable`): ohne sie bricht Chromium
  einen waagerechten Zug auf einem `<input type="time">` nach zwei Bewegungen ab. Mit ihr öffnet ein Tipp weiter die
  Zeitauswahl, ein senkrechter Zug scrollt weiter. Die Klasse steht nur, solange die Geste an ist.
- **Tagesgrenzen:** Slots liegen innerhalb eines Tages. Das Fenster bleibt nach dem letzten ganzen Schritt stehen (Start
  nicht vor 00:00, Ende nicht nach 23:59); die Dauer wird nie gekürzt, um noch einen Schritt zu schaffen.
- **Kein Zug** bei leerem Start oder Ende, bei Ende vor Start, mit der Maus und bei einem Start im 24-px-Randstreifen
  (`EDGE_PX`, der gehört der Zurück-Geste, die den Dialog schließt). Zeiten außerhalb des 5-Minuten-Rasters behalten
  ihren Versatz (08:03 wird 08:13), sonst änderte sich die Dauer.
- **Die Zeile wird beim Ziehen nicht neu gebaut** (kein `build()`): das berührte Feld muss das Ziel der Geste bleiben. Der
  Zug schreibt in den Zeilenzustand und ruft `update()`/`onChange()` wie eine Eingabe. Das Ende der Geste hängt am
  Fenster, weil es nicht mehr in der Zeile ankommt, wenn der Finger den Bildschirm verlässt. Ein Klick direkt nach
  einem Zug wird verworfen (`SHIFT_CLICK_GUARD_MS`), sonst spränge die Zeitauswahl auf.
- **Hinweiszeile** unter den Zeitfeldern („↔ Ziehen verschiebt beide Zeiten“, `--muted`), beim Ziehen die Verschiebung
  („+20 min“, `--text`); für Screenreader verborgen, die Felder bleiben der barrierefreie Weg. `test/contrast.test.js`
  hält die Farben fest.
- **Einstellung** auf der Seite „Bedienung“ (Einstellungen › Bedienung), Abschnitt „Zeiten verschieben“: Aus, 5, 10, 15, 30 oder
  60 Minuten je Schritt, Standard 10. Meta `shift_step_minutes` (0 = aus), gerätelokal, kein Abgleich; alles andere als
  ein angebotener Wert gilt als 10. Bei „Aus“ fehlen Hinweiszeile und `touch-action`.
- **Geprüft** in Node (`test/shift-policy.test.js`) und in Chromium mit Touch-Emulation gegen den Dev-Server (CDP
  `Input.dispatchTouchEvent`; ein Zug, der links aus dem Bildschirm führt, liefert dort `pointerup` am `html`-Element).
  Auf einem iPhone (Safari) kam der Zug am 2026-11-10 auf echten Zeitfeldern einer Testseite an, schon mit `pan-y`
  allein. Die fertige PWA lief danach auf einem iOS-Gerät und einem Android-Gerät (Chrome); die dabei gefundene
  Überlappung der Zeitfelder auf iOS ist #511. **Offen:** Firefox auf Android.

## Check-in & Check-out (#582)

Zu einem Reservierungs-Slot von heute checkt man ein, wenn die Arbeit beginnt, und aus, wenn sie endet; daraus wird ein
gewöhnlicher Ist-Slot. Alles ist gerätelokal: kein Feld auf dem Draht, `PROTOCOL` und die IndexedDB-`VERSION` bleiben, ein
Desktop jeder Version sieht nur den fertigen Slot. Regeln DOM-frei in `checkin.js`, Schreiben in `store.js`, Dialoge und
Seite in `views.js` (`checkinDialog`, `checkoutDialog`, `checkinPage`), Ablauf in `app.js`. Standard: aus.

- **Meta** (ohne Abgleich, bereinigt in `normalizeMeta`): `checkin_enabled` (Hauptschalter, `false`), `checkin_remind_in`
  und `checkin_remind_out` (Minuten relativ zum geplanten Beginn bzw. Ende aus `CHECKIN_OFFSETS`, negativ = vorher,
  `null` = aus, Standard 0 = pünktlich, Unbekanntes wird 0), `checkin_off_categories` (die **ausgeschalteten** Kategorien
  nach Namen: eine neue oder am Desktop umbenannte gilt als an) und `checkin_shift`, die laufende Schicht
  `{date, slot, started, pause}` oder `null` (`cleanShift` verwirft Unbrauchbares). `slot` ist eine **Kopie** des
  Reservierungs-Slots (Beginn, Ende, Kategorie, geplante Pause): ändert oder löscht der Desktop die Reservierung, läuft die
  Schicht mit ihrer Kopie weiter. `pause` bestimmt `shiftPause` beim Check-in: die geplante, wenn sie > 0 ist, sonst die
  Pause der Kategorie aus den Standardzeiten (`resolveSlotDefaults`, nicht die globale), ohne Standardzeiten 0.
- **Eincheckbar** (`checkinRows`) ist ein Slot, wenn alles gilt: Hauptschalter und `reservations_enabled` an, der Tag ist
  heute (Ortszeit), kein lebender Krankheitstag (nur mit `sick_capable`), der Slot ist offen (`openReservationSlots`), hat
  eine Kategorie, und deren Schalter ist an (`categoryChecksIn`). Slots ohne Kategorie nie: nach dem Auschecken verknüpfte
  sie nichts mit der Reservierung, der Slot bliebe offen. Kein Zeitfenster. Es läuft immer nur eine Schicht; solange eine
  läuft, ist jede Zeile `blocked` („erst Check-out“).
- **Wofür die Schicht steht:** `shiftStandsFor(slots, actual, shift, date)` liefert den offenen Slot mit gleicher Kategorie,
  gleichem Beginn und Ende, nur am Tag der Schicht, sonst -1. Dieser Slot fehlt in „geplant …“ der Woche, in den
  eincheckbaren Zeilen und in der Vorbelegung des Editors (`withoutShiftSlot`); ohne passenden Slot steht die Schicht nur
  als eigene Zeile da.
- **Check-in.** Der Reiter „Arbeitszeit“ des Editors zeigt über den Zeilen den Abschnitt „Geplant“ (nur ohne Sperre) mit
  „Check-in“ je Zeile (`checkinParts`). `startCheckin` fragt erst nach, wenn der Editor geändert ist (`isDirty()`,
  `DISCARD_EDITS`); `promptCheckin` rechnet die Zeilen mit dem Stand von jetzt neu (ist der Slot nicht mehr bereit, öffnet
  der Tag neu) und zeigt die Rückfrage mit dem Start `snapTime(jetzt)`, änderbar. Bestätigen prüft `editLock` und schreibt
  über `store.checkin` (`updateMeta`); läuft im frischen Stand schon eine Schicht (anderer Tab), wirft es `CheckinError`
  `running` und lädt neu, die Woche zeigt die laufende. Danach schließen Rückfrage und Editor.
- **Während der Schicht** steht in der Woche am Tag „● läuft seit 08:05 · Projekt“, auch an einem vergangenen Tag, und kein
  „Eintragen“. Sie zählt nicht in die Tagessumme, der Slot bleibt unter „Noch ausstehend“. Der Editor ihres Tages zeigt oben
  „Läuft seit …“ mit „Check-out“, **auch bei gesperrter Arbeitszeit und wenn Feature, Kategorie oder Reservierungen
  inzwischen aus sind**: eine laufende Schicht bleibt immer sichtbar und auscheckbar.
- **Check-out** (`openCheckout`, Rückfrage bei geändertem Editor): Start vom Check-in, Ende jetzt (gerundet) oder an einem
  vergangenen Tag das geplante Ende, die Pause der Schicht, die Kategorie als Text und eine Notiz nur, wenn der Desktop
  Notizen kennt und der Tag keine trägt, die das Handy nicht kennt (`checkoutNotes`). „Check-in verwerfen“ (mit Rückfrage)
  entfernt die Schicht ohne Slot (`store.discardShift`). Die Sperre des Tages (`editLock(…, hasRecord: true)`, also ein
  Krankheitstag) gilt beim Öffnen und beim Speichern; dann zeigt der Dialog nur den Grund, „Check-in verwerfen“ und
  „Abbrechen“, das nur schließt (eine installierte Web-App ohne Zurück-Geste hätte sonst nur das Verwerfen). Jeder Fehler
  bleibt im Dialog, die Schicht läuft weiter. Check-out und Verwerfen gelten nur der Schicht, für die der Dialog geöffnet
  wurde (`sameShift`: Tag, Start, Pause, Slot); läuft eine andere oder keine (zweiter Tab), lädt der Store neu, wirft
  `none` und schreibt nichts, der Dialog schließt still.
- **Auschecken ist ein Schreibvorgang** (`Store.checkout` → `_writeCheckout`, in der Warteschlange der Meta): erst
  `_settle()` (ein eigenes offenes `saveDay` kommt an), dann Meta und Tag frisch lesen, den Slot anhängen und durch
  `_dayRecord` schicken, dieselbe Regel wie `saveDay` (Sortierung, `validateSlots` samt Überlappung, Notizen, Signatur,
  Stempel; scheitert sie: `invalid` mit deren Text). Die Versionsnummer liegt mindestens eins über der im Speicher: nach
  einem an der Datenbank gescheiterten `saveDay` trägt er schon die nächste, ein Abgleich kann sie gesendet haben, und
  dessen Antwort hielte den ausgecheckten Tag sonst für bestätigt. Tag und Meta (`checkin_shift: null`) gehen in **einem** `batch`,
  bedingt auf beide Bezugspunkte; bei `StaleWriteError` von vorn, bis `MAX_WRITE_ATTEMPTS`. Der Speicher folgt erst nach
  Erfolg. So gibt es nie einen Slot ohne Ende der Schicht und nie eine verlorene Schicht. Vom ersten Lesen bis zum
  letzten Versuch tut `markDayError` für diesen Tag nichts (`_checkoutDay`, gesetzt in `checkout`): die Ablehnung gilt
  der Fassung davor, und sein unbedingtes Schreiben überschriebe den ausgecheckten Slot, auch eines, das vor dem
  Schreiben des Check-outs beginnt und danach ankommt. Danach ist es ein gewöhnlicher Slot, der mit dem nächsten Abgleich geht.
- **Vergessener Check-out.** Liegt der Tag der Schicht zurück (`forgottenCheckout`), steht in der Woche der nicht
  schließbare Hinweis „Check-out vom Mo 07.12. fehlt“ mit „Check-out“, und beim Start (Kaltstart, Neuladen) öffnet einmal
  der Check-out-Dialog, außer eine Klick-Adresse gewinnt (s. „Benachrichtigungen“). Ein Ende nach Mitternacht gibt es nicht.
- **Wisch-Geste** (#500) in Rückfrage und Check-out-Dialog mit derselben Schrittweite (`shift_step_minutes`), aber je Zug
  **nur die berührte Zeit** (`shiftTimeField` → `shiftTime`, Hinweis „↔ Ziehen verschiebt diese Zeit“): beide Zeiten sind
  einzeln gemessen. Jedes Feld hat eigenen Hinweis und Rücksetz-Timer; `.time-shift` (`touch-action: pan-y`) nur bei
  Schrittweite > 0. Eine Zeit bleibt zwischen 00:00 und 23:59, die andere begrenzt sie nicht (Ende vor Start meldet der
  Dialog wie der Editor). Die Seite „Bedienung“ sagt es mit `reservations_enabled` in einem Satz dazu.
- **Einstellungs-Seite** „Check-in & Check-out“ (`checkinPage`, Modell `checkinPageModel`), in der Übersicht zwischen
  „Benachrichtigungen“ und „Bedienung“, nur mit `reservations_enabled`: Hauptschalter, die zwei Abstände, je Kategorie ein
  Schalter; sind Erinnerungen gesetzt und Push nicht `on` (`remindersNeedPush`), ein Hinweis mit Knopf „Benachrichtigungen“.
  Status „Aus“, „An · alle Kategorien“ oder „An · 2 von 4 Kategorien“, `info` bei fehlendem Push. Die Handler geben nach
  dem Schreiben das frische Modell zurück, die Seite gleicht jeden Schalter daran ab.
- **Trennen** löscht die Schicht mit der Meta; die Rückfrage nennt sie (`unpairDialogModel`, `runningText`).
- **Nicht im Debug-Protokoll:** Rückfrage und Check-out (`promptCheckin`, `openCheckout`, `showCheckout`) rufen weder
  `logFailure` noch das Protokoll; Tag, Uhrzeiten und Kategorie der Schicht kommen dort nie hin
  (`test/checkin-wiring.test.js` hält das am Quelltext fest).

**Erinnerungen** (`reminders-plan.js`, Eingabe `checkinPlanInput`). Mit ausgeschaltetem Feature und für Kategorien ohne
Check-in ist der Plan samt Signatur genau der ohne das Feature (`reminder-plan-cases.json` gilt unverändert). Sonst:

- **`checkin`** (Id `r<Tag>-<Index>-c`) zum Beginn + `checkin_remind_in`, heute bis heute + 14 wie die übrigen, für jeden
  Slot einer eincheckbaren Kategorie, die am Tag noch nicht als Ist-Zeit erfasst ist, außer dem der Schicht. Ein solcher
  Slot bekommt kein „endet um …“ (`upcoming`), auch wenn die Erinnerung zum Check-in „aus“ ist.
- **„Zeit nicht erfasst“ (`missed`) bleibt** zum Ende, solange am Slot nicht eingecheckt ist, auch mit beiden Abständen auf
  „aus“, sofern der Desktop Reservierungs-Erinnerungen fürs Handy an hat (`reminders.reservation.enabled`). Grund: mit
  „Toast am Desktop unterdrücken“ entfällt die Meldung des Desktops, sobald das Handy die Erinnerungen übernimmt; zugesagt
  ist dort „schlimmstenfalls zwei Meldungen, nie keine“ (`src/mobile_reminders.py::phone_covers`).
- **`checkout`** (Id `o<Tag>`) zum geplanten Ende + `checkin_remind_out`, nur für die laufende Schicht, auch wenn Feature
  oder Kategorie inzwischen aus sind; er ersetzt `missed` am Slot der Schicht. Liegt der Zeitpunkt nicht nach dem Check-in
  (spät eingecheckt, negativer Abstand), gilt das geplante Ende, sofern es noch bevorsteht; sonst kommt keiner (s.
  „Bekannte Grenzen“, Check-in nach dem geplanten Ende). **Ausnahme:** steht „Erinnerung zum Check-out“ auf
  „aus“, behält der Slot der Schicht sein `missed` (sofern der Desktop Reservierungs-Erinnerungen an hat), sonst bliebe
  eine laufende Schicht ohne jede Meldung.
- **Unabhängig von den Erinnerungen des Desktops** wird geplant und gesendet, sobald `checkinRemindersActive` gilt (Feature
  an mit Erinnerung zum Check-in, oder eine laufende Schicht mit Erinnerung zum Check-out): ohne `reminders`-Block (älterer
  Desktop) wie mit leerem Block (am Desktop aus: `reservation.enabled` und `send.enabled` falsch) entstehen dann nur
  `checkin` und `checkout`. Nötig sind Push `on` und ein Relay-Geheimnis. Fällt der letzte Grund weg, geht der leere Plan
  hinaus, damit am Relay nichts stehen bleibt; ohne Block genau einmal (`push_signature` war nicht leer), danach überspringt
  `syncPushPlan`.
- **Blob und Texte** (`push-message.js`): `checkin` und `checkout` tragen zusätzlich `s` (Beginn des Slots bzw. der
  Schicht), die übrigen Arten bleiben byte-gleich. „Check-in: Projekt“ / „Deine Reservierung beginnt um 08:00 Uhr.“,
  „Check-out: Projekt“ / „Geplantes Ende war 12:00 Uhr.“ („ist“ vor dem Ende, zur Zeit der Anzeige). Der `tag` trägt den
  Beginn (`checkin-<Tag>-<Beginn>-<Kategorie>`, `checkout-<Tag>-<Beginn>`): bei zwei Schichten an einem Tag ersetzt die
  zweite Erinnerung zum Check-out eine noch stehende erste nicht. Ohne lesbares `s` zeigt der Service Worker die
  allgemeine „Erinnerung“, ebenso ein Service Worker älteren Stands.
- **Klickziele** ohne Kategorie: `?checkin=<Tag>&s=<Beginn>&e=<Ende>` (Reservierungs-Slots eines Tages überlappen nicht,
  Beginn und Ende reichen) und `?checkout=1`. `App.runClickAction` öffnet über `lockCtl.openAction` und rechnet erst beim
  Ausführen: ist der Slot bereit (`findCheckinRow`, `state === 'ready'`), die Rückfrage, sonst der Tag.

**Bekannte Grenzen.**

- **Zwei Slots derselben Kategorie am Tag:** nach dem Auschecken des späteren erledigt die bestehende Regel den früheren
  (#438); der spätere bleibt offen und eincheckbar.
- **Ohne Netz beim Einchecken** erreicht der neue Plan den Relay erst später: die Erinnerung zum Check-out kann ausbleiben,
  eine zum Check-in noch kommen (ein Tipp öffnet dann den Tag).
- **Der Desktop** weiß nichts vom Check-in; sein Toast „Zeit nicht erfasst“ kommt weiter, außer „Toast am Desktop
  unterdrücken“ ist an.
- **Zwei gekoppelte Handys** haben je eine eigene Schicht.
- **Ein noch offener Tab mit älterer PWA** (Übergang beim Deploy) schreibt die Meta als Ganzes (#549 wirkt nur für Tabs,
  die es schon haben). Ein veralteter Tab rechnet den Plan aus seinem Stand und kann eine Erinnerung zum Check-in
  zurückbringen.
- **Ein veralteter zweiter Tab**, der denselben Tag danach speichert, überschreibt den ausgecheckten Slot (#277).
- **Check-in um 23:55:** das Ende rastet höchstens auf 23:55 (`snapTime` deckelt), ein Slot braucht Ende nach Start;
  auschecken lässt er sich nur mit früher gelegtem Start, sonst bleibt Verwerfen.
- **Die Rückfrage rechnet beim Bestätigen nicht neu** (nur beim Öffnen): bleibt sie über Mitternacht offen oder erledigt
  ein Abgleich den Slot inzwischen, gilt der Check-in trotzdem.
- **„Krank melden“** geht während der Schicht; danach sperrt der Krankheitstag den Check-out (der Dialog bietet nur
  Verwerfen und Abbrechen). Auschecken geht erst wieder nach „Krankheit entfernen“.
- **Seite „Benachrichtigungen“** sagt ohne `reminders`-Block „Der Desktop sendet noch keine Erinnerungen …“ (Übersicht:
  „An · Desktop sendet noch keine“), auch wenn Check-in-Erinnerungen laufen.
- **Zurückdatierter Start:** liegt der Start früher als der echte Check-in und ist der Abstand zum Check-out negativ, kann
  die Erinnerung zum Check-out trotzdem ausbleiben (ihr Zeitpunkt liegt nach dem Start, aber schon vorbei).
- **Check-in nach dem geplanten Ende** (bei positivem Abstand: nach Ende plus Abstand): es kommt keine Erinnerung zum
  Check-out. Ihr Zeitpunkt fiele auf das geplante Ende, geplant wird aber nur Künftiges, und `missed` hat der Slot der
  Schicht nicht mehr. Die Woche zeigt die laufende Schicht weiter, ab dem nächsten Tag mit dem Hinweis auf den fehlenden
  Check-out.
- **`editLock(…, hasRecord: true)`** hebt für den Tag der Schicht die Fenstersperre (#273) auf. Ein Check-out, der länger
  als das Lesefenster vergessen wird, schreibt in einen Tag, den das Handy nicht mehr sicher kennt. Praktisch nicht
  erreichbar: der Dialog öffnet bei jedem Start.

## Einstellungen › Kategorien: Anzeige (#461)

- **Leiste „Änderungen nicht gespeichert“** oben auf der Seite, mit dem Knopf „Speichern“;
  sie erscheint, sobald der Stand vom gespeicherten abweicht, und verschwindet nach dem Speichern. Ungültige Eingaben lassen den
  Knopf gesperrt, die Meldung steht darunter. `display: flex` überstimmt `hidden`: `.dirty[hidden]` ist eigens geregelt.
- **`timesSummary`** (`categories.js`): „pro Wochentag“-Kategorien zeigen ihre Zeiten, gruppiert nach gleichen Zeiten
  („Mo–Do 09:00–17:00 · Fr 07:00–11:00, 15 min Pause“); Tage ohne eigene Zeiten fehlen (dort gilt der globale Standard), ganz ohne
  steht „pro Wochentag“. Bearbeitet wird weiter nur am Desktop, `raw` bleibt unverändert. Fremddaten: wirft nie. Eine Kategorie ohne
  Zeiten heißt „Keine Standardzeiten“ (früher „—“).
- Buttons außerhalb von Dialogen (Koppel-Seite) haben einen Abstand (`main .buttons`).

## Einstellungen › Seiten (#461, #577)

Jede Seite öffnet aus der Übersicht (s. „Einstellungen und Kategorien“). Inhalt je Seite:

- **Benachrichtigungen:** der Schalter (`<input type="checkbox" role="switch">`, `pushModel.on`/`toggle`), die Statuszeile, die
  Testbenachrichtigung, der Hinweiskasten (`pushModel().hint`, `p.hint.warn` in `pushSection`), der Datenschutz-Link. Gesperrt oder nicht unterstützt ist der Schalter ausgegraut, die Statuszeile sagt
  warum. Die Erlaubnis verlangt eine Klick-Geste: der Schalter ruft `setPush` im `change`-Ereignis.
- **Check-in & Check-out:** s. „Check-in & Check-out“, Punkt „Einstellungs-Seite“.
- **Bedienung:** „Zeiten verschieben“ (Schrittweite) und, nur mit `slot_notes`, „Notizen“ (`note_display`).
- **Sicherheit & Speicher:** „Sperre“ (App-Sperre) und „Speicher“ (`storageNotice`: dieselbe Quelle und derselbe Text wie in der
  Wochenansicht, `hintsModel`, mit „Dauerhaft sichern“, `handlers.persist` → `App.askPersistentStorage`; nach einer Ablehnung
  steht der Text ohne Knopf da).
- **Kategorien:** s. „Einstellungen und Kategorien“.
- **Verbindung:** der Zustand (`connectionSummary`: „● Verbunden“/„● Offline“/„Abgleich fehlgeschlagen“ (`settingsCard`; offline geht vor), Desktopname, wann zuletzt abgeglichen, Kopplung
  gültig bis), der Hinweis zum älteren Desktop, „Neu koppeln“, **eingeklappt** (`<details>`) die „Technischen Details“
  (Desktop-Version, Plattform, Adresse, Speicher, Verlauf) und „Trennen“.
- **Über die App:** Build-Kennung, „Nach Updates suchen“, „Updates automatisch einspielen“, „Reparieren“, der Eintrag
  „Debug-Protokoll“ (dritte Ebene), „Projekt“ (Quellcode, Issues, Mitwirken; öffnen in einem neuen Tab) und der
  Datenschutz-Link.

Dazu gilt:

- **Native `replaceChildren` macht aus `null` den Text „null“** (anders als `h()`): nur echte Knoten übergeben.
- **Zeitpunkte in Ortszeit (#541):** UTC-Zeitpunkte des Desktops (`server_time`, `token_expires_at`, `modified_at` der
  Konfliktversionen) zeigt die PWA in der Zone des Geräts (`localTime`, `localDateDe` in `view-model.js`); ein Zeitpunkt
  ohne Zone gilt wie am Desktop als UTC (`time_utils._local_stamp`). Kalendertage und Slot-Uhrzeiten werden nie umgerechnet.
  „zuletzt abgeglichen um HH:MM“ steht nur, wenn es heute war, sonst „zuletzt am TT.MM., HH:MM“ (kurz, weil die
  Statusleiste bei 280 px sonst umbricht). Beim Zurückkehren in die App wird neu gezeichnet, damit „heute“ und „zuletzt“
  auch ohne Abgleich über Mitternacht stimmen.

## Zurück-Geste und Vollbild-Einstellungen (#461)

- **Jeder Dialog hängt am Browser-Verlauf** (`dialog-history.js`, angebunden in `views.js::openDialog`; einzige Ausnahme ist die Sperre,
  s. „App-Sperre“, sonst schlösse die Zurück-Geste auch sie):
  beim Öffnen ein `pushState`-Eintrag, beim Schließen (gleich wodurch) ein `history.back()`. Die **Zurück-Geste schließt den
  obersten Dialog** — Android: System-Zurück, iOS: Wisch vom linken Rand (der Randstreifen gehört deshalb der Geste, s.
  `swipe-policy.js`). Auch der Tages-Editor und die Rückfragen schließen so, nicht nur die Einstellungen.
- **Die Geste darf widersprechen:** sie löst ein abbrechbares `cancel` aus wie Escape. Die Einstellungen fragen so bei ungespeicherten
  Kategorien nach; bleibt der Dialog offen, ist der Verlaufseintrag schon wieder da (er wird *vor* dem `cancel` zurückgestellt),
  die nächste Geste fragt erneut. Eigene `history.back()` zählt das Modul mit Ablaufzeit mit, damit ihr `popstate` nicht als Geste gilt
  und ein ausbleibendes nie die nächste echte verschluckt.
- **Unter der App-Sperre schließt die Geste nichts, was vorher offen war** (#693): `showLock` ruft `holdDialogs()`, `afterUnlock`
  `releaseDialogs()`. Gehaltene Dialoge und die Sperre tragen so lange `closedby="none"`: Escape und das Zurück von Android
  sind in Chrome Schließanfragen, die am Verlauf vorbeigehen und auch einen verdeckten Dialog schließen. Browser ohne das
  Attribut behalten dort nur den Verlaufsweg. Die Rückfrage „Neu koppeln?“ öffnet sich erst auf der Sperre und bleibt per Geste schließbar.
- **Seiten sind gestapelte Dialoge:** die Übersicht ist ein Dialog, jede Seite (und das Debug-Protokoll darüber) ein eigener
  Dialog obendrauf, jeder mit eigenem Verlaufseintrag. Zurück-Geste und ‹ schließen die oberste Seite; ‹ steht auf Seiten auf allen
  Breiten, auf der Übersicht nur schmal. `closeAll` (aus `settingsDialog`) schließt Seiten und Übersicht in einem Zug, für alles,
  was danach einen eigenen Dialog oder das Neuladen braucht („Neu koppeln“, „Trennen“, „Jetzt neu laden“).
- **Schmale Bildschirme (≤ 600 px):** Übersicht und Seiten füllen den Schirm (`100dvh`), oben eine feste Kopfzeile mit ‹ und
  Titel, der Inhalt (`.settings-body`) scrollt, „Schließen“ unten entfällt. Breit sind es Dialoge fester Höhe, die Seite deckt die
  Übersicht genau ab, „Schließen“ steht im Dialog, auf der Übersicht ist ‹ verborgen.
- **Neuladen nach `history.back()` (`historySettled`).** `dialog.close()` feuert `close` als eigene Aufgabe, der Verlaufsschritt
  (`history.back()`) läuft also erst danach. Chrome führte ein noch ausstehendes `history.back()` **nach** `location.reload()`
  aus und verwarf das Neuladen. `closeAll` (`views.js`) schließt deshalb alle Seiten, und `reloadForUpdate` wartet auf `historySettled()` (`settled()` aus
  `dialog-history.js`: erfüllt, sobald keine eigenen `history.back()` mehr ausstehen, höchstens 1 s), erst dann lädt die Seite neu.
- **Grenzen:** auf iOS noch nicht geprüft (die Wischgeste vom Rand löst dort `history.back()` aus, wie in Safari üblich).
  Nach einem Neuladen mit offenem Dialog bleibt dessen Verlaufseintrag stehen, die erste Zurück-Geste bewirkt dann nichts. Gemessen
  in Chromium: nach „Jetzt neu laden“ bleiben **0** solcher toten Einträge, nach einem gelungenen „Reparieren“ **2** (Übersicht
  und „Über die App“ bleiben offen, während die Seite sich selbst neu lädt).
- **Testen im Browser:** `element.click()` aus `evaluate` ist keine Nutzeraktion (Chrome behandelt die Verlaufseinträge dann
  anders); für Zurück-Szenarien echte Klicks (`locator.click()`) und `page.goBack()` benutzen.

## Übergänge (#461)

Reines CSS im Block „Übergänge (#461)“ von `app.css`, ohne JavaScript. Regeln, die `test/layout.test.js` festhält:

- **`app.css` muss alle Blöcke schließen** (`layout.test.js` zählt die Klammern ohne Kommentare und Strings): eine fehlende Klammer
  macht alles dahinter zum Inhalt des letzten `@media`.
- **Höchstens 200 ms** je Animation und Übergang (die App wird im Vorbeigehen bedient); **Keyframes bewegen nur `transform` und `opacity`**.
- **`prefers-reduced-motion: reduce` schaltet alles ab** (`animation`/`transition: none !important`, auch Pseudo-Elemente und Backdrop).
- **Eingeblendet werden Dialoge samt Backdrop und neue Hinweise im Hinweis-Container der Woche** (`.hints .hint`). Nicht die Woche und
  nicht `.hint` allgemein: `weekView` wird bei jedem Rendern ersetzt, jede Animation dort liefe bei jedem Abgleich neu und flackerte.
- **Ausgeblendet wird nichts**: `openDialog` entfernt den Dialog beim `close` sofort; ein Ausblenden bräuchte JavaScript (Schließen verzögern).
- **Aufklappen der „Technischen Details“** nur progressiv (`@supports (interpolate-size: allow-keywords)`, `::details-content`); ohne Support klappt es ohne Animation auf.
- **Testen im Browser:** Ein Headless-/Hintergrund-Tab erzeugt keine Frames, die Animation bleibt bei Zeit 0 stehen (wie hängende Screenshots).
  Mit einem Screenshot lassen sich Frames erzwingen; `page.emulateMedia({ reducedMotion: 'reduce' })` prüft den Ausschalter.

## Kontrast (#461)

Farben stehen als Tokens in `:root` von `app.css`, `test/contrast.test.js` misst sie nach WCAG 2.x am echten Stylesheet
(Normaltext ≥ 4,5:1 auf **jeder** Fläche, auf der er steht; Rahmen und Schalter-Spur ≥ 3:1). Drei Rollen, nicht verwechseln:

- **`--accent`** (`#d63a56`) und `--accent-hover`: **Flächen mit weißer Schrift** (Primärknopf, aktiver Reiter, Chip, „heute“-Label) und Rahmen.
  Dunkel genug für 4,5:1 mit Weiß, hell genug für 3:1 als Rand auf der Seite.
- **`--accent-text`** (`#fa7f98`): **Text und Links in Rot** (Links, Fehler, „+“). Nie `color: var(--accent)` — ein Test verbietet es;
  das ursprüngliche Rot erreichte als Text auf den Tageskacheln nur 3,0:1.
- **`--muted`** (`#a8a8ba`): graue Beschriftungen; auch auf den hellsten Flächen (Eintrags-Kachel, Speichern-Leiste) ≥ 4,5:1.
- **`--line`** (`#60709a`): Rahmen von Feldern, Auswahl und Chips, Spur des Schalters. Dekorative Rahmen (Dialog, Slot-Kasten, Statusleiste) bleiben bei `#2a3a5a`.

Wer eine Farbe oder eine neue Fläche ergänzt, trägt die Fläche in `surfaces()` des Tests ein. Ausgegraute Bedienelemente (`opacity: .5`)
sind von der Regel ausgenommen.

## Antippen auf Touch-Geräten

- **Hover-Farben stehen in `@media (hover: hover)`** (`button:hover`, `button.primary:hover`). Auf Touch bleibt `:hover` nach dem Antippen an
  dem Element hängen: ein leerer Werktag oder „Einstellungen“ wechselte die Farbe und behielt sie, auch über dem sich öffnenden Dialog und
  nach dessen Schließen. Ein Test verbietet die Hover-Regeln außerhalb des Blocks.
- **`-webkit-tap-highlight-color: transparent`** auf `:root`: Android zeichnet sonst ein eigenes, kurzes Aufleuchten auf jeden angetippten Knopf.
  Eine eigene `:active`-Rückmeldung gibt es bewusst nicht; das Öffnen (Dialog blendet ein) oder der geänderte Inhalt ist die Rückmeldung.
- **Prüfen:** Playwright mit `newContext({ hasTouch: true, isMobile: true })` und `touchscreen.tap`; `:hover` und die berechnete Hintergrundfarbe vor
  dem Tippen, nach dem Tippen und nach dem Schließen des Dialogs vergleichen. Das native Tap-Highlight bildet der Test-Browser nicht ab.

## Einrichtungs-Screen (#496)

Wer noch nichts eingerichtet hat, sieht keinen Formularkopf mehr, sondern einen kleinen Einrichtungs-Screen: App-Icon
(`icons/icon-192.png`, schon im `PRECACHE`), Titel „Zeiterfassung App“, ein Satz, nummerierte Schritte, **ein** roter
Hauptknopf („QR-Code scannen“) und, grau hinter `<details>` „Andere Möglichkeiten“, die Nebenwege. Die Wahl liegt DOM-frei in
`view-model.js`, `views.js::setupView` baut nur die Elemente.

- **Zwei Phasen derselben Seite.** `isSetupPhase(this.pairing)` ist wahr, solange nichts gelesen, getippt oder fehlgeschlagen
  ist. Ein gescannter Link (`applyPairLink`), „Adresse und Code eintippen“ (`pairing.manual`), eine laufende oder gescheiterte
  Kopplung zeigen das bisherige Formular (`pairView` ohne `setup`) mit Gerätename und „Koppeln“. Die Kopplungslogik
  (`submitPairing`, Relay-Link, Fehlertexte) ist unverändert. **„Zurück“** im Formular (`canBack`, nur ohne bestehende Kopplung;
  mit einer gilt „Abbrechen“) führt zum Einrichtungs-Screen: `pairingAfterBack` verwirft Eingetipptes, den gelesenen Link samt
  Relay-Geheimnis und den Fehler, nur der Gerätename bleibt.
- **Drei Varianten** (`setupModel({browser, standalone, canScan})`): `lan` (Chromium, unbekannt; Nebenwege „Nicht im selben
  WLAN?“ als reiner Hinweis und „Adresse und Code eintippen“), `relay` (`blocksLan`: Firefox, Safari; keine Eingabe von Hand,
  Hinweis zum Internet-Weg) und `install` (iOS im Browser-Tab, `standalone === false`: vier Schritte, der erste hervorgehoben,
  kein Hauptknopf; „Trotzdem im Browser koppeln“ bleibt als grauer Nebenweg). Ein unbekannter Anzeigemodus gilt nicht als „nicht
  installiert“. Ohne Kamera entfällt der Hauptknopf, der Schritt nennt die Kamera-App.
- **Der Relay-Weg hat keine Eingabe von Hand**, nur den QR-Link des Desktops; „Über Relay koppeln“ ist deshalb in der
  `lan`-Variante ein Text, kein Knopf.
- **`html { scrollbar-gutter: stable }`** hält den Platz der senkrechten Scrollleiste frei (Desktop-Browser, klassische Leisten):
  sonst sprang der Screen beim Ausklappen von „Andere Möglichkeiten“ seitwärts (Logo 7 px, Hauptknopf 15 px schmaler), sobald die
  Seite höher als der Bildschirm wurde. Gilt für die ganze App und verhindert denselben Sprung, wenn ein Dialog `overflow: hidden`
  setzt. Auf Handys mit überlagernden Leisten ohne Wirkung.
- **Genau ein rotes Klickziel.** Nebenwege und der Datenschutz-Link sind grau (`--muted`, `--line`), nie `--accent-text`.
  Spätere Schritte werden nicht mit `opacity` gedimmt (der Text bliebe sonst unter dem Kontrast), nur ihre Nummer wird grau;
  `test/layout.test.js` hält beides fest.
- **Geprüft** in Node (`test/view-model.test.js`: Varianten, Phasen) und im Browser mit überschriebenem User-Agent (Chrome,
  Firefox, iPhone) bei 280, 320 und 1024 px. **Auf iOS und in Safari noch nicht geprüft.**

## Einstellungen und Kategorien

Der Button unten links heißt „Einstellungen“. `settingsDialog` zeigt eine **Übersicht**
(`settings-overview.js`): oben die Zustandskarte (`settingsCard`), darunter in zwei Gruppen eine Zeile je Seite mit
Statustext. „Dieses Handy“: **Benachrichtigungen**, **Check-in & Check-out** (nur mit Reservierungen),
**Bedienung**, **Sicherheit & Speicher**; „Mit dem Desktop“:
**Kategorien**, **Verbindung**, **Über die App** (mit **Debug-Protokoll** als dritter Ebene). Jede Zeile öffnet ihre Seite als
eigenen Dialog über der Übersicht (`settingsPage`, Inhalt je Seite s. „Einstellungen › Seiten“); `handlers.load(id)` liefert
das Modell frisch beim Öffnen. Eine Zeile mit Markierung (`warn`/`info`, z. B. Abo abgelaufen, neue Version bereit) zeigt es
als Hinweis am Symbol, die Übersicht zieht nach dem Schließen jeder Seite und bei jeder Änderung der Benachrichtigungen nach
und zeichnet nur neu, wenn sich Statustexte oder Markierungen ändern (`overviewKey`; Fokus und Vorlesen bleiben stehen).
Der Zustand jeder Seite (Eingaben der Kategorien) liegt in ihrem Dialog; solange er offen ist, geht nichts verloren.

**Seite „Kategorien“.** Eine Zeile je Kategorie (Name, Kurzfassung der Zeiten),
Hoch/Runter zum Sortieren, Antippen öffnet `categoryEditDialog` (Name, Start,
Ende, Pause; leere Zeitfelder heißen „globaler Standard“), „+ Kategorie“, Löschen
mit Nachfrage. Das Handy schreibt `categories` und `category_times` zurück an
den Desktop (Desktop-Seite: #311, `src/CLAUDE.md`).

- **Der Block** `categories_edit` (`{modified_at, dirty_version, synced_version,
  error}`) liegt in der **Meta**, zusammen mit `settings_writable`; die Meta
  wird ohnehin in der Transaktion der Antwort geschrieben, ein eigener Object
  Store samt IndexedDB-Upgrade ist nicht nötig. `saveCategories` setzt ihn
  (Stempel nach `_stampAfter`), `snapshotSettings` liefert `{settings,
  settingsVersion}` für den Abgleich, `markSettingsError(message, version)`
  den abgelehnten Block.
- **Senden.** `settings` geht im **ersten** Päckchen eines Abgleichs hinaus
  (zusammen mit den Reservierungen), nur bei geändertem, nicht abgelehntem
  Block und nur wenn `settings_writable`. **Ein Stempel für beide Schlüssel**:
  `categories` und `category_times` tragen dasselbe `modified_at`.
- **Bestätigung.** Nach der Antwort ersetzt der Desktop-Stand die lokale
  Fassung — **außer** der Block wurde seit dem Senden erneut geändert („während
  des Requests geändert“, Vergleich über `settingsVersion`): dann bleibt er
  dirty und geht im nächsten Abgleich hinaus. Hat sich der Stand seit dem
  Öffnen der Seite durch einen Abgleich geändert, warnt der Dialog wie bei
  den Tagen („inzwischen aktualisiert … nochmaliges Speichern überschreibt“).
- **`422` je Block.** `Einstellung <Schlüssel>: …` setzt `SyncError.setting`
  und markiert nur den Block (`markSettingsError`), keinen Tag; er wird erst
  nach erneutem Speichern wieder gesendet und blockiert die Tage nicht
  dauerhaft (wie `markDayError`).
- **Feature-Erkennung über `writable_settings`.** Nennt die Antwort die beiden
  Schlüssel, ist das Bearbeiten an (Meta `settings_writable`). Fehlt das Feld
  (älterer Desktop), ist die Liste leer: die Kategorien sind lesbar, aber nicht
  bearbeitbar, und ein dirty Block bleibt liegen, **ohne** als nicht
  übertragen zu zählen (kein Sync-Badge, kein Dauerwarten).
- **`per_day` wird nie verändert.** Kategorien im Modus „pro Wochentag“
  (am Desktop eingestellt) sind umbenenn-, sortier- und löschbar, ihre Zeiten
  stehen als „pro Wochentag, am Desktop bearbeiten“ und gehen als `raw`
  unverändert zurück.
- **Umbenennen und Löschen schreiben nichts um.** Bestehende Einträge behalten
  den alten Namen (Kategorien sind am Desktop freier Text); der Dialog sagt es.
- **Grenzen** wie am Desktop (`mobile_settings.py`): Name nicht leer, ≤ 100
  Zeichen, eindeutig, ≤ 100 Kategorien, Zeiten `HH:MM`, Pause 0–1440
  (`MAX_CATEGORIES`/`MAX_NAME_LENGTH`/`MAX_PAUSE`). Nur die PWA prüft zusätzlich
  **Ende nach Start**, wenn beide gesetzt sind.
- **Konflikte nur am Desktop.** Haben Desktop und Handy die Einstellung nach
  dem letzten Abgleich geändert, entsteht ein Konflikt `kind: "setting"`, den
  nur der Desktop-Dialog löst; die Antwort trägt ihn nicht, die PWA zeigt keinen.
- **Zwei Uhren.** Geht die Handy-Uhr vor (Stempel bis 15 Minuten in der Zukunft
  sind erlaubt), begrenzt der Desktop den Stempel auf seine Empfangszeit (wie bei
  den Tagen); ältere Desktops tun das nicht und melden beim zweiten Speichern kurz
  nach dem Abgleich einen Konflikt „Handy gegen Handy“.

## Benachrichtigungen (#331)

Erinnerungen kommen als Web-Push **auch ohne laufenden Desktop**. Der Weg: die PWA berechnet ihren
Zeitplan und ersetzt ihn beim **Push-Relay** (`relay/`, ein Cloudflare Worker); der Relay sendet zur
Fälligkeit an den Push-Dienst des Browsers, der Service Worker zeigt die Benachrichtigung. Der Relay
ist nie Voraussetzung: ohne ihn läuft alles wie vorher, ein Fehler bleibt ein Hinweis auf der Seite
„Benachrichtigungen“.

- **`reminders-plan.js`** — `planReminders` baut den Plan aus Reservierungen, Ist-Zeiten und dem
  `reminders`-Block des Desktops: je Reservierungs-Slot „vor Ende“ bei `max(start, Ende − N)` und
  „verpasst“ bei `Ende`, nur mit Kategorie und nur, solange die Kategorie am Tag nicht als Ist-Zeit
  erfasst ist; heute bis heute + 14, nur Zukünftiges, höchstens 200 Einträge (die frühesten), nichts
  über 89 Tage voraus (der Relay lehnte sonst den ganzen Plan ab). Bei N = 0 gibt es nur „verpasst“.
  **Gleichlauf mit `src/reminders.py::due_reminders`** über `test/fixtures/reminder-plan-cases.json`:
  der Python-Test in `tests/test_mobile_contract.py` prüft, dass jeder Eintrag am Desktop genau zu seinem
  Zeitpunkt fällig wird und eine Minute davor nicht. Gerechnet wird in der Zeitzone des Handys, bei
  jedem Abgleich und jeder Änderung neu. Die **Sende-Zeitpunkte** rechnet der Desktop (Feiertage,
  Wochenend-Verschiebung) und schickt sie als UTC-Liste. Dazu kommen die Arten `checkin` und `checkout` aus den
  Einstellungen von Check-in & Check-out und der laufenden Schicht (`checkinPlanInput`), auch ohne `reminders`-Block;
  Regeln im Abschnitt „Check-in & Check-out“.
- **`push-blob.js`** — der Text einer Benachrichtigung reist als AES-256-GCM-Blob durch den Relay,
  mit einem eigenen, nicht extrahierbaren Schlüssel in der eigenen IndexedDB `zeiterfassung-push`
  (Seite **und** Service Worker lesen sie; die Haupt-Datenbank behält ihre `VERSION`). Bewusst nicht
  `k_dev`: der Desktop braucht diesen Schlüssel nie.
- **`push-message.js`** — Klartext des Blobs (`{k, c, e, d}`, bei `checkin`/`checkout` dazu `s`, bzw. `{k:'send', t}`),
  Texte und Klick-Ziel.
  Der Service Worker zeigt **immer** eine Benachrichtigung (Chrome verlangt das, `userVisibleOnly`):
  ist das Entschlüsseln gescheitert, die allgemeine „Erinnerung“. Gleicher `tag` ersetzt, statt zu
  verdoppeln. Ein Klick öffnet die App mit seiner Aktion (`clickTarget`, gelesen von `clickAction`): `?open=<Tag>` den Tag,
  `?checkin=<Tag>&s=<Beginn>&e=<Ende>` (ohne Kategorie) die Rückfrage zum Check-in, `?checkout=1` den Check-out-Dialog.
  Eine offene App bekommt dieselbe Aktion als Nachricht des Service Workers (`OPEN_DAY`, `OPEN_CHECKIN`, `OPEN_CHECKOUT`).
  Beim Start entfernt `openFromLink` die Parameter immer aus der Adresse; eine Klick-Adresse gewinnt, sonst öffnet einmal
  der Check-out einer vergessenen Schicht. Check-in und Check-out öffnen über `lockCtl.openAction` (s. „App-Sperre“).
  **Bewusst kein `icon`** an `showNotification` (#355/#356): Chrome unter Android zeigt in der
  Kopfzeile ohnehin das App-Icon der installierten Web-App, das große `icon-192` erschien rechts
  ein zweites Mal. Seitdem erscheint dort ein grauer Kreis mit „X“ (vermutlich Chromes
  Buchstaben-Platzhalter aus der Domain `xveyn.github.io`, nicht belegt); Firefox auf Android zeigt
  ohne `icon` gar kein Logo (geprüft 2026-11-09). Lösungen und das Verhalten in Safari stehen in #357. Ein monochromes `badge` steuert nur das kleine
  Statusleisten-Icon.
- **`relay-client.js`** — `RELAY_URL`, `PRIVACY_URL` (`./datenschutz.html`, die eigene Datenschutzseite; Link im Koppel-Bildschirm und auf den Seiten Benachrichtigungen, Verbindung und Über die App, s. „Datenschutzseite“), `PRIVACY_SOURCE_URL` (das Dokument im Projekt, Ersatz der Seite; dieselbe Adresse wie `privacy_doc.PRIVACY_DOC_URL` am Desktop, ein Test hält beide zusammen; Kontakt über GitHub, s. Abschnitt 6 des Dokuments), `VAPID_PUBLIC` (nie wechseln, alle Abos hängen daran), die drei
  Aufrufe und `syncSchedule` (bei `409 no_subscription` einmal neu anmelden und wiederholen). Das
  Geheimnis dieses Handys (`relay_secret` in der Meta) ist Identität und Bearer und steht in keinem
  Fehlertext.
- **`push-policy.js`** — Zustand (`unsupported`/`denied`/`off`/`needs_resubscribe`/`on`) und die
  Entscheidung, wann gesendet wird (`shouldSchedule`): nur bei `on`, bei neuer Signatur oder nach 12 h. Ob es überhaupt
  etwas zu planen gibt (`reminders`-Block, Check-in-Erinnerungen oder ein zuletzt gesendeter Plan), prüft `push-sync.js`
  vorher und gibt `remindersPresent` als wahr weiter.
- **`push-sync.js`** — ein Durchgang (`syncPushPlan`): Plan aus dem **lokalen Speicher** rechnen und, wenn er sich
  geändert hat, verschlüsselt senden; liefert `skipped`/`unchanged`/`sent`, wirft bei einem Relay-Fehler (die Signatur
  bleibt dann alt, der nächste Durchgang sendet den aktuellen Stand).
- **`push-scheduler.js`** — wann ein Durchgang läuft (`createPushScheduler`): sofort bei jedem Auslöser, nie zwei
  zugleich; ein Auslöser während eines laufenden Durchgangs wird danach genau einmal nachgeholt; ein gescheiterter
  wird nach 5 s, 30 s und 2 min wiederholt (`RETRY_DELAYS_MS`), `stop()` beendet alles (Trennen).

**Eine eingetragene Zeit nimmt ihre Erinnerung heraus, auch ohne Desktop (#507).** Die Erinnerung zu einer Reservierung
entfällt, sobald am Tag eine Ist-Zeit **derselben Kategorie** steht (Regel von `src/reminders.py`). Der Relay ersetzt den
Plan bei jedem `PUT /v1/schedule` ganz; es kommt also nur darauf an, dass der neue Plan ihn erreicht, bevor die Erinnerung
fällig wird. Deshalb:
- Der Plan hängt nur am Speicher des Handys, nie am Abgleich: ein Tag, den der Desktop noch nicht kennt, zählt.
- Gesendet wird **sofort** nach dem Speichern (kein Timer davor: wer einträgt und die App wegwischt, hätte sonst nie
  gesendet), mit `keepalive` bis 60 000 Byte (`relay-client.js`; Browser lehnen größere `keepalive`-Anfragen ab), damit
  die Anfrage das Schließen der Seite überlebt.
- Auslöser (`App.updatePushSchedule`): Start, Speichern, Zurückkehren in die App, **Verstecken** der App, wieder
  **online**, nach einem gelungenen Abgleich. Alle laufen über den einen Planer; `test/push-wiring.test.js` hält die
  Auslöser am Quelltext fest, `test/push-sync.test.js` das Szenario mit echtem Store und Relay-Attrappe.
- Grenze: ist das Handy beim Eintragen ohne Netz und wird die App vor der Rückkehr des Netzes geschlossen, erreicht der
  Plan den Relay erst beim nächsten Öffnen; die Erinnerung kann dann noch kommen.

**Testbenachrichtigung (#340).** Im Abschnitt „Benachrichtigungen“ (nur im Zustand `on` mit Relay-Geheimnis) sendet „Testbenachrichtigung senden“ über `RelayClient.sendTest` (`POST /v1/test`) sofort einen Push, ohne den Zeitplan anzufassen. Der Relay schickt die feste, unverschlüsselte Nutzlast `TEST_PAYLOAD` (`push-message.js`, ein Test hält sie gleich der des Relays, s. `relay/CLAUDE.md`); der Service Worker erkennt sie **vor** dem Entschlüsseln und zeigt `describeTest()`, eine ältere Web-App zeigt die allgemeine Benachrichtigung. Das Ergebnis steht als Text im Abschnitt (`testResultText`, gleiche Texte wie am Desktop, `tab_rules.test_push_text`). Die `RelayError`-Arten der Testroute: `gone`, `too_soon`, `rate_limited`, `unknown_route` (alter Relay), `push_failed`; die beiden `429` trennt der Fehlercode im Body. Bei `push_failed` trägt `RelayError.cause` die Ursache aus dem Body (Status des Push-Dienstes, `network`, `build`), `testResultText(kind, cause)` hängt sie an („… nicht angenommen (Antwort 403).“; #473).

**Feature-Erkennung.** Ohne `reminders` in der Antwort (älterer Desktop) plant die PWA keine Reservierungs- und
Sende-Erinnerungen und schickt dem Desktop keinen Teil `push`: den trägt die Anfrage (nur im ersten Päckchen) erst, wenn die
letzte Antwort einen `reminders`-Block hatte. Er ist `{relay_secret}`, wenn Benachrichtigungen wirklich ankommen
(`pushState()` ist `on`), sonst `{enabled: false}`, auch wenn der Browser sie sperrt oder nicht binnen 2 s antwortet: der
Desktop vergisst dann das Geheimnis und unterdrückt seine Toasts nicht mehr. `SyncClient` fragt über `setPushProbe`. Das
Ausschalten stößt danach einen Abgleich an, aber in `setPush`, nicht in `disablePush`: das ruft auch das Trennen, und dort
ersetzte ein Abgleich die Abmeldung in der Relay-Box. Auch ein still erneuertes Abo stößt einen an. Hat der Desktop die Erinnerungen fürs Handy aus, kommt der Block leer
(`reservation.enabled` und `send.enabled` falsch): das Geheimnis geht hinaus, geplant wird daraus nichts. Die Erinnerungen
von Check-in & Check-out hängen an keinem von beiden: sie plant und sendet das Handy auch ohne Block oder mit leerem
(s. „Check-in & Check-out“). Gegenstück am Desktop:
`src/mobile_reminders.py` (Block bauen, Geheimnis lesen), `src/mobile_relay_store.py` (Ablage),
`src/CLAUDE.md`. Der Desktop sendet den Block **immer**, auch ausgeschaltet (leer): fehlte er dann, bliebe
der alte Plan am Relay stehen. Vertrag: `test/fixtures/reminders-contract.json` (Python:
`tests/test_mobile_contract.py`) und das Beispiel `reminders` in `sync-response.json`; eingefroren sind
`compat/*-pre-reminders.json`.

**Berechtigung ist pro Gerät** und braucht eine Nutzergeste (Schalter „Erinnerungen auf diesem Handy“ auf der
Seite „Benachrichtigungen“, die Erlaubnis wird im `change`-Ereignis angefragt). Ausschalten meldet das Abo ab und löscht
das Objekt am Relay.

**Ein verlorenes Abo legt die App still neu an.** Das Abo hängt an der Registrierung des Service Workers:
„Reparieren“ meldet sie ab und nimmt es mit, und auch der Push-Dienst kann es verwerfen (ein Handler für
`pushsubscriptionchange` im Worker käme an das Relay-Geheimnis nur über die Datenbank der Seite). Übrig bleibt der
Zustand `needs_resubscribe`: Schalter an, Erlaubnis erteilt, kein Abo. Darin plante die App nichts mehr, und der
Schalter zeigt „aus“ (er steht nur bei `on` auf an), wie nach einem bewussten Ausschalten.

- **Neu anlegen:** Der Planer-Durchgang (`App.sendPushPlan`) legt das Abo in diesem Zustand neu an
  (`push-sync.renewSubscription`); mit erteilter Erlaubnis braucht `subscribe()` keine Geste. Versucht wird nur
  online und mit aktivem Worker (`ready` höchstens 2 s, sonst hinge der Planer), dann höchstens einmal, bis die App
  wieder `online` meldet. Nach „Reparieren“ installiert sich der neue Worker erst nach dem Neuladen; sobald er bereit
  ist, stößt `registerServiceWorker` einen Durchgang an. Scheitert `subscribe()`, steht `Benachrichtigungen erneuern`
  im Debug-Protokoll, und es bleibt beim Hinweis „Erneut erlauben“.
- **Die offene Seite zieht nach:** Die Einstellungen berechnen den Zustand beim Öffnen. Nach jedem Planer-Durchgang
  bekommen die Übersicht und eine offene Seite „Benachrichtigungen“ den aktuellen Zustand (`watchPush`, `App.notifyPushWatchers`) und zeichnen
  Schalter und Text neu, wenn er sich geändert hat; während eines eigenen Klicks gewinnt dessen Ergebnis, und das
  Ergebnis einer Testbenachrichtigung bleibt stehen, solange sich der Zustand nicht ändert. Weil das Modell beim
  Öffnen vor einer Wartezeit von bis zu 1 s entsteht, folgt nach dem Aufbau des Dialogs einmal ein Nachziehen. Ein
  Tipp kurz nach einem Umspringen im Hintergrund (`PUSH_SWITCH_SETTLE_MS`, 800 ms) galt dem alten Stand und wird
  verworfen: sonst schaltete er ein eben erneuertes Abo gleich wieder aus. Die „Minute“ bis „an“, die am Handy nach
  „Reparieren“ zu sehen war, war die stehengebliebene Seite; der Worker selbst ist nach Sekunden bereit.
- **Anmelden an einer Stelle:** `push_endpoint` in der Meta ist der Endpoint, den der Relay zuletzt angenommen hat
  (gesetzt von `enablePush` und `syncPushPlan`, geleert von `disablePush`). Weicht das Abo im Browser davon ab
  (erneuert, oder eine Anmeldung scheiterte), meldet `syncPushPlan` es zuerst mit dem vorhandenen Relay-Geheimnis
  an und sendet den Plan auch unverändert. Scheitert die Anmeldung, wirft der Durchgang, und der Planer wiederholt
  (wiederholbare Fehler: `offline`, `server`, `rate_limited`); bis sie gelingt, bleibt die Abweichung stehen. Sonst
  hielte sich die App mit neuem Abo für gesund, während der Relay nur das alte, tote kennt. Nach dem Update auf
  diesen Stand meldet jedes eingeschaltete Handy einmal neu an (`push_endpoint` fehlte bisher).
- Der Debug-Export nennt den Schalter („erlaubt, Abo nein, Schalter an“).

## Debug-Protokoll (#477)

Seite „Debug-Protokoll“ (dritte Ebene unter „Über die App“): technischer Zustand, Protokoll der letzten Fehler und Abgleiche,
Kopieren, Teilen als Datei, Löschen, Haltezeit. Nichts davon verlässt das Gerät von selbst; die Aussage dazu steht
in `docs/datenschutz.md`, Abschnitt 11 (die Zusage zu den Geheimnissen in Abschnitt 9 bleibt wahr).

- **`context` von `logFailure` ist ein Textliteral.** `diagnose.js` hat eine Senke (`setLogSink`), die Seite
  (`app.js`) und der Service Worker (`sw.js`) setzen sie beim Start; jeder `logFailure`-Aufruf landet so im
  Protokoll. `test/log-contexts.test.js` hält am Quelltext fest, dass der Kontext in `app.js`, `sw.js`, `sync.js`
  (und `relay-transport.js`) ein Literal bleibt — über ihn darf nie ein Name oder Wert ins Protokoll.
- **Namen lassen sich nicht per Muster entfernen.** Der Schutz ist die Bauform: feste Kontexte, Positivliste der
  Ereignisse (`error`: `context`/`name`/`detail`; `sync`: `result`, `ms`, `sent`, `received`, `conflicts`, `window`,
  die Zahlen nur als Zahlen), unbekannte Felder fallen weg, `detail` kommt nur aus Browser- und Laufzeitfehlern
  (`errorDetail`). Meldungen aus eigenem Code mit Eingaben (Kategorienamen in Prüftexten) gehen nie an
  `logFailure`. Der Export läuft erneut durch `scrubText`.
- **Haltezeit** `log_retention_days` (1/7/30, Standard 7) liegt **in der Log-Datenbank** (Konfigurationsspeicher
  von `log-store.js`), nicht in der der Einträge: der Service Worker liest sie dort. Aufgeräumt wird beim Start und
  beim Schreiben, zusätzlich höchstens `MAX_ENTRIES` (500), älteste zuerst.
- **Schreiben wirft nie.** Bei einem Speicherfehler (kein IndexedDB, privates Fenster) wechselt der Kern auf ein
  Array im Speicher, die Seite sagt es. `clear()` versucht auch in diesem Modus, den Speicher zu leeren
  (best effort).
- **Der Service Worker schreibt nur Fehler** und ist ein eigener, einzeln rückbaubarer Schritt: Chrome holt bei
  jeder Update-Prüfung **alle** statischen Imports des Modul-Workers neu, jede weitere Datei im Import-Graphen von
  `sw.js` kostet dort Abrufe. Deshalb eine
  Positivliste der Imports von `sw.js` in `test/log-contexts.test.js` (`sw-core`, `push-blob`, `diagnose`,
  `push-message`, `debug-log`, `log-store`; `log-scrub` kommt über `debug-log`). Wer einen Import ergänzt,
  begründet ihn dort.
- **Laden und Export.** Die Seite „Debug-Protokoll“ lädt ihre Daten erst, wenn sie gezeigt wird (`handlers.loadDebug`, bei
  jedem Zeigen neu); der Dialog öffnet ohne Wartezeit. `collectDebugEnv` fragt alles nebeneinander ab, je Abfrage
  höchstens 2 s (`capped`). Den Export-Text baut die App vorab (beim Laden, Löschen, Haltezeit-Wechsel), damit
  Kopieren und Teilen ohne Wartepunkt vor dem Aufruf von Zwischenablage bzw. `navigator.share` laufen — Safari
  verwirft sonst die Nutzergeste. Der Zwischenablage-Ersatz hängt sein Textfeld in den offenen Dialog.
- **Löschen und Export.** „Löschen“ fragt über `confirmDialog` nach und leert sofort (`clear()` liefert `false`, wenn der Speicher nicht geleert werden konnte; die Seite meldet dann „Löschen fehlgeschlagen.“). Export ist Text (Zustand,
  dann eine Zeile je Eintrag); „Teilen“ nimmt die Web-Share-API mit Datei, sonst Download, „Kopieren“ die
  Zwischenablage mit Fallback (`deliverExport`).
- **Bekannte Grenzen.** Bei mehreren Paketen summiert die Zusammenfassung nur `sent`, `received`,
  `window` und `conflicts` stammen vom letzten Paket. Der Fehler beim Öffnen des Browser-Speichers in `main()`
  entsteht vor der App und steht nicht im Protokoll (er ist auf dem Bildschirm).

## App-Sperre (#490)

Eine **Komfort-Sperre** für die Oberfläche, kein Schutz der gespeicherten Daten (die Verschlüsselung ist `vault.js`, getrennt und
noch aus). `lock.js` hält die Regeln **und den Ablauf** (`createLockController`: Start, Verlassen/Zurückkehren, Entsperren,
vorgemerkter Tag oder vorgemerkte Aktion), `views.js::lockSection`/`lockDialog` und `app.js` nur die Oberfläche. Sie verlässt sich
auf WebAuthn mit
einem Plattform-Authenticator und `userVerification: required`; Verifizierung kann auch die Geräte-PIN sein, die Texte sagen darum
„Geräte-Entsperrung“ statt „Biometrie“ (nur der Fehltext `no_authenticator` nennt „Bildschirmsperre oder Biometrie“ als
das, was fehlt).

- **Meta** (gerätelokal): `lock_enabled`, `lock_credential` (Credential-ID, base64url), `lock_delay_ms` (0, 60 000 oder 300 000, sonst
  die Standardfrist). Die Sperre gilt nur mit Schalter **und** ID (`lockActive`). `rpId` ist `location.hostname`: ein Wechsel des Hosts
  macht den Passkey unbrauchbar.
- **Einschalten** in zwei Schritten: `createLock` legt den Passkey an, danach bestätigt der Nutzer in einem **eigenen Tipp** die
  Entsperrung („Entsperrung prüfen“, `confirmLock`); erst dann gilt die Sperre. Grund: Safari verlangt eine Nutzergeste je Abfrage, und eine
  Sperre, die sich nicht öffnen lässt, wäre eine Falle. Bricht der Nutzer ab, bleibt die Sperre aus (ein angelegter Passkey liegt dann
  ungenutzt im Passwortmanager). **Ausschalten** verlangt die Entsperrung (`removeLock`), scheitert sie, bleibt die Sperre an.
- **Ein Neuladen innerhalb der Frist sperrt nicht noch einmal** (Wischen zum Aktualisieren): `hidden()` merkt sich, wann die
  **entsperrte** Seite verlassen wurde (die erste Zeit, solange sie verborgen bleibt: ein Neuladen im Hintergrund
  startet die Frist nicht neu, #609), in `sessionStorage` (`createSessionSlot`, Schlüssel `zeiterfassung-lock-left-at`, gilt je Tab
  und stirbt mit ihm), `start()` liest es und wendet dieselbe Frist an wie beim Zurückkehren. „Sofort“ sperrt weiter bei jedem Neuladen.
  Der Merker wird beim Start, beim Zurückkehren und beim Entsperren verbraucht, gesperrt wird nie etwas gemerkt (ein Neuladen des
  Sperrbildschirms bleibt gesperrt), und alles außer einer endlichen Zahl oder ein Fehler des Speichers heißt „sperren“. Ein neuer Tab
  und ein Kaltstart haben keinen Merker und sperren wie bisher. Kein Schutz mehr als zuvor: wer das Handy innerhalb der Frist
  entsperrt in der Hand hat, kommt auch beim Zurückkehren hinein.
- **Wann gesperrt wird:** bei jedem Start (außer dem Neuladen oben), sobald sie eingeschaltet ist, und nach dem Zurückkehren (`visibilitychange`, dazu
  `pagehide`/`pageshow` für den Back-Forward-Cache), wenn die Frist abgelaufen ist (`shouldLock`; eine zurückgestellte Uhr sperrt). Gesperrt
  löst das Zurückkehren keinen Abgleich aus; das Entsperren holt ihn nach. Ein erfolgreiches Entsperren löscht die Verlassen-Zeit: zeigt der
  Browser während der Abfrage `hidden` und danach `visible`, sperrte „Sofort“ sonst gleich wieder.
- **Nichts öffnet sich über der Sperre.** Ein später geöffneter modaler Dialog läge über ihr. Deshalb merkt `openDay` den Tag vor und
  `openAction` eine Aktion (Check-in, Check-out); der Controller hält genau einen Merker, einen Tag oder eine Aktion, die letzte
  Anforderung ersetzt die andere, und die Aktion läuft nach `onUnlock`, mit `locked` falsch.
  `openSettings` bricht nach seinem `await` ab, wenn inzwischen gesperrt ist; ebenso liefert `settingsPageModel` gesperrt `null`, und `open` in `views.js` öffnet dann keine Seite (Fenster: Klick auf „Einstellungen“ und im selben Zug Verlassen
  und Zurückkehren). Wer künftig nach einem `await` einen Dialog öffnet, prüft `this.locked` ebenso.
- **Hängt die Abfrage,** beendet `unlockWithCredential` sie nach 65 s als „abgebrochen“ (ein Browser, der `timeout` ignoriert, ließe sonst
  „Entsperren“ deaktiviert und den Notausgang unsichtbar). Die Einstellungen warten höchstens 1 s auf die Frage, ob das Gerät die Sperre anbietet
  (`pending`), sie läuft seit dem Start im Hintergrund.
- **Die Sperre ist ein Dialog über allem** und läuft bewusst **nicht** über `openDialog`: der hängt jeden Dialog an den Verlauf, die
  Zurück-Geste schlösse die Sperre (`layout.test.js` hält das fest). Escape (`cancel`) schließt sie nicht; ein zweites Escape, das Chrome
  trotz `preventDefault` durchlässt, öffnet sie über den `close`-Handler sofort wieder. Ein bereits offener Dialog bleibt darunter mit
  allen Eingaben erhalten und ist nach dem Entsperren wieder bedienbar (in Chromium mit Mausklicks geprüft). Ein Klick auf eine
  Benachrichtigung während der Sperre öffnet den Tag oder den Dialog erst danach (`pendingDay`/`pendingAction`), sonst läge er
  über der Sperre.
- **Geprüft wird** (`unlockWithCredential`): Challenge, Typ `webauthn.get`, Credential-ID, der rpId-Hash der Authenticator-Daten und die
  Flags „Anwesenheit“ **und** „Verifizierung“. **Nicht** die Signatur: ohne Server gäbe es niemanden, dem sie etwas belegte, und Skript in
  der Seite umgeht die Sperre ohnehin.
- **Notausgang: nur „Neu koppeln“.** Nach dem ersten Fehlversuch erscheint „Entsperren nicht möglich? Neu koppeln“ (Rückfrage, dann
  `resetLocalData` aus `main()`, derselbe Weg wie beim Fehlerbildschirm von `vault.js`: alle lokalen Daten weg, nicht übertragene Tage
  gehen verloren). Die App läuft hinter der Sperre weiter, deshalb friert `resetLocalData` den Store vor dem Löschen ein wie
  das Trennen (#585, s. „Trennen“); aufgetaut wird nie, neu geladen in jedem Fall. Es gibt bewusst kein „Sperre zurücksetzen,
  Daten bleiben“: Browser liefern für „abgebrochen“ und „Passkey nicht gefunden“ denselben Fehler, die App kann beides nicht
  trennen, und wer das Handy in der Hand hat, käme so an die Einträge.
- **Grenzen.** Kein Schutz der gespeicherten Daten und nicht vor Skript im selben Ursprung. Die Vorschau im App-Wechsler wird nicht
  verdeckt. **Auf iOS noch nicht geprüft:** ob der Passkey-Dialog in einer installierten Web-App zuverlässig erscheint, und ob ein
  Fehlschlag im Standalone-Modus zum Notausgang führt, bleibt offen. Ebenso der Back-Forward-Cache und Firefox.
- **Fehler im Debug-Protokoll:** `onError` von `createLockCredential`/`unlockWithCredential` reicht jede unerwartete Ausnahme (nicht
  „abgebrochen“) an `logFailure` (`Sperre: Passkey anlegen`, `Sperre: Entsperren`): auf iOS, das ungeprüft ist, bliebe sonst keine Spur.
- **Geprüft** in Node (`test/lock.test.js`: Frist, Unterstützung, Anlegen und Entsperren gegen eine `credentials`-Attrappe mit echter
  Form der Antwort, der Ablauf des Controllers, Ein- und Ausschalten, Modell, Texte; ohne Test bleiben `views.js` und `app.js`) und im echten Chromium mit einem **virtuellen Authenticator** (CDP `WebAuthn.addVirtualAuthenticator`
  mit `transport: 'internal'`, `hasUserVerification`, `isUserVerified`): Einschalten mit Probe, Start gesperrt, Escape und Zurück,
  Fehlversuch und Notausgang, Frist, Benachrichtigungsklick, Ausschalten. Echte Biometrie war nicht dabei. Beim Prüfen: die Sichtbarkeit lässt
  sich mit `Object.defineProperty(document, 'visibilityState', …)` und einem `visibilitychange` nachstellen; `locator.click()` hängt in
  Tabs ohne Frames in der Stabilitätsprüfung, dann `page.mouse.click(x, y)`.

## Trennen und lokale Daten löschen (#499)

Auf der Seite „Verbindung“ gibt es unten den Abschnitt „Trennen“ (`unpairSection`, `views.js`); der Knopf öffnet nur die
Rückfrage (`unpairDialog`), nichts wird sofort gelöscht. Spec: `docs/superpowers/specs/2026-11-09-pwa-trennen-design.md`.

- **Rückfrage.** Beim Öffnen läuft **immer** ein Abgleich (`client.sync()`, ein laufender wird abgewartet): im WLAN ist er
  die einzige Erreichbarkeitsprüfung, und er frischt `meta.desktop_unpair` auf. Danach zeigt `unpairDialogModel`
  (`view-model.js`) die Lage: alles übertragen (grün) oder N offene Einträge (gelb, „Erneut abgleichen“, „Trotzdem löschen“),
  dazu die Warnung „Der Desktop erfährt nichts vom Trennen“, wenn die Abmeldung nicht ankommen kann. „Abbrechen“ hat den
  Anfangsfokus. Ab „Ja, trennen und löschen“ ist der Dialog nicht mehr schließbar (`cancel`-Ereignis wird verworfen, Knöpfe
  gesperrt); `App.unpairing` sperrt zusätzlich `trigger()`, denn ein weiterer `put` ersetzte die Abmeldung im `req`-Slot.
- **Ablauf** (`createUnpairRunner`, `unpair.js`): Abmeldung am Desktop → Push abmelden (`disablePush`) →
  Sitzungsmerker der Sperre → Protokoll → Store einfrieren → `wipe()` → Neuladen. Die ersten vier Schritte sind best
  effort (Fehler wird geloggt, nichts hält auf); scheitert das Einfrieren oder `wipe()`, taut `Store.thaw()` den Store
  wieder auf, es wird nicht neu geladen und der Dialog zeigt den Fehler (ein Neuversuch über den Bestätigungsknopf friert erneut ein). Ein
  zweiter Aufruf teilt den laufenden Lauf (Doppelklick sendet einmal).
- **Abmeldung.** `held.unpair()` aus `SyncClient.exclusive` (`SyncClient.unpair()` nimmt die Sperre selbst) → `{state: 'sent' | 'queued' | 'failed'}`, wirft nie; `POST /v1/unpair`, Klartext
  `{}`, unter derselben Sperre wie der Abgleich, `seq` zählt vor dem Senden. LAN: `sent`, wenn der Desktop antwortet. Relay:
  `RelayTransport.exchange({ackOnly: true})` löst beim `ok` des Relays mit `202` auf (`queued`): die Anfrage liegt in der
  Box, der Desktop holt sie beim Verbinden ab; die PWA wartet nicht auf seine Antwort und löscht die Box nicht selbst. Jeder
  Fehler (auch `404` eines älteren Desktops, `401`, Zeitüberschreitung) ist `failed`, gelöscht wird trotzdem.
- **Fähigkeit.** Die Sync-Antwort trägt `unpair: true`, `parseSyncResponse` liest sie, `Store.applyResponse` legt sie als
  `meta.desktop_unpair` ab; ohne sie warnt die Rückfrage vorab (älterer Desktop).
- **Vor dem Löschen eingefroren (#585).** `Store.freeze()` macht jeden späteren Schreibweg zum No-op, auch die Meta-Schreibvorgänge (`updateMeta`, `applyResponse`), und erfüllt sich erst, wenn die Schreibvorgänge angekommen sind, die schon unterwegs waren. Erst danach löscht `wipe()`: ein Weg wie `saveDay`, der nach dem Löschen ankommt, legte sonst einen Tag zurück, die Meta-Wege (sie lesen frisch) einen Datensatz aus Standardwerten plus Patch ohne Schlüssel und Token, und mit Verschlüsselung wäre ein mit dem alten Schlüssel versiegelter Datensatz nach dem Löschen des Schlüssels unlesbar (`key_unavailable`). Eingefroren wird erst direkt vor `wipe()`, denn Abmeldung und Push abmelden schreiben selbst noch in die Meta. Andere offene Tabs: s. den nächsten Punkt. `sendPushPlan` prüft zusätzlich `App.unpairing`. „Erreicht“ für die Rückfrage entscheidet `reachedAfterSyncError` (`view-model.js`): jede Antwort mit Status und `desktop_silent` ja, keine Antwort und `token_expired`/`token_revoked` nein.
- **Andere offene Tabs (#590).** Drei Teile, nur der erste ist die Zusage:
  - **Löschkennung.** `vault.wipe()` leert die Stores mit `clear` und legt in derselben Transaktion unter `WIPE_KEY` im
    Store `meta` einen neuen Zufallswert ab (immer Klartext, `migrate` lässt ihn aus). Der Store merkt sich die Kennung
    beim ersten Laden und gibt sie bei jedem Schreiben mit (`_commit`, Option `epoch` der Adapter); passt sie nicht,
    schreibt die Transaktion nichts und wirft `WipedError`. Auch jedes weitere `load()` prüft sie. Der Store friert dann
    endgültig ein (`_markWiped`, `thaw()` hebt es nicht auf) und ruft `onWiped`, die Seite lädt neu. `WipedError` ist
    kein `StaleWriteError`: die Schleifen von `updateMeta`, `applyResponse` und `checkout` versuchen es nicht erneut.
  - **Sperre.** Der ganze Ablauf läuft in `SyncClient.exclusive`, also unter der Web-Locks-Sperre des Abgleichs. Ein
    wartender Abgleich eines anderen Tabs kommt erst nach dem Löschen dran und scheitert beim Laden mit `WipedError`.
    `notifyDesktop` bekommt die Abmeldung als `held.unpair()`: `client.unpair()` oder `client.sync()` darin warteten auf
    sich selbst. Fehlt die Sperre oder lässt sie sich nicht nehmen, wird trotzdem gelöscht. Nur in
    einem Tab, dessen Daten ein anderer schon gelöscht hat (`WipedError`), läuft nichts: dort kann eine neue Kopplung
    liegen. Unter der Sperre wartet kein Schritt unbegrenzt (`PUSH_LIMIT_MS`).
  - **Signal.** Nach dem Löschen meldet `wipeAll` (`main()`, beide Löschwege) es über `wipe-signal.js`; die anderen Tabs
    frieren ein und laden neu, statt den gelöschten Stand zu zeigen. Verpasst ein Tab es, greift die Kennung.
- **Vertrag.** Klartext und Antwort der Abmeldung stehen in `test/fixtures/unpair-request.json` (`{}`) und `unpair-response.json` (`{ok: true}`); `sync.test.js` und `tests/test_mobile_contract.py` lesen beide.
- **Relay-Pfade.** `relay-frame.js` (`PATHS`) und `src/mobile_relay_codec.py` (`_PATHS`) erlauben `/v1/unpair`; Fixture
  `test/fixtures/relay-frames.json` hält beide zusammen.
- **Was gelöscht wird:** alle Stores des Vaults samt Schlüssel (`vault.wipe()`, darin auch Sperre-Einstellungen,
  Kopplung, Relay-Geheimnis), das Protokoll (`debugLog.clear()`), der Sitzungsmerker der Sperre, das Push-Abo samt
  Relay-Objekt. Der Nachrichtenschlüssel der Benachrichtigungen (IndexedDB `zeiterfassung-push`, `push-blob.js`) bleibt: er
  ist nicht auslesbar und ohne Personenbezug. Passkeys der Sperre und der Service-Worker-Cache bleiben (aus dem Web nicht löschbar bzw. ohne
  Personenbezug).

## Datenschutzseite

`datenschutz.html` zeigt `docs/datenschutz.md` ab Abschnitt 1 (Titel, Zitat und Einleitung sind fürs Repository
geschrieben; der Desktop-Dialog macht es ebenso, `privacy_doc.sections_only`). `privacy-view.js` lädt
`./datenschutz.md`, zerlegt es mit `privacy-doc.js` und baut die Elemente über `dom.js` (Links nur `http(s)`,
`noopener`); scheitert das Laden, steht ein Ersatztext mit Link auf `PRIVACY_SOURCE_URL` da.

- **Eine Quelle.** `pages.yml` kopiert `docs/datenschutz.md` nach `_site/datenschutz.md` (nicht aus `pwa/`:
  Markdown ist vom rsync ausgenommen) und läuft auch bei Änderungen allein an dieser Datei. Im Dev-Server
  fehlt die Datei: dort erscheint der Ersatztext.
- **Gleichlauf der Parser.** `privacy-doc.js` ist das Gegenstück zu `src/privacy_doc.py`; die Blöcke des echten
  Dokuments und einiger Grenzfälle stehen in `test/fixtures/privacy-blocks.json` (erzeugt von
  `scripts/privacy_fixtures.py`, gelesen von `test/privacy-doc.test.js` und `tests/test_privacy_doc.py`). Wer
  das Dokument oder einen Parser ändert, erzeugt die Datei neu.
- **Offline.** Seite und Module sind in `PRECACHE`, das Dokument selbst nicht (es kommt per `fetch` mit
  `no-cache`); ohne Netz erscheint der Ersatztext.

## Relay-Abgleich (#358)

Safari/iOS und Firefox sperren den Zugriff der `https`-Seite auf `http://<LAN-IP>` (Mixed Content). Für sie
läuft der Abgleich über die **Box** des Relays (`relay/`, Cloudflare Worker): das Handy legt die
verschlüsselte Anfrage dort ab, der Desktop holt sie ab und legt die Antwort ab. Verschlüsselung, Zähler `seq`,
Merge und Protokoll sind dieselben wie im LAN (`crypto.js`, `src/mobile_sync.py`); neu ist nur der **Transport**.
Spec: `docs/superpowers/specs/2026-11-02-ios-relay-abgleich-design.md`.

- **Transport-Naht.** `SyncClient._request` ruft `transports[endpoint.kind].exchange({method, path, token, body,
  endpoint})` und bekommt `{status, json}`; Fehlerstatus ordnet weiter `SyncClient` ein (`classifyHttpError`),
  ein Netzfehler kommt als `SyncError` aus dem Transport, auch ein Abriss beim Lesen des Inhalts (#693). `endpointOf(meta)` liefert `{kind: 'lan', host, port}`
  oder `{kind: 'relay', secret, have, onHave}`; **jede** Stelle, die „gekoppelt?“ wissen will, fragt `isPaired(meta)`
  (nicht mehr `meta.address`). Die Zeitüberschreitung ist ein Parameter (`timeoutMs`, Standard 15 s) des Clients und
  der Transporte.
- **Meta.** `transport` (`'lan'` | `'relay'`, ältere Stände `'lan'`), `box_secret` (Geheimnis der Box, nur bei
  `relay`, **nie** angezeigt oder geloggt), `box_have`. Ein erneutes Koppeln setzt die jeweils andere Seite zurück
  (`pair` leert `box_*`, `pairRelay` die `address`) und den Zähler `seq` auf 0; nicht übertragene Tage bleiben.
- **`RelayTransport`.** Je Austausch eine WebSocket (`wss://<Relay>/v1/box/ws?role=phone[&have=<ver>]`,
  Subprotocol `['zeit.v1', <Geheimnis>]`, das Geheimnis steht nur dort): bei `open` ein `put` mit
  `encodeRequest({path, token, envelope})`, dann warten auf ein `slot`, dessen `res` die Nonce `n` der Anfrage
  zurückgibt (`isCurrentResponse`, Regel 1 der Spec). Fremde, veraltete oder unlesbare `res` werden übergangen
  und geloggt, nie ein Fehler. `have` rückt mit **jedem** empfangenen `slot` vor (auch einem fremden), nur nach oben,
  höchstens 2^31 − 1, bei `1000 wiped` auf 0. Reißt die Verbindung vor der Antwort ab, geht beim zweiten Versuch
  **dieselbe** Anfrage (identische Bytes) noch einmal hinaus: der Desktop liefert die versiegelte Kopplungsantwort
  nur bei identischem `req` erneut aus (Regel 3). Schließcodes: `1008` → Art `throttled`, `1000 replaced` →
  `transient`/`replaced` (nicht automatisch neu verbinden), `1009`/`1003` → `protocol`, alles andere →
  Wiederverbinden.
- **Fehlerarten** (`messages.js`): Relay nicht erreichbar (kein `ok`; `offline`, Code `relay_unreachable`, Text
  ohne „WLAN“), Desktop antwortet nicht (`ok` kam, kein `res`; `desktop_silent`), Box drosselt (`throttled`),
  Antwort bzw. Anfrage zu groß (`too_large`, Code `response_too_large` aus dem Ersatzrahmen des Desktops bzw.
  `request_too_large`; beide halbiert der Abgleich zuerst selbst, s. „Vertrag gegen Drift“, gemeldet wird erst ein
  einzelner Tag, der nicht passt). Die Texte nennen deshalb das WLAN als Ausweg und kein erneutes Versuchen; das
  Zurücksetzen des Verlaufs auf 90 Tage nur für einen Desktop bis 1.30.1, ein neuerer kürzt selbst auf die Nachrichtengröße des Relays. Gesendet wird höchstens `MAX_FRAME` (256 KiB), empfangen bis
  `MAX_RECEIVE_FRAME` (1 MiB, `relay-frame.js`; Grund in `relay/CLAUDE.md`, „`maxFrame`“). Der Text für „offline“ in Browsern, die das LAN sperren, nennt zusätzlich „Über Relay
  koppeln“ als Ausweg. `ok` gilt **je Versuch**: ein `ok` des ersten und ein unerreichbarer zweiter Versuch ergibt
  „Relay nicht erreichbar“, nicht „Desktop antwortet nicht“. Wirft der WebSocket-Konstruktor oder `send`
  (CSP, `SecurityError`, ungültige URL), steht im Log nur der **Name** des Fehlers: Chromes Meldungstext kann das
  Subprotocol, also das Geheimnis, nennen.
- **Koppel-Link.** Gelesen von `parsePairLink` (`pairing.js`), im Scanner **und** aus `location.hash`;
  `scanForPairLink` liefert `{kind: 'lan', …}` oder `{kind: 'relay', secret, code}`. Ein `#pair=`- oder `#relay=`-Fragment
  wird nach dem Lesen **immer** aus Adresszeile und Verlauf entfernt (auch bei unbrauchbarem Inhalt und bei
  schon gekoppelter Seite): es trägt Code und Geheimnis. Das geschieht in `main()` **vor** dem Öffnen des Speichers
  (`scrubPairFragment`, sonst bliebe es bei einem privaten Fenster stehen, in dem `fatalView` erscheint); das
  gelesene Fragment geht als `startHash` an die `App`. `box_have` einer laufenden Anfrage wird nur gemerkt, wenn
  die Kopplung noch dieselbe Box ist (`SyncClient._rememberHave`). Die Koppel-Seite zeigt bei einem Relay-Link nur den
  Gerätenamen, kein Adress- oder Code-Feld; das Geheimnis liegt nur im Speicher von `App.pairing`. Eine Kopplung
  über den Relay gibt es nur per Link, nicht per Eingabe von Hand.
- **`ping()`** hat im Relay-Weg keine Route und liefert ohne Netzanfrage `{skewMs: 0, skewWarning: false}`; die
  Uhrprüfung kommt aus `server_time` der Abgleich-Antwort (`app.js`).
- **iOS.** Safari-Tab und installierte Web-App haben getrennten Speicher, und iOS löscht den Speicher im Tab nach
  sieben Tagen ohne Nutzung. `iosInstallHint` (`view-model.js`, nur wenn `browser === 'ios'` und `standalone === false`)
  zeigt deshalb vor dem Koppeln (Koppel-Seite) und im Wochenbild den Hinweis „zum Home-Bildschirm hinzufügen“;
  `browser-policy.isStandalone` entscheidet aus `navigator.standalone` und `display-mode`. Push braucht die
  installierte Web-App ebenfalls.
- **Entwickeln.** Die Box lässt nur die Pages-Origin zu; der Dev-Server (`scripts/pwa_devserver.py`, nur LAN)
  kann den Relay-Weg nicht ausprobieren. Geprüft wird er mit der gehosteten PWA gegen einen Desktop mit eingeschalteter
  Handy-Erfassung („Über Relay koppeln“). Die Tests fahren eine WebSocket-Attrappe
  (`test/relay-transport.test.js`) und einen Fake-Desktop hinter `fakeFetch` (`test/sync.test.js`, „Abgleich über den Relay“).
  Beide Fakes beantworten jedes `put` sofort; die Regeln des Adapters (Replay ohne Antwort, Zwischenspeicher der
  Kopplungsantwort, fremdes `res` beim Verbinden) laufen erst in `tests/test_mobile_relay_e2e.py` gegeneinander: der echte
  `RelayAdapter` in pytest, die echte PWA-Logik in Node (`tests/mobile_relay_probe.mjs`), dazwischen eine Box-Attrappe
  (nur Slot und `have`). Ohne Node wird übersprungen.

## QR-Decoder (#326)

`qr-decode.js` liest den Koppel-QR-Code dort, wo es keinen `BarcodeDetector` gibt (Firefox,
Safari/iOS). **Der Scan klappt dort, der Abgleich im LAN danach nicht:** Safari und Firefox sperren den
Zugriff der `https`-Seite auf `http://<LAN-IP>` (Mixed Content, #358); auf einem iPhone mit Safari
am 2026-10-26 beobachtet. Der Relay-QR-Code (s. „Relay-Abgleich“) braucht den LAN-Zugriff nicht. Aus der Spezifikation geschrieben, ohne Fremdcode; Algorithmen und Konstanten nach
ISO/IEC 18004, ZXing und jsQR (beide Apache-2.0) und dem Thonky-Tutorial.

- **Umfang.** QR Model 2, Versionen 1–10, alle EC-Stufen und Masken, beliebige Drehung und
  Perspektive. Nur der **Byte-Modus**: ECI, Kanji, Numerisch, Alphanumerisch und Structured Append
  liefern `null`. Der Koppel-Link (93 Zeichen) ist bei EC `M` Version 6 (41×41 Module).
- **Schnittstelle.** `decodeQr(luminance, width, height)` → Text oder `null`, wirft nie.
  `decodeMatrix(matrix)` liest eine bereits abgetastete Matrix. Die Tabellen (`EC_TABLE`,
  `ALIGNMENT_CENTERS`) sind gegen `segno` geprüft und nicht von Hand zu ändern.
- **Ablauf.** Hybrid-Binarisierung (Blöcke 8×8, Mittel über 5×5, Kontrastgrenze 24) → Finder-Suche
  (1:1:3:1:1, quer bestätigt) → Ausrichtung per Kreuzprodukt → Dimension aus den Finder-Abständen,
  gemessen **entlang der Symbolachse** (die Läufe der Zeilensuche sind bei Drehung bis zu √2-mal
  zu lang) → Alignment-Muster (Fenster 4/8/16 Modulgrößen, sonst Parallelogramm) → Perspektive →
  Format-/Versionsinformation (BCH) → Entmaskieren → Reed-Solomon je Block (Euklid, Chien,
  Forney, danach Syndrome erneut geprüft) → Segmente.
- **Bewusst anders als ZXing.** Die Dimension aus den Finder-Abständen ist auf ±1–2 Module genau;
  der Decoder probiert deshalb die nächsten drei Kantenlängen, und Format- und Fehlerkorrektur
  entscheiden — statt der mod-4-Regel allein. Abgetastet wird das binarisierte Bild (Mehrheit aus
  fünf Punkten je Modul), nicht das Graubild.
- **Einbindung (`scanner.js`).** `BarcodeDetector` bleibt der bevorzugte Weg, **wenn** er QR-Codes liest
  (`getSupportedFormats`) und sich bauen lässt; sonst liest `canvas.getImageData` Bilder aus dem Video
  (auf höchstens 640 px Kantenlänge verkleinert, nach jedem Bild 200 ms Pause) und `decodeQr` dekodiert
  sie auf dem Hauptthread. `canScan` ist wahr, sobald Kamera und Canvas da sind. Das Ergebnis läuft
  weiter durch `parseQrText` (nur private IPv4). Das Video wird vor `play()` per Eigenschaft stumm
  gesetzt und trägt `playsinline`: das Attribut `muted` wirkt nur beim Parsen, Safari braucht beides.
  Die Umgebung (`navigator`, `document`, `BarcodeDetector`, Wartezeit) kommt als Parameter herein;
  `test/scanner.test.js` spielt damit eine Kamera mit gerenderten Bildern.
- **Alle Schleifen sind beschränkt** (Kandidaten, Dreiergruppen, Dimensionen): die Eingabe ist ein
  Kamerabild. Fehlschlag heißt `null`, der Aufrufer nimmt das nächste Videobild.
- **Tests.** `test/qr-decode.test.js` (Reed-Solomon mit eigenem Encoder und dem Thonky-Vektor,
  alle Fixture-Matrizen, Format-/Versionsinfo) und `test/qr-image.test.js` (gerenderte und
  verschlechterte Bilder; der Renderer `test/qr-render.js` ist ein Testhelfer, kein Test). Ground
  Truth sind Matrizen aus `segno` in `test/fixtures/qr-matrices.json`; erzeugt von
  `scripts/qr_fixtures.py`, gegen `src.qr.qr_matrix` und die installierte `segno`-Version gehalten
  von `tests/test_qr_fixtures.py` (nach einem `segno`-Bump die Datei neu erzeugen).
- **Gemessene Grenze** (Renderer, zufällige Mischung aus Drehung, Perspektive, Rauschen,
  Helligkeitsverlauf, Unschärfe; Koppel-Link): ab 5 Pixeln je Modul praktisch immer, bei 3–4 Pixeln
  mit Unschärfe und Rauschen gelingt etwa jedes vierte Bild nicht. Version 1 hat kein
  Alignment-Muster und verträgt starke Perspektive schlechter. Echte Kameraaufnahmen sind nicht
  belegt — das klärt der Gerätetest (#267).

## Lesefenster (#250)

**Nach vorn (#265).** Das Fenster reicht auch **14 Tage nach heute** (`WINDOW_AHEAD_DAYS` am Desktop,
fest, nicht einstellbar): Ist-Zeiten, die am Desktop für spätere Tage stehen (vorgetragener Urlaub,
Termine), sieht das Handy, und am Handy für diese Tage eingetragene bleiben nach dem Abgleich stehen.
Die Antwort nennt es additiv als `window_ahead_days` (`PROTOCOL` bleibt 2); die Tage zählen **nicht**
ins Mengenbudget (`fit_window` rechnet nur nach hinten, vorn sind es höchstens 14). Die PWA hält das als
`window_ahead` in der Meta; `window-policy.aheadDays` liefert die Grenze für Anzeige und Aufräumen
(Randtag `heute + 14` gehört dem Desktop, wie der Wochenanfang des Fensters). Ein Tag dahinter ist
„außerhalb des Fensters“ und abgedunkelt; sonst sehen Einträge nach heute aus wie alle anderen. **Ältere
Desktops** schicken das Feld nicht: die Grenze bleibt heute + 1 wie bisher (Feature-Erkennung, eingefroren
als `compat/sync-response-pre-ahead.json`). Die Seite „Verbindung“ nennt es in der Zeile „Verlauf“
(„… , dazu 14 Tage voraus“). Reservierungen haben ihr eigenes Fenster (365 Tage) und sind unberührt.

Die PWA sieht standardmäßig die letzten 90 Tage (Standardfenster **90 Tage**,
`WINDOW_DAYS` am Desktop, `DEFAULT_WISH` im Handy). **Das Handy wünscht, der
Desktop deckelt:**

- **Anfrage** (optional): `window_days` — der Wunsch des Handys. Fehlt er oder ist
  er ungültig, gilt das Standardfenster.
- **Antwort:** `window_days` — das **gewährte** Fenster, `window_max_days` — die
  Obergrenze des Desktops. Der Wunsch wird geklemmt, nicht abgelehnt: kein neuer
  Fehlercode.
- **Obergrenze** am Desktop: Einstellung im Tab „Mobil“, Auswahl
  Obergrenze **30 / 90 / 180 / 365** Tage, Standard 365, gerätelokal
  (`mobile_window_max_days`, nicht in `SYNCED_SETTING_KEYS`).
- Die PWA kennt die Stufen **90 / 180 / 365** Tage (`WINDOW_STEPS`). „Ältere Zeiten
  laden“ erscheint, wenn der Wochenanfang vor dem Fenster liegt, und wählt die
  kleinste Stufe, die die Woche abdeckt, höchstens `window_max_days`. Das
  Wunschfenster bleibt auf dem Handy; die Seite „Verbindung“ zeigt es in der
  Zeile „Verlauf“ mit „Auf 90 Tage zurücksetzen“.
- **Fehlt `window_max_days`** (älterer Desktop), ändert die PWA ihr Fenster nie
  und erklärt das, statt einen wirkungslosen Knopf zu zeigen (Feature-Erkennung).
- **Drei Zustände der Obergrenze.** Vor der ersten angewandten Antwort ist sie
  *unbekannt* (`window_max_known` falsch): die Wochenansicht bittet um einen
  Abgleich und beschuldigt keinen Desktop. Danach ist sie eine Zahl oder, wenn
  die Antwort sie nicht trug, `null` (älterer Desktop). Welche Meldung erscheint,
  entscheidet `olderState` aus dem **bestätigten** Wunsch (`window_wish_acked`,
  der Wunsch, zu dem die letzte Antwort gehört) und nicht aus dem gerade
  getippten: ein noch unbeantworteter oder fehlgeschlagener Abgleich darf nie
  „wegen der Datenmenge“ melden.
- **Zeitüberschreitung** (15 s) ist eine eigene Fehlerart (`timeout`): sie kann
  einen schlafenden Desktop oder eine zu große Antwort bei schwachem WLAN meinen.
  Der Text nennt beides und verweist auf „Verbindung“, wo sich der Verlauf auf
  90 Tage zurücksetzen lässt. Einen automatischen Rückfall gibt es bewusst nicht
  (er träfe auch den schlafenden Desktop).

**Bearbeiten außerhalb des Fensters (#273).** Die **Arbeitszeit** eines Tages, den das Handy nicht kennt (vor
`heute − Fenster` oder nach `heute + Vorschau`), ist **gesperrt** (`view-model.editLock`): der Desktop nimmt an,
das Handy habe alles seit dem letzten Abgleich gesehen, ein Speichern ersetzte einen unsichtbaren Desktop-Eintrag
also **ohne Konflikt** (im Browser nachgewiesen: 9 h wurden zu 1 h). Statt der Zeilen zeigt der Editor einen
Hinweis; vor dem Fenster mit dem Ausweg „Ältere Zeiten laden (bis N Tage)" (schließt den Dialog, wünscht die
nächste Stufe, danach den Tag neu öffnen), sonst — Obergrenze, Datenmenge, älterer Desktop, noch kein Abgleich,
zu weit in der Zukunft — mit dem Grund (`olderModel`-Texte). **Nicht gesperrt:** ein Tag, zu dem das Handy einen
Datensatz hält (auch nicht übertragen oder geleert: er muss korrigierbar bleiben), und der Reiter
„Reservierung" (eigenes Fenster). `App.openDay` prüft beim Speichern ein zweites Mal. Serverseitig bleibt die
Lücke für veraltete PWA-Stände offen (Konflikt statt stilles LWW wäre ein eigenes Issue).

**Datenmenge.** Jede Antwort enthält das ganze Fenster, kein Delta. Gemessen
(verschlüsselt auf dem Draht): realistisch 365 Tage ≈ 90 KB, 50 Slots je Tag
(`MAX_SLOTS`) und 365 Tage ≈ 1,8 MB, mit langen Kategorien ≈ 4 MB. Rechnen und
Speichern sind auf beiden Seiten vernachlässigbar; der Engpass ist die
Übertragung (die PWA bricht nach 15 s ab). Deshalb kürzt der Desktop das
gewährte Fenster, wenn die Einträge mehr als ein Budget von 768 KiB ergäben
(`MAX_RESPONSE_ENTRY_BYTES`, `fit_window`); das Standardfenster bleibt immer,
gesendete Tage kommen immer zurück — **sie und die Konflikt-Kandidaten zählen nicht
ins Budget** (Extremfall gemessen: 400 gesendete Tage × 50 Slots ≈ 5,4 MB; das Handy sendet
höchstens 400 Tage je Anfrage). Die Antwort nennt das tatsächliche Fenster;
liegt es unter dem Wunsch und unter der Obergrenze, sagt die Wochenansicht „wegen
der Datenmenge“. `tests/test_mobile_volume.py` hält das mit denselben Fällen fest.
**Über den Relay** ist das Budget kleiner (#538): die ganze Antwort muss in eine Nachricht von 256 KiB passen, der
Desktop zieht die übrigen Teile der Antwort vom Klartext ab, der hineinpasst (`RESPONSE_CAPACITY`, rund 192 KiB),
und kürzt das Fenster entsprechend. Gesendete Tage zählen dort mit; passt selbst das Standardfenster mit ihnen
nicht, schickt das Handy weniger Tage (s. „Vertrag gegen Drift“). Was das je Nutzung heißt (Verlauf, Anfragen,
ab wann der Relay gar nicht mehr geht), steht gemessen in `docs/known-limitations.md`, „Abgleich über den
Relay“, „Datenmenge“; `tests/test_mobile_volume.py` hält die Zahlen dort fest.
Fenster über 365 Tage brauchen Delta-Antworten (die PWA deutet „Tag fehlt in der
Antwort“ heute als Löschen); dafür gibt es kein offenes Issue (#250 ist abgeschlossen).

## Updates der PWA

Der Browser prüft `sw.js` von sich aus nur bei einer Navigation und höchstens
alle 24 Stunden. Die App stößt die Prüfung deshalb selbst an
(`update-policy.js`): beim Start und beim Zurückkehren in den Vordergrund,
höchstens alle 30 Minuten (`UPDATE_CHECK_INTERVAL_MS`), und auf Knopfdruck auf der
Seite „Über die App“ der Einstellungen („Nach Updates suchen“; Zustände wird geprüft / aktuell /
Update verfügbar / offline). Ein wartendes Update zeigt auch die Zeile „Über die App“ der Übersicht („Neue Version bereit“). Ein neuer Worker wartet, bis die Seite ihn
freigibt (`SKIP_WAITING`) — nie mitten in einer Eingabe.

**„Jetzt neu laden“** (Hinweis „Neue Version verfügbar“ auf der Seite „Über die App“) schließt über `closeAll` alle
Einstellungs-Dialoge und lädt erst nach `historySettled()` neu (`reloadForUpdate`): ein noch ausstehendes `history.back()`
der geschlossenen Dialoge lief in Chrome nach `location.reload()` und verwarf das Neuladen. Gewartet wird höchstens 1 s
(s. „Zurück-Geste und Vollbild-Einstellungen“). „Reparieren“ lädt dagegen von selbst neu, ohne die Dialoge zu schließen.

Der Worker wird mit `updateViaCache: 'none'` registriert: Update-Prüfungen holen
auch seine importierten Module am HTTP-Cache vorbei. GitHub Pages sendet
`max-age=600`; ohne die Option könnte ein neues `sw.js` bis zu 10 Minuten nach
einem Deploy mit einem alten `sw-core.js` aus dem Cache zusammenkommen.
**Bekannte Grenze des Übergangs:** ein Gerät, das in den 10 Minuten vor dem ersten
Deploy mit dieser Änderung nach Updates gesucht hat, kann einmal eine neue Seite
mit dem alten Cache-Namen des Workers behalten; seine Update-Suche meldet dann
einen Fehler, bis der nächste Deploy es aufräumt.

**Automatisch einspielen** ist ein Schalter auf der Seite „Über die App“ (Meta
`auto_update`, gerätelokal, Standard **aus**; dann bleibt es beim Hinweis
„Neue Version verfügbar“ mit „Jetzt neu laden“). Ist er an, spielt die PWA ein
wartendes Update nur an einem sicheren Zeitpunkt ein (`shouldApplyUpdate`):
kein Dialog offen (eine halbe Eingabe), kein Abgleich läuft. Beim Start
sofort, danach beim Zurückkehren in den Vordergrund, wenn ein Dialog schließt
und wenn ein Abgleich endet. Pro wartendem Worker genau ein `SKIP_WAITING`
(`applyRequested`), sonst gäbe es eine Neulade-Schleife. Nicht übertragene Tage
liegen in IndexedDB und überstehen das Neuladen.

**Ein anderer Tab hat eingespielt (#609).** Der neue Worker übernimmt per `clients.claim()` alle Tabs; die übrigen
bekommen `controllerchange` und laufen mit altem Code weiter. `createControllerWatch` (`update-policy.js`, Ausgangsstand
in `registerServiceWorker` vor dem ersten `await`) entscheidet: der Tab, der `SKIP_WAITING` geschickt hat, lädt neu
(`reload`); lief vorher schon ein Worker, gilt das Update auch hier als bestätigt (`accepted`), sonst ist es die erste
Übernahme einer unkontrollierten Seite (`none`). Bei `accepted` ersetzt `updateAcceptedElsewhere` in `shouldApplyUpdate`
den Schalter `auto_update`. Der automatische Weg (`applyAutomatically`) prüft nach `historySettled()` erneut (inzwischen
kann ein Dialog offen sein) und lädt ohne `auto_update` nur neu: ein inzwischen wartender weiterer Worker bleibt dem
Nutzer. Für alle automatischen Wege gilt dazu: eine laufende Kopplung zählt wie ein Abgleich (`updateGate`), und eine
**verborgene Seite mit App-Sperre lädt nie neu** — sie startete verborgen ohne Verlassen-Zeit und käme ohne Abfrage
zurück; neu geladen wird nach der Rückkehr, wenn die Sperre geprüft hat. Die Grenzen (sichtbares zweites Fenster, Eingaben der
Koppel-Seite, „Sofort“) stehen in `docs/known-limitations.md`; `test/update-wiring.test.js` hält die Verdrahtung am
Quelltext fest.

Das Einspielen prüft **nicht**, ob die neue PWA dasselbe Protokoll spricht wie
der gekoppelte Desktop: die Seite kann das Protokoll des wartenden Workers
nicht sicher lesen, und die Regeln oben (Desktop zuerst, Meldung nennt die
ältere Seite) fangen den Fall ab.

## Lokale Verschlüsselung (#490)

Schutz dessen, was **auf dem Handy liegt** (der Transport ist #249): `vault.js` legt sich als Adapter um `db.js` bzw.
`memory-adapter.js`; `store.js` kennt es nicht (er spricht nur über `getAll`/`batch`). Entwurf und Stufen:
Issue #490.

- **Format.** Ein Datensatz wird zu `{vault: 1, kid, iv, ct}`: AES-256-GCM, je Schreiben eine frische 96-Bit-IV, die
  Zusatzdaten (AAD) binden Store und Schlüssel (`zeit-vault/1/<store>/<key>`), ein Datensatz lässt sich also nicht an einen
  anderen Tag oder in einen anderen Store verschieben. Verschlüsselt werden Einträge, Reservierungen **und** Meta (Token,
  `k_dev`, `box_secret`, `relay_secret`); die Tagesdaten als Schlüssel bleiben lesbar. Ein Wert mit `vault`-Feld gilt immer
  als versiegelt, auch in einem unbekannten Format (`unsupported`): er darf nie als Klartext durchgehen.
  Serialisiert wird als JSON, nicht als structured clone: ein `undefined`-Feld entfällt (der Store mischt die Meta ohnehin mit den
  Standardwerten, eine Abweichung ist nicht beobachtet; die ganze PWA-Suite läuft mit eingeschalteter Verschlüsselung identisch).
- **Schlüssel.** Ein nicht extrahierbarer AES-GCM-Schlüssel in der eigenen Datenbank `zeiterfassung-vault` (Store `keys`,
  Schlüssel `data`, Wert `{kid, key}`, wie der Push-Schlüssel in `push-blob.js`). `putIfAbsent` ist eine Transaktion: zwei Tabs, die
  gleichzeitig den ersten Schlüssel anlegen, behalten denselben (sonst wäre alles, was der unterlegene Tab schrieb,
  unlesbar). `kid` (`dev1`) steht im Format, damit spätere Schlüssel nebeneinander lesbar sind. Eine Datenbank ohne Object Store
  (entsteht, wenn jemand sie ohne Version öffnet, `indexedDB.open('zeiterfassung-vault')`) legt der Schlüsselspeicher selbst neu an:
  darin kann kein Schlüssel liegen. Beim Nachsehen im Browser sie trotzdem mit Version öffnen und Verbindungen schließen.
- **Zweistufig ausgerollt.** `ENCRYPT_AT_REST` ist `false`: Lesen geht immer, Schreiben schreibt Klartext und legt keinen
  Schlüssel an. Der Grund ist der Stand vor diesem Modul: `Store.load` mischt eine unbekannte Meta mit den Standardwerten
  (`token: ''`), die App zeigt „nicht gekoppelt“, und das nächste `setMeta` schreibt diese Klartext-Standardwerte über die
  verschlüsselte Meta. Ein noch gecachter älterer Stand (oder ein Rollback von Pages) würde die Kopplung also vernichten.
  Ein Folge-PR schaltet die Konstante an (und den Test `writing stays off …` um), **nachdem** der lesefähige Stand
  ausgeliefert ist — Expand/Contract wie in „Kompatibilität“, Regel 3. Bis dahin ändert sich für Nutzer nichts.
- **Bestand.** Gemischt lesbar: Klartext-Datensätze passieren unverändert, jedes Schreiben verwendet das aktuelle Format. Mit
  eingeschalteter Verschlüsselung schreibt `migrate()` (beim Start in `main()`) den Rest einmal versiegelt zurück; scheitert das,
  bleibt es Klartext und die App startet trotzdem. `vault.batch` reicht die Bedingungen
  (`expect`) durch, `migrate` schreibt bedingt und wiederholt bei Abweichung: schreibt ein zweiter Tab dazwischen,
  überschreibt `migrate` ihn nicht. **Offen, vor dem Einschalten zu lösen:** `batch` versiegelt vor dem Schreiben
  (`sealOps`, asynchron), die Reihenfolge der Schreibvorgänge ist damit nicht mehr die der Aufrufe; dauert das Versiegeln
  des ersten länger, überschreibt es in der Datenbank das spätere (im Review zu #564 mit künstlich langsamem
  Schlüsselzugriff nachgestellt). Für die Meta und `applyResponse` fängt das die Bedingung ab, für Tage und Reservierungen
  (Tag speichern, leeren, Reservierung speichern), die unbedingt schreiben, nicht. Nötig ist eine Verkettung der
  Schreibvorgänge in `vault.batch`. **Ebenso offen:** `vault.migrate()` ruft `getAll` am Adapter des Stores und bewegt
  damit dessen Bezugspunkte (s. „Mehrere Tabs (#277)“); `main()` ruft es nach `store.load()`, erreichbar nur mit
  Verschlüsselung an und ohne Web Locks. Nötig ist `migrate` vor `store.load()` oder ein erneutes Laden danach.
- **Schlüssel fehlt oder Datensatz nicht lesbar.** `getAll` wirft `VaultError` (`key_unavailable`, `unreadable`,
  `unsupported`), ein solcher Datensatz gilt nie als leer. `main()` zeigt dann `vaultView` (Text aus
  `messages.describeVaultError`) statt der App: bei `key_unavailable`/`unreadable` „Neu koppeln“ mit Rückfrage (`wipe()`
  löscht Daten **und** Schlüssel, danach Neuladen; nicht übertragene Tage gehen verloren), bei `unsupported` nur „Seite neu laden“.
  Nichts wird still gelöscht.
- **Grenzen.** Das ist Schutz vor einer **Kopie des Speichers**, nicht vor Skript im selben Ursprung: der Schlüssel lässt sich dort
  benutzen, nur nicht auslesen. Token, `box_secret` und `relay_secret` müssen als Text vorliegen, solange die App läuft
  (Bearer, WebSocket-Subprotocol). Der Push-Schlüssel (`push-blob.js`) bleibt getrennt und außerhalb: der Service Worker hat kein
  `navigator.credentials` und muss im Hintergrund entschlüsseln können.
- **Geprüft.** Die Logik in Node (`test/vault.test.js`: Memory-Adapter, IndexedDB-Attrappe). Im echten Chromium von Hand: Schlüssel
  überlebt das Neuladen, ohne ihn kommt `key_unavailable`, das Rennen zweier Tabs, `wipe`, und die App mit eingeschaltetem
  Schreiben (Koppeln, Abgleich, Neuladen, Fehlerbildschirm, „Neu koppeln“). **Auf iOS noch nicht geprüft.**

## Verschlüsselung (#249)

`crypto.js` ist das Gegenstück zu `src/mobile_crypto.py`; wer eine Konstante,
die AAD oder die Ableitung ändert, ändert beide Seiten und erzeugt
`test/fixtures/crypto-vectors.json` neu. Kopplung und Abgleich in `sync.js`
laufen als Umschläge, der Zähler `seq` wird **vor** dem Senden dauerhaft
abgelegt, und die PWA glaubt im Klartext nur, was der Desktop vor dem
Entschlüsseln sendet (`invalid_entry`/`clock_skew`/`busy` nur als Umschlag —
sonst könnte ein Dritter im WLAN einen Tag als abgelehnt markieren lassen).

**Stempel in der Zukunft.** Ging die Handy-Uhr beim Speichern vor, lehnt der Desktop den Ist-Tag ab, und jede weitere
Änderung setzte auf dem falschen Stempel auf. `SyncClient._run` lässt solche Tage deshalb neu stempeln
(`Store.restampFutureDays`) und sendet sie im selben Lauf noch einmal, jeden höchstens einmal. **Nur nach
einer Ablehnung wegen des Stempels**: der Desktop prüft die Uhr davor, sie stimmt dann also; vor dem Senden hielte ein
Handy mit nachgehender Uhr richtige Stempel für falsch. Ein schon früher markierter Tag geht nicht von selbst hinaus,
erst erneutes Speichern gibt ihn frei: `last_pull_at` kann seither über eine Änderung am Desktop gerückt sein, und die
alte Fassung überschriebe sie ohne Konflikt. Den Grund erkennt `isStampRejection`
am Wortlaut des Desktops, den `tests/test_mobile_sync.py` festhält. Reservierungen und Krankheitstage bleiben außen vor:
sie kennen keinen Konflikt, eine neu gestempelte Änderung könnte still verlieren.

**Mehrere Tabs (#277).** Jeder Tab lädt die Meta einmal; ein zweiter sendete denselben `seq`
(`409 replay` → „neu koppeln“) und schriebe Zähler und Token des anderen zurück. `SyncClient.sync` läuft
deshalb unter einer Web-Locks-Sperre (`navigator.locks`, Name `zeiterfassung-sync`) und lädt den Stand
darunter frisch aus IndexedDB (`Store.load` tauscht die Maps atomar). Ohne Web Locks bleibt der alte
Ablauf; Tests übergeben `locks` (`null` oder eine Attrappe), damit sie nicht von der Node-Version abhängen.
Was **dieser** Tab während des Ladens schreibt, oder vorher schrieb, ohne dass es schon angekommen ist, behält
`load()` aus dem Speicher (#564; `Store._commit` zählt die offenen Schreibvorgänge je Schlüssel): sonst tauschte es
eine gerade gespeicherte Änderung gegen den älteren Stand, und die Antwort des Abgleichs überschriebe sie auch in der
Datenbank. Jeder Schreibweg des Stores läuft deshalb über `_commit`, nie direkt über `adapter.batch`. Bleibt so die
eigene Meta stehen, übernimmt `load()` daraus nur Zähler und Token eines anderen Tabs, wenn der inzwischen abgeglichen
hat (dieselbe Kopplung, höherer `seq`): mit dem eigenen Stand käme `409 replay`.

Die Meta schreibt jeder Tab bedingt (`updateMeta`, s. „Module“, `store.js`): Einstellungen, Krankheit und Kategorien
rechnen ihren Patch auf dem frisch gelesenen Stand, ein veralteter Tab überschreibt keine Felder eines anderen. **Zähler-Regel:**
innerhalb einer Kopplung sinkt `seq` nie, in `updateMeta` wie in `load()`; steht im Speicher ein höherer `seq` derselben
Kopplung, kommen `seq`, `token` und `token_expires_at` von dort (auch wenn ein Tab mit älterer PWA die ganze Meta mit
niedrigerem Zähler zurückgeschrieben hat). Der Zähler der Anfrage kommt aus dem von `updateMeta` zurückgegebenen Stand (`sync.js`).
`applyResponse` wartet, bis kein Meta-Schreiben dieses Tabs läuft, und schreibt jeden Datensatz, den es berührt, bedingt;
bei Abweichung `_settle()`, `load()`, neu rechnen (höchstens fünfmal), dann der Fehler. Liegt eine andere Kopplung im
Speicher, wird die Antwort verworfen (`false`); ein eingefrorener Store schreibt nichts.
„Gesendet und unverändert“ erkennt `applyResponse` bei Tagen und Reservierungen an `dirty_version`, `modified_at` **und**
dem Inhalt (`sentUnchanged`, #584, #642): ein veralteter Tab, der denselben Tag während der Anfrage speichert, kommt auf
dieselbe Versionsnummer, trägt aber meist einen anderen Stempel. Denselben Stempel bekommen beide, wenn sie in derselben
Sekunde speichern oder der bisherige Stempel vor der Uhr des Handys liegt (dann rechnen beide „bisheriger + 1 s“); dann
unterscheidet sie der Inhalt, den der Schnappschuss je Tag mitführt (`contents`/`reservationContents`, `contentOf`). Verglichen
wird der gespeicherte Stand, nicht die Form auf dem Draht: die lässt Notiz bzw. Pause weg, wenn der Desktop sie nicht kennt.
Die so behaltene Fassung geht im nächsten Abgleich hinaus. Ein Tag bekommt dort einen Konflikt, wenn beide Stände nach
dem letzten Abgleich liegen; eine Reservierung überbietet vorher den Stempel des Desktops (`_outbid`, s. „Reservierungen“),
sonst verlöre sie bei gleichem Stempel still.
Krankheitstage und Kategorien laufen über `updateMeta` und sind nicht betroffen. Die Bezugspunkte des Adapters bewegt nur `Store.load()`; ein `getAll`
am Adapter des Stores außerhalb davon (heute `vault.migrate()`) verschöbe sie, ohne den Speicher zu erneuern, und schaltete
den Schutz von `applyResponse` still ab.
Offen: die übrigen Schreibwege eines veralteten Tabs für Tage und Reservierungen (Tag speichern, leeren, Reservierung
speichern) schreiben weiter unbedingt auf ihren einmal gelesenen Stand. Ebenso `markDayError` und `markReservationError`:
lehnt der Desktop einen Tag ab, den ein zweiter Tab während der Anfrage gespeichert hat, schreiben sie den Stand des
abgleichenden Tabs samt Fehler darüber (#661).

## Veröffentlichung

`.github/workflows/pages.yml` (Push auf `master` mit Änderungen unter `pwa/**`, an `docs/datenschutz.md` oder an
der Workflow-Datei selbst, oder von Hand) kopiert die Laufzeitdateien nach `_site/` (ohne `test/`,
`package.json` und Markdown; ebenso `package-lock.json`, `tsconfig.json`, `memory-adapter.js` und `node_modules/`), kopiert
`docs/datenschutz.md` dazu, ersetzt in `sw-core.js`, `sw.js` und im Manifest den Platzhalter
`__BUILD__` durch die Build-Kennung (`scripts/pwa_stamp.py`; sonst liefe jeder
Deploy mit demselben Cache, und Updates kämen nie an) und veröffentlicht per
`deploy-pages`.

**Zwei Jobs (#592).** Der Job `build` stellt `_site/` zusammen und lädt es mit `upload-pages-artifact` hoch, der Job
`deploy` (`needs: build`) veröffentlicht es; so empfiehlt es das README von `deploy-pages`. In einem Job fand
`deploy-pages` das eben hochgeladene Artefakt zeitweise nicht („No artifacts named "github-pages"“, GitHub-Fehler
actions/deploy-pages#458), auf dem neuen Runner des zweiten Jobs ist es sichtbar. Nur `deploy` hat `pages: write` und
`id-token: write` und führt keinen Code aus dem Repo aus; `build` läuft mit `contents: read`.
**Scheitert der Deploy trotzdem:** „Re-run failed jobs“ (`gh run rerun <id> --failed`) wiederholt nur `deploy` und nimmt
das vorhandene Artefakt. **Nicht** „Re-run all jobs“: `build` lüde ein zweites Artefakt hoch, und `deploy-pages` bricht
mit „Multiple artifacts named "github-pages"“ ab. Ein frischer Lauf (`gh workflow run pages.yml --ref master`) geht immer.

**Warum auch `sw.js` die Kennung trägt:** Bleibt `sw.js` byte-gleich und ändern sich
nur importierte Module, startet Chrome den neuen Worker nicht: Die Update-Suche endet
mit „ServiceWorker cannot be started“, es erscheint kein wartender Worker, und die Seite
bleibt auf dem alten Stand, bei jeder Prüfung erneut. In Chrome 153/156 nachgestellt
mit nur geändertem `sw-core.js` (#528). Auf Android (Chrome 156) scheiterte es auch, als
sich zusätzlich ein weiteres Modul des Workers geändert hatte: Vom 10.11.2026
18:22 bis 19:07 UTC war ein Deploy mit geändertem `log-store.js` live, und ein Handy
scheiterte darin zweimal (#503). Maßgeblich ist also, dass sich `sw.js` selbst ändert.
Deshalb steht dort die Zeile `// Build: __BUILD__`: jeder Deploy ändert die Bytes des
Hauptskripts. Ein geändertes weiteres Modul ersetzt sie nicht.

**Die Kennung heißt `N/X.Y.Z (sha)`** (#280, #359), z. B. `12/1.26.2 (abc123…)`:
N ist die Zahl der Commits unter `pwa/` seit dem letzten echten Desktop-Release,
X.Y.Z dessen Version, dazu der Commit. Die PWA hat keine eigene Versionsnummer
(bis #359 stand ein `P` aus `pwa/package.json` davor und musste in jedem
Release-PR gebumpt werden; das warf Desktop und PWA zusammen). Jede Änderung
unter `pwa/` geht sofort live, deshalb zählt N sie einzeln; ein Release setzt N
auf 0 zurück. Nach dem Release stößt `release.yml`
`pages.yml` neu an, sonst stünde bis zum nächsten `pwa/`-Push eine Kennung mit
altem Anker und altem N im Netz.

**Braucht eine Repo-Einstellung, die nicht im Code steht:** Settings → Pages →
Source „GitHub Actions“ (#266). Ohne sie scheitert der Deploy, und der
Workflow ist erst nach dem Merge nach `master` über „Run workflow“ erreichbar.

**Die README zeigt die Kennung live** (Abschnitt „Handy-Erfassung“): ein shields.io-Badge liest das Feld `version` des veröffentlichten
`manifest.webmanifest` (`$.version`). Das Feld muss deshalb im Manifest bleiben und `__BUILD__` tragen; der Test `tests/test_readme_pwa_badge.py`
hält Badge, Adresse und Feld zusammen. Ein fester Wert in der README wäre nach dem nächsten Merge unter `pwa/` falsch (der Workflow pusht nichts nach `master`).

Die Adresse `https://xveyn.github.io/Zeiterfassung/` steht als `PWA_ORIGIN`/
`PWA_URL` in `src/pwa_constants.py` (`src/mobile_routes.py` re-exportiert sie; einzig erlaubte Origin des
Handy-Servers, Basis des Koppel-Links); zieht das Repo um, müssen beide mit, dazu `PAGES_ORIGIN` in
`relay/src/worker.js` (einzige erlaubte Origin des Relays). Die Adresse ist **case-sensitiv**
(großes „Z“): `…/zeiterfassung/` oder die Domain ohne Pfad liefert GitHubs 404-Seite „There isn't a
GitHub Pages site here“.

## Entwickeln und prüfen

**Layout prüfen (Playwright gegen den Dev-Server).** Breiten von 280 bis 1024 px, dazu Querformat (667 × 375);
Zustände: Woche, Tages-Editor mit mehreren Slots (beide Reiter), Einstellungen (Übersicht und alle Seiten), Fehlerhinweis.
Bei jedem Zustand prüfen: Zeitfelder breit genug für `08:00` (bei 320 px mindestens ~95 px), keine abgeschnittenen
Reiter oder Knöpfe, kein waagerechtes Scrollen, Aktionsknöpfe der Dialoge sichtbar. Fallen, die schon Zeit kosteten:
der Service Worker und der HTTP-Cache liefern nach einer Änderung die alte Fassung (vorher
`navigator.serviceWorker.getRegistrations()` abmelden, `caches` leeren und neu laden), und ein `goto` mit anderem
Hash lädt die Seite nicht neu. `test/layout.test.js` hält die Ursachen der gefundenen Fehler am Quelltext fest
(schwebender ×-Knopf im Slot, zweispaltige Liste der Einstellungen bei schmalen Breiten, nicht sichtbare Fußknöpfe
eines scrollenden Dialogs, überlaufende Hinweise).

`python scripts/pwa_devserver.py` startet die echte Handy-Instanz
(`MobileService`, Dev-Origin statt Pages) plus `pwa/` statisch auf
`http://localhost:8099/` (sichere Origin, Service Worker läuft) und druckt
einen Koppel-Link mit frischem Code — auch für Browser-Tests mit Playwright.
Die PWA lehnt Loopback-Adressen ab; der Server bindet deshalb an die
LAN-Adresse (`--address` nur mit einer privaten Adresse).

Der Dev-Server stempelt `__BUILD__` in `sw-core.js` und `sw.js` (dieselbe Kennung) beim Ausliefern selbst
(`dev-<Hash>` aus Pfad, Größe und mtime der App-Dateien, #272). Eine Änderung
unter `pwa/` löst damit den normalen Update-Weg aus: der neue Worker wartet,
„Neu laden“ übernimmt ihn — ohne Worker abzumelden oder Caches zu leeren.

`--reservations` schaltet den Reservierungs-Abgleich ein (wie „Reservierungen verwenden“
am Desktop); ohne den Schalter fehlt das Feld `reservations` in der Antwort. Krankheitstage
und Urlaub liegen in der Datenablage des Dev-Servers, die Antwort meldet `sick_days`; `--no-sick`
startet ohne Krankheits-Store, wie ein Desktop ohne Krankheitstage (ohne `sick_days` und `sick`).

Der Dev-Server legt Kategorien mit Standardzeiten an (Projekt mit festen
Zeiten, Intern ohne Eintrag, Support als `per_day`) und nennt die Einstellungen
der Antwort `writable_settings`; damit lässt sich die Seite „Kategorien“ samt
Rückweg zum Desktop ausprobieren.
