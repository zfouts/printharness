"""The OpenSCAD wrapper: one render per export, warnings surfaced, failures raised."""
import pytest
from conftest import runs

import printharness.openscad as osc

# writes a 10 mm cube as OFF to the -o path; prints whatever FAKE_STDERR holds
FAKE = '''
out = sys.argv[sys.argv.index("-o") + 1]
sys.stderr.write(os.environ.get("FAKE_STDERR", ""))
if os.environ.get("FAKE_EXIT"):
    sys.exit(int(os.environ["FAKE_EXIT"]))
v = [(x, y, z) for z in (0, 10) for y in (0, 10) for x in (0, 10)]
f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
with open(out, "w") as o:
    o.write("OFF\\n8 6 0\\n" + "".join(f"{a} {b} {c}\\n" for a, b, c in v)
            + "".join("4 " + " ".join(map(str, q)) + "\\n" for q in f))
'''


@pytest.fixture
def scad(fake_app, monkeypatch, tmp_path):
    app = fake_app("openscad", FAKE)
    monkeypatch.setattr(osc, "OPENSCAD", app)
    (tmp_path / "x.scad").write_text("cube(10);")
    return app, str(tmp_path / "x.scad"), tmp_path


def test_export_renders_once_and_writes_stl(scad):
    app, src, tmp = scad
    mesh = osc.export(src, str(tmp / "out" / "x.stl"), part="lid", defines={"size": (1, 2)})
    assert mesh.is_watertight and abs(mesh.volume - 1000) < 1e-6
    assert (tmp / "out" / "x.stl").exists() and not (tmp / "out" / "x.off").exists()
    (line,) = runs(app)
    assert "--backend=manifold" in line and "size=[1, 2]" in line and 'part="lid"' in line


def test_warnings_are_raised_or_fatal(scad, monkeypatch):
    _, src, tmp = scad
    monkeypatch.setenv("FAKE_STDERR", "WARNING: Ignoring unknown variable 'sise'\n")
    with pytest.warns(osc.OpenSCADWarning, match="sise"):
        osc.export(src, str(tmp / "a.stl"))
    with pytest.raises(RuntimeError, match="sise"):
        osc.export(src, str(tmp / "b.stl"), strict=True)


def test_errors_raise(scad, monkeypatch):
    _, src, tmp = scad
    monkeypatch.setenv("FAKE_STDERR", 'ERROR: Assertion \'false\' failed: "unknown part: lidd"\n')
    with pytest.raises(RuntimeError, match="unknown part"):
        osc.export(src, str(tmp / "a.stl"), part="lidd")
    monkeypatch.setenv("FAKE_STDERR", "")
    monkeypatch.setenv("FAKE_EXIT", "1")
    with pytest.raises(RuntimeError):
        osc.export(src, str(tmp / "a.stl"))


def test_literals():
    lit = osc._literal
    assert lit((1, 2.5, [3, "a"])) == '[1, 2.5, [3, "a"]]'
    assert lit(True) == "true" and lit(None) == "undef"
    assert lit('say "hi" \\ ok') == '"say \\"hi\\" \\\\ ok"'
    np = pytest.importorskip("numpy")
    assert lit(np.array([1.5, 2.0])) == "[1.5, 2.0]" and lit(np.float64(0.25)) == "0.25"
