"""Sign helpers: lettering from the bundled fonts, and multi-colour 3MFs
through the shared writer."""
import zipfile
from xml.etree import ElementTree

import pytest

from printharness.flat_sign import (FONTS, export_3mf, polys, print_pose,
                                    sign_solids, text_outline)


@pytest.mark.parametrize("font", sorted(FONTS))
def test_text_has_counters(font):
    g = text_outline("o", font, size=20)
    (o,) = polys(g)
    assert len(o.interiors) == 1 and g.is_valid


def test_script_strokes_merge_instead_of_cutting_holes():
    # Lobster joins letters with overlapping strokes: non-zero filling keeps
    # "ll" one solid piece with no holes where the strokes overlap
    (ll,) = polys(text_outline("ll", "Lobster", size=20))
    assert not ll.interiors


def test_text_size_and_unknown_font():
    a, b, c, d = text_outline("H", "Lobster", size=20).bounds
    assert 10 < d - b < 20
    with pytest.raises(ValueError, match="unknown font"):
        text_outline("H", "Comic Sans")


def test_sign_3mf_gives_each_colour_its_filament(tmp_path):
    letters = text_outline("Hi", "Lobster", size=20)
    outline = letters.buffer(3)
    parts = sign_solids(outline, {"letters": letters}, thickness=3, inlay=0.6)
    back, text = print_pose(parts["backing"], parts["letters"])
    path = tmp_path / "sign.3mf"
    export_3mf(str(path), "hi & bye", [("backing", back, 1), ("letters", text, 2)])
    cfg = ElementTree.fromstring(zipfile.ZipFile(path).read("Metadata/model_settings.config"))
    (obj,) = cfg.findall("object")
    assert [p.find("metadata[@key='extruder']").get("value") for p in obj.findall("part")] \
        == ["1", "2"]
