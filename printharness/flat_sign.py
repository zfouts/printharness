"""Shared pieces for flat, face-down, multi-colour signs traced from artwork.

Geometry is shapely in 2D (mm) and manifold3d in 3D.

Frames: the "art" frame is u right / v up looking at the face, in mm, with v = 0
at the art's lowest point, w = 0 at the face and w = T at the back. The assembly
frame is X right, Y away from the viewer, Z up, base bottom on Z = 0.
"""

import math
import os
import uuid
import zipfile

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
def export_stl(m, path):
    mesh = m.to_mesh()
    trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts,
                    process=False).export(path)
    back = trimesh.load(path)
    lo, hi = back.bounds
    print(f"wrote {path}: {hi[0] - lo[0]:.1f} x {hi[1] - lo[1]:.1f} x "
          f"{hi[2] - lo[2]:.1f} mm, {back.volume / 1000:.1f} cm^3, "
          f"watertight on reload: {back.is_watertight}")


def export_3mf(path, name, parts, bed_centre=(128.0, 128.0)):
    """One object made of several parts, each already given its filament, in the
    Bambu/Orca project layout (meshes in 3D/Objects, per-part filament in
    Metadata/model_settings.config). parts: [(part name, Manifold, filament)],
    already in print pose; the object lands on the bed centre."""
    ns = uuid.uuid5(uuid.NAMESPACE_URL, "3dprint/" + name)
    uid = lambda key: str(uuid.uuid5(ns, key))
    top = len(parts) + 1
    ident = "1 0 0 0 1 0 0 0 1 0 0 0"
    place = f"1 0 0 0 1 0 0 0 1 {bed_centre[0]:g} {bed_centre[1]:g} 0"
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" '
            'xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/'
            'core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/'
            '2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/'
            '2015/06" requiredextensions="p">\n'
            ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n')

    meshes, comps, settings = [], [], []
    for i, (part, m, filament) in enumerate(parts, start=1):
        mesh = m.to_mesh()
        v = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>'
                    for x, y, z in mesh.vert_properties[:, :3])
        t = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>'
                    for a, b, c in mesh.tri_verts)
        meshes.append(f' <object id="{i}" p:UUID="{uid(f"mesh{i}")}" type="model">'
                      f'<mesh><vertices>{v}</vertices><triangles>{t}</triangles>'
                      '</mesh></object>\n')
        comps.append(f'<component p:path="/3D/Objects/object_1.model" '
                     f'objectid="{i}" p:UUID="{uid(f"comp{i}")}" transform="{ident}"/>')
        settings.append(
            f'    <part id="{i}" subtype="normal_part">\n'
            f'      <metadata key="name" value="{part}"/>\n'
            '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            f'      <metadata key="extruder" value="{filament}"/>\n    </part>\n')

    objects = head + ' <resources>\n' + "".join(meshes) + ' </resources>\n <build/>\n</model>\n'
    model = (head.replace(' <metadata name="BambuStudio:3mfVersion">',
                          f' <metadata name="Title">{name}</metadata>\n'
                          ' <metadata name="BambuStudio:3mfVersion">') +
             f' <resources>\n  <object id="{top}" p:UUID="{uid("object")}" '
             f'type="model"><components>{"".join(comps)}</components></object>\n'
             f' </resources>\n <build p:UUID="{uid("build")}"><item objectid="{top}" '
             f'p:UUID="{uid("item")}" transform="{place}" printable="1"/></build>\n'
             '</model>\n')
    config = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n'
              f'  <object id="{top}">\n    <metadata key="name" value="{name}"/>\n'
              f'    <metadata key="extruder" value="{parts[0][2]}"/>\n'
              + "".join(settings) + '  </object>\n'
              '  <plate>\n    <metadata key="plater_id" value="1"/>\n'
              '    <metadata key="plater_name" value=""/>\n'
              '    <metadata key="locked" value="false"/>\n    <model_instance>\n'
              f'      <metadata key="object_id" value="{top}"/>\n'
              '      <metadata key="instance_id" value="0"/>\n'
              '    </model_instance>\n  </plate>\n  <assemble>\n'
              f'   <assemble_item object_id="{top}" instance_id="0" '
              f'transform="{place}" offset="0 0 0"/>\n  </assemble>\n</config>\n')
    rel = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://'
           'schemas.openxmlformats.org/package/2006/relationships">\n <Relationship '
           'Target="{}" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/'
           '2013/01/3dmodel"/>\n</Relationships>\n')
    types = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.'
             'openxmlformats.org/package/2006/content-types">\n <Default Extension='
             '"rels" ContentType="application/vnd.openxmlformats-package.'
             'relationships+xml"/>\n <Default Extension="model" ContentType='
             '"application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
             ' <Default Extension="config" ContentType="text/xml"/>\n</Types>\n')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rel.format("/3D/3dmodel.model"))
        z.writestr("3D/3dmodel.model", model)
        z.writestr("3D/_rels/3dmodel.model.rels", rel.format("/3D/Objects/object_1.model"))
        z.writestr("3D/Objects/object_1.model", objects)
        z.writestr("Metadata/model_settings.config", config)
    print(f"wrote {path}: " + ", ".join(f"{p} -> filament {f}" for p, _, f in parts))
