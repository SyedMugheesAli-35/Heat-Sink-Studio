// The 3D views of the page. Stage is the large view that you turn, zoom and cut; Still is a
// close-up with a fixed camera. Both show a Model: the design, which glides from one state to the
// next. studio.js draws the pictures; dimension lines and labels lie above them as SVG.
import { Studio, camera, partsOf, layersOf, add, unit, cross, dot } from './studio.js';
import { svg, dimension, finCount, short } from './drawing.js';
import { heatColour } from './looks.js';
import { h } from './charts.js';

// ── the renderer, shared by all views ─────────────────────────────────────────
let studio = null, trouble = null, usable = false;
/** Start the renderer. Returns false if this browser cannot draw in 3D. */
export function has3D() {
  if (studio || trouble) return !trouble;
  try {
    studio = new Studio();
    studio.ready.then(() => { usable = true; refreshAll(); waiting.splice(0).forEach(f => f()); }, e => { trouble = e.message; onTrouble(); });
    studio.onRestored = () => { clearTimeout(gone); balls.clear(); refreshAll(); };
    studio.onLost = () => { gone = setTimeout(() => { trouble = 'The graphics card does not come back.'; usable = false; onTrouble(); }, 5000); };      // then line drawings
  } catch (e) { trouble = e.message; }
  return !trouble;
}
let gone = 0;
let onTrouble = () => {};
/** f is called if the 3D view fails after the page has been built */
export const whenTrouble = f => { onTrouble = f; };
const waiting = [];
/** Run f as soon as the renderer can draw */
export const when3D = f => { if (usable) f(); else if (has3D()) waiting.push(f); };

const calm = matchMedia('(prefers-reduced-motion: reduce)');

// ── the loop ──────────────────────────────────────────────────────────────────
const views = new Set();
let asked = 0, turnOf = 0;
const wake = () => { asked ||= requestAnimationFrame(loop); };
const refreshAll = () => { for (const v of views) v.turn = 0; wake(); };
let price = 0;                                // milliseconds that one picture keeps the page busy
const slow = () => price > 45;
let detail = 1, late = 0, before = 0;         // sharpness while the part moves: it falls if a weak graphics card cannot keep up
function pace(now) {
  const gap = now - before; before = now;
  if (gap > 700) { late = 0; detail = Math.min(1, detail * 1.2); return; }                 // a new movement: try again a little sharper
  late = gap > 42 ? late + (gap > 120 ? 3 : 1) : Math.max(0, late - 0.5);
  if (late >= 5 && detail > 0.45) { detail *= 0.75; late = 0; }
}
let busy = 0;                                 // when the user last did something
for (const type of ['keydown', 'pointerdown', 'pointermove', 'wheel', 'scroll']) addEventListener(type, () => { busy = performance.now(); }, { capture: true, passive: true });
let later = 0;                                // timer for the next picture on a slow computer

function loop(now) {
  asked = 0;
  let again = false;
  const still = [];
  for (const v of views) {
    if (!v.canvas.isConnected) { studio.forget(v); views.delete(v); continue; }
    if (!v.seen || !usable || studio.away) continue;      // without the graphics card the last picture stays
    if (v.moves(now)) { if (!again) pace(now); v.turn = 0; v.paint(now); again = true; }
    else if (v.turn < v.most()) still.push(v);
  }
  if (still.length && (!slow() || still.some(v => v.turn < 2) || performance.now() - busy > 900)) {
    const v = still.find(x => slow() && x.turn < 2) ?? still[turnOf++ % still.length];      // one picture more for the average
    v.paint(now); v.turn++; again ||= !slow();
  }
  if (again) wake();
  else if (still.length) { clearTimeout(later); later = setTimeout(wake, 60 + price); }     // without a graphics card: in the pauses
}

/** A canvas that the renderer fills, with an SVG on top for lines and text */
class View {
  constructor() {
    this.canvas = h('canvas', { 'aria-hidden': 'true' }); this.paper = this.canvas.getContext('2d');
    this.marks = svg('svg', { class: 'marks' });
    this.pixels = [0, 0]; this.width = this.height = 0; this.turn = 0; this.seen = false; this.targets = null; this.detail = 1;
    this.node = h('div', { class: 'view' }, this.canvas, this.marks);
    new ResizeObserver(() => this.measure()).observe(this.node);
    new IntersectionObserver(entries => { this.seen = entries.at(-1).isIntersecting; if (this.seen) this.refresh(); }).observe(this.node);
  }
  measure() {
    const { width, height } = this.node.getBoundingClientRect();
    if (!width || !height) return;
    this.width = width; this.height = height; this.marks.setAttribute('viewBox', `0 0 ${width} ${height}`);
    this.fresh = true; this.refresh();
  }
  /** Size of the canvas; fewer pixels while a slow computer moves the part */
  scale(moving) {
    const sharp = Math.min(devicePixelRatio || 1, 2, Math.sqrt(3.2e6 / (this.width * this.height))), k = !moving ? sharp : slow() ? Math.max(0.4, 0.6 * Math.min(1, 45 / price) + 0.3) * sharp : detail * sharp;
    const w = Math.max(1, Math.round(this.width * k)), hh = Math.max(1, Math.round(this.height * k));
    if (w !== this.canvas.width || hh !== this.canvas.height) { this.canvas.width = w; this.canvas.height = hh; this.pixels = [w, hh]; }
  }
  refresh() { this.turn = 0; views.add(this); wake(); }
  most() { return slow() ? 12 : 24; }
  draw(scene) {
    const start = performance.now(); studio.draw(this, scene, this.turn);
    const took = performance.now() - start; price = price ? 0.8 * price + 0.2 * took : took;
  }
}

// ── the design on show ────────────────────────────────────────────────────────
const blend = (a, b, k) => typeof b === 'number' ? (typeof a === 'number' ? a + (b - a) * k : b) : Array.isArray(b) ? b.map((x, i) => blend(a?.[i], x, k)) : b && typeof b === 'object' ? Object.fromEntries(Object.entries(b).map(([n, x]) => [n, blend(a?.[n], x, k)])) : b;
const GLIDE = 420;                            // ms from one state to the next

/** state: {g, looks, heat, cut, explode, component}. g: geometryOf(), lengths in mm. */
export class Model {
  constructor() { this.to = this.from = this.now = null; this.start = 0; }
  set(change) {
    const next = { heat: 0, cut: 1, explode: 0, ...this.to, ...change };
    const text = JSON.stringify(next); if (text === this.text) return;
    this.text = text; this.from = this.now ?? next; this.to = next; this.start = performance.now();
    if (calm.matches || !this.now) this.start -= 2 * GLIDE;
    this.done = false; wake();
  }
  /** The state at this moment. The number of fins follows from the lengths at every step. */
  at(now) {
    if (!this.done) {
      const x = Math.min(1, Math.max(0, (now - this.start) / GLIDE)), k = 1 - (1 - x) ** 3;
      this.now = x >= 1 ? this.to : blend(this.from, this.to, k); this.done = x >= 1;
      if (!this.done) { const g = this.now.g, N = finCount(g.W, g.S, g.t); this.now.g = { ...g, N, edge: Math.max(0, (g.W - N * g.t - (N - 1) * g.S) / 2), component: this.to.g.component }; }
      this.count = (this.count ?? 0) + 1;
    }
    return this.now;
  }
  get moving() { return !this.done; }
}

/** Colours for the temperature map: 512 steps from the back of the base plate to the fin tip */
export function mapColours(field, g) {
  const n = 512, out = new Uint8Array(4 * n), back = -(g.tBase || 0);
  for (let i = 0; i < n; i++) {
    const c = heatColour((field.at(back + (g.b - back) * i / (n - 1)) - field.low) / (field.high - field.low));
    out.set([1, 3, 5].map(j => parseInt(c.slice(j, j + 2), 16)), 4 * i); out[4 * i + 3] = 255;
  }
  return out;
}

// ── framing ───────────────────────────────────────────────────────────────────
const LENS = Math.tan(11 * Math.PI / 180);
const sizeOf = g => Math.cbrt(g.L * g.W * (g.b + g.tBase));
/** Where the arrows of the gas stand, measured from the base plate: under the fins, but never hidden behind deep ones */
export const inlet = g => Math.max(0.5 * g.b, g.b - 0.25 * sizeOf(g));
const boxOf = (x, y, z) => x.flatMap(a => y.flatMap(b => z.map(c => [a, b, c])));

/** Distance and sideways shift at which all points fit into the free part of the view [px] */
function framing(points, middle, from, up, lens, width, height, free) {
  const t = unit(from), r = unit(cross(up, t)), u = cross(t, r);
  const w = Math.max(60, width - free.left - free.right), k = Math.max(60, height - free.top - free.bottom), tx = lens * w / height, ty = lens * k / height;
  const P = points.map(p => add(p, middle, -1)).map(p => [dot(p, r), dot(p, u), dot(p, t)]);
  const span = (i, k1) => { const a = Math.max(...P.map(p => p[i] + k1 * p[2])), b = Math.min(...P.map(p => p[i] - k1 * p[2])); return [(a - b) / (2 * k1), (a + b) / 2]; };
  const [dx, cx] = span(0, tx), [dy, cy] = span(1, ty);
  return { distance: Math.max(dx, dy, 1e-3), pan: [cx, cy] };
}
const lookFrom = (az, el) => [Math.sin(el), Math.cos(el) * Math.cos(az), Math.cos(el) * Math.sin(az)];
const RAD = Math.PI / 180;
const VIEWS = { home: [32, 24], front: [0, 0], right: [90, 0], back: [180, 0], left: [-90, 0], top: [0, 89.4], under: [0, -89.4] };

const srgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
const BACKDROPS = {
  dark: { inner: srgb('#5d6c7d'), outer: srgb('#151c24'), gridColour: srgb('#9fb6cc'), grid: 0.34, shadow: 0.62, daylight: 0 },
  light: { inner: srgb('#ffffff'), outer: srgb('#ccd7e2'), gridColour: srgb('#7d93a8'), grid: 0.36, shadow: 0.26, daylight: 1 },
};
const gridStep = size => [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(s => s > size / 9) ?? 1000;

// ── lines and labels above the picture ────────────────────────────────────────
const line = (a, b, cls) => svg('line', { x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: cls });
const text = (x, y, string, attributes) => { const t = svg('text', { x, y, ...attributes }); t.textContent = string; return t; };
const middleOf = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];

/** An edge on the view: its ends, its length, the direction away from `inside`, and how far out it lies */
function onView(cam, [p, q], inside) {
  const a = cam.project(p), b = cam.project(q), dx = b[0] - a[0], dy = b[1] - a[1], run = Math.hypot(dx, dy) || 1e-6, m = [(a[0] + b[0]) / 2 - inside[0], (a[1] + b[1]) / 2 - inside[1]];
  const s = -dy * m[0] + dx * m[1] < 0 ? -1 : 1, n = [-s * dy / run, s * dx / run];
  return { a, b, run, n, out: n[0] * m[0] + n[1] * m[1] };
}
/** Dimension along the edge from p to q, on the side away from `inside` (a point on the view) */
function edgeDimension(cam, p, q, inside, off, label, key, options) {
  const { a, b, run, n } = onView(cam, [p, q], inside);
  return run < 14 ? null : dimension(a, b, [n[0] * off, n[1] * off], label, key, options);
}
/** The outermost of several parallel edges, if possible in the direction `towards`; null if the
 *  view looks along them, so that a dimension would mislead */
function outermost(cam, edges, inside, towards) {
  const seen = edges.map(e => ({ e, ...onView(cam, e, inside) })), reach = Math.max(...seen.map(x => x.out)), best = seen.reduce((x, y) => y.out + 0.35 * reach * (y.n[0] * towards[0] + y.n[1] * towards[1]) > x.out + 0.35 * reach * (x.n[0] * towards[0] + x.n[1] * towards[1]) ? y : x);
  const mm = Math.hypot(...add(best.e[1], best.e[0], -1)), side = cam.project(add(middleOf(...best.e), cam.right, mm)), middle = cam.project(middleOf(...best.e));
  return best.run < 0.30 * Math.abs(side[0] - middle[0]) ? null : best.e;
}

/** Label with a line to the point that it names. key: what a click on it opens */
function tag(anchor, at, title, note, { key, cls = '', width = 1e4 } = {}) {
  const w = Math.max(title.length * 7.4, (note?.length ?? 0) * 6.3) + 20, tall = note ? 40 : 25, x = Math.min(Math.max(at[0] - w / 2, 6), width - w - 6), y = at[1] - tall / 2;
  const g = svg('g', { class: `tag ${cls} ${key ? 'live' : ''}`, ...(key ? { 'data-key': key, tabindex: 0, role: 'button', 'aria-label': `${title}. Change this value.` } : {}) });
  const nearest = [Math.min(Math.max(anchor[0], x + 8), x + w - 8), anchor[1] > at[1] ? y + tall : y];
  g.append(line(nearest, anchor, 'stem'), svg('circle', { cx: anchor[0], cy: anchor[1], r: 2.6, class: 'stem-end' }), svg('rect', { x, y, width: w, height: tall, rx: 4 }), text(x + w / 2, y + (note ? 14 : 13), title, { class: 'title', 'text-anchor': 'middle', 'dominant-baseline': 'central' }));
  if (note) g.append(text(x + w / 2, y + 29, note, { class: 'note', 'text-anchor': 'middle', 'dominant-baseline': 'central' }));
  return g;
}

// ── the large view ────────────────────────────────────────────────────────────
const icon = d => svg('svg', { viewBox: '0 0 24 24', class: 'icon', 'aria-hidden': 'true' }, ...[].concat(d).map(x => svg('path', { d: x })));
const TOOLS = {
  heat: ['Heat map', 'Colour by temperature or by material', ['M10 5a2 2 0 0 1 4 0v8.5a4 4 0 1 1-4 0z', 'M12 9v7']],
  cut: ['Section', 'Cut the part half-way up', ['M4 9l8-4 8 4-8 4z', 'M4 13.5l8 4 8-4', 'M4 9v4.5M20 9v4.5']],
  explode: ['Explode', 'Take the layers apart', ['M4 6v12M9.5 6v12', 'M20 6v12', 'M12.5 12h4.5M15 9.8l2.2 2.2-2.2 2.2']],
  edges: ['Edges', 'Draw the edges', ['M4 8l8-4 8 4v8l-8 4-8-4z', 'M4 8l8 4 8-4M12 12v8']],
  sizes: ['Sizes', 'Show the dimensions', ['M4 7v10M20 7v10', 'M4 12h16M7 9.5L4.5 12 7 14.5M17 9.5l2.5 2.5-2.5 2.5']],
  air: ['Flow', 'Show which way the gas goes. The lines are not calculated.', ['M7 20c-2-3 2-5 0-8s2-5 0-8M12 20c-2-3 2-5 0-8s2-5 0-8M17 20c-2-3 2-5 0-8s2-5 0-8']],
  spin: ['Turn', 'Turn the part round', ['M19 12a7 7 0 1 1-2.2-5.1', 'M19.5 4v4h-4']],
  backdrop: ['Backdrop', 'Dark or light', ['M12 4a8 8 0 1 0 0 16z', 'M12 4a8 8 0 0 1 0 16']],
  save: ['Picture', 'Save this view as a picture', ['M4 8h3.5l1.5-2.5h6L16.5 8H20v11H4z', 'M12 16.5a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4']],
};

export class Stage extends View {
  /** tools: names from TOOLS; free: room for labels [px]; notes(stage, cam, g): further marks;
   *  onPick(key): a click on a dimension or label; onPoint(event, hit): the pointer is on the metal;
   *  wheel: the mouse wheel zooms (not on a page that scrolls); start: [azimuth, elevation] */
  constructor(model, { label = 'Heat sink in 3D', tools = [], free = {}, notes, onPick, onPoint, wheel = true, start = VIEWS.home, arrows = true, name = 'heat sink' } = {}) {
    super();
    Object.assign(this, { model, notes, onPick, onPoint, arrows, name, start, free: { left: 62, right: 66, top: 56, bottom: 88, ...free } });
    this.on = { sizes: true, edges: false, air: false, spin: false }; this.lit = keep('backdrop') === 'light' ? 'light' : 'dark';
    this.cam = { az: start[0] * RAD, el: start[1] * RAD, distance: 0, pan: [0, 0], off: [0, 0] }; this.goal = null; this.zoom = 1; this.shift = [0, 0]; this.clock = 0; this.last = 0;
    this.cube = cube((az, el) => this.turnTo(az, el));
    this.bar = h('div', { class: 'tools', role: 'toolbar', 'aria-label': 'View' }, tools.map(t => this.button(t)));
    this.scaleNote = h('p', { class: 'grid-note' });
    this.corner = h('div', { class: 'legend-3d' });
    this.node.classList.add('stage'); this.node.tabIndex = 0; this.node.setAttribute('role', 'application'); this.node.setAttribute('aria-label', `${label}. Arrow keys turn it, plus and minus zoom, Home resets the view.`);
    this.node.append(this.corner, this.cube.node, this.bar, this.scaleNote, h('p', { class: 'wait' }, 'Preparing the 3D view'));
    this.backdrop(this.lit); this.listen(wheel);
    when3D(() => this.node.classList.add('ready'));
  }
  button(t) {
    const [name, title, d] = TOOLS[t], act = { cut: () => this.model.set({ cut: this.model.to.cut < 1 ? 1 : 0.5 }), explode: () => { const apart = !this.model.to.explode; this.model.set({ explode: apart ? 1 : 0 }); this.turnTo(...(apart ? [62, 20] : this.start)); }, backdrop: () => this.backdrop(this.lit === 'dark' ? 'light' : 'dark'), save: () => this.save(), heat: () => this.heat() }[t] ?? (() => { this.on[t] = !this.on[t]; });
    const b = h('button', { type: 'button', title, 'data-tool': t, 'aria-pressed': t === 'save' || t === 'backdrop' ? null : String(!!this.on[t]), onclick: () => { act(); this.press(); this.refresh(); } }, icon(d), h('span', {}, name));
    return b;
  }
  press() {
    const state = { ...this.on, cut: (this.model.to?.cut ?? 1) < 1, explode: !!this.model.to?.explode };
    for (const b of this.bar.children) if (b.hasAttribute('aria-pressed')) b.setAttribute('aria-pressed', String(!!state[b.dataset.tool]));
  }
  backdrop(name) { this.lit = name; keep('backdrop', name); this.node.classList.toggle('light', name === 'light'); this.refresh(); }

  // ---- camera ----
  /** The same framing for a picture that is not a stage: {target, distance} */
  static fit(points, middle, from, up, w, k, free) {
    const f = framing(points, middle, from, up, LENS, w, k, free), t = unit(from), r = unit(cross(up, t));
    return { distance: f.distance, target: add(add(middle, r, f.pan[0]), cross(t, r), f.pan[1]) };
  }
  points(g) {
    const layers = layersOf(g), gap = 0.55 * sizeOf(g) * (this.model.to?.explode ?? 0), u = sizeOf(g);
    const back = layers.at(-1).from - 0.8 * gap * (layers.length - (layers.at(-1).name === 'component' ? 1 : 0)), front = g.b + (g.tBase ? 0.8 * gap : 0);
    return [...boxOf([0, g.L], [back, front], [0, g.W]), ...(this.arrows ? boxOf([-0.36 * u], [inlet(g)], [0.2 * g.W, 0.8 * g.W]) : []), ...(this.reachOut?.(g) ?? [])];
  }
  middle(g) { return [g.L / 2, (g.b - g.tBase) / 2, g.W / 2]; }
  /** Fit the part into the view, seen from the present direction or from [azimuth, elevation] in degrees */
  frame(az = this.goal ? this.goal.az / RAD : this.start[0], el = this.goal ? this.goal.el / RAD : this.start[1], { jump = false, reset = false } = {}) {
    const g = this.model.to?.g; if (!g || !this.width) return;
    const a = az * RAD, e = Math.max(-89.4, Math.min(89.4, el)) * RAD, room = { ...this.room() };
    if (reset) { this.zoom = 1; this.shift = [0, 0]; }
    for (let i = 0; i < 6; i++) {
      const f = framing(this.points(g), this.middle(g), lookFrom(a, e), [1, 0, 0], LENS, this.width, this.height, room);
      this.goal = { az: a, el: e, distance: f.distance, pan: f.pan, off: [(room.left - room.right) / 2, (room.top - room.bottom) / 2] };
      if (!this.widen(room, this.view(g, this.width, this.height, this.goal, 1, [0, 0]), g)) break;
    }
    if (jump || calm.matches || !this.cam.distance) this.cam = { ...this.goal, pan: [...this.goal.pan], off: [...this.goal.off] };
    this.refresh();
  }
  /** Room for labels around the part; the names of the layers need more of it at the top */
  room() { return this.model.to?.explode ? { ...this.free, left: 40, right: 40, top: Math.min(150, 0.3 * this.height), bottom: 74 } : this.height < 430 ? { ...this.free, top: 0.8 * this.free.top, bottom: this.free.bottom - 22 } : this.free; }
  /** More room at the left or at the top if a dimension would leave the view, or run under the names
   *  of the materials or the cube. Returns true if the part has to be fitted again. */
  widen(room, cam, g) {
    if (!this.on.sizes || this.model.to.explode) return false;
    const { inside, L, W } = this.edgesOf(cam, g), before = room.left + room.top;
    if (L && onView(cam, L, inside).run < 70) room.left = Math.max(room.left, 48 + 7 * `L = ${short(g.L, 2)}`.length);      // too short: the text stands beside it
    if (W) {
      const { a, b, n } = onView(cam, W, inside), [p, q] = [a, b].map(e => [e[0] + 26 * n[0], e[1] + 26 * n[1]]).sort((s, t) => s[0] - t[0]);
      for (const box of [this.corner, this.cube.node]) {
        const from = Math.max(p[0] - 6, box.offsetLeft - 10), to = Math.min(q[0] + 6, box.offsetLeft + box.offsetWidth + 10); if (!box.offsetWidth || from >= to) continue;
        const y = x => p[1] + (q[1] - p[1]) * (x - p[0]) / Math.max(1, q[0] - p[0]), top = Math.min(y(from), y(to)), over = box.offsetTop + box.offsetHeight + 12 - top;
        if (over > 1) room.top = Math.min(0.42 * this.height, room.top + 1.3 * over);
      }
    }
    return room.left + room.top > before + 1;
  }
  turnTo(az, el) {
    const now = this.cam.az / RAD, near = az + 360 * Math.round((now - az) / 360);      // the short way round
    this.on.spin = false; this.press(); this.frame(near, el, { reset: true });
  }
  measure() { const first = !this.width; super.measure(); this.frame(undefined, undefined, { jump: first }); }
  view(g, w = this.width, k = this.height, { az, el, distance, pan, off } = this.cam, zoom = this.zoom, shift = this.shift) {
    const from = lookFrom(az, el), t = unit(from), r = unit(cross([1, 0, 0], t)), u = cross(t, r), d = distance * zoom;
    const target = add(add(this.middle(g), r, pan[0] + shift[0]), u, pan[1] + shift[1]), size = Math.hypot(g.L, g.W, g.b + g.tBase) + 3 * sizeOf(g);
    return camera({ target, from, distance: d, lens: LENS, width: w, height: k, shift: [off[0] * w / this.width, off[1] * k / this.height], near: Math.max(0.04 * d, d - 1.4 * size), far: d + 5 * size });
  }
  moves(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - this.last) / 1000)); this.last = now;
    if (!this.model.to || !this.width) return false;
    if (!this.goal) this.frame(undefined, undefined, { jump: true });
    const c = this.cam, q = this.goal, k = 1 - Math.exp(-dt / 0.085);
    if (this.on.spin && !this.held) { q.az += 0.30 * dt; c.az += 0.30 * dt; }
    const gap = Math.abs(q.az - c.az) + Math.abs(q.el - c.el) + Math.abs(q.distance / c.distance - 1) + (Math.abs(q.pan[0] - c.pan[0]) + Math.abs(q.pan[1] - c.pan[1])) / q.distance + (Math.abs(q.off[0] - c.off[0]) + Math.abs(q.off[1] - c.off[1])) / this.height;
    if (gap > 1e-4) { for (const n of ['az', 'el', 'distance']) c[n] += (q[n] - c[n]) * k; for (const n of ['pan', 'off']) c[n] = c[n].map((x, i) => x + (q[n][i] - x) * k); }
    else if (gap > 0) this.cam = { ...q, pan: [...q.pan], off: [...q.off] };
    const moving = this.model.moving || this.model.count !== this.drawn; this.model.at(now); this.drawn = this.model.count;
    if (this.on.air) { this.clock += dt; if (now - (this.streaked ?? 0) > 30) this.streaked = now; }
    return moving || gap > 1e-4 || this.on.spin || this.on.air || !!this.held;
  }

  // ---- picture ----
  scene(cam, state) {
    const { g, looks } = state, u = sizeOf(g), b = BACKDROPS[this.lit], step = gridStep(Math.max(g.L, g.W)), layers = layersOf(g), gap = 0.8 * 0.55 * u * state.explode;
    const scene = { g, looks, cam, cutAt: state.cut, hatch: state.cut < 0.999 ? 1 : 0, grain: this.grain(cam, g), parts: partsOf(g, looks, state), heat: state.heat, colours: this.model.to.colours, edges: this.on.edges ? 0.8 : 0, daylight: b.daylight, glow: state.glow ?? 0.12,
      backdrop: { ...b, floor: -0.62 * u, spacing: step, box: [layers.at(-1).from - gap * layers.length, g.b + (g.tBase ? gap : 0), 0, g.W], reach: 0.62 * Math.hypot(g.L, g.W, g.b), pool: [0.02, 0.06] },
      arrows: { up: [], out: [] } };
    if (this.arrows && state.explode < 0.3) {
      const r = Math.min(0.052 * u, 0.09 * g.W), blue = this.lit === 'light' ? [0.02, 0.20, 0.62] : [0.03, 0.30, 0.85], wide = g.W <= 6 * r ? [0.5] : g.N === 1 ? [0.2, 0.8] : [0.2, 0.5, 0.8];
      scene.arrows.up = wide.map(f => ({ low: [-0.34 * u, inlet(g) - r, f * g.W - r], high: [-0.09 * u, inlet(g) + r, f * g.W + r], mirror: [0.045, 0.045, 0.05, 0.28], paint: [...blue, 0], info: [4, 0, 0, 0] }));
    }
    this.extra?.(scene, state, u);
    if (this.on.air) scene.streaks = this.streaks(g, u, state);
    this.scaleNote.textContent = `Floor grid ${short(step)} mm`;
    return scene;
  }
  /** Hatch lines about 7 px apart */
  grain(cam, g) { const a = cam.project([g.L / 2, 0, g.W / 2]), b = cam.project(add([g.L / 2, 0, g.W / 2], cam.right)); return 7 / Math.max(0.05, Math.hypot(b[0] - a[0], b[1] - a[1])); }
  streaks(g, u) {
    const key = [g.N, g.S, g.b, g.W].join();
    if (this.seedKey !== key) {                 // some streaks for every channel, spread evenly
      const gaps = Math.max(1, g.N - 1), n = Math.min(420, Math.max(60, gaps * 9)), seeds = new Float32Array(4 * n), part = (i, k) => (i * k) % 1;
      for (let i = 0; i < n; i++) {
        const c = Math.floor(part(i + 0.5, 0.61803399) * gaps), z = g.N > 1 ? g.edge + g.t + c * (g.S + g.t) + g.S * (0.3 + 0.4 * part(i + 1, 0.754877666)) : g.W * part(i + 1, 0.754877666);
        seeds.set([g.b * (0.10 + 0.95 * part(i + 1, 0.569840291)), z, part(i + 1, 0.437016024), 0.32 + 0.16 * part(i + 1, 0.823)], 4 * i);
      }
      this.seeds = seeds; this.seedKey = key;
    }
    return { seeds: this.seeds, clock: this.clock * 0.9, course: [-0.40 * u, g.L + 0.42 * u, 0.30 * u, Math.min(0.55 * g.S, 0.022 * u)], cool: [0.30, 0.68, 1.0], hot: [1.0, 0.50, 0.22], strength: this.lit === 'light' ? 0.75 : 0.62 };
  }
  paint(now) {
    if (!this.width) return;
    const state = this.model.at(now), moving = this.turn === 0;
    this.scale(moving && this.busy()); const cam = this.view(state.g); cam.width = this.width; cam.height = this.height;
    this.draw(this.scene(cam, state));
    if (moving || this.fresh) { this.annotate(cam, state); this.cube.turn(cam); this.fresh = false; }
    this.seenFrom = cam;
  }
  busy() { return this.model.moving || this.on.spin || this.on.air || !!this.held || Math.abs(this.goal.az - this.cam.az) + Math.abs(this.goal.el - this.cam.el) > 1e-3; }

  // ---- lines and labels ----
  annotate(cam, state) {
    const { g } = state, focus = document.activeElement?.closest?.('.marks') === this.marks ? document.activeElement.dataset.key : null;
    const nodes = [];
    if (state.cut < 0.999) nodes.push(...this.ghost(cam, g, state.cut));
    if (this.on.sizes && state.explode < 0.02) nodes.push(...this.sizes(cam, g));
    if (state.explode > 0.6) nodes.push(...this.layerTags(cam, g, state));
    if (this.arrows && this.gas && state.explode < 0.3 && Math.abs(cam.towards[0]) < 0.9) nodes.push(...this.gasLabel(cam, g));
    nodes.push(...(this.notes?.(this, cam, g, state) ?? []));
    this.marks.replaceChildren(...nodes.filter(Boolean));
    for (const n of this.marks.querySelectorAll('[data-key]')) { if (n.dataset.key === this.active) n.classList.add('on'); if (n.dataset.key === focus) n.focus({ preventScroll: true }); }
  }
  highlight(key) { this.active = key; for (const n of this.marks.querySelectorAll('[data-key]')) n.classList.toggle('on', n.dataset.key === key); }
  /** The edges that carry the dimensions in this view */
  edgesOf(cam, g) {
    const inside = cam.project(this.middle(g)), last = g.edge + (g.N - 1) * (g.S + g.t) + g.t, back = layersOf(g).at(-1).from;
    const L = outermost(cam, [[g.b, g.edge], [g.b, last], [-g.tBase, 0], [-g.tBase, g.W]].map(([y, z]) => [[0, y, z], [g.L, y, z]]), inside, [-1, 0]);
    const W = outermost(cam, [0, g.L].map(x => [[x, back, 0], [x, back, g.W]]), inside, [0, -1]);
    const b = outermost(cam, [0, g.L].flatMap(x => [g.edge, last].map(z => [[x, g.b, z], [x, 0, z]])), inside, [0, W ? 1 : -1]);      // above if there is room
    return { inside, L, W, b };
  }
  sizes(cam, g) {
    const { inside, L, W, b } = this.edgesOf(cam, g), live = !!this.onPick, options = { right: this.width - 6 };
    return [L && edgeDimension(cam, ...L, inside, 26, `L = ${short(g.L, 2)}`, live && 'L', options), W && edgeDimension(cam, ...W, inside, 24, `W = ${short(g.W, 2)}`, live && 'W', options),
      b && edgeDimension(cam, ...b, inside, 22, `b = ${short(g.b, 2)}`, live && 'b', options)];
  }
  ghost(cam, g, cut) {                          // outline of the part that the section has removed
    const P = (x, y, z) => cam.project([x, y, z]), x0 = g.L * cut, out = [];
    for (const [y0, y1, z0, z1] of [[-g.tBase, 0, 0, g.W], [0, g.b, g.edge, g.W - g.edge]]) {
      const c = [[y0, z0], [y0, z1], [y1, z1], [y1, z0]];
      c.forEach(([y, z], i) => { const [v, w] = c[(i + 1) % 4]; out.push(line(P(g.L, y, z), P(g.L, v, w), 'ghost'), line(P(x0, y, z), P(g.L, y, z), 'ghost')); });
    }
    return out;
  }
  gasLabel(cam, g) {
    const u = sizeOf(g), r = Math.min(0.052 * u, 0.09 * g.W), left = (g.W > 6 * r ? [0.2, 0.8] : [0.5]).map(f => cam.project(add([-0.215 * u, inlet(g), f * g.W], cam.right, -1.5 * r))).reduce((p, q) => q[0] < p[0] ? q : p);
    return [text(left[0] - 5, left[1], `cool ${this.gas}`, { class: 'air-label', 'text-anchor': 'end', 'dominant-baseline': 'central' })];
  }
  /** Names of the layers when they are taken apart */
  layerTags(cam, g, state) {
    const names = this.names?.(g) ?? {}, seen = new Map();
    for (const p of partsOf(g, state.looks, { explode: state.explode })) {
      const kind = p.info[0] === 0 ? 'fins' : p.info[0] === 1 ? 'base' : null;
      if (kind && !seen.has(kind)) seen.set(kind, [(p.low[1] + p.high[1]) / 2 + p.move]);
    }
    const u = 0.8 * 0.55 * sizeOf(g) * state.explode;
    layersOf(g).forEach(({ name, from, to }, i) => { if (name !== 'lid') seen.set(name, [(from + to) / 2 - u * (name === 'component' ? i : i + 1)]); });
    const tags = [...seen].filter(([n]) => names[n]).map(([n, [y]]) => { const p = cam.project([g.L * state.cut, y, g.W / 2]); return { n, p }; }).sort((a, b) => a.p[0] - b.p[0]);
    // from left to right, each label in the lowest row that is still free
    const top = Math.min(...tags.map(t => t.p[1])), ends = [];
    return tags.map(({ n, p }) => {
      const [title, note, key] = names[n], w = Math.max(title.length * 7.4, (note?.length ?? 0) * 6.3) + 20, x = Math.min(Math.max(p[0], w / 2 + 6), this.width - w / 2 - 6);
      let row = 0; while (ends[row] > x - w / 2 - 8) row++; ends[row] = x + w / 2;
      return tag(p, [x, Math.max(28, top - 34 - 46 * row)], title, note, { key: this.onPick && key, width: this.width });
    }).reverse();
  }

  // ---- hands ----
  listen(wheel) {
    const n = this.node, fingers = new Map(), surface = e => !e.target.closest?.('button, [data-key], .tools, .cube');
    n.addEventListener('pointerdown', e => {
      if (!surface(e) || e.button > 2) return;
      n.focus({ preventScroll: true }); n.setPointerCapture(e.pointerId); fingers.set(e.pointerId, [e.clientX, e.clientY]);
      this.held = { shift: e.shiftKey || e.button > 0 }; this.on.spin = false; this.press(); n.classList.add('held'); this.onPoint?.(e, null); wake();
    });
    n.addEventListener('pointermove', e => {
      const before = fingers.get(e.pointerId);
      if (!before) { if (this.onPoint && e.pointerType !== 'touch') this.onPoint(e, surface(e) ? this.hit(e) : null); return; }
      const dx = e.clientX - before[0], dy = e.clientY - before[1];
      if (fingers.size === 2) {
        const other = [...fingers].find(([id]) => id !== e.pointerId)[1], was = Math.hypot(before[0] - other[0], before[1] - other[1]), is = Math.hypot(e.clientX - other[0], e.clientY - other[1]);
        this.nearer(was / Math.max(20, is)); this.slide(dx / 2, dy / 2);
      } else if (this.held?.shift) this.slide(dx, dy);
      else { const c = this.goal; c.az -= dx * 0.0075; c.el = Math.max(-89.4 * RAD, Math.min(89.4 * RAD, c.el + dy * 0.0075)); }
      fingers.set(e.pointerId, [e.clientX, e.clientY]); wake();
    });
    const leave = e => { fingers.delete(e.pointerId); if (!fingers.size) { this.held = null; n.classList.remove('held'); this.refresh(); } };
    n.addEventListener('pointerup', leave); n.addEventListener('pointercancel', leave);
    n.addEventListener('pointerleave', e => { if (!fingers.size) this.onPoint?.(e, null); });
    n.addEventListener('contextmenu', e => { if (surface(e)) e.preventDefault(); });
    n.addEventListener('dblclick', e => { if (surface(e)) this.turnTo(...this.start); });
    n.addEventListener('wheel', e => { if (!wheel && !e.ctrlKey && !e.metaKey) return; e.preventDefault(); this.nearer(Math.exp(Math.max(-60, Math.min(60, e.deltaY * (e.deltaMode ? 30 : 1))) * 0.0022)); this.refresh(); }, { passive: false });
    n.addEventListener('keydown', e => {
      if (e.target !== n || e.altKey || e.ctrlKey || e.metaKey) return;
      const c = this.goal, turn = { ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, 8], ArrowDown: [0, -8] }[e.key];
      if (turn) { c.az += turn[0] * RAD; c.el = Math.max(-89.4 * RAD, Math.min(89.4 * RAD, c.el + turn[1] * RAD)); }
      else if (e.key === '+' || e.key === '=') this.nearer(0.88); else if (e.key === '-') this.nearer(1.14); else if (e.key === 'Home' || e.key === '0') this.turnTo(...this.start); else return;
      e.preventDefault(); this.refresh();
    });
    const pick = e => { const key = e.target.closest?.('[data-key]')?.dataset.key; if (key && this.onPick && (e.type === 'click' || e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); this.onPick(key); } };
    this.marks.addEventListener('click', pick); this.marks.addEventListener('keydown', pick);
  }
  nearer(k) { this.zoom = Math.max(0.12, Math.min(3, this.zoom * k)); }
  slide(dx, dy) { const mm = 2 * LENS * this.cam.distance * this.zoom / this.height; this.shift = [this.shift[0] - dx * mm, this.shift[1] + dy * mm]; }
  /** What the pointer is on: {kind, at} with the place on the part in mm, or null */
  hit(e) {
    const cam = this.seenFrom, state = this.model.now; if (!cam || !state) return null;
    const box = this.node.getBoundingClientRect(), { from, along } = cam.ray(e.clientX - box.left, e.clientY - box.top);
    let best = null;
    for (const p of partsOf(state.g, state.looks, state)) {
      let near = -Infinity, far = Infinity;
      for (let i = 0; i < 3; i++) { const o = from[i] - (i === 1 ? p.move : 0), d = along[i] || 1e-12, a = (p.low[i] - o) / d, b = (p.high[i] - o) / d; near = Math.max(near, Math.min(a, b)); far = Math.min(far, Math.max(a, b)); }
      if (near <= far && far > 0 && (!best || near < best.t)) best = { t: near, kind: p.info[0], at: add(add(from, along, near), [0, -p.move, 0]) };
    }
    return best;
  }

  /** Save the view with its labels, twice as large as on the screen */
  save() {
    const state = this.model.at(performance.now()), k = Math.max(1, Math.min(3, 2400 / this.width)), w = Math.round(this.width * k), hh = Math.round(this.height * k);
    const canvas = h('canvas', { width: w, height: hh }), copy = { pixels: [w, hh], paper: canvas.getContext('2d'), targets: null }, cam = this.view(state.g);
    const scene = this.scene(cam, state); for (let i = 0; i < 16; i++) studio.draw(copy, scene, i); studio.forget(copy);
    const marks = this.marks.cloneNode(true), from = this.marks.querySelectorAll('*'), look = ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'stroke-linejoin', 'opacity', 'font-size', 'font-weight', 'font-family', 'font-style', 'paint-order'];
    marks.querySelectorAll('*').forEach((n, i) => { const c = getComputedStyle(from[i]); n.setAttribute('style', look.map(p => `${p}:${c.getPropertyValue(p)}`).join(';')); });
    marks.setAttribute('width', w); marks.setAttribute('height', hh); marks.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    const image = new Image(); image.onload = () => { copy.paper.globalCompositeOperation = 'source-over'; copy.paper.drawImage(image, 0, 0, w, hh);
      canvas.toBlob(file => { const href = URL.createObjectURL(file); h('a', { href, download: `${this.name}.png` }).click(); setTimeout(() => URL.revokeObjectURL(href), 60000); }, 'image/png'); };
    image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(marks));
  }
}

const keep = (name, value) => { try { if (value === undefined) return localStorage.getItem(name); localStorage.setItem(name, value); } catch { return null; } };

/** The cube in the corner: it shows the direction of the view, and a click on a side goes there */
function cube(go) {
  const sides = [['Front', 'front', [0, 0, 1], [-1, 0, 0], [0, 1, 0]], ['Back', 'back', [0, 0, -1], [-1, 0, 0], [0, -1, 0]], ['Right', 'right', [0, -1, 0], [-1, 0, 0], [0, 0, 1]], ['Left', 'left', [0, 1, 0], [-1, 0, 0], [0, 0, -1]], ['Top', 'top', [0, 0, 1], [0, 1, 0], [1, 0, 0]], ['Under', 'under', [0, 0, 1], [0, -1, 0], [-1, 0, 0]]];
  const faces = sides.map(([name, view]) => h('button', { type: 'button', title: `${name} view`, 'aria-label': `${name} view`, onclick: () => go(...VIEWS[view]) }, name));
  const body = h('div', { class: 'cube-body' }, faces), home = h('button', { type: 'button', class: 'home', title: 'Whole part, seen from the front right', 'aria-label': 'Reset the view', onclick: () => go(...VIEWS.home) }, icon(['M4 11.5L12 5l8 6.5', 'M6.5 10v9h11v-9']));
  return { node: h('div', { class: 'cube' }, body, home), turn(cam) {
    const screen = v => [dot(cam.right, v), -dot(cam.above, v), dot(cam.towards, v)].map(x => x.toFixed(4)).join();
    faces.forEach((f, i) => { const [, , x, y, z] = sides[i]; f.style.transform = `matrix3d(${screen(x)},0,${screen(y)},0,${screen(z)},0,0,0,0,1) translateZ(24px)`; f.tabIndex = dot(cam.towards, z) > 0.1 ? 0 : -1; });
  } };
}

// ── close-ups ─────────────────────────────────────────────────────────────────
export class Still extends View {
  /** shot(g): {part, points, from, up, lens, free, marks(cam, part), hatch, grain} */
  constructor(model, shot, { label, lit = () => 'dark' } = {}) {
    super(); Object.assign(this, { model, shot, lit });
    this.node.classList.add('still'); this.node.setAttribute('role', 'img'); this.node.setAttribute('aria-label', label);
  }
  moves(now) { const moving = this.model.moving || this.model.count !== this.drawn; this.model.at(now); this.drawn = this.model.count; return moving && !!this.model.to; }
  paint(now) {
    const state = this.model.at(now); if (!state || !this.width) return;
    this.scale(this.model.moving);
    const s = this.shot(state.g, this), { part: g } = s, middle = [g.L / 2, 0, g.W / 2], f = framing(s.points, middle, s.from, s.up, s.lens ?? LENS, this.width, this.height, s.free), t = unit(s.from), r = unit(cross(s.up, t)), u = cross(t, r);
    const size = Math.hypot(g.L, g.W, g.b + g.tBase), cam = camera({ target: add(add(middle, r, f.pan[0]), u, f.pan[1]), from: s.from, up: s.up, distance: f.distance, lens: s.lens ?? LENS, width: this.width, height: this.height, shift: [(s.free.left - s.free.right) / 2, (s.free.top - s.free.bottom) / 2], near: Math.max(0.05 * f.distance, f.distance - 2 * size), far: f.distance + 3 * size });
    const b = BACKDROPS[this.lit()], mm = f.distance * 2 * (s.lens ?? LENS) / this.height;
    this.node.classList.toggle('light', this.lit() === 'light');
    this.draw({ g, looks: state.looks, cam, parts: partsOf(g, state.looks), hatch: 1, grain: 6.5 * mm, edges: 0.35, heat: state.heat, colours: this.model.to.colours, daylight: b.daylight, studio: [g.L, g.b / 2, g.W / 2, 1.1 * size],
      backdrop: { ...b, grid: 0, shadow: 0, floor: -1e6, spacing: 1, box: [0, 1, 0, 1], reach: 1, pool: [0, 0.1] } });
    if (this.turn === 0 || this.fresh) { const nodes = s.marks(cam, g).filter(Boolean); this.marks.replaceChildren(...nodes); this.highlight(this.active); this.fresh = false; }
  }
  highlight(key) { this.active = key; for (const n of this.marks.querySelectorAll('[data-key]')) n.classList.toggle('on', n.dataset.key === key); }
}

/** One picture for a sheet: draws a scene into a data address (PNG). size: [width, height] in px */
export function photograph([w, k], makeScene, sharp = 2) {
  if (!usable) return null;
  const pixels = [Math.round(w * sharp), Math.round(k * sharp)], canvas = h('canvas', { width: pixels[0], height: pixels[1] }), view = { pixels, paper: canvas.getContext('2d'), targets: null }, scene = makeScene(w, k), n = price > 250 ? 1 : slow() ? 3 : 10;
  for (let i = 0; i < n; i++) studio.draw(view, scene, i);
  studio.forget(view);
  return canvas.toDataURL('image/png');
}

// ── material balls ────────────────────────────────────────────────────────────
const balls = new Map();
/** Picture of a small ball in this material, or a plain disc without 3D */
export function ball(look, size = 34, image = h('img', { class: 'ball', width: size, height: size, alt: '' })) {
  const key = JSON.stringify([look.mirror, look.paint, look.rough, look.brush, size]);
  const plain = `data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><circle cx='16' cy='16' r='15.5' fill='${look.flat}'/></svg>`)}`;
  image.src = balls.get(key) ?? plain; image.dataset.look = key;
  if (!balls.has(key)) when3D(() => {
    if (!balls.has(key)) { const px = Math.round(size * 2), canvas = h('canvas', { width: px, height: px }), view = { pixels: [px, px], paper: canvas.getContext('2d'), targets: null }; for (let i = 0; i < 4; i++) studio.drawBall(view, look, i); studio.forget(view); balls.set(key, canvas.toDataURL('image/png')); if (balls.size > 200) balls.delete(balls.keys().next().value); }
    if (image.dataset.look === key) image.src = balls.get(key);
  });
  return image;
}
export { tag, edgeDimension, sizeOf, LENS };
