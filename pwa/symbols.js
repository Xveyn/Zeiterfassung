// Linien-Symbole der Einstellungs-Übersicht als Inline-SVG (24er Raster). Nur Schmuck: die Zeile wird über Titel und Zustand vorgelesen.
export const SVG_NS = 'http://www.w3.org/2000/svg';

export const SYMBOLS = {
  bell: [
    ['path', { d: 'M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9' }],
    ['path', { d: 'M10.3 21a1.94 1.94 0 0 0 3.4 0' }],
  ],
  checkin: [
    ['circle', { cx: '12', cy: '12', r: '10' }],
    ['path', { d: 'M12 6v6l4 2' }],
  ],
  sliders: [
    ['path', { d: 'M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6' }],
  ],
  lock: [
    ['rect', { x: '3', y: '11', width: '18', height: '11', rx: '2' }],
    ['path', { d: 'M7 11V7a5 5 0 0 1 10 0v4' }],
  ],
  tag: [
    ['path', { d: 'M12.6 2.6A2 2 0 0 0 11.2 2H4a2 2 0 0 0-2 2v7.2a2 2 0 0 0 .6 1.4l8.7 8.7a2.4 2.4 0 0 0 3.4 0l6.6-6.6a2.4 2.4 0 0 0 0-3.4z' }],
    ['circle', { cx: '7.5', cy: '7.5', r: '1.2' }],
  ],
  devices: [
    ['path', { d: 'M18 8V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h8' }],
    ['path', { d: 'M7 19h5M10 15v4' }],
    ['rect', { x: '16', y: '11', width: '6', height: '10', rx: '1.5' }],
  ],
  info: [
    ['circle', { cx: '12', cy: '12', r: '10' }],
    ['path', { d: 'M12 16v-4M12 8h.01' }],
  ],
};

/** Das Symbol als `svg`; ein unbekannter Name ergibt ein leeres `svg`, nie eine Ausnahme. */
export function symbol(name) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  for (const [key, value] of Object.entries({
    viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2',
    'stroke-linecap': 'round', 'stroke-linejoin': 'round', focusable: 'false', class: 'symbol',
  })) svg.setAttribute(key, value);
  svg.setAttribute('aria-hidden', 'true');
  for (const [tag, partAttrs] of Object.hasOwn(SYMBOLS, name) ? SYMBOLS[name] : []) {
    const part = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(partAttrs)) part.setAttribute(key, value);
    svg.append(part);
  }
  return svg;
}
