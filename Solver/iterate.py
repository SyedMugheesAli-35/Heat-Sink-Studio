"""Calculation of one design: solve_point() (theory guide, Sections 3.7, 3.9 and 6.3).

The unknown is dT = T_base - T_inf. In the steady state the heat input leaves again by
convection and radiation:

    q_flux W L = Q_conv + Q_rad
    Q_conv     = (h_fin eta_fin N A_f + h_base A_base_exposed) dT

h_fin, h_base, eta_fin and Q_rad depend on dT themselves, so the balance is solved by
Picard iteration with under-relaxation. The loop has converged when N_SETTLED steps in a
row are smaller than tol_dT. One small step is not enough: h_fin, eta_fin and Q_rad lag
dT by one pass, so the first pass can land on the initial guess by chance.

Where radiation carries most of the heat, the loop can swing around the solution without
end, because Q_rad lags by one pass. Then a root search takes over: the heat given off rises
steadily with dT, so there is one dT at which it equals the heat input. There is none above
zero if the surroundings are so cold that radiation alone takes up more than the heat input.
The heat sink would be colder than the gas, which the correlations do not cover.

After the loop follow the best spacing, the validity flags and the temperatures of the
layers below the fins, which do not change dT.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from scipy.optimize import brentq

from .correlations import (DEFAULT_CORRELATION, channel_dispatch, S_opt_dispatch,
                           validity_flags_dispatch,
                           h_isolated_vertical_plate)
from .fin import fin_performance, array_geometry, overall_surface_efficiency
from .properties import FluidProps
from .radiation import radiation_dispatch

#: consecutive steps below tol_dT needed before the loop counts as converged
N_SETTLED = 3

#: |Q_total - Q_in| / Q_in that the flag energy_balance_ok accepts
BALANCE_TOL = 0.01

#: smallest and largest dT that the root search looks at [K]
DT_LEAST, DT_MOST = 1e-3, 1e5

NO_LAYERS = {"base_plate": {"enabled": False}, "tim": {"enabled": False}, "r_jc": {"enabled": False}}


@dataclass
class _Pass:
    """Everything that depends on dT, calculated in one pass."""
    ch: object              # ChannelResult: El, Nu_S
    fr: object              # FinResult: fin efficiency and fin temperatures
    h_fin: float
    h_base: float
    Nu_L: float
    Ra_L: float
    Q_rad: float
    UA: float


@dataclass
class PointResult:
    converged:        bool
    iterations:       int
    history_dT:       list

    # geometry
    L: float; W: float; b: float; t: float; S: float; N: int
    A_t: float; A_f_per_fin: float; A_base_exposed: float

    # operating
    q_flux:    float
    T_inf:     float
    T_surr:    float
    p:         float    # operating pressure [Pa]

    # convective coefficients
    h_fin:     float    # fins, from the channel correlation
    h_base:    float    # bare base: isolated vertical plate, or h_fin if disabled
    h_eff:     float    # mean over A_t, fin efficiency included
    base_convection_enabled: bool

    # principal outputs
    eta_fin:   float
    m_fin:     float    # fin parameter m = sqrt(h P / (k_s A_c)) [1/m]
    T_fin_avg: float

    # diagnostics
    T_base:      float
    T_tip:       float
    eta_o:       float
    Nu_S:        float
    Nu_L:        float
    El_star:     float   # El, or El* for the isoflux correlation
    El_eff:      float   # value used in the Nu formula
    Ra_L:        float
    S_opt:       float
    S_over_Sopt: float
    Q_conv:      float
    Q_conv_fin:  float
    Q_conv_base: float
    Q_rad:       float
    Q_total:     float
    rad_fraction: float
    T_film:      float

    # validity flags
    flags: dict = field(default_factory=dict)

    # layers below the fins, in series:
    # T_junction -> R_jc -> T_case -> R_tim -> T_hs_base_bottom -> R_base -> T_base
    R_base:            float = 0.0
    R_tim:             float = 0.0
    R_jc:              float = 0.0
    T_hs_base_bottom:  float = 0.0
    T_case:            float = 0.0
    T_junction:        float = 0.0
    thermal_stack_enabled: dict = field(default_factory=dict)


def solve_point(*, L: float, W: float, b: float, t: float, S: float,
                q_flux: float, T_inf: float, T_surr: float, p: float,
                material: dict, fluid_props: FluidProps, run_config: dict,
                thermal_stack: dict | None = None,
                ) -> PointResult:
    """Solve one design at one operating point. All inputs in SI units.

    q_flux is the heat input divided by the footprint W L. thermal_stack comes from
    io._parse_thermal_stack(); None switches the three layers off.
    """
    ts = thermal_stack or NO_LAYERS
    base_plate, tim, r_jc = ts["base_plate"], ts["tim"], ts["r_jc"]

    cfg      = run_config["solver"]
    rad_cfg  = run_config["radiation"]
    base_h_enabled = bool(run_config.get("base_convection", {}).get("enabled", True))
    corr_name = run_config.get("correlation", DEFAULT_CORRELATION)
    # Sparrow & Gregg pair their reference temperature with beta = 1/T_inf
    sparrow_gregg = run_config.get("properties", {}).get("reference_T") == "sparrow_gregg"
    ref_share, T_beta = (0.62, T_inf) if sparrow_gregg else (0.5, None)
    omega    = float(cfg["underrelax_omega"])
    tol_dT   = float(cfg["tol_dT"])
    max_iter = int(cfg["max_iter"])
    dT       = float(cfg["initial_dT_guess"])

    k_s       = float(material["k"])
    epsilon   = float(material["epsilon"])
    T_max_mat = float(material.get("T_max", 1e9))

    geo            = array_geometry(W=W, L=L, b=b, t=t, S=S)
    N              = geo["N"]
    A_t            = geo["A_t"]
    A_f            = geo["A_f_per_fin"]
    A_base_exposed = geo["A_base_exposed"]
    A_fin_total    = N * A_f
    A_footprint    = geo["A_base_total"]
    A_walls        = 2.0 * N * b * L
    Q_in           = q_flux * A_footprint

    def one_pass(dT: float, eta_fin: float, q_wall: float) -> _Pass:
        """Coefficients, fin and radiation at dT. eta_fin and q_wall come from the pass before."""
        fs = fluid_props.at(T_inf + ref_share * dT, p, T_beta=T_beta)
        ch = channel_dispatch(correlation=corr_name, fluid=fs,
                              q_flux=q_wall, dT=dT, S=S, L=L,
                              eta_fin=eta_fin)
        h_fin = ch.h

        bp   = h_isolated_vertical_plate(fluid=fs, L=L, dT=max(dT, 0.1))
        Ra_L = bp["Ra_L"]          # always checked against the laminar limit
        if base_h_enabled:
            h_base, Nu_L = bp["h_base"], bp["Nu_L"]
        else:
            h_base = h_fin
            Nu_L   = h_fin * L / fs.k

        T_b = T_inf + dT
        fr = fin_performance(h=h_fin, k_s=k_s, L=L, b=b, t=t,
                             T_b=T_b, T_inf=T_inf)

        if rad_cfg["enabled"]:
            rad = radiation_dispatch(
                rad_cfg["model"], epsilon=epsilon,
                N=N, L=L, b=b, t=t, S=S, W=W,
                T_fin_avg=fr.T_fin_avg, T_base=T_b, T_surr=T_surr,
                t_base=base_plate["t"] if base_plate["enabled"] else 0.0,
                reflections=rad_cfg.get("reflections", True),
            )
            Q_rad = float(rad["Q_rad_total"])
        else:
            Q_rad = 0.0

        UA = h_fin * fr.eta_fin * A_fin_total + h_base * A_base_exposed
        return _Pass(ch, fr, h_fin, h_base, Nu_L, Ra_L, Q_rad, UA)

    history = []
    converged = False
    n_small = 0
    # for the first pass; later the values of the pass before
    eta_fin = 1.0
    q_wall  = Q_in / A_walls

    for _ in range(max(1, max_iter)):
        now = one_pass(dT, eta_fin, q_wall)
        eta_fin = now.fr.eta_fin
        Q_conv_required = max(Q_in - now.Q_rad, 1e-9)
        dT_new = Q_conv_required / max(now.UA, 1e-12)

        dT_relaxed = omega * dT_new + (1.0 - omega) * dT
        history.append(dT_relaxed)
        q_wall = now.h_fin * eta_fin * A_fin_total * dT_relaxed / A_walls

        n_small = n_small + 1 if abs(dT_relaxed - dT) < tol_dT else 0
        dT = dT_relaxed
        if n_small >= N_SETTLED:
            converged = True
            break

    # ── the loop has not settled, or on a dT at which the heat flows do not add up ──
    if not converged or now.Q_rad >= Q_in:
        def settled(dT: float) -> _Pass:
            """The passes at one dT until fin efficiency and wall flux no longer change."""
            eta, q = eta_fin, q_wall
            for _ in range(60):
                state = one_pass(dT, eta, q)
                before = eta, q
                eta = state.fr.eta_fin
                q = state.h_fin * eta * A_fin_total * dT / A_walls
                if math.isclose(eta, before[0], rel_tol=1e-10) and math.isclose(q, before[1], rel_tol=1e-10):
                    break
            return state

        def surplus(dT: float) -> float:
            state = settled(dT)
            return state.UA * dT + state.Q_rad - Q_in

        low, high = DT_LEAST, 1.0
        converged = surplus(low) < 0.0
        if converged:
            while surplus(high) < 0.0 and high < DT_MOST:
                low, high = high, 4.0 * high
            dT = brentq(surplus, low, high, xtol=1e-6, rtol=1e-12)
            now = settled(dT)
            eta_fin = now.fr.eta_fin
            history.append(dT)

    ch, fr, h_fin, h_base = now.ch, now.fr, now.h_fin, now.h_base
    Nu_L, Ra_L, Q_rad, UA = now.Nu_L, now.Ra_L, now.Q_rad, now.UA
    Q_conv_fin  = h_fin  * eta_fin * A_fin_total * dT
    Q_conv_base = h_base * A_base_exposed       * dT
    Q_conv      = Q_conv_fin + Q_conv_base
    q_wall      = Q_conv_fin / A_walls

    # ── final values ────────────────────────────────────────────────────────
    T_b      = T_inf + dT
    T_film   = T_inf + ref_share * dT
    Q_total  = Q_conv + Q_rad
    rad_frac = Q_rad / Q_total if Q_total > 0 else 0.0
    S_opt_val = S_opt_dispatch(
        correlation=corr_name,
        fluid=fluid_props.at(T_film, p, T_beta=T_beta),
        q_flux=q_wall, dT=dT, L=L,
        eta_fin=eta_fin,
    )

    # ── energy balance check ─────────────────────────────────────────────────
    # Confirms that the heat flows add up to Q_in. It cannot detect a loop that stopped
    # too early, because Q_conv uses the same UA that gave dT.
    energy_balance_ok = abs(Q_total - Q_in) < BALANCE_TOL * Q_in

    # ── layers below the fins ────────────────────────────────────────────────
    R_base = base_plate["t"] / (base_plate["k"] * A_footprint) if base_plate["enabled"] else 0.0
    R_tim  = tim["t"] / (tim["k"] * A_footprint) if tim["enabled"] else 0.0
    R_jc   = r_jc["value"] if r_jc["enabled"] else 0.0

    T_hs_base_bottom = T_b + Q_total * R_base
    T_case           = T_hs_base_bottom + Q_total * R_tim
    T_junction       = T_case + Q_total * R_jc

    # every layer against the limit of its own material, at its hottest point
    hottest = [(T_b, T_max_mat)]
    hottest += [(T, layer.get("T_max", math.inf)) for T, layer in ((T_hs_base_bottom, base_plate), (T_case, tim))
                if layer["enabled"]]

    # ── validity flags ────────────────────────────────────────────────────────
    ch_flags = validity_flags_dispatch(
        correlation=corr_name, El_star=ch.El_star, b=b, S=S
    )
    flags = {
        **ch_flags,
        "fin_tip_Bi_ok":              fr.Bi_tip_ok,
        "fin_tip_Bi_value":           fr.Bi_tip,
        "El_star_value":              ch.El_star,
        "Ra_L_value":                 Ra_L,
        "dT_below_50K":               dT < 50.0,
        "T_film_in_table_range":      fluid_props.in_T_range(T_film),
        "p_in_ideal_gas_range":       fluid_props.in_p_range(p),
        "Ra_L_laminar":               1.0e4 <= Ra_L <= 1.0e9,
        "T_base_below_material_T_max": all(T <= T_max for T, T_max in hottest),
        "energy_balance_ok":          energy_balance_ok,
        "converged":                  converged,
    }
    # Comparisons on numpy floats return numpy.bool, which is not a Python bool.
    # Convert, so that all_ok sees every check and JSON stores true/false.
    flags = {k: float(v) if k.endswith("_value") else bool(v)
             for k, v in flags.items()}
    flags["all_ok"] = all(v for v in flags.values() if isinstance(v, bool))

    return PointResult(
        converged=bool(converged), iterations=len(history), history_dT=history,
        L=L, W=W, b=b, t=t, S=S, N=N,
        A_t=A_t, A_f_per_fin=A_f, A_base_exposed=A_base_exposed,
        q_flux=q_flux, T_inf=T_inf, T_surr=T_surr, p=p,
        h_fin=h_fin, h_base=h_base, h_eff=UA / A_t,
        base_convection_enabled=base_h_enabled,
        eta_fin=eta_fin, m_fin=fr.m, T_fin_avg=fr.T_fin_avg,
        T_base=T_b, T_tip=fr.T_tip,
        eta_o=overall_surface_efficiency(eta_fin, N, A_f, A_t),
        Nu_S=ch.Nu_S, Nu_L=Nu_L,
        El_star=ch.El_star, El_eff=ch.El_eff, Ra_L=Ra_L,
        S_opt=S_opt_val, S_over_Sopt=S / S_opt_val,
        Q_conv=Q_conv, Q_conv_fin=Q_conv_fin, Q_conv_base=Q_conv_base,
        Q_rad=Q_rad, Q_total=Q_total, rad_fraction=rad_frac,
        T_film=T_film,
        flags=flags,
        R_base=R_base, R_tim=R_tim, R_jc=R_jc,
        T_hs_base_bottom=T_hs_base_bottom, T_case=T_case, T_junction=T_junction,
        thermal_stack_enabled={layer: ts[layer]["enabled"] for layer in NO_LAYERS},
    )
