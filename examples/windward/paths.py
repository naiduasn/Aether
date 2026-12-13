"""Export Windward's camera, listener and scored towers from CPU math, then ask Director D0.3 to check them.

  python3 -S paths.py DIR

writes DIR/motion.json (half-frame knots in double precision, the camera's right axis, each tower and the
moment the camera's z reaches it), DIR/paths.json (Director D0.3's integer-metre view on a 0.5 s grid) and
DIR/contract.json (that view's SHA-256 pin and Director's lightning marker). Then it runs Director's strict
D0.3 fixture check on that view, which refuses it, and Director's opt-in windward.aether.1 profile on
motion.json, which accepts it, and records both verdicts in DIR/director.json. No Metal. The listener is
the camera. Aether owns the geometry: each tower's z-plane crossing and closest approach are evaluated here.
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
# The shader's own world: x right of the flight, y up, z along it, in metres, from the shader's origin.
FRAME_ID = "windward.world.x-right.y-up.z-forward"
# D0.3 accepts only its illustrative fixture's frame name; the integer view carries it so D0.3 rules on timing.
D03_FRAME_ID = "windward.demo.x-right.y-up.z-forward"
GRID = 2  # D0.3 knots per second: integer metres must still rise in z, and 8, 11 and 14 s must be knots
# paths.cpp transcribes these shaders and compiles against cinema.hpp. Re-check it, then re-pin, after any edit.
SOURCES = {
    "engine/base.metal": "5a523f816b6d10484f259451017b5d9c22cc988b8a808b2ea17f4362c5faa384",
    "examples/windward/world.metal": "eba83d0509b3b32df8486f2e7c2c006131dcd3b29cb0018cfd2faab92c867271",
    "examples/windward/flight.metal": "13a10bc5cfe7a024fbfefd96a8792c60f1904d7e3a4e031f66621d4c9c835185",
    "engine/cinema.hpp": "b2a5d95e5a61d9be443a891de21f152473b15f859cb3ef131a96f3012b368a87",
    "examples/windward/paths.cpp": "f1eed5625ca6781df3fb6bd40a36b7fb9e534faf2017d6d7676727de43d8ae37",
}
TOWERS = {4: "pass.tower.1", 9: "pass.tower.2", 12: "pass.tower.3"}


def build(directory):
    exe = directory / "paths"
    subprocess.run(["clang++", "-std=c++17", "-O2", "paths.cpp", "-o", exe], cwd=HERE, check=True)
    return exe


def source_pins():
    pins = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}
    stale = [name for name, pin in pins.items() if pin != SOURCES[name]]
    if stale:
        raise ValueError(f"source changed since paths.cpp was reviewed: {stale}; got {pins}")
    return pins


def evaluate(directory):
    towers, knots = {}, []
    for row in subprocess.check_output([build(directory)], text=True).splitlines():
        kind, index, *values = row.split()
        if kind == "tower":
            *xyz, crossing, closest = map(float, values)
            towers[TOWERS[int(index)]] = dict(shader_index=int(index), xyz=xyz, camera_crossing_seconds=crossing,
                                              closest_approach_seconds=closest)
        else:
            if int(index) != len(knots):
                raise ValueError("knots out of order")
            values = list(map(float, values))
            knots.append(dict(seconds=[int(index), 2 * FPS], xyz=values[:3], right=values[3:]))
    if len(knots) != SECONDS * 2 * FPS + 1 or len(towers) != 3:
        raise ValueError("unexpected export")
    for tower in towers.values():  # the knot evidence around each crossing and closest approach
        z = tower["xyz"][2]
        k = next(i for i in range(len(knots) - 1) if knots[i]["xyz"][2] < z <= knots[i + 1]["xyz"][2])
        tower["crossing_knots"] = [k, k + 1]
        tower["closest_knot"] = round(tower["closest_approach_seconds"] * 2 * FPS)
    return dict(sorted(towers.items())), knots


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
                paths={name: dict(frame_id=D03_FRAME_ID, unit="m", intervals=intervals) for name, intervals in paths.items()})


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
    pins = source_pins()
    towers, knots = evaluate(directory)
    motion = dict(format="aether.windward.1", project="windward", duration_seconds=[SECONDS, 1], fps=[FPS, 1],
                  sample_rate_hz=RATE, frame_id=FRAME_ID, unit="m", listener="camera", sources=pins,
                  timeline_sha256=timeline_stamp(resolved), camera_knots=knots, towers=towers)
    (directory / "motion.json").write_bytes(compact(motion))
    view = compact(director_view(towers, knots, timeline_stamp(resolved)))
    (directory / "paths.json").write_bytes(view)
    lightning = json.loads((ROOT / "director" / "contract.json").read_text())["lightning_seconds"]
    (directory / "contract.json").write_bytes(compact(dict(paths_sha256=sha256(view).hexdigest(),
                                                           lightning_seconds=lightning)))
    # Director's own commands record their verdicts: D0.3's strict fixture rules on the integer view, then the
    # opt-in windward.aether.1 profile on the full-precision export that spatial audio reads.
    verdict = {}
    for name, command in (("d0.3", ["director.motion", timeline, directory / "paths.json", directory / "contract.json",
                                    "--delay-seconds", "0.12503125"]),
                          ("windward.aether.1", ["director.windward_aether", timeline, directory / "motion.json",
                                                 ROOT / "director" / "windward_aether.json"])):
        run = subprocess.run([sys.executable, "-S", "-m", *command], cwd=ROOT, capture_output=True, text=True)
        verdict[name] = dict(command=command[0], exit_status=run.returncode, accepted=run.returncode == 0,
                             stderr=run.stderr.strip().splitlines()[-1] if run.stderr.strip() else "",
                             report=json.loads(run.stdout) if run.returncode == 0 and run.stdout.strip() else None)
    (directory / "director.json").write_bytes(compact(verdict))
    return motion, verdict


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    motion, verdict = export(directory)
    for name, tower in motion["towers"].items():
        print(name, "camera crosses the tower's z at", round(tower["camera_crossing_seconds"], 4), "s, closest at",
              round(tower["closest_approach_seconds"], 4), "s")
    for name, v in verdict.items():
        print(f"Director {name}:", "accepted" if v["accepted"] else f"refused, {v['stderr']}")
