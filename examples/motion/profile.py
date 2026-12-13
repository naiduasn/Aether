"""Axisymmetric sections in mm, measured from the wet face toward the free pole."""

import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

N = 32
FPS = 24
RATE = 48000


def ease(x):
    u = min(1.0, max(0.0, x))
    return u * u * (3 - 2 * u)


@dataclass(frozen=True)
class Profile:
    base: np.ndarray
    axis: np.ndarray
    height: float
    area: np.ndarray  # radius squared at equally spaced axial stations

    @property
    def centroid(self):
        # Integrate z A(z) exactly on each linear segment.
        a, b = self.area[:-1], self.area[1:]
        moment = (np.arange(N) * (a + b) / 2 + (a + 2 * b) / 6).sum()
        return self.base + self.axis * (self.height / N * moment / ((a + b).sum() / 2))


@dataclass(frozen=True)
class Motion:
    radius: float = 1.35
    leaf: float = 55.0
    release: int = 192
    contact: int = 263
    centre: int = 264
    drift: float = 2.0

    def __post_init__(self):
        if not all(type(f) is int for f in (self.release, self.contact, self.centre)):
            raise ValueError("event frames must be integers")
        if (
            self.release <= 96
            or self.contact - self.release < 56
            or self.centre <= self.contact
        ):
            raise ValueError(
                "allow time for the slide and axial recovery before contact"
            )
        if not (
            0 < self.radius < self.leaf / 6
            and math.isfinite(self.leaf)
            and math.isfinite(self.drift)
        ):
            raise ValueError("need a finite drop with clearance below the leaf")
        # y = y0 (1 - u**power). Hit y=radius at contact and zero at centre.
        start = self.shape(self.release).centroid[1]
        if self.radius / start <= (self.centre - self.contact) / (
            self.centre - self.release
        ):
            raise ValueError("these cues would decelerate the fall")

    def shape(self, f):
        age = f - self.release
        roll = ease((age + 29) / 21)
        angle = math.pi * roll
        axis = np.array([math.sin(angle), math.cos(angle), 0.0])
        slide = -9 + ease(f / (self.release - 96)) + 8 * ease((age + 96) / 67)
        base = np.array([slide, self.leaf, 0.0])
        # A truncated sphere rolls around the tip. Pull the wet end into
        # a fine filament, then let it retract into a damped axial mode.
        cut = (0.18 + 0.023 * math.cos(0.085 * f)) * (
            1 - 0.95 * ease((age + 46) / 18) - 0.05 * ease((age + 6) / 6)
        )
        pull = ease((age + 20) / 20) * (1 - ease(age / 2.5))
        z = np.linspace(0.0, 1.0, N + 1)
        u = z * (2 - cut) - 1 + cut
        length = 0.29 * pull
        bulb = 2 * (z - length) / (1 - length) - 1
        thread = (0.022 * (1 - ease((age + 7) / 7)) + 0.0001) * np.exp(-6 * z)
        # Smooth the join in squared radius, so the shoulder travels
        # down the axis without forming a second suspended bulb.
        neck = (thread + 0.19 * (1 - pull) * (1 - ease(age)) * np.exp(-3 * z)) * (1 - z)
        body = 1 - bulb * bulb
        join = 0.16
        rounded = np.maximum(neck, body) + np.maximum(
            join - np.abs(neck - body), 0
        ) ** 2 / (4 * join)
        blend = ease(pull / (0.32 + 0.6 * ease(age)))
        area = (1 - blend) * (1 - u * u) + blend * rounded
        area[-1] = 0
        area[0] *= 1 - ease((age + 4) / 4)
        if age >= 0:
            area[0] = 0
        wave = (
            0.135
            * math.sin((age - 4) * 0.86)
            * math.exp(-max(0, age - 4) / 11)
            * ease(age / 5)
            * (1 - ease((age - 43) / 12))
        )
        height = self.radius * (2 - cut + 1.06 * pull + wave)
        area *= 4 * self.radius**3 * N / (3 * height * (area.sum() - area[0] / 2))
        p = Profile(base, axis, height, area)
        if age > 0:
            start = self.shape(self.release).centroid
            span = self.centre - self.release
            power = math.log1p(-self.radius / start[1]) / math.log(
                (self.contact - self.release) / span
            )
            target = start + np.array(
                [
                    self.drift * ease(age / (self.contact - self.release)),
                    -start[1] * (age / span) ** power,
                    0,
                ]
            )
            p = Profile(base + (target - p.centroid), axis, height, area)
        return p

    def markers(self):
        def event(frame, point):
            t = Fraction(frame, FPS)
            return {
                "frame": frame,
                "sample": frame * RATE // FPS,
                "seconds": [t.numerator, t.denominator],
                "position_mm": np.round(point, 9).tolist(),
            }

        hit = [self.drift, 0, 0]
        return {
            "format": "aether.motion.1",
            "fps": [FPS, 1],
            "sample_rate_hz": RATE,
            "origin": "Cinema pole, +X right +Y up +Z forward",
            "clock": "frame start",
            "markers": {
                "leaf.release": event(self.release, self.shape(self.release).base),
                "drop.contact": event(self.contact, hit),
                "ripple.first": event(self.contact, hit),
                "drop.impact": event(self.centre, hit),
            },
        }

    def metal(self):
        rows = []
        for frame in range(self.centre + 3):
            p = self.shape(frame + 0.5)
            values = [*p.base[:2], *p.axis[:2], p.height, *p.area]
            rows.append("{" + ",".join(f"{v:.10f}f" for v in values) + "}")
        return (
            f"""
constant int sections = {N};
constant float leafY = {self.leaf:.8f};
constant float2 strike = float2({self.drift:.8f},0);
constant float touch = {self.contact}./{FPS}.;
constant int lastDrop = {len(rows) - 1};
struct Bead {{float x,y,dx,dy,h; float a[{N + 1}];}};
constant Bead shapes[] = {{"""
            + ",\n".join(rows)
            + "};\n"
        )
