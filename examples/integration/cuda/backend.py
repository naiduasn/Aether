"""Render absolute Last Drop frame IDs through the lowered scene on CUDA or CPU.

The same generated Metal source as production.py is lowered (lower.py),
compiled once per part and backend, self-tested, then run per frame. Frames
publish through Core's unchanged EXR writer and sealed records, in a cache
whose keys name this kit, the backend, device, toolchain, driver and
executable. There is no fallback between backends.
"""

import argparse
import json
import os
import platform
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

from director.sync import read
from director.timeline import resolve
from director.verify import equal
from engine import core, linear
from examples.atmosphere.run import flight, noise
from examples.motion.profile import Motion

from .. import production
from ..cache import scene
from ..run import PIN, SOURCE, ranges
from . import lower

NAMESPACE = "aether-cuda-feasibility/1"
HERE = Path(__file__).resolve().parent
BACKENDS = ("cuda", "cpu")
# FP32 without fast math or contraction on both backends.
FLAGS = {
    "cuda": [
        "-x", "cu", "-std=c++17", "-O3", "--fmad=false", "-prec-div=true",
        "-prec-sqrt=true", "-ftz=false",
    ],
    "cpu": ["-x", "c++", "-std=c++17", "-O3", "-ffp-contract=off", "-fno-fast-math", "-pthread"],
}


def compiler(backend):
    if backend == "cuda":
        # First target: RTX 4000 Ada (sm_89, CUDA 11.8 or newer).
        arch = os.environ.get("AETHER_CUDA_ARCH", "sm_89")
        return [os.environ.get("NVCC", "nvcc"), *FLAGS["cuda"], f"-arch={arch}"]
    if backend == "cpu":
        return [os.environ.get("CXX", "clang++"), *FLAGS["cpu"]]
    raise ValueError(f"backend must be one of {BACKENDS}")


def toolchain(backend):
    cmd = compiler(backend)
    version = subprocess.check_output([cmd[0], "--version"], text=True)
    return cmd, version.strip()


def source(name, model):
    """Exactly the bytes production.render hands to Metal for this part."""
    return (flight(scene(name, model)) + production.RETURN).encode() + core.KERNEL.read_bytes()


def selfcheck(report, backend):
    """Philox KATs (Random123) through the lowered Core block, and sampler laws."""
    equal("selftest backend", backend, report["backend"])
    equal(
        "philox vectors",
        [
            [0x6627E8D5, 0xE169C58D, 0xBC57AC4C, 0x9B00DBD8],
            [0x408F276D, 0x41C83B0E, 0xA20BC7C6, 0x6D5451FD],
            [0xD16CFE09, 0x94FDCCEB, 0x5001E420, 0x24126EA1],
        ],
        report["philox"],
    )
    from .reference import mips_fnv, philox, random01, sample

    # %.9g round-trips float32 exactly.
    got = [float(np.float32(x)) for x in report["random"]]
    equal("random01", [random01(77777, 998, 31, 15, 5 * d) for d in range(4)], got)
    equal("philox reference", [list(philox(*c)) for c in (
        ((0, 0, 0, 0), (0, 0)),
        ((2**32 - 1,) * 4, (2**32 - 1,) * 2),
        ((0x243F6A88, 0x85A308D3, 0x13198A2E, 0x03707344), (0xA4093822, 0x299F31D0)),
    )], report["philox"])
    volume, levels, fnv = mips_fnv()
    equal("mip levels", 8, report["levels"])
    equal("mip chain", fnv, report["mips"])
    for x, y, z, lod, got in report["probes"]:
        want = sample(levels, x, y, z, lod)
        if not abs(got - want) <= 2e-6:
            raise ValueError(f"sampler probe {x, y, z, lod}: {got} != {want}")


def query_identity(exe, backend, timeout=None):
    """The executable's actual identity on this machine now. Fail closed."""
    try:
        run = subprocess.run([str(exe), "--identity"], capture_output=True, text=True,
                             timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"renderer identity unavailable: {exc}") from exc
    identity = run.stdout.strip()
    if not identity.startswith(backend + " ") or "\n" in identity:
        raise ValueError(f"wrong backend identity {identity!r}")
    return identity


def selftest(exe, backend, timeout=None):
    raw = subprocess.run([str(exe), "--selftest"], capture_output=True, timeout=timeout,
                         check=True).stdout
    selfcheck(json.loads(raw), backend)
    return core.digest(raw)


def seal(path, saved):
    core.publish_json(path, dict(saved, seal=core.digest(core.encode(saved))))


def build(metal, backend, root, timeout=None):
    """Lower, compile and self-test one part. Reuse a sealed build only if identical.

    A cached hit still asks the executable who it is. A different device,
    driver or runtime re-runs the self-test and updates the identity, which
    re-keys every frame. A host that cannot answer fails the run.
    """
    cmd, version = toolchain(backend)
    lowered = lower.lower(metal)
    spec = {
        "namespace": NAMESPACE,
        "backend": backend,
        "compiler": cmd,
        "toolchain": core.digest(version.encode()),
        "metal": core.digest(metal),
        "lowered": core.digest(lowered.encode()),
        "lower": core.digest((HERE / "lower.py").read_bytes()),
        "msl": core.digest((HERE / "msl.h").read_bytes()),
        "host": core.digest((HERE / "host.cu").read_bytes()),
        "machine": platform.machine(),
    }
    folder = Path(root) / core.digest(core.encode(spec))
    exe, record = folder / "host", folder / "build.json"
    saved = None
    try:
        saved = json.loads(record.read_bytes())
        if saved.pop("seal") != core.digest(core.encode(saved)) or saved["spec"] != spec:
            saved = None
        elif core.digest(exe.read_bytes()) != saved["executable"]:
            saved = None
    except (OSError, ValueError, KeyError, TypeError):
        saved = None
    if saved is not None:
        identity = query_identity(exe, backend, timeout)
        if identity != saved["identity"]:
            saved = dict(saved, identity=identity, selftest=selftest(exe, backend, timeout),
                         reidentified=saved["identity"])
            seal(record, saved)
        return dict(saved, exe=exe, compile_seconds=0.0, fresh=False)
    folder.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=folder.parent, prefix=".build-"))
    try:
        (stage / "scene.h").write_text(lowered)
        start = time.monotonic()
        subprocess.run(
            [*cmd, f"-I{HERE}", f"-I{stage}", str(HERE / "host.cu"), "-o", str(stage / "host")],
            check=True, timeout=timeout,
        )
        seconds = time.monotonic() - start
        saved = {
            "spec": spec,
            "executable": core.digest((stage / "host").read_bytes()),
            "identity": query_identity(stage / "host", backend, timeout),
            "selftest": selftest(stage / "host", backend, timeout),
            "compile_seconds": seconds,
        }
        seal(stage / "build.json", saved)
        if folder.exists():
            shutil.rmtree(folder)  # a damaged earlier build of the same spec
        stage.rename(folder)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return dict(saved, exe=exe, fresh=True)


def preflight(frames):
    """Input digests any machine computes in seconds, without a GPU or compiler.

    Run first on the reference and on the NVIDIA host: equal digests mean the
    same Metal source, lowering, volume, poses, camera, revision and kit code.
    """
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    model = Motion()
    data = production.camera()
    parts = {}
    for name in ranges(cut):
        metal = source(name, model)
        parts[name] = {"metal": core.digest(metal),
                       "lowered": core.digest(lower.lower(metal).encode())}
    inputs = {
        "revision": PIN,
        "camera": production.CAMERA,
        "picture": cut["input_sha256"]["aether"],
        "volume": core.digest(noise().tobytes()),
        "poses": {str(f): core.digest(production.pose(data, f)) for f in sorted(set(frames))},
        "parts": parts,
        "kit": {p.name: core.digest(p.read_bytes()) for p in sorted(HERE.glob("*"))
                if p.suffix in (".py", ".h", ".cu")},
    }
    return {"inputs": inputs, "digest": core.digest(core.encode(inputs))}


def request(w, h, frame, seed, spp, batch, params, volume):
    return struct.pack("<8I", w, h, frame, seed, spp, batch, 24, 1) + params + volume


def timing(stderr):
    lines = [x for x in stderr.decode().splitlines() if x.startswith("TIMING ")]
    equal("host timing lines", 1, len(lines))
    return json.loads(lines[0][7:])


def recover(output, key, provenance, built, payload, timeout=None):
    """Commit one frame through Core's publication, or verify it before reuse."""
    w, h = key["width"], key["height"]
    folder = output / core.digest(core.encode(key))
    folder.mkdir(parents=True, exist_ok=True)
    path, record = folder / "linear.exr", folder / "frame.json"
    start = time.monotonic()
    saved = core.cached(path, record, key, w, h)
    verify_s = time.monotonic() - start
    reused = saved is not None
    host = None
    if not reused:
        exe = built["exe"]
        identity = (built["identity"] + "\n").encode()
        if core.digest(exe.read_bytes()) != key["executable"]:
            raise ValueError("executable changed before render")
        run = subprocess.run([exe], input=payload, capture_output=True, timeout=timeout)
        if run.returncode:
            raise subprocess.CalledProcessError(run.returncode, [str(exe)], run.stdout, run.stderr)
        if not run.stdout.startswith(identity) or core.digest(exe.read_bytes()) != key["executable"]:
            raise ValueError("renderer changed during render")
        host = timing(run.stderr)
        pixels = memoryview(run.stdout)[len(identity):]
        equal("pixel bytes", w * h * 12, len(pixels))
        t = time.monotonic()
        checksum = core.publish_frame(path, pixels, w, h, key["channels"])
        saved = {
            "key": key,
            "sha256": checksum,
            "pixels": core.digest(pixels),
            "created": provenance,
        }
        core.publish_json(record, dict(saved, seal=core.digest(core.encode(saved))))
        verify_s = time.monotonic() - t
    receipt = {
        "frame": key["frame"],
        "key": folder.name,
        "reused": reused,
        "pixels": saved["pixels"],
        "sha256": saved["sha256"],
        "provenance": provenance,
    }
    core.publish_json(folder / (core.digest(core.encode(provenance)) + ".json"), receipt)
    return receipt, host, verify_s


def render(output, frames, *, backend, builds, spp=4, batch=1, seed=15, scale=2,
           raster=None, renderer_timeout=None):
    """Mirror production.render: same schedule, witnesses and handle checks."""
    core.integer(spp, 1, 64)
    core.integer(batch, 1, 2)
    core.integer(seed)
    core.integer(scale, 1, 2)
    compiler(backend)
    cut = resolve(read(SOURCE), source=SOURCE.name)
    equal("revision", PIN, cut["revision"])
    plan = ranges(cut)
    frames = tuple(frames)
    for frame in frames:
        core.integer(frame, 0, cut["frames"] - 1)
    w, h = raster or (960 * scale, 402 * scale)
    core.integer(w, 1, 4096)
    core.integer(h, 1, 4096)
    output = Path(output)
    data = production.camera()
    model = Motion()
    volume = noise().tobytes()
    shared = {
        "namespace": NAMESPACE,
        "backend": backend,
        "picture": cut["input_sha256"]["aether"],
        "fps": cut["fps"],
        "width": w,
        "height": h,
        "channels": list(linear.RGB),
        "seed": seed,
        "spp": spp,
        "sampler": "philox4x32-10-v1",
        "shutter": "0",
        "os": platform.platform(),
        "driver": core.digest(Path(core.__file__).read_bytes()),
        "format": core.digest(Path(linear.__file__).read_bytes()),
        "adapter": core.digest(Path(production.__file__).read_bytes()),
        "kit": core.digest(Path(__file__).read_bytes()),
        "volume": core.digest(volume),
    }
    parts = {}
    for frame in frames:
        params = production.pose(data, frame)
        witness = None
        for name, (first, stop, end) in plan.items():
            if not first <= frame < end:
                continue
            start = time.monotonic()
            if name not in parts:
                metal = source(name, model)
                parts[name] = (metal, build(metal, backend, builds, renderer_timeout))
            metal, built = parts[name]
            key = dict(
                shared,
                renderer=built["identity"],
                executable=built["executable"],
                build=built["spec"],
                part=name,
                frame=frame,
                pose=core.digest(params),
                shader=core.digest(metal),
            )
            provenance = {
                "revision": PIN,
                "camera": production.CAMERA,
                "batch": batch,
                "part": name,
                "frames": [first, stop],
                "handle": [stop, end],
            }
            payload = request(w, h, frame, seed, spp, batch, params, volume)
            row, host, verify_s = recover(output, key, provenance, built, payload, renderer_timeout)
            if frame >= stop:
                witness = row["pixels"]
            elif witness:
                equal(f"linear handle {frame}", witness, row["pixels"])
            yield dict(
                row,
                seconds=time.monotonic() - start,
                witness=frame >= stop,
                compile_seconds=built.pop("compile_seconds", 0.0),
                host=host,
                verify_seconds=verify_s,
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("frames", type=int, nargs="+")
    p.add_argument("--backend", required=True, choices=BACKENDS)
    p.add_argument("--builds", type=Path, required=True, help="compiled host cache")
    p.add_argument("--spp", type=int, default=4)
    p.add_argument("--batch", type=int, default=1)
    p.add_argument("--seed", type=int, default=15)
    p.add_argument("--scale", type=int, default=2, help="1 for 960x402, 2 for 1920x804")
    p.add_argument("--timeout", type=float, default=None, help="seconds per renderer")
    a = p.parse_args()
    rows = render(a.output, a.frames, backend=a.backend, builds=a.builds, spp=a.spp,
                  batch=a.batch, seed=a.seed, scale=a.scale, renderer_timeout=a.timeout)
    for row in rows:
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
