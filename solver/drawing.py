"""Pictures, geometry drawing and temperature map of a design, written as one PDF.

Every design gets three A4 pages:

  page 1  Design in 3D. The heat sink in its materials, with the main dimensions,
          the conditions and the main results.
  page 2  Geometry. Section seen from above, front view, side view and one
          enlarged channel, drawn to scale, with all dimensions, areas and masses.
  page 3  Temperature map. The metal coloured by the temperature that the solver
          calculated, with the temperatures and heat flows in figures.

The map shows what the model knows and no more. The temperature changes through
the base plate (1-D conduction, linear) and along the fin height (1-D fin
equation). Across the width W and along the length L the model has one value.

render.py draws the 3D pictures and looks.py gives the materials their colours. sheets() gives
the words and figures of the pages to the graphical interface.
"""
from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.cm import ScalarMappable
from matplotlib.collections import PolyCollection
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_rgb

from . import __version__
from .looks import TABLE, linear, look, looks_of
from .metrics import derived_metrics, fin_temperature
from .render import Picture, Shape, ball, front_face, grid_step, side_faces, temperature_light

FILE_NAME = "geometry_and_temperature_map.pdf"

# navy for lines and headings as in the theory guide, amber for the heater, blue for the gas
INK, GREY, EDGE = "#17242f", "#566572", "#1f4e79"
PALE, HEATER, HEATER_EDGE = "#edf2f7", "#dd6e14", "#8a3d06"
HOT, AIR, RULE = "#d9531e", "#2878bd", "#c5d0db"

#: dark = cool, bright = hot; the lightness rises steadily, so it also reads in grey
TEMPERATURE = LinearSegmentedColormap.from_list("temperature", TABLE["temperature"])

PAGE_W, PAGE_H = 297.0, 210.0       # A4 landscape [mm]
_MM = 1.0 / 25.4
HOW_TO_READ = (
    "The solver calculates the temperature through the base plate and along the fin height. "
    "Across W and along L it has one value, so the map does not change there. A real sink is "
    "a little cooler at its lower edge, where the {gas} enters. If the component is smaller "
    "than W × L, the base is hotter above it.")
TIP_NOTE = "A_f includes the tip as b + t/2 on both sides, as in the solver."
SOURCE_NOTE = "the solver takes the heat to enter evenly over the whole back"

_STEPS = [m * 10.0 ** e for e in range(7) for m in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0)]


# ── geometry ──────────────────────────────────────────────────────────────────

@dataclass
class _Geometry:
    """Everything the two pages need, lengths in mm."""
    L: float; W: float; b: float; t: float; S: float; N: int
    t_base: float                   # 0 if geometry.yaml gives no base thickness
    strip: float                    # bare strip at each edge, beside the outer fins
    fin_material: str
    base_material: str
    m_fins: float                   # [kg]
    m_base: float                   # [kg]
    tim: str
    r_jc: str
    gas: str

    @property
    def H(self) -> float:
        return self.b + self.t_base

    @property
    def pitch(self) -> float:
        return self.S + self.t

    def fins(self) -> list[float]:
        """Left edge of every fin, measured from the left edge of the base."""
        return [self.strip + i * self.pitch for i in range(self.N)]


def _geometry(res: dict, inputs) -> _Geometry:
    stack = inputs.geometry.get("thermal_stack") or {}
    plate = stack.get("base_plate") or {}
    t_base = float((plate.get("thickness") or {}).get("value") or 0.0)
    db = inputs.materials["materials"]
    base_key = plate.get("material") if plate.get("material") in db else inputs.material_key
    tim, r_jc = inputs.thermal_stack["tim"], inputs.thermal_stack["r_jc"]
    L, W, t, S, N = res["L"], res["W"], res["t"], res["S"], res["N"]
    return _Geometry(
        L=L * 1e3, W=W * 1e3, b=res["b"] * 1e3, t=t * 1e3, S=S * 1e3, N=N,
        t_base=t_base * 1e3,
        strip=max(0.0, (W - N * t - (N - 1) * S) / 2) * 1e3,
        fin_material=inputs.material_key, base_material=base_key,
        m_fins=derived_metrics(res, float(inputs.material["rho"]))["m_sink"],
        m_base=L * W * t_base * float(db[base_key]["rho"]),
        tim=f"{_num(tim['t'] * 1e3)} mm {tim['material_key']}" if tim["enabled"] else "off",
        r_jc=f"{_num(r_jc['value'])} K/W" if r_jc["enabled"] else "off",
        gas=inputs.operating.get("fluid", "air"),
    )


# ── small helpers ─────────────────────────────────────────────────────────────

def _num(x: float, digits: int = 3) -> str:
    """Number with up to `digits` decimals and no trailing zeros."""
    s = f"{x:.{digits}f}"
    return (s.rstrip("0").rstrip(".") if "." in s else s) or "0"


def _scale(limit: float) -> tuple[float, str]:
    """Largest standard drawing scale that is not above limit, and its name."""
    enlarged = [(m, f"{_num(m)}:1") for m in _STEPS]
    reduced = [(1.0 / m, f"1:{_num(m)}") for m in _STEPS[1:]]
    return max(k for k in enlarged + reduced if k[0] <= limit * 1.0001)


def _page(title: str, design: str, run_name: str):
    """A4 page with one axes that is measured in millimetres."""
    fig = plt.figure(figsize=(PAGE_W * _MM, PAGE_H * _MM))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, PAGE_W); ax.set_ylim(0, PAGE_H); ax.axis("off")
    ax.text(12, 197.5, title, fontsize=15, weight="bold", color=EDGE, va="baseline")
    ax.text(285, 200.5, design, fontsize=9.5, weight="bold", color=INK, ha="right", va="baseline")
    ax.text(285, 196, f"{run_name}  ·  solver v{__version__}", fontsize=7, color=GREY,
            ha="right", va="baseline")
    ax.plot([12, 285], [193, 193], color=EDGE, lw=1.0)
    return fig, ax


def _rect(ax, x, y, w, h, fill, edge=EDGE, lw=0.7, hatch=None):
    ax.add_patch(plt.Rectangle((x, y), w, h, facecolor=fill, edgecolor=edge, lw=lw, zorder=2,
                               joinstyle="round", hatch=hatch))


def _photo(ax, picture, x, y, w, h, zorder=1.5, smooth=False):
    """A picture that fills this box of the page. smooth: it is coarse and needs smoothing."""
    ax.imshow(picture, extent=(x, x + w, y, y + h), aspect="auto", zorder=zorder,
              interpolation="bilinear" if smooth else "none")
    ax.set_xlim(0, PAGE_W); ax.set_ylim(0, PAGE_H)


def _tone(colour: str, k: float) -> tuple:
    """A colour made lighter (k > 0) or darker (k < 0)."""
    c = np.array(to_rgb(colour))
    return tuple(c + (1 - c) * k if k > 0 else c * (1 + k))


def _name(ax, x, y, text, note=""):
    ax.text(x, y, text, fontsize=8, weight="bold", color=EDGE, va="baseline")
    if note:
        ax.text(x, y - 3.4, note, fontsize=6.5, color=GREY, va="baseline")


def _arrow(ax, x0, y0, x1, y1, color=GREY, lw=0.7, size=6, style="-|>"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), zorder=6,
                arrowprops=dict(arrowstyle=style, color=color, lw=lw, shrinkA=0, shrinkB=0,
                                mutation_scale=size))


def _fits(length: float, text: str) -> bool:
    """Is a dimension line of this length [mm] long enough for its text and arrows?"""
    return length >= 1.45 * len(text) + 5.0


def _dim_h(ax, x0, x1, y, text, edge, chained=False):
    """Horizontal dimension at height y; extension lines start at the height `edge`.
    chained: another dimension ends at x0, so a short one needs no arrow on that side."""
    s = 1 if y > edge else -1
    for x in (x0, x1):
        ax.plot([x, x], [edge + 0.8 * s, y + 1.2 * s], color=GREY, lw=0.5, zorder=5)
    if _fits(x1 - x0, text):
        _arrow(ax, x0, y, x1, y, style="<|-|>")
        ax.text((x0 + x1) / 2, y, text, fontsize=7.5, color=INK, ha="center", va="center",
                zorder=7, bbox=dict(fc="white", ec="none", pad=1.0))
    else:
        if not chained:
            _arrow(ax, x0 - 5, y, x0, y)
        _arrow(ax, x1 + 5, y, x1, y)
        ax.text(x1 + 6, y, text, fontsize=7.5, color=INK, ha="left", va="center", zorder=7)


def _dim_v(ax, y0, y1, x, text, edge):
    """Vertical dimension at x; extension lines start at `edge`."""
    s = 1 if x > edge else -1
    for y in (y0, y1):
        ax.plot([edge + 0.8 * s, x + 1.2 * s], [y, y], color=GREY, lw=0.5, zorder=5)
    if _fits(y1 - y0, text):
        _arrow(ax, x, y0, x, y1, style="<|-|>")
        ax.text(x, (y0 + y1) / 2, text, fontsize=7.5, color=INK, ha="center", va="center",
                rotation=90, zorder=7, bbox=dict(fc="white", ec="none", pad=1.0))
    else:
        _arrow(ax, x, y0 - 5, x, y0); _arrow(ax, x, y1 + 5, x, y1)
        ax.text(x + 1.6 * s, (y0 + y1) / 2, text, fontsize=7.5, color=INK,
                ha="left" if s > 0 else "right", va="center", zorder=7)


def _table(ax, x0, x1, y, rows, symbol_at=0.56):
    """Rows of (label, symbol, value) or (label, symbol, value, share); a row with one
    entry is a heading."""
    for row in rows:
        if len(row) == 1:
            y -= 1.3
            ax.text(x0, y, row[0], fontsize=8, weight="bold", color=EDGE, va="baseline")
        else:
            label, symbol, value, *share = row
            ax.text(x0, y, label, fontsize=7.2, color=INK, va="baseline")
            ax.text(x0 + (x1 - x0) * symbol_at, y, symbol, fontsize=7.2, color=GREY, va="baseline")
            if share:
                ax.text(x1, y, share[0], fontsize=7.2, color=INK, ha="right", va="baseline")
            ax.text(x1 - 13 if share else x1, y, value, fontsize=7.2, color=INK, ha="right",
                    va="baseline")
        ax.plot([x0, x1], [y - 1.35, y - 1.35], color=EDGE if len(row) == 1 else RULE,
                lw=0.7 if len(row) == 1 else 0.4)
        y -= 4.55
    return y


def _heat_source(ax, x, y, w, h=2.6):
    _rect(ax, x, y - h, w, h, HEATER, HEATER_EDGE, 0.5)


def _along(ax, p, q, inside, off, text):
    """Dimension along a line of a 3D picture, on the side away from the point `inside`."""
    p, q, inside = np.array(p), np.array(q), np.array(inside)
    d = q - p
    run = float(np.hypot(*d))
    if run < 3:
        return
    d = d / run
    n = np.array([-d[1], d[0]])
    if n @ ((p + q) / 2 - inside) < 0:
        n = -n
    a, b = p + off * n, q + off * n
    for e, f in ((p, a), (q, b)):
        ax.plot(*np.stack([e + 0.8 * n, f + 1.2 * n], axis=1), color=GREY, lw=0.5, zorder=5)
    angle = math.degrees(math.atan2(d[1], d[0]))
    angle = angle - 180 if angle > 120 else angle + 180 if angle <= -60 else angle
    kwargs = dict(fontsize=9, color=INK, rotation=angle, rotation_mode="anchor", va="center", zorder=7)
    half = 0.95 * len(text) + 1.5
    if run > 2 * half + 5:                               # the line leaves room for the text
        m = (a + b) / 2
        _arrow(ax, *(m - half * d), *a); _arrow(ax, *(m + half * d), *b)
        ax.text(*m, text, ha="center", **kwargs)
    else:                                                # arrows and text outside
        _arrow(ax, *(a - 5 * d), *a); _arrow(ax, *(b + 5 * d), *b)
        end, side = (b + 6 * d, "left") if d[0] >= 0 else (b + 6 * d, "right")
        ax.text(*end, text, ha=side, **kwargs)


def _up_arrow(ax, x, y, h, r):
    """Round arrow that points up, shaded like a solid one."""
    neck = y + 0.55 * h
    for u, v, k in ((-1, -0.45, -0.25), (-0.45, 0.35, 0.18), (0.35, 1, -0.12)):
        ax.fill([x + 0.42 * r * u, x + 0.42 * r * v, x + 0.42 * r * v, x + 0.42 * r * u],
                [y, y, neck, neck], color=_tone(AIR, k), lw=0, zorder=4)
        ax.fill([x + r * u, x + r * v, x], [neck, neck, y + h], color=_tone(AIR, k + 0.08), lw=0, zorder=4)


# ── page 1: the design in 3D ──────────────────────────────────────────────────

def _shape(g: _Geometry, inputs) -> Shape:
    stack = inputs.thermal_stack
    layers = stack["tim"]["enabled"] or stack["r_jc"]["enabled"]
    return Shape(L=g.L, W=g.W, b=g.b, t=g.t, S=g.S, N=g.N, t_base=g.t_base, edge=g.strip,
                 tim=stack["tim"]["t"] * 1e3 if stack["tim"]["enabled"] else 0.0, component=layers)


def _all_looks(inputs) -> dict:
    db, tim = inputs.materials["materials"], inputs.thermal_stack["tim"]["material_key"] or "tim"
    return {**looks_of(inputs), "tim": look(tim, float(db.get(tim, {}).get("epsilon", 0.9)),
                                            db.get(tim, {}).get("colour"))}


def _named(key: str, looks: dict) -> str:
    """"Aluminium, black anodised\""""
    words = key.replace("_", " ")
    words = "TIM" + words[3:] if words.startswith("tim ") else words[:1].upper() + words[1:]
    return ", ".join(w for w in (words, looks["finish"]) if w)


def _design_page(g: _Geometry, res: dict, inputs, design: str, run_name: str):
    fig, ax = _page("Design in 3D", design, run_name)
    x, y, w, h, fine = 12.0, 13.0, 190.0, 175.0, 6.6                  # fine: px per mm
    shape, looks = _shape(g, inputs), _all_looks(inputs)
    u = shape.size
    seen = Picture(shape, looks, round(w * fine), round(h * fine), below=0.36 * u,
                   margin=(0.11, 0.10, 0.13, 0.07))
    _photo(ax, seen.draw(paper=(linear("#ffffff"), linear("#d3dde6"), 0.5)), x, y, w, h)
    P = lambda a, c, d: (seen.place([a, c, d]) * [1, -1] / fine + [x, y + h])

    middle, last = P(g.L / 2, (g.b - g.t_base) / 2, g.W / 2), shape.last
    back = shape.layers()[-1][1]
    _along(ax, P(0, g.b, g.strip), P(g.L, g.b, g.strip), middle, 7, f"L = {_num(g.L)}")
    _along(ax, P(g.L, back, 0), P(g.L, back, g.W), middle, 6.5, f"W = {_num(g.W)}")
    _along(ax, P(0, g.b, last), P(0, 0, last), middle, 6, f"b = {_num(g.b)}")
    r = min(0.052 * u, 0.09 * g.W)
    at = [0.5] if g.W <= 6 * r else [0.2, 0.8] if g.N == 1 else [0.2, 0.5, 0.8]
    out = max(0.5 * g.b, g.b - 0.25 * u)                              # never behind deep fins
    for f in at:
        (x0, y0), (_, y1) = P(-0.34 * u, out, f * g.W), P(-0.09 * u, out, f * g.W)
        wide = np.hypot(*(P(0, out, f * g.W) - P(0, out, f * g.W + r))) * 1.25
        _up_arrow(ax, x0, y0, y1 - y0, wide)
        if f == at[0]:
            ax.text(x0 - wide - 1.5, (y0 + y1) / 2, f"cool {g.gas}", fontsize=9, color=AIR,
                    weight="bold", ha="right", va="center", zorder=7)
    ax.text(x + 3, y + 3, f"Floor grid {_num(grid_step(max(g.L, g.W)))} mm", fontsize=7, color=GREY,
            va="baseline")

    # which colour is which material
    same = g.fin_material == g.base_material
    keys = [("Fins and base plate" if same else "Fins", g.fin_material, looks["fins"])]
    keys += [] if same else [("Base plate", g.base_material, looks["base"])]
    if shape.tim:
        keys.append(("Interface", inputs.thermal_stack["tim"]["material_key"], looks["tim"]))
    top = y + h - 3.5
    for i, (part, key, appearance) in enumerate(keys):
        left = x + 3.5 + 62 * i
        _photo(ax, ball(appearance), left, top - 8, 8, 8, zorder=6)
        ax.text(left + 10.5, top - 2.6, part, fontsize=7, color=GREY, va="center", zorder=7)
        ax.text(left + 10.5, top - 6, _named(key, appearance), fontsize=9, weight="bold", color=INK,
                va="center", zorder=7)
    _table(ax, 210, 285, 186, _design_rows(g, res, inputs, looks), symbol_at=0.50)
    ax.text(210, 17.5, "Dimensions in mm", fontsize=8, color=GREY)
    ax.text(210, 13.6, "The finish follows the emissivity of the material.", fontsize=6.5, color=GREY)
    return fig


def _design_rows(g: _Geometry, res: dict, inputs, looks: dict) -> list[tuple]:
    m, db, op = _num, inputs.materials["materials"], inputs.operating
    C = lambda q: f"{res[q] - 273.15:.1f} °C"
    fin, failed = db[g.fin_material], _failed(res)
    return [
        ("Heat sink",),
        ("Base plate, L × W × t", "", f"{m(g.L)} × {m(g.W)} × {m(g.t_base)}"),
        ("Fins", "N", str(g.N)), ("Fin height, thickness", "b, t", f"{m(g.b)}, {m(g.t)}"),
        ("Spacing", "S", m(g.S)), ("Mass", "", f"{m((g.m_fins + g.m_base) * 1e3, 0)} g"),
        ("Fin material",),
        ("Name", "", _named(g.fin_material, looks["fins"])),
        ("Conductivity", "k", f"{m(float(fin['k']), 1)} W/m·K"),
        ("Emissivity", "ε", m(float(fin["epsilon"]), 2)),
        ("Conditions",),
        ("Heat load", "q″ W L", f"{m(res['q_flux'] * res['L'] * res['W'], 2)} W"),
        ("Heat flux", "q″", f"{m(res['q_flux'], 1)} W/m²"),
        ("Gas", "T_inf", f"{g.gas}, {m(res['T_inf'] - 273.15, 1)} °C"),
        ("Pressure", "p", f"{m(op['ambient']['pressure']['value'] / 1e5, 3)} bar"),
        ("Correlation", "", inputs.run_config["correlation"]),
        ("Radiation", "", "on" if inputs.run_config["radiation"]["enabled"] else "off"),
        ("Result",),
        ("Foot of the fins", "T_base", C("T_base")), ("Junction", "T_junction", C("T_junction")),
        (f"Rise above the {g.gas}", "", f"{res['T_base'] - res['T_inf']:.1f} K"),
        (f"Resistance to {g.gas}", "R_system", f"{derived_metrics(res)['R_system']:.3f} K/W"),
        ("Validity checks", "all_ok", "OK" if res["flags"]["all_ok"] else f"{len(failed)} failed"),
    ]


# ── page 2: geometry ──────────────────────────────────────────────────────────

def _section(ax, g: _Geometry, lefts, x, y, width, k, looks):
    """Base plate and fins, cut and hatched, each in the colour of its material. y is the page
    height of the back."""
    base, fin, thin = looks["base"]["flat"], looks["fins"]["flat"], g.t * k < 0.55
    if g.t_base:
        _rect(ax, x, y, width, g.t_base * k, _tone(base, 0.25), _tone(base, -0.6), 0.6, hatch="//////")
    for xf in lefts:
        _rect(ax, xf, y + g.t_base * k, g.t * k, g.b * k, _tone(fin, 0.1), _tone(fin, -0.6),
              0.35 if thin else 0.6, hatch=None if thin else "//////")


def _section_outline(g: _Geometry, lefts, x, y, width, k):
    """Outline of base plate and fins as one body. y is the page height of the back."""
    y_b, y_t = y + g.t_base * k, y + g.H * k
    pts = [(x, y), (x, y_b)] if g.t_base else [(x, y_b)]
    for xf in lefts:
        pts += [(xf, y_b), (xf, y_t), (xf + g.t * k, y_t), (xf + g.t * k, y_b)]
    return pts + ([(x + width, y_b), (x + width, y)] if g.t_base else [(x + width, y_b)])


def _geometry_page(g: _Geometry, res: dict, inputs, design: str, run_name: str):
    fig, ax = _page("Geometry", design, run_name)
    shape, looks = _shape(g, inputs), _all_looks(inputs)
    line = _tone(looks["fins"]["flat"], -0.6)
    k, scale = _scale(min(108 / g.W, 107 / g.L, 140 / (g.W + g.H), 137 / (g.L + g.H)))
    W, L, H, b, tb = g.W * k, g.L * k, g.H * k, g.b * k, g.t_base * k
    x0, y0 = 27.0, 16.0
    t_W, t_b, t_tb, t_H = (f"W = {_num(g.W)}", f"b = {_num(g.b)}", f"t_base = {_num(g.t_base)}",
                           f"H = {_num(g.H)}")

    # front view: the fin tips face the reader
    _photo(ax, front_face(shape, looks, min(3000, max(600, int(W * 12)))), x0, y0, W, L, smooth=True)
    _rect(ax, x0, y0, W, L, "none", line)
    for f in g.fins():
        _rect(ax, x0 + f * k, y0, g.t * k, L, "none", line, lw=0.3)
    _dim_v(ax, y0, y0 + L, x0 - 7, f"L = {_num(g.L)}", x0)
    _name(ax, x0, y0 + L + 2.4, "Front view")
    ax.text(x0, y0 - 4.2, "fin tips in front, base plate behind them", fontsize=6.5, color=GREY,
            va="baseline")

    # side view: fin tips on the left, base plate and heat source on the right
    xs = x0 + W + (36 if not _fits(W, t_W) else 17 if _fits(b, t_b) else 25)
    fin_side, base_side = side_faces(shape, looks)
    _photo(ax, fin_side, xs, y0, b, L, smooth=True)
    _rect(ax, xs, y0, b, L, "none", line)
    if tb:
        _photo(ax, base_side, xs + b, y0, tb, L, smooth=True)
        _rect(ax, xs + b, y0, tb, L, "none", line)
    _rect(ax, xs + H, y0, 2.6, L, HEATER, HEATER_EDGE, 0.5)
    ax.text(xs + H + 1.3, y0 - 4.2, "heat source", fontsize=7, color=HEATER_EDGE, ha="center",
            va="baseline")
    up = min(13.0, 0.6 * L)
    _arrow(ax, xs - 6, y0 + 0.2 * L, xs - 6, y0 + 0.2 * L + up, AIR, 1.6, 9)
    ax.text(xs - 7.6, y0 + 0.2 * L + up / 2, g.gas, fontsize=7.5, color=AIR, rotation=90,
            ha="right", va="center")
    ys, row = y0 + L, y0 + L + 5
    _dim_h(ax, xs, xs + b, row, t_b, ys)
    if tb:
        chained = _fits(b, t_b)                          # both on one line, or one above the other
        row += 0 if chained else 6
        _dim_h(ax, xs + b, xs + H, row, t_tb, ys, chained)
        row += 6
        _dim_h(ax, xs, xs + H, row, t_H, ys)
    _name(ax, xs, row + 4.5, "Side view")

    # section seen from above: fins up, heat source below
    yp = y0 + L + 20
    _heat_source(ax, x0, yp, W)
    _section(ax, g, [x0 + f * k for f in g.fins()], x0, yp, W, k, looks)
    _dim_h(ax, x0, x0 + W, yp - 7.5, t_W, yp - 2.6)
    _dim_v(ax, yp + tb, yp + H, x0 + W + 6, t_b, x0 + W)
    _name(ax, x0, yp + H + (6 if _fits(b, t_b) else 9.5), "Section seen from above",
          f"{_fins(g)}; {SOURCE_NOTE}")

    # one channel, enlarged
    _channel(ax, g, looks, x=156, y=row + 11, w=44, h=33)

    # table and title block
    y = _table(ax, 210, 285, 186, _geometry_rows(g, res))
    ax.text(210, y - 1.5, TIP_NOTE, fontsize=6.2, color=GREY, va="baseline")
    ax.text(210, 17.5, f"Scale {scale}", fontsize=10, weight="bold", color=EDGE)
    ax.text(210, 13.3, "printed on A4 at 100 %. Dimensions in mm.", fontsize=7, color=GREY)
    return fig


def _fins(g: _Geometry) -> str:
    return f"{g.N} fin{'s' * (g.N > 1)}"


def _geometry_rows(g: _Geometry, res: dict) -> list[tuple]:
    m, a = _num, 1e4
    return [
        ("Base plate",),
        ("Width", "W", f"{m(g.W)} mm"), ("Length, vertical", "L", f"{m(g.L)} mm"),
        ("Thickness", "t_base", f"{m(g.t_base)} mm" if g.t_base else "not given"),
        ("Footprint", "W × L", f"{m(res['W'] * res['L'] * a, 1)} cm²"),
        ("Material", "", g.base_material),
        ("Mass", "", f"{m(g.m_base * 1e3, 1)} g" if g.t_base else "not given"),
        ("Fins",),
        ("Number", "N", str(g.N)), ("Height", "b", f"{m(g.b)} mm"), ("Thickness", "t", f"{m(g.t)} mm"),
        ("Spacing, clear gap", "S", f"{m(g.S)} mm"), ("Pitch", "S + t", f"{m(g.pitch)} mm"),
        ("Bare strip at each edge", "", f"{m(g.strip)} mm"),
        ("Height / spacing", "b / S", m(g.b / g.S, 2)), ("Height / thickness", "b / t", m(g.b / g.t, 1)),
        ("Material", "", g.fin_material), ("Mass", "", f"{m(g.m_fins * 1e3, 1)} g"),
        ("Whole heat sink",),
        ("Overall height", "H", f"{m(g.H)} mm"), ("Mass", "", f"{m((g.m_fins + g.m_base) * 1e3, 1)} g"),
        ("Surface of one fin", "A_f", f"{m(res['A_f_per_fin'] * a, 1)} cm²"),
        ("Bare base between the fins", "A_base", f"{m(res['A_base_exposed'] * a, 1)} cm²"),
        ("Convective surface", "A_t", f"{m(res['A_t'] * a, 1)} cm²"),
        ("Layers under the base plate",),
        ("Interface material (TIM)", "", g.tim), ("Component, junction to case", "R_jc", g.r_jc),
    ]


def _channel(ax, g: _Geometry, looks, x, y, w, h):
    """Enlarged root of two neighbouring fins, cut off by break lines."""
    many = g.N > 1
    side = min(0.45 * g.S, 2.5 * g.t) if many else 2.5 * g.t
    width = 2 * side + (2 * g.t + g.S if many else g.t)
    k, name = _scale(w / width)
    left = x + (w - width * k) / 2
    tb = min(g.t_base * k, 9.0)
    cut_base = g.t_base * k > 9.0
    top = y + tb + min(g.b * k, h - tb - 9)
    cut_fin = g.b * k > h - tb - 9

    def wave(xa, xb, yy):
        """Break line between two points at the same height."""
        n = max(4, int((xb - xa) / 1.2))
        return [(xa + (xb - xa) * v, yy + 0.55 * math.sin(math.pi * n * v))
                for v in np.linspace(0, 1, 8 * n + 1)]

    def cut(points, colour):
        ax.add_patch(plt.Polygon(points, closed=True, fc=_tone(colour, 0.2), ec=_tone(colour, -0.6),
                                 lw=0.7, zorder=2, hatch="////", joinstyle="round"))

    fins = [left + side * k] + ([left + (side + g.pitch) * k] if many else [])
    right = left + width * k
    if tb:
        lower = wave(right, left, y) if cut_base else [(right, y), (left, y)]
        cut([(left, y + tb), (right, y + tb)] + lower, looks["base"]["flat"])
    for xf in fins:
        xr = xf + g.t * k
        tip = wave(xf, xr, top) if cut_fin else [(xf, top), (xr, top)]
        cut([(xf, y + tb)] + tip + [(xr, y + tb)], looks["fins"]["flat"])
    _dim_h(ax, fins[0], fins[0] + g.t * k, top + 3.6, f"t = {_num(g.t)}", top)
    if many and top - y - tb < 5:                        # no room between short fins
        _dim_h(ax, fins[0] + g.t * k, fins[1], top + 8.4, f"S = {_num(g.S)}", top)
    elif many:
        mid = y + tb + 0.45 * (top - y - tb)
        _arrow(ax, fins[0] + g.t * k, mid, fins[1], mid, style="<|-|>")
        ax.text((fins[0] + g.t * k + fins[1]) / 2, mid, f"S = {_num(g.S)}", fontsize=7.5, color=INK,
                ha="center", va="center", zorder=7, bbox=dict(fc="white", ec="none", pad=0.8))
    _name(ax, x, y + h + 1.6, "One channel, enlarged" if many else "Fin root, enlarged", f"scale {name}")


# ── page 3: temperature map ───────────────────────────────────────────────────

class _Field:
    """Temperature of the metal [°C] against y [mm] above the base surface."""

    def __init__(self, g: _Geometry, res: dict):
        self.g, self.res = g, res
        self.back = res["T_hs_base_bottom"] - 273.15
        self.foot = res["T_base"] - 273.15
        self.tip = res["T_tip"] - 273.15
        low, high = min(self.tip, self.back), max(self.tip, self.back)
        if high - low < 1e-3:                            # practically isothermal
            low, high = low - 5e-4, high + 5e-4
        self.norm = Normalize(low, high)
        self.digits = 3 if high - low < 0.05 else 2 if high - low < 20 else 1

    def __call__(self, y):
        y = np.asarray(y, dtype=float)
        plate = (self.foot + (self.back - self.foot) * (-y / self.g.t_base) if self.g.t_base
                 else np.full_like(y, self.foot))
        fin = fin_temperature(self.res, np.clip(y, 0.0, None) * 1e-3) - 273.15
        return np.where(y < 0, plate, fin)

    def colour(self, y):
        return tuple(TEMPERATURE(self.norm(self(y))))

    def bands(self, y0: float, y1: float, n: int):
        """Split a height range into n bands with equal temperature steps, so that a steep
        profile gets fine bands. Yields (lower height, upper height, colour)."""
        y = np.linspace(y0, y1, 2001)
        T = self(y)
        if abs(T[-1] - T[0]) < 1e-9:
            return [(y0, y1, self.colour(y0))]
        order = np.argsort(T, kind="stable")
        edge = np.interp(np.linspace(T[0], T[-1], n + 1), T[order], y[order])
        edge[0], edge[-1] = y0, y1
        middle = T[0] + (T[-1] - T[0]) * (np.arange(n) + 0.5) / n
        return [(u, v, tuple(TEMPERATURE(self.norm(c))))
                for u, v, c in zip(edge[:-1], edge[1:], middle)]

    def text(self, T: float) -> str:
        return f"{T:.{self.digits}f}"

    def ticks(self) -> np.ndarray:
        return np.linspace(self.norm.vmin, self.norm.vmax, 5)

    def in_words(self) -> str:
        digits = 2 if self.norm.vmax - self.norm.vmin >= 0.05 else 3
        return (f"The colours span {_num(self.back - self.tip, digits)} K. The foot of the fins is "
                f"{_num(self.foot - (self.res['T_inf'] - 273.15), 1)} K warmer than the {self.g.gas}.")


def _coloured(ax, polygons):
    """Draw (points, fill) in the given order; fill None means outline only."""
    pts = [p for p, _ in polygons]
    fill = [(0, 0, 0, 0) if c is None else c for _, c in polygons]
    edge = [matplotlib.colors.to_rgba(INK) if c is None else c for _, c in polygons]
    ax.add_collection(PolyCollection(pts, facecolors=fill, edgecolors=edge,
                                     linewidths=[0.45 if c is None else 0.25 for _, c in polygons],
                                     zorder=3, rasterized=True))


def _sink_3d(ax, g: _Geometry, field: _Field, shape: Shape, looks: dict, x, y, w, h, fine=7.0):
    """The whole sink, coloured by its temperature. fine: px per mm of the page."""
    seen = Picture(shape, looks, round(w * fine), round(h * fine), margin=(0.02, 0.02, 0.02, 0.10))
    heights = np.linspace(-g.t_base, g.b, 600)
    colours = (heights, temperature_light(field.norm(field(heights))))
    _photo(ax, seen.draw(colours=colours), x, y, w, h)


def _section_map(ax, g: _Geometry, field: _Field, x, y, w, h):
    """Base plate and as many fins as fit, coloured. Returns the scale, its name, the page
    height of the base surface, and the right-hand ends of the plate and of the last fin."""
    side = 0.5 * min(g.S, 3 * g.t) if g.N > 1 else 3 * g.t
    k, name = _scale(min(h / g.H, w / (g.t + 2 * side)))
    n = max(1, min(g.N, int((w / k + g.S - 2 * side) / g.pitch)))
    width = n * g.t + (n - 1) * g.S + 2 * side
    y_b = y + g.t_base * k
    polygons = []
    for u, v, c in field.bands(-g.t_base, 0.0, 40) if g.t_base else []:
        polygons.append(([(x, y_b + u * k), (x + width * k, y_b + u * k),
                          (x + width * k, y_b + v * k), (x, y_b + v * k)], c))
    lefts = [x + (side + i * g.pitch) * k for i in range(n)]
    for xf in lefts:
        for u, v, c in field.bands(0.0, g.b, 100):
            polygons.append(([(xf, y_b + u * k), (xf + g.t * k, y_b + u * k),
                              (xf + g.t * k, y_b + v * k), (xf, y_b + v * k)], c))
    polygons.append((_section_outline(g, lefts, x, y, width * k, k), None))
    _coloured(ax, polygons)
    _heat_source(ax, x, y, width * k, 2.2)
    return k, name, y_b, x + width * k, lefts[-1] + g.t * k


def _temperature_page(g: _Geometry, res: dict, inputs, design: str, run_name: str, about: str):
    fig, ax = _page("Temperature heat map", design, run_name)
    field = _Field(g, res)
    T_air = res["T_inf"] - 273.15

    # the whole sink and its colour scale
    _name(ax, 12, 186.5, "Whole heat sink", about)
    _sink_3d(ax, g, field, _shape(g, inputs), _all_looks(inputs), 12, 37, 130, 144)
    cax = fig.add_axes([22 / PAGE_W, 27 / PAGE_H, 106 / PAGE_W, 4 / PAGE_H])
    bar = fig.colorbar(ScalarMappable(field.norm, TEMPERATURE), cax=cax, orientation="horizontal",
                       ticks=field.ticks())
    bar.ax.set_xticklabels([field.text(T) for T in field.ticks()], fontsize=7.5)
    bar.outline.set_linewidth(0.5); bar.ax.tick_params(width=0.5, length=2.5)
    ax.text(75, 33, "Temperature of the metal [°C]", fontsize=8, weight="bold", color=EDGE,
            ha="center")
    ax.text(75, 18.2, field.in_words(), fontsize=7, color=GREY, ha="center")

    # section with temperatures, and the profile at the same heights
    y0, h = 102.0, 74.0
    _name(ax, 150, 186.5, "From the back to the fin tip")
    k, name, y_b, x_r, x_f = _section_map(ax, g, field, 150, y0, 40, h)
    ax.text(150, 183.1, f"scale {name}", fontsize=6.5, color=GREY, va="baseline")
    marks = [(y_b + g.b * k, x_f, field.tip), (y_b, x_r, field.foot)]
    if g.b * k > 9:
        marks.insert(1, (y_b + 0.5 * g.b * k, x_f, float(field(0.5 * g.b))))
    if g.t_base:
        marks.append((y0, x_r, field.back))
    at = [m[0] for m in marks]
    for i in range(len(at) - 2, -1, -1):                 # keep the labels 3.6 mm apart
        at[i] = max(at[i], at[i + 1] + 3.6)
    for (yy, x_from, T), yl in zip(marks, at):
        ax.plot([x_from + 0.8, 192, 197], [yy, yy, yl], color=GREY, lw=0.5, zorder=5)
        ax.text(198, yl, f"{field.text(T)} °C", fontsize=7.5, color=INK, va="center")

    x_lo, x_hi = 226.0, 283.0
    T_lo, T_hi = min(T_air, field.tip), max(field.back, T_air)
    pad = 0.06 * max(T_hi - T_lo, 1e-6); T_lo, T_hi = T_lo - pad, T_hi + pad
    pax = fig.add_axes([x_lo / PAGE_W, y0 / PAGE_H, (x_hi - x_lo) / PAGE_W, (g.H * k + 3) / PAGE_H])
    y_mm = np.linspace(-g.t_base, g.b, 300)
    pax.axhspan(-g.t_base, 0, color=PALE, lw=0)
    pax.plot(field(y_mm), y_mm, color=HOT, lw=1.8)
    pax.axvline(T_air, color=AIR, lw=1.4, ls=(0, (4, 2)))
    pax.set_xlim(T_lo, T_hi); pax.set_ylim(-g.t_base, g.b + 3 / k)
    pax.set_xlabel("Temperature [°C]", fontsize=7.5, color=INK)
    pax.set_ylabel("Height above the base plate [mm]", fontsize=7.5, color=INK)
    pax.tick_params(labelsize=7, width=0.5, length=2.5); pax.grid(color=RULE, lw=0.4)
    for s in pax.spines.values():
        s.set_linewidth(0.5); s.set_color(GREY)
    pax.set_axisbelow(True)
    y_air, y_metal = -g.t_base + 0.72 * g.H, 0.18 * g.b
    T_metal = float(field(y_metal))
    pax.annotate(g.gas, (T_air, y_air), xytext=(4 if field.foot > T_air else -4, 0),
                 textcoords="offset points", fontsize=8, color=AIR, weight="bold",
                 va="center", ha="left" if field.foot > T_air else "right")
    left = T_metal > (T_lo + T_hi) / 2                   # on the side with more room
    pax.annotate("metal", (T_metal, y_metal), xytext=(-5 if left else 6, 0),
                 textcoords="offset points", fontsize=8, color=HOT, weight="bold",
                 va="center", ha="right" if left else "left")
    _name(ax, 226, 186.5, "Temperature profile", "same heights as the section on the left")

    # figures
    radiation_on = inputs.run_config["radiation"]["enabled"]
    _table(ax, 150, 214, 84, _temperature_rows(res, radiation_on), symbol_at=0.54)
    _table(ax, 221, 285, 84, _heat_rows(g, res, radiation_on), symbol_at=0.37)
    failed = _failed(res)
    if failed:
        ax.text(285, 40.5, textwrap.fill("failed: " + ", ".join(failed), 50), fontsize=6.5,
                color=HOT, ha="right", va="top", linespacing=1.3)
    ax.text(150, 32, "How to read this page", fontsize=8, weight="bold", color=EDGE)
    ax.text(150, 28.4, textwrap.fill(HOW_TO_READ.format(gas=g.gas), 104),
            fontsize=6.8, color=INK, va="top", linespacing=1.45)
    return fig


def _failed(res: dict) -> list[str]:
    return [k for k, v in res["flags"].items() if v is False and k != "all_ok"]


def _temperature_rows(res: dict, radiation_on: bool) -> list[tuple]:
    en, C = res["thermal_stack_enabled"], (lambda q: f"{res[q] - 273.15:.2f}")
    return [
        ("Temperatures [°C]",),
        ("Junction" + ("" if en["r_jc"] else " (R_jc off)"), "T_junction", C("T_junction")),
        ("Case" + ("" if en["tim"] else " (TIM off)"), "T_case", C("T_case")),
        ("Back of the base plate" if en["base_plate"] else "Back of plate (off)", "T_hs_base_btm",
         C("T_hs_base_bottom")),
        ("Foot of the fins", "T_base", C("T_base")), ("Mean of the fins", "T_fin_avg", C("T_fin_avg")),
        ("Fin tip", "T_tip", C("T_tip")), ("Ambient gas", "T_inf", C("T_inf")),
    ] + ([("Surroundings", "T_surr", C("T_surr"))] if radiation_on else [])


def _heat_rows(g: _Geometry, res: dict, radiation_on: bool) -> list[tuple]:
    share = res["Q_total"] > 0 and min(res["Q_conv_fin"], res["Q_conv_base"], res["Q_rad"]) >= 0

    def heat(label, q):                                  # no shares if heat also comes in
        row = (label, q, f"{res[q]:.2f}")
        return row + (f"{100 * res[q] / res['Q_total']:.1f} %",) if share else row

    return [
        ("Heat flows [W]",),
        heat("Heat given off", "Q_total"), heat("Convection, fins", "Q_conv_fin"),
        heat("Convection, base", "Q_conv_base"),
        heat("Radiation" if radiation_on else "Radiation (off)", "Q_rad"),
        ("Performance",),
        ("Fin efficiency", "eta_fin", f"{res['eta_fin']:.3f}"),
        (f"Resistance to {g.gas}", "R_system", f"{derived_metrics(res)['R_system']:.3f} K/W"),
        ("Validity checks", "all_ok", "OK" if res["flags"]["all_ok"] else "FAIL"),
    ]


# ── entry points ──────────────────────────────────────────────────────────────

def _about(inputs) -> str:
    op = inputs.operating
    return (f"{inputs.run_config['correlation']}  ·  {_num(op['heat_flux']['value'], 1)} W/m² on W × L  ·  "
            f"{op.get('fluid', 'air')} at {_num(op['ambient']['T_inf']['value'] - 273.15, 1)} °C "
            f"and {_num(op['ambient']['pressure']['value'] / 1e5, 2)} bar")


def sheets(res: dict, inputs) -> dict:
    """Words and figures of the two pages of a design. Table rows as in _table()."""
    g = _geometry(res, inputs)
    field, radiation_on = _Field(g, res), inputs.run_config["radiation"]["enabled"]
    return {
        "geometry": _geometry_rows(g, res), "fins": _fins(g), "source_note": SOURCE_NOTE,
        "tip_note": TIP_NOTE, "about": _about(inputs),
        "scale": [field.text(T) for T in field.ticks()],
        "in_words": field.in_words(), "temperatures": _temperature_rows(res, radiation_on),
        "heat": _heat_rows(g, res, radiation_on), "failed": _failed(res),
        "how_to_read": HOW_TO_READ.format(gas=g.gas),
    }


def write_drawing(run_folder: str | Path, designs: list[tuple[str, dict]], inputs) -> Path:
    """Write the PDF with three pages per design into the run folder.

    designs: (title, result) pairs; result is a PointResult as a dict.
    """
    run_folder = Path(run_folder)
    path = run_folder / FILE_NAME
    with plt.rc_context({"font.family": "DejaVu Sans", "pdf.fonttype": 42,
                         "hatch.linewidth": 0.35}), PdfPages(path) as pdf:
        pdf.infodict().update(Title="Heat sink: geometry and temperature map",
                              Creator=f"Heat-sink solver v{__version__}")
        for title, res in designs:
            g = _geometry(res, inputs)
            for fig in (_design_page(g, res, inputs, title, run_folder.name),
                        _geometry_page(g, res, inputs, title, run_folder.name),
                        _temperature_page(g, res, inputs, title, run_folder.name, _about(inputs))):
                pdf.savefig(fig, dpi=300)
                plt.close(fig)
    return path
