"""One local writer. Commit individual takes only after the host exits cleanly."""

import shlex
import subprocess
import time

from director.revision import digest
from director.sync import read
from director.verify import checksum, equal
from examples.atmosphere.run import prepare
from examples.lastdrop.check import compare, motion
from examples.lastdrop.run import HERE as CINEMA
from examples.lastdrop.run import build, export
from examples.motion import trajectory
from examples.motion.profile import Motion
from examples.motion.run import source
from examples.world.run import shader

from .run import HERE, SIZE, ranges, save


def hardware(stage):
    probe = stage / "device"
    subprocess.run(
        [
            "clang++",
            "-fobjc-arc",
            "-framework",
            "Metal",
            "-framework",
            "Foundation",
            HERE / "device.mm",
            "-o",
            probe,
        ],
        check=True,
    )
    return [
        subprocess.check_output(cmd, text=True).strip()
        for cmd in ([probe], ["sw_vers", "-buildVersion"], ["clang++", "-dumpversion"])
    ]


def host_sources():
    deps = subprocess.check_output(
        [
            "clang++",
            "-std=c++17",
            "-O3",
            "-fobjc-arc",
            "-MM",
            "-MT",
            "host",
            "render.mm",
        ],
        cwd=CINEMA,
        text=True,
    )
    return [checksum(CINEMA / p) for p in shlex.split(deps.replace("\\\n", " "))[1:]]


def scene(name, model):
    extra = source(model) if name == "motion" else shader() if name == "world" else ""
    return "#define REFLECTION_STEPS 600\n" + extra


def inputs(stage, cut):
    """Materialize exactly what Metal will read in a fresh scratch directory."""
    plan = ranges(cut)
    model = Motion()
    trajectory.export(stage, model)
    trajectory.read(stage, model)
    export(stage, tracked=True)
    exe = build(stage, True)
    shared = {
        "picture": cut["input_sha256"]["aether"],
        "device": hardware(stage),
        "host": checksum(exe),
        "sources": host_sources(),
        "camera": checksum(stage / "motion.json"),
        "raster": [960, 402, "rgba8"],
        "fps": cut["fps"],
    }
    result = {}
    for name, (first, stop, end) in plan.items():
        folder = stage / name
        prepare(folder, scene(name, model))
        result[name] = dict(
            shared,
            part=name,
            frames=[first, stop],
            handle=[stop, end],
            metal=checksum(folder / "flight.metal"),
            texture=checksum(folder / "noise.bin"),
            argv=[
                str(first),
                str(end),
                "1",
                name + ".trace",
                "--tracked" if name == "motion" else "--atmosphere",
            ],
        )
        if name == "motion":
            result[name]["trajectory"] = checksum(stage / "trajectory.json")
    return result


def validate(folder, spec, camera):
    name = spec["part"]
    raw, trace = (folder / (name + ext) for ext in (".rgba", ".trace"))
    first, _stop = spec["frames"]
    _, end = spec["handle"]
    equal("bytes", (end - first) * SIZE, raw.stat().st_size)
    compare(camera, trace, first, end)
    return {"rgba_sha256": checksum(raw), "trace_sha256": checksum(trace)}


def hit(folder, spec, camera):
    try:
        record = read(folder / "take.json")
        seal = record.pop("sha256")
        equal("take checksum", seal, digest(record))
        equal("inputs", spec, record["inputs"])
        equal("take", validate(folder, spec, camera), record["files"])
        return record
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def takes(stage, cache, cut, *, require_hits=False):
    specs = inputs(stage, cut)
    camera = motion(stage)
    records = {}
    for name, spec in specs.items():
        folder = cache / digest(spec)
        record = hit(folder, spec, camera)
        reused = record is not None
        if not reused:
            if require_hits:
                raise ValueError("missing or invalid take: " + name)
            start = time.monotonic()
            work = stage / name
            with (work / (name + ".rgba")).open("xb") as stream:
                subprocess.run(
                    [stage / "render", *spec["argv"]],
                    cwd=work,
                    stdout=stream,
                    check=True,
                )
            record = {
                "inputs": spec,
                "files": validate(work, spec, camera),
                "rendered_revision": cut["revision"],
                "render_seconds": time.monotonic() - start,
            }
            save(work / "take.json", dict(record, sha256=digest(record)))
            folder.mkdir(parents=True, exist_ok=True)
            for leaf in (name + ".rgba", name + ".trace", "take.json"):
                (work / leaf).replace(folder / leaf)
        for ext in (".rgba", ".trace"):
            leaf = name + ext
            (stage / leaf).hardlink_to(folder / leaf)
        records[name] = dict(
            revision=cut["revision"],
            frames=spec["frames"],
            handle=spec["handle"],
            reused=reused,
            input_sha256=digest(spec),
            **record,
            **record["files"],
        )
        print(
            name,
            "hit" if reused else "render",
            digest(spec),
            record["render_seconds"],
            flush=True,
        )
    return records
