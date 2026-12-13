"""Export Windward's camera, listener and scored towers from CPU math, then ask Director D0.3 to check them.

  python3 -S paths.py DIR

writes DIR/motion.json (half-frame knots in double precision, the camera's right axis, each tower and the
moment the camera's z reaches it), DIR/paths.json (Director D0.3's integer-metre view on a 0.5 s grid) and
DIR/contract.json (that view's SHA-256 pin and Director's lightning marker), then runs director.motion on
them and records its verdict in DIR/director.json. No Metal. The listener is the camera.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FPS, RATE, SECONDS = 24, 48000, 36
# Director D0.3 accepts only this frame name. Its axes match the shader's world (x right of the flight,
# y up, z along it); the origin is the shader's, not the fixture's.
FRAME_ID = "windward.demo.x-right.y-up.z-forward"
GRID = 2  # D0.3 knots per second: integer metres must still rise in z, and 8, 11 and 14 s must be knots
# The transcription in paths.cpp follows these shader sources. Re-check it, then re-pin, after any edit.
SHADERS = {
    "engine/base.metal": "5a523f816b6d10484f259451017b5d9c22cc988b8a808b2ea17f4362c5faa384",
    "examples/windward/world.metal": "eba83d0509b3b32df8486f2e7c2c006131dcd3b29cb0018cfd2faab92c867271",
    "examples/windward/flight.metal": "13a10bc5cfe7a024fbfefd96a8792c60f1904d7e3a4e031f66621d4c9c835185",
}
TOWERS = {4: "pass.tower.1", 9: "pass.tower.2", 12: "pass.tower.3"}


def build(directory):
    exe = directory / "paths"
    subprocess.run(["clang++", "-std=c++17", "-O2", "paths.cpp", "-o", exe], cwd=HERE, check=True)
    return exe


def shader_pins():
    pins = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SHADERS}
    stale = [name for name, pin in pins.items() if pin != SHADERS[name]]
    if stale:
        raise ValueError(f"shader changed since paths.cpp was transcribed: {stale}; got {pins}")
    return pins


def evaluate(directory):
    towers, knots = {}, []
    for row in subprocess.check_output([build(directory)], text=True).splitlines():
        kind, index, *values = row.split()
        if kind == "tower":
            *xyz, abeam = map(float, values)
            towers[TOWERS[int(index)]] = dict(shader_index=int(index), xyz=xyz, camera_abeam_seconds=abeam)
        else:
            if int(index) != len(knots):
                raise ValueError("knots out of order")
            values = list(map(float, values))
            knots.append(dict(seconds=[int(index), 2 * FPS], xyz=values[:3], right=values[3:]))
    if len(knots) != SECONDS * 2 * FPS + 1 or len(towers) != 3:
        raise ValueError("unexpected export")
    return towers, knots


def director_view(towers, knots, timeline_sha256):
    """D0.3's schema: integer metres, decimal-string seconds, stationary towers, camera and listener alike."""
    step = 2 * FPS // GRID
    grid = knots[::step]
    times = [str(k["seconds"][0] // step / GRID).removesuffix(".0") for k in grid]

    def rows(points):
        return [[times[i], times[i + 1], points[i], points[i + 1]] for i in range(len(grid) - 1)]

    eye = rows([[round(v) for v in k["xyz"]] for k in grid])
    paths = {"camera": eye, "listener": eye}
    for name, tower in towers.items():
        paths[name] = rows([[round(v) for v in tower["xyz"]]] * len(grid))
    return dict(motion_version=1, timeline_sha256=timeline_sha256,
                paths={name: dict(frame_id=FRAME_ID, unit="m", intervals=intervals) for name, intervals in paths.items()})


def compact(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def export(directory):
    sys.path.insert(0, str(ROOT))
    try:
        from director.motion import timeline_stamp
        from director.timeline import resolve, unique_object
    finally:
        sys.path.pop(0)
    timeline = ROOT / "director" / "windward.json"
    resolved = resolve(json.loads(timeline.read_text(encoding="utf-8"), object_pairs_hook=unique_object), None,
                       source=timeline.name)
    pins = shader_pins()
    towers, knots = evaluate(directory)
    motion = dict(format="aether.windward.1", project="windward", duration_seconds=[SECONDS, 1], fps=[FPS, 1],
                  sample_rate_hz=RATE, frame_id=FRAME_ID, unit="m", listener="camera", shaders=pins,
                  camera_knots=knots, towers=towers)
    (directory / "motion.json").write_bytes(compact(motion))
    view = compact(director_view(towers, knots, timeline_stamp(resolved)))
    (directory / "paths.json").write_bytes(view)
    lightning = json.loads((ROOT / "director" / "contract.json").read_text())["lightning_seconds"]
    (directory / "contract.json").write_bytes(compact(dict(paths_sha256=sha256(view).hexdigest(),
                                                           lightning_seconds=lightning)))
    # Director's own command, unchanged: its verdict is the validation, pass or refuse.
    run = subprocess.run([sys.executable, "-S", "-m", "director.motion", timeline, directory / "paths.json",
                          directory / "contract.json", "--delay-seconds", "0.12503125"],
                         cwd=ROOT, capture_output=True, text=True)
    verdict = dict(command="director.motion", exit_status=run.returncode,
                   stderr=run.stderr.strip().splitlines()[-1] if run.stderr.strip() else "",
                   paths_sha256=sha256(view).hexdigest(), accepted=run.returncode == 0)
    (directory / "director.json").write_bytes(compact(verdict))
    return motion, verdict


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    motion, verdict = export(directory)
    for name, tower in motion["towers"].items():
        print(name, "camera abeam at", round(tower["camera_abeam_seconds"], 4), "s")
    print("Director D0.3:", "accepted" if verdict["accepted"] else f"refused, {verdict['stderr']}")
