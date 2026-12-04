// pwa/push-message.js
// Was in einer Push-Benachrichtigung steht, ohne Browser-API: die Seite macht aus einem Plan-Eintrag
// den kleinen Klartext für den verschlüsselten Blob (`messageFor`), der Service Worker macht daraus
// Titel, Text und Klick-Ziel (`describe`, `clickTarget`). Die Texte entstehen erst dort, damit der
// Blob klein bleibt und ein Textwechsel keinen neuen Zeitplan braucht.
import { MAX_CATEGORY_LENGTH, isIsoDate, parseTime } from './minutes.js';

const GENERAL = { title: 'Erinnerung', body: 'Zeiterfassung öffnen.' };
const isText = (value) => typeof value === 'string' && value.length > 0;

/** Plan-Eintrag → Klartext des Blobs. */
export function messageFor(item) {
  if (item.kind === 'send') return { k: 'send', t: Math.floor(item.fireAt.getTime() / 1000) };
  const plain = { k: item.kind, c: item.category.slice(0, MAX_CATEGORY_LENGTH), e: item.end, d: item.date };
  // Nur Check-in und Check-out tragen die Startzeit; die alten Blobs bleiben byte-gleich.
  if (item.kind === 'checkin' || item.kind === 'checkout') plain.s = item.start;
  return plain;
}

function reservationFields(plain) {
  if (!plain || !isText(plain.c) || parseTime(plain.e) === null) return null;
  return { category: plain.c, end: plain.e, date: plain.d };
}

/** Ist das geplante Ende am Tag `date` (Ortszeit, wie `wallTime` im Plan) erreicht? Ein unlesbarer
 *  Tag zählt als vorbei: „war“ ist die neutralere Aussage. */
function endHasPassed(date, end, now) {
  const minutes = parseTime(end);
  if (!isIsoDate(date) || minutes === null) return true;
  const [y, m, d] = date.split('-').map(Number);
  return now.getTime() >= new Date(y, m - 1, d, Math.floor(minutes / 60), minutes % 60).getTime();
}

/** Klartext → `{title, body, tag?}`. Unbrauchbares wird zur allgemeinen Benachrichtigung: der
 *  Service Worker darf einen Push nie unsichtbar lassen (Chrome verlangt eine Anzeige). */
export function describe(plain, now = new Date()) {
  const fields = plain && typeof plain === 'object' ? reservationFields(plain) : null;
  if (plain?.k === 'upcoming' && fields) {
    return { title: `Erinnerung: ${fields.category}`, body: `Deine Reservierung endet um ${fields.end} Uhr.`,
      tag: `upcoming-${fields.date}-${fields.end}-${fields.category}` };
  }
  if (plain?.k === 'missed' && fields) {
    return { title: `Zeit nicht erfasst: ${fields.category}`,
      body: `Die Reservierung bis ${fields.end} Uhr ist vorbei, es fehlt die Ist-Zeit.`,
      tag: `missed-${fields.date}-${fields.end}-${fields.category}` };
  }
  if (plain?.k === 'checkin' && fields && parseTime(plain.s) !== null) {
    return { title: `Check-in: ${fields.category}`, body: `Deine Reservierung beginnt um ${plain.s} Uhr.`,
      tag: `checkin-${fields.date}-${plain.s}-${fields.category}` };
  }
  if (plain?.k === 'checkout' && fields && parseTime(plain.s) !== null) {
    // Der Beginn im Tag: bei zwei Schichten an einem Tag ersetzte die zweite Erinnerung sonst eine noch stehende erste.
    const verb = endHasPassed(fields.date, fields.end, now) ? 'war' : 'ist';
    return { title: `Check-out: ${fields.category}`, body: `Geplantes Ende ${verb} ${fields.end} Uhr.`,
      tag: `checkout-${fields.date}-${plain.s}` };
  }
  if (plain?.k === 'send' && Number.isInteger(plain.t)) {
    return { title: 'Arbeitszeiten senden', body: 'Zeit, die Arbeitszeiten zu senden.', tag: `send-${plain.t}` };
  }
  return { ...GENERAL };
}

/** Adresse, die ein Klick öffnet: bei Reservierungs-Erinnerungen der Tag, bei Check-in der Slot
 *  (ohne Kategorie: Reservierungs-Slots eines Tages überlappen nicht), bei Check-out die laufende
 *  Schicht, sonst die App. */
export function clickTarget(plain, scope) {
  if (plain?.k === 'checkin' && isIsoDate(plain.d) && parseTime(plain.s) !== null && parseTime(plain.e) !== null) {
    return `${scope}?checkin=${plain.d}&s=${plain.s}&e=${plain.e}`;
  }
  if (plain?.k === 'checkout') return `${scope}?checkout=1`;
  if ((plain?.k === 'upcoming' || plain?.k === 'missed') && isIsoDate(plain.d)) return `${scope}?open=${plain.d}`;
  return scope;
}

/** Die Aktion, die eine Klick-Adresse (`location.search`) verlangt; nur gültige Werte zählen. */
export function clickAction(search) {
  const params = new URLSearchParams(search);
  const date = params.get('checkin');
  if (date !== null) {
    const start = params.get('s');
    const end = params.get('e');
    if (isIsoDate(date) && parseTime(start) !== null && parseTime(end) !== null) return { type: 'checkin', date, start, end };
  }
  if (params.get('checkout') === '1') return { type: 'checkout' };
  const open = params.get('open');
  if (open !== null && isIsoDate(open)) return { type: 'day', date: open };
  return null;
}

// --- Testbenachrichtigung (#340) -----------------------------------------------------------------

/** Die feste Nutzlast, die der Relay bei `POST /v1/test` sendet (`relay/src/push.js`; ein Test hält
 *  beide gleich). Der Service Worker erkennt sie vor dem Entschlüsseln. */
export const TEST_PAYLOAD = 'zeiterfassung-test';

export function describeTest() {
  return { title: 'Testbenachrichtigung', body: 'Der Weg Relay → Handy funktioniert.', tag: 'test' };
}

const TEST_TEXTS = {
  ok: 'Testbenachrichtigung gesendet. Sie sollte in wenigen Sekunden erscheinen.',
  no_subscription: 'Der Relay kennt dieses Gerät nicht (mehr). Am Handy die Benachrichtigungen aus- und wieder einschalten.',
  gone: 'Das Abo des Handys ist abgelaufen. Am Handy die Benachrichtigungen neu erlauben.',
  too_soon: 'Bitte einen Moment warten und dann erneut versuchen.',
  rate_limited: 'Zu viele Anfragen an den Relay, später erneut versuchen.',
  unknown_route: 'Der Relay kennt den Test noch nicht (muss neu ausgerollt werden).',
  offline: 'Der Relay ist nicht erreichbar.',
  push_failed: 'Der Push-Dienst hat die Nachricht nicht angenommen.',
  unauthorized: 'Der Relay hat das Gerät nicht erkannt. Benachrichtigungen aus- und wieder einschalten.',
};

const CAUSE_TEXTS = { network: 'nicht erreichbar', build: 'Schlüssel des Relays unbrauchbar' };

/** Der Text zum Ergebnis des Tests (`ok` oder die `kind` eines `RelayError`). Bei `push_failed` nennt
 *  `cause` (Status des Push-Dienstes, `network`, `build`), woran es lag; Gleichlauf mit `tab_rules.test_push_text`. */
export function testResultText(kind, cause) {
  const text = TEST_TEXTS[kind] ?? 'Der Relay antwortet gerade nicht.';
  if (kind !== 'push_failed') return text;
  const detail = Number.isInteger(cause) ? `Antwort ${cause}` : CAUSE_TEXTS[cause];
  return detail === undefined ? text : `${text.slice(0, -1)} (${detail}).`;
}
