"""Opt-in cartoon shots. See director/cartoon.md.

A project with "cartoon": 1 references versioned cast, set, prop and dialogue items in a small Library folder,
pins every byte it reads in a lock and prepares a renderer-neutral picture. Any backend evaluates that picture
at an absolute source frame. The synthetic renderer here draws it as opaque RGBA8 for the existing encoder.

    python -m director.cartoon render PICTURE.json WIDTH HEIGHT FIRST END   raw RGBA8 frames to stdout
    python -m director.cartoon pose PICTURE.json FRAME                      layers, prop owners and camera
    python -m director.cartoon restore LIBRARY PROJECT.json DEST            copy exactly the pinned files
"""

from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import wave

from .connected import name, order
from .revision import canonical, digest
from .timeline import positive, unique_object

FORMAT = 1
KINDS = {"cast": "rig", "sets": "set", "props": "prop", "dialogue": "dialogue"}
BLENDED = ("angle", "x", "y")  # linear between keys; z and drawing step
GENERATORS = {"impact", "rustle", "flow", "wind", "rain"}  # resonance.foley calls a cartoon may schedule
MUSIC = {"tune"}  # resonance.tune calls: a self-contained pitched instrument, on the music stem by default
STEMS = ("effects", "music", "ambience")  # Foley stems; dialogue has its own
CLIPS = {}  # sha256 -> verified WAV bytes, filled by prepare, read by preview.score


def pan(value, label):
    if not -1 <= finite(value, label) <= 1:
        raise ValueError(f"{label}: pan must lie in [-1, 1]")
    return value


def foley_args(generator, args, label):
    """Refuse argument names the generator does not take, when Resonance is importable (always in preview)."""
    if generator in {"flow", "wind", "rain", "tune"} and "seconds" not in args:
        raise ValueError(f"{label}: {generator} requires seconds")
    if generator == "tune" and "notes" not in args:
        raise ValueError(f"{label}: tune requires notes")
    try:
        from inspect import signature
        from resonance import foley, tune
    except ImportError:
        return
    module = tune if generator in MUSIC else foley
    allowed = set(signature(getattr(module, generator)).parameters) - {"rng", "rate"}
    if set(args) - allowed:
        raise ValueError(f"{label}: {generator} takes no {sorted(set(args) - allowed)}")
    if generator == "tune":
        try:
            tune.check(args["seconds"], args["notes"], args.get("instrument", "mallet"))
        except ValueError as e:
            raise ValueError(f"{label}: {e}") from None


def keys(obj, required, optional=(), label="object"):
    if not isinstance(obj, dict):
        raise ValueError(f"{label}: expected an object")
    missing, extra = set(required) - obj.keys(), obj.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"{label}: missing fields {sorted(missing)}, unexpected fields {sorted(extra)}")
    return obj


def finite(value, label):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{label}: expected a finite number")
    return value


def point(value, label):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{label}: expected [x, y]")
    return [finite(v, label) for v in value]


def parallax_strength(value, label):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError(f"{label}: expected a strength in [0, 1]")
    return value


def parallax_zoom(value, label):
    if type(value) not in (int, float) or not 0.01 <= value <= 100:
        raise ValueError(f"{label}: expected a parallax zoom in [0.01, 100]")
    return value


def color(value, label):
    if not isinstance(value, str) or not re.fullmatch("#[0-9a-f]{6}([0-9a-f]{2})?", value):
        raise ValueError(f"{label}: expected #rrggbb or #rrggbbaa")
    return value


def parse(data, label):
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_constant=lambda c: finite(float(c), label))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{label}: {e}") from None
    if not isinstance(value, dict):
        raise ValueError(f"{label}: expected a JSON object")
    return value


# Affine transforms are [a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f (canvas units, y down).
def mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return [a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f]


def inverse(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    if not det:
        raise ValueError("singular transform")
    return [d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det]


def joint(at, angle, x, y):
    """Translate to the joint (pivot) in the parent's units, then rotate by angle degrees, clockwise on screen."""
    r = math.radians(angle)
    return [math.cos(r), math.sin(r), -math.sin(r), math.cos(r), at[0] + x, at[1] + y]


class Library:
    """A cartoon Library folder. Every file read is hashed; with a lock, any difference is refused."""

    def __init__(self, root, lock=None):
        self.root = Path(root).resolve()
        self.pins = None
        if lock is not None:
            keys(lock, {"cartoon_lock", "files", "digest"}, label="library lock")
            if type(lock["cartoon_lock"]) is not int or lock["cartoon_lock"] != FORMAT or not isinstance(lock["files"], dict):
                raise ValueError("unknown cartoon lock")
            if digest(lock["files"]) != lock["digest"]:
                raise ValueError("library lock digest does not match its files (tampered pin)")
            self.pins = lock["files"]
        self.files = {}
        meta = parse(self.read("library.json"), "library.json")
        keys(meta, {"cartoon_library", "title", "rights"}, label="library.json")
        if type(meta["cartoon_library"]) is not int or meta["cartoon_library"] != FORMAT:
            raise ValueError(f"{root} is not a version {FORMAT} cartoon Library")

    def read(self, rel):
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts or not rel or rel != path.as_posix():
            raise ValueError(f"unsafe library path {rel!r}")
        file = self.root / path
        if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(self.root):
            raise ValueError(f"missing library file {rel}")
        data = file.read_bytes()
        h = sha256(data).hexdigest()
        if self.pins is not None and self.pins.get(rel) != h:
            raise ValueError(f"{rel} does not match the project's pin (tampered or stale lock)")
        self.files[rel] = h
        return data

    def lock(self):
        if self.pins is not None and set(self.pins) != set(self.files):
            raise ValueError(f"lock pins unused files {sorted(set(self.pins) - set(self.files))}")
        files = dict(sorted(self.files.items()))
        return dict(cartoon_lock=FORMAT, files=files, digest=digest(files))


def item_path(ref):
    m = re.fullmatch(r"(cast|sets|props|dialogue)/([a-z][a-z0-9_]*)@([1-9][0-9]*)", ref if isinstance(ref, str) else "")
    if not m:
        raise ValueError(f"invalid library reference {ref!r}; expected kind/name@version")
    return m[1], f"{m[1]}/{m[2]}/{m[3]}.json"


def shapes(value, label):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label}: expected a nonempty list of shapes")
    for i, s in enumerate(value):
        where = f"{label}[{i}]"
        if not isinstance(s, dict):
            raise ValueError(f"{where}: expected a shape object")
        if "ellipse" in s:
            keys(s, {"ellipse", "fill"}, label=where)
            if not isinstance(s["ellipse"], list) or len(s["ellipse"]) != 4:
                raise ValueError(f"{where}: expected ellipse [cx, cy, rx, ry]")
            cx, cy, rx, ry = (finite(v, where) for v in s["ellipse"])
            if rx <= 0 or ry <= 0:
                raise ValueError(f"{where}: radii must be positive")
        else:
            keys(s, {"poly", "fill"}, label=where)
            if not isinstance(s["poly"], list) or len(s["poly"]) < 3:
                raise ValueError(f"{where}: expected at least three points")
            for p in s["poly"]:
                point(p, where)
        color(s["fill"], where)
    return value


def figure(item, label):
    """Check a rig, set or prop: drawings, a single-rooted part tree, sockets and named poses."""
    kind = item["kind"]
    keys(item, {"kind", "rights", "drawings", "parts", "sockets"} | ({"poses"} if kind == "rig" else set()), label=label)
    keys(item["rights"], {"license", "author", "note"}, label=f"{label} rights")
    drawings = {name(k): shapes(v, f"{label} drawing {k}") for k, v in item["drawings"].items()}
    parts = item["parts"]
    if not isinstance(parts, dict) or not parts:
        raise ValueError(f"{label}: expected parts")

    def drawn(value, where):
        if value is not None and value not in drawings:
            raise ValueError(f"{where}: missing drawing {value!r}")
        return value

    optional = {"depth"} if kind in ("set", "prop") else set()
    for k, p in parts.items():
        keys(p, {"parent", "at", "z", "drawing"}, optional, label=f"{label} part {name(k)}")
        point(p["at"], f"{label} part {k}")
        finite(p["z"], f"{label} part {k} z")
        if "depth" in p and (type(p["depth"]) not in (int, float) or not 0 <= p["depth"] <= 1):
            raise ValueError(f"{label} part {k} depth: expected 0 (far) to 1 (near)")
        drawn(p["drawing"], f"{label} part {k}")
        if p["parent"] is not None and p["parent"] not in parts:
            raise ValueError(f"{label} part {k}: unknown joint {p['parent']!r}")
    try:
        order({k: [p["parent"]] if p["parent"] else [] for k, p in parts.items()})
    except ValueError as e:
        raise ValueError(f"{label}: cyclic parents ({e})") from None
    roots = [k for k, p in parts.items() if p["parent"] is None]
    if len(roots) != 1:
        raise ValueError(f"{label}: expected one root part, got {roots}")
    for k, s in item["sockets"].items():
        keys(s, {"part", "at"}, label=f"{label} socket {name(k)}")
        if s["part"] not in parts:
            raise ValueError(f"{label} socket {k}: unknown joint {s['part']!r}")
        point(s["at"], f"{label} socket {k}")
    for k, pose in item.get("poses", {}).items():
        motion(pose, parts, drawn, f"{label} pose {name(k)}")
    return item


def motion(spec, parts, drawn, label):
    """Validate joint channel values and stepped drawings against a part tree."""
    keys(spec, (), {"joints", "drawings"}, label=label)
    for part, channels in spec.get("joints", {}).items():
        if part not in parts:
            raise ValueError(f"{label}: unknown joint {part!r}")
        keys(channels, (), {"angle", "x", "y", "z"}, label=f"{label} {part}")
        for c, v in channels.items():
            finite(v, f"{label} {part}.{c}")
    for part, drawing in spec.get("drawings", {}).items():
        if part not in parts:
            raise ValueError(f"{label}: unknown joint {part!r}")
        drawn(drawing, f"{label} {part}")


def clip(data, label):
    """WAV header facts from bytes: 16-bit PCM, mono or stereo."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            facts = dict(channels=w.getnchannels(), width=w.getsampwidth(), rate=w.getframerate(), samples=w.getnframes())
            pcm = w.readframes(facts["samples"])
    except (wave.Error, EOFError) as e:
        raise ValueError(f"{label}: unreadable WAV ({e})") from None
    if facts["width"] != 2 or facts["channels"] not in (1, 2) or not facts["samples"]:
        raise ValueError(f"{label}: expected nonempty 16-bit mono or stereo PCM")
    if len(pcm) != facts["samples"] * 2 * facts["channels"]:
        raise ValueError(f"{label}: truncated WAV, header promises {facts['samples']} samples")
    return facts


def resolve(root, project, pinned=True):
    """Read every referenced item through the lock. Returns (items, library)."""
    lock = project.get("library")
    if pinned and lock is None:
        raise ValueError("cartoon project has no library lock; run --lock first")
    lib = Library(root, lock if pinned else None)
    items = {}
    for iid, ref in project["refs"].items():
        kind, rel = item_path(ref)
        item = parse(lib.read(rel), rel)
        if item.get("kind") != KINDS[kind]:
            raise ValueError(f"{rel}: expected kind {KINDS[kind]!r}")
        if kind == "dialogue":
            # F0 lines carry hand-authored frame cues ("mouth"); F3 lines carry generated sample cues ("lipsync").
            timing = "lipsync" if "lipsync" in item else "mouth"
            keys(item, {"kind", "rights", "speaker", "script", "audio", "audio_sha256", timing}, label=rel)
            keys(item["rights"], {"license", "author", "note"}, label=f"{rel} rights")
            audio = f"{Path(rel).parent.as_posix()}/{item['audio']}"
            data = lib.read(audio)
            if sha256(data).hexdigest() != item["audio_sha256"]:
                raise ValueError(f"{audio} does not match its recorded clip hash")
            item = dict(item, facts=clip(data, audio), sha256=item["audio_sha256"], data=data)
            if timing == "lipsync":
                from . import speech
                keys(item["lipsync"], {"generator", "version", "recognizer", "cues"}, label=f"{rel} lipsync")
                if (item["lipsync"]["generator"] != "rhubarb" or item["lipsync"]["version"] != speech.RHUBARB["version"]
                        or item["lipsync"]["recognizer"] not in speech.RECOGNIZERS):
                    raise ValueError(f"{rel}: unknown lipsync generator, version or recognizer")
                speech.checked(item["lipsync"]["cues"], item["facts"]["samples"], f"{rel} lipsync cues")
        else:
            figure(item, rel)
        items[name(iid)] = dict(item, ref=ref)
    return items, lib


def prepare(root, project, width, height, pinned=True):
    """Validate a cartoon project and prepare its picture, sound plan and schedule before any rendering."""
    keys(project, {"cartoon", "title", "fps", "sample_rate", "duration_s", "time_unit", "canvas", "refs", "props",
                   "cues", "camera", "actions", "attachments", "dialogue", "sounds"},
         {"library", "description", "mouth_overrides", "staging", "focus", "atmosphere"},
         label="cartoon project")
    if type(project["cartoon"]) is not int or project["cartoon"] != FORMAT or project["time_unit"] != "source_frame":
        raise ValueError(f"expected cartoon {FORMAT} with time_unit source_frame")
    fps, rate = project["fps"], project["sample_rate"]
    seconds = project["duration_s"]
    if not positive(fps) or not positive(rate) or rate % fps or not positive(seconds):
        raise ValueError("expected integer fps, sample rate and seconds with whole samples per frame")
    frames, step = fps * seconds, rate // fps
    canvas = keys(project["canvas"], {"width", "height", "background"}, label="canvas")
    if not positive(canvas["width"]) or not positive(canvas["height"]):
        raise ValueError("canvas: expected positive integer width and height")
    color(canvas["background"], "canvas background")
    if width * canvas["height"] != height * canvas["width"]:
        raise ValueError(f"{width}x{height} output does not match the {canvas['width']}:{canvas['height']} canvas; "
                         f"use --aspect {canvas['width']}:{canvas['height']}")
    items, lib = resolve(root, project, pinned)
    figures = {k: v for k, v in items.items() if v["kind"] != "dialogue"}

    cues = {}
    for k, v in project["cues"].items():
        if type(v) is not int or not 0 <= v < frames:
            raise ValueError(f"cue {name(k)} must be a source frame in [0, {frames})")
        cues[k] = v

    def when(spec, label):
        if "after" in spec:
            if spec["after"] not in cues or type(spec.get("offset_frames")) is not int:
                raise ValueError(f"{label}: expected a known cue and integer offset_frames")
            f = cues[spec["after"]] + spec["offset_frames"]
        else:
            f = spec["at"]
            f = cues.get(f, f) if isinstance(f, str) else f
        if type(f) is not int or not 0 <= f < frames:
            raise ValueError(f"{label}: frame {f!r} lies outside [0, {frames})")
        return f

    def socket(ref, label):
        iid, _, key = ref.partition(".") if isinstance(ref, str) else ("", "", "")
        if iid not in figures or figures[iid]["kind"] == "prop" or key not in figures[iid]["sockets"]:
            raise ValueError(f"{label}: unknown joint or socket {ref!r}")
        return ref

    camera = []
    for i, c in enumerate(project["camera"]):
        label = f"camera[{i}]"
        keys(c, {"at", "center", "zoom"}, {"parallax"}, label=label)
        zoom = finite(c["zoom"], f"{label} zoom")
        if zoom <= 0:
            raise ValueError(f"{label}: zoom must be positive")
        keyframe = dict(at=when(c, label), center=point(c["center"], f"{label} center"), zoom=zoom)
        if "parallax" in c:
            anchor = keys(c["parallax"], {"center", "zoom", "strength"}, label=f"{label} parallax")
            strength = parallax_strength(anchor["strength"], f"{label} parallax strength")
            center = point(anchor["center"], f"{label} parallax center")
            anchor_zoom = parallax_zoom(anchor["zoom"], f"{label} parallax anchor zoom")
            parallax_zoom(zoom, f"{label} zoom")
            if strength:
                keyframe["parallax"] = dict(center=center, zoom=anchor_zoom, strength=strength)
        camera.append(keyframe)
    if not camera or camera[0]["at"] != 0 or any(a["at"] >= b["at"] for a, b in zip(camera, camera[1:])):
        raise ValueError("camera keys must start at frame 0 and increase")

    focus = []
    focus_rows = project.get("focus", [])
    if not isinstance(focus_rows, list):
        raise ValueError("focus: expected a list")
    for i, row in enumerate(focus_rows):
        label = f"focus[{i}]"
        keys(row, {"at", "depth", "radius"}, label=label)
        at = when(row, label)
        depth = parallax_strength(row["depth"], f"{label} depth")
        radius = finite(row["radius"], f"{label} radius")
        if not 0 <= radius <= 12:
            raise ValueError(f"{label} radius: expected [0, 12] stage units")
        if focus and at <= focus[-1][0]:
            raise ValueError("focus keys must increase")
        focus.append([at, dict(depth=depth, radius=radius)])

    atmosphere = None
    if "atmosphere" in project:
        atmosphere = keys(project["atmosphere"], {"color", "strength"}, label="atmosphere")
        haze = color(atmosphere["color"], "atmosphere color")
        if len(haze) != 7:
            raise ValueError("atmosphere color: expected opaque #rrggbb")
        parallax_strength(atmosphere["strength"], "atmosphere strength")

    # Pose tracks: absolute keys per part channel. Same-frame keys on one channel are ambiguous.
    tracks = {}

    def key(track, channel, at, value, blend, label):
        rows = tracks.setdefault(track, {}).setdefault(channel, [])
        if any(r[0] == at for r in rows):
            raise ValueError(f"{label}: two keys for {track}.{channel} at frame {at}")
        rows.append([at, value] if channel not in BLENDED else [at, blend, value])

    for i, a in enumerate(project["actions"]):
        label = f"actions[{i}]"
        keys(a, {"actor"}, {"pose", "joints", "drawings", "at", "after", "offset_frames", "frames"}, label=label)
        actor = figures.get(a["actor"])
        if actor is None or actor["kind"] != "rig":
            raise ValueError(f"{label}: unknown actor {a['actor']!r}")
        if ("at" in a) == ("after" in a) or ("offset_frames" in a) != ("after" in a):
            raise ValueError(f"{label}: give at, or after with offset_frames")
        blend = a.get("frames", 1)
        if not positive(blend):
            raise ValueError(f"{label}: frames must be a positive integer")
        if "pose" in a and a["pose"] not in actor["poses"]:
            raise ValueError(f"{label}: unknown pose {a['pose']!r}")
        pose = actor["poses"].get(a.get("pose"), {})
        spec = {k: dict(pose.get(k, {}), **a.get(k, {})) for k in ("joints", "drawings")}
        if not any(spec.values()):
            raise ValueError(f"{label}: sets nothing")

        def drawn(value, where):
            if value is not None and value not in actor["drawings"]:
                raise ValueError(f"{where}: missing drawing {value!r}")

        motion({k: v for k, v in spec.items() if v}, actor["parts"], drawn, label)
        at = when(a, label)
        for part, channels in sorted(spec["joints"].items()):
            for c, v in sorted(channels.items()):
                key(f"{a['actor']}/{part}", c, at, v, blend, label)
        for part, drawing in sorted(spec["drawings"].items()):
            key(f"{a['actor']}/{part}", "drawing", at, drawing, None, label)

    # A shot can step individual set layers through the existing painter's order.
    staging = project.get("staging", [])
    if not isinstance(staging, list):
        raise ValueError("staging: expected a list of set paint keys")
    for i, s in enumerate(staging):
        label = f"staging[{i}]"
        keys(s, {"set", "at", "z"}, label=label)
        iid = s["set"]
        item = figures.get(iid) if isinstance(iid, str) else None
        if item is None or item["kind"] != "set":
            raise ValueError(f"{label}: unknown set {iid!r}")
        orders = keys(s["z"], (), item["parts"], label=f"{label} z")
        if not orders:
            raise ValueError(f"{label}: expected at least one set part in z")
        at = when(s, label)
        for part, z in sorted(orders.items()):
            key(f"{iid}/{part}", "z", at, finite(z, f"{label} z.{part}"), None, label)

    # Dialogue: place verified clips on the source clock and add the speaker's mouth cues.
    from . import speech
    overrides = project.get("mouth_overrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("mouth_overrides: expected an object keyed by dialogue clip")
    for k in overrides:
        if "lipsync" not in items.get(k, {}):
            raise ValueError(f"mouth_overrides: {k!r} is not a dialogue clip with generated lipsync")
        speech.effective(items[k], overrides[k], f"mouth_overrides.{k}")  # stale or bad edits fail even offscreen
    plan, mouth, lines = [], [], {}
    for i, d in enumerate(project["dialogue"]):
        label = f"dialogue[{i}]"
        keys(d, {"speaker", "clip", "at", "end"}, {"gain_db", "pan"}, label=label)
        item = items.get(d["clip"])
        if item is None or item["kind"] != "dialogue" or item["speaker"] != d["speaker"]:
            raise ValueError(f"{label}: no {d['speaker']!r} dialogue clip {d['clip']!r}")
        facts = item["facts"]
        if facts["rate"] != rate:
            raise ValueError(f"{label}: {facts['rate']} Hz clip in a {rate} Hz project")
        start = when(d, label)
        end = cues.get(d["end"], d["end"]) if isinstance(d["end"], str) else d["end"]
        if type(end) is not int or not start < end <= frames:
            raise ValueError(f"{label}: span end {d['end']!r} must follow the line inside the shot")
        if start * step + facts["samples"] > end * step:
            raise ValueError(f"{label}: {d['clip']} overruns its span by "
                             f"{start * step + facts['samples'] - end * step} samples")
        CLIPS[item["sha256"]] = item["data"]
        plan.append(dict(instance=f"line_{i}_{d['clip']}", call="director.clip", clip=item["ref"],
                         sha256=item["sha256"], speaker=d["speaker"], script=item["script"],
                         start_sample=start * step, samples=facts["samples"], gain_db=finite(d.get("gain_db", 0), label),
                         pan=pan(d.get("pan", 0), label), stem="dialogue"))
        lines[f"line_{i}_{d['clip']}"] = start
        speaker = figures.get(d["speaker"])
        if speaker is not None:
            if speaker["kind"] != "rig" or "mouth" not in speaker["parts"]:
                raise ValueError(f"{label}: speaker {d['speaker']!r} has no mouth joint")
            if "lipsync" in item:  # sample cues, corrections applied, converted to frames here
                corrected = speech.effective(item, overrides.get(d["clip"]), f"mouth_overrides.{d['clip']}")
                shown = speech.frames(corrected, step, facts["samples"])
            else:
                shown = item["mouth"]
            for cue in shown:
                offset, shape = cue if isinstance(cue, list) and len(cue) == 2 else (None, None)
                if type(offset) is not int or not 0 <= offset <= -(-facts["samples"] // step):
                    raise ValueError(f"{label}: mouth cue offset {offset!r} lies outside the clip")
                drawing = f"mouth_{shape.lower() if 'lipsync' in item else shape}"  # Rhubarb A draws mouth_a
                if drawing not in speaker["drawings"]:
                    raise ValueError(f"{label}: missing drawing {drawing!r}")
                mouth.append([start + offset, d["speaker"], shape, d["clip"]])
                key(f"{d['speaker']}/mouth", "drawing", start + offset, drawing, None, label)

    for i, s in enumerate(project["sounds"]):
        label = f"sounds[{i}]"
        keys(s, {"id", "generator", "at", "frames", "seed", "args"}, {"gain_db", "pan", "stem"}, label=label)
        if (s["generator"] not in GENERATORS | MUSIC or not positive(s["frames"]) or type(s["seed"]) is not int or
                s["seed"] < 0 or not isinstance(s["args"], dict) or s.get("stem", "effects") not in STEMS):
            raise ValueError(f"{label}: expected a generator {sorted(GENERATORS | MUSIC)}, frames, a seed, "
                             f"an args object and a stem in {STEMS}")
        foley_args(s["generator"], s["args"], label)
        if any(e["instance"] == s["id"] for e in plan):
            raise ValueError(f"{label}: duplicate sound id {s['id']!r}")
        start = when(s, label)
        if start + s["frames"] > frames:
            raise ValueError(f"{label}: overruns the shot")
        plan.append(dict(instance=name(s["id"]), call=f"resonance.{'tune' if s['generator'] in MUSIC else 'foley'}.{s['generator']}", seed=s["seed"],
                         args=s["args"], start_sample=start * step, end_sample=(start + s["frames"]) * step,
                         fade_in_samples=0, fade_out_samples=min(step, s["frames"] * step),
                         gain_db=finite(s.get("gain_db", 0), label), pan=pan(s.get("pan", 0), label),
                         **({"stem": s["stem"]} if "stem" in s else {})))

    for rows in tracks.values():
        for r in rows.values():
            r.sort(key=lambda row: row[0])
    layers = []
    for index, (iid, item) in enumerate(figures.items()):
        for p, (part, spec) in enumerate(item["parts"].items()):
            layers.append(dict(id=f"{iid}/{part}", instance=iid, kind=item["kind"], order=[index, p],
                               parent=spec["parent"] and f"{iid}/{spec['parent']}", at=spec["at"],
                               z=spec["z"], drawing=spec["drawing"] and f"{iid}/{spec['drawing']}"))
            if "depth" in spec:
                layers[-1]["depth"] = spec["depth"]
    picture = dict(
        cartoon_picture=FORMAT, title=project["title"], canvas=canvas,
        clock=dict(fps=fps, frames=frames, sample_rate=rate, samples_per_frame=step),
        camera=camera, cast={k: v["ref"] for k, v in items.items()},
        drawings={f"{iid}/{k}": dict(sha256=digest(v), shapes=v)
                  for iid, item in figures.items() for k, v in item["drawings"].items()},
        sockets={f"{iid}.{k}": dict(part=f"{iid}/{s['part']}", at=s["at"])
                 for iid, item in figures.items() for k, s in item["sockets"].items()},
        layers=layers, tracks={k: dict(sorted(v.items())) for k, v in sorted(tracks.items())},
        mouth=sorted(mouth), ownership={})
    # Prefix drawings with their instance so tracks name the picture's drawing table directly.
    for track, t in picture["tracks"].items():
        for r in t.get("drawing", []):
            if r[1] is not None:
                r[1] = f"{track.split('/')[0]}/{r[1]}"

    # Ownership: each prop starts on one socket. An attachment keeps the prop's world transform at its frame.
    owners = project["props"]
    if set(owners) != {k for k, v in figures.items() if v["kind"] == "prop"}:
        raise ValueError("props must name exactly one initial owner socket for each prop")
    for prop, ref in owners.items():
        picture["ownership"][prop] = [dict(at=0, owner=socket(ref, f"props.{prop}"), grip=[1, 0, 0, 1, 0, 0])]
    moves = []
    for i, a in enumerate(project["attachments"]):
        label = f"attachments[{i}]"
        keys(a, {"prop", "from", "to", "at"}, label=label)
        if a["prop"] not in owners:
            raise ValueError(f"{label}: unknown prop {a['prop']!r}")
        moves.append((when(a, label), i, a, label))
    for at, _, a, label in sorted(moves, key=lambda m: m[:2]):
        rows = picture["ownership"][a["prop"]]
        current = rows[-1]
        if current["at"] == at:
            raise ValueError(f"{label}: ambiguous ownership of {a['prop']} at frame {at}")
        if socket(a["from"], label) != current["owner"]:
            raise ValueError(f"{label}: ambiguous ownership, {a['prop']} belongs to {current['owner']} "
                             f"at frame {at}, not {a['from']}")
        socket(a["to"], label)
        held = mul(socket_world(picture, current["owner"], at), current["grip"])
        rows.append(dict(at=at, owner=a["to"], grip=mul(inverse(socket_world(picture, a["to"], at)), held)))
    if any(row["radius"] for _, row in focus):
        picture["focus"] = focus
    if atmosphere and atmosphere["strength"]:
        apply_atmosphere(picture, atmosphere)
    events = {k: dict(frame=f, cue_sample=f * step) for k, f in cues.items()}
    if cues.keys() & lines.keys():
        raise ValueError(f"cue conflicts with dialogue event {sorted(cues.keys() & lines.keys())}")
    events.update({k: dict(frame=f, cue_sample=f * step) for k, f in lines.items()})
    schedule = dict(fps=[fps, 1], sample_rate_hz=rate, frames=frames, samples_per_channel=frames * step,
                    events=dict(sorted(events.items())))
    return dict(picture=picture, sound=plan, controls={}, lock=lib.lock(), schedule=schedule)


def value(rows, frame, default):
    """A blended channel at an absolute frame. A key at frame A over N frames reaches its value at A + N - 1."""
    v = default
    for i, (at, blend, target) in enumerate(rows):
        if frame < at:
            break
        start = v
        end = rows[i + 1][0] if i + 1 < len(rows) else None
        # The value this key starts from is the previous one at at - 1; evaluate it where the next key begins.
        u = ((end - 1 if end is not None and end <= frame else frame) - at + 1) / blend
        v = target if u >= 1 else start + (target - start) * u
    return v


def stepped(rows, frame, default):
    v = default
    for at, target in rows:
        if frame < at:
            break
        v = target
    return v


def worlds(picture, frame):
    """World transforms and drawing state of every layer at one frame, from keys alone."""
    by_id = {layer["id"]: layer for layer in picture["layers"]}
    state = {}

    def world(lid):
        if lid in state:
            return state[lid]["world"]
        layer = by_id[lid]
        t = picture["tracks"].get(lid, {})
        local = joint(layer["at"], *(value(t.get(c, []), frame, 0) for c in BLENDED))
        if layer["parent"] is not None:
            base = world(layer["parent"])
        elif layer["kind"] == "prop":
            hold = stepped([[r["at"], r] for r in picture["ownership"][layer["instance"]]], frame, None)
            s = picture["sockets"][hold["owner"]]
            base = mul(mul(world(s["part"]), [1, 0, 0, 1, *s["at"]]), hold["grip"])
        else:
            base = [1, 0, 0, 1, 0, 0]
        state[lid] = dict(world=mul(base, local), z=stepped(t.get("z", []), frame, layer["z"]),
                          drawing=stepped(t.get("drawing", []), frame, layer["drawing"]))
        return state[lid]["world"]

    for lid in by_id:
        world(lid)
    return state


def socket_world(picture, ref, frame):
    s = picture["sockets"][ref]
    return mul(worlds(picture, frame)[s["part"]]["world"], [1, 0, 0, 1, *s["at"]])


def prop_supports(picture):
    # All current and future supports share the action plane with attached props.
    return {picture["sockets"][hold["owner"]]["part"]
            for holds in picture["ownership"].values() for hold in holds}


def optical_depths(picture):
    supports = prop_supports(picture)
    return {layer["id"]: layer.get("depth", 0.5) if layer["kind"] == "set" and layer["id"] not in supports else 0.5
            for layer in picture["layers"]}


def parallax_projection(picture, camera):
    """Sparse per-layer affines applied before the ordinary camera view."""
    anchor = camera.get("parallax")
    if not anchor or (camera["center"] == anchor["center"] and camera["zoom"] == anchor["zoom"]):
        return {}
    # All current and future prop supports stay on the action plane. A transfer then has one
    # projection on both sides of the handoff, even if the supporting set part has authored depth.
    contacts = prop_supports(picture)
    cx, cy = camera["center"]
    ax, ay = anchor["center"]
    zoom_ratio = camera["zoom"] / anchor["zoom"]
    projection = {}
    for layer in picture["layers"]:
        if layer["kind"] != "set" or layer["id"] in contacts:
            continue
        delta = anchor["strength"] * (2 * layer.get("depth", 0.5) - 1)
        if delta:
            scale = zoom_ratio ** delta
            x, y = cx + delta * (cx - ax), cy + delta * (cy - ay)
            projection[layer["id"]] = [scale, 0, 0, scale, cx - scale * x, cy - scale * y]
    return projection


def evaluate(picture, frame):
    """Draw list, prop owners and camera at an absolute source frame. Never replays earlier frames."""
    if type(frame) is not int or not 0 <= frame < picture["clock"]["frames"]:
        raise ValueError(f"frame {frame!r} lies outside the shot")
    state = worlds(picture, frame)
    owners = {p: stepped([[r["at"], r["owner"]] for r in rows], frame, None)
              for p, rows in picture["ownership"].items()}
    order_key = {}
    for layer in picture["layers"]:
        lid = layer["id"]
        if layer["kind"] != "prop":
            order_key[lid] = (state[lid]["z"], *layer["order"], 0, 0, 0)
    for layer in picture["layers"]:
        lid = layer["id"]
        if layer["kind"] == "prop":
            owner = picture["sockets"][owners[layer["instance"]]]["part"]
            order_key[lid] = (*order_key[owner][:3], 1, state[lid]["z"], layer["order"][1])
    draw = [dict(id=lid, world=state[lid]["world"], drawing=state[lid]["drawing"])
            for lid in sorted(order_key, key=order_key.get)]
    camera = stepped([[c["at"], c] for c in picture["camera"]], frame, None)
    result = dict(frame=frame, layers=draw, owners=owners,
                  camera=dict(center=camera["center"], zoom=camera["zoom"]))
    projection = parallax_projection(picture, camera)
    if projection:
        result["projection"] = projection
    return result


def projected_world(layer, projection):
    correction = projection.get(layer["id"])
    return mul(correction, layer["world"]) if correction is not None else layer["world"]


def rgb(hex_color):
    return [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)], int(hex_color[7:9] or "ff", 16)


def apply_atmosphere(picture, atmosphere):
    """Compile the depth-dependent palette into ordinary drawings without changing their geometry or alpha."""
    haze, _ = rgb(atmosphere["color"])
    depths = optical_depths(picture)
    variants = {}

    def tint(drawing, amount):
        if drawing is None or not amount:
            return drawing
        key = drawing, amount
        if key not in variants:
            shapes = []
            for shape in picture["drawings"][drawing]["shapes"]:
                channels, _ = rgb(shape["fill"])
                fill = "#" + "".join(f"{round(c + (h - c) * amount):02x}" for c, h in zip(channels, haze))
                shapes.append(dict(shape, fill=fill + shape["fill"][7:]))
            sha = digest(shapes)
            variant = f"{drawing}@{sha}"
            picture["drawings"][variant] = dict(sha256=sha, shapes=shapes)
            variants[key] = variant
        return variants[key]

    for layer in picture["layers"]:
        amount = atmosphere["strength"] * (1 - depths[layer["id"]])
        layer["drawing"] = tint(layer["drawing"], amount)
        for row in picture["tracks"].get(layer["id"], {}).get("drawing", []):
            row[1] = tint(row[1], amount)


# One centered sample, four cardinal directions and four diagonals on the unit disk.
DIAGONAL = math.sqrt(0.5)
APERTURE = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1),
            (DIAGONAL, DIAGONAL), (-DIAGONAL, DIAGONAL), (DIAGONAL, -DIAGONAL), (-DIAGONAL, -DIAGONAL))


def focus_at(picture, frame):
    return stepped(picture.get("focus", []), frame, None)


def aperture_count(picture, frame):
    focus = focus_at(picture, frame)
    return len(APERTURE) if focus and focus["radius"] else 1


def aperture_projections(picture, state):
    """Sample the same pose through the aperture, offsetting the existing camera projection in stage space."""
    base = state.get("projection", {})
    focus = focus_at(picture, state["frame"])
    yield base
    if focus and focus["radius"]:
        radius = focus["radius"] / state["camera"]["zoom"]
        shifts = {lid: (depth - focus["depth"]) * radius for lid, depth in optical_depths(picture).items()}
        for x, y in APERTURE[1:]:
            projection = dict(base)
            for lid, shift in shifts.items():
                if shift:
                    a, b, c, d, tx, ty = base.get(lid, (1, 0, 0, 1, 0, 0))
                    projection[lid] = [a, b, c, d, tx + shift * x, ty + shift * y]
            yield projection


def resolve_aperture(samples, count):
    """Average a single group of opaque display-sRGB samples using integer arithmetic."""
    first = next(samples, None)
    if first is None:
        raise ValueError("missing aperture sample")
    if count == 1:
        return first
    try:
        import numpy as np
    except ImportError:
        raise ValueError("cartoon focus requires NumPy") from None

    total = np.frombuffer(first, np.uint8).astype(np.uint16)
    for _ in range(count - 1):
        sample = next(samples, None)
        if sample is None or len(sample) != len(first):
            raise ValueError("missing or truncated aperture sample")
        total += np.frombuffer(sample, np.uint8)
    return ((total + count // 2) // count).astype(np.uint8).tobytes()


def aperture_numpy_version():
    # The native backends can still identify and render ordinary pictures without NumPy.
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("numpy")
    except PackageNotFoundError:
        return None


def raster(picture, width, height, frame):
    """One opaque RGBA8 frame: point-sampled pixel centers, straight-alpha over in display sRGB, painter's order."""
    canvas = picture["canvas"]
    if width * canvas["height"] != height * canvas["width"]:
        raise ValueError("output aspect differs from the canvas")
    state = evaluate(picture, frame)
    samples = (_raster_sample(picture, width, height, state, projection)
               for projection in aperture_projections(picture, state))
    return resolve_aperture(samples, aperture_count(picture, frame))


def _raster_sample(picture, width, height, state, projection):
    import numpy as np

    canvas = picture["canvas"]
    zoom, (cx, cy) = state["camera"]["zoom"], state["camera"]["center"]
    s = width / canvas["width"] * zoom
    view = [s, 0, 0, s, width / 2 - s * cx, height / 2 - s * cy]
    back, _ = rgb(canvas["background"])
    image = np.empty((height, width, 3), np.int32)
    image[:] = back
    for layer in state["layers"]:
        if layer["drawing"] is None:
            continue
        m = mul(view, projected_world(layer, projection))
        to_local = inverse(m)
        for shape in picture["drawings"][layer["drawing"]]["shapes"]:
            if "ellipse" in shape:
                ex, ey, rx, ry = shape["ellipse"]
                corners = [[ex - rx, ey - ry], [ex + rx, ey - ry], [ex - rx, ey + ry], [ex + rx, ey + ry]]
            else:
                corners = shape["poly"]
            xs = [m[0] * x + m[2] * y + m[4] for x, y in corners]
            ys = [m[1] * x + m[3] * y + m[5] for x, y in corners]
            x0, x1 = max(0, math.floor(min(xs))), min(width, math.ceil(max(xs)) + 1)
            y0, y1 = max(0, math.floor(min(ys))), min(height, math.ceil(max(ys)) + 1)
            if x0 >= x1 or y0 >= y1:
                continue
            px, py = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
            lx = to_local[0] * px + to_local[2] * py + to_local[4]
            ly = to_local[1] * px + to_local[3] * py + to_local[5]
            if "ellipse" in shape:
                inside = ((lx - ex) / rx) ** 2 + ((ly - ey) / ry) ** 2 <= 1
            else:
                inside = np.zeros(lx.shape, bool)
                pts = shape["poly"]
                for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
                    if ay == by:
                        continue
                    cross = (ay > ly) != (by > ly)
                    inside ^= cross & (lx < ax + (ly - ay) * (bx - ax) / (by - ay))
            fill, alpha = rgb(shape["fill"])
            region = image[y0:y1, x0:x1]
            mixed = (np.array(fill) * alpha + region * (255 - alpha) + 127) // 255
            region[inside] = mixed[inside]
    out = np.full((height, width, 4), 255, np.uint8)
    out[..., :3] = image
    return out.tobytes()


def identity():
    """What the synthetic picture depends on, for frame keys and receipts."""
    import numpy

    return digest(dict(adapter="synthetic", format=FORMAT, code=sha256(Path(__file__).read_bytes()).hexdigest(),
                       numpy=numpy.__version__, python=sys.version.split()[0]))


def load_picture(path):
    picture = parse(Path(path).read_bytes(), str(path))
    if type(picture.get("cartoon_picture")) is not int or picture["cartoon_picture"] != FORMAT:
        raise ValueError(f"{path} is not a version {FORMAT} cartoon picture")
    return picture


def restore(root, project_path, dest):
    """Copy exactly the pinned files into a new Library folder, verifying each byte on the way."""
    project = parse(Path(project_path).read_bytes(), str(project_path))
    lock = project.get("library")
    if lock is None:
        raise ValueError("project has no cartoon lock")
    dest = Path(dest)
    if dest.exists() or dest.is_symlink():
        raise ValueError(f"{dest} exists; restore into a new folder")
    # Only copy files actually reached from the project. Verify the exact pin set on both sides.
    _, source = resolve(root, project)
    source.lock()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{dest.name}.", dir=dest.parent) as tmp:
        stage = Path(tmp) / "library"
        for rel in sorted(source.files):
            data = source.read(rel)
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        _, restored = resolve(stage, project)
        restored.lock()
        stage.rename(dest)
    return lock["digest"]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv[:1] == ["render"] and len(argv) == 6:
            picture = load_picture(argv[1])
            width, height, first, end = map(int, argv[2:])
            if not 0 <= first < end <= picture["clock"]["frames"]:
                raise ValueError("frames outside the shot")
            for frame in range(first, end):
                sys.stdout.buffer.write(raster(picture, width, height, frame))
            sys.stdout.buffer.flush()
        elif argv[:1] == ["pose"] and len(argv) == 3:
            print(json.dumps(evaluate(load_picture(argv[1]), int(argv[2])), indent=1, sort_keys=True))
        elif argv[:1] == ["restore"] and len(argv) == 4:
            print(restore(*argv[1:]))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (ValueError, KeyError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
