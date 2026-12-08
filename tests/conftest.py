"""Shared test helpers: stand-in apps, so the wrappers around OpenSCAD,
Blender and OrcaSlicer can be tested on any machine."""
import os
import stat
import sys
import textwrap

import pytest
import trimesh


def cube(size, at=(0, 0, 0)):
    m = trimesh.creation.box(extents=size)
    m.apply_translation(at)
    return m


@pytest.fixture
def fake_app(tmp_path):
    """fake_app(name, body) -> path of an executable Python script; body sees
    sys.argv and a LOG path (appends one line per run)."""
    def make(name, body):
        path = tmp_path / name
        log = tmp_path / f"{name}.log"
        path.write_text(f"#!{sys.executable}\nimport sys, os, json, time\nLOG = {str(log)!r}\n"
                        "open(LOG, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                        + textwrap.dedent(body))
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)
    return make


def runs(app_path):
    """The argument lines a fake app was run with."""
    log = app_path + ".log"
    return open(log).read().splitlines() if os.path.exists(log) else []
