import argparse
import json
import subprocess

import soundfile as sf

from . import studio
from .master import pcm_sha256


def main():
    ap = argparse.ArgumentParser(prog="resonance", description="Inspect rendered audio.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hash", help="print the decoded 24-bit PCM SHA-256, frames, rate and channels")
    h.add_argument("wav", nargs="+")
    c = sub.add_parser("check", help="print loudness, true peak, clipping, balance, mono fold and tail as JSON")
    c.add_argument("audio", nargs="+", help="any file FFmpeg decodes, such as a WAV stem or an AAC preview")
    args = ap.parse_args()
    if args.cmd == "check":
        out = {}
        for path in args.audio:
            try:
                out[path] = {**studio.loudness(path), **studio.check(studio.decode(path))}
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                ap.error(f"cannot measure {path}: {error}")
        print(json.dumps(out, indent=1, allow_nan=False))
        return
    for path in args.wav:
        digest, frames = pcm_sha256(path)
        info = sf.info(path)
        print(digest, frames, info.samplerate, info.channels, path)


if __name__ == "__main__":
    main()
