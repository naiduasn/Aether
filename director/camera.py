"""Absolute-time direction and geometric preflight for a connected shot."""

import math
from random import Random
from struct import pack, unpack

from . import lens
from .connected import name, number, vector
from .revision import digest


def scalar(value):
    x = float(number(value))
    if abs(x) > 1e6:
        raise ValueError("camera parameter exceeds native range")
    return x


def keys(rows, duration):
    """Expand sparse keys once. Linear offset segments must avoid the Y pole."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise ValueError("camera needs 1 to 256 keys")
    state = dict(pan_rad=0., tilt_rad=0., focal=1., frame=[0., 0.], focus_m=1., aperture_m=0.)
    out = []
    last = -1.
    for row in rows:
        if (not isinstance(row, dict) or "time_s" not in row or
                set(row) - state.keys() - {"time_s", "offset_m"}):
            raise ValueError("invalid camera key")
        for k, v in row.items():
            if k in ("offset_m", "frame"):
                if not isinstance(v, list) or len(v) != (2 if k == "frame" else 3):
                    raise ValueError(f"invalid camera {k}")
                state[k] = list(map(scalar, v))
            else:
                state[k] = scalar(v)
        t = state["time_s"]
        native = unpack("f", pack("f", t))[0]
        if (not out and t != 0) or native <= last or t > duration:
            raise ValueError("camera times must start at zero and increase within the shot")
        last = native
        if "offset_m" not in state or state["focal"] < 1e-5 or state["focus_m"] < lens.NEAR or state["aperture_m"] < 0:
            raise ValueError("expected camera offset, positive focal and focus, nonnegative aperture")
        a = (out[-1] if out else state)["offset_m"][::2]
        d = [b - x for x, b in zip(a, state["offset_m"][::2])]
        u = min(1., max(0., -dot(a, d) / dot(d, d))) if dot(d, d) else 0.
        if math.hypot(*(x + u * y for x, y in zip(a, d))) < lens.LEVEL:
            raise ValueError("camera offset crosses vertical aim; add an intermediate side key")
        out.append(state.copy())
    return out


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def project(view, pos, radius, width, height, margin, min_px, near):
    """Exact tangent bounds of a sphere in the pinhole image, pixels from lower left."""
    delta = [p - o for p, o in zip(pos, view["origin"])]
    z = dot(delta, view["forward"])
    if z <= 0 or z - radius <= near:
        return dict(status="behind" if z <= 0 else "near", depth_m=z, diameter_px=None)
    den = z * z - radius * radius
    scale = width * view["focal"]
    bounds = []
    for axis, shift, size in zip(("right", "up"), view["frame"], (width, height)):
        x = dot(delta, view[axis])
        center = size / 2 + width * shift + scale * x * z / den
        extent = scale * radius * math.sqrt(den + x * x) / den
        bounds.append((center - extent, center + extent))
    diameter = 2 * scale * radius / math.sqrt(den)  # minor axis of projected ellipse
    edges = [(lo / size, hi / size) for (lo, hi), size in zip(bounds, (width, height))]
    clearance = min(min(lo, 1 - hi) for lo, hi in edges)
    status = ("outside" if any(hi <= 0 or lo >= 1 for lo, hi in edges) else
              "clipped" if clearance < 0 else "margin" if clearance < margin else
              "small" if diameter < min_px else "ok")
    return dict(status=status, depth_m=z, diameter_px=diameter, bounds_px=bounds, clearance=clearance)


def target(row, instances):
    if not isinstance(row, dict) or set(row) - {"instance", "anchor", "offset"}:
        raise ValueError("expected camera target with instance and optional anchor, offset")
    iid = name(row.get("instance"))
    if iid not in instances or instances[iid]["component"]["kind"] not in ("shape", "geometry"):
        raise ValueError(f"{iid}: camera requires a visible shape or geometry")
    return dict(instance=iid, anchor=name(row.get("anchor", "origin")),
                offset=vector(row.get("offset", [0, 0, 0])))


def expression(point, pkg, instances, metal):
    """Use the subject's live shutter pose. Only rigid, local anchors are representable."""
    if "world_m" in point:
        return "float3(" + ", ".join(f"{v!r}f" for v in point["world_m"]) + ")"
    iid = point["instance"]
    pose = f"pose_{iid}"
    if f"Pose {pose} =" not in metal:
        raise ValueError(f"{iid}: composed scene has no shutter pose")
    local = point["offset"]
    if point["anchor"] != "origin":
        row = instances[iid]
        declarations = [e["manifest"].get("anchors", {}).get(row["component"]["id"], {})
                        for e in pkg.extensions.values()]
        specs = [a[point["anchor"]] for a in declarations if point["anchor"] in a]
        if len(specs) != 1 or "local" not in specs[0]:
            raise ValueError(f"{iid}: expected one rigid local anchor")
        spec = specs[0]
        scale = scalar(row["controls"][spec["scale"]]) if "scale" in spec else 1.
        local = [x + scale * y for x, y in zip(local, vector(spec["local"]))]
    terms = [f"{pose}.{axis} * ({scalar(x)!r}f)" for axis, x in zip(("right", "up", "fwd"), local) if x]
    return "(" + " + ".join([pose + ".pos", *terms]) + ")"


def subjects(rows, instances, duration):
    if not isinstance(rows, list) or not rows:
        raise ValueError("camera needs subjects with explicit bounds")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid camera subject")
        point = target({k: v for k, v in row.items() if k not in
                        ("radius_m", "margin", "min_px", "offscreen")}, instances)
        iid = point["instance"]
        radius = scalar(row.get("radius_m"))
        margin = scalar(row.get("margin", .05))
        minimum = scalar(row.get("min_px", 12))
        if iid in result or radius <= 0 or not 0 <= margin < .5 or minimum < 0:
            raise ValueError(f"{iid}: duplicate or invalid camera subject bounds")
        if not isinstance(row.get("offscreen", []), list):
            raise ValueError("offscreen must be a list of intervals")
        spans = []
        for span in row.get("offscreen", []):
            if not isinstance(span, list) or len(span) != 2:
                raise ValueError("expected offscreen [start_s, end_s]")
            a, b = map(scalar, span)
            if not 0 <= a < b <= duration or spans and a < spans[-1][1]:
                raise ValueError("expected ordered offscreen intervals inside shot")
            spans.append([a, b])
        result[iid] = dict(target=point, radius_m=radius, margin=margin, min_px=minimum, offscreen=spans)
    return result


def direct(spec, instances, pkg, metal, sample_pose, clock, width, height, samples, shutter, verify, boundaries=()):
    if not isinstance(spec, dict) or set(spec) - {"aim", "focus", "keys", "subjects", "near_m"}:
        raise ValueError("invalid connected.camera fields")
    aim = spec.get("aim")
    if isinstance(aim, dict) and set(aim) == {"world_m"}:
        aim = dict(world_m=list(map(scalar, vector(aim["world_m"]))))
    else:
        aim = target(aim, instances)
    focus = target(spec["focus"], instances) if "focus" in spec else None
    moves = keys(spec.get("keys"), clock.duration)
    if focus and any("focus_m" in k for k in spec["keys"]):
        raise ValueError("choose a focus target or keyed focus_m")
    near = scalar(spec.get("near_m", .01))
    if near <= 0 or height <= 0 or samples < 1 or not 0 <= shutter <= 1:
        raise ValueError("invalid camera near plane or output settings")
    if samples == 1 and any(k["aperture_m"] for k in moves):
        raise ValueError("nonzero aperture needs at least two samples")
    checks = subjects(spec.get("subjects"), instances, clock.duration)
    expressions = tuple(expression(p, pkg, instances, metal) if p else None for p in (aim, focus))
    scene = lens.compose(metal, moves, aim, focus, expressions)
    report = dict(aim=aim, focus=focus, keys=moves, near_m=near, subjects=checks,
                  width=width, height=height, samples=samples, shutter=shutter, ranges=[])
    fps = float(clock.fps)

    def evaluate(t):
        cache = {}

        def sample(point, time):
            key = (point["instance"], point["anchor"], tuple(point["offset"]), time)
            if key not in cache:
                cache[key] = vector(sample_pose(**point, t=time)["pos"])
            return cache[key]

        view = lens.evaluate(moves, aim, focus, t, sample)
        return view, sample

    probes = {k["time_s"] for k in moves}
    probes.update(boundaries)
    probes.add(float(clock.duration))
    active = {}
    report["minima"] = {iid: {} for iid in checks}
    for frame in range(clock.frames):
        issues = set()
        for s in range(samples):
            t = (frame + .5 + ((s + .5) / samples - .5) * shutter) / fps
            if verify and frame in (0, clock.frames // 2, clock.frames - 1):
                probes.add(t)
            view, sample = evaluate(t)
            for iid, item in checks.items():
                p = project(view, sample(item["target"], t), item["radius_m"], width, height,
                            item["margin"], item["min_px"], near)
                intentional = any(a <= t < b for a, b in item["offscreen"])
                if not intentional:
                    minima = report["minima"][iid]
                    for metric in ("depth_m", "diameter_px", "clearance"):
                        value = p.get(metric)
                        if value is not None and (metric not in minima or value < minima[metric]["value"]):
                            minima[metric] = dict(value=value, frame=frame, sample=s)
                status = p["status"]
                if status != "ok":
                    issues.add((iid, status, intentional))
                if p["diameter_px"] is not None and p["diameter_px"] < item["min_px"]:
                    issues.add((iid, "small", intentional))
        for issue in sorted(issues):
            iid, status, intentional = issue
            if issue not in active:
                severity = "info" if intentional else "error" if status in ("near", "behind") else "warning"
                active[issue] = dict(subject=iid, reason=status, start=frame, severity=severity,
                                     intentional=intentional)
                report["ranges"].append(active[issue])
            active[issue]["end"] = frame + 1
        active = {i: active[i] for i in issues}
    if verify:
        for t in list(probes):
            probes.update((max(0., t - .001), min(float(clock.duration), t + .001)))
        ordered = {t: evaluate(t)[0] for t in sorted(probes)}
        shuffled = list(ordered)
        Random(1).shuffle(shuffled)
        for t in shuffled:
            if evaluate(t)[0] != ordered[t]:
                raise ValueError(f"non-repeatable camera seek at {t}s")
        report["seeks"] = dict(count=len(ordered), views_sha256=digest(list(ordered.items())))
    return scene, report
