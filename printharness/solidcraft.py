"""Real CAD models with SolidCraft: parametric B-rep designs (.sc) in, checked
print-pose meshes out.

    from printharness import solidcraft as scd

    # build the design from commands once, and save it as the source of truth
    with scd.session(allow=[HERE]) as d:
        scd.run(d, scd.params(L="60 mm", W="40 mm") + [
            scd.step("sketch.create", plane="XY", name="Base"), ...])
        scd.expect(d, "Plate", volume=23335.2, faces=22)
        scd.print_faces(d, {"Plate": (0, 0, 0)})
        scd.save(d, "plate.sc")

    # every later step opens the saved design, at any parameter values
    with scd.session("plate.sc", params={"L": "120 mm"}, allow=[HERE]) as d:
        meshes = scd.export_parts(d, "out")          # print pose, one checked mesh each
        scd.assert_clear(d)                          # exact B-rep interference
        gap = scd.clearance(d, "Lid", "Box")         # exact minimum distance, mm

    # or start from a supplied STL: one editable solid per shell, checked
    with scd.session(allow=[HERE]) as d:
        scd.import_mesh(d, "src/thing.stl", "src", names=["Frame", "Panel"])
        scd.save(d, "thing.sc")

The .sc file opens in the SolidCraft app with its parameters and timeline,
so the owner can look at and change the real model. SolidCraft runs headless
here, through its Python client (`pip install solidcraft`, which finds an
installed SolidCraft or downloads its CLI once; SOLIDCRAFT_CLI overrides).
The command shapes and traps are in SolidCraft's own modelling reference:
`solidcraft-cli skill solidcraft-modeling reference.md`.
"""
import hashlib
import os
import shutil
import time
import zipfile
from contextlib import contextmanager
from xml.etree import ElementTree as ET

import numpy as np
import trimesh

from .meshcheck import check_part, clean_mesh, deviation

NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
PROD = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"


class SolidCraftError(RuntimeError):
    """A SolidCraft step that failed, a feature that fails to rebuild, or a
    check that didn't pass."""


def _client():
    try:
        import solidcraft as sc
    except ImportError as e:
        raise SolidCraftError("the SolidCraft client is missing: pip install 'printharness[solidcraft]'"
                              " (or pip install solidcraft)") from e
    return sc


def step(command, **params):
    """One command, as a batch step: step("solid.extrude", distance="H")."""
    return {"command": command, "params": params}


def params(**values):
    """parameters.add steps: params(L="60 mm", n="6") (a bare number is mm)."""
    return [step("parameters.add", name=k, expression=str(v)) for k, v in values.items()]


@contextmanager
def session(design=None, params=None, allow=(), live=None):
    """A SolidCraft session: headless on `design` (a .sc path, or None for an
    empty design), or on the running app at `live` ("127.0.0.1:7878", the app
    started with --control 7878) so a person can watch. `params` changes
    parameters first ({"L": "120 mm"}) and raises if any feature then fails.
    `allow` lists the folders it may write to, beside the working folder and
    the design's own."""
    sc = _client()
    paths = [os.path.abspath(p) for p in allow]
    if design:
        if not os.path.exists(design):
            raise FileNotFoundError(design)
        paths.append(os.path.dirname(os.path.abspath(design)))
    if live:
        d = sc.connect(live)
        if design:
            d.tool("open", path=os.path.abspath(design))
    else:
        d = sc.headless(design=os.path.abspath(design) if design else None, allow_paths=paths)
    with d:
        if params:
            run(d, [step("parameters.change", name=k, expression=str(v))
                    for k, v in params.items()])
        yield d


def run(d, commands):
    """Run steps as one all-or-nothing batch. Raises naming the step that
    failed, or the features that fail to rebuild afterwards."""
    commands = list(commands)
    try:
        r = d.batch(commands=commands, verbose=False)
    except Exception as e:                      # the client raises its own error type
        raise SolidCraftError(str(e)) from e
    if isinstance(r, dict) and r.get("failed"):
        f = r["failed"]
        i = f.get("index")
        what = commands[i]["command"] if isinstance(i, int) and i < len(commands) else "?"
        raise SolidCraftError(f"step {i} ({what}) failed: {f.get('error')}")
    if isinstance(r, dict) and r.get("failing"):
        raise SolidCraftError(f"kept, but these features now fail: {r['failing']}")
    if isinstance(r, dict) and r.get("ok") is False:
        raise SolidCraftError(f"batch failed: {str(r)[:800]}")
    return r


def timeline_problems(d):
    """[(feature, error or warning)] for every feature that reports one."""
    info = d.tool("inspect_design", measure=False, sketches=False)
    out = []
    for f in info.get("timeline", []) if isinstance(info, dict) else []:
        for key in ("error", "warning"):
            if f.get(key):
                out.append((f.get("name") or f.get("id"), f"{key}: {f[key]}"))
    return out


def measure(d, bodies=None):
    """{body: {"volume", "bbox": (min, max), "faces", "closed"}} from the
    exact B-rep."""
    m = d.measure(summary=True)
    out = {}
    for b in m.get("bodies", []):
        if bodies and b["name"] not in bodies:
            continue
        out[b["name"]] = {"volume": b["volume_mm3"], "faces": b.get("faces"),
                          "closed": b.get("closed"),
                          "bbox": (tuple(b["bbox"]["min"]), tuple(b["bbox"]["max"]))}
    return out


def expect(d, body, volume=None, bbox=None, faces=None, rel=1e-4, abs_mm=1e-3):
    """Raise unless `body` measures what you worked out by hand. A cut that
    misses still reports success: only a measured volume that matches your
    number proves it landed. bbox is ((x0, y0, z0), (x1, y1, z1))."""
    m = measure(d).get(body)
    if m is None:
        raise SolidCraftError(f"no body named {body!r} (bodies: {list(measure(d))})")
    if not m["closed"]:
        raise SolidCraftError(f"{body}: not a closed solid")
    if volume is not None and abs(m["volume"] - volume) > max(rel * abs(volume), 1e-6):
        raise SolidCraftError(f"{body}: volume {m['volume']:.3f} mm^3, expected {volume:.3f}")
    if faces is not None and m["faces"] != faces:
        raise SolidCraftError(f"{body}: {m['faces']} faces, expected {faces}")
    if bbox is not None:
        got = np.array(m["bbox"], float)
        if np.abs(got - np.array(bbox, float)).max() > abs_mm:
            raise SolidCraftError(f"{body}: bbox {got.round(3).tolist()}, expected {bbox}")
    return m


def print_faces(d, faces):
    """Mark the face each body prints on: {body: (x, y, z) on that face}.
    Exports lay each body on its face at Z = 0, and the marks follow
    parameter changes. Raises unless every body has one."""
    for body, point in faces.items():
        d.call("body.print_face", body=body, point=list(map(float, point)))
    r = d.call("body.print_faces")
    if not r.get("all_set"):
        missing = [b["body"] for b in r.get("bodies", []) if b.get("status") != "set"]
        raise SolidCraftError(f"no print face (or a lost one) on: {missing}")
    return r


def read_3mf(path):
    """[(object name, indexed trimesh)] for each build item of a 3MF, with
    its transforms applied (components in other model files too, as Bambu
    project files have them). Indexed, so nothing gets re-welded."""
    root_part = "/3D/3dmodel.model"
    with zipfile.ZipFile(path) as z:
        models = {"/" + n.lstrip("/"): ET.fromstring(z.read(n))
                  for n in z.namelist() if n.endswith(".model")}
    objs = {(part, o.get("id")): o for part, m in models.items() for o in m.iter(NS + "object")}

    def mat(t):
        if not t:
            return np.eye(4)
        v = [float(x) for x in t.split()]
        m = np.eye(4)
        m[:3, :3] = np.array(v[:9]).reshape(3, 3).T
        m[:3, 3] = v[9:12]
        return m

    def mesh_of(part, oid, xf):
        o = objs[(part, oid)]
        mesh = o.find(NS + "mesh")
        if mesh is not None:
            v = np.array([[float(e.get(k)) for k in "xyz"] for e in mesh.iter(NS + "vertex")])
            f = np.array([[int(e.get(k)) for k in ("v1", "v2", "v3")]
                          for e in mesh.iter(NS + "triangle")])
            return [trimesh.Trimesh(v, f, process=False).apply_transform(xf)]
        out = []
        for c in o.iter(NS + "component"):
            sub = c.get(PROD + "path") or part
            out += mesh_of(sub, c.get("objectid"), xf @ mat(c.get("transform")))
        return out

    items = []
    for it in models[root_part].iter(NS + "item"):
        o = objs[(root_part, it.get("objectid"))]
        parts = mesh_of(root_part, it.get("objectid"), mat(it.get("transform")))
        m = parts[0] if len(parts) == 1 else trimesh.util.concatenate(parts)
        items.append((o.get("name") or it.get("objectid"), m))
    return items


def _bodies(d, bodies):
    return list(bodies) if bodies else list(measure(d))


def _export_one(d, body, path, **opts):
    r = d.call("file.export", path=os.path.abspath(path), bodies=[body], **opts)
    for w in r.get("warnings", []) if isinstance(r, dict) else []:
        if "print face" in w:
            raise SolidCraftError(f"{body}: {w}")
    return r


def export_parts(d, out_dir, bodies=None, quality="fine", stl=True, check=1):
    """Each body laid on its print face (see print_faces), as {body: indexed
    trimesh}, checked to be one watertight piece (check=None skips that).
    Writes out_dir/<body>.stl in print pose too, for people. The meshes are
    what project3mf.write_project wants."""
    os.makedirs(out_dir, exist_ok=True)
    marks = {b["body"]: b.get("status") for b in d.call("body.print_faces").get("bodies", [])}
    out = {}
    for body in _bodies(d, bodies):
        if marks.get(body) != "set":
            raise SolidCraftError(f"{body} has no print face: call print_faces first")
        tmp = os.path.join(out_dir, f".{_slug(body)}.3mf")
        _export_one(d, body, tmp, lay_on_print_faces=True, quality=quality)
        ((_, mesh),) = read_3mf(tmp)
        os.remove(tmp)
        if stl:
            mesh.export(os.path.join(out_dir, f"{_slug(body)}.stl"))
        if check is not None:
            check_part(mesh, body, check)
        if abs(mesh.bounds[0][2]) > 1e-3:
            raise SolidCraftError(f"{body}: not lying on the bed (min z {mesh.bounds[0][2]:.3f})")
        out[body] = mesh
    return out


def export_assembled(d, out_dir, bodies=None, quality="fine"):
    """Each body where the model has it (for fit checks, sweeps and renders),
    as {body: path of out_dir/<body>.stl}."""
    os.makedirs(out_dir, exist_ok=True)
    out = {}
    for body in _bodies(d, bodies):
        path = os.path.join(out_dir, f"{_slug(body)}.stl")
        _export_one(d, body, path, quality=quality)
        out[body] = path
    return out


def export_step(d, path, bodies=None):
    """A STEP file for other CAD programs."""
    args = {"path": os.path.abspath(path)}
    if bodies:
        args["bodies"] = list(bodies)
    return d.call("file.export", **args)


def interference(d, bodies=None, exclude=()):
    """Exact (B-rep) overlaps: [(a, b, volume mm^3)]. Raises if a pair could
    not be checked, so an empty list really means clear. exclude: [(a, b)]
    pairs that overlap on purpose (a press-fit pin)."""
    args = {}
    if bodies:
        args["bodies"] = list(bodies)
    if exclude:
        args["exclude_pairs"] = [list(p) for p in exclude]
    r = d.call("inspect.interference", **args)
    if r.get("unchecked") or r.get("truncated") or r.get("budget_exceeded"):
        raise SolidCraftError(f"interference check incomplete: {r.get('unchecked')}")
    return [(i["a"], i["b"], i.get("volume_mm3", i.get("volume", 0.0)))
            for i in r.get("interferences", [])]


def assert_clear(d, bodies=None, exclude=()):
    """Raise if any two bodies overlap."""
    hits = interference(d, bodies, exclude)
    if hits:
        raise SolidCraftError("bodies overlap: " + ", ".join(
            f"{a} x {b} {v:.3f} mm^3" for a, b, v in hits))


def clearance(d, a, b):
    """The exact minimum distance between two bodies in mm (0 when they touch
    or overlap): the real gap of a fit, not a mesh estimate."""
    r = d.call("inspect.clearance", pairs=[[a, b]], nearest=1)
    if r.get("unchecked_count"):
        raise SolidCraftError(f"clearance {a}/{b} not measured: {r.get('unchecked')}")
    if r.get("overlaps"):
        return 0.0
    for n in r.get("nearest", {}).get(a, []):
        if n["body"] == b:
            return float(n["distance_mm"])
    for n in r.get("near", []):
        if {n["a"], n["b"]} == {a, b}:
            return float(n["distance_mm"])
    raise SolidCraftError(f"clearance {a}/{b}: no distance in the reply")


def thin_walls(d, min_wall=0.8):
    """{body: thinnest wall in mm} measured on the exact faces, and raises if
    any body has walls thinner than min_wall (about two line widths: 0.8 mm
    for a 0.4 mm nozzle)."""
    r = d.call("inspect.thickness", min=float(min_wall))
    d.call("inspect.thickness", clear=True)
    out, thin = {}, []
    for b in r.get("bodies", []):
        t = (b.get("thinnest") or {}).get("thickness")
        out[b["body"]] = t
        if t is not None and t < min_wall - 1e-6:
            p = ", ".join(f"{c:.1f}" for c in b["thinnest"]["point"])
            thin.append(f"{b['body']}: {t:.2f} mm at ({p})")
    if thin:
        raise SolidCraftError(f"walls under {min_wall} mm: " + ", ".join(thin))
    return out


def split_mesh(src):
    """The separate shells of a mesh file (or trimesh), largest volume first.
    An STL that holds several parts is one mesh to SolidCraft, and
    mesh.convert's reconstruct refuses more than one shell."""
    mesh = src if isinstance(src, trimesh.Trimesh) else trimesh.load(src, force="mesh")
    shells = mesh.split(only_watertight=False)
    bad = [i for i, s in enumerate(shells) if not s.is_watertight]
    if bad:
        raise SolidCraftError(f"shells {bad} aren't watertight: repair the mesh first")
    return sorted(shells, key=lambda s: -s.volume)


def _why(e):
    """The error text inside a failed batch's reply, not the whole reply."""
    import re
    m = re.search(r'"error":\s*"((?:[^"\\]|\\.)*)"', str(e))
    return (m.group(1) if m else str(e))[:300]


def _convert(d, path, name, method):
    r = run(d, [step("file.insert_mesh", path=os.path.abspath(path), name=f"{name} mesh"),
                step("mesh.convert", body=name, method=method, name=f"{name} solid")])
    made = r["results"][1].get("created_bodies")
    if made != [name]:                      # the body takes the file's stem; rename doesn't stick
        raise SolidCraftError(f"{path}: converted body is {made}, expected [{name!r}]")


def import_mesh(d, src, out_dir, names=None, clean=0.002,
                methods=("reconstruct", "standard"), max_dev=0.05):
    """Bring a supplied mesh (STL, 3MF, OBJ) into the open design as editable
    solids, one body per shell, where the file had them.

    names: one per shell, largest volume first (default: the file's stem,
    numbered when there are several). Each shell is written to
    out_dir/<name>.stl, because the converted body is named after that file.
    For each shell it tries, in a scratch session: the raw shell with each of
    `methods`, then the shell cleaned with clean_mesh(clean) (None skips
    that) with each. A try counts only if it converts, exports at fine
    quality and its surface stays within max_dev mm of the shell it came
    from: reconstruct can "succeed" with a broken or misfitted solid. The
    first that passes goes into `d`.

    Returns {name: {"method", "cleaned" (tol or None), "volume_mesh",
    "volume_solid", "faces", "max_dev", "tried": [(cleaned, method, why)]}}.
    The result is a faceted or partly fitted solid: no parameters, curved
    areas as facets. Set print faces afterwards, once you know how it prints."""
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(src))[0] if isinstance(src, str) else "Part"
    shells = split_mesh(src)
    if names is None:
        names = [stem] if len(shells) == 1 else [f"{stem} {i + 1}" for i in range(len(shells))]
    if len(names) != len(shells):
        raise SolidCraftError(f"{len(shells)} shells (volumes "
                              f"{[round(s.volume, 1) for s in shells]}), {len(names)} names")
    for n in names:
        if not n or any(not (c.isalnum() or c in " -_") for c in n):
            raise SolidCraftError(f"body name {n!r}: use letters, digits, spaces, - and _")
    report = {}
    for shell, name in zip(shells, names):
        path = os.path.join(out_dir, f"{name}.stl")
        if isinstance(src, str) and os.path.abspath(path) == os.path.abspath(src):
            raise SolidCraftError(f"{path} would overwrite the supplied file: "
                                  "pass other names or another out_dir")
        tries = [(None, m) for m in methods]
        if clean:
            tries += [(clean, m) for m in methods]
        tried, won = [], None
        for tol, method in tries:
            try:
                mesh = shell if tol is None else clean_mesh(shell, tol)
            except ValueError as e:             # cleaning broke the shell: record it, try the next
                tried.append((tol, method, str(e)[:300]))
                continue
            mesh.export(path)
            with session(allow=[out_dir]) as s:
                try:
                    _convert(s, path, name, method)
                    tmp = os.path.join(out_dir, f".{_slug(name)}.check.stl")
                    _export_one(s, name, tmp, quality="fine")
                    solid = trimesh.load(tmp, force="mesh")
                    os.remove(tmp)
                except Exception as e:      # SolidCraft refused it, or it won't tessellate
                    tried.append((tol, method, _why(e)))
                    continue
                dev = deviation(solid, shell)[0]
                if dev > max_dev:
                    tried.append((tol, method, f"surface {dev:.3f} mm from the mesh (> {max_dev})"))
                    continue
                won = (tol, method, dev, measure(s)[name])
                break
        if won is None:
            raise SolidCraftError(f"{name}: no conversion passed: {tried}")
        tol, method, dev, m = won
        _convert(d, path, name, method)     # path holds the winning mesh: the loop stopped there
        expect(d, name, volume=m["volume"], rel=1e-6)
        report[name] = {"method": method, "cleaned": tol, "volume_mesh": float(shell.volume),
                        "volume_solid": m["volume"], "faces": m["faces"], "max_dev": dev,
                        "tried": tried}
    return report


def _hash(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _stamp_path(path):
    return os.path.join(os.path.dirname(os.path.abspath(path)),
                        f".{os.path.basename(path)}.sha256")


def edited_since_saved(path):
    """True when the .sc was changed (in the app, say) after save() last
    wrote it; False when untouched or never written."""
    stamp = _stamp_path(path)
    if not (os.path.exists(path) and os.path.exists(stamp)):
        return False
    return open(stamp).read().strip() != _hash(path)


def save(d, path, force=False):
    """Save the design as .sc. Refuses to overwrite a .sc that was edited
    after the last save() (someone changed it in the app): open that one
    instead, or pass force=True, which moves the edited file to archive/
    first."""
    path = os.path.abspath(path)
    if os.path.exists(path):
        if edited_since_saved(path) or not os.path.exists(_stamp_path(path)):
            if not force:
                raise SolidCraftError(
                    f"{os.path.basename(path)} was changed outside this script; open it with "
                    "session(path) and edit it there, or save(force=True) to archive it and replace it")
            arch = os.path.join(os.path.dirname(path), "archive")
            os.makedirs(arch, exist_ok=True)
            stem, ext = os.path.splitext(os.path.basename(path))
            shutil.move(path, os.path.join(arch, f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}{ext}"))
    d.tool("save", path=path)
    with open(_stamp_path(path), "w") as f:
        f.write(_hash(path))
    return path


def _slug(name):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_").lower() or "body"
