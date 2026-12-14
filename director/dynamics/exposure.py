"""Absolute midpoint quadrature matching the local preview's linear-light exposure."""

import math
from struct import pack, unpack


def f32(value):
    try:
        return unpack("f", pack("f", value))[0]
    except (OverflowError, TypeError):
        raise ValueError("outside the renderer's float range") from None


def times(frame, fps, samples, shutter=None):
    """One independent clock per sample, shared by subject, camera and shading."""
    if shutter is None:
        shutter = .48
    if (any(type(v) is not int for v in (frame, fps, samples)) or
            not 0 <= frame < 2**31 or not 1 <= fps < 2**31 or not 1 <= samples <= 128 or
            type(shutter) not in (float, int) or not 0 <= shutter <= 1):
        raise ValueError("invalid frame, fps, samples or shutter")
    center = f32(f32(f32(frame) + .5) / f32(fps))
    offsets = (f32(f32((s + .5) / samples) - .5) for s in range(samples))
    return tuple(f32(center + f32(f32(dt * f32(shutter)) / f32(fps))) for dt in offsets)


def span(position, frame, fps, samples, shutter=None):
    """Path length (metres) between temporal samples, independent of camera optics."""
    points = [position(t) for t in times(frame, fps, samples, shutter)]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))
