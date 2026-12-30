"""Number of fins, areas and fin efficiency (theory guide, Sections 2.2, 2.3 and 3.6).

One-dimensional fin equation with an insulated tip and one h over the whole fin. The
corrected height b_c = b + t/2 makes up for the heat that a real tip loses:

    A_c = L t,   P = 2 (L + t),   m = sqrt(h P / (k_s A_c))
    eta_fin         = tanh(m b_c) / (m b_c)
    T_fin_avg - T_inf = eta_fin (T_b - T_inf)
    T_tip - T_inf     = (T_b - T_inf) / cosh(m b_c)

The Biot number Bi_tip = h t / k_s must stay below 0.1. Above that, the temperature is
no longer even across the thickness of the fin.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class FinResult:
    m:        float    # 1/m
    eta_fin:  float
    T_tip:    float    # K
    T_fin_avg: float   # K
    Bi_tip:   float    # h t / k_s
    Bi_tip_ok: bool    # Bi_tip < 0.1


def fin_performance(h: float, k_s: float, L: float, b: float, t: float,
                    T_b: float, T_inf: float) -> FinResult:
    """Fin efficiency and fin temperatures at the coefficient h."""
    A_c = L * t
    P   = 2.0 * (L + t)
    m   = math.sqrt(h * P / (k_s * A_c))
    b_c = b + 0.5 * t

    mLc = m * b_c
    # guard against overflow at very long fins; tanh saturates anyway
    if mLc > 50.0:
        eta_fin = 1.0 / mLc
        T_tip   = T_inf
    else:
        eta_fin = math.tanh(mLc) / mLc
        T_tip   = T_inf + (T_b - T_inf) / math.cosh(mLc)

    T_fin_avg = T_inf + eta_fin * (T_b - T_inf)

    Bi_tip   = h * t / k_s
    Bi_ok    = Bi_tip < 0.1

    return FinResult(m=m, eta_fin=eta_fin,
                     T_tip=T_tip, T_fin_avg=T_fin_avg,
                     Bi_tip=Bi_tip, Bi_tip_ok=Bi_ok)


def array_geometry(W: float, L: float, b: float, t: float, S: float):
    """Whole fins that fit on W, and the areas:

        N              = floor((W + S) / (S + t))      N fins, N-1 channels
        A_f_per_fin    = 2 b_c L                       both sides, tip included
        A_base_exposed = (W - N t) L                   base not covered by fins
        A_t            = N A_f_per_fin + A_base_exposed

    A tolerance of 1e-9 is added before rounding down. Without it, floating-point error
    drops the last fin whenever the fins fill W exactly. These areas are for convection;
    radiation.py uses the real height b and counts the tips separately.
    """
    if S <= 0 or t <= 0 or W <= 0:
        raise ValueError("S, t, W must be positive.")
    N              = max(1, math.floor((W + S) / (S + t) + 1e-9))
    b_c            = b + 0.5 * t
    A_f_per_fin    = 2.0 * b_c * L
    A_base_exposed = max(0.0, (W - N * t)) * L
    A_t            = N * A_f_per_fin + A_base_exposed
    A_base_total   = W * L
    return {
        "N": N,
        "A_f_per_fin":      A_f_per_fin,
        "A_base_exposed":   A_base_exposed,
        "A_t":              A_t,
        "A_base_total":     A_base_total,
    }


def overall_surface_efficiency(eta_fin: float, N: int,
                               A_f_per_fin: float, A_t: float) -> float:
    """eta_o = 1 - (N A_f / A_t) (1 - eta_fin). For information only."""
    if A_t <= 0:
        return 0.0
    return 1.0 - (N * A_f_per_fin / A_t) * (1.0 - eta_fin)
