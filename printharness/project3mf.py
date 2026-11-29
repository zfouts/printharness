"""Multi-plate Bambu Studio / OrcaSlicer project 3MF, with per-object slicer
settings baked in.

    from printharness.project3mf import Placed, write_project
    write_project("out/thing.3mf", "thing", [
        ("1 fit test", [Placed("coupon", mesh, (128, 128), {"wall_loops": "4"})]),
    ])

Give it indexed meshes (OFF from OpenSCAD, or a manifold3d mesh), not meshes
re-welded from STL: welding loose STL triangles can leave a part non-manifold.

Layout follows the Bambu project format: meshes live in 3D/Objects/object_1.model, each
top-level object is one component pointing at its mesh, build items carry the global
position, and Metadata/model_settings.config assigns every object instance to a plate.
Plates sit on Bambu's plate grid: ceil-ish(sqrt(n)) columns, each plate offset by the
bed size plus a 1/5 gap (PartPlateList::compute_colum_count / LOGICAL_PART_PLATE_GAP).
"""

import math
import uuid
from xml.sax.saxutils import quoteattr
import zipfile
from dataclasses import dataclass, field

import numpy as np
import trimesh
from shapely.geometry import MultiPoint, box as sbox

PLATE_GAP = 1 / 5


@dataclass
class Placed:
    name: str
    mesh: trimesh.Trimesh  # print pose; any position (it gets re-centred)
    xy: tuple[float, float]  # where the footprint's bbox centre goes on the plate
    settings: dict = field(default_factory=dict)  # per-object slicer overrides


def mesh_of(part, tol: float = 0.01) -> trimesh.Trimesh:
    """Tessellate a build123d part (needs build123d)."""
    verts, tris = part.tessellate(tol, 0.1)
    m = trimesh.Trimesh(np.array([(v.X, v.Y, v.Z) for v in verts]), np.array(tris), process=True)
    m.merge_vertices()
    trimesh.repair.fix_normals(m)
    return m


def columns(n: int) -> int:
    v = math.sqrt(n)
    r = round(v)
    return r + 1 if v > r else r


def plate_origin(i: int, n: int, bed) -> tuple[float, float]:
    c = columns(n)
    return ((i % c) * bed[0] * (1 + PLATE_GAP), -(i // c) * bed[1] * (1 + PLATE_GAP))


def footprint(p: Placed):
    """Convex hull of the object's XY footprint at its plate position."""
    v = p.mesh.vertices
    lo, hi = v.min(axis=0), v.max(axis=0)
    c = (lo + hi) / 2
    pts = v[:, :2] - c[:2] + np.array(p.xy)
    return MultiPoint([tuple(q) for q in pts]).convex_hull


def check_plates(plates, bed, margin: float = 8.0):
    """Every object inside the bed with a margin, and no two footprints overlapping."""
    area = sbox(margin, margin, bed[0] - margin, bed[1] - margin)
    for pname, objs in plates:
        hulls = [(o.name, footprint(o)) for o in objs]
        for n, h in hulls:
            if not area.contains(h):
                raise ValueError(f"plate '{pname}': {n} is off the bed or within {margin} mm of the edge")
        for i, (a, ha) in enumerate(hulls):
            for b, hb in hulls[i + 1:]:
                if ha.distance(hb) < 2.0:
                    raise ValueError(f"plate '{pname}': {a} and {b} are closer than 2 mm")


def write_project(path, title: str, plates, bed=(256.0, 256.0), filament: int = 1,
                  margin: float = 8.0):
    """plates: [(plate name, [Placed, ...]), ...] in print order. margin: the
    closest any object may come to the bed edge (brims count against it)."""
    check_plates(plates, bed, margin)
    ns = uuid.uuid5(uuid.NAMESPACE_URL, "printharness/" + title)
    q = lambda text: quoteattr(str(text))
    uid = lambda key: str(uuid.uuid5(ns, key))
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" '
            'xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/'
            'core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/'
            '2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/'
            '2015/06" requiredextensions="p">\n'
            ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n')
    ident = "1 0 0 0 1 0 0 0 1 0 0 0"
    n_pl = len(plates)
    meshes, tops, items, objcfg, platecfg, assemble = [], [], [], [], [], []
    mesh_id = 0
    top_id = 1000
    for pi, (pname, objs) in enumerate(plates):
        ox, oy = plate_origin(pi, n_pl, bed)
        inst = []
        for o in objs:
            mesh_id += 1
            top_id += 1
            m = o.mesh
            lo, hi = m.vertices.min(axis=0), m.vertices.max(axis=0)
            centre = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
            v = m.vertices - centre
            vs = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in v)
            ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in m.faces)
            meshes.append(f' <object id="{mesh_id}" p:UUID="{uid(f"mesh{mesh_id}")}" '
                          f'type="model"><mesh><vertices>{vs}</vertices><triangles>{ts}'
                          '</triangles></mesh></object>\n')
            tops.append(f'  <object id="{top_id}" p:UUID="{uid(f"obj{top_id}")}" type="model">'
                        f'<components><component p:path="/3D/Objects/object_1.model" '
                        f'objectid="{mesh_id}" p:UUID="{uid(f"comp{mesh_id}")}" '
                        f'transform="{ident}"/></components></object>\n')
            place = f"1 0 0 0 1 0 0 0 1 {ox + o.xy[0]:.4f} {oy + o.xy[1]:.4f} 0"
            items.append(f'  <item objectid="{top_id}" p:UUID="{uid(f"item{top_id}")}" '
                         f'transform="{place}" printable="1"/>\n')
            objcfg.append(f'  <object id="{top_id}">\n'
                          f'    <metadata key="name" value={q(o.name)}/>\n'
                          f'    <metadata key="extruder" value="{filament}"/>\n'
                          + "".join(f'    <metadata key={q(k)} value={q(v)}/>\n'
                                    for k, v in o.settings.items())
                          + f'    <part id="{mesh_id}" subtype="normal_part">\n'
                          f'      <metadata key="name" value={q(o.name)}/>\n'
                          '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                          f'      <metadata key="extruder" value="{filament}"/>\n'
                          '    </part>\n  </object>\n')
            inst.append('    <model_instance>\n'
                        f'      <metadata key="object_id" value="{top_id}"/>\n'
                        '      <metadata key="instance_id" value="0"/>\n'
                        f'      <metadata key="identify_id" value="{top_id}"/>\n'
                        '    </model_instance>\n')
            assemble.append(f'   <assemble_item object_id="{top_id}" instance_id="0" '
                            f'transform="{place}" offset="0 0 0"/>\n')
        platecfg.append('  <plate>\n'
                        f'    <metadata key="plater_id" value="{pi + 1}"/>\n'
                        f'    <metadata key="plater_name" value={q(pname)}/>\n'
                        '    <metadata key="locked" value="false"/>\n'
                        + "".join(inst) + '  </plate>\n')

    objects = head + ' <resources>\n' + "".join(meshes) + ' </resources>\n <build/>\n</model>\n'
    model = (head.replace(' <metadata name="BambuStudio:3mfVersion">',
                          f' <metadata name="Title">{title.replace("&", "&amp;").replace("<", "&lt;")}</metadata>\n'
                          ' <metadata name="BambuStudio:3mfVersion">')
             + ' <resources>\n' + "".join(tops) + ' </resources>\n'
             + f' <build p:UUID="{uid("build")}">\n' + "".join(items) + ' </build>\n</model>\n')
    config = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "".join(objcfg)
              + "".join(platecfg) + '  <assemble>\n' + "".join(assemble)
              + '  </assemble>\n</config>\n')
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
