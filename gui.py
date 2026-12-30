"""Starts the graphical interface of the heat-sink solver in the web browser.

    python gui.py                                         # uses ./input and ./output
    python gui.py --input my_design --output my_results   # other folders

The interface runs on this computer only and needs no internet connection.
"""
import argparse
import importlib
import os
import site
import subprocess
import sys
import threading
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = [("numpy", "numpy"), ("scipy", "scipy"), ("matplotlib", "matplotlib"),
            ("yaml", "pyyaml"), ("openpyxl", "openpyxl")]


def missing_packages():
    missing = []
    for module, package in PACKAGES:
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    return missing


def offer_installation(missing):
    """Install the packages of requirements.txt, but only if the user agrees."""
    print("The solver needs these Python packages, which are not installed yet:")
    print("    " + ", ".join(missing))
    print("They come from the Python Package Index (pypi.org).")
    try:
        answer = input("Install them now? Type y and press Enter: ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        print("Nothing was installed. To do it yourself: pip install -r requirements.txt")
        return False
    done = subprocess.call([sys.executable, "-m", "pip", "install", "-r",
                            os.path.join(HERE, "requirements.txt")])
    if site.ENABLE_USER_SITE:                     # pip may just have made this folder
        site.addsitedir(site.getusersitepackages())
    importlib.invalidate_caches()
    if done != 0 or missing_packages():
        print("The packages could not be installed. The lines above say why.")
        return False
    return True


def main():
    if sys.version_info < (3, 10):
        print("The solver needs Python 3.10 or later. This is Python " + sys.version.split()[0] + ".")
        print("Install a newer version from https://www.python.org/downloads/")
        return 1

    ap = argparse.ArgumentParser(description="Graphical interface of the heat-sink solver.")
    ap.add_argument("--input", default=os.path.join(HERE, "input"), help="input folder (default: input)")
    ap.add_argument("--output", default=os.path.join(HERE, "output"), help="output folder (default: output)")
    ap.add_argument("--port", type=int, default=0, help="port on this computer (default: any free one)")
    ap.add_argument("--no-browser", action="store_true", help="only print the address of the page")
    args = ap.parse_args()

    missing = missing_packages()
    if missing and not offer_installation(missing):
        return 1

    sys.path.insert(0, HERE)
    from interface.server import Interface, Problem, serve
    try:
        app = Interface(args.input, args.output)
        server, address = serve(app, args.port)
    except (Problem, OSError, OverflowError) as exc:
        print(exc)
        return 1

    print("Heat Sink Studio is running. Keep this window open while you use it.")
    print("If the browser does not open by itself, copy this address into it:")
    print("    " + address)
    print("To stop, close this window or press Ctrl+C.")
    sys.stdout.flush()
    if not args.no_browser:
        threading.Timer(0.3, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    app.stop()                                    # a run in progress ends with the interface
    server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
