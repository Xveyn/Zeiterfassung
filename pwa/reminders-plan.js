// pwa/reminders-plan.js
// Der Zeitplan der Erinnerungen, ohne Browser-API: aus Reservierungen, Ist-Zeiten und dem
// `reminders`-Block des Desktops die Zeitpunkte, zu denen der Relay einen Push schicken soll.
// Die Reservierungs-Regeln sind die von `src/reminders.py::due_reminders` (Gleichlauf über
// `test/fixtures/reminder-plan-cases.json`); die Sende-Zeitpunkte rechnet der Desktop (er kennt
// Feiertage), sie kommen fertig als UTC-Liste. Gerechnet wird in der Zeitzone des Handys.
import { addDays, localIsoDate, parseTime } from './minutes.js';
import { categoryChecksIn, shiftStandsFor } from './checkin.js';

export const MAX_ITEMS = 200;        // Grenze des Relays (`LIMITS.maxItems`)
export const HORIZON_DAYS = 14;
const MAX_AHEAD_MS = 89 * 86400000;   // der Relay lehnt `fire_at` über 90 Tage voraus samt Zeitplan ab (`LIMITS.maxAheadDays`)

/** Wanduhrzeit `HH:MM` am ISO-Tag als lokales `Date`. */
function wallTime(iso, minutes) {
  const [year, month, day] = iso.split('-').map(Number);
  return new Date(year, month - 1, day, Math.floor(minutes / 60), minutes % 60);
}

function loggedCategories(entry) {
  const names = new Set();
  if (!entry || entry.deleted) return names;
  for (const slot of entry.slots ?? []) {
    const name = typeof slot?.kategorie === 'string' ? slot.kategorie.trim() : '';
    if (name) names.add(name);
  }
  return names;
}

const NO_CHECKIN = { enabled: false, remindIn: null, remindOut: null, offCategories: [], shift: null };

/** Ob die Check-in-Eingabe etwas zu planen hat: Feature an und eine Erinnerung zum Beginn, oder eine laufende Schicht
 *  mit Erinnerung zum Ende. */
export function checkinRemindersActive(checkin) {
  if (!checkin) return false;
  return (checkin.enabled === true && checkin.remindIn != null) || (!!checkin.shift && checkin.remindOut != null);
}

const slotKey = (date, index) => `r${date.replace(/-/g, '')}-${index}`;

function reservationItems(reservations, entries, reminders, checkin, now, horizonDays) {
  const items = [];
  const today = localIsoDate(now);
  const last = addDays(today, horizonDays);
  const reserve = reminders?.reservation?.enabled === true;
  const minutesBefore = reminders?.reservation?.minutes_before;
  const { shift, remindIn, remindOut } = checkin;
  for (const date of Object.keys(reservations ?? {})) {
    const day = reservations[date];
    if (!day || day.deleted || date < today || date > last) continue;
    const entry = entries?.[date];
    const logged = loggedCategories(entry);
    const actual = entry && !entry.deleted && Array.isArray(entry.slots) ? entry.slots : [];
    const daySlots = day.slots ?? [];
    const running = shiftStandsFor(daySlots, actual, shift, date);
    daySlots.forEach((slot, index) => {
      const category = typeof slot?.kategorie === 'string' ? slot.kategorie.trim() : '';
      const start = parseTime(slot?.start);
      const end = parseTime(slot?.end);
      if (!category || logged.has(category) || start === null || end === null) return;
      const base = slotKey(date, index);
      const isShift = index === running;
      const checksIn = !isShift && categoryChecksIn(checkin, category);
      // Mit „Check-out: Aus“ behält der Slot der Schicht sein `missed`; sonst übernimmt `checkout`.
      if (reserve && (!isShift || remindOut === null)) {
        items.push({ id: `${base}-m`, fireAt: wallTime(date, end), kind: 'missed', date, category, end: slot.end, start: '' });
      }
      // Bei 0 Minuten fielen beide auf `end`; `due_reminders` meldet dort „verpasst“.
      if (reserve && minutesBefore > 0 && !isShift && !checksIn) {
        items.push({ id: `${base}-u`, fireAt: wallTime(date, Math.max(start, end - minutesBefore)), kind: 'upcoming', date, category, end: slot.end, start: '' });
      }
      if (checksIn && remindIn !== null) {
        const fireAt = new Date(wallTime(date, start).getTime() + remindIn * 60000);
        items.push({ id: `${base}-c`, fireAt, kind: 'checkin', date, category, end: slot.end, start: slot.start });
      }
    });
  }
  return items;
}

function checkoutItem(checkin) {
  const { shift, remindOut } = checkin;
  if (!shift || remindOut === null) return [];
  const end = parseTime(shift.slot.end);
  if (end === null) return [];
  // Liegt der Zeitpunkt nicht nach dem Check-in (spät eingecheckt, negativer Abstand), kommt die Erinnerung zum
  // geplanten Ende: der Schicht-Slot hat kein `missed` mehr und soll nie ohne Meldung bleiben. Ein zurückdatierter
  // Beginn (früher als der echte Check-in) kann mit negativem Abstand trotzdem ohne Meldung bleiben (bekannte Grenze).
  const planned = wallTime(shift.date, end);
  const started = parseTime(shift.started);
  let fireAt = new Date(planned.getTime() + remindOut * 60000);
  if (started !== null && fireAt <= wallTime(shift.date, started)) fireAt = planned;
  return [{ id: `o${shift.date.replace(/-/g, '')}`, fireAt, kind: 'checkout', date: shift.date,
    category: shift.slot.kategorie, end: shift.slot.end, start: shift.started }];
}

function sendItems(at, now) {
  const items = [];
  for (const stamp of at ?? []) {
    const fireAt = new Date(stamp);
    if (Number.isNaN(fireAt.getTime()) || fireAt <= now || fireAt - now > MAX_AHEAD_MS) continue;
    items.push({ id: `s${Math.floor(fireAt.getTime() / 1000)}`, fireAt, kind: 'send', date: '', category: '', end: '', start: '' });
  }
  return items;
}

/** Der Plan, aufsteigend nach Zeitpunkt, höchstens `MAX_ITEMS` (die frühesten), nur Zukünftiges. `checkin` ist die
 *  Eingabe von `checkinPlanInput` und darf fehlen; ohne `reminders`-Block entstehen nur `checkin` und `checkout`. */
export function planReminders({ reservations, entries, reminders, checkin, now, horizonDays = HORIZON_DAYS }) {
  const input = { ...NO_CHECKIN, ...checkin, offCategories: checkin?.offCategories ?? [] };
  if (!reminders && !checkinRemindersActive(checkin)) return [];
  const items = [];
  if (reminders?.reservation?.enabled || checkinRemindersActive(checkin)) {
    items.push(...reservationItems(reservations, entries, reminders, input, now, horizonDays));
  }
  items.push(...checkoutItem(input));
  if (reminders?.send?.enabled) items.push(...sendItems(reminders.send.at, now));
  const future = items.filter((item) => item.fireAt > now);
  future.sort((a, b) => a.fireAt - b.fireAt || (a.id < b.id ? -1 : 1));
  return future.slice(0, MAX_ITEMS);
}

/** Stabile Kurzform des Plans: ändert sie sich nicht, muss der Relay nichts Neues erfahren. */
export function signature(items) {
  return items.map((i) => `${i.id}@${i.fireAt.getTime()}:${i.kind}:${i.category}:${i.end}${i.start ? `:${i.start}` : ''}`).join('|');
}
