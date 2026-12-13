"""Conductor: authored emotional beats on the picture clock drive arrangement, orchestration and dynamics.

cues name exact timeline samples in increasing order, such as Director or Cinema export positions. A Mood holds
from its cue until the next. `roles` names the roles that play and their balance; an omitted role is tacet.
`voices` reassigns instruments, and `level` is the overall dynamic at the cue. The level ramps linearly in
samples to the next cue's level unless that cue is `subito`. Each note takes the mood and level at its scheduled
sample, before humanizing, and keeps them for its whole length.

The arrangement's tempo must pin its cue beat to the reveal cue. A Caesura tempo holds a grand pause before
that beat. silences are [start, end) sample ranges that cut the music: each note plays into the mixer of its
segment (the stretch between silences), and hush() fades every segment to exact zero over `fade` samples as
its silence begins, so neither a note nor a reverb tail from before a silence sounds in or after it. A note
scheduled inside a silence, or humanized into one or across its edge, is dropped. The melody guard checks onsets, not duration
or audibility. It refuses a tacet role, nonpositive mood or voice gain, and onsets inside a silence or its
fade. A later silence can truncate a note, including its attack. Rows report requested sample lengths.
"""

from dataclasses import dataclass, field, replace
from fractions import Fraction
import math

import numpy as np

from .composer import Tempo, Voice, _beat


@dataclass(frozen=True)
class Caesura(Tempo):
    """A Tempo whose beats before cue_beat arrive `hold` seconds earlier: a held breath before the resolution."""

    hold: Fraction = Fraction(0)

    def __post_init__(self):
        super().__post_init__()
        if _beat(self.hold) < 0:
            raise ValueError("a caesura cannot hold a negative time")

    def at(self, beat):
        at = super().at(beat)
        return at - _beat(self.hold) if _beat(beat) < _beat(self.cue_beat) else at


@dataclass(frozen=True)
class Mood:
    level: float  # overall dynamic at the cue, 0 to 1 by convention
    roles: dict  # role -> balance; omitted roles are tacet
    voices: dict = field(default_factory=dict)  # role -> Voice, replacing the arrangement's instrument
    subito: bool = False  # jump to level at the cue instead of ramping from the previous cue

    def __post_init__(self):
        levels = [self.level, *self.roles.values()]
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
                   for v in levels):
            raise ValueError("mood levels must be finite and non-negative")
        if not all(isinstance(v, Voice) for v in self.voices.values()):
            raise TypeError("mood voices must be Voice assignments")


class Conductor:
    def __init__(self, cues, reveal, silences=(), fade=0):
        self.cues = dict(cues)
        self.names, self.samples = list(self.cues), list(self.cues.values())
        if not self.samples or any(type(s) is not int for s in self.samples):
            raise TypeError("cues must be exact integer samples")
        if any(a >= b for a, b in zip(self.samples, self.samples[1:])):
            raise ValueError("cues must be in strictly increasing sample order")
        if reveal not in self.cues:
            raise ValueError(f"reveal {reveal!r} is not a cue")
        if type(fade) is not int or fade < 0:
            raise ValueError("fade must be a non-negative number of samples")
        self.reveal, self.fade = reveal, fade
        self.silences = tuple(tuple(s) for s in silences)
        last = self.samples[0] + fade
        for a, b in self.silences:
            if type(a) is not int or type(b) is not int or not a < b:
                raise ValueError("a silence is an integer [start, end) sample range with start < end")
            if a < last:
                raise ValueError("silences must be ordered, apart and leave room for the fade after the first cue")
            if a <= self.cues[reveal] < b:
                raise ValueError("a silence cannot contain the reveal")
            last = b + fade

    def section(self, sample):
        """Index of the cue in force at sample."""
        i = int(np.searchsorted(self.samples, sample, side="right")) - 1
        if i < 0:
            raise ValueError(f"sample {sample} comes before the first cue at {self.samples[0]}")
        return i

    def level(self, moods, sample):
        i = self.section(sample)
        here = moods[self.names[i]]
        if i + 1 == len(self.names) or moods[self.names[i + 1]].subito:
            return here.level
        a, b, there = self.samples[i], self.samples[i + 1], moods[self.names[i + 1]]
        return here.level + (there.level - here.level) * (sample - a) / (b - a)

    def silent(self, sample):
        return any(a <= sample < b for a, b in self.silences)

    def fading(self, sample):
        return any(a - self.fade <= sample < a for a, _ in self.silences)

    def segment(self, sample):
        """How many silences end at or before sample: the mixer a note scheduled there plays into."""
        return sum(b <= sample for _, b in self.silences)

    def check(self, arrangement, moods):
        if set(moods) != set(self.cues):
            raise ValueError(f"moods {sorted(moods)} must match cues {sorted(self.cues)}")
        roles = {arrangement.melody, *arrangement.parts}
        for name, m in moods.items():
            if unknown := (set(m.roles) | set(m.voices)) - roles:
                raise ValueError(f"mood {name!r} names unknown roles {sorted(unknown)}")
        cue = arrangement.tempo.cue
        if cue.offset != 0 or cue.sample != self.cues[self.reveal]:
            raise ValueError(f"the tempo must pin beat {arrangement.tempo.cue_beat} to the reveal at "
                             f"sample {self.cues[self.reveal]}, not {cue!r}")

    def conduct(self, arrangement, moods, seed, mixers, bank, notes=None):
        """Perform notes (default: the whole composition) under the moods into mixers, one per segment. Returns
        the played rows, as Arrangement.perform's plus (cue, instrument key, level), and the dropped
        (id, role, cue, sample, why)."""
        self.check(arrangement, moods)
        if len(mixers) != len(self.silences) + 1:
            raise ValueError(f"expected {len(self.silences) + 1} mixers, one per segment, not {len(mixers)}")
        if any(m.rate != mixers[0].rate for m in mixers[1:]):
            raise ValueError("segment mixers must share a sample rate")
        rows, dropped = [], []
        for n in arrangement.compose(seed) if notes is None else notes:
            s = arrangement.tempo.at(n.beat).index(mixers[0].rate)
            heard = arrangement.onset(n, seed)[0].index(mixers[0].rate)  # after humanizing
            name = self.names[self.section(s)]
            mood = moods[name]
            v = mood.voices.get(n.role, arrangement.voices[n.role])
            g = self.level(moods, s) * mood.roles.get(n.role, 0)
            if self.silent(s) or self.silent(heard) or self.segment(heard) != self.segment(s):
                why = "silence"
            elif n.role not in mood.roles:
                why = "tacet"
            elif n.role == arrangement.melody and self.fading(heard):
                why = "the fade into a silence"
            elif n.role == arrangement.melody and not g * v.gain > 0:
                why = "zero gain"
            else:
                why = None
            if why:
                if n.role == arrangement.melody:
                    raise ValueError(f"locked melody note {n.id} scheduled at sample {s}, heard at {heard}, "
                                     f"would be lost to {why} in {name!r}")
                dropped.append((n.id, n.role, name, s, why))
                continue
            played = replace(arrangement, voices={**arrangement.voices, n.role: replace(v, gain=v.gain * g)})
            mixer = mixers[self.segment(s)]
            rows += [(*r, name, v.key, round(g, 6)) for r in played.perform([n], seed, mixer, bank)]
        return rows, dropped

    def hush(self, parts, origin=0):
        """The sum of per-segment (n, 2) mixes whose first row is timeline sample origin. Segment k is bounded on
        both sides: zero before the silence that opens it and, after the fade, from the silence that ends it."""
        if len(parts) != len(self.silences) + 1:
            raise ValueError(f"expected {len(self.silences) + 1} segment mixes, not {len(parts)}")
        shape = np.shape(parts[0])
        if len(shape) != 2 or shape[1] != 2 or any(np.shape(p) != shape for p in parts):
            raise ValueError("segment mixes must share one (n, 2) shape")
        n = shape[0]
        ramp = 0.5 + 0.5 * np.cos(np.pi * np.arange(1, self.fade + 1) / (self.fade + 1))
        out = np.zeros(shape)
        for k, part in enumerate(parts):
            g = np.ones(n)
            if k:
                g[:min(max(self.silences[k - 1][1] - origin, 0), n)] = 0
            if k < len(self.silences):
                a = self.silences[k][0] - origin
                lo, hi = max(a - self.fade, 0), min(a, n)
                if hi > lo:
                    g[lo:hi] *= ramp[lo - (a - self.fade):hi - (a - self.fade)]
                g[min(max(a, 0), n):] = 0
            out += part * g[:, None]
        return out
