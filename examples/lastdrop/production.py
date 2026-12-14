"""The Last Drop soundtrack: one continuous minute of score, Foley and ambience on Aether 0.8's picture.

Every position comes from the first-mix pack that Aether 0.8 (#21) publishes beside its silent film: Director's
lastdrop.json and examples/integration/proof/{sound.json, flight.mp4, camera.json.gz, trajectory.json, markers.json}.
pack() uses Integration's reader for the local checkout. All roots must supply sound.json with the pinned
hash. Director recomputes the same revision from the pack's timeline, every sibling file matches sound.json, and
each cue this score binds to agrees with Director's export.

  piano, splash  526,000  Leaf seed 1's final D and the bead's first underside contact, together (frame 263)
  drop.impact    528,000  the centroid crossing; nothing is scheduled there
  world          864,000  Motion hands over to World: the river motif enters on the join (frame 432)
  discharge    1,920,000  storm: the valley motif lands on B minor; the off-screen discharge is never heard
  thunder      1,992,000  discharge plus the pack's fixed 72,000-sample delay, applied once
  atmosphere   2,032,000  World hands over to Atmosphere inside the cloud: wind and score carry straight through
  hush   [2,600,000, 2,648,000)  exact PCM zero in every stem, then the horn's final D on the limb at 2,648,000

The drop motif from cue.py is played four times: piano on the leaf, violins on the river, cellos across the valley,
then horn in Ascent (climb.py). Ambience follows Aether's camera height, so the water recedes and the wind
rises with the images. Everything renders on the CPU. Only the instruments come from files.
"""

import argparse
import csv
import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from time import perf_counter as time_now

import numpy as np
import soundfile as sf

import climb
import cue
import foley
from resonance import (At, Arrangement, Harmony, Mixer, Phrasing, Tempo, Voice, bass, broken, drops, filt, flow,
                       hall, pad, pcm_sha256, stream, studio, thunder, wind, write)
from resonance.composer import DOM7, MAJ7, MAJOR, MIN7, MINOR, SUS4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from director.sync import read  # noqa: E402
from director.timeline import resolve  # noqa: E402
from director.verify import checksum  # noqa: E402
from examples.integration.handoff import load_pack  # noqa: E402
from examples.motion.trajectory import foley_cues  # noqa: E402

sys.path.pop(0)

RATE = 48000
# Aether 0.8, merged as #21 at 1f6f7b2. A different sound.json means a new handoff: re-run the proof and re-pin.
PIN = {"commit": "1f6f7b2ab10f1f984fb946a71c095c11d4332883",
       "revision": "6bcaaee8faaef87dbf7d4a2e5ef33c1eca60aaa7ca0e1f1ae3c8e78cfbbbd356",
       "sound.json": "2fbccb52c213f343b9dd9d7e0a8812d62651b73bad7ffb31887ec197a912a6e8"}
PROOF, TIMELINE = Path("examples/integration/proof"), Path("director/lastdrop.json")
CAMERA_FRAME = "lastdrop.planet-centre.x-right.y-up.z-forward"
GROUND = 6371000.0
STUDIO = json.loads((HERE / "proof" / "studio-report.json").read_text())
REFERENCE = json.loads((HERE / "proof" / "production-report.json").read_text())
MUSIC_GAIN = STUDIO["music_gain"]  # R0.7's level for Leaf against R0.4's Foley, kept for the whole score
MIX_GAIN, ROOM_SEED = cue.MIX_GAIN, cue.ROOM_SEED  # one hall for the film, as in cue.py and climb.py
TARGET_LUFS, CEILING_DBTP = -18.0, -1.5  # one linear master gain: the quieter of the two
THUNDER = {"seconds": 7.0, "intensity": 0.6, "gain": 0.45, "pan": -0.35}
OUTRO = 3.0  # seconds: the picture ends on the receding planet; every stem eases to zero on the last frame
h = Fraction(1, 2)


# ---- the pack ----------------------------------------------------------------------------------------------------

def require(ok, why):
    if not ok:
        raise ValueError(why)


def director_samples(c):
    """A Director cue as the pack writes it: [sample] for a point, [start, stop) for a span."""
    points = c["points"]
    if c["kind"] in ("point", "event"):
        return [points[0]["cue_sample"]]
    last = points[-1]
    return [points[0]["cue_sample"], last.get("sample_end_exclusive", last.get("cue_sample"))]


def pack(root=ROOT):
    """Verify the Aether 0.8 first-mix pack under root and return its cues, spans, camera height and Motion cues."""
    root = Path(root)
    proof = root / PROOF
    require((proof / "sound.json").is_file() and (root / TIMELINE).is_file(),
            f"{root} has no {PROOF}/sound.json and {TIMELINE}: pass a checkout at or after {PIN['commit'][:7]}")
    require(checksum(proof / "sound.json") == PIN["sound.json"],
            "sound.json differs from the pinned Aether 0.8 handoff: recheck the cues and re-pin before rendering")
    if root.resolve() == ROOT:
        load_pack(proof)  # Integration's reader, against this checkout's Director timeline
    info = read(proof / "sound.json")
    cut = resolve(read(root / TIMELINE), source=TIMELINE.name)
    require(cut["revision"] == info["revision"] == PIN["revision"],
            f"Director revision {cut['revision']} does not match the pack {info['revision']}")
    for name, digest in info["sha256"].items():
        require(checksum(proof / name) == digest, f"{name} does not match sound.json")
    require((info["format"], info["fps"], info["sample_rate_hz"]) == ("lastdrop.sound.1", [24, 1], RATE),
            "unexpected pack format or clock")
    n = info["samples_per_channel"]
    require(n == cut["samples_per_channel"] == 60 * RATE, "the pack and Director disagree on duration")
    cues = info["cues"]
    for name, value in cues.items():
        require(name in cut["cues"] and director_samples(cut["cues"][name]) == value,
                f"cue {name} {value} does not match Director's export")
    t = info["thunder"]
    require(t["visible_flash"] is False and t["source"] == "discharge" and
            cues["thunder"][0] == cues["discharge"][0] + t["delay_samples"],
            "thunder must arrive exactly one fixed delay after the off-screen discharge")
    # Bindings this score relies on.
    require(cues["piano"] == cues["splash"] == cues["drop.contact"] == cues["ripple.first"],
            "Leaf's D, the splash and first contact must share one sample")
    require(cues["drop.impact"] != cues["piano"], "the centre crossing stays separate from the splash")
    require(all(cues[k] == [v] for k, v in climb.CUES.items()) and cues["orbital.silence"] == list(climb.SILENCE),
            "Ascent's storm, cloud, breakthrough, space, hush and reveal no longer match the pack")
    spans = {k: director_samples(cut["cues"][k]) for k in ("motion", "world", "atmosphere")}
    require(spans["motion"][1] == spans["world"][0] and spans["world"][1] == spans["atmosphere"][0],
            "renderer spans must meet at the joins")
    # Motion's checked trajectory drives the opening Foley, through Motion's own reader.
    motion = foley_cues(proof, foley.SECONDS)
    require((motion["release"], motion["contact"], motion["centre"]) ==
            (cues["leaf.release"][0], cues["drop.contact"][0], cues["drop.impact"][0]),
            "Motion's markers disagree with the pack")
    camera = json.loads(gzip.decompress((proof / "camera.json.gz").read_bytes()))
    path = camera["paths"]["camera"]
    require((camera["format"], camera["revision"], path["frame_id"], path["unit"]) ==
            ("aether.camera.1", PIN["revision"], CAMERA_FRAME, "m"), "unexpected camera export")
    iv = path["intervals"]
    knots = np.array([iv[0][2]] + [row[3] for row in iv])
    at = [RATE * Fraction(*iv[0][0])] + [RATE * Fraction(*row[1]) for row in iv]
    require(at[0] == 0 and at[-1] == n and all(b - a == RATE // 48 for a, b in pairwise(at)),
            "camera knots must cover the film every 1,000 samples")
    height = np.linalg.norm(knots, axis=1) - GROUND
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,width,height,r_frame_rate,nb_frames,duration", "-of", "json", str(proof / "flight.mp4")],
        capture_output=True, text=True, check=True).stdout)["streams"][0]
    require((probe["r_frame_rate"], int(probe["nb_frames"]), float(probe["duration"])) == ("24/1", 1440, 60.0),
            "the picture is not 1,440 frames at 24 fps")
    return {"root": root, "proof": proof, "info": info, "cues": {k: v[0] if len(v) == 1 else tuple(v) for k, v in cues.items()},
            "spans": spans, "samples": n, "motion": motion, "picture": proof / "flight.mp4", "picture_probe": probe,
            "height": np.interp(np.arange(n), [int(a) for a in at], height), "director_revision": cut["revision"]}


# ---- the score ---------------------------------------------------------------------------------------------------

def arrangements(p):
    """Leaf, River and Valley pinned to pack cues; Ascent is climb.py's, checked against the pack in pack()."""
    c, world = p["cues"], p["spans"]["world"][0]
    leaf = replace(cue.LEAF, tempo=Tempo(Fraction(72), At(c["piano"]), cue_beat=8))
    # The bead joins the river: running spiccato and piano drops under violins, the motif's first note on the join.
    river = Arrangement(
        "river", cue.MOTIF,
        Harmony(cue.D4, [(-6, 5, MAJ7), (-4, 9, MIN7), (-2, 7, SUS4), (-1, 7, DOM7), (0, 0, MAJOR), (2, 4, MINOR),
                         (4, 9, MINOR), (5, 5, MAJ7), (6, 2, MIN7), (7, 7, DOM7), (8, 0, MAJOR)], end=12),
        Tempo(Fraction(96), At(world), cue_beat=0),
        voices={"melody": Voice("vn1", 0.42, -0.12, 0.1, 0.7, 0.55, 6500, (0.6, 1, 0.85)),
                "run": Voice("cs1", 0.22, 0.3, 0.003, 0.25, 0.4, 3800),
                "drops": Voice("pn", 0.17, 0.45, 0.003, 1.4, 0.8, 7000),
                "air": Voice("vn2", 0.07, -0.4, 0.9, 1.0, 0.7, 7000, (0.4, 1, 0.8)),
                "pedal": Voice("ce1", 0.16, 0.0, 0.5, 1.2, 0.4, 2400, (0.6, 1, 0.9))},
        parts={"run": bass(h, 38), "drops": drops(h, 74, 86, 0.3), "air": pad(69, 86, 3), "pedal": bass(4, 38, ("root",))},
        phrasing={"melody": Phrasing(0.95, ((0, 0.85), (1, 1.0), (3, 0.9), (6, 0.95), (8, 0.9))),
                  "run": Phrasing(0.5, ((-6, 0.55), (-1, 0.8), (0, 0.9), (6, 1.0), (8, 0.85), (12, 0.6)), 1.2, 0.006, 0.15),
                  "drops": Phrasing(1.0, ((-6, 0.8), (8, 1.0), (12, 0.8)), 1.0, 0.015, 0.25),
                  "air": Phrasing(1.0, ((-6, 0.7), (6, 1.0), (12, 0.8)), 1.0, 0.02, 0.1),
                  "pedal": Phrasing(1.0, ((-6, 0.6), (8, 1.0), (12, 0.6)), 1.0, 0.0, 0.05)},
    )
    # Above the trees the motif slows to 60 bpm in the cellos. F sharp major turns its final D into B minor, the
    # chord Ascent's storm begins on.
    valley = Arrangement(
        "valley", cue.MOTIF,
        Harmony(cue.D4 - 12, [(-6, 9, MINOR), (-4, 5, MAJ7), (-2, 7, SUS4), (0, 0, MAJOR), (1, 5, MAJOR), (2, 7, MAJOR, 11),
                              (4, 9, MINOR), (5, 5, MAJ7), (6, 2, MIN7), (7, 4, MAJOR), (8, 9, MINOR)], end=9),
        Tempo(Fraction(60), At(c["storm"]), cue_beat=8),
        voices={"melody": Voice("ce3", 0.5, -0.05, 0.25, 1.0, 0.6, 4000, (0.6, 1, 0.85)),
                "harp": Voice("pn", 0.15, 0.3, 0.003, 1.2, 0.7, 5000),
                "air": Voice("vn2", 0.08, -0.35, 1.2, 1.4, 0.8, 7000, (0.3, 1, 0.8)),
                "low": Voice("ce1", 0.18, 0.1, 0.4, 1.3, 0.5, 2600, (0.6, 1, 0.9))},
        parts={"harp": broken(h, 50, 74, ("up", "updown")), "air": pad(69, 86, 3), "low": bass(2, 38, ("root", "octave"))},
        phrasing={"melody": Phrasing(1.0, ((0, 0.75), (1, 0.9), (3, 1.0), (5, 1.0), (7, 0.75), (8, 0.55))),
                  "harp": Phrasing(1.0, ((-6, 0.75), (0, 0.85), (4, 1.0), (7, 0.6), (8, 0.35)), 1.1, 0.01, 0.12),
                  "air": Phrasing(1.0, ((-6, 0.7), (3, 1.0), (7, 0.7), (8, 0.4)), 1.0, 0.02, 0.1),
                  "low": Phrasing(1.0, ((-6, 0.8), (4, 1.0), (8, 0.6)), 1.0, 0.015, 0.08)},
    )
    return {"leaf": leaf, "river": river, "valley": valley}


def ramp(n, m):
    """n gains of exactly 1 apart from a sine-squared rise over the first m, from exact zero."""
    g = np.ones(n)
    g[:m] = np.sin(0.5 * np.pi * np.arange(m) / m) ** 2
    return g


def smooth(x, a, b):
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def ambience(p, seed):
    """Four unlooped beds whose levels follow the camera's height above the ground: the brook below the leaf, the
    river that rises to meet the camera at the World join and recedes as it climbs, a breeze, and the high wind of
    the storm that thins out before space. Returns the stem and each bed's (gain curve, id)."""
    n, height = p["samples"], p["height"]
    lg = np.log10(np.maximum(height, 0.01))
    fade_in = ramp(n, round(1.5 * RATE))[:, None]  # in from the first frame, as R0.4; the hush ends it
    rng = lambda event: stream(seed, event, "ambience")
    river = flow(rng("water.river"), n / RATE, 0.85)
    far = smooth(lg, np.log10(3), np.log10(60))[:, None]  # above the trees only the low roar carries
    beds = {
        "water.near": (flow(rng("water.near"), n / RATE, 0.35),
                       0.07 * (1 - smooth(lg, np.log10(0.25), np.log10(1.2)))),
        "water.river": ((1 - far) * river + far * filt(river, 700), 0.085 * smooth(lg, np.log10(0.3), np.log10(0.556))
                        * np.minimum(1, (1.5 / np.maximum(height, 1e-3))) ** 0.8
                        * (1 - smooth(lg, np.log10(1350), np.log10(3550)))),  # lost in the cloud
        "air.breeze": (wind(rng("air.breeze"), n / RATE, 0.2), 0.05 * (1 - smooth(lg, 1.3, 2.6))),
        "air.high": (wind(rng("air.high"), n / RATE, 0.75), 0.11 * smooth(lg, 1.0, np.log10(1350))
                     * (1 - smooth(lg, np.log10(3550), np.log10(40000)))),
    }
    mixer = Mixer(n / RATE, RATE)
    out = mixer.bus()
    for x, g in beds.values():
        mixer.add(0, x * fade_in, g, send=0, bus=out)
    return out, {k: g for k, (_, g) in beds.items()}


def render(p, seed=1, instruments=cue.MUSIC / "instruments", only=None):
    """The four post-gain, pre-master stems, the bus, played rows and isolated parts. only=("ascent",) renders that
    score alone, for comparison with climb.py."""
    n, c = p["samples"], p["cues"]
    bank = cue.bank(instruments)
    mixers = [Mixer(n / RATE, RATE) for _ in range(len(climb.CONDUCTOR.silences) + 1)]
    rows, dropped = [], []
    for name, arr in arrangements(p).items():
        if only and name not in only:
            continue
        for note in arr.compose(seed):
            s = arr.tempo.at(note.beat).index(RATE)
            if s >= climb.SILENCE[0] - climb.FADE:
                raise ValueError(f"{name} note {note.id} would sound into the hush")
            rows += [(name, *r, arr.voices[note.role].key) for r in arr.perform([note], seed, mixers[0], bank)]
    if not only or "ascent" in only:
        played, dropped = climb.CONDUCTOR.conduct(climb.ASCENT, climb.ASCENT_MOODS, seed, mixers, bank)
        rows += [("ascent", *r[:6], r[7]) for r in played]
    hush = lambda parts: climb.CONDUCTOR.hush(parts)
    wet = [hall(m.send, stream(ROOM_SEED, "room.hall", "impulse"), RATE, length=2.6,
                bands=((118, 590, 2.4), (590, 4390, 2.0), (4390, 11500, 1.2))) for m in mixers]
    stems = {"music": MUSIC_GAIN * MIX_GAIN * hush([m.dry for m in mixers]),
             "reverb": MUSIC_GAIN * MIX_GAIN * 0.6 * hush(wet)}
    fx_parts = {}  # effects-stem events only: R0.4's own ambience beds are replaced by the film's
    if not only:
        # R0.4's opening Foley at its original gain, from Motion's checked trajectory, then the thunder.
        fx = foley.build(p["motion"], seed, tap=lambda e, a, pair: foley.PARAMS[e]["stem"] == "effects" and
                         fx_parts.__setitem__(e, (a, pair.copy())))
        mixer = Mixer(n / RATE, RATE)
        effects = mixer.bus()
        effects[:len(fx["effects"])] = fx["effects"]
        arrival = At(c["discharge"]) + Fraction(p["info"]["thunder"]["delay_samples"], RATE)  # the delay, once
        mixer.tap = lambda bus, a, pair, send: fx_parts.__setitem__("storm.thunder", (a, pair.copy()))
        t = THUNDER
        mixer.add(arrival, thunder(stream(seed, "storm.thunder", "foley"), t["seconds"], t["intensity"]), t["gain"],
                  t["pan"], send=0, bus=effects)
        amb, beds = ambience(p, seed)
        empty = np.zeros_like(amb)
        stems.update(effects=hush([effects, empty]), ambience=hush([amb, empty]))
    else:
        beds = {}
        stems.update(effects=np.zeros((n, 2)), ambience=np.zeros((n, 2)))
    outro = ramp(n, round(OUTRO * RATE) + 1)[::-1, None]  # sine-squared, exact zero on the last sample
    stems = {k: stems[k] * outro for k in studio.STEMS}
    return {"stems": stems, "bus": sum(stems.values()), "rows": rows, "dropped": dropped, "effects": fx_parts,
            "beds": beds, "samples_used": sorted(bank._cache)}


# ---- delivery ----------------------------------------------------------------------------------------------------

def sha(x):
    return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()


def db(v):
    return studio.db(v)


def rms_db(x):
    return db(np.sqrt(np.mean(np.square(x)))) if len(x) else None


def master_gain(bus, folder):
    """The single linear gain that brings the bus to TARGET_LUFS, or lower if that would exceed CEILING_DBTP, from
    a float32 probe so that nothing clips before it is measured."""
    probe = Path(folder) / "probe.wav"
    sf.write(probe, bus.astype(np.float32), RATE, subtype="FLOAT")
    m = studio.loudness(probe)
    probe.unlink()
    gain_db = min(TARGET_LUFS - m["lufs"], CEILING_DBTP - m["true_peak_dbtp"])
    return 10 ** (gain_db / 20), {"bus_lufs": m["lufs"], "bus_true_peak_dbtp": m["true_peak_dbtp"],
                                  "gain_db": round(gain_db, 4)}


def frames_md5(path):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "framemd5", "-"],
                         capture_output=True, check=True).stdout
    return hashlib.sha256(out).hexdigest()


def first_nonzero(x, start=0):
    hit = np.flatnonzero(np.any(x[start:] != 0, axis=1))
    return int(hit[0]) + start if len(hit) else None


def seam(x, at, width=RATE // 20):
    """Around a picture join: RMS of the 50 ms before and after, the largest sample step within 10 ms of the join
    against the largest step in the surrounding second, both in dBFS."""
    step = np.abs(np.diff(x, axis=0)).max(axis=1)
    near = step[at - 480:at + 480].max()
    around = step[at - RATE // 2:at + RATE // 2].max()
    return {"sample": at, "rms_50_ms_before_dbfs": rms_db(x[at - width:at]), "rms_50_ms_after_dbfs": rms_db(x[at:at + width]),
            "max_step_within_10_ms_dbfs": db(near), "max_step_within_500_ms_dbfs": db(around)}


def drift(master, decoded, windows):
    """Report observed offsets. A failed match leaves drift undetermined."""
    out = []
    for a in windows:
        w = slice(a, a + RATE)
        out.append({"start": a, **studio.match(master[w], decoded[w], limit=4096)})
    offsets = [r["offset"] for r in out if r["accepted"]]
    complete = len(offsets) == len(out) and len(out) >= 2
    return {"windows": out, "offsets": sorted(set(offsets)),
            "drift_samples": max(offsets) - min(offsets) if complete else None}


def hush_report(x, a, b, trim=1024):
    inside = x[a:b]
    return {"nonzero_frames": int(np.count_nonzero(np.any(inside != 0, axis=1))), "peak_dbfs": db(np.abs(inside).max()),
            "interior_trimmed_nonzero_frames": int(np.count_nonzero(np.any(x[a + trim:b - trim] != 0, axis=1)))}


def encode(folder, master, p):
    """AAC beside the 24-bit master, then the dubbed film: Aether's video stream copied, never re-encoded."""
    wav, m4a, mp4 = folder / "lastdrop-master.wav", folder / "lastdrop.m4a", folder / "lastdrop.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "160k", str(m4a)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-i", str(p["picture"]), "-i", str(m4a), "-map", "0:v:0",
                    "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(mp4)], check=True)
    decoded = {"m4a": studio.decode(m4a), "mp4": studio.decode(mp4)}
    a, b = p["cues"]["orbital.silence"]
    report = {"m4a": {"bytes": m4a.stat().st_size, **studio.check_file(m4a)},
              "mp4": {"bytes": mp4.stat().st_size, "picture_framemd5_sha256": frames_md5(mp4),
                      "source_picture_framemd5_sha256": frames_md5(p["picture"]), "audio": studio.check_file(mp4)}}
    report["mp4"]["picture_unchanged"] = (report["mp4"]["picture_framemd5_sha256"] ==
                                          report["mp4"]["source_picture_framemd5_sha256"])
    for name, x in decoded.items():
        report[name].update(decoded_frames=len(x), hush=hush_report(x, a, b),
                            sync=drift(master, x[:len(master)], [RATE // 2, 25 * RATE, 58 * RATE]))
    duration = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration",
                                          "-of", "json", str(mp4)], capture_output=True, text=True, check=True).stdout)
    report["mp4"]["stream_seconds"] = {s["codec_type"]: float(s["duration"]) for s in duration["streams"]}
    return report, decoded


def before(p, workdir):
    """What the repository could put on this picture before R1.0: R0.7 Studio A on the clay cues for [0, 16 s),
    nothing for the river and valley, and R0.6 Ascent from the storm. Same music and effects gains as R1.0."""
    export = Path(workdir) / "cinema"
    export.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-S", "run.py", "export", str(export)], cwd=HERE, check=True,
                   stdout=subprocess.DEVNULL)
    import studio as r07  # R0.7's example module, on the clay animatic's cues
    clay = r07.cues(export / "motion.json")
    opening = r07.render(clay, 1)
    start, splash = foley.render_parts(clay)[1]["bead.contact"]
    opening["splash"] = start + int(np.flatnonzero(np.any(splash != 0, axis=1))[0])
    x = np.zeros((p["samples"], 2))
    x[:len(opening["bus"])] = opening["bus"]
    ascent = climb.render(climb.ASCENT, climb.ASCENT_MOODS)["premaster"]
    x[climb.PICTURE[0]:] += MUSIC_GAIN * ascent
    return x, opening, ascent


def excerpt_picture(p, folder, a, b):
    out = folder / "picture.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-ss", str(a / RATE), "-t", str((b - a) / RATE),
                    "-i", str(p["picture"]), "-an", "-vf", "scale=480:-2", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "24", "-threads", "2", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def demonstrate(p, folder, master, gain, workdir):
    """The matched before/after: one shared picture excerpt across the splash, the end of every earlier score at
    16 s and the World join at 18 s, with both mixes through the same master gain."""
    old, opening, ascent = before(p, workdir)
    a, b = 9 * RATE, 21 * RATE
    shot = excerpt_picture(p, folder, a, b)
    edge = np.minimum(1, np.minimum(np.arange(b - a), np.arange(b - a)[::-1]) / (0.02 * RATE))[:, None]
    report = {"window_samples": [a, b], "picture_framemd5_sha256": frames_md5(shot)}
    for name, x in (("before", gain * old), ("after", master)):
        wav, mp4 = folder / f"production-{name}.wav", folder / f"production-{name}.mp4"
        write(wav, x[a:b] * edge, RATE)
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-i", str(shot), "-i", str(wav), "-map", "0:v:0",
                        "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                        str(mp4)], check=True)
        dec = studio.decode(mp4)
        report[name] = {"movie": mp4.name, "picture_framemd5_sha256": frames_md5(mp4), **studio.loudness(mp4),
                        "rms_9_to_16_s_dbfs": rms_db(x[a:16 * RATE]),
                        "rms_16_to_21_s_dbfs": rms_db(x[16 * RATE:b]),
                        "aac_rms_16_to_21_s_dbfs": rms_db(dec[(16 * RATE - a):]),
                        "nonzero_frames_16_to_21_s": int(np.count_nonzero(np.any(x[16 * RATE:b] != 0, axis=1)))}
        wav.unlink()
    shot.unlink()
    # Where each version puts the splash and the landing D, against the picture's first contact at frame 263.
    contact = p["cues"]["drop.contact"]
    report["before"].update(splash_first_nonzero=opening["splash"], landing_d_sample=cue.CONTACT.sample,
                            splash_minus_picture_contact=opening["splash"] - contact,
                            landing_d_minus_picture_contact=cue.CONTACT.sample - contact)
    report["after"].update(splash_first_nonzero=contact, landing_d_sample=contact)
    report["ascent_premaster_sha256"] = sha(ascent)
    report["r07_bus_sha256"] = sha(opening["bus"])
    return report


def cue_sheet(p, r, path):
    """Music rows schedule the final D. River binds its first melody note to the World join.
    See sync_report for that anchor. The frame and time columns describe each row's first sample.
    """
    c, fps = p["cues"], 24
    rows = []

    def row(kind, ident, title, scheduled, start, end, stem, binding, note, delay=0):
        rows.append({"type": kind, "id": ident, "title": title, "binding": binding, "scheduled_sample": scheduled,
                     "delay_samples": delay, "first_sample": start, "end_sample": end,
                     "frame": None if start is None else start * fps // RATE,
                     "seconds": None if start is None else f"{start / RATE:.6f}", "stem": stem, "notes": note})

    titles = {"leaf": ("M1", "Leaf", "piano, harp-piano, violas, cello; 72 bpm; final D on the splash"),
              "river": ("M2", "River", "violins over spiccato celli and piano drops; 96 bpm; motif enters on the join"),
              "valley": ("M3", "Valley", "cellos over piano, high violins, low cello; 60 bpm; F sharp to B minor"),
              "ascent": ("M4", "Ascent", "R0.6 Ascent, seed 1: storm pulse, trombones, horn, hush, final D on the limb")}
    for name, (ident, title, note) in titles.items():
        played = [x for x in r["rows"] if x[0] == name]
        start = min(x[3] for x in played)
        end = max(x[3] + x[4] for x in played)
        final = max((x for x in played if x[2] == "melody"), key=lambda x: x[3])
        binding = {"leaf": "piano", "river": "world (span start)", "valley": "storm", "ascent": "reveal"}[name]
        row("music", ident, title, final[3], start, end, "music, reverb", binding,
            f"{note}; melody final D at {final[3]}; {len(played)} notes")
    for event, (a, pair) in sorted(r["effects"].items(), key=lambda kv: kv[1][0]):
        hit = np.flatnonzero(np.any(pair != 0, axis=1))
        start = a + int(hit[0]) if len(hit) else None
        binding = {"leaf.slide": "slide", "leaf.release": "leaf.release", "bead.fall": "fall", "bead.contact": "splash",
                   "storm.thunder": "thunder"}.get(event, "")
        scheduled = {"storm.thunder": c["discharge"]}.get(event, a)
        delay = p["info"]["thunder"]["delay_samples"] if event == "storm.thunder" else 0
        row("effect", event, event, scheduled, start, a + len(pair), "effects", binding,
            "Motion trajectory speed" if event in ("leaf.slide", "bead.fall") else
            "off-screen discharge, fixed editorial delay applied once, no visible flash" if delay else "", delay)
    for bed, g in r["beds"].items():
        on = np.flatnonzero(g > 0)
        row("ambience", bed, bed, 0, int(on[0]), int(on[-1]) + 1, "ambience", "camera height",
            f"peak gain {g.max():.4f} at {int(g.argmax()) / RATE:.2f} s")
    row("marker", "drop.impact", "centre crossing", c["drop.impact"], c["drop.impact"], None, "", "drop.impact",
        "separate from the splash; nothing scheduled here")
    a, b = c["orbital.silence"]
    row("silence", "orbital.silence", "hush", a, a, b, "all", "orbital.silence",
        f"exact zero in every stem; music fades over the {climb.FADE} samples before")
    row("marker", "reveal", "limb reveal", c["reveal"], c["reveal"], None, "music, reverb", "reveal",
        "horn and trombones take the final D")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def credits(r):
    manifest = json.loads((cue.MUSIC / "samples.json").read_text())
    files = {Path(e["path"]).stem: e for e in manifest["files"]}
    return {"instruments": {"source": manifest["source"], "revision": manifest["revision"], "license": manifest["license"],
                            "files": [{"path": files[s]["path"], "sha256": files[s]["sha256"]} for s in r["samples_used"]]},
            "procedural": "Foley, ambience, thunder and the hall response are synthesized by Resonance; no recordings",
            "picture": f"Aether 0.8 integration film, #21 at {PIN['commit']}, copied without re-encoding"}


def prove(root, out, instruments, workdir, demo=True):
    p = pack(root)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    report = {"pack": {"commit": PIN["commit"], "revision": p["director_revision"], "sound.json": PIN["sound.json"],
                       "files": p["info"]["sha256"], "cues": {k: v if isinstance(v, int) else list(v) for k, v in p["cues"].items()},
                       "spans": p["spans"], "picture": {k: p["picture_probe"][k] for k in ("codec_name", "width", "height",
                                                                                          "r_frame_rate", "nb_frames")}}}
    r = render(p, 1, instruments)
    again = render(p, 1, instruments)
    stems, bus = r["stems"], r["bus"]
    report["repeat_identical"] = all(sha(stems[k]) == sha(again["stems"][k]) for k in stems)
    report["stem_sha256_float64"] = {k: sha(v) for k, v in stems.items()}
    # Stems: float32 files that sum to the float64 bus.
    stem_dir = out / "stems"
    report["stems"] = studio.export(stem_dir, stems, bus, RATE, "lastdrop")
    report["stems"]["files"] = {k: Path(v).name for k, v in report["stems"]["files"].items()}
    report["stem_checks"] = {k: studio.check(v) for k, v in stems.items()}
    files = {k: stem_dir / f"lastdrop-{k}.wav" for k in studio.STEMS}
    report["stem_remix_vs_bus_max_abs"] = float(np.abs(studio.remix(files) - bus).max())
    # Master: one scalar gain, written as full-width 24-bit PCM and checked at that precision.
    gain, report["master_gain"] = master_gain(bus, out)
    master = gain * bus
    wav = out / "lastdrop-master.wav"
    write(wav, master, RATE)
    digest, frames = pcm_sha256(wav)
    pcm = sf.read(wav, dtype="float64")[0]
    # File hashes identify this build's files. libsndfile stamps float WAVs with a PEAK chunk time, so compare
    # rebuilds by their audio.
    report["stems"]["file_sha256"] = {f.name: checksum(f) for f in sorted(stem_dir.glob("*.wav"))}
    report["stems"]["audio_sha256"] = {f.name: sha(sf.read(f, dtype="float64")[0]) for f in sorted(stem_dir.glob("*.wav"))}
    report["master"] = {"file": wav.name, "file_sha256": checksum(wav), "pcm_sha256": digest, "frames": frames,
                        **studio.check_file(wav, pcm_bits=24),
                        "wav_format": studio.wav_format(wav)}
    c = p["cues"]
    a, b = c["orbital.silence"]
    report["sync"] = sync_report(p, r)
    report["hush"] = {"stems": {k: hush_report(v, a, b) for k, v in stems.items()}, "master_pcm24": hush_report(pcm, a, b),
                      "first_audible_after": first_nonzero(pcm, b)}
    report["joins"] = {name: seam(pcm, p["spans"][name][0]) for name in ("world", "atmosphere")}
    report["sections"] = {name: {"samples": [s, e], "master_rms_dbfs": rms_db(pcm[s:e]),
                                 "stems_rms_dbfs": {k: rms_db(v[s:e] * gain) for k, v in stems.items()}}
                          for name, s, e in (("leaf", 0, c["piano"]), ("water", c["piano"], p["spans"]["world"][0]),
                                             ("river", p["spans"]["world"][0], 25 * RATE), ("valley", 25 * RATE, c["storm"]),
                                             ("storm", c["storm"], c["breakthrough"]), ("high", c["breakthrough"], c["space"]),
                                             ("space", c["space"], a), ("reveal", c["reveal"], p["samples"]))}
    # Ascent here is R0.6's: rendered alone it matches climb.py's pre-master within roundoff.
    alone = render(p, 1, instruments, only=("ascent",))
    ref = climb.render(climb.ASCENT, climb.ASCENT_MOODS)["premaster"]
    end = p["samples"] - round(OUTRO * RATE) - 1  # before the film's closing fade
    mine = (alone["stems"]["music"] + alone["stems"]["reverb"])[climb.PICTURE[0]:end] / MUSIC_GAIN
    report["ascent_vs_r06"] = {"r06_premaster_sha256": sha(ref), "compared_samples": [climb.PICTURE[0], end],
                               "max_abs_difference": float(np.abs(mine - ref[:end - climb.PICTURE[0]]).max())}
    with tempfile.TemporaryDirectory(dir=workdir) as scratch:
        report["delivery"], decoded = encode(out, master, p)
        if demo:
            report["demonstration"] = demonstrate(p, out, master, gain, scratch)
    # An unrelated clip must not produce a synchronization offset.
    report["unrelated_match"] = studio.match(master[30 * RATE:31 * RATE], decoded["m4a"][5 * RATE:6 * RATE])
    report["cue_sheet"] = cue_sheet(p, r, out / "production-cues.csv")
    spectrum = "showspectrumpic=s=1800x400:legend=1:scale=log:fscale=log:start=20:stop=16000,scale=1400:-1"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-lavfi", spectrum, "-q:v", "4",
                    str(out / "production-spectrum.jpg")], check=True)
    report["credits"] = credits(r)
    with open(out / "production-notes.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["score", "id", "role", "start_sample", "samples", "midi", "velocity", "instrument"])
        w.writerows(r["rows"])
    return report


def sync_report(p, r):
    """Where each bound cue landed in the stems."""
    c, fx = p["cues"], r["effects"]
    first = lambda e: fx[e][0] + int(np.flatnonzero(np.any(fx[e][1] != 0, axis=1))[0])
    melody = {name: max((x for x in r["rows"] if x[0] == name and x[2] == "melody"), key=lambda x: x[3])[3]
              for name in ("leaf", "river", "valley", "ascent")}
    first_melody = {name: min(x[3] for x in r["rows"] if x[0] == name and x[2] == "melody") for name in melody}
    return {"splash_first_nonzero": first("bead.contact"), "piano_final_d": melody["leaf"],
            "splash_and_d_together": first("bead.contact") == melody["leaf"] == c["piano"],
            "centre_has_no_event": all(x[3] != c["drop.impact"] for x in r["rows"]) and
            all(a != c["drop.impact"] for a, _ in fx.values()),
            "river_first_melody_note": first_melody["river"], "world_join": p["spans"]["world"][0],
            "valley_final_d": melody["valley"], "storm": c["storm"],
            "thunder": {"scheduled": c["discharge"], "delay_samples": p["info"]["thunder"]["delay_samples"],
                        "mixed_at": fx["storm.thunder"][0], "first_nonzero": first("storm.thunder"),
                        "pack_arrival": c["thunder"],
                        "delay_applied_twice_would_be": c["discharge"] + 2 * p["info"]["thunder"]["delay_samples"]},
            "ascent_final_d": melody["ascent"], "reveal": c["reveal"],
            "leaf_release_first_nonzero": first("leaf.release"), "release": c["leaf.release"]}


def remix(folder, gains_db, root=ROOT, name="remix"):
    """Rebuild the master, AAC and dubbed film from a proof folder's four stem WAVs with per-stem gains in dB, at
    the proof's own master gain. No synthesis and no instruments. The master is one linear gain, so frames where
    no edited stem sounds are bit-identical to the unedited remix. Nothing is written unless the folder's report
    names this pack and revision, its stems and reference master match their recorded hashes, and the stems at unity
    rebuild that master within one 24-bit step once both are quantized by the same PCM_24 writer. Require the
    published master and stem samples, then check the edited WAV against the true-peak ceiling before publication."""
    folder, start = Path(folder), time_now()
    if unknown := set(gains_db) - set(studio.STEMS):
        raise ValueError(f"unknown stems {sorted(unknown)}")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v) for v in gains_db.values()):
        raise ValueError("stem gains must be finite numbers of dB")
    p = pack(root)
    report = json.loads((folder / "production-report.json").read_text())
    source = report.get("pack", {})
    require((source.get("sound.json"), source.get("revision"), source.get("commit")) ==
            (PIN["sound.json"], p["director_revision"], PIN["commit"]),
            "production-report.json was made from another pack or revision: render a new proof")
    files = {k: folder / "stems" / f"lastdrop-{k}.wav" for k in studio.STEMS}
    for path in files.values():
        require(checksum(path) == report["stems"]["file_sha256"][path.name], f"{path.name} differs from its proof")
    reference = folder / "lastdrop-master.wav"
    require(checksum(reference) == report["master"]["file_sha256"] and
            pcm_sha256(reference)[0] == report["master"]["pcm_sha256"], "the reference master differs from its proof")
    gain_db = report["master_gain"]["gain_db"]
    require(isinstance(gain_db, (int, float)) and np.isfinite(gain_db), "the proof's master gain is not finite")
    gain = 10 ** (gain_db / 20)
    # The master was quantized from the float64 bus; the stems carry float32 rounding. Quantize the unity remix
    # with the same writer and compare signed 24-bit codes, so neither rounding is mistaken for another mix.
    ref = sf.read(reference, dtype="int32")[0] >> 8
    with tempfile.TemporaryDirectory(dir=folder) as d:
        write(Path(d) / "unity.wav", gain * studio.remix(files), RATE)
        base = sf.read(Path(d) / "unity.wav", dtype="int32")[0] >> 8
    require(base.shape == ref.shape and np.abs(base - ref).max() <= 1,
            "the stems at unity do not rebuild the reference master")
    # The writable export and its hashes can change together. Compare the actual
    # samples with the repository proof, independently of WAV creation times.
    require(report["master"]["pcm_sha256"] == REFERENCE["master"]["pcm_sha256"],
            "master differs from the published soundtrack")
    for path in files.values():
        samples, rate = sf.read(path, dtype="float64")
        require(rate == RATE and sha(samples) == REFERENCE["stems"]["audio_sha256"][path.name],
                f"{path.name} audio differs from the published stem")
    x = gain * studio.remix(files, {k: 10 ** (v / 20) for k, v in gains_db.items()})
    require(np.abs(x).max() < 1, "the edit reaches full scale: lower a stem")
    wav = folder / f"lastdrop-{name}.wav"
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        candidate = Path(scratch) / wav.name
        write(candidate, x, RATE)
        measures = studio.check_file(candidate, pcm_bits=24)
        peak = measures["true_peak_dbtp"]
        require(peak is not None and peak <= CEILING_DBTP,
                f"remix true peak {peak} dBTP exceeds {CEILING_DBTP} dBTP or is unavailable")
        candidate.replace(wav)
    m4a, mp4 = wav.with_suffix(".m4a"), wav.with_suffix(".mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "160k", str(m4a)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", "-i", str(p["picture"]), "-i", str(m4a), "-map", "0:v:0",
                    "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(mp4)], check=True)
    seconds = round(time_now() - start, 2)
    pcm = sf.read(wav, dtype="int32")[0] >> 8
    moved = np.flatnonzero(np.any(pcm != base, axis=1))
    return {"gains_db": gains_db, "file": wav.name, "pcm_sha256": pcm_sha256(wav)[0], "seconds_to_movie": seconds,
            "changed_frames_vs_unity": [int(moved[0]), int(moved[-1])] if len(moved) else None,
            "unity_vs_master_max_lsb": int(np.abs(base - ref).max()),
            "unity_vs_master_differing_samples": int(np.count_nonzero(base != ref)), **measures,
            "movie": mp4.name, "picture_unchanged": frames_md5(mp4) == frames_md5(p["picture"])}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pack", type=Path, default=ROOT,
                    help="checkout holding director/lastdrop.json and examples/integration/proof (default: this one)")
    ap.add_argument("--instruments", type=Path, default=cue.MUSIC / "instruments")
    ap.add_argument("--out", type=Path, help="stems, master, AAC, dubbed film and proof clips")
    ap.add_argument("--check", action="store_true", help="verify the pack and print its cues, without rendering")
    ap.add_argument("--no-demo", action="store_true", help="skip the before/after excerpt and its clay export")
    ap.add_argument("--remix", type=Path, metavar="OUT", help="rebuild OUT's master and film from its stems alone")
    ap.add_argument("--gain", action="append", default=[], metavar="STEM=DB", help="with --remix, e.g. effects=+3")
    args = ap.parse_args()
    try:
        if args.check:
            p = pack(args.pack)
            print(json.dumps({"revision": p["director_revision"], "cues": p["cues"], "spans": p["spans"]}, indent=1))
            return
        if args.remix:
            if any("=" not in g for g in args.gain):
                ap.error("--gain takes STEM=DB")
            gains = {k: float(v) for k, v in (g.split("=", 1) for g in args.gain)}
            if len(gains) != len(args.gain):
                ap.error("specify each stem gain only once")
            print(json.dumps(remix(args.remix, gains, args.pack), indent=1, allow_nan=False))
            return
    except ValueError as error:
        ap.error(str(error))
    if not args.out:
        ap.error("--out is required to render")
    work = args.out / "work"
    work.mkdir(parents=True, exist_ok=True)
    report = prove(args.pack, args.out, args.instruments, work, demo=not args.no_demo)
    (args.out / "production-report.json").write_text(json.dumps(report, indent=1, allow_nan=False) + "\n")
    print(json.dumps({k: report[k] for k in ("sync", "joins", "master_gain")}, indent=1))


if __name__ == "__main__":
    main()
