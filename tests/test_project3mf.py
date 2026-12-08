"""The 3MF writer refuses bad plates and writes what Bambu Studio / Orca expect."""
import zipfile
from xml.etree import ElementTree

import numpy as np
import pytest
import trimesh
from conftest import cube

from printharness.project3mf import Part, Placed, write_project

NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}


def write(tmp_path, plates, **kw):
    path = tmp_path / "t.3mf"
    write_project(str(path), "t", plates, **kw)
    return path


def test_off_the_bed_or_in_the_margin(tmp_path):
    with pytest.raises(ValueError, match="off the bed or within 8"):
        write(tmp_path, [("1", [Placed("a", cube((20, 20, 5)), (12, 128))])])
    write(tmp_path, [("1", [Placed("a", cube((20, 20, 5)), (19, 128))])])


def test_too_close_together(tmp_path):
    with pytest.raises(ValueError, match="closer than 2 mm"):
        write(tmp_path, [("1", [Placed("a", cube((20, 20, 5)), (100, 128)),
                                Placed("b", cube((20, 20, 5)), (121, 128))])])


def test_leaky_or_split_or_tall_parts(tmp_path):
    leaky = cube((20, 20, 5))
    leaky.update_faces(np.arange(len(leaky.faces)) != 0)
    with pytest.raises(ValueError, match="not watertight"):
        write(tmp_path, [("1", [Placed("leaky", leaky, (128, 128))])])
    two = trimesh.util.concatenate([cube((20, 20, 5)), cube((2, 2, 2), (30, 0, 0))])
    with pytest.raises(ValueError, match="2 separate bodies"):
        write(tmp_path, [("1", [Placed("two", two, (128, 128))])])
    write(tmp_path, [("1", [Placed("two", two, (128, 128), bodies=2)])])
    with pytest.raises(ValueError, match="build height"):
        write(tmp_path, [("1", [Placed("tower", cube((20, 20, 300)), (128, 128))])])


def test_round_trip(tmp_path):
    sign = [Part("backing", cube((40, 20, 2), (0, 0, 1)), 1),
            Part("letters", cube((30, 10, 0.6), (0, 0, 2.3)), 3)]
    path = write(tmp_path, [
        ("1 body & lid", [Placed("body", cube((30, 30, 10)), (60, 128), {"wall_loops": "4"}),
                          Placed("lid", cube((30, 30, 2)), (180, 128), filament=2)]),
        ("2 sign", [Placed('sign "A"', sign, (128, 128))]),
    ])
    z = zipfile.ZipFile(path)
    cfg = ElementTree.fromstring(z.read("Metadata/model_settings.config"))
    plates = cfg.findall("plate")
    assert [p.find("metadata[@key='plater_name']").get("value") for p in plates] == \
        ["1 body & lid", "2 sign"]
    assert [len(p.findall("model_instance")) for p in plates] == [2, 1]
    objs = {o.find("metadata[@key='name']").get("value"): o for o in cfg.findall("object")}
    assert objs["body"].find("metadata[@key='wall_loops']").get("value") == "4"
    assert objs["lid"].find("metadata[@key='extruder']").get("value") == "2"
    parts = objs['sign "A"'].findall("part")
    assert [(p.find("metadata[@key='name']").get("value"),
             p.find("metadata[@key='extruder']").get("value")) for p in parts] == \
        [("backing", "1"), ("letters", "3")]
    # every mesh sits on the bed (z from 0) and the sign's parts stay registered
    meshes = ElementTree.fromstring(z.read("3D/Objects/object_1.model"))
    zs = [[float(v.get("z")) for v in o.iter(f"{{{NS['m']}}}vertex")]
          for o in meshes.iter(f"{{{NS['m']}}}object")]
    assert len(zs) == 4 and min(zs[0]) == pytest.approx(0)
    assert min(zs[2]) == pytest.approx(0) and min(zs[3]) == pytest.approx(2.0)
    top = ElementTree.fromstring(z.read("3D/3dmodel.model"))
    assert top.find("m:metadata[@name='Title']", NS).text == "t"
    assert len(top.findall("m:build/m:item", NS)) == 3
