// pwa/relay-frame.js
// Codec für den Abgleich über die Box des Relays (#358): Nachrichtenrahmen (1 Byte Typ + Nutzbytes)
// und die Nutzlast der Anfrage/Antwort (JSON in UTF-8). Reine Funktionen ohne Netz und DOM.
// Gegenstück am Desktop: `src/mobile_relay_codec.py`; den Gleichlauf hält
// `test/fixtures/relay-frames.json`. Die Box selbst: `relay/src/frames.js`.
export const SUBPROTOCOL = 'zeit.v1';
// Es gilt `MAX_FRAME` ≤ `LIMITS.maxFrame` des Relays ≤ `MAX_RECEIVE_FRAME` (#538): keine eigene Nachricht wird
// abgelehnt, und keine, die der Relay zustellt, ist hier zu groß (ein Desktop bis 1.30.1 sendet bis 1 MiB).
// Warum die Grenzen auseinanderliegen: relay/CLAUDE.md, „maxFrame“.
export const MAX_FRAME = 262_144;            // ganze gesendete Nachricht samt Typ-Byte
export const MAX_PAYLOAD = MAX_FRAME - 1;    // Nutzbytes eines `put`
export const MAX_RECEIVE_FRAME = 1_048_576;
export const MAX_RECEIVE_PAYLOAD = MAX_RECEIVE_FRAME - 1;
export const PUTS_PER_MINUTE = 60;           // `LIMITS.putsPerMinute`
export const TYPE = { put: 1, slot: 2, ok: 3 };

const PATHS = new Set(['/v1/pair', '/v1/sync', '/v1/unpair']);
const TOKEN_RE = /^[\x21-\x7e]{1,512}$/;
const NONCE_RE = /^[A-Za-z0-9_-]{16}$/;      // 12 Byte Nonce, Base64url ohne Auffüllung

const encoder = new TextEncoder();

export class RelayFrameError extends Error {
  constructor(code, message) {
    super(message ?? code);
    this.name = 'RelayFrameError';
    this.code = code;
  }
}

const invalid = (message) => new RelayFrameError('invalid_frame', message);
const tooLarge = () => new RelayFrameError('too_large', 'Nutzlast zu groß');

function isPlainObject(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isValidSeq(value) {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 1;
}

/** Das gültige `seq` eines Umschlags (ganze Zahl 1…2^53−1) oder `null`. */
export function envelopeSeq(envelope) {
  if (!isPlainObject(envelope)) return null;
  return isValidSeq(envelope.seq) ? envelope.seq : null;
}

function isValidNonce(value) {
  return typeof value === 'string' && NONCE_RE.test(value);
}

/** Die gültige Nonce `n` eines Umschlags (genau 16 Zeichen Base64url) oder `null`. */
export function envelopeNonce(envelope) {
  if (!isPlainObject(envelope)) return null;
  return isValidNonce(envelope.n) ? envelope.n : null;
}

/** Typ-Byte + Nutzlast. Größer als `MAX_PAYLOAD` Bytes wirft `too_large`. */
export function encodePut(payload) {
  if (!(payload instanceof Uint8Array)) throw invalid('Nutzlast muss Uint8Array sein');
  if (payload.length > MAX_PAYLOAD) throw tooLarge();
  const out = new Uint8Array(1 + payload.length);
  out[0] = TYPE.put;
  out.set(payload, 1);
  return out;
}

/** Nachricht der Box; `null` für Text, Unbekanntes, Abgeschnittenes und Leeres. Wirft nie. */
export function decodeMessage(data) {
  try {
    let view;
    if (data instanceof ArrayBuffer) view = new Uint8Array(data);
    else if (data instanceof Uint8Array) view = data;
    else return null;
    if (view.length < 5) return null;
    const type = view[0];
    if (type !== TYPE.slot && type !== TYPE.ok) return null;
    const ver = new DataView(view.buffer, view.byteOffset, view.byteLength).getUint32(1, false);
    if (type === TYPE.ok) return { kind: 'ok', ver };
    return { kind: 'slot', ver, data: view.slice(5) };
  } catch {
    // Fremde Eingabe (z. B. abgetrennter Puffer): wie ein unbekannter Rahmen übergehen.
    return null;
  }
}

function parseJson(bytes) {
  if (!(bytes instanceof Uint8Array)) throw invalid('Bytes erwartet');
  if (bytes.length > MAX_RECEIVE_PAYLOAD) throw tooLarge();
  let value;
  try {
    value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  } catch {
    throw invalid('Kein gültiges JSON in UTF-8');
  }
  if (!isPlainObject(value)) throw invalid('JSON-Objekt erwartet');
  return value;
}

function checkRequest(path, token, envelope) {
  if (typeof path !== 'string' || !PATHS.has(path)) throw invalid('Pfad nicht erlaubt');
  if (token === null) {
    if (path !== '/v1/pair') throw invalid('Token fehlt');
  } else if (typeof token !== 'string' || !TOKEN_RE.test(token)) {
    throw invalid('Token ungültig');
  }
  if (!isPlainObject(envelope)) throw invalid('Umschlag muss ein Objekt sein');
}

/** Anfrage-Nutzlast (UTF-8-JSON, Schlüsselreihenfolge fest); gleiche Regeln wie `decodeRequest`. */
export function encodeRequest(request) {
  if (!isPlainObject(request)) throw invalid('Anfrage muss ein Objekt sein');
  const { path, token, envelope } = request;
  checkRequest(path, token, envelope);
  let text;
  try {
    text = JSON.stringify({ v: 1, path, token, envelope });
  } catch {
    throw invalid('Umschlag nicht serialisierbar');
  }
  const bytes = encoder.encode(text);
  if (bytes.length > MAX_PAYLOAD) throw tooLarge();
  return bytes;
}

/**
 * Anfrage lesen (Tests und Rundlauf). Ungültiges `seq` oder `n` im Umschlag ergibt `seq: null` bzw.
 * `n: null`, keinen Fehler.
 */
export function decodeRequest(bytes) {
  const value = parseJson(bytes);
  if (value.v !== 1) throw invalid('v muss 1 sein');
  const { path, token, envelope } = value;
  checkRequest(path, token, envelope);
  return { path, token, envelope, seq: envelopeSeq(envelope), n: envelopeNonce(envelope) };
}

/**
 * Antwort lesen. `status` ganze Zahl 100…599, `seq` `null` oder gültig, `n` `null` oder 16 Zeichen
 * Base64url (die Nonce der beantworteten Anfrage, vom Desktop zurückgegeben).
 */
export function decodeResponse(bytes) {
  const value = parseJson(bytes);
  if (value.v !== 1) throw invalid('v muss 1 sein');
  const { status, seq, n, body } = value;
  if (!Number.isInteger(status) || status < 100 || status > 599) throw invalid('status ungültig');
  if (seq !== null && !isValidSeq(seq)) throw invalid('seq ungültig');
  if (n !== null && !isValidNonce(n)) throw invalid('n ungültig');
  if (!isPlainObject(body)) throw invalid('body muss ein Objekt sein');
  return { status, seq, n, body };
}

/**
 * Gehört die Antwort zur offenen Anfrage? Nur, wenn sie deren Nonce zurückgibt (`frame.n === pendingN`).
 * `pendingN` ist das `n` aus dem Umschlag der offenen Anfrage (`envelopeNonce`), nie `null`. Eine
 * Antwort mit `n: null` ist nie aktuell, auch nicht als Fehlerstatus. `seq` spielt hier keine Rolle:
 * Kopplung und erster Abgleich tragen beide `seq` 1.
 */
export function isCurrentResponse(frame, pendingN) {
  return isValidNonce(pendingN) && isPlainObject(frame) && frame.n === pendingN;
}
