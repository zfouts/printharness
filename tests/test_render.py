"""Blender runs fail loudly and never overlap."""
import threading

import pytest
from conftest import runs

import printharness.render as render

# writes each shot's PNG (unless FAKE_NO_WRITE), logging when it ran
FAKE = '''
spec = json.load(open(sys.argv[sys.argv.index("--") + 1]))
start = time.time()
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
for shot in spec.get("shots") or [spec]:
    if not os.environ.get("FAKE_NO_WRITE"):
        open(shot["out"], "w").write("png")
    print("printharness saved: " + shot["out"], flush=True)
open(LOG + ".times", "a").write(f"{start} {time.time()}\\n")
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
'''


@pytest.fixture
def blender(fake_app, monkeypatch, tmp_path):
    app = fake_app("blender", FAKE)
    monkeypatch.setattr(render, "BLENDER", app)
    monkeypatch.setattr(render, "LOCK", str(tmp_path / "blender.lock"))
    return app


SPEC = render.scene([])


def test_one_blender_renders_every_shot(blender, tmp_path):
    seen = []
    outs = render.stills(SPEC, {str(tmp_path / "a.png"): (0, 10),
                                str(tmp_path / "b.png"): {"view": (90, 30), "zoom": 1.2}},
                         progress=seen.append)
    assert len(runs(blender)) == 1 and "--python-exit-code 1" in runs(blender)[0]
    assert seen == outs and all(open(o).read() == "png" for o in outs)


def test_a_python_error_or_missing_output_raises(blender, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_EXIT", "1")
    with pytest.raises(RuntimeError, match="Blender exit 1"):
        render.still(SPEC, str(tmp_path / "a.png"))
    monkeypatch.delenv("FAKE_EXIT")
    monkeypatch.setenv("FAKE_NO_WRITE", "1")
    with pytest.raises(RuntimeError, match="not written"):
        render.still(SPEC, str(tmp_path / "b.png"))


def test_a_stale_file_doesnt_count_as_written(blender, tmp_path, monkeypatch):
    old = tmp_path / "old.png"
    old.write_text("from last week")
    monkeypatch.setenv("FAKE_NO_WRITE", "1")
    with pytest.raises(RuntimeError, match="old.png"):
        render.still(SPEC, str(old))


def test_parallel_renders_queue(blender, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_SLEEP", "0.4")
    threads = [threading.Thread(target=render.still, args=(SPEC, str(tmp_path / f"{i}.png")))
               for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    spans = sorted(tuple(map(float, l.split())) for l in open(blender + ".log.times"))
    assert len(spans) == 3
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), spans
