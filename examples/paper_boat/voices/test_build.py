"""Data-only checks of voices/build.py: no Rhubarb, no rendering, no real recordings (WAVs are digital silence).

    python -B -m pytest examples/paper_boat/voices/test_build.py
"""

import json
from pathlib import Path
import shutil
import sys
import wave

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[3])]
from examples.paper_boat.voices import build  # noqa: E402

STORY = dict(film_id="paper_boat", fps=24, frames=7200, sample_rate=48000,
             shots=[dict(id="milo_bursts_in", start=624, end=840, set="porch", action="Milo shoulders through the door."),
                    dict(id="galleon_reveal", start=840, end=1032, set="porch", action="The galleon's mast droops.")],
             lines=[dict(id="milo_look_what", speaker="milo", start=672, end=744, text="Juniper! Look what I made!"),
                    dict(id="juniper_very_big", speaker="juniper", start=876, end=936, text="It's... very big.")],
             cues={})


@pytest.fixture
def env(tmp_path, monkeypatch):
    for name in ("ROLES", "TAKES", "OVERRIDES"):
        dest = tmp_path / getattr(build, name).name
        shutil.copy(getattr(build, name), dest)
        monkeypatch.setattr(build, name, dest)
    (tmp_path / "story.json").write_text(json.dumps(STORY))
    (tmp_path / "voices").mkdir()
    return tmp_path


def silence(path, samples, rate=48000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(2 * samples))
    return path


def cast(env, speaker, state, performer="Performer A"):
    data = json.loads(build.ROLES.read_text())
    data["roles"][speaker]["casting"] = dict(state=state, performer=performer, permission=dict(
        ref="TEST-ONLY", scope="test", granted_by="test", date="2026-01-01"))
    build.ROLES.write_text(json.dumps(data))


def take(env, line, samples, name, performer="Performer A"):
    wav = silence(env / "voices" / name, samples)
    return build.add_take(line, wav, env / "voices", performer, "TEST-ONLY", "unit test", "2026-01-01", "test")


def test_committed_state_is_uncast_and_empty():
    assert all(r["casting"] == dict(state="unassigned", performer=None, permission=None) for r in build.roles().values())
    assert build.takes() == [] and json.loads(build.OVERRIDES.read_text()) == {}


def test_everything_missing_until_cast(env):
    rows = build.status(build.story(env / "story.json"))
    assert [r["status"] for r in rows] == ["MISSING", "MISSING"]
    assert rows[0]["start_sample"] == 672 * 2000 and rows[0]["span_samples"] == 72 * 2000 and rows[0]["shot"] == "milo_bursts_in"


def test_take_replacement_and_casting_gates(env):
    s = build.story(env / "story.json")
    take(env, "milo_look_what", 40000, "a.wav")
    take(env, "milo_look_what", 50000, "b.wav")
    build.set_state("milo_look_what", 1, "selected")
    assert build.status(s)[0]["reason"] == "role is unassigned"
    cast(env, "milo", "temp")
    assert build.status(s, env / "voices")[0]["status"] == "temp"
    build.set_state("milo_look_what", 2, "selected")  # replacement
    states = {t["take"]: t["state"] for t in build.takes()}
    assert states == {1: "superseded", 2: "selected"}
    cast(env, "milo", "approved", performer="Performer B")
    assert "not the approved performer" in build.status(s)[0]["reason"]
    with pytest.raises(ValueError):
        take(env, "milo_look_what", 40000, "a_copy.wav")  # same bytes as take 1


def test_overrun_and_tampered_wav_are_missing(env):
    s = build.story(env / "story.json")
    cast(env, "juniper", "temp")
    take(env, "juniper_very_big", 60 * 2000 + 1, "long.wav")
    build.set_state("juniper_very_big", 1, "selected")
    assert "overruns its span by 1 samples" in build.status(s)[1]["reason"]
    take(env, "juniper_very_big", 30000, "ok.wav")
    build.set_state("juniper_very_big", 2, "selected")
    silence(env / "voices" / "ok.wav", 30001)
    assert "no longer match" in build.status(s, env / "voices")[1]["reason"]


def test_wrong_format_refused(env):
    with pytest.raises(ValueError):
        build.add_take("milo_look_what", silence(env / "voices" / "x.wav", 100, rate=44100), env / "voices",
                       "P", "R", "S", "D", "L")


def test_silent_placeholders_place_exactly(env):
    lib, out = env / "lib", env / "out"
    assert build.build(env / "story.json", env / "voices", lib, out, silent=True) == 0
    frag = json.loads((out / "dialogue.json").read_text())
    assert frag["refs"] == {"milo_look_what": "dialogue/milo_look_what_silent@1",
                            "juniper_very_big": "dialogue/juniper_very_big_silent@1"}
    assert [(d["clip"], d["at"], d["end"]) for d in frag["dialogue"]] == [("milo_look_what", 672, 744), ("juniper_very_big", 876, 936)]
    with wave.open(str(lib / "dialogue/milo_look_what_silent/1.wav")) as w:
        assert w.getnframes() == 72 * 2000
    item = json.loads((lib / "dialogue/milo_look_what_silent/1.json").read_text())
    assert item["mouth"] == [] and item["rights"]["note"].startswith("PLACEHOLDER")
    assert build.build(env / "story.json", env / "voices", lib, out, silent=True) == 0  # reuses version 1
    assert not (lib / "dialogue/milo_look_what_silent/2.json").exists()
    assert build.build(env / "story.json", env / "voices", lib, out, require="approved") == 1
    merged = build.merge(dict(refs={"milo": "cast/milo@1"}, dialogue=[]), frag)
    assert merged["refs"]["milo"] == "cast/milo@1" and len(merged["dialogue"]) == 2
