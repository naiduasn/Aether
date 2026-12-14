"""Encode R1.0 negative controls without touching the source pack."""

import argparse
from pathlib import Path
import subprocess
import sys

if __package__:
    from . import effects, encoded
else:
    import effects
    import encoded


PIN = "3ccce360f387c6d8354f83b00436ddeea571105bbd86e1c971f650cc05077007"
CASES = {
    "splash-remove": ("splash", None),
    "splash-20": ("splash", 960),
    "thunder-remove": ("thunder", None),
    "thunder-20": ("thunder", 960),
    "thunder-40": ("thunder", 1920),
    "thunder-300": ("thunder", 14400),
}
MUTES = {"mute": (1440000, 48000), "quiet": (0, 12000), "brief": (1440000, 48)}


def change(master, start, ref, lag):
    """Change only this effect. Quantize once after adding the signed delta."""
    result = master[:]
    shift = 2 * (lag or 0)
    begin, end = min(0, shift), len(ref) + max(0, shift)
    if 2*start + begin < 0 or 2*start + end > len(master):
        raise ValueError("effect outside master")
    for i in range(begin, end):
        old = ref[i] if 0 <= i < len(ref) else 0
        new = ref[i-shift] if lag is not None and 0 <= i-shift < len(ref) else 0
        j = 2*start + i
        result[j] = master[j] + round((new-old) / effects.LSB) * effects.LSB
    return result


def generate(pack, out):
    report, _, cues, master = encoded.sources(pack, PIN, encoded.resolve(encoded.read_json(encoded.TIMELINE)))
    refs, _ = effects.references(pack, report, master, cues)
    for case in [*CASES, *MUTES]:
        if case in CASES:
            name, lag = CASES[case]
            audio = change(master, cues[name], refs[name], lag)
        else:
            start, length = MUTES[case]
            audio = master[:]
            audio[2*start:2*(start+length)] = type(audio)("f", [0]) * (2*length)
        path = out / (case + ".mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-n", "-i", str(pack / "lastdrop.mp4"),
                        "-f", "f32le" if sys.byteorder == "little" else "f32be",
                        "-ar", "48000", "-ac", "2", "-i", "pipe:0", "-map", "0:v",
                        "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        str(path)], input=audio.tobytes(), check=True)
        yield case, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    for case, path in generate(args.pack, args.out):
        print(case, path)
