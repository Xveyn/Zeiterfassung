// pwa/wipe-signal.js
// @ts-check
// Sagt den anderen offenen Tabs, dass alle lokalen Daten gelöscht sind (#590): sie laden dann neu, statt den
// gelöschten Stand weiter zu zeigen. Nur die schnelle Hälfte: dass kein Tab in die geleerte Datenbank zurückschreibt,
// stellt die Löschkennung sicher (`WIPE_KEY`), auch ohne `BroadcastChannel` und für Tabs, die das Signal verpassen.
import { logFailure } from './diagnose.js';

const CHANNEL = 'zeiterfassung-wipe';
const WIPED = 'wiped';

/** `announce()` erreicht alle anderen Tabs, nie den eigenen, und wirft nie. `onWiped` läuft, wenn ein anderer Tab
 *  gelöscht hat.
 *  @param {{ onWiped: () => void, Channel?: any }} options */
export function createWipeSignal({ onWiped, Channel = globalThis.BroadcastChannel ?? null }) {
  /** @type {any} */
  let channel = null;
  try {
    channel = Channel ? new Channel(CHANNEL) : null;
    if (channel) {
      channel.onmessage = (/** @type {{ data: any }} */ event) => { if (event.data?.type === WIPED) onWiped(); };
    }
  } catch (error) {
    logFailure('Signal zwischen den Tabs öffnen', error);
  }
  return {
    announce() {
      try {
        channel?.postMessage({ type: WIPED });
      } catch (error) {
        logFailure('Löschen an andere Tabs melden', error);
      }
    },
  };
}
