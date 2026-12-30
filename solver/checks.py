"""Checks the input files before anything is calculated.

check_files() looks at every value that the solver reads: is it there, does it have the right
type, is it possible? check_mode() looks at what the chosen mode needs on top of that. Both
collect everything that is wrong and raise one InputError, so that the user sees all of it at once.

The files take metres, kelvin and pascal. A value in millimetres, °C or bar gives a result that
looks like any other, so a wrong unit has to be caught here. The limits below are wide enough for
every real heat sink and too narrow for a length in millimetres or a temperature in °C.
"""
from __future__ import annotations

import copy
import difflib
import math

from .correlations import DEFAULT_CORRELATION, VALID_CORRELATIONS
from .radiation import MODEL as RADIATION_MODEL

MODES = ("single_point", "sweep", "optimize", "sensitivity")
#: inputs that the mode sensitivity can change
SENSITIVITY_INPUTS = ("b", "t", "S", "q_flux", "T_inf", "p", "epsilon", "L", "W", "T_surr")

METRES = "The files take metres: 30 mm is 0.030."
KELVIN = "The files take kelvin: 25 °C is 298.15."
PASCAL = "The files take pascal: 1 bar is 100000."
#: largest lengths [m]
MOST = {"L": 5.0, "W": 5.0, "b": 1.0, "t": 0.1, "S": 1.0, "base_plate": 0.5, "tim": 0.02}
T_LEAST, T_MOST = 100.0, 2000.0     # K
P_LEAST, P_MOST = 1.0e3, 5.0e6      # Pa
FLUX_MOST = 1.0e7                   # W/m^2
#: what the columns of a gas table can hold, in the units of the file
GAS = {"T": (1.0, 5000.0, "K"), "k": (1e-4, 10.0, "W/m/K"), "mu": (1e-7, 1e-2, "Pa s"),
       "rho": (1e-5, 1000.0, "kg/m^3"), "cp": (100.0, 1e5, "J/kg/K")}
#: more fins or more designs than this take too long to calculate, to draw and to store
MAX_FINS = 5000
MAX_DESIGNS = 100_000
MAX_POINTS = 200


class InputError(ValueError):
    """Something in the input files that the user can put right. problems: one text for each."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("\n".join(self.problems))


class _Problems(list):
    """Texts of what is wrong. damage: {name of the file: the texts about its form}, that is about
    settings that are missing or that are not of the kind that belongs there."""

    def __init__(self):
        super().__init__()
        self.damage: dict[str, list[str]] = {}

    def note(self, name: str, text: str, form: bool = False) -> None:
        text = f"{name}: {text}"
        if text not in self:
            self.append(text)
            if form:
                self.damage.setdefault(name, []).append(text)


_MUST = object()                    # there is no default


class _File:
    """Reads values out of one file and notes what is wrong with them."""

    def __init__(self, name: str, data: dict, problems: _Problems):
        self.name, self.data, self.problems = name, data, problems

    def say(self, path: str, text: str, form: bool = False) -> None:
        self.problems.note(self.name, f"{path.replace('/', '.')} {text}", form)

    def value(self, path: str, default=_MUST):
        """The value at this path. None if it is missing; that is a problem if it has no default."""
        data, keys = self.data, path.split("/")
        for i, key in enumerate(keys, 1):
            if not isinstance(data, dict) or key not in data:
                if default is _MUST:
                    self.say("/".join(keys[:i]), "is missing.", form=True)
                    return None
                return default
            data = data[key]
        if data is None:
            self.say(path, "has no value.", form=True)
        return data

    def number(self, path: str, *, above=None, least=None, most=None, unit: str = "",
               hint: str = "", whole: bool = False, default=_MUST):
        v = self.value(path, default)
        return self._number(path, v, above, least, most, unit, hint, whole)

    def _number(self, path, v, above=None, least=None, most=None, unit="", hint="", whole=False):
        """v if it is a number inside the limits, otherwise None."""
        if v is None:
            return None
        unit, hint = f" {unit}" if unit else "", f" {hint}" if hint else ""
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            self.say(path, f"is {v!r}, which is not a number. Write it with a point for decimals, "
                           "without quotes and without a separator for thousands.",
                     form=not isinstance(v, str))
        elif not math.isfinite(v):
            self.say(path, f"is {v}. It must be a number.")
        elif whole and v != int(v):
            self.say(path, f"is {v}. It must be a whole number.")
        elif above is not None and v <= above:
            self.say(path, f"is {v:g}{unit}. It must be more than {above:g}{unit}.")
        elif least is not None and v < least:
            self.say(path, f"is {v:g}{unit}. It must be at least {least:g}{unit}.{hint}")
        elif most is not None and v > most:
            self.say(path, f"is {v:g}{unit}. It must not be more than {most:g}{unit}.{hint}")
        else:
            return v
        return None

    def length(self, path: str, most: float):
        return self.number(path, above=0.0, most=most, unit="m", hint=METRES)

    def temperature(self, path: str, default=_MUST):
        return self.number(path, least=T_LEAST, most=T_MOST, unit="K", hint=KELVIN, default=default)

    def switch(self, path: str, default=_MUST):
        """true or false. A word such as `maybe` would count as true."""
        v = self.value(path, default)
        if v is None or isinstance(v, bool):
            return v
        self.say(path, f"is {v!r}. It must be true or false.", form=True)
        return None

    def choice(self, path: str, options, default=_MUST):
        v = self.value(path, default)
        if v is None or v in options:
            return v
        self.say(path, f"is {v!r}. Choose one of: {', '.join(options)}.", form=not isinstance(v, str))
        return None

    def names(self, path: str, options) -> list[str]:
        """A list of names, each of them known and none of them twice."""
        v = self.value(path)
        if v is None:
            return []
        if not isinstance(v, list):
            self.say(path, f"is {v!r}. It must be a list, such as [{options[0]}].", form=True)
            return []
        for name in v:
            if name not in options:
                self.say(path, f"holds {name!r}. Choose from: {', '.join(options)}.")
        for name in dict.fromkeys(n for n in v if v.count(n) > 1):
            self.say(path, f"holds {name!r} twice.")
        return v

    def range(self, path: str, most: float) -> tuple[float, float] | None:
        """[lowest, highest] of a design variable."""
        v = self.value(path)
        if v is None:
            return None
        if not isinstance(v, list) or len(v) != 2:
            self.say(path, f"is {v!r}. It must hold two numbers: [lowest, highest].", form=True)
            return None
        low, high = (self._number(path, x, above=0.0, most=most, unit="m", hint=METRES) for x in v)
        if low is None or high is None:
            return None
        if low >= high:
            self.say(path, f"is [{low:g}, {high:g}]. The second number must be larger than the first.")
            return None
        return float(low), float(high)


# ── every value of the files ──────────────────────────────────────────────────

def set_defaults(run_config) -> None:
    """Add the settings that older files do not have."""
    if isinstance(run_config, dict):
        run_config.setdefault("correlation", DEFAULT_CORRELATION)
        for block, key, value in (("radiation", "reflections", True), ("base_convection", "enabled", True),
                                  ("base_convection", "model", "isolated_plate"),
                                  ("properties", "reference_T", "film")):
            if block != "radiation":
                run_config.setdefault(block, {})
            if isinstance(run_config.get(block), dict):
                run_config[block].setdefault(key, value)


def _look_at(files: dict[str, dict]) -> _Problems:
    problems = _Problems()
    for name, data in files.items():
        if not isinstance(data, dict):
            problems.note(name, "the file is empty." if data is None else
                          "the file must consist of lines such as `name: value`.", form=True)
    look = {n: _File(n, d, problems) for n, d in files.items() if isinstance(d, dict)}
    materials = _check_solids(look["solid_materials.yaml"]) if "solid_materials.yaml" in look else {}
    if "geometry.yaml" in look:
        _check_geometry(look["geometry.yaml"], materials)
    if "operating.yaml" in look:
        _check_operating(look["operating.yaml"])
    if "run_config.yaml" in look:
        _check_run_config(look["run_config.yaml"])
    for name, f in look.items():
        if name not in ("solid_materials.yaml", "geometry.yaml", "operating.yaml", "run_config.yaml"):
            _check_table(f)
    return problems


def check_files(files: dict[str, dict]) -> None:
    """files: {name of the file: its content}, with the default settings. Raises InputError."""
    problems = _look_at(files)
    if problems:
        raise InputError(problems)


def damage(files: dict[str, dict]) -> dict[str, list[str]]:
    """{name of a file: what is wrong with its form}. The graphical interface can put a wrong
    number right, but it cannot show a file in which settings are missing."""
    files = copy.deepcopy(files)
    set_defaults(files.get("run_config.yaml"))
    return _look_at(files).damage


def _check_solids(f: _File) -> dict:
    db = f.value("materials")
    if not isinstance(db, dict) or not db:
        if db is not None:
            f.say("materials", "must hold at least one material.", form=True)
        return {}
    for name, m in db.items():
        at = f"materials/{name}"
        if not isinstance(m, dict):
            f.say(at, "has no values.", form=True)
            continue
        f.number(f"{at}/k", above=0.0, unit="W/m/K")
        f.number(f"{at}/rho", above=0.0, unit="kg/m^3")
        f.number(f"{at}/epsilon", least=0.0, most=1.0)
        f.temperature(f"{at}/T_max", default=T_MOST)
    return db


def _check_geometry(f: _File, materials: dict) -> None:
    def material(path):
        v = f.value(path)
        if v is not None and not isinstance(v, str):
            f.say(path, f"is {v!r}. It must be the name of a material.", form=True)
        elif v is not None and materials and v not in materials:
            f.say(path, f"is {v!r}, which solid_materials.yaml does not have. "
                        f"It has: {', '.join(map(str, materials))}.")

    if f.value("orientation/vertical") not in (True, None):
        f.say("orientation/vertical", "must be true: the correlations hold for vertical fins only.")
    material("material")
    f.length("footprint/L/value", MOST["L"])
    W = f.length("footprint/W/value", MOST["W"])
    size = {}
    for v in ("b", "t", "S"):
        size[v] = f.length(f"design_variables/{v}/value", MOST[v])
        f.switch(f"design_variables/{v}/fixed", default=False)
    if W and size["t"]:
        if size["t"] >= W:
            f.say("design_variables/t/value", f"is {size['t']:g} m. A fin must be thinner than the "
                                              f"base is wide ({W:g} m).")
        elif size["S"]:
            fins = math.floor((W + size["S"]) / (size["S"] + size["t"]) + 1e-9)
            if fins > MAX_FINS:
                f.say("design_variables/S/value", f"is {size['S']:g} m. With it, {fins:,} fins fit on the "
                                                  f"base. The solver takes up to {MAX_FINS:,}. {METRES}")

    stack = f.value("thermal_stack", default={})
    if not isinstance(stack, dict):
        f.say("thermal_stack", "must hold the blocks base_plate, tim and r_jc.", form=True)
        return
    for layer in ("base_plate", "tim", "r_jc"):
        if not isinstance(stack.get(layer, {}), dict):
            f.say(f"thermal_stack/{layer}", "must hold the settings of this layer.", form=True)
            return
    for layer in ("base_plate", "tim"):
        if f.switch(f"thermal_stack/{layer}/enabled", default=False):
            f.length(f"thermal_stack/{layer}/thickness/value", MOST[layer])
            material(f"thermal_stack/{layer}/material")
    if f.switch("thermal_stack/r_jc/enabled", default=False):
        f.number("thermal_stack/r_jc/value", least=0.0, unit="K/W")


def _check_operating(f: _File) -> None:
    if not isinstance(f.value("fluid", default="air"), str):
        f.say("fluid", "must be the name of a gas.", form=True)
    f.number("heat_flux/value", above=0.0, most=FLUX_MOST, unit="W/m^2")
    f.temperature("ambient/T_inf/value")
    f.temperature("ambient/T_surr/value")
    f.number("ambient/pressure/value", least=P_LEAST, most=P_MOST, unit="Pa", hint=PASCAL)


def _check_run_config(f: _File) -> None:
    f.choice("mode", MODES)
    f.choice("correlation", sorted(VALID_CORRELATIONS))
    f.switch("radiation/enabled")
    f.switch("radiation/reflections")
    f.choice("radiation/model", [RADIATION_MODEL])
    f.switch("base_convection/enabled")
    f.choice("base_convection/model", ["isolated_plate"], default="isolated_plate")
    f.choice("properties/reference_T", ["film", "sparrow_gregg"])
    f.number("solver/max_iter", least=1, most=100_000, whole=True)
    f.number("solver/tol_dT", above=0.0, unit="K")
    f.number("solver/underrelax_omega", above=0.0, most=1.0)
    f.number("solver/initial_dT_guess", above=0.0, most=1000.0, unit="K")
    # the values of these blocks matter only in their own mode, see check_mode()
    for block in ("sweep", "sensitivity", "optimize"):
        settings = f.value(block, default={})
        if settings is not None and not isinstance(settings, dict):
            f.say(block, "must hold the settings of this mode.", form=True)
        elif settings and not isinstance(f.value(f"{block}/variables", default=[]), (list, type(None))):
            f.say(f"{block}/variables", "must be a list, such as [S].", form=True)


def _check_table(f: _File) -> None:
    """The table of a gas."""
    f.number("reference_pressure_Pa", least=P_LEAST, most=P_MOST, unit="Pa", hint=PASCAL)
    columns = {}
    for c, (least, most, unit) in GAS.items():
        v = f.value(f"table/{c}")
        if v is not None and (not isinstance(v, list) or len(v) < 2):
            f.say(f"table/{c}", "must be a list of at least two numbers.", form=True)
        elif v is not None:
            columns[c] = [f._number(f"table/{c}/{i}", x, least=least, most=most, unit=unit)
                          for i, x in enumerate(v, 1)]
            for i in (i for i, x in enumerate(v, 1) if x is None):
                f.say(f"table/{c}/{i}", "has no value.", form=True)
    lengths = {c: len(v) for c, v in columns.items()}
    if len(set(lengths.values())) > 1:
        f.say("table", "has columns of different lengths: "
                       + ", ".join(f"{c} {n}" for c, n in lengths.items()) + ".", form=True)
    T = columns.get("T", [])
    if None not in T and any(b <= a for a, b in zip(T, T[1:])):
        f.say("table/T", "must rise from row to row.")


# ── what the chosen mode needs ────────────────────────────────────────────────

def check_mode(geometry: dict, run_config: dict, material: dict, name: str) -> None:
    """The settings of the mode, and whether it has anything to calculate. name: key of the fin
    material. The other checks have passed. Raises InputError."""
    problems = _Problems()
    g = _File("geometry.yaml", geometry, problems)
    r = _File("run_config.yaml", run_config, problems)
    check = {"sweep": _check_sweep, "optimize": _check_optimize,
             "sensitivity": lambda g, r: _check_sensitivity(r, material, name)}.get(run_config["mode"])
    if check:
        check(g, r)
    if problems:
        raise InputError(problems)


def _fixed(g: _File, v: str) -> bool:
    return bool(g.data["design_variables"][v].get("fixed", False))


def _check_sweep(g: _File, r: _File) -> None:
    r.choice("sweep/type", ["N_sweep"])
    varied = [v for v in r.names("sweep/variables", ("S", "t", "b")) if v in ("t", "b") and not _fixed(g, v)]
    ranges = {v: g.range(f"design_variables/{v}/range", MOST[v]) for v in ["S", *varied]}
    points = r.number("sweep/n_points", least=2, most=MAX_POINTS, whole=True) if varied else 2
    if g.problems or None in ranges.values() or points is None:
        return
    from .sweep import _n_sweep_cases
    try:
        n = len(_n_sweep_cases(g.data, r.data["sweep"]["variables"], int(points),
                               float(g.data["footprint"]["W"]["value"])))
    except ValueError as exc:
        g.say("design_variables/S/range", str(exc))
        return
    if n > MAX_DESIGNS:
        r.say("sweep/n_points", f"is {points}. This gives {n:,} designs; the solver takes up to "
                                f"{MAX_DESIGNS:,}. Choose fewer values.")


def _check_optimize(g: _File, r: _File) -> None:
    r.choice("optimize/objective", ["min_T_junction"])
    if sorted(map(str, r.names("optimize/variables", ("S", "t", "b")))) != ["S", "b", "t"]:
        r.say("optimize/variables", "must hold S, t and b. To hold one of them constant, set "
                                    "`fixed: true` in geometry.yaml.")
    r.temperature("optimize/constraints/T_junction_max_K")
    r.switch("optimize/constraints/use_material_T_max")
    r.number("optimize/population", least=2, most=10_000, whole=True)
    r.number("optimize/max_generations", least=1, most=100_000, whole=True)
    r.number("optimize/seed", least=0, most=2 ** 32 - 1, whole=True)
    limit = {n: g.number(f"manufacturing_limits/{n}", above=0.0) for n in ("t_min", "S_min", "b_max", "AR_max")}

    reach = {}                      # lowest and highest value of each variable
    for v in ("S", "t", "b"):
        if _fixed(g, v):
            reach[v] = (float(g.data["design_variables"][v]["value"]),) * 2
        else:
            reach[v] = g.range(f"design_variables/{v}/range", MOST[v])
    if all(_fixed(g, v) for v in reach):
        g.say("design_variables", "leaves nothing to optimise: b, t and S are all marked `fixed: true`.")
    if None in limit.values() or None in reach.values():
        return

    # the widest gap, the thickest and the shortest fin are the most that the limits can ask for
    mm = lambda x: f"{x * 1e3:g} mm"
    S, t, b = reach["S"][1], reach["t"][1], reach["b"][0]
    none = "so no design can meet the limits."
    if S < limit["S_min"]:
        g.say("manufacturing_limits/S_min", f"is {mm(limit['S_min'])}. The widest spacing is {mm(S)}, {none}")
    if t < limit["t_min"]:
        g.say("manufacturing_limits/t_min", f"is {mm(limit['t_min'])}. The thickest fin is {mm(t)}, {none}")
    if b > limit["b_max"]:
        g.say("manufacturing_limits/b_max", f"is {mm(limit['b_max'])}. The lowest fin is {mm(b)}, {none}")
    if b / t > limit["AR_max"]:
        g.say("manufacturing_limits/AR_max", f"is {limit['AR_max']:g}. The lowest and thickest fin has "
                                             f"b/t = {b / t:.4g}, {none}")


def _check_sensitivity(r: _File, material: dict, name: str) -> None:
    r.number("sensitivity/perturbation_pct", above=0.0, most=50.0, unit="%")
    variables = r.names("sensitivity/variables", SENSITIVITY_INPUTS)
    if not variables and not r.problems:
        r.say("sensitivity/variables", "is empty. Name at least one input to change.")
    if "epsilon" in variables and material["epsilon"] == 0:
        r.say("sensitivity/variables", f"holds epsilon, but {name} has epsilon = 0 in solid_materials.yaml. "
                                       "Zero cannot be changed by a percentage.")


# ── settings that nothing reads ───────────────────────────────────────────────

_VALUE = {"value": None}
_KNOWN = {
    "geometry.yaml": {
        "material": None, "orientation": {"vertical": None}, "footprint": {"L": _VALUE, "W": _VALUE},
        "design_variables": {v: {"value": None, "range": None, "fixed": None} for v in ("b", "t", "S")},
        "manufacturing_limits": dict.fromkeys(("t_min", "S_min", "b_max", "AR_max")),
        "thermal_stack": {**{x: {"enabled": None, "thickness": _VALUE, "material": None}
                             for x in ("base_plate", "tim")},
                          "r_jc": {"enabled": None, "value": None}}},
    "operating.yaml": {"fluid": None, "heat_flux": _VALUE,
                       "ambient": {"T_inf": _VALUE, "T_surr": _VALUE, "pressure": _VALUE}},
    "run_config.yaml": {
        "correlation": None, "mode": None,
        "radiation": dict.fromkeys(("enabled", "model", "reflections")),
        "base_convection": dict.fromkeys(("enabled", "model")), "properties": {"reference_T": None},
        "solver": dict.fromkeys(("max_iter", "tol_dT", "underrelax_omega", "initial_dT_guess")),
        "sweep": dict.fromkeys(("type", "n_points", "variables")),
        "sensitivity": dict.fromkeys(("perturbation_pct", "variables")),
        "optimize": {**dict.fromkeys(("objective", "variables", "population", "max_generations", "seed")),
                     "constraints": dict.fromkeys(("T_junction_max_K", "use_material_T_max"))}},
}


def without_effect(files: dict[str, dict]) -> list[str]:
    """Settings that the solver does not know, mostly misspelt ones, as sentences."""
    out = []

    def walk(name, data, known, path):
        for key, value in data.items():
            here = [*path, str(key)]
            if key not in known:
                near = difflib.get_close_matches(str(key), [k for k in known if k not in data], 1)
                out.append(f"{name}: {'.'.join(here)} is not a setting of this solver and has no effect."
                           + (f" Did you mean {near[0]}?" if near else ""))
            elif isinstance(value, dict) and isinstance(known[key], dict):
                walk(name, value, known[key], here)

    for name, known in _KNOWN.items():
        walk(name, files[name], known, [])
    solids = files["solid_materials.yaml"]["materials"]
    for material, values in solids.items():
        walk("solid_materials.yaml", values, dict.fromkeys(("k", "rho", "epsilon", "T_max", "colour")),
             ["materials", str(material)])
    return out
