# PWA: Löschen und Ändern kommen sicher am Desktop an (#566, #565, #610, #584)

## Ziel

Wer am Handy eine Reservierung oder einen Krankheitstag löscht oder ändert, soll sich darauf verlassen können: Die
Eingabe kommt am Desktop an und bleibt, oder das Handy zeigt, dass sie nicht angenommen wurde. Heute gibt es vier Wege,
auf denen das nicht stimmt:

| Issue | Was passiert |
|---|---|
| #566 | Ein entfernter Krankheitstag kommt zurück, wenn der Desktop ihn schon kannte, das Handy aber nie eine Bestätigung bekam. |
| #565 | Trägt die Reservierung des Desktops einen Stempel in der Zukunft, wird jede Änderung am Handy abgelehnt. Eine abgelehnte Löschung hängt unsichtbar fest, bis der Tag vergangen ist. |
| #610 | Eine abgelehnte, nie bestätigte Reservierung verwirft das Handy beim Löschen nur lokal; kannte der Desktop eine frühere Fassung, kommt sie zurück. |
| #584 | Speichert ein zweiter Tab denselben Tag während eines Abgleichs mit derselben Versionsnummer, ersetzt die Antwort diesen Stand. |

**Nicht Ziel:** neue Oberfläche, ein Feld auf dem Draht (`PROTOCOL` bleibt 2) oder eine Änderung am Ablauf des Abgleichs.

## Möglichkeiten für #565

Beispiel: Es ist 10:00 Uhr, die Reservierung des Desktops trägt 12:00, weil seine Uhr beim Speichern vorging.

- **A: nur eine Grenze für den Stempel am Handy.** Die Änderung wird angenommen, verliert aber gegen 12:00. Die Eingabe
  geht still verloren, bis die echte Zeit den Stempel eingeholt hat. Kleinste Lösung.
- **B: A und ein Hinweis am Handy.** Ehrlich, aber ändern muss man die Reservierung weiter am Desktop.
- **C: eine Regel am Desktop.** Der Desktop nimmt die Änderung an, wenn sein eigener Stempel in der Zukunft liegt. Wirkt
  erst mit dem nächsten Desktop-Release.

**Entschieden: C**, abgesichert mit Tests. Es behebt die Ursache und braucht am Desktop nur wenige Zeilen.

**Ohne die Grenze aus A.** Die PWA ist mit dem Merge live, der Desktop erst mit dem Release, und viele Desktops hängen
länger zurück. Mit der Grenze gingen Änderungen in dieser Zeit still verloren; heute werden sie sichtbar abgelehnt. Das
Handy sendet deshalb weiter „alter Stempel + 1 s“. Ein älterer Desktop lehnt das sichtbar ab wie bisher, ein neuer nimmt
es an. Nebenbei entfällt ein Nachteil der ersten Fassung: Der Stempel belegt, dass das Handy den Stand des Desktops
gesehen hat, es gewinnt also nie blind.

## Lösung

### 1. Stempel am Handy (`pwa/store.js`, #565)

- **Reservierung, die der Desktop bestätigt hat** (`synced_version` ≥ 1): unverändert alter Stempel + 1 s, ohne Grenze.
- **Reservierung, die er nie bestätigt hat** (`synced_version` 0): Der Stempel stammt von diesem Handy. Hier gilt die
  Grenze der Krankheitstage (`_stampAfter(previous, true)`). Wer mit vorgehender Handy-Uhr gespeichert hat, kann nach
  dem Stellen der Uhr neu speichern oder löschen, und der Desktop nimmt es an.
- **Wert an der Grenze:** Läge der neue Stempel mehr als 14 Minuten vor der Uhr des Handys, gilt künftig die aktuelle
  Zeit statt „jetzt + 14 Minuten“. Der spätere Stempel gewinnt gegen einen fernen ohnehin nie, wird aber abgelehnt,
  sobald die Handy-Uhr gut eine Minute vorgeht. Das gilt auch für Krankheitstage und Ist-Zeiten anderer Geräte, weil
  sie den Helfer teilen.

### 2. Löschen geht immer hinaus (`pwa/store.js`, #566, #610)

- `clearReservation` und `clearSick` schreiben immer einen Tombstone. Die beiden Ausnahmen („abgelehnt und nie
  bestätigt“, „nie bestätigt“) entfallen, ebenso der Zweig „unterwegs entfernt“ in `_applySick`, den danach kein Weg
  dieser PWA mehr auslöst.
- **Eine abgelehnte Löschung wird verworfen** statt als „abgelehnt“ behalten (`markReservationError`, `markSickError`).
  Der Abgleich meldet den Grund wie heute, der nächste zeigt wieder den Stand des Desktops, und man kann erneut löschen.
  Bei einer Reservierung, die der Desktop bestätigt hat, bleibt der Tombstone bis dahin als erledigt liegen: Wer den Tag
  gleich neu anlegt, verlöre sonst still gegen den Stempel des Desktops (im Review gefunden).
- Schon festhängende abgelehnte Löschungen räumt die nächste angewandte Antwort auf.

### 3. Regel am Desktop (`src/mobile_reservations.py`, #565)

- Die Prüfung „modified_at liegt in der Zukunft“ misst nicht mehr nur gegen die Uhr, sondern gegen den späteren Wert aus
  **Uhr und gespeichertem Stempel des Tages**. Die Toleranz bleibt 15 Minuten.
- `parse_reservations` und `parse_request` bekommen dafür die gespeicherten Stempel (`stored_stamps`, Vorgabe leer, dann
  gilt die bisherige Regel). Die Route liest sie aus dem `ReservationStore`.
- In `merge_phone` gewinnt „alter Stempel + 1 s“ schon heute, der Tag behält diesen Stempel, dieselbe
  Anfrage zweimal ändert nichts, und der Abgleich mit dem Google-Kalender löscht den Termin, statt die Reservierung
  zurückzuholen (alles nachgestellt).
- Ein Stempel weit in der Zukunft bleibt verboten, wenn der Desktop für den Tag einen normalen oder keinen trägt.
- **Danach neu anlegen** (`merge_phone`, neuer Parameter `ceiling` = Empfangszeit + 15 Minuten): Der gelöschte Tag trägt
  am Desktop weiter den Stempel in der Zukunft. Das Handy kennt gelöschte Tage nicht und legt eine neue Reservierung mit
  der aktuellen Zeit an; sie verlöre still. Liegt der Stempel eines **gelöschten** Tages hinter `ceiling`, gewinnt die
  neue Reservierung und bekommt dessen Stempel + 1 s. Für lebende Tage gilt das nicht.

### 4. Krankheits-Löschung für unbekannte Tage (`src/mobile_sick.py::phone_records`, Folge von #566)

Der Desktop verwirft eine Löschung für einen Tag, den er nicht kennt, wie bei den Reservierungen. Heute legte er dafür
einen Tombstone an. Mit Teil 2 entstünde der auch für einen Tag, der am Handy nur versehentlich krank gemeldet und vor
dem ersten Abgleich wieder entfernt wurde, und er ginge mit dem Drive-Sync weiter. Das sind Gesundheitsdaten ohne Zweck.

### 5. „Gesendet und unverändert“ (`pwa/store.js`, #584)

Ein gesendeter Tag gilt nur dann als unverändert, wenn Versionsnummer **und** `modified_at` dem gesendeten Stand
entsprechen. Das betrifft alle vier Stellen in `_responseOps` und `_applyReservations` (Antwort nennt den Tag, Antwort
nennt ihn nicht). Bei einer Abweichung bleibt der lokale Stand und geht mit dem nächsten Abgleich hinaus. Übrig bleibt
eine Kollision innerhalb derselben Sekunde.

## Alte und neue Stände nebeneinander

Die PWA ist mit dem Merge live, der Desktop erst mit dem nächsten Release.

Nur #565 braucht den neuen Desktop ganz. #610 und #584 wirken sofort, #566 ebenso.

| Desktop | Verhalten mit der neuen PWA |
|---|---|
| ohne Teil 3, Änderung | wird sichtbar abgelehnt, wie heute |
| ohne Teil 3, Löschung | wird sichtbar abgelehnt, hängt aber nicht mehr fest: der nächste Abgleich zeigt die Reservierung wieder, löschen lässt sie sich am Desktop |
| ohne Teil 3, neue Reservierung nach einer Löschung am Desktop | verliert still, wie heute, bis die Zeit den Stempel eingeholt hat |
| ohne Teil 4 | legt für unbekannte Krankheitstage einen Tombstone an, bis zur nächsten Kompaktierung |

Eine noch gecachte alte PWA profitiert von Teil 3 sofort: Sie sendet schon „alter Stempel + 1 s“.

## Tests

Jeder Test muss ohne die zugehörige Änderung rot sein. Ausgenommen sind die mit „(bleibt so)“: Sie halten fest, was sich
nicht ändern darf.

**PWA (`pwa/test/store.test.js`)**
- Reservierung mit Desktop-Stempel zwei Stunden in der Zukunft: Speichern und Löschen senden „alter Stempel + 1 s“
  (bleibt so).
- Nie bestätigte Reservierung mit eigenem Stempel in der Zukunft: Speichern und Löschen senden die aktuelle Zeit.
- Löschen einer abgelehnten, nie bestätigten Reservierung sendet einen Tombstone (ersetzt den Test, der das lokale
  Verwerfen festhält).
- Eine abgelehnte Löschung verschwindet lokal, zählt weder als „abgelehnt“ noch als „nicht übertragen“, und die
  nächste Antwort bringt den Stand des Desktops; für Reservierung und Krankheitstag.
- Ein bereits gespeicherter abgelehnter Tombstone wird mit der nächsten Antwort aufgeräumt.
- Krankheitstag: gemeldet, während der Anfrage erneut gemeldet, danach entfernt; er kommt nicht zurück (Ablauf aus
  #566). Ebenso nach einer verlorenen Antwort.
- #584 mit zwei Tabs über einem gemeinsamen Backend, für einen Tag und eine Reservierung: Der Stand des zweiten Tabs
  bleibt und gilt als „nicht übertragen“.

**Desktop (`tests/test_mobile_reservations.py`, `tests/test_reservations.py`, `tests/test_mobile_sick.py`)**
- `parse_reservations` mit gespeichertem Stempel in der Zukunft: alter Stempel + 1 s wird angenommen, mehr als 15
  Minuten darüber abgelehnt.
- Gespeicherter Stempel normal, fehlend oder unlesbar: bisherige Regel, auch genau an der Grenze.
- `merge_phone` mit gelöschtem Tag hinter `ceiling`: die neue Reservierung gewinnt, dieselbe Anfrage ein zweites Mal
  ändert nichts; genau auf `ceiling` und bei einem lebenden Tag gilt die bisherige Regel (bleibt so).
- Eine so gelöschte Reservierung übersteht `merge_reservations`, der Termin steht zum Löschen an (bleibt so).
- Die Route reicht die gespeicherten Stempel durch (verschlüsselter Abgleich in `tests/test_mobile_routes.py`).
- Tombstone für einen unbekannten Krankheitstag wird verworfen, für einen bekannten übernommen.

**Ende zu Ende (echte PWA-Logik gegen `perform_sync`)**
- `tests/test_mobile_reservation_clear_e2e.py`, **neuer Desktop**: Reservierung mit Stempel in der Zukunft am Handy
  löschen und ändern; nach einem Abgleich stimmen beide Seiten überein, nach einem zweiten auch. Nach dem Löschen neu
  angelegt, kommt die neue Reservierung an.
- Ebenda, **Desktop vor dem Release** (ohne `stored_stamps`): Die Löschung wird abgelehnt, danach ist nichts „nicht
  übertragen“, und der nächste Abgleich zeigt die Reservierung wieder.
- `tests/test_mobile_sick_e2e.py`: entfernter Krankheitstag nach verlorener Antwort bleibt entfernt.

## Doku

- `docs/known-limitations.md`: die beiden behobenen Grenzen entfallen (abgelehnte Reservierung kommt zurück, entfernter
  Krankheitstag kommt zurück). Neu: Krankheitstage mit Stempel in der Zukunft (s. unten).
- `pwa/CLAUDE.md`: „Löschen“ bei Reservierungen, „Version ab 1“ und „Bekannte Grenze“ bei Krankheitstagen, der Satz zu
  `dirty_version` unter „Mehrere Tabs“.
- `src/CLAUDE.md`: Zukunftsprüfung der Reservierungen (`stored_stamps`) und `phone_records`.

## Nicht Teil

- **Krankheitstage mit einem Desktop-Stempel in der Zukunft.** Dort verliert eine Änderung des Handys weiter still. Sie
  laufen über `sync.merge`, das auch der Drive-Sync nutzt.
- **Löschen am Desktop selbst.** `ReservationStore.delete` und `save` stempeln mit der aktuellen Zeit. Trägt der
  Kalendertermin eine spätere, holt ihn der Kalender-Abgleich zurück. Gleiche Ursache, eigenes Issue.
- **Unbedingte Schreibwege veralteter Tabs** bleiben, wie in #549 entschieden.
