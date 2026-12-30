// Heat Sink Studio. Three tabs: the design with its materials and gases, the operating
// conditions with the run, and the results. This file holds the tabs and runs the solver.
import { drawing, geometryOf, temperatureField, short } from './drawing.js';
import { useLooks } from './looks.js';
import { has3D, whenTrouble } from './viewer.js';
import { designView, benchView, highlight, looksFor, tonesOf } from './scenes.js';
import { h, present, hideTip } from './charts.js';
import { MODES, CORRELATIONS, words } from './pages.js';
import { G, O, R, M, inputs, typed, heat, idOf, get, set, has, countEdits, dirty, pack, forget, take, area, syncLoad, errors, duration, inWords, radiationAdvice } from './state.js';
import { page, fileGroup, marks } from './fields.js';
import { shown, openRun, compare, finding, resultTab, geometryOfRun } from './results.js';
import { call } from './server.js';

const $ = selector => document.querySelector(selector);
const main = $('main'), aside = $('aside'), panel = $('#panel');

let tab = 1;                      // the open tab
const place = { 1: 0, 2: 0, 3: 0 };   // how far each tab is scrolled
let gas = null;                   // gas whose table is open on tab 1
let active = null;                // dimension that belongs to the field in use
let job = null;                   // the run in progress
let outcome = null;               // how the last run of this session ended
let message = null;

let starting = false;             // Run has been pressed, and the server checks the inputs

/** A run of the user that can be opened, not one of the examples */
const own = r => r.run.startsWith('run_') && !r.damaged;
/** On which tab a file has its fields */
const tabOf = file => file === O || file === R ? 2 : 1;
const gasFiles = () => Object.values(inputs.gases);

// ── top bar ───────────────────────────────────────────────────────────────────
const say = (text, kind = '') => { message = text ? { text, kind } : null; header(); };
const plural = (n, one, many) => n === 1 ? one : `${n} ${many}`;

function header() {
  const bad = [...errors().keys()].map(id => tabOf(id.split('|')[0])), n = countEdits();
  const state = {
    1: has(G) ? design() : 'geometry.yaml cannot be read',
    2: has(O) && has(G) ? `${load()}, ${get(O, 'fluid')} at ${temperature('ambient/T_inf/value')}` : '',
    3: job ? `Running, ${Math.floor(job.seconds)} s` : shown.run ? finding(shown.run)[0] : shown.runs.some(own) ? 'Earlier runs' : 'No result yet',
  };
  for (const i of [1, 2, 3]) {
    const button = $(`#tab-${i}`), wrong = bad.filter(t => t === i).length, line = button.querySelector('small');
    button.setAttribute('aria-selected', String(tab === i)); button.tabIndex = tab === i ? 0 : -1;
    line.textContent = wrong ? plural(wrong, 'One value needs attention', 'values need attention') : state[i];
    line.className = wrong ? 'bad' : '';
  }
  const note = $('#note');
  note.textContent = message?.text ?? (n ? plural(n, 'One change is not saved', 'changes are not saved') : '');
  note.className = message?.kind ?? '';
  $('#save').disabled = !n || bad.length > 0 || !!job;
  $('#undo').hidden = !dirty();
}

const size = v => short(get(G, v) * 1e3);
const geometry = () => geometryOf({ L: get(G, 'footprint/L/value'), W: get(G, 'footprint/W/value'), ...Object.fromEntries(['b', 't', 'S'].map(k => [k, get(G, `design_variables/${k}/value`)])),
  tBase: get(G, 'thermal_stack/base_plate/thickness/value') ?? 0, tim: get(G, 'thermal_stack/tim/enabled') ? get(G, 'thermal_stack/tim/thickness/value') : 0,
  component: !!(get(G, 'thermal_stack/tim/enabled') || get(G, 'thermal_stack/r_jc/enabled')) });
/** Does every length hold a number? A file that somebody has edited may hold a word instead */
const drawable = g => [g.L, g.W, g.b, g.t, g.S, g.tBase, g.tim].every(Number.isFinite);
const design = () => !drawable(geometry()) ? 'A dimension is not a number' : `${geometry().N} fins on ${size('footprint/L/value')} × ${size('footprint/W/value')} mm, ${words(get(G, 'material'))}`;
const load = () => `${short(get(O, 'heat_flux/value') * area(), 2)} W`;
const temperature = path => `${short(get(O, path) - 273.15, 1)} °C`;
const material = name => ({ name, epsilon: get(M, `materials/${name}/epsilon`), colour: get(M, `materials/${name}/colour`) });
const materials = () => ({ fins: material(get(G, 'material')), base: material(get(G, 'thermal_stack/base_plate/material') ?? get(G, 'material')), tim: material(get(G, 'thermal_stack/tim/material') ?? 'tim') });

// ── tabs ──────────────────────────────────────────────────────────────────────
/** Open a tab. field: id of an input to go to */
function go(to, field) {
  place[tab] = main.scrollTop; hideTip();
  if (field) { const file = field.split('|')[0], name = Object.keys(inputs.gases).find(k => inputs.gases[k] === file); if (name) gas = name; }
  tab = to;
  try { history.replaceState(null, '', `#${to}`); } catch { /* the address stays */ }
  if (to === 3 && !job && !shown.run && !shown.problem) {
    const last = shown.runs.find(own);
    if (last) { openRun(last.run).then(paint); return; }
  }
  paint();
  const node = field && document.getElementById(field === idOf(O, 'heat_flux/value') && heat.by === 'load' ? 'heat-load' : field);
  if (node) { node.closest('details')?.setAttribute('open', ''); (node.matches('fieldset') ? node.querySelector('input:checked') ?? node.querySelector('input') : node).focus({ preventScroll: true }); node.select?.(); node.scrollIntoView({ block: 'center' }); }
  else main.scrollTop = place[to];
  if (to === 3 && !job) compare().then(changed => { if (changed) paint(); }, () => {});
}

function paint() {
  header();
  panel.className = `tab-${tab}`; panel.setAttribute('aria-labelledby', `tab-${tab}`);
  const top = main.scrollTop;
  main.replaceChildren(...present(tab === 1 ? tabOne() : tab === 2 ? tabTwo() : resultTab(job)));
  main.scrollTop = top;
  side(); marks(main);
  const about = inputs.about;
  $('#about').replaceChildren(h('span', {}, `Solver v${about.version ?? ''}`), h('span', {}, `Inputs in ${about.folder ?? ''}`), h('span', {}, `Results in ${about.output ?? ''}`));
}

/** After a change: everything except the fields themselves. */
function changed() {
  message = null;
  if (outcome?.state === 'refused') outcome = null;
  if (heat.by === 'load' && has(O) && !typed.has(idOf(O, 'heat_flux/value'))) set(O, 'heat_flux/value', Number((heat.load / area()).toPrecision(12)));
  header(); side(); marks(main);
}
Object.assign(page, { changed, paint, go, say, focus: key => { active = key; highlight(key); for (const n of aside.querySelectorAll('.dim')) n.classList.toggle('on', n.dataset.key === key); } });

/** Links to the groups of a tab */
const jump = entries => h('nav', { class: 'jump', 'aria-label': 'On this tab' }, entries.map(([title, id]) => h('button', { type: 'button', class: 'plain', onclick: () => document.getElementById(id).scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }) }, title)));

function tabOne() {
  const names = Object.keys(inputs.gases), used = get(O, 'fluid');
  gas ??= names.includes(used) ? used : names[0];
  const choose = h('fieldset', { class: 'choice gases' }, h('legend', {}, 'Table of'), names.map(n => h('button', { type: 'button', 'aria-pressed': String(n === gas), onclick: () => { gas = n; paint(); document.querySelector('.gases [aria-pressed=true]').focus(); } }, n, n === used && h('span', { class: 'use' }, 'in use'))));
  const others = Object.keys({ ...inputs.disk, ...inputs.broken }).filter(f => ![G, O, R, M, ...gasFiles()].includes(f));
  return [jump([['Geometry', 'group-geometry'], ['Solid materials', 'group-solids'], ['Gases', 'group-gases']]),
    fileGroup(G, { id: 'group-geometry' }), fileGroup(M, { id: 'group-solids' }), fileGroup(inputs.gases[gas], { title: 'Gases', id: 'group-gases', before: choose }),
    others.map(f => fileGroup(f, { title: f.replace('.yaml', '').replaceAll('_', ' ') })),
    h('p', { class: 'next' }, h('button', { type: 'button', class: 'go', onclick: () => { place[2] = 0; go(2); } }, 'Next: operating conditions and run'))];
}

const tabTwo = () => [jump([['Operating conditions', 'group-operating'], ['Run configuration', 'group-run']]), fileGroup(O, { id: 'group-operating' }), fileGroup(R, { id: 'group-run' })];

// ── right-hand side of tab 1: the design in 3D ────────────────────────────────
const cell = (label, value, cls) => h('div', { class: cls }, h('dt', {}, label), h('dd', {}, value));
const FIELD = { L: 'footprint/L/value', W: 'footprint/W/value', b: 'design_variables/b/value', t: 'design_variables/t/value', S: 'design_variables/S/value', tBase: 'thermal_stack/base_plate/thickness/value',
  fins: 'material', base: 'thermal_stack/base_plate/material', tim: 'thermal_stack/tim/material', component: 'thermal_stack/r_jc/enabled' };
/** Go to the field that belongs to something in a drawing */
const open = key => key in FIELD ? go(1, idOf(G, FIELD[key])) : go(2, idOf(O, { heat: 'heat_flux/value', gas: 'ambient/T_inf/value', surroundings: 'ambient/T_surr/value' }[key]));

function side() {
  aside.replaceChildren(...present(tab === 1 ? sketch() : tab === 2 ? runPanel() : []));
}

function sketch() {
  if (!has(G)) return [h('p', { class: 'box bad' }, 'geometry.yaml cannot be read, so there is nothing to draw.')];
  if (!drawable(geometry())) return [h('p', { class: 'box bad' }, 'A dimension is not a number, so there is nothing to draw.')];
  const g = geometry(), rho = key => get(M, `materials/${get(G, key)}/rho`) ?? NaN, slim = g.b / g.S;
  const mass = (g.N * g.L * g.b * g.t * rho('material') + g.L * g.W * g.tBase * rho('thermal_stack/base_plate/material')) * 1e-6;
  const gasName = get(O, 'fluid') ?? 'gas';
  const block = h('dl', { class: 'title-block' }, cell('Fins', String(g.N)), cell('Mass', Number.isFinite(mass) ? `${mass.toFixed(0)} g` : 'unknown'), cell('Heat load', has(O) ? load() : ''),
    cell('Height / spacing', short(slim, 2), slim < 5 ? 'low' : ''), cell('Height / thickness', short(g.b / g.t, 1)), cell('Bare edge, each side', `${short(g.edge, 2)} mm`));
  const low = slim < 5 && h('p', { class: 'aside-note' }, 'Height / spacing is below 5, so the run will report one failed check. With the correlation of Kim you can still use the result.');
  if (has3D()) return [designView({ g, materials: materials(), gas: gasName, active, onPick: open, onPart: open, notes: [block, low].filter(Boolean) })];
  return [h('figure', { class: 'flat' }, h('figcaption', {}, 'Your design'), drawing(g, { gas: gasName, active, onPick: open, tones: tonesOf(looksFor(materials())) }), block), low,
    h('p', { class: 'aside-note' }, 'The drawing follows your inputs. Each view has its own scale. Click a dimension to change it. This browser cannot show the 3D view, which needs WebGL 2.')];
}

// ── right-hand side of tab 2: the run ─────────────────────────────────────────
const fact = (name, value) => h('div', {}, h('dt', {}, name), h('dd', {}, value));

function runPanel() {
  const bad = [...errors().keys()], broken = Object.keys(inputs.broken), ready = !bad.length && !broken.length;
  const mode = MODES.find(m => m[0] === get(R, 'mode'))?.[1], correlation = CORRELATIONS.find(c => c[0] === get(R, 'correlation'))?.[1] ?? get(R, 'correlation');
  const rad = get(R, 'radiation/enabled') ? get(R, 'radiation/reflections') === false ? 'on, without reflections' : 'on, with reflections' : 'off', advice = radiationAdvice();
  return [has3D() && has(G) && has(O) && drawable(geometry()) && bench(), h('section', { class: `run-panel${!job && outcome ? ' done' : ''}`, 'aria-label': 'Run' },
    h('h2', {}, 'Run the solver'),
    has(G) && has(O) && has(R) && h('dl', { class: 'summary' }, fact('Design', `${design()}, ${['b', 't', 'S'].map(k => `${k} ${size(`design_variables/${k}/value`)}`).join(', ')} mm`),
      fact('Heat', `${load()}, ${short(get(O, 'heat_flux/value'), 2)} W/m²`), fact('Gas', `${get(O, 'fluid')} at ${temperature('ambient/T_inf/value')} and ${short(get(O, 'ambient/pressure/value') / 1e5)} bar`),
      fact('Calculate', mode), fact('Correlation', correlation), fact('Radiation', advice ? [rad, h('button', { type: 'button', class: 'plain', onclick: () => go(2, idOf(R, 'radiation/enabled')) }, 'Check this')] : rad)),
    h('p', { class: 'buttons' }, h('button', { type: 'button', id: 'run', class: job ? 'go stop' : 'go', disabled: !ready && !job, onclick: run }, job ? 'Stop' : 'Run'),
      h('span', { id: 'progress', class: 'note' }, job ? progress() : starting ? CHECKING : ready ? `Takes about ${inWords(duration())}. Saves your inputs first.` : '')),
    job && h('div', { class: 'moving', 'aria-hidden': 'true' }),
    !ready && h('div', { class: 'box bad' }, h('p', {}, broken.length ? `${broken.join(', ')} cannot be read.` : plural(bad.length, 'One value needs attention before the solver can run.', 'values need attention before the solver can run.')),
      h('button', { type: 'button', onclick: () => broken.length ? go(tabOf(broken[0])) : go(tabOf(bad[0].split('|')[0]), bad[0]) }, bad.length > 1 ? 'Show the first' : 'Show it')),
    !job && outcome && ending(outcome),
    (job || outcome?.lines) && h('details', { class: 'log', hidden: !(job ?? outcome).lines.length, open: !!job || logOpen, ontoggle: e => { if (!job) logOpen = e.target.open; } }, h('summary', {}, 'What the solver prints'), h('pre', { id: 'log' }, (job ?? outcome).lines.join('\n'))))];
}
/** The 3D view of tab 2: the conditions on the design; after a run, the result until an input changes */
function bench() {
  const r = !job && outcome?.state === 'finished' && !dirty() ? shown.run : null, d = r && shown.design, C = T => `${(T - 273.15).toFixed(1)} °C`, layers = r && (r.stack.tim.enabled || r.stack.r_jc.enabled);
  const result = d && { g: geometryOfRun(r, d), materials: r.materials, field: temperatureField(d, r.t_base * 1e3), texts: { tip: C(d.T_tip), back: C(d.T_hs_base_bottom), where: layers ? 'at the back of the base plate' : 'at the heat source' } };
  return benchView({ g: geometry(), materials: materials(), gas: get(O, 'fluid'), onPick: open, running: !!job, result,
    facts: { heat: [load(), `${short(get(O, 'heat_flux/value'), 1)} W/m² over the back`], gas: [`${words(get(O, 'fluid'))}, ${temperature('ambient/T_inf/value')}`, `${short(get(O, 'ambient/pressure/value') / 1e5)} bar`], surroundings: (!has(R) || get(R, 'radiation/enabled')) && [temperature('ambient/T_surr/value'), 'surroundings, for the radiation'] } });
}
let logOpen = false;
const CHECKING = 'Checking the inputs';
const progress = () => `Running, ${Math.floor(job.seconds)} s of about ${inWords(job.expected)}`;

function ending({ state, text, seconds }) {
  if (state === 'refused') return h('div', { class: 'box bad', role: 'alert' }, h('p', {}, h('b', {}, 'The solver has not started.')), text.split('\n').map(t => h('p', {}, t)));
  if (state === 'stopped') return h('div', { class: 'box' }, h('p', {}, h('b', {}, 'You stopped the run.')), h('p', {}, 'Its unfinished folder in the output folder holds no result.'));
  if (state === 'failed') return h('div', { class: 'box bad' }, h('p', {}, h('b', {}, 'The solver stopped with an error.')), h('p', {}, text));
  if (!shown.run) return h('div', { class: 'box bad' }, h('p', {}, shown.problem?.text ?? 'The result cannot be read.'));
  const [found, rest] = text;
  return h('div', { class: 'complete', id: 'complete' }, h('p', { class: 'big' }, 'The solution is complete.'), h('p', {}, h('b', {}, found), rest), h('p', { class: 'note' }, `Calculated in ${seconds.toFixed(1)} s.${dirty() ? ' The inputs have changed since then.' : ''}`),
    h('button', { type: 'button', class: 'go', onclick: () => { place[3] = 0; go(3); } }, 'Show the results'));
}

// ── running ───────────────────────────────────────────────────────────────────
async function save() {
  if (errors().size) return;
  try { take(await call('/api/save', { changes: pack() })); say('Inputs saved', 'good'); paint(); } catch (e) { say(e.message, 'bad'); }
}

async function run() {
  if (starting) return;                                    // the second click of a double click
  if (job) { try { await call('/api/stop', {}); } catch (e) { say(e.message, 'bad'); } return; }
  const expected = duration();
  starting = true; $('#progress').textContent = CHECKING;
  try { take(await call('/api/run', { changes: pack() })); }
  catch (e) { starting = false; outcome = { state: 'refused', text: e.message }; message = null; header(); side(); return; }
  starting = false; watch(expected);
}

function watch(expected) {
  job = { lines: [], next: 0, seconds: 0, expected }; outcome = null; message = null; shown.run = shown.design = shown.problem = null;
  document.title = 'Running: Heat Sink Studio'; $('#live').textContent = 'The solver is running.';
  paint(); poll();
}

async function poll() {
  let s;
  try { s = await call(`/api/status?since=${job.next}`); job.silent = 0; }
  catch (e) {                                              // a computer that wakes up needs a moment
    if ((job.silent = (job.silent ?? 0) + 1) < 8) { setTimeout(poll, 500); return; }
    job = null; document.title = 'Heat Sink Studio'; say(e.message, 'bad'); paint(); return;
  }
  job.lines.push(...s.lines); job.next = s.next; job.seconds = s.seconds;
  if (s.state === 'running') {
    header();
    const log = $('#log'), text = $('#progress');
    if (text) text.textContent = progress();
    if (log && s.lines.length) { log.closest('details').hidden = false; log.textContent = job.lines.join('\n'); log.scrollTop = log.scrollHeight; }
    setTimeout(poll, 250); return;
  }
  const { lines, seconds } = job;
  if (s.state === 'finished') { try { shown.runs = await call('/api/runs'); } catch { /* the old list stays */ } await openRun(s.run); }
  job = null; logOpen = false;
  outcome = { state: s.state, seconds, lines, text: s.state === 'finished' ? shown.run && finding(shown.run) : [...lines].reverse().find(l => l.trim()) ?? 'It gave no message.' };
  document.title = s.state === 'finished' ? 'Complete: Heat Sink Studio' : 'Heat Sink Studio';
  $('#live').textContent = s.state === 'finished' ? 'The solution is complete.' : s.state === 'stopped' ? 'You stopped the run.' : 'The solver stopped with an error.';
  if (tab === 1) { say(s.state === 'finished' ? 'The solution is complete' : $('#live').textContent, s.state === 'finished' ? 'good' : 'bad'); return; }
  paint();
  $('#complete')?.scrollIntoView({ block: 'nearest' });
}

// ── start ─────────────────────────────────────────────────────────────────────
for (const i of [1, 2, 3]) {
  $(`#tab-${i}`).addEventListener('click', () => go(i));
  $(`#tab-${i}`).addEventListener('keydown', e => {
    const to = { ArrowRight: i % 3 + 1, ArrowLeft: (i + 1) % 3 + 1, Home: 1, End: 3 }[e.key];
    if (to) { e.preventDefault(); go(to); $(`#tab-${to}`).focus(); }
  });
}
$('#save').addEventListener('click', save);
$('#undo').addEventListener('click', () => { forget(); message = null; paint(); });
$('#restore').addEventListener('click', () => $('#ask').showModal());
$('#ask').addEventListener('click', async e => {
  if (!e.target.value) return;
  $('#ask').close();
  if (e.target.value === 'yes') try { take(await call('/api/restore', {})); heat.by = 'flux'; paint(); say('The supplied inputs are back', 'good'); } catch (x) { say(x.message, 'bad'); }
});
addEventListener('beforeunload', e => { if (dirty()) { e.preventDefault(); e.returnValue = true; } });

whenTrouble(() => paint());                              // the 3D view has failed: show the line drawings
try {
  const data = await call('/api/inputs');
  useLooks(data.looks); take(data);
  try { if (localStorage.getItem('heat') === 'load') heat.by = 'load'; } catch { /* the choice was not kept */ }
  syncLoad();
  shown.runs = await call('/api/runs');
  if ((await call('/api/status?since=0')).state === 'running') { tab = 2; watch(duration()); }      // the page was loaded again
  else go({ '#2': 2, '#3': 3 }[location.hash] ?? 1);
} catch (e) { main.replaceChildren(h('p', { class: 'box bad' }, e.message)); }
