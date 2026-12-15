"""Resonance: offline audio for Aether films. Sample playback, synthesis, mixing, reverb and WAV export.

Randomness comes only from the numpy Generator a caller passes in. stream() derives an independent
Generator per stable event ID and purpose, so an edit to one event cannot change another's draws.
composer keeps a locked motif apart from harmony, tempo, phrasing and instruments.
conductor maps authored emotional beats on the picture clock to arrangement, orchestration, dynamics and silence.
foley synthesizes droplet impacts, rustle, rain, a stream, wind and thunder.
tune (import resonance.tune) plays scheduled notes on a small self-contained pitched instrument.
spatial places a source along exported paths: panning, distance, Doppler, delay and reflections.
studio exports post-gain, pre-master stems that sum to the bus, rebuilds a mix from them and checks the result.
"""

from .conductor import Caesura, Conductor, Mood
from .composer import Arrangement, Harmony, Motif, Note, Phrasing, Tempo, Voice, bass, broken, drops, pad
from .foley import SURFACES, bubble, flow, impact, rain, rustle, thunder, wind
from .dsp import RATE, clip, drift, env, filt, freq, noise, norm, partials, pi, rms, time
from .master import master, pcm_sha256, write
from .mixer import At, Mixer
from .reverb import hall, hall_ir, reverberate
from .sampler import Bank, pitch_of
from .spatial import AIR, OPEN, SEA, WATER, Environment, Path, Plane, delay_samples, place, underwater
from .streams import STREAM_VERSION, stream, stream_digest
from .studio import STEMS

__all__ = [
    "RATE", "STEMS", "STREAM_VERSION", "SURFACES", "Arrangement", "At", "Bank", "Caesura", "Conductor", "Mood", "Harmony", "Mixer", "Motif", "Note", "Phrasing", "Tempo",
    "Voice", "bass", "broken", "drops", "pad", "clip", "drift", "env", "filt", "freq", "hall", "hall_ir",
    "master", "noise", "norm", "partials", "pcm_sha256", "pi", "pitch_of", "reverberate", "rms", "stream", "stream_digest",
    "time", "write", "bubble", "flow", "impact", "rain", "rustle", "thunder", "wind",
    "AIR", "OPEN", "SEA", "WATER", "Environment", "Path", "Plane", "delay_samples", "place", "underwater",
]
