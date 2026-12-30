"""3D pictures of a heat sink for the PDF of a run, with numpy only.

A ray goes from the eye through every point of the picture to the first surface that it meets.
Because the fins are equal and evenly spaced, that point follows from a formula, without a search.
The light on the surfaces is calculated on a coarse net and interpolated: it changes slowly over a
flat face. Metal shows its surroundings: lamps in a bright room, seen once on the outer faces and
after several reflections in the channels. looks.py gives the colours of the materials; the 3D
view of the graphical interface uses the same rules (interface/page/shaders.js).

Axes as in the theory guide, lengths in mm: x up along L, y out of the base plate along b, z across
W. The fins start at y = 0.
"""
from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import binary_dilation, map_coordinates

from .looks import TABLE, linear


def _unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _step(a, b, x):
    """Smooth step from 0 at a to 1 at b."""
    q = np.clip((x - a) / (b - a), 0.0, 1.0)
    return q * q * (3.0 - 2.0 * q)


_LIGHT = np.linspace(0.0, 1.0, 16385)                        # a table is faster than the power
_SRGB = np.where(_LIGHT <= 0.0031308, 12.92 * _LIGHT, 1.055 * _LIGHT ** (1 / 2.4) - 0.055)


def srgb(c: np.ndarray) -> np.ndarray:
    """From light (0 to 1) to the values that a screen expects."""
    return _SRGB[(np.clip(c, 0.0, 1.0) * 16384 + 0.5).astype(np.int32)]


# ── light ─────────────────────────────────────────────────────────────────────

#: lamps around the part: direction of the middle, direction across, half width and height (as
#: tangents), light. Directions in the room: right, up, towards the reader.
_LAMPS = [(_unit(c), _unit(a), size, np.array(rgb) * power) for c, a, size, rgb, power in [
    ((-0.80, -0.16, 0.58), (0.587, 0.0, 0.81), (0.30, 0.42), (1.00, 0.985, 0.96), 1.55),
    ((-0.45, 0.72, 0.52), (0.756, 0.0, 0.654), (0.62, 0.34), (1.00, 0.99, 0.97), 1.70),
    ((0.88, -0.04, -0.47), (0.47, 0.0, 0.88), (0.34, 0.44), (0.94, 0.97, 1.04), 0.85),
    ((0.94, 0.05, -0.33), (0.33, 0.12, 0.94), (0.055, 0.62), (1.00, 1.00, 1.00), 1.70),
    ((0.22, 0.60, -0.77), (0.96, 0.0, 0.274), (0.62, 0.36), (1.00, 1.00, 1.00), 0.80),
    ((0.96, 0.10, 0.26), (-0.26, 0.0, 0.96), (0.06, 0.80), (0.95, 0.98, 1.04), 2.40),
    ((0.12, 0.02, 0.99), (1.0, 0.0, 0.0), (0.26, 0.34), (1.00, 0.98, 0.95), 0.75),
]]


def _room(d: np.ndarray, rough) -> np.ndarray:
    """Light from the direction d of the room, blurred by the roughness of the surface."""
    blur = 0.05 + 1.15 * np.asarray(rough, float)
    s = _step(-0.80, 0.85, d[..., 1])[..., None]
    light = np.array([0.150, 0.160, 0.180]) * (1 - s) + np.array([0.40, 0.41, 0.42]) * s
    for centre, across, (w, h), rgb in _LAMPS:
        k = d @ centre
        near = np.maximum(k, 0.02)
        lit = np.where(k > 0, 1.0, 0.0)
        for axis, half in ((across, w), (np.cross(centre, across), h)):
            lit = lit * (1 - _step(np.maximum(half - blur, 0.0), half + blur, np.abs(d @ axis) / near))
            lit = lit * half / (half + 0.55 * blur)
        light = light + lit[..., None] * rgb
    return 1.12 * light + 0.16


def _screen(c: np.ndarray) -> np.ndarray:
    """From light to what paper can show, with the hue unchanged (Khronos PBR neutral curve)."""
    low = c.min(axis=-1, keepdims=True)
    c = c - np.where(low < 0.08, low - 6.25 * low * low, 0.04)
    top, knee = np.maximum(c.max(axis=-1, keepdims=True), 1e-6), 0.76
    d = 1.0 - knee
    squeezed = 1.0 - d * d / np.maximum(top + d - knee, 1e-6)
    white = 1.0 - 1.0 / (0.15 * (top - squeezed) + 1.0)
    return np.where(top < knee, c, c * squeezed / top * (1 - white) + squeezed * white)


def _pale(f0: np.ndarray) -> np.ndarray:
    """Little of a colour, so that every part can still be told by its material."""
    return 0.70 * (f0 @ [0.60, 0.30, 0.10]) + 0.30 * f0


def _fresnel(f0, cosine):
    return f0 + (1.0 - f0) * (1.0 - np.clip(cosine, 0.0, 1.0))[..., None] ** 5


# ── the scene ─────────────────────────────────────────────────────────────────

@dataclass
class Shape:
    """Lengths of a heat sink [mm]."""
    L: float; W: float; b: float; t: float; S: float; N: int
    t_base: float
    edge: float
    tim: float = 0.0
    component: bool = False

    @property
    def pitch(self) -> float:
        return self.S + self.t

    @property
    def size(self) -> float:
        """A typical length, for everything that has no size of its own."""
        return (self.L * self.W * (self.b + self.t_base)) ** (1 / 3)

    @property
    def last(self) -> float:
        """Right-hand side of the last fin."""
        return self.edge + self.N * self.t + (self.N - 1) * self.S

    def layers(self) -> list[tuple[str, float, float]]:
        """(name, lower y, upper y) of what lies under the base plate. Not to scale."""
        out, y = [], -self.t_base
        thick = [("source", 0.030)]
        if self.component:
            thick = [("lid", 0.030), ("component", 0.105)]
        if self.tim:
            thick.insert(0, ("tim", max(self.tim / self.size, 0.018)))
        for name, part in thick:
            out.append((name, y - part * self.size, y))
            y -= part * self.size
        return out


class Picture:
    """A heat sink seen from the front right and above, as on the page of the interface."""

    def __init__(self, shape: Shape, looks: dict, width: int, height: int, *,
                 margin=(0.10, 0.10, 0.10, 0.12), azimuth=32.0, elevation=24.0, below=0.0,
                 faces=("side", "last", "tip", "top", "ground", "blocks")):
        """width, height: picture [px]; margin: free part at the left, right, top and bottom;
        below: room under the part [mm]; faces: which ones will be needed."""
        self.s, self.width, self.height = shape, width, height
        fixed = {k: {**v, "mirror": np.array(v["mirror"]), "paint": np.array(v["paint"])}
                 for k, v in TABLE.items() if k in ("component", "lid", "source")}
        self.looks = {**fixed, **looks}
        a, e = math.radians(azimuth), math.radians(elevation)
        self.towards = np.array([math.sin(e), math.cos(e) * math.cos(a), math.cos(e) * math.sin(a)])
        self.right = _unit(np.cross([1.0, 0.0, 0.0], self.towards))
        self.above = np.cross(self.towards, self.right)
        level = np.cross(self.right, [1.0, 0.0, 0.0])
        self.to_room = np.stack([self.right, [1.0, 0.0, 0.0], level])
        self.lens = math.tan(math.radians(11.0))             # of half the height

        # distance and shift at which everything fits into the free part of the picture
        back = shape.layers()[-1][1]
        points = np.array([[x, y, z] for x in (-below, shape.L) for y in (back, shape.b)
                           for z in (0.0, shape.W)])
        middle = np.array([shape.L / 2, (shape.b - shape.t_base) / 2, shape.W / 2])
        self.middle, q = middle, points - middle
        left, right, top, bottom = margin
        reach = [self.lens * width / height * (1 - left - right), self.lens * (1 - top - bottom)]
        depth, pan, distance = q @ self.towards, [], 0.0
        for axis, tangent in ((self.right, reach[0]), (self.above, reach[1])):
            hi, lo = (q @ axis + tangent * depth).max(), (q @ axis - tangent * depth).min()
            distance = max(distance, (hi - lo) / (2 * tangent))
            pan.append((hi + lo) / 2)
        self.scale = height / (2 * self.lens)                # px per unit of slope
        target = middle + pan[0] * self.right + pan[1] * self.above
        self.eye = target + distance * self.towards
        self.centre = (width * (0.5 + (left - right) / 2), height * (0.5 + (top - bottom) / 2))
        self.ring = 0.95 * math.sqrt(shape.L ** 2 + shape.W ** 2 + (shape.b + shape.t_base) ** 2)
        self.floor = -0.62 * shape.size
        self._light_up(faces)

    # ---- projection ----

    def place(self, p) -> np.ndarray:
        """Where a point of the part is in the picture [px from the left, px from the top]."""
        q = np.asarray(p, float) - self.eye
        depth = -(q @ self.towards)
        return np.stack([self.centre[0] + self.scale * (q @ self.right) / depth,
                         self.centre[1] - self.scale * (q @ self.above) / depth], axis=-1)

    def _rays(self, x, y) -> np.ndarray:
        u, v = (x - self.centre[0]) / self.scale, (self.centre[1] - y) / self.scale
        return u[:, None] * self.right + v[:, None] * self.above - self.towards

    # ---- light on the surfaces ----

    def _lit(self, p, d, rough):
        """The lamps stand close to the part, so what a point sees depends on where it is."""
        q, R = p - self.middle, self.ring
        a = np.sum(q * d, axis=-1)
        t = -a + np.sqrt(np.maximum(a * a - np.sum(q * q, axis=-1) + R * R, 0.0))
        return _room(((q + d * t[..., None]) / R) @ self.to_room.T, rough)

    def _channel(self, p, d, rough, wall, ground):
        """Light that reaches p from the direction d after its way to and fro between two fins.
        wall, ground: reflectance of the fins and of the base plate as this part sees them."""
        s = self.s
        across, inward = np.maximum(np.abs(d[..., 2]), 1e-3), d[..., 1] < 0
        steep = np.maximum(np.abs(d[..., 1]), 1e-3)
        along = np.where(inward, p[..., 1] + s.b, s.b - p[..., 1]) / steep
        ends = (np.where(d[..., 0] > 0, s.L - p[..., 0], p[..., 0])
                / np.maximum(np.abs(d[..., 0]), 1e-3))
        way = np.minimum(along, ends)
        based = np.where(inward, _step(-0.12, 0.12, (way * steep - p[..., 1]) / s.b), 0.0)
        damp = 1.0 + (0.42 - 1.0) * _step(0.12, 0.48, rough)
        hits = np.maximum(0.0, way * across / max(s.S, 1e-3) - 0.5) * damp
        left = (_fresnel(wall, across) ** np.minimum(hits, 24.0)[..., None]
                * (1 + (_fresnel(ground, steep) - 1) * based[..., None]))
        r2 = np.minimum(1.0, np.sqrt(rough ** 2 * (1.0 + hits + based)))
        out = np.stack([d[..., 0], d[..., 1] * (1 - 2 * based), d[..., 2]], axis=-1)
        end = np.stack([p[..., 0] + d[..., 0] * way, np.where(along < ends, s.b, 0.5 * s.b),
                        p[..., 2]], axis=-1)
        even = np.abs(np.mod(hits, 2.0) - 1.0)[..., None]
        seen = (self._lit(end, _unit(out * [1, 1, -1]), r2) * (1 - even)
                + self._lit(end, _unit(out), r2) * even) * left
        return seen + self.looks["fins"]["paint"] * (1 - left) * 0.35

    def _openness(self, p, on_base):
        """Part of the surroundings that a point sees between two fins."""
        s, D = self.s, np.maximum(self.s.b - p[..., 1], 0.0)
        S = max(s.S, 1e-3)
        up, down = np.maximum(s.L - p[..., 0], 0.0), np.maximum(p[..., 0], 0.0)
        ends = 1.0 - 0.5 * (up / np.hypot(up, S) + down / np.hypot(down, S))
        if on_base:
            u = np.clip(np.mod(p[..., 2] - s.edge - s.t, s.pitch), 0.0, S)
            wide = 0.5 * ((S - u) / np.hypot(S - u, D) + u / np.hypot(u, D))
        else:
            wide = 0.5 * (1.0 - D / np.hypot(D, S))
        return np.minimum(1.0, wide + 0.6 * ends)

    def _shade(self, p, normal, look, inside=False):
        """Light from points p of a flat face. inside: the face looks into a channel."""
        n = np.asarray(normal, float)
        towards = _unit(self.eye - p)
        facing = np.maximum(towards @ n, 0.02)
        rough, brush = look["rough"], look["brush"]
        across = np.array([0.0, 0.0, 1.0]) if n[0] else _unit(np.cross(n, [1.0, 0.0, 0.0]))
        wall, ground = self.looks["fins"]["mirror"], self.looks["base"]["mirror"]
        if np.linalg.norm(wall - ground) >= 0.01:            # the other part passes on little of its colour
            wall, ground = (_pale(wall), ground) if n[1] else (wall, _pale(ground))
        seen = 0.0
        for w in (-0.7, 0.0, 0.7):                           # drawn out across the brushing
            m = _unit(n + across * w * (0.35 + brush) * rough * 0.9)
            d = 2 * (towards @ m)[..., None] * m - towards
            d = _unit(d + n * np.maximum(0.0, 0.02 - d @ n)[..., None])
            seen = seen + (self._channel(p, d, rough, wall, ground) if inside
                           else self._lit(p, d, rough)) / 3.0
        light = seen * _fresnel(look["mirror"], facing)
        paint = look["paint"] * self._lit(p, np.broadcast_to(n, p.shape), 1.0) * 1.25
        if not inside:
            return _screen(light + paint)
        opened = self._openness(p, n[1] > 0)[..., None]
        dim = 1 - (0.85 if n[1] > 0 else 0.55) * (1 - (0.35 + 0.65 * opened))
        return _screen(light * dim + paint * (0.12 + 0.88 * opened))

    def _light_up(self, faces) -> None:
        """Light on every kind of face, on a coarse net over the face and over the fins."""
        s, looks = self.s, self.looks
        x, fins = np.linspace(0, s.L, 18), np.linspace(0, s.N - 1, min(s.N, 20))
        z0, sides, tips, tops = s.edge + fins * s.pitch, np.linspace(0, s.b, 22), 3, 9

        def net(xs, ys, zs):
            X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
            return np.stack([X, Y, Z], axis=-1)

        fin, base = looks["fins"], looks["base"]
        make = {
            "side": lambda: self._shade(net(x, sides, z0 + s.t), (0, 0, 1), fin, inside=s.N > 1),
            "last": lambda: self._shade(net(x, sides, [s.last]), (0, 0, 1), fin),
            "tip": lambda: self._shade(net(x, [s.b], z0 + s.t / 2), (0, 1, 0), fin),
            "top": lambda: self._shade(net([s.L], np.linspace(0, s.b, tops), z0 + s.t / 2),
                                       (1, 0, 0), fin)}
        self.nets = {name: f() for name, f in make.items() if name in faces}
        blocks = ([("base", -s.t_base, 0.0)] if s.t_base else []) + s.layers()
        self.blocks = blocks
        if "ground" in faces:
            self._light_ground(net(x, [0.0], np.linspace(0, 1, 7)), fins, base)
        for name, lo, hi in blocks if "blocks" in faces else []:
            y = np.linspace(lo, hi, tips)
            if name == "source":                             # the foil heater: amber film
                film = linear("#e27a1c")
                self.nets["source side"] = np.broadcast_to(film * 0.88, (2, 2, 2, 3))
                self.nets["source top"] = np.broadcast_to(film * 1.05, (2, 2, 2, 3))
                continue
            self.nets[name + " side"] = self._shade(net(x, y, [s.W]), (0, 0, 1), looks[name])
            self.nets[name + " top"] = self._shade(net([s.L], y, np.linspace(0, s.W, 20)),
                                                   (1, 0, 0), looks[name])

    def _light_ground(self, between, fins, base) -> None:
        """Light on the base surface between the fins: x, across the gap, fin."""
        s, gaps = self.s, self.s.N > 1
        first = s.edge + s.t + (s.S * between[..., 2] if gaps else 0)
        rows = []
        for i in fins:
            p = between.copy()
            p[..., 2] = first + min(i, max(s.N - 2, 0)) * s.pitch
            rows.append(self._shade(p, (0, 1, 0), base, inside=gaps)[:, 0])
        self.nets["ground"] = np.stack(rows, axis=2)

    @staticmethod
    def _look_up(net, *at):
        """Colours at places of a net; each place counts from 0 to 1 along its axis."""
        at = [np.clip(a, 0.0, 1.0) * (n - 1) for a, n in zip(at, net.shape)]
        return np.stack([map_coordinates(net[..., c], at, order=1, mode="nearest", prefilter=False)
                         for c in range(3)], axis=-1)

    # ---- what a ray meets ----

    def _trace(self, d, colours, paper):
        """Colour and number of the face for rays with the directions d."""
        s, o, far = self.s, self.eye, np.inf
        M = len(d)
        best, face = np.full(M, far), np.zeros(M, np.int32)
        where, colour = np.zeros((M, 3)), np.empty((M, 3))
        rows = np.arange(M)

        def enter(lo, hi):
            """Slab test for a box: distance at entry, and through which side (0 x, 1 y, 2 z)."""
            a, b = (np.array(hi) - o) / d, (np.array(lo) - o) / d    # all d are negative
            side = a.argmax(axis=1)
            t_in = a[rows, side]
            return np.where(t_in < b.min(axis=1), t_in, far), side

        # the fins: a ray that enters between two of them meets a wall, the base, or leaves below
        t_in, side = enter((0, 0, s.edge), (s.L, s.b, s.last))
        got = np.isfinite(t_in)
        p = o + d * np.where(got, t_in, 0.0)[:, None]
        k = np.clip(np.floor((p[:, 2] - s.edge) / s.pitch), 0, s.N - 1)
        gap = got & (side != 2) & (p[:, 2] - s.edge - k * s.pitch > s.t)
        wall = (s.edge + k * s.pitch + s.t - p[:, 2]) / d[:, 2]
        reaches = wall < np.minimum(-p[:, 1] / d[:, 1], -p[:, 0] / d[:, 0])
        t_fin = np.where(gap, np.where(reaches, t_in + wall, far), t_in)
        hit = np.isfinite(t_fin)
        best[hit] = t_fin[hit]
        code = np.where(gap | (side == 2), 3, side + 1)       # 1 top, 2 tip, 3 side
        face[hit] = (code + 4 * k)[hit]

        # base plate and what lies under it
        block = np.full(M, -1)
        for i, (name, lo, hi) in enumerate(self.blocks):
            t_box, side_box = enter((0, lo, 0), (s.L, hi, s.W))
            closer = t_box < best
            best[closer], block[closer] = t_box[closer], i
            face[closer] = -(1 + side_box[closer] + 3 * i)
        hit = np.isfinite(best)
        where[hit] = o + d[hit] * best[hit, None]

        # colours from the nets
        fin = hit & (block < 0)
        X, Y, Z = where[:, 0] / s.L, where[:, 1], where[:, 2]
        kf = k / max(s.N - 1, 1)
        for kind, name in ((1, "top"), (2, "tip"), (3, "side")):
            m = fin & (code == kind)
            if m.any():
                colour[m] = self._look_up(self.nets[name], X[m] if kind > 1 else np.zeros(m.sum()),
                                          Y[m] / s.b if kind != 2 else np.zeros(m.sum()), kf[m])
        m = fin & (code == 3) & ((k == s.N - 1) | (side == 2))
        if m.any():
            colour[m] = self._look_up(self.nets["last"], X[m], Y[m] / s.b, np.zeros(m.sum()))
        for i, (name, lo, hi) in enumerate(self.blocks):
            for kind, key in ((0, " top"), (2, " side")):
                m = hit & (block == i) & (face == -(1 + kind + 3 * i))
                if m.any():
                    colour[m] = self._look_up(self.nets[name + key], X[m] if kind else np.zeros(m.sum()),
                                              (Y[m] - lo) / (hi - lo), Z[m] / s.W if not kind else np.zeros(m.sum()))
            m = hit & (block == i) & (face == -(2 + 3 * i))
            if m.any():                                      # its front, seen between the fins
                u = (Z[m] - s.edge - s.t) / s.pitch
                i_gap = np.clip(np.floor(u), 0, max(s.N - 2, 0))
                colour[m] = self._look_up(self.nets["ground"], X[m], (u - i_gap) * s.pitch / max(s.S, 1e-3),
                                          i_gap / max(s.N - 1, 1))
        if colours is not None:                              # temperature: the colour stays readable
            metal = fin | (hit & (block == 0) & (self.blocks[0][0] == "base"))
            y = where[metal, 1]
            shade = np.where(face[metal] > 0, np.choose(code[metal] - 1, [1.0, 0.965, 0.895]), 0.93)
            shade = np.where((face[metal] < 0) & (face[metal] == -1), 1.0, shade)
            colour[metal] = linear_map(colours, y) * shade[:, None]
        else:                                                # fine lines of the extrusion
            m = fin & (code == 3)
            q = where[m, 1] / 1.9
            colour[m] *= 1 + 0.035 * self.looks["fins"]["brush"] * _ripple(q)[:, None]

        # thin dark edges, as in a CAD drawing
        if hit.any():
            px = self.scale / best[hit]
            w = where[hit]
            on = np.where(fin[hit], code[hit], 0)
            sidef = np.where(on > 0, np.array([0, 0, 1, 2])[on], np.mod(-face[hit] - 1, 3))
            lo = np.stack([np.zeros(len(w)), np.where(block[hit] < 0, -1e9, np.array([b[1] for b in self.blocks] + [0])[block[hit]]),
                           np.where(block[hit] < 0, s.edge + k[hit] * s.pitch, 0.0)], axis=-1)
            hi = np.stack([np.full(len(w), s.L),
                           np.where(block[hit] < 0, s.b, np.array([b[2] for b in self.blocks] + [0])[block[hit]]),
                           np.where(block[hit] < 0, s.edge + k[hit] * s.pitch + s.t, s.W)], axis=-1)
            short = np.array([np.hypot(self.right[i], self.above[i]) for i in range(3)])
            gapx = np.minimum(w - lo, hi - w) * short * px[:, None]
            gapx[np.arange(len(w)), sidef] = np.inf
            line = 1 - _step(0.2, 1.3, gapx.min(axis=1))
            colour[hit] *= (1 - (0.42 if colours is None else 0.55) * line)[:, None]

        # paper, floor grid and shadow
        m = ~hit
        if m.any():
            colour[m] = self._ground(d[m], paper)
            face[m] = 0
        return colour, face

    def _ground(self, d, paper):
        s, o = self.s, self.eye
        middle, edge, grid = paper
        u = np.hypot(d @ self.right, d @ self.above + 0.02) / (self.lens * 1.35)
        c = middle + (edge - middle) * _step(0.0, 1.35, u)[:, None]
        t = (self.floor - o[0]) / d[:, 0]
        p = o[1:] + d[:, 1:] * t[:, None]
        back = s.layers()[-1][1]
        reach = 0.62 * math.sqrt(s.L ** 2 + s.W ** 2 + s.b ** 2)
        away = np.hypot(p[:, 0] - (back + s.b) / 2, p[:, 1] - s.W / 2) / reach
        if grid:
            step = grid_step(max(s.L, s.W))
            px = t * 1.0 / self.scale                         # mm per px, across the sight
            for i, (axis, lift) in enumerate(((0, 1.9), (1, 1.6))):
                g = np.abs((p[:, axis] / step + 0.5) % 1.0 - 0.5) * step / (px * lift)
                line = (1 - _step(0.2, 1.2, g)) * (1 - _step(0.7, 2.4, away)) * grid
                c = c + (np.array([0.20, 0.29, 0.38]) - c) * line[:, None]
        soft = 0.34 * reach
        ramp = lambda q: 0.5 + 0.5 * np.clip(q, -1, 1) * (1.5 - 0.5 * np.clip(q, -1, 1) ** 2)
        dark = ((ramp((p[:, 0] - back) / soft) - ramp((p[:, 0] - s.b) / soft))
                * (ramp(p[:, 1] / soft) - ramp((p[:, 1] - s.W) / soft)))
        if not grid:                                         # on plain paper the shadow ends inside the picture
            across, up = d @ self.right * self.scale, d @ self.above * self.scale
            rim = np.minimum(np.minimum(self.centre[0] + across, self.width - self.centre[0] - across),
                             self.height - self.centre[1] + up)
            dark = dark * _step(0.0, 0.12 * self.width, rim)
        return c * (1 - 0.30 * np.clip(dark, 0, 1))[:, None]

    def draw(self, colours=None, paper=((1, 1, 1), (1, 1, 1), 0.0)) -> np.ndarray:
        """The picture as (height, width, 3) bytes. colours: (y, light) for the temperature map;
        paper: colour in the middle and at the edge, and strength of the floor grid."""
        paper = (np.array(paper[0], float), np.array(paper[1], float), paper[2])
        w, h = self.width, self.height
        out, faces = np.empty((h, w, 3)), np.zeros((h, w), np.int32)
        back, s = self.s.layers()[-1][1], self.s
        corners = self.place([[x, y, z] for x in (0, s.L) for y in (back, s.b) for z in (0, s.W)])
        x0, y0 = np.clip(np.floor(corners.min(axis=0)).astype(int) - 2, 0, [w, h])
        x1, y1 = np.clip(np.ceil(corners.max(axis=0)).astype(int) + 2, 0, [w, h])

        def ground(rows):
            y, x = np.meshgrid(rows + 0.5, np.arange(w) + 0.5, indexing="ij")
            out[rows] = self._ground(self._rays(x.ravel(), y.ravel()), paper).reshape(len(rows), w, 3)

        def part(rows):                                      # only where the part can be
            y, x = np.meshgrid(rows + 0.5, np.arange(x0, x1) + 0.5, indexing="ij")
            c, f = self._trace(self._rays(x.ravel(), y.ravel()), colours, paper)
            out[rows[0]:rows[-1] + 1, x0:x1] = c.reshape(len(rows), -1, 3)
            faces[rows[0]:rows[-1] + 1, x0:x1] = f.reshape(len(rows), -1)

        bands = lambda lo, hi, wide: [np.arange(a, min(hi, a + n)) for n in [max(1, 120_000 // max(wide, 1))]
                                      for a in range(lo, hi, n)]
        with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
            list(pool.map(ground, bands(0, h, w)))
            list(pool.map(part, bands(y0, y1, x1 - x0)))
            # more rays where two faces meet, so that no edge is jagged
            change = np.zeros((h, w), bool)
            change[:, 1:] |= faces[:, 1:] != faces[:, :-1]
            change[1:] |= faces[1:] != faces[:-1]
            ys, xs = np.nonzero(binary_dilation(change, iterations=1))
            done = srgb(out)
            spots = [(0.12, 0.62), (0.38, 0.12), (0.62, 0.88), (0.88, 0.38)]

            def finer(k):
                total = done[ys[k], xs[k]]
                for u, v in spots:
                    total = total + srgb(self._trace(self._rays(xs[k] + u, ys[k] + v), colours, paper)[0])
                return k, total / (1 + len(spots))
            for k, mean in pool.map(finer, [slice(a, a + 60_000) for a in range(0, len(ys), 60_000)]):
                done[ys[k], xs[k]] = mean
        return (done * 255 + 0.5).astype(np.uint8)


def front_face(shape: Shape, looks: dict, columns: int = 1000) -> np.ndarray:
    """The part seen straight from the front: fin tips and the base plate between them."""
    front = dict(azimuth=0.0, elevation=0.0)
    p = Picture(shape, looks, 400, 400, faces=("tip",), **front)
    # in a drawing the base plate keeps its own colour, without the reflection of the fins
    base = Picture(shape, {**looks, "fins": looks["base"]}, 400, 400, faces=("ground",), **front)
    s, x = shape, np.linspace(1, 0, 120)
    z = (np.arange(columns) + 0.5) / columns * s.W
    k = np.clip(np.floor((z - s.edge) / s.pitch), 0, s.N - 1)
    u = z - s.edge - k * s.pitch
    X, _ = np.meshgrid(x, z, indexing="ij")
    whole = lambda q: np.broadcast_to(q, X.shape)
    at_tip = p._look_up(p.nets["tip"], X, np.zeros_like(X), whole(k / max(s.N - 1, 1)))
    ground = p._look_up(base.nets["ground"], X, whole((u - s.t) / max(s.S, 1e-3)),
                        whole(np.minimum(k, max(s.N - 2, 0)) / max(s.N - 1, 1)))
    tip = whole((u >= 0) & (u <= s.t) & (z < s.last))[..., None]
    return (srgb(np.where(tip, at_tip, ground)) * 255 + 0.5).astype(np.uint8)


def side_faces(shape: Shape, looks: dict) -> tuple[np.ndarray, np.ndarray]:
    """The last fin and the edge of the base plate seen straight from the side, tips on the left."""
    p = Picture(shape, looks, 400, 400, azimuth=90.0, elevation=0.0, faces=("last", "blocks"))
    X, Y = np.meshgrid(np.linspace(1, 0, 90), np.linspace(1, 0, 60), indexing="ij")
    seen = lambda name: (srgb(p._look_up(p.nets[name], X, Y, np.zeros_like(X))) * 255 + 0.5).astype(np.uint8)
    return seen("last"), seen("base side") if shape.t_base else seen("last")


def ball(look: dict, size: int = 96) -> np.ndarray:
    """Small ball in the look of a material, (size, size, 4) bytes with a clear background."""
    v, u = np.meshgrid(*[1.04 * ((np.arange(size) + 0.5) / size * 2 - 1)] * 2, indexing="ij")
    r = np.hypot(u, v)
    n = np.stack([u, -v, np.sqrt(np.maximum(0.0, 1 - r * r))], axis=-1)
    across, seen = _unit(np.stack([n[..., 2] + 1e-4, 0 * u + 1e-4, -n[..., 0] + 1e-4], axis=-1)), 0.0
    for w in (-0.7, 0.0, 0.7):
        m = _unit(n + across * w * (0.35 + look["brush"]) * look["rough"] * 0.9)
        seen = seen + _room(2 * m[..., 2:3] * m - [0, 0, 1.0], look["rough"]) / 3
    light = seen * _fresnel(look["mirror"], n[..., 2]) + look["paint"] * _room(n, 1.0) * 1.35
    light = light * (0.55 + 0.45 * _step(-1.0, 0.1, -v))[..., None]
    cover = np.clip((1 - r) * size / 2.1 + 0.5, 0, 1)
    return (np.dstack([srgb(_screen(light)), cover]) * 255 + 0.5).astype(np.uint8)


def grid_step(length: float) -> float:
    """Spacing of the floor grid [mm]."""
    return next((s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000) if s > length / 9), 1000)


def _ripple(q: np.ndarray) -> np.ndarray:
    """Smooth noise between -0.5 and 0.5, always the same."""
    values = np.random.default_rng(7).random(4096) - 0.5
    i = np.floor(q).astype(int)
    f = q - i
    f = f * f * (3 - 2 * f)
    return values[i % 4096] * (1 - f) + values[(i + 1) % 4096] * f


def linear_map(colours, y: np.ndarray) -> np.ndarray:
    """Light of the temperature colours at the heights y. colours: (heights, light) of a table."""
    heights, light = colours
    return np.stack([np.interp(y, heights, light[:, c]) for c in range(3)], axis=-1)


def temperature_light(share: np.ndarray) -> np.ndarray:
    """Light of the temperature scale at share = 0 (coolest) to 1 (hottest)."""
    stops = np.array([[int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)] for c in TABLE["temperature"]])
    at = np.clip(share, 0, 1) * (len(stops) - 1)
    c = np.stack([np.interp(at, np.arange(len(stops)), stops[:, i]) for i in range(3)], axis=-1)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
