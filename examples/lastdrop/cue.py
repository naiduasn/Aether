"""The Last Drop. Two arrangements of a locked motif resolve as the bead's centre reaches the water.

Leaf: a pianist alone with violas and a cello, 72 bpm, I-V6-vi-IV-ii7-V7-I.
Stream: a horn over running spiccato celli, high violins and falling piano drops, 96 bpm, vi7-IVmaj7-ii7-Vsus-V7-I.
Beat 8, the motif's final D, sits on CONTACT: sample 528,000 at 48 kHz (11 s), provisional until Director
exports The Last Drop. --seed varies only the accompaniment. Uses Windward's VSCO 2 CE instruments.
"""

import argparse
import json
from fractions import Fraction
from pathlib import Path

from resonance import (At, Arrangement, Bank, Harmony, Mixer, Motif, Phrasing, Tempo, Voice, bass, broken, drops, env,
                       hall, master, pad, stream, time, write)
from resonance.composer import DOM7, MAJ7, MAJOR, MIN7, MINOR, SUS4

RATE, SECONDS = 48000, 16
CONTACT = At(528000)  # provisional centre crossing, 11 s
MIX_GAIN = 0.4  # pre-master headroom; master() normalizes, so this leaves the master's level unchanged
ROOM_SEED = 11  # the room is the film's, not the arrangement's: a variation seed never changes it
MUSIC = Path(__file__).resolve().parent.parent / "windward" / "music"
h = Fraction(1, 2)

# Two drops, a leap, a falling line through the leading tone, home. (beat, semitones above the tonic, beats)
MOTIF = Motif("drop", [(0, 7, h), (h, 7, h), (1, 12, 3 * h), (5 * h, 11, h), (3, 7, 1),
                       (4, 4, 1), (5, 5, h), (11 * h, 4, h), (6, 2, 3 * h), (15 * h, -1, h),
                       (8, 0, 4)], lock="4cf7119adf78fc7322c0957c7081e3bcaa77079841562709eecaef1929dd5624")
D4 = 62

LEAF = Arrangement(
    "leaf", MOTIF,
    Harmony(D4, [(-4, 5, MAJ7), (-2, 7, SUS4), (0, 0, MAJOR), (2, 7, MAJOR, -1), (4, 9, MINOR), (5, 5, MAJ7),
                 (6, 2, MIN7), (7, 7, DOM7), (8, 0, MAJOR)], end=12),
    Tempo(Fraction(72), CONTACT, cue_beat=8),
    voices={"melody": Voice("pn", 0.55, 0.12, 0.003, 1.0, 0.55, 5200),
            "harp": Voice("pn", 0.22, -0.3, 0.003, 0.9, 0.6, 3000),
            "violas": Voice("vs1", 0.16, 0.35, 0.5, 1.0, 0.6, 4800, (0.5, 1, 0.8)),
            "cello": Voice("ce1", 0.22, -0.15, 0.35, 1.1, 0.5, 3600, (0.6, 1, 0.85))},
    parts={"harp": broken(h, 43, 60, ("up", "updown", "skip")), "violas": pad(55, 69, 3),
           "cello": bass(2, 38, ("root", "octave"))},
    phrasing={"melody": Phrasing(1.0, ((0, 0.8), (1, 1.0), (4, 0.85), (7, 0.78), (8, 0.95))),
              "harp": Phrasing(1.8, ((-4, 0.6), (0, 0.8), (6, 1.0), (8, 0.9), (12, 0.6)), 1.15, 0.012, 0.12),
              "violas": Phrasing(1.0, ((-4, 0.7), (6, 1.0), (12, 0.8)), 1.0, 0.02, 0.08),
              "cello": Phrasing(1.0, ((-4, 0.8), (8, 1.0)), 1.0, 0.015, 0.08)},
)

STREAM = Arrangement(
    "stream", MOTIF,
    Harmony(D4, [(-8, 9, MINOR), (-6, 5, MAJ7), (-4, 9, MINOR), (-2, 7, SUS4), (0, 9, MIN7), (2, 5, MAJ7),
                 (4, 2, MIN7), (6, 7, SUS4), (7, 7, DOM7), (8, 0, MAJOR)], end=12),
    Tempo(Fraction(96), CONTACT, cue_beat=8),
    voices={"melody": Voice("hn1", 0.5, -0.1, 0.06, 0.35, 0.5, 4200, (0.85, 1, 0.9)),
            "spiccato": Voice("cs1", 0.3, 0.3, 0.003, 0.25, 0.4, 3800),
            "violins": Voice("vn1", 0.11, -0.4, 0.7, 0.6, 0.7, 6000, (0.4, 1, 0.8)),
            "drops": Voice("pn", 0.2, 0.45, 0.003, 1.4, 0.8, 7000),
            "pedal": Voice("ce1", 0.18, 0.0, 0.5, 1.2, 0.4, 2400, (0.6, 1, 0.9))},
    parts={"spiccato": bass(h, 38), "violins": pad(62, 81, 3), "drops": drops(h, 74, 86, 0.28),
           "pedal": bass(4, 38, ("root",))},
    phrasing={"melody": Phrasing(0.95, ((0, 0.85), (1, 1.0), (3, 0.9), (6, 0.95), (8, 1.05))),
              "spiccato": Phrasing(0.5, ((-8, 0.6), (-2, 0.85), (6, 1.0), (8, 1.0), (12, 0.5)), 1.25, 0.006, 0.15),
              "violins": Phrasing(1.0, ((-8, 0.6), (6, 1.0), (12, 0.8)), 1.0, 0.02, 0.1),
              "drops": Phrasing(1.0, ((-8, 0.7), (8, 1.0)), 1.0, 0.015, 0.25),
              "pedal": Phrasing(1.0, ((-8, 0.7), (8, 1.0)), 1.0, 0.0, 0.05)},
)

ARRANGEMENTS = {a.name: a for a in (LEAF, STREAM)}


def bank(instruments=MUSIC / "instruments"):
    keys = {Path(e["path"]).stem: (e["key"], e["pitch"])
            for e in json.loads((MUSIC / "samples.json").read_text())["files"] if "key" in e}
    b = Bank(instruments)
    b.index(lambda stem, p: keys.get(stem))
    return b


def render(arrangement, seed, instruments=MUSIC / "instruments", tap=None):
    """Notes, performed rows, the pre-master mix, the master and the post-gain music and reverb stems. tap(note_id, first_sample, pair) sees each
    dry contribution as summed."""
    notes = arrangement.compose(seed)
    mixer, rows, b = Mixer(SECONDS, RATE), [], bank(instruments)
    for n in notes:  # one note at a time so the tap knows whose contribution it sees; draws are per note ID
        mixer.tap = tap and (lambda bus, a, pair, send, i=n.id: bus is mixer.dry and tap(i, a, pair))
        rows += arrangement.perform([n], seed, mixer, b)
    mixer.tap = None
    wet = hall(mixer.send, stream(ROOM_SEED, "room.hall", "impulse"), RATE, length=2.6,
               bands=((118, 590, 2.4), (590, 4390, 2.0), (4390, 11500, 1.2)))
    fade = env(time(SECONDS, RATE), 0, 1.5)[:, None]
    mix = MIX_GAIN * (mixer.dry + 0.6 * wet) * fade
    # Studio stems: the same gains applied to the dry and wet buses separately. They add up to mix within roundoff.
    return {"notes": notes, "rows": rows, "premaster": mix, "master": master(mix, RATE, target=0.12),
            "music": MIX_GAIN * mixer.dry * fade, "reverb": MIX_GAIN * 0.6 * wet * fade}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arrangement", choices=ARRANGEMENTS)
    ap.add_argument("--seed", type=int, default=1, help="accompaniment seed; the melody never changes")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    out = args.out or Path(f"{args.arrangement}-{args.seed}.wav")
    write(out, render(ARRANGEMENTS[args.arrangement], args.seed)["master"], RATE)
    print(f"Wrote {out}", flush=True)


if __name__ == "__main__":
    main()
