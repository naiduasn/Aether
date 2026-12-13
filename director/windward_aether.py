"""Check Windward's full-precision Aether motion export against an independently pinned profile.

  python3 -S -m director.windward_aether director/windward.json MOTION director/windward_aether.json

Profile windward.aether.1 is opt-in and separate from D0.3's strict illustrative fixture, which is unchanged.
Aether evaluates the geometry and reports where the camera crosses each tower's z plane and where it is
closest. Director recomputes each crossing from the four knots around it with a cubic, requires Aether's
reported crossing to agree within the contract's sub-sample bound, rounds once to a sample and requires the
sample pinned in the contract, which was measured independently and holds no hash of the export. Linear
interpolation between two knots is not enough: it misses the curved crossing by up to 0.18 sample, and
tower 3's linear value sits 0.01 sample from the other rounding. The crossing must also clear the rounding
boundary by more than the bound. Distance and signed right-axis offset at the crossing must match the
contract within its tolerance. The authored cue stays separate: the handoff reports crossing minus cue,
never moves either. Prints the stamped handoff without its payload. Errors exit 2 before any output.
"""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path

from .motion import TOWERS as SCORED, timeline_stamp
from .revision import digest
from .timeline import Clock, fields, resolve, unique_object

PROFILE = "windward.aether.1"
CONTRACT = {"profile", "format", "frame_id", "unit", "listener", "knots_per_second", "sources",
            "crossing_agreement_samples", "geometry_tolerance_m", "towers"}
EXPORT = {"format", "project", "duration_seconds", "fps", "sample_rate_hz", "frame_id", "unit", "listener",
          "timeline_sha256", "sources", "camera_knots", "towers"}
TOWER = {"shader_index", "xyz", "camera_crossing_seconds", "closest_approach_seconds", "crossing_knots",
         "closest_knot"}


def number(value, field):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{field}: expected a finite number, got {value!r}")
    return value


def triple(value, field):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{field}: expected three numbers")
    return [number(v, field) for v in value]


def refuse_constant(token):
    raise ValueError(f"non-finite JSON number {token}")


def knot_of(value, field, count):
    if type(value) is not int or not 0 <= value < count:
        raise ValueError(f"{field}: expected a knot index in [0, {count}), got {value!r}")
    return value


def cubic(values, s):
    """Lagrange cubic through four knots at -1, 0, 1, 2, evaluated at s in [0, 1]."""
    a, b, c, d = values
    return (-s * (s - 1) * (s - 2) / 6 * a + (s + 1) * (s - 1) * (s - 2) / 2 * b
            - (s + 1) * s * (s - 2) / 2 * c + (s + 1) * s * (s - 1) / 6 * d)


def check(raw, result, contract):
    """The validated handoff for the raw export bytes: evidence per pass and the parsed payload."""
    fields(contract, CONTRACT)
    if contract["profile"] != PROFILE:
        raise ValueError(f"contract: expected profile {PROFILE}, got {contract['profile']!r}")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object, parse_constant=refuse_constant)
    fields(data, EXPORT)
    expected = dict(format=contract["format"], project=result["project"],
                    duration_seconds=result["duration_seconds"], fps=result["fps"],
                    sample_rate_hz=result["sample_rate_hz"], frame_id=contract["frame_id"], unit=contract["unit"],
                    listener=contract["listener"], timeline_sha256=timeline_stamp(result), sources=contract["sources"])
    for key, value in expected.items():
        if data[key] != value:
            raise ValueError(f"stale or wrong {key}: expected {value!r}, got {data[key]!r}")
    if result["project"] != "windward":
        raise ValueError("profile requires the windward timeline")

    rate, per = result["sample_rate_hz"], contract["knots_per_second"]
    clock = Clock(Fraction(*result["duration_seconds"]), Fraction(*result["fps"]), rate)
    bound = number(contract["crossing_agreement_samples"], "crossing_agreement_samples")
    tolerance = number(contract["geometry_tolerance_m"], "geometry_tolerance_m")
    duration = Fraction(*result["duration_seconds"])
    if duration * per != int(duration * per):
        raise ValueError("knots_per_second must divide the duration")
    count = int(duration * per) + 1
    knots = data["camera_knots"]
    if not isinstance(knots, list) or len(knots) != count:
        raise ValueError(f"camera_knots: expected {count} knots covering [0, {duration}] s")
    eye, right = [], []
    for i, knot in enumerate(knots):
        try:
            fields(knot, {"seconds", "xyz", "right"})
            if knot["seconds"] != [i, per] or any(type(v) is not int for v in knot["seconds"]):
                raise ValueError(f"seconds: expected [{i}, {per}], got {knot['seconds']!r}")
            eye.append(triple(knot["xyz"], "xyz"))
            r = triple(knot["right"], "right")
            if abs(math.hypot(*r) - 1) > 1e-9:
                raise ValueError(f"right: expected a unit vector, got length {math.hypot(*r)}")
            if right and sum(a * b for a, b in zip(right[-1], r)) <= 0.5:
                raise ValueError("right: turns by 60 degrees or more within one knot")
            right.append(r)
        except ValueError as error:
            raise ValueError(f"camera_knots[{i}].{error}") from error

    towers = data["towers"]
    if not isinstance(towers, dict) or list(towers) != list(contract["towers"]):
        raise ValueError(f"towers: expected {list(contract['towers'])} in that order")
    passes, previous = {}, None
    for name, pinned in contract["towers"].items():
        tower = towers[name]
        try:
            fields(tower, TOWER)
            if tower["shader_index"] != pinned["shader_index"]:
                raise ValueError(f"shader_index: expected {pinned['shader_index']}, got {tower['shader_index']!r}")
            at = triple(tower["xyz"], "xyz")
            cue = result["cues"].get(name, {})
            if cue.get("owner") != "resonance" or cue.get("kind") != "point" or "event" in cue:
                raise ValueError("expected a fixed resonance point cue")
            # score.render plays each pass at its authored time, so a regenerated timeline that moves the
            # cue must be refused, not re-stamped: the cue is held to D0.3's scored time and side.
            at_time, side = SCORED[name]
            anchor = clock.position(Fraction(at_time))
            if len(cue["points"]) != 1 or cue["points"][0] != anchor or pinned["side"] != side:
                raise ValueError(f"cue: expected the scored {side} pass at {anchor}, got {cue['points']} "
                                 f"and side {pinned['side']!r}")
            cue_sample = anchor["cue_sample"]

            # Crossing: exactly one knot interval brackets the tower's z. A cubic through the four knots
            # around it finds the crossing; Aether's reported crossing must agree within the bound.
            bracket = [i for i in range(count - 1) if eye[i][2] < at[2] <= eye[i + 1][2]]
            k = knot_of(tower["crossing_knots"][0] if isinstance(tower["crossing_knots"], list) else None,
                        "crossing_knots", count - 1)
            if tower["crossing_knots"] != [k, k + 1] or bracket != [k] or not 0 < k < count - 2:
                raise ValueError(f"crossing_knots: neighbouring knots bracket z={at[2]} at {bracket}, "
                                 f"got {tower['crossing_knots']!r}")
            near = range(k - 1, k + 3)
            z = [eye[i][2] for i in near]
            lo, hi = 0.0, 1.0
            for _ in range(60):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if cubic(z, mid) < at[2] else (lo, mid)
            u = (lo + hi) / 2
            exact = (k + u) / per * rate
            linear = (k + (at[2] - z[1]) / (z[2] - z[1])) / per * rate
            sample = round(exact)
            reported = number(tower["camera_crossing_seconds"], "camera_crossing_seconds")
            if abs(reported * rate - exact) > bound:
                raise ValueError(f"camera_crossing_seconds {reported} is {reported * rate - exact:+.4f} samples "
                                 f"from the knots' crossing, bound {bound}")
            margin = 0.5 - abs(exact - sample)
            if margin <= bound:
                raise ValueError(f"crossing at sample {exact:.4f} is within {bound} of a rounding boundary")
            if sample != pinned["crossing_sample"]:
                raise ValueError(f"crossing sample {sample}, pinned {pinned['crossing_sample']}")

            # Distance and side at the crossing, on the right axis used for sound and in world x.
            camera = [cubic([eye[i][c] for i in near], u) for c in range(3)]
            axis = [cubic([right[i][c] for i in near], u) for c in range(3)]
            offset = [p - q for p, q in zip(at, camera)]
            lateral = sum(a * b for a, b in zip(offset, axis)) / math.hypot(*axis)
            sides = {"right_axis": "right" if lateral > 0 else "left", "world_x": "right" if offset[0] > 0 else "left"}
            if set(sides.values()) != {pinned["side"]}:
                raise ValueError(f"side: expected {pinned['side']}, got {sides}")
            for key, value in (("crossing_distance_m", math.dist(at, camera)), ("lateral_right_axis_m", lateral)):
                if abs(value - number(pinned[key], key)) > tolerance:
                    raise ValueError(f"{key} {value:.4f}, pinned {pinned[key]} within {tolerance}")

            # Closest approach: a later local minimum among knots, nearer than the crossing.
            j = knot_of(tower["closest_knot"], "closest_knot", count)
            if j <= k + 1:
                raise ValueError(f"closest_knot {j} must follow the crossing interval")
            distance = lambda i: math.dist(at, eye[i])
            if not 0 < j < count - 1 or not distance(j) <= min(distance(j - 1), distance(j + 1)):
                raise ValueError(f"closest_knot {j} is not a local minimum of distance")
            closest = Fraction(number(tower["closest_approach_seconds"], "closest_approach_seconds"))
            if abs(closest * per - j) > 1:
                raise ValueError(f"closest_approach_seconds {float(closest)} is not beside knot {j}")
            if distance(j) >= math.dist(at, camera):
                raise ValueError("closest approach must be nearer than the crossing")
        except (ValueError, KeyError, TypeError, IndexError) as error:
            raise ValueError(f"towers.{name}: {error}") from error
        if previous is not None and not (sample > previous[0] and cue_sample > previous[1]):
            raise ValueError(f"towers.{name}: crossings and cues must follow tower order")
        previous = sample, cue_sample
        passes[name] = dict(side=pinned["side"], cue_sample=cue_sample, crossing_sample=sample,
                            crossing_minus_cue_samples=sample - cue_sample, crossing_knots=[k, k + 1],
                            crossing_rounding_margin_samples=round(margin, 3),
                            linear_minus_cubic_samples=round(linear - exact, 3),
                            crossing_distance_m=round(math.dist(at, camera), 3), lateral_right_axis_m=round(lateral, 3),
                            closest_knot=j, closest_sample=round(closest * rate),
                            closest_distance_m=round(distance(j), 3))
    handoff = dict(profile=PROFILE, project="windward", timeline_sha256=data["timeline_sha256"],
                   contract_sha256=digest(contract), motion_sha256=sha256(raw).hexdigest(), passes=passes)
    handoff["stamp"] = digest(handoff)
    return dict(handoff, motion=data)


def load(timeline, motion, contract):
    result = resolve(json.loads(Path(timeline).read_text(encoding="utf-8"), object_pairs_hook=unique_object),
                     None, source=Path(timeline).name)
    return check(Path(motion).read_bytes(), result,
                 json.loads(Path(contract).read_text(encoding="utf-8"), object_pairs_hook=unique_object))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("timeline", type=Path)
    parser.add_argument("motion", type=Path)
    parser.add_argument("contract", type=Path)
    args = parser.parse_args()
    try:
        handoff = load(args.timeline, args.motion, args.contract)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    handoff.pop("motion")
    print(json.dumps(handoff, indent=2))


if __name__ == "__main__":
    main()
