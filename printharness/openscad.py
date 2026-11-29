"""Export parts from an OpenSCAD file and check them.

    from printharness.openscad import export
    mesh = export("thing.scad", "out/thing_lid.stl", part="lid")

Each export writes the STL (for people) and loads an indexed OFF (for the
3MF), then insists the part is one watertight body.
"""
import os
import subprocess

import trimesh

from .apps import OPENSCAD
from .meshcheck import check_part


def run(scad, out, defines=None):
    """Render scad to out (format from the extension) with -D overrides."""
    cmd = [OPENSCAD, "--backend=manifold"]
    for k, v in (defines or {}).items():
        cmd += ["-D", f"{k}={_literal(v)}"]
    r = subprocess.run(cmd + ["-o", out, scad], capture_output=True, text=True)
    if r.returncode or "ERROR" in r.stderr:
        raise RuntimeError(f"OpenSCAD failed on {out}:\n{r.stderr[-1500:]}")
    return r.stderr


def _literal(v):
    if isinstance(v, str):
        return '"' + v.replace('"', '\\"') + '"'
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def export(scad, stl, part=None, defines=None, bodies=1):
    """Export one part to stl and return its indexed mesh (from OFF), checked
    to be watertight with `bodies` separate pieces (None to skip that check)."""
    d = dict(defines or {})
    if part is not None:
        d["part"] = part
    os.makedirs(os.path.dirname(os.path.abspath(stl)), exist_ok=True)
    off = os.path.splitext(stl)[0] + ".off"
    run(scad, stl, d)
    run(scad, off, d)
    mesh = trimesh.load(off, process=False)
    os.remove(off)
    check_part(mesh, part or os.path.basename(stl), bodies)
    return mesh
