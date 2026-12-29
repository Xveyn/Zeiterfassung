# Fünf kleine Fixes am Abgleich – Design

Stand 2026-12-29. Freigegeben und umgesetzt.

## Anlass

Eine Analyse hat geprüft, ob der Abgleich statt nach Uhrzeit nach Ständen arbeiten sollte („git-light“). Ergebnis: kein
großer Umbau, keine Bibliothek. Fünf Fehler lassen sich einzeln und ohne neues Format beheben. Der Rest, übersehene
Doppelbearbeitungen im Drive-Sync, ist Issue #684.

## Ziel und Grenzen

- Keine still überschriebene Einstellung, kein falscher Konflikt „Handy gegen Handy“, kein Termin-Pingpong, keine
  Rückkehr gelöschter Tage nach einem gescheiterten Upload.
- `SCHEMA_VERSION`, `PROTOCOL`, Dateiformate und Web-App bleiben unverändert. Ältere Versionen arbeiten weiter mit.
- Jeder Fix ist für sich nützlich und einzeln zurücknehmbar.

## Die Fixes

### 1. Einstellungen nur bei einer Änderung stempeln

**Heute:** `Settings.set_synced` stempelt jeden Wert des gespeicherten Tabs neu. Wer an Gerät B nur eine andere Option
ändert, überschreibt mit seinem alten Stundenlohn die Änderung von Gerät A, ohne Konflikt.

**Neu:** Ein unveränderter Wert behält seinen Stempel. Hat er noch keinen, wird er nur gestempelt, wenn er vom Standard
abweicht: so reist ein früher gesetzter Wert weiter mit, ein Standardwert verdrängt aber keinen echten. Das Auflösen
eines Konflikts (`sync.resolve_conflict`) stempelt immer, auch wenn der gewählte Wert schon gilt. Kategorien und ihre
Standardzeiten werden immer gemeinsam gestempelt.

### 2. Die spätere Änderung an einem Tag gewinnt auch bei nachgehender Uhr

**Heute:** `Storage.save`/`delete`/`save_many` stempeln mit „jetzt“. Geht die Uhr gegenüber dem Gerät nach, das den Tag
zuletzt geschrieben hat, verliert die spätere Änderung vorläufig gegen die frühere.

**Neu:** Der Stempel liegt mindestens eine Sekunde über dem bisherigen Stand des Tages, solange dieser höchstens
15 Minuten voraus ist. Darüber gilt die eigene Uhr wie heute. Anders als bei den Reservierungen (dort ohne Grenze): ein
weit vorausliegender Stempel bliebe sonst über jede Änderung hinweg erhalten, und jede Änderung am Handy meldete bis
dahin einen falschen Konflikt.

Beim Auflösen eines Konflikts übernimmt die Auflösung den geschriebenen Stempel als `resolved_at`: Tag und Auflösung
müssen denselben tragen.

**Bleibt:** Der unnötige Konflikt selbst entsteht weiterhin; nur der vorläufig geltende Stand ist der richtige.

### 3. Stempel des Handys nie nach der Uhr des Desktops

**Heute:** Geht die Handy-Uhr einige Sekunden vor und ändert man denselben Tag nach dem Abgleich noch einmal, meldet der
Desktop einen Konflikt des Handys mit sich selbst: der erste Stempel liegt hinter dem Zeitpunkt des Abgleichs und gilt
als fremde Änderung.

**Neu:** `mobile_sync._phone_doc` begrenzt die Stempel von Ist-Tagen und Einstellungen auf die Empfangszeit des Desktops.
Die Untergrenze (`last_pull_at + 1 s`) gilt weiter. Beidseitige Änderungen bleiben ein Konflikt.

Liegt der Stand des Desktops selbst voraus (höchstens 15 Minuten), darf das Handy ihn um eine Sekunde überbieten.

**Verworfen:** Konflikte mit derselben Geräte-ID im Merge unterdrücken. Das griffe in `sync.merge` ein, das auch der
Drive-Sync nutzt, und ließe den Stempel in der Zukunft stehen.

### 4. Ein im Kalender gelöschter Slot bleibt gelöscht

**Heute:** Hat ein Tag mehrere Slots und löscht Desktop A den letzten der Liste, legt Desktop B den Termin beim nächsten
Abgleich neu an, A löscht ihn wieder, endlos. Beim Löschen eines früheren Slots rücken die übrigen nach, ihr Termin
bekommt einen neuen Stempel, und B übernimmt den Tag. Wird der einzige Slot gelöscht, greift die Regel für Tage ganz ohne
Termine.

**Neu:** Fehlt im Kalender der Termin eines Slots, der schon übertragen war (`gcal_event_id`), und wurde der Tag seit dem
letzten Abgleich nicht geändert, entfällt der Slot. Dieselbe Regel gilt heute schon, wenn alle Termine eines Tages
fehlen. Bedingung: mindestens ein Slot des Tages findet seinen Termin, am Tag selbst oder an einem anderen. Wurde der Tag seither geändert, wird der
Termin wie heute neu angelegt.

**Folge:** Löscht man einen von mehreren Terminen direkt im Google Kalender, verschwindet auch der Slot in der App. Heute
legt sie ihn neu an. Ein auf einen anderen Tag verschobener Termin zieht dagegen mit um.

### 5. Beim Kompaktieren erst hochladen, dann lokal aufräumen

**Heute:** `run_compaction_blocking` verwirft lokale Löschmarken vor dem Upload. Scheitert er, kennt niemand die noch
nicht übertragenen Löschungen, und die Tage kommen beim nächsten Abgleich zurück.

**Neu:** Das kompaktierte Dokument entsteht ohne Schreibzugriff auf die Stores. Erst nach gelungenem Upload räumt
`compact_local` mit demselben Zeitpunkt auf, unter `data_lock`; während des Uploads gemachte Änderungen sind jünger und
bleiben. Stirbt die App dazwischen, holt der nächste Abgleich das Aufräumen nach (die Grenze steht schon in Drive).

## Ansätze

- **A: fünf Fixes in einem PR, ein Commit je Fix (gewählt als Vorschlag).** Ein Review, ein Pre-Release-Punkt je Fix.
- **B: ein PR je Fix.** Einzeln besser zurückzunehmen, aber fünfmal CI und Review für kleine Änderungen.
- **C: gleich mit der Merkdatei für den Drive-Sync.** Behebt mehr, aber der Merge-Kern braucht eine Prüfung mit
  zwei Geräten und echtem Drive; die kleinen Fixes müssten darauf warten.

## Nachgewiesen

Ein Wegwerf-Prototyp der Fixes 1 bis 4 lief gegen die ganze Testsuite: nur vier Fehler, alle durch die Umgebung der Kopie
(kein Git-Repo, fehlende Typannotationen). Nachgestellt und behoben sind dabei Fix 3 (Handy-Uhr 5 s vor, zwei Änderungen)
und Fix 4 (zwei Desktops, ein gelöschter Slot). Fix 1, 2 und 5 belegt erst die Umsetzung.

## Tests

Je Fix zuerst ein Test, der heute scheitert. Dazu:

- 1: unverändert mit und ohne Stempel, Standardwert ohne Stempel, Auflösen mit gleichem Wert stempelt
- 2: Grenze knapp unter und über 15 Minuten, unlesbarer alter Stempel, Löschen und `save_many`
- 3: Gegenprobe beidseitige Änderung, Wiederholung nach verlorener Antwort erzeugt keinen zweiten Konflikt
- 4: seit dem letzten Abgleich geänderter Tag legt neu an; Tag ganz ohne passenden Termin bleibt wie heute; Pingpong über
  mehrere Runden mit zwei Geräten endet
- 5: gescheiterter Upload behält Löschmarken und Grenze; Änderung während des Uploads überlebt

## Nicht enthalten

- Übersehene Doppelbearbeitungen im Drive-Sync (#684)
- Ein Einstellungen-Dialog, der offen war, während ein Abgleich den Wert änderte: Speichern überschreibt ihn weiterhin
- Ein Gerät löscht offline, während ein anderes kompaktiert: der Tag kommt weiterhin zurück
- Konflikte für Reservierungen und Krankheitstage, Zusammenführen einzelner Slots

## Im Pre-Release prüfen

Echte Google-Dienste sind nötig für 4 (zwei Geräte, ein Kalender) und 5; 1 und 2 brauchen zwei Geräte am Drive-Sync.
Fix 3 lässt sich mit Handy und Desktop prüfen. Was ungeprüft bleibt, steht im PR.
