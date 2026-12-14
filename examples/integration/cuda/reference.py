"""Independent Python references for the host self-test: Philox, random01, mips, sampler."""

import numpy as np

M = 2**32 - 1
SIZE = 128


def philox(counter, key):
    c, (k0, k1) = list(counter), key
    for _ in range(10):
        p0, p1 = 0xD2511F53 * c[0], 0xCD9E8D57 * c[2]
        c = [(p1 >> 32) ^ c[1] ^ k0, p1 & M, (p0 >> 32) ^ c[3] ^ k1, p0 & M]
        k0, k1 = (k0 + 0x9E3779B9) & M, (k1 + 0xBB67AE85) & M
    return tuple(c)


def random01(pixel, frame, index, seed, dimension):
    bits = philox((pixel, frame, index, dimension // 4), (seed, 0))[dimension % 4]
    return float(np.float32(bits >> 8) * np.float32(2.0**-24))


def mips(volume):
    """Box-filter 2x2x2 parents, rounding half up, down to 1x1x1."""
    levels = [np.asarray(volume, np.uint8).reshape((SIZE,) * 3)]
    while levels[-1].shape[0] > 1:
        p = levels[-1].astype(np.uint32)
        n = p.shape[0] // 2
        s = p.reshape(n, 2, n, 2, n, 2).sum(axis=(1, 3, 5)) + 4
        levels.append((s >> 3).astype(np.uint8))
    return levels


def mips_fnv():
    i = np.arange(SIZE**3, dtype=np.uint64)
    volume = (((i * 2654435761) & M) >> 24).astype(np.uint8)
    levels = mips(volume)
    h = 1469598103934665603
    for b in b"".join(level.tobytes() for level in levels):
        h = ((h ^ b) * 1099511628211) & (2**64 - 1)
    return volume, levels, f"{h:016x}"


def _f(x):
    return np.float32(x)


def _weight(f):
    return np.floor(f * _f(256) + _f(0.5)) * _f(1 / 256)


def _mix(a, b, t):
    # msl.h: fma(t, b, fma(-t, a, a)). Products are exact in float64; sums may double-round.
    return _f(float(t) * float(b) + _f(float(-t) * float(a) + float(a)))


def trilinear(level, p):
    n = level.shape[0]
    i, j, f = [], [], []
    for k in range(3):
        u = p[k] - np.floor(p[k])
        t = u * _f(n) - _f(0.5)
        base = np.floor(t)
        f.append(_weight(t - base))
        b = int(base) % n
        i.append(b)
        j.append((b + 1) % n)

    def tex(x, y, z):  # level arrays are [z][y][x]
        return _f(level[z, y, x]) * _f(1 / 255)

    c00 = _mix(tex(i[0], i[1], i[2]), tex(j[0], i[1], i[2]), f[0])
    c10 = _mix(tex(i[0], j[1], i[2]), tex(j[0], j[1], i[2]), f[0])
    c01 = _mix(tex(i[0], i[1], j[2]), tex(j[0], i[1], j[2]), f[0])
    c11 = _mix(tex(i[0], j[1], j[2]), tex(j[0], j[1], j[2]), f[0])
    return _mix(_mix(c00, c10, f[1]), _mix(c01, c11, f[1]), f[2])


def sample(levels, x, y, z, lod):
    p = [_f(x), _f(y), _f(z)]
    lod = _f(lod)
    lod = min(lod, _f(len(levels) - 1)) if lod > 0 else _f(0)
    l0 = int(np.floor(lod))
    t = _weight(lod - _f(l0))
    v = trilinear(levels[l0], p)
    if t > 0 and l0 + 1 < len(levels):
        v = _mix(v, trilinear(levels[l0 + 1], p), t)
    return float(v)
