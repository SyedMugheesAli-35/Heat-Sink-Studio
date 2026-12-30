"""Starts the heat-sink solver. README.md shows how to use it; python run.py --help lists
the switches.
"""
from __future__ import annotations

import sys

if sys.version_info < (3, 10):
    sys.exit("The solver needs Python 3.10 or later. This is Python " + sys.version.split()[0] + ".")

import argparse
import csv
import textwrap
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))              # so that it also starts from another folder

try:
    import matplotlib, numpy, openpyxl, scipy, yaml
except ImportError as exc:
    sys.exit(f"The Python package {exc.name} is not installed. Install all packages with\n"
             f"    {sys.executable} -m pip install -r \"{HERE / 'requirements.txt'}\"")

from solver.checks import InputError
from solver.io import load_inputs, create_run_folder, dump_results, plain
from solver.correlations import remarks
from solver.metrics import derived_metrics, el_label
from solver.properties import FluidProps
from solver.iterate import solve_point
from solver.sweep import coolest, run_sweep
from solver.sensitivity import run_sensitivity, without_effect
from solver.optimize import run_optimize, verdict
from solver.plot import (plot_single_point, plot_sweep,
                          plot_sensitivity, plot_optimize)
from solver.report import change_for_plus, write_report
from solver.drawing import write_drawing


def _print_flags(flags: dict) -> None:
    print("\n--- Validity ---")
    width = max(len(k) for k in flags)
    for k, v in flags.items():
        mark = "OK" if v is True else ("FAIL" if v is False else f"{v:.3g}" if isinstance(v, float) else str(v))
        print(f"  {k:<{width}}  {mark}")


def _print_remarks(inputs, res: dict) -> None:
    rc = inputs.run_config
    for text in remarks(rc["correlation"], rc["radiation"], res, float(inputs.material["epsilon"])):
        print("\n" + textwrap.fill("Note: " + text, 90))


def _print_single_point(res, corr_name: str, fluid_name: str, material: dict) -> None:
    """Print the result of one design."""
    m = derived_metrics(asdict(res), rho=float(material["rho"]))

    # ── header ────────────────────────────────────────────────────────────
    print("\n========== HEAT-SINK SOLUTION ==========")
    print(f"Geometry : L={res.L*1e3:.1f} mm  W={res.W*1e3:.1f} mm  "
          f"b={res.b*1e3:.1f} mm  t={res.t*1e3:.2f} mm  "
          f"S={res.S*1e3:.2f} mm  N={res.N}")
    print(f"Material : k={material['k']:.0f} W/m·K  epsilon={material['epsilon']:.2f}")
    print(f"Fluid    : {fluid_name}  T_film={res.T_film:.1f} K")
    print(f"Operating: q'' = {res.q_flux:.1f} W/m²  "
          f"Q = {res.q_flux * res.W * res.L:.4g} W  "
          f"T_inf = {res.T_inf-273.15:.1f} °C  "
          f"T_surr = {res.T_surr-273.15:.1f} °C  "
          f"p = {res.p/1e5:.2f} bar")
    print(f"Correlation: {corr_name}")

    # ── temperature chain ─────────────────────────────────────────────────
    print("\n--- Temperatures (junction → ambient) ---")
    ts = res.thermal_stack_enabled
    if ts.get("r_jc"):
        print(f"  T_junction      = {res.T_junction-273.15:8.2f} °C  "
              f"[R_jc = {res.R_jc:.4f} K/W]")
    else:
        print(f"  T_junction      = {res.T_junction-273.15:8.2f} °C  [R_jc disabled]")
    if ts.get("tim"):
        print(f"  T_case          = {res.T_case-273.15:8.2f} °C  "
              f"[R_TIM = {res.R_tim:.4f} K/W]")
    else:
        print(f"  T_case          = {res.T_case-273.15:8.2f} °C  [TIM disabled]")
    if ts.get("base_plate"):
        print(f"  T_hs_base_btm   = {res.T_hs_base_bottom-273.15:8.2f} °C  "
              f"[R_base = {res.R_base:.4f} K/W]")
    else:
        print(f"  T_hs_base_btm   = {res.T_hs_base_bottom-273.15:8.2f} °C  "
              f"[base_plate disabled]")
    print(f"  T_base (fins)   = {res.T_base-273.15:8.2f} °C")
    print(f"  T_fin_avg       = {res.T_fin_avg-273.15:8.2f} °C")
    print(f"  T_tip           = {res.T_tip-273.15:8.2f} °C")
    print(f"  T_inf           = {res.T_inf-273.15:8.2f} °C")

    # ── heat transfer breakdown ───────────────────────────────────────────
    print("\n--- Heat transfer ---")
    Q_conv_safe = res.Q_conv if res.Q_conv > 0 else float("nan")
    print(f"  Q_total     = {res.Q_total:9.4f} W   (rad {res.rad_fraction*100:.1f} %)")
    print(f"  Q_conv      = {res.Q_conv:9.4f} W")
    print(f"  Q_conv_fin  = {res.Q_conv_fin:9.4f} W   "
          f"({res.Q_conv_fin/Q_conv_safe*100:.1f} % of Q_conv)")
    print(f"  Q_conv_base = {res.Q_conv_base:9.4f} W   "
          f"({res.Q_conv_base/Q_conv_safe*100:.1f} % of Q_conv)")
    print(f"  Q_rad       = {res.Q_rad:9.4f} W")
    print(f"  q_fin       = {m['q_fin']/1e3:9.4f} kW/m²  (per fin-face area)")
    print(f"  q_base      = {m['q_base']/1e3:9.4f} kW/m²  (per exposed base area)")
    print(f"  q_rad       = {m['q_rad']/1e3:9.4f} kW/m²  (Q_rad / A_t)")

    # ── HTC and performance metrics ───────────────────────────────────────
    print("\n--- Heat transfer coefficients & performance ---")
    print(f"  h_fin       = {res.h_fin:8.3f} W/m²K  ({corr_name})")
    if res.base_convection_enabled:
        print(f"  h_base      = {res.h_base:8.3f} W/m²K  (isolated plate, McAdams)")
    else:
        print(f"  h_base      = {res.h_base:8.3f} W/m²K  (disabled — using h_fin)")
    print(f"  h_eff       = {res.h_eff:8.3f} W/m²K  (area-weighted)")
    print(f"  h / mass    = {m['h_per_mass']:8.3f} W/m²K/kg  "
          f"(m_sink = {m['m_sink']*1e3:.2f} g)")
    print(f"  R_system    = {m['R_system']:8.5f} K/W  "
          f"[(T_junc − T_inf) / Q_total]")

    # ── fin & correlation diagnostics ─────────────────────────────────────
    print("\n--- Fin & correlation ---")
    print(f"  eta_fin     = {res.eta_fin:8.4f}")
    print(f"  eta_o       = {res.eta_o:8.4f}  (single-h form, reference only)")
    print(f"  Nu_S        = {res.Nu_S:8.3f}   {el_label(corr_name)} = {res.El_star:.3g}")
    print(f"  Nu_L        = {res.Nu_L:8.3f}   Ra_L = {res.Ra_L:.3g}")
    print(f"  S_opt       = {res.S_opt*1e3:8.3f} mm")
    print(f"  S / S_opt   = {res.S_over_Sopt:8.2f}")

    print(f"\n  iterations  = {res.iterations}  (converged: {res.converged})")
    _print_flags(res.flags)


def _solve_input_design(inputs, fluid_props):
    """Solve the design that geometry.yaml and operating.yaml describe."""
    g, op = inputs.geometry, inputs.operating
    return solve_point(
        L  = g["footprint"]["L"]["value"],
        W  = g["footprint"]["W"]["value"],
        b  = g["design_variables"]["b"]["value"],
        t  = g["design_variables"]["t"]["value"],
        S  = g["design_variables"]["S"]["value"],
        q_flux = op["heat_flux"]["value"],
        T_inf  = op["ambient"]["T_inf"]["value"],
        T_surr = op["ambient"]["T_surr"]["value"],
        p      = op["ambient"]["pressure"]["value"],
        material=inputs.material, fluid_props=fluid_props,
        run_config=inputs.run_config,
        thermal_stack=inputs.thermal_stack,
    )


def _apply_cli_overrides(inputs, args):
    """Replace settings of run_config.yaml by the switches on the command line. The file
    itself does not change; the settings used are saved in the run folder."""
    rc = inputs.run_config
    if args.mode is not None:
        rc["mode"] = args.mode
    if args.radiation is not None:
        rc["radiation"]["enabled"] = (args.radiation == "on")
    if args.reflections is not None:
        rc["radiation"]["reflections"] = (args.reflections == "on")
    if args.base_convection is not None:
        rc["base_convection"]["enabled"] = (args.base_convection == "on")
    if args.sparrow_gregg is not None:
        rc["properties"]["reference_T"] = ("sparrow_gregg" if args.sparrow_gregg == "on"
                                            else "film")
    if args.correlation is not None:
        rc["correlation"] = args.correlation


def _folder(name: str) -> Path:
    """Default folder: the one in the current folder, or else the one beside this file."""
    here = Path(name)
    return here if here.is_dir() or not (HERE / name).is_dir() else HERE / name


def main():
    # On Windows, output that goes to a file or to another program is not UTF-8 by
    # default, and the first arrow or superscript would stop the run.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    ap = argparse.ArgumentParser(description=(
        "Heat-sink solver. Reads the input files, calculates, and writes the results to a "
        "new folder. The other switches replace a setting of run_config.yaml for this run."
    ))
    ap.add_argument("--input", default=_folder("input"),
                    help="input folder (default: ./input, or else the one beside run.py)")
    ap.add_argument("--output", default=_folder("output"),
                    help="output folder (default: ./output, or else the one beside run.py)")
    ap.add_argument("--mode",
                    choices=["single_point", "sweep", "optimize", "sensitivity"],
                    help="replaces mode")
    ap.add_argument("--radiation", choices=["on", "off"],
                    help="replaces radiation.enabled")
    ap.add_argument("--reflections", choices=["on", "off"],
                    help="replaces radiation.reflections")
    ap.add_argument("--base-convection", choices=["on", "off"], dest="base_convection",
                    help="replaces base_convection.enabled")
    ap.add_argument("--sparrow-gregg", choices=["on", "off"], dest="sparrow_gregg",
                    help="replaces properties.reference_T (on: sparrow_gregg, off: film)")
    ap.add_argument("--correlation",
                    choices=["kim_2003", "bar_cohen_isothermal", "elenbaas",
                             "bar_cohen_isoflux"],
                    help="replaces correlation")
    args = ap.parse_args()

    try:                                   # all mistakes at once, before a folder is made
        inputs = load_inputs(args.input)
        _apply_cli_overrides(inputs, args)
        inputs.check_mode()
    except InputError as exc:
        n = len(exc.problems)
        print(f"The input files need {'a correction' if n == 1 else f'{n} corrections'}:", file=sys.stderr)
        for problem in exc.problems:
            print(textwrap.fill(problem, 90, initial_indent="  - ", subsequent_indent="    "), file=sys.stderr)
        return 2
    for note in inputs.notes:
        print(textwrap.fill("Note: " + note, 90))
    mode = inputs.run_config["mode"]

    try:
        run_folder = create_run_folder(args.output, inputs)
    except OSError as exc:
        print(f"The output folder {Path(args.output).resolve()} cannot be used: {exc.strerror}.", file=sys.stderr)
        return 2
    fluid_props = FluidProps(inputs.fluid)

    # the designs for the drawing: the one in the input files, then the best one
    base = _solve_input_design(inputs, fluid_props)
    designs = [("Design in the input files", asdict(base))]

    if mode == "single_point":
        res = base
        dump_results(res, run_folder)
        _print_single_point(res, inputs.run_config["correlation"], fluid_props.fluid_name,
                            inputs.material)
        _print_remarks(inputs, asdict(res))
        print(f"\nOutputs written to: {run_folder}")
        plot_single_point(asdict(res), run_folder / "plots", material=inputs.material)
        write_report(run_folder, "single_point", asdict(res))

    elif mode == "sweep":
        records = run_sweep(inputs=inputs, fluid_props=fluid_props)
        # results.csv: one line per design, each flag in a column flag_*
        for r in records:
            for fk, fv in (r.get("flags") or {}).items():
                r[f"flag_{fk}"] = fv
        keys = sorted({k for r in records for k in r
                       if not isinstance(r[k], (dict, list))})
        with open(run_folder / "results.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in records:
                w.writerow({k: plain(r.get(k, "")) for k in keys})
        dump_results({"input_design": designs[0][1], "sweep": records}, run_folder)
        plot_sweep(records, run_folder / "plots", material=inputs.material)
        write_report(run_folder, "sweep", {"sweep": records})
        designs.append(("Coolest design of the sweep", coolest(records)))
        _print_remarks(inputs, designs[1][1])
        print(f"\nSweep complete: {len(records)} cases. Output: {run_folder}")

    elif mode == "sensitivity":
        out = run_sensitivity(inputs=inputs, fluid_props=fluid_props)
        rows = out["rows"]
        if rows:
            with open(run_folder / "sensitivity.csv", "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(plain(rows))                    # no value: an empty cell
        dump_results(out, run_folder)
        plot_sensitivity(out, run_folder / "plots")
        write_report(run_folder, "sensitivity", out)
        print("\n========== SENSITIVITY ANALYSIS ==========")
        print(f"  perturbation = +/- {out['perturbation_pct']:.0f} %")
        print(f"  variables    = {out['variables']}")
        print(f"  baseline T_junction = {out['baseline']['outputs']['T_junction']-273.15:.2f} C")
        print(f"  baseline T_base     = {out['baseline']['outputs']['T_base']-273.15:.2f} C")
        print(f"\n  Top sensitivities on T_junction (|S_log| descending):")
        Tj_rows = [r for r in rows if r["response"] == "T_junction"]
        Tj_rows.sort(key=lambda r: abs(r["S_log"]), reverse=True)
        for r in Tj_rows:
            arrow = "+" if r["S_log"] >= 0 else "-"
            print(f"    {r['variable']:>8}   S_log = {arrow}{abs(r['S_log']):.3f}    "
                  f"(dT_junction = {change_for_plus(r, out):+.2f} K  for "
                  f"+{out['perturbation_pct']:.0f}% in {r['variable']})"
                  + (f"  fins: {r['N_minus']} to {r['N_plus']}" if r["N_minus"] != r["N_plus"] else ""))
        idle = without_effect(out["variables"], inputs.run_config["radiation"]["enabled"])
        if idle:
            print(f"\n  Without effect, because radiation is off: {', '.join(idle)}")
        _print_remarks(inputs, out["baseline"]["full_result"])
        print(f"\nOutputs written to: {run_folder}")

    elif mode == "optimize":
        out = run_optimize(inputs=inputs, fluid_props=fluid_props)
        dump_results({"input_design": designs[0][1], **out}, run_folder)
        plot_optimize(out, run_folder / "plots", material=inputs.material)
        write_report(run_folder, "optimize", out)
        designs.append(("Coolest possible design, above the limit" if verdict(out) else
                        "Optimised design", out["best_result"]))
        print("\n========== OPTIMISATION RESULT ==========")
        if verdict(out):
            print(textwrap.fill(verdict(out), 90) + "\n")
        print(f"  scipy: {out['scipy_message']}   evals={out['n_evaluations']}")
        x = out["x_best"]
        br = out["best_result"]
        print(f"  S* = {x['S']*1000:.3f} mm   t* = {x['t']*1000:.3f} mm   "
              f"b* = {x['b']*1000:.3f} mm   (N = {br['N']})")
        print(f"  T_junction* = {br['T_junction']-273.15:.2f} C  (primary objective)")
        print(f"  T_base*     = {br['T_base']-273.15:.2f} C")
        print(f"  h_fin = {br['h_fin']:.2f}  h_base = {br['h_base']:.2f} W/m^2/K   "
              f"eta_fin = {br['eta_fin']:.3f}")
        _print_flags(br["flags"])
        _print_remarks(inputs, br)
        print(f"\nOutputs written to: {run_folder}")

    print(f"Drawing and temperature map: {write_drawing(run_folder, designs, inputs).name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
