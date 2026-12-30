"""Mode optimize: the S, t and b with the lowest T_junction, found by differential
evolution (theory guide, Section 8.2).

The search runs over the ranges in geometry.yaml. A variable marked 'fixed: true' is held
at its 'value' and left out.

Constraints:
  - geometry.manufacturing_limits: t >= t_min, S >= S_min, b <= b_max, b/t <= AR_max
  - T_junction <= T_junction_max_K (run_config)
  - T_junction <= material.T_max if use_material_T_max
Constraint violations are added to the objective as large penalties. checks.py makes sure
beforehand that some design in the ranges meets the manufacturing limits. Whether one also stays
below the temperature limits, only the search can tell: if none does, "limits_met" is False and
the result is the coolest design that can be made.
"""
from __future__ import annotations

from dataclasses import asdict

from scipy.optimize import differential_evolution

from .iterate import solve_point
from .properties import FluidProps


def _split_variables(geometry: dict, variables) -> tuple[dict, dict]:
    """Return ({free variable: (lower, upper)}, {fixed variable: value})."""
    bounds, held = {}, {}
    for v in variables:
        d = geometry["design_variables"][v]
        if d.get("fixed", False):
            held[v] = float(d["value"])
        else:
            bounds[v] = tuple(d["range"])
    return bounds, held


def temperature_limit(run_config: dict, material: dict) -> float:
    """The highest T_junction that a design may have [K]."""
    limits = run_config["optimize"]["constraints"]
    T_max = float(material.get("T_max", 1e9)) if limits["use_material_T_max"] else 1e9
    return min(float(limits["T_junction_max_K"]), T_max)


def limits_met(out: dict) -> bool:
    """Does the best design keep to all limits? Results from before v16.11 have no answer of
    their own, but their history shows whether any design did."""
    return out["limits_met"] if "limits_met" in out else any(h["penalty"] == 0 for h in out["history"])


def verdict(out: dict) -> str:
    """One sentence if no design meets the limits, otherwise nothing."""
    if limits_met(out):
        return ""
    if not out["best_result"]["flags"]["converged"]:
        return "The solver found no result for any design inside your ranges and manufacturing limits."
    return (f"No design stays below the limit of {out['T_limit'] - 273.15:.1f} °C. The coolest one that "
            "your ranges and manufacturing limits allow reaches "
            f"{out['best_result']['T_junction'] - 273.15:.1f} °C at the junction.")


def run_optimize(*, inputs, fluid_props: FluidProps) -> dict:
    opt_cfg = inputs.run_config["optimize"]
    bounds, held = _split_variables(inputs.geometry, tuple(opt_cfg["variables"]))
    ml     = inputs.geometry["manufacturing_limits"]
    L      = inputs.geometry["footprint"]["L"]["value"]
    W      = inputs.geometry["footprint"]["W"]["value"]
    q_flux = inputs.operating["heat_flux"]["value"]
    T_inf  = inputs.operating["ambient"]["T_inf"]["value"]
    T_surr = inputs.operating["ambient"]["T_surr"]["value"]
    p_op   = inputs.operating["ambient"]["pressure"]["value"]

    T_junction_max = float(opt_cfg["constraints"]["T_junction_max_K"])
    use_mat_T      = bool(opt_cfg["constraints"]["use_material_T_max"])
    T_max_mat      = float(inputs.material.get("T_max", 1e9))

    history = []

    def design(x) -> dict:
        return {**held, **dict(zip(bounds, (float(v) for v in x)))}

    def penalty(params: dict, res) -> float:
        """0 for a design inside all limits."""
        S, t, b = params["S"], params["t"], params["b"]
        pen = 0.0
        if t < ml["t_min"]:        pen += (ml["t_min"] - t) * 1e6
        if S < ml["S_min"]:        pen += (ml["S_min"] - S) * 1e6
        if b > ml["b_max"]:        pen += (b - ml["b_max"]) * 1e6
        if (b / t) > ml["AR_max"]: pen += ((b / t) - ml["AR_max"]) * 1e3
        if not res.converged:
            pen += 1e4
        if res.T_junction > T_junction_max:
            pen += (res.T_junction - T_junction_max) * 1e3
        if use_mat_T and res.T_junction > T_max_mat:
            pen += (res.T_junction - T_max_mat) * 1e3
        return pen

    def solve(params: dict):
        return solve_point(
            L=L, W=W, **params,
            q_flux=q_flux, T_inf=T_inf, T_surr=T_surr, p=p_op,
            material=inputs.material, fluid_props=fluid_props,
            run_config=inputs.run_config,
            thermal_stack=inputs.thermal_stack,
        )

    def objective(x):
        params = design(x)
        res = solve(params)
        pen = penalty(params, res)

        history.append({
            "x": params,
            "T_junction": res.T_junction,
            "T_base":     res.T_base,
            "penalty":    pen,
            "converged":  res.converged,
        })
        return res.T_junction + pen

    de = differential_evolution(
        objective, bounds=list(bounds.values()),
        popsize=int(opt_cfg["population"]),
        maxiter=int(opt_cfg["max_generations"]),
        seed=int(opt_cfg["seed"]),
        polish=True, tol=1e-4, mutation=(0.5, 1.0), recombination=0.7,
        updating="deferred", workers=1, init="sobol",
    )

    params = design(de.x)
    best_res = solve(params)

    return {
        "scipy_message":  de.message,
        "success":        bool(de.success),
        "n_evaluations":  int(de.nfev),
        "limits_met":     bool(penalty(params, best_res) == 0.0),
        "T_limit":        temperature_limit(inputs.run_config, inputs.material),
        "x_best":         params,
        "best_result":    asdict(best_res),
        "history":        history,
    }
