"""Mode sensitivity: each input raised and lowered by perturbation_pct, one at a time
(theory guide, Section 8.2).

For an input X, an output Y and the relative change delta:

    dY/dX = (Y(X + delta X) - Y(X - delta X)) / (2 delta X)
    S_log = (dY / Y) / (dX / X)

S_log is the change of Y in per cent when X rises by 1 %. _RESPONSES lists the outputs.

S, t and W change the number of fins as well, and that by whole numbers. Their effect then
depends on delta: with a small delta no fin may be lost or gained, with a larger one the
result jumps. N_plus and N_minus hold the number of fins on both sides.
"""
from __future__ import annotations

from dataclasses import asdict

from .iterate import solve_point
from .properties import FluidProps


_RESPONSES = ("T_junction", "T_base", "h_fin", "h_base", "eta_fin",
              "Q_conv", "Q_rad", "Q_total")


def without_effect(variables: list[str], radiation_on: bool) -> list[str]:
    """The varied inputs that only the radiation uses, if it is off."""
    return [] if radiation_on else [v for v in variables if v in ("epsilon", "T_surr")]


def _baseline_inputs(inputs):
    """Values of the design in the input files."""
    g  = inputs.geometry
    op = inputs.operating
    return {
        "L":      g["footprint"]["L"]["value"],
        "W":      g["footprint"]["W"]["value"],
        "b":      g["design_variables"]["b"]["value"],
        "t":      g["design_variables"]["t"]["value"],
        "S":      g["design_variables"]["S"]["value"],
        "q_flux": op["heat_flux"]["value"],
        "T_inf":  op["ambient"]["T_inf"]["value"],
        "T_surr": op["ambient"]["T_surr"]["value"],
        "p":      op["ambient"]["pressure"]["value"],
        "epsilon": float(inputs.material["epsilon"]),
    }


def run_sensitivity(*, inputs, fluid_props: FluidProps) -> dict:
    """Returns the baseline and one row for every pair of input and output."""
    sens_cfg  = inputs.run_config["sensitivity"]
    delta     = float(sens_cfg["perturbation_pct"]) / 100.0
    variables = list(sens_cfg["variables"])

    def solve(values: dict) -> dict:
        design = {k: v for k, v in values.items() if k != "epsilon"}
        return asdict(solve_point(
            **design, material={**inputs.material, "epsilon": values["epsilon"]},
            fluid_props=fluid_props, run_config=inputs.run_config,
            thermal_stack=inputs.thermal_stack))

    baseline  = _baseline_inputs(inputs)
    base_dict = solve(baseline)
    base_vals = {y: base_dict[y] for y in _RESPONSES}

    rows = []
    for var in variables:
        X0 = baseline[var]
        X_plus, X_minus, step = X0 * (1.0 + delta), X0 * (1.0 - delta), 2.0 * delta
        if var == "epsilon" and X_plus > 1.0:          # no surface radiates more than a black one
            X_plus, step = 1.0, (1.0 - X_minus) / X0
        d_plus, d_minus = solve({**baseline, var: X_plus}), solve({**baseline, var: X_minus})

        for y in _RESPONSES:
            Y0    = base_vals[y]
            Yp    = d_plus[y]
            Ym    = d_minus[y]
            dY_dX = (Yp - Ym) / (step * X0)
            if Y0 != 0:
                S_log = (Yp - Ym) / (step * Y0)
            else:
                S_log = float("nan")
            rows.append({
                "variable":  var,
                "response":  y,
                "X0":        X0,
                "Y0":        Y0,
                "Y_plus":    Yp,
                "Y_minus":   Ym,
                "dY_dX":     dY_dX,
                "S_log":     S_log,
                "N_minus":   d_minus["N"],
                "N_plus":    d_plus["N"],
            })

    return {
        "perturbation_pct": delta * 100.0,
        "variables":        variables,
        "responses":        list(_RESPONSES),
        "baseline":         {"inputs": baseline, "outputs": base_vals,
                             "full_result": base_dict},
        "rows":             rows,
    }
