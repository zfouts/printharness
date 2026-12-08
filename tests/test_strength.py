"""Beam formulas against hand-worked values, and check() refusing a weak part."""
import pytest

from printharness.strength import (MATERIALS, Material, cantilever, check, design_strength,
                                   safety_factor, simply_supported, strength)


def test_beams():
    # 20 N at 30 mm on a 12 x 4 mm arm: M = 600 N mm, Z = 12 * 16 / 6 = 32 mm^3
    assert cantilever(20, 30, 12, 4) == pytest.approx(18.75)
    # 100 N mid-span on 80 mm, 10 x 5: M = 2000, Z = 41.67
    assert simply_supported(100, 80, 10, 5) == pytest.approx(48.0)


def test_layers_matter():
    for m in MATERIALS.values():
        assert m.across < m.along
    assert strength("PLA", across_layers=True) == 35


def test_check_refuses_a_weak_part():
    s = cantilever(20, 30, 12, 4)                       # 18.75 MPa, x2.5 = 46.9
    assert safety_factor(s, "PETG Basic", False) == pytest.approx(48 / 46.875)
    with pytest.raises(ValueError, match="need 2"):
        check("arm", s, "PLA", across_layers=True, need=2)
    assert check("arm", s / 4, "PLA", across_layers=False, need=2) > 2
    assert check("custom", 1, Material(30, 10, "test"), True, need=1,
                 across_derate=1.0) == 4


def test_across_layers_is_derated_to_the_house_rule():
    # PLA across the layers is checked against ~15 MPa, not the datasheet's 35
    assert design_strength("PLA", across_layers=True) == pytest.approx(15)
    assert design_strength("PLA", across_layers=False) == 39      # along: untouched
    # 4 MPa x 2.5 = 10 MPa: passes need=2 on the datasheet 35, fails on 15
    assert safety_factor(4, "PLA", True, across_derate=1.0) == pytest.approx(3.5)
    with pytest.raises(ValueError, match=r"15\.0 MPa \(datasheet 35 x 0\.43\)"):
        check("bracket", 4, "PLA", across_layers=True, need=2)
