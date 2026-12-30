"""Graphs (PDF) and Excel files of a run.

single_point
  convergence_dT.pdf          dT against the passes of the loop
  temperature_profile.pdf     temperature along the fin height
sweep
  sweep_temperatures.pdf      T_junction, T_base and T_fin_avg against N; S on a second axis
  sweep_heat_flux.pdf         Q_total, Q_conv_fin, Q_conv_base and Q_rad against N
  sweep_performance.pdf       h_eff, h/mass and R_system against N
  sweep_overview.pdf          only if t or b varies: the lowest T_junction for each t and b
  sweep_results.xlsx          all values, one line per design
  If t or b varies, the first three come once for each pair of t and b, up to MAX_SETS pairs.
  With more pairs they come for the pair of the coolest design only.
sensitivity
  sensitivity_tornado_T_junction.pdf, sensitivity_tornado_T_base.pdf
                              S_log of every input
optimize
  optimize_convergence.pdf    T_junction of every design calculated, and the lowest inside the limits
  optimize_results.xlsx       the best design
"""
from __future__ import annotations

import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import openpyxl
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .looks import TABLE
from .metrics import derived_metrics, fin_temperature
from .optimize import verdict
from .sweep import coolest

#: with more pairs of t and b than this, a sweep gets one set of graphs instead of one for each
MAX_SETS = 6

# ── style of the graphs ───────────────────────────────────────────────────────
# the colours of the drawing and of the page of the interface
_INK, _GREY, _EDGE, _GRID, _BLUE = "#17242f", "#566572", "#1f4e79", "#dbe3ea", "#1f6fbf"
_C = {
    "T_junction": "#d9531e", "T_base": _BLUE, "T_fin": "#a52c74", "T_inf": "#2878bd",
    "Q_total": _INK, "Q_fin": _BLUE, "Q_base": "#d07a10", "Q_rad": "#a52c74",
    "hotter": "#d9531e", "cooler": _BLUE,
}
_STYLE = {
    "font.size": 9, "text.color": _INK, "axes.labelcolor": _GREY, "axes.labelsize": 9,
    "axes.edgecolor": "#8795a1", "axes.linewidth": 0.8, "axes.spines.top": False,
    "axes.spines.right": False, "xtick.color": _GREY, "ytick.color": _GREY,
    "axes.grid": True, "grid.color": _GRID, "grid.linewidth": 0.7, "axes.axisbelow": True,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlecolor": _EDGE,
    "axes.titlelocation": "left", "axes.titlepad": 11, "lines.linewidth": 1.9,
    "legend.frameon": False, "legend.fontsize": 8.5,
}
_WHOLE = MaxNLocator(integer=True, nbins=9)
#: names of the inputs in the sensitivity graphs
_NAMES = {"b": "Fin height b", "t": "Fin thickness t", "S": "Spacing S", "L": "Length L",
          "W": "Width W", "q_flux": "Heat flux q″", "T_inf": "Gas temperature T_inf",
          "T_surr": "Surroundings T_surr", "p": "Pressure p", "epsilon": "Emissivity ε"}


# ── Excel styles ──────────────────────────────────────────────────────────────
_HEAD_FONT, _HEAD_FILL = Font(bold=True, color="FFFFFF", size=10), PatternFill("solid", fgColor="1F4E79")
_PALE = PatternFill("solid", fgColor="EBF3FB")
_THIN = Side(style="thin", color="BFBFBF")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _save(fig: plt.Figure, path: Path) -> None:
    fig.savefig(path, format="pdf", bbox_inches="tight", dpi=200)
    plt.close(fig)


# ── single-point ─────────────────────────────────────────────────────────────

def _apart(values: list[float], gap: float) -> list[float]:
    """The values, moved apart where they are closer than gap, so that labels do not collide."""
    order = sorted(range(len(values)), key=values.__getitem__)
    out = list(values)
    for below, i in zip(order, order[1:]):
        out[i] = max(out[i], out[below] + gap)
    shift = (max(out) - max(values)) / 2                      # half of the push goes down
    return [v - shift for v in out]


@plt.rc_context(_STYLE)
def plot_single_point(res: dict, plots_dir: Path, *, material: dict) -> None:
    d = derived_metrics(res, float(material["rho"]))

    # ── 1. Picard convergence ────────────────────────────────────────────────
    fig, ax = plt.subplots(figsize=(6, 3.8))
    hist = res["history_dT"]
    ax.plot(range(1, len(hist) + 1), hist, marker="o", ms=6, mec="white", mew=1, color=_BLUE)
    ax.annotate(f"{hist[-1]:.3f} K", (len(hist), hist[-1]), xytext=(0, 9), color=_INK,
                textcoords="offset points", ha="right", weight="bold")
    ax.set_xlabel("Pass of the loop"); ax.set_ylabel("T_base − T_inf  [K]")
    ax.set_title("Convergence of the temperature rise")
    ax.xaxis.set_major_locator(_WHOLE)
    ax.ticklabel_format(axis="y", useOffset=False)
    if np.ptp(ax.get_ylim()) < 1.0:                           # a good first guess: show no noise
        ax.set_ylim(hist[-1] - 0.5, hist[-1] + 0.5)
    _save(fig, plots_dir / "convergence_dT.pdf")

    # ── 2. Temperature along the fin height, against the gas and enlarged ────
    y = np.linspace(0.0, res["b"], 200)
    C = lambda key: res[key] - 273.15
    metal = fin_temperature(res, y) - 273.15
    fig, (whole, near) = plt.subplots(1, 2, figsize=(10, 4.5), width_ratios=(1, 1.25))
    fig.subplots_adjust(left=0.07, right=0.85, top=0.90, bottom=0.27, wspace=0.25)
    for ax in (whole, near):
        ax.plot(y * 1e3, metal, lw=2.4, color=_C["T_fin"])
        ax.set_xlim(0, res["b"] * 1e3)
        ax.set_xlabel("Height above the base plate  [mm]")
    whole.set_ylabel("Temperature  [°C]"); whole.set_title("The fin and the gas")
    whole.axhline(C("T_inf"), ls="--", lw=1.5, color=_C["T_inf"])
    up = 1 if C("T_inf") <= metal[-1] else -1
    whole.annotate(f"gas {C('T_inf'):.1f} °C", (0, C("T_inf")), xytext=(8, 7 * up), color=_C["T_inf"],
                   textcoords="offset points", va="bottom" if up > 0 else "top", weight="bold")
    whole.annotate("fin", (0, metal[0]), xytext=(8, -7 * up), color=_C["T_fin"], weight="bold",
                   textcoords="offset points", va="top" if up > 0 else "bottom")
    whole.margins(y=0.14)

    near.set_title("The fin, enlarged")
    marks = [("T_junction", _C["T_junction"], "--"), ("T_base", _C["T_base"], ":"),
             ("T_fin_avg", _GREY, "-."), ("T_tip", None, "")]
    for key, colour, dashes in marks:
        if colour:
            near.axhline(C(key), ls=dashes, lw=1.4, color=colour)
    near.margins(y=0.10)
    lo, hi = near.get_ylim()
    values = [C(key) for key, _, _ in marks]
    for (key, colour, _), T, at in zip(marks, values, _apart(values, 0.075 * (hi - lo))):
        near.annotate(f"{key} = {T:.2f} °C", (1.0, T), xytext=(1.05, at), color=colour or _C["T_fin"],
                      xycoords=near.get_yaxis_transform(), textcoords=near.get_yaxis_transform(),
                      va="center", fontsize=8.5, annotation_clip=False,
                      arrowprops=dict(arrowstyle="-", color="#aab6c1", lw=0.7, shrinkA=1, shrinkB=1))

    figures = [("Flux, fins", d["q_fin"] / 1e3, ".4f", "kW/m²"), ("Flux, bare base", d["q_base"] / 1e3, ".4f", "kW/m²"),
               ("Flux, radiation", d["q_rad"] / 1e3, ".4f", "kW/m²"), ("h_eff", res["h_eff"], ".1f", "W/m²K"),
               ("h / mass", d["h_per_mass"], ".1f", "W/m²K/kg"), ("R_system", d["R_system"], ".4f", "K/W")]
    if res["Q_rad"] == 0:                                     # radiation is off
        del figures[2]
    for i, (name, value, digits, unit) in enumerate(figures):
        x = 0.07 + 0.93 / len(figures) * i
        fig.text(x, 0.105, name, fontsize=8, color=_GREY)
        fig.text(x, 0.055, "none" if math.isnan(value) else f"{value:{digits}} {unit}", fontsize=9.5,
                 weight="bold")
    _save(fig, plots_dir / "temperature_profile.pdf")


# ── sweep ─────────────────────────────────────────────────────────────────────

def _spacing_above(ax, recs: list[dict], xvals) -> None:
    """Second x-axis above a graph of the sweep: the spacing S [mm] at each number of fins."""
    top = ax.twiny()
    top.grid(False)
    top.set_xlim(ax.get_xlim())
    step = max(1, len(xvals) // 8)                            # not every point gets a label
    top.set_xticks(xvals[::step], [f"{r['S'] * 1e3:.1f}" for r in recs[::step]], fontsize=7)
    top.tick_params(length=0, pad=1)
    top.set_xlabel("Spacing S [mm] at which the fins fill the base", fontsize=7.5, labelpad=4)
    ax.set_title(ax.get_title(loc="left"), pad=33)


def _best(ax, x, y, text: str) -> None:
    """Mark the lowest point of a curve."""
    i = int(np.argmin(y))
    side = "left" if i < 0.25 * len(x) else "right" if i > 0.75 * len(x) else "center"
    ax.plot(x[i], y[i], "o", ms=9, mfc="white", mec=_INK, mew=1.6, zorder=5)
    ax.annotate(text.format(x=x[i], y=y[i]), (x[i], y[i]), xytext=(x[i], 0.45), zorder=6, ha=side,
                textcoords=ax.get_xaxis_transform(), weight="bold",
                bbox=dict(boxstyle="square,pad=0.25", fc="white", ec="none", alpha=0.85),
                arrowprops=dict(arrowstyle="-", color=_GREY, lw=0.8, shrinkA=0, shrinkB=6))


@plt.rc_context(_STYLE)
def plot_sweep(records: list[dict], plots_dir: Path, *, material: dict) -> None:
    rho = float(material["rho"])

    # one group of records, and one set of figures, for each pair (t, b)
    any_t_sweep = any(r.get("_t_sweep") for r in records)
    any_b_sweep = any(r.get("_b_sweep") for r in records)

    def _subkey(r):
        return (round(r["t"] * 1e6) if any_t_sweep else 0,     # 1 um resolution
                round(r["b"] * 1e6) if any_b_sweep else 0)

    subkeys = list(dict.fromkeys(_subkey(r) for r in records))  # unique, ordered
    if any_t_sweep or any_b_sweep:
        _sweep_overview(records, any_t_sweep, any_b_sweep, plots_dir / "sweep_overview.pdf")
    if len(subkeys) > MAX_SETS:
        subkeys = [_subkey(coolest(records))]

    for sk in subkeys:
        recs = [r for r in records if _subkey(r) == sk]
        x = np.array([r["N"] for r in recs], dtype=float)

        # Sub-group label for file names and titles
        t_mm, b_mm = recs[0]["t"] * 1e3, recs[0]["b"] * 1e3
        suffix = (f"_t{t_mm:.3f}mm" if any_t_sweep else "") + (f"_b{b_mm:.2f}mm" if any_b_sweep else "")
        extra = (f", t = {t_mm:.2f} mm" if any_t_sweep else "") + (f", b = {b_mm:.1f} mm" if any_b_sweep else "")
        drecs = [derived_metrics(r, rho) for r in recs]
        dots = dict(marker="o", ms=3.5) if len(x) < 60 else {}

        # ── temperatures: close together, so each line has its own dashes ───
        fig, ax = plt.subplots(figsize=(7.5, 4.8))
        for key, colour, dashes in (("T_junction", _C["T_junction"], "-"), ("T_base", _C["T_base"], "--"),
                                    ("T_fin_avg", _C["T_fin"], ":")):
            ax.plot(x, [r[key] - 273.15 for r in recs], dashes, color=colour, label=key,
                    **(dots if dashes == "-" else {}))
        _best(ax, x, [r["T_junction"] - 273.15 for r in recs], "{x:.0f} fins, {y:.1f} °C")
        ax.set_xlabel("Number of fins N"); ax.set_ylabel("Temperature  [°C]")
        ax.set_title(f"Temperatures{extra}")
        ax.legend()
        _spacing_above(ax, recs, x)
        _save(fig, plots_dir / f"sweep_temperatures{suffix}.pdf")

        # ── heat flows ──────────────────────────────────────────────────────
        fig, ax = plt.subplots(figsize=(7.5, 4.8))
        for key, colour, name in (("Q_total", "Q_total", "Q_total, all of it"), ("Q_conv_fin", "Q_fin", "Q_conv_fin, convection from the fins"),
                                  ("Q_conv_base", "Q_base", "Q_conv_base, convection from the bare base"),
                                  ("Q_rad", "Q_rad", "Q_rad, radiation")):
            if key != "Q_rad" or any(r[key] for r in recs):
                ax.plot(x, [r[key] for r in recs], color=_C[colour], label=name, **dots)
        ax.set_xlabel("Number of fins N"); ax.set_ylabel("Heat flow  [W]")
        ax.set_title(f"Heat flows{extra}")
        ax.set_ylim(bottom=min(0.0, ax.get_ylim()[0]))
        ax.legend(ncols=2, loc="upper center", bbox_to_anchor=(0.5, -0.13))
        _spacing_above(ax, recs, x)
        _save(fig, plots_dir / f"sweep_heat_flux{suffix}.pdf")

        # ── coefficient, coefficient per mass, resistance: a graph for each ─
        fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.4))
        for ax, y, title, unit in zip(axes, ([r["h_eff"] for r in recs], [d["h_per_mass"] for d in drecs],
                                             [d["R_system"] for d in drecs]),
                                      ("Heat transfer coefficient h_eff", "h_eff / mass of the fins", "Thermal resistance R_system"),
                                      ("W/m²K", "W/m²K/kg", "K/W")):
            ax.plot(x, y, color=_BLUE, **dots)
            ax.set_xlabel("Number of fins N"); ax.set_ylabel(unit)
            ax.set_title(title + (extra if ax is axes[0] else ""))
            _spacing_above(ax, recs, x)
        _best(axes[2], x, [d["R_system"] for d in drecs], "{x:.0f} fins, {y:.3f} K/W")
        fig.tight_layout(w_pad=2.5)
        _save(fig, plots_dir / f"sweep_performance{suffix}.pdf")

    _write_sweep_excel(records, plots_dir.parent, rho)


def _sweep_overview(records: list[dict], with_t: bool, with_b: bool, path: Path) -> None:
    """The lowest T_junction for each thickness and height, each at its own best number of fins."""
    best = {}
    for r in records:
        best.setdefault((r["t"], r["b"]), []).append(r)
    best = {pair: coolest(rs) for pair, rs in best.items()}
    top = coolest(list(best.values()))
    T = lambda r: r["T_junction"] - 273.15
    words = f"{top['N']} fins, {T(top):.1f} °C"

    if with_t and with_b:
        ts, bs = (sorted({pair[i] for pair in best}) for i in (0, 1))
        grid = np.array([[T(best[t, b]) if (t, b) in best else np.nan for t in ts] for b in bs])
        fig, ax = plt.subplots(figsize=(7.5, 5.4))
        ax.grid(False)
        colours = LinearSegmentedColormap.from_list("temperature", TABLE["temperature"])
        picture = ax.pcolormesh(np.array(ts) * 1e3, np.array(bs) * 1e3, grid, cmap=colours, shading="nearest",
                                rasterized=True)
        bar = fig.colorbar(picture, ax=ax, pad=0.02)
        bar.set_label("Lowest T_junction  [°C]")
        bar.outline.set_visible(False)
        x, y = top["t"] * 1e3, top["b"] * 1e3
        right = x > (ts[0] + ts[-1]) / 2 * 1e3
        ax.plot(x, y, "o", ms=9, mfc="white", mec=_INK, mew=1.6, zorder=5, clip_on=False)
        ax.annotate(words, (x, y), xytext=(-12 if right else 12, -4), textcoords="offset points", weight="bold",
                    ha="right" if right else "left", va="top", zorder=6,
                    bbox=dict(boxstyle="square,pad=0.3", fc="white", ec="none", alpha=0.85))
        ax.set_xlabel("Fin thickness t  [mm]"); ax.set_ylabel("Fin height b  [mm]")
    else:
        key, name = ("t", "Fin thickness t  [mm]") if with_t else ("b", "Fin height b  [mm]")
        line = sorted(best.values(), key=lambda r: r[key])
        x, y = [r[key] * 1e3 for r in line], [T(r) for r in line]
        fig, ax = plt.subplots(figsize=(7.5, 4.8))
        ax.plot(x, y, color=_C["T_junction"], **(dict(marker="o", ms=3.5) if len(x) < 60 else {}))
        for r, x_, y_ in list(zip(line, x, y))[::max(1, len(line) // 12)]:
            ax.annotate(f"{r['N']}", (x_, y_), xytext=(0, 7), textcoords="offset points", ha="center",
                        fontsize=7.5, color=_GREY)
        ax.set_xlabel(name); ax.set_ylabel("Lowest T_junction  [°C]")
        ax.margins(y=0.14)
    ax.set_title("Coolest design for each " + ("thickness and height" if with_t and with_b else
                                               "thickness" if with_t else "height")
                 + ("" if with_t and with_b else "; the figures are the numbers of fins"))
    _save(fig, path)


def _write_sweep_excel(records: list[dict], run_folder: Path, rho: float) -> None:
    """Write sweep_results.xlsx."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sweep Results"
    hdr_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    headers = [
        # geometry
        ("Case",           ""),
        ("S",              "mm"),
        ("t",              "mm"),
        ("b",              "mm"),
        ("N fins",         "—"),
        # temperatures
        ("T_junction",     "°C"),
        ("T_base",         "°C"),
        ("T_fin_avg",      "°C"),
        ("T_inf",          "°C"),
        # heat transfer
        ("Q_total",        "W"),
        ("Q_conv_fin",     "W"),
        ("Q_conv_base",    "W"),
        ("Q_rad",          "W"),
        ("q_fin",          "kW/m²"),
        ("q_base",         "kW/m²"),
        ("q_rad",          "kW/m²"),
        # HTC
        ("h_fin",          "W/m²K"),
        ("h_base",         "W/m²K"),
        ("h_eff",          "W/m²K"),
        ("h_per_mass",     "W/m²K/kg"),
        # perf
        ("eta_fin",        "—"),
        ("R_system",       "K/W"),
        ("m_sink",         "g"),
        ("converged",      ""),
        ("all checks",     ""),
    ]

    # header row 1: names
    for col, (name, _) in enumerate(headers, 1):
        c = ws.cell(row=1, column=col, value=name)
        c.font = _HEAD_FONT; c.fill = _HEAD_FILL
        c.alignment = hdr_align; c.border = _BORDER

    # header row 2: units
    unit_fill = PatternFill("solid", fgColor="2E75B6")
    for col, (_, unit) in enumerate(headers, 1):
        c = ws.cell(row=2, column=col, value=unit)
        c.font = Font(color="FFFFFF", size=9)
        c.fill = unit_fill; c.alignment = hdr_align; c.border = _BORDER

    # data rows
    for i, rec in enumerate(records):
        row  = i + 3
        fill = _PALE if i % 2 == 0 else PatternFill()
        d    = derived_metrics(rec, rho)

        vals = [
            i + 1,
            round(rec["S"] * 1e3, 4),
            round(rec["t"] * 1e3, 4),
            round(rec["b"] * 1e3, 4),
            rec["N"],
            round(rec["T_junction"] - 273.15, 3),
            round(rec["T_base"]     - 273.15, 3),
            round(rec["T_fin_avg"]  - 273.15, 3),
            round(rec["T_inf"]      - 273.15, 3),
            round(rec["Q_total"],      4),
            round(rec["Q_conv_fin"],   4),
            round(rec["Q_conv_base"],  4),
            round(rec["Q_rad"],        4),
            round(d["q_fin"]  / 1e3,   4),
            round(d["q_base"] / 1e3,   4) if not math.isnan(d["q_base"]) else "",
            round(d["q_rad"]  / 1e3,   4),
            round(rec["h_fin"],   3),
            round(rec["h_base"],  3),
            round(rec["h_eff"],   3),
            round(d["h_per_mass"], 3),
            round(rec["eta_fin"],  4),
            round(d["R_system"],   5),
            round(d["m_sink"] * 1e3, 3),
            rec["converged"],
            "passed" if rec["flags"]["all_ok"] else "not all",
        ]
        for col, val in enumerate(vals, 1):
            c = ws.cell(row=row, column=col, value=val)
            c.fill = fill; c.border = _BORDER
            c.alignment = Alignment(horizontal="center")

    # column widths
    col_widths = [6, 7, 7, 7, 7, 11, 11, 11, 9,
                  9, 12, 13, 9, 9, 9, 9,
                  9, 9, 9, 12, 9, 10, 9, 10, 11]
    for col, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(col)].width = w

    ws.freeze_panes = "A3"

    wb.save(run_folder / "sweep_results.xlsx")


# ── sensitivity ───────────────────────────────────────────────────────────────

@plt.rc_context(_STYLE)
def plot_sensitivity(out: dict, plots_dir: Path) -> None:
    """Tornado charts: S_log of T_junction and of T_base."""
    if not out["rows"]:
        return

    for response in ("T_junction", "T_base"):
        rows = sorted((r for r in out["rows"] if r["response"] == response), key=lambda r: abs(r["S_log"]))
        values = [r["S_log"] for r in rows]
        fig, ax = plt.subplots(figsize=(7.5, max(3, 0.48 * len(rows) + 1.5)))
        ax.barh([_NAMES.get(r["variable"], r["variable"]) for r in rows], values, height=0.56, zorder=3,
                color=[_C["hotter"] if v >= 0 else _C["cooler"] for v in values])
        ax.axvline(0, color="#8795a1", lw=1.0, zorder=4)
        for i, v in enumerate(values):
            ax.annotate(f"{v:+.3f}".replace("-", "−"), (v, i), xytext=(6 if v >= 0 else -6, 0), va="center",
                        textcoords="offset points", ha="left" if v >= 0 else "right", color=_INK, fontsize=8.5)
        lo, hi = min(0.0, *values), max(0.0, *values)
        room = 0.16 * max(hi - lo, 1e-9)                      # for the figures at both ends
        ax.set_xlim(lo - (room if lo < 0 else 0), hi + (room if hi > 0 else 0))
        ax.set_xlabel("Index S_log = d ln(response) / d ln(input)")
        ax.set_title(f"What changes {response}: each input ±{out['perturbation_pct']:g} %")
        ax.grid(False, axis="y"); ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0, labelcolor=_INK)
        ax.legend(handles=[Patch(color=_C["hotter"], label="more of it: hotter"),
                           Patch(color=_C["cooler"], label="more of it: cooler")],
                  loc="lower right", handlelength=1.1, handleheight=1.1)
        _save(fig, plots_dir / f"sensitivity_tornado_{response}.pdf")


# ── optimize ──────────────────────────────────────────────────────────────────

@plt.rc_context(_STYLE)
def plot_optimize(out: dict, plots_dir: Path, *, material: dict) -> None:
    T = np.array([h["T_junction"] - 273.15 for h in out["history"]])
    allowed = np.array([h["penalty"] == 0 for h in out["history"]])
    n = np.arange(1, len(T) + 1)
    coolest = np.minimum.accumulate(np.where(allowed, T, np.inf))     # only designs inside the limits
    coolest[np.isinf(coolest)] = np.nan
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for which, colour, name in ((~allowed, "#d5dbe1", "breaks a limit"), (allowed, "#7f9dba", "inside the limits")):
        ax.scatter(n[which], T[which], s=7, alpha=0.45, color=colour, linewidths=0, label=name)
    ax.plot(n, coolest, lw=2.4, color=_C["T_junction"], label="coolest so far, inside the limits")
    if allowed.any():
        ax.annotate(f"{coolest[-1]:.2f} °C", (n[-1], coolest[-1]), xytext=(0, -8), weight="bold",
                    textcoords="offset points", ha="right", va="top")
    ax.set_xlabel("Designs calculated"); ax.set_ylabel("T_junction  [°C]")
    ax.set_title("Search for the coolest design" + ("" if allowed.any() else ": none meets the limits"))
    ax.margins(y=0.10)
    ax.legend(loc="upper right", markerscale=2)
    _save(fig, plots_dir / "optimize_convergence.pdf")

    _write_optimize_excel(out, plots_dir.parent, float(material["rho"]))


def _write_optimize_excel(out: dict, run_folder: Path, rho: float) -> None:
    """Write optimize_results.xlsx."""
    br = out["best_result"]
    d  = derived_metrics(br, rho)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Optimisation Result"
    center = Alignment(horizontal="center")

    def _hdr(row, col, text):
        c = ws.cell(row=row, column=col, value=text)
        c.font = _HEAD_FONT; c.fill = _HEAD_FILL
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.border = _BORDER

    # Title row
    title = ws.cell(row=1, column=1,
                    value="Optimisation Result — Minimum T_junction")
    title.font = Font(bold=True, size=13, color="1F4E79")
    ws.merge_cells("A1:C1")

    ws.cell(row=2, column=1, value=f"Scipy: {out['scipy_message']}")
    ws.cell(row=2, column=2, value=f"Evaluations: {out['n_evaluations']}")
    if verdict(out):
        ws.cell(row=3, column=1, value=verdict(out)).font = Font(bold=True, color="B3261E")

    _hdr(4, 1, "Parameter"); _hdr(4, 2, "Value"); _hdr(4, 3, "Unit")

    rows_data = [
        # Optimal geometry
        ("─── Optimal geometry ───",   "",       ""),
        ("S* (fin spacing)",            round(br["S"] * 1e3, 4),   "mm"),
        ("t* (fin thickness)",          round(br["t"] * 1e3, 4),   "mm"),
        ("b* (fin height)",             round(br["b"] * 1e3, 4),   "mm"),
        ("N* (number of fins)",         br["N"],                    "—"),
        ("L (channel length)",          round(br["L"] * 1e3, 2),   "mm"),
        ("W (base width)",              round(br["W"] * 1e3, 2),   "mm"),
        # Temperatures
        ("─── Temperatures ───",        "",       ""),
        ("T_junction*",                 round(br["T_junction"] - 273.15, 3),  "°C"),
        ("T_case",                      round(br["T_case"]     - 273.15, 3),  "°C"),
        ("T_hs_base_bottom",            round(br["T_hs_base_bottom"] - 273.15, 3), "°C"),
        ("T_base",                      round(br["T_base"]     - 273.15, 3),  "°C"),
        ("T_fin_avg",                   round(br["T_fin_avg"]  - 273.15, 3),  "°C"),
        ("T_tip",                       round(br["T_tip"]      - 273.15, 3),  "°C"),
        ("T_inf",                       round(br["T_inf"]      - 273.15, 3),  "°C"),
        # Thermal resistance
        ("─── Thermal resistance ───",  "",       ""),
        ("R_jc",                        round(br["R_jc"],  5),   "K/W"),
        ("R_tim",                       round(br["R_tim"], 5),   "K/W"),
        ("R_base",                      round(br["R_base"],5),   "K/W"),
        ("R_system (junction–ambient)", round(d["R_system"], 5), "K/W"),
        # Heat transfer
        ("─── Heat transfer ───",       "",       ""),
        ("Q_total",                     round(br["Q_total"],      4),  "W"),
        ("Q_conv_fin",                  round(br["Q_conv_fin"],   4),  "W"),
        ("Q_conv_base",                 round(br["Q_conv_base"],  4),  "W"),
        ("Q_rad",                       round(br["Q_rad"],        4),  "W"),
        ("Radiation fraction",          round(br["rad_fraction"] * 100, 2), "%"),
        ("q_fin (fin surface)",         round(d["q_fin"]  / 1e3, 4),  "kW/m²"),
        ("q_base (base surface)",       round(d["q_base"] / 1e3, 4) if not math.isnan(d["q_base"]) else "N/A", "kW/m²"),
        ("q_rad  (per A_t)",            round(d["q_rad"]  / 1e3, 4),  "kW/m²"),
        # HTC
        ("─── Heat transfer coefficient ───", "",  ""),
        ("h_fin (channel)",             round(br["h_fin"],   3),   "W/m²K"),
        ("h_base (isolated plate)",     round(br["h_base"],  3),   "W/m²K"),
        ("h_eff  (area-weighted)",      round(br["h_eff"],   3),   "W/m²K"),
        ("h / mass of sink",            round(d["h_per_mass"], 3), "W/m²K/kg"),
        ("Fin array mass",              round(d["m_sink"] * 1e3, 3), "g"),
        # Fin
        ("─── Fin performance ───",     "",       ""),
        ("eta_fin",                     round(br["eta_fin"], 5),  "—"),
        ("eta_o (overall)",             round(br["eta_o"],   5),  "—"),
        ("Nu_S",                        round(br["Nu_S"],    4),  "—"),
        ("El_star",                     round(br["El_star"], 4),  "—"),
        ("S_opt",                       round(br["S_opt"] * 1e3, 4), "mm"),
        ("S / S_opt",                   round(br["S_over_Sopt"], 4), "—"),
        # Solver
        ("─── Solver ───",              "",       ""),
        ("Converged",                   str(br["flags"]["converged"]), ""),
        ("Energy balance OK",           str(br["flags"]["energy_balance_ok"]), ""),
        ("All flags OK",                str(br["flags"]["all_ok"]), ""),
    ]

    for i, (param, val, unit) in enumerate(rows_data):
        row = i + 5
        is_section = str(param).startswith("───")
        c1 = ws.cell(row=row, column=1, value=param)
        c2 = ws.cell(row=row, column=2, value=val)
        c3 = ws.cell(row=row, column=3, value=unit)
        if is_section:
            for c in (c1, c2, c3):
                c.font = Font(bold=True, color="1F4E79", size=9)
                c.fill = PatternFill("solid", fgColor="D6E4F0")
                c.border = _BORDER
        else:
            c1.font = Font(size=10); c1.border = _BORDER
            c1.alignment = Alignment(horizontal="left")
            for c in (c2, c3):
                c.fill = _PALE; c.border = _BORDER; c.alignment = center

    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 14
    ws.freeze_panes = "A5"

    wb.save(run_folder / "optimize_results.xlsx")
