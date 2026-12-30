"""Local web server behind the graphical interface.

It reads and writes the input files, starts run.py, and reads the results of a run. The page
itself is in the folder page/. The server answers this computer only (127.0.0.1), and only
requests that carry the key of the session.
"""
from __future__ import annotations

import errno
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import run as command_line
from solver import __version__
from solver.checks import InputError, check_files, damage
from solver.correlations import remarks
from solver.drawing import sheets
from solver.io import _FLUID_FILE_MAP, load_inputs, parse_yaml, plain, read_text
from solver.looks import TABLE as LOOKS
from solver.metrics import derived_metrics
from solver.optimize import limits_met, temperature_limit
from solver.properties import FluidProps

from .yaml_edit import set_values

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(__file__).resolve().parent / "page"
SUPPLIED = Path(__file__).resolve().parent / "supplied_inputs"

#: order of the input files on the page; any other YAML file in the folder comes after them
ORDER = ["geometry.yaml", "operating.yaml", "run_config.yaml", "solid_materials.yaml",
         *_FLUID_FILE_MAP.values()]

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".pdf": "application/pdf",
         ".json": "application/json", ".csv": "text/csv; charset=utf-8",
         ".md": "text/plain; charset=utf-8", ".yaml": "text/plain; charset=utf-8",
         ".skipped": "text/plain; charset=utf-8",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


#: the most bytes that a request of the page can have
MOST_BYTES = 5_000_000


class Problem(Exception):
    """Something the user can put right. The text is shown on the page."""


def _message(exc: Exception) -> str:
    return str(exc.args[0] if isinstance(exc, KeyError) and exc.args else exc)


def _write(path: Path, text: str) -> None:
    """Write to a new file first, so that a crash cannot leave half a file."""
    part = path.with_name(path.name + ".part")
    try:
        with open(part, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(part, path)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise Problem(f"{path.name} cannot be written ({exc.strerror}). Close other programs that "
                      "use it, and check that you may change files in the input folder.") from exc


def _json_file(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} does not hold a result")
    return data


# ── one run of run.py ─────────────────────────────────────────────────────────

class Job:
    """run.py in a process of its own, with its output line by line."""

    def __init__(self, input_dir: Path, output_dir: Path):
        self.lines: list[str] = []
        self.folder: str | None = None
        self.stopped = False
        self.start, self.end = time.monotonic(), None
        self.process = subprocess.Popen(
            [sys.executable, "-u", "run.py", "--input", str(input_dir),
             "--output", str(output_dir)],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        for line in self.process.stdout:
            line = line.rstrip("\n")
            self.lines.append(line)
            found = re.search(r"Output(?:s written to)?: (.+)$", line)
            if found:
                self.folder = Path(found[1]).name
        self.process.wait()
        self.end = time.monotonic()

    def stop(self) -> None:
        if self.end is None:
            self.stopped = True
            self.process.kill()

    def status(self, since: int) -> dict:
        if self.end is None:
            state = "running"
        elif self.stopped:
            state = "stopped"
        else:
            state = "finished" if self.process.returncode == 0 and self.folder else "failed"
        return {"state": state, "lines": self.lines[since:], "next": len(self.lines),
                "seconds": (self.end or time.monotonic()) - self.start, "run": self.folder}


# ── what the page can ask for ─────────────────────────────────────────────────

class Interface:
    def __init__(self, input_dir: str | Path, output_dir: str | Path):
        self.input_dir, self.output_dir = Path(input_dir).resolve(), Path(output_dir).resolve()
        if not self.input_dir.is_dir():
            raise Problem(f"The input folder {self.input_dir} does not exist.")
        self.key = secrets.token_urlsafe(16)
        self.lock = threading.RLock()
        self.job: Job | None = None
        self.open_run: dict = {}

    # ---- input files ----

    def _names(self) -> list[str]:
        found = {p.name for p in self.input_dir.glob("*.yaml")}
        return [n for n in ORDER if n in found] + sorted(found - set(ORDER))

    def inputs(self) -> dict:
        data, errors = {}, {}
        for name in self._names():
            try:
                data[name] = parse_yaml(read_text(self.input_dir / name), name)
            except InputError as exc:
                errors[name] = str(exc)
        errors |= {name: "\n".join(texts) for name, texts in
                   damage({n: d for n, d in data.items() if n in ORDER}).items()}
        files = [{"name": n, "error": errors[n]} if n in errors else {"name": n, "data": data[n]}
                 for n in self._names()]
        return {"files": files, "folder": str(self.input_dir), "output": str(self.output_dir),
                "version": __version__, "gases": _FLUID_FILE_MAP, "looks": LOOKS,
                "missing": [n for n in ORDER if n not in self._names()]}

    def _edited(self, changes: dict) -> dict:
        """{file name: new text} for the changes {file name: {path: value}}."""
        texts = {}
        for name, values in changes.items():
            if name not in self._names():
                raise Problem(f"There is no input file {name}.")
            try:
                texts[name] = set_values(read_text(self.input_dir / name), values, name)
            except InputError as exc:
                raise Problem(str(exc)) from exc
            except (KeyError, IndexError, ValueError, TypeError) as exc:
                raise Problem(f"{name}: {_message(exc)}") from exc
        return texts

    def _check(self, texts: dict, for_run: bool) -> None:
        """Let the solver itself check the new files before anything is written."""
        with tempfile.TemporaryDirectory() as folder:
            for name in self._names():
                text = texts.get(name)
                if text is None:                  # as it is, even if it cannot be read
                    shutil.copyfile(self.input_dir / name, Path(folder) / name)
                else:
                    (Path(folder) / name).write_text(text, encoding="utf-8", newline="")
            try:
                inputs = load_inputs(folder)
                check_files({n: parse_yaml(read_text(Path(folder) / n), n) for n in self._names()
                             if n in _FLUID_FILE_MAP.values()})
                if for_run:
                    inputs.check_mode()
            except InputError as exc:
                raise Problem(str(exc).replace(folder, str(self.input_dir))) from exc

    def save(self, changes: dict, for_run: bool = False) -> dict:
        with self.lock:
            texts = self._edited(changes)
            self._check(texts, for_run)
            for name, text in texts.items():
                _write(self.input_dir / name, text)
        return self.inputs()

    def restore(self) -> dict:
        """Put the supplied input files back."""
        with self.lock:
            for path in sorted(SUPPLIED.glob("*.yaml")):
                _write(self.input_dir / path.name, read_text(path))
        return self.inputs()

    # ---- running the solver ----

    def start(self, changes: dict) -> dict:
        with self.lock:                           # two clicks at once start one run
            if self.job and self.job.end is None:
                raise Problem("The solver is already running.")
            inputs = self.save(changes, for_run=True)
            self.job = Job(self.input_dir, self.output_dir)
        return inputs

    def status(self, since: int) -> dict:
        return self.job.status(since) if self.job else {"state": "none", "lines": [], "next": 0}

    def stop(self) -> dict:
        if self.job:
            self.job.stop()
        return {}

    # ---- results ----

    def _run_folder(self, name: str) -> Path:
        try:
            folder = (self.output_dir / name).resolve()
            there = folder.parent == self.output_dir and folder.is_dir()
        except (OSError, ValueError):             # characters that no file name can have
            there = False
        if not there:
            raise Problem(f"There is no run {name} in the output folder.")
        return folder

    def runs(self) -> list[dict]:
        """Every run with a result, the newest first. A damaged folder must not hide the others."""
        found = []
        if self.output_dir.is_dir():
            for folder in self.output_dir.iterdir():
                if (folder / "results.json").exists() and (folder / "metadata.json").exists():
                    try:
                        meta = _json_file(folder / "metadata.json")
                    except (OSError, ValueError):
                        meta = {}
                    found.append({"run": folder.name, "time": str(meta.get("timestamp", "")),
                                  "mode": str(meta.get("mode", "")), "damaged": "mode" not in meta,
                                  "version": str(meta.get("solver_version", ""))})
        return sorted(found, key=lambda r: r["time"], reverse=True)

    def _open_run(self, name: str) -> dict:
        """Metadata, inputs and designs of a run. The last one stays in memory."""
        folder = self._run_folder(name)
        stamp = (name, (folder / "results.json").stat().st_mtime_ns)
        if self.open_run.get("stamp") == stamp:
            return self.open_run
        try:
            meta, data = _json_file(folder / "metadata.json"), _json_file(folder / "results.json")
        except (OSError, ValueError) as exc:
            raise Problem(f"The files of the run {name} are damaged or incomplete, so there is "
                          "nothing to show.") from exc
        try:
            inputs = load_inputs(folder / "inputs_echoed")
            effective = folder / "run_config_effective.yaml"
            inputs.run_config = parse_yaml(read_text(effective), effective.name)
            inputs.run_config["radiation"].setdefault("reflections", False)     # before v16.9
            mode = meta["mode"]
            if mode == "single_point":
                base = data
            elif mode == "sensitivity":
                base = data["baseline"]["full_result"]
            else:                                         # before v16.9 it was not in results.json
                base = data.get("input_design") or asdict(
                    command_line._solve_input_design(inputs, FluidProps(inputs.fluid)))
        except Exception as exc:
            raise Problem(f"This run was made with solver v{meta.get('solver_version', '?')} and "
                          f"cannot be shown here ({_message(exc)}) Open its report.md in the "
                          "output folder instead.") from exc
        designs = {"base": base}
        if mode == "sweep":
            designs |= {str(i): r for i, r in enumerate(data["sweep"])}
        elif mode == "optimize":
            designs["best"] = data["best_result"]
        self.open_run = {"stamp": stamp, "folder": folder, "meta": meta, "data": data,
                         "inputs": inputs, "designs": designs}
        return self.open_run

    def results(self, name: str) -> dict:
        run = self._open_run(name)
        meta, data, inputs, mode = run["meta"], run["data"], run["inputs"], run["meta"]["mode"]
        rho, geometry = float(inputs.material["rho"]), inputs.geometry
        plate = (geometry.get("thermal_stack") or {}).get("base_plate") or {}

        def design(key: str) -> dict:
            res = run["designs"][key]
            keep = {k: v for k, v in res.items() if k != "history_dT"}
            return {**keep, **derived_metrics(res, rho), "key": key}

        out = {"run": name, "meta": meta, "mode": mode, "base": design("base"),
               "stack": inputs.thermal_stack, "changed": self.changed(name)["changed"],
               "materials": _materials(inputs),
               "t_base": float((plate.get("thickness") or {}).get("value") or 0.0),
               "files": self._files(run["folder"])}
        if mode == "sweep":
            out["designs"] = [design(k) for k in run["designs"] if k != "base"]
        elif mode == "optimize":
            limits = {**geometry["manufacturing_limits"],
                      **{f"{v}_range": geometry["design_variables"][v]["range"] for v in "Stb"},
                      "fixed": [v for v in "Stb" if geometry["design_variables"][v].get("fixed")]}
            out.update(best=design("best"), limits=limits, evaluations=data["n_evaluations"],
                       progress=_progress(data["history"]), limits_met=limits_met(data),
                       T_limit=temperature_limit(inputs.run_config, inputs.material))
        elif mode == "sensitivity":
            out["sensitivity"] = {k: data[k] for k in ("perturbation_pct", "rows")}
        return out

    def sheets(self, name: str, key: str) -> dict:
        """What both pages of the drawing say about one design of a run, and the remarks on it."""
        run = self._open_run(name)
        if key not in run["designs"]:
            raise Problem(f"The run {name} has no design {key}.")
        res, inputs, rc = run["designs"][key], run["inputs"], run["inputs"].run_config
        return {**sheets(res, inputs),
                "remarks": remarks(rc["correlation"], rc["radiation"], res,
                                   float(inputs.material["epsilon"]))}

    def changed(self, name: str) -> dict:
        """Do the input files differ from those of a run? The mode does not count."""
        def content(path: Path):
            data = parse_yaml(read_text(path), path.name)
            return {k: v for k, v in data.items() if k != "mode"} if isinstance(data, dict) else data
        try:
            return {"changed": any(content(p) != content(self.input_dir / p.name) for p in
                                   (self._run_folder(name) / "inputs_echoed").glob("*.yaml"))}
        except (OSError, InputError):
            return {"changed": True}

    @staticmethod
    def _files(folder: Path) -> list[dict]:
        return [{"path": p.relative_to(folder).as_posix(), "size": p.stat().st_size}
                for p in sorted(folder.rglob("*")) if p.is_file()]

    def open_folder(self, name: str) -> dict:
        folder = str(self._run_folder(name))
        if sys.platform == "win32":
            os.startfile(folder)                                  # noqa: only on Windows
        else:
            command = "open" if sys.platform == "darwin" else "xdg-open"
            if not shutil.which(command):
                raise Problem(f"The folder is {folder}")
            subprocess.Popen([command, folder], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        return {}


def _materials(inputs) -> dict:
    """The materials of a run, as far as the drawings need them: {part: {name, epsilon, colour}}."""
    stack, db = inputs.geometry.get("thermal_stack") or {}, inputs.materials["materials"]
    names = {"fins": inputs.material_key,
             "base": (stack.get("base_plate") or {}).get("material", inputs.material_key),
             "tim": (stack.get("tim") or {}).get("material", "tim")}
    return {part: {"name": n, "epsilon": db.get(n, {}).get("epsilon", 0.0),
                   "colour": db.get(n, {}).get("colour")} for part, n in names.items()}


def _progress(history: list[dict]) -> list[list[float]]:
    """Lowest T_junction found so far against the number of designs, only where it falls."""
    points, best = [], math.inf
    for i, h in enumerate(history, 1):
        if h["penalty"] == 0 and h["T_junction"] < best:
            best = h["T_junction"]
            points.append([i, best])
    if points and points[-1][0] != len(history):
        points.append([len(history), best])
    return points


# ── HTTP ──────────────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    app: Interface                                                # set by serve()
    hosts: set[str]
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, kind: str, extra: dict | None = None) -> None:
        self.send_response(status)
        headers = {"Content-Type": kind, "Content-Length": str(len(body)),
                   "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                   "Referrer-Policy": "no-referrer",
                   "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                                              "style-src 'self' 'unsafe-inline'; "
                                              "frame-ancestors 'none'", **(extra or {})}
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(plain(data), allow_nan=False).encode(), "application/json")

    def _file(self, base: Path, relative: str) -> None:
        try:
            path = (base / relative).resolve()
            there = base in path.parents and path.is_file()
        except (OSError, ValueError):             # characters that no file name can have
            there = False
        if not there:
            return self._json({"error": "There is no such file."}, 404)
        extra = {"Content-Disposition": f'attachment; filename="{path.name}"'} if path.suffix == ".xlsx" else {}
        self._send(200, path.read_bytes(), TYPES.get(path.suffix, "application/octet-stream"), extra)

    def _handle(self, call) -> None:
        try:
            self._json(call())
        except Problem as exc:
            self._json({"error": str(exc)}, 400)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            traceback.print_exc()
            self._json({"error": f"The request cannot be answered ({type(exc).__name__}: {exc})."}, 400)
        except Exception as exc:
            traceback.print_exc()
            self._json({"error": f"Unexpected error in the interface: {type(exc).__name__}: {exc}"}, 500)

    def _split(self) -> tuple[str, dict] | None:
        """Path and query of the request, or None if it does not come from the page."""
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = unquote(url.path)
        key = self.headers.get("X-Key") or query.get("k", "")
        open_to_all = path.startswith("/page/")                   # style and scripts only
        if self.headers.get("Host") not in self.hosts or not (
                open_to_all or secrets.compare_digest(key.encode(), self.app.key.encode())):
            self._json({"error": "Start the interface again with gui.py."}, 403)
            return None
        return path, query

    def do_GET(self) -> None:
        request = self._split()
        if request is None:
            return
        path, query = request
        if path == "/":
            self._file(PAGE, "index.html")
        elif path.startswith("/page/"):
            self._file(PAGE, path[len("/page/"):])
        elif path.startswith("/output/"):
            self._file(self.app.output_dir, path[len("/output/"):])
        elif path == "/api/inputs":
            self._handle(self.app.inputs)
        elif path == "/api/status":
            self._handle(lambda: self.app.status(int(query.get("since", 0))))
        elif path == "/api/runs":
            self._handle(self.app.runs)
        elif path == "/api/results":
            self._handle(lambda: self.app.results(query.get("run", "")))
        elif path == "/api/sheets":
            self._handle(lambda: self.app.sheets(query.get("run", ""), query.get("design", "")))
        elif path == "/api/changed":
            self._handle(lambda: self.app.changed(query.get("run", "")))
        else:
            self._json({"error": "There is no such page."}, 404)

    def do_POST(self) -> None:
        request = self._split()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if request is None or not 0 <= length <= MOST_BYTES:
            self.close_connection = True          # the body stays unread
            if request is not None:
                self._json({"error": "The request cannot be read."}, 400)
            return
        body = self.rfile.read(length)
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return self._json({"error": "The request cannot be read."}, 400)
        calls = {"/api/save": lambda: self.app.save(data["changes"]),
                 "/api/run": lambda: self.app.start(data["changes"]),
                 "/api/stop": self.app.stop,
                 "/api/restore": self.app.restore,
                 "/api/open": lambda: self.app.open_folder(data["run"])}
        if request[0] in calls:
            self._handle(calls[request[0]])
        else:
            self._json({"error": "There is no such page."}, 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        """A browser that closes a connection early is not worth a message."""
        exc = sys.exc_info()[1]
        if not (isinstance(exc, OSError) and exc.errno in (errno.EPIPE, errno.ECONNRESET, errno.ECONNABORTED)):
            super().handle_error(request, client_address)


def serve(app: Interface, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Return the server, ready to run, and the address of the page."""
    handler = type("SessionHandler", (Handler,), {"app": app})
    server = Server(("127.0.0.1", port), handler)
    port = server.server_address[1]
    handler.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    return server, f"http://127.0.0.1:{port}/?k={app.key}"
