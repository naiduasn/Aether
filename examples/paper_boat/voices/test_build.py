"""Data-only checks of voices/build.py: no Rhubarb, no rendering, no real recordings (WAVs are digital silence).

    python -B -m pytest examples/paper_boat/voices/test_build.py
"""

import json
from pathlib import Path
import re
import shutil
import sys
import wave

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[3])]
from examples.paper_boat.voices import build  # noqa: E402
from director import cartoon  # noqa: E402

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


def test_full_story_script_and_deterministic_silent_stage(tmp_path):
    story = build.story(build.STORY)
    assert len(story["lines"]) == 18
    script = tmp_path / "script"
    build.script(build.STORY, script)
    text = (script / "script.txt").read_text()
    manifest = build.read(script / "manifest.json")
    assert (manifest["film_id"], manifest["fps"], manifest["sample_rate"]) == ("paper_boat", 24, 48000)
    assert sorted(re.findall(r"^\[([^]]+)\]", text, re.MULTILINE)) == sorted(line["id"] for line in story["lines"])

    def stage(root):
        args = [str(tmp_path / "voices"), str(root / "library"), str(root / "out"), "--silent"]
        assert build.main(["build", *args]) == 0
        return {path.relative_to(root): build.file_sha(path) for path in root.rglob("*") if path.is_file()}

    first = tmp_path / "first"
    hashes = stage(first)
    assert len(hashes) == 38  # 18 WAV/JSON pairs, dialogue fragment and manifest
    assert stage(first) == stage(tmp_path / "fresh") == hashes
    fragment = build.read(first / "out/dialogue.json")
    staged = build.read(first / "out/manifest.json")
    assert fragment["mouth_overrides"] == staged["stale_overrides"] == {}
    for line, row, staged_row, placement in zip(story["lines"], manifest["lines"], staged["lines"],
                                                fragment["dialogue"], strict=True):
        line_id, speaker, start, end = (line[k] for k in ("id", "speaker", "start", "end"))
        shot, = [shot for shot in story["shots"] if shot["start"] <= start < end <= shot["end"]]
        samples = (end - start) * 2000
        assert row == dict(line, shot=shot["id"], start_sample=start * 2000, span_samples=samples,
                           casting="unassigned", status="MISSING", take=None, reason="no selected take")
        assert (f"[{line_id}]  shot {shot['id']}  frames {start}-{end}  budget {samples / 48000:.2f} s  "
                f"status MISSING\n  {speaker.upper()}: {line['text']}") in text
        ref = f"dialogue/{line_id}_silent@1"
        assert staged_row == dict(row, status="MISSING (silent placeholder)", ref=ref)
        assert fragment["refs"][line_id] == ref
        assert placement == dict(speaker=speaker, clip=line_id, at=start, end=end, pan=build.roles()[speaker]["pan"])
        path = first / "library" / cartoon.item_path(ref)[1]
        item = build.read(path)
        audio = path.with_name(item["audio"])
        assert item["audio_sha256"] == build.file_sha(audio)
        assert item["speaker"] == speaker and item["script"] == line["text"] and item["mouth"] == []
        assert item["rights"]["note"].startswith("PLACEHOLDER")
        with wave.open(str(audio)) as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, 48000, samples)
            assert wav.readframes(samples) == bytes(2 * samples)
    assert build.main(["build", str(tmp_path / "voices"), str(first / "library"), str(first / "out"),
                       "--silent", "--require", "approved"]) == 1


@pytest.fixture
def blank_takes(env, monkeypatch):
    def mock_recognizer(wav, script, rate, samples, recognizer, exe):
        with wave.open(str(wav)) as snapshot:
            assert snapshot.getnframes() == samples
            assert snapshot.readframes(samples) == bytes(2 * samples)
        return [[0, "X"], [4000, "A"]]

    monkeypatch.setattr(build.speech, "generate", mock_recognizer)
    for line, speaker, samples in (("milo_look_what", "milo", 40000), ("juniper_very_big", "juniper", 30000)):
        cast(env, speaker, "temp")
        take(env, line, samples, f"{line}.wav")
        build.set_state(line, 1, "selected")
    return env


def test_temp_then_approved_and_missing_wav_gate(blank_takes):
    env = blank_takes
    args = [env / "story.json", env / "voices", env / "lib", env / "out"]
    assert build.build(*args, require="approved") == 1
    assert [r["status"] for r in build.read(env / "out/manifest.json")["lines"]] == ["temp", "temp"]
    for speaker in ("milo", "juniper"):
        cast(env, speaker, "approved")
    with pytest.raises(ValueError, match="stale rights"):
        build.build(*args, require="approved")
    args[2] = env / "approved"
    assert build.build(*args, require="approved") == 0
    assert [r["status"] for r in build.read(env / "out/manifest.json")["lines"]] == ["approved", "approved"]
    item = build.read(args[2] / "dialogue/milo_look_what/1.json")
    assert item["audio_sha256"] == build.takes()[0]["sha256"]
    assert item["lipsync"] == dict(build.speech.RHUBARB, recognizer="pocketSphinx", cues=[[0, "X"], [4000, "A"]])
    assert item["rights"]["author"] == "Performer A" and "Permission TEST-ONLY, scope test" in item["rights"]["note"]
    (env / "voices/milo_look_what.wav").unlink()
    assert build.build(*args, require="approved") == 1
    assert build.read(env / "out/manifest.json")["lines"][0]["status"] == "MISSING"
    assert "milo_look_what" not in build.read(env / "out/dialogue.json")["refs"]


def test_approval_requires_complete_cast_permission(env):
    cast(env, "milo", "approved")
    roles = build.read(build.ROLES)
    del roles["roles"]["milo"]["casting"]["permission"]["scope"]
    build.write(build.ROLES, roles)
    with pytest.raises(ValueError, match=r"permission\.scope"):
        build.build(env / "story.json", env / "voices", env / "lib", env / "out", require="approved")
    assert not (env / "out/dialogue.json").exists()


@pytest.mark.parametrize("changed", ["audio", "cues"])
def test_stale_corrections_are_excluded_and_reported(blank_takes, changed):
    env = blank_takes
    story, lib, out = env / "story.json", env / "lib", env / "out"
    args = [story, env / "voices", lib, out]
    line = "milo_look_what"
    assert build.build(*args) == 0
    with pytest.raises(ValueError, match="inside the clip"):
        build.cue(story, lib, line, 40000, "B")
    assert build.read(build.OVERRIDES) == {}
    build.cue(story, lib, line, 2000, "B")
    correction = build.read(build.OVERRIDES)[line]
    assert build.build(*args) == 0
    assert build.read(out / "dialogue.json")["mouth_overrides"] == {line: correction}
    if changed == "audio":
        take(env, line, 41000, "replacement.wav")
        build.set_state(line, 2, "selected")
    else:
        path = lib / "dialogue" / line / "1.json"
        item = build.read(path)
        item["lipsync"]["cues"][1][0] = 5000
        build.write(path, item)
    assert build.build(*args) == 0
    assert build.read(out / "dialogue.json")["mouth_overrides"] == {}
    assert build.read(out / "manifest.json")["stale_overrides"] == {line: correction}
    assert build.read(build.OVERRIDES) == {line: correction}
    build.cue(story, lib, line, 6000, "C")
    assert build.read(build.OVERRIDES)[line]["set"] == [[6000, "C"]]


@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_approval_checks_staged_bytes(blank_takes, damage):
    env = blank_takes
    for speaker in ("juniper", "milo"):
        cast(env, speaker, "approved")
    args = [env / "story.json", env / "voices", env / "lib", env / "out"]
    assert build.build(*args, require="approved") == 0
    staged = env / "lib/dialogue/milo_look_what/1.wav"
    if damage == "missing":
        staged.unlink()
    else:
        silence(staged, 40001)
    with pytest.raises(ValueError, match="staged WAV"):
        build.build(*args, require="approved")


@pytest.mark.parametrize("change", ["permission", "missing"])
def test_unavailable_take_reports_corrections(blank_takes, change):
    env = blank_takes
    for speaker in ("juniper", "milo"):
        cast(env, speaker, "approved")
    args = [env / "story.json", env / "voices", env / "lib", env / "out"]
    assert build.build(*args, require="approved") == 0
    build.cue(args[0], args[2], "milo_look_what", 2000, "B")
    if change == "permission":
        roles = build.read(build.ROLES)
        roles["roles"]["milo"]["casting"]["permission"]["ref"] = "other"
        build.write(build.ROLES, roles)
    else:
        (args[1] / "milo_look_what.wav").unlink()
    assert build.build(*args, silent=True, require="approved") == 1
    assert build.read(args[3] / "manifest.json")["stale_overrides"] == build.read(build.OVERRIDES)
    assert not build.read(args[3] / "dialogue.json")["mouth_overrides"]


def test_stage_dialogue_matches_board(tmp_path):
    from examples.paper_boat.boards import build as boards

    board = boards.Board(build.story(build.STORY), boards.read(boards.HERE / "board.json"))
    plan = boards.shot_plan(board, "fixture")
    build.build(build.STORY, tmp_path, tmp_path / "lib", tmp_path / "out", silent=True)
    fragment = build.read(tmp_path / "out/dialogue.json")
    for stage, count in [("porch", 6), ("pond", 9), ("porch_evening", 3)]:
        bare = build.merge_stage(boards.animatic(board, stage, False), fragment, plan, stage)
        scoped = build.merge_stage(boards.animatic(board, stage, True), fragment, plan, stage)
        assert bare == scoped
        assert len(bare["dialogue"]) == count
        assert all("_silent@" in bare["refs"][r["clip"]] for r in bare["dialogue"])


@pytest.mark.parametrize("change", ["scope", "demote", "script", "speaker"])
def test_cached_metadata_must_match_selection(blank_takes, change):
    env = blank_takes
    cast(env, "milo", "approved")
    args = [env / "story.json", env / "voices", env / "lib", env / "out"]
    assert build.build(*args) == 0
    path = args[2] / "dialogue/milo_look_what/1.json"
    if change in {"scope", "demote"}:
        roles = build.read(build.ROLES)
        casting = roles["roles"]["milo"]["casting"]
        if change == "scope":
            casting["permission"]["scope"] = "internal only"
        else:
            casting["state"] = "temp"
        build.write(build.ROLES, roles)
    else:
        item = build.read(path)
        item[change] = "incorrect"
        build.write(path, item)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="stale rights|stale script|wrong speaker"):
        build.build(*args)
    assert path.read_bytes() == before


def test_bad_permission_and_rejected_take(blank_takes):
    roles = build.read(build.ROLES)
    roles["roles"]["milo"]["casting"]["permission"] = "invalid"
    build.write(build.ROLES, roles)
    with pytest.raises(ValueError, match="permission record"):
        build.roles()
    build.set_state("milo_look_what", 1, "rejected", "test")
    with pytest.raises(ValueError, match="rejected take"):
        build.set_state("milo_look_what", 1, "selected")
