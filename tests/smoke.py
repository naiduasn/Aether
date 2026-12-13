"""Run from the repository root with make test. Requires a Metal device."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def render(name, start, end, samples=2):
    return subprocess.check_output(
        [f"build/{name}", "320", str(start), str(end), str(samples), "-", ".52"]
    )


def test_scene(name, height, frame):
    pair = render(name, frame, frame + 2)
    size = 320 * height * 4
    assert len(pair) == size * 2
    assert min(pair[3::4]) == 255
    assert max(pair[0::4]) - min(pair[0::4]) > 50
    assert pair[:size] != pair[size:]
    assert pair[size:] == render(name, frame + 1, frame + 2)


test_scene("orbit", 180, 0)
test_scene("windward", 134, 705)
opening, gate, dawn = [render("windward", i, i + 1, 1) for i in (0, 445, 558)]
assert len(set([opening, gate, dawn])) == 3
assert sum(opening[2::4]) > sum(opening[::4])
assert sum(dawn[::4]) > sum(dawn[2::4])
with TemporaryDirectory() as temp:
    out = Path(temp) / "image.rgba"
    for params in [
        ("32", "0", "1", "1"),
        ("320", "1", "1", "1"),
        ("320", "0", "1", "0"),
    ]:
        invalid = subprocess.run(["build/orbit", *params, out], capture_output=True)
        assert invalid.returncode > 0 and not out.exists()
    subprocess.run(["build/orbit", "320", "0", "1", "2", out, ".52"], check=True)
    assert out.read_bytes() == render("orbit", 0, 1)
print("Both scenes passed output, motion, repeatability and CLI checks.")
