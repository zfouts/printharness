"""Where the desktop apps live. Override any of them with an environment
variable; the defaults are the usual macOS install locations."""
import os
import shutil


def _find(env, mac_path, name):
    if os.environ.get(env):
        return os.environ[env]
    if os.path.exists(mac_path):
        return mac_path
    return shutil.which(name) or mac_path


OPENSCAD = _find("OPENSCAD", "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD", "openscad")
BLENDER = _find("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender", "blender")
ORCASLICER = _find("ORCASLICER", "/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer",
                   "orca-slicer")
FFMPEG = _find("FFMPEG", "/opt/homebrew/bin/ffmpeg", "ffmpeg")
