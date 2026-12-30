"""Mode sweep: one design for every whole number of fins, with the fins filling the base
exactly (theory guide, Section 2.3).

The spacing S follows from N, W and t:

    N * t  +  (N - 1) * S  =  W
    S = (W - N * t) / (N - 1)    for N >= 2
    S = W - t                     for N = 1

t and b are held at their 'value' unless listed in sweep.variables; listed ones
are varied over their 'range' in n_points steps, giving an (N x t x b) grid.
A design variable marked 'fixed: true' is always held at its 'value'.

The range of N follows from the S range and every t in the grid:
    N_max = floor((W + S_min) / (S_min + t_min))
    N_min = floor((W + S_max) / (S_max + t_max))
Any (N, t) pair whose exact S falls outside [S_min, S_max] is skipped.
"""
from __future__ import annotations

import math
from dataclasses import asdict

import numpy as np

from .iterate import solve_point
from .properties import FluidProps


def _design_var_value(geometry: dict, var: str) -> float:
    return float(geometry["design_variables"][var]["value"])


def _design_var_range(geometry: dict, var: str) -> tuple[float, float]:
    low, high = geometry["design_variables"][var]["range"]
    return float(low), float(high)


def coolest(records: list[dict]) -> dict:
    """The design with the lowest T_junction. A result that has not converged does not count,
    unless there is no other."""
    good = [r for r in records if r["flags"]["converged"]]
    return min(good or records, key=lambda r: r["T_junction"])


def run_sweep(*, inputs, fluid_props: FluidProps) -> list[dict]:
    """Solve all cases. Returns one result dict per case."""
    sweep_cfg     = inputs.run_config["sweep"]
    n_pts         = int(sweep_cfg.get("n_points", 2))          # needed only if t or b varies
    vars_to_sweep = list(sweep_cfg["variables"])

    q_flux = float(inputs.operating["heat_flux"]["value"])
    T_inf  = float(inputs.operating["ambient"]["T_inf"]["value"])
    T_surr = float(inputs.operating["ambient"]["T_surr"]["value"])
    p_op   = float(inputs.operating["ambient"]["pressure"]["value"])
    L      = float(inputs.geometry["footprint"]["L"]["value"])
    W      = float(inputs.geometry["footprint"]["W"]["value"])

    cases = _n_sweep_cases(
        geometry=inputs.geometry,
        vars_to_sweep=vars_to_sweep,
        n_pts=n_pts,
        W=W,
    )

    out = []
    for case in cases:
        res = solve_point(
            L=L, W=W,
            b=case["b"], t=case["t"], S=case["S"],
            q_flux=q_flux,
            T_inf=T_inf, T_surr=T_surr,
            p=p_op,
            material=inputs.material,
            fluid_props=fluid_props,
            run_config=inputs.run_config,
            thermal_stack=inputs.thermal_stack,
        )
        rec = asdict(res)
        rec["_t_sweep"] = case["_t_sweep"]
        rec["_b_sweep"] = case["_b_sweep"]
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# Case builder
# ---------------------------------------------------------------------------

def _n_sweep_cases(geometry: dict, vars_to_sweep: list[str],
                   n_pts: int, W: float) -> list[dict]:
    """All pairs (N, t, b) of the sweep, with the S that belongs to each."""
    def _is_swept(var: str) -> bool:
        return var in vars_to_sweep and \
            not geometry["design_variables"][var].get("fixed", False)

    t_nom = _design_var_value(geometry, "t")
    b_nom = _design_var_value(geometry, "b")

    S_lo, S_hi = _design_var_range(geometry, "S")

    sweep_t = _is_swept("t")
    if sweep_t:
        t_lo, t_hi = _design_var_range(geometry, "t")
        t_grid = np.linspace(t_lo, t_hi, n_pts)
    else:
        t_grid = np.array([t_nom])

    sweep_b = _is_swept("b")
    if sweep_b:
        b_lo, b_hi = _design_var_range(geometry, "b")
        b_grid = np.linspace(b_lo, b_hi, n_pts)
    else:
        b_grid = np.array([b_nom])

    # N bounds from the S range over the whole t grid (same floor as array_geometry)
    N_max = max(1, math.floor((W + S_lo) / (S_lo + t_grid.min()) + 1e-9))
    N_min = max(1, math.floor((W + S_hi) / (S_hi + t_grid.max()) + 1e-9))

    cases = []
    for N in range(N_max, N_min - 1, -1):
        for t in t_grid:
            if N >= 2:
                S_exact = (W - N * t) / (N - 1)
            else:
                S_exact = W - t

            if S_exact <= 0:
                continue

            # Skip cases whose S falls outside the declared range
            if not (S_lo * 0.9999 <= S_exact <= S_hi * 1.0001):
                continue

            for b in b_grid:
                cases.append({
                    "S":        float(S_exact),
                    "t":        float(t),
                    "b":        float(b),
                    "_t_sweep": sweep_t,
                    "_b_sweep": sweep_b,
                })

    if not cases:
        raise ValueError(
            f"is [{S_lo:g}, {S_hi:g}]. No whole number of fins fills the base of {W*1e3:g} mm with "
            f"a spacing between {S_lo*1e3:g} and {S_hi*1e3:g} mm. Widen the range."
        )

    return cases
