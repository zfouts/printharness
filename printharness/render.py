"""Blender renders: stills and slow turntable GIFs.

    from printharness.render import scene, obj, still, stills, turntable

    spec = scene([obj("out/render/tray.stl", (0.08, 0.16, 0.30)),
                  obj("out/render/lid.stl", (0.85, 0.85, 0.82), offset=(0, 0, 40))])
    still(spec, "renders/hero.png", view=(-55, 24))
    stills(spec, {"renders/front.png": (-90, 10), "renders/top.png": (-90, 80)})
    turntable(spec, "renders/spin.gif", frames=72)

One Blender at a time, enforced: every run takes a lock file first, so
renders started from parallel scripts or agents queue up instead of running
together (parallel Blenders have wedged a machine badly enough to need a
reboot). Each run builds the scene once and renders all its shots, so batch
stills with stills() and turntables run in a single Blender. A run fails
loudly: a Python error inside Blender, a non-zero exit or a missing output
raises RuntimeError with the end of Blender's log.

Azimuth 0 looks from +X, 90 from +Y. Keep parts darker than the white floor
or they vanish.
"""
import collections
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

from .apps import BLENDER, FFMPEG

SCENE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_scene.py")
LOCK = os.environ.get("PRINTHARNESS_BLENDER_LOCK",
                      os.path.join(tempfile.gettempdir(), "printharness-blender.lock"))


def obj(stl, color, offset=(0, 0, 0), frame="print", metal=False):
    """One mesh in the scene; colours are linear RGB 0-1."""
    return {"stl": os.path.abspath(stl), "color": list(color), "offset": list(offset),
            "frame": frame, "metal": metal}


def scene(objects, **extra):
    """A render spec; extra keys (zoom, light, exposure, ...) pass straight
    through to blender_scene.py."""
    return dict(extra, objects=list(objects))


@contextlib.contextmanager
def blender_lock(wait_message=True):
    """Hold the machine-wide Blender lock (an flock on LOCK) for the block."""
    try:
        import fcntl
    except ImportError:                     # Windows: no flock; renders aren't guarded
        yield
        return
    with open(LOCK, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if wait_message:
                print("waiting for another Blender render to finish...", file=sys.stderr,
                      flush=True)
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _stamp(path):
    try:
        return os.stat(path).st_mtime_ns
    except FileNotFoundError:
        return None


def _run(spec, on_saved=None):
    """Render every shot in spec in one Blender; raise unless each output was
    written. on_saved(path) is called as each shot finishes."""
    outs = [s["out"] for s in spec.get("shots") or [spec]]
    before = {o: _stamp(o) for o in outs}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(spec, f)
    tail = collections.deque(maxlen=60)
    try:
        with blender_lock():
            p = subprocess.Popen([BLENDER, "-b", "--python-exit-code", "1", "-P", SCENE,
                                  "--", f.name], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, errors="replace")
            with p.stdout:
                for line in p.stdout:
                    tail.append(line.rstrip())
                    if line.startswith("printharness saved: ") and on_saved:
                        on_saved(line.split(": ", 1)[1].strip())
            code = p.wait()
    finally:
        os.remove(f.name)
    missing = [o for o in outs if _stamp(o) is None or _stamp(o) == before[o]]
    if code or missing:
        raise RuntimeError(f"Blender exit {code}; not written: {missing or 'none'}\n"
                           + "\n".join(tail))


def _shot(out, view, zoom=None, **extra):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    s = dict(extra, out=os.path.abspath(out), view=list(view))
    if zoom is not None:
        s["zoom"] = zoom
    return s


def still(spec, out, view=(-55, 24), zoom=None, res=1100, samples=48, device="cpu"):
    """One PNG. A CPU still at 1100 px and 48 samples takes about 10-15 s."""
    return stills(spec, {out: view}, zoom=zoom, res=res, samples=samples, device=device)[0]


def stills(spec, shots, zoom=None, res=1100, samples=48, device="cpu", progress=None):
    """Several PNGs from one Blender run (the scene is built once).
    shots: {out: view} or {out: {"view": ..., "zoom": ..., "res": ...}}."""
    batch = []
    for out, v in shots.items():
        extra = dict(v) if isinstance(v, dict) else {"view": v}
        batch.append(_shot(out, extra.pop("view", (-55, 24)), extra.pop("zoom", zoom),
                           **extra))
    _run(dict(spec, shots=batch, res=res, samples=samples, device=device),
         on_saved=progress)
    return [s["out"] for s in batch]


def turntable(spec, out, frames=72, elevation=24, start=-90, zoom=None, res=640, samples=20,
              fps=12, width=560, frames_dir=None, progress=print):
    """A looping GIF orbiting the scene, rendered in one Blender run. 72
    frames is 5 degrees a step; at 12 fps one turn takes 6 s. Frames are kept
    in frames_dir (default: next to the GIF, in <name>_frames/)."""
    d = frames_dir or os.path.splitext(os.path.abspath(out))[0] + "_frames"
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    shots = {f"{d}/{i:03d}.png": (start + 360 * i / frames, elevation) for i in range(frames)}
    done = []

    def saved(path):
        done.append(path)
        if progress:
            progress(f"{os.path.basename(out)}: frame {len(done)}/{frames}")

    stills(spec, shots, zoom=zoom, res=res, samples=samples, progress=saved)
    return gif(d, out, fps=fps, width=width)


def gif(frames_dir, out, fps=12, width=560):
    """Frames (000.png, 001.png, ...) -> GIF with a generated palette."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    pal = os.path.join(frames_dir, "palette.png")
    src = ["-framerate", str(fps), "-i", os.path.join(frames_dir, "%03d.png")]
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *src, "-vf",
                    f"scale={width}:-1:flags=lanczos,palettegen=stats_mode=diff", pal], check=True)
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", *src, "-i", pal, "-lavfi",
                    f"scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=sierra2_4a",
                    "-loop", "0", out], check=True)
    return out
