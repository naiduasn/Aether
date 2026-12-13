# D1.0 increment · Check a lossless review master

**Final acceptance of The Last Drop remains open.** Pulse is an original
2.002-second signal test with a moving bead, two flashes and stereo pulses.
Its [timeline](pulse.json) has illustrative timings only.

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
for take in control restart defect; do
  d=output/$take
  python3.12 -S -m director.verify "$d/cut" "$d/pulse.mov" "$d/ledger.json" \
    --expected-revision "$pin" --pulse > "$d/report.json"
  echo "$take exit $?"
done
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

## Use with another Director export

Pass the export directory, master and ledger to `director.verify` as above,
omitting `--pulse`. Supply the full previously recorded Director revision.
For a cut with warnings, inspect them first and add `--review` only for
that pin. Never derive the review pin from a replacement export at run time.
The generic report covers clock, identity and content continuity only.
It has a null cue profile and empty observations. Exit 1 means source
hash or cue discrepancies with JSON on stdout. Invalid inputs, timestamp
errors and decoder failures exit 2 with diagnostics on stderr.

- Use one PNG RGB24 video and one interleaved PCM signed 16-bit little-endian
  audio stream in MOV. Set the container comment to the full revision.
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

Production still needs the approved timeline and cue sheet, Aether frame
and recovery records, Resonance's delay and mastered audio evidence,
and an agreed delivery codec and priming policy. Review actual impact,
propagation and orbital silence against the encoded film with the creative
team. Pulse's isolated channels and exact colors cannot identify those
events in a mixed soundtrack or rendered scene.
