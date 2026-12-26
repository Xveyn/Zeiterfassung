# Fünf Desktop-Befunde – Design

Freigegeben am 2026-12-26: Auswahl und Verhalten wie unten, alles in einem PR, vor dem PR ein
kritisches Review durch Fable. Der Pre-Release folgt später, vor dem nächsten Release.

## Anlass

Ein Review des Repos fand fünf kleine, voneinander unabhängige Fehler der Desktop-App. Jeder lässt
sich ohne neues Konzept beheben und unter Linux testen.

## Verhalten

1. **Vorgemerktes Update.** Beim Beenden wird es nur installiert, wenn `auto_update_enabled` an ist
   **und** `pending_update_release_id` neuer ist als die installierte Version (`is_newer`). Sonst
   werden die drei `pending_update_*`-Werte geleert und die Datei gelöscht, mit einer Logzeile. Eine
   fehlende oder unlesbare Kennung gilt als „nicht neuer“. Das Abschalten der Automatik löscht
   nichts sofort: wer sie vor dem Beenden wieder einschaltet, muss nicht neu laden.
2. **Abgerissene GitHub-Antwort.** Bricht die Antwort beim Lesen ab (`http.client.HTTPException`,
   etwa `IncompleteRead`), ist das ein Verbindungsfehler (`offline`). Unlesbare Bytes
   (`UnicodeDecodeError`) sind `other`. Der Updates-Tab bleibt nicht mehr auf „Prüfe…“ stehen. Der
   Changelog-Abruf liefert in beiden Fällen `None`.
3. **Tokens im DEBUG-Log.** `requests_oauthlib` und `oauthlib` bleiben auch mit
   `ZEITERFASSUNG_LOG_LEVEL=DEBUG` auf WARNING.
4. **Google-Anmeldung nicht abgeschlossen.** Der Anmelde-Flow läuft für Gmail, Drive und Kalender
   über eine gemeinsame Funktion mit einem Zeitlimit von 300 Sekunden. Danach erscheint themed und
   ohne Traceback „Anmeldung nicht abgeschlossen“.
5. **Rechtsklick-Löschen.** Es gelten die Sperren des Linksklicks: läuft „Zeiterfassung entfernen“,
   passiert nichts; hat der Tag einen offenen Sync-Konflikt, öffnet sich der Konfliktdialog. Das
   sperrt an diesem Tag auch das Löschen von Reservierung, Urlaub und Krankheit.

**Ergänzung beim Planen:** Lehnt der Nutzer auf der Google-Seite ab (`access_denied`), kommt heute
ein Traceback-Dialog. Er bekommt dieselbe Meldung wie beim Zeitlimit, weil es derselbe Fall ist.

## Ansätze

- **Ein PR** (gewählt) statt dreier nach Thema: weniger Aufwand, dafür ein gemischter Diff. Je
  Befund ein eigener Commit hält ihn lesbar.
- **Update:** Prüfung beim Anwenden (gewählt) statt Löschen beim Abschalten. Nur sie deckt auch
  den Fall ab, dass inzwischen von Hand eine neuere Version installiert wurde.
- **Anmeldung:** eine gemeinsame Funktion in `oauth_utils` (gewählt) statt des Zeitlimits an drei
  Stellen; die Fehlermeldung hinge sonst dreimal an einer Ausnahme der Google-Bibliothek.

## Nicht Teil davon

- Herunterfahren mit der App im Tray, CI- und Release-Build, Sync-Konflikterkennung.
- Ein Browser, der eine Verbindung zum lokalen Anmelde-Server öffnet und nichts sendet: das
  Zeitlimit der Bibliothek gilt nur bis zur ersten Verbindung. Bleibt bestehen.
- Kein Versionsbump und kein CHANGELOG-Eintrag; beides kommt mit dem Release-PR.
