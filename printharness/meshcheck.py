"""Geometry checks: single watertight parts, collisions, insertion sweeps and
section plots.

    from printharness.meshcheck import check_part, overlap, sweep, section_plot

Prove a check on a known-bad case before trusting a clean result.
"""
import math

import numpy as np
import trimesh


def check_part(mesh, name="part", bodies=1):
    """Raise unless the mesh is watertight and has `bodies` separate pieces.
    A floating sliver is watertight too, and slicers refuse to slice it."""
    if not mesh.is_watertight:
        raise ValueError(f"{name}: not watertight")
    if bodies is not None and mesh.body_count != bodies:
        raise ValueError(f"{name}: {mesh.body_count} separate bodies (expected {bodies}); "
                         "something got eroded away or left floating")
    return mesh


def manifold(mesh):
    """trimesh -> manifold3d.Manifold."""
    import manifold3d as mf
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(mesh.vertices, np.float32),
                               tri_verts=np.asarray(mesh.faces, np.uint32)))


def _m(x):
    return x if hasattr(x, "translate") and hasattr(x, "volume") else manifold(x)


def overlap(a, b):
    """Volume (mm^3) shared by two parts; 0 means they don't collide."""
    return (_m(a) ^ _m(b)).volume()


def sweep(moving, fixed, direction, travel, step=0.25, flex_axis=None, max_flex=6.0):
    """Slide `moving` out from its seated position along `direction` (unit
    vector pointing the way it came in from, e.g. up) for `travel` mm and
    report collisions on the way.

    Returns {"hits": [(distance, volume), ...], "max_flex": (distance, mm) or
    None}. If flex_axis is given (e.g. (0, 1, 0)), also finds how far the
    moving part (usually just its snap finger, cut out on its own) must
    deflect along that axis to clear at each hit: the snap's flex."""
    mv, fx = _m(moving), _m(fixed)
    d = np.asarray(direction, float)
    d /= np.linalg.norm(d)
    hits, worst = [], None
    for k in np.arange(step, travel + step / 2, step):
        mk = mv.translate(tuple(d * k))
        v = (mk ^ fx).volume()
        if v <= 0.01:
            continue
        hits.append((float(k), float(v)))
        if flex_axis is not None:
            ax = np.asarray(flex_axis, float)
            lo, hi = 0.0, max_flex
            for _ in range(20):
                mid = (lo + hi) / 2
                if (mk.translate(tuple(ax * mid)) ^ fx).volume() <= 0.01:
                    hi = mid
                else:
                    lo = mid
            if worst is None or hi > worst[1]:
                worst = (float(k), hi)
    return {"hits": hits, "max_flex": worst}


def snap_strain(thickness, deflection, length):
    """Peak bending strain of a straight cantilever snap: 1.5 t d / L^2.
    Keep it under about 1-2 % for printed plastics."""
    return 1.5 * thickness * deflection / length ** 2


def section_plot(meshes, out, axis="x", at=None, xlim=None, ylim=None, title=None):
    """Plot a planar cross-section of several meshes. meshes: [(mesh, colour)].
    axis: the plane's normal ('x', 'y' or 'z'); at: its position (default: the
    first mesh's centre). Thin features and slots show up here when rounding
    has quietly erased them."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    i = "xyz".index(axis)
    normal = np.eye(3)[i]
    if at is None:
        at = meshes[0][0].bounds.mean(axis=0)[i]
    keep = [j for j in range(3) if j != i]
    fig, ax = plt.subplots(figsize=(10, 6))
    for mesh, colour in meshes:
        s = mesh.section(plane_origin=normal * at, plane_normal=normal)
        if s is None:
            continue
        for e in s.discrete:
            ax.fill(e[:, keep[0]], e[:, keep[1]], alpha=0.45, color=colour)
            ax.plot(e[:, keep[0]], e[:, keep[1]], color=colour, lw=0.6)
    ax.set_aspect("equal")
    ax.grid(alpha=0.3)
    if xlim:
        ax.set_xlim(*xlim)
    if ylim:
        ax.set_ylim(*ylim)
    ax.set_title(title or f"section at {axis} = {at:.1f} mm")
    fig.savefig(out, dpi=100, bbox_inches="tight")
    plt.close(fig)
    return out


def tilt(deg):
    """Unit vector in the YZ plane, deg back from vertical: (0, sin, cos)."""
    r = math.radians(deg)
    return (0.0, math.sin(r), math.cos(r))
