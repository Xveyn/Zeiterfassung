// pwa/write-guard.js
// @ts-check
// Bezugspunkte für bedingtes Schreiben: jeder Speicher-Adapter merkt sich je Datensatz den
// rohen Wert, den er zuletzt gelesen oder selbst geschrieben hat. Ein Batch kann Bedingungen
// tragen und bricht ganz ab, wenn ein gespeicherter Datensatz davon abweicht — so
// überschreibt ein Tab nie, was ein anderer inzwischen geschrieben hat.

export class StaleWriteError extends Error {
  constructor() {
    super('Der Speicher wurde gleichzeitig an anderer Stelle geändert.');
    this.name = 'StaleWriteError';
  }
}

/** Gleicher roher Stand? Beide `undefined` (nicht vorhanden) gelten als gleich.
 *  @param {any} a
 *  @param {any} b
 *  @returns {boolean} */
export function sameRaw(a, b) {
  if (a === undefined && b === undefined) return true;
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Die gemerkten Stände eines Adapters; gespeichert werden Kopien, damit weder Aufrufer
 *  noch spätere Schreibvorgänge sie verändern. */
export function createSeenRecords() {
  /** @type {Map<string, Map<string, any>>} */
  const seen = new Map();
  /** @param {string} store */
  const forStore = (store) => {
    let m = seen.get(store);
    if (!m) { m = new Map(); seen.set(store, m); }
    return m;
  };
  return {
    /** Ersetzt den Stand eines Stores durch genau die gelesenen Datensätze.
     *  @param {string} store
     *  @param {{key: string, value: any}[]} rows */
    rememberStore(store, rows) {
      const m = new Map();
      for (const { key, value } of rows) m.set(key, structuredClone(value));
      seen.set(store, m);
    },
    /** Übernimmt erfolgreich geschriebene Operationen (`delete` = nicht vorhanden).
     *  @param {{store: string, op: string, key: string, value?: any}[]} ops */
    rememberOps(ops) {
      for (const { store, op, key, value } of ops) {
        if (op === 'put') forStore(store).set(key, structuredClone(value));
        else if (op === 'delete') forStore(store).delete(key);
      }
    },
    /** Gemerkter Stand (Kopie); `undefined` = nicht vorhanden.
     *  @param {string} store
     *  @param {string} key
     *  @returns {any} */
    baseline(store, key) {
      return structuredClone(seen.get(store)?.get(key));
    },
  };
}
