"""Derived quantities, defined once for the screen, the plots, the drawing and the report.

  q_fin      W/m2      Q_conv_fin  / (N * A_f_per_fin)      fin surface heat flux
  q_base     W/m2      Q_conv_base / A_base_exposed          base surface heat flux
  q_rad      W/m2      Q_rad       / A_t                     radiation per unit A_t
  R_system   K/W       (T_junction - T_inf) / Q_total        overall resistance
  m_sink     kg        N * L * b * t * rho                   fin array mass
  h_per_mass W/m2K/kg  h_eff / m_sink

A metric that cannot be formed (no exposed base, density unknown) is NaN.
"""
from __future__ import annotations

import numpy as np

NAN = float("nan")


def _ratio(num: float, den: float) -> float:
    return num / den if den > 0 else NAN


def derived_metrics(res: dict, rho: float | None = None) -> dict:
    """Compute the metrics above from a PointResult dict.

    rho is the fin material density [kg/m3]; without it the two mass-based
    metrics are NaN.
    """
    m_sink = NAN if rho is None else res["N"] * res["L"] * res["b"] * res["t"] * rho
    return {
        "q_fin":      _ratio(res["Q_conv_fin"], res["N"] * res["A_f_per_fin"]),
        "q_base":     _ratio(res["Q_conv_base"], res["A_base_exposed"]),
        "q_rad":      _ratio(res["Q_rad"], res["A_t"]),
        "R_system":   _ratio(res["T_junction"] - res["T_inf"], res["Q_total"]),
        "m_sink":     m_sink,
        "h_per_mass": _ratio(res["h_eff"], m_sink),
    }


def fin_temperature(res: dict, y):
    """Fin temperature [K] at the height y [m] above the base plate.

    Solution of the 1-D fin equation with the insulated tip at b_c = b + t/2 and
    the fin parameter m that the solver used:

        T(y) = T_inf + (T_base - T_inf) * cosh(m (b_c - y)) / cosh(m b_c)

    The ratio is written with decaying exponentials, so that long fins do not
    overflow. y may be a number or an array.
    """
    m, b_c = res["m_fin"], res["b"] + 0.5 * res["t"]
    ratio = (np.exp(-m * y) * (1.0 + np.exp(-2.0 * m * (b_c - y)))
             / (1.0 + np.exp(-2.0 * m * b_c)))
    return res["T_inf"] + (res["T_base"] - res["T_inf"]) * ratio


def el_label(correlation: str) -> str:
    """Name of the channel parameter: El* (flux-based) for the isoflux
    correlation, El for the isothermal ones."""
    return "El*" if correlation == "bar_cohen_isoflux" else "El"
