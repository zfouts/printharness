"""The whole pipeline on a tiny model: export, check, sweep, section, 3MF,
slice, render.

    python examples/slide_box/build.py            # everything
    python examples/slide_box/build.py --no-render

Writes out/ (STLs, 3MF, section plot) and renders/ next to this file.
"""
import os
import sys

import trimesh

from printharness.meshcheck import check_part, overlap, section_plot, sweep
from printharness.openscad import export, run
from printharness.project3mf import Placed, write_project
from printharness.render import obj, scene, still, turntable
from printharness.slicecheck import slice_project

HERE = os.path.dirname(os.path.abspath(__file__))
SCAD = os.path.join(HERE, "slide_box.scad")
OUT = os.path.join(HERE, "out")
REN = os.path.join(HERE, "renders")
SOLID = {"wall_loops": "4"}


def main(render=True):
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
    section_plot([(b, "tab:gray"), (l, "tab:blue")], f"{OUT}/section.png", axis="y",
                 title="slide box: lid in its grooves")

    # 4. print-ready project 3MF, then prove it slices
    path = f"{OUT}/slide_box.3mf"
    write_project(path, "slide_box", [("1 box + lid", [
        Placed("box", box, (90, 128), SOLID), Placed("lid", lid, (180, 128), SOLID)])])
    code, res = slice_project(path)
    print(f"slice: exit {code}", res)

    # 5. renders (serial)
    if render:
        spec = scene([obj(asm_box, (0.08, 0.16, 0.30)),
                      obj(asm_lid, (0.55, 0.66, 0.80), offset=(0, 40, 0))])
        still(spec, f"{REN}/slide_box.png", view=(-55, 28))
        turntable(spec, f"{REN}/slide_box.gif", frames=24, frames_dir=f"{OUT}/frames",
                  progress=None)
        print("renders in", REN)


if __name__ == "__main__":
    main(render="--no-render" not in sys.argv)
