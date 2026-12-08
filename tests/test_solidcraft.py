"""The SolidCraft wrapper's checks must catch known-bad cases. These drive a
real headless SolidCraft; they skip when the client isn't installed
(pip install 'printharness[solidcraft]')."""
import os

import numpy as np
import pytest
import trimesh
from conftest import cube

from printharness import solidcraft as scd
from printharness.project3mf import Placed, write_project
from printharness.solidcraft import step


def test_read_3mf_applies_component_and_item_transforms(tmp_path):
    a, b = cube((10, 20, 5)), cube((4, 4, 4))
    path = str(tmp_path / "p.3mf")
    write_project(path, "t", [("1", [Placed("a", a, (60, 60)), Placed("b", b, (150, 150))])])
    (_, ma), (_, mb) = scd.read_3mf(path)           # in build order; Bambu keeps names elsewhere
    assert ma.is_watertight and ma.volume == pytest.approx(1000, rel=1e-6)
    assert ma.bounds.mean(axis=0)[:2] == pytest.approx((60, 60))
    assert mb.bounds.mean(axis=0)[:2] == pytest.approx((150, 150))


@pytest.fixture(scope="module")
def sc():
    pytest.importorskip("solidcraft")
    try:
        with scd.session() as d:
            d.measure(summary=True)
    except Exception as e:                          # no CLI and no way to fetch it
        pytest.skip(f"SolidCraft didn't start: {e}")


def boxes(d, gap):
    """A 20 mm cube and a 10 mm cube `gap` mm to its +X (negative: overlapping)."""
    scd.run(d, [step("solid.box", length=20, width=20, height=20, corner=[0, 0, 0],
                     body_name="A", operation="new"),
                step("solid.box", length=10, width=10, height=10, corner=[20 + gap, 0, 0],
                     body_name="B", operation="new")])


def test_failed_step_is_named(sc):
    with scd.session() as d:
        boxes(d, 1)
        with pytest.raises(scd.SolidCraftError, match="solid.fillet"):
            scd.run(d, [step("solid.fillet", edges=[[500, 500, 500]], radius=1)])


def test_interference_and_clearance(sc):
    with scd.session() as d:
        boxes(d, -2)                                # 2 mm into A: 2 x 10 x 10 shared
        ((a, b, v),) = scd.interference(d)
        assert {a, b} == {"A", "B"} and v == pytest.approx(200, rel=1e-6)
        with pytest.raises(scd.SolidCraftError, match="overlap"):
            scd.assert_clear(d)
        assert scd.clearance(d, "A", "B") == 0
    with scd.session() as d:
        boxes(d, 0.3)
        scd.assert_clear(d)
        assert scd.clearance(d, "A", "B") == pytest.approx(0.3, abs=1e-9)


def test_expect_catches_a_cut_that_missed(sc):
    with scd.session() as d:
        boxes(d, 1)
        # a cut entirely off the part "succeeds" and changes nothing
        scd.run(d, [step("solid.box", length=5, width=5, height=5, corner=[100, 100, 100],
                         operation="cut", targets=["A"])])
        with pytest.raises(scd.SolidCraftError, match="volume"):
            scd.expect(d, "A", volume=8000 - 125)
        scd.expect(d, "A", volume=8000, bbox=((0, 0, 0), (20, 20, 20)), faces=6)


def test_thin_walls(sc):
    with scd.session() as d:
        scd.run(d, [step("solid.box", length=30, width=30, height=10, corner=[0, 0, 0],
                         body_name="Cup"),
                    step("solid.box", length=29.5, width=20, height=8, corner=[0, 5, 2],
                         operation="cut")])          # leaves a 0.5 mm end wall at x = 29.5..30
        with pytest.raises(scd.SolidCraftError, match="Cup: 0.50 mm"):
            scd.thin_walls(d, 0.8)
        assert scd.thin_walls(d, 0.4)["Cup"] == pytest.approx(0.5, abs=1e-3)


def test_export_parts_lays_each_body_on_its_print_face(sc, tmp_path):
    with scd.session(allow=[tmp_path]) as d:
        # a 10 x 20 x 40 block standing on end, to print lying on its 40 x 20 side
        scd.run(d, [step("solid.box", length=10, width=20, height=40, corner=[0, 0, 5],
                         body_name="Post")])
        with pytest.raises(scd.SolidCraftError, match="no print face"):
            scd.export_parts(d, str(tmp_path))
        scd.print_faces(d, {"Post": (0, 10, 25)})   # the -X side
        (mesh,) = scd.export_parts(d, str(tmp_path)).values()
        assert mesh.bounds[0][2] == pytest.approx(0, abs=1e-6)
        assert sorted(np.ptp(mesh.bounds, axis=0)) == pytest.approx([10, 20, 40], abs=1e-3)
        assert np.ptp(mesh.bounds[:, 2]) == pytest.approx(10, abs=1e-3)   # lying down
        assert os.path.exists(tmp_path / "post.stl")
        (path,) = scd.export_assembled(d, str(tmp_path / "asm")).values()
        assert trimesh.load(path).bounds[0][2] == pytest.approx(5, abs=1e-6)


def test_save_refuses_to_overwrite_a_hand_edited_design(sc, tmp_path):
    path = str(tmp_path / "part.sc")
    with scd.session(allow=[tmp_path]) as d:
        boxes(d, 1)
        scd.save(d, path)
        scd.save(d, path)                           # our own file: fine to replace
        assert not scd.edited_since_saved(path)
    with scd.session(path, params=None, allow=[tmp_path]) as d:
        scd.run(d, [step("solid.box", length=1, width=1, height=1, corner=[50, 0, 0],
                         body_name="C")])
        d.tool("save", path=path)                   # as the app would save it
    assert scd.edited_since_saved(path)
    with scd.session(allow=[tmp_path]) as d:
        boxes(d, 1)
        with pytest.raises(scd.SolidCraftError, match="changed outside"):
            scd.save(d, path)
        scd.save(d, path, force=True)
    assert len(os.listdir(tmp_path / "archive")) == 1
    with scd.session(path) as d:
        assert set(scd.measure(d)) == {"A", "B"}


def test_params_rebuild_and_fail_loudly(sc, tmp_path):
    path = str(tmp_path / "p.sc")
    with scd.session(allow=[tmp_path]) as d:
        scd.run(d, scd.params(s="20 mm") + [
            step("solid.box", length="s", width="s", height="s", corner=[0, 0, 0], body_name="A")])
        scd.save(d, path)
    with scd.session(path, params={"s": "30 mm"}) as d:
        scd.expect(d, "A", volume=27000)


def test_import_mesh_splits_names_and_falls_back(sc, tmp_path):
    from test_meshcheck import micro_step_box
    # one STL holding two parts: a micro-stepped box (reconstruct refuses it) and a 10 mm cube
    two = trimesh.util.concatenate([micro_step_box(), cube((10, 10, 10), at=(40, 0, 0))])
    src = str(tmp_path / "supplied.stl")
    two.export(src)
    with scd.session(allow=[tmp_path]) as d:
        with pytest.raises(scd.SolidCraftError, match="2 shells"):
            scd.import_mesh(d, src, str(tmp_path / "src"), names=["Only"])
        rep = scd.import_mesh(d, src, str(tmp_path / "src"), names=["Box", "Cube"])
        assert set(scd.measure(d)) == {"Box", "Cube"}         # named after the files
        scd.expect(d, "Cube", volume=1000, faces=6)
        box = rep["Box"]
        assert box["tried"][0][:2] == (None, "reconstruct")  # refused, so it fell back
        assert "do not close" in box["tried"][0][2]           # the reason, readable
        assert box["volume_solid"] == pytest.approx(4000.06, abs=0.05)
        assert box["max_dev"] <= 0.05
        scd.assert_clear(d)


def test_import_mesh_rejects_a_solid_that_moved_the_surface(sc, tmp_path):
    # reconstruct fits a true sphere to an icosphere, moving the surface about
    # 0.036 mm; standard keeps the 1280 facets exactly. A tight max_dev
    # rejects the fitted one and takes the faceted conversion.
    ball = trimesh.creation.icosphere(subdivisions=3, radius=8)
    src = str(tmp_path / "ball.stl")
    ball.export(src)
    with scd.session(allow=[tmp_path]) as d:
        rep = scd.import_mesh(d, src, str(tmp_path / "loose"), names=["Loose"], max_dev=0.05)
        assert rep["Loose"]["method"] == "reconstruct" and rep["Loose"]["faces"] == 1
        rep = scd.import_mesh(d, src, str(tmp_path / "tight"), names=["Tight"], max_dev=0.01)
        assert rep["Tight"]["method"] == "standard" and rep["Tight"]["faces"] == 1280
        assert "surface" in rep["Tight"]["tried"][0][2]


def test_import_mesh_never_overwrites_the_supplied_file(sc, tmp_path):
    src = str(tmp_path / "part.stl")
    cube((10, 10, 10)).export(src)
    with scd.session(allow=[tmp_path]) as d:
        with pytest.raises(scd.SolidCraftError, match="overwrite"):
            scd.import_mesh(d, src, str(tmp_path))


def test_import_mesh_records_a_clean_that_breaks_the_shell(sc, tmp_path, monkeypatch):
    # raw tries fail (unknown method) and cleaning raises: both land in the
    # report instead of a bare ValueError escaping on the first clean
    def broken(mesh, tol):
        raise ValueError("clean_mesh(0.002) broke the mesh")
    monkeypatch.setattr(scd, "clean_mesh", broken)
    src = str(tmp_path / "part.stl")
    cube((10, 10, 10)).export(src)
    with scd.session(allow=[tmp_path]) as d:
        with pytest.raises(scd.SolidCraftError, match="no conversion passed.*broke the mesh"):
            scd.import_mesh(d, src, str(tmp_path / "src"), methods=("no-such-method",))
