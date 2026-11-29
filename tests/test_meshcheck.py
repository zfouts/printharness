"""The checks must catch known-bad cases (run: python -m pytest tests)."""
import os

import pytest
import trimesh

from printharness.meshcheck import check_part, overlap, snap_strain, sweep

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "examples", "slide_box", "out", "render")


def cube(size, at=(0, 0, 0)):
    m = trimesh.creation.box(extents=size)
    m.apply_translation(at)
    return m


def test_floating_sliver_is_rejected():
    two = trimesh.util.concatenate([cube((10, 10, 10)), cube((1, 1, 1), (20, 0, 0))])
    assert two.is_watertight
    with pytest.raises(ValueError, match="2 separate bodies"):
        check_part(two)
    check_part(cube((10, 10, 10)))


def test_overlap():
    assert overlap(cube((10, 10, 10)), cube((10, 10, 10), (20, 0, 0))) == 0
    assert overlap(cube((10, 10, 10)), cube((10, 10, 10), (5, 0, 0))) == pytest.approx(500, rel=1e-3)


def test_sweep_and_flex():
    # a block that must lift 1 mm sideways to slide past a 1 mm step
    wall = cube((10, 40, 10), (0, 0, 0))
    step = cube((2, 2, 10), (6, 0, 0))            # sticks out 1 mm past the wall face at x=5
    fixed = trimesh.util.concatenate([wall, step])
    moving = cube((4, 4, 10), (7, 10, 0))          # x 5..9: clear of the wall, hits the step
    r = sweep(moving, step, (0, -1, 0), travel=20, step=0.5, flex_axis=(1, 0, 0))
    assert r["hits"]
    assert r["max_flex"][1] == pytest.approx(2.0, abs=0.05)
    assert not sweep(moving, step, (0, 1, 0), travel=20)["hits"]


@pytest.mark.skipif(not os.path.exists(os.path.join(OUT, "lid.stl")),
                    reason="run examples/slide_box/build.py first")
def test_slide_box_only_slides_out_the_open_end():
    box = trimesh.load(os.path.join(OUT, "box.stl"))
    lid = trimesh.load(os.path.join(OUT, "lid.stl"))
    assert overlap(lid, box) < 0.01
    assert not sweep(lid, box, (0, 1, 0), travel=90, step=1)["hits"]      # open end
    assert sweep(lid, box, (0, -1, 0), travel=10, step=1)["hits"]         # closed end
    assert sweep(lid, box, (0, 0, 1), travel=10, step=1)["hits"]          # held by the grooves


def test_snap_strain():
    assert snap_strain(1.0, 0.7, 13) == pytest.approx(0.00621, rel=1e-2)
