"""Gas properties at a temperature and a pressure (theory guide, Section 4).

The gas file lists k, mu, rho and cp against temperature at its reference pressure p_ref.
Each row gives nu = mu / rho, alpha = k / (rho cp) and Pr = nu / alpha. Between the rows, k,
nu, alpha and Pr are interpolated linearly. Other pressures are reached by ideal-gas
scaling:

    nu, alpha            ~ 1/p
    k, Pr, beta = 1/T    do not depend on p

Between 250 and 450 K and 0.1 and 20 bar, the ideal-gas law is at most 2.6 % off (argon,
250 K, 20 bar). Up to 10 bar, the pressure changes k and mu by about 1-2 %. Both are less than
the uncertainty of the correlations.

Source of the scaling: Bird, Stewart & Lightfoot, Transport Phenomena, Chapters 1.4-1.5.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class FluidState:
    k:     float    # W/m/K
    nu:    float    # m^2/s
    alpha: float    # m^2/s
    beta:  float    # 1/K
    Pr:    float    # -


class FluidProps:
    """Table of one gas; at(T, p) returns its properties."""

    def __init__(self, fluid_dict: dict):
        tbl  = fluid_dict["table"]
        name = str(fluid_dict.get("fluid", "unknown"))
        missing = [c for c in ("T", "k", "mu", "rho", "cp") if c not in tbl]
        if missing:
            raise KeyError(f"Gas table '{name}' is missing {missing}. "
                           "It must hold T, k, mu, rho and cp.")
        self.fluid_name = name
        self.p_ref = float(fluid_dict["reference_pressure_Pa"])
        self.T_pts, k, mu, rho, cp = (np.asarray(tbl[c], dtype=float)
                                      for c in ("T", "k", "mu", "rho", "cp"))
        if any(len(c) != len(self.T_pts) or (c <= 0).any() for c in (k, mu, rho, cp)) \
                or (np.diff(self.T_pts) <= 0).any():
            raise ValueError(f"Gas table '{name}': columns must be positive, "
                             "equal in length and in order of rising T.")
        nu, alpha = mu / rho, k / (rho * cp)
        self.T_min, self.T_max = float(self.T_pts.min()), float(self.T_pts.max())

        # one matrix (n_T, 4) and its slopes, so that a lookup is one step
        self._stack  = np.column_stack([k, nu, alpha, nu / alpha])
        self._slopes = np.diff(self._stack, axis=0) / np.diff(self.T_pts)[:, None]
        self._n_seg  = len(self.T_pts) - 1

    def at(self, T: float, p: float, T_beta: float | None = None) -> FluidState:
        """Properties at T [K] and p [Pa].

        Outside the table, the value at its end is used. beta = 1/T, or 1/T_beta if T_beta
        is given (the Sparrow-Gregg rule takes beta at T_inf).
        """
        T_clamped = min(max(T, self.T_min), self.T_max)
        idx = int(np.searchsorted(self.T_pts, T_clamped, side="right") - 1)
        if   idx < 0:               idx = 0
        elif idx >= self._n_seg:    idx = self._n_seg - 1

        k, nu, alpha, Pr = self._stack[idx] + self._slopes[idx] * (T_clamped - self.T_pts[idx])
        p_ratio = p / self.p_ref
        return FluidState(k=k, nu=nu / p_ratio, alpha=alpha / p_ratio,
                          beta=1.0 / (T_clamped if T_beta is None else T_beta), Pr=Pr)

    def in_T_range(self, T: float) -> bool:
        return self.T_min <= T <= self.T_max

    @staticmethod
    def in_p_range(p: float) -> bool:
        """0.1 to 20 bar, the range of the ideal-gas scaling."""
        return 1.0e4 <= p <= 2.0e6
