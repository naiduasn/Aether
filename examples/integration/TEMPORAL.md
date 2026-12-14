# The Last Drop · what moves between samples?

[Watch 4 and 32 spp together](proof/temporal/temporal.mp4) · [Frame measurements](proof/temporal/deltas.csv) · [Render ledger](proof/temporal/runs.csv) · [Process times](proof/temporal/process.csv)

The earlier probe could show a bright reflection at 589 but could not say how much it flickered. Now the two sides follow exactly the same 47 shutter centres at 24 fps. Each side shows the whole frame above the marked 640 × 320 region at native size. The silent comparison cuts from contact (257–268) to the river (583–594) to the storm (988–1010). Pause or loop this short clip. Use the EXR measurements for fine differences. The compact comparison uses 8-bit H.264 and the full-size viewing copies use 10-bit H.264.

## Try one shot

Build Core and use the [linear environment](LINEAR.md#reproduce-on-apple-silicon) with OpenEXR, Pillow and NumPy. Point the new directory at local storage with free space. Keep a single writer and leave the cache unchanged during inspection.

```sh
work=$(mktemp -d /Volumes/CodebaseSSD/Projects/codebase/Aether/build/temporal.XXXXXXXX)
export UV_CACHE_DIR="$work/uv"
make build/core
uv venv --python 3.12.9 "$work/env"
py="$work/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 OpenEXR==3.5.5 pillow==13.0.0
"$py" -m examples.integration.production "$work/try" {583..594} --spp 32 > "$work/river.jsonl"
"$py" -m examples.integration.excerpt "$work/try" "$work/river.jsonl" 583 595 "$work/river.mp4" --spp 32
```

Use absolute IDs and an exclusive stop. Rerun production after an interruption, writing a new complete log. The exporter expects both rows for every overlap, checks schedule, settings, camera, pose, sealed keys and hashes, reads every EXR through OpenEXR and sends only the incoming image to the grade. A missing row, mismatched pair or nonfinite component fails the run. The existing tracked exposure and viewing transform apply after linear accumulation. The exporter checks consistency within a trusted local cache. It does not compare shader digests to your current checkout. Re-run production against the intended sources before delivery. The exporter publishes a new file only after encoding succeeds, so a failed read leaves the destination free for a retry.

## Rebuild this experiment

Use the same environment and a fresh measurement cache. Allow about 10 GB plus environment and temporary space. Run without other GPU work. This bounded experiment took about 100 minutes here. The grid starts a third pass if two processes take less than 30 minutes. Check the actual GPU and wall sums on faster devices.

```sh
"$py" -m unittest examples.integration.test_temporal examples.integration.test_production examples.integration.test_cache examples.integration.test_integration
for stage in grid shots warm; do
  caffeinate -i "$py" -m examples.integration.measure "$work" "$stage" || break
done
"$py" -m examples.integration.temporal "$work" "$work/view"
"$py" -m examples.integration.budget "$work/view"
for file in "$work"/view/*.mp4; do
  ffprobe -v error -count_frames -show_entries stream=width,height,pix_fmt,nb_read_frames,r_frame_rate "$file"
done
```

Run `python3 -m examples.integration.budget examples/integration/proof/temporal` to summarize the deposited CSVs without rendering. Job names identify the grid seed, joins (4 spp, seed 15), or cut sample count and seed. Each process writes a JSONL, GPU log and wall time. Keep those together. The budget checks job names, frame order, owners, witnesses, unique render keys and the comparison schedule. GPU times are associated by position, so a reordered timing log may give plausible but wrong results. Use another output directory to repeat the audit. The measurement harness uses exclusive log creation to prevent mixing retries with fresh timings.

## What the experiment isolates

The pinhole focal length is 1.05 image widths. At 1920 wide, a single pixel subtends about 1/2016 radians near centre. [World](../world/river.metal) still passes 1/1008 to the height trace and distance/1008 to the material and water. At 100 m that is 9.92 cm versus 4.96 cm, enough to move through the 6–36 cm stone fade. [Atmosphere](../atmosphere/flight.metal) uses max(32 m, start/1008) in the march. Below 32.256 km the floor already dominates for positive starts. At 100 km the two widths would be 99.2 and 49.6 m, a mip apart where unclamped. Projected shadows have their own widths. Changing these can change geometry and shading. We kept them fixed across both runs. More samples resolve the existing filtered scene and cannot restore detail removed by those widths.

We varied only spatial Philox count. Zero shutter, tracked camera, scene, frame IDs and grade are identical. At each count seeds 15 and 37 are independent. Within one seed the first four samples are shared across counts. For each pixel take the signed adjacent change in graded Rec.709-weighted RGB on a 0–255 scale, A and B for the two seeds. Average (A−B)²/2 for the estimated single-run noise power and A×B for repeatable change power, then take square roots across all pixels and transitions in each shot. Exclude jumps between shots. This isolates random variation from repeatable camera, surface, exposure and shading changes. Repeatable aliasing or model errors also survive. Two seeds give an estimate, with no ground truth or independent confidence interval. Bright counts in the CSV use RGB mean above 220 in the crop, including rocks.

## What changed

| Shot | Full noise RMS, 4 → 32 | Crop noise RMS, 4 → 32 | Crop repeatable RMS, 4 → 32 | Mean GPU seconds, 4 → 32 |
|---|---:|---:|---:|---:|
| Contact | 0.456 → 0.162 | 0.870 → 0.307 | 16.76 → 16.76 | 1.92 → 15.34 |
| River | 5.092 → 1.801 | 5.080 → 1.792 | 39.56 → 39.64 | 2.63 → 21.01 |
| Storm | 0.437 → 0.154 | 0.794 → 0.277 | 8.94 → 8.94 | 3.89 → 32.47 |

**The improvement is small at playback speed.** River crop noise falls about 65% for roughly eight times the GPU cost. Even at 4 spp it accounts for only about 1.6% of total crop change power. Rocks move roughly 40 pixels per frame. The repeatable term includes that camera motion and cannot identify glint aliasing by itself. The observed inverse square root trend predicts about 3.6 levels at 8 spp and 2.5 at 16 spp in this crop. Neither intermediate count was tested on these consecutive shots. The glints still move around the rocks. At 584 the two seeds give 108 and 116 bright crop pixels at 4 spp, then 100 and 103 at 32. The threshold itself is sensitive to antialiasing. The contact ring remains small and differences in the cloud edge are subtle in the decoded proof. No filtering across time was applied.

At 32 spp, mean graded luma rises 118.96 → 138.51 (988–994), 144.64 → 159.43 (999–1004) and 163.96 → 175.37 (1007–1010). At these endpoints the seeds differ by less than 0.001 level and both counts agree within 0.003. More spatial samples will not remove those rises. An independent check found that mean linear luma already rises from about 0.178 to 0.383 across frames 988–1010 while exposure changes only from 0.996 to 0.993. The rectangular blocks in the compact movie’s fog at 1010 are absent from the EXR. The excerpts leave orbital shimmer and artistic acceptance open.

## A sustained sample of the minute

Apple M2, 16 GB, macOS 26B131, 1920 × 804, one sample per dispatch, 32 spp. No other GPU tests ran during the grid. We took frame 8 of every second and visited seconds in steps of 23 modulo 60. Both passes used the same order, with fresh keys for seeds 71 and 72. This gives two observations per pose, only 60 distinct poses. Handles at 440 and 1016 add two outgoing renders each pass.

| Pass | Process wall s | GPU s | Verified reuse s |
|---|---:|---:|---:|
| Early | 1147.39 | 1105.89 | 39.25 |
| Late | 1147.93 | 1106.50 | 38.17 |

38 min 15 s wall, 36 min 52 s summed GPU. Wall rose 0.05% on the matched second pass. No thermal warning was reported by `pmset -g therm` at either end. That supplies no continuous temperature or clock trace. Compiler and system file caches were uncontrolled. Cold here means empty result cache, with an already built host. A full night under other workloads or different cooling can drift further.

| Segment | Distinct IDs | Mean wall s | Mean GPU s | Max wall s | Count modeled |
|---|---:|---:|---:|---:|---:|
| Motion | 18 | 19.30 | 18.64 | 26.94 | 432 |
| World | 24 | 20.88 | 20.22 | 37.97 | 584 |
| Atmosphere | 18 | 14.16 | 13.50 | 25.80 | 424 |
| Outgoing | 2 | 21.90 | 21.24 | 27.43 | 40 |

**32 spp is a cost scenario. No sample count has been chosen.** Weighted wall gives 27,411 s including host, uploads, EXR write, validation and receipts. Add 0.64 s shared startup and 856 s for a separate read, grade, RGB48 pipe and encode through flush (slower of 27.931 s and 27.932 s for 47 frames, scaled to 1,440). That gives **7.85 h, or 9.42 h with a 20% planning allowance** for thermal drift, retries and I/O. The allowance is a planning choice. Actual variance could exceed it. A second complete verification at the observed 309.49 s per 392 outputs would add another 19.5 minutes before margin. The grade followed an audit of the same files and may have benefited from warm reads. The estimate weights the two outgoing poses equally despite the 24 and 16 frame overlaps. The grid sampled 992 and then 1016, missing a jump from 24.75 to 38.49 GPU seconds between 997 and 998 in the seed 15 excerpt. If that extra cost persists through 1015 it could add roughly four minutes. The observed storm window averaged 33.17 s wall at 32 spp. No full-cut run, delivery codec, sound mux, denoising, new shutter samples or artistic approval is included. Do not book ten hours on this estimate.

**Recovery and storage.** All 40 outgoing/incoming pairs at 432–455 and 1016–1031 matched both EXR and pixel SHA-256 at 4 spp, seed 15. All 392 fresh files passed independent OpenEXR readback. All reused at batch 2 without GPU timings. Cache verification is substantial I/O. The last part of the warm sweep overlapped readback. A separate 24-frame handle grade took 16.97 s and a 16-frame grade took 1.43 s during the first 4 spp cut, so use the quiet grid for budgeting. Those extra exports used the first 48 and remaining 32 rows of joins.jsonl with the excerpt command and ranges [432,456) and [1016,1032). Full-cut float storage with witnesses is 27.44 GB before retries or copies.

Claude Sonnet 5.5 independently exercised the existing Integration and Director suites and small-raster recovery. Two 960 × 402 frames (263 and 589, 2 spp) matched across fresh batch sizes. A flipped EXR byte, damaged frame record and truncated EXR each caused only the affected frame to regenerate with original bytes. The existing restart test covers interruption. Six review-pack-dependent Director checks were skipped in the first pass. The independent review then ran all 73 Director tests with the pack and all 23 Integration tests at the reviewed commit. All passed. The 20-second preview target and listening review remain open.
