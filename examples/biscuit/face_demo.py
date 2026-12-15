"""Generate the 1.4B eight-second turn-and-talk comparison as F0 JSON. No media is written except copied voices.

    python -m examples.biscuit.face_demo NEW_FOLDER VOICE_LIBRARY

Milo says his line while Juniper listens, then the roles swap. Each speaker turns toward the audience through the
line, the listener glances, and blinks cross the turns. VOICE_LIBRARY is any Library holding the pinned Tea-cake
WAVs (see examples/biscuit/scene_voices.py); their hashes are checked through the lock. The folder gets:

* control.json, the same acting with every face held in profile: the matched neutral control
* turned.json, the views applied
* expression.json, one expression changed and the views unchanged
* retimed.json, Juniper's turn six frames later and the expressions unchanged
* views*.json and report*.json, the schedules and what each expansion did
"""
from pathlib import Path
import json
import shutil
import sys

from director import cartoon, cartoon_acting, cartoon_face
from . import listener_art

LINES = (("milo", "milo_one_left", 12), ("juniper", "juniper_couldnt", 100))
SHIFT = 6


def project(root, expression=False):
    actions = []
    for actor, x in (("milo", 388), ("juniper", 572)):
        actions.append(dict(actor=actor, at=0, pose="stand", joints={"root": {"x": x, "y": 385}}))
    # Each listener reacts with a beat while the other speaks.
    actions += [dict(actor="juniper", at=14, beat="listen", intensity=0.8),
                dict(actor="milo", at=112, beat="nod", intensity=0.9)]
    # Blinks: a half, a close and a half. Milo's first crosses his return to quarter, Juniper's her turn back.
    for actor, at in (("milo", 49), ("juniper", 70), ("juniper", 131), ("milo", 160)):
        for f, d in ((at, "eyes_half"), (at + 1, "eyes_closed"), (at + 2, "eyes_half"), (at + 3, "eyes_front")):
            actions.append(dict(actor=actor, at=f, drawings={"eyes": d}))
    # Expression edit: Milo's eyes widen at Juniper's refusal instead of staying open.
    if expression:
        actions += [dict(actor="milo", at=104, drawings={"eyes": "eyes_wide"}),
                    dict(actor="milo", at=110, drawings={"eyes": "eyes_front"})]
    # Small body support for each turn, so the head swap is carried by the shoulders.
    for actor, at, sign in (("milo", 14, 1), ("juniper", 98, -1)):
        for start, span, angle in ((at, 4, -3), (at + 4, 6, 1), (at + 38, 8, 0)):
            actions.append(dict(actor=actor, at=start, frames=span, joints={"body": {"angle": sign * angle}}))
    dialogue = [dict(speaker=s, clip=c, at=at, end=at + 60) for s, c, at in LINES]
    p = dict(cartoon=1, title="One left, couldn't possibly", fps=24, sample_rate=48000, duration_s=8,
             time_unit="source_frame", canvas=dict(width=960, height=540, background="#fff1cf"),
             refs={**{a: f"cast/{a}_listener@1" for a in listener_art.CAST},
                   **{c: f"dialogue/{c}@1" for _, c, _ in LINES}},
             props={}, cues={}, camera=[dict(at=0, center=[480, 287], zoom=1.8)], actions=actions,
             attachments=[], dialogue=dialogue, sounds=[])
    p["library"] = cartoon.resolve(root, p, pinned=False)[1].lock()
    return p


def views(shift=0):
    """Speaker turns to the audience through the line; listener glances and returns."""
    return {
        "milo": [*cartoon_face.turn(16), dict(at=48, view="quarter"), dict(at=52, view="profile"),
                 dict(at=104, view="quarter"), dict(at=144, view="profile")],
        "juniper": [dict(at=28, view="quarter"), dict(at=60, view="profile"),
                    *cartoon_face.turn(102 + shift), dict(at=128 + shift, view="quarter"),
                    dict(at=132 + shift, view="profile")],
    }


def write(folder, voices):
    folder.mkdir(parents=True, exist_ok=False)
    root = folder / "library"
    listener_art.write_library(root)
    for _, clip, _ in LINES:
        dest = root / "dialogue" / clip
        dest.mkdir(parents=True)
        shutil.copy(listener_art.LIBRARY / f"dialogue/{clip}/1.json", dest / "1.json")
        shutil.copy(Path(voices) / f"dialogue/{clip}/1.wav", dest / "1.wav")

    def dump(name, item):
        (folder / f"{name}.json").write_text(json.dumps(item, indent=1) + "\n")

    for name, expression, shift in (("turned", False, 0), ("expression", True, 0), ("retimed", False, SHIFT)):
        source = project(root, expression)
        control, acting = cartoon_acting.expand(root, source)
        turned, report = cartoon_face.expand(root, control, views(shift))
        if name == "turned":
            dump("source", source)
            dump("control", control)
            dump("acting", acting)
        dump(name, turned)
        dump(f"views-{name}", views(shift))
        dump(f"report-{name}", report)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python -m examples.biscuit.face_demo NEW_FOLDER VOICE_LIBRARY")
    write(Path(sys.argv[1]), sys.argv[2])
