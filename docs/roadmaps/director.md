# Director · Timeline roadmap

[All roadmaps](../../README.md#roadmaps)

**Current baseline — timing lives in each example.** *Windward* specifies timing in its [camera shader](../../examples/windward/flight.metal), [score](../../examples/windward/music/score.py) and [export script](../../examples/windward/render.zsh). Director is a proposed lightweight way to share those decisions. All milestones below are planned.

**First priority — D0.1 Clock and cues.** Agree on time, duration and event identity before adding automation. A timeline should be readable and testable without a GPU, instrument samples or a finished film.

## Milestones

### D0.1 · Clock and cues

Define a small versioned document with a project ID, duration, rational frame rate, audio sample rate and named events. Preserve exact cue times until export. Number frames and samples from zero and treat range ends as exclusive.

**Proof** — Describe *Windward* at 24 fps and 48 kHz. Its 36 seconds contain 864 frames and 1,728,000 sample positions per channel. The reveal at 21.40 seconds falls **inside frame 513**, at sample **1,027,200**. Keep the original time when exporting audio so the cue retains its subframe position.

### D0.2 · Validation and exports

Validate IDs, units, time ranges, references and event order. Export frame ranges for picture and sample positions for sound. Specify how to round events between samples and how to select a containing frame.

**Proof** — Reject duplicate IDs and cues outside the film. Test time zero, an exact frame boundary, a subframe cue, the final valid sample and the exclusive end. Include a fractional frame-rate fixture to detect cumulative drift.

### D0.3 · Motion and markers

Represent segments, camera markers and optional source and listener paths. Declare coordinate units and transformations between local spaces. Keep the original event time available when an audio effect applies a propagation delay.

**Proof** — Export the three *Windward* tower passes and the gate reveal from one fixture. Verify the expected pass order and direction, then check that changing coordinate origins leaves the relative source position continuous.

### D0.4 · Revision and synchronization

Track the timeline revision used for each preview, frame range and audio stem. Support retiming a segment while keeping selected cues fixed. Show which outputs became stale.

**Proof** — Move one impact by 0.5 seconds at 24 fps and 48 kHz. Confirm that both exports move by 12 frames and 24,000 samples respectively. Flag mismatched revisions and preserve unrelated cues.

### D1.0 · Production handoff

Deliver the approved timeline, cue sheet and synchronization report for *The Last Drop*. Read project settings from the timeline when checking a finished export.

**Proof** — Verify that every frame and audio interval is accounted for, including after a resumed render. Review impact, delayed thunder and orbital silence in the encoded film. A timing discrepancy should identify the affected cue and its expected and observed time.

## Scope

Director owns **when** an event happens and how that time maps to picture and audio. It leaves camera optics and rendering to Aether, and musical interpretation and sound propagation to Resonance. Keep the first implementation file-based. A visual editor, task scheduler and general scene graph are outside this roadmap.
