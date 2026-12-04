# Web-App: Einchecken bei Reservierungen

Issue: #582. Grundlage (PR 1): #549.

## Anlass und Ziel

Wer eine Reservierung hat, trägt die Arbeitszeit heute hinterher ein. Der Tages-Editor schlägt die Zeile aus
der Reservierung vor (#376); die echten Zeiten muss man aus dem Gedächtnis korrigieren, und wer es vergisst,
bekommt erst am Ende des Slots „Zeit nicht erfasst“.

Ziel: In der Handy-Web-App beim Beginn eines Reservierungs-Slots **einchecken** und am Ende **auschecken**.
Die echten Zeiten werden in dem Moment festgehalten, in dem sie passieren. Erinnerungen zu wählbaren
Zeitpunkten um Beginn und Ende sorgen dafür, dass es nicht vergessen wird. Erst das Auschecken macht aus der
Schicht einen Arbeitszeit-Slot; vorher erfährt der Desktop nichts davon.

Voraussetzungen: die Gliederung der Einstellungen in Seiten (#577, erledigt) und, als eigener PR vorweg, ein
Schreibweg für die Meta, der Felder anderer Tabs nicht überschreibt (#549, Teil 1 unten).

## Ziele, Nicht-Ziele, Anti-Ziele

**Ziele**
- Einchecken und Auschecken an Reservierungs-Slots des heutigen Tages, mit den echten Uhrzeiten.
- Erinnerungen relativ zu Beginn und Ende des Slots, auf diesem Handy einstellbar.
- Je Kategorie einstellbar, ob Einchecken für sie gilt (Kategorie A ja, Kategorie B nein).
- Eine laufende Schicht geht nicht verloren: nicht durch Schließen, Neuladen, einen Abgleich oder einen
  zweiten Tab.

**Nicht-Ziele**
- Einchecken ohne Reservierung (spontan, „Stempeluhr“).
- Einchecken am Desktop. **Offen für später**, nicht ausgeschlossen: das Datenmodell soll es nicht verbauen
  (s. „Später am Desktop“).
- Knöpfe direkt in der Benachrichtigung (Android-Aktionen). Später nachrüstbar, ohne das hier umzubauen.
- Änderungen am Vertrag mit dem Desktop oder am Relay: `PROTOCOL` bleibt 2, kein neues Feld auf dem Draht.
- Mehrere Schichten gleichzeitig.

**Anti-Ziele** (wäre ein Fehlschlag, auch wenn es technisch läuft)
- Eine erfundene Zeit geht als echte zum Desktop. Deshalb gibt es kein automatisches Auschecken.
- Eine laufende Schicht verschwindet still.
- Für denselben Slot kommen zwei Benachrichtigungen zur selben Sache (etwa „Check-out“ und „Zeit nicht
  erfasst“).
- Für Kategorien ohne Einchecken, mit ausgeschaltetem Feature oder gegenüber einem älteren Desktop ändert
  sich irgendetwas.

## Rahmen

- Nur `pwa/`. Reines JavaScript ohne Build und ohne Abhängigkeiten; DOM nur über `createElement` und
  Textknoten (ein Test verbietet `innerHTML`), SVG über `createElementNS`.
- Die IndexedDB-`VERSION` bleibt 2: kein neuer Object Store, keine neue Datenbank.
- Entscheidungslogik DOM-frei und in Node getestet (`view-model.js`, `reminders-plan.js`, neue Module);
  `views.js` und `app.js` verdrahten nur. Neue DOM-freie Module tragen `// @ts-check`.
- Breiten 280 bis 1024 px und Querformat; Farben nur über die Tokens in `:root`, `test/contrast.test.js`
  misst jede neue Fläche; Übergänge höchstens 200 ms. Jede neue Laufzeitdatei in `PRECACHE`.
- Ins Debug-Protokoll gehen weder Uhrzeiten noch Kategorien noch Daten einer Schicht.
- Ein Merge unter `pwa/` ist sofort bei allen Handys live (Pages), ohne Release. Das gilt für beide PRs.

## Ansätze: Wo liegt die laufende Schicht?

Die Einstellungen liegen in jedem Fall in der Meta, wie „Zeiten verschieben“ und die Notiz-Anzeige. Die Wahl
betraf den Datensatz der laufenden Schicht.

**A – In der Meta.** Kein Umbau an der Datenbank; Verschlüsselung (#490), Trennen (#499) und Notausgang
erfassen sie automatisch. Preis: die Meta wird an rund 28 Stellen als Ganzes geschrieben; ein veralteter
zweiter Tab (auf Android teilen installierte App und Chrome-Tab den Speicher) überschriebe die Schicht. Das
ist die offene Grenze #549.

**A+ – Wie A, dazu #549 allgemein schließen.** *(gewählt)* Die Meta wird nur noch feldweise auf den frischen
Stand geschrieben, bedingt darauf, dass er sich seit dem Lesen nicht geändert hat. Das schließt die Grenze für
die ganze Meta (Krankheitstage, Push-Felder, Sperre, Einstellungen) und macht nebenbei das Einchecken über
Tabs hinweg atomar. Eigener PR vorweg.

**B – Eigene kleine Datenbank für die Schicht.** Schützt nur diesen einen Datensatz; Verschlüsselung (die
Liste der Bereiche in `vault.js` ist fest verdrahtet, der Schlüssel wäre geteilt), Trennen, Notausgang und
Fehlerbild bräuchten je eine eigene Anbindung. Mehr Berührungspunkte, weniger Nutzen. Verworfen.

**C – Neuer Object Store in der Hauptdatenbank (`VERSION` 3).** Ein offener alter Tab verlöre seine
Verbindung, und nach einem Rollback von Pages zeigte die alte PWA „Der Speicher des Browsers ist nicht
verfügbar“. Schließt #549 nicht. Verworfen.

Entschieden: **A+**, sauber, als zwei PRs.

## Ansätze: Wo sitzt der Knopf „Check-in“?

Die ganze Tageszeile der Woche ist ein Knopf, der den Tages-Editor öffnet; ein zweiter Knopf kann darin nicht
sitzen. Drei Varianten wurden als Mockup verglichen:

- **A – Aktionszeile unter dem heutigen Tag**, ein Knopf je eincheckbarem Slot.
- **B – Schicht-Leiste unten** über der Statusleiste, in jeder Woche sichtbar, zeigt den nächsten Slot oder die
  laufende Schicht.
- **C – Nur im Tages-Editor.** *(gewählt)* Die Woche zeigt nur den Zustand; ein- und ausgecheckt wird im
  geöffneten Tag.

Entschieden: **C**. Die Woche bleibt unverändert und ruhig, Einchecken und Nachtragen liegen an einem Ort, und
es entsteht kein neues Bauteil außerhalb der Woche. Den häufigsten Weg nimmt ohnehin die Erinnerung, deren
Tipp direkt die Rückfrage öffnet.

## Teil 1 (PR 1): Meta schreiben, ohne fremde Felder zu überschreiben (#549)

### Befund

- `Store.setMeta(patch)` mischt den Patch in die Meta **im Speicher** und schreibt sie als Ganzes. Ein Tab mit
  veraltetem Speicher überschreibt damit, was ein anderer Tab inzwischen geschrieben hat (#549, #277).
- Einige Aufrufer berechnen ihren Patch aus dem Speicher, nicht aus dem gespeicherten Stand: `markSick`,
  `clearSick`, `markSickError` (die ganze Map `sick`), `saveCategories`/`markSettingsError`
  (`categories_edit`), der Zähler `seq` in `sync.js` (`meta.seq + 1`). Selbst ein feldweises Schreiben ließe
  dort den Stand eines anderen Tabs fallen.
- `Store.applyResponse` schreibt die ganze Meta am Ende eines Abgleichs, also nach der Wartezeit auf das Netz
  (bis 15 s). Was ein anderer Tab in dieser Zeit ohne Sperre schreibt, geht verloren.
- Dasselbe gilt für **Tage und Reservierungen**: `applyResponse` rechnet sie aus dem Stand, den der Tab vor der
  Anfrage geladen hat, ersetzt saubere und gesendete, unveränderte Tage und löscht saubere Tage im inneren
  Fenster, die die Antwort nicht nennt. Speichert ein zweiter Tab währenddessen einen Tag, ist die Änderung
  danach weg. Für das Einchecken heißt das: checkt Tab B aus, während Tab A abgleicht, überschreibt A den neuen
  Slot, und die Schicht ist ebenfalls leer — beides verloren.

### Entscheidungen

- **Bedingtes Schreiben im Adapter.** Der Adapter (`db.js`, `memory-adapter.js`, `vault.js`) kann einen
  Datensatz so lesen, wie er gespeichert ist (roh), und einen Batch nur dann schreiben, wenn dieser Datensatz
  noch genau so gespeichert ist. Prüfen und Schreiben in **einer** IndexedDB-Transaktion. Verglichen wird der
  rohe Wert; ein versiegelter Datensatz trägt je Schreiben eine neue IV, ist also selbst eindeutig. **Kein
  Revisionsfeld:** ein Tab mit älterer PWA würde es nicht hochzählen.
- **Verschlüsselung.** Versiegelt wird **vor** der Transaktion (WebCrypto lässt sich nicht innerhalb einer
  IndexedDB-Transaktion abwarten, sie schlösse sich). Das bedingte Schreiben muss mit `ENCRYPT_AT_REST` an
  **und** aus funktionieren; Tests laufen in beiden Stellungen.
- **`Store.updateMeta(fn)`**: frisch lesen, normalisieren wie `load()` (Standardwerte, `sick_capable`,
  `cleanSickRecords`), `fn(frisch)` liefert den Patch, bedingt schreiben; hat sich der Datensatz inzwischen
  geändert, von vorn, höchstens wenige Male (der Umsetzer wählt die Zahl), dann ein Fehler wie bisher bei einem
  gescheiterten Schreiben. Danach ist `this._meta` der geschriebene Stand und übernimmt damit Felder anderer
  Tabs. Das ist gewollt.
- **`setMeta(patch)` = `updateMeta(() => patch)`.** Die rund 28 Aufrufer mit festem Patch bleiben unverändert.
- **Aufrufer mit berechnetem Patch** rechnen aus dem frischen Stand, den `fn` bekommt: die Krankheits-Wege,
  der Kategorien-Block und der Zähler `seq` (der Aufrufer verwendet den geschriebenen Wert für die Anfrage).
- **`applyResponse`** schreibt bedingt, und zwar **jeden Datensatz, den es schreibt oder löscht**: die Meta,
  jeden Tag und jede Reservierung. Bedingung ist je Datensatz, dass er noch so gespeichert ist wie beim Laden vor
  der Anfrage. Der Meta-Teil wird eine Funktion des frischen Stands. Bei einer Abweichung lädt der Store die
  betroffenen Datensätze neu und rechnet die **ganze** Anwendung neu, nicht nur den abweichenden Teil: ein
  Auschecken ändert Meta **und** Tag, wiederverwendete Tages-Operationen überschrieben den Tag. Die bestehenden
  Regeln von `applyResponse` entscheiden dann richtig: ein Tag, den ein anderer Tab inzwischen geändert hat, ist
  nicht der gesendete und bleibt lokal. Das Verhalten von `load()` für eigene, noch offene Schreibvorgänge
  (#564) bleibt.
- **Nicht Teil:** die übrigen Schreibwege eines veralteten Tabs für Tage und Reservierungen (Tag speichern,
  leeren, Reservierung speichern). Sie schreiben weiter aus dem eigenen Speicher; der offene Punkt unter
  „Mehrere Tabs (#277)“ bleibt für sie bestehen. Das Auschecken liest seinen Tag dagegen frisch und schreibt
  bedingt (Teil 2).
- **`vault.migrate`** schreibt je Datensatz bedingt. Damit ist die erste offene Lücke unter „Lokale
  Verschlüsselung“ in `pwa/CLAUDE.md` geschlossen. **Nicht Teil** davon ist die Reihenfolge der
  Schreibvorgänge in `vault.batch` (`sealOps`); für die Meta erledigt das bedingte Schreiben sie mit, für Tage
  und Reservierungen bleibt sie offen.
- `Store.freeze()` gilt auch für den neuen Weg (nach dem Trennen schreibt nichts mehr).
- **Sichtbar ändert sich nichts.**

### Doku

`pwa/CLAUDE.md`: „Krankheitstage: Abgleich“ (Speicher in der Meta), „Mehrere Tabs (#277)“ (der offene Punkt
zu veralteten Tabs gilt für die Meta nicht mehr, für Tage und Reservierungen weiter), „Lokale Verschlüsselung“
(Lücke von `migrate` geschlossen). „Mehrere Tabs (#277)“ nennt danach nur noch die übrigen Schreibwege eines
veralteten Tabs für Tage und Reservierungen als offen. `docs/known-limitations.md`, soweit die Grenze dort
steht. Der PR schließt #549.

## Teil 2 (PR 2): Einchecken

### Texte in der Oberfläche

In der Oberfläche heißt das Feature **„Check-in & Check-out“** (Schreibweise nach Duden: „Check-in“,
„Check-out“). Wo dieser Entwurf „einchecken“/„auschecken“ schreibt, ist der Vorgang gemeint; die sichtbaren
Texte sind:

| Stelle | Text |
|---|---|
| Einstellungs-Seite, Zeile der Übersicht | „Check-in & Check-out“ |
| Hauptschalter | „Check-in & Check-out bei Reservierungen“ |
| Erinnerungen | „Erinnerung zum Check-in“, „Erinnerung zum Check-out“ |
| Knopf im Editor (Abschnitt „Geplant“) | „Check-in“; gesperrt mit „erst Check-out“ |
| Rückfrage | Titel „Check-in“, Knöpfe „Abbrechen“ / „Check-in“ |
| Woche während der Schicht | „● läuft seit 08:05 · Projekt“ |
| Hinweis im Editor | „Läuft seit 08:05 · Projekt“ mit „Check-out“ |
| Dialog beim Auschecken | Titel „Check-out“, Knöpfe „Check-in verwerfen“ / „Abbrechen“ / „Speichern“ |
| Vergessenes Auschecken | „Check-out vom Mo 07.12. fehlt“ mit „Check-out“ |
| Benachrichtigungen | „Check-in: Projekt“, „Check-out: Projekt“ |

Code, Meta-Felder und Plan-Arten heißen `checkin`/`checkout`.

### Mehrere Slots am Tag

Es läuft immer nur eine Schicht. Wer mehrere eincheckbare Slots am Tag hat, macht beim ersten Check-out und
kann erst danach beim nächsten einchecken; bis dahin steht dessen Knopf gesperrt mit „erst Check-out“ da.

### Einstellungen

Neue Seite **„Check-in & Check-out“** in der Gruppe „Dieses Handy“ der Übersicht, zwischen „Benachrichtigungen“ und
„Bedienung“. Die Zeile erscheint nur, wenn der Desktop Reservierungen anbietet (`reservations_enabled`), wie
der Notiz-Abschnitt nur mit `slot_notes`.

Inhalt der Seite:
- **Hauptschalter** „Check-in & Check-out bei Reservierungen“, Standard **aus**.
- Abhängig davon (ausgegraut, solange aus):
  - **„Erinnerung zum Check-in“** und **„Erinnerung zum Check-out“**, je eine Auswahl: Aus, 15 / 10 /
    5 Minuten vorher, Pünktlich, 5 / 10 / 15 Minuten danach. Standard für beide: **Pünktlich**. Bezug ist der
    geplante Beginn bzw. das geplante Ende des Slots.
  - Sind Erinnerungen gesetzt, aber die Benachrichtigungen dieses Handys aus, steht ein Hinweis mit Weg zur
    Seite „Benachrichtigungen“ da.
  - **Kategorien**: je Kategorie ein Schalter, Standard **an**.
- Die Übersicht zeigt als Status „Aus“, „An · alle Kategorien“ oder „An · 2 von 4 Kategorien“; eine
  `info`-Markierung, wenn Erinnerungen gesetzt, aber Benachrichtigungen aus sind.

Gespeichert in der Meta, gerätelokal, ohne Abgleich: der Hauptschalter, die beiden Abstände (Minuten relativ,
negativ = vorher, oder „aus“) und die **Liste der ausgeschalteten Kategorien** (nach Namen). Weil die Liste die
Ausnahmen hält, gilt eine neue Kategorie ohne Zutun als an. Wird eine Kategorie am Desktop umbenannt, gilt der
neue Name als an.

### Wann ein Slot eincheckbar ist

Ein Reservierungs-Slot ist eincheckbar, wenn alles zutrifft:
- der Hauptschalter ist an, und die Reservierung ist sichtbar (`reservations_enabled`);
- der Tag ist **heute** (Ortszeit des Handys);
- der Slot ist offen (`openReservationSlots`: noch nicht durch eine Ist-Zeit derselben Kategorie erledigt);
- der Slot hat eine Kategorie, und ihr Schalter ist an. **Slots ohne Kategorie sind nicht eincheckbar**: nach
  dem Auschecken verknüpfte sie nichts mit der Reservierung, der Slot bliebe „offen“ und ließe sich erneut
  einchecken (dieselbe Regel wie bei „erledigt“ und den bisherigen Erinnerungen);
- der Tag ist kein Krankheitstag;
- es läuft keine Schicht.

**Kein Zeitfenster**: den ganzen Tag, solange der Slot offen ist. Wer zwei Stunden früher oder deutlich
später anfängt, kann trotzdem einchecken; gerade die Abweichungen vom Plan sind die interessanten Fälle.

### Ablauf

```
Woche:   Mi 09.12. heute   geplant 08:00–12:00 · Projekt
           ↓ Tipp auf den Tag
Editor:  Reiter „Arbeitszeit“, oben „Geplant“:  08:00–12:00 · Projekt   [Check-in]
           ↓ Tipp (oder Tipp auf die Erinnerung): Rückfrage „Check-in“  Start 08:05   [Check-in]
Woche:   Mi 09.12. heute   ● läuft seit 08:05 · Projekt
           ↓ Tipp auf den Tag
Editor:  Hinweis „Läuft seit 08:05 · Projekt“   [Check-out]
           ↓ Start 08:05 · Ende 12:10 · Pause 30 · Notiz   [Check-in verwerfen] [Abbrechen] [Speichern]
Woche:   Mi 09.12. heute   08:05–12:10 · Projekt   ← normaler Slot, geht mit dem nächsten Abgleich zum Desktop
```

- **Einchecken im Tages-Editor.** Ist am Tag mindestens ein Slot eincheckbar, steht im Reiter „Arbeitszeit“
  über den Zeilen ein Abschnitt „Geplant“ mit je einer Zeile pro eincheckbarem Slot (Zeit, Kategorie, Knopf
  „Check-in“). Darunter bleibt das Eintragen von Hand wie heute, samt Vorbelegung aus der Reservierung
  (#376). Die Woche bekommt keinen eigenen Knopf.
- **Rückfrage.** „Check-in“ (im Editor oder per Tipp auf die Erinnerung) öffnet eine kurze Rückfrage mit der
  Startzeit: jetzt, auf 5 Minuten gerundet (`snapTime`), änderbar. Bestätigen legt die laufende Schicht an und
  schließt Rückfrage und Editor, zurück in die Woche. Hat der Nutzer im Editor schon Zeilen geändert, gehen die
  Eingaben nicht still verloren: die App fragt vorher nach. Die Kategorie kommt aus dem Slot, die Pause nach der Regel der Vorbelegung im
  Tages-Editor (#376, #455): die geplante Pause, wenn der Slot eine > 0 trägt, sonst die Standardpause
  (`resolveSlotDefaults` für Kategorie und Wochentag). Gegen einen Desktop ohne `reservation_pause` ist die
  geplante Pause immer 0, dort gilt also die Standardpause.
- **Während der Schicht** steht in der Woche an der Stelle des Slots „● läuft seit 08:05 · Projekt“
  (Text, kein Knopf; der Tag öffnet wie immer den Editor). Die Schicht ist keine Ist-Zeit: sie zählt nicht in
  „Woche gesamt“, und der Slot bleibt unter „Noch ausstehend“, bis ausgecheckt ist. Im Editor steht oben der
  Hinweis „Läuft seit 08:05 · Projekt“ mit „Check-out“ (s. „Tages-Editor während der Schicht“); die
  übrigen Slots im Abschnitt „Geplant“ sind dann nicht eincheckbar und sagen warum („erst Check-out“).
- **Auschecken** öffnet einen Dialog: Start (vom Einchecken), Ende (jetzt, gerundet; ist der Tag der Schicht
  vorbei: das geplante Ende), Pause (vom Einchecken), Notiz (nur mit `slot_notes`), die Kategorie wird
  angezeigt, ist aber fest. „Speichern“ prüft wie der Tages-Editor (`validateSlots`, auch Überlappung mit
  vorhandener Ist-Zeit) und fügt den Slot zum Tag hinzu. „Abbrechen“ lässt die Schicht laufen. **„Check-in
  verwerfen“** (links, destruktiv, mit Rückfrage) entfernt sie, ohne einen Slot anzulegen: für ein versehentliches
  Einchecken.
- Danach ist es ein ganz normaler Slot: bearbeitbar im Tages-Editor, die Regel „erledigt“ greift über die
  Kategorie.

### Zeiten verschieben (Wisch-Geste, #500)

Die Wisch-Geste auf Zeitfeldern gibt es auch in der Rückfrage zum Check-in und im Check-out-Dialog, mit
**derselben Einstellung** wie im Tages-Editor (Einstellungen › Bedienung, „Wischen auf den Zeitfeldern“,
`shift_step_minutes`): gleiche Schrittweite, bei „Aus“ keine Geste und keine Hinweiszeile.

Anders als im Editor verschiebt ein Zug hier **nur das berührte Feld** (entschieden, Variante B): beim Check-in
gibt es nur „Start“, beim Check-out verschiebt ein Zug auf „Start“ den Start und ein Zug auf „Ende“ das Ende.
Grund: beide Zeiten sind einzeln gemessen; sie gemeinsam zu verschieben verfälschte die richtige mit. Die
Hinweiszeile unter den Feldern sagt das: „↔ Ziehen verschiebt diese Zeit“; beim Ziehen steht wie gewohnt die
Verschiebung („+10 min“).

- Alle übrigen Regeln von #500 gelten unverändert: nur Finger und Stift, nicht im Randstreifen der
  Zurück-Geste, `touch-action: pan-y` nur solange die Geste an ist, Klick-Sperre direkt nach einem Zug,
  `pointercancel` behält das bis dahin Verschobene, Zeiten außerhalb des 5-Minuten-Rasters behalten ihren
  Versatz.
- Eine einzelne Zeit bleibt innerhalb des Tages (00:00 bis 23:59) nach dem letzten ganzen Schritt stehen.
  Start und Ende begrenzen sich gegenseitig nicht: liegt das Ende danach vor dem Start, zeigt der Dialog den
  Fehler wie der Editor.
- Die Regel für eine einzelne Zeit kommt DOM-frei nach `shift-policy.js` und wird dort getestet; die Anbindung
  der Pointer-Events, heute in `slotSection` eingeschlossen, wird so herausgelöst, dass Editor und die beiden
  Dialoge sie teilen (Schnitt dem Umsetzer überlassen). Im Editor ändert sich nichts.
- Der Erklärsatz auf der Seite „Bedienung“ bekommt einen Satz dazu: beim Check-in und Check-out verschiebt der
  Zug nur die berührte Zeit.

### Die laufende Schicht

- Ein Meta-Feld mit Datum, einer **Kopie** des Reservierungs-Slots (Beginn, Ende, Kategorie, Pause) und der
  Startzeit, oder leer. Gerätelokal, nie auf dem Draht, nie im Debug-Protokoll.
- **Einchecken** schreibt über `updateMeta(fn)`; `fn` lehnt ab, wenn im frischen Stand schon eine Schicht
  läuft (anderer Tab). Die Seite sagt es dann und zeigt die laufende.
- **Auschecken** liest den Tag und die Meta frisch, fügt den Slot hinzu und schreibt Tag und Meta (Schicht
  leeren) in **einer** Transaktion, bedingt auf beide: es gibt nie beides und nie keins von beidem, und ein
  inzwischen von einem anderen Tab geänderter Tag wird nicht überschrieben (bei Abweichung neu lesen und erneut
  hinzufügen). Der Slot läuft über die Regeln von `Store.saveDay` (Signatur, `notes_known`, Stempel).
- **Unabhängig von der Reservierung.** Ändert oder löscht der Desktop die Reservierung während der Schicht,
  läuft sie mit ihrer Kopie weiter. Passt noch ein offener Slot (gleiche Kategorie, Beginn, Ende), steht die
  Schicht an dessen Stelle, sonst als eigene Zeile am Tag.
- **Nichts verschwindet still.** Schaltet jemand das Feature, eine Kategorie oder am Desktop die Reservierungen
  aus, bleibt eine laufende Schicht sichtbar und auscheckbar.
- **Krankheitstag.** Wird der Tag während der Schicht krank (Abgleich), sperrt das Speichern der Arbeitszeit
  wie im Editor (`editLock`); der Check-out-Dialog nennt den Grund und bietet nur „Check-in verwerfen“.
- **Trennen.** Die Schicht geht mit der Meta. Die Rückfrage beim Trennen nennt eine laufende Schicht.
- **Tages-Editor während der Schicht.** Der Reiter „Arbeitszeit“ zeigt oben einen Hinweis „Läuft seit
  08:05 · Projekt“ mit „Check-out“. Die Vorbelegung aus der Reservierung (#376) nimmt den eingecheckten Slot
  nicht als Vorschlag. Wer trotzdem von Hand einen überlappenden Slot speichert, scheitert beim Auschecken an
  der Überlappungsprüfung und korrigiert dort.

### Vergessenes Auschecken

- Am selben Tag nach dem geplanten Ende passiert nichts von selbst; die Erinnerung zum Auschecken (falls
  gesetzt) kommt, die Zeile bleibt.
- Ist der Tag der Schicht vorbei, öffnet die App **beim Start** (Kaltstart oder Neuladen) den
  Auschecken-Dialog, Ende vorbelegt mit dem geplanten Ende. „Abbrechen“ schließt ihn. Zusätzlich steht in der
  Woche ein Hinweis (im Hinweis-Container, nicht schließbar) „Check-out vom Mo 07.12. fehlt“ mit
  „Check-out“, bis ausgecheckt oder verworfen ist.
- Ein Ende nach Mitternacht gibt es nicht: Slots liegen innerhalb eines Tages, wie bisher.

### Erinnerungen

- `planReminders` bekommt die Einstellungen und die laufende Schicht. Bei ausgeschaltetem Feature und für
  Kategorien ohne Einchecken bleibt der Plan **exakt** wie heute; der Gleichlauf mit `src/reminders.py`
  (`test/fixtures/reminder-plan-cases.json`) bleibt unverändert grün.
- Für Slots eincheckbarer Kategorien gilt:
  - **`checkin`** ersetzt „endet um …“: bei geplantem Beginn + Abstand, für offene, nicht eingecheckte Slots
    von heute bis heute + 14 (wie bisher), nur Zukünftiges.
  - **„Zeit nicht erfasst“ bleibt**, solange am Slot nicht eingecheckt ist, unverändert zum Ende. Grund: am
    Desktop entfällt mit „Toast am Desktop unterdrücken“ dessen eigene Meldung, wenn das Handy die Erinnerungen
    übernimmt; zugesagt ist dort „schlimmstenfalls zwei Meldungen, nie keine“ (`mobile_reminders.phone_covers`).
    Ein ignorierter oder vergessener Slot darf also nicht ohne Meldung bleiben, auch nicht mit beiden Abständen
    auf „aus“.
  - **`checkout`** ersetzt „Zeit nicht erfasst“, sobald eine Schicht läuft: bei geplantem Ende + Abstand, nur
    für die laufende Schicht. Das gilt auch, wenn ihre Kategorie oder das Feature inzwischen ausgeschaltet
    wurde; der Slot, an dessen Stelle sie steht, bekommt dann keine weiteren Erinnerungen.
  - Doppelt ist damit nichts: „Zeit nicht erfasst“ und `checkout` gelten nie gleichzeitig.
  - Abstand „aus“ heißt: keine Erinnerung dieser Art. **Ausnahme:** Steht „Erinnerung zum Check-out“ auf „aus“, behält
    der Slot einer laufenden Schicht „Zeit nicht erfasst“ zum geplanten Ende (sofern der Desktop
    Reservierungs-Erinnerungen an hat). Sonst bliebe eine laufende Schicht ohne jede Meldung, gegen die Zusage
    „nie keine“ (vom Nutzer so entschieden, nach dem Review des Plans).
- **Unabhängig vom Erinnerungs-Schalter des Desktops.** Geplant und gesendet wird auch, wenn die Antwort
  keinen `reminders`-Block trägt oder er aus ist, sofern Einchecken-Erinnerungen gesetzt sind. Nötig ist nur der
  Zustand `on` der Benachrichtigungen dieses Handys. `push-policy.shouldSchedule` wird entsprechend erweitert.
- **Texte** (`push-message.js`), der Blob trägt dafür zusätzlich die Startzeit:
  - `checkin`: Titel „Check-in: Projekt“, Text „Deine Reservierung beginnt um 08:00 Uhr.“
  - `checkout`: Titel „Check-out: Projekt“, Text „Geplantes Ende war 12:00 Uhr.“ (vor dem Ende: „Geplantes
    Ende ist 12:00 Uhr.“)
  - Ein Service Worker älteren Stands zeigt die neuen Arten als allgemeine „Erinnerung“ (bestehender
    Rückfall in `describe`).
- **Klick:** `checkin` öffnet die App mit der Rückfrage für genau diesen Slot (ist er nicht mehr
  eincheckbar, den Tag); `checkout` öffnet den Check-out-Dialog. Eine offene App bekommt eine Nachricht
  wie heute `OPEN_DAY`. Während der App-Sperre wird das vorgemerkt wie `pendingDay`.
- Der Relay bleibt unverändert: er sieht nur Zeitpunkte und verschlüsselte Blobs.

### Kompatibilität

- Kein neues Feld auf dem Draht, kein neuer Fixture-Stand unter `compat/`. Ein Desktop jeder Version sieht
  nur normale Ist-Slots.
- Die Meta bekommt neue Felder; ein älterer Stand der PWA mischt sie mit den Standardwerten und ignoriert sie.

### Datenschutz

Die Schicht liegt nur lokal in der Meta (mit der Verschlüsselung #490, sobald sie an ist). Die
Erinnerungs-Blobs tragen wie bisher Kategorie, Datum und Uhrzeiten, verschlüsselt mit dem eigenen
Push-Schlüssel; neu ist die Startzeit. Der Umsetzer prüft, ob `docs/datenschutz.md` die lokal gespeicherten
Daten oder den Inhalt der Erinnerungen so aufzählt, dass eine Zeile dazugehört (nach einer Änderung
`scripts/privacy_fixtures.py` laufen lassen).

### Später am Desktop

Nicht Teil dieses Vorhabens. Die Felder sind so gewählt, dass sie sich übertragen ließen: die Schicht hat
Datum, Slot-Kopie und Startzeit; der Schalter je Kategorie könnte additiv in `category_times` wandern
(Expand/Contract nach „Kompatibilität“, Regel 3, in `pwa/CLAUDE.md`).

## Reihenfolge der Umsetzung

1. **PR 1 – Teil 1** (schließt #549). Ohne sichtbare Änderung, aber ein zentraler Schreibweg, der beim Merge
   sofort bei allen Handys live ist.
2. **PR 2 – Teil 2** (schließt #582 „Check-in & Check-out bei Reservierungen“). Feature standardmäßig aus.

## Was Tests mindestens zeigen müssen

**Teil 1**
- Zwei `Store`-Instanzen auf einem Adapter (zwei Tabs): ein veralteter Tab, der ein anderes Feld schreibt,
  lässt das Feld des anderen stehen; zwei Tabs, die gleichzeitig Krankheitstage melden, behalten beide;
  `applyResponse` mit einem `setMeta` eines anderen Tabs während der Anfrage behält dessen Feld; `applyResponse`
  mit einem Tag und einer Reservierung, die ein anderer Tab während der Anfrage gespeichert hat, behält beide
  (Ersetzen und Löschen im inneren Fenster); der Zähler `seq` wird nie doppelt vergeben.
- Abweichung beim bedingten Schreiben führt zu erneutem Lesen; nach dem letzten Versuch ein Fehler.
- Alles davon mit Verschlüsselung an und aus; `migrate` überschreibt keinen inzwischen geschriebenen Datensatz.
- Die bestehende Suite läuft unverändert.

**Teil 2**
- `view-model.js`: eincheckbar (jede Bedingung einzeln), Wochenzeile vor, während und nach der Schicht, Schicht
  ohne passenden Slot, vergangener Tag, Status der Übersicht.
- `reminders-plan.js`: Feature aus und Kategorie aus ergeben exakt den heutigen Plan; `checkin` und
  `checkout` mit jedem Abstand; kein Plan für „aus“; nichts Vergangenes; ohne `reminders`-Block.
- `push-message.js`: Texte, Klickziele, alter Rückfall.
- `shift-policy.js`: Verschieben einer einzelnen Zeit (Schritte, Tagesgrenzen, Versatz außerhalb des Rasters);
  die bestehenden Tests des Editors bleiben unverändert grün. Im Browser mit Touch-Emulation: Zug auf „Start“
  und „Ende“ im Check-out-Dialog verschiebt nur das berührte Feld, bei „Aus“ keine Geste.
- `store.js`: Einchecken in zwei Tabs gleichzeitig, nur eines gewinnt; Auschecken atomar (Fehler beim
  Schreiben hinterlässt weder Slot ohne Schicht-Ende noch verlorene Schicht).
- `test/layout.test.js`/`test/contrast.test.js` für neue Flächen; Browser-Prüfung gegen den Dev-Server mit
  `--reservations` bei 280, 320 und 1024 px, Rückfrage, Auschecken, Hinweis am Folgetag, Benachrichtigung
  per Klick. Gerätetest auf Android und iPhone.

## Bekannte Grenzen

- **Zwei Slots derselben Kategorie am Tag:** Nach dem Auschecken des späteren erledigt die bestehende Regel den
  früheren (#438). Der spätere bleibt offen und eincheckbar.
- **Ohne Netz beim Einchecken** erreicht der neue Plan den Relay erst später; die Erinnerung zum Auschecken
  kann ausbleiben, eine zum Einchecken noch kommen (ein Tipp darauf öffnet dann den Tag).
- **Die Meldungen am Desktop** (Toast „Zeit nicht erfasst“) laufen weiter, weil er nichts vom Einchecken weiß,
  außer dort ist „Toast am Desktop unterdrücken“ an.
- **Zwei gekoppelte Handys** haben je eine eigene Schicht.
- **Ein noch offener Tab mit älterer PWA** (Übergang beim Deploy) schreibt die Meta weiter als Ganzes; Teil 1
  wirkt nur für Tabs, die ihn schon haben.
- **Ein veralteter Tab** rechnet den Erinnerungsplan aus seinem eigenen Stand und kann beim Senden eine
  Erinnerung zum Einchecken zurückbringen (gilt heute schon für Arbeitszeiten).

## Dem Umsetzer überlassen

- Namen und Schnitt der Funktionen und Module (etwa ein DOM-freies `checkin.js`), Namen der Meta-Felder.
- Die Schnittstelle des bedingten Schreibens im Adapter, die Vergleichsmethode für rohe Werte, die Zahl der
  Versuche.
- Symbol der Seite, genaue Texte der Dialoge und Hinweise, Form der Klick-Adresse.

## Meine Entscheidungen (nicht ausdrücklich abgestimmt)

- `vault.migrate` wird in Teil 1 mit gelöst, die Reihenfolge in `vault.batch` nicht.
- Eigene Seite „Check-in & Check-out“ zwischen „Benachrichtigungen“ und „Bedienung“, nur mit `reservations_enabled`.
- Standard der Erinnerungen: beide „Pünktlich“; Auswahl von 15 Minuten vorher bis 15 Minuten danach.
- Schalter je Kategorie Standard an, gespeichert als Liste der ausgeschalteten.
- Slots ohne Kategorie sind nicht eincheckbar (statt der zuerst vorgeschlagenen Zeile „Ohne Kategorie“).
- Startzeit beim Einchecken änderbar; Kategorie beim Auschecken fest.
- Einchecken schließt Rückfrage und Editor (zurück in die Woche); geänderte Zeilen im Editor lösen vorher eine
  Nachfrage aus.
- Im Editor steht der Abschnitt „Geplant“ im Reiter „Arbeitszeit“ über den Zeilen; während einer Schicht sind
  die übrigen Slots dort sichtbar, aber nicht eincheckbar.
- „Check-in verwerfen“ im Check-out-Dialog.
- Die Schicht bleibt unter „Noch ausstehend“, bis ausgecheckt ist.
- Nachfrage zum vergessenen Auschecken nur beim Start, dazu ein nicht schließbarer Hinweis in der Woche.
- Die Rückfrage beim Trennen nennt eine laufende Schicht.
