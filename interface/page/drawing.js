// Dimension lines and line drawings of the sink. The 3D views (viewer.js) put the dimension lines
// on their pictures, and the sheets of tab 3 use the section and the channel. A browser without 3D
// shows the line drawings instead, in the colours of the materials. All lengths in mm.
import { heatColour } from './looks.js';

const NS = 'http://www.w3.org/2000/svg';

export function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attributes)) if (v !== undefined && v !== null) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

/** 0.0015 -> "0.0015", 12.50 -> "12.5" */
export const short = (x, digits = 3) => String(Number(Number(x).toFixed(digits)));

/** Number of fins and bare edge, as in solver/fin.py. Lengths in metres, as in the files. */
export function finCount(W, S, t) {
  return Math.max(1, Math.floor((W + S) / (S + t) + 1e-9));
}

/** Everything the drawing needs, in mm. Lengths come in metres. */
export function geometryOf({ L, W, b, t, S, tBase, tim = 0, component = false }) {
  const N = finCount(W, S, t);
  const edge = Math.max(0, (W - N * t - (N - 1) * S) / 2);
  return { L: L * 1e3, W: W * 1e3, b: b * 1e3, t: t * 1e3, S: S * 1e3, N, edge: edge * 1e3,
           tBase: tBase * 1e3, tim: tim * 1e3, component };
}

/** A colour made lighter (k > 0) or darker (k < 0) */
export const tone = (hex, k) => '#' + [1, 3, 5].map(i => { const c = parseInt(hex.slice(i, i + 2), 16); return Math.round(k > 0 ? c + (255 - c) * k : c * (1 + k)).toString(16).padStart(2, '0'); }).join('');
const STEEL = { fins: '#b4cce3', base: '#b4cce3' };

// ── temperature ───────────────────────────────────────────────────────────────
/** Temperature of the metal [°C] against the height y [mm] above the base surface. */
export function temperatureField(r, tBase) {
  const back = r.T_hs_base_bottom - 273.15, foot = r.T_base - 273.15, tip = r.T_tip - 273.15, gas = r.T_inf - 273.15;
  const bc = r.b + r.t / 2, m = r.m_fin;
  const at = y => {
    if (y < 0) return tBase ? foot + (back - foot) * -y / tBase : foot;
    const z = y / 1e3;                                  // cosh(m(bc - z)) / cosh(m bc), without overflow
    return gas + (foot - gas) * Math.exp(-m * z) * (1 + Math.exp(-2 * m * (bc - z))) / (1 + Math.exp(-2 * m * bc));
  };
  let low = Math.min(tip, back), high = Math.max(tip, back);
  if (high - low < 1e-3) { low -= 5e-4; high += 5e-4; }
  return { at, low, high, back, foot, tip, gas, colour: y => heatColour((at(y) - low) / (high - low)) };
}

// ── dimension lines ───────────────────────────────────────────────────────────
const width = text => text.length * 6.6;

/** Dimension between two points, moved away from them by (ox, oy). key: the input that a click
 *  changes, if any. over: write the text above the line if it does not fit into it. right: end of
 *  the sheet. chained: another dimension ends at p, so that a short one needs no arrow there. */
export function dimension(p, q, [ox, oy], text, key, { from = 3, side = 1, over = false, right = 612, chained = false, beside = false } = {}) {
  const length = Math.hypot(ox, oy), nx = ox / length, ny = oy / length;
  const a = [p[0] + ox, p[1] + oy], c = [q[0] + ox, q[1] + oy];
  const run = Math.hypot(c[0] - a[0], c[1] - a[1]) || 1e-6;
  const dx = (c[0] - a[0]) / run, dy = (c[1] - a[1]) / run;
  const group = key ? svg('g', { class: 'dim live', 'data-key': key, tabindex: 0, role: 'button', 'aria-label': `${text} mm. Change this value.` }) : svg('g', { class: 'dim' });
  if (key) group.append(svg('path', { class: 'hit', d: `M${a[0]} ${a[1]}L${c[0]} ${c[1]}` }));      // wide and invisible, easy to click
  const line = (x0, y0, x1, y1) => group.append(svg('line', { x1: x0, y1: y0, x2: x1, y2: y1 }));
  const head = (x, y, ux, uy) => group.append(svg('path', { class: 'head',
    d: `M${x} ${y}l${-7 * ux + 2.4 * uy} ${-7 * uy - 2.4 * ux}l${-4.8 * uy} ${4.8 * ux}z` }));
  if (length > 1) for (const e of [p, q]) line(e[0] + nx * from, e[1] + ny * from, e[0] + ox + nx * 4, e[1] + oy + ny * 4);

  let angle = Math.atan2(dy, dx) * 180 / Math.PI;
  if (angle > 60) angle -= 180; else if (angle <= -120) angle += 180;      // never upside down, steep text reads upwards
  const inside = !beside && run >= width(text) + 22, above = over && !inside && run >= 0.6 * width(text);
  let x, y, anchor = 'middle';
  if (inside || above) {
    const gap = above ? 0 : width(text) / 2 + 5, half = run / 2;              // the line leaves room for the text
    if (above) line(a[0], a[1], c[0], c[1]);
    else { line(a[0], a[1], a[0] + (half - gap) * dx, a[1] + (half - gap) * dy); line(c[0] - (half - gap) * dx, c[1] - (half - gap) * dy, c[0], c[1]); }
    head(a[0], a[1], -dx, -dy); head(c[0], c[1], dx, dy);
    x = (a[0] + c[0]) / 2; y = (a[1] + c[1]) / 2 - (above ? 13 : 0);
  } else if (beside) {                                  // arrows inside, text to the right of the line
    line(a[0], a[1], c[0], c[1]); head(a[0], a[1], -dx, -dy); head(c[0], c[1], dx, dy);
    x = (a[0] + c[0]) / 2 + 9; y = (a[1] + c[1]) / 2; angle = 0; anchor = 'start';
  } else {                                              // too short: arrows and text outside
    if (!chained) { line(a[0] - 13 * dx, a[1] - 13 * dy, a[0], a[1]); head(a[0], a[1], dx, dy); }
    line(c[0], c[1], c[0] + 13 * dx, c[1] + 13 * dy); head(c[0], c[1], -dx, -dy);
    const upright = Math.abs(dy) > 0.95;
    if (upright) { x = a[0] + nx * 9; y = (a[1] + c[1]) / 2; angle = 0; anchor = nx < 0 ? 'end' : 'start'; }
    else {
      if (side * dx > 0 && (side > 0 ? c : a)[0] + (17 + width(text)) * Math.abs(dx) > right) side = -side;
      const e = side > 0 ? c : a, s = side > 0 ? 1 : -1;
      x = e[0] + s * 17 * dx; y = e[1] + s * 17 * dy; anchor = s * dx > 0 ? 'start' : 'end';
    }
  }
  const label = svg('text', { x, y, 'text-anchor': anchor, 'dominant-baseline': 'central', transform: `rotate(${angle} ${x} ${y})` });
  label.textContent = text;
  group.append(label);
  return group;
}

const poly = (points, attributes) => svg('polygon', { points: points.map(p => p.map(v => v.toFixed(2)).join(',')).join(' '), ...attributes });

let drawn = 0;

// ── the whole sink ────────────────────────────────────────────────────────────
/** tones: colours of the fins and of the base plate. heat: temperatureField() for the coloured map,
 *  which has no dimensions and tells through onHeight(event, height above the base plate) what the
 *  pointer is on. */
export function wholeSink(g, box, { heat, gas = 'air', onHeight, tones = STEEL } = {}) {
  const group = svg('g');
  const deep = g.b + g.tBase;
  const k = Math.min(box.w / (0.90 * g.W + 0.58 * deep), (box.h - 6) / (g.L + 0.23 * g.W + 0.37 * deep));
  const source = 5 / k, plate = g.tBase || 0.01 / k, own = `-${++drawn}`;       // ids are unique on the page
  const ox = box.x + (box.w - k * (0.90 * g.W + 0.58 * deep)) / 2 + 0.58 * g.b * k;
  const oy = box.y + (box.h - k * (g.L + 0.23 * g.W + 0.37 * deep)) / 2 + k * (g.L + 0.37 * g.tBase);
  // a: up along L, c: out of the base along b, d: across W
  const P = (a, c, d) => [ox + k * (0.90 * d - 0.58 * c), oy + k * (0.23 * d + 0.37 * c - a)];
  const back = -plate, thin = Math.min(0.8, Math.max(0.25, k * Math.min(g.t, g.S) * 0.35));
  const line = { stroke: heat ? '#1c2733' : tone(tones.fins, -0.62), 'stroke-width': thin, 'stroke-linejoin': 'round' }, { fins, base } = tones;
  const defs = svg('defs'); group.append(defs);

  // gradient whose colour depends on c only; it starts at c0 and ends at c1 for the face with the edge direction e
  function gradient(id, origin, c0, c1, e) {
    const v = [-0.58 * (c1 - c0) * k, 0.37 * (c1 - c0) * k], n = [-e[1], e[0]], s = (v[0] * n[0] + v[1] * n[1]) / (n[0] ** 2 + n[1] ** 2);
    const x1 = origin[0] - 0.58 * c0 * k, y1 = origin[1] + 0.37 * c0 * k;
    const grad = svg('linearGradient', { id: id + own, gradientUnits: 'userSpaceOnUse', x1, y1, x2: x1 + n[0] * s, y2: y1 + n[1] * s });
    for (let i = 0; i <= 12; i++) grad.append(svg('stop', { offset: i / 12, 'stop-color': heat.colour(c0 + (c1 - c0) * i / 12) }));
    defs.append(grad);
    return `url(#${id + own})`;
  }

  // heat source on the back
  const amber = { stroke: '#8a3d06', 'stroke-width': 0.7, 'stroke-linejoin': 'round' };
  group.append(poly([P(g.L, back, 0), P(g.L, back, g.W), P(g.L, back - source, g.W), P(g.L, back - source, 0)], { fill: '#f09a3e', ...amber }));
  group.append(poly([P(0, back, g.W), P(g.L, back, g.W), P(g.L, back - source, g.W), P(0, back - source, g.W)], { fill: '#dd6e14', ...amber }));

  // base plate: top, right side, front
  const O = P(0, 0, g.W);
  const top = heat && g.tBase ? gradient('plate-top', P(g.L, 0, 0), back, 0, [0.90, 0.23]) : heat ? heat.colour(0) : tone(base, 0.45);
  const side = heat && g.tBase ? gradient('plate-side', O, back, 0, [0, 1]) : heat ? heat.colour(0) : tone(base, -0.12);
  group.append(poly([P(g.L, back, 0), P(g.L, back, g.W), P(g.L, 0, g.W), P(g.L, 0, 0)], { fill: top, 'data-plate': g.W, ...line }));
  group.append(poly([P(0, back, g.W), P(g.L, back, g.W), P(g.L, 0, g.W), P(0, 0, g.W)], { fill: side, 'data-plate': g.W, ...line }));
  group.append(poly([P(0, 0, 0), P(g.L, 0, 0), P(g.L, 0, g.W), P(0, 0, g.W)], { fill: heat ? heat.colour(0) : tone(base, -0.3), ...line }));

  // one fin, repeated N times
  const F = (a, c, d) => { const q = P(a, c, d); return [q[0] - ox, q[1] - oy]; };
  const finSide = heat ? gradient('fin-side', F(0, 0, 0), 0, g.b, [0, 1]) : fins;
  const finTop = heat ? gradient('fin-top', F(g.L, 0, 0), 0, g.b, [0.90, 0.23]) : tone(fins, 0.62);
  const fin = svg('g', { id: 'fin' + own },
    poly([F(0, 0, g.t), F(0, g.b, g.t), F(g.L, g.b, g.t), F(g.L, 0, g.t)], { fill: finSide, ...line }),
    poly([F(g.L, 0, 0), F(g.L, g.b, 0), F(g.L, g.b, g.t), F(g.L, 0, g.t)], { fill: finTop, ...line }),
    poly([F(0, g.b, 0), F(0, g.b, g.t), F(g.L, g.b, g.t), F(g.L, g.b, 0)], { fill: heat ? heat.colour(g.b) : tone(fins, 0.45), ...line }));
  defs.append(fin);
  for (let i = 0; i < g.N; i++) {
    const d = g.edge + i * (g.S + g.t);
    group.append(svg('use', { href: '#fin' + own, x: ox + 0.90 * d * k, y: oy + 0.23 * d * k, 'data-side': d + g.t }));
  }

  // gas entering from below
  const inlet = (0.9 * g.W * k > 110 ? [0.12, 0.36, 0.60] : [0.5]).map(f => P(0, g.b, f * g.W));
  for (const [x, y] of inlet) group.append(svg('path', { class: 'air', d: `M${x} ${y + 32}V${y + 14}M${x} ${y + 6}l-4 9h8z` }));
  const label = svg('text', { class: 'air-label', x: inlet[0][0] - 9, y: inlet[0][1] + 24, 'text-anchor': 'end' });
  label.textContent = `cool ${gas}`;
  group.append(label);

  if (heat) {
    // where the pointer is on the metal: solve P() for c, on a side face (d known) or a top face (a = L)
    group.addEventListener('pointermove', e => {
      const side = e.target.dataset?.side ?? e.target.dataset?.plate;
      if (side === undefined) { onHeight?.(e, null); return; }
      const at = new DOMPoint(e.clientX, e.clientY).matrixTransform(group.getScreenCTM().inverse());
      const x = (at.x - ox) / k, y = (at.y - oy) / k;
      let c = (0.90 * side - x) / 0.58;
      if (0.23 * side + 0.37 * c - y > g.L) c = (0.90 * (y + g.L) - 0.23 * x) / (0.90 * 0.37 + 0.23 * 0.58);
      onHeight?.(e, 'plate' in e.target.dataset ? Math.min(0, Math.max(-g.tBase, c)) : Math.min(g.b, Math.max(0, c)));
    });
    group.addEventListener('pointerleave', e => onHeight?.(e, null));
    return group;
  }

  const last = g.edge + (g.N - 1) * (g.S + g.t) + g.t;
  group.append(
    dimension(P(0, g.b, g.edge), P(g.L, g.b, g.edge), [-20, 0], `L = ${short(g.L, 2)}`, 'L'),
    dimension(P(g.L, back - source, 0), P(g.L, back - source, g.W), [0.2475 * 20, -0.9689 * 20], `W = ${short(g.W, 2)}`, 'W'),
    dimension(P(0, g.b, last), P(0, 0, last), [0.5378 * 18, 0.8431 * 18], `b = ${short(g.b, 2)}`, 'b'));
  return group;
}

// ── section seen from above ───────────────────────────────────────────────────
/** Base plate and fins. k: px per mm; yBase: height of the base surface on the page */
export function comb(g, x0, yBase, k, tones = STEEL) {
  const width = Math.min(0.9, Math.max(0.35, 0.5 * k * Math.min(g.t, g.S)));
  let d = '';
  for (let i = 0; i < g.N; i++) d += `M${x0 + (g.edge + i * (g.S + g.t)) * k} ${yBase}v${-g.b * k}h${g.t * k}v${g.b * k}`;
  return svg('g', {}, g.tBase ? svg('rect', { x: x0, y: yBase, width: g.W * k, height: g.tBase * k, fill: tones.base, stroke: tone(tones.base, -0.62), 'stroke-width': width }) : '',
    svg('path', { d, fill: tones.fins, stroke: tone(tones.fins, -0.62), 'stroke-width': width, 'stroke-linejoin': 'round' }));
}

function section(g, box, tones) {
  const group = svg('g');
  const stack = (g.tim ? 5 : 0) + (g.component ? 22 : 6);
  const k = Math.min(box.w / g.W, (box.h - stack - 26) / (g.b + g.tBase));
  const W = g.W * k, x0 = box.x + (box.w - W) / 2, tb = g.tBase * k, b = g.b * k;
  const yBack = box.y + (box.h - stack - 26 + (g.b + g.tBase) * k) / 2, yBase = yBack - tb, yTip = yBase - b;
  group.append(comb(g, x0, yBase, k, tones));
  let y = yBack;
  if (g.tim) { group.append(svg('rect', { x: x0, y, width: W, height: 5, class: 'tim' })); y += 5; }
  if (g.component) {
    group.append(svg('rect', { x: x0, y, width: W, height: 22, class: 'component' }));
    if (W > 90) {
      const text = svg('text', { x: x0 + W / 2, y: y + 11, class: 'inner', 'text-anchor': 'middle', 'dominant-baseline': 'central' });
      text.textContent = 'component'; group.append(text);
    }
    y += 22;
  } else { group.append(svg('rect', { x: x0, y, width: W, height: 6, class: 'source' })); y += 6; }
  group.append(dimension([x0, y], [x0 + W, y], [0, 18], `W = ${short(g.W, 2)}`, 'W'));
  group.append(dimension([x0 + W, yTip], [x0 + W, yBase], [16, 0], `b = ${short(g.b, 2)}`, 'b'));
  return group;
}

// ── one channel, enlarged ─────────────────────────────────────────────────────
/** What the enlarged channel shows on each side of the fins, and its whole width [mm] */
const extent = g => {
  const many = g.N > 1, side = many ? Math.min(0.45 * g.S, 2.5 * g.t) : 2.5 * g.t;
  return [side, 2 * side + (many ? 2 * g.t + g.S : g.t)];
};
/** Scale of the enlarged channel in a box of this width [px per mm] */
export const channelScale = (g, width) => width / extent(g)[1];

/** live: a click on a dimension changes it, and the plate thickness has one as well */
export function channel(g, box, live = true, tones = STEEL) {
  const group = svg('g');
  const many = g.N > 1, [side] = extent(g), k = channelScale(g, box.w);
  const plate = Math.min(g.tBase * k, 26), cutPlate = g.tBase * k > 26;
  const room = box.h - plate - 44, height = Math.min(g.b * k, room), cutFin = g.b * k > room;
  const yBack = box.y + box.h - (cutPlate ? 4 : 0), yBase = yBack - plate, yTip = yBase - height;
  const wave = (xa, xb, y) => {
    const n = Math.max(2, 2 * Math.round(Math.abs(xb - xa) / 14)), step = (xb - xa) / n;
    return Array.from({ length: n }, (_, i) => `q${step / 2} ${i % 2 ? 5 : -5} ${step} 0`).join('');
  };
  const fins = [box.x + side * k, ...(many ? [box.x + (side + g.t + g.S) * k] : [])], w = g.t * k;
  if (plate) group.append(svg('path', { d: `M${box.x} ${yBase}H${box.x + box.w}V${yBack}` + (cutPlate ? wave(box.x + box.w, box.x, yBack) : `H${box.x}`) + 'Z', fill: tones.base, stroke: tone(tones.base, -0.62) }));
  group.append(svg('path', { d: fins.map(x => `M${x} ${yBase}V${yTip}` + (cutFin ? wave(x, x + w, yTip) : `H${x + w}`) + `V${yBase}`).join(''), fill: tones.fins, stroke: tone(tones.fins, -0.62), 'stroke-linejoin': 'round' }));
  group.append(dimension([fins[0], yTip], [fins[0] + w, yTip], [0, -20], `t = ${short(g.t)}`, live && 't', { from: cutFin ? 7 : 3, side: many ? 1 : -1, right: box.right }));
  if (many && height > 40) {
    const y = yBase - 0.42 * height;
    group.append(dimension([fins[0] + w, y], [fins[1], y], [0, 0.01], `S = ${short(g.S)}`, live && 'S', { over: true, right: box.right }));
  } else if (many) {                                    // short fins: above them, over the thickness
    group.append(dimension([fins[0] + w, yTip], [fins[1], yTip], [0, -40], `S = ${short(g.S)}`, live && 'S', { over: true, right: box.right }));
  }
  if (g.tBase && live) group.append(dimension([box.x, yBase], [box.x, yBack], [-12, 0], `t_base = ${short(g.tBase, 2)}`, 'tBase'));
  return group;
}

export function words(x, y, text, attributes = { class: 'caption' }) {
  const node = svg('text', { x, y, ...attributes });
  node.textContent = text;
  return node;
}

/** The live drawing of tab 1 as one SVG, for a browser without 3D. */
export function drawing(g, { gas, active, onPick, tones }) {
  const root = svg('svg', { viewBox: '0 0 620 646', class: 'sheet', role: 'img',
    'aria-label': `Heat sink with ${g.N} fins: L ${short(g.L)}, W ${short(g.W)}, b ${short(g.b)}, t ${short(g.t)}, S ${short(g.S)} mm` });
  root.append(wholeSink(g, { x: 88, y: 38, w: 466, h: 346 }, { gas, tones }));
  root.append(words(20, 456, 'Section from above'), section(g, { x: 28, y: 464, w: 296, h: 172 }, tones));
  root.append(words(436, 456, 'One channel'), channel(g, { x: 448, y: 464, w: 150, h: 168 }, true, tones));
  for (const node of root.querySelectorAll('.dim')) {
    if (node.dataset.key === active) node.classList.add('on');
    node.addEventListener('click', () => onPick(node.dataset.key));
    node.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPick(node.dataset.key); } });
  }
  return root;
}

/** Scale of the temperature map. texts: the temperatures at even steps from cool to hot [°C] */
export function colourBar(texts) {
  const root = svg('svg', { viewBox: '0 0 460 38', class: 'colour-bar', role: 'img', 'aria-label': `Colours from ${texts[0]} to ${texts.at(-1)} degrees Celsius` });
  const grad = svg('linearGradient', { id: 'scale' });
  for (let i = 0; i <= 10; i++) grad.append(svg('stop', { offset: i / 10, 'stop-color': heatColour(i / 10) }));
  root.append(svg('defs', {}, grad), svg('rect', { x: 30, y: 2, width: 400, height: 12, fill: 'url(#scale)' }));
  texts.forEach((t, i) => {
    const x = 30 + 400 * i / (texts.length - 1);
    root.append(svg('line', { x1: x, x2: x, y1: 14, y2: 18, stroke: '#5b6671' }), words(x, 32, t, { 'text-anchor': 'middle' }));
  });
  return root;
}
