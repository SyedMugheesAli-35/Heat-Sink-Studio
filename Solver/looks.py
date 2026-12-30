"""What the materials look like in the drawings: colours and finish.

The table is looks.json. The graphical interface reads the same table and calculates the same
looks (interface/page/looks.js), so the page and the PDF of a run agree. Nothing here enters the
calculation.

look() takes the name of the material, its emissivity and, if solid_materials.yaml gives one, its
colour. The name selects the metal. The emissivity selects the finish: a low value is drawn as bare
metal, a high one as anodised aluminium or oxidised copper. This follows the values that
solid_materials.yaml quotes for the finishes; it is a convention of the drawing. The emissivity
describes thermal radiation, which the eye does not see: white paint also has about 0.9.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

TABLE = json.loads((Path(__file__).parent / "looks.json").read_text(encoding="utf-8"))


def linear(colour: str) -> np.ndarray:
    """"#rrggbb" as parts of light, 0 to 1."""
    c = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def is_colour(text) -> bool:
    return isinstance(text, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", text) is not None


def _mix(a, b, k: float):
    return (1.0 - k) * np.asarray(a, float) + k * np.asarray(b, float)


def _hex_mix(a: str, b: str, k: float) -> str:
    pairs = zip((int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5)))
    return "#" + "".join(f"{int(x + (y - x) * k + 0.5):02x}" for x, y in pairs)


def _entry(name: str) -> dict | None:
    key = name.lower()
    parts = re.split(r"[^a-z]+", key)
    for e in TABLE["looks"]:
        if any(w in key for w in e["words"]) or any(s in parts for s in e.get("symbols", [])):
            return e
    return None


def look(name: str, epsilon: float = 0.0, colour: str | None = None) -> dict:
    """mirror and paint (colours of the two kinds of reflection), rough, brush, flat and finish."""
    e = min(1.0, max(0.0, (float(epsilon) - 0.2) / 0.55))
    coat = e * e * (3.0 - 2.0 * e)
    entry = None if is_colour(colour) else _entry(str(name))
    if entry:
        bare, coated, finish = entry["bare"], entry.get("coated"), entry.get("finish")
        word = "" if not finish else finish[0] if epsilon < 0.3 else finish[1] if epsilon >= 0.6 else ""
        if not coated:
            return {**bare, "mirror": np.array(bare["mirror"]), "paint": np.array(bare["paint"]),
                    "finish": word}
        return {"mirror": _mix(bare["mirror"], coated["mirror"], coat),
                "paint": _mix(bare["paint"], coated["paint"], coat),
                "rough": float(_mix(bare["rough"], coated["rough"], coat)),
                "brush": float(_mix(bare["brush"], coated["brush"], coat)),
                "flat": _hex_mix(bare["flat"], coated["flat"], coat), "finish": word}
    code = 0
    for c in str(name):                                 # the same name always gets the same colour
        code = (code * 31 + ord(c)) % 9973
    flat = colour if is_colour(colour) else TABLE["others"][code % len(TABLE["others"])]
    return {"mirror": 0.02 + 0.92 * linear(flat), "paint": 0.08 * linear(flat),
            "rough": float(_mix(0.24, 0.42, coat)), "brush": 0.5, "flat": flat, "finish": ""}


def looks_of(inputs) -> dict:
    """Looks of the fins and of the base plate of a run."""
    db = inputs.materials["materials"]
    plate = (inputs.geometry.get("thermal_stack") or {}).get("base_plate") or {}
    base = plate.get("material") if plate.get("material") in db else inputs.material_key
    return {part: look(n, float(db[n].get("epsilon", 0.0)), db[n].get("colour"))
            for part, n in (("fins", inputs.material_key), ("base", base))}
