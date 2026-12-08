"""The slice check fails unless every plate slices."""
import pytest

import printharness.slicecheck as sc
from conftest import cube
from printharness.project3mf import Placed, write_project

# writes one G-code per plate (FAKE_PLATES of them) into --outputdir
FAKE = '''
out = sys.argv[sys.argv.index("--outputdir") + 1]
for i in range(int(os.environ.get("FAKE_PLATES", "2"))):
    open(f"{out}/plate_{i + 1}.gcode", "w").write(
        "; total filament weight [g] : 3.21\\n; estimated printing time (normal mode) = 12m 3s\\n")
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
'''


@pytest.fixture
def project(fake_app, monkeypatch, tmp_path):
    monkeypatch.setattr(sc, "ORCASLICER", fake_app("orca", FAKE))
    path = str(tmp_path / "two.3mf")
    write_project(path, "two", [("1", [Placed("a", cube((20, 20, 5)), (128, 128))]),
                                ("2", [Placed("b", cube((20, 20, 5)), (128, 128))])])
    return path


def test_plate_count(project):
    assert sc.plate_count(project) == 2


def test_all_plates_slice(project):
    res = sc.check(project)
    assert res["plate_1.gcode"] == (3.21, "12m 3s", 0) and len(res) == 2


def test_a_missing_plate_fails(project, monkeypatch):
    monkeypatch.setenv("FAKE_PLATES", "1")
    with pytest.raises(RuntimeError, match="1 of 2 plates sliced"):
        sc.check(project)


def test_a_failed_exit_fails(project, monkeypatch):
    monkeypatch.setenv("FAKE_EXIT", "3")
    with pytest.raises(RuntimeError, match="exited 3"):
        sc.check(project)
    assert not sc.main([project])


def test_profiles_must_be_complete(project, tmp_path):
    p = tmp_path / "m.json"
    p.write_text('{"type": "machine", "inherits": "Bambu Lab P1S 0.4 nozzle"}')
    with pytest.raises(SystemExit, match="inherits"):
        sc.main(["--machine", str(p), project])
