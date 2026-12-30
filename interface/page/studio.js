// The 3D renderer: draws a heat sink as a lit, solid part. WebGL 2 only, no library.
// One hidden canvas does the work for every view on the page; each view gets a copy of its
// picture. While nothing moves, a view averages several pictures, which removes every jagged edge.
import { PART_VERTEX, PART_PIXEL, SHEET_VERTEX, BACKDROP_PIXEL, STREAK_VERTEX, STREAK_PIXEL, BALL_PIXEL, AVERAGE_PIXEL, SHOW_PIXEL } from './shaders.js';

// ── vectors and 4 x 4 matrices (column by column, as WebGL wants them) ────────
export const add = (a, b, k = 1) => [a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2]];
export const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const unit = a => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

function times(a, b) {
  const out = new Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) out[4 * c + r] = a[r] * b[4 * c] + a[4 + r] * b[4 * c + 1] + a[8 + r] * b[4 * c + 2] + a[12 + r] * b[4 * c + 3];
  return out;
}
function inverse(m) {
  const a = Array.from({ length: 4 }, (_, r) => [m[r], m[4 + r], m[8 + r], m[12 + r], ...[0, 1, 2, 3].map(c => c === r ? 1 : 0)]);
  for (let i = 0; i < 4; i++) {
    let p = i; for (let r = i + 1; r < 4; r++) if (Math.abs(a[r][i]) > Math.abs(a[p][i])) p = r;
    [a[i], a[p]] = [a[p], a[i]];
    const d = a[i][i] || 1e-12; for (let c = 0; c < 8; c++) a[i][c] /= d;
    for (let r = 0; r < 4; r++) if (r !== i) { const f = a[r][i]; for (let c = 0; c < 8; c++) a[r][c] -= f * a[i][c]; }
  }
  const out = new Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) out[4 * c + r] = a[r][4 + c];
  return out;
}

/** Camera: where it looks (target), from which direction, which way is up, and how large the part
 *  appears. width, height: of the view [px]. lens: half the opening angle (tangent of it) over half
 *  the height of the view; 0 gives a parallel projection with `scale` px per mm.
 *  shift: moves the middle of the picture [px]. */
export function camera({ target, from, up = [1, 0, 0], distance, lens, scale, width, height, shift = [0, 0], near, far }) {
  const t = unit(from), r = unit(cross(up, t)), u = cross(t, r);
  const eye = add(target, t, distance);
  const view = [r[0], u[0], t[0], 0, r[1], u[1], t[1], 0, r[2], u[2], t[2], 0, -dot(r, eye), -dot(u, eye), -dot(t, eye), 1];
  const sx = 2 * shift[0] / width, sy = -2 * shift[1] / height;
  let lensMatrix;
  if (lens) {
    const f = 1 / lens;
    lensMatrix = [f * height / width, 0, 0, 0, 0, f, 0, 0, -sx, -sy, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0];
  } else {
    lensMatrix = [2 * scale / width, 0, 0, 0, 0, 2 * scale / height, 0, 0, 0, 0, -2 / (far - near), 0, sx, sy, -(far + near) / (far - near), 1];
  }
  const all = times(lensMatrix, view);
  return { eye, towards: t, right: r, above: u, up, matrix: all, parallel: !lens, width, height,
    /** Place of a point on the view [px], and its depth */
    project(p) {
      const w = all[3] * p[0] + all[7] * p[1] + all[11] * p[2] + all[15];
      return [(0.5 + 0.5 * (all[0] * p[0] + all[4] * p[1] + all[8] * p[2] + all[12]) / w) * width, (0.5 - 0.5 * (all[1] * p[0] + all[5] * p[1] + all[9] * p[2] + all[13]) / w) * height, w];
    },
    /** The line of sight through a point of the view */
    ray(x, y) {
      const m = this.back ??= inverse(all), at = z => { const v = [2 * x / width - 1, 1 - 2 * y / height, z, 1], q = [0, 1, 2, 3].map(i => m[i] * v[0] + m[4 + i] * v[1] + m[8 + i] * v[2] + m[12 + i]); return [q[0] / q[3], q[1] / q[3], q[2] / q[3]]; };
      const a = at(-1), b = at(1); return { from: a, along: unit(add(b, a, -1)) };
    } };
}

// ── meshes ────────────────────────────────────────────────────────────────────
/** Box with bevelled edges: every corner three times, once for each of its faces */
function boxMesh() {
  const vertices = [], indices = [], id = (c, a) => 3 * c + a, sign = (c, a) => (c >> a) & 1 ? 1 : -1;
  for (let c = 0; c < 8; c++) for (let a = 0; a < 3; a++) vertices.push(sign(c, 0), sign(c, 1), sign(c, 2), ...[0, 1, 2].map(i => i === a ? sign(c, a) : 0));
  const quad = (a, b, c, d) => indices.push(a, b, c, a, c, d);
  for (let a = 0; a < 3; a++) for (const s of [0, 1]) { const u = 1 << (a + 1) % 3, v = 1 << (a + 2) % 3, o = s << a; quad(id(o, a), id(o | u, a), id(o | u | v, a), id(o | v, a)); }
  for (let e = 0; e < 3; e++) { const a = (e + 1) % 3, b = (e + 2) % 3; for (const s of [0, 1]) for (const t of [0, 1]) { const o = s << a | t << b, p = o | 1 << e; quad(id(o, a), id(p, a), id(p, b), id(o, b)); } }
  for (let c = 0; c < 8; c++) indices.push(id(c, 0), id(c, 1), id(c, 2));
  return { vertices, indices };
}
/** Arrow that fills its box; it points along x, or along y */
function arrowMesh(alongY) {
  const vertices = [], indices = [], n = 32, neck = 0.20, thin = 0.40, slope = unit([1, 0.8, 0]);
  const ring = (x, r, nx, nr) => { const first = vertices.length / 6; for (let i = 0; i <= n; i++) { const c = Math.cos(2 * Math.PI * i / n), s = Math.sin(2 * Math.PI * i / n); vertices.push(...turn([x, r * c, r * s]), ...turn([nx, nr * c, nr * s])); } return first; };
  const turn = p => alongY ? [-p[1], p[0], p[2]] : p;
  const join = (a, b) => { for (let i = 0; i < n; i++) indices.push(a + i, a + i + 1, b + i + 1, a + i, b + i + 1, b + i); };
  join(ring(-1, 0, -1, 0), ring(-1, thin, -1, 0)); join(ring(-1, thin, 0, 1), ring(neck, thin, 0, 1));
  join(ring(neck, thin, -1, 0), ring(neck, 1, -1, 0)); join(ring(neck, 1, slope[0], slope[1]), ring(1, 0.02, slope[0], slope[1]));
  return { vertices, indices };
}

// ── what a scene consists of ──────────────────────────────────────────────────
const KIND = { fin: 0, base: 1, solid: 2, source: 3, arrow: 4 };
const MOST_FINS = 4000;                     // more than this many cannot be told apart anyway

/** Thickness that the layers under the base plate have in the drawing. They are not to scale. */
export function layersOf(g) {
  const size = Math.cbrt(g.L * g.W * (g.b + g.tBase)), layers = [];
  let y = -g.tBase;
  const put = (name, thick) => { layers.push({ name, from: y - thick, to: y }); y -= thick; };
  if (g.tim) put('tim', Math.max(g.tim, 0.018 * size));
  if (g.component) { put('lid', 0.030 * size); put('component', 0.105 * size); } else put('source', 0.030 * size);
  return layers;
}

/** The parts of a heat sink. g: geometryOf() in mm; looks: {fins, base, tim}; cut: part of L that is
 *  shown; explode: 0 together, 1 taken apart. */
export function partsOf(g, looks, { cut = 1, explode = 0 } = {}) {
  const L = g.L * cut, parts = [], bevel = Math.min(0.4, 0.16 * g.t), plate = g.tBase || 0, gap = 0.55 * Math.cbrt(g.L * g.W * (g.b + plate)) * explode;
  const put = (kind, low, high, look, { bevel: b = 0, foot = 0, number = 0, move = 0 } = {}) => parts.push({ low, high, mirror: [...look.mirror, look.rough], paint: [...look.paint, look.brush ?? 0], info: [kind, Math.min(b, 0.2 * Math.min(...high.map((h, i) => h - low[i]))), foot, number], move });
  const layers = layersOf(g), apart = explode > 0 && plate ? 1 : 0;
  if (plate) put(KIND.base, [0, -plate, 0], [L, 0, g.W], looks.base, { bevel: Math.min(0.25, 0.08 * plate), move: 0 });
  for (let i = 0; i < Math.min(g.N, MOST_FINS); i++) { const z = g.edge + i * (g.S + g.t); put(KIND.fin, [0, 0, z], [L, g.b, z + g.t], looks.fins, { bevel, foot: apart ? 0 : 1, number: i, move: apart * gap * 0.8 }); }
  layers.forEach(({ name, from, to }, i) => put(name === 'source' ? KIND.source : KIND.solid, [0, from, 0], [L, to, g.W], looks[name], { bevel: name === 'source' ? 0 : 0.10 * (to - from), move: -0.8 * gap * (name === 'component' ? i : i + 1) }));
  return parts;
}

// ── the renderer ──────────────────────────────────────────────────────────────
const halton = (i, b) => { let f = 1, r = 0; while (i > 0) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; };
const STRIDE = 19;                          // numbers for one part: box, look, kind, shift

export class Studio {
  constructor() {
    this.canvas = document.createElement('canvas');
    const gl = this.gl = this.canvas.getContext('webgl2', { alpha: true, antialias: false, depth: false, stencil: false, premultipliedAlpha: true });
    if (!gl) throw new Error('This browser has no WebGL 2.');
    this.lost = false;
    this.canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); this.lost = true; this.onLost?.(); });
    this.canvas.addEventListener('webglcontextrestored', async () => { await this.prepare(); this.lost = false; this.onRestored?.(); });
    this.ready = this.prepare();              // a promise: the graphics card may need a moment for its programs
  }

  async prepare() {
    const gl = this.gl;
    this.fine = !!gl.getExtension('EXT_color_buffer_float') || !!gl.getExtension('EXT_color_buffer_half_float');
    this.samples = Math.min(4, gl.getParameter(gl.MAX_SAMPLES));
    const start = (vertex, pixel) => {
      const program = gl.createProgram();
      for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, pixel]]) { const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s); }
      gl.linkProgram(program); return program;
    };
    const programs = Object.entries({ part: [PART_VERTEX, PART_PIXEL], backdrop: [SHEET_VERTEX, BACKDROP_PIXEL], streak: [STREAK_VERTEX, STREAK_PIXEL], ball: [SHEET_VERTEX, BALL_PIXEL], average: [SHEET_VERTEX, AVERAGE_PIXEL], show: [SHEET_VERTEX, SHOW_PIXEL] }).map(([name, texts]) => [name, start(...texts)]);
    const later = gl.getExtension('KHR_parallel_shader_compile');
    if (later) while (!gl.isContextLost() && !programs.every(([, p]) => gl.getProgramParameter(p, later.COMPLETION_STATUS_KHR))) await new Promise(done => setTimeout(done, 15));
    for (const [name, program] of programs) {
      if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error('The graphics card cannot run the 3D view: ' + (gl.getAttachedShaders(program).map(s => gl.getShaderInfoLog(s)).join(' ') || gl.getProgramInfoLog(program)));
      const at = {}; for (let i = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const { name: n } = gl.getActiveUniform(program, i); at[n] = gl.getUniformLocation(program, n); }
      this[name] = { program, at };
    }

    this.list = gl.createBuffer();
    const mesh = ({ vertices, indices }) => {
      const array = gl.createVertexArray(); gl.bindVertexArray(array);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vertices), gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.list);
      [[2, 3, 0], [3, 3, 3], [4, 4, 6], [5, 4, 10], [6, 4, 14], [7, 1, 18]].forEach(([i, n, o]) => { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, 4 * STRIDE, 4 * o); gl.vertexAttribDivisor(i, 1); });
      return { array, count: indices.length };
    };
    this.box = mesh(boxMesh()); this.arrowUp = mesh(arrowMesh(false)); this.arrowOut = mesh(arrowMesh(true));

    this.nothing = gl.createVertexArray();
    this.streaks = gl.createVertexArray(); gl.bindVertexArray(this.streaks);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    this.seeds = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.seeds); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(1, 1);
    gl.bindVertexArray(null);

    this.colours = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.colours);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([255, 255, 255, 255]));
    this.generation = (this.generation ?? 0) + 1; this.loaded = null;
  }

  /** The pictures that belong to one view: the one just drawn (smoothed), and two for the average */
  targets(view, w, h) {
    const gl = this.gl, old = view.targets;
    if (old && old.w === w && old.h === h && old.generation === this.generation) return old;
    if (old) this.forget(view);
    const texture = format => { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, format, w, h); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST); const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0); return { t, f }; };
    const buffer = (format, point) => { const b = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, b); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, this.samples, format, w, h); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, point, gl.RENDERBUFFER, b); return b; };
    const raw = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, raw);
    const made = { w, h, generation: this.generation, raw, colour: buffer(gl.RGBA8, gl.COLOR_ATTACHMENT0), depth: buffer(gl.DEPTH_COMPONENT24, gl.DEPTH_ATTACHMENT), latest: texture(gl.RGBA8), mean: this.fine ? [texture(gl.RGBA16F), texture(gl.RGBA16F)] : null };
    return view.targets = made;
  }
  forget(view) {
    const gl = this.gl, t = view.targets; view.targets = null;
    if (!t || t.generation !== this.generation) return;
    gl.deleteFramebuffer(t.raw); gl.deleteRenderbuffer(t.colour); gl.deleteRenderbuffer(t.depth);
    for (const x of [t.latest, ...(t.mean ?? [])]) { gl.deleteTexture(x.t); gl.deleteFramebuffer(x.f); }
  }

  fill({ program, at }, values) {              // a program that fills the whole view
    const gl = this.gl; gl.useProgram(program); values(at); gl.bindVertexArray(this.nothing); gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  /** The graphics card has been taken away, for example by a driver that starts again */
  get away() { return this.lost || this.gl.isContextLost(); }

  /** Draw picture number `turn` of a view, and show the average of all pictures so far.
   *  scene: {parts, arrows, g, looks, cam, backdrop, heat, colours, edges, hatch, glow, streaks} */
  draw(view, scene, turn) {
    const gl = this.gl, { cam, g } = scene, w = view.pixels[0], h = view.pixels[1];
    if (this.away || !w || !h) return;
    const T = this.targets(view, w, h), jx = turn ? halton(turn, 2) - 0.5 : 0, jy = turn ? halton(turn, 3) - 0.5 : 0;
    const matrix = cam.matrix.slice();
    for (let c = 0; c < 4; c++) { matrix[4 * c] += 2 * jx / w * matrix[4 * c + 3]; matrix[4 * c + 1] += 2 * jy / h * matrix[4 * c + 3]; }

    gl.bindFramebuffer(gl.FRAMEBUFFER, T.raw); gl.viewport(0, 0, w, h); gl.disable(gl.BLEND); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.depthMask(true);
    gl.clearColor(0, 0, 0, 0); gl.clearDepth(1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (scene.backdrop) {
      const s = scene.backdrop; gl.depthMask(false);
      this.fill(this.backdrop, at => {
        gl.uniformMatrix4fv(at.fromScreen, false, inverse(matrix)); gl.uniform3fv(at.inner, s.inner); gl.uniform3fv(at.outer, s.outer); gl.uniform3fv(at.gridColour, s.gridColour);
        gl.uniform4f(at.floorAt, s.floor, s.spacing, s.grid, s.shadow); gl.uniform4fv(at.shadowBox, s.box); gl.uniform1f(at.reach, s.reach); gl.uniform2fv(at.pool, s.pool ?? [0, 0.05]); gl.uniform1f(at.turn, turn);
      });
      gl.depthMask(true);
    }

    // the solid parts
    const { program, at } = this.part; gl.useProgram(program);
    const { up, right: across } = cam, level = cross(across, up);                  // the room turns with the camera
    gl.uniformMatrix3fv(at.toRoom, false, [0, 1, 2].flatMap(i => [across[i], up[i], level[i]]));
    gl.uniform4fv(at.studio, scene.studio ?? [g.L / 2, (g.b - g.tBase) / 2, g.W / 2, 0.95 * Math.hypot(g.L, g.W, g.b + g.tBase)]);
    gl.uniformMatrix4fv(at.toScreen, false, matrix); gl.uniform3fv(at.eye, cam.eye); gl.uniform4f(at.parallel, ...cam.towards, cam.parallel ? 1 : 0);
    gl.uniform4f(at.sizes, g.L * (scene.cutAt ?? 1), g.W, g.b, g.tBase); gl.uniform4f(at.fins, g.t, Math.max(g.S, 1e-3), g.edge, g.N);
    const look = scene.looks; gl.uniform4f(at.finMirror, ...look.fins.mirror, look.fins.rough); gl.uniform4f(at.baseMirror, ...look.base.mirror, look.base.rough); gl.uniform4f(at.finMatt, ...look.fins.paint, 0); gl.uniform4f(at.baseMatt, ...look.base.paint, 0);
    gl.uniform1f(at.turn, turn); gl.uniform1f(at.heat, scene.heat ?? 0); gl.uniform1f(at.edges, scene.edges ?? 0); gl.uniform1f(at.cut, scene.hatch ?? 0); gl.uniform1f(at.daylight, scene.daylight ?? 0); gl.uniform1f(at.glow, scene.glow ?? 0.12); gl.uniform1f(at.grain, scene.grain ?? 1);
    gl.uniform2f(at.shake, turn ? halton(turn, 5) - 0.5 : 0, turn ? 2 * halton(turn, 7) - 1 : 0);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.colours); gl.uniform1i(at.temperature, 0);
    if (scene.colours && this.loaded !== scene.colours) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, scene.colours.length / 4, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, scene.colours); this.loaded = scene.colours; }
    const drawAll = (mesh, parts) => {
      if (!parts?.length) return;
      const data = new Float32Array(parts.length * STRIDE);
      parts.forEach((p, i) => data.set([...p.low, ...p.high, ...p.mirror, ...p.paint, ...p.info, p.move ?? 0], i * STRIDE));
      gl.bindVertexArray(mesh.array); gl.bindBuffer(gl.ARRAY_BUFFER, this.list); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STREAM_DRAW);
      gl.drawElementsInstanced(gl.TRIANGLES, mesh.count, gl.UNSIGNED_SHORT, 0, parts.length);
    };
    drawAll(this.box, scene.parts); drawAll(this.arrowUp, scene.arrows?.up); drawAll(this.arrowOut, scene.arrows?.out);

    if (scene.streaks) {
      const s = scene.streaks, { program: p, at: a } = this.streak;
      gl.useProgram(p); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.uniformMatrix4fv(a.toScreen, false, matrix); gl.uniform3fv(a.eye, cam.eye); gl.uniform4fv(a.course, s.course); gl.uniform1f(a.clock, s.clock); gl.uniform1f(a.height, g.L); gl.uniform3fv(a.cool, s.cool); gl.uniform3fv(a.hot, s.hot); gl.uniform1f(a.strength, s.strength);
      gl.bindVertexArray(this.streaks); gl.bindBuffer(gl.ARRAY_BUFFER, this.seeds); gl.bufferData(gl.ARRAY_BUFFER, s.seeds, gl.DYNAMIC_DRAW); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, s.seeds.length / 4);
      gl.depthMask(true); gl.disable(gl.BLEND);
    }
    this.finish(view, T, turn);
  }

  /** Material ball on a clear background, drawn into a view of its own */
  drawBall(view, look, turn) {
    const gl = this.gl, [w, h] = view.pixels; if (this.away || !w) return;
    const T = this.targets(view, w, h);
    gl.bindFramebuffer(gl.FRAMEBUFFER, T.raw); gl.viewport(0, 0, w, h); gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    this.fill(this.ball, at => { gl.uniform4f(at.mirrorOf, ...look.mirror, look.rough); gl.uniform4f(at.mattOf, ...look.paint, look.brush ?? 0); gl.uniform2f(at.shake, turn ? halton(turn, 5) - 0.5 : 0, 0); });
    this.finish(view, T, turn);
  }

  finish(view, T, turn) {
    const gl = this.gl, { w, h } = T;
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER, T.raw); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, T.latest.f);
    gl.blitFramebuffer(0, 0, w, h, 0, 0, w, h, gl.COLOR_BUFFER_BIT, gl.NEAREST);
    let shown = T.latest;
    if (T.mean) {
      const [before, after] = T.mean;
      gl.bindFramebuffer(gl.FRAMEBUFFER, after.f); gl.viewport(0, 0, w, h);
      this.fill(this.average, at => { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, before.t); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, T.latest.t); gl.uniform1i(at.before, 0); gl.uniform1i(at.latest, 1); gl.uniform1f(at.share, 1 / (turn + 1)); });
      T.mean = [after, before]; shown = after;
    }
    if (this.canvas.width < w || this.canvas.height < h) { this.canvas.width = Math.max(w, this.canvas.width); this.canvas.height = Math.max(h, this.canvas.height); }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h);
    this.fill(this.show, at => { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, shown.t); gl.uniform1i(at.picture, 0); gl.uniform1f(at.turn, 0); });
    gl.bindVertexArray(null);
    const { paper } = view;
    paper.globalCompositeOperation = 'copy';
    paper.drawImage(this.canvas, 0, this.canvas.height - h, w, h, 0, 0, w, h);
  }
}
