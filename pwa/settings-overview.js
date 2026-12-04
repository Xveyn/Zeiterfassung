// Modell der Einstellungs-Übersicht: Zeilen mit Statustext und Markierung. DOM-frei.
import { connectionSummary, NOTE_DISPLAY_OPTIONS } from './view-model.js';
import { normalizeShiftStep } from './shift-policy.js';
import { checkinStatus } from './checkin.js';

export const SETTINGS_ROWS = [
  { id: 'push', title: 'Benachrichtigungen', symbol: 'bell', group: 'device' },
  { id: 'checkin', title: 'Check-in & Check-out', symbol: 'checkin', group: 'device' },
  { id: 'controls', title: 'Bedienung', symbol: 'sliders', group: 'device' },
  { id: 'security', title: 'Sicherheit & Speicher', symbol: 'lock', group: 'device' },
  { id: 'categories', title: 'Kategorien', symbol: 'tag', group: 'desktop' },
  { id: 'connection', title: 'Verbindung', symbol: 'devices', group: 'desktop' },
  { id: 'about', title: 'Über die App', symbol: 'info', group: 'desktop' },
];

export const SETTINGS_GROUPS = { device: 'Dieses Handy', desktop: 'Mit dem Desktop' };

// Verweise der Seite „Über die App“ aufs Projekt: dieselben Ziele wie „Über Zeiterfassung“ am Desktop
// (`tab_rules.PROJECT_URL`, `ISSUES_URL`, `CONTRIBUTING_URL`); ein Test hält beide zusammen.
export const PROJECT_URL = 'https://github.com/Xveyn/Zeiterfassung';
export const ISSUES_URL = 'https://github.com/Xveyn/Zeiterfassung/issues';
export const CONTRIBUTING_URL = 'https://github.com/Xveyn/Zeiterfassung/blob/master/CONTRIBUTING.md';

export const PAGE_TITLES = { ...Object.fromEntries(SETTINGS_ROWS.map((r) => [r.id, r.title])), debug: 'Debug-Protokoll' };

/** Statuskarte für Übersicht und Seite „Verbindung“; offline geht vor einem fehlgeschlagenen Abgleich. */
export function settingsCard(card) {
  const { failed, ...rest } = card ?? {};
  const summary = connectionSummary(rest);
  if (rest.online && failed) return { ...summary, pill: 'Abgleich fehlgeschlagen', kind: 'warn' };
  return summary;
}

const ok = (status) => ({ status, attention: null });
const warn = (status) => ({ status, attention: 'warn' });

function pushRow({ state, lastError, desktopReady } = {}) {
  if (state === 'needs_resubscribe') return warn('Abo abgelaufen');
  if (state === 'on') {
    if (lastError) return warn('An · Fehler beim Relay');
    return desktopReady ? ok('An') : warn('An · Desktop sendet noch keine');
  }
  if (state === 'denied') return ok('Im Browser gesperrt');
  if (state === 'unsupported') return ok('Nicht unterstützt');
  return ok('Aus');
}

function controlsRow({ notes, shiftStep } = {}) {
  const step = normalizeShiftStep(shiftStep);
  const swipe = step === 0 ? 'Wischen aus' : `Wischen ${step} min`;
  const note = NOTE_DISPLAY_OPTIONS.find((o) => o.value === notes);
  return ok(note ? `Notizen: ${note.label} · ${swipe}` : swipe);
}

function securityRow({ lockAvailable, lockOn, persistent } = {}) {
  const lock = lockOn ? 'Sperre an' : lockAvailable === false ? 'Sperre nicht verfügbar' : 'Sperre aus';
  if (persistent === true) return ok(`${lock} · Speicher dauerhaft`);
  if (persistent === false) return warn(`${lock} · Speicher nicht dauerhaft`);
  return ok(lock);
}

function categoriesRow({ count, writable, error } = {}) {
  if (error) return warn('Vom Desktop abgelehnt');
  const n = Number.isInteger(count) && count > 0 ? count : 0;
  const text = n === 0 ? 'Keine Kategorien' : n === 1 ? '1 Kategorie' : `${n} Kategorien`;
  return ok(writable === false ? `${text} · nur am Desktop änderbar` : text);
}

function connectionRow({ desktopName, transport, outdated } = {}) {
  if (outdated) return warn('Desktop-App veraltet');
  const way = transport === 'relay' ? 'über Relay' : 'im WLAN';
  return ok(`${desktopName || 'Desktop'} · ${way}`);
}

const UPDATE_WORDS = {
  idle: 'nicht geprüft', checking: 'wird geprüft', current: 'aktuell', offline: 'offline nicht prüfbar',
  error: 'Suche fehlgeschlagen', unsupported: 'keine Updates im Hintergrund',
};

function aboutRow({ build, updateState, updateReady } = {}) {
  if (updateState === 'available' || updateReady) return { status: 'Neue Version bereit', attention: 'info' };
  const word = Object.hasOwn(UPDATE_WORDS, updateState) ? UPDATE_WORDS[updateState] : UPDATE_WORDS.idle;
  return ok(typeof build === 'string' && build ? `${build} · ${word}` : word);
}

const BUILDERS = {
  push: pushRow, checkin: (input) => checkinStatus({ meta: input.meta ?? {}, pushState: input.pushState }), controls: controlsRow, security: securityRow, categories: categoriesRow,
  connection: connectionRow, about: aboutRow,
};

/** Die Übersicht: Statuskarte plus die Zeilen in zwei Gruppen. Jedes Teilobjekt von `input` ist optional. */
export function settingsOverview(input = {}) {
  const groups = Object.entries(SETTINGS_GROUPS).map(([key, label]) => ({
    label,
    // Ohne Reservierungen (`checkin: null`) entfällt die Zeile ganz.
    rows: SETTINGS_ROWS.filter((r) => r.group === key && !(r.id === 'checkin' && (input?.checkin ?? null) === null)).map((r) => {
      const { status, attention } = BUILDERS[r.id](input?.[r.id] ?? {});
      return { id: r.id, title: r.title, symbol: r.symbol, status, attention };
    }),
  }));
  return { card: settingsCard(input?.card), groups };
}
