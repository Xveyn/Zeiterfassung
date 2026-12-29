# src/ — Architektur & Aufbau

Detail-Referenz zum inneren Aufbau von `src/`. Ergänzt die Modul-Liste und die
Konventionen aus der Projekt-`CLAUDE.md` im Repo-Root (Datumsformat, Klick-Modell,
UTF-8-Mail-Pipeline, Lazy-Google-Imports für CI) — die gelten hier weiter und werden
**nicht** wiederholt.

> **Diese Datei pflegen.** Wer eine Verantwortlichkeit verschiebt, eine Komponente
> hinzufügt/entfernt oder einen der unten beschriebenen Verträge ändert, aktualisiert
> diese Datei im selben PR. Sie ist die Karte des Aufbaus; veraltet ist sie schlimmer
> als gar nicht vorhanden.

## Schichten-Überblick

```
main.py  ── Einstiegspunkt (nur Bootstrap): Tk-Root + Storage/Settings/App,
   │         --minimized, startet den Sync-Pull-Thread; scheitert der Aufbau
   │         (`_start`), native Meldung und Exit 1 (#620, `startup_failure.py`)
   │            └─ sync_runtime.py — Pull/Push/Kompaktierung/Reconcile (die Flows selbst)
   ▼
ui.py::App  ── schlanker KOORDINATOR (kein God-Object mehr)
   ├─ besitzt: Datum/View-State (year/month/view_mode/iso_year/current_week),
   │           Header-/Footer-/Tray-Chrome, Dialog-Routing, Navigation
   ├─ delegiert an fünf Komponenten ▼
   │
   ├─ GridRenderer        (grid_renderer.py)   — Kalender-/Grid-Rendering
   ├─ BackgroundTaskRunner(background_tasks.py) — Hintergrund-Worker + Thread-Mechanik
   ├─ SyncOrchestrator    (sync_orchestrator.py)— Drive-Sync (manuell/Tray/Pull/Quit)
   ├─ UpdateBanner        (update_banner.py)    — GitHub-Release-Hinweis
   └─ UpdateCoordinator   (update_coordinator.py) — Update-Lebenszyklus (Check, Toast/Banner, Tray, Beenden)
```

Daneben baut `App` Dienste, die je eine Aufgabe außerhalb des Grids tragen und unten
beschrieben sind: `ReminderScheduler`/`SendReminderScheduler` (Erinnerungs-Polls),
`ApiService` (lokale API), `MobileService`/`RelayService` (Handy-Erfassung, LAN und Relay),
`RemovalState` („Zeiterfassung entfernen“), `ScaleBanner`/`ScaleWatcher` (Skalierung beim
Monitorwechsel, nur Linux) und `TopmostRelief` („Immer im Vordergrund“ während eines
Schlüsselbund-Prompts). Sie folgen demselben Muster: Konstruktor-Injektion, Rückfluss per
Callback, kein Import von `src.ui`.

`App` hält den fachlichen Zustand und die Widget-Chrome (Header/Footer/Tray), die
Komponenten kapseln je eine Verantwortlichkeit. Datenfluss läuft App → Komponente
(per Methodenaufruf / Konstruktor), Rückfluss per **injizierten Callbacks** (App reicht
z.B. `_open_dialog`/`_refresh` rein) — die Komponenten importieren `src.ui` **nicht**
(kein Zyklus).

## Die fünf App-Komponenten und ihre Verträge

### GridRenderer (`grid_renderer.py`)
Rendering der Monats-/Wochenansicht inkl. Double-Buffer und Fenster-Geometrie.
- **Datum/View gehört App**, nicht dem Renderer: `refresh(view_mode, year, month, iso_year,
  current_week)` bekommt den aktuellen Stand pro Render übergeben (kein Dual-State).
  `App._refresh()` ist nur ein dünner Shim, der diese 5 Werte weiterreicht — er ist der
  **eine** Render-Eintritt für alle Aufrufer (Navigation, Dialog-`on_change`, Sync-/
  Reconcile-Callbacks `on_refresh`/`on_ok`).
- **Zwei Eck-Punkte für Reservierungen (#340):** der violette (`_add_reservation_marker`) zeigt „der Tag hat eine Reservierung“, der bernsteinfarbene (`_add_reminder_marker`, `REMINDER_ACCENT`, links daneben) „an einem Slot hängt die Sende-Erinnerung“. Letzterer erscheint nur bei aktiver Funktion (`_reminder_for`: `send_reminder_enabled` ∧ `send_reminder_reservations_enabled`, ein Slot mit gültigem `send_reminder_minutes`, `send_reminder.marked_slot`) und der Tooltip trägt dazu die Zeile `Erinnerung ans Verschicken: 15 min vor Ende (17:20 Uhr)` (`_build_tooltip_text(reminder=…)`). `_hover` färbt beide mit; das macOS-✕ sitzt oben links und bleibt frei.
- **Interaktion injiziert:** `on_cell_click` (= `App._open_dialog`), `on_cell_right_click`
  (= `App._delete_day`), `reservations_active` (= `App._reservations_active`, d. h. Store vorhanden und `reservations_enabled`). Die Zellen
  binden diese Callbacks, nicht App-Methoden direkt.
- **Widgets:** der Renderer besitzt `grid_container` + die zwei Double-Buffer-Frames
  (`build_grid(parent)`); `header_label`/`footer_label` werden in `App._build_header`/
  `_build_footer` erzeugt und per `attach_labels(header_label, footer_label)`
  nachgereicht (der Renderer beschreibt sie). `header_label` steht im pack-Fluss von
  `header_frame` (`expand=True`) und sitzt damit mittig im freien Bereich zwischen
  Toggle- und Sync-Gruppe; `refresh()` setzt `font`/`width` je View (fixe Zeichen-Breite
  gegen Pack-Reflow, Woche 28 Zeichen; 24 schnitte das längste KW-Label unter Linux ab). Bis #94 war es per
  `place(relx=0.5)` auf die Fensterbreite zentriert, mit einem unsichtbaren
  `header_width_spacer` für die reqwidth — das pinnte das Fenster ~60 px zu breit, weil
  fensterzentriert 2×(Toggle-Ende)+Textbreite nötig ist. Preis: der Titel versetzt sich um
  die halbe Breite der Sync-Gruppe, wenn sie erscheint; das Status-Label hat deshalb eine
  feste `width`, damit er beim Syncen nicht wandert. `measure_max_width(...)` pinnt vor
  `mainloop()` die Fensterbreite (4-Kombi-Probing).
- **Fenster-Geometrie:** `repin_geometry()` setzt Breite (≥ gemessenes Maximum) und Höhe
  (aktuelle reqheight) neu auf das fixe Fenster, über `theme.pin_window_size` (minsize und maxsize
  mit demselben Wert), nie über `geometry()` (#666, Begründung dort; `workarea_for` liest danach
  den vor dem ersten Pin festgehaltenen `wm_maxsize`). Genutzt vom View-/Spalten-Wechsel in
  `refresh()`, beim Wechsel der Footer-Reservierungsbreite (Stundenlohn zur Laufzeit
  gesetzt/entfernt — `_update_footer` reserviert 20 vs. 42 Zeichen, s.u.) **und** extern vom
  `UpdateBanner` und vom `ScaleBanner` (je als `on_resize`), deren Ein-/Ausblenden die nötige
  Höhe ändert, ohne View/Spalten zu wechseln. `resizable(False, False)` bleibt. Die **Breite ratcht**:
  `_fixed_width` wächst mit der breitesten je angeforderten reqwidth mit, schrumpft aber nie
  wieder — startet die App ohne Lohn (schmaler Footer, `measure_max_width` pinnt schmal) und
  der Nutzer trägt später einen Lohn ein, wächst das Fenster einmalig auf die breite Variante
  und bleibt dort. Ohne Ratchet spränge es bei jedem Lohn-Ein/Aus zwischen schmal und breit
  (Test: `tests/test_grid_geometry.py`). Die Höhe ratcht bewusst nicht (Banner braucht beide
  Richtungen). `month_height()` liefert die Höhe der Monatsansicht auch bei offener Woche
  (je Ansicht in `measure_max_width` gemerkt, ein Banner zählt mit); `App` reicht es dem
  Einstellungen-Dialog für die Skalierungswarnung (#668).
- **Slot-Reihenfolge (#520):** Zellenzeile (`_cell_time_text`: der erste Slot der Reihenfolge plus `+N`; passt sie nicht in die Zelle, die Kurzform `_cell_time_short` mit nur dessen Beginn plus `+N` — `_fit_time_line` wählt nach der tatsächlichen Breite, weil die Zelle mit dem Fenster wächst und das Fenster ohne Stundenlohn schmaler ist) und Tooltip zeigen die Slots über `slot_order.sorted_slots` im Modus `slot_order_mode` (`GridRenderer._slot_order`); der Löschen-Dialog (`ui._delete_options`) zeigt ebenso, seine Schlüssel tragen den Index der **gespeicherten** Liste. Bericht, PDF und Webhook bekommen den Modus als Parameter (`slot_order`), `send_task`/`export_dialog` lesen ihn aus den Einstellungen; der Handy-Abgleich nennt ihn in der Antwort (`mobile_sync.build_response`).
- `_fmt_slot_line` ist `@staticmethod`; `App._delete_day` ruft es als
  `GridRenderer._fmt_slot_line(...)` (bleibt in App, nutzt aber den Renderer-Static).

### BackgroundTaskRunner (`background_tasks.py`)
Thread-Mechanik **und** die proaktiven Startup-Tasks.
- `run(fn, on_done=None)` ist **der** Thread-Helfer: führt `fn()` im Daemon-Thread aus,
  liefert das Ergebnis via `marshal` (= `App._marshal_to_ui`) an `on_done` auf dem
  **UI-Thread**. Auch `SyncOrchestrator` nutzt `run()` — es gibt nur dieses eine Muster.
  Zwischenstände eines laufenden Jobs (Download-Fortschritt im Updates-Tab) gehen über
  `post(callback)` in dieselbe Queue, nie über `after` am Widget (#700).
- Eigene Tasks: `refresh_token`, `fetch_sender_email`, `check_update`, `reconcile_on_start`,
  `trigger_reconcile`, `purge_vacations` (Urlaubstermine aus dem Kalender räumen) und
  `migrate_secrets` (Start-Umzug der Secrets in den Schlüsselbund). Dazu `wait_idle(timeout)`:
  wartet laufende Jobs ab („Zeiterfassung entfernen“, Skalierungs-Neustart). Gate von `reconcile_on_start`/`trigger_reconcile` ist der Parameter `calendar_active` (= `App._calendar_push_active`,
  d. h. `gcal_enabled`; `purge_vacations` hängt bewusst nicht daran): den Reservierungs-Store reichen die beiden nur
  durch, wenn `reservations_enabled` an ist — ohne ihn pusht `run_calendar_reconcile` nur Urlaub. UI-Arbeit (Dialoge/Banner/Refresh) bleibt beim Aufrufer — `App`,
  für den Update-Check der `UpdateCoordinator` — und kommt als Callback.
- Tk-frei, keine Google-Imports auf Modulebene; `run_calendar_reconcile` kommt als normaler
  **Top-Level-Import aus `src.sync_runtime`**.

### SyncOrchestrator (`sync_orchestrator.py`)
Drive-Sync: manueller Sync, Tray-Sync, Pull-Callbacks, Status-Label, Quit-Push, Fehler-
Aufbereitung (`classify_sync_error`/`_friendly_sync_message`/`_show_sync_error` — auch von
Tests genutzt). Reine Formatier-Helfer `_status_view`/`_tray_toast` sind ohne Tk testbar.
- **Das Status-Label sagt, ob HEUTE gesynct wurde**, nicht bloß wann zuletzt: `_status_view`
  liefert `(Text, Farbe, Tooltip)` und vergibt das ✓ nur für den heutigen Tag — alles andere
  (älteres Datum, „noch nie", offene Konflikte) bekommt ⚠ in `STATUS_WARN`. Verglichen wird
  das **lokale** Datum über `time_utils.local_date_of_iso`, weil `last_pull_at` in UTC steht.
  Ein minütlicher `root.after`-Tick (`start_day_watch`/`poll_day_change`, Muster wie
  `ReminderScheduler`) zieht das über Mitternacht nach; er rendert nur bei echtem
  Datumswechsel neu. `App` startet ihn nach `attach_widgets` und stoppt ihn in allen drei
  Shutdown-Pfaden (Beenden, Entfernen, Skalierungs-Neustart).
- Header-Widgets per `attach_widgets(...)`; Tray **lazy** über `get_tray=lambda: App._tray`
  (einzige Quelle bleibt `App._tray`); `run_push_blocking` kommt aus `src.sync_runtime`
  (normaler Top-Level-Import).
- `App.on_sync_pull_success`/`on_sync_pull_error` bleiben als dünne Delegatoren (Public-API
  für `main.py`). `tray.stop()`/`root.destroy()` bleiben in `App._quit_with_sync_push`.

### UpdateBanner (`update_banner.py`)
Banner über dem Kalender (anzeigen/Download/ausblenden). `show_if_newer(release)` prüft nur
`dismissed_version` und zeigt ggf. an; Persistenz von `last_update_check_at` und Toast-vs.-
Banner-Routing liegen im `UpdateCoordinator` (`on_check_result` bzw.
`route_update_notification(...)`). Pack-Anker **lazy** über
`get_anchor=lambda: App._renderer.grid_container` (Grid existiert erst nach dem Build).
`on_resize` (= `App._renderer.repin_geometry`) wird in `_show`/`_dismiss` aufgerufen, damit
das fixe Fenster auf die geänderte Banner-Höhe nachzieht (sonst Footer abgeschnitten, margenheld/Zeiterfassung#92).
Der Banner fährt **keinen eigenen** Update-Ablauf (keine Statuszeile, keine
Fortschrittsanzeige): `_install_or_download` prüft `supports_self_update`
(einmalig in `__init__` ermittelt, wie im Updates-Tab) und delegiert bei
`True` per injiziertem `on_open_updates_tab` (= `App._open_settings(
initial_tab="updates")`) an den Einstellungsdialog — sonst bleibt es beim
Browser-Download aus `_open_download`. `open_settings_dialog(...,
initial_tab=...)` ist der dafür ergänzte, sonst unveränderte Default-Pfad
(`dialog.py`).

**Zweiter Banner-Zustand (Automatik-Schalter):**
`show_ready_to_install(release)` zeigt (oder aktualisiert) den Banner mit
„Update bereit — wird beim Beenden installiert" statt „Version X verfügbar" —
ohne Install-/Download-Button, es gibt nichts mehr zu klicken. Anders als
`show_if_newer` ignoriert er bewusst `dismissed_version` (ein bereits
geladenes, gleich automatisch installiertes Update ist wichtiger als eine
zuvor weggeklickte Verfügbarkeits-Meldung). Aufrufer ist ausschließlich
der `AutoUpdater` (`auto_update.py`, s.u.): der `UpdateCoordinator` reicht ihm
`show_ready_to_install` als `on_ready` hinein — der Banner importiert weder
`src.ui` noch `src.auto_update`, kein neuer Callback-Parameter am Banner.
`_show(release, ready_to_install)` ist die gemeinsame Bau-Methode beider
Zustände.

### UpdateCoordinator (`update_coordinator.py`)
Der Update-Lebenszyklus der App, seit R11 (Xveyn#123) eigene Komponente statt
rund 130 LOC in `App`. Gebaut wie `SyncOrchestrator` — Konstruktor-Injektion
`(settings, runner, banner, get_tray)`, `get_tray` **lazy** über
`lambda: App._tray`, kein Import von `src.ui` —, aber einen Schritt weiter:
**Tk-frei** und vollständig annotiert (Whitelist in
`test_type_annotations.py`). Den Banner baut `App` (er hängt an `root` und am
Renderer) und reicht ihn fertig herein; die Tray-Callbacks marshallt `App`
selbst per `root.after`.
- `start()` stößt den Start-Check an (`BackgroundTaskRunner.check_update`,
  Frequenz-Throttle dort); `on_check_result(release, newer)` schreibt
  `last_update_check_at`, routet über `route_update_notification` zu Toast oder
  Banner und löst `auto_updater.maybe_start` aus.
- `tray_check()` ist „Nach Updates suchen" aus dem Tray: übergeht den Throttle,
  meldet **immer** einen Toast, blockt den Doppelklick über
  `_update_check_running`.
- **Zwischenstand des Updates-Tabs (#579):** Start-Check
  (`BackgroundTaskRunner.check_update`), Tray-Check und der Check des Tabs
  schreiben nach einer **erfolgreichen** Prüfung `update_cache`
  (`updater.remember_check`: Release in der Form der GitHub-Antwort, Kanal,
  Changelog). Den Changelog laden sie im selben Worker nur, wenn er zur
  gebrauchten Version noch fehlt (`fetch_missing_changelog`); ein Fehler dabei
  kostet nur den Text, nie Toast oder Banner. Eine gescheiterte Prüfung lässt
  den Stand stehen. Aus dem Zwischenstand wird nie `persist` geschrieben und nie
  der stille Download angestoßen — das bleibt an einer echten Prüfung.
- `auto_updater` ist der `AutoUpdater` (R9), den der Coordinator selbst baut
  (`on_ready` = `banner.show_ready_to_install`); `App` reicht ihn an
  `open_settings_dialog`.
- `apply_pending_on_quit()` wendet ein vorbereitetes Update beim Beenden an.
  **Der Gurt davor bleibt in `App._quit_with_sync_push`**, direkt vor
  `root.destroy()`: die Zusage „nichts darf das Beenden aufhalten" gilt dem
  `destroy()`, und der gehört der App.
- Gebaut wird er — wie jede Komponente, die ein Tray-Callback referenziert —
  **vor** `_apply_tray_setting()`; `start()` läuft dagegen erst an der Stelle
  des früheren Start-Checks, damit die Reihenfolge der Start-Tasks gleich
  bleibt.

## Threading-Modell

Genau ein Muster: Hintergrundarbeit über `BackgroundTaskRunner.run(fn, on_done)`; jede
State-/Widget-Mutation aus einem Worker läuft über `App._marshal_to_ui` (legt den Callback in die
`UiQueue`, s. unten; gegen `TclError` abgesichert, falls das Fenster zwischenzeitlich zu ist). Keine direkten
`threading.Thread`-Aufrufe in `ui.py` **oder den Dialogen** mehr — auch `settings_dialog`
routet seine Worker seit Audit H5 über einen injizierten `BackgroundTaskRunner`
(`open_settings_dialog(..., runner=App._bg)`): Persistenz im Worker (überlebt
Dialog-Close), UI-Feedback im `winfo_exists`-geschützten `on_done`.

**`ui_queue.UiQueue` (Xveyn#244, Tk-frei)** ist die Übergabe vom Worker an den UI-Thread:
`put(fn)` legt den Callback in eine `queue.SimpleQueue` (thread-sicher), `start(root.after)`
läuft auf dem UI-Thread und leert sie alle `POLL_MS` (50 ms) per `drain()`; ein werfender
Callback wird geloggt und hält den Poll nicht an, scheitert der Scheduler (Tk zerstört), endet
der Poll leise. Grund: Worker dürfen `root.after` nicht aufrufen, solange die Mainloop nicht
läuft (`RuntimeError: main thread is not in main loop`) — die Queue kennt Tk nicht, nur der
Poll auf dem UI-Thread tut es. Der Preis ist bis zu 50 ms Latenz je Rückmeldung.

Ebenso routen `send_dialog`/`share_dialog`/`export_dialog` ihre blockierenden
Operationen (PDF-Erzeugung, `get_gmail_service` inkl. OAuth, `send_email`) über
den injizierten `runner` (Audit M10): der blockierende Kern liegt Tk-frei in
`send_task`/`share_task`/`export_task` (`perform_*`, getestet); die
Netz-Kerne teilen sich `mail_task.classify_mail_error`, `send_task` und
`share_task` nutzen für den SMTP-Kanal zusätzlich `smtp.classify_smtp_error`
(`smtp_dialog.do_test` ebenso, für den Verbindungstest). `on_done` macht das
`winfo_exists`-gegatete Feedback, Persistenz passiert im Worker (überlebt
Dialog-Close), der Primär-Button ist während des Laufs deaktiviert.
`send_task.perform_send` ist dabei ein **Dispatcher** über drei Kanaltypen
(Gmail + n konfigurierte SMTP-Konten + n ausgewählte Webhooks): jeder Kanal
läuft unabhängig, ein Fehler in einem bricht die übrigen nicht ab, und der
Dispatcher liefert pro Kanal genau ein Result-Dict statt selbst zu werfen
(Vertrag wie die einzelnen Kanäle, `webhook.deliver` eingeschlossen). Der
Schlüsselbund-Zugriff für ein SMTP-Passwort passiert dabei **immer im
Worker**, nie im Tk-Callback, und immer hinter dem 30-s-Watchdog aus
`keyring_store.py` — sonst könnte ein hängender `keyring`-Call auf Linux den
gesamten Sendevorgang blockieren, ohne dass `on_done` je feuert. `get_secret`
liefert `None`, wenn sich nicht ermitteln ließ, ob ein Passwort existiert
(Timeout/Fehler ohne lokale Fallback-Kopie) — alle drei Aufrufer (`send_task`,
`share_task`, `smtp_dialog.do_test`) melden das als eigenen Fehlerfall statt
sich mit leerem Passwort anzumelden.

**Datenschicht-Locking (Audit H1/H2/M1):** Sechs Stores
(`storage`/`settings`/`conflicts_store`/`reservations`/`vacations`/`sick`) teilen
sich einen in `main._start` erzeugten `RLock` (Konstruktor-Param `lock=`; ohne
Injektion legt jeder Store einen eigenen an — Tests bleiben unverändert); alle übrigen
(`webhook_store`, `smtp_store` und die gerätelokalen `mobile_*`-Stores: Geräte, Schlüssel,
Relay- und Box-Geheimnisse, Box-Cursor) bringen bewusst ihren eigenen mit (s. „Daten- &
Persistenz-Schicht" unten). Die Sync-Flows
(`run_pull_in_background`/`run_push_blocking`/`run_compaction_blocking`, alle in `sync_runtime.py`/
`reconcile_reservations`) klammern Snapshot→Merge→Apply mit diesem `data_lock`
— **nie über Netzwerk-Calls**. Ein separater plain `threading.Lock`
(`sync_guard`) serialisiert alle Drive-Sync-Einstiege (Startup-Pull, Manual-,
Tray-, Quit-Push, Kompaktierung): non-blocking-skip mit
`{"skipped": True}`-Result, nur der Quit-Push wartet (`guard_timeout=5`).
Acquired UND released wird der Guard im innersten Worker-Thread (`finally`,
nach der letzten Store-Mutation) — nie in UI-Callbacks, nie beim Join-Timeout;
er MUSS plain `Lock` bleiben (cross-thread release). Neue Sync-Einstiege
müssen beide Locks respektieren. Design:
`docs/superpowers/specs/2026-07-04-datenschicht-threadsicherheit-design.md`.

Dass der `data_lock` nicht über die Netzwerk-Calls reicht, lässt im Push ein
TOCTOU-Fenster zwischen `drive.download` und `drive.upload` offen: ein zweites
Gerät kann dazwischen hochladen, unser Upload überschreibt dessen Stand. Das
ist ein **bewusst akzeptierter Trade-off** (Audit M2, Xveyn/Zeiterfassung#46),
kein offener Punkt — File-level Optimistic Locking, ein `version`-basiertes
Retry-on-conflict und Drive Content Restrictions sind geprüft und verworfen.
Begründung und die Grenze der LWW-Heilung stehen im Docstring von
`drive.py::upload`; wer das Fenster erneut angehen will, fängt dort an.

**Der API-Server ist ein zweiter erlaubter Thread-Ort** (`api_server.py`), wie der
Accept-Loop in `single_instance`: ein eigener Daemon-Thread, der nie ein Widget
berührt. Seine Routen holen Daten ausschließlich über die Store-Methoden (die den
`data_lock` selbst nehmen). Schreibende Routen führen Prüfen →
Konfliktcheck → Speichern unter demselben `data_lock` aus und rufen die UI nur über
`App._marshal_to_ui` (`ctx.on_change`, nach dem Lock). `App._quit_with_sync_push` stoppt die API
VOR dem finalen Push, damit nach dem Snapshot keine Route mehr schreibt.

Ein kurzlebiger Nebenfaden liegt ebenfalls außerhalb des Runners: `MobileKeyStore.request_load`
startet je fehlendem Geräteschlüssel einen Daemon-Thread `mobile-keys-load`, der ihn aus dem
Schlüsselbund nachlädt (gedrosselt, `LOAD_RETRY_SECONDS`). `wait_idle` wartet nicht auf ihn; er
fasst nur den Speicher-Cache von `mobile_keys` an.

**Ein dritter Thread-Ort neben dem Accept-Loop in `single_instance` und dem API-Server** ist die WebSocket-Verbindung zum Relay (`relay_link.py`, Handy-Abgleich über die Box): je Box ein Leser-Thread (`relay-box-<marke>`) und für alle Boxen **ein** Arbeits-Thread (`relay-worker`), der `relay_adapter.RelayAdapter.process` über den Handler des Dienstes (`relay_service`) nacheinander ruft; dazu kurzlebige `relay-close`-Threads, damit niemand auf einen Close-Handshake wartet. Der Leser ruft nie Handler, `on_idle` oder Cursor — ein Abgleich dauert Sekunden, der Heartbeat darf nicht warten. Die Threads liegen wie der API-Server **außerhalb** von `BackgroundTaskRunner`; `wait_idle` wartet nicht auf sie, `RelayService.shutdown()` (an denselben drei Stellen wie `MobileService.shutdown()`) schließt die Sockets und wartet höchstens `LinkTiming.join_s`. Alle Regeln (Sperren, Reihenfolge, Heartbeat, Backoff) stehen im nächsten Absatz. Design: `docs/superpowers/specs/2026-11-02-ios-relay-abgleich-design.md`, Abschnitt „Desktop“.

**Regeln der Relay-Verbindung** (die eine Stelle dafür; die Modul-Docstrings von `relay_link`/`relay_service` verweisen hierher):

- *Leser je Box* (`relay-box-<marke>`, Daemon): verbindet mit `connect(secret, have)` (`have` aus dem Cursor), liest mit `recv(timeout=heartbeat_s)`, sendet bei Stille den Text `ping` und wartet dann höchstens `pong_wait_s` auf irgendeine Nachricht (sonst gilt die Verbindung als tot, neu verbinden). Ein `slot` landet im Slot seiner Box (je Box höchstens ein wartendes `(ver, payload)`, „neuester gewinnt“: ein noch nicht begonnenes älteres fällt weg); `ok` und Text werden ignoriert.
- *Ein Arbeits-Thread* (`relay-worker`, im Konstruktor gestartet) holt die Slots reihum ab, rückt **vorher** den Cursor vor (`cursor.advance` unter `_cond` zusammen mit dem Abholen, damit ein gleichzeitiges `wiped` nie von einem alten `ver` überschrieben wird) und ruft `handler(secret, payload)` — nacheinander, nie gleichzeitig; alle `idle_tick_s` ruft er `on_idle`. Ein werfender Handler oder `on_idle` beendet ihn nicht (nur der Typ ins Log).
- *`put`* darf aus jedem Thread kommen und wirft nie. Gesendet wird unter der Sendesperre der Box, die auch der Heartbeat nimmt (nie zwei Schreiber auf einem Socket). Hängt das Senden an einem toten Netz, bricht der Sende-Wächter des Sockets ab (`ws_client.SEND_TIMEOUT_S`): `put` liefert `False`, der Leser sieht `SocketClosed` und verbindet über den Backoff neu.
- *`set_boxes`, `states`, `shutdown`* dürfen aus jedem Thread kommen. `set_boxes` blockiert nicht: es startet fehlende Leser und schließt die Sockets entfernter Boxen auf `relay-close`-Threads. Wird ein Geheimnis entfernt und wieder genannt, solange alte Leser noch laufen (etwa in einem hängenden `connect`), wartet der neue, bis **alle** beim Anlegen laufenden Leser dieses Geheimnisses beendet sind (`_live`; ein Leser verlässt die Menge erst an seinem Ende), und eine spät geöffnete Verbindung eines alten wird verworfen — sonst verdrängte sie die neue (`replaced`).
- *`shutdown`* schließt alle Sockets auf `relay-close`-Threads (weckt ein wartendes `recv` und ein hängendes `send`), setzt die Stopp-Ereignisse (weckt jeden Backoff) und wartet insgesamt höchstens `join_s` auf alle Threads samt Schließern. Ein hängendes `connect`/`close` oder ein langsamer Handler halten es nicht auf, `on_idle` läuft danach nicht mehr; aus dem Handler gerufen wartet es nicht auf den eigenen Thread.
- Gewartet wird nur über `Event.wait`/`Condition.wait` (mit Frist oder geweckt per `notify_all` bei jedem Stopp und Leser-Ende), nie über `sleep`. `_cond` schützt Boxen, Zustände und Slots und wird nie über `connect`, `recv`, `send`, Handler oder `on_idle` gehalten; Reihenfolge `_cond` vor der Sperre des Cursors.
- *Schließcodes:* `1000 replaced` ⇒ kein Neuverbinden (Zustand `replaced`; erst `set_boxes` ohne und danach wieder mit dem Geheimnis startet die Box neu), `1000 wiped` ⇒ Cursor auf 0 (`cursor.reset`) und neu verbinden, `1008` ⇒ mindestens `throttled_wait_s`, alles andere ⇒ Backoff (nach einer gelungenen Verbindung wieder ab der ersten Stufe).
- *Geheimnis:* nie in Log, Thread-Name oder Statusfeld (`states` ist intern, der Dienst übersetzt in Geräte-IDs). Logs nennen `short_mark` und von Ausnahmen nur den Typ bzw. `ConnectFailed.kind`, nie den Text. Eine Box warnt höchstens einmal je Ausfall und erst, wenn sie `LinkTiming.warn_after_s` (30 s) am Stück getrennt ist; endgültige Absagen des Relays (`1003`, `1008`, `1009`) sofort. Grund: die Sockets brechen im Alltag rund zwei Mal am Tag je Box ohne Close-Frame ab (Cloudflare beendet Durable Objects laut Doku gelegentlich, etwa bei Updates der Laufzeit, und trennt dabei auch hibernierte WebSockets), das Neuverbinden dauert Sekunden. Ein Ausfall endet erst, wenn sich eine Verbindung bewährt hat (etwas empfangen oder `warn_after_s` gehalten, ohne am Heartbeat zu scheitern) — eine flatternde Verbindung warnt also. Steht die Verbindung wieder, nennt eine Info-Zeile Dauer und ersten Grund des Ausfalls; jeder andere Fehlversuch nur auf DEBUG.
- *Welche Boxen der Dienst verbindet* (`RelayService._wanted`): bei `mobile_enabled` aus, beim Beenden (`context.closing()`) oder nach `shutdown` keine; sonst die gebundenen (auch die eines am Desktop widerrufenen Geräts in seiner Frist, #611), das offene nur bei aktiver Kopplungssitzung (`PairingSession.is_active`) und die ungebundenen Reste (das Handy benutzt sie schon).
- *Das offene Geheimnis:* ein `pending` nach einem Neustart ist verwaist (der Code lebte nur im Speicher) und wird beim ersten `apply` mit eingeschalteter Handy-Erfassung abgeräumt; `close_pairing` (Dialog zu) und `_on_idle` (fängt den stillen Ablauf des Codes) räumen ein `pending` ohne aktive Sitzung ebenso ab. Abgeräumt heißt: `clear_pending`, `set_boxes` (erst trennen — sonst bekäme der noch verbundene Leser `wiped` und verbände sich neu), Cursor verwerfen, dann `delete_box`. Eine Koppel-Anfrage bindet im Arbeits-Thread über `bind(id, expected=<Box der Anfrage>)`; ein zwischendurch neu geöffnetes Pairing bleibt so unangetastet. Koppelt ein Gerät erneut, wird seine alte Box nach dem Lock am Relay gelöscht und ihr Cursor verworfen (sonst läge sie bis zur Selbstreinigung, 14 Tage, verwaist dort). Koppelt es **im WLAN** neu (#653), benutzt das Handy keine Box mehr: `release_after_lan_pairing` (über `MobileService.set_lan_pair_hook`, nur ohne `ApiRequest.via_relay`) liest ohne Sperre, welche Geheimnisse dem Gerät gehören (gebundene Box, ungebundener Rest), und löst im Worker unter `_pair_lock`, was davon das Gerät dann noch hält, auch einen inzwischen gebundenen Rest (eine über den Relay neu gebundene Box bleibt); danach trennen, Cursor verwerfen, am Relay löschen. Ein Koppeln über den Relay ruft den Hook nie: dort ersetzt das Binden die alte Box selbst. Gelöst wird nur zu diesem Anlass; scheitert das Schreiben, bleibt die Box verbunden (Grenze: `docs/known-limitations.md`).
- *Gescheitertes `bind`* (`OSError`, `MobileBoxReadOnly`): das Gerät ist gekoppelt, die Box noch `pending`. `(id, Geheimnis)` wird ein ungebundener Rest im Speicher: verbunden, von keinem Aufräumen gelöscht, in jedem `_on_idle` und vor jedem `open_pairing` erneut gebunden. Solange einer besteht, lehnt `open_pairing` ab (ein neues `open_pending` verdrängte ihn, und er ließe sich nie mehr binden) und schließt dabei keine Sitzung, die es nicht selbst geöffnet hat (sie gehört dann dem LAN-Koppeldialog).
- *Threads des Dienstes:* `apply` im UI-Thread, die Arbeit im Worker (`run`); `open_pairing`, `close_pairing` und `forget_devices` im Worker; `release_after_lan_pairing` im Server-Thread der Kopplung (liest nur Speicher, das Lösen läuft im Worker: eine Relay-Kopplung kann `_pair_lock` halten); `states_by_device` liest nur Speicher. `_handle` und `_on_idle` ruft der Link aus seinem einen Arbeits-Thread, nur dort läuft `RelayAdapter.process` (ein Adapter je Dienst-Instanz). `_on_idle` tut bei ausgeschalteter Handy-Erfassung nichts; eine Koppel-Anfrage, die beim Beenden/Entfernen schon lief, bindet und antwortet nicht mehr (`mobile_box.json` würde sonst nach dem Entfernen neu geschrieben).
- *`_pair_lock`* serialisiert „Koppel-Anfrage verarbeiten und binden“ gegen jedes Öffnen, Schließen und Abräumen des offenen Geheimnisses: der Code kann ablaufen und der Dialog schließen, während eine Anfrage läuft — geräumt wird erst nach dem Binden. **Schnappschuss und `set_boxes` sind eine Einheit unter ihm** (`_sync_boxes_locked`): sonst läse ein Thread `pending == P`, ein Binden machte P zur gebundenen Box, und das veraltete `set_boxes` trennte P — die Antwort der Kopplung ginge verloren. Unter ihm laufen Store-Aufrufe (Datei), nie ein Netzaufruf (`delete_box`, `put`). Sperrreihenfolge: `_pair_lock` → (`devices_lock` → `sync_guard` → `data_lock` in `RelayAdapter.process`) bzw. Store-Lock, `PairingSession`-Lock, `RelayLink._cond`. Keiner davon wird gehalten, während etwas den Dienst ruft: der Link ruft Handler und `on_idle` ohne `_cond`, `MobileService` ruft `forget_devices` erst nach der Gerätesperre, `shutdown` nimmt `_pair_lock` nicht und blockiert höchstens `LinkTiming.join_s`.

**Urlaub reist als Snapshot, nicht als Store.** `send_task.perform_send` und
`export_task.perform_export_pdf` bekommen `vacation_days` als fertiges
`{ISO: minutes}`-Dict, das der Dialog-Thread über
`VacationStore.day_minutes()` gezogen hat. Die Worker greifen nie selbst auf
den Store zu — dieselbe Regel wie beim Entries-Snapshot.

Der Snapshot ist dabei **nicht** der endgültige Wert: `report.generate_report`,
`report.generate_pdf` und `webhook.build_json_payload` schicken ihn jeweils
noch durch `absence.cap_by_worktime`, das die Urlaubsminuten eines Tages um
die dort erfasste Ist-Zeit kappt (Xveyn#97, Begründung in der Wurzel-CLAUDE.md
unter „Urlaub"). Gekappt wird erst dort, weil erst dort feststeht, auf welchen
Zeitraum und welche Kategorien der Bericht gefiltert ist.

**Krankheit reist ebenso, aber als `sick_days=None | dict`.** `None` heißt
„Häkchen aus“ (Bericht und Webhook bitgleich zu vorher), ein Dict (auch `{}`)
„ausweisen“. Der Dialog-Thread zieht es über `period_picker.report_sick_days`
(`SickStore.day_minutes()` durch denselben Wochentags-Filter wie den Urlaub,
ohne Häkchen gar nicht) und reicht es an `perform_send`,
`perform_export_pdf` und (für die Mail-HTML) `generate_report`. Ob `None` den
reinen Urlaubs-Weg nimmt oder der Schnitt gilt, entscheidet überall
`absence.cut_for_output`: in Bericht, Webhook, der Vorschau des Zeitraum-Pickers
(`period_picker.absence_preview`) und der Leer-Prüfung
`send_dialog.period_has_no_content`. Die Leer-Prüfung urteilt wie der Bericht
über das Ergebnis des Schnitts (ein Urlaubstag unter einem Krankheitstag ohne
Minuten ist kein Inhalt).

## Daten- & Persistenz-Schicht

- `json_store.py` — **die gemeinsame Mechanik, und der einzige Ort für zwei Regeln** (R2):
  `atomic_write_json(path, obj)` (eigene Temp-Datei je Aufruf über `mkstemp` → `flush`+`fsync`
  → `os.replace` → unter POSIX `fsync` aufs Verzeichnis; bei **jedem** Fehler, auch schon im
  `json.dump`, Temp-Datei weg und Fehler weiterreichen = **N1**) und
  `load_json_or_quarantine(path)` → Objekt oder `None`, wobei eine unparsebare Datei nach
  `<name>.corrupt-<stamp>` verschoben und geloggt wird (**N4**); `quarantine_corrupt(path, reason)`
  nimmt einen Grund für die Logzeile, `backup_corrupt(path, reason)` kopiert statt zu verschieben (für
  Dateien, die gleich repariert werden; eine schon vorhandene Sicherung mit gleichem Inhalt wird
  wiederverwendet, damit ein nicht zurückschreibbarer Stand nicht bei jedem Start eine Kopie anlegt).
  **Reparatur beim Laden (#486):** `LoadRepair(path)` ist die eine Stelle für „erst sichern, dann den
  reparierten Stand zurückschreiben“: `load_object()` lädt und legt eine unbrauchbare Datei
  (unparsebar, Top-Level kein Objekt) in Quarantäne — mit Hinweis, denn der Store startet dann leer.
  `heal(problems, write)` sichert über `backup_corrupt` und schreibt erst danach; scheitert die
  Sicherung, wird nicht geschrieben (der Stand gilt nur im Speicher). **Jeder Schreibweg des Stores
  läuft über `write(do_write)`**: es holt die fehlende Sicherung vorher nach und lässt sie offen, bis
  sie gelungen oder die Datei tatsächlich überschrieben ist (scheitert auch das Schreiben, versucht es
  der nächste Schreibvorgang erneut); dass ohne Sicherung geschrieben wird, steht einmal im Log. Ein
  Schreibfehler beim Zurückschreiben hält den Start nicht auf. `notice` ist ein
  `RepairNotice(problems, backup_path)`. Dazu `has_surrogate`/
  `scrub_surrogates` (ein Lone Surrogate lädt, lässt sich aber nicht als UTF-8 schreiben) und
  `same_json` (Vergleich wie in der Datei: `30.0` ≠ `30`, `true` ≠ `1`). `LoadRepair` nutzen `storage`,
  `reservations`, `vacations` und `sick_days`. Die beiden Grundfunktionen nutzen `storage`,
  `reservations`, `conflicts_store`, `vacations`, `sick_days`, `mobile_store`, `mobile_box_cursor` (beide Helfer),
  `settings` (nur der Schreib-Helfer) sowie `mobile_keys`,
  `mobile_relay_store` und `mobile_box_store` (nur der Lese-Helfer; geschrieben wird dort gehärtet
  über `secure_file.write_secret_json`).
  Wer einen neuen JSON-Store baut, nimmt diese beiden Funktionen — nicht die Mechanik
  erneut abschreiben.
  **Bewusst eigen geblieben:** `settings._quarantine_corrupt` und
  `webhook_store._quarantine` (beide greifen auch bei nicht-Dict-Toplevel, tragen einen
  Grund in der Meldung und **schlucken** einen gescheiterten Rename, damit der Start
  weiterläuft; `webhook_store` schwärzt danach die Secret-Felder der Kopie, #604);
  `sync_journal._atomic_write_json` (schreibt über `tempfile.mkstemp` und ist
  die Crash-Recovery-Schicht selbst); die Secret-Schreiber `webhook_store`/`smtp_store`/
  `oauth_utils`/`single_instance` (brauchen zusätzlich ACL-Härtung + Rename-Retry, s.
  `secure_file.py`).
- `storage.py` — Ist-Zeiten (JSON, Schlüssel = ISO-Datum). `save`/`delete`/`save_many`/
  `apply_merge` **rollen den Speicher zurück**, wenn das Schreiben auf die Platte scheitert:
  sonst läuft der Speicher dem Stand der Platte voraus, ein Retry hält den Tag für gespeichert
  (die API-Idempotenz-Abkürzung), und jeder spätere Save schriebe den ungeschriebenen Stand
  unbemerkt mit. Sie stempeln mit „jetzt“, mindestens aber eine Sekunde über dem bisherigen Stand des Tages,
  solange der höchstens 15 Minuten voraus ist (`_change_stamp`, `MAX_CLOCK_LEAD`): bei nachgehender Uhr verlöre die
  spätere Änderung sonst gegen die frühere eines anderen Geräts. `sync.resolve_conflict` übernimmt den geschriebenen
  Stempel als `resolved_at`, beide müssen gleich sein.
  **Beschädigte Dateien** (Handbearbeitung, ein fremdes Sync-Doc): `_load` quarantäniert ein
  Top-Level, das kein Objekt ist, wie unparsebar und startet leer; Einträge ohne Objektform und
  Slot-Listen mit Nicht-Objekten werden nach einer Sicherung (`json_store.backup_corrupt`,
  `<datei>.corrupt-<stamp>`) repariert und zurückgeschrieben — scheitert die Sicherung, wird
  nicht geschrieben; der nächste Schreibvorgang holt die Sicherung nach, bevor er die Datei
  überschreibt (`json_store.LoadRepair.write`), und sagt im Log „ohne Sicherung“, wenn auch das
  scheitert. Es bleiben die neuesten `json_store.KEEP_BACKUPS` (5) Sicherungen je Datei; zwei
  Vorfälle in derselben Sekunde bekommen verschiedene Namen (`-1`, `-2`). Eine Reparatur
  hinterlässt `Storage.repair_notice` (`json_store.RepairNotice(problems, backup_path)`); `App._notify_repairs`
  zeigt die Hinweise aller vier Stores (Ist-Zeiten, Reservierungen, Urlaub, Krankheit) einmal beim Start
  gemeinsam (Dialog bei sichtbarem Fenster, Tray-Toast bei `--minimized`, sonst Log;
  Texte aus `repair_notice.py`, #242, #486). Dieselbe Reparatur
  (`_repair_entry_values`, #254) deckt, was Merge und Schreiben sprengt: `modified_at`/`device_id` ohne Text → `""` (ein `None` wirft in
  `sync._merge_one` einen `TypeError`), `deleted` nur als echtes `True`, Lone Surrogate werden
  aus Texten entfernt (ein Tag mit Surrogat im Schlüssel entfällt), weil sich ein Surrogat nicht
  als UTF-8 schreiben lässt. Sonstige Wertfehler bleiben roh (der Sync soll keine spontane Änderung sehen) und
  werden an der Lese-Grenze bereinigt: `sanitize_slot` in `_user_shape` macht aus jedem Slot
  `start`/`end` Text-oder-`None`, `kategorie` Text, `pause` eine ganze Zahl 0–1440 (sonst 0).
  Alle Leser (UI, Berichte, API) gehen über `get`/`get_all` und sehen die vier Felder eines Slots (plus `notiz`, s. u.)
  bereinigt; **beliebiger Text** in `start`/`end`/`kategorie` und mitgeführte **Zusatzschlüssel**
  passieren dagegen weiter (`sanitize_slot` behält sie). Wer ein festes Format ausgibt, projiziert
  selbst auf die vier Felder plus `notiz` (`webhook._project_slots`: nur wenn nicht leer, `api_routes._wire_slots`: immer).
  `get_all_raw` bleibt das Original für den Sync. `sync.validate_remote_doc` lehnt Slot-Listen
  mit Nicht-Objekten ab.
  **Slot-Notizen (Xveyn#519; Format und Begründung: Wurzel-`CLAUDE.md`, `slot_notes.py`):** die
  Lese-/Schreibgrenze liegt hier. `get`/`get_all` liefern jeden Slot in App-Form, `notiz` nur wenn
  nicht leer, aus `notes` des Tages; ein roh im Slot stehendes `notiz` wird verworfen (einzige
  Quelle ist `notes`). `save`/`save_many` nehmen `notiz` aus den Slots und schreiben `notes` nur,
  wenn der Tag Notizen hat oder der überschriebene Stand den Schlüssel trug, auch ein Tombstone
  (Notizen vererbt ein Tombstone nie); `delete` schreibt `notes: {}` in den Tombstone, wenn der
  gelöschte Stand den Schlüssel trug, sonst den Tombstone aus vier Schlüsseln. Ein Slot ohne
  Schlüssel `notiz` erbt die Notiz des bisherigen Slots mit gleicher Startzeit (ein Schreiber, der
  Notizen nicht kennt, löscht keine; Vorbild `reservations.inherit_pause`), ein Slot mit Schlüssel
  (auch `""`) gilt wie angegeben. `save`/`delete` nehmen `notes_known`: dann schreiben sie den
  Schlüssel auch ohne Vorgänger, der ihn trug (einziger Aufrufer `sync.resolve_conflict`, Regel dort);
  ohne das Argument bleiben Verhalten und Bytes wie beschrieben, `save_many` kennt es nicht.
  `get_all_raw`/`apply_merge` bleiben Rohformat für den Sync.
  `reservations.py` — Reservierungen
  (zukünftige Soll-Zeiten, eigenes Konzept). `save`/`delete` stempeln mit „jetzt“, mindestens aber eine Sekunde
  über dem bisherigen Stand des Tages (`_change_stamp`, #641, wie am Handy, #565): trägt der Tag einen
  Stempel in der Zukunft (eine Uhr ging vor), verlöre die Änderung sonst im Kalender-Abgleich gegen seinen Termin.
  Einen Tag mit Slots, aber ohne Termin im Kalender, verwirft der Abgleich nur, wenn einer seiner Slots schon eine
  Termin-ID trägt und sein Stempel nicht über dem letzten Abgleich liegt (`reservations_sync._merge_one_date`, Fall 4,
  #657): ohne ID kennt er keinen Termin, der dort gelöscht worden sein könnte, und lief der letzte Abgleich mit
  vorgehender Uhr, läge sonst jede neue Reservierung unter dem Watermark. Dieselbe Regel gilt je Slot (Fall 5): fehlt
  der Termin eines schon übertragenen Slots, während ein anderer Slot des Tages seinen findet, entfällt der Slot, wenn
  der Tag seit dem letzten Abgleich unverändert ist; sonst wird der Termin neu angelegt. Ohne sie legte ein Gerät den
  Termin eines gelöschten Slots neu an, das andere löschte ihn wieder, endlos. Ein in Google auf einen anderen Tag
  verschobener Termin zieht mit um, auch wenn der neue Tag lokal neuer ist (`_moved_event_ids`).
  `settings.py` — Einstellungen mit Defaults. `set_synced` stempelt nur einen geänderten Wert (oder einen vom Standard
  abweichenden ohne Stempel): der Dialog speichert alle Werte eines Tabs, und ein neuer Stempel ohne Änderung überschriebe
  still die neuere Änderung eines anderen Geräts. `sync.resolve_conflict` stempelt immer (`restamp=True`), ebenso der
  Kategorien-Dialog (`store_categories`): Liste und Zeiten gehören zusammen.
  **Beschädigte Dateien der übrigen drei Stores (#486)** reparieren `ReservationStore`, `VacationStore`
  und `SickStore` beim Laden über denselben `LoadRepair` (Sicherung, Zurückschreiben, Hinweis; eine
  unbrauchbare Datei kommt in Quarantäne). Anders als bei `Storage` werden die Werte schon
  beim Laden repariert, nicht an einer Lese-Grenze: Reservierungen und Urlaub reisen nicht per
  Drive-Sync, und ein Krankheitstag war schon vorher nur bereinigt im Speicher (`clean_section`).
  Reservierungen und Urlaub gelten nur in den Jahren 2000–2100 (`time_utils.is_app_day`, dieselbe Grenze wie die
  lokale API): der Kalender rechnet mit Jahr 1 oder 9999 über den Rand. Bei Krankheitstagen prüft der Store
  nur den echten Kalendertag (`is_iso_day`), nicht das Jahr.
  *Reservierungen:* ein Tag ohne Objektform oder Datum entfällt, ebenso ein Slot ohne lesbare Zeiten
  (`time_utils.parse_time`; der Kalender-Abgleich rechnet `int()` darüber), ein Slot ohne Kalendertermin
  mit Ende nicht nach Beginn (#623; mit Termin kürzt ihn `time_utils.clip_to_day` wie `gcal.parse_event`
  beim Import, sonst löschte der Abgleich den Termin) und ein lebender Tag, dem
  dadurch kein Slot bleibt (er wäre markiert, aber nicht löschbar, und der Abgleich löschte seine
  Termine; ohne ihn übernimmt der Abgleich sie). Ein lebender Tag, der schon ohne Slots gespeichert war,
  bleibt. Übrige Slotfelder falschen Typs werden zu ihrem Leerwert, fehlende bleiben fehlend (eine
  Datei vor #455 kennt `pause` nicht, das ist keine Reparatur). `modified_at` ohne gültigen Stempel
  (`time_utils.is_utc_stamp`): trägt ein Slot einen Kalendertermin, `reservations.UNKNOWN_STAMP`
  (1970, der Termin trägt den Stand und eine dort neuere Änderung gewinnt), sonst `last_calendar_sync_at`
  plus 1 s (`reservations._repair_stamp`, #622: `main.py` übergibt den Wert als `calendar_watermark`;
  ein reparierter Tombstone schlägt so noch seinen Termin, eine seither gemachte Handy-Änderung gewinnt, `""` ergibt `UNKNOWN_STAMP`, ohne Angabe oder bei
  unbrauchbarem Wert die Reparaturzeit) —
  nicht `""`, das gälte beim nächsten Laden wieder als Schaden. Aus demselben Grund übernimmt `_adopt_remote`
  für einen Termin ohne gültige Property `modified_at` `UNKNOWN_STAMP`.
  *Urlaub:* eine Periode ohne Objektform oder gültigen Zeitraum (`from` ≤ `to`, lebend auch `days` als
  Objekt) entfällt. Trug sie einen Kalendertermin, bleibt ein Tombstone mit `keep_event: true`
  (`vacations._event_marker`, #621): `plan_vacation_sync`, das sonst jeden App-Termin ohne lebende
  Periode löscht, lässt den Termin stehen, bis ein lebender Urlaub seinen Zeitraum berührt; ist der
  Termin weg, verschwindet der Merker, und `purge_vacation_events` löscht beide. `days` deckt danach
  genau `from`–`to` ab (#623), unbrauchbare und fehlende Tagesminuten werden 0 (der Hinweis nennt ihre
  Zahl); fehlende Pflichtfelder werden gefüllt (`apply_reconciled` verlangt sie),
  `modified_at` ohne gültigen Stempel wird die Reparaturzeit (der Push ist einseitig).
  *Beide:* `deleted` wird ein echter Wahrheitswert mit derselben Bedeutung: jeder wahre Wert löschte
  schon vorher (die Leser fragen `get("deleted")`), ein gelöschter Tag lebt nicht wieder auf.
  *Krankheit:* `clean_section` verwirft, dazu kommen Sicherung, Zurückschreiben und Hinweis (nur die
  Anzahl, nie ein Datum); ein Lone Surrogate im Gerät macht den Datensatz unbrauchbar —
  `clean_record` gilt auch für Drive-Sync und Handy-Abgleich, ein solcher Datensatz käme sonst über
  den Sync in die Datei.
  Werte, die falsch, aber für keinen Leser schädlich sind, bleiben unangetastet. Was das für Nutzer
  heißt (gekürzte Termine, ungeprüfte Fachregeln, gescheiterte Quarantäne):
  `docs/known-limitations.md`, „Beschädigte oder fremde Daten (lokale Stores)“.
- `conflicts_store.py` — lokale Sync-Konfliktliste. `category_defaults.py` — Logik der
  Per-Kategorie-Standardzeiten (`category_times`, `resolve_slot_defaults`); `default_times.py` — die
  Darstellung der globalen Standardzeiten (Allgemein/Tageweise), beide Tk-frei.
- `webhook_store.py` — gerätelokaler Store der Webhook-Konfiguration
  (`webhooks.json`). Bekommt bewusst **nicht** den geteilten `data_lock` aus
  dem „Datenschicht-Locking"-Absatz oben, sondern legt sich einen eigenen an
  (`main.py` instanziiert ihn ohne `lock=`): Webhooks nehmen an keinem
  Sync-Flow teil (kein Snapshot→Merge→Apply, kein Journal, kein Feld im
  Sync-Doc), es gibt also keine übergreifende Invariante mitzuziehen — und den
  Lock trotzdem zu teilen hätte einen realen Preis, weil `save`/`delete` ihn
  über den `icacls`-Subprozess (bis 15 s + Retries) halten und damit jeden
  anderen Store blockierten. Details/Tests: `tests/test_store_locking.py`.
  Enthält Konfiguration **und** Secrets, wird deshalb wie `token.json`
  gehärtet geschrieben (`secure_file.write_secret_json`, s.u.) und steht
  **nicht** im Sync-Doc.

  `smtp_store.py` — gerätelokaler Store der SMTP-Konten (`smtp.json`).
  Bringt aus derselben Begründung wie `WebhookStore` einen eigenen Lock mit
  (kein Sync-Flow, `save`/`delete` halten ihren Lock über den
  `icacls`-Subprozess) statt den geteilten `data_lock` zu nutzen. Enthält
  Konfiguration, aber **nicht** das Passwort — das liegt im Schlüsselbund
  (`keyring_store.py`) oder, nur als Fallback, im Klartext in `smtp.json`
  selbst; auch dann wird die Datei gehärtet geschrieben.

  `mobile_store.py` — gerätelokaler Store der gekoppelten Handys (`mobile_devices.json`,
  #221), Mechanik und eigener Lock wie `smtp_store`; nichts davon im Sync-Doc oder Share-Doc.
  Die Datei trägt von jedem Gerätetoken nur den **SHA-256-Hash** (256 Bit Zufall, nicht
  umkehrbar), deshalb schreibt der Store über `json_store.atomic_write_json` und nicht über den
  gehärteten Pfad der Secret-Dateien (kein `icacls`-Aufruf bei jedem Abgleich); sie steht trotzdem
  in `removal.CREDENTIAL_FILES`, `installer.iss` und `.gitignore`. Defekte Datensätze werden
  übersprungen (im Log nur `id` und Name, nie Hashes), eine kaputte Datei wird quarantäniert,
  eine neuere `schema_version` oder ein Lesefehler macht den Store read-only
  (`MobileStoreReadOnly`, die Datei bleibt unberührt), ein Schreibfehler rollt den Speicher
  zurück. Der Datensatz trägt auch `last_seq`, den höchsten gesehenen Anfragezähler (Replay-Schutz,
  #249; fehlt er in einer älteren Datei, gilt 0), und nach einem Widerruf am Desktop ohne „Handy verloren“
  `box_grace_until` (#611, additiv: ein neuer Wert in `revoked_by` ließe ältere Versionen den Datensatz verwerfen). `mobile_pairing.py` hält die Regeln dazu, rein
  und ohne I/O: der Kopplungscode (`PairingSession`: 28 Zeichen aus 31 ≈139 Bit, 5 Minuten, einmal
  einlösbar, **ohne Sperre** (eine Sperre wäre nur ein DoS-Hebel für Fremde im WLAN), nur im Hauptspeicher; `try_open` **benutzt** den Code
  als Schlüsselmaterial, statt ihn zu vergleichen — er steht nie im Netz) und das Gerätetoken (`issue_device`/`renew`/`revoke`/
  `authenticate`: 30 Tage ab der letzten Nutzung, ein erneuertes Token lässt das alte weiter gelten, bis
  die nächste Erneuerung es ersetzt (höchstens 7 Tage ab der ersten Erneuerung, #253 — eine verlorene Antwort sperrt
  das Handy auch dann nicht aus, wenn der nächste Abgleich erst Stunden später kommt); ein widerrufener Datensatz bleibt erhalten, damit die Antwort `token_revoked` lauten
  kann; `pair_count` zählt jedes Koppeln hoch, nie einen Abgleich — daran erkennt der Koppel-Dialog ein
  Ersetzen). Geräte-ID, Name und Token kommen vom Handy — Fremddaten (`normalize_device_id`,
  `clean_device_name`). Design: `docs/superpowers/specs/2026-10-08-mobile-pwa-design.md`.

  `mobile_crypto.py` — Ende-zu-Ende-Verschlüsselung der Handy-Erfassung (#249), rein: AES-256-GCM und
  HKDF-SHA-256 über `cryptography`. `pair_keys(code)` und `device_keys(k_dev)` liefern je ein Paar
  (Anfrage, Antwort); `seal`/`open_envelope` bauen und öffnen den Umschlag `{v: 2, seq, n, c}` mit
  zufälliger 96-Bit-Nonce je Nachricht; die Zusatzdaten (AAD) binden Richtung, Methode, Pfad,
  Geräte-ID und Zähler. `b64d` ist streng und kanonisch (genau eine Schreibweise). Gleichlauf mit
  `pwa/crypto.js` über `pwa/test/fixtures/crypto-vectors.json`.

  `mobile_keys.py` — Geräteschlüssel `k_dev` je Handy: Schlüsselbund (`mobile:<device_id>`),
  Datei `mobile_keys.json` nur als Fallback und als Ablage der Orte (`{"location": "keyring"}`
  oder `{"location": "file", "key": …}`), gehärtet über `secure_file.write_secret_json` und nur beim
  Koppeln, Umziehen, Widerrufen und Aufräumen geschrieben (die Token-Hashes liegen in der bei jedem
  Abgleich geschriebenen `mobile_devices.json`, die deshalb keinen `icacls`-Aufruf je Abgleich
  tragen darf). `where` liest ohne Sperre einen Lesestand, der jeder Änderung des Speichers folgt, auch wenn ihr Schreiben scheitert (wie `MobileBoxStore`, #260; die Route entscheidet daran `503 key_unavailable` gegen `401 encryption_required`). **`get` liest nur einen Speicher-Cache:** ein Schlüsselbund-Zugriff blockiert bis zum
  30-s-Watchdog (gesperrter Schlüsselbund, Prompt) und darf nie unter `devices_lock` oder in einem
  Server-Thread laufen. `load` (Schlüsselbund → Cache, bricht beim ersten nicht lesbaren Eintrag ab),
  `migrate` (Datei → Schlüsselbund: ablegen, zurücklesen, erst dann die Datei umschreiben),
  `remove` und `retain` blockieren und laufen im Worker (`MobileService._maintain_keys` nach jedem
  `apply()`, `_migrate_keys` nach einer Kopplung). `request_load` lädt einen fehlenden Schlüssel
  gedrosselt (60 s) im Hintergrund nach; solange er fehlt, antwortet der Server `503
  key_unavailable`. `retain` bestimmt die Abräum-Liste (`stale_ids`, nur Cache, blockiert nie) unter der Gerätesperre, die auch `_pair` für Schlüssel und Datensatz nimmt (#277): ein Handy, das gerade koppelt, verliert so nie seinen frischen Schlüssel; `revoke_all` tut dasselbe, entfernt aber erst nach der Sperre. Wer einen weiteren Schlüsselbund-Eintrag anlegt, trägt ihn in
  `secret_migration.forget_all` ein.

  `pwa_constants.py` — Adresse der gehosteten Handy-PWA (`PWA_ORIGIN`, `PWA_URL`) an genau einer Stelle,
  ohne Importe aus `src`: `mobile_routes` und `mobile_relay_codec` nutzen dieselben Werte, ohne dass der Codec die
  Routenebene mitlädt. Zieht das Repo um, ziehen beide Konstanten und die Doku mit.

  `mobile_box_store.py` — Box-Geheimnisse der Handy-Erfassung über den Relay (`mobile_box.json`, #358), gerätelokal und über `secure_file.write_secret_json` gehärtet geschrieben, nur bei einer Änderung; eigener Lock, schreibgeschützt bei neuerem Schema (`MobileBoxReadOnly`), reist nicht per Drive-Sync. **Getrennt** vom Push-Speicher `mobile_relay.json` (`mobile_relay_store`): anderes Geheimnis, anderer Zweck, zwei unverknüpfte Handles am Relay. API: `pending`/`get`/`known_ids`/`all_secrets` (lesen, **ohne Sperre**: der Stand des letzten gelungenen Schreibens, damit der UI-Poll des Mobil-Tabs nie auf den `icacls`-Aufruf eines Schreibvorgangs wartet), `open_pending(now)` (neues offenes Geheimnis, liefert `(neues, altes)`), `clear_pending`, `bind(device_id, expected=None)` (offenes Geheimnis zum Gerät; mit `expected` nur, wenn es dem offenen entspricht, sonst `(None, None)` ohne Schreiben — die Verbindungsschicht übergibt das Geheimnis der Box, auf der die Koppel-Anfrage ankam), `remove`, `retain`; ersetzte und entfernte Geheimnisse gibt der Store zurück, **das Löschen am Relay ist Sache des Aufrufers** (`box_relay.delete_box`). Das Geheimnis liegt bewusst in einer gehärteten Datei und nicht im Schlüsselbund (wie das Push-Geheimnis; Begründung im Modul-Docstring: ein geleaktes Box-Geheimnis liest keine Inhalte, die braucht `k_dev` im Schlüsselbund; ein Schlüsselbund-Zugriff blockiert bis 30 s und darf den Verbindungs-Thread nicht aufhalten); steht in `removal.CREDENTIAL_FILES`, `installer.iss` und `.gitignore`. **Lebenszyklus des offenen Geheimnisses** (verwaistes `pending` nach einem Neustart, Abräumen beim Schließen des Koppel-Dialogs, gescheitertes `bind`): umgesetzt von `RelayService`, die Regeln stehen an einer Stelle unter „Threading-Modell“, „Regeln der Relay-Verbindung“. `main.py` baut den Store; `RelayService` ruft `open_pending`/`bind`/`clear_pending`/`remove`. `retain` hat derzeit keinen Aufrufer in `src/`.

  `box_relay.py` — löscht die Box eines Handys am Relay (`delete_box(secret)`, `DELETE /v1/box`, Box-Geheimnis als Bearer), Tk-frei, stdlib-only, folgt keinem Redirect (Opener aus `push_relay`). Best effort: wirft nie, `True` bei 2xx (auch wenn es die Box nicht mehr gibt) und bei `401` (der Relay lehnt die Form des Geheimnisses ab, ein weiterer Versuch änderte nichts), sonst `False`; loggt weder Geheimnis noch Ausnahmetext; blockiert, nur im Worker aufrufen. Ist der Relay nicht erreichbar, bleibt das Lösen gültig und die Box verfällt nach `BOX_IDLE_DAYS` (14, gleich `LIMITS.boxIdleDays` im Relay) Tagen Leerlauf. Aufrufer: `RelayService` (Widerruf, ersetzte Box, verwaistes offenes Geheimnis, Box nach einer Kopplung im WLAN) und `secret_migration.forget_relay` (Schritt „Relay-Boxen und Push-Geräte“ in `removal`, `forget_all` bei `--forget-secrets`).

  `relay_adapter.py` — (Gegenstück der PWA: `pwa/relay-transport.js`, s. `pwa/CLAUDE.md`, „Relay-Abgleich“) `RelayAdapter(ctx).process(payload) -> RelayResult(frame, paired_device_id)` (und `handle(payload) -> bytes | None`, nur das Frame): `paired_device_id` ist nur nach einer gelungenen Kopplung gesetzt (auch bei der erneuten Zustellung aus dem Zwischenspeicher), ermittelt am gestiegenen `pair_count` ohne den versiegelten Inhalt zu lesen — damit bindet die Verbindungsschicht das offene Box-Geheimnis (`MobileBoxStore.bind(device_id, expected=…)`); Box und Gerät prüft der Adapter nicht gegeneinander (geantwortet wird auf der Box, auf der der Rahmen ankam). Den Umschlag reicht er kompakt und ohne `\uXXXX` an `dispatch` weiter, mit `ApiRequest.via_relay` (eine Kopplung über den Relay löst so keine Box, #653). Er beantwortet die Nutzlast einer Relay-Anfrage über dieselbe Routenebene wie der LAN-Weg (`mobile_routes.dispatch`), Tk-frei, ohne I/O. Verträge: jede Antwort trägt die Nonce `n` der Anfrage (auch unversiegelte Fehler); ohne gültiges `n` (oder nicht dekodierbar) **keine** Antwort (`None`). Abgleich: `last_seq` ist das gespeicherte `record["last_seq"]` des Gerätedatensatzes, nie ein Zähler im Adapter; `seq <= last_seq` ⇒ keine Antwort, ebenso meldet `dispatch` selbst `409 replay` ⇒ keine Antwort (ein `409` überschriebe in der Box die gute Antwort). Kopplung: die Erfolgsantwort wird unter dem SHA-256 der Nutzlast-Bytes zwischengespeichert (höchstens 8 Einträge, 330 s) und bei identischem `req` erneut ausgeliefert, Fehler nie; der Speicher liegt im Prozess, nach einem Neustart zwischen Kopplung und erneuter Zustellung kommt `403 invalid_code`. `handle` wirft nie eine `Exception` (Programmfehler ⇒ `500 internal` mit `n`; geloggt nur Typen und Statuscodes). Zu große Antwort (#538): der Adapter setzt `ApiRequest.response_capacity` auf `RESPONSE_CAPACITY` (der längste Klartext, dessen versiegelte Antwort samt Nutzlast-Hülle noch in `MAX_PAYLOAD` passt, aus `encode_response` mit größtem `seq` und 16-Zeichen-`n` exakt gerechnet); `_sync` zieht davon `_RENEWAL_RESERVE` (128 Byte für `token`/`expires_at`) ab und reicht den Rest als `capacity` an `perform_sync`, das das Fenster daran ausrichtet (`build_response`). Passt selbst das Standardfenster samt gesendeter Tage nicht, misst `_sync` die fertige Antwort (`_exceeds`, dieselbe Serialisierung wie `_sealed`), speichert nur den Zähler und antwortet mit einem **versiegelten** `413 response_too_large`: angewendet ist schon, Token und `last_pull_at` bleiben. Das Handy schickt dieselben Tage in halben Päckchen erneut, gegen dasselbe `last_pull_at` idempotent; ein vorgerücktes höbe die Stempel des Handys über inzwischen am Desktop geänderte Stände (eine Reservierung verlöre ohne Konflikt). Der Klartext-Ersatzrahmen des Adapters bleibt der Rückfall für jede andere Antwort, die nicht passt. Im LAN bleibt `response_capacity` `None`, nichts ändert sich. **Ein Adapter je `MobileContext`, `handle` aus genau einem Arbeits-Thread**; gleiche Kopplungs-Nutzlasten gleichzeitig werden nicht zusammengelegt. Verdrahtet: ein Adapter je `RelayService`, aufgerufen aus dem einen Arbeits-Thread von `relay_link`.
  `ws_client.py` — die **einzige** Stelle, die die Bibliothek `websockets` (gepinnt 17.4, sync-Client) kennt; `relay_link` programmiert nur gegen `Socket`/`Connect`. `connect(secret, have)` → `Socket` mit `recv(timeout)`/`send`/`close`; `Sec-WebSocket-Protocol: zeit.v1, <Geheimnis>`, kein `Origin`, TLS-Prüfung an, Proxy der Bibliothek (`HTTPS_PROXY`) bleibt Standard. `legacy=True` (ohne `with` warnt 17.x), `compression=None`, `max_size` knapp über `MAX_RECEIVE_FRAME` (empfangen wird bis 1 MiB, gesendet höchstens `MAX_FRAME`, 256 KiB, #538). Jede Bibliotheksausnahme wird in `SocketClosed`/`SocketTimeout`/`OSError` mit festem Text übersetzt (`from None`): sie kann URL und Header, also das Geheimnis, tragen. Ein Netzfehler beim Verbinden wird `ConnectFailed` (ein `OSError`) mit der Art der Ursache (`kind` = Klassenname, z. B. `gaierror`), die `relay_link` loggt — nie ihr Text. Die Bibliothek bekommt einen eigenen Logger (`src.ws_client.lib`, fest WARNING), weil sie im DEBUG jede Kopfzeile loggt. Hängt ein `send` an einem toten Netz (es hält die Sperre der Bibliothek, also auch den Heartbeat), bricht ein Wächter die Verbindung hart ab (`shutdown(SHUT_RDWR)` plus `close_socket()`): der des `send` nach `SEND_TIMEOUT_S` (30 s), der von `close()` nach `ABORT_AFTER_S`; `close()` kehrt so zügig zurück (Handshake höchstens `CLOSE_TIMEOUT_S`). Blockiert, nur im Worker/Link-Thread. Grenzen: unter Linux im Docker geprüft; das Verhalten des harten Abbruchs unter macOS (POSIX-Semantik) ist nicht ausgeführt.

  `relay_link.py` — Verbindungsschicht (`RelayLink`, `LinkTiming`): je Box ein Leser-Thread (Heartbeat `ping`/`pong`, Backoff), ein gemeinsamer Arbeits-Thread, je Box höchstens ein wartender Slot („neuester gewinnt“), `put` unter einer Sendesperre je Box (nie zwei Schreiber), `set_boxes`/`states`/`shutdown` aus jedem Thread, nie blockierend über `connect`/`recv`/`send`/Handler. Schließcodes: `1000 replaced` ⇒ nicht neu verbinden, `1000 wiped` ⇒ Cursor auf 0 und neu verbinden, `1008` ⇒ mindestens `throttled_wait_s` warten, sonst Backoff. Je Geheimnis nie zwei gleichzeitige `connect` (`_live`-Warteketten). Das Geheimnis steht nie in Log, Thread-Name oder Status (`short_mark`: sechs Zeichen von sha256). Bekannte Grenzen: `put` (und der Heartbeat derselben Box, er wartet auf dieselbe Sendesperre) kann bei hängendem Netz bis zum Sende-Wächter des Sockets (`ws_client.SEND_TIMEOUT_S`, 30 s) bzw. bis zu `close()` blockieren; der Backoff setzt nach jeder gelungenen Verbindung zurück (eine flatternde Verbindung wartet nie lange).

  `relay_service.py` — `RelayService`: die **Regeln** über dem Link (`apply`/`shutdown`/`reopen` wie `MobileService`; `open_pairing`/`close_pairing`/`forget_devices` im Worker; `release_after_lan_pairing` im Server-Thread einer Kopplung im WLAN, das Lösen im Worker (#653); `states_by_device` liest nur Speicher und darf im UI-Thread laufen). Verbunden sind: gebundene Boxen, das offene nur bei aktiver Kopplungssitzung, ungebundene Reste; bei `mobile_enabled` aus oder beim Beenden keine. Binden, Aufräumen verwaister offener Geheimnisse, Löschen ersetzter Boxen am Relay (nach dem Lock, mit Cursor-Verwurf) und gescheitertes `bind` (Rest im Speicher, erneut gebunden in `_on_idle` und vor `open_pairing`) stehen unter „Threading-Modell“, „Regeln der Relay-Verbindung“. `_pair_lock` serialisiert Koppel-Anfrage und Schnappschuss-plus-`set_boxes` gegen Öffnen/Schließen/Abräumen (Reihenfolge `_pair_lock` → `devices_lock` → `sync_guard` → `data_lock`; nie über einem Netzaufruf). `MobileService` ruft `forget_devices` über `set_box_cleanup` nach der Gerätesperre; `forget_devices(None)` räumt nur widerrufene/unbekannte Geräte, ein am Desktop widerrufenes erst nach seiner Frist (`box_grace_until` im Gerätedatensatz, `mobile_pairing.box_grace_active`, #611: bis dahin bleibt die Box verbunden und das Handy bekommt dort `token_revoked`; `MobileService.revoke(…, lost=True)` und `revoke_all(lost=True)` setzen keine, ebenso die Abmeldung durch das Handy; ein ungebundener Rest geht ohne Frist, sonst sperrte er `open_pairing`; nach Ablauf räumt `_on_idle` ab (`_expire_graces`, nur Speicher gelesen, nach einem Versuch höchstens stündlich wieder), bei ausgeschalteter Handy-Erfassung `_maintain_keys` beim nächsten `apply`; die Frist liest dieselbe Uhr, mit der `revoke` sie schreibt: `MobileContext.now`), bedingungsloses Abräumen läuft direkt über `secret_migration.forget_relay` (`removal`, `forget_all`). Die Oberfläche: der Koppel-Dialog im Modus „relay“ (`open_pair_dialog(…, relay=, runner=, mode="relay")`) ruft `open_pairing` und `close_pairing` ausschließlich über den `BackgroundTaskRunner` (Dateizugriff, `delete_box`); die Worker laufen ungeordnet, deshalb schließt der Dialog nach einem Öffnen, das erst nach dem Schließen ankommt, noch einmal — und **nur seine eigene Sitzung**: `open_pairing` liefert `RelayPairing(link, code)`, `close_pairing(code)` schließt über `PairingSession.close_if` nur bei übereinstimmendem Code (ein spätes Schließen trifft so nie die Sitzung eines inzwischen geöffneten anderen Dialogs; das Abräumen eines offenen Geheimnisses ohne aktive Sitzung läuft weiter). `open_pairing` liefert bei Ablehnung `None` ohne Grund — der Dialog zeigt einen Text für alle Ursachen (`tab_rules.RELAY_PAIR_REFUSED_TEXT`) und schließt dabei seine **eigene** alte Sitzung (der Dienst schließt bei Ablehnung keine fremde, ein LAN-Dialog kann sie besitzen); eine Ausnahme im Worker wird zum eigenen Text `RELAY_PAIR_ERROR_TEXT` (der Runner ruft `on_done` sonst nie). Die Entscheidung liegt Tk-frei in `tab_rules.relay_open_view`. Grenze: wirft `open_pairing` erst nach dem Öffnen der Sitzung, ist deren Code dem Dialog unbekannt; sie läuft nach fünf Minuten ab und das Aufräumen (`_on_idle`) holt das offene Geheimnis dann ab. Der Mobil-Tab (`tab_mobile`, nur mit `relay_service`) hat dafür „Über Relay koppeln“, aktiv bei gespeichertem `mobile_enabled` (nicht am LAN-Status), und hängt je Gerät mit Box den Zustand aus `states_by_device` an die Zeile (`tab_rules.device_row_text(…, relay_state)`); der Dev-Server (`scripts/pwa_devserver.py`) baut keinen Relay-Dienst.

  `mobile_box_cursor.py` — `have` je Box (`MobileBoxCursor`: `get`/`advance`/`reset`/`retain`), dauerhaft in `mobile_box_cursor.json` (`{schema_version, have: {sha256(Geheimnis): ver}}`, nur Hashes, kein Geheimnis, `json_store.atomic_write_json` ohne ACL-Härtung wie `mobile_store`, eigener Lock, kaputte Datei wird quarantäniert). Schreibfehler werfen nie: der Wert bleibt im Speicher, schlimmstenfalls kommt eine Antwort nach einem Neustart noch einmal (der Adapter ist über `last_seq` gesichert). Vorgerückt wird vor dem Handler, zurückgesetzt bei `wiped`.

  `mobile_sync.py` — Abgleich mit dem Handy (`POST /v1/sync`), Tk-frei, ohne Socket. Der Body ist
  Fremddaten: `parse_request` prüft ihn mit den Regeln der lokalen API (`api_entry_write.parse_slots`),
  dazu Datum, Zeitstempel, höchstens 400 Tage, die Uhr (15 Minuten, **vor** den Einträgen, damit ein
  vorgehendes Handy `clock_skew` statt `invalid_entry` bekommt) und `modified_at` höchstens 15 Minuten in
  der Zukunft (sonst gewänne ein Zukunftsstempel jeden LWW-Vergleich). Die Geräte-ID kommt aus dem Token,
  nie aus dem Body. `perform_sync` nimmt den `sync_guard` nicht-blockierend (belegt → 503 `busy`),
  klammert Snapshot → `sync.merge(local=Handy, remote=Desktop)` → `apply_merged_doc_journaled` mit dem
  `data_lock` und setzt danach `sync_history.mark_synced` (der Startup-Sweep darf die Tombstones eines
  Rechners, der mit dem Handy abgleicht, nicht verwerfen). Das Handy als `local` lässt die Self-Heal-Regel
  (`excluded`) richtig wirken; das `last_pull_at` kommt aus dem Gerätespeicher, nie aus dem Body.
  Weil der Merge `modified_at > last_pull_at` vergleicht und die beiden Seiten verschiedene Uhren
  haben, hebt `_phone_doc` die Stempel der gesendeten Tage auf `last_pull_at + 1 s` an (außer bei
  `excluded`): das Handy schickt nur Tage, die es seit dem Abgleich geändert hat, und bei einem
  nachgehenden Handy ginge die Änderung sonst still gegen die Desktop-Version verloren. Nach oben begrenzt er sie auf
  die Empfangszeit des Desktops bzw. 1 s über dessen Stand, wenn der höchstens 15 Minuten voraus ist (Tage und
  Einstellungen; die Untergrenze geht vor): bei vorgehender Handy-Uhr läge der
  Stempel sonst hinter dem neuen `last_pull_at`, und die nächste Änderung ergäbe einen Konflikt „Handy gegen Handy“.
  **Notizen reisen additiv mit** (`PROTOCOL` bleibt 2; Format und Begründung: Wurzel-`CLAUDE.md`,
  `slot_notes.py`): `notiz` je Slot in der Antwort, auch in den Konflikt-Versionen, dazu die Fähigkeit
  `slot_notes: true`. Die Anfrage trägt `notiz` optional, aber je Tag an **allen** Slots oder an keinem;
  gemischt ist `422 invalid_entry`. Den Schutz übernimmt der Merge: ohne `notiz` bleibt der Handy-Eintrag
  ohne `notes`, und die Erb-Regel greift (das Handy ist `local`; über einem Tombstone mit Schlüssel bekommt
  ein neu angelegter Tag so `{}`); mit `notiz` setzt der Eintrag `notes`
  nach der Schreib-Regel von `Storage.save`. Den Schlüssel richtet `_notes_key_like_desktop` am
  Desktop-Eintrag (lebend oder Tombstone) aus: trägt er ihn, behält ein leeres `notes` vom Handy ihn und
  ein Tombstone des Handys bekommt `notes: {}` (wie `Storage.delete`); trägt er ihn nicht, entfällt ein
  leeres `notes`, sonst hätte der Tag danach einen Schlüssel, den sonst niemand gesetzt hat. Eine alte
  gecachte PWA löscht so keine Notiz.
  **Reservierungen reisen additiv mit** (`reservations`, `PROTOCOL` bleibt 2): `parse_request` liest sie nur mit
  `accept_reservations` (die Route übergibt `reservations_active`; bei ausgeschaltetem Schalter werden sie ignoriert, nicht
  abgelehnt) und prüft sie über `mobile_reservations.parse_reservations` (Tage vor heute entfallen still — sie würden sonst
  mit der Zeit jeden Abgleich sperren —, hinter heute + 365 ist `422 invalid_entry` und lehnt die ganze Anfrage ab; Slot-Regeln
  der Ist-Zeiten, nie `gcal_event_id`/`send_reminder_minutes`). Ein Stempel darf höchstens 15 Minuten in der Zukunft
  liegen, gemessen am späteren Wert aus der Uhr des Desktops und dem **gespeicherten Stempel des Tages** (`stored_stamps`,
  von der Route über `mobile_reservations.day_stamps` übergeben): ging eine Uhr beim Speichern vor, kann das Handy den
  Stempel nur überbieten, und jede Änderung wäre sonst abgelehnt (#565).
  Der Merge ist `ReservationStore.merge_phone` im selben `data_lock` wie die Ist-Zeiten: LWW, Kalender-Ids und
  Sende-Erinnerung bleiben per Index erhalten. **Zwei Uhren:** der Stempel des Handys wird auf `last_pull_at + 1 s` angehoben
  (wie `_phone_doc`), und ein gewonnener Tag bekommt mindestens den Empfangszeitpunkt — der Kalender-Abgleich
  (`reservations_sync._merge_one_date`, Fall 4) verwirft einen schon übertragenen Tag ohne Termin, dessen Stempel nicht über seinem Watermark liegt. Trägt ein **gelöschter** Tag einen Stempel
  hinter `ceiling` (Empfangszeit + 15 Minuten), gewinnt eine neue Reservierung des Handys trotzdem: die Antwort nennt
  gelöschte Tage nicht, das Handy kann den Stempel also nicht überbieten (#565). Die Antwort trägt
  `reservations` (aktive Tage heute…+365) **nur** bei eingeschalteten Reservierungen — daran erkennt die PWA die Funktion.
  Die PWA sendet und liest `reservations` seit PR 3 (`pwa/CLAUDE.md`, „Reservierungen“).
  `SyncReport.reservations_changed` löst nach Freigabe aller Sperren `MobileContext.on_reservations_change` aus (`App`
  stößt den Kalender-Abgleich an).
  **Einstellungen reisen additiv mit** (`settings`, `PROTOCOL` bleibt 2): erlaubt sind nur `categories`,
  `category_times` und `slot_order_mode` (der Modus der Slot-Reihenfolge, #520: `chrono`, `category` oder `custom`; je `{value, modified_at}`), jeder andere Schlüssel ist `422 invalid_entry` und lehnt die ganze
  Anfrage ab. Geprüft wird als Fremddaten in `mobile_settings.parse_settings` (Grenzen s. dort); `modified_at` gilt
  wie bei den Einträgen (höchstens 15 Minuten in der Zukunft). Gemergt wird über `sync.merge`, wie zwischen zwei
  Desktops: `_phone_doc` setzt `settings` mit der Geräte-ID aus dem Token und hebt die Stempel wie die der Tage auf
  `last_pull_at + 1 s` an (außer bei `excluded`). Ein Konflikt (Desktop und Handy haben die Einstellung nach dem
  letzten Abgleich geändert) entsteht als `kind: "setting"` und wird **nur im Desktop-Dialog** gelöst; die Antwort
  trägt ihn nicht. Schickt das Handy `category_times` ohne `categories`, prüft `perform_sync` die Namen **vor** dem
  Snapshot gegen die Kategorien des Desktops (`category_names(settings)`); mit `categories` zusammen prüft schon
  `parse_settings` gegeneinander. Die Antwort berechnet `categories` und `defaults` **nach** dem Anwenden
  (`perform_sync(categories=None)`; die Route übergibt nichts mehr, sonst hätte sie den Stand vor dem Merge
  gebaut). Eine `per_day`-Kategorie, die das Handy unverändert zurückschickt, bleibt erhalten. Die PWA sendet
  `settings` seit PR 2 (`pwa/CLAUDE.md`, „Einstellungen und Kategorien“).
  Die Antwort trägt `writable_settings` (Feature-Erkennung der PWA: nur wenn sie die Schlüssel nennt, bietet das Handy das Bearbeiten an).
  **Krankheitstage reisen additiv mit** (`sick`, `PROTOCOL` bleibt 2): `parse_request` prüft den Teil `sick` immer über
  `mobile_sick.parse_sick` (je Tag `{modified_at, deleted, minutes?}`, `minutes` 0–1440 oder fehlend, Datum 2000–2100,
  Stempel höchstens 15 Minuten in der Zukunft, höchstens 400 Tage, unbekannte Felder abgelehnt; `422 invalid_entry`, die
  Meldung beginnt mit `Krankheit <Datum>:`, damit die PWA den Tag zuordnet). **Die Minuten rechnet der Desktop, und zwar vor
  dem Merge** (`clean_section` verwirft einen Datensatz ohne Minuten): fehlen sie an einem lebenden Tag, behält er die eines
  lebenden Desktop-Krankheitstags, sonst rechnet `sick_plan.prefill` — dieselbe Regel wie Dialog und API
  (`mobile_sick.fill_minutes`). Die Folgen bilden sich über **alle** lebenden Handy-Tage ohne Minuten, auch über Tage, die
  der Desktop schon hat (der erste Tag ist der Anker des Durchschnitts), und laufen in Datumsreihenfolge; spätere Folgen
  sehen die früheren samt den Handy-Tagen mit eigenen Minuten als Krankheit, sonst zählten sie bei `average_3m` als
  Arbeitstage mit 0 Minuten; ein Desktop-Tag, den das Handy in derselben Anfrage löscht, zählt dabei weiter als Krankheit.
  Eingaben: `sick_hours_basis`, `Storage.get_all()` mit den Ist-Zeiten derselben Anfrage darüber (ein Handy-Tag ersetzt die
  Slots, ein Tombstone nimmt den Tag heraus, `mobile_sick.prefill_entries`), der Urlaub über `MobileContext.vacation_store`,
  die Reservierungen nur bei `reservations_active`, im Stand **vor** `merge_phone` plus den lebenden Handy-Reservierungen an
  Tagen ohne lebende Desktop-Reservierung (`prefill_reservations`; eine in derselben Anfrage gelöschte Desktop-Reservierung
  bestimmt die Minuten noch), `today` als lokales Datum des Desktops. Schickt das
  Handy `minutes` doch, gelten sie (das Protokoll erlaubt es, die PWA tut es nicht). **Unveränderte Tage bleiben weg**
  (`phone_records`): ein lebender Tag, den der Desktop mit denselben Minuten lebend hat (auch ohne `minutes`), und ein
  Tombstone über einem Desktop-Tombstone oder für einen unbekannten Tag (nichts zu löschen, er reiste sonst als
  Gesundheitsdatum mit dem Drive-Sync weiter); der Desktop-Datensatz behält Stempel und Gerät, sonst schlüge eine wiederholte
  Anfrage eine gleichzeitige Änderung auf einem anderen Gerät (wie `SickStore._put_days`/`delete_days`). `_phone_doc` setzt
  den Bereich `sick` nur mit Tagen, die Stempel wie bei den Einträgen auf `last_pull_at + 1 s` angehoben (außer bei
  `excluded`); der Merge ist `sync.merge` (LWW je Tag, keine Konflikte, kein Self-Heal), `build_local_doc` **und**
  `apply_merged_doc_journaled` bekommen den Store, im selben `data_lock`. Ein Handy-Tombstone, der im LWW gewinnt, aber
  unter dem Watermark liegt (`excluded` oder erster Abgleich nach dem Koppeln), entfernte der Merge als erledigt, und das
  Anwenden stellte den lebenden Desktop-Tag wieder her; `mobile_sick.keep_phone_deletions` setzt ihn deshalb mit dem
  Stempel `max(Handy, Watermark)` wieder ein (bleibt bis zur nächsten Kompaktierung). Eine Ist-Zeit am selben Tag lehnt den Abgleich
  nicht ab — anders als Dialog und API (`409 work_on_sick_days`): die Kappung (`absence.cut_absences`) behandelt den
  Zustand wie beim Urlaub. Die Länge eines Blocks prüft er dagegen wie Dialog und API: wächst ein Block durch Tage
  des Handys über `sick_plan.MAX_BLOCK_DAYS` (366), lehnt `mobile_sick.check_block_length` nach dem Merge und vor dem
  Anwenden ab (`422 invalid_entry`, `Krankheit <erster neuer Tag>:`); ein schon zu langer Block bleibt bearbeitbar
  (Grenze: `docs/known-limitations.md`). Die Antwort trägt `sick_days: true` und `sick` (`{ISO: {minutes, modified_at, deleted}}`:
  lebende Tage und Tombstones im Fenster, das die Antwort nennt (`window_days` nach `fit_window`, bis heute +
  `WINDOW_AHEAD_DAYS`), plus die gesendeten Tage, `mobile_sick.build_sick`) **nur** mit `MobileContext.sick_store`; der
  Block zählt nicht ins Mengenbudget von `fit_window`. Eine Anfrage ohne `sick` (ältere
  PWA) bleibt gültig, eingefroren als `pwa/test/fixtures/compat/sync-request-pre-sick.json` (die Antwort davor:
  `sync-response-pre-sick.json`). Kein Log nennt einen Krankheitstag.
  `mobile_settings.py` — Prüfung und Helfer der Einstellungen im Handy-Abgleich, Tk-frei und ohne I/O.
  `parse_settings` → `{key: {value, modified_at}}` oder `SettingsError` (`mobile_sync` macht daraus `422
  invalid_entry`, ein eigener Code brauchte einen Eintrag in `pwa/test/fixtures/errors.json`). Grenzen: höchstens
  100 Kategorien, Namen 1–100 Zeichen (getrimmt, eindeutig, keine Klassen `Cc`/`Cs`), Uhrzeiten genau `HH:MM`,
  Pause eine ganze Zahl 0–1440, `per_day` mit `days` je Wochentag (`WEEKDAY_KEYS`), unbekannte Felder abgelehnt.
  `check_times_names` verlangt, dass jede Kategorie in `category_times` bekannt ist. Dazu die Helfer
  `clock`/`pause`/`clean_category_times`, die vorher in `mobile_sync` lagen und die Antwort (`build_defaults`)
  bereinigen.
  **Erinnerungen reisen additiv mit** (#331, `PROTOCOL` bleibt 2): die Antwort trägt **immer** den Block
  `reminders` (`{reservation: {enabled, minutes_before}, send: {enabled, at: [UTC…]}}`) — ausgeschaltet mit leeren
  Werten, nicht ohne Block, sonst bliebe der alte Plan am Relay stehen. Gebaut von `mobile_reminders.build_block`
  **nach** dem Anwenden (`perform_sync(local_now=…)`); die Sende-Zeitpunkte der nächsten 62 Tage rechnet
  `send_reminder.upcoming_send_times` (Feiertage, Verschiebung, markierte Reservierungs-Slots), das Handy plant
  daraus und aus den Reservierungen selbst (`pwa/CLAUDE.md`, „Benachrichtigungen“). Die Anfrage kann `push:
  {relay_secret}` tragen (`mobile_reminders.parse_push`, Fremddaten: Unbrauchbares gilt als nicht gesendet, kein
  Fehler); der Handler legt es **nach** der Freigabe der Gerätesperre unter dem Gerät des Tokens ab
  (`MobileContext.relay_store`, `mobile_relay_store.MobileRelayStore`: gehärtet, nur bei Änderung geschrieben, nie
  im Log). `push: {enabled: false}` heißt „am Handy kommen keine Benachrichtigungen an“ (`push_disabled`, gewinnt gegen
  ein Geheimnis): der Handler entfernt das abgelegte; ohne `push` ändert sich nichts. `MobileService.revoke`/`revoke_all` nehmen das Geheimnis heraus und rufen `push_relay.delete_device`
  (best effort, außerhalb der Sperre, im Worker); `_maintain_keys` vergisst zuerst Geräte, deren Kopplung seit über 30 Tagen
  abgelaufen ist (`MobileStore.prune`, nie bei nicht gelesener Gerätedatei), und räumt danach deren Schlüssel, Geheimnisse und Boxen ab
  (die Boxen auch am Relay).
  Entfernen der App und Deinstallation löschen die Objekte aller Geräte über `secret_migration.forget_relay`
  (#606, `MobileRelayStore.all_secrets` liest ohne Sperre). Best effort auch hier: ein Handy, das danach
  noch einen Zeitplan sendet, legt sein Objekt neu an (`409 no_subscription`, `pwa/relay-client.js`).
  **Testbenachrichtigung (#340):** `MobileService.send_test(device_id)` ruft `push_relay.send_test` mit dem Relay-Geheimnis des Geräts (`no_secret` ohne eins, bei widerrufenen oder unbekannten Geräten; `can_test` liest nur Speicher und darf im UI-Thread laufen). Der Relay sendet bei `POST /v1/test` sofort die feste Nutzlast, ohne den Zeitplan des Handys anzufassen (10 s Abkühlzeit je Gerät, `relay/CLAUDE.md`); Knopf und Ergebnistext im Reiter „Mobil“ (`tab_mobile._test`, Worker über den Runner, Texte `tab_rules.test_push_text`). Ein Relay vor #340 antwortet `404`: `unknown_route`. Bei `push_failed` nennt der Relay die Ursache (`cause`), `push_relay.send_test` liefert sie als `push_failed:<Status|network|build>` und `test_push_text` macht den Text daraus (#473).
  Die Einstellungen `mobile_push_enabled`/`_reservation`/`_send`/`_suppress_toast` sind gerätelokal. Der Desktop-Toast
  entfällt nur, wenn `App._phone_covers` (Speicher, UI-Thread) wahr liefert; dazu verlangt
  `mobile_reminders.phone_covers` einen Abgleich, der höchstens `COVER_DAYS` (14, gleich `HORIZON_DAYS` der PWA) alt
  ist (`last_pull_at`, nicht `last_seen`: das setzt schon das Koppeln) und nicht vor der letzten Änderung der Reservierung
  und, bei der Reservierungs-Erinnerung, der Ist-Zeit des Tages liegt (`ReservationStore.stamp`; `save` lässt den Stempel
  eines unveränderten Tages stehen) — beide Scheduler markieren einen
  abgedeckten Termin trotzdem als gefeuert.
  `build_response` ist rein: Fenster `[heute − Fenster, heute + WINDOW_AHEAD_DAYS]` (14 Tage nach vorn, nicht im Budget; gewährt über `grant_window`, vom Budget `fit_window` gekürzt, #250/#292; mit `capacity` (Relay, #538) ist das Budget höchstens `capacity` minus der Größe aller übrigen Teile — gemessen am Fenster mit voller Länge für Konflikte und Krankheitstage, also eine obere Schranke —, nie unter dem Standardfenster) plus gesendete Tage, offene Eintrags-Konflikte
  mit Gerätenamen aus der Registry, alle Slots über `storage.sanitize_slot`. `on_change` ruft die Route
  nach Freigabe von Guard und Lock.

  Der Zeitraum-Kern von Urlaub und Krankheit — `date_range`, `holiday_dates`,
  `apportion_minutes`, `cap_by_worktime`, `cap_notice`, `format_day_list`, dazu der
  Schnitt der beiden gegeneinander (`cut_absences`/`cut_for_output`, Krankheit gewinnt) —
  liegt Tk-frei in `absence.py`. `vacations`/`vacation_plan` re-exportieren ihn, die
  Krankheits-Module (`sick_days`, `sick_plan`, `mobile_sick`) importieren direkt von dort.

  `VacationStore` (`vacations.json`) hängt am geteilten `data_lock` wie
  `Storage`, `Settings`, `ConflictsStore` und `ReservationStore` — anders als
  `WebhookStore`, der bewusst seinen eigenen mitbringt. Er ist gerätelokal:
  kein `device_id`-Feld, kein Zweig im Sync-Doc, kein Eintrag im Share-Doc.

  **Tombstones nur mit Kalender-Event.** `VacationStore.delete` entfernt den
  Record direkt, wenn er keine `gcal_event_id` trägt — nur mit Event gibt es
  draußen etwas aufzuräumen, und nur dann kann `reconcile_vacations` den
  Tombstone einlösen. Ein bedingungsloser Tombstone (wie ihn die
  Reservierungen kennen, die auch ohne Kalender lokal existieren) wäre auf
  jedem Rechner ohne Google unsterblich — bei den Reservierungen zählt der
  Tombstone nur mit einem Kalender als Partner. Rest-Risiko: wurde eine Periode gepusht und der
  Kalender-Sync danach abgeschaltet, bleibt ihr Tombstone liegen, bis der Sync
  wieder läuft — bewusst akzeptiert, statt dafür einen vierten Startup-Sweep zu
  bauen.
- `devices.py` — **Geräte-Registry** für die Anzeige: `{device_id: {name, updated_at}}`,
  im Sync-Doc unter `devices`. Übersetzt die `device_id` in einen lesbaren Namen
  (Konfliktdialog, `conflict_view.build_cards`). Tk- und I/O-frei; der eigene Name steht
  gerätelokal in `settings.device_name`, der Spiegel der anderen in
  `settings.known_devices` — **nicht** in `SYNCED_SETTING_KEYS` (ein
  synchronisierter Key wäre ein einziger globaler Wert, die Geräte würden ihn
  sich gegenseitig überschreiben; deshalb die Registry mit `device_id` als
  Schlüssel). `build_local_doc` setzt darin den eigenen Eintrag
  (`with_own_entry`, neuer Zeitstempel nur bei echter Namensänderung),
  `merge` vereinigt beide Seiten per LWW, `apply_merged_doc` schreibt den
  Spiegel zurück — aber **nur, wenn das Doc den Key führt**: ein älterer
  Client liefert ihn nicht mit, und der Spiegel darf davon nicht leergeräumt
  werden. Das Feld ist bewusst **additiv ohne Schema-Bump** (SCHEMA_VERSION
  bleibt 4, s. Docstring in `sync.py`); alles hier behandelt seine Eingabe als
  Fremddaten, und jeder Ausfall endet in der gekürzten ID statt in einem Fehler.

  **Zwei Eigenheiten, die man kennen muss:** Ein geleerter Name wird zum
  **Grabstein** (`name: ""` mit frischem Stempel) statt zu einer Abwesenheit —
  die Union kennt keine Abwesenheit, ein entfernter Eintrag verlöre gegen die
  ältere Kopie eines anderen Geräts und der gelöschte Name käme global zurück.
  Und die Registry hat **keinen GC-Pfad**: weder `compact_local` noch der
  Tombstone-Lebenszyklus fassen `devices` an (es gibt nichts abzugleichen), sie
  ist additiv bis `MAX_DEVICES` und wirft dann die ältesten Einträge weg. Wer
  hier einen GC sucht: es gibt bewusst keinen.
- `sync.py` — pure Sync-Logik (LWW-Merge, Konflikterkennung); importiert
  `SYNCED_SETTING_KEYS` aus `settings.py` **und** `REQUIRED_ENTRY_KEYS` aus `storage.py`
  (beide Single Source of Truth, nicht hier neu definieren). `validate_remote_doc`
  prüft ein migriertes Remote-Doc auf die Merge-Invarianten (Pflichtfelder,
  `modified_at`-Typ), bevor ein `KeyError`/`ValueError` mitten im Merge landet
  (Audit M5) — die Sync-Flows in `sync_runtime.py` behandeln ein invalides Doc wie
  korruptes JSON (quarantänen/leer weitermergen).

  **Der Merge ist symmetrisch (#142).** `merge(A, B)` und `merge(B, A)` liefern
  inhaltlich dasselbe — sonst behielte bei einem sekundengleichen Gleichstand
  jedes Gerät seinen eigenen Wert. Überall, wo zwei Stände gegeneinander
  gewinnen (Einträge/Settings in `_merge_one`, gelöste Konflikte in
  `_merge_conflict_pair`, das Anwenden der Resolutions, die Geräte-Registry),
  gilt dieselbe Ordnung: Zeitstempel, dann Gerät, dann der Wert selbst
  (`_lww_key`/`_resolution_key`). Ein Permutationstest über zufällige Docs hält
  das fest (`tests/test_sync_determinism.py`); wer eine weitere
  Gewinner-Entscheidung einbaut, nimmt dieselbe Ordnung, sonst wird er rot.
  Alle LWW-Zeitstempel haben ein festes Format (`utc_now_iso`,
  `%Y-%m-%dT%H:%M:%SZ`) — nur deshalb ist der String-Vergleich korrekt; auch
  das prüft der Test.

  **Tombstone-Lebenszyklus (Audit N6).** Ein Tombstone (`deleted: True`) hat
  genau einen Zweck: beim Merge ein veraltetes Save eines anderen Geräts zu
  schlagen. Er wird auf drei Wegen wieder los — und nur auf diesen:
  1. **Kompaktierung** (`compact_local` via `sync_runtime.run_compaction_blocking`) —
     setzt das `gc_watermark` und strippt settled Tombstones remote wie lokal, in dieser Reihenfolge:
     `compact_doc` baut das Doc ohne Schreibzugriff, erst nach gelungenem Upload räumt `compact_local` auf
     (sonst gingen bei einem gescheiterten Upload noch nicht übertragene Löschungen verloren).
     Der einzige Weg für Geräte, die am Sync teilnehmen; der Button hängt
     deshalb an „hat je gesynct", nicht an `sync_enabled` (sonst säßen
     Abschalter dauerhaft auf ihren Tombstones).
  2. **Reconcile** für Reservierungen (`reservations_sync._merge_one_date`,
     Fall 3) — löst den Tombstone gegen die Kalender-Events ein.
  3. **Startup-Sweep** (`sync.drop_orphan_tombstones` /
     `reservations_sync.drop_orphan_reservation_tombstones`, gebündelt in
     `main._sweep_orphan_tombstones`) — verwirft Tombstones auf Rechnern, die
     **nie** gesynct/abgeglichen haben (`never_synced` / `never_reconciled`).
     Dort gibt es keinen Partner, gegen den sie je wirken könnten. „Gesynct"
     meint jeden Abnehmer: neben dem Drive-Sync setzt auch der Abgleich mit dem
     Handy (`mobile_sync.perform_sync`) den Marker `sync_history.mark_synced` —
     das Handy ist ein Partner, gegen den ein Tombstone wirkt.

  **Erb-Regel der Slot-Notizen (Xveyn#519).** Eine ältere Version speichert einen Tag aus vier
  Schlüsseln, `notes` fehlt, ihr neuerer Stempel gewänne. Darum geht jeder Eintrag-Merge über
  `_merge_entry`: fehlt genau einer lebenden Seite der Schlüssel, erbt sie von der anderen (`slot_notes.supplement`:
  nur Notizen zu Startzeiten ihrer eigenen Slots, auch `{}` ist dann ein gesetzter Schlüssel; von einem
  Tombstone mit Schlüssel nur `{}`, die Markierung für einen ohne Schlüssel neu angelegten Tag — vom Handy
  oder einem alten Gerät —, sonst füllte ein Gerät mit dem Stand vor dem Löschen die alte Notiz nach). Verglichen
  wird mit einer Signatur, die die Notizen einschließt (`_values_equal_entry`); Gewinner und Konflikte
  bleiben wie sonst, die Kandidaten tragen die ergänzten Stände. Gewinnt die ergänzte Seite (oder haben
  beide denselben Stempel und dasselbe Gerät), wird der Stempel um **1 s** angehoben: sonst hielte das
  alte Gerät beide Stände für gleich, behielte über den Wert-Tiebreak seinen (ohne `notes`) und lüde
  ihn bei jedem Sync wieder hoch. Lässt sich der Stempel nicht anheben (unlesbar, Ende des Bereichs,
  Jahr vor 1000), gilt keine Erbschaft. Fehlt der Schlüssel beiden Seiten, ändert sich nichts. Ein
  Stand mit `notes: {}` erbt nichts (bewusst gelöscht). **Gelöste Konflikte:** `_apply_resolutions` nimmt
  je Schlüssel nur die jüngste Auflösung (`_lww_key` über das, was die Auflösung selbst trägt, bei
  Gleichstand die Konflikt-ID; abgeleitete Notizen hängen am gemergten Eintrag, und ein zweiter Merge
  wählte sonst eine andere), und `_resolution_candidate` liest den Stand
  **vor allen Auflösungen**, nie einen Zwischenstand, sonst hinge das Ergebnis an der Reihenfolge der
  Konfliktliste. Einen Tag, der auf beiden Seiten fehlt, legt eine Auflösung vor dem Watermark nicht neu
  an (er wurde nach ihr gelöscht und kompaktiert). Eine Auflösung trägt `notes` auf oberster Ebene neben `slots`/`deleted`, nie im Slot.
  `resolve_conflict` hält Tag und Auflösung im Schlüssel gleich: bekannt ist er, wenn der gespeicherte
  Stand oder ein Kandidat ihn trägt oder die Wahl eine nicht leere Notiz hat (dann `notes_known` an
  `Storage.save`/`delete`), und die Auflösung trägt `notes` genau dann, wenn der eben geschriebene Tag
  ihn trägt, mit dessen Notizen (`{}` beim Tombstone). Sonst schlüge ein Tombstone aus vier Schlüsseln
  den Kandidaten mit Schlüssel über die Textform, oder eine leere Notiz höbe den Tag im nächsten Merge
  auf jedem Gerät an. Fehlt sie (ein altes Gerät hat aufgelöst), nimmt
  `slot_notes.resolution_notes` die Notizen des Kandidaten mit den Slots der Auflösung (bei mehreren
  der jüngere), fehlt diesem der Schlüssel, die eines anderen Kandidaten, passt keiner, die des
  ersetzten Stands. Eine als gelöscht angewendete Auflösung trägt `notes: {}`, wenn sie selbst, der
  ersetzte Stand oder ein Kandidat den Schlüssel trägt (wie `Storage.delete`). `_resolve_entry` wendet dieselbe
  Erb-Regel gegen den gemergten Eintrag an, ebenfalls mit Anhebung um 1 s, aber nur, wenn der Eintrag
  Stempel und Gerät der Auflösung trägt: genau diese Form bauen alte Geräte in der Schleife aus vier
  Schlüsseln und ersetzen damit auch bei gleichem Stempel (der Normalfall, `resolve_conflict` stempelt
  beides gleich). Ein anders gestempelter Eintrag ohne `notes` ist ein späterer Schreibvorgang und erbt
  nicht. Ein Tombstone wird nie ergänzt und gewinnt oder verliert nach LWW; Kompaktierung und
  Startup-Sweep sehen nur `deleted` und entfernen ihn samt Markierung (Grenze: `docs/known-limitations.md`).

  **Krankheitstage** liegen in `sick.json` (`SickStore`, am geteilten `data_lock`) und reisen als
  additiver Bereich `sick` im Sync-Doc (kein Schema-Bump; er fehlt, solange kein Gerät einen Tag oder
  Tombstone hat). Je Tag gewinnt der neuere Datensatz, Konflikte gibt es nicht. Darum behält ein
  lebender Tag, den `save_range`/`replace_block` mit denselben Minuten erneut schreiben, seinen
  Datensatz samt Stempel und Gerät: ein neuer Stempel ohne Änderung schlüge eine gleichzeitige
  Löschung auf einem anderen Gerät. Dieselben Wege räumen
  ihre Tombstones ab: die Kompaktierung strippt erledigte (`compact_local`), der Startup-Sweep verwirft
  sie auf nie gesyncten Geräten (`drop_orphan_tombstones`). **Anders als bei den Einträgen gibt es
  keinen Self-Heal:** ein fehlender Tag beweist keine Löschung, weil ältere Geräte den Bereich beim
  Push fallen lassen. Der akzeptierte Preis: ein gelöschter Tag, dessen Tombstone kompaktiert wurde,
  kann von jedem Gerät zurückkommen, das den Tombstone vor der Kompaktierung nicht erhalten hat —
  weil es offline war oder weil ein älteres Gerät den Bereich `sick` gerade fallen ließ. Jeder Flow, der ein
  lokales Doc baut **und** ein gemergtes anwendet (Drive-Pull, Push, Kompaktierung und der
  Handy-Abgleich `mobile_sync.perform_sync`), reicht `sick_store` an
  `build_local_doc` **und** an `apply_merged_doc_journaled` weiter: bekäme nur das Anwenden den Store,
  fehlten dem Merge die lokalen Tage. `apply_merged_doc` behält deshalb jeden lebenden lokalen Tag, der im
  gemergten Bereich fehlt (`merge` entfernt nie einen lebenden Tag); fehlende Tombstones fallen weg.
  Ein Datensatz trägt genau `minutes`, `modified_at`, `device_id`, `deleted`, unbekannte Felder entfallen
  beim Merge; weitere Tagesdaten bekommen einen eigenen Bereich im Sync-Doc, nie ein Feld im Datensatz. Auch das
  Journal-Recovery reicht den Store an beide. Logs nennen höchstens Anzahlen, nie Datum oder Minuten.

  Die Bedingung des Sweeps ist bewusst eng: Feature AUS reicht nicht, es muss
  **nie an** gewesen sein. Wer den Sync abschaltet, dessen Remote kennt die
  gelöschten Tage weiter — ein verworfener Tombstone hieße, dass sie beim
  Wiedereinschalten zurückkommen. Wer einen vierten Weg baut, muss diese
  Unterscheidung mitziehen.

  „Nie gesynct/abgeglichen" leiten `never_synced`/`never_reconciled` aus
  settings.json ab — das allein genügt dem Sweep aber **nicht**: ein korruptes
  settings.json setzt `Settings` auf Defaults zurück (M4) und ließe einen
  tatsächlich gesyncten Rechner wie jungfräulich aussehen (→ Resurrection).
  Deshalb vetoed der persistente `sync_history`-Marker (eigene Datei
  `sync_history.json`, übersteht einen settings.json-Reset) den jeweiligen
  Sweep, sobald je gesynct/abgeglichen wurde. Der Marker wird genau dort
  gesetzt, wo `last_pull_at`/`last_calendar_sync_at` gesetzt werden, und ist
  fail-safe (unlesbar → als gesetzt behandeln). Ein neuer Sync/Reconcile-Pfad
  muss ihn mitsetzen.
- `sync_runtime.py` — die **Flows** über `sync.py` (die Engine): `run_pull_in_background`
  (Thread + `ui_callback`), `run_push_blocking`, `run_compaction_blocking`,
  `run_calendar_reconcile` und `run_vacation_purge` (der Weg zurück, wenn der
  Urlaubs-Push abgeschaltet wird), dazu die Helfer
  `_parse_remote_or_quarantine`/`_lock_ctx`.
  Bis R1 (#49/#51) lagen sie in `main.py` — vier Module importierten deshalb lazy
  zurück nach `src.main` („Circular-Import-Schutz"). Jetzt normale Top-Level-Importe;
  `main.py` ist wieder reiner Bootstrap. Die Google-Wrapper zieht das Modul **lazy in
  den Funktionen** (CI ohne `requirements.txt`), die Lock-Invarianten H1/H2 stehen in
  den jeweiligen Docstrings. Aufrufer: `main.py` (Startup-Pull), `sync_orchestrator.py`
  (Push), `background_tasks.py` (Reconcile), `tab_google.py` (Kompaktierung).
- `sync_history.py` — persistenter „hat je gesynct/abgeglichen"-Marker
  (`sync_history.json`, write-once, Tk-frei, fail-safe). Vetoed den
  N6-Startup-Sweep, damit ein settings.json-Reset (M4) einen gesyncten Rechner
  nicht wie jungfräulich aussehen lässt (s. Tombstone-Lebenszyklus oben).
- `sync_journal.py` — Crash-Recovery für `sync.apply_merged_doc` (Audit M6): dessen
  Store-Writes sind einzeln atomar, die Sequenz nicht. `apply_merged_doc_journaled`
  schreibt den `merged_doc` erst durable (`fsync`) in ein Write-Ahead-Journal
  (`sync-apply.journal` im Base-Dir), dann die Stores, dann löscht es das Journal; scheitert
  nur das Löschen, gilt der Apply als gelungen. `sync_runtime.py` ruft die drei
  Sync-Apply-Stellen (Pull/Push/Kompaktierung) darüber, `mobile_sync` den Handy-Abgleich.
  Beim Start führt `recover_pending_apply` ein übriggebliebenes Journal mit `sync.merge` in
  den lokalen Stand, **nie als Ersatz** (#638): nach einem Abbruch ohne Absturz läuft die App
  weiter, und neuere Eingaben überschriebe es sonst. Neue Konflikte meldet die Erholung nicht, und
  ein Tag, der im Journal fehlt und älter ist als dessen Watermark, gilt als gelöscht.
  Ein gesperrtes Journal bleibt nach dem zweiten Versuch (`main._retry_once`) liegen, der Start
  läuft weiter; solange es liegt, verwirft `main._sweep_orphan_tombstones` keine
  Storage-Tombstones. **Kein** Sync-Doc-Feld — rein lokaler Recovery-Zustand.
  `share.py` — Export/Import als Share-JSON. `weekly_limit.py` — pure Wochenstunden-Limit-Check
  (Werkstudenten-Privileg, margenheld/Zeiterfassung#98). Kein eigener Persistenz-Zustand, operiert auf
  `Storage.get_all()`-Dicts und den `werkstudent_limit_*`-Settings-Keys.
  `pause_requirement.py` — pure Pausenpflicht-Check nach §4 ArbZG (30 Min ab
  >6h, 45 Min ab >9h Netto-Arbeitszeit), analog `weekly_limit.py` aber ohne
  Zeitraum-Konzept (die Pflicht gilt für jeden Tag einzeln). Zählt nur die
  `pause`-Felder der Slots — eine Lücke zwischen zwei Slots desselben Tages
  (z.B. Mittagspause per Kommen/Gehen) zählt nicht mit; `entry_dialog.py`
  macht das im Warntext transparent. `pause_warning_enabled` ist Default
  `True` (Opt-out), anders als das Werkstudenten-Limit (Opt-in) — die Pflicht
  betrifft praktisch jeden Angestellten in DE, ist kein Sonderfall.
  `workweek.py` — Nur-Werktage-Modus (`workweek_only`, synchronisiert). `is_weekend`
  (unlesbarer Schlüssel → False, Filtern darf nichts verschlucken),
  `filter_for_report` (inaktiv → dasselbe Dict, kein Kopieren) und
  `count_weekend_entries` für die Hinweiszeile. Letzteres zählt auf dem
  **ungefilterten** Snapshot (sonst wäre die Zahl per Konstruktion 0), dabei
  aber **ohne** den Kategorie-Filter — anders als die Stundenvorschau eine
  Zeile darüber, die mit `handle.get_categories()` rechnet
  (`period_picker._update_total`). Wer alle Kategorien der Wochenend-Einträge
  abwählt, bekommt die Einträge trotzdem gemeldet. Bekannte kosmetische
  Ungenauigkeit, kein Datenfehler: der Bericht filtert unabhängig davon
  korrekt. Gefiltert wird am **Snapshot**
  (`storage.get_all()` in send_dialog/export_dialog/period_picker), NICHT in
  `report.py` — das bleibt settings-frei, und Mail-HTML, PDF und Vorschau sehen
  dadurch automatisch dieselben Daten. Im Kalender überstimmt die Flag
  `show_weekend` (`grid_renderer._visible_day_count`); in den Standardzeiten
  entfallen die Sa/So-Zeilen, ihre `StringVar`s aber nicht — der Speicherpfad
  schreibt weiter alle sieben Tage, damit die Werte erhalten bleiben. Bewusst
  unberührt: Werkstudenten-Limit (zählt real geleistete Stunden), Teilen und
  Kalender-Abgleich.
  `reminders.py` — pure Fälligkeits-Logik für Reservierungs-Erinnerungen (Tk-frei, `now` als Parameter): pro heutigem reservierten Slot mit Kategorie ohne erfasste Ist-Zeit `upcoming` (N Min vor Ende) oder `missed` (nach Ende). Der `ReminderScheduler` (`reminder_scheduler.py`) pollt minütlich über `root.after` und schickt fällige Toasts über `App._tray`. Analog dazu `send_reminder.py`/`send_reminder_scheduler.py`, dort aber mit **zwei Kanälen** in einem Poll. **Monatlich**: ein einzelner Fällig-Zeitpunkt pro Monat (Tag + Uhrzeit, Tag auf die Monatslänge geclamped, optional von arbeitsfreien Tagen weg verschoben) statt Slot-Fenster; der Fired-Zustand wird bewusst **persistiert** (`settings.send_reminder_last_fired_month`, `"YYYY-MM"`) statt nur im Speicher gehalten wie beim Reservierungs-Reminder — verhindert wiederholte Toasts bei App-Neustarts im selben Monat. **Tagesbezogen**: der `SendReminderScheduler` bekommt zusätzlich den `reservation_store` durchgereicht und feuert, wenn eine heutige Reservierung mit gesetztem `send_reminder_minutes` ausläuft; dieser Kanal verlangt neben dem Haupt-Schalter `send_reminder_reservations_enabled` **und** `reservations_enabled` (ohne eingeschaltete Reservierungen zeigt die App gar keine, s. `App._reservations_active`; der Google-Kalender-Abgleich spielt dafür keine Rolle) und dedupliziert — anders als der Monats-Kanal — nur im Speicher, tageweise: ein persistierter Marker müsste in `reservations.json` landen und würde dort `modified_at` anfassen, was einen gcal-Push auslöst.

## Google-Integration (alle Wrapper mit Lazy-Imports für CI ohne requirements.txt)

`mail.py` (Gmail/OAuth, `token.json`/`credentials.json`), `drive.py` (Drive appDataFolder-Sync),
`gcal.py` (Calendar), `reservations_sync.py` (Abgleich Reservierungen ↔ Kalender),
`vacations_sync.py` (Einwegs-Push der Urlaubsperioden). Alle teilen
denselben OAuth-Token; Scope-Upgrade erzwingt frischen Consent.

**Pause im Kalender (#455):** Der Termin bleibt brutto (start–end). Eine Pause > 0 reist als private Property `pause` (String) plus Hinweis in der Beschreibung; ohne Pause fehlt beides, ein Termin ohne Property gilt als Pause 0 (kein Massen-Update nach dem Release). Die Plan-Einträge von `reservations_sync` tragen `pause` nur bei > 0; gewinnt der Kalender, ist der Termin maßgeblich: fehlende oder ungültige Property = Pause 0, kein Rückgriff auf die lokale Pause (sonst schriebe ein Gerät eine entfernte Pause zurück und die Geräte spielten sich den Wert zu).

Gemeinsamer Schreibpfad des Tokens ist `oauth_utils.write_token_json` (genutzt von
`write_token`, `token_store` und `secret_migration`), immer unter `TOKEN_LOCK`: Temp-Datei →
Härtung → `os.replace` (mit `PermissionError`-Retry, margenheld/Zeiterfassung#135). Zur Härtung siehe
`secure_file` unten.

**Laden und Speichern laufen ausschließlich über `token_store.py`** (#101) —
kein Wrapper liest/schreibt `token.json` mehr direkt. Im Schlüsselbund-Modus
trägt die Datei nur `refresh_token_key`, den Refresh-Token selbst liefert
`token_store.load_credentials` aus `keyring_store.fetch`; Speichern behält den
einmal gewählten Ort bei (Datei bleibt Datei), umziehen darf ausschließlich
`secret_migration`. Einen Token verwerfen heißt seit #101 `oauth_utils.
forget_token(token_path)` statt eines rohen `os.remove` — sonst bliebe im
Schlüsselbund-Fall ein verwaister Eintrag stehen, unter einer `key`, die in
keiner Datei mehr referenziert wird. Maßgeblich ist dabei der Schlüssel, nicht
der Ort: nach einem Datei-Fallback (Schlüsselbund fiel beim Speichern aus)
steht der Token wieder in der Datei, `refresh_token_key` aber auch — und
darunter noch der alte Eintrag. Antwortet der Schlüsselbund beim Laden
nicht, wirft `token_store.load_credentials` `oauth_utils.
TokenKeyringUnavailable` — **kein** Auth-Fehler (der Token ist nicht ungültig,
nur gerade nicht lesbar) und darf deshalb **keinen** interaktiven Consent-Flow
auslösen (Xveyn#129); Aufrufer behandeln ihn wie einen eigenen Fehlerfall und
fassen `token.json` nicht an. Gezeigt wird er überall als **bekannter** Fehler
— themed, ohne Traceback, mit `oauth_utils.KEYRING_UNAVAILABLE_TITLE`/`_HINT`
als einziger Textquelle; erkannt über `oauth_utils.is_keyring_unavailable`
(auch am bloßen Text, weil Kompaktierung und Sync nur `str(e)` weiterreichen).
Senden/Teilen führen ihn als Kind `keyring`, der Sync über
`classify_sync_error`, der Google-Tab über `GoogleTab._show_keyring_error`
(Schalter via `oauth_task`, Absender, Neu verbinden, Kalenderliste,
Kompaktierung) und in der Zeile „Anmeldung" als eigenen Zustand `keyring` aus
`check_token_status`. Wer einen weiteren Google-Pfad mit Fehlerdialog baut,
prüft dort ebenfalls `is_keyring_unavailable`, bevor er in den nativen
Catch-all fällt.

`drive.find_sync_file` liefert bei mehreren Treffern deterministisch die
**älteste** Datei (`createdTime`, Tie-Break `id`) — der appDataFolder kennt kein
atomares create-if-not-exists, zwei Geräte können beim Erst-Setup also beide
anlegen (Audit M3). Die Regel ist die einzige Klammer, die alle Geräte auf
dieselbe Datei zwingt: ohne sie liefen die Stände auseinander, und da die
Drive-API ohne `orderBy` keine Sortierung garantiert, könnte sogar dasselbe
Gerät zwischen zwei Syncs die andere Datei erwischen. Wer die Auswahl anfasst,
muss sie deterministisch **und** über alle Geräte gleich halten.

**Zwei Marker-Werte unter demselben Schlüssel.** `gcal.APP_MARKER_KEY`
(`zeiterfassung`) trägt entweder `reservation` oder `vacation`.
`list_app_events` und `list_app_vacations` filtern **serverseitig** auf ihren
Wert und bekommen die Events des jeweils anderen gar nicht erst zurück — der
Reservierungs-Reconcile kann Urlaubs-Events also weder adoptieren noch als
verwaiste App-Events löschen. Mit einem gemeinsamen Wert hinge das daran, dass
`parse_event` für Ganztags-Events `None` liefert; ein Detail, das jederzeit
kippen könnte. Wer einen dritten Event-Typ ergänzt, vergibt einen dritten
Wert.

## Berichte & Plattform/Infra

- `report.py` — HTML-Mail + PDF (xhtml2pdf **lazy**), gruppiert pro ISO-KW.
- `theme/` — Dark-Theme als Paket (R3, vorher eine 1075-Zeilen-Datei): `palette`
  (Konstanten, hängt an nichts) → `fonts` (benannte Tk-Fonts, `init_fonts`/`scaled_size`,
  dazu `px()` für Pixelangaben im Layout — s. Root-`CLAUDE.md`, „UI-Skalierung")
  → `widgets` (Widget-Fabriken, ttk-Styles); daneben `geometry`
  (`center_dialog_on_parent`, `workarea_for` + die Tk-freien Prädikate
  `_stray_click_suppressed`/`_should_show_delete_button`/`scaled_window_height`/`scaled_window_fits`),
  `chrome` (Win32-Fensterchrome, `create_dialog`, `take_modal_grab` als einziger Ort eines
  Grabs) mit der Tk-freien Grab-Kette in `grab_chain` (hängt an nichts; Regeln: Root-`CLAUDE.md`,
  „Dialog-Styling“) und
  `messagebox` (themed Drop-ins, nutzt chrome/widgets/geometry) und — seit #132 —
  `form` (Formular-Bausteine über `widgets`: `Form`, `set_enabled`, `empty_state`;
  `row()` liefert ein `FormRow`-Handle zum Ein-/Ausblenden, `depends_on(invert=,
  indent=)`) mit seiner Tk-freien Logik in `form_logic` (auch Rad-Routing,
  Schrittweite und Fokus-Ziel) (hängt an nichts, getestet in
  `tests/test_form_logic.py`). Die Schichtung ist zyklenfrei und in genau dieser
  Reihenfolge importierbar; das Theme importiert nie aus `src/dialogs/`.
  **Importiert wird weiterhin `from src.theme import …`**, nicht aus den Teilmodulen —
  `__init__.py` re-exportiert die Oberfläche. Wer etwas ergänzt, legt es ins passende
  Teilmodul und trägt es dort nach.

  **Parent darf ein beliebiges Widget sein** (Xveyn#295): `center_dialog_on_parent`
  und `workarea_for` lösen ihn zuerst auf sein Toplevel auf, denn `transient` und
  `wm_maxsize` kennen nur Fenster. Aufrufer aus Reitern übergeben trotzdem
  `frame.winfo_toplevel()` (`tests/test_dialog_parent.py`).

  **`create_dialog` und `center_dialog_on_parent` sind ein Paar** (Xveyn#34):
  der Dialog entsteht verborgen (`withdraw`) und wird erst beim Zentrieren
  sichtbar gemacht, wenn seine Titelleiste schon dunkel ist. Ohne den zweiten
  Aufruf bleibt er unsichtbar — `tests/test_dialog_reveal.py` hält das fest,
  die Begründung (Tk erzeugt das Win32-Fenster während des Aufbaus neu) steht
  in der Wurzel-`CLAUDE.md` unter „Dialog-Styling". Der Rückruf läuft über das
  Attribut `_zeit_reveal` am Widget statt über einen Import: `geometry` liegt
  in der Schichtung **vor** `chrome`, ein Import zurück wäre ein Zyklus.
- `tooltip.py` — Hover-Tooltips (`attach_tooltip`). Ein Aufruf bindet **einen**
  Tooltip an ein Widget oder eine Widget-Gruppe; `text` darf ein
  `Callable[[], str]` sein, das erst beim Anzeigen ausgewertet wird
  (`_resolve_text`) — so hängen die Header-Pfeile ihren Text an die aktuelle
  Ansicht. Die Sichtbarkeits-Entscheidung liegt Tk-frei in
  `_should_hide_tip` (minimiert/withdrawn, fremder Grab, Zeiger draußen).
  Geöffnet wird nach `SHOW_DELAY_MS`, sofort nur, wenn schon ein Tooltip
  offen ist (`_show_delay_ms`); `<Leave>`/`<Destroy>` brechen eine ausstehende
  Anzeige ab, und vor dem verzögerten Öffnen prüft `_should_hide_tip` erneut.
  Ist schon eines offen, übernimmt das neue dessen Fenster (`_claim_active`/
  `_detach_window`, ein `_TipWindow` am Toplevel) — es wird verschoben und
  neu beschriftet, nicht abgebaut.
  Konvention, wo Tooltips hingehören: Root-`CLAUDE.md`, Abschnitt „Tooltips".
- `time_utils.py` — Stunden, KW-Labels, `format_iso_date`/`format_iso_datetime` (Anzeige;
  Zeitpunkte in Ortszeit, Kalendertage unverändert, s. Wurzel-`CLAUDE.md`, „Datumsformat“) und
  `local_date_of_iso` (UTC-Stempel → lokales Datum, zum **Vergleichen**;
  s. Sync-Status-Label).
- `auto_update.py` — die Auto-Update-Policy samt **dem einen** Guard für jeden
  Update-Download (R9, Xveyn#123). Der `UpdateCoordinator` baut das einzige `AutoUpdater`-Exemplar
  (Runner `App._bg`, `on_ready` = Banner) und reicht es über
  `open_settings_dialog(..., auto_updater=…)` an den Updates-Tab. Beide
  Auslöser — `UpdateCoordinator.on_check_result` und der Check des Tabs — rufen
  `maybe_start`; wer nachfragt, während schon still geladen wird, hängt sich
  mit `on_progress`/`on_finished` an den laufenden Download, statt selbst zu
  laden. Der Ein-Klick-Weg des Tabs belegt denselben Guard
  (`acquire_manual`/`release_manual`) und entscheidet seinen Ausgang über
  `manual_outcome(ok, dialog_alive)`. `is_ready(release)` sagt nur lesend, ob
  für ein Release schon eine geprüfte Datei auf das Beenden wartet (der
  Updates-Tab zeigt damit „Update bereit“ aus dem gespeicherten Stand, ohne
  `maybe_start`). Der stille Weg persistiert unabhängig
  davon, ob ein Dialog offen ist — die „Dialog zu"-Hälfte der alten
  Vier-Felder-Tabelle gibt es nur noch für den manuellen Weg.
- `holidays_de.py`, `paths.py` (`get_base_path` Frozen-vs-Repo), `updater.py`
  (GitHub-Releases, stdlib-only, Frequenz über `update_check_frequency`, Pre-Release-Opt-in über `prerelease_updates_enabled`), `changelog.py`
  (lädt/parst den Changelog-Abschnitt einer Release-Version vom GitHub-Tag), `platform_open.py`, `logging_setup.py`,
  `version.py` (einzige Versions-Quelle).
  `get_resource_path()` ist das Gegenstück: gebündelte Programmdaten
  (`sys._MEIPASS`), nicht Nutzerdaten. Icon-/Asset-Zugriffe gehen über diese
  Funktion — über `get_base_path()` fanden sie auf Linux und macOS nichts.
- Weitere Tk-freie Bausteine (Beschreibung je Modul in der Root-`CLAUDE.md`, „Struktur“):
  `self_update.py` (Asset laden, gegen `SHA256SUMS` prüfen, anwenden; Regeln unter „Update-Weg“
  dort), `mime_message.py` (Mail-Nachricht für Gmail und SMTP, zwei der drei UTF-8-Pflichten),
  `startup_info.py` (die zwei Startzeilen des Logs), `startup_failure.py` (Text der Meldung bei
  gescheitertem Start, #620), `netinfo.py` (LAN-Adressen der
  Handy-Instanz), `qr.py` (QR-Matrix für den Koppel-Dialog), `topmost_relief.py` (hebt „Immer im
  Vordergrund“ während eines Schlüsselbund-Prompts auf; `App` baut `TopmostRelief` und hängt es
  per `keyring_store.set_activity_hook` an), `scale_watch.py` (s. `dpi.py` unten; der zugehörige Banner `scale_banner.py` ist Tk-Code).
- `src/desktop_entry.py` — Freedesktop-`.desktop`-Dateien: schreibt den
  Menüeintrag (`$XDG_DATA_HOME/applications/`, Fallback `~/.local/share/…`)
  und besitzt die `Exec=`-Quoting-Regel (`exec_line`, Audit N17), die
  `autostart.py` mitbenutzt — `autostart.py` schreibt sein `[Desktop Entry]`
  aber weiterhin selbst (andere Keys, kein gemeinsamer Renderer). `ensure_icon`
  legt eine persistente Icon-Kopie im Datenverzeichnis ab, weil `Icon=` den
  AppImage-Mount überleben muss.
- `autostart.py` — plattformabhängig (Windows-Registry HKCU Run / macOS-LaunchAgent / Linux-.desktop). Der Linux-Eintrag liegt in `$XDG_CONFIG_HOME/autostart` (nur absolute Werte, sonst `~/.config`; `linux_desktop_path()`, im App-Tab als „Eintrag: …“ unter dem Schalter); Ausschalten und „Zeiterfassung entfernen“ räumen zusätzlich `~/.config/autostart` ab, wo bei abweichendem `XDG_CONFIG_HOME` ein wirkungsloser Eintrag stehen kann.
  Windows-Backend nutzt den **Registry-Wert `Zeiterfassung`** (Wertname = `installer.iss` → strukturell
  ein Eintrag); `import winreg` lazy (CI-Ubuntu). `is_autostart_enabled()` liest den echten Zustand
  (Registry-Wert **oder** Alt-Startup-Shortcut als Fallback, falls Migration scheitert).
  `migrate_legacy_autostart()` überführt Alt-Shortcuts in den Registry-Key, ist aber frozen-gated
  (Repo-Modus: No-op, würde andernfalls python.exe+Repo ins Register schreiben und bestehende
  Shortcuts beschädigen).
- `secure_file.py` — Zugriffsschutz für die lokal abgelegten Secrets: `token.json`
  (`oauth_utils.write_token_json`), `instance-secret` (`single_instance._write_secret_atomic`),
  `webhooks.json` (`webhook_store._save_to_disk` — enthält Auth-Token/HMAC-Secrets der
  konfigurierten Webhooks), `smtp.json` (`smtp_store._save_to_disk` — enthält, nur ohne
  Schlüsselbund, das SMTP-Passwort im Klartext), `api-token` (`api_auth._write_token_atomic`
  — Bearer-Token der lokalen API), `mobile_keys.json` (`mobile_keys`), `mobile_relay.json` (`mobile_relay_store`) und `mobile_box.json` (`mobile_box_store`). **Alle laufen über
  einen Helfer, `write_secret_bytes`** (`write_secret_text`/`write_secret_json` bauen darauf
  auf; #246): Temp-Datei anlegen und schließen → `chmod 0600` → `harden_windows_acl` →
  **erst dann** schreiben (`flush` + `fsync`) → `os.replace` (5× Retry bei
  `PermissionError`). Gehärtet wird also die noch *leere* Datei: ein Secret steht nie in einer
  Datei mit geerbten Rechten. Geschlossen und neu geöffnet wird, damit `icacls` nie gegen
  ein offenes Handle läuft, und zwar ohne Anlegen (`"r+b"`, #595): eine inzwischen
  verschwundene Temp-Datei entstünde sonst ungehärtet neu. `tests/test_secret_writers.py` geht durch den öffentlichen Einstieg
  jedes Schreibers und hält Reihenfolge, Aufräumen und Retry fest; ein Quelltext-Test lässt
  `harden_windows_acl` nur in `secure_file` und für die *vorhandene* Datei in `api_auth`
  zu — ein eigener Ablauf fiele dort durch.
  Unter Windows ist chmod ein No-op, deshalb dort zusätzlich `icacls /inheritance:r
  /grant:r <user>:(F)` (Audit M8): geerbte ACEs (u.a. SYSTEM, lokale Administratoren) raus,
  genau ein Berechtigter bleibt. **Vollzugriff** statt R/W, weil das spätere `os.replace`
  DELETE auf der Zieldatei braucht; **auf der leeren Temp-Datei**, damit die Datei nie kurz
  mit geerbten Rechten am Zielpfad liegt. Best-effort und nie fatal (fehlendes `icacls`, kein
  benennbarer Principal → loggen und weiter): ungehärtet ist der Status quo, eine
  gescheiterte Persistenz wäre eine Regression. Eigenes Modul, damit `single_instance`
  nichts aus dem OAuth-Umfeld importieren muss (und keiner den privaten Namen des anderen
  nutzt, Audit N17). Wer ein weiteres Secret ablegt, ruft `write_secret_bytes` und trägt den Schreiber in `tests/test_secret_writers.py` ein.
  **Aufrufhäufigkeit:** der Helfer hängt an `write_token_json`, läuft also bei *jedem*
  Token-Refresh in Mail-, Drive- und Kalender-Pfad — ein `icacls`-Subprozess pro
  Refresh, nicht einmalig beim Anlegen. Unkritisch, weil alle diese Pfade in den
  Worker-Threads des `BackgroundTaskRunner` laufen (die UI blockiert nicht) und der
  Aufruf ein `timeout=15` trägt. Wissen fürs Debugging: liegen die Daten auf einem
  hängenden Netzlaufwerk, verzögert sich der Token-Schreibvorgang um bis zu diese
  15s pro Refresh. Wer den Helfer in einen UI-Thread-Pfad hängt, muss das prüfen.
  **Mit verfügbarem Schlüsselbund (#101) tragen `token.json`, `webhooks.json` und
  `smtp.json` das eigentliche Secret nicht mehr im Klartext** (`instance-secret`
  bleibt Klartext) — `token.json` nur noch `refresh_token_key`,
  `webhooks.json` nur `secret_location`, `smtp.json` nur `password_location`;
  `write_token`/`write_token_json` und die beiden `_save_to_disk` bleiben aber
  unverändert die Schreibpfade, über `write_secret_bytes` gehärtet, weil ohne
  Schlüsselbund (oder im Alt-Format) das Secret weiterhin dort landet.
- `api_auth.py` — Authentifizierung der lokalen HTTP-API (#92), Tk-frei und
  ohne Socket. Token (`secrets.token_urlsafe(32)`, Datei `api-token`, gehärtet
  wie `instance-secret`) und `authorize(method, headers, policy, verifier)` als
  Stelle der Tore (Methode → Host → Origin → `Sec-Fetch-Site` → Bearer →
  Content-Type). Die Tore selbst stehen in `_gate`, das auch `authorize_public`
  (ohne Token, für `/v1/pair`) nutzt; der Preflight des Servers prüft Host und
  Origin ein drittes Mal für sich (kein Token im Preflight). **Fail-closed:** ohne lesbares/schreibbares Token
  gibt es keins (`load_or_create_token` → `None`), die API bleibt aus — anders
  als `single_instance`, das unauthentifiziert weiterläuft. `Policy` und
  `Principal.scopes` sind die Nahtstellen für die LAN-Freigabe (#221). `read_token` liest das Token
  rein lesend (kein Anlegen, kein Härten) — für „Token kopieren“. Den Server der lokalen API prüft
  `file_token_verifier` (#607) gegen die Datei selbst: vor jeder Prüfung ein `stat`, bei geänderter
  Signatur (Inode, Größe, Änderungs- und Zustandsänderungszeit; unter Windows ist letztere die
  Erstellzeit) liest er neu, ohne Anlegen und ohne
  `icacls` (er läuft in den Verbindungs-Threads); unter POSIX zieht er eine für andere lesbare Datei per
  `chmod` auf 0600. Eine extern geänderte, gelöschte oder rotierte Datei wirkt so bei der
  nächsten Anfrage; fehlt sie oder ist sie ungültig, wird jede Anfrage abgelehnt (401), der Server läuft
  weiter, und angelegt wird erst mit „Neu erzeugen“ (`rotate`, im Tab auch ohne lesbares Token bedienbar,
  `tab_rules.token_buttons`) oder beim nächsten Einschalten (`load_or_create_token`). Gemerkt wird nur
  ein Stand mit gleicher Signatur vor und nach dem Lesen, nie ein Lesefehler; eine Datei mit jüngerer
  Änderungszeit als 2 s wird bei der nächsten Anfrage erneut gelesen (grobe Zeitauflösung). Geloggt
  wird nur ein Zustandswechsel, mit Fehlerart und errno, nie mit Pfad.
  Server, Routen und Lebenszyklus: `api_server.py`, `api_routes.py`,
  `api_service.py` (unten).
  **`load_or_create_token` und `rotate_token` blockieren** (Windows: `icacls`
  bis 15 s, Retry von `os.replace`) — nur über `BackgroundTaskRunner.run`, nie
  im UI-Thread. Beide laufen unter einer Prozess-Sperre (`_TOKEN_LOCK`): zwei gleichzeitige
  Erststarts erzeugen sonst zwei Tokens, von denen nur eines in der Datei steht. Die Datei
  liest höchstens 1025 Byte; was größer als 1024 ist, gilt nicht (auch nicht mit Leerraum
  vor dem Token). `ApiService.rotate` reicht das frische Token an den Neustart weiter,
  statt es erneut zu lesen und ein zweites Mal zu härten. Eine vorhandene Token-Datei wird beim Laden auf Besitzer-only
  nachgezogen; ein Token, das nicht genau dem erzeugten Format (43 Zeichen)
  entspricht, wird ersetzt.
- `api_routes.py` — Routing und Antworten der lokalen API (#92), Tk-frei und
  ohne Socket: `handle(request, ctx, principal)` über eine Routentabelle
  (Methode, Muster, Handler, **Scope**). Lesend: `GET /v1/status`,
  `/v1/entries`, `/v1/entries/{date}`. Auswertungen: `/v1/summary/…`, `/v1/categories`,
  `/v1/holidays/{year}` (Rechnung in `api_summary`). Die Daten kommen über `Storage.get_all()`/
  `get()` (nehmen den `data_lock` selbst, liefern Kopien) — die lesenden Routen
  halten keinen Lock. `PUT`/`DELETE /v1/entries/{date}` prüfen, machen den Konfliktcheck
  und speichern unter `ctx.data_lock` (der geteilte Store-`RLock`) und melden `ctx.on_change`
  erst NACH dem Lock und nur bei einer Änderung (App: `_marshal_to_ui(_refresh)`); ein Fehler
  in `on_change` macht aus einem gespeicherten Schreibzugriff keine 500. Strikte Datumsform (`[0-9]{4}-[0-9]{2}-[0-9]{2}`,
  nicht `\d`, nicht `fromisoformat` allein: das nähme `20260105` und `2026-W01-1`),
  unbekannte und doppelte Query-Parameter sind 400. `limit` (nur `GET /v1/entries`, #608) begrenzt die
  Zahl der Tage, die Antwort trägt dann zusätzlich `next_from` (`null` am Ende); ohne `limit` bleibt sie
  `{"entries": …}`. Ein Programmfehler wirft
  durch; der Server macht daraus eine 500 ohne Details.
- `api_vacation_write.py` + `vacation_plan.py` — Urlaub in der lokalen API (#239, PR 7). `parse_vacation_body` prüft den Body als Fremddaten (`name`, `from`, `to`, genau eines von `hours_per_day`/`total_hours`, optional `day_hours`; höchstens 366 Tage) und baut die Eingabe des Planers; **gerechnet wird nicht dort**, sondern in `vacation_plan.plan_vacation_save` — derselben Funktion wie im Urlaubs-Dialog (Arbeitstage, Feiertage über `settings["state"]`, `apportion_minutes`, 24-h-Grenze, Overrides), die dafür aus `dialogs/vacation_dialog.py` Tk-frei nach `vacation_plan.py` gezogen wurde (der Dialog importiert sie unter den alten Namen zurück; `blocking_days` ebenso). Die Routen `GET /v1/vacations[/{id}]`, `POST /v1/vacations`, `DELETE /v1/vacations/{id}` stehen in `api_routes`: kein `PUT` (Bearbeiten = Löschen + Neuanlegen, die Tageswerte-Frage von `prune_overrides` stellt sich so nicht), gelöscht wird immer die ganze Periode. `POST` prüft unter `data_lock` die Sperre durch Ist-Zeit/aktive Reservierung (`blocking_days`, nur Tage mit Minuten > 0) und fängt `VacationStore.save`-`ValueError` als `409 vacation_overlap`; ohne Bundesland trägt die Antwort die Warnung `no_state`. Danach `ctx.on_change` und `ctx.on_vacations_change` (App: `_on_remote_calendar_data_changed` → `trigger_reconcile`, derselbe Hook wie bei Reservierungen und Handy); `DELETE` stößt den Abgleich nur an, wenn die Periode eine `gcal_event_id` trug (wie `App._delete_day`). Die Perioden erscheinen ungekappt.
- `api_sick_write.py` — Krankheit in der lokalen API: `parse_sick_body` (`from`/`to`, optional `basis`, `day_hours`; höchstens 366 Tage) als Fremddaten; gerechnet wird in `sick_plan` (`prefill`, `plan_sick_save`) wie im Dialog. `GET /v1/sick` (Blöcke, ungekappt), `POST /v1/sick` (bestehende Tage behalten ihre Minuten, `day_hours` gewinnt; `409 work_on_sick_days`, Reservierungen bleiben), `DELETE /v1/sick/{date}` (ganzer Block). `PUT /v1/entries` an einem Krankheitstag mit Minuten > 0 ist `409 sick_day`, ein neuer Urlaub darüber `409 sick_on_vacation_days`. `summarize` trägt `sick_minutes` und `sick_capped_days` (über `absence.cut_absences`). Prüfen, Planen und Speichern laufen unter `data_lock` (nach `_refuse_while_closing`, `503 shutting_down`); `ctx.on_change` kommt nach dem Lock und nur, wenn sich Tage geändert haben (`changed` in der Antwort; sie ist der ganze entstandene Block, er kann vor `from` beginnen, wenn der Zeitraum einen Block berührt). Die Antwort trägt `basis_used` und `warnings` (`no_state` mit eigenem Text, `sick_on_vacation`, `average_fallback`); ein neuer Urlaub über einem lebenden 0-Minuten-Krankheitstag warnt mit `vacation_on_sick_day`. `summarize` nennt dazu `sick_on_vacation_days` (die unter Krankheit entfallenen Urlaubsminuten). Unterschiede zum Bericht: kein Kategorie-Filter, `workweek_only` gilt nicht, „Krankheit gewinnt“ immer. Das Log nennt nie Datum oder Minuten, die Zeile jeder Anfrage maskiert ISO-Daten (`api_server.log_message`).
- `api_reservation_write.py` — Schreibpfad der lokalen API für Reservierungen (#239), Tk-frei, nimmt Fremddaten: `parse_reservation_body` (Slot-Regeln der Ist-Zeiten über `parse_slots`, dazu optionales `pause` (fehlt der Schlüssel, bleibt er im Ergebnis weg; ungültig → `422 invalid_pause`, Pause ≥ Spanne → `422 invalid_slots`) und nie `gcal_event_id`; `send_reminder_minutes` 0–120 oder `null`, höchstens an einem Slot; liefert zusätzlich `reminder_given`, ob der Body das Feld überhaupt nennt) und `check_reservation_day` (heute bis heute + `HORIZON_DAYS`, dieselbe Grenze wie im Handy-Abgleich). Die Routen `GET /v1/reservations[/{date}]`, `PUT`/`DELETE /v1/reservations/{date}` stehen in `api_routes`: **Lesen** braucht nur den Store, **Schreiben** zusätzlich `reservations_enabled` (sonst `409 reservations_disabled` mit Hinweis auf die Einstellung — Reservierungen, die die App nicht zeigt, wären unsichtbar und nicht löschbar). Prüfen und Speichern laufen unter `data_lock`, danach `ctx.on_change` und `ctx.on_reservations_change` (App: `_on_remote_calendar_data_changed` → `trigger_reconcile`, gleicher Abgleich wie nach dem Tages-Dialog; gemeinsamer Hook mit der Handy-Instanz). Ohne `send_reminder_minutes` im Body übernimmt ein `PUT` die bisherige Markierung positionsweise; ohne `pause` an einem Slot erbt er `reservations.inherit_pause` (gleicher Index, gleiche Zeiten, sonst 0) — **vor** dem Vergleich mit dem Bestand, damit ein unveränderter Body kein `changed` ist. GET und PUT-Antwort liefern `pause` je Slot immer.
- `api_entry_write.py` — Schreibpfad der lokalen API für Ist-Zeiten (#92), Tk-frei: nimmt
  **Fremddaten** und bildet die Regeln nach, die die UI an ihren Eingängen durchsetzt und
  `Storage` nicht kennt. `parse_day_body` (strenges JSON — kein `NaN`, keine doppelten
  Schlüssel, `RecursionError` ist 400, UTF-8 mit oder ohne BOM —, genau `HH:MM`, nur die vier
  Felder, Kategorie ohne Unicode-Klassen `Cc`/`Cs` und ohne Endung `*` bzw. den Text „(ohne Kategorie)“ (die UI macht beides beim nächsten Speichern rückgängig, `slot_rows.category_from_display`; die Konstanten sind in `api_entry_write` gespiegelt, ein Test hält sie gleich): ein einzelnes Surrogat ließe sich nicht
  als UTF-8 schreiben und machte jedes spätere Speichern des Stores unmöglich — `validate_slots`),
  `check_date_range` (2000–2100), `check_day_writable` (ungelöster Sync-Konflikt: `PUT` und
  `DELETE`; Urlaubsminuten > 0: nur `PUT`, 0-Minuten-Tage bleiben frei) und `warnings_for`
  (Wochenlimit/Pausenpflicht gegen den simulierten Stand nach dem Speichern, nie ein Fehler —
  auch nicht bei ungewöhnlich gespeicherten Daten: jede Prüfung ist für sich abgesichert).
  Hält keinen Lock; den nimmt der Aufrufer um Prüfen und Speichern gemeinsam.
  **Notiz (Xveyn#519):** `parse_slots(..., allow_note=…)` lässt `notiz` je Slot nur für Ist-Zeiten zu
  (`parse_day_body`, Handy-Abgleich), geprüft über `slot_notes.check_note` (Verstoß in der lokalen API
  `422 invalid_note`, im Handy-Abgleich `422 invalid_entry`).
  Reservierungs-Slots lehnen `notiz` weiter als unbekanntes Feld ab. In `api_routes` liefert `_wire_slots`
  `notiz` an jedem Slot immer (`""` ohne); beim `PUT` erbt ein Slot ohne Feld die Notiz des bisherigen
  Slots mit gleicher Startzeit, ein Slot mit Feld (auch `""`) gilt wie angegeben.
- `api_summary.py` — Auswertungen der lokalen API (#92), Tk-frei, rein: Pfad-Parser (`parse_week`, `parse_month`, `parse_year`, nur ASCII-Ziffern, `fromisocalendar` entscheidet über KW 53), `summarize` (Tage, Kategorien, `weeks[]` mit Wochenlimit, Pausenwarnungen, Urlaub und Krankheit über `absence.cut_absences`, Krankheit gewinnt; `sick_minutes`/`sick_capped_days`), `category_names`, `holidays_for`. Gerechnet wird über **Minuten je Slot**; gespeicherte Slots sind Fremddaten, ein ungewöhnlicher Slot zählt 0 Minuten und wird geloggt. Schlüssel zählen nur als echter Kalendertag (`_is_day_key`: `2025-12-32` passt auf die Form, nicht auf den Kalender), Urlaubsminuten nur zwischen 0 und 1440; `VacationStore.day_minutes` überspringt Perioden ohne lesbare `days`. Die Routen (`/v1/summary/week|month`, `/v1/categories`, `/v1/holidays`) in `api_routes` holen nur den Snapshot (`Storage.get_all()`, `VacationStore.day_minutes()`, `SickStore.day_minutes()`), halten keinen Lock und melden nie `on_change`.
- `api_server.py` — HTTP-Server, seit #221 für zwei Instanzen gebaut: die lokale API (Loopback, ein Token) und die Handy-Instanz (LAN, Gerätetoken) teilen sich ihn und unterscheiden sich in der **`Surface`** (`dispatch`, `route_methods(path)` für den Preflight **und** das `Allow` eines 405 (RFC 9110: die Methoden der Zielressource), `methods` (Vereinigung aller Routen) nur als `Allow` für einen unbekannten Pfad, `public` = exakte (Methode, Pfad)-Paare ohne Token, `cors`); `ApiServer(context, …)` baut ohne Angabe die lokale (`local_surface`). Ein Prüfer liefert `Principal | Denied | None` (`Denied(code)` → `401 <code>`).
  Ein Daemon-Thread mit eigener `handle_request()`-Schleife (kein
  `serve_forever()`/`shutdown()`: `shutdown()` wartet, bis die Schleife verlassen
  wurde, und blockiert für immer, wenn der Thread nie dorthin kommt — Preis der
  eigenen Schleife sind rund zehn Aufwachvorgänge pro Sekunde), pro Verbindung ein
  Daemon-Thread. Reihenfolge je Anfrage: doppelte Header → 400; bei `cors=True` ein
  `OPTIONS` als Preflight (Host, Origin, Methode; kein Token, kein Store, `204` ohne
  Body, Antworten ohne CORS-Header, wenn abgelehnt); sonst `api_auth.authorize` (an einer
  öffentlichen Route `authorize_public`), `Transfer-Encoding` → 400, Body lesen
  (Limit 1 MiB), `surface.dispatch` (lokal `api_routes.handle`). Bind-Adresse aus
  `Policy.bind_host` (lokal Loopback, die Handy-Instanz die gewählte LAN-Adresse, nie
  `0.0.0.0`); `server_bind` umgeht `socket.getfqdn` (hängt bei kaputtem
  DNS) und setzt unter Windows `SO_EXCLUSIVEADDRUSE` statt `SO_REUSEADDR` — sonst
  könnte ein anderer lokaler Prozess den Port zusätzlich binden und Token
  mitlesen. `send_error` ist überschrieben: JSON statt HTML-Seite, und bei einem Fehler schon in der Anfragezeile (`GARBAGE`, `HTTP/2.0`; die stdlib steht dort noch auf `HTTP/0.9` und schriebe keine Statuszeile) wird auf `HTTP/1.0` gehoben. Scheitert `start()` nach dem Bind (Thread-Start, Richtlinie), schließt es das Socket wieder — der Port bleibt nicht belegt. **CORS:** nur bei
  `cors=True` — jede Antwort auf eine Anfrage mit der erlaubten Origin trägt
  `Access-Control-Allow-Origin` (Echo) + `Vary: Origin`, auch Fehler (die PWA muss
  `token_expired` lesen können), ein abgelehnter Preflight aber nie; eine fremde Origin
  bekommt nie einen, `Allow-Credentials` nie. Die lokale API sendet nie einen
  CORS-Header. **Last:** höchstens 32 gleichzeitige Verbindungen (darüber wird
  im Accept-Thread sofort geschlossen — angenommen wird vor der Auth, ohne die
  Grenze könnte ein lokaler Prozess Threads und Dateihandles der ganzen App
  aufzehren; die Handy-Instanz zusätzlich höchstens `mobile_service.MAX_CONNECTIONS_PER_CLIENT` (8) je Absender-IP, `ApiServer(max_per_client=…)`, gezählt im Accept-Thread unter eigenem Lock, der Eintrag verschwindet mit der letzten Verbindung; bremst ein Gerät, keinen Angreifer mit mehreren Adressen), 15 s Gesamtfrist je Verbindung (das Socket-Timeout gilt nur je
  `recv()`), Lingering close (erst `SHUT_WR`, dann kurz leer lesen: kein RST mit
  ungelesenem Body, kein `TIME_WAIT` auf dem API-Port). Verbindungsabbrüche und
  Timeouts loggen nur auf DEBUG; ein Body-Timeout ist 408. `set_verifier` tauscht den Prüfer ohne Neustart (Token-Rotation: ein frischer `file_token_verifier` ohne gemerkten Stand).
- `mobile_routes.py` / `mobile_service.py` — die Handy-Instanz (#221) auf demselben `ApiServer`. `mobile_routes`: exakte Pfade, keine Query-Parameter. `POST /v1/pair` ist die einzige öffentliche Route; sie nimmt nur einen **Umschlag** (Klartext oder falsche Version = `400 invalid_protocol` mit `supported_protocol` im Fehler, ohne den Code anzufassen), den `PairingSession.try_open` mit dem aus dem aktiven Kopplungscode abgeleiteten Schlüssel öffnet. Alles, was sich nicht öffnen lässt — falscher, abgelaufener, verbrauchter Code, „kein Code aktiv“, ungültiger Inhalt (auch eine ungültige `device_id`, sie steckt im verschlüsselten Inhalt) —, ist dieselbe `403 invalid_code`, ohne Zähler und ohne Sperre. Die Antwort trägt Token und den frischen zufälligen Geräteschlüssel, verschlüsselt. `POST /v1/sync` ist ein Umschlag (`seq` streng steigend, sonst `409 replay`; `400 decrypt_failed` bei falschem Schlüssel/Zusatzdaten; `401 encryption_required` bei einer Kopplung ohne Schlüssel; `503 key_unavailable`, solange der Schlüssel noch nicht aus dem Schlüsselbund geladen ist — nie blockieren), liest den Datensatz unter `devices_lock` neu und prüft das vorgelegte Token **gegen den frischen Stand** (`_still_valid`: ein Widerruf, eine Erneuerung, ein erneutes Koppeln oder der Ablauf kann zwischen Prüfer und Handler liegen; ob das Token jetzt das *vorherige* ist, bestimmt der frische Datensatz, nie der `via_previous` des Prüfers — sonst verdrängt eine wiederholte Anfrage ein noch nie ausgeliefertes Token), ruft `mobile_sync.perform_sync` und erneuert **erst danach** das Token (`renew(…, keep_previous=principal.via_previous)`) und speichert `last_pull_at` im selben Abschnitt (Vertrag #254: ein wiederholter Erstabgleich erzeugt keinen zweiten Konflikt); bei jeder Ablehnung bleiben Token und `last_pull_at` unverändert, ebenso bei einer Antwort, die nicht in `response_capacity` passt (Relay, #538: angewendet, versiegeltes `413 response_too_large`) (der Zähler `last_seq` wird nach **jedem** entschlüsselten Paket gespeichert, auch bei einem unerwarteten Fehler). Sperrreihenfolge `devices_lock` → `sync_guard` → `data_lock`. `mobile_service`: wie `ApiService` (`apply()` im Worker, `shutdown()`/`reopen()`), aber ohne Token-Datei; bindet `pick_address(mobile_address, lan_candidates())`, nie `0.0.0.0`, `allowed_hosts` genau `<ip>:<port>`, `allowed_origins` genau `PWA_ORIGIN`. Eine verschwundene Adresse ist `error`/`address_gone` und startet **nichts** (kein stiller Wechsel); das Stoppen eines laufenden Servers (und das Ausschalten der Handy-Erfassung) schließt die Kopplungssitzung; lief keiner (keine LAN-Adresse), bleibt sie offen, weil sie dem Relay-Weg gehören kann (`RelayService.open_pairing`). Geräteverwaltung (`list_devices`, `revoke`, `revoke_all`) und `pair_link` liegen im Dienst, weil sie den `devices_lock` teilen; `revoke`/`revoke_all` schreiben, also im Worker; `list_devices`, `key_locations` und `can_test` lesen die Lesestände ohne Sperre (`MobileStore.view`, `MobileKeyStore.where`, `MobileRelayStore.get`) und dürfen im UI-Thread laufen (#260): `MobileStore` hält seine Sperre bei jedem Abgleich über `fsync`, Schlüssel- und Relay-Store über `write_secret_json` (unter Windows `icacls`, bis 15 s), und der Reiter „Mobil“ liest alle 500 ms. Settings `mobile_enabled`/`mobile_port`/`mobile_address` und `mobile_notice_accepted` (der Hinweis beim ersten Einschalten wurde bestätigt) sind gerätelokal. **Verdrahtung:** `main.py` baut den `MobileStore` (`mobile_devices.json`), `App(mobile_store=…, mobile_keys=…)` den `MobileService` (nur mit beiden; sonst `self._mobile = None`, alle Aufrufstellen prüfen darauf); `main.py` baut daneben `MobileKeyStore` (`mobile_keys.json`) und `MobileRelayStore` (`mobile_relay.json`) und reicht sie mit; `_apply_mobile_setting` läuft beim Start und nach jedem Speichern der Einstellungen, `shutdown()` in `_quit_with_sync_push` (vor dem finalen Push), `remove_application` (vor jedem Worker) und `restart_for_scaling` (vor dem Spawn, bei Fehlschlag `reopen()` und `apply()`); `tests/test_mobile_wiring.py` hält das am Quelltext fest. **Relay-Dienst:** `main.py` baut `MobileBoxStore` und `MobileBoxCursor` (Datenordner), `App(mobile_box_store=…, mobile_box_cursor=…)` den `RelayService` direkt nach dem `MobileService` und hängt ihn über `set_box_cleanup` an dessen Geräteverwaltung und über `set_lan_pair_hook` an die Kopplung im WLAN (#653: `_pair` ruft `MobileContext.on_lan_paired` nach `on_paired`, außerhalb der Gerätesperre und nur ohne `ApiRequest.via_relay`); `_apply_mobile_setting` ruft zusätzlich `RelayService.apply`, `shutdown()` läuft an denselben drei Stellen **nach** `MobileService.shutdown()`, und `restart_for_scaling` ruft bei Fehlschlag `reopen()` und `apply()`; `tests/test_relay_wiring.py` hält das am Quelltext fest. Ohne Stores bleibt der Dienst `None`. Der Reiter „Mobil" (`tab_mobile.py`, nur mit Dienst) schreibt wie `ApiTab` nur die Formularfelder; Koppeln und Widerrufen wirken sofort, Widerruf über den Runner. Der Koppel-Dialog (`mobile_pair_dialog.py`, Modus „lan“ oder „relay“, s. `relay_service.py` oben) schließt beim Verlassen die Kopplungssitzung, das Stoppen des laufenden Servers tut es ebenso. Scheitert das Speichern des Geräts, nachdem der Code eingelöst ist (Platte voll, Datei gesperrt), loggt `_pair`, ruft `MobileContext.on_pair_failed` (Dienst: Zähler `pair_failures`) und wirft weiter — das Handy bekommt die allgemeine 500; der Dialog vergleicht den Zähler mit dem Stand beim Öffnen des Codes und zeigt „Koppeln fehlgeschlagen“ (`tab_rules.pair_poll_view`, Zustand `failed`) statt „abgelaufen“. Regeln zur Verträglichkeit mit älteren und neueren PWA-Ständen (additiv vs. brechend, eingefrorene Vorgänger-Fixtures): `pwa/CLAUDE.md`, Abschnitt „Kompatibilität“. Lesefenster (#250): das Fenster der Antwort reicht von `heute − Fenster` bis `heute + WINDOW_AHEAD_DAYS` (14, #265; die Antwort nennt es als `window_ahead_days`, die Tage nach heute zählen nicht ins Budget); die Anfrage trägt optional `window_days` (Wunsch), die Antwort `window_days` (gewährt, `mobile_sync.grant_window` auf `mobile_window_max_days` geklemmt, von `fit_window` auf das Mengenlimit gekürzt) und `window_max_days`; die Route liest die Einstellung bei **jedem** Abgleich, eine geänderte Obergrenze wirkt also sofort.
- **Abmeldung durch das Handy (#499).** `POST /v1/unpair` (`mobile_routes._unpair`) hat dieselbe Prüfung wie `/v1/sync` (Token gegen den frisch gelesenen Datensatz, `seq`, Entschlüsseln mit Pfad `/v1/unpair`). Fehlt der Geräteschlüssel noch im Cache (kurz nach dem Start läuft der Relay-Abgleich vor dem Laden der Schlüssel), wartet `_await_key` **vor** der Gerätesperre höchstens `KEY_WAIT_SECONDS` (5 s) auf das Nachladen, im Server- bzw. Relay-Arbeitsthread; ohne das würde die Abmeldung beantwortet, aber nie wieder zugestellt. Sonst gilt „nie blockieren“ (`503 key_unavailable`). Die Route widerruft den Datensatz mit `mobile_pairing.revoke_by_device` (`revoked_by="device"`, `revoked_at`) und antwortet verschlüsselt `{ok: true}`; erst nach dem Freigeben der Sperren ruft `MobileContext.on_unpaired(device_id, name)`. `MobileService._on_unpaired` räumt im Worker auf (`_release_device`: Schlüssel, Relay-Geheimnis samt Push-Objekt, Relay-Box — derselbe Schwanz wie `revoke`) und reicht den Namen an `App._on_mobile_unpaired`, das über `_marshal_to_ui` den Hinweis zeigt (`unpair_notice.py`: Dialog bei sichtbarem Fenster, Tray-Toast bei verstecktem, sonst Log mit nur der ID). Die Sync-Antwort trägt `unpair: true` (Fähigkeit). Über den Relay liegt die Anfrage in der Box, bis der Desktop sich verbindet; `relay_adapter` antwortet einer wiederholten Zustellung mit `token_revoked`. Der Reiter „Mobil“ zeigt ein so getrenntes Gerät weiter („vom Handy getrennt am …“, `tab_rules.visible_devices`/`is_device_unpaired`), der Knopf heißt dann „Entfernen“ und ruft `MobileService.dismiss` (entfernt nur solche Datensätze; vom Desktop widerrufene bleiben für die Neukopplungs-Erkennung).
- `api_service.py` — Lebenszyklus der lokalen API: `ApiService(settings, base_path,
  context, run=…)`. `apply()` liest `api_enabled`/`api_port` (beide gerätelokal) und
  bringt den Server im **Worker** in den passenden Zustand (Token laden blockiert);
  Ergebnis ist ein `ApiStatus(state, port, reason)` mit Grund
  (`invalid_port`/`port_in_use`/`token_unavailable`/`start_failed`) für den
  Settings-Tab. Bei ungültigem Port wird **kein** Token angelegt. `shutdown()` wartet
  höchstens `lock_timeout` auf einen laufenden Start und sperrt weitere Starts —
  Beenden darf nie hängen, und beim Entfernen würde ein spät fertiges Token-Laden die
  Datei neu anlegen. `reopen()` nimmt das zurück (fehlgeschlagener Skalierungs-Neustart).
  `RefreshCoalescer` bündelt `ApiContext.on_change` zu **einem** ausstehenden Neuzeichnen
  (ein Backfill-Skript mit 365 PUTs queuete sonst 365 volle Grid-Refreshs). `ApiContext.closing`
  (aus `ApiService._closed`) lässt schreibende Routen unter dem Lock mit 503 ablehnen — der
  Sync-Push nimmt denselben Lock, nach `shutdown()` landet also nichts hinter dem Snapshot.
  `apply()` setzt sofort `starting` (Token-Laden blockiert unter Windows bis 15 s), und
  `_publish` meldet immer den **aktuellen** `.status`, nie das Ergebnis eines zu spät
  fertigen Workers. `rotate()` (Worker!) erneuert das Token und setzt dem
  laufenden Server einen frischen Datei-Prüfer (Ergebnis `RotateResult(ok, reason)`: `closed` nach `shutdown()`,
  `rotate_failed`, wenn das Schreiben scheitert) — unter demselben `_lock` wie der Start, sodass der Server nach
  jeder Verschränkung genau das Token akzeptiert, das in der Datei steht; scheitert das
  Schreiben (jede Ausnahme, nicht nur `OSError`), bleibt das alte gültig. War der Grund
  für die ruhende API `token_unavailable`, startet eine gelungene Rotation sie (über
  `_reconcile_guarded`, dieselbe Fehler-zu-Status-Umwandlung wie `apply()`). Hat
  `shutdown()` während der Rotation nach seinem Timeout aufgegeben, stoppt `rotate()`
  den Server auf **jedem** Ausgang (`_stop_if_closed`). `read_token()` liest rein lesend.
  `App` ruft `shutdown()` in `_quit_with_sync_push`, `remove_application` (vor jedem
  Worker) und `restart_for_scaling` (**vor** dem Spawn, der Port muss frei sein);
  `tests/test_api_wiring.py` hält das am Quelltext fest.
- `single_instance.py` — Tk-freier Single-Instance-Guard. Erste Instanz leitet einen Port aus
  `get_base_path()` ab und bindet einen Listener (`SO_EXCLUSIVEADDRUSE` Windows, `SO_REUSEADDR` Unix).
  Folgeinstanzen melden sich per SHOW/PING-Protokoll und beenden sich. `main.py` ruft `acquire()`
  vor dem Tk-Aufbau, `serve(show_fn)` danach. `App._quit_with_sync_push`, `remove_application` und
  `restart_for_scaling` rufen `release()`, ebenso `main._report_startup_failure`, wenn der Start vor dem
  Fenster scheitert (#620). Blockiert den Start nie — ist der Port von Fremd-Software belegt (keine ZEIT-OK),
  läuft die App ungeschützt weiter (geloggt, akzeptierter Degraded-Fall).
- `device_id.py` — stabile, hardware-abgeleitete Geräte-ID (`derive_device_id()`, SHA-256 mit
  App-Salt über Windows `MachineGuid`/macOS `IOPlatformUUID`/Linux `/etc/machine-id`) für installierte
  Builds; übersteht damit eine Neuinstallation, anders als eine reine Zufalls-UUID. `main.py::
  _ensure_device_id` nutzt das NUR bei `sys.frozen` — Repo-/Skript-Modus (`python -m src.main`) bleibt
  bewusst bei der alten, in `settings.json` persistierten Zufalls-UUID (sonst hätte eine parallel zu
  einer echten Installation laufende Dev-Instanz auf demselben Rechner dieselbe device_id). Resolver
  liefern `None` statt zu werfen; `_ensure_device_id` fällt dann ebenfalls auf die Zufalls-UUID zurück.
- `dpi.py` — Windows-DPI-Awareness (#157) und Linux-`Xft.dpi` (Xveyn#167). `main.py` ruft
  `init_system_scale(tk_version=tk.TkVersion)` **vor** `_create_root` (danach lässt Windows die
  Awareness nicht mehr ändern; unter Linux liest es `Xft.dpi` über libX11, nur unter Tk 8), danach
  `migrate_ui_scale(settings)` (einmalige Linux-Umrechnung eines ausgleichenden `ui_scale`) und
  `neutralize_xft_dpi()` (Tk sieht `Xft.dpi` im eigenen Prozess als 96, sonst skalierte sein
  Schriftbackend ein zweites Mal; ebenfalls vor `_create_root`), und reicht den Systemfaktor an
  `_apply_ui_scaling`, das `init_fonts(root, ui_scale × systemfaktor)` setzt und vorher per
  `pin_tk_scaling` `tk scaling` auf 96 dpi festnagelt (sonst vergrößerte Tk die Punkt-Schriften ein
  zweites Mal). `system_scale()`/`scale_hint()` speisen den Hinweis unter dem Skalierungsregler im
  App-Tab. `system_scale_changed()` liest `Xft.dpi` bei laufender App neu; darauf pollt
  `scale_watch.ScaleWatcher` (5 s, nur Linux) und meldet einen Monitorwechsel an `App`, die
  `scale_banner.ScaleBanner` zeigt (Neustart-Knopf) bzw. mit `auto_scale_restart` selbst neu startet
  (`scale_watch.may_auto_restart`). Regeln und Grenzen: Root-`CLAUDE.md`, „UI-Skalierung“. Tk-frei, Win32-Aufrufe als Default-Argumente (getestet in `tests/test_dpi.py`); jeder
  Fehler endet in Faktor 1,0 und dem alten, unscharfen Verhalten, nie in einem verhinderten Start.
  Unter macOS No-op. Begründung und Grenzen: Root-`CLAUDE.md`, „UI-Skalierung".
- `main.py::_hold_app_mutex` — hält einen benannten Win32-Mutex (`_APP_MUTEX_NAME`, nur installierte
  Windows-Builds) für die Prozesslaufzeit; reiner Existenz-Marker für `installer.iss` (`AppMutex=`
  dort muss exakt zum Namen hier passen). Setup erkennt darüber eine laufende Instanz und lässt den
  User sie manuell schließen (Retry-Dialog), statt des Default-Wegs (`CloseApplications`/Restart
  Manager), der bei aktivem Minimize-to-Tray scheitert (`App._on_close` behandelt das dabei
  gesendete `WM_CLOSE` nur als Fenster-Verstecken).
- `tray/` — Paket seit R7 (#51), Importpfad bleibt `src.tray`: `__init__.py` ist die
  Fassade (`TrayIcon`, `is_supported`, das macOS-Opt-in `_macos_tray_opt_in`, die Linux-Prüfung `_linux_tray_available`, `_select_backend`),
  `model.py` das backend-agnostische Menü-Modell (`build_menu_model` — die testbare
  Naht), und je ein Backend in `windows.py` (pystray), `mac.py` (natives
  NSStatusItem, margenheld/Zeiterfassung#88) und `linux.py` (StatusNotifierItem über
  D-Bus, margenheld/Zeiterfassung#42). Vorher lag der Windows-Backend in der Fassade,
  während die anderen beiden eigene Module hatten.
  **Zwei Regeln, die den Schnitt tragen:** `__init__` lädt mac/linux ausschließlich
  **lazy** in `_select_backend` (sonst zöge `src.ui → src.tray` PyObjC bzw. dbus_fast
  auf die falsche Plattform), und die Backends importieren `build_menu_model` aus
  `tray/model.py`, **nicht** aus dem Paket-`__init__` — so zeigt jede Kante nach unten.
  Das macOS-Backend ist dormant hinter der Opt-in-Env-Var `ZEIT_MACOS_TRAY=1`, bis
  sein manuelles Plattform-Gate grün ist. Das Linux-Backend hat seines seit 1.23.2
  bestanden (Plasma 6): `is_supported()` fragt dort per
  `tray.linux.watcher_available()` einen kurzen D-Bus-Aufruf (`NameHasOwner`), ob
  die Sitzung einen `org.kde.StatusNotifierWatcher` hat — die tatsächliche
  Abhängigkeit statt einer Desktop-Whitelist. Ohne Watcher (GNOME ohne
  AppIndicator-Extension) bleibt das Tray aus, bevor Minimize-to-Tray das Fenster
  in einen Infobereich schicken könnte, den es nicht gibt.

Das Tray-Icon läuft, sobald `minimize_to_tray`, `reminders_enabled` **oder** `send_reminder_enabled` aktiv ist (`ui.py::_apply_tray_setting`); ohne `minimize_to_tray` dient es ausschließlich als Toast-Kanal der Erinnerungen.

Die Menüeinträge kommen aus **`ui.py::App._tray_actions()`** — eine Liste `(label, callback,
visible)`, die alle drei Backends rendern (pystray-Schleife unter Windows, `tray.build_menu_model` unter macOS und Linux). Neue
Einträge gehören dorthin, nicht in ein Backend. Die Callbacks laufen im Backend-Thread und
marshallen selbst per `root.after(0, …)`. „Nach Updates suchen" (`UpdateCoordinator.tray_check`) ist der
einzige Eintrag mit eigenem Hintergrund-Job: er übergeht den Frequenz-Throttle des
Hintergrund-Checks, meldet sein Ergebnis in **jedem** Fall als Toast (`updater.
manual_check_toast_text`) und blockt über `_update_check_running` den Doppelklick.

Die `visible`-Callable wird auf allen drei Plattformen LIVE ausgewertet (pystray baut
das Popup neu, dbusmenu fragt vor jedem Öffnen `AboutToShow`, macOS wertet sie im
Menü-Delegate `menuNeedsUpdate_` vor jedem Öffnen aus).

## Dialoge (`src/dialogs/`)

Modale Tk-Dialoge, von `App` geroutet (Klick-Modell: Linksklick = bearbeiten, Rechtsklick =
löschen — siehe Root-`CLAUDE.md`): `entry_dialog` (Tages-Dialog, rein zum Speichern;
die Slot-Zeilen beider Blöcke baut seit R5 `slot_rows.SlotRowList` — beide
Blöcke mit Pause-Spalte (Reservierung seit #455; `slot_rows.pause_choices` führt einen
freien Wert wie 37 in der Auswahl mit, statt ihn zu runden; die Ist-Vorbelegung aus
einer Reservierung nimmt deren Pause, wenn > 0 — `ist_prefill_pause`; bei aktivem
Kalender-Abgleich zeigt der Reservierungs-Block `RESERVATION_CALENDAR_NOTE`, weil der
Termin die volle Spanne zeigt; `slot_category_display` bekommt für Reservierungen
weiter `pause=None`, deren Pause setzt kein `*`; **Notiz** (Xveyn#519): jede Ist-Zeile hat ein
Notizfeld in einer eigenen Zeile unter dem Slot (`Notiz:`, mindestens 24 Zeichen, dehnt sich auf die Breite des Slots;
neben den Zeiten machte es den Dialog breiter, weil dessen Breiten-Probe eine Slot-Zeile misst; jeder Slot beider Blöcke steht in einem Rahmen in `SEPARATOR`, damit die Notiz sichtbar zu ihrem Slot gehört; `SlotRowList(note_suggestions=…)` mit `slot_notes.suggestions`: die Notizen der
gewählten Kategorie zuerst, dann alle übrigen), die Reservierung keines. `save_all` übergibt `notiz` an **jedem** Ist-Slot, auch
als `""`: ein Slot ohne den Schlüssel erbt in `Storage.save` die gespeicherte Notiz, Leeren wäre
unmöglich. `plan_entry_save` prüft über `slot_notes.check_note` und lehnt eine ungültige Notiz
mit dem Fehlertext `NOTE_ERROR` ab, nichts wird still gekürzt. Tooltip und Lösch-Dialog der Zelle zeigen
`Kategorie · Notiz`; nur die Notiz wird dabei auf 60 Zeichen gekürzt (`slot_notes.shorten`), die
Kategorie bleibt ganz, weil beide Anzeigen nicht umbrechen), `on_value_changed` hängt den Erinnerungs-Block an
Zeit-/Kategorieänderungen. Dort liegen auch die Tk-freien Anzeige-Helfer
`category_*`/`slot_category_display`, die `entry_dialog` re-exportiert),
`send_dialog`, `export_dialog` (Zeitraum-Modal → PDF lokal speichern),
`webhook_dialog` (Anlegen/Bearbeiten eines Webhooks inkl. Testversand; Validierung
über `webhook_store.validate_record`, Versand über `webhook.deliver`, beide Tk-frei),
`smtp_dialog` (Anlegen/Bearbeiten eines SMTP-Kontos inkl. Verbindungstest; Validierung
über `smtp_store.validate_record`, Verbindungstest über `smtp.test_connection`, beide
Tk-frei; das Passwort geht über `keyring_store` in den Schlüsselbund bzw. bei fehlendem
Schlüsselbund unverändert in den Datensatz für `smtp_store`),
`date_row` (Audit M14: das gemeinsame Tag/Monat/Jahr-Widget `build_date_row`, vorher
dreifach mit divergierender Robustheit; genutzt von `period_picker`, `import_dialog`,
`share_dialog`, `vacation_dialog` und `settings_dialog/tab_work`; die Monatslänge
`max_day_for` ist Tk-frei und fällt bei ungültigem Monat/Jahr auf 31 zurück),
`privacy_dialog` (`open_privacy_dialog`: Einstellungen → App → „Datenschutzhinweise“, schreibgeschütztes Text-Widget mit Tags nach dem Muster des Changelog-Felds; Inhalt aus der gebündelten `docs/datenschutz.md` über `privacy_doc` (angezeigt ab dem ersten Abschnitt, `sections_only`; die Web-App-Seite `pwa/datenschutz.html` hält dieselbe Regel), Höhe an der Arbeitsfläche begrenzt (`visible_lines`), Ersatztext statt Traceback, wenn die Datei fehlt),
`removal_dialog` (`ask_removal`, #50: Rückfrage vor „Zeiterfassung entfernen“ mit dem
Häkchen „Auch Zeiten, Einstellungen und Protokoll löschen“; Rückgabe `True` = mit
Nutzerdaten, `False` = nur Zugangsdaten und Integration, `None` = abgebrochen. Der Knopf
„Entfernen“ ist `LOCK_MS` (600 ms) gesperrt. Reiner Aufbau: aufgerufen aus
`tab_app._request_removal`, das bei Bestätigung `App.remove_application(with_data)`
anstößt; was gelöscht wird, in welcher Reihenfolge und wie `RemovalState` den Sync sperrt,
steht in `removal.py` und dem Docstring von `ui.App.remove_application`),
`settings_dialog/` (Paket, Audit H4: `dialog.py` trägt Chrome und verdrahtet das
**Speichern je Tab** (#132); je Tab eine Klasse in `tab_work`/`tab_reminders`/
`tab_sending`/`tab_google`/`tab_api`/`tab_mobile`/`tab_app`/`tab_updates`.py, alle gebaut mit
`theme.Form(scroll=True)`, mit derselben Schnittstelle:
`title`, `fields` (`fields.FieldSet` — die Tk-Variablen und Textfelder des Tabs unter
einem Schlüssel), `values()` (roher Formularstand, darf nicht werfen), `validate()`,
`save() -> SaveOutcome`, `load(values)`. Prüfung und Umrechnung in Settings-Werte liegen
Tk-frei in `tab_rules.py` (je Tab `validate_*`/`*_updates`, der frühere Inhalt von
`save_settings`; `test_tabs_together_write_exactly_the_legacy_keys` hält den
Schlüsselsatz fest). Wann gefragt, gespeichert oder verworfen wird, entscheidet
`form_model.SaveCoordinator`: „Speichern" schreibt nur den aktiven Tab und lässt den
Dialog offen; wer einen geänderten Tab verlässt (Reiter-Klick, vor dem Wechsel über
`<Button-1>` abgefangen — `ttk.Notebook` kennt kein Veto) oder den Dialog schließt
(Knopf, X, Escape), wird gefragt. Werte, die im Hintergrund nachgeladen werden
(Kalenderliste), übernimmt `rebaseline` feldweise als gespeichert. Tab-Reihenfolge und
`initial_tab`-Schlüssel: `work`, `reminders`, `sending`, `google`, `api` (nur mit
`api_service`), `mobile` (nur mit `mobile_service`), `app`, `updates` — die
Reitertexte kommen aus `tab.title`. **`tab_api.ApiTab` (#92)** ist der Tab „API“
(Schalter, Port, Statuszeile, Token kopieren/neu erzeugen): nur `api_enabled`/`api_port`
sind Formularfelder, Kopieren und Erneuern sind Aktionen, die sofort wirken und — weil
sie Dateizugriff machen (unter Windows `icacls`) — über den `BackgroundTaskRunner`
laufen. Der Status kommt per `after`-Poll aus `ApiService.status`, nicht aus
`on_status` (das Callback kann nach dem Schließen des Dialogs zurückkommen). Das Token
wird nie angezeigt. Prüfung und Texte (`validate_api`, `api_updates`, `port_hint`,
`status_view`, `curl_example`) liegen Tk-frei in `tab_rules.py`; den Tab hängt
`open_settings_dialog` nur ein, wenn ihm ein `api_service` übergeben wird. SMTP-Konten
und Webhooks sind Abschnitte im
Versand-Tab (`tab_smtp.SmtpTab`/`tab_webhooks.WebhooksTab` über
`_record_list_tab.RecordListTab`, eingebettet in dessen `Form`: drei Zeilen, Knöpfe
daneben, Leertext bei leerer Liste) und tragen **keine** Formularfelder: die Einträge
liegen im jeweils eigenen Store und werden vom `webhook_dialog` bzw. `smtp_dialog`
direkt gespeichert. Die Klassennamen tragen noch „Tab" aus R12 — die
Charakterisierungstests hängen daran. Seit R12 (Xveyn#123) teilen sich die beiden Listen
Aufbau und Ablauf in `_record_list_tab.RecordListTab`; `tab_webhooks.py`/`tab_smtp.py` tragen nur noch ihre
`RecordListKind` (Hinweistext, Zeilen-Detail, Unterdialog, Texte beim Entfernen,
Schreibschutz-Exception, Hook nach dem Löschen — beim SMTP-Konto das Passwort aus dem
Schlüsselbund, erst nach erfolgreichem Schreiben). Eine weitere Liste derselben Bauform
ist eine neue `RecordListKind`, keine Kopie; getestet in `test_record_list_tab(s).py`.
`tab_updates` startet seinen Live-Check
bewusst erst per `<<NotebookTabChanged>>`, nicht schon beim Dialog-Öffnen; bis
dahin und während der Prüfung zeigt er den gespeicherten Stand (`update_cache`,
nur bei passendem Kanal) und zeichnet nach der Antwort nur neu, was sich
ändert (`_render` über `tab_rules.render_changes`, Ansicht aus
`tab_rules.cached_updates_view`/`updates_view`; vor der Antwort ändert sich nur
der Knopf „Prüfe…“, eine Antwort während eines laufenden Installierens zeichnet
nichts, #579);
`oauth_task.py` = H5-OAuth-Toggle-Builder; Dark-Styling weiter via
`theme.apply_notebook_style`).
`GoogleTab` ist seit R4-Stufe 1 (#51) in Sektionsmethoden gebaut —
`_build_account_section` / `_build_sync_section` / `_build_calendar_section` /
`_build_advanced_section` (seit #132, nur auf Geräten, die je gesynct haben: die
Kompaktierung), jede Interaktion eine eigene Methode statt einer Closure im
Konstruktor. Geteilter Zustand liegt auf `self`; die Sektionen bauen in ein
gemeinsames `Form`, Zeilen zählt das Formular. Die Sync- und Kalender-Schalter stehen
bewusst in **keiner** `depends_on`-Gruppe: der Consent-Flow sperrt sie selbst
(Besitz-Vertrag in `Form.depends_on`). Neue Interaktionen dort als Methode ergänzen,
nicht als verschachtelte Funktion.
Die blockierenden Kerne liegen seit Stufe 2 Tk-frei in
`settings_dialog/google_tab_task.py` (Muster wie `send_task`/`share_task`, M10):
`fetch_sender_email` / `load_calendars` / `reconnect_drive` /
`check_token_status` liefern ein
Result-Dict und **werfen nie**; `open_drive_service` / `open_calendar_service`
sind die `service_fn`-Einstiege für `oauth_task.build_oauth_enable_task` und
**werfen** bewusst (der Builder fängt selbst und dreht den Toggle zurück). Im
Tab bleibt `runner.run(fn, on_done)` plus die Widget-Kosmetik im `on_done`.
Getestet in `tests/test_google_tab_task.py` — die erste echte Abdeckung des
Tabs. Neue Netz-/OAuth-Arbeit des Tabs gehört dorthin, nicht in eine Closure.

**Die App öffnet nie ungefragt den Browser (Xveyn#124, #129).** Die Regel:
**ein Consent-Flow ist die Folge eines Klicks auf eine Verbinden-Aktion.**
Durchgesetzt wird sie am **Default** der beiden Service-Builder:
`gcal.get_calendar_service` und `drive.get_drive_service` starten den Flow nur
mit ausdrücklichem `interactive=True`. Ohne das wird ein fehlender,
widerrufener oder scope-armer Token zu `CalendarAuthError` bzw.
`DriveAuthError` (Text `oauth_utils.REAUTH_REQUIRED_MSG`), und der Token bleibt
liegen — verworfen wird er nur, wenn der Consent unmittelbar folgt.

`interactive=True` geben genau diese Aufrufer mit: Sync- und Kalender-Schalter
(`open_drive_service`/`open_calendar_service`), „Google neu verbinden"
(`drive.reconnect`) und das Nachladen der Kalenderliste nach dem Schalter.
Alles andere — Start-Pull, Push (auch beim Beenden), Kompaktierung,
Kalender-Abgleich, Urlaubs-Aufräumen, der Tab-Aufbau — läuft ohne und meldet
den Auth-Fall. Gmail (`mail.get_gmail_service`) steht außerhalb dieser Regel:
seine Aufrufer sind ausnahmslos Klicks (Senden, Teilen, „Anmelden").

**Warum am Default und nicht am Aufrufer:** #124 hatte nur den Tab-Aufbau
umgestellt, der Default blieb interaktiv. Der Kalender-Abgleich beim App-Start
rief den Builder ohne Flag, erbte den Flow und öffnete bei widerrufenem Token
**bei jedem Start** den Browser; `run_local_server` wartete dann unbegrenzt,
der Abgleich kam nie zurück (im Log belegt, Xveyn#129). Ein sicherer Default
schützt auch den nächsten Aufrufer, der das Flag vergisst.

Damit der Hinweis „Google-Verbindung erneuern" statt eines Tracebacks kommt,
erkennt `sync_orchestrator.classify_sync_error` beide Fehler — auch als
bloßen Text, weil Push und Reconcile nur `str(e)` weiterreichen. Im Tab
landet der Fehlschlag in der Statuszeile, nicht in einer Messagebox; ein Modal
beim bloßen Öffnen wäre dieselbe Zumutung.
`check_token_status` ist das Gegenstück für die Zeile „Anmeldung": es nutzt
`mail.refresh_token_if_needed` (nicht-interaktiv, erneuert still, wenn der
Refresh-Token noch trägt) und mappt auf `valid`/`no_token`/`reauth`/`unknown`, dazu `keyring`, wenn der Schlüsselbund
nicht antwortet (s. „Google-Integration“).
`unknown` (offline) ist bewusst von `reauth` getrennt — „nicht prüfbar" als
„abgelaufen" anzuzeigen schickte den Nutzer grundlos durch einen Re-Consent.
Die Zeile ergänzt „Berechtigungen" daneben: die sagt, **welche** Scopes
gewährt sind, diese, **ob** der Token überhaupt noch trägt.
Weitere Dialoge: `share_dialog`, `import_dialog` (die Tk-freie Pro-Tag-Wahl liegt in `import_choices.py`), `category_dialog`,
`conflicts_dialog`, `scopes_dialog`, `sick_dialog` (Krankheit eintragen/verwalten; aus dem Kalender per Linksklick auf einen Krankheitstag mit Stunden, per „Krank melden“ im Tages-Dialog und in der Urlaubs-Meldung; `vacation_dialog` lehnt Urlaub über Krankheitstagen ab, `sick_blocked_message`), `vacation_dialog` (Urlaub verwalten, Einstieg
Einstellungen → Arbeitszeit; die Tk-freie Planung `plan_vacation_save`/`blocking_days` liegt in
`vacation_plan.py`, der Dialog importiert sie zurück) und `mobile_pair_dialog` (Koppel-Dialog,
Modus „lan“ oder „relay“; Verträge unter `relay_service.py` und `mobile_routes.py` oben). `period_picker` ist kein Dialog, sondern der von
`send_dialog` + `export_dialog` geteilte Zeitraum+Kategorie+Vorschau-Baustein. Er baut den Schalter
„Nach Notiz aufschlüsseln“ nur, wenn der Bestand mindestens eine Notiz hat (`slot_notes.has_notes`);
er steht unter „Nach Kategorie aufschlüsseln“ und ist ausgegraut, solange dieses aus ist, weil die
Unterzeilen an der Kategorie-Tabelle hängen. Senden und Export reichen ihn als `note_breakdown` durch.
Den Schalter „Krankheit ausweisen“ baut er nur mit einem Krankheitstag mit Minuten > 0 im Bestand.

`conflicts_dialog` wählt über `conflict_view.entry_choice(cand)` und gibt dabei die Notizen der
gewählten Karte ausdrücklich an `sync.resolve_conflict`: zwei Stände, die sich nur in der Notiz
unterscheiden, löste sie sonst immer zum jüngeren auf. Warum die Karte ohne `notes`-Schlüssel die
erbenden Notizen zeigt: Docstring von `conflict_view._card_notes`.

`share_dialog` wählt den Versandweg (Gmail oder eines der SMTP-Konten) über
den **Index** der Combobox auf, nicht über den angezeigten Namen — ein Konto
darf „Gmail" heißen. Die Empfänger-Vorbelegung dazu liegt Tk-frei in
`default_share_recipient` (SMTP-Konto gewinnt, sonst `share_recipient`); der
Dialog zieht sie beim Wechsel des Wegs nach, **außer** der Nutzer hat selbst
etwas eingetippt. Gesendet wird immer an das, was im Feld steht — `share_task`
liest `transport["recipient"]` nie selbst.

Was verschickt wird — Betreff, HTML-Body, Anhangsname — baut der Dialog
nicht selbst, sondern `share_message.build_share_message` (R10, Tk-frei,
getestet in `tests/test_share_message.py`). Dort liegt für diesen Weg die
`<meta charset="utf-8">`-Pflicht, und dort wird der Absendername fürs HTML
escapet; der Dialog reicht nur Häkchen, Zeitraum und Settings-Werte hinein.

**Tk-Variablen brauchen eine lebende Referenz.** Eine `StringVar`, die nach
dem Dialog-Aufbau in keiner Closure und keinem Container mehr steht, sammelt
Python ein; ihr `__del__` löscht die Tcl-Variable, und das Widget mit diesem
`textvariable` steht danach **leer** da — ohne Fehler, ohne Spur. Genau das
passierte der Versandweg-Auswahl in `share_dialog` (die übrigen Variablen dort
hängen an `_current_range`, `do_send` oder einem Dict). Wer eine Variable baut,
die keine Closure liest, hängt sie ans Widget (`combo.keep_var = var`).

`scopes_dialog` zeigt read-only, welche OAuth-Scopes im `token.json` gewährt sind,
bewertet gegen die aktuell gebrauchten (`mail.scope_overview`): ✓ genutzt, ○ gewährt
aber Funktion aus, ✗ gebraucht aber fehlt. Bewusst ein Modal statt einer Liste im
Google-Tab (der ist schon voll; seit #132 scrollt er zwar, eine Scope-Liste darin wäre
trotzdem eine Wand) — und es liest
`token.json` beim Öffnen, ist also ohne Poll immer aktuell.

Neben dem „Anzeigen"-Button steht die Kurzfassung aus `mail.scope_summary`:
„n von m Berechtigungen" mit ✓ (alles Gebrauchte da) / ○ (Kern da, eine zuschaltbare
Funktion wartet auf ihren Scope) / ✗ (Kern-Scope fehlt — schlägt jede vollständige
Kür durch), plus „nicht angemeldet" bzw. „nicht lesbar" ohne verwertbares Token.
Gezählt wird nur, was die **eingeschalteten** Funktionen brauchen: ungenutzte und
unbekannte Scopes gehören nicht in den Nenner, sonst wüchse er mit jeder Altlast.
Aktuell gehalten wird die Zeile vom **vorhandenen** 500ms-Poll der
credentials.json-Zeile (`GoogleTab._refresh_scopes_status`), mit mtime/size-Cache
auf `token.json` — so zieht sie sowohl nach einem Re-Consent als auch nach dem
Umlegen der Sync-/Kalender-Schalter nach, ohne zweiten Timer und ohne die Datei
zweimal pro Sekunde zu lesen.

`App._open_dialog` (Linksklick) und `App._delete_day` (Rechtsklick) prüfen über
`App._open_conflict_dialog` zuerst `conflicts_store.unresolved_entry_keys()`:
liegt für den Tag ein ungelöster Sync-Konflikt (Ist-Zeit zwischen zwei Geräten
widersprüchlich), öffnet sich `ConflictsDialog` mit `filter_key=date_str` statt des
normalen `entry_dialog` — die Ist-Zeit steht buchstäblich zur Debatte, normales
Editieren würde einen der beiden Kandidaten überschreiben. `filter_key` filtert
`_unresolved` auf genau den einen Tag (nicht nur Vorselektion in der vollen Liste) und
blendet die Listbox aus (`_build`: `self.right` nimmt die volle Dialogbreite) — nach dem
Auflösen schließt sich der Dialog selbst, statt "wähle den nächsten" zu zeigen (es gibt
in dieser gefilterten Ansicht keinen nächsten). Zweiter, weiterhin bestehender Einstieg:
Einstellungen → Google-Tab → „Konflikte ansehen" (ungefiltert, volle Liste, auch
`kind == "setting"`-Konflikte, die kein Kalendertag abbilden kann). `ConflictsDialog`
nimmt optional `on_resolved` (von beiden
Einstiegen auf `App._refresh`/`on_change` gesetzt) — ohne den Callback bliebe die
Kalenderzelle hinter dem Dialog nach dem Auflösen auf dem alten Stand.

Danach folgen in `_open_dialog` die Schritte für Krankheit und Urlaub: ein Krankheitstag mit
Minuten > 0 öffnet `sick_dialog.open_sick_dialog` für seinen Block (0-Minuten-Tage nicht),
ein Urlaubstag mit Minuten > 0 zeigt die Meldung, mit dem Knopf „Krank melden“
(`themed_ask_action`) nur bei vorhandenem `sick_store`; erst dann der Tages-Dialog.

Alle Dialoge beziehen ihre Fenster-Chrome über `theme.create_dialog(...)`
(Audit M13); Content-Styles (`apply_combobox_style`/`apply_notebook_style`/
`attach_unfocus_on_click`) und `center_dialog_on_parent` ruft jeder Dialog
selbst nach dem Aufbau.

## Wo gehört neuer Code hin?

- Rendering/Zell-Logik → `grid_renderer.py`. Neuer Hintergrund-Task → `background_tasks.py`
  (über `run()`). Sync-**Bedienung** (Buttons, Status, Fehlermeldungen) → `sync_orchestrator.py`,
  ein neuer Sync-/Reconcile-**Flow** (Drive/Kalender sprechen, mergen, hochladen) →
  `sync_runtime.py`. Update-**Ablauf** (Check, Toast/Banner, Anwenden beim Beenden) →
  `update_coordinator.py`, die Auto-Update-**Policy** → `auto_update.py`. Reine
  Persistenz/Logik → der passende Store bzw. `sync.py`/`share.py`
  (Tk-frei, gut testbar).
- **Ein neues Secret** (#101) geht über `keyring_store.put`/`fetch`/`remove`
  plus einen eigenen Datei-Fallback (Ort/Feldname entscheidet der Aufrufer,
  wie bei `webhook_secrets.py`) — nicht über eine eigene Schlüsselbund-Mechanik.
  Dazu gehört zwingend ein Eintrag in `secret_migration.forget_all`: sonst
  bliebe der Eintrag nach einer Windows-Deinstallation im Schlüsselbund stehen,
  weil `--forget-secrets` ihn nicht kennt.

  Webhook-Secrets haben zusätzlich eine Sperre (`webhook_secrets.SECRETS_LOCK`,
  Xveyn#173): Start-Umzug (`secret_migration._move_webhook`) und
  Dialog-Speichern (`webhook_secrets.save_with_secret`) legen das Secret ab und
  speichern den Datensatz nur unter ihr. Beide speichern bestehende
  Datensätze über `WebhookStore.save_if_unchanged`, damit ein gleichzeitig
  gelöschter Webhook nicht wieder auflebt; das Dialog-Speichern rechnet
  außerdem mit dem aktuellen Datensatz statt dem Schnappschuss vom Öffnen.
  Die Store-Sperre wird dabei nie
  über einen Schlüsselbund-Aufruf gehalten (`get_all` läuft auch im
  UI-Thread). Wer einen weiteren Schreiber für Webhook-Secrets baut, nimmt die
  Sperre mit. Grenze: ein Schlüsselbund-Aufruf, der in den 30-s-Watchdog
  läuft, kann danach noch landen (Spec 2026-09-28-webhook-umzug-race).
- **Etwas, das beim „Entfernen" aufgeräumt werden muss** (neue Datei im
  Datenordner, neuer Schlüsselbund-Eintrag, neue Autostart-Spur) → in
  `removal.py` ergänzen **und** in `installer.iss` (Windows). Zwei Test-
  Assertions halten beide Listen zusammen; ein neues Secret braucht außerdem
  den Eintrag in `secret_migration.forget_all` (s. oben). Das gilt auch für
  **Temp-Dateien**, die nach einem Absturz liegen bleiben: jedes `mkstemp` trägt
  den Zielnamen als Präfix (ein Test verlangt einen Präfix), und das Muster
  steht in `removal.CREDENTIAL_TEMP_PATTERNS` bzw. `USER_DATA_TEMP_PATTERNS`
  sowie in `installer.iss` (#550). Dieselben Muster räumt `stale_temps.sweep`
  beim Start ab, sobald ein Rest älter als 10 Minuten ist (#572); dort zählt
  `*` als die acht Zeichen von `mkstemp`; ein Schreiber mit anderem Namensschema
  bliebe dort liegen, auch wenn sein Muster passt.
- **Nicht** nach `main.py`: der Einstiegspunkt ist Bootstrap (Stores bauen, Wiring,
  `_hold_app_mutex`/`_ensure_device_id`/`_sweep_orphan_tombstones`/`_refresh_linux_integration`,
  der Startfehler-Weg `_start`/`_retry_once`/`_report_startup_failure`; den Text der Meldung baut
  `startup_failure.py`).
  Wer dort Fachlogik ablegt, erzeugt wieder den Zyklus, den R1 aufgelöst hat — Symptom ist
  ein `from src.main import …` mitten in einer Funktion.
- In `App` (ui.py) bleibt nur Koordination: Datum/View-State, Chrome-Aufbau, Dialog-Routing,
  Navigation, das `_marshal_to_ui`/`_refresh`-Glue. Wächst eine Verantwortlichkeit dort, ist
  das das Signal für die nächste Komponente — und für ein Update dieser Datei.
