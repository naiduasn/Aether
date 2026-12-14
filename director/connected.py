"""Director adapter for connected shots. No installed package needed at import time."""

from copy import deepcopy
from fractions import Fraction
from graphlib import CycleError, TopologicalSorter
from inspect import signature
import math
from random import Random
import re

from . import dynamics
from .revision import digest
from .timeline import Clock, fields, pair, positive


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"expected finite number, got {value!r}")
    return Fraction(str(value))


def name(value):
    if not isinstance(value, str) or not re.fullmatch("[a-z][a-z0-9_]*", value):
        raise ValueError(f"invalid identifier {value!r}")
    return value


def order(graph):
    for node, deps in graph.items():
        for dep in deps:
            if dep not in graph:
                raise ValueError(f"{node}: missing dependency {dep}")
    try:
        return list(TopologicalSorter({k: sorted(graph[k]) for k in sorted(graph)}).static_order())
    except CycleError as error:
        raise ValueError(f"cycle: {' -> '.join(error.args[1])}") from None


class Schedule:
    """Resolve decimal seconds first. Round once at each absolute media boundary."""

    def __init__(self, project, connected):
        fps, rate = project["fps"], project["sample_rate"]
        duration = number(project["duration_s"])
        if not positive(fps) or not positive(rate) or duration <= 0:
            raise ValueError("expected positive fps, sample_rate and duration_s")
        self.clock = Clock(duration, Fraction(fps), rate)
        self.times = {name(k): number(v) for k, v in project.get("cues", {}).items()}
        deps = {k: [] for k in self.times}
        links = connected.get("events", {})
        for key, link in links.items():
            fields(link, {"after", "offset_s"})
            if name(key) in deps:
                raise ValueError(f"duplicate cue {key}")
            deps[key] = [name(link["after"])]
        for key in order(deps):
            if key in links:
                link = links[key]
                self.times[key] = self.times[link["after"]] + number(link["offset_s"])
        self.events = {k: self.clock.position(t) for k, t in self.times.items()}
        self.bindings = {}
        self.exact = {}

    def time(self, event):
        if name(event) not in self.times:
            raise ValueError(f"missing event {event}")
        return self.times[event]

    def bind(self, project, pkg):
        project["cues"] = {k: float(t) for k, t in self.times.items()}
        for inst in project["instances"]:
            iid = inst["id"]
            for key, ref in inst.get("controls", {}).items():
                if not isinstance(ref, dict):
                    continue
                path = f"{iid}.{key}"
                if set(ref) == {"wind"}:
                    continue
                if "contact" in ref and key == "start_s" and not set(ref) - {"contact", "offset_s"}:
                    event = name(ref["contact"])
                    self.exact[iid, key] = self.time(event) + number(ref.get("offset_s", 0))
                    continue
                if set(ref) - {"cue", "offset_s"} or "cue" not in ref:
                    raise ValueError(f"{path}: expected cue and optional offset_s")
                controls = pkg.find(inst["component"])["controls"]
                if not any(c["name"] == key and c["unit"] == "s" for c in controls):
                    raise ValueError(f"{path}: expected seconds control")
                t = self.time(ref["cue"]) + number(ref.get("offset_s", 0))
                point = self.clock.position(t, closing=key.endswith("end_s"))
                self.bindings[path] = dict(point, event=ref["cue"])
                self.exact[iid, key] = t
                inst["controls"][key] = float(t)

    def audio(self, result, instances):
        """Check the actual public sound plan, including notes after the first."""
        clock = self.clock
        expected = {i for i, row in instances.items() if row["component"]["kind"] == "sound"}
        plans = {}
        for row in result["sound"]:
            iid = row["instance"]
            if iid not in expected or iid in plans:
                raise ValueError(f"{iid}: unexpected or duplicate sound")
            c = instances[iid]["controls"]
            required = {"start_s", "spacing_s", "hold_s"} if "pitches" in c else {"start_s", "end_s"}
            if required - c.keys():
                raise ValueError(f"{iid}: missing sound controls {sorted(required - c.keys())}")

            def time(key):
                return self.exact.get((iid, key), number(c[key]))

            start = time("start_s")
            if "pitches" in c:
                points = []
                for index in range(len(c["pitches"])):
                    point = clock.position(start + index * time("spacing_s"))
                    length = min(round(time("hold_s") * clock.rate), clock.samples - point["cue_sample"])
                    points.append(dict(point, length_samples=length))
                wanted = [(p["cue_sample"], p["length_samples"]) for p in points]
                actual = [(n["start_sample"], n["length_samples"]) for n in row["notes"]]
                plans[iid] = points
            else:
                a = clock.position(start)
                b = clock.position(min(clock.duration, time("end_s")), closing=True)
                wanted = (a["cue_sample"], b.get("cue_sample", clock.samples))
                if wanted[0] >= wanted[1]:
                    raise ValueError(f"{iid}: empty or reversed sound span")
                actual = (row["start_sample"], row["end_sample"])
                plans[iid] = [a, b]
            if wanted != actual or ("pitches" in c and any(length <= 0 for _, length in wanted)):
                raise ValueError(f"{iid}: Director samples {wanted} disagree with sound plan {actual}")
        if expected != plans.keys():
            raise ValueError(f"missing sounds {sorted(expected - plans.keys())}")
        return plans


def select(value, choices):
    if isinstance(value, dict) and "choice" in value:
        fields(value, {"choice", "values"})
        key = name(value["choice"])
        if not isinstance(value["values"], dict) or key not in choices or choices[key] not in value["values"]:
            raise ValueError(f"{key}: missing choice or alternative")
        return value["values"][choices[key]]
    return value


def bind_project(project, pkg):
    """Bind controls and targets on a copy before any live pose query."""
    data = deepcopy(project)
    spec = data["connected"]
    if not isinstance(spec, dict) or set(spec) - {"events", "tracks", "locks", "pans", "camera", "dynamics"}:
        raise ValueError("expected connected events, tracks and optional locks")
    choices = data.get("choices", {})
    raw = {}
    for row in data["instances"]:
        iid = name(row["id"])
        if iid in raw:
            raise ValueError(f"duplicate instance {iid}")
        for key, value in row.get("controls", {}).items():
            row["controls"][key] = select(value, choices)
        raw[iid] = dict(row, component=pkg.find(row["component"]), attach=row.get("attach", {}))
    for actions in spec.get("tracks", {}).values():
        for action in actions:
            if "target" in action:
                action["target"] = select(action["target"], choices)
    schedule = Schedule(data, spec)
    schedule.bind(data, pkg)
    return data, raw, schedule


def pose_sampler(project, library, pkg, world):
    """Reopen a prepared shot for lens.evaluate at source-local seconds."""
    data, raw, schedule = bind_project(project, pkg)
    if build_world(data, raw, schedule, world["width"], library, pkg) != world:
        raise ValueError("pose sampler needs this project's prepared world")

    def sample(point, t):
        return vector(library.sample_pose(data, pkg, world, **point, t=t)["pos"])

    return sample


def prepare(project, library, pkg, width, *, pinned=True, verify_seeks=False,
            height=None, samples=2, shutter=.48):
    """Preflight in memory. A connected shot must never silently lose its bindings."""
    if "connected" not in project:
        return dict(library.compose(project, pkg, pinned=pinned), schedule={})
    if not callable(getattr(library, "sample_pose", None)):
        raise ValueError("connected project needs a Library with connected pose support")
    try:
        signature(library.compose).bind(project, pkg, pinned=pinned, world={})
        signature(library.resolve).bind(project, pkg, world={})
    except (AttributeError, TypeError) as error:
        raise ValueError("connected project requires a world-aware Library") from error
    if not positive(width):
        raise ValueError("expected positive render width")
    data, raw, schedule = bind_project(project, pkg)
    spec = data["connected"]
    choices = data.get("choices", {})
    world = build_world(data, raw, schedule, width, library, pkg)
    instances = library.resolve(data, pkg, world=world)
    omissions = {}
    for iid, row in raw.items():
        start = row.get("controls", {}).get("start_s")
        if isinstance(start, dict) and "contact" in start:
            if row["component"]["kind"] != "sound":
                raise ValueError(f"{iid}: contact binding requires sound")
            if (iid in instances) != (start["contact"] in world["contacts"]):
                raise ValueError(f"{iid}: incorrect contact omission")
            if iid not in instances:
                omissions[iid] = row["component"]["id"]
            else:
                point = schedule.clock.position(schedule.exact[iid, "start_s"])
                schedule.bindings[f"{iid}.start_s"] = dict(point, contact=start["contact"])
        elif iid not in instances:
            raise ValueError(f"{iid}: unexpected omission")
    for iid, locked in spec.get("locks", {}).items():
        if iid not in instances or iid in world["tracks"] or not locked:
            raise ValueError(f"{iid}: lock conflict")
        for key, value in locked.items():
            controls = instances[iid]["controls"]
            if key not in controls or controls[key] != value:
                raise ValueError(f"{iid}.{key}: lock conflict")
    validate_poses(data, library, pkg, world)
    result = library.compose(data, pkg, pinned=pinned, world=world)
    reported = {}
    for item in result["omitted"]:
        fields(item, {"instance", "component", "reason"})
        if not isinstance(item["reason"], str) or not item["reason"].strip():
            raise ValueError("missing contact omission reason")
        reported[item["instance"]] = item["component"]
    if reported != omissions or len(reported) != len(result["omitted"]):
        raise ValueError("Library omissions disagree with Director")
    for iid, value in spec.get("pans", {}).items():
        pan = number(select(value, choices))
        if iid not in raw or raw[iid]["component"]["kind"] != "sound" or abs(pan) > 1:
            raise ValueError(f"{iid}: pan requires a sound and a value in [-1, 1]")
        for sound in result["sound"]:
            if sound["instance"] == iid:
                sound["pan"] = float(pan)
    clock = schedule.clock
    if result["world"] != world:
        raise ValueError("Library consumed a different connected world")
    consumed = {e["id"]: {k: e[k] for k in ("time_s", "target", "subject")} for e in result["events"]}
    if len(consumed) != len(result["events"]) or consumed != world["contacts"]:
        raise ValueError("Library contacts disagree with Director")
    resolved = dict(world=world, contacts=result["events"], omitted=result["omitted"],
                    events=schedule.events, bindings=schedule.bindings,
                    audio=schedule.audio(result, instances), frames=clock.frames,
                    samples_per_channel=clock.samples, duration_seconds=pair(clock.duration),
                    fps=pair(clock.fps), sample_rate_hz=clock.rate,
                    controls_sha256=digest(result["controls"]))
    if verify_seeks:
        resolved["seeks"] = seek_report(data, library, pkg, world)
    if "camera" in spec:
        from . import camera

        cameras = [i for i, row in instances.items() if row["component"]["kind"] == "camera"]
        if len(cameras) != 1 or cameras[0] in spec.get("locks", {}):
            raise ValueError("direction requires one unlocked camera")

        def pose(**kwargs):
            return library.sample_pose(data, pkg, world, **kwargs)

        if height is None:
            height = 2 * ((width * 67 + 160) // 320)
        result["metal"], resolved["camera"] = camera.direct(
            spec["camera"], instances, pkg, result["metal"], pose, clock,
            width, height, samples, shutter, verify_seeks,
            (a[k] for track in world["tracks"].values() for a in track for k in ("start_s", "end_s")))
    return dict(result, schedule=resolved)


def vector(v):
    if not isinstance(v, list) or len(v) != 3:
        raise ValueError("expected three coordinates")
    return [float(number(n)) for n in v]


def build_world(data, raw, schedule, width, library, pkg):
    """Build from bound project data, including selected curves on every reopen."""
    spec = data["connected"]
    world = resolve_world(spec, raw, schedule, width)
    if "dynamics" in spec:
        dynamics.apply(data, library, pkg, world)
    return world


def resolve_world(spec, instances, schedule, width):
    graph = {name(k): set(row["attach"].values()) for k, row in instances.items()}
    for iid, row in instances.items():
        for value in row.get("controls", {}).values():
            if isinstance(value, dict) and "wind" in value:
                graph[iid].add(name(value["wind"]))
    tracks, contacts = {}, {}
    for iid, actions in spec.get("tracks", {}).items():
        if iid not in graph or instances[iid]["component"]["kind"] != "motion":
            raise ValueError(f"{iid}: expected a motion instance")
        if not isinstance(actions, list) or not actions:
            raise ValueError(f"{iid}: empty action sequence")
        track = tracks[iid] = []
        previous = None
        for index, action in enumerate(actions):
            kind = action["kind"]
            start = schedule.time(action["start"]) if "start" in action else previous
            if start is None or previous is not None and start != previous:
                raise ValueError(f"{iid}: expected contiguous actions starting at an event")
            event = action.get("end")
            end = schedule.time(event) if "end" in action else schedule.clock.duration
            if end <= start:
                raise ValueError(f"{iid}: {kind} must end after its start")
            row = dict(kind=kind, start_s=float(start), end_s=float(end))
            allowed = {"kind", "start", "end"}
            prior = track[-1]["kind"] if track else None
            if kind in ("settle", "skip", "turn"):
                allowed.update(("target", "height_m", "max_distance_m"))
                target = action["target"]
                fields(target, {"instance", "anchor", "offset"})
                dest = name(target["instance"])
                graph[iid].add(dest)
                row["target"] = dict(instance=dest, anchor=name(target["anchor"]),
                                     offset=vector(target["offset"]))
                height = number(action.get("height_m", 0))
                if height < 0 or kind == "skip" and not height:
                    raise ValueError(f"{iid}: invalid {kind} height")
                if kind == "turn" and "speed_mps" in action:
                    allowed.add("speed_mps")
                    row["speed_mps"] = float(number(action["speed_mps"]))
                    if row["speed_mps"] <= 0:
                        raise ValueError(f"{iid}: expected positive turn speed")
                if kind != "turn":
                    row["height_m"] = float(height)
                elif "height_m" in action:
                    raise ValueError(f"{iid}: turn does not take height_m")
                if kind in ("settle", "skip"):
                    if not event or event in contacts:
                        raise ValueError(f"{iid}: contact needs a unique end event")
                    contacts[event] = dict(subject=iid, target=row["target"], time_s=float(end))
            elif kind == "ride":
                if prior != "settle":
                    raise ValueError(f"{iid}: ride must follow settle")
                row["target"] = track[-1]["target"]
            elif kind in ("release", "sink"):
                allowed.add("velocity_mps")
                if prior != ("ride" if kind == "release" else "skip"):
                    raise ValueError(f"{iid}: incompatible {kind} transition")
                row["velocity_mps"] = vector(action["velocity_mps"])
                if kind == "sink" and row["velocity_mps"][1] >= 0:
                    raise ValueError(f"{iid}: sink requires downward velocity")
            else:
                raise ValueError(f"{iid}: unsupported action {kind}")
            if (set(action) - allowed or prior == "sink" or
                    prior == "ride" and kind != "release" or
                    prior == "settle" and kind != "ride" or
                    prior == "skip" and kind not in ("skip", "sink")):
                raise ValueError(f"{iid}: incompatible action or controls at {index}")
            track.append(row)
            previous = end
        if track[-1]["kind"] == "skip":
            raise ValueError(f"{iid}: skip must lead to another skip or sink")
        if track[-1]["kind"] == "settle":
            raise ValueError(f"{iid}: settle must lead to ride")
    return dict(version=1, width=width, tracks=tracks, contacts=contacts, order=order(graph),
                cues={k: float(t) for k, t in schedule.times.items()})


def validate_poses(project, library, pkg, world):
    """Preflight actual moving destinations, never replace them with baked samples."""
    for iid in world["order"]:
        for index, action in enumerate(world["tracks"].get(iid, [])):
            if "target" not in action:
                continue
            target = action["target"]
            t = action["end_s"]
            dest = library.sample_pose(project, pkg, world, **target, t=t)
            # The successor owns this instant. Also check the outgoing
            # polynomial itself so a ride cannot conceal a landing jump.
            if "curve" in action and math.dist(action["curve"]["p1"], vector(dest["pos"])) > 1e-8:
                raise ValueError(f"{iid}: curve endpoint disagrees with target at {t}s")
            source = project["connected"]["tracks"][iid][index]
            if "max_distance_m" in source:
                limit = number(source["max_distance_m"])
                origin = library.sample_pose(project, pkg, world, iid, t=action["start_s"])
                if math.dist(origin["pos"], dest["pos"]) > limit:
                    raise ValueError(f"{iid}: locked target {target['instance']} exceeds max_distance_m")
            landed = library.sample_pose(project, pkg, world, iid, t=t)
            axes = ("pos", "right", "up", "fwd") if action["kind"] in ("settle", "ride") else ("pos",)
            for key in axes:
                if math.dist(vector(landed[key]), vector(dest[key])) > 1e-4:
                    raise ValueError(f"{iid}: missed {target['instance']}.{target['anchor']} {key} at {t}s")


def seek_report(project, library, pkg, world):
    """Probe each join in both directions and compare a shuffled replay, without rendering."""
    report = {}
    for iid, actions in world["tracks"].items():
        def pose(t):
            return library.sample_pose(project, pkg, world, iid, t=t)

        times = set()
        for action in actions:
            a, b = action["start_s"], action["end_s"]
            step = min(.001, (b - a) / 4)
            times.update((a, a + step, (a + b) / 2, b - step, b))
            if a > 0:
                times.add(max(0., a - step))
        sequential = {t: pose(t) for t in sorted(times)}
        shuffled = list(sequential)
        Random(1).shuffle(shuffled)
        for t in shuffled:
            if pose(t) != sequential[t]:
                raise ValueError(f"{iid}: non-repeatable seek at {t}s")
        drift = 0.
        for action in actions:
            a, b = action["start_s"], action["end_s"]
            for t, actual in sequential.items():
                if not a <= t <= b:
                    continue
                if action["kind"] == "ride":
                    expected = library.sample_pose(project, pkg, world, **action["target"], t=t)
                elif "curve" in action:
                    axes = sequential[a] if action["kind"] in ("release", "sink", "skip") else actual
                    expected = dict(axes, pos=dynamics.position(action, t))
                elif action["kind"] in ("release", "sink"):
                    entry = sequential[a]
                    pos = [p + (t - a) * v for p, v in zip(entry["pos"], action["velocity_mps"])]
                    expected = dict(entry, pos=pos)
                else:
                    continue
                for key in ("pos", "right", "up", "fwd"):
                    error = math.dist(vector(expected[key]), vector(actual[key]))
                    if error > 1e-4:
                        raise ValueError(f"{iid}: {action['kind']} drift in {key} at {t}s")
                    if key == "pos":
                        drift = max(drift, error)
        report[iid] = dict(count=len(times), max_drift_m=drift, poses_sha256=digest(list(sequential.items())))
    return report
