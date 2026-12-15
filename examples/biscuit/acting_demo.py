"""Generate a locked four-second acting example, its expanded F0 and its timing report. No media."""
from pathlib import Path
import json
import sys

from director import cartoon, cartoon_acting
from . import listener_art


def performance(actor, at, hold, strength):
    """Lead with the eyes, catch with the shoulders, then let the ears and paw settle."""
    sign = listener_art.CAST[actor][1]
    actions = listener_art.double_take(actor, at, hold)
    # Frame offsets are relative to the first glance. Pose ramps start after the preceding target.
    tracks = {
        "body": [(0, 0), (4, 2), (8, -6), (12, -3), (hold + 8, -2), (hold + 14, 2), (hold + 18, 0)],
        "head": [(0, 0), (4, 6), (7, -4), (11, 1), (hold + 8, 3), (hold + 12, -3), (hold + 16, 0)],
        "ear_l": [(3, 0), (7, 12), (11, -4), (hold + 9, 0)],
        "ear_r": [(4, 0), (9, -9), (hold + 10, 0)],
        "arm_l": [(3, 0), (9, -19), (hold + 8, -14), (hold + 17, 0)],
        "fore_l": [(4, 0), (10, -43), (hold + 9, -32), (hold + 19, 0)],
        "tail": [(5, 0), (12, 9), (hold + 13, -3), (hold + 20, 0)],
    }
    for part, keys in tracks.items():
        for (start, _), (end, angle) in zip(keys, keys[1:]):
            actions.append(dict(actor=actor, at=at + start + 1, frames=end - start,
                                joints={part: {"angle": sign * strength * angle}}))
    return actions


def project(root):
    actions = []
    for actor, x in (("milo", 388), ("juniper", 572)):
        actions.append(dict(actor=actor, at=0, pose="stand", joints={"root": {"x": x, "y": 385}}))
    actions.extend([dict(actor="milo", at=4, beat="hesitate"),
                    dict(actor="juniper", at=12, beat="listen", intensity=0.8)])
    # The hand starts a reply, then falls away. Juniper keeps a paw raised a little longer.
    for actor, delay, sign in (("milo", 0, 1), ("juniper", 13, -1)):
        for start, span, angle in ((4, 6, -62), (10, 4, -42), (16, 10, -34), (26, 9, 0)):
            actions.append(dict(actor=actor, at=start + delay, frames=span,
                                joints={"fore_l": {"angle": sign * angle}}))
    actions.extend(performance("milo", at=48, hold=9, strength=1))
    actions.extend(performance("juniper", at=60, hold=11, strength=0.7))
    p = dict(cartoon=1, title="Did you hear that?", fps=24, sample_rate=48000, duration_s=4,
             time_unit="source_frame", canvas=dict(width=960, height=540, background="#fff1cf"),
             refs={a: f"cast/{a}_listener@1" for a in listener_art.CAST}, props={}, cues={},
             camera=[dict(at=0, center=[480, 287], zoom=1.8)], actions=actions, attachments=[], dialogue=[], sounds=[])
    p["library"] = cartoon.resolve(root, p, pinned=False)[1].lock()
    return p


def write(folder):
    folder.mkdir(parents=True, exist_ok=False)
    root = folder / "library"
    listener_art.write_library(root)
    source = project(root)
    expanded, report = cartoon_acting.expand(root, source)
    for name, item in (("source", source), ("expanded", expanded), ("report", report)):
        (folder / f"{name}.json").write_text(json.dumps(item, indent=1) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m examples.biscuit.acting_demo NEW_FOLDER")
    write(Path(sys.argv[1]))
