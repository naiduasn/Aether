# F5 · Renderer decision for The Biscuit (Aether 1.3)

This record covers F5 of the [animation plan](../docs/roadmaps/animation/). Both adapters rendered the same film on the same farm worker. Every picture came from that worker. This machine only prepared the projects, analyzed receipts and decoded the fetched movies.

**Choose ThorVG for the 1.3 cartoon picture backend.** It ran faster on the worker, produced smoother outlines at 1080p and can run headless. Both backends reproduced the full film after an interruption. The production decision here is limited to renderer selection. The default remains `synthetic`, and Godot stays available for comparison. Any change to defaults or retirement of Godot needs separate review.

## What ran

| Item | Value |
| --- | --- |
| Worker | `worker-03`, Apple M4 Pro, engine `04c9bdc`, one job at a time, priority −10, pinned with `--worker` |
| Identities | Godot 4.7.1 `75dbe40f…`, ThorVG 1.1.4 `fd5b8d95…`, both pinned with `--backend-identity` on every job |
| Film | `examples/biscuit/speech.json` (F3 rig with Rhubarb mouths) through `speech-film.json`, 960 × 540, 24 fps, 48 kHz, 360 frames, four trims |
| Jobs | 76 in the main comparison plus 3 for ThorVG recovery at 1440p. Of these 79 jobs, 77 published and 2 were cancelled intentionally. |
| Trials | Three trials. Trials 1 and 3 run Godot first, trial 2 runs ThorVG first, and the two backends alternate within each trial. Each trial has cold full film, warm repeat, five revisions and a 1080p close-up. |
| Extras per backend | Five shuffled cold seeks, six fresh full exports (base and each edit), a cancel-and-resubmit resume test and a 1080p reply shot |

**Cold pictures without deleting caches.** Each new evidence directory adds a unique suffix to the titles. Each trial sets a unique project `title`. The title is not drawn, but it enters `picture.json`, and that hash keys the frame cache. Every cold job reported 0 reused frames. Each warm repeat reused all 360. Raw frame hashes are identical across titles, so the title changes cache keys only. The score key holds only the sound plan, so earlier scores stayed cached. Each job's `timing.json` reports `cached`, `computed` or `shared` per shot. These are cold picture keys, not true cold starts: the worker process, OS file cache, adapter binaries and most scores were already warm.

**Edits.** These follow the roadmap's F5 editing list. Each `+12` moves one cue that other actions follow through `after`, and those actions move with it.

| Edit | Revised range | Change |
| --- | --- | --- |
| `spot+12` | wide `[0, 96)` | `spot` 60 → 72. The look-down follows it. |
| `mum+12` | close `[192, 264)` | `mum_calls` 204 → 216. Ears and freeze follow it. |
| `reply+12` | reply `[264, 360)` | `reply` 276 → 288. The smile follows it. |
| `voice` | reply `[264, 360)` | `milo_reply_01@2` → `@3`, an equal-length synthetic take with its own Rhubarb cues, relocked |
| `camera` | close `[192, 264)` | Close-up key zoom 3 → 2.6 and a new center. No timing change. |

## Correctness (239 automated checks passed)

- **Repeatability.** Within each backend these all have identical raw RGBA frame hashes: the three cold trials, the three warm repeats and a fresh full export. So do the five shuffled fresh-process seeks stitched in frame order: `[192, 264)`, `[300, 360)`, `[0, 130)`, `[264, 300)` and `[130, 192)`. The resumed Godot job matches too. The three 1080p close-ups match each other.
- **Edits change only what they should.** For each edit and backend, the frames that differ from the base film are exactly the frames where Director's evaluator state changes:

  | Edit | Changed frames |
  | --- | --- |
  | `spot+12` | `[60, 83)` |
  | `mum+12` | `[207, 223)` |
  | `reply+12` | `[276, 288) [289, 295) [299, 316)` |
  | `voice` | `[276, 279) [280, 287) [295, 298) [300, 302)` |
  | `camera` | `[192, 264)` |

  Pictures before frame 207 are unchanged after the Mum edit. Godot and ThorVG change the same frames for every edit, so pose and cue timing match across backends. Each revised range repeats in all three trials and equals the same slice of a fresh full export of the edited film.
- **Sound.** Receipt stem hashes show that the spot and camera edits change no stem. The Mum, reply and voice edits change only `dialogue`. Music, effects (the plate tap) and ambience keep their hashes. The returned float stems show Mum's line moved by exactly 24,000 samples (408,000 → 432,000). The other stems are sample-identical, and Milo's reply is unchanged. The camera edit and both 1080p close-up runs keep the close-up's range PCM hash. Both backends mix identical film PCM.
- **No shimmer on holds.** At every frame whose evaluated state equals the previous frame's, the raw pixels repeat exactly. That covers 196 held frames at 960 × 540, 58 in the 1080p close-up and 70 in the 1080p reply, on both backends. This rules out temporal noise. It does not judge edge quality, which is covered below.
- **Godot recovery.** A full job was cancelled 8.4 s into its attempt. The resubmission reused 192 verified frames (wide and medium), rendered the rest and matched the full film exactly.
- **ThorVG recovery.** The original 960 × 540 attempt finished before cancellation reached the worker. A separate 2560 × 1440 run was cancelled mid-render and published nothing. Resubmitting the same job reused 208 of 360 frames, including 16 from the interrupted close-up. A control with a different title reused zero. The frame hashes, PCM and MP4 matched exactly (movie SHA-256 prefix `77420b3a5f0ea2a5`). The three extra jobs are excluded from timing summaries.
- **Audio ranges.** All 75 published jobs in the main comparison matched the corresponding full film's PCM slice. For each edit, the four aligned hard cuts use the same full-length stereo bus. We checked those returned buses for equality, mastered one in memory, verified its 24-bit hash against the full export and compared the relevant slices at 2,000 samples per frame. Both 1440p jobs also matched the base PCM. This checks audio before AAC compression.

## Speed

Times are medians with the range in brackets, in seconds, over three trials. Three layers are reported separately:

- **Director** is `timing.json` on the worker: pictures, score, conversion and verification.
- **Attempt** runs from the coordinator's claim to its end. It adds worker startup, input checks, result upload and coordinator verification.
- **Creator wait** runs from the start of `farmctl submit` to the end of a verified fetch, as the editor measured it, polling status every 0.25 s.

| Job | Godot Director | Godot pictures | Godot creator wait | ThorVG Director | ThorVG pictures | ThorVG creator wait |
| --- | --- | --- | --- | --- | --- | --- |
| Full film, cold pictures | 11.45 [11.39–14.21] | 9.45 [9.32–11.32] | 26.05 [25.74–26.50] | 3.17 [3.15–3.40] | 1.53 [1.49–1.59] | 17.55 [16.93–17.73] |
| Full film, warm | 3.61 [3.45–3.99] | 1.56 [1.52–1.73] | 17.97 [17.53–18.94] | 2.65 [2.51–3.61] | 0.90 [0.87–0.90] | 16.55 [16.04–17.13] |
| `spot+12`, 96 frames | 4.11 [3.85–5.49] | 2.64 | 18.84 [18.19–19.39] | 1.43 [1.42–1.49] | 0.37 | 15.79 [15.63–16.07] |
| `mum+12`, 72 frames | 3.70 [3.47–3.94] | 2.21 | 18.39 [18.05–18.51] | 1.36 [1.25–1.37] | 0.34 | 15.34 [15.01–15.69] |
| `reply+12`, 96 frames | 4.37 [3.79–5.57] | 2.50 | 19.56 [18.51–20.12] | 1.39 [1.34–2.34] | 0.41 | 15.51 [14.97–16.93] |
| `voice`, 96 frames | 3.86 [3.85–4.21] | 2.50 | 18.22 [17.57–18.82] | 1.42 [1.40–1.44] | 0.41 | 16.33 [15.69–16.64] |
| `camera`, 72 frames | 3.57 [3.41–3.59] | 2.10 | 17.89 [17.57–17.89] | 1.28 [1.28–1.32] | 0.34 | 15.47 [15.31–15.50] |
| 1080p close-up, 72 frames | 7.00 [6.36–8.95] | 4.71 | 21.36 [20.64–23.45] | 2.40 [2.31–2.44] | 0.86 | 16.36 [16.19–16.65] |
| 1080p reply, 96 frames (n = 1) | 10.39 | 7.43 | 21.86 | 2.97 | 1.19 | 20.13 |

- **Attempt overhead.** The attempt adds about 3.5–4 s over Director on both backends. The cold full attempt is 15.16 [15.13–19.05] s on Godot and 7.09 [6.76–7.10] s on ThorVG. A revised close-up attempt is 7.92 s on Godot and 4.86 s on ThorVG.
- **Conversion.** Compose plus assemble-and-mux is about 1.5 s for Godot and 1.2 s for ThorVG on a full film, and 0.7–1.0 s on a revision. Godot's PNG-sequence decode happens inside its picture time and is not split out. The score took about 0.02 s per shot when cached. A newly edited sound plan was computed once and then cached or shared.
- **Transfer.** Main submissions uploaded 0–5,218 bytes except for the first replacement voice upload (111,544 bytes). Trial downloads were 177,015–803,309 bytes. Across all 75 published jobs, downloads ranged from 94,736 to 139,051,123 bytes including the full exports with stems. The submit CLI took about 1.2 s and fetch about 0.4 s on typical revisions.
- **Queue.** Across the 75 published jobs in the main comparison, submission to claim took 0.53–9.83 s, median 8.6 s. Waiting for the idle worker to claim a job accounted for the largest share of a typical revision's turnaround.

**Against the proposed targets.** On the worker, a three-second revised preview finishes well under 10 s on both backends, by Director time and by attempt time. The first complete 15-second preview finishes well under 60 s on both, at every layer. The creator's submit-to-fetch wait for a revised preview is 15–20 s, so **neither backend meets 10 s end to end**. Most of the gap is the 8.6 s idle claim latency, plus about 1.6 s of CLI time. Without the queue wait, Godot revisions would take about 9.5–11.2 s and ThorVG about 6.6–7.5 s.

## Creative review

These come from decoded frames of the fetched movies, watched for planted feet, eyes, contact, layer changes, the freeze, the pause and lips. The decoded contact sheets are in the evidence folder.

**Shared performance defects.** These are authored and appear identically in both backends, so they do not affect the renderer choice.
- **Foot sliding in the walk.** Root `x` is one linear blend over frames 1–79. The `planted` poses at 34 and 74 do not hold it, so the feet slide while planted. Decoded frames show the dark foot edge moving 26 px between frames 40 and 45.
- **Paw and biscuit pop at 236.** `hide` steps `arm_l` and `paw_l` behind the body with no in-between. The biscuit vanishes in one frame instead of being tucked away.
- **Lip sync is small in the reply framing.** At zoom 2.2 the mouth is only a few dozen pixels wide even at 1080p. The closed-mouth frames 280–286 and 295–299 read as a closed line at 1080p and are hard to read at 960 × 540.
- **Dead holds.** The freeze is pixel-identical for frames 211–235 (about 1 s), and the pause is pixel-identical for frames 304–329, before the crumb falls at 330–340. Neither hold has a blink or a breath, so they read stiff rather than comic.
- **The walk.** It reads as a slow glide with little step cycle.
- **What reads correctly.** The paw contacts the biscuit at 168, and the biscuit stays with the paw across the cut at 192. The eyes find the biscuit at 60–83. The ears start rising three frames after Mum's call (frame 207 in the base film, 219 in the edit).
- **How this was reviewed.** The review used decoded frames and contact sheets. Nobody watched the movies at normal speed or muted, so a real-time viewing is still owed.

**Renderer differences.**
- At 1080p, Godot's ear, eye, nose and mouth outlines are visibly stair-stepped. Its adapter runs without MSAA or polygon antialiasing. ThorVG's edges are antialiased.
- For adjacent 1080p frames with identical raw hashes, the worst mean decoded edge change was 0.228 luma codes for Godot and 0.032 for ThorVG, and p99 of 6 and 1. That reflects codec stability on harder edges, not motion shimmer. Raw holds are exact on both.
- Otherwise the two backends match side by side in pose, contact, layer order and timing.

## Against the rubric

| Rubric item | Godot | ThorVG |
| --- | --- | --- |
| Performance and acting | Timing matches. Walk, hide and holds need work. | Same issues. Real-time review remains open for both. |
| Repeatability within a backend | Passes, including resume. | Passes, including 1440p resume. |
| Editing | Passes. | Passes. |
| Speed on the worker | Passes. | Passes. Director time is 2.7–3.6× faster on cold pictures. |
| Speed end to end, under 10 s for a revised preview | Misses. | Misses because of queue latency. |
| 1080p outline | Aliased. | Clean. |
| Worker deployment, per the [Godot](cartoon_godot.md) and [ThorVG](cartoon_thorvg.md) adapter docs (this run only shows that worker-03 rendered both) | Needs a logged-in, unlocked GUI session with the display awake. Fails closed on a locked screen, a sleeping display or an occluded window. | CPU only and runs headless. Builds from a pinned tarball into the user cache. |
| Rigging and author time | Godot's cutout editor is not in this pipeline. Both backends render Director's JSON rig, so no author time was saved or measured. | Needs Aether-owned deformation, curves and pivot/socket tooling later (see the [ThorVG limits](cartoon_thorvg.md#limits-and-the-extra-work-thorvg-needs)). |

The plan says to prefer Godot only if its rigging workflow saves author time. That has not been shown. The choice therefore rests on measured speed, 1080p edge quality and the documented deployment requirements. On those, ThorVG's simpler deployment and direct per-frame access outweigh its future rigging work for now. If a later Godot-editor authoring path proves real author savings, revisit this decision with a measured study.

## Not measured, and limits

- **Not measured.** Peak memory, scratch-space use, setup time and artist time to rig or revise. No worker-side resource metrics were collected, and no remote commands were run. No number above estimates them.
- **Dialogue is synthetic.** Both of Milo's takes are formant-synthesized stand-ins with real Rhubarb 1.14.0 cues. They test timing, closures and replacement, not lip-sync quality on a human performance.
- **Scope.** One film, one worker (M4 Pro), three trials. The medians are small samples. Timings include worker claim polling and editor CLI startup, as noted above.
- **Godot settings.** Godot's aliasing reflects the adapter as pinned, which uses no MSAA. Antialiasing was not tried, because that would change the adapter identity and its exact-hash guarantees.
- **Remaining work.** Reduce idle claim latency, then repeat the end-to-end preview benchmark. Fix the authored walk, hide and holds before judging the performance in real time with sound and muted.

## Reproduce

The [harness](cartoon_f5.py) prepares variants and validates them with Director, then submits and fetches jobs serially. Only the worker renders. The optional `recovery` command adds the three 1440p jobs after the main run. If the original ThorVG cancel missed and the extra proof is absent, the report lists a gap. Review both the failures and gaps in `report.json`. All timing and hash checks use fetched evidence. Creative observations require decoded inspection.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
f5() { uv run --frozen --project resonance python -B -m director.cartoon_f5 "$@"; }
LIB=/path/to/biscuit/library   # with the synthetic WAVs from examples/biscuit/speech_synth.py
OUT=/path/to/internal-disk/evidence
f5 variants --library $LIB --out $OUT
f5 run --library $LIB --out $OUT --release /path/to/farm-release   # needs an online worker named worker-03
f5 recovery --library $LIB --out $OUT --release /path/to/farm-release
f5 report --library $LIB --out $OUT                                # writes report.json; exits with its failures
uv run --frozen --project resonance python -B -m unittest tests.test_cartoon_f5 -v
```

`run` resumes after the last job it fetched. The Godot full jobs return score stems, about 130 MB each, so keep about 1 GB free.
