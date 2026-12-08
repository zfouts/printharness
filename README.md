# printharness

Scaffolding for designing 3D prints with Claude Code: parametric models in
(real CAD models in SolidCraft, or OpenSCAD and manifold3d), print-ready
project 3MFs, verification and product renders out.

![slide box example](examples/slide_box/renders/slide_box.png)

It's three things:

1. **`templates/CLAUDE.md`**: the working rules for a designs folder. It covers
   the folder layout, design rules (print flat, orient for strength, parametric
   with fit tests), a verification checklist, output formats, renders and
   READMEs, and gotchas.
2. **The `printharness` package**: the helpers those rules call for.
3. **A Claude Code plugin** with the `designing-3d-prints` skill. It teaches
   Claude to find or install the package and run a print job through it:
   model, export, check fit and strength, write the 3MF, slice and render.

## Install the Claude Code plugin

```
/plugin marketplace add zfouts/printharness
/plugin install printharness@printharness
```

Then ask for a print ("a wall hook for a 20 mm rod that holds 2 kg, PETG").
The skill sets up `.venv` with printharness in your designs folder if it
isn't there. The app requirements are under Setup below.

| Module | What it does |
|---|---|
| `solidcraft` | Real CAD models: build or open a SolidCraft `.sc` design headless, or turn a supplied STL/3MF into editable solids (`import_mesh`), check it on the exact B-rep (overlaps, clearances, thin walls, expected volumes), export each body laid on its print face |
| `openscad` | Export parts from a `.scad` (`--backend=manifold`), each checked to be one watertight body; OpenSCAD warnings are raised, not swallowed |
| `meshcheck` | Watertight and body count, collisions, insertion sweeps with snap flex, snap strain, section plots; cleaning sliver edges, surface deviation between two meshes, quick matplotlib previews |
| `project3mf` | Multi-plate Bambu Studio / OrcaSlicer project 3MF with per-object settings baked in, multi-part objects with a filament per part, and checks on every mesh and plate |
| `slicecheck` | Slice a 3MF with the OrcaSlicer CLI (throwaway config): fails unless every plate slices; grams and time per plate |
| `render` | Blender (Cycles) studio stills and slow turntable GIFs; one Blender at a time, enforced by a lock |
| `flat_sign` | 2D artwork and lettering to face-down multi-colour signs (shapely and manifold3d) |
| `strength` | Beam stresses, Bambu datasheet strengths along and across the layers, safety-factor checks |

## Setup

You need Python 3.10+ and these apps:

- [SolidCraft](https://github.com/tangency-labs/solidcraft), optional: the
  `solidcraft` extra's Python client uses an installed SolidCraft of the same
  minor version or newer, or downloads its CLI once (about 130 MB). Install
  the app to open and edit the `.sc` models.
- [OpenSCAD](https://openscad.org) (a recent build with the manifold backend)
- [Blender](https://www.blender.org) 4.0 or newer (4.1+ adds smooth shading by angle)
- [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer)
- ffmpeg

```sh
git clone <this repo> printharness
cd your-designs-folder
python3 -m venv .venv
.venv/bin/pip install -e "../printharness[solidcraft]"   # add ",cad" for build123d
cp ../printharness/templates/CLAUDE.md CLAUDE.md  # then edit to taste
```

The app paths default to the macOS install locations. Point them elsewhere with
the `OPENSCAD`, `BLENDER`, `ORCASLICER` and `FFMPEG` environment variables,
and SolidCraft's with `SOLIDCRAFT_CLI`.

## Example

`examples/slide_box/` is a box with a sliding lid that runs the whole
pipeline:

```sh
.venv/bin/python examples/slide_box/build.py               # about 1.5 min with renders
.venv/bin/python examples/slide_box/build.py --no-render --no-slice
```

Here's what it does:

1. Exports the box and lid in print pose, each checked to be a single
   watertight body.
2. Checks the seated lid doesn't collide with the box.
3. Sweeps the lid out of the open end: no collisions. Then proves the
   checker: the closed end and the grooves must block it.
4. Writes a section plot.
5. Writes a one-plate project 3MF with 4 walls baked in.
6. Slices it with the OrcaSlicer CLI and insists every plate sliced.
7. Renders a still and a 24-frame turntable GIF.

```python
from printharness.openscad import export
from printharness.meshcheck import overlap, sweep
from printharness.project3mf import Placed, write_project
from printharness.slicecheck import check
from printharness.render import obj, scene, still, turntable

box = export("box.scad", "out/box.stl", part="box")
write_project("out/box.3mf", "box", [("1 box", [Placed("box", box, (128, 128), {"wall_loops": "4"})])])
print(check("out/box.3mf"))
still(scene([obj("out/box.stl", (0.08, 0.16, 0.30))]), "renders/box.png", view=(-55, 28))
```

### The same box as a CAD model

`examples/slide_box_cad/` builds the box in SolidCraft. `model.py` writes
`slide_box.sc`, with its parameters and timeline; open it in the app to look
at or change the model. `build.py` opens it and:

1. Checks every feature rebuilds, nothing overlaps, the lid's real clearance
   (0.250 mm, measured on the exact faces) and the thinnest walls.
2. Exports the box and lid laid on their print faces, plus the assembled
   meshes and a STEP file.
3. Sweeps the lid out, writes the section plot and the 3MF, slices and renders
   as above.

```sh
.venv/bin/python examples/slide_box_cad/model.py      # about 5 s
.venv/bin/python examples/slide_box_cad/build.py --no-render --param clear="0.3 mm"
```

```python
from printharness import solidcraft as scd

with scd.session("slide_box.sc", params={"clear": "0.3 mm"}) as d:
    scd.assert_clear(d)
    print(scd.clearance(d, "Lid", "Box"))     # 0.3
    parts = scd.export_parts(d, "out")         # {"Box": mesh, "Lid": mesh}, lying on the bed
```

## Tests

```sh
.venv/bin/python -m pytest -q tests
```

The tests check that the checks catch known-bad cases: a floating sliver, an
overlap, a snap that has to flex or can't clear at all, a lid pushed the wrong
way, parts off the bed or too close, a missing plate in a slice, an OpenSCAD
warning, a Blender run that writes nothing, two Blenders at once, a CAD cut
that missed, overlapping or too-close bodies, a thin wall, a body with no print
face, and a hand-edited `.sc` about to be overwritten. The
OpenSCAD, OrcaSlicer and Blender wrappers are tested against stand-in apps, so
the suite runs anywhere; the SolidCraft tests drive a real headless SolidCraft
and skip when it can't start.

## Notes

- **Renders run one Blender at a time.** Parallel Blenders can lock up a
  machine, so every render takes a lock file first (`$TMPDIR/printharness-blender.lock`,
  or `PRINTHARNESS_BLENDER_LOCK`) and later ones wait their turn.
- **Slice estimates are approximate.** `slicecheck` uses a scratch profile
  (0.2 mm layers, 256 mm bed, PLA). Pass `--machine`, `--process` and
  `--filament` with complete (non-inheriting) profile JSONs for your printer's
  real numbers.
- **Strengths start from datasheet values.** `strength` uses Bambu Lab's
  published tensile strengths, from ideal test bars. Real parts come in lower
  across the layers, so checks scale across-layer strength by `ACROSS_DERATE`
  (15/35: PLA's 35 MPa becomes the house rule's 15). Pass `across_derate=1.0`
  for the raw datasheet number.
- **Fonts.** The fonts in `printharness/fonts/` are under the SIL Open Font
  License; the license files are included.
