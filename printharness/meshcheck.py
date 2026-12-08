"""Geometry checks: single watertight parts, collisions, insertion sweeps and
section plots; plus cleaning, comparing and previewing supplied meshes.

    from printharness.meshcheck import check_part, overlap, sweep, section_plot
    from printharness.meshcheck import clean_mesh, deviation, preview_png

Prove a check on a known-bad case before trusting a clean result.
"""
import math

import numpy as np
import trimesh


def check_part(mesh, name="part", bodies=1):
    """Raise unless the mesh is watertight and has `bodies` separate pieces
    (None skips the count). A floating sliver is watertight too, and slicers
    refuse to slice it."""
    if len(mesh.faces) == 0:
        raise ValueError(f"{name}: empty mesh")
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
    deflect along that axis to clear at each hit: the snap's flex. A hit that
    still collides at max_flex reports math.inf: it can't be cleared by
    flexing that way at all (wrong axis or sign, or a solid wall)."""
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
            if (mk.translate(tuple(ax * max_flex)) ^ fx).volume() > 0.01:
                need = math.inf                      # still collides at max_flex
            else:
                lo, need = 0.0, max_flex
                for _ in range(20):
                    mid = (lo + need) / 2
                    if (mk.translate(tuple(ax * mid)) ^ fx).volume() <= 0.01:
                        need = mid
                    else:
                        lo = mid
            if worst is None or need > worst[1]:
                worst = (float(k), need)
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


def to_trimesh(m):
    """manifold3d.Manifold -> trimesh."""
    mm = m.to_mesh()
    return trimesh.Trimesh(np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts))


def clean_mesh(mesh, tol=0.002):
    """Collapse sliver edges and micro-steps no larger than `tol` mm
    (manifold3d's simplify). Supplied STLs often carry them from the CAD
    program that tessellated them, and SolidCraft's mesh.convert refuses them.
    Raises if the result isn't one watertight piece per input piece. It
    doesn't report the volume change; compare out.volume with mesh.volume
    (or use deviation()) and put the change in the README."""
    out = to_trimesh(manifold(mesh).simplify(tol))
    if not out.is_watertight or out.body_count != mesh.body_count:
        raise ValueError(f"clean_mesh({tol}) broke the mesh: watertight={out.is_watertight}, "
                         f"{out.body_count} bodies (had {mesh.body_count})")
    return out


def deviation(a, b, samples=20000, seed=1):
    """How far two surfaces are apart, both ways: (max, 99th percentile) in mm
    over `samples` points sampled on each. Use it to prove a converted or
    rebuilt part still matches the mesh it came from; volume alone misses a
    surface pushed out in one place and in at another."""
    pa, _ = trimesh.sample.sample_surface(a, samples, seed=seed)
    pb, _ = trimesh.sample.sample_surface(b, samples, seed=seed)
    d = np.abs(np.concatenate([trimesh.proximity.signed_distance(b, pa),
                               trimesh.proximity.signed_distance(a, pb)]))
    return float(d.max()), float(np.percentile(d, 99))


def preview_png(meshes, out, views=((30, -60), (-25, 120)), title=None):
    """A quick shaded matplotlib picture of [(mesh, colour)] from each
    (elevation, azimuth) in `views`, side by side: for looking at a supplied
    mesh, or when Blender isn't installed. Not a product render."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import to_rgb
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    lo = np.min([m.bounds[0] for m, _ in meshes], axis=0)
    hi = np.max([m.bounds[1] for m, _ in meshes], axis=0)
    light = np.array([0.3, -0.5, 0.8]) / np.linalg.norm([0.3, -0.5, 0.8])
    fig = plt.figure(figsize=(7 * len(views), 6))
    for k, (el, az) in enumerate(views):
        ax = fig.add_subplot(1, len(views), k + 1, projection="3d")
        for mesh, colour in meshes:
            shade = 0.35 + 0.65 * np.abs(mesh.face_normals @ light)
            ax.add_collection3d(Poly3DCollection(
                mesh.triangles, facecolors=np.array(to_rgb(colour))[None] * shade[:, None],
                linewidths=0))
        ax.set_xlim(lo[0], hi[0]); ax.set_ylim(lo[1], hi[1]); ax.set_zlim(lo[2], hi[2])
        ax.set_box_aspect(np.array(hi - lo, dtype=float))   # a fresh array: trimesh's are read-only
        ax.view_init(el, az)
    if title:
        fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(out, dpi=90)
    plt.close(fig)
    return out


def tilt(deg):
    """Unit vector in the YZ plane, deg back from vertical: (0, sin, cos)."""
    r = math.radians(deg)
    return (0.0, math.sin(r), math.cos(r))
