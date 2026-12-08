"""Export parts from an OpenSCAD file and check them.

    from printharness.openscad import export
    mesh = export("thing.scad", "out/thing_lid.stl", part="lid")

Each export renders once, to an indexed OFF (what the 3MF writer wants),
writes the STL from that mesh (for people), and insists the part is one
watertight body. OpenSCAD's warnings are raised as OpenSCADWarning so they
can't scroll past unseen; strict=True turns them into errors.
"""
import os
import subprocess
import warnings

import trimesh

from .apps import OPENSCAD
from .meshcheck import check_part


class OpenSCADWarning(UserWarning):
    """A WARNING (or DEPRECATED) line from OpenSCAD."""


def run(scad, out, defines=None, strict=False):
    """Render scad to out (format from the extension) with -D overrides.
    Returns OpenSCAD's warning lines; they are also raised as OpenSCADWarning,
    or as errors with strict=True."""
    cmd = [OPENSCAD, "--backend=manifold"]
    for k, v in (defines or {}).items():
        cmd += ["-D", f"{k}={_literal(v)}"]
    r = subprocess.run(cmd + ["-o", out, scad], capture_output=True, text=True)
    if r.returncode or "ERROR" in r.stderr:
        raise RuntimeError(f"OpenSCAD failed on {out}:\n{r.stderr[-1500:]}")
    found = [line.strip() for line in r.stderr.splitlines()
             if line.lstrip().startswith(("WARNING", "DEPRECATED"))]
    if found:
        msg = f"OpenSCAD warnings on {os.path.basename(out)}:\n  " + "\n  ".join(found)
        if strict:
            raise RuntimeError(msg)
        warnings.warn(msg, OpenSCADWarning, stacklevel=2)
    return found


def _literal(v):
    """A Python value as an OpenSCAD literal: strings, bools, numbers, None
    (undef) and lists or tuples (vectors) of them, nested."""
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "undef"
    if hasattr(v, "tolist"):                        # numpy arrays and scalars
        return _literal(v.tolist())
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_literal(x) for x in v) + "]"
    return repr(v)


def export(scad, stl, part=None, defines=None, bodies=1, strict=False):
    """Export one part to stl and return its indexed mesh, checked to be
    watertight with `bodies` separate pieces (None to skip that check). The
    STL is written before the check, so a failing part can be inspected."""
    d = dict(defines or {})
    if part is not None:
        d["part"] = part
    os.makedirs(os.path.dirname(os.path.abspath(stl)), exist_ok=True)
    off = os.path.splitext(stl)[0] + ".off"
    try:
        run(scad, off, d, strict)
        mesh = trimesh.load(off, process=False)
    finally:
        if os.path.exists(off):
            os.remove(off)
    mesh.export(stl)
    check_part(mesh, part or os.path.basename(stl), bodies)
    return mesh
