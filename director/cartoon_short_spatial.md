# 1.5F · Quite calmly opening

The comparison uses the archived 1.4E **directed** wide shot at source frames [0, 120), 24 fps, from the [original short](cartoon_perform.md#14e--quite-calmly). Milo and Juniper walk to the table, with the muffin on the cake stand, and Milo begins his line at frame 70. Every take uses the same baked actor keys, prop attachments, timings, dialogue, Foley, ambience and score. Farm trims a one-clip edit over the original 30-second source clock.

| Take | Picture change |
| --- | --- |
| Original | Byte-for-byte original directed project and Library pins, including its original wide and push-in |
| Flat | Adds 10 stage units of lateral travel over the push's eased progress and pins the depth-tagged park art |
| Parallax | Same flat camera keys and art pins, with strength 0.32 anchored to frame 0 |
| Staged | Same parallax, with the table and right hedge above the lower silhouettes and below faces and near paws. The stand and muffin paint above the table |
| Optics | Same staging, with radius 1.5 focus on the action plane and 0.12 haze toward `#d8eaf4` |
| Seek | Optics at [70, 71), with an independent cold picture key |

The sole Library addition is `sets/park_tea@2` in the scratch copy. It annotates the original scenery layers with depth and preserves the drawings, sockets, pivots and base paint order. The table and stand share depth 0.5 with the actors and supported muffin. The flat and parallax takes use the same depth-annotated version so their picture comparison isolates the parallax projection. The original file, Library and prior evidence are read-only inputs. All five original pinned WAVs are required because the sequence resolves the full locked project. The source performances are working LibriVox voices with US public-domain provenance. The comparison is for private review.

## Worker-03 results

ThorVG identity `c980b9134e9fcb64189e37acc339ce3a6f9d04f99fb99049598862543a9102d3`. The worker engine refreshed to published main `d010d278f97d32604eb963329d705f8053d3188a`. Its worker package separately advertised `2b6ed28cea58da5d4f5d3b30fb1d55c178bb4d73`. The final jobs ran serially on the Apple M4 Pro and reused zero picture frames.

| Take | Farm job | Sequence time |
| --- | --- | ---: |
| Original | `322bfb660c90e3ad0d407ca1046980cf` | 4.01 s |
| Flat | `efd13622b50c6bc80ae883907945784a` | 3.29 s |
| Parallax | `67e39bc465b36cc0e215813b39987c14` | 3.32 s |
| Staged | `f3514d795aecae2b705ce1acc0099500` | 3.53 s |
| Optics | `f16e6aa8b8dd1d61464fa6550789f5c7` | 8.28 s |
| Seek | `e325dfd7fe22266d78eac0c604b12bcf` | 0.93 s |

- **Source fidelity.** The replay reproduces all 120 archived 1080p raw frame hashes from 1.4E job `cb207f11fc42808be71c73e10b5f066c`, with identical opening RGBA and source score, stems and onsets. All five full takes have identical 240,000-sample-per-channel range PCM, SHA-256 `979e272b57f601c2c04ad070508d2e11726daa5f9e60951a0c4ba1a008a11179`.
- **Picture changes.** Adding the lateral travel changes 71 frames, [49, 120). Flat and parallax match through frame 48 and differ on each frame of the same 71-frame span. Staging changes 112 frames and optics change all 120. A saved preliminary hedge-only staging trial changed zero hashes, so the final staging also keys the original table and stand.
- **Cold seek.** Frame 70 matches the optics take, raw RGBA SHA-256 `a0d5c45581371b7c12745507ee5a2508cacc2f18c8b7f28063c1675df584ca89`. The receipt also confirms the correct source range and the same full-source score identity.
- **Publication.** Worker-03 rendered, encoded and generated the decode receipts for the 1920×1080 H.264 video and 48 kHz stereo audio. The editor-hosted Farm coordinator independently decodes uploads as part of its mandatory publication integrity gate. The receipt comparison reads JSON and checks artifact hashes.
- **Review limits.** Raw frame differences measure picture changes. Normal-speed readability, perceived footing, edge coverage and the look of the optics are pending worker-side visual review. Farm exposes render jobs and their receipts. A worker shell was unavailable for visual inspection and unit tests. The timings are single runs and include sequence work but exclude worker refresh and upload.

## Reproduce

Run the editor commands from the repository root with an existing Farm editor profile and a trusted 1.4E archive. Its `bake/directed/short.json`, `library/` and `remote/hd/{attempt,farm,receipt,frames}.json` are required. The author checks the original bake SHA and every locked Library file before copying them. See [the 1.4E reproduction procedure](cartoon_perform.md#14e--quite-calmly) for how the original bake and Library were created. A new authoring directory creates a fresh title nonce for the comparison takes. The exact original is deliberately replayed with its original title.

```sh
py() { rtk uv run --frozen --project farm python -B "$@"; }
archive="$HOME/.aether/verification/short14e.N0b1R6ia"
run=$(mktemp -d "$HOME/.aether/verification/short15f.XXXXXX")
py -m examples.biscuit.short_spatial author "$archive" "$run/inputs"
py -m examples.biscuit.short_spatial farm "$run/inputs" "$run/results"
py -m examples.biscuit.short_spatial_report "$archive" "$run/inputs" "$run/results"
```

The runner checks the idle Farm, advertised worker and backend, and published main before each new submission. Each job must publish and fetch before the next starts. The results directory persists the job IDs, worker inventories, status, logs and fetched artifacts. Use the same input and results directories to resume a known job or interrupted fetch. If only a `.submitting` marker survived an interrupted submit, reconcile the job with `farmctl jobs` and its frozen file hashes before restoring the `.job` ID or retrying a confirmed unaccepted submission. If a process died with `.running` present, clear that marker only after confirming the runner has exited. The command pins the measured engine by default. To repeat on a newer published main, pass its full SHA as `--engine` to both commands. Use `--identity` on both if the worker advertises a different ThorVG identity.

Open `results/<take>/movie.mp4` on the worker for creative inspection. Compare original and staged at normal speed, then step flat and parallax around frames 48, 70 and 84. Follow the two pairs of feet, cake stand, muffin and faces, inspect both canvas edges, then compare staged and optics on the same source frames. Keep the movies, Library snapshot, logs and `verification.json` outside Git.
