---
name: designing-3d-prints
description: Use when designing, modelling, fixing or checking a part for FDM 3D printing (bracket, hook, mount, enclosure, box, clip, sign, multi-part or multi-colour print), turning a supplied STL/3MF into something editable or print-ready, or when the user wants a print-ready 3MF, slice estimate, fit/strength check or product render.
---

# Designing 3D prints with printharness

## Overview
`printharness` is a Python package that does the fiddly parts of a print job, with checks built in: exports that must be one watertight body, a project 3MF writer that refuses parts off the bed, a slice check that fails if any plate didn't slice, and renders that can't run two Blenders at once. **Use it instead of hand-rolling manifold3d, 3MF XML or raw OrcaSlicer/Blender calls.** API cheat sheet: `reference.md` in this skill's folder.

## Setup (first, every time)
1. Find it: `.venv/bin/python -c "import printharness, sys; print(printharness.__version__)"`.
2. Missing? Make the venv and install: `python3 -m venv .venv && .venv/bin/pip install "printharness[solidcraft] @ git+https://github.com/zfouts/printharness"`. Use the `solidcraft` extra for CAD models; leave it off for OpenSCAD-only work.
3. Apps: OpenSCAD, OrcaSlicer, Blender and ffmpeg are found at their macOS paths or on PATH. Set the `OPENSCAD`, `ORCASLICER`, `BLENDER` or `FFMPEG` env vars if one is elsewhere. Check before you depend on one; if it's missing, say which steps you'll skip.
4. No `CLAUDE.md` in the designs folder? Offer to install the workspace rules from `templates/CLAUDE.md` in the printharness repo. Until then, follow the rules below.

## The job, in order
| Step | Use |
|---|---|
| Pin down the numbers: sizes, load, material, printer, fit clearances. Missing ones get a stated default and a small fit-test part. | — |
| Model. Mechanical parts: a SolidCraft `.sc` (`solidcraft.session/run/expect/print_faces/save`). Lettering, lattices: OpenSCAD with a `part` selector, or manifold3d. A supplied mesh: `solidcraft.import_mesh`. | `solidcraft`, `openscad.export`, `flat_sign` |
| Export each part in print pose, one checked watertight body. | `solidcraft.export_parts`, `openscad.export` |
| Fit: no overlaps; slide or snap parts swept along their path. | `solidcraft.assert_clear/clearance/thin_walls`, `meshcheck.overlap/sweep/snap_strain/section_plot` |
| Strength of load-bearing parts. Pass the plain design load: `check` applies the ×2.5 bump and the across-layer derate itself. | `strength.cantilever/simply_supported/check` |
| Project 3MF with settings baked per object. | `project3mf.Placed/Part/write_project` |
| Slice; record grams and time. The default profile is a generic 256 mm CoreXY with PLA, close enough for a P1S/X1-class estimate. Pass complete profile JSONs (`--machine/--process/--filament`) for exact numbers. | `slicecheck.check` |
| Renders. | `render.still/stills/turntable` |
| README: plates, parts, mechanism, assumptions, first-print checks, strength numbers. | — |

## Rules that matter most
- **Print flat, no supports.** Split into flat-printing parts joined by snaps, slides, pins or dovetails. Orient so loads bend along the layers. Across layers is about 15 MPa for PLA; `strength.check` already derates for it.
- **No undercuts at the bed.** Never round or chamfer a bed-touching edge; flare it out onto the plate (~2 mm) instead. Round top edges only.
- **Parametric:** every dimension worth tuning is a named parameter.
- **Say it before you build it** if the request fights physics. Give the numbers.
- **Prove each checker on a known-bad case** before trusting a clean pass.
- Offset or minkowski rounding erases anything thinner than 2r. Add thin snap prongs and barbs after the rounding.
- Feed `write_project` the indexed meshes the exporters return, not STLs reloaded from disk.

## Done means
Every part is one watertight body. `assert_clear`/`overlap` shows zero overlap. Sweeps are clean with snap strain ≤ 1–2 %. Strength meets its safety factor. `write_project` passed and `slicecheck.check` sliced every plate. The README records the real numbers. Anything skipped is listed as skipped.
