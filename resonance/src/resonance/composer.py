"""Composer: a locked motif over separately chosen harmony, tempo, phrasing and instruments.

Beats are exact Fractions counted from the motif's first note. A Tempo maps a beat to an exact timeline
sample through resonance.At, so one beat (the resolution) can sit on a Director cue sample and every other
beat is an exact signed offset from it, rounded once, ties to even.

Randomness: each accompaniment span draws from stream(seed, f"{role}.{span}", "pattern") and each performed
note from stream(seed, note.id, "phrasing"). Melody phrasing always uses seed 0, so the arrangement seed varies only the accompaniment.
"""

from dataclasses import InitVar, dataclass, field
from fractions import Fraction
import hashlib
import json

import numpy as np

from .mixer import At
from .streams import stream

MAJOR, MINOR = (0, 4, 7), (0, 3, 7)
MAJ7, MIN7, DOM7, SUS4, ADD9 = (0, 4, 7, 11), (0, 3, 7, 10), (0, 4, 7, 10), (0, 5, 7), (0, 4, 7, 14)


def _beat(x):
    if isinstance(x, bool) or not isinstance(x, (int, Fraction, str)):
        raise TypeError(f"beats must be exact (int, Fraction or str), not {x!r}")
    return Fraction(x)


@dataclass(frozen=True)
class Note:
    id: str  # performance ID within this arrangement, used for phrasing
    role: str
    beat: Fraction
    pitch: int  # MIDI
    beats: Fraction
    velocity: float


@dataclass(frozen=True)
class Motif:
    """A phrase of (beat, semitones above the tonic, beats) rows. digest is SHA-256 over its canonical rows;
    pass lock=digest so that any edit to a locked phrase is refused."""

    name: str
    rows: tuple
    lock: InitVar[str | None] = None
    digest: str = field(init=False)

    def __post_init__(self, lock):
        rows = tuple((_beat(b), p, _beat(d)) for b, p, d in self.rows)
        if any(type(p) is not int for _, p, _ in rows):
            raise TypeError("motif pitches must be integer semitone offsets")
        object.__setattr__(self, "rows", rows)
        if not self.rows or any(d <= 0 for _, _, d in self.rows) or list(self.rows) != sorted(self.rows):
            raise ValueError("a motif needs rows in beat order with positive lengths")
        text = json.dumps([[str(b), p, str(d)] for b, p, d in self.rows], separators=(",", ":"))
        object.__setattr__(self, "digest", hashlib.sha256(text.encode()).hexdigest())
        if lock is not None and lock != self.digest:
            raise ValueError(f"motif {self.name!r} is locked to {lock[:12]}… but its rows hash to {self.digest[:12]}…")

    def notes(self, tonic, role="melody", velocity=1.0):
        return [Note(f"{self.name}.{i}", role, b, tonic + p, d, velocity) for i, (b, p, d) in enumerate(self.rows)]


class Harmony:
    """Chords as (beat, root semitones above the tonic, intervals[, bass semitones above the tonic]) rows.
    Each chord lasts until the next row; the last lasts until end."""

    def __init__(self, tonic, rows, end):
        self.tonic, self.end = tonic, _beat(end)
        self.rows = [(_beat(r[0]), r[1], tuple(r[2]), r[3] if len(r) > 3 else r[1]) for r in rows]
        beats = [r[0] for r in self.rows] + [self.end]
        if any(a >= b for a, b in zip(beats, beats[1:])):
            raise ValueError("chords must be in strictly increasing beat order and end after the last")

    def spans(self):
        """(index, start beat, end beat, pitch classes, bass pitch class) for each chord."""
        ends = [r[0] for r in self.rows[1:]] + [self.end]
        for i, ((b, root, iv, bass), e) in enumerate(zip(self.rows, ends)):
            yield i, b, e, {(self.tonic + root + k) % 12 for k in iv}, (self.tonic + bass) % 12


@dataclass(frozen=True)
class Tempo:
    """bpm with one beat pinned to a timeline position: at(cue_beat) is exactly cue."""

    bpm: Fraction
    cue: At
    cue_beat: Fraction = Fraction(0)
    beats_per_bar: int = 4

    def __post_init__(self):
        if _beat(self.bpm) <= 0 or type(self.beats_per_bar) is not int or self.beats_per_bar <= 0:
            raise ValueError("tempo and beats per bar must be positive")
        if not isinstance(self.cue, At):
            raise TypeError("tempo cue must be an At position")
        _beat(self.cue_beat)

    def seconds(self, beats):
        return _beat(beats) * 60 / Fraction(self.bpm)

    def at(self, beat):
        return self.cue + self.seconds(_beat(beat) - _beat(self.cue_beat))


@dataclass(frozen=True)
class Phrasing:
    """How a role plays its notes. legato scales sounding length. dynamics is ((beat, level), ...) interpolated
    across the phrase. accent multiplies bar downbeats. humanize (s) and jitter (velocity fraction) are standard
    deviations drawn per note; notes on the tempo's cue beat keep exact time."""

    legato: float = 1.0
    dynamics: tuple = ((0, 1.0),)
    accent: float = 1.0
    humanize: float = 0.0
    jitter: float = 0.0


@dataclass(frozen=True)
class Voice:
    """An instrument assignment: a Bank key and how its samples are shaped and placed."""

    key: str
    gain: float = 1.0
    pan: float = 0.0
    attack: float = 0.01
    release: float = 0.5
    send: float = 0.4
    cut: float = 6000
    shape: tuple = None


def _tones(pcs, lo, hi):
    tones = [p for p in range(lo, hi + 1) if p % 12 in pcs]
    if not tones:
        raise ValueError(f"no chord tones in pitch range [{lo}, {hi}]")
    return tones


def _steps(b, e, step):
    """Step starts in [b, e) and their lengths, the last cut at e."""
    if step <= 0:
        raise ValueError("step must be positive")
    n = -((b - e) // step)
    return [(b + i * step, min(step, e - b - i * step)) for i in range(n)]


# Accompaniment patterns: pattern(rng, start, end, pcs, bass) -> [(beat, pitch, beats, velocity) or None].
# Separate streams keep draws local to each role and chord index.


def pad(lo, hi, voices=3, velocity=0.5):
    """Sustain `voices` adjacent chord tones in [lo, hi]; the seed picks the inversion. One draw per span."""

    def play(rng, b, e, pcs, bass):
        t = _tones(pcs, lo, hi)
        if type(voices) is not int or not 1 <= voices <= len(t):
            raise ValueError(f"pad needs 1 to {len(t)} voices in pitch range [{lo}, {hi}]")
        k = int(rng.integers(0, len(t) - voices + 1))
        return [(b, p, e - b, velocity) for p in t[k : k + voices]]

    return play


SHAPES = ("up", "down", "updown", "skip")


def broken(step, lo, hi, shapes=SHAPES, velocity=0.4):
    """Arpeggiate chord tones in [lo, hi] every `step` beats. The seed picks a shape and a starting tone:
    two draws per span."""
    step = _beat(step)

    def play(rng, b, e, pcs, bass):
        t = _tones(pcs, lo, hi)
        shape = shapes[int(rng.integers(0, len(shapes)))]
        order = {"up": t, "down": t[::-1], "updown": t + t[-2:0:-1], "skip": t[::2] + t[1::2]}[shape]
        k = int(rng.integers(0, len(order)))
        return [(t0, order[(k + i) % len(order)], d, velocity * (1.2 if i == 0 else 1))
                for i, (t0, d) in enumerate(_steps(b, e, step))]

    return play


def bass(step, lo, choices=("root", "fifth", "octave"), velocity=0.6):
    """The chord's bass in [lo, lo + 12) on the span's first step; later steps draw root, fifth or octave above it,
    one draw each."""
    step = _beat(step)

    def play(rng, b, e, pcs, low):
        root = next(p for p in range(lo, lo + 12) if p % 12 == low)
        move = {"root": 0, "fifth": 7, "octave": 12}
        (t0, d), *rest = _steps(b, e, step)
        out = [(t0, root, d, velocity * 1.2)]
        for t0, d in rest:
            out.append((t0, root + move[choices[int(rng.integers(0, len(choices)))]], d, velocity))
        return out

    return play


def drops(step, lo, hi, chance, velocity=0.3):
    """Sparse chord tones in [lo, hi]. A rest reserves its step number for stable note IDs."""
    if not 0 <= chance <= 1:
        raise ValueError("chance must be between 0 and 1")
    step = _beat(step)

    def play(rng, b, e, pcs, bass):
        t, out = _tones(pcs, lo, hi), []
        for t0, d in _steps(b, e, step):
            if rng.random() < chance:
                out.append((t0, t[int(rng.integers(0, len(t)))], 2 * d, velocity))
            else:
                out.append(None)
        return out

    return play


@dataclass
class Arrangement:
    """One setting of a motif: harmony, tempo, a phrasing and voice per role, and accompaniment patterns."""

    name: str
    motif: Motif
    harmony: Harmony
    tempo: Tempo
    voices: dict
    parts: dict  # role -> pattern
    phrasing: dict = field(default_factory=dict)
    melody: str = "melody"

    def compose(self, seed):
        """Every note, sorted by beat and ID. The melody is the motif in the harmony's key and draws nothing."""
        if self.melody in self.parts:
            raise ValueError("accompaniment cannot use the melody role")
        notes = self.motif.notes(self.harmony.tonic, self.melody)
        for role, pattern in self.parts.items():
            for i, b, e, pcs, low in self.harmony.spans():
                rows = pattern(stream(seed, f"{role}.{i}", "pattern"), b, e, pcs, low)
                notes += [Note(f"{role}.{i}.{k}", role, *row) for k, row in enumerate(rows) if row is not None]
        if len({n.id for n in notes}) != len(notes):
            raise ValueError("duplicate note ID")
        return sorted(notes, key=lambda n: (n.beat, n.id))

    def onset(self, n, seed):
        """Where note n is performed and its velocity jitter factor: the tempo position plus humanized timing.
        Notes on the tempo's cue beat keep exact time."""
        ph, at = self.phrasing.get(n.role, Phrasing()), self.tempo.at(n.beat)
        if not (ph.humanize or ph.jitter):
            return at, None
        phrasing_seed = 0 if n.role == self.melody else seed
        dt, dv = stream(phrasing_seed, n.id, "phrasing").standard_normal(2)
        if n.beat != _beat(self.tempo.cue_beat):
            at += float(dt * ph.humanize)
        return at, max(0.0, 1 + float(dv * ph.jitter))

    def perform(self, notes, seed, mixer, bank):
        """Play notes into mixer. Returns (id, role, scheduled start, requested duration in samples, pitch, velocity) per note."""
        rows, rate = [], mixer.rate
        for n in notes:
            ph, v = self.phrasing.get(n.role, Phrasing()), self.voices[n.role]
            times, levels = zip(*((float(b), l) for b, l in ph.dynamics))
            vel = n.velocity * float(np.interp(float(n.beat), times, levels))
            if n.beat % self.tempo.beats_per_bar == 0:
                vel *= ph.accent
            at, jitter = self.onset(n, seed)
            if jitter is not None:
                vel *= jitter
            d = float(self.tempo.seconds(n.beats)) * ph.legato + v.release
            sample, ratio = bank.nearest(v.key, n.pitch)
            mixer.play(sample, at, ratio, d, vel * v.gain, v.pan, v.attack, v.release, v.send, v.cut, v.shape)
            rows.append((n.id, n.role, at.index(rate), round(d * rate), n.pitch, round(vel, 6)))
        return rows
