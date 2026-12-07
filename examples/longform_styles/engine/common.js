// Shared by every style page: SVG helpers, narration beats, lip-sync envelope, the lock cutaway geometry and the seek hook.
const NS = 'http://www.w3.org/2000/svg';
function el(tag, attrs = {}, parent) { const n = document.createElementNS(NS, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); if (parent) parent.appendChild(n); return n; }
function html(tag, attrs, parent) { const n = document.createElement(tag); Object.assign(n, attrs || {}); if (parent) parent.appendChild(n); return n; }
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const ENV = t => { const e = window.TL.env, f = t * window.TL.fps, i = Math.floor(f); return lerp(e[Math.min(i, e.length - 1)] || 0, e[Math.min(i + 1, e.length - 1)] || 0, f - i); };
// Narration beats (seconds in audio/master.wav; sentence windows measured with silencedetect, splits inside a pause-free stretch are proportional to characters)
const BEATS = { sea: [0.23, 4.19], lake: [4.39, 7.28], how: [7.28, 8.58], chamber: [9.70, 13.47], flow: [13.59, 17.21], rise: [17.72, 20.08], equal: [20.24, 23.23], cross: [24.15, 28.34], water: [28.79, 31.37], end: 31.92 };
// Scene cuts (a little before each sentence)
const CUTS = { s0: 0, s1: 4.3, s2: 7.2, s3: 9.6, s4: 24.0, s5: 28.6 };
const BLINKS = [1.2, 3.9, 6.1, 8.8, 11.3, 14.6, 18.2, 21.7, 25.1, 29.3];
const blink = t => BLINKS.some(b => t >= b && t < b + 0.14) ? 0.12 : 1;

// ───── Lock cutaway: one geometry, many looks. P = palette {water, waterDeep, concrete, concreteDark, gate, line, lw} ─────
// Coordinates (1280x720): lower channel surface y=470, chamber floor y=560, upper level y=330 (the 26 m), chamber x 470..810.
const LOCK = { low: 470, up: 330, floor: 560, x0: 470, x1: 810, sill: 400 };
function buildLock(parent, P) {
  const g = el('g', {}, parent), st = (n, extra = {}) => { if (P.line) { n.setAttribute('stroke', P.line); n.setAttribute('stroke-width', P.lw || 4); n.setAttribute('stroke-linejoin', 'round'); } return n; };
  const water = { low: el('rect', { fill: P.water }, g), chamber: el('rect', { fill: P.water }, g), up: el('rect', { fill: P.water }, g) };
  // ground and sill (concrete), culvert drawn as a dark channel through it
  const ground = st(el('path', { d: `M-40 560 H470 V720 H-40Z M810 400 H1320 V720 H810Z M470 560 H810 V720 H470Z`, fill: P.concrete }, g));
  el('path', { d: `M470 560 H810 V720 H470Z M810 400 H1320 V720 H810Z`, fill: P.concreteDark, opacity: .35 }, g);
  const culvert = el('path', { d: `M900 400 V610 H560 M640 610 V560 M720 610 V560 M560 610 V560`, fill: 'none', stroke: P.waterDeep, 'stroke-width': 26, 'stroke-linejoin': 'round' }, g);
  const flow = el('path', { d: `M900 410 V610 H560 V566 M640 610 V566 M720 610 V566`, fill: 'none', stroke: P.flow || '#fff', 'stroke-width': 5, 'stroke-dasharray': '10 14', 'stroke-linecap': 'round', opacity: 0 }, g);
  const wallTop = st(el('rect', { x: 430, y: 322, width: 420, height: 14, rx: 3, fill: P.concreteDark }, g));
  // gates drop into the floor/sill to open (scaleY about their foot)
  const gateL = st(el('rect', { x: 462, y: 330, width: 16, height: 230, rx: 3, fill: P.gate }, g));
  const gateR = st(el('rect', { x: 802, y: 330, width: 16, height: 70, rx: 3, fill: P.gate }, g));
  gateL.style.transformBox = gateR.style.transformBox = 'fill-box'; gateL.style.transformOrigin = gateR.style.transformOrigin = 'bottom';
  const bubbles = [0, 1, 2, 3, 4, 5].map(i => el('circle', { r: 5 + (i % 3) * 2, fill: P.foam || '#fff', opacity: 0 }, g));
  const shipG = el('g', {}, g);
  function setLevel(L, low = LOCK.low, up = LOCK.up) {
    water.low.setAttribute('x', -40); water.low.setAttribute('y', low); water.low.setAttribute('width', 510); water.low.setAttribute('height', 560 - low);
    water.chamber.setAttribute('x', 470); water.chamber.setAttribute('y', L); water.chamber.setAttribute('width', 340); water.chamber.setAttribute('height', 560 - L);
    water.up.setAttribute('x', 810); water.up.setAttribute('y', up); water.up.setAttribute('width', 510); water.up.setAttribute('height', 400 - up);
  }
  return { g, water, setLevel, gateL, gateR, flow, culvert, bubbles, shipG, ground };
}
function shipShape(parent, P) {
  // bow to the right. y=0 is the waterline.
  const g = el('g', {}, parent), o = n => { if (P.line) { n.setAttribute('stroke', P.line); n.setAttribute('stroke-width', P.lw || 4); n.setAttribute('stroke-linejoin', 'round'); } return n; };
  o(el('path', { d: 'M-150 -34 H156 L128 26 H-118 Z', fill: P.hull }, g));
  el('path', { d: 'M-146 -22 H152', stroke: P.stripe, 'stroke-width': 7, fill: 'none' }, g);
  const boxes = [[-120, -62, P.box1], [-72, -62, P.box2], [-24, -62, P.box3], [24, -62, P.box1]];
  boxes.forEach(([x, y, c]) => o(el('rect', { x, y, width: 44, height: 28, fill: c }, g)));
  o(el('rect', { x: -120, y: -90, width: 44, height: 28, fill: P.box3 }, g)); o(el('rect', { x: -72, y: -90, width: 44, height: 28, fill: P.box2 }, g));
  o(el('rect', { x: 78, y: -92, width: 52, height: 58, fill: P.cabin }, g));
  o(el('rect', { x: 84, y: -84, width: 40, height: 14, fill: P.window }, g));
  o(el('rect', { x: 92, y: -112, width: 14, height: 22, fill: P.stripe }, g));
  return g;
}
const SEG = (t, a, b, c, d) => clamp((t - a) / (b - a)); // helper for hand-written ramps
