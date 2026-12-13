"""Generate a small original lossless master, optionally stopping at a checkpoint."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
import subprocess

from .sync import load, read
from .timeline import export, fields, resolve
from .verify import checksum, coverage, equal


SOURCE = Path(__file__).with_name("pulse.json")
SIZE = 64


def picture(cues, index):
    if index == cues["contact"]["points"][0]["frame"]:
        return b"\xff\xff\xff" * SIZE**2
    if index == cues["flash"]["points"][0]["frame"]:
        return b"\x00\xff\xff" * SIZE**2
    # A single amber bead travelling across a dark field.
    return b"".join(b"\xff\xad\x38" if (x - index - 6)**2 + (y - 32)**2 <= 16
                    else b"\x08\x14\x2c" for y in range(SIZE) for x in range(SIZE))


def sound(cues, index, late):
    strike = index - cues["strike"]["points"][0]["cue_sample"]
    thunder = index - cues["thunder"]["points"][0]["cue_sample"] - int(late)
    left = (2400 - strike) * (-1)**(strike // 24) if 0 <= strike < 2400 else 0
    right = (7200 - thunder) * (-1)**(thunder // 240) if 0 <= thunder < 7200 else 0
    return pack("<hh", left, right)


def build(root, mode, late):
    timeline = resolve(read(SOURCE), source=SOURCE.name)
    if mode != "resume":
        root.mkdir(parents=True)
        export(timeline, root / "cut")
    cut, _ = load(root / "cut", False, timeline["revision"])
    revision = cut["revision"]
    checkpoint = root / "checkpoint.json"
    ledger = dict(ledger_version=1, size=[SIZE, SIZE], channels=2, frames=[], samples=[])
    tracks = {"frames": (cut["frames"], SIZE**2 * 3),
              "samples": (cut["samples_per_channel"], 4)}
    if mode == "resume":
        saved = read(checkpoint)
        fields(saved, ledger.keys())
        for key in ("ledger_version", "size", "channels"):
            equal(key, ledger[key], saved[key])
        ledger = saved
        for key, (total, stride) in tracks.items():
            path = root / key
            coverage(ledger[key], total // 2, revision, key)
            equal(key + " chunks", 1, len(ledger[key]))
            equal(key + " bytes", total // 2 * stride, path.stat().st_size)
            equal(key + " checksum", ledger[key][0]["sha256"], checksum(path))
            if path.is_symlink() or path.stat().st_nlink != 1:
                raise ValueError(f"unsafe checkpoint {key}")
    for key in ("ledger.json", "pulse.mov"):
        if (root / key).exists() or (root / key).is_symlink():
            raise ValueError(f"destination exists: {key}")
    for key, (total, _) in tracks.items():
        start = total // 2 if mode == "resume" else 0
        stop = total // 2 if mode == "pause" else total
        positions = range(start, stop)
        cues = cut["cues"]
        if key == "frames":
            block = b"".join(picture(cues, i) for i in positions)
        else:
            block = b"".join(sound(cues, i, late) for i in positions)
        with (root / key).open("ab" if start else "xb") as stream:
            stream.write(block)
        ledger[key].append(dict(start=start, stop=stop, revision=revision,
                                sha256=sha256(block).hexdigest()))
    if mode == "pause":
        checkpoint.write_text(json.dumps(ledger, indent=2) + "\n")
        return
    (root / "ledger.json").write_text(json.dumps(ledger, indent=2) + "\n")
    num, den = cut["fps"]
    subprocess.run(["ffmpeg", "-v", "error", "-n", "-f", "rawvideo", "-pixel_format", "rgb24",
                    "-video_size", f"{SIZE}x{SIZE}", "-framerate", f"{num}/{den}", "-i", "frames",
                    "-f", "s16le", "-ar", str(cut["sample_rate_hz"]), "-ac", "2", "-i", "samples",
                    "-c:v", "png", "-fps_mode", "passthrough", "-c:a", "pcm_s16le",
                    "-metadata", f"comment={revision}", "pulse.mov"], cwd=root, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("mode", choices=("fresh", "pause", "resume"))
    parser.add_argument("--late", action="store_true", help="delay thunder by one sample")
    args = parser.parse_args()
    if args.late and args.mode == "pause":
        parser.error("inject the defect during resume or fresh generation")
    try:
        build(args.directory, args.mode, args.late)
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
