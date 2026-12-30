// The programs that run on the graphics card (GLSL ES 3.00). studio.js uses them.
//
// Axes as in the theory guide, lengths in mm: x up along L, y out of the base plate along b,
// z across W. The fins start at y = 0 and the base plate ends at y = -t_base.

// ── the photo studio around the part ──────────────────────────────────────────
// Metal has no colour of its own to show: it shows its surroundings, tinted. These are light
// panels in a grey room. They turn with the camera, so that the part is well lit from every side.
// d: direction in the room (right, up, towards the camera). r: roughness, which blurs the panels.
const ROOM = `
float panel(vec3 d, vec3 centre, vec3 across, vec2 half_size, float blur) {
  float k = dot(d, centre);
  vec2 q = abs(vec2(dot(d, across), dot(d, cross(centre, across)))) / max(k, 0.02);
  vec2 lit = 1.0 - smoothstep(max(half_size - blur, 0.0), half_size + blur, q);
  vec2 loss = half_size / (half_size + 0.55 * blur);
  return k > 0.0 ? lit.x * lit.y * loss.x * loss.y : 0.0;
}
vec3 room(vec3 d, float r) {
  float blur = 0.05 + 1.15 * r, up = d.y;
  vec3 light = mix(vec3(0.150, 0.160, 0.180), vec3(0.40, 0.41, 0.42), smoothstep(-0.80, 0.85, up));
  light += vec3(1.00, 0.985, 0.96) * 1.55 * panel(d, normalize(vec3(-0.80, -0.16, 0.58)), normalize(vec3(0.587, 0.0, 0.81)), vec2(0.30, 0.42), blur);
  light += vec3(1.00, 0.99, 0.97) * 1.70 * panel(d, normalize(vec3(-0.45, 0.72, 0.52)), normalize(vec3(0.756, 0.0, 0.654)), vec2(0.62, 0.34), blur);
  light += vec3(0.94, 0.97, 1.04) * 0.85 * panel(d, normalize(vec3(0.88, -0.04, -0.47)), normalize(vec3(0.47, 0.0, 0.88)), vec2(0.34, 0.44), blur);
  light += vec3(1.00, 1.00, 1.00) * 1.70 * panel(d, normalize(vec3(0.94, 0.05, -0.33)), normalize(vec3(0.33, 0.12, 0.94)), vec2(0.055, 0.62), blur);
  light += vec3(1.00, 1.00, 1.00) * 0.80 * panel(d, normalize(vec3(0.22, 0.60, -0.77)), normalize(vec3(0.96, 0.0, 0.274)), vec2(0.62, 0.36), blur);
  light += vec3(0.95, 0.98, 1.04) * 2.40 * panel(d, normalize(vec3(0.96, 0.10, 0.26)), normalize(vec3(-0.26, 0.0, 0.96)), vec2(0.06, 0.80), blur);
  light += vec3(1.00, 0.98, 0.95) * 0.75 * panel(d, normalize(vec3(0.12, 0.02, 0.99)), vec3(1.0, 0.0, 0.0), vec2(0.26, 0.34), blur);
  return light;
}
// from light to what a screen can show; keeps the hue of the metal (after the Khronos PBR neutral curve)
vec3 screen(vec3 c) {
  float low = min(c.r, min(c.g, c.b)), toe = low < 0.08 ? low - 6.25 * low * low : 0.04;
  c -= toe;
  float top = max(c.r, max(c.g, c.b)), knee = 0.76;
  if (top < knee) return c;
  float d = 1.0 - knee, squeezed = 1.0 - d * d / (top + d - knee);
  return mix(c * squeezed / top, vec3(squeezed), 1.0 - 1.0 / (0.15 * (top - squeezed) + 1.0));
}
vec3 srgb(vec3 c) { return mix(12.92 * c, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
vec3 linear(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
`;
// Noise of half a step of the screen, new for every picture of the average: it hides the steps in smooth gradients.
const NOISE = `
uniform float turn;
float noise() { return (fract(52.9829189 * fract(dot(gl_FragCoord.xy + 5.588238 * turn, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0; }
`;

// ── the parts ─────────────────────────────────────────────────────────────────
/** One mesh is drawn for every part. low, high: the box that it fills; info: kind, bevel, foot, number */
export const PART_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 corner;
layout(location=1) in vec3 face;
layout(location=2) in vec3 low;
layout(location=3) in vec3 high;
layout(location=4) in vec4 spec;
layout(location=5) in vec4 body;
layout(location=6) in vec4 info;
layout(location=7) in float move;
uniform mat4 toScreen;
out vec3 at; out vec3 normal; out vec3 placed;
flat out vec3 least; flat out vec3 most; flat out vec4 mirror; flat out vec4 matt; flat out vec4 kind;
void main() {
  vec3 inset = info.y * (1.0 - abs(face));
  if (corner.y < 0.0 && info.z > 0.5) inset.y = 0.0;      // a fin has no bevel where it meets the base
  at = mix(low, high, corner * 0.5 + 0.5) - corner * inset;
  placed = at + vec3(0.0, move, 0.0);
  normal = face; least = low; most = high; mirror = spec; matt = body; kind = info;
  gl_Position = toScreen * vec4(placed, 1.0);
}`;

/** kinds: 0 fin, 1 base plate, 2 other solid, 3 heat source, 4 arrow */
export const PART_PIXEL = `#version 300 es
precision highp float;
precision highp int;
in vec3 at; in vec3 normal; in vec3 placed;
flat in vec3 least; flat in vec3 most; flat in vec4 mirror; flat in vec4 matt; flat in vec4 kind;
uniform vec3 eye;
uniform vec4 parallel;            // xyz: direction to the camera, w: 1 for a parallel projection
uniform mat3 toRoom;
uniform vec4 studio;              // middle and radius of the ring of lamps
uniform vec4 sizes;               // L, W, b, t_base
uniform vec4 fins;                // t, S, bare edge, N
uniform vec4 finMirror, baseMirror;
uniform vec4 baseMatt, finMatt;
uniform sampler2D temperature;    // colours from the back of the base plate to the fin tip
uniform float heat;               // 0: material, 1: temperature
uniform float edges;              // strength of the drawn edges
uniform float cut;                // 1: the top end is a cut and gets hatching
uniform float daylight;           // 1: bright surroundings, for a white sheet
uniform float glow;               // brightness of the heat source
uniform float grain;              // size of one drawn hatch line [mm]
uniform vec2 shake;               // changes from picture to picture while they are averaged
out vec4 colour;
${ROOM}${NOISE}
float hash(uint n) { n = (n << 13U) ^ n; n = n * (n * n * 15731U + 789221U) + 1376312589U; return float(n & 0x7fffffffU) / 2147483647.0; }
float ripple(float q) { float i = floor(q), f = q - i; f = f * f * (3.0 - 2.0 * f); uint n = uint(int(i) + 40000); return mix(hash(n), hash(n + 1U), f) - 0.5; }
// The lamps stand close to the part, so what a point sees also depends on where it is.
vec3 lit(vec3 p, vec3 d, float r) {
  vec3 q = p - studio.xyz; float a = dot(q, d), t = -a + sqrt(max(a * a - dot(q, q) + studio.w * studio.w, 0.0));
  return room(toRoom * ((q + d * t) / studio.w), r) * mix(1.0, 1.12, daylight) + daylight * 0.16;
}
vec3 fresnel(vec3 f0, float c) { float k = 1.0 - clamp(c, 0.0, 1.0), k2 = k * k; return f0 + (max(vec3(0.0), 1.0 - f0) * k2 * k2 * k); }

/** Light that arrives at p from the direction d inside a channel. The ray goes to and fro between
    two fins, once off the base if it runs inwards, and leaves at the tips or at an end. Unfolding
    the mirror images gives the number of reflections and the last direction without a loop.
    wall, ground: reflectance of the fins and of the base plate as this part sees them. */
vec3 channel(vec3 p, vec3 d, float r, vec3 wall, vec3 ground) {
  float L = sizes.x, b = sizes.z, S = fins.y;
  float across = max(abs(d.z), 1e-3), along = d.y < 0.0 ? (p.y + b) / max(-d.y, 1e-3) : (b - p.y) / max(d.y, 1e-3);
  float ends = (d.x > 0.0 ? L - p.x : p.x) / max(abs(d.x), 1e-3), way = min(along, ends);
  float based = d.y < 0.0 ? smoothstep(-0.12, 0.12, (way * -d.y - p.y) / b) : 0.0;
  float hits = max(0.0, way * across / S - 0.5) * mix(1.0, 0.42, smoothstep(0.12, 0.48, r));   // rough walls let some light out early
  vec3 left = pow(fresnel(wall, across), vec3(min(hits, 24.0))) * mix(vec3(1.0), fresnel(ground, abs(d.y)), based);
  float r2 = min(1.0, sqrt(r * r * (1.0 + hits + based)));
  vec3 out1 = vec3(d.x, mix(d.y, -d.y, based), d.z), out2 = vec3(out1.xy, -d.z);
  float even = abs(mod(hits, 2.0) - 1.0);
  vec3 q = vec3(p.x + d.x * way, along < ends ? b : 0.5 * b, p.z);
  vec3 seen = mix(lit(q, normalize(out2), r2), lit(q, normalize(out1), r2), even) * left;
  vec3 paint = finMatt.rgb * (1.0 - left) * 0.35;
  return seen + paint;
}
/** A part passes on only some of its colour, so that every part can be told by its material */
vec3 pale(vec3 f) { return mix(vec3(dot(f, vec3(0.60, 0.30, 0.10))), f, 0.30); }
/** Part of the surroundings that a point sees between two fins, exactly for an endless channel */
float openness(vec3 p, vec3 n) {
  float S = fins.y, b = sizes.z, L = sizes.x, D = max(b - p.y, 0.0);
  float up = max(L - p.x, 0.0), down = max(p.x, 0.0);
  float ends = 0.5 * (1.0 - up / sqrt(up * up + S * S)) + 0.5 * (1.0 - down / sqrt(down * down + S * S));
  float wall = 0.5 * (1.0 - D / sqrt(D * D + S * S));
  float z = p.z - fins.z - fins.x, pitch = S + fins.x, u = clamp(z - pitch * floor(z / pitch), 0.0, S);
  float ground = 0.5 * ((S - u) / sqrt((S - u) * (S - u) + D * D) + u / sqrt(u * u + D * D));
  return min(1.0, mix(wall, ground, abs(n.y)) + 0.6 * ends);
}

void main() {
  vec3 px = max(fwidth(at), vec3(1e-6));
  vec3 n = normalize(normal), towards = parallel.w > 0.5 ? parallel.xyz : normalize(eye - placed);
  int part = int(kind.x + 0.5), number = int(kind.w + 0.5), N = int(fins.w + 0.5);
  vec3 flatness = abs(n);
  bool sideFace = flatness.z > 0.72, frontFace = flatness.y > 0.72, endFace = flatness.x > 0.72;

  // which surfaces look into a channel
  bool inside = false;
  if (part == 0 && sideFace) inside = n.z > 0.0 ? number < N - 1 : number > 0;
  if (part == 1 && frontFace && n.y > 0.0) inside = at.z > fins.z + fins.x && at.z < sizes.y - fins.z - fins.x;

  // extrusion lines along L, only as fine as the picture can show
  float brush = matt.a, r = mirror.a;
  vec3 across = endFace ? vec3(0.0, 0.0, 1.0) : normalize(cross(n, vec3(1.0, 0.0, 0.0)) + 1e-5);
  float q = endFace ? at.z * 0.8 + at.y * 0.35 : sideFace ? at.y : at.z, step1 = endFace ? length(px.yz) : sideFace ? px.y : px.z;
  float lines = ripple(q / 0.11) * (1.0 - smoothstep(0.02, 0.07, step1)) + 1.1 * ripple(q / 0.42 + 17.0) * (1.0 - smoothstep(0.08, 0.26, step1)) + 1.3 * ripple(q / 1.9 + 91.0) * (1.0 - smoothstep(0.35, 1.2, step1));
  if (part < 2) n = normalize(n + across * lines * 0.045 * brush);

  // five looks across the brushing direction give the drawn-out highlight of an extruded surface
  float facing = max(dot(n, towards), 0.02);
  vec3 f = fresnel(mirror.rgb, facing), seen = vec3(0.0);
  float wide = (0.35 + brush) * r * 0.9;
  vec3 wall = part == 0 ? finMirror.rgb : pale(finMirror.rgb), ground = part == 0 ? pale(baseMirror.rgb) : baseMirror.rgb;
  if (distance(finMirror.rgb, baseMirror.rgb) < 0.01) { wall = finMirror.rgb; ground = baseMirror.rgb; }
  for (int i = 0; i < 5; i++) {
    float w = (float(i) - 2.0 + shake.x) / 2.5;
    vec3 m = normalize(n + across * (w * wide) + vec3(1.0, 0.0, 0.0) * (shake.y * r * 0.35 * (1.0 - flatness.x)));
    vec3 d = reflect(-towards, m);
    d = normalize(d + n * max(0.0, 0.02 - dot(d, n)));
    seen += inside ? channel(at, d, r, wall, ground) : lit(placed, d, r);
  }
  seen *= 0.2;
  float open = inside ? openness(at, n) : 1.0;
  vec3 paint = matt.rgb * lit(placed, n, 1.0) * mix(open, 1.0, 0.12) * 1.25;
  vec3 light = seen * f * mix(1.0, mix(open, 1.0, 0.35), inside ? (frontFace ? 0.85 : 0.55) : 0.0) + paint;

  if (part == 3) {                                       // heat source: a foil heater, which heats the whole back evenly
    float pitch = max(most.x, most.z) / 22.0, rim = 1.1 * pitch, track = 0.0;
    if (frontFace) {
      vec2 e = vec2(min(at.x, most.x - at.x), min(at.z, most.z - at.z)) - rim, w = px.xz / pitch;
      float mid = abs(fract((at.z - rim) / pitch) - 0.5);
      float run = 1.0 - smoothstep(0.24, 0.24 + 1.5 * w.y, mid);
      float bend = 1.0 - smoothstep(0.42 * pitch, 0.42 * pitch + 1.5 * px.x, mod(floor((at.z - rim) / pitch - 0.5), 2.0) < 0.5 ? at.x - rim : most.x - at.x - rim);
      track = max(run, bend) * step(0.0, e.x) * step(0.0, e.y);
    }
    vec3 film = vec3(0.88, 0.245, 0.030) * (0.50 + 0.55 * lit(placed, n, 0.9)) + seen * fresnel(vec3(0.045), facing) * 0.8;
    vec3 foil = vec3(0.60, 0.115, 0.018) * (0.5 + 0.6 * lit(placed, n, 0.6)) + seen * vec3(0.16, 0.07, 0.03);
    light = mix(film, foil, track) + vec3(1.00, 0.20, 0.02) * glow * (0.55 + 0.75 * track);
  }
  vec3 c = screen(light);

  if (heat > 0.0 && part < 2) {                          // temperature: the colour has to stay readable
    float y = clamp((at.y + sizes.w) / (sizes.z + sizes.w), 0.0, 1.0);
    vec3 T = linear(textureLod(temperature, vec2(y, 0.5), 0.0).rgb);
    float shade = 0.86 + 0.14 * (endFace ? 1.0 : frontFace ? 0.75 : 0.25);
    shade *= mix(1.0, 0.80 + 0.20 * smoothstep(0.0, 0.5, open), inside ? 1.0 : 0.0);
    vec3 gloss = seen * 0.030;
    c = mix(c, T * shade + gloss, heat);
  }

  // drawn edges and hatching
  vec3 lowGap = (at - least) / px, highGap = (most - at) / px, gap = min(lowGap, highGap);
  if (part == 0 && !endFace) gap.y = min(gap.y, highGap.y);
  float nearest = sideFace ? min(gap.x, gap.y) : frontFace ? min(gap.x, gap.z) : min(gap.y, gap.z);
  float line = 1.0 - smoothstep(0.35, 1.45, nearest);
  if (part < 3) c = mix(c, c * 0.16, line * edges);
  float s = (at.y + at.z) * 0.70710678 / grain, ws = max(fwidth(s), 1e-4);
  if (cut > 0.0 && endFace && n.x > 0.0 && part < 3) {
    float h = abs(fract(s) - 0.5);
    float hatch = 1.0 - smoothstep(0.06, 0.06 + 1.4 * ws, h);
    c = mix(c, c * 0.42, hatch * cut * (1.0 - smoothstep(0.25, 0.55, ws)) * (heat > 0.5 ? 0.25 : 0.85));
  }
  colour = vec4(srgb(clamp(c, 0.0, 1.0)) + noise(), 1.0);
}`;

// ── backdrop: a pool of light, a floor with a grid and the shadow of the part ──
export const SHEET_VERTEX = `#version 300 es
precision highp float;
out vec2 uv;
void main() { vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0); uv = p; gl_Position = vec4(p, 0.99999, 1.0); }`;

export const BACKDROP_PIXEL = `#version 300 es
precision highp float;
in vec2 uv;
uniform mat4 fromScreen;
uniform vec3 inner, outer, gridColour;     // colours of the pool of light and of the grid (sRGB)
uniform vec4 floorAt;                      // height of the floor, grid spacing, strength of the grid, of the shadow
uniform vec4 shadowBox;                    // y and z range of the part
uniform float reach;                       // size of the part, for the fading
uniform vec2 pool;                         // centre of the pool of light on the screen
out vec4 colour;
${NOISE}
float ramp(float x) { return 0.5 + 0.5 * x * (1.5 - 0.5 * x * x); }
float covered(float x, float a, float b, float w) { return ramp(clamp((x - a) / w, -1.0, 1.0)) - ramp(clamp((x - b) / w, -1.0, 1.0)); }
void main() {
  float far = length((uv - pool) * vec2(0.80, 0.92));
  vec3 c = mix(inner, outer, smoothstep(0.0, 1.45, far));
  vec4 a = fromScreen * vec4(uv, -1.0, 1.0), b = fromScreen * vec4(uv, 1.0, 1.0);
  vec3 from = a.xyz / a.w, ray = normalize(b.xyz / b.w - from);
  float t = (floorAt.x - from.x) / ray.x;
  vec2 p = from.yz + ray.yz * t;
  vec2 w = max(fwidth(p), vec2(1e-5));
  if (ray.x < -0.01 && t > 0.0) {
    vec2 middle = 0.5 * (shadowBox.xz + shadowBox.yw);
    float away = length(p - middle) / reach, fade = (1.0 - smoothstep(0.7, 2.6, away)) * smoothstep(0.01, 0.12, -ray.x);
    vec2 g = abs(fract(p / floorAt.y + 0.5) - 0.5) * floorAt.y / w, g5 = abs(fract(p / (5.0 * floorAt.y) + 0.5) - 0.5) * 5.0 * floorAt.y / w;
    vec2 thin = (1.0 - smoothstep(0.2, 1.3, g)) * (1.0 - smoothstep(0.10, 0.45, w / floorAt.y)), bold = (1.0 - smoothstep(0.3, 1.5, g5)) * (1.0 - smoothstep(0.02, 0.12, w / floorAt.y));
    float grid = max(max(thin.x, thin.y) * 0.45, max(bold.x, bold.y));
    c = mix(c, gridColour, grid * fade * floorAt.z);
    float soft = 0.34 * reach;
    float dark = covered(p.x, shadowBox.x, shadowBox.y, soft) * covered(p.y, shadowBox.z, shadowBox.w, soft);
    c *= 1.0 - floorAt.w * clamp(dark, 0.0, 1.0) * smoothstep(0.01, 0.12, -ray.x);
  }
  colour = vec4(c + noise(), 1.0);
}`;

// ── gas: streaks that rise through the channels ───────────────────────────────
export const STREAK_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec2 end;            // -1..1 along and across a streak
layout(location=1) in vec4 seed;           // y, z, phase, speed
uniform mat4 toScreen;
uniform vec3 eye;
uniform vec4 course;                       // from, to, length and width of a streak [mm]
uniform float clock;
uniform float height;                      // L
out vec2 along; out float warm;
void main() {
  float s = fract(seed.z + clock * seed.w), x = mix(course.x, course.y, s) + end.x * 0.5 * course.z;
  vec3 p = vec3(x, seed.x, seed.y), side = normalize(cross(vec3(1.0, 0.0, 0.0), eye - p));
  p += side * end.y * 0.5 * course.w;
  along = end; warm = clamp(x / height, 0.0, 1.0);
  gl_Position = toScreen * vec4(p, 1.0);
}`;
export const STREAK_PIXEL = `#version 300 es
precision highp float;
in vec2 along; in float warm;
uniform vec3 cool, hot;
uniform float strength;
out vec4 colour;
void main() {
  float body = (1.0 - along.y * along.y) * smoothstep(-1.0, 0.75, along.x) * (1.0 - smoothstep(0.75, 1.0, along.x));
  colour = vec4(mix(cool, hot, smoothstep(0.05, 0.95, warm)), 1.0) * body * strength;
}`;

// ── small ball that shows a material ──────────────────────────────────────────
export const BALL_PIXEL = `#version 300 es
precision highp float;
in vec2 uv;
uniform vec4 mirrorOf, mattOf;
uniform vec2 shake;
out vec4 colour;
${ROOM}
void main() {
  vec2 p = uv * 1.04; float r2 = dot(p, p);
  float cover = 1.0 - smoothstep(1.0 - 2.5 * fwidth(length(p)), 1.0, length(p));
  vec3 n = vec3(p, sqrt(max(0.0, 1.0 - r2))), seen = vec3(0.0);
  float facing = max(n.z, 0.03), k = 1.0 - facing, r = mirrorOf.a;
  vec3 f = mirrorOf.rgb + max(vec3(0.0), 1.0 - mirrorOf.rgb) * k * k * k * k * k;
  for (int i = 0; i < 5; i++) {
    float w = (float(i) - 2.0 + shake.x) / 2.5;
    seen += room(reflect(vec3(0.0, 0.0, -1.0), normalize(n + normalize(vec3(n.z, 0.0, -n.x) + 1e-4) * w * (0.35 + mattOf.a) * r * 0.9)), r);
  }
  vec3 light = seen * 0.2 * f + mattOf.rgb * room(n, 1.0) * 1.35;
  light *= mix(0.55, 1.0, smoothstep(-1.0, 0.1, p.y));
  colour = vec4(srgb(clamp(screen(light), 0.0, 1.0)), 1.0) * cover;
}`;

// ── the average of several pictures, and the last step to the page ────────────
export const AVERAGE_PIXEL = `#version 300 es
precision highp float;
in vec2 uv;
uniform sampler2D before, latest;
uniform float share;
out vec4 colour;
void main() { ivec2 p = ivec2(gl_FragCoord.xy); colour = mix(texelFetch(before, p, 0), texelFetch(latest, p, 0), share); }`;

export const SHOW_PIXEL = `#version 300 es
precision highp float;
in vec2 uv;
uniform sampler2D picture;
out vec4 colour;
${NOISE}
void main() {
  vec4 c = texelFetch(picture, ivec2(gl_FragCoord.xy), 0);
  colour = vec4(c.rgb + noise() * c.a, c.a);
}`;
