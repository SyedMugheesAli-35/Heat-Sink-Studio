// The inputs of tabs 1 and 2: the fields of every input file, their names, units and limits.
// A field that is not listed here still appears, at the end of its file.

/** display value = value in the file * k + add */
export const UNITS = {
  mm:  { name: 'mm', k: 1e3 },
  C:   { name: '°C', add: -273.15 },
  bar: { name: 'bar', k: 1e-5 },
  uPas: { name: 'μPa·s', k: 1e6 },
  K: { name: 'K' }, KW: { name: 'K/W' }, flux: { name: 'W/m²' }, pct: { name: '%' },
};

export const TITLES = {
  'geometry.yaml': 'Geometry', 'operating.yaml': 'Operating conditions', 'run_config.yaml': 'Run configuration',
  'solid_materials.yaml': 'Solid materials',
};

export const MODES = [
  ['single_point', 'This design', 'Temperatures, heat flows and checks of the design in the inputs.'],
  ['sweep', 'Best number of fins', 'One result for every whole number of fins, each with the spacing that fills the base.'],
  ['optimize', 'Coolest design', 'The spacing, thickness and height with the lowest junction temperature inside your limits.'],
  ['sensitivity', 'Which input matters most', 'Each input is raised and lowered by the same percentage, one at a time.'],
];

export const CORRELATIONS = [
  ['kim_2003', 'Kim, Kim & Do 2013', 'For metal heat sinks. For bare metal, leave radiation off: it is then within 8 % of all 44 measurements in the theory guide.'],
  ['bar_cohen_isothermal', 'Bar-Cohen, Iyengar & Kraus 2003', 'A second opinion on Kim. Needs radiation on. In narrow channels (El below about 8) it predicts too high a temperature.'],
  ['elenbaas', 'Elenbaas 1942', 'Nearly the same as Bar-Cohen isothermal, with the same limit. Needs radiation on.'],
  ['bar_cohen_isoflux', 'Bar-Cohen & Rohsenow 1984', 'For plates that generate heat evenly, such as circuit boards. Needs radiation on. For metal fins it predicts a rise about 20 % too high.'],
];

const positive = { gt: 0 };
/** Largest lengths [mm] and range of the temperatures [°C], as in solver/checks.py */
const MOST = { L: 5000, W: 5000, b: 1000, t: 100, S: 1000, base: 500, tim: 20 };
const upTo = key => ({ gt: 0, le: MOST[key] });
const TEMPERATURE = { ge: -173.15, le: 1726.85 };
const number = (path, label, o = {}) => ({ kind: 'number', path, label, rule: positive, ...o });
const choice = (path, label, options, o = {}) => ({ kind: 'choice', path, label, options, ...o });
const metal = (path, label, options) => ({ kind: 'material', path, label, options });
const tick = (path, label, o = {}) => ({ kind: 'tick', path, label, ...o });
const fixed = (path, label, note) => ({ kind: 'fixed', path, label, note });
const radio = (path, options) => ({ kind: 'radio', path, options });
const list = (path, label, options, { locked = [], note } = {}) => ({ kind: 'list', path, label, options, locked, note });

const ONLY = 'The solver has only this option.';
/** A surface with a lower emissivity counts as bare metal, as in solver/correlations.py */
export const BARE_BELOW = 0.3;

function geometry(names) {
  const metals = names.filter(n => !n.startsWith('tim'));
  const variable = (v, label, note) => ({
    kind: 'variable', label, note, dim: v, symbol: v,
    value: number(`design_variables/${v}/value`, label, { unit: 'mm', dim: v, rule: upTo(v) }),
    low: number(`design_variables/${v}/range/0`, `${label}, lowest`, { unit: 'mm', rule: upTo(v) }),
    high: number(`design_variables/${v}/range/1`, `${label}, highest`, { unit: 'mm', rule: upTo(v) }),
    keep: tick(`design_variables/${v}/fixed`, `Keep ${label.toLowerCase()} fixed`),
  });
  return [
    { title: 'Base plate', rows: [
      number('footprint/L/value', 'Length, vertical', { symbol: 'L', unit: 'mm', dim: 'L', rule: upTo('L'), note: 'Along the gas flow' }),
      number('footprint/W/value', 'Width', { symbol: 'W', unit: 'mm', dim: 'W', rule: upTo('W'), note: 'Across the fins' }),
      number('thermal_stack/base_plate/thickness/value', 'Thickness', { symbol: 't_base', unit: 'mm', dim: 'tBase', rule: upTo('base') }),
      metal('thermal_stack/base_plate/material', 'Material of the base plate', metals),
      tick('thermal_stack/base_plate/enabled', 'Include the base plate', { note: 'Adds the temperature drop through the plate and the radiation from its rim. Switch it off if something covers the rim.' }),
    ] },
    { title: 'Fins', table: true, rows: [
      variable('b', 'Height', 'From the base surface to the tip, without the base plate'),
      variable('t', 'Thickness'),
      variable('S', 'Spacing', 'Clear gap between two fins'),
    ], after: [
      metal('material', 'Material of the fins', metals),
      fixed('orientation/vertical', 'Fins vertical', 'The correlations hold for vertical fins only.'),
    ] },
    { title: 'Component on the back', note: 'Switch both layers on to get the temperature inside the component. Without them, the result ends at the back of the base plate.', rows: [
      tick('thermal_stack/tim/enabled', 'Interface material (TIM) between component and base'),
      number('thermal_stack/tim/thickness/value', 'Thickness of the interface material', { unit: 'mm', dim: 'tim', rule: upTo('tim'), needs: 'thermal_stack/tim/enabled' }),
      choice('thermal_stack/tim/material', 'Interface material', names, { ball: true, needs: 'thermal_stack/tim/enabled', note: 'Its conductivity is further down, under Solid materials. The supplied value is a placeholder.' }),
      tick('thermal_stack/r_jc/enabled', 'Resistance inside the component'),
      number('thermal_stack/r_jc/value', 'Junction to case', { symbol: 'R_jc', unit: 'KW', rule: { ge: 0 }, needs: 'thermal_stack/r_jc/enabled', note: 'From the datasheet of the component' }),
    ] },
    { title: 'Limits for the optimiser', note: 'Used by “Coolest design” only.', rows: [
      number('manufacturing_limits/t_min', 'Thinnest fin', { unit: 'mm' }),
      number('manufacturing_limits/S_min', 'Narrowest channel', { unit: 'mm' }),
      number('manufacturing_limits/b_max', 'Tallest fin', { unit: 'mm' }),
      number('manufacturing_limits/AR_max', 'Largest height / thickness', { symbol: 'b/t' }),
    ] },
  ];
}

const operating = gases => [
  { title: 'Heat', rows: [{ kind: 'heat', path: 'heat_flux/value', label: 'Heat flux', unit: 'flux', rule: { gt: 0, le: 1e7 } }] },
  { title: 'Gas and surroundings', rows: [
    choice('fluid', 'Gas', gases),
    number('ambient/T_inf/value', 'Gas temperature', { symbol: 'T_inf', unit: 'C', rule: TEMPERATURE }),
    number('ambient/T_surr/value', 'Temperature of the surroundings', { symbol: 'T_surr', unit: 'C', rule: TEMPERATURE, live: 'surroundings' }),
    number('ambient/pressure/value', 'Pressure', { symbol: 'p', unit: 'bar', rule: { ge: 0.01, le: 50 }, note: 'The solver is valid from 0.1 to 20 bar.' }),
  ] },
];

const settings = () => [
  { title: 'What to calculate', rows: [radio('mode', MODES)] },
  { title: 'Settings for “Best number of fins”', mode: 'sweep', rows: [
    fixed('sweep/type', 'Type', ONLY),
    list('sweep/variables', 'Vary', [['S', 'Number of fins'], ['t', 'Fin thickness'], ['b', 'Fin height']], { locked: ['S'] }),
    number('sweep/n_points', 'Values of thickness and height', { rule: { int: true, ge: 2, le: 200 }, note: 'Used only if thickness or height is varied.' }),
    { kind: 'count' }, { kind: 'held' }, { kind: 'ranges' },
  ] },
  { title: 'Settings for “Coolest design”', mode: 'optimize', rows: [
    fixed('optimize/objective', 'Goal', ONLY),
    fixed('optimize/variables', 'Vary', 'To hold one of them, tick “Fixed” on tab 1, under Fins.'),
    number('optimize/constraints/T_junction_max_K', 'Highest junction temperature allowed', { unit: 'C', rule: TEMPERATURE }),
    tick('optimize/constraints/use_material_T_max', 'Stay below the limit of the fin material as well'),
    number('optimize/population', 'Population', { rule: { int: true, ge: 2, le: 10000 }, note: 'SciPy’s popsize. 24 gives 128 designs in each generation.' }),
    number('optimize/max_generations', 'Most generations', { rule: { int: true, ge: 1, le: 100000 } }),
    number('optimize/seed', 'Start of the random numbers', { rule: { int: true, ge: 0, le: 4294967295 }, note: 'The same number gives the same result every time.' }),
    { kind: 'ranges' },
  ] },
  { title: 'Settings for “Which input matters most”', mode: 'sensitivity', rows: [
    number('sensitivity/perturbation_pct', 'Change of each input, up and down', { unit: 'pct', rule: { gt: 0, le: 50 } }),
    list('sensitivity/variables', 'Inputs to change', [['b', 'Fin height'], ['t', 'Fin thickness'], ['S', 'Spacing'], ['q_flux', 'Heat flux'], ['T_inf', 'Gas temperature'], ['p', 'Pressure'], ['epsilon', 'Emissivity'], ['L', 'Length'], ['W', 'Width'], ['T_surr', 'Surroundings']], { note: 'Emissivity and surroundings have an effect only with radiation on.' }),
  ] },
  { title: 'Heat transfer in the channels', rows: [radio('correlation', CORRELATIONS)] },
  { title: 'Radiation', rows: [
    tick('radiation/enabled', 'Include radiation', { note: 'Off for bare metal with Kim’s correlation. On for anodised, painted or oxidised metal, and with the other correlations.' }),
    tick('radiation/reflections', 'Include the reflections between the surfaces', { needs: 'radiation/enabled', note: 'Without them, the radiation of bare metal comes out far too low.' }),
    fixed('radiation/model', 'Model', ONLY),
    { kind: 'advice' },
  ] },
  { title: 'Bare base and gas properties', rows: [
    tick('base_convection/enabled', 'Give the bare base its own coefficient', { note: 'Otherwise it gets the coefficient of the fins.' }),
    fixed('base_convection/model', 'Model of the bare base', ONLY),
    choice('properties/reference_T', 'Temperature for the gas properties', [['film', 'Film: mean of base and gas'], ['sparrow_gregg', 'Sparrow & Gregg: rises over 30 K']]),
  ] },
  { title: 'Iteration', note: 'Leave these as they are. If the steps do not settle, the solver finds the solution with a root search.', closed: true, rows: [
    number('solver/underrelax_omega', 'Step size', { symbol: 'ω', rule: { gt: 0, le: 1 } }),
    number('solver/tol_dT', 'Largest step at the end', { unit: 'K' }),
    number('solver/max_iter', 'Most iterations', { rule: { int: true, ge: 1, le: 100000 } }),
    number('solver/initial_dT_guess', 'First guess of the temperature rise', { unit: 'K', rule: { gt: 0, le: 1000 } }),
  ] },
];

const materials = (names, data) => [{
  title: 'Properties', note: 'The emissivity depends on the surface finish more than on the material: bare aluminium has 0.03 to 0.09, black anodised aluminium 0.82 to 0.90. Set it for your part. The drawings show a high value as an anodised or oxidised surface.',
  grid: { corner: 'Material', columns: ['Conductivity k\nW/m·K', 'Density ρ\nkg/m³', 'Emissivity ε\n0 to 1', 'Limit T_max\n°C'],
    rows: names.map(n => [n, [
      number(`materials/${n}/k`, `Conductivity of ${n}`), number(`materials/${n}/rho`, `Density of ${n}`),
      number(`materials/${n}/epsilon`, `Emissivity of ${n}`, { rule: { ge: 0, le: 1 } }),
      number(`materials/${n}/T_max`, `Highest temperature of ${n}`, { unit: 'C', rule: TEMPERATURE })],
      data.materials[n]?.colour === undefined ? null : { path: `materials/${n}/colour`, label: `Colour of ${n} in the drawings` }]) },
}];

const gas = data => [{
  title: 'Properties at the reference pressure', note: 'The solver derives the other properties and scales them to your pressure. The temperatures must rise from row to row.',
  grid: { corner: '', columns: ['Temperature T\nK', 'Conductivity k\nW/m·K', 'Viscosity μ\nμPa·s', 'Density ρ\nkg/m³', 'Specific heat cp\nJ/kg·K'],
    rows: data.table.T.map((_, i) => [String(i + 1), ['T', 'k', 'mu', 'rho', 'cp'].filter(c => data.table[c] && i in data.table[c]).map(c => number(`table/${c}/${i}`, `${c}, row ${i + 1}`, c === 'mu' ? { unit: 'uPas' } : {}))]) },
}, { title: 'About this table', rows: [
  { kind: 'word', path: 'fluid', label: 'Name of the gas' },
  number('reference_pressure_Pa', 'Reference pressure', { unit: 'bar' }),
] }];

/** Material keys as words: tim_silicone -> TIM silicone */
export const words = key => key.replaceAll('_', ' ').replace(/^tim\b/, 'TIM');

/** The sections of a file. data: its content; all: the content of every file. */
export function sectionsOf(file, data, all, gases) {
  const names = Object.keys(all['solid_materials.yaml']?.materials ?? {});
  if (file === 'geometry.yaml') return geometry(names);
  if (file === 'operating.yaml') return operating(Object.keys(gases));
  if (file === 'run_config.yaml') return settings();
  if (file === 'solid_materials.yaml') return materials(names, data);
  if (Array.isArray(data?.table?.T)) return gas(data);
  return [];
}

/** All fields of a section, also those inside tables. */
export function fieldsOf(section) {
  const out = [];
  for (const r of [...(section.rows ?? []), ...(section.after ?? [])]) {
    if (r.kind === 'variable') out.push(r.value, r.low, r.high, r.keep);
    else if (r.path) out.push(r);
  }
  for (const [, cells, more] of section.grid?.rows ?? []) out.push(...cells, ...(more ? [more] : []));
  return out;
}

/** Names and advice for the checks (theory guide, Section 6.4). */
export const CHECKS = {
  El_star_in_range: ['Channel width within the range of the correlation', 'The channel is too narrow or too wide for this correlation. Change the spacing, or use Kim, which has the widest range.'],
  deep_channel_b_over_S_ge_5: ['Fins at least five times as tall as the gap', 'The fins are short compared with the gap, so gas also enters from the front. With Kim you can still use the result: it was at least as accurate for the 28 tests that failed this check as for the others.'],
  fin_tip_Bi_ok: ['Even temperature across the fin thickness', 'Check the fin thickness and the conductivity of the fin material. Metal fins stay far from this limit.'],
  dT_below_50K: ['Temperature rise below 50 K', 'Gas properties at a single temperature become less accurate: h may be about 5 % too low. Reduce the heat or enlarge the sink.'],
  T_film_in_table_range: ['Gas temperature inside the property table', 'The solver used the value at the end of the table. Check the gas temperature.'],
  p_in_ideal_gas_range: ['Pressure between 0.1 and 20 bar', 'The ideal-gas rules may be more than 3 % off. Check the pressure.'],
  Ra_L_laminar: ['Laminar flow along the base', 'The flow along the base is turbulent, or too weak for the formula. The solver does not cover this case.'],
  T_base_below_material_T_max: ['Every layer below the limit of its material', 'The fins, the base plate or the interface material get hotter than their material allows. The limits are in the table of the solid materials on tab 1. Change the design.'],
  energy_balance_ok: ['Heat flows add up within 1 %', 'The heat flows do not add up. Look at the check of the convergence, and set the largest step at the end on tab 2, under Iteration, to 0.05 K.'],
  converged: ['Calculation has converged', 'Do not use this result. There is no solution with a heat sink warmer than the gas. Check the temperature of the surroundings on tab 2.'],
};

export const FILE_NAMES = {
  'geometry_and_temperature_map.pdf': '3D view, drawing and heat map', 'report.md': 'Report', 'report.pdf': 'Report as PDF',
  'results.json': 'All numbers', 'results.csv': 'All designs, as text', 'sweep_results.xlsx': 'All designs, for Excel',
  'optimize_results.xlsx': 'Optimised design, for Excel', 'sensitivity.csv': 'All changes, as text',
};

/** The most fins and the most designs of one sweep, as in solver/checks.py */
export const MAX_FINS = 5000, MAX_DESIGNS = 100000;
