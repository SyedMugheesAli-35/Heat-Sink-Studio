"""Nusselt numbers of vertical channels and of the bare base (theory guide, Sections 3.3
to 3.6).

    key in run_config.yaml   source                              boundary condition
    kim_2003                 Kim, Kim & Do (2013)                isothermal (default)
    bar_cohen_isothermal     Bar-Cohen, Iyengar & Kraus (2003)   isothermal
    elenbaas                 Elenbaas (1942)                     isothermal
    bar_cohen_isoflux        Bar-Cohen & Rohsenow (1984)         isoflux

The isothermal correlations use the Elenbaas number, with dT = T_base - T_inf:

    El = g beta dT Pr S^4 / (L nu^2)

The gas is driven by the mean temperature of the fins, not by the temperature at their
foot. All three are therefore evaluated at

    El_eff = eta_fin El

with eta_fin from the previous pass of the loop in iterate.py. Bar-Cohen et al. do this
in their paper; Elenbaas and Kim et al. do not. At eta_fin = 1 the published formulas
are recovered. The validity checks use El, not El_eff.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .properties import FluidState

G_EARTH = 9.80665   # m/s²

# ---------------------------------------------------------------------------
# Return type
# ---------------------------------------------------------------------------

@dataclass
class ChannelResult:
    El_star:     float   # El, or El* for the isoflux correlation
    El_eff:      float   # value used in the Nu formula: eta_fin El, or El* for isoflux
    Nu_S:        float   # Nusselt number of the channel, h S / k_f
    h:           float   # W/m²·K


def _elenbaas_numbers(fluid: FluidState, dT: float, S: float, L: float,
                      eta_fin: float) -> tuple[float, float]:
    """El and El_eff = eta_fin El of the isothermal correlations."""
    if dT <= 0:
        raise ValueError(f"dT must be > 0; got {dT:.4g} K.")
    if not (0.0 < eta_fin <= 1.0):
        raise ValueError(f"eta_fin must be in (0, 1]; got {eta_fin:.4g}.")
    El = (G_EARTH * fluid.beta * dT * fluid.Pr * S**4) / (L * fluid.nu**2)
    return El, eta_fin * El


# ---------------------------------------------------------------------------
# 1.  Bar-Cohen & Rohsenow (1984), isoflux
# ---------------------------------------------------------------------------

def channel_isoflux(fluid: FluidState, q_flux: float,
                    S: float, L: float) -> ChannelResult:
    """J. Heat Transfer 106, 116-123, Eq. 10:

        Ra* = g beta q'' S^4 / (nu alpha k_f),   El* = Ra* S / L
        Nu_S = [ 48/El* + 2.51/El*^(2/5) ]^(-1/2)

    q_flux is the heat flux q'' on the fin walls, not the footprint flux. Nu_S is based on
    the hottest point, the top of the channel, so T_base is a peak value in this mode.

    Validity: 1 <= El* <= 1e5, Pr about 0.7, b/S >= 5.
    """
    Ra_star = (G_EARTH * fluid.beta * q_flux * S**4) / (fluid.nu * fluid.alpha * fluid.k)
    El_star = Ra_star * (S / L)

    if El_star <= 0:
        raise ValueError(f"Non-positive El* = {El_star:g}; check inputs.")

    Nu_S = (48.0 / El_star + 2.51 / El_star**0.4) ** (-0.5)
    h    = Nu_S * fluid.k / S
    return ChannelResult(El_star=El_star, El_eff=El_star, Nu_S=Nu_S, h=h)


def S_opt_isoflux(fluid: FluidState, q_flux: float, L: float) -> float:
    """Best spacing, Eq. 14: S_opt = 2.12 [ L nu alpha k_f / (g beta q'') ]^(1/5).
    q'' is the heat flux on the fin walls."""
    return 2.12 * (L * fluid.nu * fluid.alpha * fluid.k
                   / (G_EARTH * fluid.beta * q_flux)) ** 0.2


# ---------------------------------------------------------------------------
# 2.  Bar-Cohen, Iyengar & Kraus (2003), isothermal
# ---------------------------------------------------------------------------

def channel_bar_cohen_isothermal(fluid: FluidState, dT: float,
                                 S: float, L: float,
                                 eta_fin: float = 1.0) -> ChannelResult:
    """J. Electron. Packag. 125, 208-216, Eq. 13:

        Nu_S = [ 576/El_eff^2 + 2.873/El_eff^(1/2) ]^(-1/2)

    Checks at eta_fin = 1: Nu_S = 1.253 at El = 50; Nu_S -> El/24 for small El and
    0.59 El^(1/4) for large El.
    """
    El, El_eff = _elenbaas_numbers(fluid, dT, S, L, eta_fin)
    Nu_S = (576.0 / El_eff**2 + 2.873 / El_eff**0.5) ** (-0.5)
    h    = Nu_S * fluid.k / S
    return ChannelResult(El_star=El, El_eff=El_eff, Nu_S=Nu_S, h=h)


def S_opt_bar_cohen_isothermal(fluid: FluidState, dT: float, L: float,
                               eta_fin: float = 1.0) -> float:
    """Best spacing, Eq. 17, at El_eff = 50:

        S_opt = 2.66 / eta_fin^(1/4) [ L nu^2 / (g beta dT Pr) ]^(1/4)
    """
    return 2.66 / eta_fin**0.25 * (L * fluid.nu**2
                                   / (G_EARTH * fluid.beta * dT * fluid.Pr)) ** 0.25


# ---------------------------------------------------------------------------
# 3.  Elenbaas (1942), isothermal
# ---------------------------------------------------------------------------

def channel_elenbaas(fluid: FluidState, dT: float,
                     S: float, L: float,
                     eta_fin: float = 1.0) -> ChannelResult:
    """Physica IX(1), 1-28, Eq. 39:

        Nu_S = (El_eff/24) [ 1 - exp(-35/El_eff) ]^(3/4)

    1/24 is the exact narrow-channel limit. 35 and 3/4 were fitted to measurements on
    square aluminium plates in air.

    Validity (from the paper): air, walls 10-330 °C above ambient, L = 1-50 cm, El from
    about 0.6 to 3e4.

    The paper takes the gas properties at the wall temperature, the solver at the
    reference temperature of Section 4.3. At dT = 50 K in air this raises h by 2 % at
    El = 5000, but by 21 % at El = 21.
    """
    El, El_eff = _elenbaas_numbers(fluid, dT, S, L, eta_fin)
    Nu_S = (El_eff / 24.0) * (1.0 - math.exp(-35.0 / El_eff)) ** 0.75
    h    = Nu_S * fluid.k / S
    return ChannelResult(El_star=El, El_eff=El_eff, Nu_S=Nu_S, h=h)


def S_opt_elenbaas(fluid: FluidState, dT: float, L: float,
                   eta_fin: float = 1.0) -> float:
    """Best spacing, Eq. 49, at El_eff = 46:

        S_opt = [ 46/eta_fin L nu^2 / (g beta dT Pr) ]^(1/4)

    The paper's correction for the thickness of the plates (Eqs. 52-53) is not applied.
    """
    return (46.0 / eta_fin * L * fluid.nu**2
            / (G_EARTH * fluid.beta * dT * fluid.Pr)) ** 0.25


# ---------------------------------------------------------------------------
# 4.  Kim, Kim & Do (2013), isothermal
# ---------------------------------------------------------------------------

def channel_kim(fluid: FluidState, dT: float,
                S: float, L: float,
                eta_fin: float = 1.0) -> ChannelResult:
    """Heat Mass Transfer 49, 413-425, Eqs. 23-26:

        Nu_lower  = 0.09112 El_eff^0.6822
        Nu_higher = 0.5170  El_eff^0.2813
        Nu_S      = [ Nu_lower^(-3.5) + Nu_higher^(-3.5) ]^(-1/3.5)

    The two power laws cross at El_eff = 75.8. The key kim_2003 names the wrong year; it
    stays, so that existing input files keep working.

    Validity (from the paper): 0.5 <= El <= 2e6.
    """
    El, El_eff = _elenbaas_numbers(fluid, dT, S, L, eta_fin)
    Nu_lower  = 0.09112 * El_eff ** 0.6822
    Nu_higher = 0.5170  * El_eff ** 0.2813
    Nu_S = (Nu_lower ** (-3.5) + Nu_higher ** (-3.5)) ** (-1.0 / 3.5)
    h    = Nu_S * fluid.k / S
    return ChannelResult(El_star=El, El_eff=El_eff, Nu_S=Nu_S, h=h)


def S_opt_kim(fluid: FluidState, dT: float, L: float,
              eta_fin: float = 1.0) -> float:
    """Best spacing, where the two power laws cross (El_eff = 75.8):

        S_opt = 2.952 / eta_fin^(1/4) L / Ra_L^(1/4),   Ra_L = g beta dT Pr L^3 / nu^2

    This is Eq. 31 of the paper, which prints the exponent of Ra_L without its minus
    sign. It lies within 12 % of the exact optimum (Fig. 12a of the paper).
    """
    Ra_L = (G_EARTH * fluid.beta * dT * fluid.Pr * L**3) / fluid.nu**2
    return 2.952 / eta_fin**0.25 * L / Ra_L**0.25


# ---------------------------------------------------------------------------
# Dispatchers, called by iterate.py
# ---------------------------------------------------------------------------

#: the correlations, and the range of El (isoflux: El*) in which each one holds
EL_RANGE = {
    "kim_2003":             (0.5, 2.0e6),
    "bar_cohen_isothermal": (0.1, 1.0e5),   # not from the paper; follows Elenbaas's measurements
    "elenbaas":             (0.6, 3.0e4),
    "bar_cohen_isoflux":    (1.0, 1.0e5),
}
VALID_CORRELATIONS = set(EL_RANGE)

#: used when run_config.yaml has no 'correlation' key
DEFAULT_CORRELATION = "kim_2003"


def channel_dispatch(correlation: str, fluid: FluidState,
                     q_flux: float, dT: float,
                     S: float, L: float,
                     eta_fin: float = 1.0) -> ChannelResult:
    """Nu_S and h of the channel with the chosen correlation.

    q_flux is the heat flux on the fin walls [W/m²]; only the isoflux correlation uses it.
    dT and eta_fin are used by the isothermal ones.
    """
    if correlation == "bar_cohen_isoflux":
        return channel_isoflux(fluid=fluid, q_flux=q_flux, S=S, L=L)
    elif correlation == "bar_cohen_isothermal":
        return channel_bar_cohen_isothermal(fluid=fluid, dT=dT, S=S, L=L,
                                            eta_fin=eta_fin)
    elif correlation == "elenbaas":
        return channel_elenbaas(fluid=fluid, dT=dT, S=S, L=L,
                                eta_fin=eta_fin)
    elif correlation == "kim_2003":
        return channel_kim(fluid=fluid, dT=dT, S=S, L=L,
                           eta_fin=eta_fin)
    else:
        raise ValueError(
            f"Unknown correlation '{correlation}'. "
            f"Valid choices: {sorted(VALID_CORRELATIONS)}"
        )


def S_opt_dispatch(correlation: str, fluid: FluidState,
                   q_flux: float, dT: float, L: float,
                   eta_fin: float = 1.0) -> float:
    """Best spacing [m] with the chosen correlation. Arguments as in channel_dispatch()."""
    if correlation == "bar_cohen_isoflux":
        return S_opt_isoflux(fluid=fluid, q_flux=q_flux, L=L)
    elif correlation == "bar_cohen_isothermal":
        return S_opt_bar_cohen_isothermal(fluid=fluid, dT=dT, L=L,
                                          eta_fin=eta_fin)
    elif correlation == "elenbaas":
        return S_opt_elenbaas(fluid=fluid, dT=dT, L=L,
                              eta_fin=eta_fin)
    elif correlation == "kim_2003":
        return S_opt_kim(fluid=fluid, dT=dT, L=L,
                         eta_fin=eta_fin)
    else:
        raise ValueError(f"Unknown correlation '{correlation}'.")


#: a surface with a lower emissivity counts as bare metal
BARE_BELOW = 0.3


def radiation_advice(correlation: str, enabled: bool, epsilon: float) -> str:
    """"on" or "off" if radiation.enabled should be changed, else "" (theory guide, Section 10.2.3).

    kim_2003 contains the radiation of the bare aluminium sinks that it was fitted to, so for bare
    metal radiation would count twice. An anodised or painted surface radiates far more than these
    constants hold. The other correlations describe convection only.
    """
    kim = correlation == "kim_2003"
    if enabled:
        return "off" if kim and epsilon < BARE_BELOW else ""
    return "on" if epsilon > 0 and not (kim and epsilon < BARE_BELOW) else ""


def remarks(correlation: str, radiation: dict, res: dict, epsilon: float) -> list[str]:
    """What the validity flags do not explain about a design (theory guide, Section 10.2.3).

    radiation: the block of that name in run_config.yaml; res: the PointResult as a dict;
    epsilon: emissivity of the fins.
    """
    out = []
    Q_in, El = res["q_flux"] * res["W"] * res["L"], res["El_star"]
    if not res["flags"]["converged"]:
        out.append(f"Do not use this result. The surroundings are so cold that radiation alone takes up "
                   f"{res['Q_rad']:.3g} W, more than the heat load of {Q_in:.3g} W. The heat sink would "
                   "be colder than the gas, which the solver does not cover." if res["Q_rad"] >= Q_in else
                   "Do not use this result. The calculation has not converged.")
    elif not res["flags"]["energy_balance_ok"]:
        out.append(f"The heat flows add up to {res['Q_total']:.4g} W, but the heat load is {Q_in:.4g} W. "
                   "Choose a smaller solver.tol_dT, such as 0.05 K.")
    advice = radiation_advice(correlation, radiation["enabled"], epsilon)
    if advice == "off":
        size = "7.5" if radiation["reflections"] else "3"
        out.append("kim_2003 already contains the radiation of the bare aluminium sinks that it was "
                   "fitted to. With radiation on, this part counts twice, and the temperature rise "
                   f"comes out too low, by {size} % on average for those sinks. For bare metal, "
                   "switch radiation off.")
    elif advice == "on" and correlation == "kim_2003":
        out.append(f"Radiation is off, but this surface has an emissivity of {epsilon:g}. kim_2003 "
                   "contains the radiation of bare metal only, so the temperature rise comes out too "
                   "high: by about 10 % at an emissivity of 0.3 and by about 26 % at 0.85. Switch "
                   "radiation on.")
    elif advice == "on":
        size = "" if correlation == "bar_cohen_isoflux" else \
               ", by about 11 % on average for bare aluminium sinks and by more for anodised ones"
        out.append(f"{correlation} describes convection only. With radiation off, the temperature "
                   f"rise comes out too high{size}. Switch radiation on.")
    elif correlation == "kim_2003" and radiation["enabled"]:
        out.append("kim_2003 already contains the radiation of bare aluminium, and this small part "
                   "counts twice here. The temperature rise comes out about 7 % too low. Leave "
                   f"radiation on all the same: a surface with an emissivity of {epsilon:g} radiates "
                   "much more than bare metal.")
    if correlation in ("bar_cohen_isothermal", "elenbaas") and El < 8.0:
        out.append(f"El is {El:.2g}. In channels this narrow, {correlation} predicts too high a "
                   "temperature. Use kim_2003.")
    return out


def validity_flags_dispatch(correlation: str,
                            El_star: float, b: float, S: float) -> dict:
    """Checks of El (isoflux: El*) and of b/S (theory guide, Sections 1.3 and 6.4)."""
    low, high = EL_RANGE[correlation]
    return {
        "El_star_in_range":           low <= El_star <= high,
        "deep_channel_b_over_S_ge_5": (b / S) >= 5.0,
    }


# ---------------------------------------------------------------------------
# Bare base: isolated vertical plate
# ---------------------------------------------------------------------------

def h_isolated_vertical_plate(fluid: FluidState, L: float, dT: float) -> dict:
    """Laminar natural convection on a vertical plate of height L, for the base between
    the fins (Bar-Cohen, Iyengar & Kraus 2003, Eq. 11; constant 0.59 after McAdams):

        Ra_L = g beta dT Pr L^3 / nu^2,   Nu_L = 0.59 Ra_L^(1/4),   h = Nu_L k_f / L

    Validity: 1e4 <= Ra_L <= 1e9, checked in iterate.py.
    """
    if L <= 0 or dT <= 0 or fluid.nu <= 0:
        return {"h_base": 0.0, "Nu_L": float("nan"), "Ra_L": float("nan")}

    Ra_L = (G_EARTH * fluid.beta * dT * fluid.Pr * L**3) / (fluid.nu**2)
    Nu_L = 0.59 * Ra_L**0.25
    h    = Nu_L * fluid.k / L
    return {"h_base": h, "Nu_L": Nu_L, "Ra_L": Ra_L}
