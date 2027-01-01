// pwa/db.js
// IndexedDB-Adapter für `store.js`: drei Object Stores (`entries`: Schlüssel = Datum,
// `meta`: ein Datensatz unter dem Schlüssel `meta`, `reservations`). Dünne Schicht: die
// Fachlogik steckt in `store.js` und ist in Node getestet; hier prüft ein Test mit
// einer Attrappe Form und Fehlerpfade, das echte IndexedDB wird von Hand im Browser geprüft.
//
// Vertrag (gleich dem von `memory-adapter.js`):
// - `getAll(store)` liest alle Datensätze und merkt sie sich als Bezugspunkte; `read(store, key)`
//   liest einen Datensatz frisch und ändert die Bezugspunkte nicht; `baseline` ist synchron.
// - `batch(ops, {expect})` wendet alle Operationen in EINER Transaktion an: ein Tag und das
//   neue Token werden nie getrennt geschrieben. Mit `expect` liest dieselbe Transaktion zuerst
//   jeden Datensatz und schreibt nur, wenn alle noch ihrem Bezugspunkt gleichen, sonst bricht
//   sie ab und wirft `StaleWriteError`: zwischen Prüfen und Schreiben kann kein anderer Tab
//   dazwischenschreiben. Nach dem Commit gelten die geschriebenen Werte als Bezugspunkte.
//   Mit `epoch` (auch `undefined` = keine) muss außerdem die Löschkennung (`WIPE_KEY`) passen, sonst `WipedError`;
//   sie wird zuerst geprüft. Operationen: `put`, `delete`, `clear` (leert den ganzen Store).
import { StaleWriteError, WIPE_KEY, WipedError, sameRaw, createSeenRecords } from './write-guard.js';

const VERSION = 2;                  // 2: Object Store `reservations`; ein Upgrade lässt `entries`/`meta` unberührt
const STORES = ['entries', 'meta', 'reservations'];

function requestResult(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function transactionDone(transaction) {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    // Im geblubberten `onerror` ist `transaction.error` noch nicht gesetzt: der Fehler steht am Auslöser.
    transaction.onerror = (event) => reject(event?.target?.error ?? transaction.error ?? new Error('Schreibfehler'));
    transaction.onabort = () => reject(transaction.error ?? new Error('Transaktion abgebrochen'));
  });
}

export function openDatabase(factory = globalThis.indexedDB, name = 'zeiterfassung') {
  return new Promise((resolve, reject) => {
    if (!factory) {
      reject(new Error('IndexedDB ist nicht verfügbar'));
      return;
    }
    const request = factory.open(name, VERSION);
    request.onupgradeneeded = () => {
      for (const store of STORES) {
        if (!request.result.objectStoreNames.contains(store)) request.result.createObjectStore(store);
      }
    };
    request.onerror = () => reject(request.error);
    let abandoned = false;
    request.onblocked = () => {
      abandoned = true;
      reject(new Error('IndexedDB ist von einem anderen Tab blockiert'));
    };
    request.onsuccess = () => {
      const database = request.result;
      if (abandoned) {                  // die Anfrage lief nach der Ablehnung doch noch durch: nicht lecken
        database.close();
        return;
      }
      // Ein zweiter Tab oder ein neuer Service Worker will das Schema hochziehen: freigeben,
      // sonst blockiert diese Verbindung dessen Upgrade.
      database.onversionchange = () => database.close();
      const seen = createSeenRecords();
      resolve({
        async getAll(storeName) {
          const transaction = database.transaction(storeName, 'readonly');
          const store = transaction.objectStore(storeName);
          const [keys, values] = await Promise.all(
            [requestResult(store.getAllKeys()), requestResult(store.getAll())]);
          const rows = keys.map((key, index) => ({ key, value: values[index] }));
          seen.rememberStore(storeName, rows);
          return rows;
        },
        async read(storeName, key) {
          const transaction = database.transaction(storeName, 'readonly');
          const value = await requestResult(transaction.objectStore(storeName).get(key));
          return { value, baseline: structuredClone(value) };
        },
        baseline: (storeName, key) => seen.baseline(storeName, key),
        async batch(ops, options = {}) {
          const { expect = [] } = options;
          if (ops.length === 0) return;
          // Vor der Transaktion prüfen: eine abgebrochene Transaktion mit unbehandelter
          // Ablehnung wäre schlimmer als ein früher Fehler.
          for (const { op } of ops) {
            if (op !== 'put' && op !== 'delete' && op !== 'clear') throw new Error(`unbekannte Operation: ${op}`);
          }
          const transaction = database.transaction(STORES, 'readwrite');
          const done = transactionDone(transaction);
          const applyOps = () => {
            for (const { store, op, key, value } of ops) {
              const target = transaction.objectStore(store);
              if (op === 'put') target.put(value, key);
              else if (op === 'clear') target.clear();
              else target.delete(key);
            }
          };
          // Ein Wurf mitten in den Operationen bricht die Transaktion nicht ab: die ersten
          // würden sonst committet, der Rest nie.
          let failure = null;
          const fail = (error) => {
            failure = error;
            try { transaction.abort(); } catch { /* schon beendet */ }
          };
          // Die Kennung zuerst: die Antworten einer Transaktion kommen in der Reihenfolge der Anfragen.
          const checks = expect.map(({ store, key, baseline }) => ({ store, key, baseline, mismatch: () => new StaleWriteError() }));
          if ('epoch' in options) {
            checks.unshift({ store: 'meta', key: WIPE_KEY, baseline: options.epoch, mismatch: () => new WipedError() });
          }
          if (checks.length === 0) {
            try {
              applyOps();
            } catch (error) {
              fail(error);
            }
          } else {
            let waiting = checks.length;
            try {
              for (const { store, key, baseline, mismatch } of checks) {
                const request = transaction.objectStore(store).get(key);
                request.onsuccess = () => {
                  if (failure) return;
                  if (!sameRaw(request.result, baseline)) {
                    fail(mismatch());
                    return;
                  }
                  waiting -= 1;
                  // Im `onsuccess` der letzten Antwort ist die Transaktion noch aktiv.
                  if (waiting === 0) {
                    try {
                      applyOps();
                    } catch (error) {
                      fail(error);
                    }
                  }
                };
              }
            } catch (error) {
              fail(error);
            }
          }
          try {
            await done;
          } catch (error) {
            throw failure ?? error;          // der Abbruch trägt sonst nur den allgemeinen Text
          }
          if (failure) throw failure;        // `abort()` kann auf einer schon beendeten Transaktion scheitern
          seen.rememberOps(ops);
        },
      });
    };
  });
}

/** Bittet den Browser, die Daten nicht bei Platzmangel zu räumen. `false`, wenn er ablehnt
 *  oder die Funktion fehlt — die Oberfläche zeigt das an (nicht übertragene Einträge sind
 *  sonst ungeschützt). */
export async function requestPersistentStorage(storage = globalThis.navigator?.storage) {
  if (!storage || typeof storage.persist !== 'function') return false;
  try {
    return Boolean(await storage.persist());
  } catch {
    return false;                              // ablehnen und Fehler sehen für die UI gleich aus
  }
}
