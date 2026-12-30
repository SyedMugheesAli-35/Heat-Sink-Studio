# How to check this solver

Thank you for taking a look. Choose the level that fits your time. A check that finds nothing is
useful too. Please report it under **Issues > New issue > Review**.

## A. Does it work for you? (15 minutes)

1. Start it as [README.md](../README.md) says, and press Run on tab 2 without changing anything.
2. Tab 3 should show **54.8 °C** at the foot of the fins and 10 of 10 checks passed.
3. Try to calculate something of your own. Write down where you hesitated and what you did not
   understand.

## B. Is the answer sensible? (1 hour)

Enter a heat sink that you know: vertical plate fins, natural convection. Compare the temperature
rise with your experience, a datasheet or a measurement. For an anodised or painted sink, enter
its emissivity on tab 1, and switch radiation on (tab 2).

## C. Are the equations right? (half a day)

This check is missing most.

1. Calculate one design by hand or in a spreadsheet from Sections 3 and 4 of the theory guide,
   without looking at the code. Compare each line of `report.md`.
2. Compare the constants in `solver/correlations.py` with the papers.
3. Repeat 22 of the 44 tests of Kim, Kim & Do. Section 10.2.1 of the guide lists the lowest and the
   highest load of each heat sink, and Section 10.2.2 says how to enter them.

## D. Does it match reality? (as long as it takes)

Measurements, or CFD, of a vertical plate-fin heat sink in still gas. There are none yet for

- anodised or painted sinks,
- fins much shorter or longer than 224 mm,
- helium, argon, or a pressure other than 1 atm.

Send the geometry, the emissivity, the heat load without the losses, the temperatures and their
uncertainty. One sink at four heat loads tells more than four sinks at one.

## Known weak points

- `kim_2003` was fitted to the 44 measurements that it is compared with, and it already contains
  the radiation of those bare sinks. The supplied inputs therefore switch radiation off. For an
  anodised sink it has to be on; the small part of bare metal then counts twice, and the
  temperature rise comes out about 7 % too low.
- The base plate has one temperature. A small component on a large, thin base gets hotter.
- The two outer faces of the fin array are treated like the walls of a channel.

Section 11 of the [theory guide](theory_guide.pdf) has the full list.
