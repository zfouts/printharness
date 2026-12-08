"""Hand strength checks for load-bearing parts: beam stresses, a materials
table and safety factors, so each project's load_calc.py states its loads and
geometry instead of re-deriving the numbers.

    from printharness.strength import cantilever, check

    s = cantilever(force=20, length=30, width=12, thickness=4)   # N, mm -> MPa
    check("hook arm", s, "PETG HF", across_layers=False, need=3)

Strengths are Bambu Lab's datasheet tensile strengths (ISO 527) for their
filaments, along the layers (X-Y) and across them (Z), in MPa. Using tensile
strength for bending stress is on the safe side (flexural strengths are
higher). Datasheet bars are printed in ideal conditions, so real parts,
especially across the layers, often come in well below them: the harness's
long-standing rule of thumb for PLA across layers is about 15 MPa, against
the datasheet's 35. So safety_factor() and check() scale across-layer
strength by ACROSS_DERATE (15 / 35, about 0.43) by default; pass
across_derate=1.0 to use the raw datasheet number. Pick `need` (the required
safety factor) per material; this module doesn't choose it for you.

Loads are multiplied by BUMP (2.5) for bumps and knocks before comparing.
"""
from dataclasses import dataclass

BUMP = 2.5
ACROSS_DERATE = 15 / 35   # house rule (PLA ~15 MPa across layers) over its datasheet 35


@dataclass(frozen=True)
class Material:
    along: float     # tensile strength along the layers (X-Y), MPa
    across: float    # tensile strength across the layers (Z), MPa
    source: str


_TDS = "https://cdn.shopify.com/s/files/1/0380/5149/files/"
MATERIALS = {
    "PLA": Material(39, 35, _TDS + "Bambu_PLA_Basic_Technical_Data_Sheet.pdf"),
    "PLA-CF": Material(38, 26, _TDS + "Bambu_PLA-CF_Technical_Data_Sheet.pdf"),
    "PETG HF": Material(34, 23, "Bambu PETG HF Technical Data Sheet V1.0"),
    "PETG Basic": Material(48, 39, "Bambu PETG Basic Technical Data Sheet V2.0"),
    "PETG-CF": Material(35, 29, "Bambu PETG-CF Technical Data Sheet V3.0 (V2.0 listed 59 / 38)"),
    "ABS": Material(41, 32, "Bambu ABS Technical Data Sheet V2.0"),
    "ASA": Material(37, 31, "Bambu ASA Technical Data Sheet V3.0"),
}


def _material(m):
    if isinstance(m, Material):
        return m
    try:
        return MATERIALS[m]
    except KeyError:
        raise KeyError(f"unknown material {m!r}: use one of {sorted(MATERIALS)} "
                       "or a Material(...)") from None


def strength(material, across_layers):
    """Datasheet tensile strength (MPa) along or across the layers."""
    m = _material(material)
    return m.across if across_layers else m.along


def rect_modulus(width, thickness):
    """Section modulus (mm^3) of a rectangle bending about its width: b t^2 / 6."""
    return width * thickness ** 2 / 6


def bending_stress(moment, modulus):
    """Peak bending stress (MPa) from a moment (N mm) and section modulus (mm^3)."""
    return moment / modulus


def cantilever(force, length, width, thickness):
    """Peak stress (MPa) at the root of a rectangular cantilever with force (N)
    at its tip, length (mm) from the root: 6 F L / (b t^2)."""
    return bending_stress(force * length, rect_modulus(width, thickness))


def simply_supported(force, span, width, thickness):
    """Peak stress (MPa) at mid-span of a rectangular beam on two supports with
    force (N) at the centre: 3 F L / (2 b t^2)."""
    return bending_stress(force * span / 4, rect_modulus(width, thickness))


def tension(force, area):
    """Direct stress (MPa) from force (N) over area (mm^2)."""
    return force / area


def design_strength(material, across_layers, across_derate=ACROSS_DERATE):
    """The strength (MPa) checks compare against: the datasheet value along
    the layers, or across them scaled by across_derate."""
    s = strength(material, across_layers)
    return s * across_derate if across_layers else s


def safety_factor(stress, material, across_layers, bump=BUMP, across_derate=ACROSS_DERATE):
    """Design strength over (stress at the design load x bump)."""
    return design_strength(material, across_layers, across_derate) / (stress * bump)


def check(name, stress, material, across_layers, need, bump=BUMP,
          across_derate=ACROSS_DERATE):
    """Print one line for the README and raise if the safety factor is under
    need. stress is at the design load (before the bump factor)."""
    sf = safety_factor(stress, material, across_layers, bump, across_derate)
    m = material if isinstance(material, str) else "custom"
    allowed = design_strength(material, across_layers, across_derate)
    derated = (f" (datasheet {strength(material, True):g} x {across_derate:.2f})"
               if across_layers and across_derate != 1 else "")
    line = (f"{name}: {stress:.1f} MPa at the design load, x{bump:g} bump = "
            f"{stress * bump:.1f} MPa; {m} {'across' if across_layers else 'along'} the "
            f"layers {allowed:.1f} MPa{derated} -> safety factor {sf:.1f} "
            f"(need {need:g})")
    print(line)
    if sf < need:
        raise ValueError(line)
    return sf
