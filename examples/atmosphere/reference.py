"""Independent spherical optical-depth quadrature vs raw Metal radiance."""

import csv
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from .run import SKY, build, noise

# Three solar elevations. View due +Z, Sun due +X (90 degrees azimuth).
ELEVATIONS = (5, 20, 60)
VIEWS = (0, 1, 5)


def reference(elevation, view, count):
    radius, top = 6371000.0, 6461000.0
    wavelengths = np.array([5.8, 13.5, 33.1]) * 1e-6
    sun = np.radians(elevation)
    theta = np.radians(view)
    # Uniform distance on the view ray. Integrate the sun ray from every
    # midpoint by Gauss-Legendre quadrature, including spherical curvature.
    b = radius * np.sin(theta)
    ds = (np.sqrt(b * b + top**2 - radius**2) - b) / count
    s = (np.arange(count) + 0.5) * ds
    y = radius + s * np.sin(theta)
    r2 = y * y + (s * np.cos(theta)) ** 2
    along = y * np.sin(sun)
    extent = np.sqrt(along**2 + top**2 - r2) - along
    nodes, weights = np.polynomial.legendre.leggauss(64)
    u = extent[:, None] * (nodes + 1) / 2
    h = np.sqrt(r2[:, None] + u * (u + 2 * along[:, None])) - radius
    mu = np.sin(theta) * np.sin(sun)
    phase = [
        3 * (1 + mu**2) / (16 * np.pi),
        (1 - 0.76**2) / (4 * np.pi * (1 + 0.76**2 - 1.52 * mu) ** 1.5),
    ]
    extinction = scattering = 0
    for H, coefficient, p in zip((8000, 1200), (wavelengths, 21e-6), phase):
        sunlight = (np.exp(-h / H) @ weights) * extent / 2
        mass = ds * np.exp((radius - np.sqrt(r2)) / H)
        camera = np.cumsum(mass) - mass / 2
        extinction = extinction + (camera + sunlight)[:, None] * coefficient
        scattering = scattering + mass[:, None] * coefficient * p
    return np.array([6.2, 6.05, 5.85]) * (np.exp(-extinction) * scattering).sum(0)


def probe(root):
    # Reuse the native dispatch and read the first nine float4s before grading.
    source = (
        "#include <metal_stdlib>\nusing namespace metal;\n"
        + SKY
        + """
kernel void picture(device float4* out [[buffer(0)]], uint2 i [[thread_position_in_grid]]) {
    if (i.y || i.x>=9) return;
    float a = M_PI_F/180.*(float3(5,20,60)[i.x/3]);
    float v = M_PI_F/180.*(float3(0,1,5)[i.x%3]);
    out[i.x] = float4(clearSky(float3(0,sin(v),cos(v)),float3(cos(a),sin(a),0)),1);
}
"""
    )
    (root / "flight.metal").write_text(source)
    noise().tofile(root / "noise.bin")
    raw = subprocess.check_output(
        [build(root, True), "0", "1", "1", "trace", "--atmosphere"], cwd=root
    )
    return np.frombuffer(raw, "<f4", 36).reshape(9, 4)[:, :3]


def main(output):
    with tempfile.TemporaryDirectory() as tmp:
        results = iter(probe(Path(tmp)))
    with output.open("w") as file:
        table = csv.writer(file, lineterminator="\n")
        table.writerow(
            [
                "sun_deg",
                "view_deg",
                "metal_r",
                "metal_g",
                "metal_b",
                "ref_r",
                "ref_g",
                "ref_b",
                "relative_l2",
            ]
        )
        for sun in ELEVATIONS:
            for view in VIEWS:
                actual = next(results)
                ref = reference(sun, view, 4096)
                np.testing.assert_allclose(ref, reference(sun, view, 8192), rtol=1e-5)
                error = np.linalg.norm(actual - ref) / np.linalg.norm(ref)
                table.writerow(
                    [sun, view, *[f"{x:.7f}" for x in (*actual, *ref, error)]]
                )
                if not error < 0.01:
                    raise ValueError((sun, view, error))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
