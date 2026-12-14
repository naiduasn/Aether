"""Create a local 20 ms mix slip across thunder for the encoded review example."""

import argparse
from pathlib import Path
import subprocess
import wave


def delay(pack, output):
    with wave.open(str(pack / "lastdrop-master.wav"), "rb") as wav:
        if wav.getparams()[:4] != (2, 3, 48000, 2880000):
            raise ValueError("expected one minute of stereo PCM24 at 48 kHz")
        pcm = bytearray(wav.readframes(wav.getnframes()))
    # Copy the preceding signal into this interval. Resume on time after the splice.
    first, stop, lag = 1992000 * 6, 2006400 * 6, 960 * 6
    pcm[first:stop] = pcm[first-lag:stop-lag]
    subprocess.run(["ffmpeg", "-v", "error", "-n", "-i", str(pack / "lastdrop.mp4"),
                    "-f", "s24le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "160k", str(output)], input=pcm, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    delay(args.pack.resolve(), args.output.resolve())
