"""Lowering, references, CPU-backend recovery and comparison gates. No GPU needed.

Run from the repository root: python -m unittest examples.integration.cuda.test_cuda
The CPU backend needs clang++ (or $CXX). The CUDA backend is not exercised here.
"""

import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from engine import core
from examples.atmosphere.run import flight
from examples.motion.profile import Motion

from .. import production
from ..cache import scene
from ..inspect_linear import view
from . import backend, bench, compare, lower, reference

CXX = shutil.which(os.environ.get("CXX", "clang++"))
TINY = (48, 20)
# Declarations for a clang CUDA device-side semantic check without the SDK.
# Not nvcc and no code generation: it checks device code, __device__ globals
# and host/device boundaries for sm_89.
CUDA_STUB = """// Minimal declarations for a clang device-side semantic check without the CUDA SDK.
#pragma once
#include <math.h>
#include <stddef.h>
#define __host__ __attribute__((host))
#define __device__ __attribute__((device))
#define __global__ __attribute__((global))
#define __forceinline__ inline __attribute__((always_inline))
#define __CUDACC_VER_MAJOR__ 0
#define __CUDACC_VER_MINOR__ 0
#define __CUDACC_VER_BUILD__ 0
#include <__clang_cuda_builtin_vars.h>
#include <__clang_cuda_libdevice_declares.h>
#undef __DEVICE__
#define F1(n) static __device__ inline float n##f(float a) { return __nv_##n##f(a); }
#define F2(n) static __device__ inline float n##f(float a, float b) { return __nv_##n##f(a, b); }
F1(exp) F1(exp2) F1(log) F1(log2) F1(sqrt) F1(sin) F1(cos) F1(tan) F1(asin) F1(acos) F1(atan)
F1(floor) F1(ceil) F1(trunc) F1(round) F1(fabs) F2(fmin) F2(fmax) F2(pow) F2(atan2) F2(fmod)
F2(copysign)
static __device__ inline float fmaf(float a, float b, float c) { return __nv_fmaf(a, b, c); }
static __device__ inline void __trap() { __builtin_trap(); }
struct dim3 { unsigned x, y, z; constexpr dim3(unsigned a = 1, unsigned b = 1, unsigned c = 1) : x(a), y(b), z(c) {} };
typedef int cudaError_t; enum { cudaSuccess = 0 };
typedef void* cudaEvent_t; enum cudaMemcpyKind { cudaMemcpyHostToDevice = 1, cudaMemcpyDeviceToHost = 2 };
struct cudaDeviceProp { char name[256]; struct { char bytes[16]; } uuid; int major, minor; };
extern "C" {
const char* cudaGetErrorString(cudaError_t); cudaError_t cudaGetDeviceCount(int*); cudaError_t cudaGetDevice(int*);
cudaError_t cudaGetDeviceProperties(cudaDeviceProp*, int); cudaError_t cudaDriverGetVersion(int*);
cudaError_t cudaRuntimeGetVersion(int*); cudaError_t cudaMalloc(void**, size_t);
cudaError_t cudaMemcpy(void*, const void*, size_t, cudaMemcpyKind); cudaError_t cudaMemset(void*, int, size_t);
cudaError_t cudaDeviceSynchronize(); cudaError_t cudaEventCreate(cudaEvent_t*); cudaError_t cudaEventRecord(cudaEvent_t, void* = 0);
cudaError_t cudaEventSynchronize(cudaEvent_t); cudaError_t cudaEventElapsedTime(float*, cudaEvent_t, cudaEvent_t);
cudaError_t cudaGetLastError(); cudaError_t cudaMemGetInfo(size_t*, size_t*);
unsigned __cudaPushCallConfiguration(dim3, dim3, size_t = 0, void* = 0);
int cudaConfigureCall(dim3, dim3, size_t = 0, void* = 0);
}
struct cudaFuncAttributes { int numRegs; };
template <class T> cudaError_t cudaFuncGetAttributes(cudaFuncAttributes*, T*);
template <class T> cudaError_t cudaMalloc(T** p, size_t n) { return cudaMalloc((void**)p, n); }
"""


def clang_cuda():
    if not CXX:
        return False
    probe = subprocess.run([CXX, "-x", "cuda", "--cuda-device-only", "-nocudainc", "-nocudalib",
                            "--cuda-gpu-arch=sm_89", "-fsyntax-only", "-"],
                           input=b"__attribute__((global)) void k() {}", capture_output=True)
    return probe.returncode == 0


class Lowering(unittest.TestCase):
    def test_literals_and_swizzles(self):
        out = lower.lower(
            "#include <metal_stdlib>\nusing namespace metal;\n"
            "constant float3 k = float3(.5, 1e-3, 2.) * 0x1p-24f;\n"
            "struct Bead { float x, a[2]; };\n"
            "float f(constant Bead& b, thread float2& w, float4 v) {\n"
            "  w.xy += v.zw; return b.a[0] + v.r + v.xyz.x + 3; }"
        )
        self.assertIn(
            "MSL_SCENE float3 msl_constant_k() { return float3(.5f, 1e-3f, 2.f) * 0x1p-24f; }", out)
        self.assertIn("MSL_SCENE float f(const Bead& b,  float2& w, float4 v)", out)
        self.assertIn("w.ref<0,1>() += v.sw<2,3>()", out)
        self.assertIn("b.a[0] + v.x + v.sw<0,1,2>().x + 3", out)
        self.assertNotIn("metal_stdlib", out)

    def test_dead_branches_are_not_checked_or_emitted(self):
        out = lower.lower("#define A\n#ifdef A\nfloat f() { return 1.; }\n#else\n"
                          "float g() { return erf(1.); }\n#endif\n")
        self.assertIn("return 1.f", out)
        self.assertNotIn("erf", out)

    def test_rejections(self):
        for bad in (
            "float f() { return erf(1.); }",  # would bind to a double C function
            "half f() { return 1.h; }",
            "double f() { return 1.; }",
            "#include <metal_math>\n",
            "#define SQ(x) x*x\n",
            "#if FOO > 1\n#endif\n",
            "#error stop\n",
            "kernel void k(device float* o [[stage_in]]) {}",
            "float f() { return 1.;",
            "#pragma unroll\n",
            "float f(float x) { return simd_sum(x); }",
            # Directives: only bare flags, integers and aliases of known names.
            "#define X 1e-3\n",
            "#define X erf(1.)\n",
            "#define X Y\n",
            "#define X 1 + 2\n",
            "#define A\n#ifdef A junk\n#endif\n",
            "#define A\n#ifdef A\n#endif junk\n",
            "#define A\n#ifdef A\n#else B\n#endif\n",
            # Vector constants become accessors: names must stay unambiguous.
            "constant float3 k = float3(1.);\nfloat f() { float3 k = float3(2.); return k.x; }",
            "constant float3 k = float3(1.), j = float3(2.);",
            "constant float3 k = float3(1.);\nfloat msl_constant_k() { return 1.; }",
            "constant float3 k = float3(1.);\nstruct S { float k; };\nfloat f(S s) { return s.k; }",
        ):
            with self.subTest(bad=bad), self.assertRaises(lower.LoweringError):
                lower.lower(bad)

    def test_directive_comments_and_aliases(self):
        out = lower.lower("#define N 4 // count\n#define M N /* alias */\n#define F float\n"
                          "#ifdef N // guard\nF f() { return M; }\n#endif /* N */\n")
        self.assertIn("#define N 4\n", out)
        self.assertIn("#define M N\n", out)
        self.assertNotIn("count", out)
        self.assertNotIn("alias", out)
        self.assertNotIn("guard", out)

    def test_vector_constants_have_no_device_constructors(self):
        # nvcc rejects (or dynamically initialises) __device__ globals whose
        # constructors are not trivial; vec<T,N> has one. Scalars stay globals.
        out = lower.lower("constant float3 sun = normalize(float3(1., 2., 3.));\n"
                          "constant float s = 2.;\n"
                          "float3 f(float3 v) { return v * sun + s; }\n")
        self.assertIn("MSL_SCENE float3 msl_constant_sun() { return normalize(", out)
        self.assertIn("return v * msl_constant_sun() + s;", out)
        self.assertIn("MSL_GLOBAL const float s = 2.f;", out)
        model = Motion()
        found = set()
        for name in ("motion", "world", "atmosphere"):
            text = lower.lower(backend.source(name, model))
            self.assertNotRegex(text, r"MSL_GLOBAL const (float|int|uint|bool)\d")
            found |= set(re.findall(r"msl_constant_(\w+)\(\) \{", text))
        self.assertLessEqual({"sun", "beta", "solar", "mist", "strike"}, found)

    def test_real_scenes(self):
        model = Motion()
        for name in ("motion", "world", "atmosphere"):
            metal = backend.source(name, model)
            expect = (flight(scene(name, model)) + production.RETURN).encode()
            self.assertEqual(expect + core.KERNEL.read_bytes(), metal)
            out = lower.lower(metal)
            self.assertEqual(out, lower.lower(metal))
            self.assertIn("MSL_SCENE void render(", out)
            self.assertNotRegex(out, r"\bdouble\b|\[\[|\bdevice\b|\bthread\b")


    @unittest.skipUnless(clang_cuda(), "needs clang with CUDA support")
    def test_cuda_device_semantics_sm89(self):
        model = Motion()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "cuda_runtime.h").write_text(CUDA_STUB)
            for name in ("motion", "world", "atmosphere"):
                (tmp / "scene.h").write_text(lower.lower(backend.source(name, model)))
                run = subprocess.run(
                    [CXX, "-x", "cuda", "--cuda-device-only", "-nocudainc", "-nocudalib",
                     "--cuda-gpu-arch=sm_89", "-std=c++17", "-fsyntax-only", "-D__CUDACC__",
                     "-include", str(tmp / "cuda_runtime.h"), f"-I{tmp}",
                     f"-I{backend.HERE}", str(backend.HERE / "host.cu")],
                    capture_output=True, text=True)
                self.assertEqual(0, run.returncode, run.stderr[-2000:])


class References(unittest.TestCase):
    def test_philox_known_answers(self):
        # Random123 kat_vectors for philox4x32_10.
        self.assertEqual(reference.philox((0, 0, 0, 0), (0, 0)),
                         (0x6627E8D5, 0xE169C58D, 0xBC57AC4C, 0x9B00DBD8))
        self.assertEqual(
            reference.philox((0x243F6A88, 0x85A308D3, 0x13198A2E, 0x03707344),
                             (0xA4093822, 0x299F31D0)),
            (0xD16CFE09, 0x94FDCCEB, 0x5001E420, 0x24126EA1))

    def test_sampler_seams_and_levels(self):
        _, levels, _ = reference.mips_fnv()
        s = reference.sample
        self.assertEqual(s(levels, -1e-3, 0.3, 0.6, 0), s(levels, 1 - 1e-3, 0.3, 0.6, 0))
        self.assertEqual(s(levels, 0.3, 0.4, 0.5, 0), s(levels, 2.3, -0.6, 7.5, 0))
        texel = levels[0][0, 0, 0] / 255
        self.assertAlmostEqual(s(levels, 0.5 / 128, 0.5 / 128, 0.5 / 128, 0), texel, places=6)
        top = levels[7][0, 0, 0] / 255
        for lod in (7, 100):
            self.assertAlmostEqual(s(levels, 0.4, 0.6, 0.2, lod), top, places=6)
        self.assertEqual(s(levels, 0.4, 0.6, 0.2, -3), s(levels, 0.4, 0.6, 0.2, 0))
        self.assertEqual(s(levels, 0.4, 0.6, 0.2, float("nan")), s(levels, 0.4, 0.6, 0.2, 0))
        a, b, mid = (s(levels, 0.37, 0.19, 0.81, lod) for lod in (2, 3, 2.5))
        self.assertAlmostEqual(mid, (a + b) / 2, places=6)
        # Bounded rounding: a level fraction below 1/512 rounds to the base level.
        self.assertEqual(s(levels, 0.37, 0.19, 0.81, 2 + 1 / 1024), a)
        # Mips round half up: 2x2x2 parents summing to 4 average to 1.
        parent = np.zeros(128**3, np.uint8)
        parent.reshape(128, 128, 128)[:2, :2, :2] = [[[1, 1], [1, 1]], [[0, 0], [0, 1]]]
        self.assertEqual(reference.mips(parent)[1][0, 0, 0], 1)

    def test_grade_matches_existing_view(self):
        a = np.random.default_rng(3).random((804, 1920, 3), np.float32) * 2
        self.assertTrue(np.array_equal(view(a, 0.9), compare.grade(a, 0.9)))


@unittest.skipUnless(CXX, "needs clang++ for the CPU backend")
class CpuBackend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.builds = cls.tmp / "builds"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def render(self, out, frames, **kw):
        kw = dict(dict(backend="cpu", builds=self.builds, spp=1, raster=TINY), **kw)
        return list(backend.render(out, frames, **kw))

    def test_selftest_and_build_cache(self):
        metal = backend.source("atmosphere", Motion())
        first = backend.build(metal, "cpu", self.builds)
        self.assertTrue(first["identity"].startswith("cpu "))
        self.assertFalse(backend.build(metal, "cpu", self.builds)["fresh"])
        # A changed executable is rebuilt, never reused.
        first["exe"].write_bytes(first["exe"].read_bytes() + b"\0")
        again = backend.build(metal, "cpu", self.builds)
        self.assertTrue(again["fresh"])
        self.assertEqual(first["executable"], again["executable"])

    def test_device_swap_reidentifies_or_fails_closed(self):
        builds = self.tmp / "swap"
        out = self.tmp / "swap-frames"
        first = self.render(out, [1439], builds=builds)[0]
        metal = backend.source("atmosphere", Motion())
        real = backend.build(metal, "cpu", builds)
        swapped = real["identity"] + " swapped"
        with mock.patch.object(backend, "query_identity", return_value=swapped) as ask:
            again = backend.build(metal, "cpu", builds)
            self.assertTrue(ask.called)
            self.assertEqual(swapped, again["identity"])
            self.assertEqual(real["identity"], again["reidentified"])
            self.assertFalse(again["fresh"])
            # The swapped identity is a new frame key, so the cached frame is not
            # reused; the real host then answers with its own identity, so
            # nothing is published under the wrong one.
            with self.assertRaisesRegex(ValueError, "renderer changed"):
                self.render(out, [1439], builds=builds)
        self.assertEqual(1, len(list(out.glob("*/linear.exr"))))
        with mock.patch.object(backend, "query_identity", side_effect=ValueError("gone")):
            with self.assertRaises(ValueError):
                backend.build(metal, "cpu", builds)
        back = backend.build(metal, "cpu", builds)
        self.assertEqual((real["identity"], swapped), (back["identity"], back["reidentified"]))
        self.assertEqual([(first["key"], True)],
                         [(r["key"], r["reused"]) for r in self.render(out, [1439], builds=builds)])

    def test_recovery_joins_batches_and_corruption(self):
        out = self.tmp / "frames"
        rows = self.render(out, [1016, 1439])
        self.assertEqual([(r["frame"], r["witness"]) for r in rows],
                         [(1016, True), (1016, False), (1439, False)])
        self.assertEqual(rows[0]["pixels"], rows[1]["pixels"])  # World/Atmosphere join
        self.assertTrue(all(r["reused"] for r in self.render(out, [1016, 1439])))
        batch = self.render(self.tmp / "batch", [1016, 1439], batch=2)
        self.assertEqual([r["sha256"] for r in rows], [r["sha256"] for r in batch])
        self.assertEqual([r["key"] for r in rows], [r["key"] for r in batch])
        # One flipped EXR byte regenerates only that frame, to the same bytes.
        exr = out / rows[2]["key"] / "linear.exr"
        data = bytearray(exr.read_bytes())
        data[-5] ^= 1
        exr.write_bytes(data)
        again = self.render(out, [1016, 1439])
        self.assertEqual([r["reused"] for r in again], [True, True, False])
        self.assertEqual(again[2]["sha256"], rows[2]["sha256"])
        # A resealed stale key (other seed) is not reused.
        record = out / rows[2]["key"] / "frame.json"
        saved = json.loads(record.read_bytes())
        saved.pop("seal")
        saved["key"]["seed"] = 16
        core.publish_json(record, dict(saved, seal=core.digest(core.encode(saved))))
        self.assertFalse(self.render(out, [1439])[0]["reused"])
        # A different seed is a different key and a different picture.
        other = self.render(out, [1439], seed=16)[0]
        self.assertNotEqual(other["key"], rows[2]["key"])

    def test_interrupted_render_publishes_nothing(self):
        out = self.tmp / "timeout"
        with self.assertRaises(subprocess.TimeoutExpired):
            self.render(out, [589], renderer_timeout=0.001)
        self.assertEqual(list(out.glob("*/linear.exr")), [])
        self.assertFalse(self.render(out, [589])[0]["reused"])

    def stub(self, identity, value):
        """A fake host: given identity line, then constant pixels."""
        exe = self.tmp / f"stub-{abs(hash((identity, value)))}"
        pixels = struct.pack("<f", value) * (TINY[0] * TINY[1] * 3)
        exe.write_text(f"#!{sys.executable}\nimport sys\nsys.stdin.buffer.read()\n"
                       f"sys.stdout.buffer.write({(identity + chr(10)).encode()!r} + {pixels!r})\n"
                       "sys.stderr.write('TIMING {\"kernel\": 0}\\n')\n")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        return exe

    def recover_stub(self, out, built_identity, printed, value):
        exe = self.stub(printed, value)
        key = {"width": TINY[0], "height": TINY[1], "channels": ["B", "G", "R"], "frame": 1,
               "executable": core.digest(exe.read_bytes())}
        built = {"exe": exe, "identity": built_identity}
        return backend.recover(out, key, {"batch": 1}, built, b"")

    def test_nonfinite_and_wrong_backend_fail_closed(self):
        out = self.tmp / "stub"
        with self.assertRaises(ValueError):
            self.recover_stub(out, "cuda device=x", "cuda device=x", float("nan"))
        with self.assertRaises(ValueError):  # a CPU answer to a CUDA key
            self.recover_stub(out, "cuda device=x", "cpu threads=8", 0.5)
        self.assertEqual(list(out.glob("*/linear.exr")), [])
        row, _, _ = self.recover_stub(out, "cuda device=x", "cuda device=x", 0.5)
        self.assertFalse(row["reused"])


class Gates(unittest.TestCase):
    def test_orientation_and_thresholds(self):
        rng = np.random.default_rng(5)
        ref = rng.random((40, 96, 3), np.float32)
        self.assertTrue(compare.picture(ref, ref.copy(), 1.0)["pass"])
        self.assertFalse(compare.picture(ref, ref[::-1].copy(), 1.0)["pass"])
        self.assertFalse(compare.picture(ref, ref[:, ::-1].copy(), 1.0)["pass"])
        self.assertFalse(compare.picture(ref, ref * 1.02, 1.0)["pass"])  # 2% linear
        self.assertTrue(compare.picture(ref, ref * 1.002, 1.0)["pass"])

    def test_tiles_catch_dropped_blocks(self):
        h, w = 402, 960
        y, x = np.mgrid[:h, :w]
        bright = ((0.5 + 0.4 * x / w + 0.05 * np.sin(y / 17))[:, :, None]
                  * np.array([1, 0.95, 0.9])).astype(np.float32)
        for y0, x0, bh, bw in ((8, 32, 8, 16), (100, 400, 96, 96), (400, 944, 2, 16)):
            cand = bright.copy()
            cand[y0:y0 + bh, x0:x0 + bw] = 0
            m = compare.picture(bright, cand, 1.0)
            with self.subTest(block=(bh, bw)):
                self.assertFalse(m["pass"])
                self.assertGreater(m["tiles"]["max_mae"], compare.GATES["tile_mae"])
                tx, ty = m["tiles"]["at"]
                self.assertTrue(x0 <= tx < x0 + bw and y0 <= ty < y0 + bh)
        # The dropped 16x8 group passes every whole-frame and crop gate on its own.
        cand = bright.copy()
        cand[8:16, 32:48] = 0
        m = compare.picture(bright, cand, 1.0)
        self.assertLessEqual(m["full"]["luma_mae"], compare.GATES["luma_mae"])
        self.assertLessEqual(m["full"]["luma_p99"], compare.GATES["luma_p99"])
        # Partial bottom tiles (402 = 50 * 8 + 2) are measured over their own pixels.
        t = compare.tiles(np.zeros((402, 960)))
        self.assertEqual((32, 0), (t["min_pixels"], t["over_gate"]))

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_temporal_catches_gain_flicker(self):
        h, w = 96, 160
        x = np.linspace(0, 1, w, dtype=np.float32)
        mid = np.broadcast_to((0.17 + 0.06 * x)[None, :, None], (h, w, 3)).copy()
        bright = mid * 6

        def deltas(image, flicker, graded):
            ref = [compare.grade(image, 1.0)] * 5
            gains = [1 + 0.009 * (-1) ** i for i in range(5)]
            if graded:  # gain on the display-referred picture
                cand = [np.rint(np.clip(r * g, 0, 65535)).astype("<u2") for r, g in zip(ref, gains)]
            else:
                cand = [compare.grade(image * (g if flicker else 1), 1.0) for g in gains]
            with tempfile.TemporaryDirectory() as tmp:
                a, b = Path(tmp) / "a.mp4", Path(tmp) / "b.mp4"
                compare.encode(ref, a)
                compare.encode(cand, b)
                return max(compare.temporal(compare.decode_luma(a, w, h, 5),
                                            compare.decode_luma(b, w, h, 5)))

        gate = compare.GATES["temporal_mae"]
        self.assertEqual(1.0, gate)
        self.assertLess(deltas(mid, False, False), 0.1)  # same pictures, same codec
        self.assertGreater(deltas(mid, True, False), gate)  # linear-light, mid tones
        self.assertGreater(deltas(bright, True, True), gate)  # display-referred, bright
        # Known limit, not tuned away: on bright frames the tone curve compresses a
        # linear-light 0.9% swing below one level per transition.
        self.assertLess(deltas(bright, True, False), gate)

    def test_evidence_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                compare.lines(Path(tmp) / "missing.jsonl")
            (Path(tmp) / "empty.jsonl").write_text("")
            with self.assertRaises(ValueError):
                compare.lines(Path(tmp) / "empty.jsonl")
        row = {"frame": 1, "witness": False, "key": "k", "pixels": "p", "sha256": "s"}
        with self.assertRaises(ValueError):
            compare.hashes([row, row])



class Evidence(unittest.TestCase):
    """Cheap evidence checks run before any EXR is read."""

    HOST = dict.fromkeys(compare.HOST, 0.0)

    def tree(self, root, name, key, profile="smoke", override=None):
        base = root / name
        for stage in bench.STAGES:
            base.mkdir(parents=True, exist_ok=True)
            summary = {"stage": stage, "backend": name, "profile": profile,
                       "wall": 1.0, "peak_rss_bytes": 1}
            if stage == "recover":
                summary.update(interrupt=dict(summary), resume=dict(summary))
            summary.update((override or {}).get(stage, {}))
            (base / f"{stage}.json").write_text(json.dumps(summary))
            cache = base / {"verify": "warm"}.get(stage, stage) / "k"
            cache.mkdir(parents=True, exist_ok=True)
            (cache / "frame.json").write_text(json.dumps({"key": key(stage)}))
            row = json.dumps({"frame": 1, "key": "k", "reused": False, "host": self.HOST,
                              "compile_seconds": 0.0, "verify_seconds": 0.0})
            for file in [f"{stage}.jsonl"] + (["recover-resume.jsonl"] if stage == "recover" else []):
                (base / file).write_text(row + "\n")
        (base / "preflight.json").write_text(json.dumps({"inputs": {"x": 1}}))

    @staticmethod
    def kit(name, renderer=None, executable="e"):
        return lambda stage: {
            "namespace": backend.NAMESPACE, "backend": name, "part": "world",
            "build": {"backend": name, "namespace": backend.NAMESPACE},
            "renderer": renderer(stage) if renderer else f"{name} device=x",
            "executable": executable}

    def test_identity_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.tree(root / "ok", "cuda", self.kit("cuda"))
            ids = compare.identities(root / "ok", "cuda", "smoke")
            self.assertEqual("cuda device=x", ids["renderer"])
            self.assertEqual({"world"}, set(ids["parts"]))
            bad = {
                "renamed cpu": ("cuda", self.kit("cpu"), None),
                "cpu renderer": ("cuda", self.kit("cuda", lambda s: "cpu threads=8"), None),
                "device swap": ("cuda", self.kit("cuda", lambda s: f"cuda device={s == 'batch'}"),
                                None),
                "other profile": ("cuda", self.kit("cuda"), {"warm": {"profile": "matched"}}),
                "other stage": ("cuda", self.kit("cuda"), {"warm": {"stage": "cold"}}),
                "no timing": ("cuda", self.kit("cuda"), {"cold": {"wall": None}}),
                "metal with kit keys": ("metal", self.kit("metal"), None),
            }
            for name, (b, key, override) in bad.items():
                with self.subTest(name):
                    self.tree(root / name, b, key, override=override)
                    with self.assertRaises((ValueError, KeyError)):
                        compare.identities(root / name, b, "smoke")
            self.tree(root / "rebuilt", "cuda", self.kit("cuda", executable="e"))
            (root / "rebuilt/cuda/batch/k/frame.json").write_text(
                json.dumps({"key": self.kit("cuda", executable="other")("batch")}))
            with self.assertRaises(ValueError):
                compare.identities(root / "rebuilt", "cuda", "smoke")

    def test_failed_compare_leaves_nothing_and_reports_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.tree(root, "cuda", self.kit("cpu"))  # CPU evidence renamed cuda
            self.tree(root, "metal", lambda s: {"renderer": "Apple M2"})
            with self.assertRaises(ValueError):
                compare.compare(root, "metal", "cuda", "smoke")
            self.assertEqual([], [p.name for p in root.iterdir() if "compare" in p.name])
            with self.assertRaises(ValueError):  # matched speed is Metal -> CUDA only
                compare.compare(root, "metal", "cpu", "matched")
            (root / "compare-cuda").mkdir()
            (root / "compare-cuda/report.json").write_text("{}")
            with self.assertRaises(ValueError):
                compare.compare(root, "metal", "cuda", "smoke")
            self.assertEqual("{}", (root / "compare-cuda/report.json").read_text())


class Bench(unittest.TestCase):
    def test_stage_timeout_kills_its_own_session(self):
        child = ("import subprocess, sys, time\n"
                 "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                 "print(p.pid, flush=True)\ntime.sleep(60)\n")
        with tempfile.TemporaryDirectory() as tmp:
            out, err = (open(Path(tmp) / n, "w+b") for n in ("out", "err"))
            with out, err:
                start = time.monotonic()
                with self.assertRaises(subprocess.TimeoutExpired):
                    bench.launch([sys.executable, "-c", child], out, err, timeout=1.0)
                self.assertLess(time.monotonic() - start, 10)
                out.seek(0)
                grandchild = int(out.read())
        for _ in range(100):  # SIGKILL reached the grandchild in the same session
            try:
                os.kill(grandchild, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail("grandchild survived the stage timeout")

    def test_timeout_reaches_the_renderer(self):
        cmd = bench.command("cuda", Path("r"), "warm", [998], 1, 1, "smoke", Path("b"), 77.0)
        self.assertEqual(["--timeout", "77.0"], cmd[-2:])

    def test_preflight_pins_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                bench.preflight(root, "cuda", "smoke", expect="0" * 64)
            self.assertFalse((root / "cuda/preflight.json").exists())
            bench.preflight(root, "metal", "smoke")
            found = json.loads((root / "metal/preflight.json").read_text())
            self.assertEqual({"motion", "world", "atmosphere"}, set(found["inputs"]["parts"]))
            bench.preflight(root, "cuda", "smoke", expect=found["digest"])
            with self.assertRaises(ValueError):  # cold needs a preflight
                bench.run(root, "cpu", "cold", "smoke")


if __name__ == "__main__":
    unittest.main()
