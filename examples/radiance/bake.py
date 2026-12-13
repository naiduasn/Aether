"""Trace equal-flux packets across the projected unit sphere onto the leaf."""

import numpy as np


def transmit(d, n, eta):
    ci = -(n * d).sum(1, keepdims=True)
    ct = np.sqrt(np.maximum(0, 1 - eta**2 * (1 - ci**2)))
    t = eta * d + (eta * ci - ct) * n
    rs = (eta * ci - ct) / (eta * ci + ct)
    rp = (ci - eta * ct) / (ci + eta * ct)
    return t, 1 - (rs**2 + rp**2) / 2


def bake(seed=42, batches=64, height=0.45, *, direction=(-0.65, 0.62, -0.44), cap=0.00115):
    rng = np.random.default_rng(seed)
    axis = np.array(direction, dtype=float)
    axis /= np.linalg.norm(axis)
    x = np.cross(axis, [0, 1, 0])
    x /= np.linalg.norm(x)
    z = np.cross(axis, x)
    grid = np.zeros((256, 256))
    count = 65536
    for _ in range(batches):
        a, r, b, mu = rng.random((4, count, 1))
        mu = 1 - cap * mu
        sun = mu * axis + np.sqrt(1 - mu**2) * (
            np.cos(2 * np.pi * b) * x + np.sin(2 * np.pi * b) * z
        )
        tangent = np.cross(sun, x)
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        n = np.sqrt(1 - r) * sun + np.sqrt(r) * (
            np.cos(2 * np.pi * a) * tangent
            + np.sin(2 * np.pi * a) * np.cross(sun, tangent)
        )
        d, power = transmit(-sun, n, 1 / 1.33)
        chord = -2 * (d * n).sum(1, keepdims=True)
        p = n + [0, height, 0]
        end = p + d * chord
        exits = end[:, 1] > 0
        t, fraction = transmit(d, -(n + d * chord), 1.33)
        power[exits] *= fraction[exits]
        dist = np.where(exits[:, None], chord, -p[:, 1:2] / d[:, 1:2])
        power *= np.exp(-0.065 * np.maximum(0, dist))
        valid = (p[:, 1] > 0) & (~exits | (t[:, 1] < 0))
        p[exits], d[exits] = end[exits], t[exits]
        hit = p[valid] - d[valid] * (p[valid, 1:2] / d[valid, 1:2])
        # Tent reconstruction at nodes 1/64 apart. Crop distant grazing paths.
        uv = (hit[:, [0, 2]] + 1.25) * 64
        base = np.floor(uv).astype(int)
        for offset in ([0, 0], [1, 0], [0, 1], [1, 1]):
            cell = base + offset
            inside = ((cell >= 0) & (cell < 256)).all(1)
            w = (1 - abs(uv - cell)).prod(1) * power[valid, 0]
            np.add.at(grid, tuple(cell[inside].T), w[inside])
    return grid.T * np.pi * 64**2 / (count * batches)
