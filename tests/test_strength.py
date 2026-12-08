"""Beam formulas against hand-worked values, and check() refusing a weak part."""
import pytest

from printharness.strength import (MATERIALS, Material, cantilever, check, safety_factor,
                                   simply_supported, strength)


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
    assert check("custom", 1, Material(30, 10, "test"), True, need=1) == 4
