# D1.0 increment · Check a lossless review master

**Final acceptance of The Last Drop remains open.** Pulse is an original
2.002-second signal test with a moving bead, two flashes and stereo pulses.
Its [timeline](pulse.json) has illustrative timings only.

A passing report covers the requested checks only. All reports set
`film_approval` to false. Generic checks can pass for a silent black
movie if the ledger itself describes that movie. Only `--pulse`
recognizes the five synthetic markers. It requires stereo PCM16.

## Reproduce the one-sample miss

Run from the repository root with Python 3.12 and FFmpeg/ffprobe on PATH
(tested with 3.12.9 and FFmpeg 9.0.2). Use new directories. Substitute
`uv run --python 3.12.9 python` for `python3.12` if needed.

```sh
python3.12 -S -m director.pulse output/control fresh
python3.12 -S -m director.pulse output/restart pause
python3.12 -S -m director.pulse output/restart resume
python3.12 -S -m director.pulse output/defect fresh --late
pin=53529c2401a6be8ff57a08501c1b7e4903a5cb606834c2cac7d0d1881f6ff391
verify_pulse_take() {
  d=output/$1
  shift
  python3.12 -S -m director.verify "$d/cut" "$d/pulse.mov" "$d/ledger.json" \
    --expected-revision "$pin" --pulse "$@" > "$d/report.json"
}
verify_pulse_take control
verify_pulse_take restart --reference-report output/control/report.json
verify_pulse_take defect || echo "defect exit $?"
cmp output/control/frames output/restart/frames
cmp output/control/samples output/restart/samples
python3.12 -S -m unittest discover -s tests -p 'test_director*.py'
```

Open each `pulse.mov`, `cut/cues.csv` and `report.json`. The first two runs
exit 0. The last exits 1 by design. The [integration test](../tests/test_director_verify.py)
also reproduces the Windward checker's 12 kHz mono zero-lag correlation
calculation using the clean master as reference. The late master scored
**0.998125**, above 0.985. This comparison isolates that criterion because
the original script requires Windward's own score, duration and rate.
Both masters have identical Director manifests, valid source hashes for
their respective inputs and identical cadence. D0.4 has no media input.

| Decoded evidence | Control and resume | Deliberate defect |
| --- | --- | --- |
| White contact frame / left strike onset | 8 / 18,000 | 8 / 18,000 |
| Cyan lightning frame | 20 | 20 |
| Right thunder onset | 54,004 | 54,005 |
| Delay from lightning sample 42,002 | 12,002 | 12,003 |
| Orbital silence on both channels | [72,000, 96,096) | [72,000, 96,096) |

At 48 kHz the event and delay are each half-sample ties. Rounding each
to even gives 42,002 + 12,002. Rounding their sum would give 54,003.
The failed observation reports `thunder`, expected 13501/12000 s,
observed 10801/9600 s, **late by one sample** (20.833 µs).
This measures sample accuracy. It does not establish that a listener can hear this delay.
Frame times are containing-frame starts at 24000/1001 fps. Authored
times remain alongside the quantized targets. Marker detection scans
the full decoded tracks without a search window around the expected cue.

The restart reused [0,24) frames and [0,48048) samples per channel from
disk after verifying their revision, lengths and hashes. It appended
[24,48) and [48048,96096). Fresh and resumed MOVs here were each
398,027 bytes with SHA-256
`3de1959fdc741a1a4106364ff434ea6bfa0fc9a4ef0322d6ea62a6f29759fe06`.
Muxer versions can change container bytes. Compare decoded content across builds.
The fixture models a clean checkpoint. A failed append requires a new run.

## What the reference comparison adds

Each run reports a whole-track SHA-256 over decoded RGB and another over
packed PCM, independent of chunk boundaries. Keep the passing report
from an independently trusted clean run. Supply it to the resumed run
with `--reference-report`. The revision, dimensions, channel count and
audio codec must match. A difference in either stream fails verification
and names the track in `reference_comparison.changed_tracks`.

The [resume regression](../tests/test_director_verify.py) repeats frame 23
at the join, shifts the rest of the picture and inverts thunder. A ledger
computed from the faulty output agrees with the movie. All five markers
still pass. Comparison with the clean report catches both tracks.
Without a reference, `reference_comparison` is null. A ledger alone
cannot establish that a resumed run reproduced the intended material.
The verifier cannot authenticate the supplied reference or prove its
independence. Do not use a report from the suspect run as its own control.

## Use with another Director export

Pass the export directory, master and ledger to `director.verify` as above,
omitting `--pulse`. Supply the full previously recorded Director revision.
For a cut with warnings, inspect them first and add `--review` only for
that pin. Never derive the review pin from a replacement export at run time.
The generic report checks clock, identity and fidelity to the supplied
ledger. It reports `cue_checks: "not_checked"` with empty observations.
Pulse reports `cue_checks: "pulse_markers"`. Exit 1 means a source hash,
reference or cue discrepancy with JSON on stdout. Invalid inputs, timestamp
errors and decoder failures exit 2 with diagnostics on stderr.

- Use one PNG RGB24 video and one interleaved signed little-endian PCM16
  or packed PCM24 audio stream in MOV. The PCM24 decoder preserves all
  three bytes per channel, including the low byte. Set the container comment to the full revision.
  Require integral total frame and sample counts, zero start, exact stream
  durations and decoded PTS and lengths in presentation order. The probe
  must expose frame `duration` ticks. No rate conversion, padding tolerance,
  edit compensation or lossy delivery codecs are supported.
- Before muxing, record a JSON object with `ledger_version` 1, `size`
  [width,height], `channels`, and ordered `frames` and `samples` arrays.
  Each entry has integer `start`, exclusive `stop`, `revision` and lowercase
  `sha256` of the corresponding contiguous raw bytes. Use packed RGB rows
  top to bottom and all channels per sample. See [the producer](pulse.py).
  Each array must partition its entire track in order. Repeated content
  already present in trusted source bytes can be intentional. A duplicate
  introduced after recording the ledger changes the decoded hash.
- Keep inputs immutable during verification. Trust the producer and pin
  independently. Hashes detect drift and cannot authenticate the producer.
  The checker hashes the movie twice, probes all decoded timestamps in
  memory, then streams picture and sound separately through FFmpeg.
  Time scales with media size. Memory scales with timestamp count plus a
  decoded frame and audio block. The fixture uses 974,208 raw bytes and
  verification took about 0.15 s locally including uv startup.

The RGB ledger describes the graded review master. It does not map
linear EXR receipts to the grade or explain reuse of frames originally
created under another revision. Those bridges remain open.

Production still needs the approved timeline and cue sheet, Aether frame
and recovery records, Resonance's delay and mastered audio evidence,
and an agreed delivery codec and priming policy. Review actual impact,
propagation and orbital silence against the encoded film with the creative
team. Pulse's isolated channels and exact colors cannot identify those
events in a mixed soundtrack or rendered scene.
