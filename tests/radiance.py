"""Opt-in Metal transport and guided EXR integration tests."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from struct import unpack

from engine import linear

FURNACE = """
Surface transport(Sample s, device const float*, uint) {
    float3 n = normalize(float3(-1,2,3));
    float3 l = cosineDirection(n,float2(random01(s,4),random01(s,5)));
    float3 value = roughSurface(float3(1),n,n,l,.4,0,dot(n,l)/M_PI_F);
    return {value,float3(.1,.2,.3),n};
}
"""


class Radiance(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        for name in ("scene.json", "timeline.json", "white.txt", "drop.metal"):
            shutil.copy(Path("examples/radiance") / name, self.root)
        (self.root / "flux.txt").write_text("0 " * 65536)
        self.scene = self.root / "scene.json"
        self.shader = self.root / "drop.metal"
        self.timeline = self.root / "timeline.json"
        subprocess.run(
            [
                sys.executable,
                "director/timeline.py",
                self.timeline,
                "--export",
                self.root / "clock",
            ],
            check=True,
            capture_output=True,
        )

    def run_core(self, batch=8, cache="cache", start=0, end=1):
        path = self.root / cache
        cmd = [
            sys.executable,
            "-m",
            "engine.core",
            self.scene,
            self.root / "clock/aether.json",
            self.timeline,
            path,
            str(start),
            str(end),
            "--width",
            "48",
            "--height",
            "20",
            "--batch",
            str(batch),
            "--spp",
            "37",
        ]
        rows = [
            json.loads(r)
            for r in subprocess.check_output(cmd, stderr=subprocess.PIPE).splitlines()
        ]
        frames = []
        for row in rows:
            exr = path / row["key"] / "linear.exr"
            data, sha = linear.read(exr, 48, 20, linear.GUIDED)
            self.assertEqual(sha, row["sha256"])
            frames.append((row, exr, unpack("<8640f", data)))
        return frames

    def test_furnace_and_guides(self):
        self.shader.write_text(FURNACE)
        ((_, _, pixels),) = self.run_core()

        def channel(k):
            return [pixels[(9 * y + k) * 48 + x] for y in range(20) for x in range(48)]

        error = max(abs(v - 1) for k in (0, 1, 5) for v in channel(k))
        print("furnace max absolute error", error)
        self.assertLess(error, 0.01)
        for k, target in zip(
            (2, 3, 4, 6, 7, 8), (-1 / 14**0.5, 2 / 14**0.5, 3 / 14**0.5, 0.3, 0.2, 0.1)
        ):
            self.assertLess(max(abs(v - target) for v in channel(k)), 1e-6)

    def test_batch_resume_and_corruption(self):
        ((row, path, pixels),) = self.run_core()
        self.assertGreater(max(pixels), 1)
        self.assertLess(min(pixels), 0)
        self.assertEqual(pixels, self.run_core(3, "other")[0][2])
        self.assertTrue(self.run_core()[0][0]["reused"])
        path.write_bytes(path.read_bytes()[:-4])
        restored = self.run_core()[0][0]
        self.assertFalse(restored["reused"])
        self.assertEqual(row["pixels"], restored["pixels"])

    def test_segments(self):
        scene = json.loads(self.scene.read_text())
        scene["segments"] = [{"end": 1, "bounces": 1}, {"end": 48, "bounces": 4}]
        self.scene.write_text(json.dumps(scene))
        self.shader.write_text(
            FURNACE.replace("return {value,", "return {float3(s.bounces),")
        )
        frames = self.run_core(end=2)
        self.assertEqual([pixels[0] for _, _, pixels in frames], [1, 4])
        for last, limit in ((47, 4), (1, 4), (48, 0), (48, 17)):
            scene["segments"][-1] = {"end": last, "bounces": limit}
            self.scene.write_text(json.dumps(scene))
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_core()

    def test_dielectric(self):
        self.shader.write_text("""
Surface transport(Sample s, device const float*, uint) {
    float3 n(0,1,0);
    Split entry = dielectric(-n,n,1/1.33f);
    Split tir = dielectric(normalize(float3(1,-.1,0)),n,1.33f);
    return {float3(entry.reflectance,tir.reflectance,-entry.transmitted.y),0,n};
}""")
        ((_, _, p),) = self.run_core()
        self.assertAlmostEqual(p[5 * 48], (0.33 / 2.33) ** 2, places=6)
        self.assertEqual(p[48], 1)
        self.assertEqual(p[0], 1)

    def test_submerged_leaf_radiance(self):
        # At normal incidence the leaf is 1.45 units below the top of the bead.
        # Remove the front reflection, chord absorption and leaf shading. The
        # remaining throughput must include the single radiance index factor.
        self.shader.write_text("#define transport focusShot\n" + self.shader.read_text() + """
#undef transport
Surface transport(Sample s, device const float* data, uint count) {
    float3 up(0,1,0);
    Lighting light = {up,float3(1),up,data};
    Ray ray = {2*up,-up};
    float3 observed = traceDrop(ray,light,4).rgb;
    float reflectance = (.33f/2.33f)*(.33f/2.33f);
    float3 base = leaf(float2(0),up,light).rgb*exp(-float3(.15,.054,.024)*1.45f);
    return {(observed-reflectance*environment(up))/base,0,up};
}""")
        ((_, _, pixels),) = self.run_core()
        for channel in (0, 1, 5):
            self.assertAlmostEqual(pixels[channel * 48], (1 - (.33 / 2.33)**2) / 1.33**2, delta=1e-5)

    def test_cosine_sampler_moments(self):
        # The furnace alone cancels the cosine against its PDF, even for
        # directions drawn from the wrong distribution.
        self.shader.write_text("""
Surface transport(Sample s, device const float*, uint) {
    float3 n = normalize(float3(-1,2,3));
    float3 l = cosineDirection(n,float2(random01(s,4),random01(s,5)));
    float mu = dot(n,l);
    return {float3(mu,mu*mu,length(l)),0,n};
}""")
        ((_, _, p),) = self.run_core()
        for plane, expected in ((5, 2/3), (1, .5), (0, 1)):
            mean = sum(p[(9*y+plane)*48+x] for y in range(20) for x in range(48)) / 960
            self.assertAlmostEqual(mean, expected, delta=.006)

    def test_sun_normalization(self):
        # A uniform cone centered on a white plane normal integrates to
        # radiance * sin(radius)^2 after the Lambert factor.
        self.shader.write_text("""
Surface transport(Sample s, device const float*, uint) {
    float3 n(0,1,0);
    Sun sun = {n,float3(4),.75};
    float3 l = sampleSun(sun,float2(random01(s,4),random01(s,5)));
    float3 value = roughSurface(float3(1),n,n,l,.4,0,1/solidAngle(sun))*solarDisk(sun,l);
    return {value,0,n};
}""")
        ((_, _, p),) = self.run_core()
        mean = sum(p[y * 432 + x] for y in range(20) for x in range(48)) / 960
        print("sun mean", mean)
        self.assertAlmostEqual(mean, 4 * (1 - 0.75**2), delta=0.005)

    def test_channels(self):
        for invalid in ((), ("R", "G"), ("B", "B"), ("N\0X",), ("",), ("a" * 32,)):
            with self.assertRaises(ValueError):
                linear.prefix(1, 1, invalid)


if __name__ == "__main__":
    unittest.main()
