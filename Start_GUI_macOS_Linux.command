#!/bin/bash
# Starts the graphical interface of the heat-sink solver. Double-click this file.
cd "$(dirname "$0")" || exit 1

# Look for a Python 3.10 or later that has the packages, then for one without them:
# gui.py asks before it installs anything.
version="import sys; sys.exit(sys.version_info < (3, 10)"
packages=" or None in map(__import__('importlib.util').util.find_spec, ['numpy', 'scipy', 'matplotlib', 'yaml', 'openpyxl'])"
for check in "$version$packages)" "$version)"; do
  for python in python3 python python3.{20..10} /opt/homebrew/bin/python3 /usr/local/bin/python3 \
      {"$HOME",/opt,/opt/homebrew}/{anaconda3,miniconda3,miniforge3}/bin/python; do
    if "$python" -c "$check" >/dev/null 2>&1; then
      "$python" gui.py || read -r -p "Press Enter to close this window. "
      exit
    fi
  done
done
echo "Python 3.10 or later was not found on this computer."
echo "Install it from https://www.python.org/downloads/ and start this file again."
read -r -p "Press Enter to close this window. "
