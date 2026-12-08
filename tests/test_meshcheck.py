"""The checks must catch known-bad cases (run: python -m pytest tests)."""
import math
import os

import pytest
import trimesh
from conftest import cube

from printharness.meshcheck import check_part, overlap, snap_strain, sweep

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "examples", "slide_box", "out", "render")


def test_floating_sliver_is_rejected():
    two = trimesh.util.concatenate([cube((10, 10, 10)), cube((1, 1, 1), (20, 0, 0))])
    assert two.is_watertight
    with pytest.raises(ValueError, match="2 separate bodies"):
        check_part(two)
    check_part(cube((10, 10, 10)))


def test_empty_mesh_is_rejected():
    with pytest.raises(ValueError, match="empty"):
        check_part(trimesh.Trimesh())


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


def test_sweep_reports_a_block_it_cant_flex_past():
    # a block driven into a 100 mm wall: no amount of +X flex clears it
    wall = cube((100, 2, 10))
    moving = cube((4, 4, 10), (0, 10, 0))
    r = sweep(moving, wall, (0, -1, 0), travel=20, step=0.5, flex_axis=(1, 0, 0))
    assert r["hits"] and math.isinf(r["max_flex"][1])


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


def micro_step_box():
    """A 20 x 20 x 10 box with half its top raised 0.3 µm: the kind of
    CAD-tessellation step that makes SolidCraft's reconstruct refuse a mesh."""
    from printharness.meshcheck import manifold, to_trimesh
    import manifold3d as m3
    return to_trimesh(m3.Manifold.cube((20, 20, 10)) + m3.Manifold.cube((10, 20, 10.0003)))


def test_clean_mesh_removes_micro_steps():
    from printharness.meshcheck import clean_mesh
    raw = micro_step_box()
    assert raw.edges_unique_length.min() < 1e-3 and len(raw.faces) > 12
    out = clean_mesh(raw, 0.002)
    assert len(out.faces) == 12 and out.edges_unique_length.min() == pytest.approx(10)
    assert out.volume == pytest.approx(raw.volume, abs=0.1)   # 4000.06: the step's 0.3 µm x 200 mm^2


def test_deviation_measures_a_moved_surface():
    from printharness.meshcheck import deviation
    a = cube((20, 20, 10))
    assert deviation(a, a.copy())[0] == pytest.approx(0, abs=1e-9)
    b = cube((20, 20, 10.2))                 # top and bottom each 0.1 mm out
    assert deviation(a, b)[0] == pytest.approx(0.1, abs=1e-6)


def test_preview_png_writes_a_picture(tmp_path):
    from printharness.meshcheck import preview_png
    out = preview_png([(cube((20, 10, 5)), "tab:blue"), (cube((5, 5, 5), at=(0, 0, 10)), "tab:orange")],
                      str(tmp_path / "p.png"))
    assert os.path.getsize(out) > 5000
