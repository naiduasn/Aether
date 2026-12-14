# G0.3 · Persistent Metal volume renderer

Based on `f267159`. Follow [GPU setup](GPU.md) to build Core and set `py`. Run from the checkout root. The comparison holds an exclusive advisory lock on `/tmp/aether-gpu-trials.lock`. Use a fresh folder each time.

```sh
"$py" -m examples.integration.residency build/g03
"$py" -m unittest tests.resident tests.gpu examples.integration.test_recovery examples.integration.test_production tests.core
"$py" -m examples.integration.gpu build/g03/r0-f1/430-434/cache build/warm.json --range 430 434 --flights 1
```

The experimental profiler uses one volume host per cold range. The default remains a new process per miss (`--flights 0`). To fall back after failure, repeat the profile with the same cache and bounds, a new report and zero flights. Recovery validates sealed entries. Errors propagate without silently timing retries. A request deadline covers socket sends and exact reads including startup handshake. A failed session is discarded. The ticket identifies the request independently of the frame, since a join has two renders at one ID.

The host keeps a queue, two pipelines keyed by complete source bytes, one texture keyed by dimensions and bytes, and exact-length shared input and RGB buffers. Every request rewrites parameters and starts at sample zero. Replacing a texture regenerates its mip chain. The transport sends complete snapshots, including unchanged source and volume. Only the native resources are reused. The host binary changes the existing cache identity, so start new caches when upgrading.

## M2 smoke evidence

[Raw comparison](proof/gpu/m2-g03.json). Both runs used 1920 × 804, 2 spp, seed 15, batch 1, absolute ranges [430,434) and [1014,1018). All eight incoming rows and four outgoing witnesses matched in schedule, keys, decoded pixels and EXR hashes. Two sessions compiled four pipelines total and each allocated one texture, parameter buffer and framebuffer. The real Metal transport test compares changed shader, pose values, volume bytes and buffer sizes with fresh one-shot renders and exercises process death, SIGSTOP timeout and restart.

| Mode | Verified seconds | Incoming fps | Sum of setup seconds |
| --- | ---: | ---: | ---: |
| Serial | 22.211 | 0.360 | 0.6193 |
| Resident | 20.768 | 0.385 | 0.0121 |

Setup spans input buffer allocation and fill through texture, mip, pipeline and RGB preparation. It excludes process and queue creation, source and texture transfer, compute and output. Serial ran first, with three slow initial pipeline setups. Fresh recovery folders do not clear system compiler caches. The 1.069× ratio is one smoke observation, with no adoption decision. This is M2 range evidence only. No M4 Pro trial, full film, export, utilization or peak memory measurement.

At the G0.3 build a warm pass reused all six rows at the first join. The original 47-test regression command passed. Use the G0.3 commit for its precise hashed sources. [G0.4](g04-flights.md) extends the transport and requires fresh caches after rebuilding.
