// The input fields of tabs 1 and 2, built from the descriptions in pages.js.
import { h } from './charts.js';
import { short } from './drawing.js';
import { UNITS, TITLES, words } from './pages.js';
import { lookOf } from './looks.js';
import { ball } from './viewer.js';
import { G, O, R, M, inputs, typed, heat, idOf, saved, get, set, has, isEdited, show, parse, area, contentOf, errors, sweepSize, inWords, emissivity, radiationAdvice } from './state.js';

/** Set by app.js: changed() after every change, paint() to build the tab again, focus(dimension) */
export const page = { changed() {}, paint() {}, focus() {}, go() {} };

const opened = new Map();         // section -> opened or closed by the user

/** A group: one input file with its heading. */
export function fileGroup(file, { title = TITLES[file] ?? file, id, before } = {}) {
  const head = h('div', { class: 'head', id }, h('h2', {}, title), h('p', { class: 'file' }, file));
  if (inputs.broken[file]) return [head, before, h('div', { class: 'box bad' }, inputs.broken[file].split('\n').map(t => h('p', {}, t))), h('p', {}, 'Correct the file in a text editor and load this page again. Or press “Restore supplied inputs” at the bottom of the page, which puts the original files back.')];
  const { sections, gone } = contentOf(file);
  return [head, before, ...sections.map(s => section(file, s)),
    gone.length > 0 && h('p', { class: 'box' }, `This file does not have these settings: ${gone.join(', ')}. The solver uses its defaults for them. “Restore supplied inputs” puts them back.`)];
}

function section(file, s) {
  const content = [s.note && h('p', { class: 'section-note' }, s.note), s.grid && grid(file, s.grid), s.table && variables(file, s.rows),
    ...(s.table ? s.after ?? [] : s.rows ?? []).map(f => row(file, f))];
  if (s.mode || s.closed) return h('details', { class: 'section', open: opened.get(s.title) ?? (s.mode ? get(R, 'mode') === s.mode : false), ontoggle: e => opened.set(s.title, e.target.open) }, h('summary', {}, h('h3', {}, s.title)), content);
  return h('section', { class: 'section' }, h('h3', {}, s.title), content);
}

const slotFor = (...ids) => h('p', { class: 'error', 'data-for': ids.join(' '), id: 'slot-' + ids[0] });

function entry(file, f, extra = {}) {
  const id = idOf(file, f.path);
  return h('input', { type: 'text', inputmode: 'decimal', autocomplete: 'off', spellcheck: 'false', id, 'data-file': file, 'data-path': f.path,
    'aria-describedby': 'slot-' + (extra.slot ?? id), 'aria-label': extra.named ? f.label : null,
    value: typed.get(id)?.text ?? show(get(file, f.path), f.unit),
    oninput: e => {
      const p = parse(e.target.value, f);
      if (p.error) typed.set(id, { text: e.target.value, error: p.error });
      else { typed.delete(id); set(file, f.path, p.value); }
      page.changed();
    },
    onchange: e => { if (!typed.has(id)) e.target.value = show(get(file, f.path), f.unit); },
    onfocus: () => { if (f.dim) page.focus(f.dim); },
    onblur: () => page.focus(null) });
}

export function change(file, path, value, again) {
  set(file, path, value);
  if (path === 'mode') opened.clear();
  page.changed();
  if (again) page.paint();
}
const common = (file, f) => ({ id: idOf(file, f.path), 'data-file': file, 'data-path': f.path });

function row(file, f) {
  const id = f.path ? idOf(file, f.path) : null, note = f.live ? h('p', { class: 'note', 'data-live': f.live }) : f.note && h('p', { class: 'note' }, f.note);
  const wrap = (cls, ...kids) => h('div', { class: `row ${cls}`, 'data-needs': f.needs && idOf(file, f.needs) }, ...kids);
  const unit = UNITS[f.unit]?.name ?? '';
  if (f.kind === 'number') return wrap('', h('label', { for: id }, f.label), h('span', { class: 'symbol' }, f.symbol ?? ''), h('span', { class: 'entry' }, entry(file, f), h('span', { class: 'unit' }, unit)), note, slotFor(id));
  if (f.kind === 'word') return wrap('', h('label', { for: id }, f.label), h('span', { class: 'symbol' }), h('span', { class: 'entry wide' }, h('input', { ...common(file, f), type: 'text', value: String(get(file, f.path)), oninput: e => change(file, f.path, e.target.value) })), note);
  if (f.kind === 'choice') {
    const now = get(file, f.path), options = f.options.map(o => Array.isArray(o) ? o : [o, words(o)]);
    if (!options.some(o => o[0] === now)) options.push([now, String(now)]);
    return wrap('', h('label', { for: id }, f.label), h('span', { class: 'symbol' }, f.ball && materialBall(now, 26, idOf(file, f.path))), h('span', { class: 'entry wide' }, h('select', { ...common(file, f), onchange: e => change(file, f.path, e.target.value) }, options.map(([v, t]) => h('option', { value: v, selected: v === now }, t)))), note);
  }
  if (f.kind === 'material') return tiles(file, f);
  if (f.kind === 'tick') return wrap('tick', h('label', {}, h('input', { ...common(file, f), type: 'checkbox', checked: !!get(file, f.path), onchange: e => change(file, f.path, e.target.checked) }), f.label), note);
  if (f.kind === 'fixed') { const v = get(file, f.path); return wrap('', h('span', { class: 'label' }, f.label), h('span', { class: 'symbol' }), h('span', { class: 'entry wide fixed' }, Array.isArray(v) ? v.join(', ') : v === true ? 'yes' : v === false ? 'no' : String(v).replaceAll('_', ' ')), note); }
  if (f.kind === 'radio') return h('fieldset', { class: 'radio' }, f.options.map(([v, title, text]) => h('label', {}, h('input', { type: 'radio', name: id, id: `${id}=${v}`, value: v, checked: get(file, f.path) === v, onchange: () => { change(file, f.path, v, true); document.getElementById(`${id}=${v}`)?.focus(); } }), h('span', {}, h('b', {}, title), h('span', { class: 'key' }, v), h('span', { class: 'text' }, text)))));
  if (f.kind === 'list') {
    const now = get(file, f.path) ?? [];
    return h('fieldset', { class: 'row list', id }, h('legend', {}, f.label), h('div', {}, f.options.map(([v, t]) => h('label', {}, h('input', { type: 'checkbox', id: `${id}=${v}`, value: v, checked: now.includes(v), disabled: f.locked.includes(v), onchange: e => {
      const on = get(file, f.path).filter(x => x !== v); if (e.target.checked) on.push(v);
      const order = f.options.map(o => o[0]);
      change(file, f.path, saved(file, f.path).filter(x => on.includes(x)).concat(order.filter(x => on.includes(x) && !saved(file, f.path).includes(x))));
    } }), t))), note, slotFor(id));
  }
  if (f.kind === 'count') return h('p', { class: 'live', 'data-live': 'count' });
  if (f.kind === 'held') return h('p', { class: 'live', hidden: !get(G, 'design_variables/S/fixed') }, 'The spacing is marked as fixed on tab 1. This calculation varies it all the same.');
  if (f.kind === 'ranges') return h('p', { class: 'live' }, 'The ranges of spacing, thickness and height are on tab 1, under Fins. ', h('button', { type: 'button', class: 'plain', onclick: () => page.go(1, idOf(G, 'design_variables/S/range/0')) }, 'Go to the ranges'));
  if (f.kind === 'advice') return h('div', { class: 'box', 'data-advice': '' });
  if (f.kind === 'heat') return heatRow(file, f);
  return null;
}

// ── materials: the same colours as in the drawings ────────────────────────────
const lookOfName = name => lookOf(name, { epsilon: get(M, `materials/${name}/epsilon`), colour: get(M, `materials/${name}/colour`) });
/** Ball in the look of a material. follow: id of a field whose material it shows */
const materialBall = (name, size, follow) => { const image = ball(lookOfName(name), size); image.dataset.material = name; if (follow) image.dataset.follow = follow; return image; };

/** One tile for each material, with its look and its conductivity */
function tiles(file, f) {
  const now = get(file, f.path), id = idOf(file, f.path), options = f.options.includes(now) ? f.options : [...f.options, now];
  return h('fieldset', { class: 'tiles', id, 'data-file': file, 'data-path': f.path }, h('legend', {}, f.label),
    options.map(name => h('label', {}, h('input', { type: 'radio', name: id, value: name, checked: name === now, onchange: () => change(file, f.path, name) }), h('span', { class: 'tile' }, materialBall(name, 34), h('span', {}, h('b', {}, words(name)), h('small', { 'data-k': name }))))));
}

/** Heat as a flux, as the file has it, or as a load in watts. */
function heatRow(file, f) {
  const id = idOf(file, f.path), by = v => () => {
    heat.by = v; heat.load = Number((get(file, f.path) * area()).toPrecision(8));
    typed.delete(id); try { localStorage.setItem('heat', v); } catch { /* the choice is not kept */ }
    page.paint(); document.getElementById(v === 'load' ? 'heat-load' : id)?.focus();
  };
  const option = (v, text) => h('label', {}, h('input', { type: 'radio', name: 'heat-by', value: v, checked: heat.by === v, onchange: by(v) }), text);
  const input = heat.by === 'flux' ? entry(file, f) : h('input', { type: 'text', inputmode: 'decimal', autocomplete: 'off', id: 'heat-load', 'aria-describedby': 'slot-' + id,
    value: typed.get(id)?.text ?? String(heat.load),
    oninput: e => {
      const p = parse(e.target.value, { rule: { gt: 0 } });
      if (p.error) typed.set(id, { text: e.target.value, error: p.error }); else { typed.delete(id); heat.load = p.value; }
      page.changed();
    } });
  return h('div', {},
    h('fieldset', { class: 'row either' }, h('legend', {}, 'Enter the heat as'), h('div', {}, option('flux', 'flux in W/m²'), option('load', 'load in W'))),
    h('div', { class: 'row' }, h('label', { for: heat.by === 'flux' ? id : 'heat-load' }, heat.by === 'flux' ? 'Heat flux' : 'Heat load'), h('span', { class: 'symbol' }, heat.by === 'flux' ? 'q″' : 'Q'),
      h('span', { class: 'entry' }, input, h('span', { class: 'unit' }, heat.by === 'flux' ? 'W/m²' : 'W')),
      h('p', { class: 'note' }, heat.by === 'flux' ? 'Heat load divided by the base area. That is ' : 'The load stays the same if the base changes. That is ', h('span', { 'data-live': heat.by === 'flux' ? 'load' : 'flux' }), '.'), slotFor(id)));
}

function variables(file, rows) {
  return h('table', { class: 'variables' },
    h('thead', {}, h('tr', {}, h('td'), h('th', { scope: 'col' }, 'Value'), h('th', { scope: 'col' }, 'Range for sweep and optimiser'), h('th', { scope: 'col' }, 'Fixed'))),
    h('tbody', {}, rows.map(r => {
      const ids = [r.value, r.low, r.high, r.keep].map(f => idOf(file, f.path));
      return [h('tr', {}, h('th', { scope: 'row' }, h('label', { for: ids[0] }, r.label), h('span', { class: 'symbol' }, r.symbol)),
        h('td', {}, entry(file, r.value, { slot: ids[0] }), h('span', { class: 'unit' }, 'mm')),
        h('td', {}, entry(file, r.low, { slot: ids[0], named: true }), h('span', { class: 'to' }, 'to'), entry(file, r.high, { slot: ids[0], named: true }), h('span', { class: 'unit' }, 'mm')),
        h('td', { class: 'middle' }, h('input', { ...common(file, r.keep), type: 'checkbox', 'aria-label': r.keep.label, checked: !!get(file, r.keep.path), onchange: e => change(file, r.keep.path, e.target.checked) }))),
      h('tr', { class: 'under' }, h('td', { colSpan: 4 }, r.note && h('p', { class: 'note' }, r.note), slotFor(...ids)))];
    })));
}

/** What a material is used for in this design. */
function useOf(name) {
  const on = path => get(G, `thermal_stack/${path}/enabled`);
  return [get(G, 'material') === name && 'fins', get(G, 'thermal_stack/base_plate/material') === name && 'base', on('tim') && get(G, 'thermal_stack/tim/material') === name && 'interface'].filter(Boolean).join(', ');
}

function grid(file, g) {
  const all = g.rows.flatMap(([, cells]) => cells.map(f => idOf(file, f.path)));
  return h('div', { class: 'grid-wrap' }, h('table', { class: 'grid' },
    h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, g.corner), g.columns.map(c => { const [a, b] = c.split('\n'); return h('th', { scope: 'col' }, a, h('span', { class: 'unit' }, b)); }))),
    h('tbody', {}, g.rows.map(([name, cells, tint]) => h('tr', {}, h('th', { scope: 'row' }, file === M ? h('span', { class: 'material' }, materialBall(name, 26), h('span', {}, words(name), h('span', { class: 'use', 'data-use': name }, useOf(name))),
      tint && h('input', { ...common(file, tint), type: 'color', title: 'Colour in the drawings', 'aria-label': tint.label, value: get(file, tint.path), oninput: e => change(file, tint.path, e.target.value) })) : name), cells.map(f => h('td', {}, entry(file, f, { slot: all[0], named: true }))))))), slotFor(...all));
}

// ── messages at the fields, and what the page derives from other fields ───────
const LIVE = {
  surroundings: () => has(R) && !get(R, 'radiation/enabled') ? 'Has no effect while radiation is off.' : 'Walls and objects that the fins face. Use the gas temperature unless they are warmer or colder.',
  load: () => !has(G) ? 'unknown while geometry.yaml cannot be read' : `${short(get(O, 'heat_flux/value') * area(), 3)} W on the base of ${short(area() * 1e4, 2)} cm²`,
  flux: () => !has(G) ? 'unknown while geometry.yaml cannot be read' : `${short(get(O, 'heat_flux/value'), 2)} W/m² on the base of ${short(area() * 1e4, 2)} cm²`,
  count: () => { const s = sweepSize(); return s.designs ? `These settings give ${s.designs.toLocaleString('en-GB')} designs with ${s.low} to ${s.high} fins. The run takes about ${inWords(s.seconds)}.` : 'These settings give no design. Check the range of the spacing on tab 1.'; },
};

export function marks(main) {
  const bad = errors();
  for (const input of main.querySelectorAll('[data-file]')) {
    input.setAttribute('aria-invalid', bad.has(input.id) ? 'true' : 'false');
    input.classList.toggle('changed', isEdited(input.dataset.file, input.dataset.path));
  }
  for (const slot of main.querySelectorAll('.error')) slot.textContent = slot.dataset.for.split(' ').map(i => bad.get(i)).find(Boolean) ?? '';
  for (const node of main.querySelectorAll('[data-live]')) node.textContent = LIVE[node.dataset.live]();
  for (const node of main.querySelectorAll('[data-use]')) node.textContent = useOf(node.dataset.use);
  for (const node of main.querySelectorAll('[data-k]')) { const k = get(M, `materials/${node.dataset.k}/k`); node.textContent = k === undefined ? '' : `${short(k, 1)} W/m·K`; }
  for (const node of main.querySelectorAll('[data-material]')) { const name = node.dataset.follow ? get(...node.dataset.follow.split('|')) : node.dataset.material; ball(lookOfName(name), node.width, node); }
  for (const node of main.querySelectorAll('.tiles')) node.style.setProperty('--tone', lookOfName(get(node.dataset.file, node.dataset.path)).flat);
  for (const node of main.querySelectorAll('[data-advice]')) {
    const advice = radiationAdvice(); node.hidden = !advice;
    if (advice) node.replaceChildren(h('p', {}, advice === 'off' ? 'Kim’s correlation already contains the radiation of the bare aluminium sinks that it was fitted to. With radiation on, this part counts twice and the temperature comes out too low. For bare metal, switch radiation off.'
      : get(R, 'correlation') === 'kim_2003' ? `The fins have an emissivity of ${short(emissivity())}. Kim’s correlation contains the radiation of bare metal only, so the temperature comes out too high.` : 'This correlation describes convection only. With radiation off, the temperature comes out too high.'),
      h('button', { type: 'button', onclick: () => change(R, 'radiation/enabled', advice === 'on', true) }, `Switch radiation ${advice}`));
  }
  for (const node of main.querySelectorAll('[data-needs]')) {
    const on = !!get(...node.dataset.needs.split('|'));
    node.classList.toggle('off', !on);
    node.querySelectorAll('input,select').forEach(i => { i.disabled = !on; });
  }
}
