"""The whole pipeline from the CAD model: open slide_box.sc, check it on the
exact B-rep, export print-pose parts, write the project 3MF, slice, render.

    python examples/slide_box_cad/build.py                          # everything
    python examples/slide_box_cad/build.py --no-render --no-slice
    python examples/slide_box_cad/build.py --param clear="0.3 mm"   # another fit, same model

Builds slide_box.sc with model.py first if it isn't there. Writes out/ and
renders/ next to this file.
"""
import os
import sys

import trimesh

from printharness import solidcraft as scd
from printharness.meshcheck import check_part, section_plot, sweep
from printharness.project3mf import Placed, write_project

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN = os.path.join(HERE, "slide_box.sc")
OUT = os.path.join(HERE, "out")
REN = os.path.join(HERE, "renders")
SOLID = {"wall_loops": "4"}


def main(render=True, slice_it=True, overrides=None):
    if not os.path.exists(DESIGN):
        sys.path.insert(0, HERE)
        import model
        model.main()

    with scd.session(DESIGN, params=overrides, allow=[HERE]) as d:
        # 1. the model itself: every feature rebuilds, nothing overlaps, the fit is the fit
        assert not [p for p in scd.timeline_problems(d) if p[1].startswith("error")]
        scd.assert_clear(d)
        gap = scd.clearance(d, "Lid", "Box")
        print(f"lid to box clearance: {gap:.3f} mm (exact)")
        # the open end's rounded corners meet the grooves: about 0.65 mm there
        print("thinnest walls:", {b: round(t, 2) for b, t in scd.thin_walls(d, 0.6).items()})

        # 2. print-pose parts (laid on their print faces) and assembled meshes
        parts = scd.export_parts(d, OUT)
        asm = scd.export_assembled(d, f"{OUT}/render")
        scd.export_step(d, f"{OUT}/slide_box.step")

    # 3. moving fit, on the meshes: slides out the open end, held everywhere else
    b, l = (check_part(trimesh.load(asm[n]), n) for n in ("Box", "Lid"))
    s = sweep(l, b, (0, 1, 0), travel=90, step=1.0)
    print("slide-out collisions:", s["hits"] or "none")
    assert sweep(l, b, (0, -1, 0), travel=10, step=1.0)["hits"], "closed end didn't block"
    assert sweep(l, b, (0, 0, 1), travel=10, step=1.0)["hits"], "grooves didn't hold the lid"
    section_plot([(b, "tab:gray"), (l, "tab:blue")], f"{OUT}/section.png", axis="y",
                 title="slide box (CAD): lid in its grooves")

    # 4. print-ready project 3MF, then prove it slices
    path = f"{OUT}/slide_box.3mf"
    write_project(path, "slide_box", [("1 box + lid", [
        Placed("box", parts["Box"], (90, 128), SOLID),
        Placed("lid", parts["Lid"], (180, 128), SOLID)])])
    print("wrote", path)
    if slice_it:
        from printharness.slicecheck import check
        for plate, (grams, t, _) in check(path).items():
            print(f"sliced {plate}: {grams} g, {t}")

    # 5. renders (serial)
    if render:
        from printharness.render import obj, scene, stills
        spec = scene([obj(asm["Box"], (0.08, 0.16, 0.30)),
                      obj(asm["Lid"], (0.55, 0.66, 0.80), offset=(0, 40, 0))])
        stills(spec, {f"{REN}/slide_box.png": (-55, 28)})
        print("renders in", REN)


def _overrides(argv):
    out = {}
    for i, a in enumerate(argv):
        if a == "--param":
            k, v = argv[i + 1].split("=", 1)
            out[k] = v
    return out


if __name__ == "__main__":
    main(render="--no-render" not in sys.argv, slice_it="--no-slice" not in sys.argv,
         overrides=_overrides(sys.argv))
