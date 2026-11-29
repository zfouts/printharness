# printharness

Scaffolding for designing 3D prints with Claude Code: parametric models in,
print-ready project 3MFs, verification and product renders out.

![slide box example](examples/slide_box/renders/slide_box.png)

It's two things:

1. **`templates/CLAUDE.md`**: the working rules for a designs folder. It covers
   the folder layout, design rules (print flat, orient for strength, parametric
   with fit tests), a verification checklist, output formats, renders and
   READMEs, and gotchas.
2. **The `printharness` package**: the helpers those rules call for.

| Module | What it does |
|---|---|
| `openscad` | Export parts from a `.scad` (`--backend=manifold`), each checked to be one watertight body |
| `meshcheck` | Watertight and body count, collisions, insertion sweeps with snap flex, snap strain, section plots |
| `project3mf` | Multi-plate Bambu Studio / OrcaSlicer project 3MF with per-object settings baked in |
| `slicecheck` | Slice a 3MF with the OrcaSlicer CLI (throwaway config): exit code, grams and time per plate |
| `render` | Blender (Cycles) studio stills and slow turntable GIFs, run serially |
| `flat_sign` | 2D artwork to face-down multi-colour signs (shapely and manifold3d) |

## Setup

You need Python 3.10+ and these apps:

- [OpenSCAD](https://openscad.org) (a recent build with the manifold backend)
- [Blender](https://www.blender.org)
- [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer)
- ffmpeg

```sh
git clone <this repo> printharness
cd your-designs-folder
python3 -m venv .venv
.venv/bin/pip install -e ../printharness          # add "[cad]" for build123d / STEP
cp ../printharness/templates/CLAUDE.md CLAUDE.md  # then edit to taste
```

The app paths default to the macOS install locations. Point them elsewhere with
the `OPENSCAD`, `BLENDER`, `ORCASLICER` and `FFMPEG` environment variables.

## Example

`examples/slide_box/` is a box with a sliding lid that runs the whole
pipeline:

```sh
.venv/bin/python examples/slide_box/build.py               # about 1.5 min with renders
.venv/bin/python examples/slide_box/build.py --no-render
```

Here's what it does:

1. Exports the box and lid in print pose, each checked to be a single
   watertight body.
2. Checks the seated lid doesn't collide with the box.
3. Sweeps the lid out of the open end: no collisions.
4. Writes a section plot.
5. Writes a one-plate project 3MF with 4 walls baked in.
6. Slices it with the OrcaSlicer CLI.
7. Renders a still and a 24-frame turntable GIF.

```python
from printharness.openscad import export
from printharness.meshcheck import overlap, sweep
from printharness.project3mf import Placed, write_project
from printharness.slicecheck import slice_project
from printharness.render import obj, scene, still, turntable

box = export("box.scad", "out/box.stl", part="box")
write_project("out/box.3mf", "box", [("1 box", [Placed("box", box, (128, 128), {"wall_loops": "4"})])])
print(slice_project("out/box.3mf"))
still(scene([obj("out/box.stl", (0.08, 0.16, 0.30))]), "renders/box.png", view=(-55, 28))
```

## Tests

```sh
.venv/bin/python -m pytest -q tests
```

The tests check that the checks catch known-bad cases: a floating sliver, an
overlap, a snap that has to flex, and a lid pushed the wrong way.

## Notes

- **Renders run one Blender at a time.** Parallel Blenders can lock up a
  machine.
- **Slice estimates are approximate.** `slicecheck` uses a scratch profile
  (0.2 mm layers, 256 mm bed, PLA). Your printer's real profile will give
  somewhat different times.
- **Fonts.** The fonts in `fonts/` are under the SIL Open Font License; the
  license files are included.
