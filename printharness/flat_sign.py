"""Shared pieces for flat, face-down, multi-colour signs traced from artwork.

Geometry is shapely in 2D (mm) and manifold3d in 3D.

Lettering: text_outline("Hello", "Lobster", size=20) gives shapely polygons
from a bundled font (Lobster, UnifrakturCook, UnifrakturMaguntia; SIL OFL)
or any .ttf/.otf path.

Frames: the "art" frame is u right / v up looking at the face, in mm, with v = 0
at the art's lowest point, w = 0 at the face and w = T at the back. The assembly
frame is X right, Y away from the viewer, Z up, base bottom on Z = 0.
"""

import math
import os

import numpy as np
import shapely
import trimesh
from manifold3d import CrossSection, FillRule, Manifold, OpType
from shapely.geometry import Polygon, box
from shapely.geometry.polygon import orient


# ------------------------------------------------------------ 2D helpers ----
def polys(g):
    """The polygons in any shapely geometry, dropping lines and points."""
    if g is None or g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [p for part in g.geoms for p in polys(part)]


def multi(ps):
    return shapely.MultiPolygon(ps) if ps else shapely.MultiPolygon()


def drop_small(g, min_area):
    """Remove islands and holes smaller than min_area."""
    out = []
    for p in polys(g):
        if p.area < min_area:
            continue
        holes = [r for r in p.interiors if Polygon(r).area >= min_area]
        out.append(Polygon(p.exterior, holes))
    return multi(out)


def clean(g, eps=1e-3):
    """Drop hairline slivers and pinch points (mitred, so corners stay sharp)."""
    return multi(polys(g.buffer(-eps, join_style="mitre")
                       .buffer(eps, join_style="mitre")))


def opening(g, width):
    """Remove the parts of g narrower than width."""
    r = width / 2
    return multi(polys(g.buffer(-r, quad_segs=4).buffer(r, quad_segs=4)
                       .intersection(g)))


def absorb(faces, small, passes=3):
    """Give each piece that small(face name, piece) flags to the neighbouring
    face it shares the most border with. faces: {name: geometry}, a tiling
    whose shared borders match exactly (kept exact: pieces move whole); a piece
    with no neighbour stays put."""
    for _ in range(passes):
        moved = 0
        names = list(faces)
        pieces = [(n, p) for n in names for p in polys(faces[n])]
        tree = shapely.STRtree([p for _, p in pieces])
        keep = {n: [] for n in names}
        gain = {n: [] for n in names}
        for i, (n, p) in enumerate(pieces):
            if not small(n, p):
                keep[n].append(p)
                continue
            ring = p.boundary.buffer(1e-3)
            best, length = None, 0.0
            for j in tree.query(ring):
                m, q = pieces[j]
                if m == n:
                    continue
                shared = q.boundary.intersection(ring).length
                if shared > length:
                    best, length = m, shared
            if best is None:
                keep[n].append(p)
            else:
                gain[best].append(p)
                moved += 1
        faces = {n: multi(polys(shapely.union_all(keep[n] + gain[n])))
                 for n in names}
        if not moved:
            break
    return faces


def neighbours(faces, name, p):
    """Names of the faces (other than name) that piece p touches."""
    ring = p.boundary.buffer(1e-3)
    return {n for n, g in faces.items() if n != name and g.intersects(ring)}


def cross_section(g):
    rings = []
    for p in polys(g):
        p = orient(p, 1.0)
        rings.append(np.asarray(p.exterior.coords)[:-1])
        rings += [np.asarray(r.coords)[:-1] for r in p.interiors]
    return CrossSection(rings, FillRule.Positive)


FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
FONTS = {"Lobster": "Lobster-Regular.ttf",
         "UnifrakturCook": "UnifrakturCook-Bold.ttf",
         "UnifrakturMaguntia": "UnifrakturMaguntia-Book.ttf"}


def font_path(font):
    """A bundled font's file (by name, from FONTS) or a path to any font file."""
    if font in FONTS:
        return os.path.join(FONT_DIR, FONTS[font])
    if os.path.isfile(font):
        return font
    raise ValueError(f"unknown font {font!r}: use one of {sorted(FONTS)} or a font file path")


def text_outline(text, font="Lobster", size=10.0, tolerance=0.01):
    """Text as shapely polygons in mm: size is the font size (roughly the
    capital height plus descender), baseline on v = 0, starting at u = 0.
    Glyph contours are filled with the non-zero winding rule, so overlapping
    strokes (script fonts) merge instead of punching holes; tolerance is the
    largest deviation from the true curves, in mm."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    # matplotlib flattens curves to about one unit, so lay the text out big
    # enough that one unit is `tolerance`, then scale back down
    scale = size / tolerance
    path = TextPath((0, 0), text, size=scale, prop=FontProperties(fname=font_path(font)))
    rings = [r * (size / scale) for r in path.to_polygons(closed_only=True) if len(r) >= 4]
    if not rings:
        return multi([])
    cs = CrossSection([r[:-1] if np.allclose(r[0], r[-1]) else r for r in rings],
                      FillRule.NonZero)
    return _to_shapely(cs)


def _to_shapely(cs):
    """manifold3d CrossSection -> shapely MultiPolygon (outer rings are CCW,
    holes CW; each hole goes in the smallest outer ring around it)."""
    outers, holes = [], []
    for ring in cs.to_polygons():
        ring = np.asarray(ring)
        if len(ring) < 3:
            continue
        p = Polygon(ring)
        (outers if p.exterior.is_ccw else holes).append(p)
    rooms = {i: [] for i in range(len(outers))}
    for h in holes:
        pt = h.representative_point()
        inside = [i for i, o in enumerate(outers) if o.contains(pt)]
        if inside:
            rooms[min(inside, key=lambda i: outers[i].area)].append(h.exterior.coords)
    return multi([Polygon(o.exterior.coords, rooms[i]) for i, o in enumerate(outers)])


# ----------------------------------------------------------- 3D: the sign ---
def sign_solids(outline, faces, thickness, inlay, separate=1e-4):
    """{"backing", *faces}: each face colour inlay deep at the face, then the
    whole outline as one backing above it (art frame). Each face is pulled in
    by separate, so pieces of one colour that touch at a single point come
    apart instead of sharing an edge (which an STL reader flags as
    non-manifold); far below anything a printer resolves."""
    parts = {"backing": cross_section(outline).extrude(thickness - inlay)
             .translate((0, 0, inlay))}
    for name, g in faces.items():
        parts[name] = cross_section(g.buffer(-separate, join_style="mitre")) \
            .extrude(inlay)
    return parts


def print_pose(*parts):
    """Art frame -> on the bed: face down, mirrored so it reads once flipped.
    The parts move together so they stay registered as one object."""
    parts = [m.mirror((1, 0, 0)) for m in parts]
    bb = np.array(sum(parts[1:], parts[0]).bounding_box())
    lo, hi = bb[:3], bb[3:]
    return [m.translate((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
            for m in parts]


def union(parts):
    return Manifold.batch_boolean(list(parts), OpType.Add)


# ----------------------------------------------------------- 3D: the stand --
def assembly_matrix(tilt, bury, slot_y, base_h, u_centre):
    """Art frame -> assembly frame (3x4): the sign leans tilt degrees back and
    its face crosses the base top slot_y back from the base's front edge, with
    art height v = bury at the base top and u = u_centre over the base centre."""
    th = math.radians(tilt)
    eu = np.array((1.0, 0.0, 0.0))
    ev = np.array((0.0, math.sin(th), math.cos(th)))
    ew = np.array((0.0, math.cos(th), -math.sin(th)))
    o = np.array((0.0, slot_y, base_h)) - u_centre * eu - bury * ev
    return np.column_stack([eu, ev, ew, o])


def mouth(bury, thickness, tilt):
    """Art height where the sign's back face meets the base top: the lean puts
    the back face thickness*tan(tilt) further up the art than the face."""
    return bury + thickness * math.tan(math.radians(tilt)) + 0.05


def buried(sil, top):
    """The parts of the art below art height top (inside the base)."""
    a, b, c, d = sil.bounds
    return polys(sil.intersection(box(a - 1, b - 1, c + 1, top)))


def stems(sil, top, shoulder):
    """(u0, u1) of each stem: a buried part's width plus a shoulder each side,
    so stem edges never run along or touch the art's."""
    return sorted((p.bounds[0] - shoulder, p.bounds[2] + shoulder)
                  for p in buried(sil, top))


def pocket(u0, u1, bury, stem, thickness, fit, end_fit, grow=0.0):
    """A stem's pocket in the art frame (open well above the base top); grow
    thickens it all round, for the solid that has to surround it."""
    return Manifold.cube((u1 - u0 + 2 * (end_fit + grow), stem + 30 + grow,
                          thickness + 2 * (fit + grow))) \
        .translate((u0 - end_fit - grow, bury - stem - grow, -fit - grow))


def plan(length, depth, radius, inset=0.0):
    """Rounded-rectangle footprint, front edge on y = 0, centred on x = 0."""
    return box(-length / 2 + radius, radius, length / 2 - radius,
               depth - radius).buffer(radius - inset, quad_segs=16)


def bar(length, depth, height, radius, top_chamfer, bottom_chamfer):
    """Rounded bar with a chamfered top edge and a small bottom chamfer."""
    def ring(inset, z):
        xy = np.asarray(plan(length, depth, radius, inset).exterior.coords)[:-1]
        return np.column_stack([xy, np.full(len(xy), z)])

    return Manifold.hull_points(np.vstack([
        ring(bottom_chamfer, 0), ring(0, bottom_chamfer),
        ring(0, height - top_chamfer), ring(top_chamfer, height)]))


# ---------------------------------------------------------------- export ----
def to_trimesh(m):
    """manifold3d Manifold -> indexed trimesh (no re-welding)."""
    mesh = m.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=False)


def export_stl(m, path):
    """Write a Manifold to STL; raise unless it reloads watertight."""
    to_trimesh(m).export(path)
    back = trimesh.load(path)
    lo, hi = back.bounds
    print(f"wrote {path}: {hi[0] - lo[0]:.1f} x {hi[1] - lo[1]:.1f} x "
          f"{hi[2] - lo[2]:.1f} mm, {back.volume / 1000:.1f} cm^3")
    if not back.is_watertight:
        raise ValueError(f"{path}: not watertight on reload")


def export_3mf(path, name, parts, bed_centre=(128.0, 128.0), margin=8.0):
    """One object made of several parts, each with its own filament, as a
    project 3MF (via project3mf.write_project, so it gets the same checks).
    parts: [(part name, Manifold, filament)], already in print pose; the
    object lands with its footprint centred on bed_centre."""
    from .project3mf import Part, Placed, write_project
    write_project(path, name, [("", [Placed(
        name, [Part(p, to_trimesh(m), f) for p, m, f in parts], tuple(bed_centre),
        filament=parts[0][2])])], margin=margin)
    print(f"wrote {path}: " + ", ".join(f"{p} -> filament {f}" for p, _, f in parts))
