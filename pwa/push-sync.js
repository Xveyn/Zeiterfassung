// pwa/push-sync.js
// Ein Durchgang „Zeitplan der Erinnerungen an den Relay“, ohne Browser-API: Plan aus dem lokalen Stand rechnen und,
// wenn er sich geändert hat, verschlüsselt senden. Der Plan hängt nur am Speicher des Handys: eine eben eingetragene
// Zeit nimmt ihre Erinnerung heraus, auch wenn der Desktop sie nie gesehen hat (#507).
import { localIsoDate, utcStamp } from './minutes.js';
import { checkinPlanInput } from './checkin.js';
import { checkinRemindersActive, planReminders, signature } from './reminders-plan.js';
import { messageFor } from './push-message.js';
import { seal } from './push-blob.js';
import { shouldSchedule } from './push-policy.js';
import { syncSchedule } from './relay-client.js';

/** Liefert `'skipped'` (Push aus, Desktop kennt keine Erinnerungen, kein Geheimnis oder `aborted()`), `'unchanged'`
 *  oder `'sent'`; wirft, wenn der Relay nicht annimmt (der Plan gilt dann weiter als nicht gesendet).
 *  `state`: Ergebnis von `permissionState`; `getSubscription()`: das Abo als JSON; `aborted()`: wird vor jedem Aufruf
 *  des Relays und vor dem Merken gefragt (Trennen, Ausschalten: weder ein Relay-Objekt neu anlegen noch die Meta
 *  zurückschreiben). Kennt der Relay das Abo noch nicht (`push_endpoint` weicht ab: erneuert, oder die Anmeldung
 *  scheiterte), wird es zuerst angemeldet und der Plan in jedem Fall gesendet; scheitert das, holt es der nächste
 *  Durchgang nach. */
export async function syncPushPlan({ store, state, client, keys, getSubscription, now = () => new Date(), aborted = () => false }) {
  const meta = store.getMeta();
  if (state !== 'on' || !meta.relay_secret) return 'skipped';
  const checkin = checkinPlanInput(meta);
  // Ohne Erinnerungen am Desktop und ohne Check-in-Erinnerungen ist nichts zu planen; war zuletzt etwas gesendet,
  // geht einmal der leere Plan hinaus, damit am Relay nichts stehen bleibt.
  if (!meta.reminders && !checkinRemindersActive(checkin) && !(meta.push_signature)) return 'skipped';
  const moment = now();
  const today = localIsoDate(moment);
  const since = (dates) => dates.filter((date) => date >= today);
  const items = planReminders({
    reservations: meta.reservations_enabled
      ? Object.fromEntries(since(store.reservationDates()).map((date) => [date, store.getReservation(date)])) : {},
    entries: Object.fromEntries(since(store.days()).map((date) => [date, store.getDay(date)])),
    reminders: meta.reminders, checkin, now: moment,
  });
  const plan = signature(items);
  const sentAt = moment.getTime();
  const subscription = await getSubscription();
  const registered = meta.push_endpoint === subscription.endpoint;
  if (registered && !shouldSchedule({ state, remindersPresent: true, lastSignature: meta.push_signature, signature: plan,
    lastSentAt: meta.push_sent_at, now: sentAt })) return 'unchanged';
  if (!registered) {
    if (aborted()) return 'skipped';
    await client.registerDevice(meta.relay_secret, subscription);
    if (aborted()) return 'skipped';
    await store.setMeta({ push_endpoint: subscription.endpoint });
  }
  const blobs = [];
  for (const item of items) blobs.push({ id: item.id, fire_at: utcStamp(item.fireAt), blob: await seal(keys, messageFor(item)) });
  if (aborted()) return 'skipped';
  await syncSchedule({ client, secret: meta.relay_secret, subscription, items: blobs });
  if (aborted()) return 'skipped';
  await store.setMeta({ push_signature: plan, push_sent_at: sentAt });
  return 'sent';
}

/** Legt ein verlorenes Abo still neu an: Erinnerungen sind eingeschaltet und erlaubt, aber das Abo fehlt
 *  (`state` ist `needs_resubscribe`). Das passiert, wenn „Reparieren“ den Service Worker abmeldet (das Abo hängt an
 *  der Registrierung) oder der Push-Dienst es verwirft. Mit erteilter Berechtigung braucht `subscribe()` keine
 *  Nutzergeste. Beim Relay angemeldet wird das neue Abo im nächsten `syncPushPlan` (sein Endpoint weicht von
 *  `push_endpoint` ab). Liefert `'renewed'` oder `'skipped'` (anderer Zustand, kein Relay-Geheimnis); wirft, wenn
 *  `subscribe()` scheitert. */
export async function renewSubscription({ store, state, subscribe }) {
  if (state !== 'needs_resubscribe' || !store.getMeta().relay_secret) return 'skipped';
  await subscribe();
  return 'renewed';
}
