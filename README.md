# Heat Sink Studio, v16.13

Predicts the steady temperature of a vertical plate-fin heat sink cooled by natural
convection and radiation. It calculates one design, one design for every number of fins,
the coolest design inside your limits, or the effect of each input. You do not need to
write code or to edit files: a page in your browser does it.

![Tab 1 of the interface: the inputs, and the heat sink in 3D with its dimensions](docs/heat_sink_studio.jpg)

The **[theory guide](docs/theory_guide.pdf)** (PDF, 67 pages) holds the equations and their limits,
every input and output, and a worked example. Download it: the links inside it do not work in
GitHub's own viewer.

## How far you can trust it

- `kim_2003` without radiation, the supplied setting, is within 8 % of 44 measurements on
  11 bare aluminium heat sinks (Kim, Kim & Do 2013). It was fitted to these measurements, so
  this is no independent proof.
- `bar_cohen_isothermal` and `elenbaas` were not fitted to them. With radiation on, they are
  within about 12 % for El above 8. In narrower channels, they predict a temperature rise up to
  32 % too high.
- **Switch radiation on for an anodised, painted or oxidised sink**, and with every correlation
  other than `kim_2003`. Without it, the temperature rise of an anodised sink comes out about a
  quarter too high. The interface and the report tell you when the setting does not fit.
- No measurement has been compared yet for anodised or painted sinks, for other gases or
  pressures, or for fins that are not 224 mm long.
- "All checks passed" means that the design is inside the range of the correlations. It says
  nothing about the accuracy.

Sections 10 and 11 of the theory guide have the details. The test suite and the scripts of the
comparison are not part of this repository, but the guide lists 22 of the 44 tests. **To check the
solver yourself, follow [docs/reviewing.md](docs/reviewing.md)**: 15 minutes are enough for a start.

## Start with a double-click

1. Press the green **Code** button of this page, choose **Download ZIP**, and unpack the whole file.
2. Install Python 3.10 or later from https://www.python.org/downloads/. On Windows, tick
   "Add python.exe to PATH" in the installer.
3. Double-click `Start_GUI_Windows.bat` (Windows) or `Start_GUI_macOS_Linux.command`
   (macOS, Linux). It looks for a Python that has the packages already, Anaconda included. If
   packages are missing, the window asks before it installs them.
   If macOS blocks the file, allow it under System Settings > Privacy & Security > Open Anyway.
   If a double-click does nothing, open a terminal in this folder and type `python gui.py`.
4. A page with three tabs opens in your browser. Enter the geometry and choose the materials
   on tab 1; the 3D model follows. Set the operating conditions on tab 2 and press Run there.
   When the message says that the solution is complete, tab 3 shows the temperature of the
   heat sink in 3D and a drawing with all dimensions.

Keep the window that opened first: closing it stops the interface. The page runs on your
computer only. Run and "Save inputs" write your values to the files in `input/`.

## The 3D view

- Drag to turn the part. Scroll to zoom, on tab 3 with Ctrl. Shift and drag moves it.
- Click a side of the cube for a standard view, and the house below it to go back.
- Click a dimension to change it. The buttons below the part cut it, take it apart, show its
  temperature, or save a picture of it.
- Every material has its own colour. Choose another material, and the model, the sections and
  the PDF of the next run change with it. The finish follows the emissivity: a high value is
  drawn as anodised or oxidised metal.
- `user_material` has a colour field in the table of solid materials on tab 1. To choose the
  colour of another material, write a line such as `colour: "#4f82c4"` under it in
  `input/solid_materials.yaml`. The calculation does not use the colour.

The 3D view needs a browser with WebGL 2, which current versions of Chrome, Edge, Firefox and
Safari have. In other browsers, line drawings take its place.

## Or use the command line

    pip install -r requirements.txt     # once
    python gui.py                       # the graphical interface
    python run.py                       # one design
    python run.py --mode sweep          # one design for every number of fins
    python run.py --mode optimize       # lowest junction temperature
    python run.py --mode sensitivity    # each input raised and lowered by 10 %

`run.py` reads the YAML files in `input/`, which you can edit with any text editor. It checks
them first and names every mistake: a missing or misspelt setting, a value that is not a number,
a length in millimetres, a temperature in °C. These switches replace a setting of
`run_config.yaml` for one run:

    --mode  --correlation  --radiation  --reflections  --base-convection  --sparrow-gregg

`--input` and `--output` choose other folders, for `run.py` and for `gui.py`.

## Read the result

Each run makes a new folder in `output/`. Start with `report.md`, and check that `all_ok` is
OK before you use a result. `geometry_and_temperature_map.pdf` shows the heat sink in 3D, to
scale with all dimensions, and coloured by its temperature.

## What is in this repository

    Start_GUI_...       start the graphical interface with a double-click
    gui.py              starts the graphical interface
    run.py              starts the solver
    input/              the design, the operating conditions, the settings, the material data
    solver/             the calculation, the graphs, the drawing and the report
    interface/          the graphical interface
    output/             the results, one folder per run; they stay on your computer
    docs/               the theory guide, and how to check the solver
    requirements.txt    the Python packages
    CITATION.cff        how to cite the tool
    LICENSE             the terms of use (MIT)

## Take part

Found a fault, or checked the solver? Open an issue; there is a form for each. How to propose a change
is in [CONTRIBUTING.md](.github/CONTRIBUTING.md).

## Licence

Heat Sink Studio is a personal project of Syed Mughees Ali. You may use, change and share it, also
in commercial work, under the [MIT License](LICENSE): keep the copyright notice and the text of the
licence in every copy. There is no warranty, so check a design yourself before you build it.
