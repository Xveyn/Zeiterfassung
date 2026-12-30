// pwa/memory-adapter.js
// Speicher-Adapter für Tests (und als Referenz der Adapter-Schnittstelle, die auch
// `db.js` erfüllt): `getAll`, `read`, `baseline` und `batch(ops, {expect, epoch})`; `batch` wendet
// alle Operationen gemeinsam an (bei IndexedDB eine Transaktion) und prüft vorher die
// Bedingungen. Zwei Adapter über demselben `createMemoryBackend()` sind zwei Tabs.
import { StaleWriteError, WIPE_KEY, WipedError, sameRaw, createSeenRecords } from './write-guard.js';

export function createMemoryBackend() {
  return { entries: new Map(), meta: new Map(), reservations: new Map() };
}

export function createMemoryAdapter(backend = createMemoryBackend()) {
  const seen = createSeenRecords();
  return {
    async getAll(name) {
      const rows = [...backend[name]].map(([key, value]) => ({ key, value: structuredClone(value) }));
      seen.rememberStore(name, rows);
      return rows;
    },
    async read(name, key) {
      const value = structuredClone(backend[name].get(key));
      return { value, baseline: structuredClone(value) };
    },
    baseline: (name, key) => seen.baseline(name, key),
    async batch(ops, options = {}) {
      const { expect = [] } = options;
      if ('epoch' in options && !sameRaw(backend.meta.get(WIPE_KEY), options.epoch)) throw new WipedError();
      for (const { store, key, baseline } of expect) {
        if (!sameRaw(backend[store].get(key), baseline)) throw new StaleWriteError();
      }
      for (const { store, op, key, value } of ops) {
        if (op === 'put') backend[store].set(key, structuredClone(value));
        else if (op === 'delete') backend[store].delete(key);
        else if (op === 'clear') backend[store].clear();
        else throw new Error(`unbekannte Operation: ${op}`);
      }
      seen.rememberOps(ops);
    },
  };
}
