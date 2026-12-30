"""Report of a run: report.md with the main inputs, the results, the validity flags and links
to the plots, and a PDF copy if the optional packages are installed.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from .correlations import remarks
from .optimize import verdict
from .plot import MAX_SETS
from .sensitivity import without_effect
from .sweep import coolest
from .drawing import FILE_NAME as DRAWING
from .io import parse_yaml, read_text
from .metrics import derived_metrics, el_label


def _fmt_flag(v: Any) -> str:
    if v is True:  return "OK"
    if v is False: return "FAIL"
    if isinstance(v, float): return f"{v:.3g}"
    return str(v)


def _load(path: Path) -> dict:
    return parse_yaml(read_text(path), path.name)


def _input_summary_md(run_folder: Path) -> str:
    """The main inputs. The settings come from run_config_effective.yaml, so that
    command-line switches are reported correctly."""
    geom = _load(run_folder / "inputs_echoed" / "geometry.yaml")
    op   = _load(run_folder / "inputs_echoed" / "operating.yaml")
    rc   = _load(run_folder / "run_config_effective.yaml")
    size, design, gas = geom["footprint"], geom["design_variables"], op["ambient"]
    base, rad = rc["base_convection"], rc["radiation"]
    radiation = ("off" if not rad["enabled"] else
                 "on, with reflections" if rad["reflections"] else "on, without reflections")
    return "\n".join([
        "### Geometry\n",
        "| Parameter | Value | Unit |",
        "|---|---:|:---|",
        f"| Fin material        | {geom['material']} | - |",
        f"| L (fin length)      | {size['L']['value']*1000:.2f} | mm |",
        f"| W (base width)      | {size['W']['value']*1000:.2f} | mm |",
        f"| b (fin height)      | {design['b']['value']*1000:.2f} | mm |",
        f"| t (fin thickness)   | {design['t']['value']*1000:.2f} | mm |",
        f"| S (channel spacing) | {design['S']['value']*1000:.2f} | mm |",
        "",
        "### Operating conditions\n",
        "| Parameter | Value | Unit |",
        "|---|---:|:---|",
        f"| Fluid                 | {op.get('fluid', 'air')} | - |",
        f"| q'' (heat flux)       | {op['heat_flux']['value']:.1f} | W/m² |",
        f"| T_inf (ambient gas)   | {gas['T_inf']['value']-273.15:.2f} | °C |",
        f"| T_surr (surroundings) | {gas['T_surr']['value']-273.15:.2f} | °C |",
        f"| p (pressure)          | {gas['pressure']['value']/1e5:.3f} | bar |",
        "",
        "### Solver settings\n",
        "| Setting | Value |",
        "|---|---|",
        f"| correlation | {rc['correlation']} |",
        f"| radiation | {radiation} |",
        f"| base_convection | {'on' if base.get('enabled', True) else 'off'} |",
        f"| properties.reference_T | {rc['properties'].get('reference_T', 'film')} |",
        "",
    ])


def _kw(q: float) -> str:
    """Surface flux in kW/m², or a dash when there is no such surface."""
    return "—" if math.isnan(q) else f"{q/1e3:.4f}"


def _flags_md(flags: dict) -> str:
    lines = ["## Validity flags\n", "| Flag | Status |", "|---|:---:|"]
    for k, v in flags.items():
        if k == "all_ok": continue
        lines.append(f"| `{k}` | {_fmt_flag(v)} |")
    lines.append("")
    lines.append("**all_ok: OK**, every check passed." if flags["all_ok"] else
                 "**all_ok: FAIL**, at least one check failed.")
    return "\n".join(lines)


def _single_point_md(res: dict, corr_name: str, rho: float) -> str:
    m = derived_metrics(res, rho)
    C = lambda name: f"{res[name] - 273.15:.2f}"
    rows = [
        ("T_base", C("T_base"), "°C"),
        ("T_fin_avg", C("T_fin_avg"), "°C"),
        ("T_tip", C("T_tip"), "°C"),
        ("R_system, (T_junction − T_inf) / Q_total", f"{m['R_system']:.5f}", "K/W"),
        ("h_fin", f"{res['h_fin']:.3f}", "W/m²K"),
        ("h_base", f"{res['h_base']:.3f}", "W/m²K"),
        ("h_eff (area-weighted)", f"{res['h_eff']:.3f}", "W/m²K"),
        ("h_eff / mass of the fins", f"{m['h_per_mass']:.3f}", "W/m²K/kg"),
        ("eta_fin", f"{res['eta_fin']:.4f}", "-"),
        ("eta_o (for information only)", f"{res['eta_o']:.4f}", "-"),
        ("Nu_S", f"{res['Nu_S']:.3f}", "-"),
        (el_label(corr_name), f"{res['El_star']:.3g}", "-"),
    ]
    if corr_name != "bar_cohen_isoflux":
        rows.append(("El_eff = eta_fin El (used in Nu_S)", f"{res['El_eff']:.3g}", "-"))
    rows += [
        ("Nu_L", f"{res['Nu_L']:.3f}", "-"),
        ("Ra_L", f"{res['Ra_L']:.3g}", "-"),
        ("S_opt", f"{res['S_opt']*1000:.3f}", "mm"),
        ("S / S_opt", f"{res['S_over_Sopt']:.2f}", "-"),
        ("Iterations", str(res["iterations"]), "-"),
    ]
    o = ["## Results\n", "| Quantity | Value | Unit |", "|---|---:|:---|"]
    o += [f"| {name} | {value} | {unit} |" for name, value, unit in rows]

    Q, Q_conv = res["Q_total"], res["Q_conv"] if res["Q_conv"] > 0 else float("nan")
    o += [
        "", "## Heat balance\n",
        "| Heat flow | Q [W] | Share | Per unit area [kW/m²] |",
        "|---|---:|---:|---:|",
        f"| Q_conv_fin | {res['Q_conv_fin']:.4f} | {res['Q_conv_fin']/Q_conv*100:.1f} % of Q_conv "
        f"| {_kw(m['q_fin'])} |",
        f"| Q_conv_base | {res['Q_conv_base']:.4f} | {res['Q_conv_base']/Q_conv*100:.1f} % of Q_conv "
        f"| {_kw(m['q_base'])} |",
        f"| Q_conv | {res['Q_conv']:.4f} | | |",
        f"| Q_rad | {res['Q_rad']:.4f} | {res['Q_rad']/Q*100:.1f} % of Q_total | {_kw(m['q_rad'])} |",
        f"| **Q_total** | **{Q:.4f}** | | |",
        "",
        "Area: the fins, the bare base, and for Q_rad the whole convective surface A_t.",
        "", "## Layers below the fins\n",
        "| Layer | On | R [K/W] | ΔT [K] | Temperature behind it [°C] |",
        "|---|:---:|---:|---:|---:|",
    ]
    for name, key, R, T in (("Base plate", "base_plate", "R_base", "T_hs_base_bottom"),
                            ("Interface material (TIM)", "tim", "R_tim", "T_case"),
                            ("Component, junction to case", "r_jc", "R_jc", "T_junction")):
        shown = T.replace("bottom", "btm")
        o.append(f"| {name} | {'yes' if res['thermal_stack_enabled'][key] else 'no'} "
                 f"| {res[R]:.4f} | {res[R]*Q:.2f} | {shown} = {C(T)} |")
    o += ["", "## Plots\n",
          "- [Convergence](plots/convergence_dT.pdf)",
          "- [Fin temperature profile](plots/temperature_profile.pdf)",
          "", _flags_md(res["flags"])]
    return "\n".join(o)


def change_for_plus(row: dict, out: dict) -> float:
    """Change of an output when its input rises by perturbation_pct."""
    return row["dY_dX"] * row["X0"] * out["perturbation_pct"] / 100.0


def _sensitivity_md(out: dict, radiation_on: bool) -> str:
    o = []
    base = out["baseline"]["outputs"]
    o.append("## Baseline\n")
    o.append(f"T_junction = {base['T_junction']-273.15:.2f} °C  ; "
             f"T_base = {base['T_base']-273.15:.2f} °C  ; "
             f"perturbation = ± {out['perturbation_pct']:.0f} %")
    o.append("")
    for y in ("T_junction", "T_base"):
        o.append(f"## Sensitivity on {y}\n")
        o.append(f"| Variable | d{y} for +Δ [K] | S_log = (dY/Y)/(dX/X) | Fins at −Δ and +Δ |")
        o.append("|---|---:|---:|:---:|")
        rows = [r for r in out["rows"] if r["response"] == y]
        rows.sort(key=lambda r: abs(r["S_log"]), reverse=True)
        for r in rows:
            o.append(f"| {r['variable']} | {change_for_plus(r, out):+.3f} | {r['S_log']:+.4f} "
                     f"| {r['N_minus']}, {r['N_plus']} |")
        o.append("")
        o.append(f"[Tornado chart, {y}](plots/sensitivity_tornado_{y}.pdf)")
        o.append("")
    o.append("_S_log uses absolute temperature in kelvin. All eight responses are in "
             "`sensitivity.csv`._")
    idle = without_effect(out["variables"], radiation_on)
    if idle:
        o.append(f"\n_Without effect, because radiation is off: {', '.join(idle)}._")
    if any(r["N_plus"] != r["N_minus"] for r in out["rows"]):
        o.append("\n_S, t and W also change the number of fins, by whole fins. Their effect therefore "
                 "comes in jumps and depends on Δ: a small Δ may not add or remove any fin._")
    return "\n".join(o)


def _sweep_md(records: list, run_folder: Path) -> str:
    o = []
    o.append("## Sweep results\n")
    o.append(f"N_sweep, {len(records)} cases. Full table: `results.csv` and "
             "`sweep_results.xlsx`.")
    o.append("")
    if records:
        best = coolest(records)
        o.append(f"Coolest case: N = {best['N']}, S = {best['S']*1e3:.2f} mm, "
                 f"t = {best['t']*1e3:.2f} mm, b = {best['b']*1e3:.1f} mm, "
                 f"T_junction = {best['T_junction']-273.15:.2f} °C, "
                 f"all_ok = {best['flags']['all_ok']}.")
        o.append("")
    o.append("### Plots\n")
    pairs = {(r["t"], r["b"]) for r in records}
    if len(pairs) > MAX_SETS:
        varied = [v for v, x in zip(("t", "b"), zip(*pairs)) if len(set(x)) > 1]
        what = "pairs of t and b" if len(varied) == 2 else f"values of {varied[0]}"
        o.append(f"The sweep has {len(pairs)} {what}. The overview shows the best result of each; "
                 "the other graphs are for that of the coolest design.\n")
    for p in sorted((run_folder / "plots").glob("sweep_*.pdf")):
        o.append(f"- [{p.stem}](plots/{p.name})")
    o.append("")
    return "\n".join(o)


def _optimize_md(out: dict) -> str:
    o = []
    o.append("## Optimisation result\n")
    o.append(f"scipy: {out['scipy_message']}  ({out['n_evaluations']} evaluations)")
    o.append("")
    if verdict(out):
        o.append(f"**{verdict(out)}** The tables show that design.")
        o.append("")
    x  = out["x_best"]
    br = out["best_result"]
    o.append("| Design variable | Optimum | Unit |")
    o.append("|---|---:|:---|")
    o.append(f"| S* | {x['S']*1000:.3f} | mm |")
    o.append(f"| t* | {x['t']*1000:.3f} | mm |")
    o.append(f"| b* | {x['b']*1000:.3f} | mm |")
    o.append(f"| N  | {br['N']} | - |")
    o.append("")
    o.append("### Performance at optimum\n")
    o.append(f"- T_junction* = {br['T_junction']-273.15:.2f} °C  (objective)")
    o.append(f"- T_base* = {br['T_base']-273.15:.2f} °C")
    o.append(f"- h_fin = {br['h_fin']:.3f} W/m²K   h_base = {br['h_base']:.3f} W/m²K")
    o.append(f"- eta_fin = {br['eta_fin']:.4f}")
    o.append(f"- Q_conv = {br['Q_conv']:.3f} W   Q_rad = {br['Q_rad']:.3f} W")
    o.append("")
    o.append("[Convergence of the search](plots/optimize_convergence.pdf)")
    o.append("")
    o.append(_flags_md(br.get("flags", {})))
    return "\n".join(o)


def write_report(run_folder: Path, mode: str, payload: Any) -> Path:
    """Write report.md, and report.pdf or report.pdf.skipped. Returns the path of report.md.

    payload is the content of results.json: a PointResult as a dict, {"sweep": [...]}, or what
    run_sensitivity() or run_optimize() return.
    """
    run_folder = Path(run_folder)
    metadata = json.loads((run_folder / "metadata.json").read_text(encoding="utf-8"))

    parts = []
    parts.append("# Heat-sink design report\n")
    parts.append(f"**Generated**: {datetime.now().isoformat(timespec='seconds')}")
    parts.append(f"**Run folder**: `{run_folder.name}`")
    parts.append(f"**Solver version**: {metadata['solver_version']}" + (
        "" if metadata["git_commit"] == "no_git" else f", git commit `{metadata['git_commit']}`"))
    parts.append(f"**Mode**: `{mode}`")
    parts.append(f"**Geometry drawing and temperature map**: [{DRAWING}]({DRAWING})")
    parts.append("")
    parts.append("## Inputs")
    parts.append(_input_summary_md(run_folder))

    shown = payload                                  # the design that the remarks are about
    db = _load(run_folder / "inputs_echoed" / "solid_materials.yaml")["materials"]
    material = db[metadata["material_used"]]
    if mode == "single_point":
        parts.append(_single_point_md(payload, metadata["correlation"], float(material["rho"])))
    elif mode == "sweep":
        parts.append(_sweep_md(payload["sweep"], run_folder))
        shown = coolest(payload["sweep"])
    elif mode == "sensitivity":
        parts.append(_sensitivity_md(payload, metadata["radiation"]))
        shown = payload["baseline"]["full_result"]
    elif mode == "optimize":
        parts.append(_optimize_md(payload))
        shown = payload["best_result"]
    radiation = {"enabled": metadata["radiation"], "reflections": metadata["reflections"]}
    parts += [f"\n**Note**: {text}"
              for text in remarks(metadata["correlation"], radiation, shown, float(material["epsilon"]))]

    md_path = run_folder / "report.md"
    md_path.write_text("\n".join(parts), encoding="utf-8")

    # optional PDF
    try:
        from weasyprint import HTML, CSS
        import markdown as md_mod
        html = md_mod.markdown("\n".join(parts), extensions=["tables"])
        css  = CSS(string="body { font-family: sans-serif; max-width: 800px; "
                          "margin: 2em auto; } table { border-collapse: collapse; } "
                          "th, td { border: 1px solid #888; padding: 4px 8px; } "
                          "code { background: #eee; padding: 0 4px; }")
        pdf_path = run_folder / "report.pdf"
        HTML(string=html, base_url=str(run_folder)).write_pdf(pdf_path, stylesheets=[css])
    except Exception as exc:
        (run_folder / "report.pdf.skipped").write_text(
            f"PDF rendering skipped: {type(exc).__name__}: {exc}\n"
            "To enable it: pip install weasyprint markdown, plus the system libraries "
            "Pango and Cairo.\n", encoding="utf-8")

    return md_path
