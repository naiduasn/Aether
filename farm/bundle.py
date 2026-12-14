"""Create immutable submissions and check the engine's original receipts."""

import json
import re
import subprocess
import zipfile
from fractions import Fraction
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .render import BENCHMARKS, load
from .transfer import LIMIT, check, relative, sha

ROOT = Path(__file__).resolve().parents[1]


class Job(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    version: Literal[1]
    worker: str = Field(pattern=r"^[A-Za-z0-9_-]{1,63}$")
    engine: str = Field(pattern=r"^[0-9a-f]{40}$")
    operation: Literal[
        "preview", "sequence", "production", "benchmark", "benchmark-long", "benchmark-film"
    ]
    project: str | None
    frames: list[int]
    width: int = Field(ge=160, le=16384, multiple_of=2)
    samples: int = Field(ge=1, le=128)
    files: dict[str, str]

    def validate_inputs(self, folder):
        actual = {
            p.relative_to(folder).as_posix(): sha(p)
            for p in folder.rglob("*")
            if p.is_file() and p != folder / "job.json"
        }
        check(actual == self.files, "input hashes differ")
        if self.operation in BENCHMARKS:
            check(
                self.frames == []
                and self.project is None
                and not self.files
                and self.width == 1920
                and self.samples == 2,
                "invalid fixed benchmark",
            )
            return
        check(len(self.frames) == 2 and 0 <= self.frames[0] < self.frames[1], "invalid range")
        if self.operation == "benchmark-film":
            check(
                self.frames == [0, 1440]
                and self.samples == 2
                and self.width == 1920
                and not self.files
                and self.project
                and re.fullmatch("[0-9a-f]{32}", self.project),
                "invalid benchmark job ID or film settings",
            )
            return
        if self.operation == "production":
            check(
                self.frames
                and self.frames[1] <= 1440
                and self.samples <= 64
                and not self.files
                and self.project is None
                and self.width == 1920,
                "invalid production range",
            )
            return
        check(self.project and relative(self.project).name == self.project, "invalid project name")
        root = folder / "project"
        project = load(root / self.project)
        if self.operation == "sequence":
            for clip in project["clips"]:
                check(
                    load(root / relative(clip["project"]))["library"]["digest"],
                    "missing Library lock",
                )
        else:
            check(project["library"]["digest"], "missing Library lock")


def main_revision():
    return subprocess.check_output(
        [
            "git",
            "ls-remote",
            "--exit-code",
            "https://github.com/naiduasn/Aether.git",
            "refs/heads/main",
        ],
        text=True,
        timeout=60,
    ).split()[0]


def snapshot(args, archive):
    op = args.operation
    files = {}
    frames = [int(n) for n in args.frames.split(":")] if args.frames is not None else None
    if op == "benchmark-film":
        check(
            args.project
            and re.fullmatch("[0-9a-f]{32}", str(args.project))
            and frames is None
            and args.instruments is None
            and args.width is None
            and args.samples == 2,
            "benchmark-film takes a long benchmark job ID and --worker",
        )
        frames = [0, 1440]
    elif op in BENCHMARKS:
        check(
            frames is None
            and args.project is None
            and args.instruments is None
            and args.width is None
            and args.samples == 2,
            "benchmark takes only --worker",
        )
        frames = []
    elif op != "production":
        check(args.project is not None, "provide a project JSON file")
        source = args.project.resolve(strict=True)
        files["project/" + source.name] = source
        project = load(source)
        if frames is None:
            if op == "preview":
                frames = [0, int(Fraction(str(project["duration_s"])) * project["fps"])]
            else:
                frames = [
                    0,
                    sum(
                        c["end"] - c["first"] - c.get("transition", {}).get("frames", 0)
                        for c in project["clips"]
                    ),
                ]
        if op == "sequence":
            for clip in project["clips"]:
                ref = relative(clip["project"])
                path = (source.parent / ref).resolve(strict=True)
                check(
                    path.is_relative_to(source.parent) and path.suffix == ".json",
                    "invalid sequence source",
                )
                files["project/" + str(ref)] = path
        if args.instruments:
            for item in load(ROOT / "examples/windward/music/samples.json")["files"]:
                name = Path(item["path"]).name
                sample = args.instruments / name
                check(sha(sample) == item["sha256"], f"wrong instrument: {name}")
                files["instruments/" + name] = sample
    else:
        check(
            not args.project and not args.instruments and not args.width,
            "production uses The Last Drop",
        )
    check(frames is not None, "production requires --frames FIRST:STOP")
    spec = Job(
        version=1,
        operation=op,
        worker=args.worker,
        engine=main_revision(),
        frames=frames,
        project=str(args.project)
        if op == "benchmark-film"
        else source.name
        if op in ("preview", "sequence")
        else None,
        width=args.width
        if args.width is not None
        else (1920 if op in ("production", "benchmark-film", *BENCHMARKS) else 960),
        samples=args.samples,
        files={k: sha(v) for k, v in files.items()},
    )
    with zipfile.ZipFile(archive, "x") as z:
        z.writestr("job.json", spec.model_dump_json())
        for name, path in files.items():
            z.write(path, name)
    check(archive.stat().st_size <= LIMIT, "bundle exceeds 1 GiB")


def verify(folder, spec):
    check(load(folder / "farm.json") == spec, "wrong job manifest")
    if spec["operation"] in BENCHMARKS:
        from .benchmark import verify_report

        verify_report(folder, long=spec["operation"] == "benchmark-long")
        return
    check(not (folder / "comparison.json").exists(), "unexpected benchmark report")
    receipt = load(folder / "receipt.json")
    check(load(folder / "timing.json")["total"] >= 0, "invalid timing")
    video = sha(folder / "movie.mp4")
    op = spec["operation"]
    if op in ("production", "benchmark-film"):
        first, end = spec["frames"]
        settings = load(folder / "render.json")
        log = folder / "ready.jsonl"
        check(
            settings["range"] == receipt["frames"] == [first, end]
            and settings["shared"]["spp"] == spec["samples"]
            and receipt["decoded_frames"] == end - first
            and video == receipt["mp4_sha256"]
            and sha(log) == receipt["ready_sha256"]
            and sha(folder / "render.json") == receipt["render_sha256"],
            "invalid production output",
        )
        rows = [json.loads(line) for line in log.read_bytes().splitlines()]
        if op == "benchmark-film":
            from .benchmark import PARTS

            check(
                settings["parts"] == PARTS
                and len(rows) == 1480
                and all(r["reused"] is False for r in rows)
                and settings["shared"]["seed"] == 15
                and settings["batch"] == 1,
                "invalid full film",
            )
        expected = [
            (i, part, i >= stop)
            for i in range(first, end)
            for part, (start, stop, tail) in sorted(
                settings["parts"].items(), key=lambda p: p[1][0]
            )
            if start <= i < tail
        ]
        check(
            [(r["frame"], r["provenance"]["part"], r["witness"]) for r in rows] == expected
            and [r["frame"] for r in rows if not r["witness"]] == list(range(first, end)),
            "incomplete production coverage",
        )
        for i, r in enumerate(rows):
            if r["witness"]:
                check(all(r[f] == rows[i + 1][f] for f in ("pixels", "sha256")), "overlap mismatch")
        return
    source = spec["files"]["project/" + spec["project"]]
    if op == "preview":
        settings = receipt["settings"]
        frames = settings["frames"]
        check(
            source == receipt["project"]["sha256"] and video == receipt["mp4"]["sha256"],
            "preview project or movie differs",
        )
    else:
        plan = receipt["plan"]
        settings = plan["settings"]
        frames = plan["frames"]
        check(
            source == plan["sequence_sha256"]
            and video == receipt["mp4_sha256"]
            and sha(folder / "frames.json") == receipt["frames_sha256"],
            "sequence inputs or movie differ",
        )
        check(
            {s["identity"]["project_sha256"] for s in plan["shots"].values()}
            == {
                v
                for k, v in spec["files"].items()
                if k.startswith("project/") and k != "project/" + spec["project"]
            },
            "sequence shot hashes differ",
        )
    decoded = receipt["decoded"]
    check(
        receipt["engine"]["head"] == spec["engine"]
        and settings["width"] == spec["width"]
        and settings["samples"] == spec["samples"]
        and frames == spec["frames"],
        "render settings differ",
    )
    check(
        decoded["failures"] == []
        and decoded["video"][1:4] == [settings["width"], settings["height"], frames[1] - frames[0]]
        and decoded["audio"][1] == 2
        and len(decoded["audio_correlation"]) == 2
        and min(decoded["audio_correlation"]) > 0.98
        and decoded["max_pts_error"] <= 1e-6,
        "decoded media checks failed",
    )


def decode(folder, spec):
    """Decode the uploaded bytes independently before coordinator publication."""
    movie = folder / "movie.mp4"
    options = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
    probe = subprocess.check_output(
        ["ffprobe", *options, "-count_frames", "-show_streams", "-of", "json", movie],
        timeout=300,
        stderr=subprocess.PIPE,
    )
    streams = json.loads(probe)["streams"]
    production = spec["operation"] in ("production", "benchmark-film")
    check(
        [s["codec_type"] for s in streams] == (["video"] if production else ["video", "audio"]),
        "unexpected movie streams",
    )
    video = streams[0]
    first, stop = spec["frames"]
    check(
        video["width"] == spec["width"] and int(video["nb_read_frames"]) == stop - first,
        "wrong decoded movie dimensions or frame count",
    )
    if production:
        check(
            video["height"] == 804 and video["pix_fmt"] == "yuv420p10le", "wrong production format"
        )
    else:
        proof = load(folder / "receipt.json")["decoded"]
        check(
            video["height"] == proof["video"][2]
            and streams[1]["channels"] == 2
            and int(streams[1]["sample_rate"]) == proof["audio"][2],
            "movie disagrees with receipt",
        )
    subprocess.run(
        ["ffmpeg", "-nostdin", "-xerror", *options, "-i", movie, "-map", "0", "-f", "null", "-"],
        timeout=300,
        check=True,
        stderr=subprocess.PIPE,
    )
