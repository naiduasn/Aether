"""Windward, original music and sound design for a single camera flight.
VSCO 2 Community Edition, CC0, for the acoustic instrument multisamples.
Built on the Resonance package and its locked environment. 48 kHz.

Every event below has a stable, explicit ID. With --streams v1 (the default) each event and purpose draws
from its own resonance.stream(SEED, id, purpose), and the room has its own stream, so inserting, removing,
reordering or retiming one cue leaves every other performance and the hall response unchanged.
--streams legacy replays the original single shared generator in its original draw order and reproduces
the original PCM.

--timeline DIR plays a verified Director D0.4 export instead of the authored reveal times. Linked sounds and
automation knots start at Director's integer samples, and only the score's own musical offsets are added,
rounded once, ties to even. Exports with warnings are refused unless --review names their exact revision.
"""

import argparse
from fractions import Fraction
from pathlib import Path
import sys

import numpy as np
from resonance import At, Bank, Mixer, drift, env, filt, freq, hall_ir, partials, pi, reverberate, rms, stream, write
from resonance import master as finish, noise as band_noise, norm, time as seconds

SEED = 1961
# Fixed per mix. The v1 hall tail adds 1.68 dB RMS at equal gain. Never normalize per edit.
WET_GAIN = {"legacy": 0.75, "v1": 0.618}
R = 48000


def classify(n, p):
    if n.startswith("UR1"):
        return "pn", p
    if n.startswith("spic"):
        return "cs" + n[-1], p
    if n.startswith("Violas"):
        return "vs" + n[-1], p
    if n.startswith("susvib"):
        return "ce" + n[-3], p
    if n.startswith("VlnEns"):
        return "vn" + n[-1], p
    if n.startswith("MOHorn"):
        return "hn" + n[-3], p
    if n.startswith("tenortbn"):
        return "tb", p
    return None


# Cues. The first column of each row is its stable ID. Sub-events append a role, a pitch within the
# row's chord or a grid step within the bar, never an absolute time or a position in a list.
# Preserve these seed keys when binding Director cues. See README for the non-identity mappings.
CUES = {
    # Prologue. An unresolved, falling fifth in a quiet room above water. (id, start, pitch, velocity, duration)
    "intro": [
        ("intro.1", 0.22, 47, 0.28, 4),
        ("intro.2", 0.267, 54, 0.20, 3),
        ("intro.3", 0.38, 78, 0.51, 3.2),
        ("intro.4", 1.38, 73, 0.29, 2.4),
        ("intro.5", 1.79, 74, 0.38, 3.1),
        ("intro.6", 2.46, 69, 0.28, 2.2),
        ("intro.7", 3.01, 43, 0.29, 3.6),
        ("intro.8", 3.08, 50, 0.16, 3),
        ("intro.9", 3.22, 66, 0.27, 3.3),
        ("intro.10", 3.87, 71, 0.35, 2.7),
        ("intro.11", 4.56, 76, 0.37, 2.6),
        ("intro.12", 4.95, 74, 0.29, 2.3),
        ("intro.13", 5.65, 69, 0.18, 2.1),
    ],
    # (id, start, root, chord)
    "prologue": [("prologue.B", 0, 35, [54, 59, 62, 73]), ("prologue.G", 3, 31, [50, 59, 62, 69])],
    # The towers. Bowed motor builds in asymmetric groups of 3+3+2.
    # (id, start, duration, sub bass, strings, ostinato degrees, dynamics)
    "bars": [
        ("bar.A", 6, 3, 35, [47, 54, 59, 62, 66], [47, 54, 59, 62, 66, 69], 0.69),
        ("bar.B", 9, 3, 31, [43, 50, 59, 62, 69], [43, 50, 59, 62, 66, 69], 0.81),
        ("bar.C", 12, 3, 28, [40, 47, 55, 62, 66], [40, 47, 55, 59, 62, 66], 0.93),
        ("bar.D", 15, 3, 33, [45, 52, 57, 62, 69], [45, 52, 57, 62, 64, 69], 1.04),
        ("bar.E", 18, 2.56, 33, [45, 52, 57, 61, 64], [45, 52, 57, 61, 64, 69], 1.12),
        ("orchestra.bar", 21.40, 2.60, 26, [38, 45, 54, 62, 69], [50, 57, 62, 66, 69, 76], 1.18),
        ("bar.G", 24, 3, 31, [43, 50, 55, 62, 71], [43, 50, 55, 62, 69, 71], 1.19),
        ("bar.H", 27, 1.5, 35, [47, 54, 59, 62, 66], [47, 54, 59, 62, 66, 71], 1.22),
        ("bar.I", 28.5, 1.5, 37, [49, 52, 57, 64, 69], [49, 52, 57, 61, 64, 69], 1.16),
        ("bar.J", 30, 1.5, 31, [43, 50, 59, 62, 69], [43, 50, 59, 62, 66, 71], 1.26),
        ("bar.K", 31.5, 0.75, 33, [45, 52, 57, 62, 69], [45, 52, 57, 62, 64, 69], 1.12),
        ("bar.L", 32.25, 0.67, 33, [45, 52, 57, 61, 64], [45, 52, 57, 61, 64, 69], 1.08),
        ("bar.M", 33, 2.6, 26, [38, 45, 54, 62, 69], [50, 57, 62, 66, 69, 76], 1.05),
    ],
    # Memory of the first line, led by cellos. The answer is entrusted to the horns. (id, at, pitch, duration, v)
    "memory": [
        ("memory.1", 6, 66, 1.08, 0.41),
        ("memory.2", 7.125, 61, 0.36, 0.36),
        ("memory.3", 7.5, 62, 0.72, 0.44),
        ("memory.4", 8.25, 57, 0.69, 0.36),
        ("memory.5", 9, 59, 1.41, 0.47),
        ("memory.6", 10.5, 62, 0.72, 0.48),
        ("memory.7", 11.25, 66, 0.71, 0.46),
        ("memory.8", 12, 67, 2.1, 0.5),
        ("memory.9", 14.25, 71, 0.68, 0.42),
        ("memory.10", 15, 69, 2.1, 0.55),
        ("memory.11", 17.25, 64, 0.68, 0.52),
        ("memory.12", 18, 69, 2.31, 0.59),
    ],
    "dawn": [
        ("sound.melody", 21.40, 78, 1.04, 0.63),
        ("dawn.2", 22.5, 76, 0.34, 0.53),
        ("dawn.3", 22.875, 74, 0.69, 0.57),
        ("dawn.4", 23.625, 69, 0.34, 0.48),
        ("dawn.5", 24, 71, 0.71, 0.57),
        ("dawn.6", 24.75, 74, 0.72, 0.54),
        ("dawn.7", 25.5, 81, 1.43, 0.68),
        ("dawn.8", 27, 83, 1.42, 0.74),
        ("dawn.9", 28.5, 81, 0.72, 0.64),
        ("dawn.10", 29.25, 76, 0.69, 0.57),
        ("dawn.11", 30, 78, 1.03, 0.63),
        ("dawn.12", 31.125, 79, 0.35, 0.55),
        ("dawn.13", 31.5, 76, 1.36, 0.59),
        ("dawn.14", 33, 74, 1.92, 0.55),
    ],
    "coda": [("coda.1", 33.09, 78, 0.29, 2.6), ("coda.2", 33.23, 86, 0.31, 2.5)],
    # (id, at, velocity)
    "drums": [
        ("drum.1", 6, 0.68),
        ("drum.2", 9, 0.84),
        ("drum.3", 12, 0.9),
        ("drum.4", 15, 1),
        ("drum.5", 18, 1.1),
        ("sound.drum", 21.4, 1.33),
        ("drum.7", 24, 1),
        ("drum.8", 27, 1.14),
        ("drum.9", 28.5, 0.76),
        ("drum.10", 30, 1.2),
        ("drum.11", 31.5, 0.83),
        ("drum.12", 33, 1.39),
    ],
    "taps": [
        ("tap.1", 7.14, 0.36),
        ("tap.2", 8.27, 0.43),
        ("tap.3", 10.14, 0.48),
        ("tap.4", 11.25, 0.44),
        ("tap.5", 11.63, 0.26),
        ("tap.6", 13.125, 0.54),
        ("tap.7", 13.5, 0.34),
        ("tap.8", 14.25, 0.67),
        ("tap.9", 14.62, 0.34),
        ("tap.10", 16.13, 0.68),
        ("tap.11", 16.50, 0.42),
        ("tap.12", 17.25, 0.77),
        ("tap.13", 17.625, 0.5),
        ("tap.14", 18.75, 0.67),
        ("tap.15", 19.125, 0.79),
        ("tap.16", 19.5, 0.78),
        ("tap.17", 19.87, 0.72),
        ("tap.18", 20.065, 0.62),
        ("tap.19", 20.25, 0.68),
        ("tap.20", 23.62, 0.45),
        ("tap.21", 25.125, 0.74),
        ("tap.22", 26.25, 0.67),
        ("tap.23", 26.625, 0.38),
        ("tap.24", 27.75, 0.64),
        ("tap.25", 28.13, 0.49),
        ("tap.26", 29.63, 0.55),
        ("tap.27", 31.13, 0.68),
        ("tap.28", 32.25, 0.81),
        ("tap.29", 32.63, 0.48),
    ],
    "cymbals": [
        ("cymbal.1", 6, 0.14),
        ("cymbal.2", 12, 0.2),
        ("cymbal.3", 15, 0.19),
        ("sound.cymbal", 21.4, 0.36),
        ("cymbal.5", 24, 0.19),
        ("cymbal.6", 27, 0.26),
        ("cymbal.7", 30, 0.24),
        ("cymbal.8", 33, 0.33),
    ],
    # Sound effects. No field recordings, stock ambience, or borrowed cues.
    # (id, at, length, amount, low Hz, high Hz, attack, release), once per side
    "air": [
        ("air.drone", -0.2, 20.92, 0.057, 43, 136, 4, 2.2),
        ("air.hiss", -0.15, 8.2, 0.033, 540, 3400, 0.65, 3.6),
        ("air.mid", 3.2, 17.44, 0.042, 240, 1690, 5.2, 0.92),
        ("sound.air_high", 21.34, 13.77, 0.043, 580, 4900, 2, 3.8),
        ("sound.air_low", 21.34, 13.77, 0.06, 43, 182, 1, 3.7),
    ],
    # (id, at, gain, pan)
    "flutters": [
        ("flutter.1", 0.02, 0.117, 0.04),
        ("flutter.2", 1.8, 0.081, -0.47),
        ("flutter.3", 2.84, 0.047, 0.32),
        ("flutter.4", 4.61, 0.128, 0.47),
        ("flutter.5", 6.2, 0.08, -0.35),
        ("flutter.6", 9.66, 0.1, 0.21),
        ("flutter.7", 13.04, 0.07, -0.51),
        ("paper.flutter", 21.02, 0.088, 0.01),
        ("flutter.9", 23.74, 0.118, 0.66),
        ("flutter.10", 25.15, 0.145, -0.71),
        ("flutter.11", 27.2, 0.127, 0.62),
        ("flutter.12", 30.04, 0.109, -0.7),
        ("flutter.13", 34.14, 0.043, 0.23),
    ],
    # (id, at, side, gain, width, gate, fundamental Hz)
    "passes": [
        ("pass.tower.1", 8, 1, 0.30, 0.205, False, 61.74),
        ("pass.tower.2", 11, -1, 0.34, 0.34, False, 49),
        ("pass.tower.3", 14, 1, 0.40, 0.245, False, 82.41),
        ("pass.gate.1", 19, -1, 0.32, 0.107, True, 55),
        ("pass.gate.2", 19.66, 1, 0.36, 0.107, True, 55),
        ("pass.gate.3", 20.31, -1, 0.47, 0.107, True, 55),
        ("pass.fleet.1", 24.1, 0.88, 0.17, 0.137, False, 55),
        ("pass.fleet.2", 25.38, -1, 0.21, 0.137, False, 55),
        ("pass.fleet.3", 26.46, 0.8, 0.13, 0.137, False, 55),
        ("pass.fleet.4", 28.27, -0.83, 0.16, 0.137, False, 55),
        ("pass.fleet.5", 30.32, 0.7, 0.14, 0.137, False, 55),
    ],
    # (id, at, span, gain)
    "swells": [
        ("swell.1", 4.3, 1.72, 0.12),
        ("swell.2", 10.5, 1.48, 0.082),
        ("swell.3", 13.21, 1.82, 0.118),
        ("sound.noise_swell", 20.99, 0.43, 0.14),
        ("swell.5", 25.24, 1.77, 0.17),
        ("swell.6", 31.54, 1.48, 0.19),
    ],
}
ROOM = "room.hall"

# Orchestration roles by bar ID, never by time, so a retimed bar keeps its parts.
REVEAL = "orchestra.bar"  # the grid leads the bar by GRID_LEAD and violas wait for step 6
DAYLIGHT = {REVEAL, "bar.G", "bar.H", "bar.I", "bar.J", "bar.K", "bar.L", "bar.M"}  # D major orchestration
NO_TROMBONE = {"bar.A", "bar.B"}
SPARSE = {"bar.A"}  # violas on even steps only
GRID_LEAD = Fraction("-0.025")  # matches Director's sound.grid offset
GRID_STEP = 0.1875
GRID_MUTE = (20.34, 21)  # open interval, Director's grid.mute
GRID_END = 32.7  # no grid steps after this, for any bar

# Bus automation: (seconds, value, Director cue and point index, or None for a fixed knot).
MUSIC_BUS = [(0, 1.23, None), (5.8, 1.12, None), (6.2, 1, None), (20.50, 1, ("bus.music_hush", 0)),
             (20.74, 0.16, ("bus.music_hush", 1)), (21.27, 0.16, ("bus.music", 0)), (21.4, 1, ("bus.music", 1)),
             (34, 1, ("bus.music_end", 0)), (35.85, 0.01, ("bus.music_end", 1))]
WET_BUS = [(0, 1, ("bus.reverb_extent", 0)), (20.50, 1, ("bus.wet_hush", 0)), (20.92, 0.29, ("bus.wet_hush", 1)),
           (21.35, 0.32, ("bus.reverb", 0)), (21.8, 1, ("bus.reverb", 1)), (36, 1, ("bus.reverb_extent", 1))]
MIX_BUS = [(0, 1.03, None), (6, 1, None), (15, 0.97, None), (18, 0.94, None), (20.55, 0.89, ("bus.mix_before", 0)),
           (21.08, 0.73, ("bus.mix_attack", 0)), (21.36, 1.39, ("bus.mix_attack", 1)),  # = bus.mix_decay start
           (22.67, 1.29, ("bus.mix_decay", 1)), (23.8, 1.03, ("bus.mix_after", 0)), (30, 1.07, None),
           (32.89, 0.94, None), (33, 1.12, None), (35.9, 1, None)]

# Every resonance cue in a Director export, by kind. An export must supply exactly these.
DIRECTOR = (dict.fromkeys(["orchestra.bar", "sound.melody", "bus.reverb_extent"], "span") | {"grid.mute": "open_span"}
            | dict.fromkeys(["bus.music", "bus.reverb", "bus.mix_attack", "bus.mix_decay", "bus.music_hush",
                             "bus.wet_hush", "bus.music_end"], "linear")
            | dict.fromkeys(["sound.drum", "sound.cymbal", "sound.bass_release", "sound.grid", "sound.crash",
                             "sound.gong", "sound.air_high", "sound.air_low", "sound.air_swell", "sound.noise_swell",
                             "paper.flutter", "melody.next", "orchestra.next", "bus.mix_before", "bus.mix_after",
                             *(f"pass.tower.{i}" for i in (1, 2, 3)), *(f"pass.gate.{i}" for i in (1, 2, 3)),
                             *(f"pass.fleet.{i}" for i in range(1, 6))], "point"))
# A Director cue times the performance of the same ID, except these. Seed keys never change.
PERFORMANCE = {"melody.next": "dawn.2", "orchestra.next": "bar.G"}


def timeline(folder, expected=None, reviewed=None):
    """Verify a Director D0.4 export with Director's own reader and return its resolved sound inputs.
    Warnings are refused unless reviewed names the export's revision. expected rejects any other revision."""
    if expected is not None and reviewed is not None and expected != reviewed:
        raise ValueError("--expected-revision and --review name different revisions")
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    try:
        from director.sync import load
    finally:
        sys.path.pop(0)

    try:
        report, jobs = load(Path(folder), reviewed is not None, reviewed if reviewed is not None else expected)
    except (KeyError, TypeError, OSError, RecursionError) as error:
        raise ValueError(f"invalid Director export: {error!r}") from error
    return dict(jobs["resonance"], revision=report["revision"], warnings=report["warnings"])


def render(cues=CUES, streams="v1", tap=None, instruments="instruments", timeline=None, spatial=None):
    """Render the score. Returns the buses, the pre-master mix, the master, the room impulse response and the
    automation knots. tap(event_id, bus, first_sample, pair, send), if given, sees every contribution exactly
    as summed. timeline, from timeline(), places linked events and knots at Director's integer samples.
    spatial(event_id, start, mono), if given, places each tower pass along exported paths: it returns
    (first_sample, stereo) with distance, Doppler, delay and panning inside, or None to keep the authored pass."""
    if streams not in ("v1", "legacy"):
        raise ValueError(f"streams must be 'v1' or 'legacy', not {streams!r}")
    ids = set()
    for rows in cues.values():
        for eid, *_ in rows:
            if eid in ids:
                raise ValueError(f"duplicate event ID: {eid}")
            ids.add(eid)
    shared = np.random.default_rng(SEED)  # legacy: one generator, in the original draw order
    used = set()
    current = [None]
    owner, claims = [None], {}

    def rows(table):
        """Rows of one table. Every performance ID derived while a row plays belongs to that row."""
        for row in cues[table]:
            owner[0] = (table, row[0])
            yield row
        owner[0] = None

    def on(eid):
        """Attribute what follows to eid. Layers of one row or fixed sound share IDs; two sources never do."""
        source = owner[0] or ("fixed", eid)
        if claims.setdefault(eid, source) != source:
            raise ValueError(f"performance ID {eid!r} comes from both {claims[eid]} and {source}")
        current[0] = eid

    def draws(eid, purpose):
        """The generator for one event and purpose. Each pair is drawn once per render."""
        if (eid, purpose) in used:
            raise ValueError(f"stream {eid!r}/{purpose!r} requested twice: IDs must be unique")
        used.add((eid, purpose))
        on(eid)
        return shared if streams == "legacy" else stream(SEED, eid, purpose)

    time = lambda d: seconds(d, R)
    T = time(36)
    mixer = Mixer(36, R)
    link, unused, mute, ticks = {}, set(), GRID_MUTE, None

    def muted(at):
        """Inside the open grid mute or after the end of the grid. A Director sample is compared as a sample."""
        if isinstance(at, At):
            a = at.index(R)
            return mute_samples[0] < a < mute_samples[1] or a > GRID_END * R
        return mute[0] < at < mute[1] or at > GRID_END

    if timeline is not None:
        clock = (timeline["duration_seconds"], timeline["sample_rate_hz"], timeline["samples_per_channel"])
        if clock != ([36, 1], R, mixer.n):
            raise ValueError(f"unsupported clock {clock}: this score needs 36 s at {R} Hz, {mixer.n} samples")
        kinds = {name: cue["kind"] for name, cue in timeline["cues"].items()}
        if kinds != DIRECTOR:
            wrong = sorted(k for k in kinds.keys() | DIRECTOR.keys() if kinds.get(k) != DIRECTOR.get(k))
            raise ValueError(f"Director cues missing, unexpected or of another kind: {wrong}")

        def point(name, i):
            return timeline["cues"][name]["points"][i]

        def sample(name, i):
            p = point(name, i)
            return p["cue_sample"] if "cue_sample" in p else p["sample_end_exclusive"]

        # A valid Director export may use different checks than this score.
        # Validate the required grid and the single shared mix knot before loading audio.
        ticks = timeline["cues"]["sound.grid"].get("ticks")
        lengths = {row[0]: row[2] for row in cues["bars"]}
        lengths.update({row[0]: row[3] for row in cues["dawn"]})
        for name in (REVEAL, "sound.melody"):
            if name not in lengths:
                raise ValueError(f"Director cue with no performance in this score: {name}")
            duration = sample(name, 1) - sample(name, 0)
            if duration != round(lengths[name] * R):
                raise ValueError(f"{name} spans {duration} samples but the score plays it for {lengths[name]} s")
        steps = round(lengths[REVEAL] / GRID_STEP)
        if not ticks or len(ticks) != steps:
            raise ValueError(f"sound.grid needs {steps} Director ticks for {REVEAL}")
        if point("bus.mix_attack", 1) != point("bus.mix_decay", 0):
            raise ValueError("bus.mix_attack and bus.mix_decay must share a knot")
        for name, kind in DIRECTOR.items():
            if kind in ("point", "span") and name not in ("sound.grid", "bus.reverb_extent", "bus.mix_before",
                                                          "bus.mix_after"):
                link[PERFORMANCE.get(name, name)] = name
        unused = set(link)
        mute = tuple(float(Fraction(*point("grid.mute", i)["seconds"])) for i in (0, 1))
        mute_samples = tuple(sample("grid.mute", i) for i in (0, 1))

    def when(eid, at):
        """Director's sample for a linked performance, else the authored seconds. A linked span keeps its length."""
        if eid not in link:
            return at
        unused.discard(eid)
        return At(sample(link[eid], 0))

    def curve(knots, name):
        values = [v for _, v, _ in knots]
        if timeline is None:
            xs = [t for t, _, _ in knots]
            curves[name] = [t * R for t in xs]
            return np.interp(T, xs, values)[:, None]
        xs = [t * R if ref is None else sample(*ref) for t, _, ref in knots]
        if any(b <= a for a, b in zip(xs, xs[1:])):
            raise ValueError(f"{name} automation knots are out of order: {xs}")
        curves[name] = xs
        return np.interp(np.arange(mixer.n), xs, values)[:, None]

    curves = {}
    if tap:
        mixer.tap = lambda bus, a, pair, send: tap(current[0], "fx" if bus is fx else "dry", a, pair, send)
    music = mixer.dry
    fx = mixer.bus()
    add = mixer.add
    bank = Bank(instruments)
    bank.index(classify)

    def noise(rng, t, lo, hi):
        return band_noise(rng, t, lo, hi, R)

    def play(eid, name, start, ratio, d, v, pan, a, r, send, cut, shape=None, offset=0):
        on(eid)
        mixer.play(bank.load(name), start, ratio, d, v, pan, a, r, send, cut, shape, offset)

    def note(
        k, start, p, d, v, pan, a=0.13, r=0.32, send=0.55, cut=7500, shape=None, offset=0
    ):
        sample, ratio = bank.nearest(k, p)
        mixer.play(sample, start, ratio, d, v, pan, a, r, send, cut, shape, offset)

    def piano(eid, start, p, v, d=3.4):
        on(eid)
        note("pn", start, p + 0.02, d, v, (p - 60) * 0.017, 0.003, 0.74, 0.70, 4000)

    def line(
        eid, k, start, p, d, v, pan, a=0.16, r=0.36, shape=(0.68, 1, 0.84), send=0.57, cut=5800
    ):
        # overlapping bow changes, breathing at the ends of phrases
        rng = draws(eid, "timing")
        note(
            k,
            start - a * 0.55 + rng.normal(0, 0.009),
            p,
            d + a * 0.55 + r * 0.78,
            v,
            pan,
            a,
            r,
            send,
            cut,
            shape,
        )

    def pad(eid, start, p, d, v, pan):
        rng = draws(eid, "phase")
        t = time(d + 0.7)
        f = freq(p)
        y = drift(t, f, [1, 0.49, 0.22, 0.18, 0.09, 0.07, 0.04], rng)
        add(start - 0.22, y, v * env(t, 0.73, 0.85), pan, 0.5)

    def bass(eid, start, p, d, v):
        on(eid)
        t = time(d + 0.24)
        f = freq(p)
        ph = 2 * pi * t * f
        x = partials(ph, [(1.12, 1, 0), (0.55, 2, 0.31), (0.14, 3, 0), (0.16, 4, 0.8)])
        add(start, x, v * env(t, 0.12, 0.35), 0, 0.07)

    def cym(eid, at, v, d=3):
        play(eid, "susp_hit_softmall_f", at, 0.87, d, v, 0.37, 0.002, 0.6, 0.64, 13000)

    def hit(eid, at, v, deep=True):
        rng = draws(eid, "tuning")
        if deep:
            mixer.play(bank.load("bdrum_fff_1"), at, 0.84 + rng.uniform(-0.04, 0.04), 2.6, v * 1.13, 0, 0.001, 0.75, 0.37, 6000)
            mixer.play(bank.load("EthnicLargeMallet_hit_f_1"), at - 0.009, 0.70 + rng.random() * 0.07, 1.6, v * 0.47, -0.36, 0.001, 0.67, 0.73, 7000)
            mixer.play(bank.load("snare3_rimshot_ff_1"), at + 0.013, 0.49 + rng.uniform(-0.025, 0.025), 0.85, v * 0.19, 0.28, 0.001, 0.4, 0.8, 8700)
            t = time(1.8)
            add(
                at,
                np.sin(
                    2
                    * pi
                    * (t * 38 + 1.87 * (1 - np.exp(-33 * t)) + 0.85 * (1 - np.exp(-5 * t)))
                ),
                v * 1.05 * env(t, 0.005, 0.59) * np.exp(-4.1 * t),
                0,
                0.12,
            )
        else:
            mixer.play(bank.load("bdrum_muted_ff_1"), at, 0.98 + rng.uniform(-0.05, 0.05), 0.8, v * 0.75, 0.05, 0.001, 0.45, 0.29, 3500)
        mixer.play(bank.load("EthnicLargeSticks_hit_f_1"), at + 0.006, 0.68 + rng.uniform(-0.05, 0.05), 1.2, v * 0.31, -0.47, 0.001, 0.49, 0.6, 6300)
        mixer.play(bank.load("tenor_f_1"), at - 0.014, 0.66 + rng.uniform(-0.04, 0.04), 1.2, v * 0.46, 0.47, 0.001, 0.59, 0.6, 7900)

    for eid, start, p, v, d in rows("intro"):
        piano(eid, start, p, v, d)
    for eid, st, root, ch in rows("prologue"):
        bass(eid + ".bass", st, root, 3, 0.142)
        for p, pan in zip(ch, [0.54, -0.61, -0.28, 0.46]):
            pad(f"{eid}.pad.{p}", st + 0.07, p, 3, 0.041, pan)
        line(eid + ".cello", "ce1", st + 0.16, root + 12, 2.9, 0.137, 0.29, 0.74, 0.67, (0.19, 1, 0.82))
    line("prologue.violin", "vn1", 1.55, 66, 4.6, 0.139, -0.5, 0.8, 0.62, (0.14, 0.45, 0.81, 1))
    line("prologue.cello", "ce1", 3, 59, 3, 0.15, 0.35, 1, 0.5, (0.29, 0.67, 1))
    for bid, st, d, root, ch, ost, v in rows("bars"):
        st = when(bid, st)
        final = bid in DAYLIGHT
        bass(bid + ".bass", st, root, d, 0.48 * v)
        for j, p in enumerate(ch):
            pan = [0.21, -0.28, 0.53, -0.56, 0.29][j]
            if j < 2:
                k = "ce3" if final else "ce1"
            elif j == 2:
                k = "hn2" if final else "hn1"
            else:
                k = "vn2" if final else "vn1"
            line(
                f"{bid}.strings.{p}",
                k,
                st,
                p,
                d,
                v * [0.34, 0.22, 0.21, 0.23, 0.16][j],
                pan,
                0.21 if final else 0.36,
                0.30,
                (0.65, 1, 0.88, 0.97),
            )
            pad(f"{bid}.pad.{p}", st, p, d, 0.072 * v, -pan)
        if bid not in NO_TROMBONE:
            line(bid + ".trombone", "tb", st, root + 12, d, 0.24 * v, -0.19, 0.29, 0.34, (0.54, 1, 0.92), cut=4200)
        if final:
            line(bid + ".horn", "hn2", st, ch[1], d, 0.21 * v, -0.41, 0.21, 0.32, (0.8, 1, 0.87))
            piano(bid + ".piano", st + 0.03, ch[-1] + 12, 0.33 * v, min(2.8, d + 1))
        if bid == "bar.M":
            continue  # The final chord has no grid, regardless of table order.
        steps = round(d / GRID_STEP)
        for i in range(steps):
            if bid == REVEAL and isinstance(st, At):  # Director's ticks already include the lead
                at = At(ticks[i]["cue_sample"])
                if ticks[i]["muted"] or at.sample > GRID_END * R:
                    continue
            else:
                at = (float(Fraction(repr(st)) + GRID_LEAD) if bid == REVEAL else st) + i * GRID_STEP
                if muted(at):
                    continue
            tick = f"{bid}.tick.{i}"  # grid step within the bar
            vol = v * draws(tick, "velocity").uniform(0.92, 1.07)
            if i in (0, 3, 6, 8, 11, 14):
                p = ost[{0: 0, 3: 1, 6: 0, 8: 0, 11: 1, 14: 2}[i]]
                note(
                    "cs" + str(1 + i % 2),
                    at - 0.024 + draws(tick, "spiccato").normal(0, 0.006),
                    p,
                    0.57,
                    0.44 * vol,
                    0.26,
                    0.003,
                    0.34,
                    0.4,
                    4900,
                )
            if bid in SPARSE and i % 2:
                continue
            if bid == REVEAL and i < 6:
                continue
            p = ost[[2, 3, 2, 4, 3, 2, 5, 4, 2, 3, 4, 2, 3, 5, 4, 3][i]]
            gain = [0.35, 0.18, 0.21, 0.31, 0.18, 0.19, 0.28, 0.19][i % 8]
            note(
                "vs" + str(1 + i % 2),
                at - 0.026 + draws(tick, "viola").normal(0, 0.007),
                p,
                0.41,
                gain * vol,
                -0.4,
                0.003,
                0.27,
                0.56,
                7200,
            )

    for mid, at, p, d, v in rows("memory"):
        line(mid + ".lead", "ce3" if p < 66 else "vn2", at, p, d, v, -0.22, 0.17, 0.29)
        line(mid + ".horn", "hn1", at, p - 12, d, v * 0.62, 0.34, 0.21, 0.25)
        piano(mid + ".piano", at, p + 12, 0.27, min(d + 1.3, 2.7))
    for mid, at, p, d, v in rows("dawn"):
        at = when(mid, at)
        line(mid + ".lead", "vn2", at, p, d, v, -0.28, 0.145, 0.285, (0.78, 1, 0.83), cut=8100)
        line(mid + ".double", "vn1", at, p - 0.065, d, 0.42 * v, 0.58, 0.20, 0.36, (0.64, 1, 0.77), 0.63)
        line(mid + ".horn", "hn2" if p <= 76 else "hn1", at, p - 12, d, v * 0.66, 0.13, 0.14, 0.23, (0.78, 1, 0.93))
        line(mid + ".cello", "ce3", at, p - 24, d, v * 0.50, 0.34, 0.16, 0.21)
        piano(mid + ".piano", at + 0.006, p, 0.31, d + 1.2)
    for eid, at, p, v, d in rows("coda"):
        piano(eid, at, p, v, d)
    for eid, at, v in rows("drums"):
        hit(eid, when(eid, at), v)
    for eid, at, v in rows("taps"):
        hit(eid, at, v, False)
    for eid, at, v in rows("cymbals"):
        cym(eid, when(eid, at), v, 4.5)
    play("sound.crash", "crash_hit_ff_loose", when("sound.crash", 21.39), 0.75, 5, 0.14, -0.25, 0.002, 1, 0.74, 13700)
    play("sound.gong", "gong_hit_f", when("sound.gong", 21.39), 0.69, 5, 0.2, -0.1, 0.006, 1.4, 0.78, 3800)
    play("chimes", "windchimes_slowDesc1", 23.62, 1.12, 5, 0.056, 0.52, 0.65, 1.6, 0.91, 11800)

    def air(eid, at, len_, amount, pan, lo, hi, attack, release):
        rng = draws(eid, "noise")
        t = time(len_)
        src = noise(rng, t, lo, hi)
        gusts = norm(filt(rng.standard_normal(len(t)), [1, 4], "band"))
        src *= 1 + 0.18 * np.tanh(gusts)
        add(at, src, amount * env(t, attack, release), pan, 0.18, fx)

    for p in [-0.85, 0.85]:
        for eid, at, len_, amount, lo, hi, attack, release in rows("air"):
            at = when(eid, at)
            air(f"{eid}.{'left' if p < 0 else 'right'}", at, len_, amount, p, lo, hi, attack, release)

    # Sharp little crinkles over low, slowly shifting flaps of paper
    def flutter(eid, at, g, pan):
        rng = draws(eid, "crinkle")
        tt = at
        for j in range(6):
            tt += rng.uniform(0.031, 0.077)
            t = time(0.086)
            a = rng.uniform(0.006, 0.018)
            amp = g * rng.uniform(0.35, 1.14) * np.sin(pi * (j + 0.5) / 6)
            x = (
                noise(rng, t, 490, 1770)
                + 0.66 * noise(rng, t, 3900, 9100)
                + 0.67 * noise(rng, t, 127, 380)
            )
            add(tt, x, amp * env(t, 0.002, 0.046) * np.exp(-t / a), pan, 0.25, fx)

    for eid, at, g, p in rows("flutters"):
        flutter(eid, when(eid, at), g, p)

    # Relative motion of the camera past a resonant tower and its wake.
    def passby(eid, at, side, g, width=0.29, gate=False, fp=55):
        rng = draws(eid, "noise")
        t = time(4 * width + 2.1)
        u = t - (width * 2 + 1.05)
        position = u / width
        radial = position / np.sqrt(1 + position**2)
        doppler = 1 / (1 + 0.43 * radial)
        field = env(t, 0.47, 0.54) / (1 + position**2) ** 0.66
        pan = side * (0.88 - 0.63 * abs(radial))
        ph = np.cumsum(doppler) * 2 * pi / R
        low = noise(rng, t, 40, 129) + 0.63 * noise(rng, t, 128, 333) + 0.38 * noise(rng, t, 740, 2200)
        tone = 0.9 * np.sin(ph * (110 if gate else fp)) + 0.31 * np.sin(
            ph * (990 if gate else fp * 3)
        )
        if gate:
            tone += (
                0.4 * np.sin(ph * 440) + 0.26 * np.sin(ph * 660) + 0.11 * np.sin(ph * 1320)
            )
        x = low + 0.72 * tone
        placed = None
        if spatial and not gate:  # the same tower sound, its phase law without the authored Doppler
            steady = np.cumsum(np.ones_like(t)) * 2 * pi / R
            still = 0.9 * np.sin(steady * fp) + 0.31 * np.sin(steady * fp * 3)
            placed = spatial(eid, at - (width * 2 + 1.05), (low + 0.72 * still) * g * env(t, 0.47, 0.54))
        if placed:  # the tower stands still: the path supplies the field, Doppler, delay and side
            add(At(placed[0]), placed[1], 1, 0, 0.34, fx)
        else:
            add(at - (width * 2 + 1.05), x, g * field, pan, 0.34, fx)
        air(
            eid + ".wake",
            at - width * 0.42,
            width * 1.53,
            0.33 * g,
            0.88 * side,
            1500,
            7800,
            width * 0.42,
            width * 1.1,
        )

    for eid, at, side, g, w, gate, p in rows("passes"):
        passby(eid, when(eid, at), side, g, w, gate, p)
    # The gate. A rising pitch converges onto a bright suspended A.
    t = time(5.69)
    f0 = freq(45) * 2 ** (t / 5.69 * 2 - 1)
    ph = np.cumsum(f0) * 2 * pi / R
    for p in [-0.82, 0.82]:
        rng = draws("gate.rise." + ("left" if p < 0 else "right"), "noise")
        y = sum(
            (
                np.sin(ph * h * (1 + 0.003 * p) + p * 2) * (0.39 / h**0.72)
                for h in [1, 2, 3, 4, 6, 8]
            )
        )
        y += 0.4 * noise(rng, t, 320, 3500) + 0.28 * noise(rng, t, 2100, 8700)
        add(14.98, y, 0.52 * (t / t[-1]) ** 2 * env(t, 1, 0.13), p, 0.47, fx)
    air("gate.rumble", 17.21, 3.44, 0.31, 0, 25, 83, 3.36, 0.064)
    air("sound.air_swell", when("sound.air_swell", 20.97), 0.48, 0.25, 0.19, 130, 1820, 0.39, 0.09)
    # Long sweeping release.
    on("sound.bass_release")
    t = time(4.7)
    add(
        when("sound.bass_release", 21.4),
        np.sin(
            2 * pi * (t * 33 + 0.67 * (1 - np.exp(-19 * t)) + 5 * (1 - np.exp(-t * 2.9)))
        ),
        0.71 * np.exp(-t * 1.62) * env(t, 0.006, 1),
        0,
        0.16,
        fx,
    )
    for eid, at, span, g in rows("swells"):
        rng = draws(eid, "noise")
        t = time(span)
        add(
            when(eid, at),
            noise(rng, t, 410, 9900),
            g * (t / span) ** 2.1 * env(t, 0.2, 0.046),
            -0.16,
            0.41,
            fx,
        )
    # Simulated hall, separate stereo impulse responses and frequency-dependent decay, from the room's own stream
    ir = hall_ir(draws(ROOM, "impulse"), R)
    wet = reverberate(mixer.send, ir, R)
    # Stereo bus, hold the breath before the reveal
    if unused:
        raise ValueError(f"Director cues with no performance in this score: {sorted(unused)}")
    music *= curve(MUSIC_BUS, "music")
    wet *= curve(WET_BUS, "wet")
    mix = music + fx + wet * WET_GAIN[streams]
    mix *= curve(MIX_BUS, "mix")
    mix = filt(mix, 28, "high")
    mix += 0.18 * filt(mix, 3200, "high", 1)
    mix += 0.105 * filt(mix, 130, "low")
    mix *= env(T, 0.13, 1.62)[:, None]
    # Gentle linked slow compression, followed by soft clipping and lookahead ceiling.
    return {"music": music, "fx": fx, "wet": wet, "mix": mix, "master": finish(mix, R), "ir": ir, "knots": curves}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--streams", choices=("v1", "legacy"), default="v1")
    ap.add_argument("--out", default="score.wav")
    ap.add_argument("--timeline", type=Path, help="a Director D0.4 export directory to play")
    ap.add_argument("--expected-revision", help="refuse any other export revision")
    ap.add_argument("--review", metavar="REVISION", help="accept the warnings of exactly this export revision")
    args = ap.parse_args()
    if (args.expected_revision is not None or args.review is not None) and not args.timeline:
        ap.error("--expected-revision and --review need --timeline")
    try:
        cut = args.timeline and timeline(args.timeline, args.expected_revision, args.review)
        out = render(streams=args.streams, timeline=cut or None)
    except ValueError as error:
        ap.error(str(error))
    if cut:
        print("Timeline", cut["revision"], "with", len(cut["warnings"]), "reviewed warnings", flush=True)
        for w in cut["warnings"]:
            print("WARNING", w["message"], flush=True)
    music, fx, wet, mix, master = (out[k] for k in ("music", "fx", "wet", "mix", "master"))
    print("Streams", args.streams, flush=True)
    print("Stems rms", *(round(rms(x), 3) for x in [music, fx, wet, mix]), flush=True)
    write(args.out, master, R)
    print(
        "Sample peak, RMS, L/R correlation",
        abs(master).max(),
        rms(master),
        np.corrcoef(master.T)[0, 1],
    )
    for st in range(36):
        print(
            "%02ds" % st,
            *[
                round(20 * np.log10(rms(a[R * st : R * (st + 1)])), 1)
                for a in (music, fx, wet, master)
            ],
        )


if __name__ == "__main__":
    main()
