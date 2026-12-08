"""The whole pipeline on a tiny model: export, check, sweep, section, 3MF,
slice, render.

    python examples/slide_box/build.py            # everything
    python examples/slide_box/build.py --no-render --no-slice

Writes out/ (STLs, 3MF, section plot) and renders/ next to this file.
"""
import os
import sys

import trimesh

from printharness.meshcheck import check_part, overlap, section_plot, sweep
from printharness.openscad import export, run
from printharness.project3mf import Placed, write_project
from printharness.render import obj, scene, stills, turntable
from printharness.slicecheck import check

HERE = os.path.dirname(os.path.abspath(__file__))
SCAD = os.path.join(HERE, "slide_box.scad")
OUT = os.path.join(HERE, "out")
REN = os.path.join(HERE, "renders")
SOLID = {"wall_loops": "4"}


def main(render=True, slice_it=True):
    # 1. print-pose parts, each one watertight body
    box = export(SCAD, f"{OUT}/slide_box.stl", part="box")
    lid = export(SCAD, f"{OUT}/slide_box_lid.stl", part="lid")

    # 2. assembled parts for fit checks and renders (the lid in its seat)
    os.makedirs(f"{OUT}/render", exist_ok=True)
    asm_box, asm_lid = f"{OUT}/render/box.stl", f"{OUT}/render/lid.stl"
    run(SCAD, asm_box, {"part": "box"})
    run(SCAD, asm_lid, {"part": "lid_seated"})
    b, l = (check_part(trimesh.load(p), n) for p, n in ((asm_box, "box"), (asm_lid, "lid")))

    # 3. fit: no collision seated, and a clean slide out of the open end
    print(f"lid vs box overlap: {overlap(l, b):.3f} mm^3")
    s = sweep(l, b, (0, 1, 0), travel=90, step=1.0)
    print("slide-out collisions:", s["hits"] or "none")
    # prove the checker: the closed end and the grooves must block the lid
    assert sweep(l, b, (0, -1, 0), travel=10, step=1.0)["hits"], "closed end didn't block"
    assert sweep(l, b, (0, 0, 1), travel=10, step=1.0)["hits"], "grooves didn't hold the lid"
    section_plot([(b, "tab:gray"), (l, "tab:blue")], f"{OUT}/section.png", axis="y",
                 title="slide box: lid in its grooves")

    # 4. print-ready project 3MF, then prove it slices
    path = f"{OUT}/slide_box.3mf"
    write_project(path, "slide_box", [("1 box + lid", [
        Placed("box", box, (90, 128), SOLID), Placed("lid", lid, (180, 128), SOLID)])])
    if slice_it:
        for plate, (grams, t, _) in check(path).items():
            print(f"sliced {plate}: {grams} g, {t}")

    # 5. renders (serial)
    if render:
        spec = scene([obj(asm_box, (0.08, 0.16, 0.30)),
                      obj(asm_lid, (0.55, 0.66, 0.80), offset=(0, 40, 0))])
        stills(spec, {f"{REN}/slide_box.png": (-55, 28)})
        turntable(spec, f"{REN}/slide_box.gif", frames=24, frames_dir=f"{OUT}/frames",
                  progress=None)
        print("renders in", REN)


if __name__ == "__main__":
    main(render="--no-render" not in sys.argv, slice_it="--no-slice" not in sys.argv)
