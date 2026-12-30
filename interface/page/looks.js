// What the materials look like. The table is solver/looks.json; the PDF of a run uses it as well.
let table = { looks: [], others: ['#4f82c4'], temperature: ['#000000', '#ffffff'] };
export const useLooks = t => { table = t; };

const linear = hex => [1, 3, 5].map(i => { const c = parseInt(hex.slice(i, i + 2), 16) / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
const mix = (a, b, k) => Array.isArray(a) ? a.map((x, i) => x + (b[i] - x) * k) : a + (b - a) * k;
const hexMix = (a, b, k) => '#' + [1, 3, 5].map(i => Math.round(mix(parseInt(a.slice(i, i + 2), 16), parseInt(b.slice(i, i + 2), 16), k)).toString(16).padStart(2, '0')).join('');
const isColour = c => /^#[0-9a-f]{6}$/i.test(c ?? '');

function entryOf(name) {
  const key = String(name).toLowerCase(), parts = key.split(/[^a-z]+/);
  return table.looks.find(e => e.words.some(w => key.includes(w)) || e.symbols?.some(s => parts.includes(s)));
}

/** Look of a material. name: its key in solid_materials.yaml; epsilon: its emissivity, which decides
 *  between bare and coated metal; colour: its own colour, if the file gives one. */
export function lookOf(name, { epsilon = 0, colour } = {}) {
  const e = Math.min(1, Math.max(0, ((Number(epsilon) || 0) - 0.2) / 0.55)), coat = e * e * (3 - 2 * e), entry = isColour(colour) ? null : entryOf(name);
  if (entry) {
    const { bare, coated, finish } = entry;
    const word = finish ? epsilon < 0.3 ? finish[0] : epsilon >= 0.6 ? finish[1] : '' : '';
    if (!coated) return { ...bare, finish: word };
    return { mirror: mix(bare.mirror, coated.mirror, coat), paint: mix(bare.paint, coated.paint, coat), rough: mix(bare.rough, coated.rough, coat), brush: mix(bare.brush, coated.brush, coat), flat: hexMix(bare.flat, coated.flat, coat), finish: word };
  }
  // a name that the table does not know gets a colour that stays the same for this name
  const code = [...String(name)].reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 9973, 0), hex = isColour(colour) ? colour : table.others[code % table.others.length], c = linear(hex);
  return { mirror: c.map(x => 0.02 + 0.92 * x), paint: c.map(x => 0.08 * x), rough: mix(0.24, 0.42, coat), brush: 0.5, flat: hex, finish: '' };
}
/** Looks of the parts that have no entry in the material file */
export const fixedLooks = () => ({ component: table.component, lid: table.lid, source: table.source });

const stops = () => table.temperature;
/** Colour of the temperature map for x from 0 (coolest) to 1 (hottest) */
export function heatColour(x) {
  const s = stops(), p = Math.min(1, Math.max(0, x)) * (s.length - 1), i = Math.min(s.length - 2, Math.floor(p));
  return hexMix(s[i], s[i + 1], p - i);
}
