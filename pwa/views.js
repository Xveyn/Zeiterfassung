// pwa/views.js
// Dünne DOM-Schicht: macht aus den Modellen von `view-model.js` Elemente. Keine Logik, die
// sich ohne Browser testen ließe — die steckt in `view-model.js`. Jede Funktion bekommt ihre
// Handler als Parameter; nichts hier kennt den Store oder das Netz.
import { DEFAULT_RETENTION_DAYS, RETENTION_CHOICES, formatEntry } from './debug-log.js';
import { focusByKey, focusState, h } from './dom.js';
import { logFailure } from './diagnose.js';
import { MAX_CATEGORY_LENGTH, TIME_STEP_MINUTES, formatMinutes, snapPause, snapTime } from './minutes.js';
import { mayStartShift, shiftLabel, shiftTime, shiftWindow, stepsForDistance } from './shift-policy.js';
import { updateStatusText } from './update-policy.js';
import { groupKey } from './notes.js';
import { createDialogHistory } from './dialog-history.js';
import { PRIVACY_URL } from './relay-client.js';
import { RESERVATION_CALENDAR_NOTE } from './messages.js';
import { MAX_NAME_LENGTH, blockSignature, moveRow, rowsToBlock, timesSummary, validateCategoryRows } from './categories.js';
import { CONTRIBUTING_URL, ISSUES_URL, PAGE_TITLES, PROJECT_URL, settingsCard } from './settings-overview.js';
import { symbol } from './symbols.js';
import {
  QUICK_END_MINUTES, QUICK_PAUSES, addToTime, categoryDisplay, categoryOptions, categoryRemovalText,
  categoryRenameHint, dayNetMinutes, editorTitle, hintKey, nextRow, noteListModel, otherTabWarning, pickCategory, pairFields, rowNetMinutes, rowProblems,
  retentionLabel, saveEditorTabs, storageNotice, windowRow,
} from './view-model.js';

const button = (label, onclick, className = '', extra = {}) =>
  h('button', { type: 'button', class: className, onclick, ...extra }, label);

// --- Hinweise und Statuszeile -----------------------------------------------------------------------

const ACTION_LABELS = { pair: 'Neu koppeln', rescan: 'QR neu scannen', retry: 'Erneut versuchen', reload: 'Neu laden', conflicts: 'Anzeigen', persist: 'Dauerhaft sichern', checkout: 'Check-out' };

/** Persistenter Container der Hinweise. Er bleibt über alle Renders im Dokument, damit Screenreader
 *  Änderungen ansagen; `patchHints` tauscht nur, was sich geändert hat. */
export function hintsHost() {
  return h('div', { class: 'hints', 'aria-live': 'polite', 'aria-relevant': 'additions text' });
}

function hintElement(hint, handlers) {
  return h('div', { class: `hint ${hint.kind}${hint.dismissible ? ' dismissible' : ''}`, role: hint.kind === 'error' ? 'alert' : 'status', 'data-key': hintKey(hint) },
    h('div', {}, hint.text),
    hint.action && h('div', { class: 'actions' },
      button(ACTION_LABELS[hint.action], () => handlers[hint.action](), 'link', { 'data-focus': `hint-${hint.action}` })),
    hint.dismissible && button('✕', () => handlers.dismiss(hint.id), 'dismiss', { 'aria-label': 'Hinweis schließen', 'data-focus': `hint-dismiss-${hint.id}` }));
}

/** Gleicht die Hinweise im Container mit der Liste ab: unveränderte bleiben stehen (nicht erneut
 *  angesagt, Fokus bleibt), nur Entfernte gehen, nur Neue kommen dazu. */
export function patchHints(host, hints, handlers) {
  const keys = hints.map(hintKey);
  for (const child of [...host.children]) {
    if (!keys.includes(child.getAttribute('data-key'))) child.remove();
  }
  hints.forEach((hint, index) => {
    const current = host.children[index];
    if (current && current.getAttribute('data-key') === keys[index]) return;
    host.insertBefore(hintElement(hint, handlers), current ?? null);
  });
}

/** Statuszeile: einmal gebaut, danach nur `update(status)` — die Live-Region bleibt dieselbe, und nur
 *  geänderter Text wird ersetzt. */
export function statusBar(handlers) {
  const connection = h('div', {});
  const pending = h('div', {});
  const last = h('div', { class: 'muted' });
  const sync = button('Jetzt abgleichen', handlers.sync, 'primary', { 'data-focus': 'sync' });
  const element = h('footer', { class: 'statusbar' },
    h('div', { class: 'text', 'aria-live': 'polite' }, connection, pending, last),
    button('Einstellungen', handlers.settings, '', { 'data-focus': 'settings' }),
    sync);
  const setText = (node, text) => { if (node.textContent !== text) node.textContent = text; };
  const update = (status) => {
    setText(connection, status.connection);
    connection.className = status.online ? 'online' : 'offline';
    setText(pending, status.pendingText || '');
    pending.hidden = !status.pendingText;
    setText(last, status.lastText);
    sync.disabled = !status.canSync;
  };
  return { element, update };
}

// --- Koppeln ----------------------------------------------------------------------------------------

/** Link, der in einem neuen Tab öffnet, damit die Web-App (und ein halb ausgefülltes Koppel-Formular) stehen bleibt. */
const externalLink = (href, label) => h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, label);

/** Link auf die Datenschutzhinweise. */
const privacyLink = (label = 'Datenschutzhinweise') => externalLink(PRIVACY_URL, label);

/** Der Einrichtungs-Screen (#496): Logo, Titel, nummerierte Schritte, der eine rote Knopf und, grau und
 *  eingeklappt, die Nebenwege. Ein Nebenweg mit `action` ist ein Knopf, einer ohne nur ein Hinweis. */
function setupView(model, { canCancel }, handlers) {
  const alternative = (alt) => {
    const label = h('span', {}, alt.title, h('small', {}, alt.text));
    return alt.action
      ? h('button', { type: 'button', class: 'alt', onclick: () => handlers[alt.action](), 'data-focus': `setup-${alt.id}` },
        label, h('span', { class: 'chev', 'aria-hidden': 'true' }, '›'))
      : h('div', { class: 'alt info' }, label);
  };
  return h('main', { class: 'setup' },
    h('div', { class: 'setup-hero' },
      h('img', { src: 'icons/icon-192.png', alt: '', width: 84, height: 84 }),
      h('h1', {}, model.title),
      h('p', { class: 'muted' }, model.lead)),
    h('h2', { class: 'setup-heading' }, `Einrichtung · ${model.steps.length} Schritte`),
    h('ol', { class: 'setup-steps' }, model.steps.map((step, index) =>
      h('li', { class: `setup-step ${step.state}` },
        h('span', { class: 'num', 'aria-hidden': 'true' }, String(index + 1)),
        h('div', {}, h('b', {}, step.title), h('span', {}, step.text))))),
    model.scan && button('QR-Code scannen', handlers.scan, 'primary', { 'data-focus': 'setup-scan' }),
    model.note && h('p', { class: `hint ${model.note.kind}`, role: 'status' }, model.note.text),
    model.alternatives.length > 0 && h('details', { class: 'setup-more' },
      h('summary', { 'data-focus': 'setup-more' }, 'Andere Möglichkeiten'),
      model.alternatives.map(alternative)),
    canCancel && h('div', { class: 'buttons' }, button('Abbrechen', handlers.cancel, '', { 'data-focus': 'setup-cancel' })),
    h('p', { class: 'setup-foot' }, 'Was der Relay verarbeitet: ', privacyLink()));
}

/** Die Koppel-Seite. Mit `setup` (Modell aus `setupModel`) erscheint der Einrichtungs-Screen, sonst das Formular
 *  (Link gelesen, Adresse und Code von Hand, Fehler); „Zurück“ (`canBack`) führt von dort zum Einrichtungs-Screen. */
export function pairView({ address, code, deviceName, busy, canScan, canCancel, canBack = false, error, relay = false, installHint = '', setup = null }, handlers) {
  if (setup) return setupView(setup, { canCancel }, handlers);
  const fields = pairFields({ relay });
  const addressInput = h('input', { id: 'pair-address', name: 'address', value: address, inputmode: 'decimal',
    autocomplete: 'off', placeholder: '192.168.178.20:17654', required: true, 'data-focus': 'pair-address' });
  const codeInput = h('input', { id: 'pair-code', name: 'code', value: code, autocapitalize: 'characters',
    autocomplete: 'off', spellcheck: 'false', maxlength: 48, required: true,
    placeholder: 'K7M2-9QXA-K7M2-9QXA-K7M2-9QXA-K7M2', 'data-focus': 'pair-code' });
  const nameInput = h('input', { id: 'pair-name', name: 'name', value: deviceName, maxlength: 60, autocomplete: 'off', 'data-focus': 'pair-name' });
  // Eingaben sofort merken: ein Hintergrund-Render (online, Sichtbarwerden, Abgleich-Ende) baut das
  // Formular neu und würde sonst alles Getippte verwerfen.
  for (const [input, field] of [[addressInput, 'address'], [codeInput, 'code'], [nameInput, 'deviceName']]) {
    input.addEventListener('input', () => handlers.change(field, input.value));
  }
  const intro = relay
    ? 'Der QR-Code vom Desktop (Einstellungen → Mobil → „Über Relay koppeln“) wurde gelesen. Es fehlt nur noch der Name dieses Handys. Der Abgleich läuft dann verschlüsselt über das Internet.'
    : 'Am Desktop: Einstellungen → Mobil → „Gerät koppeln …“ (im selben WLAN) oder „Über Relay koppeln“ (über das Internet, z. B. für iPhone und iPad). Dann den QR-Code scannen oder, im WLAN, Adresse und Kopplungscode eintippen.';
  return h('main', {},
    h('h1', {}, relay ? 'Über den Relay koppeln' : 'Mit dem Desktop koppeln'),
    installHint && h('p', { class: 'hint warn', role: 'status' }, installHint),
    h('p', { class: 'muted' }, intro),
    h('p', { class: 'muted' }, 'Der Abgleich über den Relay und Benachrichtigungen laufen über einen öffentlichen Dienst. Was er verarbeitet: ', privacyLink(), '.'),
    canScan && button(relay ? 'Anderen QR-Code scannen' : 'QR-Code scannen', handlers.scan, relay ? '' : 'primary'),
    h('form', { onsubmit: (event) => { event.preventDefault(); handlers.submit({ address: addressInput.value, code: codeInput.value, deviceName: nameInput.value }); } },
      fields.address && h('label', { for: 'pair-address' }, 'Adresse des Desktops'), fields.address && addressInput,
      fields.code && h('label', { for: 'pair-code' }, 'Kopplungscode'), fields.code && codeInput,
      fields.code && h('p', { class: 'muted' }, 'Den Code zeigt der Desktop unter dem QR-Code. Er verschlüsselt die Verbindung.'),
      h('label', { for: 'pair-name' }, 'Name dieses Handys'), nameInput,
      h('div', { class: 'error-text', role: 'alert', id: 'pair-error' }, error || ''),
      h('div', { class: 'buttons' },
        canCancel && button('Abbrechen', handlers.cancel),
        canBack && button('Zurück', handlers.back, '', { disabled: busy, 'data-focus': 'pair-back' }),
        h('button', { type: 'submit', class: 'primary', disabled: busy, 'data-focus': 'pair-submit' }, busy ? 'Koppele …' : 'Koppeln'))));
}

// --- Woche ---------------------------------------------------------------------------------------------

/** Eine Zeile der Slot-Liste; die Notiz steht als zweite Zeile darunter. */
function slotItem({ text, note }) {
  return h('li', {}, text, note && h('span', { class: 'slot-note' }, note));
}

function dayRow(day, handlers) {
  const classes = ['day', day.state, day.isWeekend && 'weekend', day.isToday && 'today', day.beyondWindow && 'future', day.sick && 'sick'];
  return h('li', {}, h('button', { type: 'button', class: classes.filter(Boolean).join(' '),
    'aria-label': `${day.weekday} ${day.label}${day.isToday ? ', heute' : ''}${day.sick ? `, ${day.sick.label}` : ''}`
      + `${day.minutesLabel ? `, ${day.minutesLabel} Stunden` : ''}${day.running ? `, ${day.running.text}` : ''}`,
    'data-focus': `day-${day.date}`, onclick: () => handlers.openDay(day.date) },
    h('span', {}, h('div', { class: 'wd' }, day.weekday), h('div', { class: 'date' }, day.label.slice(0, 6)),
      day.isToday && h('div', { class: 'tag' }, 'heute')),
    h('div', { class: 'content' },
      day.addHint && h('div', { class: 'add muted' }, day.addHint),
      day.sick && h('div', { class: 'sick-line' }, h('span', { class: 'sick-label' }, day.sick.label)),
      day.running && h('div', { class: 'running-line' }, day.running.text),
      h('ul', { class: 'slots' }, day.slots.map(slotItem)),
      day.reservation?.slots.length > 0 && h('ul', { class: 'slots reserved' },
        day.reservation.slots.map((text) => h('li', {}, `geplant ${text}`)))),
    h('span', { class: 'sum' }, day.minutesLabel, day.addHint && h('span', { class: 'plus', 'aria-hidden': 'true' }, '+')),
    h('span', { class: 'marks' },
      day.dirty && h('span', { class: 'mark-dirty', title: 'nicht übertragen' }, '● '),
      day.reservation?.dirty && h('span', { class: 'mark-dirty', title: 'Reservierung nicht übertragen' }, '○ '),
      day.sick?.dirty && h('span', { class: 'mark-dirty', title: 'Krankheit nicht übertragen' }, '● '),
      day.conflict && h('span', { class: 'mark-conflict', title: 'Konflikt' }, '⚠')),
    day.error && h('span', { class: 'err' }, day.error),
    day.reservation?.error && h('span', { class: 'err' }, day.reservation.error),
    day.sick?.error && h('span', { class: 'err' }, day.sick.error)));
}

export function weekView(model, handlers) {
  return h('div', { class: 'week' },
    h('div', { class: 'weekbar' },
      button('‹', handlers.previous, '', { 'aria-label': 'Vorherige Woche', 'data-focus': 'previous' }),
      h('div', { class: 'title' }, h('strong', {}, model.title), h('span', { class: 'muted' }, model.range)),
      button('›', handlers.next, '', { 'aria-label': 'Nächste Woche', 'data-focus': 'next' })),
    !model.isCurrent && button('Zur aktuellen Woche', handlers.today, 'link', { 'data-focus': 'today' }),
    h('ul', { class: 'days' }, model.days.map((day) => dayRow(day, handlers))),
    model.older && h('div', { class: 'hint older' },
      h('span', {}, model.older.text),
      model.older.action === 'older' && button(model.older.buttonText, () => handlers.older(model.older.wish), 'link', { 'data-focus': 'older' })),
    h('div', { class: 'total' }, h('span', {}, 'Woche gesamt'), h('span', {}, model.totalLabel)),
    model.sickMinutes > 0 && h('div', { class: 'total sick' },
      h('span', {}, 'Krankheit'), h('span', {}, model.sickLabel)),
    model.pendingMinutes > 0 && h('div', { class: 'total pending' },
      h('span', {}, 'Noch ausstehend'), h('span', {}, model.pendingLabel)));
}

// --- Dialoge -----------------------------------------------------------------------------------------------

// Zurück-Geste/-Taste schließt den obersten Dialog (`dialog-history.js`). Erst beim ersten Dialog gebaut: das Modul
// soll sich auch ohne `window` laden lassen.
let dialogHistory = null;

function openDialog(dialog) {
  dialogHistory ??= createDialogHistory({ history: window.history, addPopListener: (listener) => window.addEventListener('popstate', listener) });
  dialogHistory.attach(dialog);
  document.body.append(dialog);
  dialog.addEventListener('close', () => dialog.remove());
  dialog.showModal();
  return dialog;
}

/** Erfüllt sich, wenn die Verlaufsschritte geschlossener Dialoge angekommen sind (`dialog-history.js`, `settled`). */
export function historySettled() {
  return dialogHistory === null ? Promise.resolve() : dialogHistory.settled();
}

/** Solange die App gesperrt ist, schließt die Zurück-Geste keinen Dialog darunter (`dialog-history.js`, `hold`). */
export function holdDialogs() {
  dialogHistory?.hold();
}

export function releaseDialogs() {
  dialogHistory?.releaseHold();
}

/** Fußzeile eines Dialogs mit „Löschen“: das Löschen links, „Abbrechen“ und der Hauptknopf rechts als **eine** Gruppe.
 *  Passt alles nicht in eine Zeile (schmales Handy, langer Text wie „Reservierung löschen“), bricht die Gruppe als Ganzes um;
 *  sonst stünde „Speichern“ allein unter „Abbrechen“. `destructive` darf fehlen oder verborgen sein. */
function footerButtons(destructive, cancel, primary) {
  return h('div', { class: 'buttons' }, destructive, h('div', { class: 'button-group' }, cancel, primary));
}

const SHIFT_HINT = '↔ Ziehen verschiebt beide Zeiten';
const SHIFT_HINT_SINGLE = '↔ Ziehen verschiebt diese Zeit';   // Check-in und Check-out: nur das berührte Feld
const SHIFT_LABEL_MS = 900;          // so lange bleibt „+20 min“ nach dem Loslassen stehen
const SHIFT_CLICK_GUARD_MS = 400;    // ein Klick direkt nach dem Zug öffnete sonst die Zeitauswahl

/** Bindet den waagerechten Zug (#500) an `line`, geteilt vom Tages-Editor und den Feldern einer einzelnen Zeit.
 *  `begin()` liefert beim Aufsetzen den Ausgangszustand oder `null` (dann kein Zug); `apply(origin, steps)` setzt den
 *  Zustand auf den Ausgang plus `steps` Schritte und liefert die tatsächlich gegangenen Schritte oder `null`. `apply`
 *  läuft bei jeder Bewegung und schreibt nur, wenn ein neuer Schritt den Zustand ändert. Die Bindung hält Zug,
 *  Klick-Sperre und Hinweis (`idleText` in Ruhe, beim Ziehen die Verschiebung). Die Felder werden dabei nicht neu
 *  gebaut: das berührte muss das Ziel der Geste bleiben. */
function bindShiftGesture({ line, hint, idleText, stepMinutes, begin, apply }) {
  let drag = null;
  let guardUntil = -Infinity;
  let resetTimer = null;
  const finish = (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    window.removeEventListener('pointerup', finish);
    window.removeEventListener('pointercancel', finish);
    if (drag.moved) guardUntil = event.timeStamp + SHIFT_CLICK_GUARD_MS;
    drag = null;
    resetTimer = setTimeout(() => { hint.textContent = idleText; hint.classList.remove('live'); }, SHIFT_LABEL_MS);
  };
  line.addEventListener('pointerdown', (event) => {
    if (drag || !mayStartShift({ pointerType: event.pointerType, width: window.innerWidth, startX: event.clientX })) return;
    const origin = begin();
    if (origin === null) return;
    drag = { id: event.pointerId, x: event.clientX, origin, steps: 0, moved: false };
    // Am Fenster: verlässt der Finger den Bildschirm, kommt das Ende nicht mehr am Feld an.
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', finish);
  });
  line.addEventListener('pointermove', (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    const steps = apply(drag.origin, stepsForDistance(event.clientX - drag.x));
    if (steps === null || steps === drag.steps) return;
    drag.steps = steps;
    drag.moved = true;
    clearTimeout(resetTimer);
    hint.textContent = shiftLabel(steps * stepMinutes);
    hint.classList.add('live');
  });
  line.addEventListener('click', (event) => {
    if (event.timeStamp < guardUntil) { event.stopPropagation(); event.preventDefault(); }
  }, true);
}

/** Eine Liste von Slot-Zeilen (Arbeitszeit mit Pause, Reservierung ohne). Der Abschnitt hält seinen
 *  Zustand selbst: Eingaben gehen bei Hintergrund-Renders und beim Wechsel des Reiters nicht verloren.
 *  `onChange` meldet jede Eingabe (der Dialog prüft dann neu). */
function slotSection({ rows, categories, defaults, weekday, withPause, pauseEnabled = false, shiftStep = 0, notes = null, onChange }) {
  const list = h('div', {});
  const state = rows.map((row) => ({ ...row, base: row.base && { ...row.base } }));
  const prefix = withPause ? 'slot' : 'res';       // die Ids beider Abschnitte dürfen nicht kollidieren
  const labels = [];                                // Kategorie-Label je Zeile; das `*` folgt jeder Zeiteingabe
  const showPause = withPause || pauseEnabled;
  const refs = [];                                  // je Zeile: Felder, Fehlertext, Netto, Schnellwahl
  const touched = new Set();                        // Zeilen, deren Zeitfeld schon verlassen wurde
  const openLists = new Set();                      // Schließer offener Notizlisten: ein Neubau räumt ihre Listener ab
  let revealed = false;                             // nach einem Speicherversuch zeigen alle Zeilen ihre Fehler
  const total = h('span', {}, '');
  const totalRow = h('div', { class: 'daysum' }, h('span', {}, 'Tag gesamt'), total);
  // Fehler am Feld, Netto und Schnellwahl folgen jeder Eingabe, ohne die Zeilen neu zu bauen (der Fokus bliebe sonst nicht).
  const update = () => {
    state.forEach((row, index) => {
      const ref = refs[index];
      if (!ref) return;
      // Ein Fehler der Notiz steht sofort (Länge, Zeilenumbruch); fehlende Zeiten erst nach dem Verlassen eines Zeitfelds.
      const all = rowProblems(row, { notes: Boolean(notes) });
      const problems = revealed || touched.has(row) ? all : { notiz: all.notiz };
      ref.start.setAttribute('aria-invalid', String(Boolean(problems.start)));
      ref.end.setAttribute('aria-invalid', String(Boolean(problems.end)));
      ref.error.textContent = problems.start ?? problems.end ?? '';
      ref.fieldset.classList.toggle('bad', Boolean(problems.start || problems.end));
      if (ref.note) {
        ref.note.input.setAttribute('aria-invalid', String(Boolean(problems.notiz)));
        ref.note.combo.classList.toggle('bad', Boolean(problems.notiz));
        ref.note.error.textContent = problems.notiz ?? '';
      }
      const net = rowNetMinutes(showPause ? row : { ...row, pause: '0' });
      ref.net.hidden = net === null;
      ref.netValue.textContent = net === null ? '' : `${formatMinutes(net)} h`;
      ref.endChips.forEach(({ chip, minutes }) => { chip.disabled = addToTime(row.start, minutes) === ''; });
      ref.pauseChips.forEach(({ chip, minutes }) => chip.setAttribute('aria-pressed', String(row.pause === String(minutes))));
    });
    totalRow.hidden = state.length < 2;
    total.textContent = formatMinutes(dayNetMinutes(state, { withPause: showPause }));
  };
  const showCategory = (index) => categoryDisplay(state[index], defaults, weekday, withPause);
  const field = (index, key, label, attrs) => {
    const id = `${prefix}-${index}-${key}`;
    const apply = () => {
      state[index][key] = input.value;
      if (labels[index]) labels[index].textContent = showCategory(index);
      update();
      onChange();
    };
    // Zeiten und Pause rasten auf 5 Minuten wie die Auswahl am Desktop: beim Tippen (`input`) bleibt der
    // Wert, wie er ist; erst beim Übernehmen (`change`) wird gerundet.
    const snapper = key === 'pause' ? snapPause : attrs.type === 'time' ? snapTime : null;
    const snap = () => {
      const snapped = snapper(input.value);
      if (snapped !== input.value) { input.value = snapped; apply(); }
    };
    const input = h('input', { id, value: state[index][key], ...attrs, oninput: apply,
      ...(snapper ? { onchange: snap } : {}),
      onblur: () => { touched.add(state[index]); update(); } });
    if (refs[index]) refs[index][key] = input;
    return h('div', {}, h('label', { for: id }, label), input);
  };
  // Ein waagerechter Zug auf den Zeitfeldern verschiebt Start und Ende gemeinsam (#500); die Regeln stehen in
  // `shift-policy.js`, den Zug hält `bindShiftGesture`. Er schreibt in den Zeilenzustand und meldet sich wie eine Eingabe.
  const watchShift = (row, index, line, hint) => bindShiftGesture({
    line, hint, idleText: SHIFT_HINT, stepMinutes: shiftStep,
    begin: () => (shiftWindow(row.start, row.end, 0, shiftStep) ? { start: row.start, end: row.end } : null),
    apply: (origin, steps) => {
      const next = shiftWindow(origin.start, origin.end, steps, shiftStep);
      if (!next) return null;
      if (next.start === row.start && next.end === row.end) return next.steps;   // kein neuer Schritt: keine Eingabe
      row.start = next.start;
      row.end = next.end;
      refs[index].start.value = next.start;
      refs[index].end.value = next.end;
      if (labels[index]) labels[index].textContent = showCategory(index);
      update();
      onChange();
      return next.steps;
    },
  });
  // Modal statt <datalist>: auf dem Handy zeigt ein Datalist erst nach Eingabe etwas und filtert nach
  // dem Feldinhalt, und Chips blähen den Editor bei mehreren Slots auf.
  const categoryField = (index) => {
    const id = `${prefix}-${index}-kategorie`;
    const text = h('span', { class: 'text' }, showCategory(index));
    labels[index] = text;
    const picker = button([text, h('span', { 'aria-hidden': 'true' }, '▾')], () => {
      categoryPickerDialog({ categories, current: state[index].kategorie }, (name) => {
        pickCategory(state[index], name, defaults, weekday);
        build();                                   // Zeiten können sich geändert haben (Vorbelegung, #288)
        onChange();
        document.getElementById(id)?.focus();
      });
    }, 'picker', { id });
    return h('div', {}, h('label', { for: id }, 'Kategorie'), picker);
  };
  // Notiz (#519): Eingabe mit ▾, darunter im Fluss die bisherigen Notizen. Auf- und Zuklappen baut die Zeile nicht
  // neu (der Fokus bliebe sonst nicht). Die Vorschläge kommen erst beim ersten Öffnen (`notes.suggest`).
  const noteField = (index, ref) => {
    const row = state[index];
    const id = `${prefix}-${index}-notiz`;
    const listId = `${id}-list`;
    let choices = null;
    const input = h('input', { id, type: 'text', value: row.notiz ?? '', placeholder: 'optional', autocomplete: 'off',
      role: 'combobox', 'aria-expanded': 'false', 'aria-controls': listId, 'aria-autocomplete': 'list' });
    const list = h('div', { id: listId, class: 'combo-list', role: 'listbox', 'aria-label': 'Bisherige Notizen', hidden: true });
    const isOpen = () => !list.hidden;
    const toggle = button(h('span', { 'aria-hidden': 'true' }, '▾'), () => (isOpen() ? closeList() : openList('')), 'combo-toggle',
      { 'aria-label': 'Bisherige Notizen zeigen', 'aria-controls': listId, 'aria-expanded': 'false', disabled: !notes.available });
    const combo = h('div', { class: 'combo' }, h('div', { class: 'combo-field' }, input, toggle), list);
    // Ein Tipp außerhalb schließt; Safari gibt angetippten Knöpfen keinen Fokus, `focusout` allein reicht dort nicht.
    const outside = (event) => {
      if (!combo.isConnected) { closeList(); return; }       // Dialog geschlossen: nur den Listener abräumen
      if (!combo.contains(event.target)) closeList();
    };
    const setOpen = (open) => {
      list.hidden = !open;
      input.setAttribute('aria-expanded', String(open));
      toggle.setAttribute('aria-expanded', String(open));
      toggle.setAttribute('aria-label', open ? 'Bisherige Notizen ausblenden' : 'Bisherige Notizen zeigen');
      if (open) document.addEventListener('pointerdown', outside, true);
      else document.removeEventListener('pointerdown', outside, true);
      if (open) openLists.add(closeList); else openLists.delete(closeList);
    };
    const closeList = () => setOpen(false);
    // Die Liste öffnet unter dem Feld, auf kleinen Schirmen oft unterhalb des sichtbaren Bereichs: hineinscrollen, mit
    // Abstand für die klebende Fußzeile des Dialogs. Ohne `smooth`, sonst bräuchte es `prefers-reduced-motion`.
    const revealList = () => {
      const footer = combo.closest('dialog')?.querySelector(':scope > .buttons, :scope > form > .buttons');
      list.style.setProperty('--footer-height', `${footer ? footer.offsetHeight : 0}px`);
      list.scrollIntoView({ block: 'nearest' });
    };
    const entries = () => [...list.querySelectorAll('button')];
    // Vor dem Zuklappen: ein Fokus in der verborgenen Liste ginge sonst verloren.
    const focusInput = () => { if (list.contains(document.activeElement)) input.focus(); };
    const pick = (note) => {
      focusInput();
      row.notiz = note;
      input.value = note;
      closeList();
      update();
      onChange();
    };
    const openList = (text) => {
      choices ??= notes.suggest(row.kategorie);
      const groups = noteListModel(choices, row.kategorie, text);
      if (groups.length === 0) { closeList(); return; }
      const current = groupKey(row.notiz ?? '');
      list.replaceChildren(...groups.map((group, number) => h('div', { role: 'group', 'aria-labelledby': group.heading ? `${listId}-${number}` : null },
        group.heading && h('div', { id: `${listId}-${number}`, class: 'combo-head' }, group.heading),
        ...group.items.map((note) => button(note, () => pick(note), '',
          { role: 'option', 'aria-selected': String(current !== '' && groupKey(note) === current), title: note })))));
      setOpen(true);
      revealList();
    };
    input.addEventListener('input', () => {
      row.notiz = input.value;
      update();
      onChange();
      if (input.value.trim() === '') closeList(); else openList(input.value);
    });
    // Ein Eintrag nimmt dem Feld beim Antippen nicht den Fokus: die Tastatur bliebe sonst nicht offen.
    list.addEventListener('mousedown', (event) => { if (event.target.closest('button')) event.preventDefault(); });
    combo.addEventListener('focusout', (event) => { if (event.relatedTarget && !combo.contains(event.relatedTarget)) closeList(); });
    combo.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && isOpen()) { event.preventDefault(); event.stopPropagation(); focusInput(); closeList(); return; }
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      if (!isOpen()) {
        if (event.key === 'ArrowDown' && !toggle.disabled) { event.preventDefault(); openList(''); }
        if (!isOpen()) return;
      }
      event.preventDefault();
      const items = entries();
      const at = items.indexOf(document.activeElement);
      const next = event.key === 'ArrowDown' ? Math.min(at + 1, items.length - 1) : at - 1;
      if (next < 0) input.focus(); else items[next].focus();
    });
    ref.note = { input, combo, error: h('div', { class: 'field-error', role: 'status' }, '') };
    return h('div', {}, h('label', { for: id }, 'Notiz'), combo, ref.note.error);
  };
  // Eine Schnellwahl schreibt in die Zeile und baut neu; die Felder zeigen den neuen Wert.
  const chipLabel = (minutes) => (minutes < 60 ? `+${minutes} min` : `+${minutes / 60} h`);
  const build = () => {
    for (const close of [...openLists]) close();
    refs.length = 0;
    list.replaceChildren(...state.map((row, index) => {
      const ref = { start: null, end: null, endChips: [], pauseChips: [] };
      refs[index] = ref;
      const startField = field(index, 'start', 'von', { type: 'time', step: TIME_STEP_MINUTES * 60 });
      const endField = field(index, 'end', 'bis', { type: 'time', step: TIME_STEP_MINUTES * 60 });
      const endChips = QUICK_END_MINUTES.map((minutes) => {
        const chip = button(chipLabel(minutes), () => {
          row.end = addToTime(row.start, minutes);
          touched.add(row);
          build();
          onChange();
        }, 'chip', { 'aria-label': `Ende ${chipLabel(minutes)} nach dem Start` });
        ref.endChips.push({ chip, minutes });
        return chip;
      });
      const pauseChips = showPause ? QUICK_PAUSES.map((minutes) => {
        const chip = button(String(minutes), () => {
          row.pause = String(minutes);
          build();
          onChange();
        }, 'chip', { 'aria-label': `Pause ${minutes} Minuten` });
        ref.pauseChips.push({ chip, minutes });
        return chip;
      }) : [];
      const timeRow = h('div', { class: shiftStep > 0 ? 'row shiftable' : 'row' }, startField, endField);
      // Für Screenreader verborgen: die Geste gibt es nur per Finger, die Felder bleiben der barrierefreie Weg.
      const shiftHint = shiftStep > 0 && h('div', { class: 'shift-hint', 'aria-hidden': 'true' }, SHIFT_HINT);
      if (shiftHint) watchShift(row, index, timeRow, shiftHint);
      ref.error = h('div', { class: 'field-error', role: 'status' }, '');
      ref.netValue = h('b', {}, '');
      ref.net = h('div', { class: 'net' }, h('span', {}, 'Netto'), ref.netValue);
      ref.fieldset = h('fieldset', { class: 'slot' },
        state.length > 1 && h('div', { class: 'slot-head' },
          h('span', { class: 'muted' }, `Slot ${index + 1}`),
          button('×', () => { state.splice(index, 1); build(); onChange(); }, 'remove', { 'aria-label': `Slot ${index + 1} entfernen` })),
        timeRow,
        shiftHint,
        h('div', { class: 'chips', role: 'group', 'aria-label': 'Ende setzen' }, ...endChips),
        ref.error,
        h('div', { class: 'row' },
          showPause && field(index, 'pause', 'Pause (Min)', { type: 'number', inputmode: 'numeric', min: 0, step: TIME_STEP_MINUTES }),
          categoryField(index)),
        pauseChips.length > 0 && h('div', { class: 'chips', role: 'group', 'aria-label': 'Pause setzen' }, ...pauseChips),
        notes && noteField(index, ref),
        ref.net);
      return ref.fieldset;
    }));
    update();
  };
  build();
  const element = h('div', {}, list,
    button('+ Slot', () => { state.push(nextRow(state.at(-1))); build(); onChange(); }, 'link'),
    totalRow,
    !withPause && pauseEnabled && h('p', { class: 'muted note' }, 'ⓘ ', RESERVATION_CALENDAR_NOTE));
  update();
  return { element, state, reveal: () => { revealed = true; update(); } };
}

/** Lauf-Hinweis und Abschnitt „Geplant“ des Editors (`checkin`: `{rows, running}`). Der Hinweis steht auch bei gesperrter
 *  Arbeitszeit, damit eine laufende Schicht immer auscheckbar bleibt; „Geplant“ nur ohne Sperre. */
function checkinParts(checkin, lock, handlers) {
  if (!checkin) return { running: null, planned: null };
  const running = checkin.running && h('div', { class: 'hint info running-hint', role: 'status', 'data-focus': 'running-hint' },
    h('p', {}, checkin.running),
    button('Check-out', () => handlers.openCheckout(), 'primary', { 'data-focus': 'editor-checkout' }));
  const planned = !lock && checkin.rows.length > 0 && h('div', { class: 'checkin-planned' },
    h('h3', {}, 'Geplant'),
    checkin.rows.map((row) => h('div', { class: 'checkin-row' },
      h('span', {}, row.text),
      row.state === 'blocked'
        ? button('erst Check-out', () => {}, '', { disabled: true, 'data-focus': `checkin-${row.index}` })
        : button('Check-in', () => handlers.startCheckin(row.index), 'primary', { 'data-focus': `checkin-${row.index}` }))));
  return { running, planned };
}

/** Tag bearbeiten. Mit `reservation` hat der Dialog zwei Reiter (Arbeitszeit / Reservierung); jeder
 *  hält seinen eigenen Zustand. „Speichern“ sichert den offenen und den anderen, wenn er geändert ist (#693); „Tag
 *  leeren“ wirkt auf den offenen, die Rückfrage bekommt `otherTabWarning` mit. `notes`
 *  (`{suggest(kategorie) → {own, other}, available}`, nur wenn der Desktop Notizen versteht) zeigt das Notizfeld der Arbeitszeit.
 *  `handlers.save(kind, rows)` liefert `null` bei Erfolg oder eine Fehlermeldung; `kind` ist
 *  `'work'` oder `'reservation'`. `reportSick` zeigt unter beiden Reitern den Knopf „Krank melden“
 *  (`handlers.reportSick(dialog)`); eine Sperre mit `action: 'remove-sick'` trägt „Krankheit entfernen“
 *  (`handlers.removeSick(dialog)`). */
export function editorDialog({ title, rows, categories, defaults = null, weekday = '', errors = {}, lock = null, canClear, validate,
  reservation = null, startWith = 'work', pauseEnabled = false, shiftStep = 0, notes = null, reportSick = false, reservationLock = null, checkin = null }, handlers) {
  const message = h('div', { class: 'error-text', role: 'alert' }, '');
  const save = h('button', { type: 'submit', class: 'primary' }, 'Speichern');
  const dialog = h('dialog', { 'aria-labelledby': 'editor-title' });
  let active = reservation ? startWith : 'work';
  const clearable = { work: canClear, reservation: Boolean(reservation?.canClear) };

  // Der gespeicherte Fehler gehört zu seinem Reiter und bleibt stehen, bis dort etwas geändert wird.
  const edited = { work: false, reservation: false };
  const attempted = { work: false, reservation: false };   // erst nach einem Speicherversuch steht die Meldung unten
  const current = () => (active === 'work' ? work : res);
  const checkTab = (kind) => (kind === 'work' ? validate(work.state) : reservation.validate(res.state));
  const check = () => checkTab(active);
  const refresh = () => {
    // „Speichern“ bleibt anklickbar: ein stummes Grau erklärt nicht, was fehlt. Nur die Sperre (#273) deaktiviert es.
    save.disabled = Boolean(active === 'work' ? lock : reservationLock);
    const result = check();
    if (active === 'work' ? lock : reservationLock) message.textContent = '';
    else if (errors[active] && !edited[active]) message.textContent = errors[active];
    else message.textContent = attempted[active] && !result.ok ? result.message : '';
  };
  const work = slotSection({ rows, categories, defaults, weekday, withPause: true, shiftStep, notes,
    onChange: () => { edited.work = true; refresh(); } });
  const res = reservation && slotSection({ rows: reservation.rows, categories, defaults, weekday,
    withPause: false, pauseEnabled, shiftStep, onChange: () => { edited.reservation = true; refresh(); } });
  const heading = h('h2', { id: 'editor-title' }, title);
  const { running: runningHint, planned: plannedSection } = checkinParts(checkin, lock, handlers);
  const clearButton = button('Tag leeren', () => handlers.clear(active, dialog, otherTabWarning(active, edited)), 'link destructive');
  // Gesperrte Arbeitszeit (#273): statt der Zeilen ein Hinweis, mit dem Ausweg „Ältere Zeiten laden“, wo es ihn gibt.
  // An einem Krankheitstag ist der Ausweg „Krankheit entfernen“ (fragt nach; kein Hauptknopf, es wird gelöscht).
  const hintFor = (l, focus) => l && h('div', { class: 'hint warn', 'data-focus': focus },
    h('p', {}, l.text),
    l.action === 'older' && button(l.buttonText, () => handlers.loadOlder(), 'primary', { 'data-focus': 'load-older' }),
    l.action === 'remove-sick' && button(l.buttonText, () => handlers.removeSick(dialog), 'remove-sick', { 'data-focus': `remove-sick${focus === 'edit-lock' ? '' : '-res'}` }));
  const windowHint = hintFor(lock, 'edit-lock');
  // An einem Krankheitstag ist auch die Reservierung gesperrt: Zeilen bleiben sichtbar, aber nicht bedienbar (`inert`).
  const resHint = hintFor(reservationLock, 'edit-lock-res');
  // Gilt für den ganzen Tag, nicht für einen Reiter: an Tagen nach heute öffnet der Editor bei der Reservierung.
  const sickButton = reportSick && button('Krank melden', () => handlers.reportSick(dialog), 'link', { 'data-focus': 'report-sick' });
  const tabs = reservation && {
    work: h('button', { type: 'button', role: 'tab', 'data-focus': 'tab-work', onclick: () => show('work') }, 'Arbeitszeit'),
    reservation: h('button', { type: 'button', role: 'tab', 'data-focus': 'tab-reservation', onclick: () => show('reservation') }, 'Reservierung'),
  };
  const show = (kind) => {
    active = kind;
    work.element.hidden = kind !== 'work' || Boolean(lock);
    if (res) { res.element.hidden = kind !== 'reservation'; res.element.inert = Boolean(reservationLock); }
    if (windowHint) windowHint.hidden = kind !== 'work';
    if (runningHint) runningHint.hidden = kind !== 'work';
    if (plannedSection) plannedSection.hidden = kind !== 'work';
    if (resHint) resHint.hidden = kind !== 'reservation';
    if (tabs) {
      tabs.work.setAttribute('aria-selected', String(kind === 'work'));
      tabs.reservation.setAttribute('aria-selected', String(kind === 'reservation'));
    }
    clearButton.textContent = kind === 'work' ? 'Tag leeren' : 'Reservierung löschen';
    clearButton.hidden = !(clearable[kind] && (kind === 'work' || !reservationLock));
    heading.textContent = editorTitle(title, kind, Boolean(reservation));
    refresh();
  };

  dialog.append(
    h('form', { method: 'dialog', onsubmit: async (event) => {
      event.preventDefault();
      const { saved, stop } = await saveEditorTabs({ active, edited, check: checkTab,
        save: (kind) => handlers.save(kind, kind === 'work' ? work.state : res.state) });
      if (!stop) { dialog.close(); return; }
      // Ein schon gesicherter Reiter ist wieder unverändert: das nächste „Speichern“ schreibt ihn nicht noch einmal.
      for (const kind of saved) { edited[kind] = false; errors[kind] = null; clearable[kind] = true; }
      if (stop.kind !== active) show(stop.kind);
      if (stop.invalid) {
        attempted[active] = true;
        current().reveal();
        refresh();
      } else message.textContent = stop.message;
    } },
      heading,
      tabs && h('div', { class: 'tabs', role: 'tablist' }, tabs.work, tabs.reservation),
      windowHint,
      resHint,
      runningHint,
      plannedSection,
      work.element,
      res && res.element,
      sickButton,
      message,
      footerButtons(
        clearButton,
        button('Abbrechen', () => dialog.close()),
        save)));
  show(active);
  openDialog(dialog);
  dialog.isDirty = () => edited.work || edited.reservation;
  return dialog;
}

/** Kategorie wählen. Antippen einer Zeile übernimmt und schließt sofort; „Andere …“ nimmt freie
 *  Eingabe. `onPick(name)` bekommt `''` für „Keine Kategorie“. */
export function categoryPickerDialog({ categories, current }, onPick) {
  const dialog = h('dialog', { 'aria-labelledby': 'category-title', class: 'picker-dialog' });
  const choose = (name) => { dialog.close(); onPick(name); };
  const row = (label, name, active) => h('li', {},
    h('button', { type: 'button', class: active ? 'option active' : 'option', 'aria-pressed': String(active), onclick: () => choose(name) },
      label, active && h('span', { 'aria-hidden': 'true' }, '✓')));
  const custom = h('input', { id: 'category-custom', type: 'text', maxlength: MAX_CATEGORY_LENGTH, autocomplete: 'off' });
  const apply = button('Übernehmen', () => choose(custom.value.trim()), 'primary');
  const sync = () => { apply.disabled = custom.value.trim() === ''; };
  custom.addEventListener('input', sync);
  custom.addEventListener('keydown', (event) => { if (event.key === 'Enter' && !apply.disabled) { event.preventDefault(); apply.click(); } });
  sync();
  dialog.append(
    h('h2', { id: 'category-title' }, 'Kategorie'),
    h('ul', { class: 'options' },
      row('Keine Kategorie', '', !current),
      categoryOptions(categories, current).map((option) => row(option.name, option.name, option.active))),
    h('label', { for: 'category-custom' }, 'Andere …'),
    h('div', { class: 'custom' }, custom, apply),
    h('div', { class: 'buttons' }, button('Abbrechen', () => dialog.close())));
  return openDialog(dialog);
}

export function confirmDialog({ title, text, confirmLabel }, onConfirm) {
  const dialog = h('dialog', { 'aria-labelledby': 'confirm-title' },
    h('h2', { id: 'confirm-title' }, title), h('p', {}, text),
    h('div', { class: 'buttons' },
      button('Abbrechen', () => dialog.close()),
      button(confirmLabel, () => { dialog.close(); onConfirm(); }, 'primary')));
  return openDialog(dialog);
}

/** Ein Zeitfeld mit Zug-Geste für eine einzelne Zeit (Check-in, Check-out). Jedes Feld hat seinen eigenen Hinweis und
 *  damit seinen eigenen Rücksetz-Timer: ein Zug auf „Ende“ kurz nach einem auf „Start“ lässt dessen Anzeige nicht
 *  mitten im Zug zurückspringen. `.time-shift` (`touch-action: pan-y`) steht nur bei Schrittweite > 0.
 *  `onChange` meldet jede Änderung des Werts wie eine Eingabe. */
function shiftTimeField({ id, label, value, stepMinutes, onChange }) {
  const input = h('input', { id, type: 'time', step: TIME_STEP_MINUTES * 60, value, oninput: () => onChange(),
    onchange: () => {
      const snapped = snapTime(input.value);
      if (snapped !== input.value) { input.value = snapped; onChange(); }
    } });
  const hint = stepMinutes > 0 && h('div', { class: 'shift-hint', 'aria-hidden': 'true' }, SHIFT_HINT_SINGLE);
  const element = h('div', { class: stepMinutes > 0 ? 'time-shift' : '' }, h('label', { for: id }, label), input, hint);
  if (hint) {
    bindShiftGesture({
      line: element, hint, idleText: SHIFT_HINT_SINGLE, stepMinutes,
      begin: () => (shiftTime(input.value, 0, stepMinutes) ? input.value : null),
      apply: (origin, steps) => {
        const next = shiftTime(origin, steps, stepMinutes);
        if (!next) return null;
        if (next.time === input.value) return next.steps;   // kein neuer Schritt: nichts schreiben
        input.value = next.time;
        onChange();
        return next.steps;
      },
    });
  }
  return { element, input };
}

/** Rückfrage beim Check-in (Modell aus `checkinPromptModel`): zeigt den Slot und die Startzeit, die sich ändern lässt.
 *  `confirm(start)` liefert eine Fehlermeldung oder `null` (dann schließt der Dialog). `shiftStep` 0 schaltet die Geste ab. */
export function checkinDialog(model, { confirm, shiftStep = 0 }) {
  const dialog = h('dialog', { 'aria-labelledby': 'checkin-title' });
  const message = h('div', { class: 'error-text', id: 'checkin-message', role: 'alert' }, '');
  const start = shiftTimeField({ id: 'checkin-start', label: 'Start', value: model.start, stepMinutes: shiftStep,
    onChange: () => { message.textContent = ''; } });
  const submit = h('button', { type: 'submit', class: 'primary' }, 'Check-in');
  dialog.append(h('form', { method: 'dialog', onsubmit: async (event) => {
    event.preventDefault();
    if (start.input.value === '') { message.textContent = 'Start fehlt'; return; }
    submit.disabled = true;
    const failure = await confirm(start.input.value);
    submit.disabled = false;
    if (failure) message.textContent = failure; else dialog.close();
  } },
    h('h2', { id: 'checkin-title' }, model.title),
    h('p', {}, model.slotText),
    start.element,
    message,
    h('div', { class: 'buttons' }, button('Abbrechen', () => dialog.close()), submit)));
  return openDialog(dialog);
}

/** Check-out (Modell aus `checkoutModel`): Start, Ende, Pause und, mit `model.notes`, die Notiz; die Kategorie steht als
 *  Text. „Check-in verwerfen“ fragt nach. `save(values)` und `discard()` liefern eine Meldung oder `null`; mit einer
 *  Meldung bleibt der Dialog offen und zeigt sie. Bei einer Sperre (`model.lock`) bleiben nur der Grund, das Verwerfen
 *  und „Abbrechen“. */
export function checkoutDialog(model, { save, discard: discardShift, cancel = () => {}, shiftStep = 0 }) {
  const dialog = h('dialog', { 'aria-labelledby': 'checkout-title' });
  const heading = h('h2', { id: 'checkout-title' }, model.title);
  const message = h('div', { class: 'error-text', id: 'checkout-message', role: 'alert' }, '');
  const discard = button('Check-in verwerfen', () => {
    confirmDialog({ title: 'Check-in verwerfen?', text: 'Die laufende Schicht wird nicht gespeichert.', confirmLabel: 'Check-in verwerfen' },
      async () => {
        const failure = await discardShift();
        if (failure) message.textContent = failure; else dialog.close();
      });
  }, 'link destructive');
  if (model.lock) {
    // „Abbrechen“ schließt nur: eine installierte Web-App ohne Zurück-Geste hätte sonst nur das Verwerfen als Ausweg.
    dialog.append(h('div', {}, heading, h('p', { id: 'checkout-lock' }, model.lock.text), message,
      footerButtons(
        discard,
        button('Abbrechen', () => { dialog.close(); cancel(); }))));
    return openDialog(dialog);
  }
  const errors = { start: h('div', { class: 'field-error', role: 'status' }, ''),
    end: h('div', { class: 'field-error', role: 'status' }, ''), notiz: h('div', { class: 'field-error', role: 'status' }, '') };
  const check = () => {
    const problems = rowProblems(values(), { notes: model.notes });
    for (const key of Object.keys(errors)) errors[key].textContent = problems[key] ?? '';
    start.input.setAttribute('aria-invalid', String(Boolean(problems.start)));
    end.input.setAttribute('aria-invalid', String(Boolean(problems.end)));
    message.textContent = '';
    return Object.keys(problems).length === 0;
  };
  const start = shiftTimeField({ id: 'checkout-start', label: 'Start', value: model.start, stepMinutes: shiftStep, onChange: () => check() });
  const end = shiftTimeField({ id: 'checkout-end', label: 'Ende', value: model.end, stepMinutes: shiftStep, onChange: () => check() });
  const pause = h('input', { id: 'checkout-pause', type: 'number', inputmode: 'numeric', min: 0, step: TIME_STEP_MINUTES,
    value: model.pause, onchange: () => { pause.value = snapPause(pause.value); } });
  const note = model.notes && h('input', { id: 'checkout-notiz', type: 'text', autocomplete: 'off', value: '', oninput: () => check() });
  const values = () => ({ start: start.input.value, end: end.input.value, pause: pause.value, notiz: note ? note.value : '' });
  const submit = h('button', { type: 'submit', class: 'primary' }, 'Speichern');
  dialog.append(h('form', { method: 'dialog', onsubmit: async (event) => {
    event.preventDefault();
    if (!check()) return;
    submit.disabled = true;
    const failure = await save(values());
    submit.disabled = false;
    if (failure) message.textContent = failure; else dialog.close();
  } },
    heading,
    h('p', {}, model.kategorie || 'Keine Kategorie'),
    h('div', { class: 'row' }, start.element, end.element),
    errors.start, errors.end,
    h('div', {}, h('label', { for: 'checkout-pause' }, 'Pause (Min)'), pause),
    note && h('div', {}, h('label', { for: 'checkout-notiz' }, 'Notiz'), note),
    errors.notiz,
    message,
    footerButtons(
      discard,
      button('Abbrechen', () => { dialog.close(); cancel(); }),
      submit)));
  return openDialog(dialog);
}

/** „Krank melden“ ab dem Tag des Editors (Modell aus `sickDialogModel`). Das Bis-Datum reicht höchstens bis `maxTo`;
 *  jede Eingabe holt über `handlers.update(to)` ein neues Modell (Sperre durch Ist-Zeit, Häkchen und seine Beschriftung).
 *  Das Häkchen „Reservierungen … löschen“ steht standardmäßig an und gilt nur, solange es zu sehen ist.
 *  `handlers.save({to, deleteReservations})` liefert `null` oder `{message, final}` (`sickSaveResult`); nach dem Erfolg
 *  schließt der Dialog und ruft `handlers.done()`. Mit `final` bleibt die Meldung stehen und der Dialog kann nur noch
 *  schließen. */
export function sickDialog({ title, model }, handlers) {
  const dialog = h('dialog', { 'aria-labelledby': 'sick-title', class: 'sick-dialog' });
  const toInput = h('input', { id: 'sick-to', type: 'date', min: model.from, max: model.maxTo, value: model.to, required: true,
    'data-focus': 'sick-to' });
  const check = h('input', { id: 'sick-reservations', type: 'checkbox', checked: true, 'data-focus': 'sick-reservations' });
  const checkText = h('span', {}, model.reservations.label);
  const checkRow = h('label', { class: 'check', for: 'sick-reservations' }, check, checkText);
  const range = h('p', { class: 'muted' }, '');
  const message = h('div', { class: 'error-text', role: 'alert' }, '');
  const save = h('button', { type: 'submit', class: 'primary', 'data-focus': 'sick-save' }, 'Krank melden');
  const cancel = button('Abbrechen', () => dialog.close(), '', { 'data-focus': 'sick-cancel' });
  let finished = false;
  const show = (next) => {
    checkRow.hidden = !next.reservations.visible;
    checkText.textContent = next.reservations.label;
    range.textContent = `Höchstens bis ${next.maxLabel}. Die Stunden je Tag rechnet der Desktop beim nächsten Abgleich.`;
    message.textContent = next.error;
  };
  toInput.addEventListener('input', () => { if (!finished) show(handlers.update(toInput.value)); });
  dialog.append(
    h('form', { method: 'dialog', onsubmit: async (event) => {
      event.preventDefault();
      if (finished) return;
      const latest = handlers.update(toInput.value);
      show(latest);
      if (!latest.canSave) return;
      save.disabled = true;
      const result = await handlers.save({ to: toInput.value, deleteReservations: latest.reservations.visible && check.checked });
      if (!result) {
        dialog.close();
        handlers.done();
        return;
      }
      if (result.final) {
        // Die Krankheit steht schon: kein zweites Melden, nur noch Schließen; die Meldung bleibt stehen.
        finished = true;
        save.disabled = true;
        save.hidden = true;
        toInput.disabled = true;
        check.disabled = true;
        cancel.textContent = 'Schließen';
        cancel.focus();
        message.textContent = result.message;
        return;
      }
      save.disabled = false;
      show(handlers.update(toInput.value));
      message.textContent = result.message;
    } },
      h('h2', { id: 'sick-title' }, 'Krank melden'),
      h('p', {}, `Ab ${title}`),
      h('label', { for: 'sick-to' }, 'Bis'), toInput,
      range,
      checkRow,
      message,
      h('div', { class: 'buttons' }, cancel, save)));
  show(model);
  return openDialog(dialog);
}

/** Die Rückfrage vor dem Trennen (#499). `dialog.update({ phase, model, error })` zeichnet den Stand neu: `checking` (der
 *  Abgleich läuft), `ready` (Modell aus `unpairDialogModel`), `running` (nach der Bestätigung: alles gesperrt, nicht mehr
 *  schließbar, weder per Escape noch per Zurück-Geste), `error` (wie `ready`, mit Fehlertext). „Abbrechen“ hat den Anfangsfokus. */
export function unpairDialog({ retry, confirm }) {
  const dialog = h('dialog', { 'aria-labelledby': 'unpair-title', class: 'unpair-dialog' });
  let phase = 'checking';
  const body = h('div', {});
  const cancel = button('Abbrechen', () => dialog.close(), '', { 'data-focus': 'unpair-cancel', autofocus: true });
  const retryButton = button('Erneut abgleichen', () => retry(), '', { 'data-focus': 'unpair-retry' });
  const confirmButton = button('Ja, trennen und löschen', () => confirm(), 'primary', { 'data-focus': 'unpair-confirm' });
  const buttons = h('div', { class: 'buttons' }, retryButton, cancel, confirmButton);
  // Läuft die Abmeldung schon, ist sie womöglich unterwegs: dann gibt es kein Zurück.
  dialog.addEventListener('cancel', (event) => { if (phase === 'running') event.preventDefault(); });
  // Chromium vergibt für ein zweites Escape ohne neue Nutzeraktivierung kein `cancel` mehr, sondern schließt: die Taste selbst abfangen.
  dialog.addEventListener('keydown', (event) => { if (phase === 'running' && event.key === 'Escape') event.preventDefault(); });
  dialog.append(h('h2', { id: 'unpair-title' }, 'Dieses Handy trennen?'), body, buttons);
  dialog.update = ({ phase: next, model = null, error = '' }) => {
    phase = next;
    const running = next === 'running';
    const busy = running || next === 'checking';
    const lines = [];
    if (next === 'checking') lines.push(h('p', { class: 'muted', role: 'status' }, 'Gleicht ab …'));
    if (model) {
      lines.push(h('div', { class: `hint ${model.summary.kind === 'ok' ? 'ok' : 'warn'}`, role: 'status' }, model.summary.text));
      if (model.warnDesktop) lines.push(h('div', { class: 'hint warn', role: 'status' }, model.warnDesktop));
      lines.push(h('ul', { class: 'unpair-folgen' },
        model.notifiesDesktop && h('li', {}, 'Das Handy wird am Desktop abgemeldet, sobald der Desktop online ist (über den Relay verfällt die Abmeldung, wenn er rund zwei Wochen lang nicht online kommt).'),
        h('li', {}, 'Alle Daten auf diesem Handy werden gelöscht.'),
        h('li', {}, 'Danach musst du neu koppeln.')));
    }
    if (model?.runningText) lines.push(h('div', { class: 'hint warn', role: 'status' }, model.runningText));
    if (running) lines.push(h('p', { class: 'muted', role: 'status' }, 'Trennt …'));
    if (error) lines.push(h('div', { class: 'hint error', role: 'alert' }, error));
    body.replaceChildren(...lines);
    // Nach einem Fehler beim Löschen kein erneuter Abgleich: ein weiterer `put` ersetzte die schon eingereihte Abmeldung.
    retryButton.hidden = !(model?.canRetry && next === 'ready');
    retryButton.disabled = busy;
    cancel.disabled = running;
    confirmButton.disabled = busy || !model;
    if (model) confirmButton.textContent = model.confirmLabel;
  };
  dialog.update({ phase });
  return openDialog(dialog);
}

export function conflictsDialog(conflicts, handlers) {
  const dialog = h('dialog', { 'aria-labelledby': 'conflicts-title' },
    h('h2', { id: 'conflicts-title' }, 'Konflikte'),
    h('p', { class: 'muted' }, 'Beide Fassungen sind gespeichert. Gelöst wird am Desktop (Einstellungen → Google → „Konflikte ansehen“).'),
    conflicts.length === 0 && h('p', {}, 'Keine offenen Konflikte.'),
    conflicts.map((conflict) => h('section', {},
      h('h2', {}, conflict.dateLabel),
      conflict.versions.map((version) => h('div', { class: 'version' },
        h('strong', {}, version.who), h('span', { class: 'muted' }, ` · ${version.when}`),
        version.slots.length === 0 ? h('p', {}, 'gelöscht') : h('ul', {}, version.slots.map(slotItem)),
        h('div', {}, `Summe ${version.minutesLabel}`))),
      button('Zu diesem Tag', () => { dialog.close(); handlers.openDay(conflict.date); }, 'link'))),
    h('div', { class: 'buttons' }, button('Schließen', () => dialog.close())));
  return openDialog(dialog);
}

// --- Einstellungen -----------------------------------------------------------------------------------

/** Inhalt der Statuskarte (`settingsCard`): in der Übersicht ein Knopf, auf der Seite „Verbindung“ ein Abschnitt. Nur
 *  `span`, weil ein Knopf keine Blockelemente enthalten darf; untereinander stehen sie per CSS. */
function statusCardParts(card) {
  return [
    h('span', { class: `pill ${card.kind}` }, `● ${card.pill}`),
    h('span', { class: 'name' }, card.name),
    h('span', { class: 'muted detail' }, card.detail),
  ];
}

/** Abschnitt „Trennen“ (#499): öffnet nur die Rückfrage, löscht nichts. Der Knopf ist kein Hauptknopf (rot umrandet,
 *  nicht gefüllt), damit er nicht neben „Neu koppeln“ zum Antippen einlädt. */
function unpairSection({ closeAll, handlers }) {
  return h('section', { class: 'unpair' },
    h('h3', {}, 'Trennen'),
    h('p', { class: 'muted' }, 'Meldet dieses Handy am Desktop ab und löscht alle Daten auf dem Handy.'),
    button('Trennen und lokale Daten löschen', () => closeAll(() => handlers.unpair()), 'unpair-open', { 'data-focus': 'unpair-open' }));
}

/** So lange nach einem Umspringen im Hintergrund gilt ein Tipp auf den Schalter dem alten Stand. */
const PUSH_SWITCH_SETTLE_MS = 800;

/** Inhalt der Seite „Benachrichtigungen“: ein Schalter mit Statuszeile, darunter der Hinweis, wenn der Desktop noch keine
 *  Erinnerungen sendet. Der Schalter ruft `handlers.setPush(on)` (in der Klick-Geste: die Erlaubnis verlangt sie) und
 *  bekommt den neuen Zustand zurück; gesperrt oder nicht unterstützt ist er ausgegraut, und der Text sagt warum. */
function pushSection(model, handlers) {
  let current = model;
  let busy = false;                       // ein eigener Klick läuft: sein Ergebnis gewinnt
  let movedAt = -Infinity;                // wann der Schalter zuletzt im Hintergrund umsprang
  const text = h('p', { role: 'status', class: 'push-state muted' }, model.text);
  const hint = h('p', { class: 'hint warn', role: 'status' }, model.hint);
  hint.hidden = !model.hint;
  const test = button('Testbenachrichtigung senden', async () => {
    test.disabled = true;
    text.textContent = 'Sendet …';
    text.textContent = await handlers.testPush();
    test.disabled = false;
  }, '', { 'data-focus': 'push-test' });
  test.hidden = !model.canTest;
  const apply = (next) => {
    current = next;
    toggle.checked = next.on;
    toggle.disabled = !next.toggle;
    text.textContent = next.text;
    hint.textContent = next.hint;
    hint.hidden = !next.hint;
    test.hidden = !next.canTest;
  };
  const toggle = h('input', { id: 'push-toggle', type: 'checkbox', role: 'switch', class: 'switch-input', checked: model.on,
    disabled: !model.toggle, 'data-focus': 'push-toggle',
    onchange: async () => {
      // Sprang der Schalter eben im Hintergrund um (ein Abo neu angelegt), galt der Tipp dem alten Stand: nicht als
      // Gegenteil nehmen, sonst schaltete er das frisch erneuerte Abo gleich wieder aus.
      if (Date.now() - movedAt < PUSH_SWITCH_SETTLE_MS) {
        toggle.checked = current.on;
        return;
      }
      busy = true;
      toggle.disabled = true;
      try {
        apply(await handlers.setPush(toggle.checked));
      } finally {
        busy = false;
      }
    } });
  // Ändert sich der Zustand im Hintergrund (ein verlorenes Abo neu angelegt, ein Fehler des Relays), zieht die offene
  // Seite nach, aber nur bei einem anderen Zustand: das Ergebnis einer Testbenachrichtigung bleibt sonst stehen. Nach dem
  // Schließen ist der Abschnitt nicht mehr im Dokument und meldet sich beim nächsten Mal ab.
  const stop = handlers.watchPush?.((next) => {
    if (!toggle.isConnected) { stop?.(); return; }
    if (busy) return;
    if (next.on !== current.on || next.toggle !== current.toggle || next.text !== current.text
      || next.hint !== current.hint || next.canTest !== current.canTest) {
      if (next.on !== current.on) movedAt = Date.now();
      apply(next);
    }
  });
  return h('section', { class: 'push' },
    h('label', { class: 'switch', for: 'push-toggle' }, h('span', {}, 'Erinnerungen auf diesem Handy'), toggle),
    text, hint, test);
}

/** Abschnitt „Sperre“ (#490): Schalter, Frist und der Hinweis, dass es eine Komfort-Sperre ist. Einschalten legt den Passkey an
 *  und verlangt danach eine Probe-Entsperrung mit frischer Nutzergeste, erst dann gilt die Sperre: Safari verlangt eine Geste
 *  je Abfrage, und eine Sperre, die sich nicht öffnen lässt, wäre eine Falle. Ausschalten verlangt ebenfalls die Entsperrung.
 *  Liefert `{ element, pending }`; `pending()` heißt: Passkey angelegt, die Probe steht noch aus. */
function lockSection(initial, handlers) {
  let model = initial;
  let pendingId = null;
  const note = h('p', { class: 'muted' });
  const status = h('p', { class: 'muted', role: 'status' });
  const message = h('p', { class: 'hint error', role: 'alert' });
  const toggle = h('input', { id: 'lock-toggle', type: 'checkbox', role: 'switch', class: 'switch-input', 'data-focus': 'lock-toggle' });
  const delay = h('select', { id: 'lock-delay', 'data-focus': 'lock-delay' },
    model.delayOptions.map((option) => h('option', { value: String(option.value) }, option.label)));
  const confirm = button('Entsperrung prüfen', () => {}, 'primary', { 'data-focus': 'lock-confirm' });
  const cancel = button('Abbrechen', () => {}, '', { 'data-focus': 'lock-cancel' });
  const pending = h('div', { class: 'buttons' }, confirm, cancel);
  const show = (next, { error = '', info = '' } = {}) => {
    model = next;
    toggle.checked = model.on;
    toggle.disabled = !model.canChange || pendingId !== null;
    delay.value = String(model.delayMs);
    delay.disabled = model.delayDisabled || pendingId !== null;
    note.textContent = model.available ? model.note : model.hint;
    status.textContent = info;
    status.hidden = !info;
    message.textContent = error;
    message.hidden = !error;
    pending.hidden = pendingId === null;
  };
  toggle.addEventListener('change', async () => {
    toggle.disabled = true;
    if (!toggle.checked) {
      const result = await handlers.removeLock();
      show(result.model ?? model, { error: result.error });
      toggle.focus();
      return;
    }
    const created = await handlers.createLock();
    if (!created.ok) {
      show(model, { error: created.error });
      toggle.focus();
      return;
    }
    pendingId = created.id;
    show(model, { info: 'Passkey angelegt. Zum Einschalten die Entsperrung einmal bestätigen.' });
    confirm.focus();
  });
  confirm.addEventListener('click', async () => {
    confirm.disabled = true;
    const result = await handlers.confirmLock(pendingId);
    confirm.disabled = false;
    if (!result.ok) {
      show(model, { error: result.error, info: 'Passkey angelegt. Zum Einschalten die Entsperrung einmal bestätigen.' });
      return;
    }
    pendingId = null;
    show(result.model);
    toggle.focus();
  });
  cancel.addEventListener('click', () => {
    pendingId = null;
    show(model);
    toggle.focus();
  });
  delay.addEventListener('change', async () => {
    delay.disabled = true;
    show(await handlers.setLockDelay(Number(delay.value)));
    delay.focus();
  });
  show(model);
  const element = h('section', { class: 'lock' },
    h('h3', {}, 'Sperre'),
    h('label', { class: 'switch', for: 'lock-toggle' }, h('span', {}, 'App mit Geräte-Entsperrung sperren'), toggle),
    h('label', { for: 'lock-delay' }, 'Sperren'), delay,
    note, status, message, pending);
  return { element, pending: () => pendingId !== null };
}

/** Abschnitt „Zeiten verschieben“ (#500): Schrittweite des Wischs auf den Zeitfeldern des Tages-Editors, oder aus. */
function shiftSection(model, handlers, { checkin = false } = {}) {
  const select = h('select', { id: 'shift-step', 'data-focus': 'shift-step' },
    model.options.map((option) => h('option', { value: String(option.value) }, option.label)));
  select.value = String(model.step);
  select.addEventListener('change', async () => {
    select.disabled = true;
    select.value = String(await handlers.setShiftStep(Number(select.value)));
    select.disabled = false;
    select.focus();
  });
  return h('section', { class: 'shift' },
    h('h3', {}, 'Zeiten verschieben'),
    h('label', { for: 'shift-step' }, 'Wischen auf den Zeitfeldern'), select,
    h('p', { class: 'muted' }, 'Im Tages-Editor verschiebt ein waagerechter Zug auf den Zeitfeldern Start und Ende gemeinsam: nach rechts später, nach links früher.'
      + (checkin ? ' Beim Check-in und Check-out verschiebt der Zug nur die berührte Zeit.' : '')));
}

/** Abschnitt „Notizen“: wo die Wochenliste die Notiz eines Slots zeigt. */
function notesSection(model, handlers) {
  const select = h('select', { id: 'note-display', 'data-focus': 'note-display' },
    model.options.map((option) => h('option', { value: option.value }, option.label)));
  select.value = model.display;
  select.addEventListener('change', async () => {
    select.disabled = true;
    select.value = await handlers.setNoteDisplay(select.value);
    select.disabled = false;
    select.focus();
  });
  return h('section', { class: 'notes-setting' },
    h('h3', {}, 'Notizen'),
    h('label', { for: 'note-display' }, 'In der Wochenliste'), select);
}

/** Die Sperre selbst: ein Dialog über allem, was offen ist (ein später geöffneter modaler Dialog liegt weiter oben in der
 *  Top-Layer-Reihenfolge, darunter bleiben Zustand und Eingaben eines geöffneten Editors erhalten). Bewusst **nicht** über
 *  `openDialog`: der hängt jeden Dialog an den Browser-Verlauf, und die Zurück-Geste schlösse dann auch die Sperre.
 *  Escape schließt sie nicht (`closedby`, in Browsern ohne das Attribut `cancel`); ein zweites Escape, das Chrome trotz `preventDefault` durchlässt, öffnet sie sofort wieder. */
export function lockDialog(handlers) {
  const message = h('p', { class: 'hint error', role: 'alert' });
  message.hidden = true;
  const unlock = button('Entsperren', async () => {
    unlock.disabled = true;
    const result = await handlers.unlock();
    unlock.disabled = false;
    if (result.ok) return;
    message.textContent = result.text;
    message.hidden = false;
    reset.hidden = false;
    unlock.focus();
  }, 'primary', { 'data-focus': 'unlock' });
  const reset = button('Entsperren nicht möglich? Neu koppeln', () => confirmDialog({
    title: 'Neu koppeln?',
    text: 'Alle lokalen Daten dieser Web-App werden gelöscht, auch nicht übertragene Einträge. Danach koppelst du dieses Handy neu mit dem Desktop.',
    confirmLabel: 'Löschen und neu koppeln',
  }, handlers.reset), 'link', { 'data-focus': 'lock-reset' });
  reset.hidden = true;
  const dialog = h('dialog', { 'aria-labelledby': 'lock-title', class: 'lock-dialog', closedby: 'none' },
    h('h2', { id: 'lock-title' }, 'Zeiterfassung ist gesperrt'),
    h('p', {}, 'Zum Öffnen die Geräte-Entsperrung bestätigen.'),
    message,
    h('div', { class: 'buttons' }, unlock),
    h('div', { class: 'buttons' }, reset));
  dialog.addEventListener('cancel', (event) => event.preventDefault());
  dialog.addEventListener('close', () => { if (handlers.isLocked()) dialog.showModal(); });
  document.body.append(dialog);
  dialog.showModal();
  unlock.focus();
  return dialog;
}

/** Inhalt der Seite „Debug-Protokoll“: technischer Zustand, Protokoll (neueste zuerst), Haltezeit, Kopieren/Teilen/Löschen.
 *  Die Daten kommen erst beim Öffnen der Seite über `load()` → `handlers.loadDebug()` (jedes Öffnen liest neu: ein Fehler,
 *  der bei offenen Einstellungen entstand, soll dort stehen). Nach Löschen und Haltezeit-Wechsel liest
 *  `handlers.refreshDebug()` die Liste neu. Liefert `{ element, load }`. */
function debugPanel({ handlers }) {
  const info = h('dl', {});
  const list = h('ol', { class: 'debug-log', tabindex: 0, 'aria-label': 'Protokoll' });
  const empty = h('p', { class: 'muted' }, 'Keine Einträge im Protokoll.');
  const memoryNote = h('p', { class: 'hint warn' }, 'Das Protokoll liegt nur im Speicher dieser Seite.');
  const loading = h('p', { class: 'muted', role: 'status' }, 'Wird geladen …');
  const fill = (rows, isPersistent) => {
    list.replaceChildren(...rows.map((entry) => h('li', {}, formatEntry(entry))));
    list.hidden = rows.length === 0;
    empty.hidden = rows.length > 0;
    memoryNote.hidden = isPersistent !== false;
  };
  fill([], true);
  empty.hidden = true;                        // bis zum ersten Laden weder „leer“ noch Liste behaupten
  const status = h('p', { class: 'muted', role: 'status' }, '');
  let stored = DEFAULT_RETENTION_DAYS;
  const select = h('select', { id: 'debug-retention', onchange: async () => {
    status.textContent = '';
    select.disabled = true;
    try {
      try {
        await handlers.setRetention(Number(select.value));
        stored = Number(select.value);
      } catch {
        select.value = String(stored);
        status.textContent = 'Haltezeit nicht gespeichert.';
        return;
      }
      await refresh();
    } catch {
      status.textContent = 'Protokoll nicht lesbar.';
    } finally { select.disabled = false; }
  } }, RETENTION_CHOICES.map((days) => h('option', { value: String(days), selected: days === DEFAULT_RETENTION_DAYS }, retentionLabel(days))));
  const refresh = async () => {
    const next = await handlers.refreshDebug();
    fill(next.entries, next.persistent);
  };
  // Der Export liegt erst nach dem Laden vor; bis dahin sind Kopieren und Teilen aus.
  const run = (control, action, failure) => async () => {
    status.textContent = '';
    control.disabled = true;
    try { await action(); } catch { status.textContent = failure; } finally { control.disabled = false; }
  };
  const copy = button('Kopieren', () => run(copy, async () => {
    status.textContent = (await handlers.copyDebug()) === 'copied' ? 'In die Zwischenablage kopiert.' : 'Kopieren nicht möglich.';
  }, 'Kopieren nicht möglich.')(), '', { 'data-focus': 'debug-copy' });
  const share = button('Als Datei teilen', () => run(share, async () => {
    const result = await handlers.shareDebug();
    status.textContent = { shared: 'Geteilt.', downloaded: 'Als Datei heruntergeladen.', cancelled: 'Abgebrochen.' }[result] ?? '';
  }, 'Teilen nicht möglich.')(), '', { 'data-focus': 'debug-share' });
  const clearLog = button('Löschen', () => confirmDialog({ title: 'Protokoll löschen?',
    text: 'Alle Einträge des Protokolls werden von diesem Gerät entfernt.', confirmLabel: 'Löschen' }, async () => {
    status.textContent = '';
    let cleared = false;
    try {
      cleared = (await handlers.clearDebug()) === true;
    } catch {
      cleared = false;
    }
    try { await refresh(); } catch { if (cleared) fill([], true); }
    status.textContent = cleared ? 'Protokoll gelöscht.' : 'Löschen fehlgeschlagen.';
  }), '', { 'data-focus': 'debug-clear' });
  for (const control of [copy, share, clearLog, select]) control.disabled = true;
  let latest = 0;
  const load = async () => {
    const mine = ++latest;
    status.textContent = '';
    loading.hidden = false;
    let model;
    try {
      model = await handlers.loadDebug();
    } catch {
      model = { info: [{ label: 'Zustand', value: 'unbekannt' }], entries: [], retention: stored, persistent: true };
    }
    if (mine !== latest) return;              // ein neueres Laden ist unterwegs
    info.replaceChildren(...model.info.flatMap(({ label, value }) => [h('dt', { class: 'muted' }, label), h('dd', {}, value)]));
    fill(model.entries, model.persistent);
    stored = model.retention;
    select.value = String(model.retention);
    loading.hidden = true;
    for (const control of [copy, share, clearLog, select]) control.disabled = false;
  };
  const element = h('div', {},
    loading, info,
    h('h3', {}, 'Protokoll'),
    memoryNote, empty, list,
    h('label', { for: 'debug-retention' }, 'Einträge aufbewahren'), select,
    h('div', { class: 'buttons' }, copy, share, clearLog),
    status,
    h('p', { class: 'muted' }, 'Nichts davon verlässt dieses Gerät, solange du es nicht kopierst oder teilst. Die App übergibt dem Protokoll keine Namen, Kategorien oder Einträge; Meldungen werden zusätzlich gefiltert.'));
  return { element, load };
}

const signatureOf = (rows) => {
  const block = rowsToBlock(rows);
  return blockSignature(block.categories, block.category_times);
};
const emptyCategoryRow = () => ({ name: '', mode: 'general', start: '', end: '', pause: '', raw: null });

/** Inhalt der Seite „Kategorien“. Hält die Zeilen als eigenen Zustand (eine Kopie des Modells): jede Änderung
 *  bleibt hier, bis „Speichern“ sie an `handlers.saveCategories(rows)` gibt (liefert `null` oder eine
 *  Meldung). `dirty()` sagt der Seite, ob beim Zurückgehen nachgefragt werden muss. */
function categoriesPanel(model, handlers) {
  let rows = model.rows.map(({ summary, ...row }) => ({ ...row, raw: row.raw && structuredClone(row.raw) }));
  let saved = signatureOf(rows);
  const list = h('ul', { class: 'categories' });
  const storedError = h('p', { class: 'hint error', role: 'alert' }, model.error || '');
  storedError.hidden = !model.error;
  const pending = h('p', { class: 'muted', role: 'status', tabindex: -1, 'data-focus': 'categories-status' }, 'Noch nicht an den Desktop übertragen.');
  pending.hidden = !model.dirty;
  const message = h('div', { class: 'error-text', role: 'alert' }, '');
  const save = button('Speichern', async () => {
    save.disabled = true;
    const failure = await handlers.saveCategories(rows.map((row) => ({ ...row })));
    if (failure) {
      message.textContent = failure;
      save.disabled = false;
      return;
    }
    saved = signatureOf(rows);
    storedError.hidden = true;                    // ein neuer Stand ersetzt den abgelehnten
    pending.textContent = 'Gespeichert — wird beim nächsten Abgleich an den Desktop übertragen.';
    pending.hidden = false;
    refresh();
    pending.focus();                              // „Speichern“ ist jetzt gesperrt und hielte den Fokus nicht
  }, 'primary', { 'data-focus': 'categories-save' });
  const dirty = () => signatureOf(rows) !== saved;
  // Die Leiste steht oben und trägt „Speichern“ — sichtbar, sobald etwas geändert ist (der Knopf unten war grau und unscheinbar).
  const dirtyBar = h('div', { class: 'dirty', role: 'status' }, h('span', {}, 'Änderungen nicht gespeichert'), save);
  const refresh = () => {
    const check = validateCategoryRows(rows);
    save.disabled = !model.editable || !dirty() || !check.ok;
    dirtyBar.hidden = !(model.editable && dirty());
    message.textContent = check.ok ? '' : check.message;
  };
  // Jede Änderung baut die Liste neu, der fokussierte Knopf verschwindet dabei: danach den ersten
  // passenden (nicht gesperrten) Schlüssel fokussieren.
  const change = (next, focusKeys = []) => {
    rows = next;
    build();
    refresh();
    focusKeys.some((key) => focusByKey(element, key));
  };
  const move = (index, direction) => {
    const target = index + direction;
    const [same, other] = direction < 0 ? ['up', 'down'] : ['down', 'up'];
    change(moveRow(rows, index, direction), [`category-${target}-${same}`, `category-${target}-${other}`]);
  };
  const edit = (index) => categoryEditDialog(rows[index], {
    onDone: (row) => change(rows.map((current, i) => (i === index ? row : current)), [`category-${index}`]),
    onRemove: () => {
      const next = rows.filter((_, i) => i !== index);
      change(next, [`category-${Math.min(index, next.length - 1)}`, 'category-add']);
    },
  });
  const rowElement = (row, index) => {
    const info = [h('strong', { class: 'name' }, row.name.trim() || '(ohne Namen)'), h('span', { class: 'muted summary' }, timesSummary(row))];
    if (!model.editable) return h('li', { class: 'category' }, h('div', { class: 'info' }, info));
    return h('li', { class: 'category' },
      button(info, () => edit(index), 'info', { 'aria-label': `Kategorie „${row.name.trim()}“ bearbeiten`, 'data-focus': `category-${index}` }),
      button('▲', () => move(index, -1), 'move', { 'aria-label': 'Nach oben', disabled: index === 0, 'data-focus': `category-${index}-up` }),
      button('▼', () => move(index, +1), 'move', { 'aria-label': 'Nach unten', disabled: index === rows.length - 1, 'data-focus': `category-${index}-down` }));
  };
  const build = () => {
    list.replaceChildren(...rows.map(rowElement));
    if (rows.length === 0) list.append(h('li', { class: 'muted' }, 'Keine Kategorien.'));
  };
  build();
  refresh();
  const element = h('div', {},
    model.hint && h('p', { class: 'hint warn', role: 'status' }, model.hint),
    storedError,
    dirtyBar,
    list,
    pending,
    message,
    model.editable && h('div', { class: 'buttons' },
      button('+ Kategorie', () => categoryEditDialog(emptyCategoryRow(), {
        isNew: true, onDone: (row) => change([...rows, row], [`category-${rows.length}`]),
      }), '', { 'data-focus': 'category-add' })));
  return { element, dirty };
}

/** Eine Seite der Einstellungen: ein eigener Dialog über der Übersicht (über `openDialog`, also mit Verlaufseintrag), mit
 *  Kopfzeile (‹ und Titel) und scrollendem Körper, ohne Fußknöpfe. ‹, Escape und Zurück-Geste lösen dasselbe abbrechbare
 *  `cancel` aus; ist etwas ungespeichert (`guard.dirty()`), fragt die Seite erst nach (`guard.ask`). Der Anfangsfokus liegt
 *  auf der Überschrift, nicht auf ‹: Vorlesen beginnt beim Titel, und ein Enter schließt die Seite nicht versehentlich.
 *  Nach dem Schließen zieht die Übersicht nach und fokussiert `returnKey`. */
function settingsPage({ id, title, content, guard = null }, { pages, refresh, returnKey }) {
  const page = h('dialog', { 'aria-labelledby': `settings-page-title-${id}`, class: 'settings-dialog settings-page' });
  const back = () => {
    const cancel = new Event('cancel', { cancelable: true });
    page.dispatchEvent(cancel);
    if (!cancel.defaultPrevented) page.close();
  };
  page.addEventListener('cancel', (event) => {
    if (!guard?.dirty()) return;
    event.preventDefault();
    confirmDialog(guard.ask, () => page.close());
  });
  page.addEventListener('close', () => {
    const index = pages.indexOf(page);
    if (index !== -1) pages.splice(index, 1);
    void refresh(returnKey);
  });
  page.append(
    h('div', { class: 'settings-head' },
      button('‹', back, 'back', { 'aria-label': 'Zurück', 'data-focus': 'page-back' }),
      h('h2', { id: `settings-page-title-${id}`, tabindex: -1, autofocus: true }, title)),
    h('div', { class: 'settings-body' }, content));
  pages.push(page);
  return openDialog(page);
}

/** Seite „Benachrichtigungen“: Schalter, Zustand, Hinweis und Test; darunter, was dabei über den Relay läuft. */
function pushPage({ push }, ctx) {
  settingsPage({ id: 'push', title: PAGE_TITLES.push, content: [
    pushSection(push, ctx.handlers),
    h('p', { class: 'muted' }, 'Erinnerungen laufen über den Relay, auch wenn der Desktop aus ist. Was er verarbeitet: ', privacyLink(), '.'),
  ] }, ctx);
}

/** Seite „Check-in & Check-out“ (Modell aus `checkinPageModel`): Hauptschalter; Erinnerungen und Kategorien hängen daran
 *  und sind ohne ihn ausgegraut. Jede Änderung wird sofort gespeichert; die Handler liefern danach das frische Modell,
 *  und `sync` zeichnet Schalter, Auswahlen, Ausgrauen und den Hinweis zu Benachrichtigungen daraus. Scheitert das
 *  Speichern, gilt wieder das letzte Modell und das Feld ist bedienbar. */
function checkinPage(initial, ctx) {
  const { handlers } = ctx;
  let model = initial;
  const dependents = [];
  /** Führt `save` aus und zeichnet danach das gespeicherte (oder, bei einem Fehler, das vorige) Modell. */
  const change = async (control, save) => {
    control.disabled = true;
    try {
      model = await save();
    } catch (error) {
      logFailure('Check-in speichern', error);
    } finally {
      sync();
      control.focus();
    }
  };
  const main = h('input', { id: 'checkin-toggle', type: 'checkbox', role: 'switch', class: 'switch-input',
    'data-focus': 'checkin-toggle',
    onchange: () => change(main, () => handlers.setCheckinEnabled(main.checked)) });
  const offsetField = (which, id, label) => {
    const select = h('select', { id, 'data-focus': id },
      model.options.map((option) => h('option', { value: option.value }, option.label)));
    select.addEventListener('change', () => change(select, () => handlers.setCheckinOffset(which, select.value)));
    return { select, nodes: [h('label', { for: id }, label), select] };
  };
  const remindIn = offsetField('in', 'checkin-remind-in', 'Erinnerung zum Check-in');
  const remindOut = offsetField('out', 'checkin-remind-out', 'Erinnerung zum Check-out');
  const categories = model.categories.map((category, index) => {
    const toggle = h('input', { id: `checkin-category-${index}`, type: 'checkbox', role: 'switch', class: 'switch-input',
      'data-focus': `checkin-category-${index}`,
      onchange: () => change(toggle, () => handlers.setCheckinCategory(category.name, toggle.checked)) });
    return { toggle, node: h('label', { class: 'switch', for: `checkin-category-${index}` }, h('span', {}, category.name), toggle) };
  });
  dependents.push(remindIn.select, remindOut.select, ...categories.map((entry) => entry.toggle));
  const push = h('div', { class: 'hint info', role: 'status' },
    h('p', {}, 'Für Erinnerungen müssen die Benachrichtigungen dieses Handys an sein.'),
    button('Benachrichtigungen', () => void ctx.open('push', 'checkin-push'), '', { 'data-focus': 'checkin-push' }));
  const sync = () => {
    main.checked = model.enabled;
    main.disabled = false;
    remindIn.select.value = model.remindIn;
    remindOut.select.value = model.remindOut;
    model.categories.forEach((category, index) => { if (categories[index]) categories[index].toggle.checked = category.on; });
    for (const control of dependents) control.disabled = !model.enabled;
    push.hidden = !model.needsPush;
  };
  const content = [
    h('section', { class: 'checkin-setting' },
      h('label', { class: 'switch', for: 'checkin-toggle' }, h('span', {}, 'Check-in & Check-out bei Reservierungen'), main),
      ...remindIn.nodes, ...remindOut.nodes, push),
    categories.length > 0 && h('section', { class: 'checkin-categories' }, h('h3', {}, 'Kategorien'), categories.map((entry) => entry.node)),
  ];
  sync();
  settingsPage({ id: 'checkin', title: PAGE_TITLES.checkin, content }, ctx);
}

/** Seite „Bedienung“: wo die Wochenliste Notizen zeigt (nur mit `slot_notes`) und die Schrittweite des Wischens. */
function controlsPage({ shift, notes, checkin = false }, ctx) {
  settingsPage({ id: 'controls', title: PAGE_TITLES.controls, content: [
    notes && notesSection(notes, ctx.handlers),
    shiftSection(shift, ctx.handlers, { checkin }),
  ] }, ctx);
}

/** Seite „Sicherheit & Speicher“: die Sperre und ob der Browser die Daten dauerhaft sichert. Wer mit angelegtem, aber noch
 *  nicht bestätigtem Passkey zurückgeht, wird gefragt: ohne die Probe bleibt die Sperre aus. */
function securityPage({ lock, persistent: initial }, ctx) {
  const { handlers } = ctx;
  const lockPart = lockSection(lock, handlers);
  let persistent = initial;
  const stored = h('dd', {});
  const notice = h('div', { class: 'hint warn', role: 'status', 'data-focus': 'storage-notice' });
  const showNotice = (refused) => {
    stored.textContent = persistent === true ? 'ja' : persistent === false ? 'nein' : 'unbekannt';
    const model = storageNotice(persistent, { refused });
    notice.hidden = !model;
    if (!model) return;
    const ask = model.action && button('Dauerhaft sichern', async () => {
      ask.disabled = true;
      persistent = await handlers.persist();
      showNotice(!persistent);
    }, 'link', { 'data-focus': 'persist' });
    // Nativ `replaceChildren` macht aus `null` den Text „null“: nur echte Knoten übergeben.
    notice.replaceChildren(...[h('div', {}, model.text), ask ? h('div', { class: 'actions' }, ask) : null].filter(Boolean));
  };
  showNotice(false);
  settingsPage({
    id: 'security', title: PAGE_TITLES.security,
    content: [
      lockPart.element,
      h('section', { class: 'storage' },
        h('h3', {}, 'Speicher'),
        h('dl', {}, h('dt', { class: 'muted' }, 'Dauerhafter Speicher'), stored),
        notice),
    ],
    guard: { dirty: lockPart.pending, ask: { title: 'Sperre nicht eingeschaltet',
      text: 'Der Passkey ist angelegt, die Entsperrung aber noch nicht bestätigt. Ohne Bestätigung bleibt die Sperre aus.',
      confirmLabel: 'Trotzdem zurück' } },
  }, ctx);
}

/** Seite „Kategorien“: Zurückgehen mit ungespeicherten Änderungen fragt nach. */
function categoriesPage(model, ctx) {
  const { element, dirty } = categoriesPanel(model, ctx.handlers);
  settingsPage({
    id: 'categories', title: PAGE_TITLES.categories, content: element,
    guard: { dirty, ask: { title: 'Änderungen verwerfen?', text: 'Die Änderungen an den Kategorien sind noch nicht gespeichert.',
      confirmLabel: 'Verwerfen' } },
  }, ctx);
}

/** Seite „Verbindung“: Zustand der Kopplung und des Desktops, Neu koppeln, eingeklappt die Technik, unten „Trennen“. Neu
 *  koppeln, Trennen und „Auf 90 Tage zurücksetzen“ verlassen die Einstellungen (`closeAll`). */
function connectionPage(model, ctx) {
  const { handlers, closeAll } = ctx;
  const card = settingsCard(model.card);
  const { desktop, transport, address, persistent } = model;
  const windowState = windowRow(model.window);
  const resetWindow = button('Auf 90 Tage zurücksetzen', () => closeAll(() => handlers.resetWindow()), '', { 'data-focus': 'reset-window' });
  resetWindow.hidden = !windowState.canReset;
  settingsPage({ id: 'connection', title: PAGE_TITLES.connection, content: [
    h('section', { class: 'status-card' }, statusCardParts(card)),
    model.hint ? h('p', { class: 'hint warn', role: 'status' }, model.hint) : null,
    transport === 'relay' && h('p', { class: 'muted' }, 'Der Abgleich läuft verschlüsselt über den Relay. Was er verarbeitet: ', privacyLink(), '.'),
    h('div', { class: 'buttons' },
      button('QR neu scannen / Neu koppeln', () => closeAll(() => handlers.pair()), '', { 'data-focus': 'pair' })),
    h('details', { class: 'tech' },
      h('summary', {}, 'Technische Details'),
      h('dl', {},
        h('dt', { class: 'muted' }, 'Desktop-Version'), h('dd', {}, desktop?.version || '—'),
        h('dt', { class: 'muted' }, 'Plattform'), h('dd', {}, desktop?.platform || '—'),
        h('dt', { class: 'muted' }, transport === 'relay' ? 'Verbindung' : 'Adresse'), h('dd', {}, address || '—'),
        h('dt', { class: 'muted' }, 'Dauerhafter Speicher'), h('dd', {}, persistent === null ? 'unbekannt' : persistent ? 'ja' : 'nein'),
        h('dt', { class: 'muted' }, 'Verlauf'), h('dd', {}, windowState.text, ' ', resetWindow))),
    unpairSection({ closeAll, handlers }),
  ] }, ctx);
}

/** Seite „Über die App“: Version, Updates, „Probleme“ (Reparieren, Debug-Protokoll), „Projekt“ (Quellcode, Issues,
 *  Mitwirken) und der Datenschutz-Link. „Jetzt neu laden“ schließt vorher alle Einstellungen; „Reparieren“ nicht:
 *  gelingt es, lädt die App selbst neu, scheitert es, muss der Text hier stehen. */
function aboutPage({ build, update }, ctx) {
  const { handlers, closeAll, open } = ctx;
  const updateStatus = h('dd', { role: 'status' }, updateStatusText(update.state, update.detail));
  const apply = button('Jetzt neu laden', () => closeAll(() => handlers.applyUpdate()), 'primary', { 'data-focus': 'apply-update' });
  const ready = h('p', { class: 'hint info', role: 'status' }, h('span', {}, 'Neue Version verfügbar.'), h('span', { class: 'actions' }, apply));
  // Wie die Zeile der Übersicht: ein wartendes Update bleibt bereit, auch wenn eine spätere Suche scheiterte.
  ready.hidden = !(update.state === 'available' || update.ready);
  const check = button('Nach Updates suchen', async () => {
    check.disabled = true;
    updateStatus.textContent = updateStatusText('checking');
    const next = await handlers.checkUpdate();
    updateStatus.textContent = updateStatusText(next.state, next.detail);
    ready.hidden = !(next.state === 'available' || next.ready);
    check.disabled = false;
  }, '', { 'data-focus': 'check-update' });
  // Meldet die Suche einen Fehler wie „ServiceWorker cannot be started“, richtet das den Worker neu ein (#390).
  const repair = button('Reparieren', async () => {
    repair.disabled = true;
    check.disabled = true;
    updateStatus.textContent = 'Wird repariert …';
    const result = await handlers.repairUpdates();
    if (result.ok) return;                       // die Seite lädt neu
    updateStatus.textContent = result.text;
    repair.disabled = false;
    check.disabled = false;
  }, '', { 'data-focus': 'repair-sw' });
  repair.hidden = update.state === 'unsupported';
  const auto = h('input', { id: 'auto-update', type: 'checkbox', checked: update.auto,
    onchange: () => handlers.setAutoUpdate(auto.checked) });
  settingsPage({ id: 'about', title: PAGE_TITLES.about, content: [
    ready,
    h('dl', {},
      h('dt', { class: 'muted' }, 'Handy-App'), h('dd', {}, build),
      h('dt', { class: 'muted' }, 'Updates'), updateStatus),
    h('div', { class: 'buttons' }, check),
    h('label', { class: 'check', for: 'auto-update' }, auto, ' Updates automatisch einspielen'),
    h('section', { class: 'problems' },
      h('h3', {}, 'Probleme'),
      h('div', { class: 'buttons' }, repair),
      h('p', { class: 'muted' }, 'Meldet die Suche einen Fehler wie „ServiceWorker cannot be started“, hilft „Reparieren“: der Service Worker wird neu eingerichtet und die Seite lädt neu. Einträge und Kopplung bleiben erhalten. Braucht eine Internetverbindung.'),
      button([h('span', { class: 'title' }, 'Debug-Protokoll'), h('span', { class: 'chev', 'aria-hidden': 'true' }, '›')],
        () => void open('debug', 'about-debug'), 'settings-row', { 'data-focus': 'about-debug' })),
    h('section', { class: 'project' },
      h('h3', {}, 'Projekt'),
      h('p', {}, 'Quellcode: ', externalLink(PROJECT_URL, PROJECT_URL.replace('https://', ''))),
      h('p', {}, 'Fehler melden oder mitmachen: ', externalLink(ISSUES_URL, 'Issues'), ' · ',
        externalLink(CONTRIBUTING_URL, 'Mitwirken'))),
    h('p', { class: 'muted' }, privacyLink()),
  ] }, ctx);
}

/** Seite „Debug-Protokoll“ (dritte Ebene, aus „Über die App“): liest bei jedem Öffnen neu. */
function debugPage(_model, ctx) {
  const debug = debugPanel({ handlers: ctx.handlers });
  settingsPage({ id: 'debug', title: PAGE_TITLES.debug, content: debug.element }, ctx);
  void debug.load();
}

const PAGES = {
  push: pushPage, checkin: checkinPage, controls: controlsPage, security: securityPage, categories: categoriesPage,
  connection: connectionPage, about: aboutPage, debug: debugPage,
};

/** Was die Übersicht zeigt: ändert es sich nicht, bleibt sie stehen (Fokus, Vorlesen). */
const overviewKey = (overview) =>
  JSON.stringify([overview.card, overview.groups.map((group) => group.rows.map((row) => [row.status, row.attention]))]);

/** Die Einstellungen als Übersicht (Modell aus `settingsOverview`): Statuskarte und Zeilen in Gruppen, jede Zeile öffnet ihre
 *  Seite als eigenen Dialog darüber (`settingsPage`). `handlers.load(id)` liefert das Modell einer Seite frisch (`null`:
 *  nichts öffnen, etwa gesperrt), `handlers.overview()` die Übersicht. Nachgezogen wird nach dem Schließen jeder Seite und
 *  bei jeder Änderung der Benachrichtigungen (`watchPush`). */
export function settingsDialog(overview, handlers) {
  const dialog = h('dialog', { 'aria-labelledby': 'settings-title', class: 'settings-dialog' });
  const body = h('div', { class: 'settings-body' });
  const pages = [];                // offene Seiten über der Übersicht, die oberste zuletzt
  let shown = overview;
  let opening = false;             // eine Seite lädt: ein zweiter Tipp öffnet keine zweite
  let latest = 0;                  // nur das neueste Nachziehen zeichnet
  let focusLater = null;           // ein neueres Nachziehen übernimmt den Rückfokus eines verworfenen

  const closeAll = (then = () => {}) => {
    for (const page of [...pages].reverse()) page.close();
    dialog.close();
    then();
  };
  const refresh = async (focusKey = null) => {
    const mine = ++latest;
    if (focusKey) focusLater = focusKey;
    let next;
    try {
      next = await handlers.overview();
    } catch (error) {
      logFailure('Einstellungen nachziehen', error);
      if (mine === latest) focusLater = null;
      return;
    }
    if (!dialog.open || mine !== latest) return;
    if (overviewKey(next) !== overviewKey(shown)) {
      const { activeKey, inRoot } = focusState(body);
      shown = next;
      body.replaceChildren(...build(next));
      if (inRoot) focusByKey(body, activeKey);
    }
    // Liegt noch eine Seite darüber (Debug geschlossen, „Über die App“ offen), gehört ihr der Fokus.
    if (focusLater) focusByKey(pages.length === 0 ? body : pages.at(-1), focusLater);
    focusLater = null;
  };
  const open = async (id, returnKey) => {
    if (opening) return;
    opening = true;
    try {
      const model = await handlers.load(id);
      if (!model || !dialog.open) return;
      PAGES[id](model, { ...context, returnKey });
    } catch (error) {
      logFailure('Einstellungen öffnen', error);
    } finally { opening = false; }
  };
  const context = { handlers, pages, refresh, open, closeAll };

  const rowItem = (row, first) => {
    const mark = row.attention ? ` ${row.attention}` : '';
    return h('li', {}, button([
      h('span', { class: `tile${mark}` }, symbol(row.symbol)),
      h('span', { class: 'text' }, h('span', { class: 'title' }, row.title), h('span', { class: `status${mark}` }, row.status)),
      h('span', { class: 'chev', 'aria-hidden': 'true' }, '›'),
    ], () => void open(row.id, `settings-row-${row.id}`), 'settings-row', { 'data-focus': `settings-row-${row.id}`, autofocus: first }));
  };
  const build = (model) => [
    button(statusCardParts(model.card), () => void open('connection', 'settings-card'), 'status-card', { 'data-focus': 'settings-card' }),
    ...model.groups.flatMap((group, g) => [
      h('h3', { class: 'group-label' }, group.label),
      h('ul', { class: 'settings-list' }, group.rows.map((row, i) => rowItem(row, g === 0 && i === 0))),
    ]),
  ];
  body.replaceChildren(...build(overview));

  const stop = handlers.watchPush?.(() => void refresh());
  dialog.addEventListener('close', () => { stop?.(); });
  // Kopfzeile mit ‹ (auf schmalen Bildschirmen füllt die Übersicht den Schirm, dort ersetzt sie „Schließen“ unten).
  dialog.append(
    h('div', { class: 'settings-head' },
      button('‹', () => dialog.close(), 'back', { 'aria-label': 'Zurück', 'data-focus': 'settings-back' }),
      h('h2', { id: 'settings-title' }, 'Einstellungen')),
    body,
    h('div', { class: 'buttons' }, button('Schließen', () => dialog.close(), '', { 'data-focus': 'settings-close' })));
  return openDialog(dialog);
}

/** Eine Kategorie bearbeiten (Unterdialog). Arbeitet auf einer Kopie; „Fertig“ gibt sie an
 *  `onDone(row)`, „Löschen“ fragt nach und ruft `onRemove()`. Eine Kategorie „pro Wochentag“ lässt
 *  hier nur Name und Löschen zu, ihre Zeiten wandern unverändert durch. */
export function categoryEditDialog(row, { onDone, onRemove, isNew = false }) {
  const dialog = h('dialog', { 'aria-labelledby': 'category-edit-title', class: 'category-edit-dialog' });
  const draft = { ...row, raw: row.raw && structuredClone(row.raw) };
  const message = h('div', { class: 'error-text', role: 'alert' }, '');
  const done = button('Fertig', () => { dialog.close(); onDone(draft); }, 'primary', { 'data-focus': 'category-done' });
  const refresh = () => {
    const check = validateCategoryRows([draft]);
    done.disabled = !check.ok;
    message.textContent = check.ok ? '' : check.message;
  };
  const field = (key, label, attrs) => {
    const id = `category-edit-${key}`;
    const snapper = key === 'pause' ? snapPause : attrs.type === 'time' ? snapTime : null;
    const snap = () => {
      const snapped = snapper(input.value);
      if (snapped !== input.value) { input.value = snapped; draft[key] = snapped; refresh(); }
    };
    const input = h('input', { id, value: draft[key], ...attrs, oninput: () => { draft[key] = input.value; refresh(); },
      ...(snapper ? { onchange: snap } : {}) });
    return h('div', {}, h('label', { for: id }, label), input);
  };
  const times = draft.mode === 'per_day'
    ? h('p', { class: 'hint info' }, 'Pro Wochentag eingestellt — am Desktop bearbeiten.')
    : h('div', {},
      h('p', { class: 'muted' }, 'Leere Felder: der allgemeine Standard gilt.'),
      h('div', { class: 'row' },
        field('start', 'Start', { type: 'time', step: TIME_STEP_MINUTES * 60, placeholder: 'Standard' }),
        field('end', 'Ende', { type: 'time', step: TIME_STEP_MINUTES * 60, placeholder: 'Standard' })),
      field('pause', 'Pause (Min)', { type: 'number', inputmode: 'numeric', min: 0, step: TIME_STEP_MINUTES, placeholder: 'Standard' }));
  const remove = !isNew && button('Löschen', () => confirmDialog({
    title: 'Kategorie löschen?', text: categoryRemovalText(row.name), confirmLabel: 'Löschen',
  }, () => { dialog.close(); onRemove(); }), 'link destructive', { 'data-focus': 'category-remove' });
  dialog.append(
    h('form', { class: 'category-form', onsubmit: (event) => { event.preventDefault(); if (!done.disabled) done.click(); } },
      h('h2', { id: 'category-edit-title' }, isNew ? 'Neue Kategorie' : 'Kategorie bearbeiten'),
      field('name', 'Name', { type: 'text', maxlength: MAX_NAME_LENGTH, autocomplete: 'off' }),
      !isNew && h('p', { class: 'muted' }, categoryRenameHint),
      times,
      message,
      footerButtons(
        remove,
        button('Abbrechen', () => dialog.close()),
        done)));
  refresh();
  if (isNew) message.textContent = '';             // ein leerer Name ist hier noch kein Fehler
  return openDialog(dialog);
}

export function scanDialog(onClose) {
  const video = h('video', { playsinline: true, muted: true });
  const message = h('p', { class: 'muted', role: 'status' }, 'Kamera wird gestartet …');
  const dialog = h('dialog', { 'aria-labelledby': 'scan-title' },
    h('h2', { id: 'scan-title' }, 'QR-Code scannen'), video, message,
    h('div', { class: 'buttons' }, button('Abbrechen', () => dialog.close())));
  dialog.addEventListener('close', onClose);
  openDialog(dialog);
  return { dialog, video, message };
}

export function fatalView(text) {
  return h('main', {}, h('h1', {}, 'Zeiterfassung'), h('p', { class: 'hint error', role: 'alert' }, text));
}

/** Der Speicher enthält verschlüsselte Daten, die sich nicht öffnen lassen (`vault.js`, `describeVaultError`).
 *  Nichts wird still gelöscht: „Neu koppeln“ fragt nach und verwirft die lokalen Daten erst dann. */
export function vaultView({ text, canReset }, handlers) {
  return h('main', {}, h('h1', {}, 'Zeiterfassung'), h('p', { class: 'hint error', role: 'alert' }, text),
    h('div', { class: 'buttons' },
      button('Seite neu laden', handlers.reload),
      canReset && button('Neu koppeln', () => confirmDialog({
        title: 'Neu koppeln?',
        text: 'Alle lokalen Daten dieser Web-App werden gelöscht, auch nicht übertragene Einträge. Danach koppelst du dieses Handy neu mit dem Desktop.',
        confirmLabel: 'Löschen und neu koppeln',
      }, handlers.reset), 'primary')));
}
