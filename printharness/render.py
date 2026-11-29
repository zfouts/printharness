"""Blender renders: stills and slow turntable GIFs. Always serial: never run
several Blenders at once (parallel Blenders have wedged a machine badly
enough to need a reboot).

    from printharness.render import scene, obj, still, turntable

    spec = scene([obj("out/render/tray.stl", (0.08, 0.16, 0.30)),
                  obj("out/render/lid.stl", (0.85, 0.85, 0.82), offset=(0, 0, 40))])
    still(spec, "renders/hero.png", view=(-55, 24))
    turntable(spec, "renders/spin.gif", frames=72)

Azimuth 0 looks from +X, 90 from +Y. Keep parts darker than the white floor
or they vanish.
"""
import json
import os
import shutil
import subprocess
import tempfile

from .apps import BLENDER, FFMPEG

SCENE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_scene.py")


def obj(stl, color, offset=(0, 0, 0), frame="print", metal=False):
    """One mesh in the scene; colours are linear RGB 0-1."""
    return {"stl": os.path.abspath(stl), "color": list(color), "offset": list(offset),
            "frame": frame, "metal": metal}


def scene(objects, **extra):
    """A render spec; extra keys (zoom, light, exposure, ...) pass straight
    through to blender_scene.py."""
    return dict(extra, objects=list(objects))


def _run(spec):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(spec, f)
    try:
        subprocess.run([BLENDER, "-b", "-P", SCENE, "--", f.name], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        os.remove(f.name)


def still(spec, out, view=(-55, 24), zoom=None, res=1100, samples=48, device="cpu"):
    """One PNG. A CPU still at 1100 px and 48 samples takes about 10-15 s."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    s = dict(spec, out=os.path.abspath(out), view=list(view), res=res, samples=samples,
             device=device)
    if zoom is not None:
        s["zoom"] = zoom
    _run(s)
    return out


def turntable(spec, out, frames=72, elevation=24, start=-90, zoom=None, res=640, samples=20,
              fps=12, width=560, frames_dir=None, progress=print):
    """A looping GIF orbiting the scene. 72 frames is 5 degrees a step, about
    2.5 s a frame on CPU; at 12 fps one turn takes 6 s. Frames are kept in
    frames_dir (default: next to the GIF, in <name>_frames/)."""
    d = frames_dir or os.path.splitext(os.path.abspath(out))[0] + "_frames"
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for i in range(frames):
        still(spec, f"{d}/{i:03d}.png", view=(start + 360 * i / frames, elevation), zoom=zoom,
              res=res, samples=samples)
        if progress:
            progress(f"{os.path.basename(out)}: frame {i + 1}/{frames}")
    return gif(d, out, fps=fps, width=width)


def gif(frames_dir, out, fps=12, width=560):
    """Frames (000.png, 001.png, ...) -> GIF with a generated palette."""
    pal = os.path.join(frames_dir, "palette.png")
    src = ["-framerate", str(fps), "-i", os.path.join(frames_dir, "%03d.png")]
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *src, "-vf",
                    f"scale={width}:-1:flags=lanczos,palettegen=stats_mode=diff", pal], check=True)
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *src, "-i", pal, "-lavfi",
                    f"scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=sierra2_4a",
                    "-loop", "0", out], check=True)
    return out
