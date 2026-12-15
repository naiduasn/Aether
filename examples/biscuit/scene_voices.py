"""Rebuild the voice WAVs of "One muffin left" (scene.json) and "Tea-cake" (film_*.json) from public LibriVox recordings, byte for byte.

    python3 examples/biscuit/scene_voices.py LIBRARY [--sources DIR]

The WAVs are not in Git. This script downloads the two LibriVox Act II MP3s named below into --sources (default
LIBRARY/../sources) unless they are already there, checks their SHA-256, decodes each once with FFmpeg to 48 kHz
16-bit mono, cuts the pinned sample ranges and writes LIBRARY/dialogue/NAME/V.wav. Every source and every WAV must
match its pin, or nothing more is written. Nothing is synthesized, mixed or filtered: trimming and format
conversion only. The pins were made with FFmpeg 9.0.2; another decoder build may differ, and then the WAV pins fail.

Rights. The recordings are LibriVox volunteer readings of Oscar Wilde's The Importance of Being Earnest (1895).
archive.org marks both with the Creative Commons Public Domain Mark 1.0. LibriVox states that its recordings are
"Public Domain in the USA" and asks listeners outside the USA to check their own country's law. Treat these voices
as US public domain only; they are not cleared for a worldwide release. They are temporary voices for a test scene,
not final casting. Credit the readers as listed in each dialogue item's rights.
"""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import urllib.request
import wave

RATE = 48000
SOURCES = {
    # LibriVox catalog 6346, "The Importance of Being Earnest (version 3)", dramatic reading, 2012. Act II.
    # Algernon: John Fricker. Cecily: Arielle Lipshaw. https://librivox.org/the-importance-of-being-earnest-version-3-by-oscar-wilde/
    "v3_act2.mp3": ("https://archive.org/download/importanceofbeingearnest_1205_librivox/importanceofbeingearnest_2_wilde.mp3",
                    "5cecaf649393883c72cc9e03ffcb45abab889c3fb971ac529c68350b1e159a47"),
    # LibriVox catalog 15919, "The Importance of Being Earnest (version 5)", dramatic reading, 2020-12-15. Act II.
    # Algernon: Rob Marland. https://librivox.org/the-importance-of-being-earnest-by-oscar-wilde-3/
    "v5_act2.mp3": ("https://archive.org/download/importanceofbeingearnest_2012_librivox/importanceofbeingearnest_02_wilde.mp3",
                    "ed00a355c7246fea24b1fcd40a5df2c9a24ed748bc19ffec15768c0bba8e6376"),
}
# (item, version): source, first and end sample at 48 kHz (half-open), script, WAV SHA-256
CLIPS = {
    ("milo_one_left", 1): ("v3_act2.mp3", 151782960, 151875840, "There is still one muffin left.",
                           "1477b053d91980e2457aa5f88029ee83437806471828843a717e250a92dee012"),
    ("juniper_couldnt", 1): ("v3_act2.mp3", 84626880, 84703200, "Oh, I couldn't possibly.",
                             "0cee97600ace1d1592866d4e6feb4ca3e78caad6748c8de1c949ae6d5417d528"),
    ("juniper_oh_no", 1): ("v3_act2.mp3", 75271680, 75316800, "Oh, no.",
                           "46627b62097e7efe2f49f8c5c03aee55decd25e75c275a810900e4ab3e7c2e75"),
    ("juniper_look_happy", 1): ("v3_act2.mp3", 55373040, 55422960, "Do look happy.",
                                "389e6c6cc3c5ade64faf12a0ed826f530c34ff3dd46d8d566894ec2f919409a4"),
    ("milo_calmly", 1): ("v3_act2.mp3", 142636320, 142758960, "One should always eat muffins quite calmly.",
                         "9817256c079b598ed3c8e4b6fc091f87584680d58f45f728d0eba3ced7b54519"),
    ("milo_calmly", 2): ("v5_act2.mp3", 144541920, 144724800, "One should always eat muffins quite calmly.",
                         "60509fab8874128f8770741ff43f5bd68d3b76ee74446ec96684ee5322c63c1f"),
    ("juniper_so_glad", 1): ("v3_act2.mp3", 87907920, 87976560, "I am so glad.",
                             "31667a618927acb5a22ac7d613d96352c0b524599b3fec273d4448881ad41c76"),
    # 1.3F-G "Tea-cake". Speakers checked against Wilde's text: Cecily offers Gwendolen cake (Act II tea scene);
    # Algernon: "I wish you would have tea-cake instead. I don't like tea-cake."; Algernon to Cecily: "That is
    # because I am hungry." (only Algernon and Cecily are on stage). Each range starts and ends in silence.
    ("juniper_cake", 1): ("v3_act2.mp3", 121209600, 121305600, "Cake? Or bread and butter?",
                          "a7665f8442d402efc017c2a614fb8868f0fa5d9734d41e87d658721b1d7892f9"),
    ("milo_tea_cake", 1): ("v3_act2.mp3", 144710400, 144808320, "I don't like tea-cake.",
                           "89cd367967fed26030ea178f9540bebd080e7e474cd2c0ae48e764525eaeffab"),
    ("milo_hungry", 1): ("v3_act2.mp3", 30870720, 30972480, "That is because I am hungry.",
                         "e62f1a29152a873e1a5fda722dca46a712f5dc45a811121e4db6d270a33b39b8"),
}


def digest(path):
    h = sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(name, folder):
    url, pin = SOURCES[name]
    path = folder / name
    if not path.exists():
        part = path.with_suffix(".part")
        print(f"downloading {url}", file=sys.stderr)
        with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as f:
            while block := r.read(1 << 20):
                f.write(block)
        part.rename(path)
    if digest(path) != pin:
        raise ValueError(f"{path}: SHA-256 {digest(path)} does not match the pin {pin}")
    return path


def decode(path):
    """The whole recording as 16-bit mono PCM at 48 kHz, decoded once."""
    done = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                           "-f", "s16le", "-"], capture_output=True, check=True)
    return done.stdout


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("library", type=Path)
    ap.add_argument("--sources", type=Path)
    a = ap.parse_args(argv)
    folder = a.sources or a.library.resolve().parent / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    pcm = {}
    try:
        for (item, version), (source, first, end, _, pin) in sorted(CLIPS.items()):
            if source not in pcm:
                pcm[source] = decode(fetch(source, folder))
            data = pcm[source][2 * first:2 * end]
            if len(data) != 2 * (end - first):
                raise ValueError(f"{source} ends before sample {end}")
            out = a.library / "dialogue" / item / f"{version}.wav"
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(data)
            if digest(tmp) != pin:
                tmp.unlink()
                raise ValueError(f"{out}: decoded bytes do not match the pin; check the FFmpeg build (pins use 9.0.2)")
            tmp.rename(out)
            print(f"{out}  {pin}")
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
