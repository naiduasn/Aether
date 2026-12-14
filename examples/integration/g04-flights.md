# G0.4 · Bounded frames in flight

Based on [G0.3](g03-residency.md) at `edd06b0`. Build and install the pinned environment as in [GPU setup](GPU.md). Run from the checkout root with new directories.

```sh
make build/core
"$py" -m examples.integration.residency build/g04 --max-flights 3
"$py" -m unittest tests.resident tests.flights tests.gpu examples.integration.test_recovery examples.integration.test_production tests.core
```

The comparison takes the exclusive advisory lock at `/tmp/aether-gpu-trials.lock` before launching any window. Add `--repeats 4` to rotate all four starting positions. Add `--long` for both complete overlap windows if there is sufficient disk space. The range profiler itself does not lock the GPU. For a single experiment followed by a warm serial audit, run these in isolation.

```sh
"$py" -m examples.integration.gpu build/join build/cold.json --range 1014 1018 --flights 3
"$py" -m examples.integration.gpu build/join build/warm.json --range 1014 1018 --flights 0
```

## Ordering and recovery

Zero is the unchanged one-shot mode. Widths 1–3 use a single volume host per cold range. Each lane owns a socket, queue, two pipeline slots, one texture with mip levels, one input buffer and one framebuffer. A lane waits for each sample batch before submitting the next. Requests carry the existing absolute frame, seed, exposure and shader inputs. Transport tickets distinguish adjacent requests even at the same frame. No timings or lane IDs enter the sealed records.

At most N scheduled rows are outstanding, including cache hits and completed rows awaiting consumption. A slow head blocks the window. At 1920 × 804 the RGB buffers occupy 18,524,160 bytes per lane on the host, with up to one response of that size per lane in Python. These counts exclude EXR work, driver allocations, socket buffers, snapshots and textures. Resources are duplicated per lane. This bounds the working set without a cross-lane eviction protocol.

Core prepares the request after cache validation and returns a synchronous publication function. Only transport work runs on Python worker threads. The owner consumes results in schedule order, checks the host, publishes through the existing EXR and receipt functions, and compares the outgoing witness with the incoming frame. On failure the scheduler cancels outstanding work and reaps the process. Use the same range and cache with a new report and zero flights to resume. No automatic fallback contaminates the measurements. A failed run may leave independently verified entries but no new ready log.

The ordering tests force the second reply to return before the first at frame 1016, then check witness order. A separate injected second-request failure at 432 checks that only the first witness was sealed, serial resume completes the remaining rows, and a subsequent warm three-lane pass needs no host session.

## Measurement boundaries

Elapsed time covers both fresh child processes through verified exit, including witnesses and report writes. Incoming fps counts eight IDs per smoke trial. Per-row wall time includes queueing and ordered retirement. Native time runs from submission through complete pixel receipt, including session launch on the first miss. `completed_s` is relative to the first submission within each range. GPU and setup durations can overlap across lanes. Do not sum them to estimate utilization. No movie export, M4 Pro measurement, farm change or production default change.

## M2 smoke results

[Raw report](proof/gpu/m2-g04.json) on the 16 GiB Apple M2, 1920 × 804, 2 spp, seed 15, batch 1, [430,434) and [1014,1018). One fresh trial per mode in table order.

| Mode | Verified seconds | Incoming fps | Relative speed | Sum of setup seconds |
| --- | ---: | ---: | ---: | ---: |
| Serial | 21.851 | 0.366 | 1.000× | 0.0593 |
| One lane | 21.150 | 0.378 | 1.033× | 0.0115 |
| Two lanes | 21.485 | 0.372 | 1.017× | 0.0286 |
| Three lanes | 20.024 | 0.400 | 1.091× | 0.0442 |

All 48 rows had GPU timing. Within the build all ordered keys, pixel and EXR hashes matched the serial control and corresponding ready logs. Frame, part, witness, pixel and EXR identities also matched the G0.3 and [original G0.2](proof/gpu/m2-smoke.json) serial trials across different builds. The new host, driver and adapter hashes intentionally change the cache keys.

Three lanes completed in ticket order 2, 3, 1, 4, 5, 6 around 432 and 2, 3, 1, 5, 6, 4 around 1016. Both ready logs retained schedule order. Two lanes also completed out of order in both windows. Three lanes had the shortest time here. The order was fixed, the system shader cache was uncontrolled, and these tiny windows cover four of forty witnesses. Retain serial pending rotated, longer and full-film verification.
