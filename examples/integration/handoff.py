"""Read a published first-mix pack without a renderer or a sound library."""

import gzip
import json
import sys
from pathlib import Path

import numpy as np

from director.sync import read
from director.timeline import resolve
from director.verify import checksum, equal
from examples.lastdrop.run import FRAME_ID
from examples.motion import trajectory
from examples.motion.profile import Motion

from .assemble import sound
from .run import PIN, SOURCE, ranges


def climb(data, cues):
    # Recheck the R0.6 geometric anchors at camera knots, independent of the score.
    rows = data["paths"]["camera"]["intervals"]
    eye = np.array([row[2] for row in rows] + [rows[-1][3]])
    height = np.linalg.norm(eye, axis=1) - 6371000
    start = cues["storm"][0] // 1000
    for name, threshold in (("cloud", 1350), ("breakthrough", 3550), ("space", 90000)):
        tick = start + int(np.flatnonzero(height[start:] >= threshold)[0])
        equal(name, cues[name], [tick * 1000])

    # The first corner to miss the planet marks the entrance of its limb.
    f = np.array([row["forward"] for row in data["camera_knots"]])
    right = np.cross([0, 1, 0], f)
    right /= np.linalg.norm(right, axis=1)[:, None]
    up = np.cross(f, right)
    misses = np.zeros(len(f), dtype=bool)
    for x in (-480, 480):
        for y in (-201, 201):
            ray = 1008 * f + x * right + y * up
            ray /= np.linalg.norm(ray, axis=1)[:, None]
            b = (eye * ray).sum(axis=1)
            misses |= (b > 0) | (b * b < (eye * eye).sum(axis=1) - 6371000**2)
    reveal = start + int(np.flatnonzero(misses[start:])[0])
    equal("reveal", cues["reveal"], [reveal * 1000])


def load_pack(root):
    cut = resolve(read(SOURCE), source=SOURCE.name)
    ranges(cut)
    info = read(root / "sound.json")
    hashes = info.pop("sha256")
    equal("sound", sound(cut), info)
    for name in ("flight.mp4", "camera.json.gz", "trajectory.json", "markers.json"):
        equal(name, hashes[name], checksum(root / name))
    camera = json.loads(gzip.decompress((root / "camera.json.gz").read_bytes()))
    equal("camera format", "aether.camera.1", camera["format"])
    equal("camera revision", PIN, camera["revision"])
    equal("paths", {"camera", "listener"}, set(camera["paths"]))
    equal("listener", camera["paths"]["camera"], camera["paths"]["listener"])
    equal("coordinate frame", FRAME_ID, camera["paths"]["camera"]["frame_id"])
    climb(camera, info["cues"])
    trajectory.read(root, Motion())
    return info, camera, read(root / "trajectory.json")


if __name__ == "__main__":
    pack, _, _ = load_pack(Path(sys.argv[1]))
    print(pack["revision"], pack["cues"])
