"""Radiation of the heat sink to the surroundings (theory guide, Section 3.8).

All surfaces are grey and diffuse with one emissivity. The fins radiate at their mean
temperature, the base at T_base, and the surroundings are black at T_surr:

    Q_rad = sigma [ A_1 (T_fin_avg^4 - T_surr^4) + A_2 (T_base^4 - T_surr^4) ]
    A_1   = 2 (N - 1) X_s L b + 2 X_o L b + epsilon (N L t + 2 N t b)
            fin sides, outer faces, tips, ends
    A_2   = (N - 1) X_b L S + X_e A_edge + 2 epsilon (L + W) t_base
            channel floors, bare edges, rim of the base plate

X is the exchange factor of a surface with the surroundings: what it emits and what leaves
the sink in the end, directly or after reflections, divided by sigma T^4 and its area. Tips,
ends and rim see the surroundings only, so that X = epsilon.

    channel          X_s, X_b    zone method, _channel_exchange()
    edge             X_o, X_e    outer face and bare strip, _corner_exchange()

With reflections switched off, X = epsilon F, where F is the view factor to the surroundings
(1 for the outer faces and the bare edges).
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

SIGMA = 5.670374419e-8     # Stefan-Boltzmann constant, W/m^2/K^4

#: name of the model in run_config.yaml (radiation.model)
MODEL = "radiation"

#: the most zones over the fin height, and over half the fin length
MAX_ZONES = 20


# ────────────────────────────────────────────────────────────────────────────
# View factors
# ────────────────────────────────────────────────────────────────────────────

def _F_ss(L: float, b: float, S: float) -> float:
    """Fin side (L x b) to the facing fin side at the distance S: parallel rectangles.

    With m = L/S and n = b/S:

        F_s-s = 2/(pi m n) * { 1/2 ln[ (1+m^2)(1+n^2) / (1+m^2+n^2) ]
                               + m sqrt(1+n^2) atan( m / sqrt(1+n^2) )
                               + n sqrt(1+m^2) atan( n / sqrt(1+m^2) )
                               - m atan(m) - n atan(n) }

    Check: for L/S -> infinity, F_s-s -> sqrt(1 + (S/b)^2) - S/b.
    """
    m = L / S
    n = b / S
    m = min(m, 1e4)
    n = min(n, 1e4)

    log_arg = ((1.0 + m * m) * (1.0 + n * n)) / (1.0 + m * m + n * n)
    term_log = 0.5 * math.log(log_arg)

    sqrt_1_n2 = math.sqrt(1.0 + n * n)
    sqrt_1_m2 = math.sqrt(1.0 + m * m)
    term_m  = m * sqrt_1_n2 * math.atan(m / sqrt_1_n2)
    term_n  = n * sqrt_1_m2 * math.atan(n / sqrt_1_m2)
    term_m0 = m * math.atan(m)
    term_n0 = n * math.atan(n)

    return (2.0 / (math.pi * m * n)) * (term_log + term_m + term_n - term_m0 - term_n0)


def _F_bs(L: float, b: float, S: float) -> float:
    """Base strip (L x S) to one fin side (L x b): rectangles with the common edge L.

    With X = S/L, Y = b/L and r^2 = X^2 + Y^2:

        F_b-s = 1/(pi X) * { X atan(1/X) + Y atan(1/Y) - r atan(1/r)
                + 1/4 ln[ (1+X^2)(1+Y^2)/(1+r^2)
                          * (X^2(1+r^2) / ((1+X^2) r^2))^(X^2)
                          * (Y^2(1+r^2) / ((1+Y^2) r^2))^(Y^2) ] }

    Check: 0.2000 for a cube (L = b = S), 0.1493 for b = S = 1 m and L = 0.5 m.
    """
    X2 = (S / L) ** 2
    Y2 = (b / L) ** 2
    r2 = X2 + Y2
    X, Y, r = math.sqrt(X2), math.sqrt(Y2), math.sqrt(r2)

    log_term = (math.log((1.0 + X2) * (1.0 + Y2) / (1.0 + r2))
                + X2 * math.log(X2 * (1.0 + r2) / ((1.0 + X2) * r2))
                + Y2 * math.log(Y2 * (1.0 + r2) / ((1.0 + Y2) * r2)))
    return (X * math.atan(1.0 / X) + Y * math.atan(1.0 / Y)
            - r * math.atan(1.0 / r) + 0.25 * log_term) / (math.pi * X)


# ────────────────────────────────────────────────────────────────────────────
# Reflections: exchange factors with the surroundings
# ────────────────────────────────────────────────────────────────────────────

def _zone_areas(L: float, b: float, S: float, ny: int, nz: int):
    """Exchange areas A_i F_ij between the zones of a channel (Ehlert & Smith 1993).

    The fin sides have ny x nz equal zones over height and length, the base has nz. The
    exchange depends only on how many zones i and j are apart:

        P[|dy|, |dz|]   zone of a fin side to a zone of the facing side
        B[y, |dz|]      zone of the base to the fin zone at the height y
    """
    y = np.arange(ny + 1)[:, None] * (b / ny)             # distances between zone edges
    z = np.arange(nz + 1)[None, :] * (L / nz)

    def apart(g, axis):
        """Sum over the four pairs of zone edges along one direction."""
        g = np.concatenate([g.take([1], axis), g], axis)
        n = g.shape[axis]
        low, mid, high = (g.take(range(i, n - 2 + i), axis) for i in (0, 1, 2))
        return 2.0 * mid - low - high

    ry, rz = np.sqrt(y * y + S * S), np.sqrt(z * z + S * S)
    G = (z * ry * np.arctan(z / ry) + y * rz * np.arctan(y / rz)
         - 0.5 * S * S * np.log(y * y + z * z + S * S)) / (2.0 * math.pi)
    P = apart(apart(G, 0), 1)

    def corner(r2):
        """The same for two walls at right angles; r2 = x^2 + y^2 of the edges."""
        r, s2 = np.sqrt(r2), r2 + z * z
        one = np.where(s2 > 0.0, s2, 1.0)                 # x = y = z = 0 gives 0
        return (z * r * np.arctan2(z, r) - 0.25 * (r2 - z * z) * np.log(one)) / (2.0 * math.pi)

    B = apart(np.diff(corner(y * y + S * S) - corner(y * y), axis=0), 1)
    return P, B


def _zones(epsilon: float, L: float, b: float, S: float, ny: int, nz: int) -> np.ndarray:
    """X_s and X_b with ny zones over the height and 2 nz over the length.

    Every zone i has one radiosity J_i, relative to that of the surroundings:

        J_i = epsilon E_i + (1 - epsilon) sum_j F_ij J_j,   E = sigma (T^4 - T_surr^4)

    The two fin sides are alike, and so are the two halves of the length, so that only the
    zones of one side and one half are unknown.
    """
    P, B = _zone_areas(L, b, S, ny, 2 * nz)
    k = np.arange(nz)
    near, far = abs(k[:, None] - k), 2 * nz - 1 - k[:, None] - k      # a zone and its mirror image
    P, B = P[:, near] + P[:, far], B[:, near] + B[:, far]

    n = ny * nz
    i = np.arange(ny)
    A = np.full(n + nz, b / ny * (L / (2 * nz)))
    A[n:] = S * (L / (2 * nz))
    F = np.zeros((n + nz, n + nz))
    F[:n, :n] = P[abs(i[:, None] - i)].transpose(0, 2, 1, 3).reshape(n, n)
    F[:n, n:] = B.reshape(n, nz)
    F[n:, :n] = 2.0 * F[:n, n:].T                         # the base sees both fin sides
    F /= A[:, None]

    E = np.zeros((n + nz, 2))                             # fins hot, then base hot
    E[:n, 0] = E[n:, 1] = 1.0
    J = np.linalg.solve(np.eye(n + nz) - (1.0 - epsilon) * F, epsilon * E)

    leaves = A * (1.0 - F.sum(axis=1))                    # exchange area with the surroundings
    leaves[:n] *= 2.0
    return 2.0 * leaves @ J / (2.0 * L * b, L * S)


@lru_cache(maxsize=512)
def _channel_exchange(epsilon: float, L: float, b: float, S: float) -> tuple[float, float]:
    """X_s of the fin sides and X_b of the floor of one channel, reflections included.

    The radiosity falls towards the open sides of the channel. The walls are therefore
    divided into zones about as long as the gap S, and again into zones of twice that size;
    the error falls with the square of the zone size, so the two results are extrapolated.
    X does not depend on the temperatures: one solution serves the whole Picard loop.

    Checks: epsilon = 1 gives the view factors; ray tracing of whole sinks agrees within
    0.5 %, and within 1.4 % for a very narrow channel, b/S = 24 (theory guide, Section 10.1).
    """
    ny = min(MAX_ZONES // 2, max(1, math.ceil(b / (2.0 * S))))
    nz = min(MAX_ZONES // 2, max(1, math.ceil(L / (4.0 * S))))
    X_s, X_b = (4.0 * _zones(epsilon, L, b, S, 2 * ny, 2 * nz) - _zones(epsilon, L, b, S, ny, nz)) / 3.0
    return float(X_s), float(X_b)


def _corner_exchange(epsilon: float, L: float, b: float, w: float) -> tuple[float, float]:
    """X_o of the outer face of the array and X_e of the bare strip of the width w beside it.

    Two surfaces at right angles, with one radiosity each:

        X_o = epsilon [ 1 - F_oe + (1 - epsilon) F_oe (1 - F_eo) ] / [ 1 - (1 - epsilon)^2 F_oe F_eo ]

    X_e follows from this with o and e exchanged.
    """
    if w < 1e-9:
        return epsilon, epsilon
    F_eo = _F_bs(L, b, w)
    F_oe = w / b * F_eo
    r = 1.0 - epsilon
    D = 1.0 - r * r * F_oe * F_eo
    return (epsilon * (1.0 - F_oe + r * F_oe * (1.0 - F_eo)) / D,
            epsilon * (1.0 - F_eo + r * F_eo * (1.0 - F_oe)) / D)


# ────────────────────────────────────────────────────────────────────────────
# Heat flow
# ────────────────────────────────────────────────────────────────────────────

def Q_rad(epsilon: float, N: int, L: float, b: float, t: float, S: float, W: float,
          T_fin_avg: float, T_base: float, T_surr: float, t_base: float = 0.0,
          reflections: bool = True) -> dict:
    """Heat radiated by N fins and N-1 channels [W].

    Surfaces that see the surroundings, with their area and exchange factor:

        channel fin sides   2 (N-1) sides of L b      X_s         at T_fin_avg
        outer fin sides     2 sides of L b            X_o         at T_fin_avg
        fin tips            N tips of L t             epsilon     at T_fin_avg
        fin ends            2 N ends of t b           epsilon     at T_fin_avg
        channel floors      N-1 strips of L S         X_b         at T_base
        bare edges          (W - N t - (N-1) S) L     X_e         at T_base
        rim of the base     2 (L + W) t_base          epsilon     at T_base

    t_base is the thickness of the base plate; 0 leaves the rim out.
    Returns the total ("Q_rad_total"), the share of each surface, the exchange factors and the
    view factors of the channel.
    """
    F_ss    = _F_ss(L, b, S)
    F_bs    = _F_bs(L, b, S)
    F_sb    = S / b * F_bs
    F_b_sur = max(0.0, 1.0 - 2.0 * F_bs)
    F_s_sur = max(0.0, 1.0 - F_sb - F_ss)
    edge    = max(0.0, W - N * t - (N - 1) * S)           # both bare strips together

    if reflections:
        X_s, X_b = _channel_exchange(epsilon, L, b, S) if N > 1 else (0.0, 0.0)
        X_o, X_e = _corner_exchange(epsilon, L, b, edge / 2.0)
    else:
        X_s, X_b, X_o, X_e = epsilon * F_s_sur, epsilon * F_b_sur, epsilon, epsilon

    fins = SIGMA * (T_fin_avg**4 - T_surr**4)
    base = SIGMA * (T_base**4 - T_surr**4)
    parts = {
        "Q_fin_channel":  2 * (N - 1) * L * b * X_s * fins,
        "Q_fin_outer":    2.0 * L * b * X_o * fins,
        "Q_fin_tips":     N * L * t * epsilon * fins,
        "Q_fin_ends":     2.0 * N * t * b * epsilon * fins,
        "Q_base_strips":  (N - 1) * L * S * X_b * base,
        "Q_base_edges":   edge * L * X_e * base,
        "Q_base_rim":     2.0 * (L + W) * t_base * epsilon * base,
    }
    return {
        "Q_rad_total": sum(parts.values()), **parts,
        "X_s": X_s, "X_b": X_b, "X_o": X_o, "X_e": X_e,
        "F_ss": F_ss, "F_bs": F_bs, "F_sb": F_sb, "F_s_sur": F_s_sur, "F_b_sur": F_b_sur,
    }


def radiation_dispatch(model: str, **surfaces) -> dict:
    """Check the model name and calculate the radiation with Q_rad()."""
    if model != MODEL:
        raise ValueError(f"Unknown radiation model '{model}'. The only one is '{MODEL}'.")
    return Q_rad(**surfaces)
