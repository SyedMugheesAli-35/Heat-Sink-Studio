// Tab 3: the result of a run. First what the chosen calculation has found, then the geometry
// and the temperature map of a design, its checks, and the files of the run.
import { geometryOf, temperatureField, finCount, short } from './drawing.js';
import { h, sweepChart, progressChart, changeChart, splitBar } from './charts.js';
import { MODES, CHECKS, FILE_NAMES } from './pages.js';
import { G, R, idOf, typed, set, dirty, inputs } from './state.js';
import { page } from './fields.js';
import { call, addressOf } from './server.js';
import { geometrySheet, temperatureSheet } from './sheets.js';
import { looksFor, portrait } from './scenes.js';
import { mapColours, has3D, when3D } from './viewer.js';

export const shown = {
  runs: [],                       // every run in the output folder, the newest first
  run: null, design: null,        // the run on the page, and which of its designs
  text: null,                     // words and figures of the two sheets
  problem: null,                  // {title, text}: why there is nothing to show
};

const C = (T, digits = 2) => (T - 273.15).toFixed(digits);
const stamp = t => { const m = /^(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)/.exec(t); return m ? `${Number(m[3])} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][m[2] - 1]}${Number(m[1]) === new Date().getFullYear() ? '' : ' ' + m[1]}, ${m[4]}:${m[5]}:${m[6]}` : ''; };
const modeName = m => MODES.find(x => x[0] === m)?.[1] ?? m;
const nameOfRun = r => r.damaged ? `${r.run}, damaged` : r.run.startsWith('run_') ? `${stamp(r.time)}, ${modeName(r.mode).toLowerCase()}` : r.run.replaceAll('_', ' ');
const failedOf = d => Object.entries(d.flags).filter(([k, v]) => v === false && k !== 'all_ok').map(([k]) => k);

// ── opening a run and choosing a design ───────────────────────────────────────
/** The coolest design; one that has not converged counts only if there is no other */
const coolestOf = designs => { const good = designs.filter(d => d.flags.converged); return (good.length ? good : designs).reduce((a, b) => b.T_junction < a.T_junction ? b : a); };
const preferred = r => r.mode === 'optimize' ? r.best : r.mode === 'sweep' ? coolestOf(r.designs) : r.base;

export async function openRun(name) {
  Object.assign(shown, { run: null, design: null, text: null, problem: null });
  try {
    const r = await call('/api/results?run=' + encodeURIComponent(name));
    r.version = inputs.version;
    await choose(preferred(r), r);
  } catch (e) { shown.problem = { title: 'This run cannot be shown', text: e.message, run: name }; }
}

async function choose(design, run = shown.run) {
  const text = await call(`/api/sheets?run=${encodeURIComponent(run.run)}&design=${design.key}`);
  Object.assign(shown, { run, design, text });
}
const pick = async design => { try { await choose(design); page.paint(); } catch (e) { page.say(e.message, 'bad'); } };

/** Has an input changed since this run? Asks the server again if the files have changed. */
export async function compare() {
  const r = shown.run;
  if (!r || r.version === inputs.version) return false;
  const before = r.changed;
  r.changed = (await call('/api/changed?run=' + encodeURIComponent(r.run))).changed; r.version = inputs.version;
  return r.changed !== before;
}

/** Lengths of a design of a run, for the drawings */
export const geometryOfRun = (r, d) => geometryOf({ L: d.L, W: d.W, b: d.b, t: d.t, S: d.S, tBase: r.t_base, tim: r.stack.tim.enabled ? r.stack.tim.t : 0, component: r.stack.tim.enabled || r.stack.r_jc.enabled });

/** Copy S, t and b of a design into the inputs. Rounded down to 1 µm, so that no fin is lost. */
function adopt(d) {
  const down = x => Math.floor(x * 1e6 + 1e-6) / 1e6;
  let { S, t, b } = d;
  if (finCount(d.W, down(S), down(t)) === d.N) { S = down(S); t = down(t); b = down(b); }
  for (const [k, v] of Object.entries({ S, t, b })) { typed.delete(idOf(G, `design_variables/${k}/value`)); set(G, `design_variables/${k}/value`, Number(v.toPrecision(12))); }
  set(R, 'mode', 'single_point');
  page.go(1); page.say('S, t and b are in the inputs. Press Run on tab 2 to calculate this design.', 'good');
}

// ── what a run has found, in one sentence ─────────────────────────────────────
const INPUT = { b: 'Fin height', t: 'Fin thickness', S: 'Spacing', q_flux: 'Heat flux', T_inf: 'Gas temperature', T_surr: 'Surroundings', p: 'Pressure', epsilon: 'Emissivity', L: 'Length', W: 'Width' };
const changes = r => r.sensitivity.rows.filter(x => x.response === 'T_junction').map(x => ({ v: x.variable, label: INPUT[x.variable] ?? x.variable, change: x.dY_dX * x.X0 * r.sensitivity.perturbation_pct / 100, log: x.S_log, x0: x.X0, fins: [x.N_minus, x.N_plus] })).sort((a, b) => Math.abs(b.change) - Math.abs(a.change));
const percent = r => Number(r.sensitivity.perturbation_pct.toPrecision(6));

export function finding(r) {
  const best = preferred(r), n = failedOf(best).length, checks = n ? `${n} of 10 checks failed.` : 'All ten checks passed.';
  if (r.mode === 'sweep') return [`${best.N} fins are coolest: ${C(best.T_junction, 1)} °C`, ` at the junction, against ${C(r.base.T_junction, 1)} °C with the ${r.base.N} fins of the design in the inputs.`];
  if (r.mode === 'optimize' && !r.limits_met) return ['No design meets your limits', best.flags.converged ? `. The coolest one that can be made reaches ${C(best.T_junction, 1)} °C at the junction, and the limit is ${C(r.T_limit, 1)} °C.` : '. The solver found no result for any of them.'];
  if (r.mode === 'optimize') return [`${C(best.T_junction, 1)} °C is the coolest`, ` that your limits allow, ${(r.base.T_junction - best.T_junction).toFixed(1)} K cooler than the design in the inputs.`];
  if (r.mode === 'sensitivity') {
    const rows = changes(r), top = rows.find(x => !x.v.startsWith('T_')) ?? rows[0];
    return [`${top.label} matters most${rows.some(x => x.v.startsWith('T_')) ? ', apart from the temperatures' : ''}: ${top.change > 0 ? '+' : '−'}${Math.abs(top.change).toFixed(1)} K`, ` at the junction for ${percent(r)} % more.`];
  }
  return [`${C(best.T_base, 1)} °C at the foot of the fins`, `, ${(best.T_base - best.T_inf).toFixed(1)} K above the ${r.meta.fluid}. ${checks}`];
}

// ── the page ──────────────────────────────────────────────────────────────────
const table = (cls, head, rows) => h('table', { class: cls }, head && h('thead', {}, h('tr', {}, head.map(c => h('th', { scope: 'col' }, c)))), h('tbody', {}, rows));
const line = (name, value) => h('tr', {}, h('th', { scope: 'row' }, name), h('td', {}, value));

export function resultTab(job) {
  const { runs, run: r, design: d, problem } = shown;
  const open = async e => { await openRun(e.target.value); page.paint(); };
  const picker = runs.length > 0 && h('label', { class: 'picker' }, 'Run', h('select', { id: 'runs', disabled: !!job, onchange: open },
    !r && h('option', { value: '', selected: true, disabled: true }, problem?.run ?? 'choose'), runs.map(x => h('option', { value: x.run, selected: x.run === r?.run }, nameOfRun(x)))));
  if (job) return [h('div', { class: 'head' }, h('h2', {}, 'The solver is running')), h('p', {}, 'The result appears here when it is finished. Tab 2 shows the progress.')];
  if (problem) return [h('div', { class: 'head' }, h('h2', {}, problem.title), picker), h('p', { class: 'box bad' }, problem.text)];
  if (!r) {
    const examples = MODES.flatMap(([m]) => runs.filter(x => x.run.startsWith('example_') && x.mode === m));
    return [h('div', { class: 'head' }, h('h2', {}, 'There is no result yet')), h('p', {}, 'Press Run on tab 2 to calculate the design in the inputs.'), h('p', { class: 'buttons' }, h('button', { type: 'button', class: 'go', onclick: () => page.go(2) }, 'Go to tab 2')),
      examples.length > 0 && h('section', { class: 'section' }, h('h3', {}, 'Or open a finished example with the supplied design'), h('div', { class: 'examples' }, examples.map(x => example(x, open))))];
  }
  const pdf = 'geometry_and_temperature_map.pdf', gas = r.meta.fluid, g = geometryOfRun(r, d);
  const [before, after] = { single_point: () => [[], []], sweep, optimize: optimum, sensitivity }[r.mode](r, d);
  return [
    h('div', { class: 'head' }, h('h2', {}, r.mode === 'single_point' ? 'Result for your design' : modeName(r.mode)), picker,
      r.files.some(f => f.path === pdf) && h('a', { class: 'button', href: addressOf(r.run, pdf), target: '_blank', rel: 'noopener' }, 'Open the PDF'),
      h('button', { type: 'button', onclick: async () => { try { await call('/api/open', { run: r.run }); } catch (e) { page.say(e.message, 'bad'); } } }, 'Open the folder')),
    (r.changed || dirty()) && h('p', { class: 'box' }, 'The inputs on tabs 1 and 2 have changed since this run. Press Run on tab 2 for a new result.'),
    ...before, headline(r, d), ...shown.text.remarks.map(t => h('p', { class: 'box' }, t)), temperatureSheet(g, fieldOf(r, d), gas, shown.text, heatBar(d, r.meta.radiation !== false), r.materials, d), geometrySheet(g, gas, shown.text, `${nameOf(r, d)}, ${r.run}, solver v${r.meta.solver_version}`, looksFor(r.materials)), checks(r, d), figures(r, d), ...after, files(r),
  ];
}

/** Before the first run: a finished example as a picture with its main result */
const gallery = new Map();
function example(x, open) {
  const image = h('img', { alt: '', width: 320, height: 240 }), says = h('small', {}, '\u00a0');
  if (!gallery.has(x.run)) gallery.set(x.run, call('/api/results?run=' + encodeURIComponent(x.run)));
  gallery.get(x.run).then(r => {
    const d = preferred(r), g = geometryOfRun(r, d); says.textContent = finding(r)[0];
    when3D(() => { const data = portrait(g, looksFor(r.materials), [320, 240], { heat: 1, colours: mapColours(temperatureField(d, r.t_base * 1e3), g) }); if (data) image.src = data; });
  }, () => gallery.delete(x.run));
  return h('button', { type: 'button', value: x.run, onclick: () => open({ target: { value: x.run } }) }, has3D() && image, h('span', {}, h('b', {}, modeName(x.mode)), says));
}

/** The same object for the same design, so that the 3D map loads its colours only once */
let field = { of: null };
const fieldOf = (r, d) => { if (field.of !== d) field = { of: d, value: temperatureField(d, r.t_base * 1e3) }; return field.value; };

/** As in the title block of the PDF */
const nameOf = (r, d) => d.key === 'base' ? 'Design in the input files' : d.key === 'best' ? (r.limits_met ? 'Optimised design' : 'Coolest possible design, above the limit') : d.key === preferred(r).key ? 'Coolest design of the sweep' : `Design with ${d.N} fins`;
const figure = (value, unit, label, cls = '') => h('div', { class: cls }, h('p', { class: 'value' }, value, h('span', {}, unit)), h('p', { class: 'label' }, label));

function headline(r, d) {
  const failed = failedOf(d).length, layers = r.stack.tim.enabled || r.stack.r_jc.enabled;
  return h('div', { class: 'figures' }, figure(C(d.T_base, 1), '°C', 'at the foot of the fins'), figure(C(d.T_junction, 1), '°C', layers ? 'at the junction' : 'at the back of the base'),
    figure((d.T_base - d.T_inf).toFixed(1), 'K', `above the ${r.meta.fluid}`), figure(failed ? `${failed} of 10` : '10 of 10', '', failed ? 'checks failed' : 'checks passed', failed ? 'fail' : 'pass'));
}

const heatBar = (d, radiation) => {
  const parts = [['Convection from the fins', d.Q_conv_fin, '#1f6fbf'], ['Convection from the bare base', d.Q_conv_base, '#d07a10'], ['Radiation', d.Q_rad, '#a52c74']].slice(0, radiation ? 3 : 2);
  return parts.every(p => p[1] >= 0) && d.Q_total > 0 && h('div', { class: 'heat-bar' }, splitBar(parts.map(([label, value, colour]) => ({ label, value, colour }))),
    h('p', { class: 'legend' }, parts.map(([, , colour], i) => [h('span', { class: 'key', style: `background:${colour}` }), ['fins', 'base', 'radiation'][i]])));
};

function checks(r, d) {
  const all = Object.keys(CHECKS).filter(k => k in d.flags), failed = failedOf(d), passed = all.filter(k => !failed.includes(k));
  const name = k => [CHECKS[k][0], h('span', { class: 'key-name' }, k)];
  return h('section', { class: 'section' }, h('h2', {}, 'Checks'),
    failed.length ? h('ul', { class: 'checks' }, failed.map(k => h('li', { class: 'fail' }, h('b', {}, name(k)), h('p', {}, CHECKS[k][1])))) : h('p', { class: 'all-good' }, 'All ten checks passed. The design is inside the range of the correlations. This is not a statement of accuracy (theory guide, Section 10.2).'),
    h('details', {}, h('summary', {}, failed.length ? `${passed.length} checks passed` : 'Show the checks'), h('ul', { class: 'checks' }, passed.map(k => h('li', { class: 'pass' }, name(k))))));
}

const figures = (r, d) => h('section', { class: 'section' }, h('h2', {}, 'Further figures'), h('div', { class: 'two' },
  table('facts', null, [line('Coefficient on the fins', `${d.h_fin.toFixed(2)} W/m²K`), line('Coefficient on the bare base', `${d.h_base.toFixed(2)} W/m²K`), line('Mean over the whole surface', `${d.h_eff.toFixed(2)} W/m²K`), line('The same per kilogram of fins', `${d.h_per_mass.toFixed(1)} W/m²K/kg`)]),
  table('facts', null, [line('Best spacing by the formula', `${short(d.S_opt * 1e3, 2)} mm`), line('Spacing / best spacing', d.S_over_Sopt.toFixed(2)), line(r.meta.correlation === 'bar_cohen_isoflux' ? 'Channel parameter El*' : 'Elenbaas number El', String(Number(d.El_star.toPrecision(3)))), line('Iterations', String(d.iterations))])));

// ── what the other three calculations add: [before the sheets, after them] ────
/** Which design the sheets show, as pictures at one scale. options: [name, design] */
function designs(options, d, button) {
  const r = shown.run, all = options.map(([, x]) => geometryOfRun(r, x)), looks = looksFor(r.materials), reach = { ...all[0], b: Math.max(...all.map(g => g.b)) };
  return h('div', { class: 'designs', role: 'group', 'aria-label': 'Design below' }, options.map(([name, x], i) => {
    const f = temperatureField(x, r.t_base * 1e3), data = portrait(all[i], looks, [200, 168], { reach, heat: 0 });
    return h('button', { type: 'button', 'aria-pressed': String(x.key === d.key), onclick: () => pick(x) }, data && h('img', { src: data, alt: '', width: 200, height: 168 }),
      h('span', {}, h('b', {}, name), h('span', { class: 'big' }, `${C(x.T_junction, 1)} °C`), h('small', {}, `${x.N} fins, ${short(x.b * 1e3, 1)} mm high`), h('small', {}, `S ${short(x.S * 1e3, 2)}, t ${short(x.t * 1e3, 2)} mm`)));
  }), button);
}
const useIt = (d, text) => h('button', { type: 'button', id: 'adopt', class: 'plain', onclick: () => adopt(d) }, text);
const lead = r => { const [a, b] = finding(r); return h('p', { class: r.mode === 'optimize' && !r.limits_met ? 'lead box bad' : 'lead' }, h('b', {}, a), b); };

function sweep(r, d) {
  const coolest = preferred(r), seen = new Map();
  for (const x of r.designs) if (!seen.has(x.N) || x.T_junction < seen.get(x.N).T_junction) seen.set(x.N, x);
  const rows = [...seen.values()].sort((a, b) => a.N - b.N), many = rows.length < r.designs.length;
  const options = [['In the inputs', r.base], [`Coolest, ${coolest.N} fins`, coolest]];
  if (!options.some(o => o[1].key === d.key)) options.push([`${d.N} fins`, d]);
  return [[lead(r), h('section', { class: 'section two' },
    h('div', {}, h('h3', {}, 'All numbers of fins'), ...sweepChart(r.designs, { selected: seen.get(d.N), onSelect: pick }), h('p', { class: 'note' }, 'Click a point or a line of the table to see that design below.')),
    h('div', {}, h('h3', {}, many ? 'Coolest design for each number of fins' : 'All designs'), h('div', { class: 'grid-wrap tall' }, table('facts rows', ['Fins', 'Spacing', ...(many ? ['Thickness', 'Height'] : []), 'Junction', 'Fins, mean', 'Mass of the fins', 'Checks'],
    rows.map(x => h('tr', { class: x.key === d.key ? 'chosen' : null, onclick: () => pick(x) }, h('td', {}, String(x.N)), h('td', {}, `${short(x.S * 1e3)} mm`), many && [h('td', {}, `${short(x.t * 1e3)} mm`), h('td', {}, `${short(x.b * 1e3)} mm`)], h('td', {}, `${C(x.T_junction)} °C`), h('td', {}, `${C(x.T_fin_avg)} °C`), h('td', {}, `${(x.m_sink * 1e3).toFixed(0)} g`), h('td', {}, x.flags.all_ok ? 'passed' : 'not all'))))), many && h('p', { class: 'note' }, `The Excel file holds all ${r.designs.length.toLocaleString('en-GB')} designs.`))),
    designs(options, d, d.key !== 'base' && useIt(d, 'Copy this design into the inputs'))], []];
}

function optimum(r, d) {
  const a = r.base, b = r.best, L = r.limits, near = (x, y) => Math.abs(x - y) < 0.005 * Math.abs(y);
  const touched = [near(b.b, L.b_max) && `the tallest fin allowed (${short(L.b_max * 1e3)} mm)`, near(b.b / b.t, L.AR_max) && `the largest height / thickness allowed (${short(L.AR_max)})`, near(b.t, L.t_min) && `the thinnest fin allowed (${short(L.t_min * 1e3)} mm)`, near(b.S, L.S_min) && `the narrowest channel allowed (${short(L.S_min * 1e3)} mm)`,
    ...['S', 't', 'b'].flatMap(v => L.fixed.includes(v) ? [] : [0, 1].filter(i => near(b[v], L[`${v}_range`][i])).map(i => `the ${i ? 'upper' : 'lower'} end of the range of ${v} (${short(L[`${v}_range`][i] * 1e3)} mm)`))].filter(Boolean);
  const pair = (name, f) => h('tr', {}, h('th', { scope: 'row' }, name), h('td', {}, f(a)), h('td', {}, f(b))), title = r.limits_met ? 'Coolest' : 'Coolest possible';
  return [[lead(r),
    h('section', { class: 'section two' }, h('div', {}, h('h3', {}, 'Comparison'),
      h('table', { class: 'facts compare' }, h('thead', {}, h('tr', {}, h('td'), h('th', { scope: 'col' }, 'In the inputs'), h('th', { scope: 'col' }, title))), h('tbody', {},
        pair('Junction', x => `${C(x.T_junction)} °C`), pair(`Limit of ${C(r.T_limit, 1)} °C`, x => x.T_junction <= r.T_limit ? 'kept' : 'exceeded'), pair('Fins', x => String(x.N)), pair('Spacing S', x => `${short(x.S * 1e3)} mm`), pair('Thickness t', x => `${short(x.t * 1e3)} mm`), pair('Height b', x => `${short(x.b * 1e3)} mm`), pair('Mass of the fins', x => `${(x.m_sink * 1e3).toFixed(0)} g`), pair('Fin efficiency', x => `${(100 * x.eta_fin).toFixed(1)} %`), pair('Checks', x => x.flags.all_ok ? 'passed' : 'not all passed')))),
    h('div', {}, h('h3', {}, 'Limits that decide this design'), touched.length ? [h('ul', { class: 'plain-list' }, touched.map(t => h('li', {}, t[0].toUpperCase() + t.slice(1)))), h('p', {}, 'A cooler design lies beyond these limits. Check that they match your process.')] : h('p', {}, 'None. The optimum lies inside all ranges and limits.'))),
    designs([['In the inputs', a], [title, b]], d, d.key === 'best' && useIt(b, 'Copy this design into the inputs'))],
  [r.progress.length > 1 && h('section', { class: 'section' }, h('h2', {}, 'Search'), progressChart(r.progress), h('p', { class: 'note' }, `${r.evaluations.toLocaleString('en-GB')} designs were calculated. If the curve still falls at the right end, allow more generations.`))]];
}

function sensitivity(r) {
  const p = percent(r), rows = changes(r), T = rows.find(x => x.v.startsWith('T_')), jumps = rows.some(x => x.fins[0] !== x.fins[1]), idle = r.meta.radiation !== false ? [] : rows.filter(x => x.v === 'epsilon' || x.v === 'T_surr').map(x => x.label);      // runs before v16.11 have no numbers of fins
  return [[lead(r), h('section', { class: 'section two' },
    h('div', {}, h('h3', {}, `Effect of ${p} % more of each input`), changeChart(rows, p), h('p', { class: 'legend' }, h('span', { class: 'key hotter' }), 'hotter', h('span', { class: 'key cooler' }), 'cooler'),
      T && h('p', { class: 'note' }, `Temperatures are changed on the kelvin scale: ${p} % of ${Math.round(T.x0)} K is ${(T.x0 * p / 100).toFixed(0)} K. That is why they come out on top.`)),
    h('div', {}, h('h3', {}, 'Values'), table('facts rows', ['Input', `Change for ${p} % more`, 'Index S_log', ...(jumps ? ['Fins'] : [])], rows.map(x => h('tr', {}, h('th', { scope: 'row' }, x.label), h('td', {}, `${x.change >= 0 ? '+' : '−'}${Math.abs(x.change).toFixed(2)} K`), h('td', {}, (x.log >= 0 ? '+' : '−') + Math.abs(x.log).toFixed(3)), jumps && h('td', {}, x.fins[0] === x.fins[1] ? String(x.fins[0]) : `${x.fins[0]} to ${x.fins[1]}`)))),
      idle.length > 0 && h('p', { class: 'note' }, `Without effect, because radiation is off: ${idle.join(' and ').toLowerCase()}.`),
      jumps && h('p', { class: 'note' }, `“Fins” is their number with ${p} % less and with ${p} % more. It changes by whole fins, so the effect of spacing, thickness and width comes in jumps: with a smaller change, a fin may not come or go.`)))], []];
}

function files(r) {
  const link = f => h('li', {}, h('a', { href: addressOf(r.run, f.path), target: '_blank', rel: 'noopener' }, FILE_NAMES[f.path] ?? f.path.replace(/^plots\//, '').replace(/\.pdf$/, '').replaceAll('_', ' ')), h('span', { class: 'file' }, f.path));
  const first = Object.keys(FILE_NAMES).map(n => r.files.find(f => f.path === n)).filter(Boolean), graphs = r.files.filter(f => f.path.startsWith('plots/'));
  return h('section', { class: 'section run-files' }, h('h2', {}, 'Files of this run'), h('ul', { class: 'files' }, first.map(link)),
    graphs.length > 0 && h('details', { open: graphs.length <= 4 }, h('summary', {}, `Graphs (${graphs.length})`), h('ul', { class: 'files' }, graphs.slice(0, 60).map(link))));
}
