"""Motion's drop path on Cinema's half-frame grid, through the centre crossing."""

import itertools
import json
from fractions import Fraction
from hashlib import sha256

import numpy as np

from examples.lastdrop.run import FRAME_ID
from examples.motion.profile import FPS, RATE, Motion

GROUND_M = 6_371_000
STEP = RATE // (2 * FPS)


def knots(model):
    points = np.array(
        [model.shape(i / 2).centroid for i in range(2 * model.centre + 1)]
    )
    return points / 1000 + [0, GROUND_M, 0]


def clock(i):
    return list(Fraction(i, 2 * FPS).as_integer_ratio())


def export(root, model):
    markers = (json.dumps(model.markers(), indent=2) + "\n").encode()
    points = knots(model).tolist()
    path = {
        "frame_id": FRAME_ID,
        "unit": "m",
        "intervals": [
            [clock(i), clock(i + 1), a, b]
            for i, (a, b) in enumerate(itertools.pairwise(points))
        ],
    }
    data = {
        "format": "aether.trajectory.1",
        "markers_sha256": sha256(markers).hexdigest(),
        "paths": {"drop": path},
    }
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    (root / "markers.json").write_bytes(markers)
    (root / "trajectory.json").write_bytes(raw)
    (root / "trajectory.sha256").write_text(
        sha256(raw).hexdigest() + "  trajectory.json\n"
    )


def read(root, model):
    """Check both files and the actual path against the intended Motion take."""
    raw = (root / "trajectory.json").read_bytes()
    checksum = sha256(raw).hexdigest() + "  trajectory.json\n"
    if (root / "trajectory.sha256").read_text() != checksum:
        raise ValueError("trajectory checksum mismatch")
    data = json.loads(raw)
    markers = (root / "markers.json").read_bytes()
    if (
        data["format"] != "aether.trajectory.1"
        or data["markers_sha256"] != sha256(markers).hexdigest()
        or json.loads(markers) != model.markers()
    ):
        raise ValueError("wrong Motion take or markers")
    path = data["paths"]["drop"]
    iv = path["intervals"]
    if (
        path["unit"] != "m"
        or path["frame_id"] != FRAME_ID
        or len(iv) != 2 * model.centre
    ):
        raise ValueError("wrong drop frame, units or duration")
    points = [iv[0][2]]
    for i, (start, end, a, b) in enumerate(iv):
        if start != clock(i) or end != clock(i + 1) or a != points[-1]:
            raise ValueError(f"discontinuous drop interval {i}")
        points.append(b)
    xyz = np.asarray(points)
    if (
        xyz.dtype.kind not in "if"
        or xyz.shape != (len(iv) + 1, 3)
        or not np.allclose(xyz, knots(model), atol=2e-9, rtol=0)
    ):
        raise ValueError("drop positions disagree with Motion")
    return json.loads(markers)["markers"], xyz


def foley_cues(root, seconds, model=None):
    """Drive the R0.4 effects from checked centroid speeds in film time."""
    events, points = read(root, model or Motion())
    release, contact, centre = (
        events[key]["sample"] for key in ("leaf.release", "drop.contact", "drop.impact")
    )
    if centre > seconds * RATE:
        raise ValueError("drop exceeds Foley duration")
    speed = np.abs(np.diff(points, axis=0)) * RATE / STEP
    mid = (np.arange(len(speed)) + 0.5) * STEP
    at = np.arange(seconds * RATE)
    # Axial recoil before detachment must not drive the free-fall envelope.
    free = mid > release
    return {
        "release": release,
        "contact": contact,
        "centre": centre,
        "slide_speed": np.interp(at, mid, speed[:, 0], right=0),
        "fall_speed": np.interp(
            at, np.r_[release, mid[free]], np.r_[0, speed[free, 1]], right=0
        ),
    }
