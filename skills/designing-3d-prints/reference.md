# printharness API cheat sheet

Each module's docstring has the details: `.venv/bin/python -c "import printharness.<module> as m; help(m)"`.

## A whole job (OpenSCAD source)

```python
import os
from printharness.openscad import export
from printharness.meshcheck import overlap, sweep, section_plot
from printharness.strength import cantilever, check
from printharness.project3mf import Placed, write_project
from printharness.slicecheck import check as slice_check
from printharness.render import obj, scene, stills, turntable

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = f"{HERE}/out"
SCAD = f"{HERE}/hook.scad"         # has `part = "all";` and an
                                   # `else assert(false, str("unknown part: ", part));` branch

hook = export(SCAD, f"{OUT}/hook.stl", part="hook")            # print pose, checked: 1 watertight body
asm = export(SCAD, f"{OUT}/render/hook.stl", part="hook_assembled")
rod = export(SCAD, f"{OUT}/render/rod.stl", part="rod")
assert overlap(asm, rod) == 0                                   # seated rod doesn't collide

s = cantilever(force=2 * 9.81, length=25, width=20, thickness=6)    # N, mm -> MPa
check("hook arm", s, "PETG HF", across_layers=False, need=2)        # x2.5 bump; raises if weak

write_project(f"{OUT}/hook.3mf", "hook", [
    ("1 hooks", [Placed("hook", hook, (90, 128), {"wall_loops": "4", "sparse_infill_density": "30%"}),
                 Placed("hook 2", hook, (170, 128), {"wall_loops": "4"})]),
])
for plate, (grams, time, supports) in slice_check(f"{OUT}/hook.3mf").items():
    print(plate, grams, "g", time)                              # put these in the README

spec = scene([obj(f"{OUT}/render/hook.stl", (0.1, 0.2, 0.35)),
              obj(f"{OUT}/render/rod.stl", (0.55, 0.4, 0.25))])
stills(spec, {f"{HERE}/renders/hero.png": (-55, 25), f"{HERE}/renders/side.png": (0, 5)})
turntable(spec, f"{HERE}/renders/spin.gif", frames=72)
```

## solidcraft (CAD models; extra `[solidcraft]`)

```python
from printharness import solidcraft as scd
from printharness.solidcraft import params, step

with scd.session(allow=[HERE]) as d:                       # build once, save the .sc
    scd.run(d, params(L="60 mm", T="6 mm") + [
        step("sketch.create", plane="XY", name="Base"),
        step("sketch.rectangle.rounded", p0=[0, 0], p1=["L", "40 mm"], radius="4 mm"),
        step("sketch.finish"),
        step("solid.extrude", distance="T", name="Plate", body_name="Plate")])
    scd.expect(d, "Plate", volume=..., faces=...)          # your number, worked out by hand
    scd.print_faces(d, {"Plate": (30, 20, 0)})             # a point on the bed face
    scd.save(d, f"{HERE}/plate.sc")

with scd.session(f"{HERE}/plate.sc", params={"L": "80 mm"}, allow=[HERE]) as d:
    scd.assert_clear(d); scd.thin_walls(d, 0.8)
    gap = scd.clearance(d, "Lid", "Box")                   # exact, mm
    parts = scd.export_parts(d, OUT)                       # {body: mesh}, laid on print faces
    asm = scd.export_assembled(d, f"{OUT}/render")         # {body: stl path}
```

- Look up command ids: `.venv/bin/solidcraft commands --id solid.hole`. The modelling guide is `.venv/bin/solidcraft skill solidcraft-modeling reference.md`. Never list every command (over 100 KB).
- `run()` is all-or-nothing and names the failed step. A cut that misses still "succeeds", so check with `expect()`.
- Change sizes on the saved `.sc` (`session(path, params=...)`), not by replaying the script: edge and face picks are coordinates.
- `save()` refuses a `.sc` that someone edited in the app since; `force=True` archives it first.
- A supplied mesh: `scd.split_mesh(path)` to see its shells, then `scd.import_mesh(d, path, f"{HERE}/src", names=[...])`. It returns a report; put that in the README.

## Module index

| Module | Calls |
|---|---|
| `openscad` | `export(scad, stl, part=, defines=, bodies=1, strict=False)` returns the indexed mesh; `run()` |
| `meshcheck` | `check_part(mesh, name, bodies=1)`, `overlap(a, b)` (mm³), `sweep(moving, fixed, direction, travel, step, flex_axis=)` (`max_flex` is `inf` if it can't clear), `snap_strain(t, deflection, length)`, `section_plot(...)`, `clean_mesh`, `deviation`, `preview_png` |
| `project3mf` | `Placed(name, mesh or [Part(name, mesh, filament)], xy, settings, filament=, bodies=1)`, `write_project(path, title, plates, bed=(256, 256), margin=8, height=256)`. It checks watertightness, the bed margin, 2 mm spacing and height |
| `slicecheck` | `check(path, machine=, process=, filament=)` returns `{plate: (g, time, supports)}`; CLI `python -m printharness.slicecheck x.3mf --machine m.json ...` (complete, non-inheriting profiles) |
| `strength` | `cantilever`, `simply_supported`, `tension`, `check(name, stress, material, across_layers, need)`, `MATERIALS` (PLA, PLA-CF, PETG HF, PETG Basic, PETG-CF, ABS, ASA), `BUMP` = 2.5, `ACROSS_DERATE` |
| `render` | `obj(stl, color, offset=, frame="print")`, `scene([...])`, `still`, `stills(spec, {out: view})`, `turntable`, `gif`. Azimuth 0 = +X. Keep parts darker than the white floor |
| `flat_sign` | `text_outline(text, font, size)` (bundled Lobster and Unifraktur fonts), `sign_solids`, `print_pose`, `export_3mf(path, name, [(part, manifold, filament)])` for multi-colour face-down signs |

## Settings keys for `Placed(..., settings)`

These are Orca/Bambu per-object keys, as strings: `wall_loops`, `sparse_infill_density` (`"15%"`), `sparse_infill_pattern` (`"gyroid"`), `enable_support` (`"0"`/`"1"`), `brim_type` (`"no_brim"`, `"outer_only"`), `brim_width`.
