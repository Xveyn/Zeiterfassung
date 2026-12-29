// pwa/dialog-history.js
// Zurück-Geste und Zurück-Taste schließen den obersten Dialog (Android: System-Zurück, iOS: Wisch vom Rand).
// Jeder offene Dialog hält einen Eintrag im Browser-Verlauf; die Geste nimmt ihn weg, und wir schließen den Dialog.
// Rein, ohne DOM: Verlauf, `popstate`-Anmeldung und Dialoge kommen herein.

/** Wie lange wir auf das `popstate` eines eigenen `history.back()` warten; danach war keins zu erwarten. */
const SELF_BACK_TTL_MS = 1000;

/** `history`: `pushState`/`back`; `addPopListener(fn)`: ruft `fn` bei jedem `popstate`; `now`: Uhr, `setTimer`: Zeitgeber (Tests). */
export function createDialogHistory({ history, addPopListener, now = Date.now, setTimer = (fn, ms) => setTimeout(fn, ms) }) {
  const open = [];          // offene Dialoge, der oberste zuletzt
  // Eigene `history.back()` (Ablaufzeit je Aufruf): ihr `popstate` ist keine Geste. Löst ein `back()` nichts aus
  // (Verlauf schon leer), verfällt der Eintrag, sonst verschluckte die nächste echte Geste.
  let selfBack = [];
  let held = new Set();     // unter der App-Sperre: Dialoge, die die Geste nicht schließen darf
  let waiting = [];         // `settled()`: wer wartet, bis die eigenen `back()` angekommen sind

  const pushEntry = () => history.pushState({ zeitDialog: open.length }, '');
  // Ruhig ist der Verlauf erst, wenn kein eigenes `back()` mehr unterwegs ist und kein geschlossener Dialog mehr auf
  // sein `close` wartet: der Browser feuert es als eigene Aufgabe, erst darin fällt das `back()`.
  const idle = () => selfBack.length === 0 && open.every((dialog) => dialog.open);
  const release = () => {
    if (!idle()) return;
    const done = waiting;
    waiting = [];
    for (const resolve of done) resolve();
  };

  /** Erfüllt sich, sobald kein eigenes `history.back()` mehr aussteht, auch keins, das ein eben geschlossener Dialog erst
   *  noch auslöst; spätestens nach der Ablaufzeit. Wer gleich nach dem Schließen neu lädt, wartet hierauf: einen noch
   *  ausstehenden Verlaufsschritt nimmt Chrome vor und verwirft dafür das Neuladen. */
  const settled = () => {
    selfBack = selfBack.filter((expires) => expires > now());
    if (idle()) return Promise.resolve();
    return new Promise((resolve) => {
      waiting.push(resolve);
      setTimer(resolve, SELF_BACK_TTL_MS);
    });
  };

  addPopListener(() => {
    selfBack = selfBack.filter((expires) => expires > now());
    if (selfBack.length > 0) { selfBack.shift(); release(); return; }
    const top = open.at(-1);
    if (!top) return;       // z. B. ein Vorwärts-Eintrag aus einem früheren Dialog: nichts zu schließen
    // Den Eintrag sofort zurückstellen: bleibt der Dialog offen (Rückfrage bei ungespeicherten Änderungen, `cancel`
    // verhindert), passt der Verlauf weiter; schließt er, nimmt sein `close` den Eintrag wieder weg.
    pushEntry();
    if (held.has(top)) return;
    const cancel = new Event('cancel', { cancelable: true });   // wie Escape: der Dialog darf widersprechen
    top.dispatchEvent(cancel);
    if (!cancel.defaultPrevented) top.close();
  });

  return {
    /** Vor `showModal()` aufrufen. */
    attach(dialog) {
      open.push(dialog);
      pushEntry();
      dialog.addEventListener('close', () => {
        const index = open.indexOf(dialog);
        if (index === -1) return;
        open.splice(index, 1);
        selfBack.push(now() + SELF_BACK_TTL_MS);
        history.back();
      }, { once: true });
    },
    /** Die App sperrt sich: was jetzt offen ist, liegt unsichtbar darunter und bleibt samt Eingaben offen (#693).
     *  Später geöffnete Dialoge (die Rückfrage auf der Sperre) schließt die Geste weiter. `closedBy`: Escape und das
     *  Zurück von Android schließen sonst am Verlauf vorbei, auch einen verdeckten Dialog. */
    hold() {
      held = new Set(open);
      for (const dialog of held) dialog.closedBy = 'none';
    },
    releaseHold() {
      for (const dialog of held) dialog.closedBy = 'closerequest';   // der Standard von `showModal()`
      held = new Set();
    },
    settled,
  };
}
