// What the 3D views of the three tabs show: the design, the design with its operating conditions,
// and the result. The views themselves are in viewer.js.
import { Model, Stage, Still, ball, inlet, mapColours, photograph, tag, edgeDimension, sizeOf, LENS } from './viewer.js';
import { camera, layersOf, partsOf, unit } from './studio.js';
import { dimension, short, svg } from './drawing.js';
import { lookOf, fixedLooks, heatColour } from './looks.js';
import { words } from './pages.js';
import { h } from './charts.js';

/** materials: {fins, base, tim}, each {name, epsilon, colour} */
export const looksFor = materials => ({ ...Object.fromEntries(Object.entries(materials).map(([part, m]) => [part, lookOf(m.name, m)])), ...fixedLooks() });
const capital = s => s ? s[0].toUpperCase() + s.slice(1) : s;
/** "Aluminium, black anodised" */
const describe = m => [capital(words(m.name)), lookOf(m.name, m).finish].filter(Boolean).join(', ');
/** What a drawing needs of the lengths: tones for line drawings */
export const tonesOf = looks => ({ fins: looks.fins.flat, base: looks.base.flat });

/** The key to the colours: one line for each material. onPick(part) opens its field. */
function legend(materials, g, onPick) {
  const same = materials.fins.name === materials.base.name, rows = [[same ? 'Fins and base plate' : 'Fins', 'fins']];
  if (!same) rows.push(['Base plate', 'base']);
  if (g.tim) rows.push(['Interface', 'tim']);
  return rows.map(([label, part]) => {
    const m = materials[part], inside = [ball(lookOf(m.name, m), 28), h('span', {}, h('small', {}, label), h('b', {}, describe(m)))];
    const title = 'The colour follows the material, and its finish follows the emissivity ε in the material table: a high value is drawn as anodised or oxidised metal.';
    return onPick ? h('button', { type: 'button', title, onclick: () => onPick(part) }, inside) : h('div', { title }, inside);
  });
}

// ── close-ups ─────────────────────────────────────────────────────────────────
const box = (x, y, z) => x.flatMap(a => y.flatMap(b => z.map(c => [a, b, c])));

/** Section from above: a slice of the sink, with its cut face towards the reader */
const sectionShot = live => g => {
  const L = Math.min(g.L, 0.45 * g.W + 0.8 * g.b), part = { ...g, L }, back = layersOf(part).at(-1).from;
  return { part, from: [0.92, 0.36, 0.16], up: [0, 1, 0], points: box([0, L], [back, g.b], [0, g.W]), free: { left: 58, right: 26, top: 32, bottom: 44 },
    marks: cam => {
      const inside = cam.project([L, g.b / 2, g.W / 2]), last = g.edge + (g.N - 1) * (g.S + g.t) + g.t;
      return [edgeDimension(cam, [L, back, 0], [L, back, g.W], inside, 20, `W = ${short(g.W, 2)}`, live && 'W'), edgeDimension(cam, [L, 0, last], [L, g.b, last], inside, 18, `b = ${short(g.b, 2)}`, live && 'b')];
    } };
};
/** One channel in the middle of the sink, enlarged */
const channelShot = live => (g, view) => {
  const many = g.N > 1, i = Math.floor((g.N - 1) / 2), z = g.edge + i * (g.S + g.t), side = many ? Math.min(0.45 * g.S, 2.5 * g.t) : 2.5 * g.t, wide = many ? 2 * side + 2 * g.t + g.S : 2 * side + g.t;
  const L = Math.min(g.L, 1.4 * wide), part = { ...g, L }, plate = Math.min(g.tBase, 0.45 * wide), low = -plate - (plate < g.tBase ? 0 : 0.10 * wide);
  const high = Math.min(g.b, 0.78 * wide), whole = high >= g.b, zm = z + (many ? g.t + g.S / 2 : g.t / 2);
  return { part, from: [0.96, 0.20, 0.13], up: [0, 1, 0], points: box([L], [low, high], [zm - wide / 2, zm + wide / 2]), free: { left: 8, right: 8, top: whole ? 58 : 34, bottom: 0 },
    marks: cam => {
      const P = (y, zz) => cam.project([L, y, zz]), yt = whole ? g.b : 0.93 * high, tb = `t_base = ${short(g.tBase, 2)}`, edge = cam.project([L, 0, zm])[1];
      const zs = cam.ray(34, edge), zb = zs.from[2] + zs.along[2] * (L - zs.from[0]) / zs.along[0];          // near the left edge of the picture
      return [dimension(P(yt, z), P(yt, z + g.t), [0, whole ? -15 : 0.01], `t = ${short(g.t)}`, live && 't', { right: view.width - 4, side: many ? 1 : -1 }),
        many && dimension(P(0.42 * high, z + g.t), P(0.42 * high, z + g.t + g.S), [0, 0.01], `S = ${short(g.S)}`, live && 'S', { over: true, right: view.width - 4 }),
        g.tBase > 0 && plate === g.tBase && dimension(P(0, zb), P(-g.tBase, zb), [0.01, 0], tb, live && 'tBase', { beside: true })];
    } };
};

// ── tab 1: the design ─────────────────────────────────────────────────────────
let design = null;
/** d: {g, materials, gas, onPick, onPart, active, notes} */
export function designView(d) {
  if (!design) {
    const model = new Model(), act = key => design.now.onPick(key), stage = new Stage(model, { label: 'Your design in 3D', tools: ['cut', 'explode', 'edges', 'sizes', 'air', 'spin', 'backdrop', 'save'], onPick: act, name: 'heat_sink_design' });
    const lit = () => stage.lit, section = new Still(model, sectionShot(true), { label: 'Section from above', lit }), channel = new Still(model, channelShot(true), { label: 'One channel, enlarged', lit });
    for (const v of [section, channel]) { const pick = e => { const key = e.target.closest?.('[data-key]')?.dataset.key; if (key && (e.type === 'click' || e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); act(key); } }; v.marks.addEventListener('click', pick); v.marks.addEventListener('keydown', pick); }
    const backdrop = stage.backdrop.bind(stage); stage.backdrop = name => { backdrop(name); section.refresh(); channel.refresh(); node.classList.toggle('light', name === 'light'); };
    const node = h('div', { class: 'cad' }, stage.node, h('p', { class: 'hint' }, 'Drag to turn, scroll to zoom. Click a dimension to change it.'),
      h('div', { class: 'close-ups' }, h('figure', {}, section.node, h('figcaption', {}, 'Section from above')), h('figure', {}, channel.node, h('figcaption', {}, 'One channel'))), h('div', { class: 'readout' }));
    design = { model, stage, section, channel, node, shape: '' }; node.classList.toggle('light', stage.lit === 'light');
    stage.names = g => layerNames(g, design.now.materials);
  }
  design.now = d;
  const { stage, model, section, channel } = design;
  stage.gas = d.gas; model.set({ g: d.g, looks: looksFor(d.materials) });
  stage.corner.replaceChildren(...legend(d.materials, d.g, d.onPart));
  const shape = JSON.stringify([d.g, stage.corner.offsetWidth, stage.corner.offsetHeight]);
  if (shape !== design.shape) { design.shape = shape; stage.frame(); }
  stage.press(); stage.refresh();
  for (const v of [stage, section, channel]) v.highlight(d.active);
  design.node.lastChild.replaceChildren(...d.notes);
  return design.node;
}
export const highlight = key => { if (design) for (const v of [design.stage, design.section, design.channel]) v.highlight(key); };

const layerNames = (g, m) => ({ fins: [`${g.N} fins`, describe(m.fins), 'fins'], base: ['Base plate', `${describe(m.base)}, ${short(g.tBase, 2)} mm`, 'tBase'],
  tim: ['Interface material', `${capital(words(m.tim.name))}, ${short(g.tim)} mm (drawn thicker)`, 'tim'], component: ['Component', 'heats the whole back evenly', 'component'], source: ['Heat source', 'heats the whole back evenly', 'heat'] });

// ── tab 2: the design with its operating conditions, then the result ──────────
let bench = null;
const EMBER = { mirror: [0.05, 0.05, 0.05, 0.30], paint: [0.95, 0.17, 0.02, 0] };
/** Arrows into the back of the part */
function heatArrows(scene, state, u) {
  const { g } = state, r = Math.min(0.055 * u, 0.09 * g.W, 0.09 * g.L), back = layersOf(g).at(-1).from - 0.17 * u, at = (n, l) => n > 6 * r ? l : [0.5];
  scene.arrows.out = at(g.L, [0.25, 0.75]).flatMap(x => at(g.W, [0.2, 0.5, 0.8]).map(z => ({ low: [x * g.L - r, back - 0.42 * u, z * g.W - r], high: [x * g.L + r, back, z * g.W + r], ...EMBER, info: [4, 0, 0, 0] })));
}
/** d: {g, materials, gas, onPick, facts: {heat, gas, surroundings or false without radiation}, running, result} result: {g, materials, field, texts} */
export function benchView(d) {
  if (!bench) {
    const model = new Model();
    const stage = new Stage(model, { label: 'The design with its operating conditions', tools: ['cut', 'edges', 'air', 'spin', 'backdrop', 'save'], start: [58, 17], free: { left: 150, right: 122, top: 56, bottom: 76 }, onPick: key => bench.now.onPick(key), name: 'heat_sink_conditions', notes: conditions });
    stage.on.sizes = false; stage.extra = heatArrows; stage.reachOut = g => { const u = sizeOf(g), back = layersOf(g).at(-1).from; return box([0.25 * g.L, 0.75 * g.L], [back - 0.62 * u], [0.2 * g.W, 0.8 * g.W]); };
    bench = { model, stage, shape: '' };
  }
  const before = bench.now; bench.now = d;
  const { stage, model } = bench, show = d.result ?? d, colours = d.result ? mapColours(d.result.field, d.result.g) : model.to?.colours, shape = JSON.stringify(show.g);
  stage.gas = d.result ? d.gas : null;
  model.set({ g: show.g, looks: looksFor(show.materials), heat: d.result ? 1 : 0, glow: d.running ? 0.95 : d.result ? 0.35 : 0.12 }); model.to.colours = colours;
  if (d.running !== !!before?.running) { stage.on.air = d.running; }
  if (shape !== bench.shape) { bench.shape = shape; stage.frame(); }
  stage.corner.replaceChildren(...(d.result ? [] : legend(show.materials, show.g))); stage.press(); stage.refresh();
  return stage.node;
}
function conditions(stage, cam, g, state) {
  const { facts, result, running } = bench.now, u = sizeOf(g), back = layersOf(g).at(-1).from, P = p => cam.project(p), W = stage.width, H = stage.height, low = H - 84, out = [];
  if (result && state.heat > 0.6) {
    const tip = P([0.62 * g.L, g.b, 0.5 * g.W]), hot = P([0.86 * g.L, back, 0.5 * g.W]);
    return [tag(tip, [Math.max(70, tip[0] - 0.16 * W), 40], result.texts.tip, 'at the fin tips', { width: W, cls: 'cool' }), tag(hot, [Math.min(W - 70, hot[0] + 0.12 * W), 40], result.texts.back, result.texts.where, { width: W, cls: 'hot' })];
  }
  const near = cam.towards[2] >= 0, heat = P([0.75 * g.L, back - 0.54 * u, (near ? 0.8 : 0.2) * g.W]), wide = g.W > 6 * Math.min(0.052 * u, 0.09 * g.W), air = P([-0.26 * u, inlet(g), (wide ? near ? 0.2 : 0.8 : 0.5) * g.W]), face = P([0.62 * g.L, 0.62 * g.b, near ? g.W - g.edge : g.edge]), right = heat[0] > W / 2;
  out.push(tag(heat, [right ? Math.min(W - 90, heat[0] + 70) : Math.max(90, heat[0] - 70), Math.max(118, heat[1] - 46)], facts.heat[0], facts.heat[1], { key: 'heat', width: W, cls: 'hot' }));
  out.push(tag(air, [Math.max(70, air[0] - 0.20 * W), Math.min(low, air[1] + 2)], facts.gas[0], facts.gas[1], { key: 'gas', width: W, cls: 'cool' }));
  if (!running && facts.surroundings) out.push(tag(face, [Math.max(122, face[0] - 0.36 * W), Math.max(92, face[1] - 0.10 * H)], facts.surroundings[0], facts.surroundings[1], { key: 'surroundings', width: W }));
  return out;
}

// ── tab 3: the temperature map ────────────────────────────────────────────────
let map = null;
/** d: {g, materials, gas, field, scale (temperatures from cool to hot), layers (temperatures of the layers), onHeight(event, height or null)} */
export function mapView(d) {
  if (!map) {
    const model = new Model(), stage = new Stage(model, { label: 'Temperature of the heat sink in 3D', tools: ['heat', 'cut', 'explode', 'edges', 'sizes', 'air', 'spin', 'backdrop', 'save'], free: { left: 96, right: 40, top: 58, bottom: 88 }, wheel: false, name: 'heat_sink_temperature',
      onPoint: (e, hit) => map.now.onHeight(e, hit && hit.kind < 2 && map.model.to.heat ? Math.min(map.now.g.b, Math.max(-map.now.g.tBase, hit.at[1])) : null) });
    stage.on.sizes = false; map = { model, stage, shape: '', warm: true, scale: h('div', { class: 'map-scale' }) };
    stage.node.append(map.scale); stage.node.classList.add('probe');
    stage.names = g => layerTemperatures(g, map.now);
    stage.heat = () => { map.warm = !map.warm; mapView(map.now); };
  }
  map.now = d;
  const { stage, model } = map, shape = JSON.stringify(d.g);
  stage.gas = d.gas; model.set({ g: d.g, looks: looksFor(d.materials), heat: map.warm ? 1 : 0, glow: 0.3 });
  if (map.field !== d.field) { map.field = d.field; model.to.colours = mapColours(d.field, d.g); if (model.now) model.now.colours = model.to.colours; }
  if (shape !== map.shape) { map.shape = shape; stage.frame(); }
  stage.corner.replaceChildren(...(map.warm ? [] : legend(d.materials, d.g)));
  map.scale.hidden = !map.warm;
  map.scale.replaceChildren(h('b', {}, '°C'), h('div', { class: 'bar', style: `background:linear-gradient(to top, ${Array.from({ length: 13 }, (_, i) => heatColour(i / 12)).join(',')})` }), h('ol', {}, [...d.scale].reverse().map(t => h('li', {}, t))));
  stage.on.heat = map.warm; stage.press(); stage.refresh();
  return stage.node;
}
function layerTemperatures(g, { layers }) {
  const T = layers;
  return { fins: ['Fins', `tip ${T.tip}, foot ${T.foot}`], base: ['Base plate', `front ${T.foot}, back ${T.back}`], tim: g.tim ? ['Interface', `${T.back} to ${T.case}`] : null, component: ['Component', T.junction === T.case ? `case ${T.case}` : `case ${T.case}, junction ${T.junction}`], source: ['Heat source', `${T.back} at the back`] };
}

// ── pictures for the sheets ───────────────────────────────────────────────────
const plainScene = (g, looks, cam, more = {}) => ({ g, looks, cam, parts: partsOf(g, looks), daylight: 1, edges: 0.55, ...more });
const parallel = (g, k, from, up, middle, w, hh) => { const size = Math.hypot(g.L, g.W, g.b + g.tBase); return camera({ target: middle, from, up, distance: 3 * size, lens: 0, scale: k, width: w, height: hh, near: size, far: 5 * size }); };
/** Front, side or section view of a sink, k px per mm. Returns an SVG image, or null without 3D. */
export function flatView(which, g, looks, k, x, y) {
  const back = layersOf(g).at(-1).from, H = g.b - back, spec = { front: [g.W, g.L, [0, 1, 0], [1, 0, 0], [g.L / 2, 0, g.W / 2]], side: [H, g.L, [0, 0, 1], [1, 0, 0], [g.L / 2, (g.b + back) / 2, g.W / 2]], section: [g.W, H, [1, 0, 0], [0, 1, 0], [g.L / 2, (g.b + back) / 2, g.W / 2]] }[which];
  const w = spec[0] * k, hh = spec[1] * k, data = photograph([w, hh], (a, b) => ({ ...plainScene(g, looks, parallel(g, k, spec[2], spec[3], spec[4], a, b), which === 'section' ? { hatch: 1, grain: 5.5 / k, edges: 0.75 } : {}), looks: { ...looks, fins: looks.base } }));      // the base plate without the reflection of the fins
  return data && svg('image', { href: data, x, y, width: w, height: hh, preserveAspectRatio: 'none' });
}
/** Cutaway of n fins, coloured by temperature. Heights on its cut face are true to k px per mm, so
 *  that a graph can stand beside it. Returns the picture, its corner relative to the middle of the
 *  base surface, and the place of a point of the cut face. */
export function cutaway(g, n, side, k, field, looks) {
  const W = n * g.t + (n - 1) * g.S + 2 * side, part = { ...g, W, N: n, edge: side, L: Math.min(g.L, 0.38 * W + 0.04 * g.b), tim: 0, component: false }, a = 0.42, p = 0.20, back = layersOf(part).at(-1).from;
  const from = [Math.cos(p) * Math.cos(a), Math.sin(p), Math.cos(p) * Math.sin(a)], bare = parallel(part, 1, from, [0, 1, 0], [part.L, 0, W / 2], 100, 100), scale = k / bare.above[1];
  const at = q => { const d = [q[0] - part.L, q[1], q[2] - W / 2]; return [scale * (bare.right[0] * d[0] + bare.right[1] * d[1] + bare.right[2] * d[2]), -scale * (bare.above[0] * d[0] + bare.above[1] * d[1] + bare.above[2] * d[2])]; };
  const corners = box([0, part.L], [back, g.b], [0, W]).map(at), xs = corners.map(c => c[0]), ys = corners.map(c => c[1]), pad = 3, left = Math.min(...xs) - pad, top = Math.min(...ys) - pad, w = Math.max(...xs) - left + pad, hh = Math.max(...ys) - top + pad;
  const cam = parallel(part, scale, from, [0, 1, 0], [part.L, 0, W / 2], w, hh), shifted = { ...cam, matrix: cam.matrix.slice() };
  shifted.matrix[12] += 2 * (-left - w / 2) / w; shifted.matrix[13] -= 2 * (-top - hh / 2) / hh;
  const data = photograph([w, hh], () => ({ ...plainScene(part, looks, shifted), heat: 1, colours: mapColours(field, g), edges: 0.5, glow: 0.2 }));
  return data && { data, left, top, width: w, height: hh, at: (y, z) => at([part.L, y, z]), wide: W };
}
/** The enlarged channel as a picture with its dimensions */
export function channelView(g, looks, x, y, w, hh) {
  const s = channelShot(false)(g, { width: w, height: hh }), { part } = s, group = svg('g', { transform: `translate(${x} ${y})` });
  const { cam, data } = shotPicture(s, part, looks, w, hh, {});
  if (!data) return null;
  group.append(svg('image', { href: data, x: 0, y: 0, width: w, height: hh, preserveAspectRatio: 'none' }), ...s.marks(cam).filter(Boolean));
  return group;
}
function shotPicture(s, g, looks, w, hh, more) {
  const middle = [g.L / 2, 0, g.W / 2], f = fit(s.points, middle, s.from, s.up, w, hh, s.free), size = Math.hypot(g.L, g.W, g.b + g.tBase);
  const cam = camera({ target: f.target, from: s.from, up: s.up, distance: f.distance, lens: LENS, width: w, height: hh, shift: [(s.free.left - s.free.right) / 2, (s.free.top - s.free.bottom) / 2], near: Math.max(0.05 * f.distance, f.distance - 2 * size), far: f.distance + 3 * size });
  return { cam, data: photograph([w, hh], () => plainScene(g, looks, cam, { hatch: 1, grain: 6.5 * f.distance * 2 * LENS / hh, edges: 0.35, studio: [g.L, g.b / 2, g.W / 2, 1.1 * size], ...more })) };
}
function fit(points, middle, from, up, w, hh, free) { return Stage.fit(points, middle, from, up, w, hh, free); }

/** Small picture of a design, seen from the front right. reach: size that fills the picture, so that
 *  designs can be compared at one scale. */
export function portrait(g, looks, [w, hh], { heat = 0, colours, reach = g } = {}) {
  const from = unit([0.40, 0.78, 0.49]), points = r => box([0, r.L], [layersOf(r).at(-1).from, r.b], [0, r.W]), middle = [g.L / 2, (g.b - g.tBase) / 2, g.W / 2], free = { left: 8, right: 8, top: 8, bottom: 8 };
  const f = Stage.fit(points(reach), [reach.L / 2, (reach.b - reach.tBase) / 2, reach.W / 2], from, [1, 0, 0], w, hh, free), size = Math.hypot(reach.L, reach.W, reach.b + reach.tBase);
  const own = Stage.fit(points(g), middle, from, [1, 0, 0], w, hh, free), cam = camera({ target: own.target, from, distance: f.distance, lens: LENS, width: w, height: hh, near: Math.max(0.05 * f.distance, f.distance - 2 * size), far: f.distance + 3 * size });
  return photograph([w, hh], () => ({ ...plainScene(g, looks, cam), edges: 0.25, heat, colours }));
}
