import argparse

import soundfile as sf

from .master import pcm_sha256


def main():
    ap = argparse.ArgumentParser(prog="resonance", description="Inspect rendered audio.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hash", help="print the decoded 24-bit PCM SHA-256, frames, rate and channels")
    h.add_argument("wav", nargs="+")
    args = ap.parse_args()
    for path in args.wav:
        digest, frames = pcm_sha256(path)
        info = sf.info(path)
        print(digest, frames, info.samplerate, info.channels, path)


if __name__ == "__main__":
    main()
