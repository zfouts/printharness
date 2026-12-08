"""Slice project 3MFs with the OrcaSlicer CLI: proves every plate slices and
reports grams and time per plate.

    python -m printharness.slicecheck out/thing.3mf [more.3mf ...]
    python -m printharness.slicecheck --machine m.json --process p.json --filament f.json x.3mf

    from printharness.slicecheck import check
    plates = check("out/thing.3mf")   # raises unless every plate sliced

Uses a throwaway --datadir, so your Orca config is never touched, and a
minimal scratch profile (the CLI can't resolve the packed system presets):
0.2 mm layers, 2 walls, 15 % infill, 256 x 256 bed, PLA at 1.24 g/cm3, speeds
of a fast CoreXY printer. Per-object settings baked into the 3MF (walls,
infill, supports, brim) still apply. Times are this profile's estimate; your
slicer with your printer's profile will differ somewhat. For real numbers,
pass your own machine/process/filament profiles as JSON files. They must be
complete ("inherits": "", every key present): the CLI can't resolve
inherited system presets.
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree

from .apps import ORCASLICER

MACHINE = {"type": "machine", "from": "User", "inherits": "", "name": "scratch 256",
           "printable_area": ["0x0", "256x0", "256x256", "0x256"],
           "printable_height": "256", "nozzle_diameter": ["0.4"],
           "layer_change_gcode": "G92 E0", "use_relative_e_distances": "1",
           "machine_max_acceleration_x": ["20000"], "machine_max_acceleration_y": ["20000"],
           "machine_max_acceleration_extruding": ["20000"],
           "machine_max_speed_x": ["500"], "machine_max_speed_y": ["500"]}
PROCESS = {"type": "process", "from": "User", "inherits": "", "name": "scratch 0.2",
           "layer_height": "0.2", "initial_layer_print_height": "0.2",
           "wall_loops": "2", "sparse_infill_density": "15%", "enable_support": "0",
           "outer_wall_speed": "200", "inner_wall_speed": "300", "sparse_infill_speed": "270",
           "internal_solid_infill_speed": "250", "top_surface_speed": "200",
           "gap_infill_speed": "250", "travel_speed": "500", "initial_layer_speed": "50",
           "initial_layer_infill_speed": "105", "default_acceleration": "10000",
           "outer_wall_acceleration": "5000", "top_surface_acceleration": "2000",
           "initial_layer_acceleration": "500"}
FILAMENT = {"type": "filament", "from": "User", "inherits": "", "name": "PLA 1.24",
            "filament_density": ["1.24"], "filament_diameter": ["1.75"],
            "filament_max_volumetric_speed": ["21"]}


def slice_project(path, machine=None, process=None, filament=None):
    """Slice every plate. Returns (exit code, {plate gcode name: (grams, time,
    support features)}). An empty dict means nothing sliced."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out")
        os.makedirs(out)
        files = []
        for name, prof in (("m", machine or MACHINE), ("p", process or PROCESS),
                           ("f", filament or FILAMENT)):
            files.append(os.path.join(tmp, f"{name}.json"))
            with open(files[-1], "w") as f:
                json.dump(prof, f)
        r = subprocess.run([ORCASLICER, "--datadir", os.path.join(tmp, "data"),
                            "--load-settings", f"{files[0]};{files[1]}",
                            "--load-filaments", files[2], "--arrange", "0", "--slice", "0",
                            "--outputdir", out, path], capture_output=True, text=True)
        res = {}
        for g in sorted(glob.glob(os.path.join(out, "*.gcode"))):
            with open(g, errors="ignore") as f:
                txt = f.read()
            grams = re.search(r"total filament weight \[g\] : ([\d.]+)|filament used \[g\] = ([\d.]+)", txt)
            t = re.search(r"estimated printing time \(normal mode\) = (.+)", txt)
            sup = len(re.findall(r";TYPE:Support|; FEATURE: Support", txt))
            res[os.path.basename(g)] = (grams and float(grams.group(1) or grams.group(2)),
                                        t and t.group(1).strip(), sup)
        if not res:
            sys.stderr.write(r.stdout[-1500:] + r.stderr[-1500:])
        return r.returncode, res


def plate_count(path):
    """Plates with at least one object in a project 3MF, from
    Metadata/model_settings.config; None for a plain 3MF without one."""
    with zipfile.ZipFile(path) as z:
        if "Metadata/model_settings.config" not in z.namelist():
            return None
        root = ElementTree.fromstring(z.read("Metadata/model_settings.config"))
    return sum(1 for p in root.iter("plate") if p.find("model_instance") is not None)


def check(path, machine=None, process=None, filament=None):
    """Slice and insist on success: exit 0, and one G-code per plate that has
    objects on it. Returns {plate: (grams, time, support features)}."""
    code, res = slice_project(path, machine, process, filament)
    want = plate_count(path)
    problems = []
    if code:
        problems.append(f"OrcaSlicer exited {code}")
    if not res:
        problems.append("nothing sliced")
    elif want is not None and len(res) != want:
        problems.append(f"{len(res)} of {want} plates sliced")
    if problems:
        raise RuntimeError(f"{os.path.basename(path)}: " + "; ".join(problems))
    return res


def _profile(path):
    if path is None:
        return None
    with open(path) as f:
        prof = json.load(f)
    if prof.get("inherits"):
        raise SystemExit(f"{path} inherits '{prof['inherits']}': the CLI needs a complete "
                         "profile (flatten it first)")
    return prof


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m printharness.slicecheck",
                                 description="Slice project 3MFs with the OrcaSlicer CLI.")
    ap.add_argument("paths", nargs="+", metavar="3mf")
    ap.add_argument("--machine", help="machine profile JSON (default: scratch 256 mm CoreXY)")
    ap.add_argument("--process", help="process profile JSON (default: scratch 0.2 mm)")
    ap.add_argument("--filament", help="filament profile JSON (default: PLA 1.24 g/cm3)")
    a = ap.parse_args(argv)
    profiles = [_profile(a.machine), _profile(a.process), _profile(a.filament)]
    ok = True
    for path in a.paths:
        try:
            res = check(path, *profiles)
            print(f"{os.path.basename(path)}: ok")
        except RuntimeError as e:
            print(f"FAILED {e}")
            res, ok = {}, False
        for plate, (grams, t, sup) in res.items():
            print(f"  {plate}: {grams} g, {t}" + (f", {sup} support features" if sup else ""))
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
