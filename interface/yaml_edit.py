"""Change single values in the text of a YAML file.

Everything else stays as it is: comments, order, spacing. A value is addressed by its path,
with a slash between the levels: "design_variables/b/range/0".
"""
from __future__ import annotations

import copy
import json
import re

import yaml

from solver.io import Loader, parse_yaml


def set_values(text: str, changes: dict, name: str = "file") -> str:
    """Return the text with the new values. changes: {path: value}."""
    before = parse_yaml(text, name)
    root = yaml.compose(text, Loader=Loader)

    wanted, edits = copy.deepcopy(before), []
    for path, value in changes.items():
        keys = path.split("/")
        old = _get(before, keys)
        value = _like(old, value)
        if value == old and type(value) is type(old):
            continue
        _put(wanted, keys, value)
        edits.append((*_span(_find(root, keys)), _format(value)))

    for start, end, new in sorted(edits, reverse=True):
        text = _splice(text, start, end, new)

    if parse_yaml(text, name) != wanted:
        raise ValueError("The new values could not be written safely. The file is unchanged.")
    return text


# ── paths ─────────────────────────────────────────────────────────────────────

def _step(data, key: str):
    """The key or index that `key` means in this mapping or list."""
    if isinstance(data, list):
        return int(key)
    for k in data:
        if str(k) == key:
            return k
    raise KeyError(f"'{key}' is missing in the file.")


def _get(data, keys: list[str]):
    for key in keys:
        data = data[_step(data, key)]
    return data


def _put(data, keys: list[str], value) -> None:
    for key in keys[:-1]:
        data = data[_step(data, key)]
    data[_step(data, keys[-1])] = value


def _find(node: yaml.Node, keys: list[str]) -> yaml.Node:
    for key in keys:
        if isinstance(node, yaml.SequenceNode):
            node = node.value[int(key)]
        else:
            node = next(v for k, v in node.value if k.value == key)
    return node


def _span(node: yaml.Node) -> tuple[int, int]:
    """First and last position of the value. A list in block style ends with its last item;
    the parser would include the comments below it."""
    if isinstance(node, yaml.SequenceNode) and not node.flow_style and node.value:
        return node.start_mark.index, _span(node.value[-1])[1]
    return node.start_mark.index, node.end_mark.index


# ── values ────────────────────────────────────────────────────────────────────

def _like(old, new):
    """Give a number the type that it had: 2000 stays 2000.0 if the file says 1000.0."""
    if isinstance(new, bool) or not isinstance(new, (int, float)):
        return new
    if isinstance(old, int) and float(new).is_integer():
        return int(new)
    return float(new)


def _format(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        s = repr(value)
        # YAML reads 1e-05 as a word; it needs a decimal point: 1.0e-05
        return re.sub(r"^(-?\d+)e", r"\1.0e", s)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_format(v) for v in value) + "]"
    s = str(value)
    if isinstance(value, str) and not (re.fullmatch(r"\w[\w .-]*\w|\w", s) and parse_yaml(s, "") == s):
        return json.dumps(s, ensure_ascii=False)
    return s


def _splice(text: str, start: int, end: int, new: str) -> str:
    """Replace text[start:end]. What follows on the line keeps its column if there is room."""
    stop = text.find("\n", end)
    stop = len(text) if stop < 0 else stop
    tail = text[end:stop]
    gap = re.match(r"(,?)( +)(?=\S)", tail)
    if gap:
        least = 2 if tail[gap.end()] == "#" else 1
        room = len(gap[2]) - (len(new) - (end - start))
        tail = gap[1] + " " * max(least, room) + tail[gap.end():]
    return text[:start] + new + tail + text[stop:]
