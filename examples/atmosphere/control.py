"""Core EXR control. Keep the camera in metres while changing bead scale."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

from examples.radiance import run
from examples.radiance.proof import decode, grade

from .run import AXIS, COS, SKY, SUN


def lighting(radius):
    return (
        SKY
        + f"""
#define ATMOSPHERE
constant float beadMetres = {radius};
Sun daylightSun() {{
    float3 axis = {SUN};
    return {{axis,beam(0.,axis.y)/(2.*M_PI_F*(1.-{COS}f)),{COS}f}};
}}
"""
    )


def main(root):
    panels = []
    fractions = []
    for name, radius in [("legacy", None), ("shared", 0.00135), ("small", 0.0009)]:
        folder = root / name
        if radius:
            run.prepare(
                folder,
                lighting=lighting(radius),
                bake_options={"direction": AXIS, "cap": 1 - COS},
            )
        else:
            run.prepare(folder)
        (row,) = run.render(folder, 64, start=24, end=25)
        rgb, _, normals = decode(folder, row)
        coverage = np.mean(np.linalg.norm(normals[:, :, :1], axis=2) > 0.05)
        print(name, "mean RGB", rgb.mean((0, 1)), "curved normals", coverage)
        fractions.append(coverage)
        panels.append(
            Image.fromarray(grade(rgb)).resize((480, 201), Image.Resampling.LANCZOS)
        )
    np.testing.assert_allclose(fractions[0], fractions[1], atol=0.0001)
    np.testing.assert_allclose(
        fractions[2] / fractions[1], (0.9 / 1.35) ** 2, rtol=0.05
    )
    result = Image.new("RGB", (1440, 201))
    for i, panel in enumerate(panels):
        result.paste(panel, (480 * i, 0))
    result.save(root / "control.jpg", quality=93)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
