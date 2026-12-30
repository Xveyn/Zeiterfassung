// pwa/unpair.js
// Der Ablauf von „Trennen und lokale Daten löschen“ (#499), ohne DOM: die Schritte kommen als Funktionen herein,
// die Reihenfolge und die Fehlerregeln stehen hier.

import { WipedError } from './write-guard.js';

// Länger als das Zeitlimit des Relays (15 s); die Abfragen des Browsers davor haben keines.
const PUSH_LIMIT_MS = 20_000;

/** `steps`: `exclusive(work)` (führt `work(held)` unter der Sperre des Abgleichs aus),
 *  `notifyDesktop(held) → 'sent' | 'queued' | 'failed'`, `disablePush()`, `clearSession()`, `clearDebug()`,
 *  `freeze()`, `wipe()`, `thaw()`, `reload()`, `log(label, error)`. Liefert `run()`: `{ ok, notified }` oder
 *  `{ ok: false, error }`.
 *
 *  Die ersten vier Schritte sind best effort: ein Fehler wird geloggt und hält nichts auf, der Nutzer hat
 *  bestätigt. Gelöscht wird erst nach dem Einfrieren (#585, Begründung in `pwa/CLAUDE.md`, „Trennen“); scheitert
 *  eines von beiden, wird aufgetaut, nicht neu geladen und nichts als gelöscht gemeldet. Ein Aufruf während eines
 *  laufenden teilt dessen Ergebnis, die Abmeldung geht nie zweimal hinaus.
 *
 *  Alles läuft unter einer Sperre (#590): ein Abgleich aus einem anderen Tab zwischen Abmeldung und Löschen ersetzte die
 *  Abmeldung in der Box. Gibt es die Sperre nicht, wird trotzdem gelöscht; hat ein anderer Tab schon gelöscht, dagegen nicht. */
export function createUnpairRunner({
  exclusive = (work) => work(), notifyDesktop, disablePush, clearSession, clearDebug, freeze, wipe, thaw, reload, log,
  pushLimitMs = PUSH_LIMIT_MS,
}) {
  let running = null;

  const attempt = async (label, work) => {
    try {
      return await work();
    } catch (error) {
      log(label, error);
      return undefined;
    }
  };

  /** Unter der Sperre darf nichts unbegrenzt warten: solange gleicht kein anderer Tab ab. */
  const limited = async (work, ms) => {
    let timer;
    const timeout = new Promise((_resolve, reject) => {
      timer = setTimeout(() => reject(new Error('keine Antwort')), ms);
    });
    try {
      return await Promise.race([work(), timeout]);
    } finally {
      clearTimeout(timer);
    }
  };

  const steps = async (held) => {
    // Zuerst der Desktop: danach darf keine Anfrage mehr an die Box gehen (ein `put` ersetzte den Slot).
    const notified = (await attempt('Abmeldung am Desktop', () => notifyDesktop(held))) ?? 'failed';
    await attempt('Push abmelden', () => limited(disablePush, pushLimitMs));
    await attempt('Sitzungsmerker löschen', clearSession);
    await attempt('Protokoll löschen', clearDebug);
    try {
      await freeze();
      await wipe();
    } catch (error) {
      log('Lokale Daten löschen', error);
      await attempt('Speicher freigeben', thaw);
      return { ok: false, error };
    }
    await attempt('Neu laden', reload);
    return { ok: true, notified };
  };

  const once = async () => {
    let started = null;
    try {
      return await exclusive((held) => { started = steps(held); return started; });
    } catch (error) {
      if (started === null && error instanceof WipedError) return { ok: false, error };
      log('Sperre für das Trennen', error);
      return started ?? steps({ unpair: async () => ({ state: 'failed' }) });
    }
  };

  return function run() {
    if (!running) running = once().finally(() => { running = null; });
    return running;
  };
}
