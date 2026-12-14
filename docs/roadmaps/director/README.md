# Director · Timeline

[All roadmaps](../../../README.md#roadmaps)

**D0.4 is standalone.** [Export and synchronize the Windward fixture](../../../director/) and review the [time ownership inventory](inventory.md) without a GPU, sample library or render. Motion uses illustrative paths until the CPU exporter is available. The original picture, score and export scripts still use their own timing. [D1.0 verification](../../../director/handoff.md) is available for lossless review masters. Final-film acceptance remains open.

## Technology choices

Build an offline Python 3.12 CLI with uv and the standard library. Keep the interchange format readable in a Git diff.

| Area | Decision | Why |
| --- | --- | --- |
| Authoring | Versioned UTF-8 JSON, stable event IDs, decimal strings for seconds and integer pairs for fps. | A filmmaker can type `"21.40"`. A rate such as `[24000, 1001]` stays exact. |
| Clock | Parse decimal strings directly with `fractions.Fraction`. Derive every position from absolute time. | Avoid binary float conversion and drift from repeatedly adding rounded frame lengths. |
| Validation | Use `argparse`, `dataclasses`, `json` and `unittest`. Validate versions, fields, units, ordering, references and ranges. | Report duplicate keys or IDs and invalid cues before starting a render. |
| Revisions | SHA-256 over normalized UTF-8 JSON with sorted keys, fixed separators, reduced fractions and no generated timestamps. | Equivalent times such as `"21.4"` and `"21.40"` share a revision. |
| Handoff | Export versioned per-engine JSON, a CSV cue sheet and a JSON sync report. Check encoded timestamps with FFprobe. | Each consumer can run independently from the same inputs. |

**Rust decision.** Keep the standard-library CLI. Reconsider Rust if users need a standalone binary without Python or an interactive editor. Any replacement must pass the same clock fixtures. A downstream worker consumes the exported integer positions.

## How the tracks connect

Director owns duration, frame rate, audio sample rate, named events and revisions. Aether and Resonance report the cues and revision they consumed. For timeline-driven runs, rendering, scoring, encoding and verification must all read the exported project settings.

- [Aether](../aether/README.md) owns lighting, camera and object paths, coordinate transforms and frame recovery. It exports motion without initializing Metal starting in 0.4.
- [Resonance](../resonance/README.md) owns musical offsets, acoustic delays and mastering. Director validates the reported positions and preserves the original event time.

### Minimal D0.1 fixture

```json
{
  "schema_version": 1,
  "project": "windward",
  "duration_seconds": "36",
  "fps": [24, 1],
  "sample_rate_hz": 48000,
  "events": [
    {"id": "sunrise", "time_seconds": "21.40"}
  ]
}
```

Use zero-based positions and half-open ranges. Export exact time as a reduced integer pair alongside `frame = floor(t × fps)` and `cue_sample = round_even(t × sample_rate_hz)`. Reject events, starts and point cues at the exclusive end and reject out-of-range playable positions. A second ramp or interval endpoint exactly at duration uses exclusive frame and sample counts. Explicit open intervals such as the grid mute exclude both endpoints. Resonance adds separately rounded signed offsets to that integer. Aether uses the exact time for shutter samples. Until Aether supports rational fps, reject fractional render requests explicitly.

| Sunrise cue | Exact seconds | Containing frame | Audio sample |
| --- | --- | ---: | ---: |
| Original | 107/5 | 513 | 1,027,200 |
| Half a second later | 219/10 | 525 | 1,051,200 |

The cue moves by 12 frames and 24,000 samples. Starting the sound at frame 513 would put it 1,200 samples early.

### Windward cue map

The [standalone fixture](../../../director/windward.json) implements these bindings for the first retiming test. The current shaders and score still contain literal times. Retain each ramp's shape and duration. Shift only the entries marked **Linked**. All offsets are in seconds relative to `sunrise`.

| Source | Original timing | Binding |
| --- | --- | --- |
| [Sun direction and daylight](../../../examples/windward/light.metal#L3-L4) | Sun 17–27, main daylight 19.90–22.85 | **Linked** from −4.40 to +5.60 and −1.50 to +1.45 respectively. Keep the early 3–16 ramp fixed. |
| [Flight and roll](../../../examples/windward/world.metal#L1-L13), [camera](../../../examples/windward/flight.metal#L52-L76) and [fleet](../../../examples/windward/flock.h) | Climb and launch at 21, fleet visibility at 22.70 | **Fixed**. Compare transforms at identical shutter times. |
| [Gate light and sparks](../../../examples/windward/flight.metal#L84-L88), [embers](../../../examples/windward/world.metal#L259) and [cloud fade](../../../examples/windward/vapor.metal#L13) | Gate fades through 21.70, cloud fade 22.80–28 | **Fixed** to the flight. Reflected sunlight still follows the sun. |
| [Orchestral entry](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L323), melody, drum, cymbal and [bass release](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L646) | 21.40 | **Linked** at zero offset. Preserve phrasing within each event. |
| [Rhythmic grid](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L374-L397), [crash and gong](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L523-L524) | 21.375 and 21.39 | **Linked** at −0.025 and −0.010. Use event IDs for phrase selection. Keep the earlier gate mute fixed. |
| [Air layers](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L542-L543) and [swells](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L642-L659) | 21.34, 20.97 and 20.99 | **Linked** at −0.06, −0.43 and −0.41 respectively. |
| [Music, reverb and mix automation](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L693-L702) | Music 21.27, 21.40. Reverb 21.35, 21.80. Mix 21.08, 21.36, 22.67. | **Linked** at −0.13, 0 for music, −0.05, +0.40 for reverb, −0.32, −0.04, +1.27 for mix. Keep the gate hush and ending fixed. |
| [Passes](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L612-L641) and [paper flutter](https://github.com/naiduasn/Aether/blob/6aafd275a99b208b51cbfae4be7b46d2c388598f/examples/windward/music/score.py#L570) | Towers 8, 11, 14, gate 19–20.31, flutter 21.02 | **Fixed** to physical motion. |

Keep unlisted events fixed for this test. Check the transition into the next phrase after retiming and report unintended overlaps. Compare unaffected sounds before master processing.

## Milestones

### D0.1 · Clock and cues

Implement the fixture and cue map. Inventory each timestamp in the example and classify it as linked, independent or a project setting. Preserve offsets with the binding. D0.1 owns the standalone clock only. Each first consumer integration (rendering, scoring, encoding and verification) must remove competing duration and rate defaults from its timeline-driven workflow and use the exported project settings.

**Proof** — Resolve 36 seconds into 864 frames and 1,728,000 sample positions per channel. Export both sunrise variants above. Verify the main daylight ramp moves to 20.40–23.35 seconds and the glider climb stays at 21 seconds.

### D0.2 · Validation and exports

Reject invalid input with the cue ID and field. Validate ordering across neighboring fixed and linked knots and report overlaps automatically, including phrase boundaries and grid mutes. Version the export format and record edit provenance (source timeline, event ID, original and replacement times). Export frame ranges and sample positions with the project's exact rate and duration. Never silently coerce a rate to an integer.

**Proof** — Reject duplicate IDs and out-of-range events. Test zero, a frame boundary, the last sample, the exclusive end and both even and odd half-sample ties. At 24,000/1,001 fps, 1,440 frames span 60.06 seconds and 2,882,880 samples at 48 kHz.

### D0.3 · Motion and markers

Validate and stamp Aether's exported camera, listener and source paths. Check timestamps, units, coordinate frame IDs and continuity. Leave evaluation and coordinate conversion in Aether. Use a small fixture until the CPU exporter is available.

**Proof** — Verify right, left and right tower passes at 8, 11 and 14 seconds. Reject missing intervals or a stale path file. Confirm the original lightning time survives a separate acoustic delay.

### D0.4 · Revision and synchronization

Track the full revision for provenance and a separate digest of the resolved inputs used by each consumer. Send changes to the affected tracks. Aether decides which frames to reuse. Resonance decides which stems to regenerate.

**Proof** — Retime the sunrise by 0.5 seconds. Verify both exports, unchanged camera paths and fixed passes. A mix-only edit must reuse all picture frames. A formatting-only edit must leave the normalized revision unchanged. Flag mismatched artifacts without recomputing valid ones.

### D1.0 · Production handoff

[Encoded preview evidence](../../../director/encoded.md) covers the minute
of picture and audio, five mix windows and two isolated effect references.
The preview check located a 20 ms splash delay with the piano still on time
and caught a one-second mute between cues. At 30 s a 5 ms mute passed
and a 10 ms mute failed. Slide, release and fall have no isolated checks.
D1.0 remains
open for production EXR receipts, fresh versus resumed delivery and artistic
approval of the actual film.

Deliver the approved timeline, cue sheet and synchronization report for *The Last Drop*. Read project settings from the timeline when checking a finished export.

**Proof** — Verify that every frame and audio interval is accounted for, including after a resumed render. Review impact, delayed thunder and orbital silence in the encoded film. A timing discrepancy should identify the affected cue and its expected and observed time.

## Scope

Keep the first implementation file-based. A visual editor, scheduler, scene graph and coordinate transformation engine are outside this roadmap.
