// The graphs of the result pages, drawn as SVG.
import { svg, short } from './drawing.js';

/** Children without the empty ones, so that `condition && element` can be written. */
export const present = children => children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false);

/** Element with text and children: h('td', {class: 'n'}, '5') */
export function h(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attributes)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k in node && typeof v !== 'string') node[k] = v;
    else node.setAttribute(k, v === true ? '' : v);
  }
  node.append(...present(children));
  return node;
}

export function ticks(low, high, count) {
  const raw = (high - low) / count, p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw * 0.999);
  const out = [];
  for (let v = Math.ceil(low / step - 1e-9) * step; v <= high + 1e-9 * step; v += step) out.push(Number(v.toPrecision(10)));
  return out;
}

const text = (string, attributes) => { const t = svg('text', attributes); t.textContent = string; return t; };

/** One tooltip for the page. rows: [value, label] */
const tip = h('div', { class: 'tip', role: 'status' });
export function showTip(event, title, rows) {
  if (!tip.isConnected) document.body.append(tip);
  tip.replaceChildren(h('strong', {}, title), ...rows.map(([value, label]) => h('span', {}, h('b', {}, value), ' ' + label)));
  tip.style.display = 'grid';
  const x = event.clientX, y = event.clientY, w = tip.offsetWidth, k = tip.offsetHeight;
  tip.style.left = Math.min(innerWidth - w - 8, Math.max(8, x + 14 + w > innerWidth ? x - w - 14 : x + 14)) + 'px';
  tip.style.top = Math.min(innerHeight - k - 8, Math.max(8, y - k - 12)) + 'px';
}
export const hideTip = () => { tip.style.display = 'none'; };

function frame(W, H, m, xs, ys, xName, yName, xTicks, yTicks, xText = short) {
  const root = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart' });
  for (const v of yTicks) root.append(svg('line', { class: 'grid', x1: m.l, x2: W - m.r, y1: ys(v), y2: ys(v) }), text(short(v), { class: 'tick', x: m.l - 8, y: ys(v), 'text-anchor': 'end', 'dominant-baseline': 'central' }));
  for (const v of xTicks) root.append(svg('line', { class: 'mark', x1: xs(v), x2: xs(v), y1: H - m.b, y2: H - m.b + 4 }), text(xText(v), { class: 'tick', x: xs(v), y: H - m.b + 17, 'text-anchor': 'middle' }));
  root.append(svg('line', { class: 'axis', x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b }),
    text(xName, { class: 'name', x: (m.l + W - m.r) / 2, y: H - 6, 'text-anchor': 'middle' }), text(yName, { class: 'name', x: 0, y: 12 }));
  return root;
}

/** Junction temperature of every design of a sweep against the number of fins. */
export function sweepChart(designs, { selected, onSelect }) {
  const W = 560, H = 300, m = { l: 44, r: 14, t: 26, b: 40 };
  const T = d => d.T_junction - 273.15, Ns = designs.map(d => d.N), Ts = designs.map(T);
  const n0 = Math.min(...Ns), n1 = Math.max(...Ns), pad = Math.max(0.5, (Math.max(...Ts) - Math.min(...Ts)) * 0.08);
  const t0 = Math.min(...Ts) - pad, t1 = Math.max(...Ts) + pad;
  const xs = v => m.l + 10 + (W - m.l - m.r - 20) * (n1 > n0 ? (v - n0) / (n1 - n0) : 0.5), ys = v => H - m.b - (H - m.b - m.t) * (v - t0) / (t1 - t0);
  const root = frame(W, H, m, xs, ys, 'Number of fins', 'Junction temperature [°C]', ticks(n0, n1, Math.min(12, n1 - n0 || 1)).filter(Number.isInteger), ticks(t0, t1, 5));

  const coolest = new Map();
  for (const d of designs) if (!coolest.has(d.N) || T(d) < T(coolest.get(d.N))) coolest.set(d.N, d);
  const best = [...coolest.values()].sort((a, b) => a.N - b.N), many = designs.length > best.length;
  if (many) for (const d of designs) root.append(svg('circle', { class: 'faint', cx: xs(d.N), cy: ys(T(d)), r: 2.5 }));
  root.append(svg('path', { class: 'line', d: best.map((d, i) => `${i ? 'L' : 'M'}${xs(d.N)} ${ys(T(d))}`).join('') }));
  for (const d of best) root.append(svg('circle', { class: 'dot' + (d.flags.all_ok ? '' : ' hollow') + (d === selected ? ' chosen' : ''), cx: xs(d.N), cy: ys(T(d)), r: d === selected ? 7 : 4.5 }));

  const guide = svg('line', { class: 'cross', y1: m.t, y2: H - m.b, visibility: 'hidden' });
  root.append(guide);
  const nearest = e => {
    const r = root.getBoundingClientRect(), x = (e.clientX - r.left) * W / r.width;
    return best.reduce((a, b) => Math.abs(xs(b.N) - x) < Math.abs(xs(a.N) - x) ? b : a);
  };
  root.addEventListener('pointermove', e => {
    const d = nearest(e);
    guide.setAttribute('x1', xs(d.N)); guide.setAttribute('x2', xs(d.N)); guide.setAttribute('visibility', 'visible');
    showTip(e, `${d.N} fins`, [[`${T(d).toFixed(2)} °C`, 'junction'], [`${short(d.S * 1e3)} mm`, 'spacing S'],
      ...(many ? [[`${short(d.t * 1e3)} mm`, 'thickness t'], [`${short(d.b * 1e3)} mm`, 'height b']] : []),
      [d.flags.all_ok ? 'passed' : 'not all passed', 'checks']]);
  });
  root.addEventListener('pointerleave', () => { guide.setAttribute('visibility', 'hidden'); hideTip(); });
  root.addEventListener('click', e => onSelect(nearest(e)));
  root.setAttribute('role', 'img');
  root.setAttribute('aria-label', 'Junction temperature against the number of fins. The table below holds the values.');
  const legend = h('p', { class: 'legend' }, h('span', { class: 'key full' }), 'all checks passed', h('span', { class: 'key hollow' }), 'at least one check failed',
    many ? [h('span', { class: 'key faint' }), 'other values of t and b'] : null);
  return [root, legend];
}

/** Lowest temperature found by the optimiser against the number of designs. */
export function progressChart(points) {
  const W = 560, H = 220, m = { l: 44, r: 14, t: 26, b: 40 };
  const T = points.map(p => p[1] - 273.15), n1 = points[points.length - 1][0];
  const lo = T[T.length - 1], hi = Math.max(...T), pad = Math.max(0.2, (hi - lo) * 0.1), t0 = lo - pad, t1 = hi + pad;
  const xs = v => m.l + (W - m.l - m.r) * v / n1, ys = v => H - m.b - (H - m.b - m.t) * (v - t0) / (t1 - t0);
  const root = frame(W, H, m, xs, ys, 'Designs calculated', 'Lowest junction temperature so far [°C]', ticks(0, n1, 5), ticks(t0, t1, 4), v => v.toLocaleString('en-GB'));
  let d = `M${xs(points[0][0])} ${ys(T[0])}`;
  points.slice(1).forEach((p, i) => { d += `H${xs(p[0])}V${ys(T[i + 1])}`; });
  root.append(svg('path', { class: 'line', d }));
  const guide = svg('line', { class: 'cross', y1: m.t, y2: H - m.b, visibility: 'hidden' });
  root.append(guide);
  root.addEventListener('pointermove', e => {
    const r = root.getBoundingClientRect(), n = Math.max(points[0][0], Math.min(n1, ((e.clientX - r.left) * W / r.width - m.l) / (W - m.l - m.r) * n1));
    const i = points.filter(p => p[0] <= n).length - 1;
    guide.setAttribute('x1', xs(n)); guide.setAttribute('x2', xs(n)); guide.setAttribute('visibility', 'visible');
    showTip(e, `After ${Math.round(n).toLocaleString('en-GB')} designs`, [[`${T[i].toFixed(2)} °C`, 'lowest so far']]);
  });
  root.addEventListener('pointerleave', () => { guide.setAttribute('visibility', 'hidden'); hideTip(); });
  root.setAttribute('role', 'img');
  root.setAttribute('aria-label', `The lowest junction temperature falls from ${T[0].toFixed(1)} to ${lo.toFixed(1)} degrees Celsius.`);
  return root;
}

/** Change of a temperature when each input rises by the same percentage. rows: {label, change, log} */
export function changeChart(rows, percent) {
  const W = 560, row = 30, m = { l: 178, r: 64, t: 8, b: 40 }, H = m.t + rows.length * row + m.b;
  const lo = Math.min(0, ...rows.map(r => r.change)), hi = Math.max(0, ...rows.map(r => r.change)), left = lo < 0 ? 58 : 0;
  const xs = v => m.l + left + (W - m.l - m.r - left) * (v - lo) / (hi - lo || 1);
  const root = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': 'Change of the junction temperature for each input. The table below holds the values.' });
  for (const v of ticks(lo, hi || 1, 5)) root.append(svg('line', { class: 'grid', x1: xs(v), x2: xs(v), y1: m.t, y2: H - m.b }), text(short(v), { class: 'tick', x: xs(v), y: H - m.b + 17, 'text-anchor': 'middle' }));
  rows.forEach((r, i) => {
    const y = m.t + i * row + 6, x0 = xs(0), x1 = xs(r.change), w = Math.max(1, Math.abs(x1 - x0)), k = Math.min(4, w), up = r.change >= 0, s = up ? 1 : -1;
    const bar = svg('g', { class: 'bar', tabindex: 0 },
      svg('rect', { x: 0, y: y - 6, width: W, height: row, fill: 'transparent' }),
      svg('path', { class: up ? 'hotter' : 'cooler', d: `M${x0} ${y}h${s * (w - k)}q${s * k} 0 ${s * k} ${k}v${18 - 2 * k}q0 ${k} ${-s * k} ${k}h${-s * (w - k)}z` }),
      text(r.label, { class: 'row-name', x: m.l - 10, y: y + 9, 'text-anchor': 'end', 'dominant-baseline': 'central' }),
      text((up ? '+' : '−') + Math.abs(r.change).toFixed(1) + ' K', { class: 'value', x: x1 + s * 7, y: y + 9, 'text-anchor': up ? 'start' : 'end', 'dominant-baseline': 'central' }));
    const tell = e => showTip(e, r.label, [[(up ? '+' : '−') + Math.abs(r.change).toFixed(2) + ' K', `for ${percent} % more`], [r.log.toFixed(3), 'S_log']]);
    bar.addEventListener('pointermove', tell); bar.addEventListener('pointerleave', hideTip);
    bar.addEventListener('focus', () => { const b = bar.getBoundingClientRect(); tell({ clientX: b.left + b.width / 2, clientY: b.top }); }); bar.addEventListener('blur', hideTip);
    root.append(bar);
  });
  root.append(svg('line', { class: 'axis', x1: xs(0), x2: xs(0), y1: m.t, y2: H - m.b }),
    text(`Change of the junction temperature for ${percent} % more [K]`, { class: 'name', x: W / 2 + 40, y: H - 6, 'text-anchor': 'middle' }));
  return root;
}

/** Thin bar split into its parts. parts: {value, colour, label} */
export function splitBar(parts) {
  const total = parts.reduce((s, p) => s + p.value, 0), W = 560, gap = 2;
  const shown = parts.filter(p => p.value > 0), usable = W - gap * (shown.length - 1);
  const root = svg('svg', { viewBox: `0 0 ${W} 10`, class: 'split', role: 'img', preserveAspectRatio: 'none', 'aria-label': shown.map(p => `${p.label} ${(100 * p.value / total).toFixed(1)} %`).join(', ') });
  let x = 0;
  for (const p of shown) { const w = usable * p.value / total; root.append(svg('rect', { x, y: 0, width: Math.max(1, w), height: 10, fill: p.colour })); x += w + gap; }
  return root;
}
