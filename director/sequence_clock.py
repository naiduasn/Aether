"""Stateless picture and stereo edit decisions on half-open source intervals."""

from .timeline import fields, positive


def plan(clips, fps, rate):
    if not positive(fps) or not positive(rate) or rate % fps:
        raise ValueError("expected whole samples per frame")
    if not isinstance(clips, list) or not clips:
        raise ValueError("expected a nonempty edit")
    rows, seen = [], set()
    stop = 0
    for clip in clips:
        fields(clip, {"id", "first", "end"} | ({"transition"} if rows else set()))
        key, first, end = clip["id"], clip["first"], clip["end"]
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("expected unique nonempty clip ids")
        seen.add(key)
        if type(first) is not int or not positive(end) or not 0 <= first < end:
            raise ValueError(f"{key}: invalid source trim")
        overlap = 0
        if rows:
            t = clip["transition"]
            fields(t, {"kind", "frames", "audio"})
            overlap = t["frames"]
            if type(overlap) is not int or not (
                t["kind"] == "cut" and overlap == 0 and t["audio"] == "incoming" or
                t["kind"] == "dissolve" and 2 <= overlap < end - first and
                overlap < stop - rows[-1]["start"] and
                t["audio"] in ("incoming", "outgoing", "crossfade")
            ):
                raise ValueError(f"{key}: invalid transition")
            if len(rows) > 1 and stop - overlap < rows[-2]["stop"]:
                raise ValueError(f"{key}: triple overlap")
        start = stop - overlap
        stop = start + end - first
        rows.append(dict(clip, start=start, stop=stop))
    return dict(fps=fps, rate=rate, frames=stop, samples=stop * (rate // fps), clips=rows)


def seek(edit, frame):
    """Return active source frames in edit order, including zero-weight endpoints."""
    if type(frame) is not int or not 0 <= frame < edit["frames"]:
        raise ValueError("frame outside sequence")
    active = [c for c in edit["clips"] if c["start"] <= frame < c["stop"]]
    weights = [1.]
    if len(active) == 2:
        incoming = active[1]
        w = (frame - incoming["start"]) / (incoming["transition"]["frames"] - 1)
        weights = [1 - w, w]
    return [(c["id"], frame - c["start"] + c["first"], w) for c, w in zip(active, weights)]


def mix(edit, scores):
    """Copy once per owned sample. Interpolate only inside an explicit crossfade."""
    import numpy as np

    step = edit["rate"] // edit["fps"]
    out = np.empty((edit["samples"], 2), dtype=np.float64)
    for c in edit["clips"]:
        key = c["id"]
        x = np.asarray(scores.get(key))
        if (x.ndim != 2 or x.shape[1] != 2 or len(x) < c["end"] * step or
                x.dtype.kind not in "fiu" or not np.isfinite(x).all()):
            raise ValueError(f"{key}: missing or invalid stereo source")
        src = x[c["first"] * step:c["end"] * step]
        dst = out[c["start"] * step:c["stop"] * step]
        t = c.get("transition", {})
        n = t.get("frames", 0) * step
        if t.get("audio") == "crossfade":
            w = np.linspace(0., 1., n)[:, None]
            dst[:n] += (src[:n] - dst[:n]) * w
            dst[n - 1] = src[n - 1]
        elif t.get("audio") == "incoming":
            n = 0
        dst[n:] = src[n:]
    return out
