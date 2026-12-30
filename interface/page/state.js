// The inputs: what the files hold, what has been changed on the page, and what is wrong with it.
import { UNITS, MAX_FINS, MAX_DESIGNS, BARE_BELOW, sectionsOf, fieldsOf } from './pages.js';
import { finCount } from './drawing.js';

export const G = 'geometry.yaml', O = 'operating.yaml', R = 'run_config.yaml', M = 'solid_materials.yaml';

export const inputs = {
  disk: {},                       // file -> content, as saved
  broken: {},                     // file -> why it cannot be read
  gases: {},                      // gas -> file
  about: {},                      // version and folders
  version: 0,                     // counts how often the files have changed
};
const edits = {};                 // file -> Map(path -> value), not saved yet
export const typed = new Map();   // id -> {text, error}: what is in a field and cannot be used
export const heat = { by: 'flux', load: 10 };

export const idOf = (file, path) => `${file}|${path}`;
const walk = (data, path) => path.split('/').reduce((d, k) => d?.[k], data);
export const saved = (file, path) => walk(inputs.disk[file], path);
export const get = (file, path) => edits[file]?.has(path) ? edits[file].get(path) : saved(file, path);
export const has = file => !!inputs.disk[file];
const same = (a, b) => typeof a === 'number' && typeof b === 'number' ? Math.abs(a - b) <= 1e-11 * Math.max(Math.abs(a), Math.abs(b)) : JSON.stringify(a) === JSON.stringify(b);

export function set(file, path, value) {
  const map = edits[file] ??= new Map();
  if (same(value, saved(file, path))) map.delete(path); else map.set(path, value);
}
export const isEdited = (file, path) => !!edits[file]?.has(path);
export const countEdits = () => Object.values(edits).reduce((n, m) => n + m.size, 0);
export const dirty = () => countEdits() > 0 || typed.size > 0;

/** The changes as the server takes them: {file: {path: value}} */
export const pack = () => Object.fromEntries(Object.entries(edits).filter(([, m]) => m.size).map(([f, m]) => [f, Object.fromEntries(m)]));

export function forget() {
  for (const f of Object.keys(edits)) delete edits[f];
  typed.clear();
  syncLoad();
}

/** Take over the files that the server has read. */
export function take(data) {
  inputs.disk = {}; inputs.broken = {};
  for (const f of data.files) {
    if (f.error || f.data === null || typeof f.data !== 'object') inputs.broken[f.name] = f.error ?? 'This file is empty.';
    else inputs.disk[f.name] = f.data;
  }
  for (const name of data.missing) inputs.broken[name] = 'This file is missing in the input folder.';
  inputs.gases = data.gases; inputs.about = data; inputs.version++;
  forget();
}

// ── numbers and units ─────────────────────────────────────────────────────────
export function show(value, unit) {
  if (typeof value !== 'number') return String(value ?? '');
  const u = UNITS[unit] ?? {};
  return String(Number((value * (u.k ?? 1) + (u.add ?? 0)).toPrecision(10)));
}
const toFile = (shown, unit) => { const u = UNITS[unit] ?? {}; return Number(((shown - (u.add ?? 0)) / (u.k ?? 1)).toPrecision(12)); };

/** Number in a field, or the reason why it cannot be used. */
export function parse(text, f) {
  const s = text.trim(), unit = UNITS[f.unit]?.name ? ' ' + UNITS[f.unit].name : '', r = f.rule ?? {};
  if (s.includes(',')) return { error: 'Use a point for decimals and nothing for thousands.' };
  if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(s)) return { error: s ? 'This is not a number.' : 'Enter a number.' };
  const v = Number(s);
  if (r.int && !Number.isInteger(v)) return { error: 'Enter a whole number.' };
  if (r.gt !== undefined && !(v > r.gt)) return { error: `Must be more than ${r.gt}${unit}.` };
  if (r.ge !== undefined && !(v >= r.ge)) return { error: `Must be at least ${r.ge}${unit}.` };
  if (r.le !== undefined && !(v <= r.le)) return { error: `Must not be more than ${r.le}${unit}.` };
  return { value: toFile(v, f.unit) };
}

export const area = () => get(G, 'footprint/L/value') * get(G, 'footprint/W/value');
/** Set the load in watts from the flux in the file. */
export function syncLoad() { if (has(O) && has(G)) heat.load = Number((get(O, 'heat_flux/value') * area()).toPrecision(8)); }

// ── what belongs to a file ────────────────────────────────────────────────────
/** Every value of a file with its path; a list of words counts as one value. */
function* leaves(data, path = '') {
  for (const [k, v] of Object.entries(data ?? {})) {
    const p = path ? `${path}/${k}` : k;
    if (v !== null && typeof v === 'object' && !(Array.isArray(v) && v.every(x => typeof x === 'string'))) yield* leaves(v, p);
    else yield [p, v];
  }
}

/** The sections of a file, without the settings that it does not have; those are in `gone`. */
export function contentOf(file) {
  const { disk, gases } = inputs, sections = sectionsOf(file, disk[file], disk, gases);
  const known = new Set(sections.flatMap(s => fieldsOf(s)).map(f => f.path));
  const rest = [...leaves(disk[file])].filter(([p]) => !known.has(p));
  if (rest.length) sections.push({ title: 'Other settings in this file', rows: rest.map(([path, v]) => ({
    kind: typeof v === 'number' ? 'number' : typeof v === 'boolean' ? 'tick' : 'word', path, label: path.replaceAll('/', '.') })) });
  const there = f => !f.path || saved(file, f.path) !== undefined;
  const gone = sections.flatMap(s => fieldsOf(s)).filter(f => !there(f)).map(f => f.path.replaceAll('/', '.'));
  for (const s of sections) {
    if (s.rows) s.rows = s.rows.filter(r => r.kind !== 'variable' ? there(r) : [r.value, r.low, r.high, r.keep].every(there));
    if (s.after) s.after = s.after.filter(there);
  }
  return { sections: sections.filter(s => s.rows?.length || s.after?.length || s.grid), gone };
}

// ── what is wrong ─────────────────────────────────────────────────────────────
/** Values that are fine alone but not together. id -> message */
function conflicts() {
  const { disk, gases } = inputs, out = new Map();
  const bad = (file, path, text) => { if (!typed.has(idOf(file, path))) out.set(idOf(file, path), text); };
  if (disk[G]) {
    for (const v of ['b', 't', 'S']) if (get(G, `design_variables/${v}/range/0`) >= get(G, `design_variables/${v}/range/1`)) bad(G, `design_variables/${v}/range/1`, 'The second value must be larger than the first.');
    const [W, S, t] = ['footprint/W/value', 'design_variables/S/value', 'design_variables/t/value'].map(p => get(G, p)), fins = finCount(W, S, t), mode = disk[R] && get(R, 'mode');
    if (t >= W) bad(G, 'design_variables/t/value', 'A fin must be thinner than the base is wide.');
    else if (fins > MAX_FINS) bad(G, 'design_variables/S/value', `This gives ${fins.toLocaleString('en-GB')} fins. The solver takes up to ${MAX_FINS.toLocaleString('en-GB')}.`);
    if (mode === 'optimize' && ['b', 't', 'S'].every(v => get(G, `design_variables/${v}/fixed`))) bad(G, 'design_variables/S/fixed', 'The optimiser needs at least one variable that is not fixed.');
    if (mode === 'sweep' && !out.size && !typed.size) {
      const { designs } = sweepSize();
      if (!designs) bad(G, 'design_variables/S/range/1', 'No whole number of fins fills the base with a spacing in this range. Widen it.');
      else if (designs > MAX_DESIGNS) bad(R, 'sweep/n_points', `This gives ${designs.toLocaleString('en-GB')} designs. The solver takes up to ${MAX_DESIGNS.toLocaleString('en-GB')}.`);
    }
  }
  if (disk[R] && get(R, 'mode') === 'sensitivity' && !get(R, 'sensitivity/variables')?.length) bad(R, 'sensitivity/variables', 'Tick at least one input.');
  for (const file of Object.values(gases)) {
    const T = disk[file]?.table?.T;
    if (Array.isArray(T)) T.forEach((_, i) => { if (i && get(file, `table/T/${i}`) <= get(file, `table/T/${i - 1}`)) bad(file, `table/T/${i}`, 'The temperatures must rise from row to row.'); });
  }
  return out;
}

/** The number fields of all files as [file, field]. They change only when the files do. */
let numbers = { version: -1, fields: [] };
function numberFields() {
  if (numbers.version !== inputs.version) numbers = { version: inputs.version, fields: Object.keys(inputs.disk).flatMap(file => contentOf(file).sections.flatMap(s => fieldsOf(s)).filter(f => f.kind === 'number' || f.kind === 'heat').map(f => [file, f])) };
  return numbers.fields;
}

/** Values that somebody has written into the files by hand and that the solver would refuse */
function refused() {
  const out = new Map();
  for (const [file, f] of numberFields()) {
    const id = idOf(file, f.path), value = get(file, f.path);
    if (typed.has(id) || value === undefined || (f.needs && !get(file, f.needs))) continue;
    const { error } = parse(show(value, f.unit), f); if (error) out.set(id, error);
  }
  return out;
}

/** id of a field -> what is wrong with it */
export const errors = () => new Map([...conflicts(), ...refused(), ...[...typed].map(([id, t]) => [id, t.error])]);

// ── size of a calculation ─────────────────────────────────────────────────────
/** Designs of a sweep, counted as solver/sweep.py does. */
export function sweepSize() {
  const v = n => ({ x: get(G, `design_variables/${n}/value`), lo: get(G, `design_variables/${n}/range/0`), hi: get(G, `design_variables/${n}/range/1`), fixed: get(G, `design_variables/${n}/fixed`) });
  const W = get(G, 'footprint/W/value'), n = get(R, 'sweep/n_points'), vary = get(R, 'sweep/variables') ?? [], S = v('S');
  const grid = name => { const d = v(name); return vary.includes(name) && !d.fixed ? Array.from({ length: n }, (_, i) => d.lo + (d.hi - d.lo) * i / (n - 1)) : [d.x]; };
  const t = grid('t'), b = grid('b'), most = finCount(W, S.lo, Math.min(...t)), least = finCount(W, S.hi, Math.max(...t));
  let designs = 0, low = Infinity, high = 0;
  for (let N = most; N >= least; N--) for (const x of t) {
    const s = N >= 2 ? (W - N * x) / (N - 1) : W - x;
    if (s > 0 && s >= S.lo * 0.9999 && s <= S.hi * 1.0001) { designs += b.length; low = Math.min(low, N); high = Math.max(high, N); }
  }
  const pairs = t.length * b.length;                       // each pair of t and b has its own graphs, up to six
  return { designs, low, high, seconds: 5.6 + 0.0025 * designs + (pairs > 6 ? 0 : 0.8 * (pairs - 1)) };
}

/** Roughly how long the chosen calculation takes [s]. */
export function duration() {
  const mode = get(R, 'mode');
  if (mode === 'sweep') return sweepSize().seconds;
  if (mode !== 'optimize') return 4;
  const free = ['b', 't', 'S'].filter(v => !get(G, `design_variables/${v}/fixed`)).length;
  return 5.5 + 0.0006 * 2 ** Math.ceil(Math.log2(Math.max(1, get(R, 'optimize/population') * free))) * (get(R, 'optimize/max_generations') + 1);
}
/** 'on' or 'off' if radiation should be switched, else ''. As radiation_advice() in solver/correlations.py */
export function adviceFor(correlation, enabled, epsilon) {
  const kim = correlation === 'kim_2003';
  if (enabled) return kim && epsilon < BARE_BELOW ? 'off' : '';
  return epsilon > 0 && !(kim && epsilon < BARE_BELOW) ? 'on' : '';
}
export const emissivity = () => get(M, `materials/${get(G, 'material')}/epsilon`);
export const radiationAdvice = () => has(R) && has(G) && has(M) ? adviceFor(get(R, 'correlation'), !!get(R, 'radiation/enabled'), emissivity()) : '';

export const inWords = s => s < 90 ? `${Math.max(3, Math.round(s))} s` : s < 5400 ? `${Math.round(s / 60)} minutes` : `${Math.round(s / 3600)} hours`;
