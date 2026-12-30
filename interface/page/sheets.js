// The two sheets of tab 3, temperature map and geometry. They show what geometry_and_temperature_map.pdf
// shows. The words and figures come from solver/drawing.py, the 3D pictures from scenes.js.
import { svg, short, dimension, wholeSink, channel, channelScale, comb, words, colourBar, tone } from './drawing.js';
import { mapView, flatView, channelView, cutaway, tonesOf, looksFor } from './scenes.js';
import { layersOf } from './studio.js';
import { has3D, when3D } from './viewer.js';
import { h, ticks, showTip, hideTip } from './charts.js';
import { CHECKS } from './pages.js';

/** Table from rows [heading] and [label, symbol, value, share]. top: under the first heading; end: after the last row */
const rowTable = (rows, top, end) => h('table', { class: 'sheet-table' }, h('tbody', {}, rows.map(([label, symbol, value, share], i) => value === undefined
  ? [h('tr', { class: 'group' }, h('th', { colSpan: 4, scope: 'rowgroup' }, label)), i === 0 && top && h('tr', { class: 'top' }, h('td', { colSpan: 4 }, top))]
  : h('tr', {}, h('th', { scope: 'row' }, label), h('td', { class: 'symbol' }, symbol), h('td', { colSpan: share === undefined ? 2 : 1 }, value), share !== undefined && h('td', { class: 'share' }, share))), end && h('tr', { class: 'end' }, h('td', { colSpan: 4 }, end))));

const frame = (width, height, label, cls = 'sheet') => svg('svg', { viewBox: `0 0 ${width} ${height}`, class: cls, role: 'img', 'aria-label': label, style: `max-width:${Math.round(width)}px` });

// ── geometry ──────────────────────────────────────────────────────────────────
const wide = text => text.length * 6.6;                    // width of a label [px]
const minus = x => short(x).replace('-', '−');
/** Room to the right of a dimension whose label does not fit into it */
const beside = (length, text) => length >= wide(text) + 22 ? 0 : wide(text) + 23;

/** Section from above, front view and side view in one scale, and one channel enlarged. The shaded
 *  pictures replace the plain surfaces as soon as they are drawn. */
function views(g, gas, fins, looks) {
  const H = g.b + g.tBase, text = { L: `L = ${short(g.L)}`, W: `W = ${short(g.W)}`, b: `b = ${short(g.b)}`, H: `H = ${short(H)}`, tBase: `t_base = ${short(g.tBase)}` };
  const under = -g.tBase - layersOf(g).at(-1).from;       // heat source or component [mm]
  let k = 800 / g.W, W, L, b, tb, D, foot, left, xs, right, top;
  do {                                                  // the largest scale that leaves room for every label
    k *= 0.98;
    W = g.W * k; L = g.L * k; b = g.b * k; tb = g.tBase * k; D = b + tb; foot = under * k;
    left = Math.max(62, beside(L, text.L) + 20);
    xs = left + Math.max(178, W + 96, W + 14 + beside(b, text.b), W + 8 + beside(W, text.W));
    right = xs + Math.max(236, D + foot + 64, b + beside(b, text.b), D + beside(D, text.H), D + (tb && beside(tb, text.tBase)));
    top = Math.max(D + foot + 108, 296);
  } while (right > 800 || top + L + 40 > 740);
  const root = frame(right, top + L + 40, `Heat sink with ${g.N} fins in three views and one enlarged channel. The table beside it holds all dimensions.`);
  const add = (...nodes) => root.append(...nodes);
  const rect = (x, y, w, hh, cls, stroke = 0.8) => svg('rect', { x, y, width: w, height: hh, class: cls, 'stroke-width': stroke });
  const tones = tonesOf(looks), face = (x, y, w, hh, fill, stroke = 0.8) => svg('rect', { x, y, width: w, height: hh, fill, stroke: tone(tones.fins, -0.62), 'stroke-width': stroke });
  const layers = [svg('g'), svg('g'), svg('g')], shade = (i, make) => when3D(() => { const picture = make(); if (picture) layers[i].replaceChildren(picture); });
  const note13 = { class: 'small' };

  // front view: the fin tips face the reader
  add(face(left, top, W, L, tone(tones.base, -0.3)), layers[0]);
  const thin = Math.min(0.8, Math.max(0.3, 0.4 * k * Math.min(g.t, g.S)));
  for (let i = 0; i < Math.min(g.N, 2000); i++) layers[0].append(face(left + (g.edge + i * (g.S + g.t)) * k, top, g.t * k, L, tone(tones.fins, 0.55), thin));
  shade(0, () => flatView('front', g, looks, k, left, top));
  add(dimension([left, top], [left, top + L], [-28, 0], text.L));
  add(words(left, top - 10, 'Front view'));

  // section from above
  const yBase = top - 56 - foot - tb;
  layers[1].append(comb(g, left, yBase, k, tones), rect(left, yBase + tb, W, foot, 'source', 0.7)); add(layers[1]);
  shade(1, () => flatView('section', g, looks, k, left, yBase - b));
  add(dimension([left, yBase + tb + foot], [left + W, yBase + tb + foot], [0, 20], text.W, null, { right: xs }));
  add(dimension([left + W, yBase - b], [left + W, yBase], [18, 0], text.b));
  add(words(left, yBase - b - 27, 'Section seen from above'), words(left, yBase - b - 11, fins, note13));

  // side view, with the gas and the heat source
  layers[2].append(face(xs, top, b, L, tone(tones.fins, 0.3)), tb ? face(xs + b, top, tb, L, tones.base) : '', rect(xs + D, top, foot, L, 'source', 0.7)); add(layers[2]);
  shade(2, () => flatView('side', g, looks, k, xs, top));
  const up = Math.min(46, 0.6 * L), yGas = top + 0.82 * L;
  add(svg('path', { class: 'air', d: `M${xs - 24} ${yGas}V${yGas - up + 8}M${xs - 24} ${yGas - up}l-4 9h8z` }),
    words(xs - 36, yGas - up / 2, gas, { class: 'air-label', 'text-anchor': 'middle', transform: `rotate(-90 ${xs - 36} ${yGas - up / 2})` }),
    words(xs + D + foot, top + L + 20, g.component ? 'component' : 'heat source', { class: 'source-label', 'text-anchor': 'end' }));
  const inOne = !beside(b, text.b);
  let row = 20;
  add(dimension([xs, top], [xs + b, top], [0, -row], text.b, null, { right }));
  if (tb) {                                             // both on one line, or one above the other
    if (!inOne) row += 24;
    add(dimension([xs + b, top], [xs + D, top], [0, -row], text.tBase, null, { right, chained: inOne }));
    row += 24;
    add(dimension([xs, top], [xs + D, top], [0, -row], text.H, null, { right }));
  }
  add(words(xs, top - row - 17, 'Side view'));

  // one channel, enlarged
  const width = 150, room = top - row - 17 - 30 - 38;
  add(words(xs, 14, g.N > 1 ? 'One channel, enlarged' : 'Fin root, enlarged'));
  if (has3D()) { const place = svg('g'); add(place); when3D(() => { const c = channelView(g, looks, xs, 22, Math.min(right - xs, 220), Math.min(178, room + 26)); if (c) place.append(c); }); }
  else add(words(xs, 30, `${short(channelScale(g, width) / k, 1)} times as large as the other views`, note13), channel(g, { x: xs, y: 38, w: width, h: Math.min(150, room), right }, false, tones));

  // scale
  const bar = [200, 100, 50, 20, 10, 5, 2, 1, 0.5].find(v => v * k <= 110) ?? 0.5, y = top + L + 20;
  add(svg('path', { class: 'scale-bar', d: `M${left} ${y - 5}v5h${bar * k}v-5` }), words(left + bar * k + 8, y, `${bar} mm`, note13));
  return root;
}

/** title: name of the design, run and version; looks: of its materials */
export function geometrySheet(g, gas, text, title, looks) {
  return h('section', { class: 'paper', id: 'geometry-sheet' }, h('header', {}, h('h2', {}, 'Geometry'), h('p', { class: 'note' }, `${title}. Dimensions in mm.`)),
    h('div', { class: 'sheet-columns' },
      h('div', {}, views(g, gas, text.fins, looks), h('p', { class: 'note' }, `The colours are those of the materials. Heat source: ${text.source_note}.`)),
      h('div', {}, rowTable(text.geometry), h('p', { class: 'note' }, text.tip_note))));
}

// ── temperature map ───────────────────────────────────────────────────────────
/** Coloured section with temperatures, and the profile beside it at the same heights.
 *  guide(height or null) marks a height in both. */
function profile(g, field, gas, looks) {
  const H = g.b + g.tBase, side = g.N > 1 ? 0.5 * Math.min(g.S, 3 * g.t) : 3 * g.t, pitch = g.S + g.t;
  const room = has3D() ? 160 : 170, k = Math.min(290 / H, room / (g.t + 2 * side)), n = Math.max(1, Math.min(g.N, Math.floor((room / k + g.S - 2 * side) / pitch + 1e-9)));
  const wide = (n * g.t + (n - 1) * g.S + 2 * side) * k, x0 = 2, yBase = (has3D() ? 68 : 52) + g.b * k, yBack = yBase + g.tBase * k, yTip = yBase - g.b * k;
  const root = frame(620, yBack + 52, `Temperature from ${field.back.toFixed(2)} °C at the back to ${field.tip.toFixed(2)} °C at the fin tip`);
  const add = (...nodes) => root.append(...nodes), y = c => yBase - c * k;

  // the section; colours change with the height only
  const cut = svg('g'), span = field.high - field.low, digits = span < 0.05 ? 3 : span < 20 ? 2 : 1;
  add(cut, words(x0, 14, 'From the back to the fin tip'), words(x0, 30, n < g.N ? `${n} of ${g.N} fins` : `${g.N} fin${g.N > 1 ? 's' : ''}`, { class: 'small' }));
  /** Temperatures at the tip, half-way, at the foot and at the back. right: end of the fin and of the plate */
  const label = (rFin, rPlate) => {
    const marks = [[g.b, rFin, field.tip], ...(g.b * k > 44 ? [[g.b / 2, rFin, field.at(g.b / 2)]] : []), [0, rPlate, field.foot], ...(g.tBase ? [[-g.tBase, rPlate, field.back]] : [])];
    const at = marks.map(m => y(m[0]));
    for (let i = at.length - 2; i >= 0; i--) at[i] = Math.min(at[i], at[i + 1] - 17);
    return marks.flatMap(([c, x, T], i) => [svg('path', { class: 'leader', d: `M${x + 4} ${y(c)}H196L214 ${at[i]}` }), words(219, at[i], `${T.toFixed(digits)} °C`, { 'dominant-baseline': 'central' })]);
  };
  const flat = () => {
    const shade = (id, c0, c1) => {
      const grad = svg('linearGradient', { id, gradientUnits: 'userSpaceOnUse', x1: 0, x2: 0, y1: y(c0), y2: y(c1) });
      for (let i = 0; i <= 24; i++) grad.append(svg('stop', { offset: i / 24, 'stop-color': field.colour(c0 + (c1 - c0) * i / 24) }));
      return grad;
    };
    const out = [svg('defs', {}, shade('map-fin', 0, g.b), g.tBase ? shade('map-plate', -g.tBase, 0) : '')];
    if (g.tBase) out.push(svg('rect', { x: x0, y: yBase, width: wide, height: g.tBase * k, fill: 'url(#map-plate)' }));
    let d = `M${x0} ${yBack}V${yBase}`;
    for (let i = 0; i < n; i++) {
      const x = x0 + (side + i * pitch) * k;
      out.push(svg('rect', { x, y: yTip, width: g.t * k, height: g.b * k, fill: 'url(#map-fin)' }));
      d += `H${x}V${yTip}H${x + g.t * k}V${yBase}`;
    }
    out.push(svg('path', { d: `${d}H${x0 + wide}V${yBack}Z`, class: 'outline' }), svg('rect', { x: x0, y: yBack, width: wide, height: 8, class: 'source', 'stroke-width': 0.7 }));
    return [...out, ...label(x0 + (side + (n - 1) * pitch + g.t) * k, x0 + wide)];
  };
  if (!has3D()) cut.append(...flat());
  else when3D(() => {
    const p = cutaway(g, n, side, k, field, looks); if (!p) { cut.append(...flat()); return; }
    const middle = Math.min(186 - Math.max(p.at(0, 0)[0], p.at(0, p.wide)[0]), Math.max(x0 - p.left, 92)), ends = z => middle + Math.max(p.at(0, z)[0], p.at(0, p.wide - z)[0]);
    cut.append(svg('image', { href: p.data, x: middle + p.left, y: yBase + p.top, width: p.width, height: p.height }), ...label(ends(side), ends(0)));
  });

  // the profile
  const l = 346, r = 598, t = yTip - 10, Tgas = field.gas, lo = Math.min(Tgas, field.tip), hi = Math.max(field.back, Tgas), pad = 0.06 * Math.max(hi - lo, 1e-6);
  const xs = T => l + (r - l) * (T - lo + pad) / (hi - lo + 2 * pad);
  if (g.tBase) add(svg('rect', { x: l, y: yBase, width: r - l, height: g.tBase * k, class: 'plate-band' }));
  for (const v of ticks(lo - pad, hi + pad, 5)) add(svg('line', { class: 'grid', x1: xs(v), x2: xs(v), y1: t, y2: yBack }), words(xs(v), yBack + 19, minus(v), { class: 'tick', 'text-anchor': 'middle' }));
  for (const c of ticks(-g.tBase, g.b, Math.max(1, Math.min(7, Math.floor(H * k / 26))))) add(svg('line', { class: 'grid', x1: l, x2: r, y1: y(c), y2: y(c) }), words(l - 7, y(c), minus(c), { class: 'tick', 'text-anchor': 'end', 'dominant-baseline': 'central' }));
  add(svg('rect', { x: l, y: t, width: r - l, height: yBack - t, class: 'plot-frame' }));
  add(svg('line', { class: 'gas-line', x1: xs(Tgas), x2: xs(Tgas), y1: t, y2: yBack }));
  add(svg('path', { class: 'metal-line', d: Array.from({ length: 81 }, (_, i) => { const c = -g.tBase + H * i / 80; return `${i ? 'L' : 'M'}${xs(field.at(c)).toFixed(2)} ${y(c).toFixed(2)}`; }).join('') }));
  const cGas = -g.tBase + 0.72 * H, cMetal = 0.18 * g.b, toRight = field.foot > Tgas, inner = xs(field.at(cMetal)) > (l + r) / 2;
  add(words(xs(Tgas) + (toRight ? 6 : -6), y(cGas), gas, { class: 'gas-name', 'text-anchor': toRight ? 'start' : 'end', 'dominant-baseline': 'central' }),
    words(xs(field.at(cMetal)) + (inner ? -8 : 8), y(cMetal), 'metal', { class: 'metal-name', 'text-anchor': inner ? 'end' : 'start', 'dominant-baseline': 'central' }));
  add(words(l, 14, 'Temperature profile'), words(l, 30, 'same heights as the section on the left', { class: 'small' }), words((l + r) / 2, yBack + 40, 'Temperature [°C]', { class: 'tick', 'text-anchor': 'middle' }),
    words(l - 44, (t + yBack) / 2, yBack - t > 215 ? 'Height above the base plate [mm]' : 'Height [mm]', { class: 'tick', 'text-anchor': 'middle', transform: `rotate(-90 ${l - 44} ${(t + yBack) / 2})` }));

  // the height under the pointer
  const cross = svg('line', { class: 'cross', x1: x0, x2: r }), dot = svg('circle', { class: 'cross-dot', r: 4.5 }), pointer = svg('g', { visibility: 'hidden' }, cross, dot);
  add(pointer);
  const guide = c => {
    pointer.setAttribute('visibility', c === null ? 'hidden' : 'visible');
    if (c === null) return;
    cross.setAttribute('y1', y(c)); cross.setAttribute('y2', y(c)); dot.setAttribute('cx', xs(field.at(c))); dot.setAttribute('cy', y(c));
  };
  root.addEventListener('pointermove', e => {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(root.getScreenCTM().inverse()), c = (yBase - p.y) / k;
    const on = p.y > t && p.y < yBack + 4 ? Math.min(g.b, Math.max(-g.tBase, c)) : null;
    guide(on); if (on === null) hideTip(); else tell(e, field, on);
  });
  root.addEventListener('pointerleave', () => { guide(null); hideTip(); });
  return [root, guide];
}

const tell = (e, field, c) => showTip(e, c < 0 ? 'In the base plate' : c < 1e-9 ? 'Foot of the fins' : 'Fin', [[`${field.at(c).toFixed(Math.max(2, field.high - field.low < 0.05 ? 3 : 2))} °C`, ''], [`${Math.abs(c).toFixed(1)} mm`, c < 0 ? 'below the base surface' : 'above the base plate']]);

/** heatBar: thin bar with the shares of the heat, or nothing; materials: {fins, base, tim}; d: the design */
export function temperatureSheet(g, field, gas, text, heatBar, materials, d) {
  const [section, guide] = profile(g, field, gas, looksFor(materials));
  const point = (e, c) => { guide(c); if (c === null) hideTip(); else tell(e, field, c); };
  return h('section', { class: 'paper', id: 'temperature-sheet' }, h('header', {}, h('h2', {}, 'Temperature heat map'), h('p', { class: 'note' }, text.about)),
    h('div', { class: 'sheet-halves' },
      h('div', {}, has3D() ? map3D(g, field, gas, text, materials, d, point) : flatMap(g, field, gas, text, point),
        h('p', { class: 'in-words' }, text.in_words), h('details', { class: 'how-to' }, h('summary', {}, 'How to read this map'), h('p', {}, text.how_to_read))),
      h('div', {}, section, h('div', { class: 'two-tables' }, rowTable(text.temperatures), rowTable(text.heat, heatBar, text.failed.length ? ['Failed:', h('ul', {}, text.failed.map(k => h('li', {}, CHECKS[k][0], h('span', { class: 'key-name' }, k))))] : null)))));
}

function map3D(g, field, gas, text, materials, d, onHeight) {
  const C = T => `${(T - 273.15).toFixed(field.high - field.low < 0.05 ? 3 : 2)} °C`;
  return [h('div', { class: 'map-stage' }, mapView({ g, materials, gas, field, scale: text.scale, onHeight, layers: { tip: C(d.T_tip), foot: C(d.T_base), back: C(d.T_hs_base_bottom), case: C(d.T_case), junction: C(d.T_junction) } })),
    h('p', { class: 'hint' }, 'Point at the metal to read its temperature. Drag to turn, Ctrl and scroll to zoom.')];
}
/** The whole sink as a line drawing, for a browser without 3D */
function flatMap(g, field, gas, text, onHeight) {
  const whole = frame(560, 520, `The whole sink, coloured from ${field.tip.toFixed(2)} °C at the fin tips to ${field.back.toFixed(2)} °C at the back`, 'sheet map');
  whole.append(wholeSink(g, { x: 26, y: 8, w: 508, h: 504 }, { heat: field, gas, onHeight }));
  const label = whole.querySelector('.air-label');      // more room if the name of the gas and its arrows need it
  const from = Math.min(0, Number(label.getAttribute('x')) - wide(label.textContent) - 4), to = Math.max(520, Number(label.getAttribute('y')) + 12);
  whole.setAttribute('viewBox', `${from} 0 ${560 - from} ${to}`);
  return [whole, h('div', { class: 'scale' }, h('p', {}, 'Temperature of the metal [°C]'), colourBar(text.scale))];
}
