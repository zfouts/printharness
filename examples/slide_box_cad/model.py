"""The slide box as a real CAD model: builds slide_box.sc, the source of
truth, with its parameters and timeline. Open it in SolidCraft to see or
change the model; build.py exports and checks whatever it holds.

    python examples/slide_box_cad/model.py            # writes slide_box.sc
    python examples/slide_box_cad/model.py --force    # replace a hand-edited one (archived first)
"""
import math
import os
import sys

from shapely.geometry import box as rect

from printharness import solidcraft as scd
from printharness.solidcraft import params, step

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN = os.path.join(HERE, "slide_box.sc")

# Outside size, wall, lid and fit, in mm. The groove sits g_top below the rim.
P = dict(L=60, W=80, H=30, wall=2.4, lid_t=2, clear=0.25, groove=1.2, g_top=1.2, r=4)


def commands():
    sk = lambda name, offset=None: step("sketch.create", plane="XY", name=name,
                                        **({"offset": offset} if offset else {}))
    two = lambda p0, p1: step("sketch.rectangle.two_point", p0=p0, p1=p1)
    done = step("sketch.finish")
    return params(**{k: f"{v} mm" for k, v in P.items()},
                  g_z="H - g_top - lid_t - 2*clear") + [
        # the box: rounded block, pocket, the two grooves, and the open end
        sk("Outline"), step("sketch.rectangle.rounded", p0=[0, 0], p1=["L", "W"], radius="r"), done,
        step("solid.extrude", distance="H", name="Block", body_name="Box"),
        sk("PocketSk", "wall"), two(["wall", "wall"], ["L - wall", "W - wall"]), done,
        step("solid.extrude", distance="H", operation="cut", name="Pocket"),
        sk("GrooveSk", "g_z"), two(["wall - groove", "wall"], ["L - wall + groove", "W + 1 mm"]), done,
        step("solid.extrude", distance="lid_t + 2*clear", operation="cut", name="Grooves"),
        sk("MouthSk", "g_z"), two(["wall", "W - wall - 1 mm"], ["L - wall", "W + 1 mm"]), done,
        step("solid.extrude", distance="H", operation="cut", name="Mouth"),
        # the lid, seated in the grooves, with a finger notch near the open end
        sk("LidSk", "g_z + clear"),
        two(["wall - groove + clear", "wall + clear"], ["L - wall + groove - clear", "W"]), done,
        step("solid.extrude", distance="lid_t", operation="new", name="LidPlate", body_name="Lid"),
        step("solid.cylinder", radius="6 mm", height="1 mm", operation="cut", targets=["Lid"],
             base=["L/2", "W + clear - 6 mm", "g_z + clear + lid_t - 0.8 mm"], name="Notch"),
    ]


def expected():
    """Volumes worked out independently of the CAD model: shapely slabs for
    the box, plain geometry for the lid."""
    L, W, H, w, t, c, g, gt, r = (P[k] for k in ("L", "W", "H", "wall", "lid_t", "clear",
                                                 "groove", "g_top", "r"))
    gz = H - gt - t - 2 * c
    outline = rect(r, r, L - r, W - r).buffer(r, quad_segs=2048)
    pocket = rect(w, w, L - w, W - w)
    groove = rect(w - g, w, L - w + g, W + 1)
    mouth = rect(w, W - w - 1, L - w, W + 1)
    box = (outline.area * w + outline.difference(pocket).area * (gz - w)
           + outline.difference(pocket.union(groove).union(mouth)).area * (t + 2 * c)
           + outline.difference(pocket.union(mouth)).area * (H - gz - t - 2 * c))
    lw, ll = L - 2 * w + 2 * g - 2 * c, W - w - c
    d = 6 - c                                      # the notch circle runs 0.25 mm off the end
    notch = math.pi * 36 - (36 * math.acos(d / 6) - d * math.sqrt(36 - d * d))
    return {"Box": box, "Lid": lw * ll * t - notch * 0.8, "g_z": gz}


def main(force=False):
    e = expected()
    with scd.session(allow=[HERE]) as d:
        scd.run(d, commands())
        scd.expect(d, "Box", volume=e["Box"], bbox=((0, 0, 0), (P["L"], P["W"], P["H"])), faces=22)
        scd.expect(d, "Lid", volume=e["Lid"], faces=8)
        scd.print_faces(d, {"Box": (P["L"] / 2, P["W"] / 2, 0),
                            "Lid": (P["L"] / 2, P["W"] / 2, e["g_z"] + P["clear"])})
        print(scd.measure(d))
        print("saved", scd.save(d, DESIGN, force=force))


if __name__ == "__main__":
    main(force="--force" in sys.argv)
