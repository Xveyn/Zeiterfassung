# Relay-Verbindung: Warnung erst nach Toleranz — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kurze Abbrüche einer Relay-Box loggen eine Info-Zeile statt einer Warnung; gewarnt wird erst nach 30 s am Stück (Drosselung sofort).

**Architecture:** Nur `src/relay_link.py`: der Leser-Thread je Box führt den Zustand des laufenden Ausfalls (Beginn, erster Grund, schon gewarnt) und entscheidet daran die Log-Stufe. Verbindungsverhalten (Backoff, Heartbeat, Neuverbinden) bleibt unverändert.

**Tech Stack:** Python 3.12, `logging`, pytest mit `caplog`, Fälschungen aus `tests/fakes_relay.py`.

**Spec:** `docs/superpowers/specs/2026-12-08-relay-log-toleranz-design.md`

## Global Constraints

- Grenze: `LinkTiming.warn_after_s: float = 30.0`.
- Warnung: `Relay-Box <marke> seit <Dauer> nicht verbunden (<Grund>), neuer Versuch nach Wartezeit`, höchstens eine je Ausfall.
- Drosselung (Code 1008) warnt sofort: `Relay-Box <marke> nicht verbunden (gedrosselt, Code 1008), neuer Versuch nach Wartezeit`.
- Wiederverbunden nach Fehlschlag: INFO `Relay-Box <marke> verbunden nach <Dauer> (zuvor: <erster Grund>)`; erstes Verbinden ohne Fehlschlag: INFO `Relay-Box <marke> verbunden`; Neuverbinden ohne Fehlschlag (`wiped`): keine zusätzliche Zeile.
- Dauer: unter 120 s `"<n> s"` (gerundet, mindestens 1), sonst `time_utils.format_minutes_hm(int(s // 60))`.
- Geheimnis nie im Log (nur `short_mark`), von Ausnahmen nur Typ bzw. `ConnectFailed.kind`.
- Modul bleibt in der Annotations-Whitelist: vollständige Annotationen, `ruff` und `pyright` sauber.

## Review Focus

1. Neuverbinden nach `1000 wiped` (kein Fehlschlag) darf keine zweite „verbunden“-Zeile erzeugen → Test in Task 1.
2. Fehlschlag beim allerersten Verbinden, danach Erfolg → „verbunden nach … (zuvor: …)“, keine Warnung unter der Grenze → Test in Task 1.
3. Drosselung mitten in einem noch nicht gewarnten Ausfall warnt sofort, danach keine zweite Warnung im selben Ausfall → Test in Task 1.
4. Stopp (`set_boxes` ohne die Box, `shutdown`) während eines Ausfalls erzeugt keine Warnung → abgedeckt, weil der Stopp-Pfad `_report_failure` nicht ruft; kein eigener Test.
5. Neue Texte tragen nie das Geheimnis → bestehender `test_secret_never_logged` läuft über Fehlschläge; dort `warn_after_s=0.0` setzen, damit auch die Warnung mitgeprüft wird.

---

### Task 1: Toleranz im Log der Relay-Verbindung

**Files:**
- Modify: `src/relay_link.py` (`LinkTiming`, `_Box`, `_report_failure`, `_report_ok`, Aufruf in `_closed_outcome` für 1008; neuer Helfer `_duration_text`)
- Modify: `src/CLAUDE.md` (Abschnitt „Regeln der Relay-Verbindung“, Punkt *Geheimnis*: Satz „Offline loggt eine Box eine Warnung je Zustandswechsel …“ durch die neue Regel ersetzen)
- Test: `tests/test_relay_link.py`

**Interfaces:**
- Produces: `LinkTiming.warn_after_s: float = 30.0`; `_duration_text(seconds: float) -> str`; `_report_failure(box: _Box, kind: str, *, urgent: bool = False) -> None`.
- `_Box` ersetzt `reported` durch leserseitige Felder: `down_since: float | None`, `down_kind: str`, `warned: bool`, `ever_connected: bool` (Docstring der Klasse: gehören allein dem Leser-Thread).

- [ ] **Step 1: Tests schreiben** (in `tests/test_relay_link.py`, Abschnitt „Geheimnis und Log“; Hilfsfunktionen `warnings_of(caplog)` und `infos_of(caplog)` filtern `r.name == "src.relay_link"` nach Stufe)

```python
def test_duration_text():
    assert _duration_text(0.3) == "1 s"
    assert _duration_text(31.4) == "31 s"
    assert _duration_text(245) == "4 min"
    assert _duration_text(7500) == "2 h 5 min"

def test_short_drop_logs_info_not_warning(make_link, caplog):
    # warn_after_s=60; verbinden, close_from_server(1006), auf zweite Verbindung warten
    # (wait_until: INFO mit "verbunden nach" vorhanden)
    assert not warnings_of(caplog)
    assert f"Relay-Box {short_mark(SECRET)} verbunden nach" in msg
    assert "(zuvor: geschlossen, Code 1006)" in msg

def test_first_connect_logs_plain_line(make_link, caplog):
    assert [m for m in infos_of(caplog) if "verbunden" in m] == [f"Relay-Box {short_mark(SECRET)} verbunden"]

def test_failed_first_connect_then_success(make_link, caplog):
    # connect.plan(ConnectFailed("gaierror")), warn_after_s=60
    assert not warnings_of(caplog)
    assert "(zuvor: gaierror)" in <INFO "verbunden nach">

def test_outage_below_limit_does_not_warn(make_link, caplog):
    # always_fail = OSError, backoff=(0.001,), warn_after_s=60; connect.wait_calls(20)
    assert not warnings_of(caplog)

def test_outage_warns_once_after_limit(make_link, caplog):
    # always_fail = OSError, backoff=(0.01,), warn_after_s=0.2
    # wait_until(eine Warnung); danach connect.wait_calls(count + 10)
    assert len(warnings_of(caplog)) == 1
    assert "seit" in w and "nicht verbunden (OSError)" in w

def test_recovery_rearms_warning(make_link, caplog):
    # ersetzt test_offline_logs_once_per_state_change; warn_after_s=0.0
    # Ausfall → 1 Warnung; wieder online → INFO "verbunden nach … (zuvor: OSError)";
    # Ausfall per close_from_server(1006) mit always_fail → genau 2 Warnungen

def test_throttle_warns_immediately(make_link, caplog):
    # warn_after_s=60; verbunden; close_from_server(1008)
    # wait_until(Warnung mit "gedrosselt, Code 1008"); nach weiteren Versuchen genau 1 Warnung

def test_wiped_reconnect_logs_no_extra_line(make_link, caplog):
    # verbunden; close_from_server(1000, "wiped"); connect.wait_calls(2) und connected(link)
    assert len([m for m in infos_of(caplog) if " verbunden" in m]) == 1
```

Außerdem: `test_a_failed_connect_logs_its_kind` und `test_secret_never_logged` bekommen `warn_after_s=0.0` in ihrem `LinkTiming`.

- [ ] **Step 2: Tests laufen lassen, Fehlschlag prüfen**

Run: `/home/sven/projects/Zeiterfassung/.venv/bin/python -m pytest tests/test_relay_link.py -q`
Expected: FAIL (u. a. `ImportError: _duration_text`, `TypeError: unexpected keyword 'warn_after_s'`).

- [ ] **Step 3: Umsetzen in `src/relay_link.py`**

`_report_failure`: beim ersten Fehlschlag eines Ausfalls `down_since = time.monotonic()`, `down_kind = kind`; warnen, wenn noch nicht gewarnt und (`urgent` oder Dauer ≥ `warn_after_s`), sonst DEBUG wie heute. `urgent=True` nur für die Drosselung in `_closed_outcome`; die normale Warnung nennt `seit <Dauer>`, die gedrosselte den Text aus den Global Constraints. `_report_ok`: mit `down_since` die Zeile „verbunden nach … (zuvor: …)“ und Ausfall zurücksetzen; ohne `down_since` nur beim ersten Mal (`ever_connected`) „verbunden“. `_duration_text` nutzt `time_utils.format_minutes_hm`.

- [ ] **Step 4: Tests laufen lassen**

Run: `/home/sven/projects/Zeiterfassung/.venv/bin/python -m pytest tests/test_relay_link.py tests/test_relay_service.py tests/test_ws_client.py -q`
Expected: PASS.

- [ ] **Step 5: `src/CLAUDE.md` nachziehen, dann volle Prüfung**

Run: `/home/sven/projects/Zeiterfassung/.venv/bin/python -m pytest -q && ruff check . && uvx pyright@1.1.411 src/relay_link.py`
Expected: alles grün, keine Befunde.

- [ ] **Step 6: Commit** (erst nach Rückfrage beim Nutzer)

```bash
git add src/relay_link.py src/CLAUDE.md tests/test_relay_link.py docs/superpowers/specs/2026-12-08-relay-log-toleranz-design.md docs/superpowers/plans/2026-12-08-relay-log-toleranz.md
git commit -m "fix(relay): kurze Verbindungsabbrüche als Info, Warnung erst nach 30 s"
```
