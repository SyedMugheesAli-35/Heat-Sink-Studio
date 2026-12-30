"""Read the input files, make the run folder, write results.json."""
from __future__ import annotations

import copy
import json
import math
import platform
import re
import subprocess
from dataclasses import dataclass, asdict, field
from datetime import datetime
from importlib import import_module
from pathlib import Path
from typing import Any

import yaml

from .checks import InputError, check_files, check_mode, set_defaults, without_effect


@dataclass
class Inputs:
    """All inputs of a run, checked."""
    fluid: dict
    materials: dict
    material_key: str
    material: dict          # properties of the fin material
    geometry: dict
    operating: dict
    run_config: dict
    input_dir: Path
    thermal_stack: dict     # layers below the fins; see _parse_thermal_stack()
    texts: dict = field(default_factory=dict)      # {name of the file: its text, as it was read}
    notes: list = field(default_factory=list)      # settings that have no effect, as sentences

    def check_mode(self) -> None:
        """Does the chosen mode have what it needs? Call this once the mode is final."""
        check_mode(self.geometry, self.run_config, self.material, self.material_key)


# ── YAML ──────────────────────────────────────────────────────────────────────

class Loader(yaml.SafeLoader):
    """Two changes to the usual rules: 1e-3 is a number (YAML 1.1 wants 1.0e-3 and would take it
    for a word), and a setting that a file holds twice is a mistake, not a silent choice."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if key.value in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"the setting '{key.value}' appears twice", key.start_mark)
            if key.tag == "tag:yaml.org,2002:str":
                seen.add(key.value)
        return super().construct_mapping(node, deep)


Loader.add_implicit_resolver("tag:yaml.org,2002:float",
                             re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)[eE][-+]?\d+$"), list("-+.0123456789"))


def parse_yaml(text: str, name: str):
    """The content of a file. Raises InputError with the line if the text is not valid YAML."""
    try:
        return yaml.load(text.removeprefix("\ufeff"), Loader=Loader)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        reason = str(exc.problem or exc.context)
        if "character '\\t'" in reason:
            reason = "there is a tab; use spaces only"
        raise InputError(f"{name}, line {mark.line + 1}: this is not valid YAML ({reason})." if mark
                         else f"{name}: this is not valid YAML ({reason}).") from exc
    except yaml.YAMLError as exc:
        raise InputError(f"{name}: this is not valid YAML ({' '.join(str(exc).split())}).") from exc


def read_text(path: Path) -> str:
    """Text of an input file, with its line ends as they are."""
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except UnicodeDecodeError as exc:
        raise InputError(f"{path.name}: the file is not saved as UTF-8. Save it again in your "
                         "text editor with the encoding UTF-8.") from exc
    except FileNotFoundError as exc:
        raise InputError(f"{path.name} is missing in {path.parent}.") from exc


_FLUID_FILE_MAP = {
    "air":      "fluid_properties.yaml",
    "helium":   "fluid_helium.yaml",
    "argon":    "fluid_argon.yaml",
    "nitrogen": "fluid_nitrogen.yaml",
}
_FILES = ("geometry.yaml", "operating.yaml", "run_config.yaml", "solid_materials.yaml")


def load_inputs(input_dir: str | Path) -> Inputs:
    """Read and check the files. Raises InputError with everything that is wrong."""
    input_dir = Path(input_dir).resolve()
    if not input_dir.is_dir():
        raise InputError(f"There is no input folder {input_dir}.")
    texts, files, problems = {}, {}, []

    def read(name: str) -> None:
        try:
            texts[name] = read_text(input_dir / name)
            files[name] = parse_yaml(texts[name], name)
        except InputError as exc:
            problems.extend(exc.problems)

    for name in _FILES:
        read(name)
    # the key 'fluid' selects the gas table; without it the gas is air
    operating = files.get("operating.yaml")
    gas = str(operating.get("fluid", "air") if isinstance(operating, dict) else "air")
    gas_file = _FLUID_FILE_MAP.get(gas.lower())
    if gas_file:
        read(gas_file)
    else:
        problems.append(f"operating.yaml: fluid is {gas!r}. Choose one of: {', '.join(_FLUID_FILE_MAP)}.")
    if problems:
        raise InputError(problems)
    as_read = copy.deepcopy(files)
    set_defaults(files["run_config.yaml"])
    check_files(files)

    geometry, materials = files["geometry.yaml"], files["solid_materials.yaml"]
    mat_key = geometry["material"]
    return Inputs(
        fluid=files[gas_file], materials=materials, material_key=mat_key,
        material=materials["materials"][mat_key], geometry=geometry, operating=operating,
        run_config=files["run_config.yaml"], input_dir=input_dir,
        thermal_stack=_parse_thermal_stack(geometry, materials["materials"]),
        texts=texts, notes=without_effect(as_read),
    )


def _solid_layer(layers: dict, name: str, mat_db: dict) -> dict:
    """Base plate or TIM: thickness [m], conductivity [W/m/K] and temperature limit [K]."""
    raw = layers.get(name, {})
    if not raw.get("enabled", False):
        return {"enabled": False, "t": 0.0, "k": float("nan"), "T_max": math.inf, "material_key": ""}
    material = mat_db[raw["material"]]
    return {"enabled": True, "t": float(raw["thickness"]["value"]), "k": float(material["k"]),
            "T_max": float(material.get("T_max", math.inf)), "material_key": raw["material"]}


def _parse_thermal_stack(geometry: dict, mat_db: dict) -> dict:
    """The layers of geometry.thermal_stack with the properties of their materials.

    Returns the three layers 'base_plate', 'tim' and 'r_jc'. A layer that is switched off
    or missing in geometry.yaml has 'enabled': False and no resistance.
    """
    layers = geometry.get("thermal_stack", {})
    r_jc = layers.get("r_jc", {})
    r_jc_on = bool(r_jc.get("enabled", False))
    return {
        "base_plate": _solid_layer(layers, "base_plate", mat_db),
        "tim":        _solid_layer(layers, "tim", mat_db),
        "r_jc":       {"enabled": r_jc_on, "value": float(r_jc["value"]) if r_jc_on else 0.0},     # K/W
    }


# --------- output folder management ---------------------------------------

def _git_version() -> str:
    """Tag or commit of the source code, with "-dirty" if the code has changed since then."""
    def git(*words: str) -> str:
        return subprocess.check_output(["git", *words], stderr=subprocess.DEVNULL,
                                       cwd=Path(__file__).parent.parent).decode().strip()
    try:
        version = git("describe", "--always", "--tags")
        return version + "-dirty" if git("status", "--porcelain", "run.py", "solver") else version
    except Exception:
        return "no_git"


def create_run_folder(base_output: str | Path, inputs: Inputs) -> Path:
    """Create a new timestamped run folder and record what was run.

    inputs_echoed/            the YAML files exactly as read from disk
    run_config_effective.yaml the settings actually used, after CLI overrides
    metadata.json             version, material, fluid, correlation, radiation, and the versions
                              of Python and of the packages
    """
    base = Path(base_output).resolve()
    base.mkdir(parents=True, exist_ok=True)
    while True:                       # microseconds keep simultaneous runs apart
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        run = base / f"run_{stamp}"
        try:
            run.mkdir()
            break
        except FileExistsError:
            continue
    (run / "inputs_echoed").mkdir()
    (run / "plots").mkdir()

    for name, text in inputs.texts.items():
        (run / "inputs_echoed" / name).write_text(text, encoding="utf-8", newline="")

    with open(run / "run_config_effective.yaml", "w", encoding="utf-8") as f:
        f.write("# Settings used for this run, after command-line overrides.\n")
        yaml.safe_dump(inputs.run_config, f, sort_keys=False)

    metadata = {
        "timestamp":     stamp,
        "git_commit":    _git_version(),
        "solver_version": _solver_version(),
        "input_dir":     str(inputs.input_dir),
        "material_used": inputs.material_key,
        "fluid":         str(inputs.operating.get("fluid", "air")).lower(),
        "mode":          inputs.run_config["mode"],
        "correlation":   inputs.run_config["correlation"],
        "radiation":     bool(inputs.run_config["radiation"]["enabled"]),
        "reflections":   inputs.run_config["radiation"]["reflections"],
        "python":        platform.python_version(),
        "system":        platform.system(),
        "packages":      {m: import_module(m).__version__ for m in ("numpy", "scipy", "matplotlib")},
    }
    with open(run / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    return run


def _solver_version() -> str:
    from . import __version__
    return __version__


def plain(x):
    """The data as JSON can hold it: numbers of numpy become those of Python, NaN and infinity
    become null."""
    if hasattr(x, "item"):
        x = x.item()
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    return x


def dump_results(results: Any, run_folder: Path) -> None:
    """Write results.json. (CSV output, where applicable, is written by run.py.)"""
    payload = results if isinstance(results, dict) else asdict(results)
    with open(run_folder / "results.json", "w", encoding="utf-8") as f:
        json.dump(plain(payload), f, indent=2, allow_nan=False)
