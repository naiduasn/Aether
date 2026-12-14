"""Verify sequence timing and stereo edits with synthetic source clips."""

import unittest

try:
    import numpy as np
except ImportError:
    np = None

from director.sequence_clock import mix, plan, seek


FPS = 2
RATE = 6


def clip(clip_id, first, end, transition=None):
    result = {"id": clip_id, "first": first, "end": end}
    if transition is not None:
        result["transition"] = transition
    return result


def transition(kind="dissolve", frames=2, audio="crossfade"):
    return {"kind": kind, "frames": frames, "audio": audio}


class SequenceClock(unittest.TestCase):
    def test_cut_uses_half_open_source_ranges_on_one_clock(self):
        sequence = plan([
            clip("a", 2, 5),
            clip("b", 7, 9, transition("cut", 0, "incoming")),
        ], 24, 48000)

        self.assertEqual(sequence["frames"], 5)
        self.assertEqual(sequence["samples"], 10000)
        self.assertEqual(len(sequence["clips"]), 2)
        self.assertEqual([seek(sequence, frame) for frame in range(5)], [
            [("a", 2, 1.0)], [("a", 3, 1.0)], [("a", 4, 1.0)],
            [("b", 7, 1.0)], [("b", 8, 1.0)],
        ])

    def test_dissolve_reports_both_sources_at_inclusive_weight_endpoints(self):
        sequence = plan([
            clip("a", 2, 7),
            clip("b", 9, 13, transition(frames=3)),
        ], FPS, RATE)

        self.assertEqual((sequence["frames"], sequence["samples"]), (6, 18))
        self.assertEqual([seek(sequence, frame) for frame in range(6)], [
            [("a", 2, 1.0)],
            [("a", 3, 1.0)],
            [("a", 4, 1.0), ("b", 9, 0.0)],
            [("a", 5, 0.5), ("b", 10, 0.5)],
            [("a", 6, 0.0), ("b", 11, 1.0)],
            [("b", 12, 1.0)],
        ])

    def test_adjacent_dissolves_share_no_frame(self):
        sequence = plan([
            clip("a", 0, 3),
            clip("b", 4, 8, transition()),
            clip("c", 10, 13, transition()),
        ], FPS, RATE)

        self.assertEqual((sequence["frames"], sequence["samples"]), (6, 18))
        self.assertEqual(seek(sequence, 2), [("a", 2, 0.0), ("b", 5, 1.0)])
        self.assertEqual(seek(sequence, 3), [("b", 6, 1.0), ("c", 10, 0.0)])

    def test_invalid_edits_raise_value_error(self):
        outgoing = clip("a", 0, 4)
        invalid_pairs = {
            "duplicate id": clip("a", 0, 4, transition()),
            "empty range": clip("b", 4, 4, transition()),
            "reversed range": clip("b", 5, 4, transition()),
            "missing transition": clip("b", 0, 4),
            "extra transition field": clip("b", 0, 4, dict(transition(), extra=True)),
            "unknown transition": clip("b", 0, 4, transition(kind="wipe")),
            "cut with overlap": clip("b", 0, 4, transition("cut", 2, "incoming")),
            "cut with crossfade": clip("b", 0, 4, transition("cut", 0)),
            "one-frame dissolve": clip("b", 0, 4, transition(frames=1)),
            "unknown audio policy": clip("b", 0, 4, transition(audio="both")),
            "overlap consumes incoming": clip("b", 0, 2, transition()),
            "overlap consumes outgoing": clip("b", 0, 5, transition(frames=4)),
        }
        for reason, incoming in invalid_pairs.items():
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                plan([outgoing, incoming], FPS, RATE)

        with self.assertRaises(ValueError):
            plan([clip("a", 0, 4, transition("cut", 0, "incoming"))], FPS, RATE)
        with self.assertRaises(ValueError):
            plan([outgoing], 24, 44100)
        with self.assertRaises(ValueError):
            plan([outgoing, clip("b", 0, 3, transition()),
                  clip("c", 0, 4, transition())], FPS, RATE)

    def test_seek_rejects_frames_outside_the_sequence(self):
        sequence = plan([clip("a", 0, 2)], FPS, RATE)
        for frame in (-1, 2):
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                seek(sequence, frame)

    @unittest.skipIf(np is None, "needs NumPy")
    def test_mix_cuts_stereo_at_trimmed_sample_boundaries(self):
        sequence = plan([
            clip("a", 1, 4),
            clip("b", 2, 6, transition("cut", 0, "incoming")),
        ], FPS, RATE)
        scores = self.stereo_scores()

        result = mix(sequence, scores)

        self.assertIsInstance(result, np.ndarray)
        self.assertEqual(result.shape, (21, 2))
        np.testing.assert_array_equal(result, np.concatenate([
            scores["a"][3:12], scores["b"][6:18],
        ]))

    @unittest.skipIf(np is None, "needs NumPy")
    def test_mix_uses_sample_weights_and_honors_dissolve_audio_policies(self):
        scores = self.stereo_scores()
        outgoing_overlap = scores["a"][6:12]
        incoming_overlap = scores["b"][6:12]
        incoming_weight = np.array([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])[:, None]
        overlaps = {
            "incoming": incoming_overlap,
            "outgoing": outgoing_overlap,
            "crossfade": ((1 - incoming_weight) * outgoing_overlap
                          + incoming_weight * incoming_overlap),
        }
        for policy, overlap in overlaps.items():
            with self.subTest(policy=policy):
                sequence = plan([
                    clip("a", 1, 4),
                    clip("b", 2, 6, transition(audio=policy)),
                ], FPS, RATE)

                result = mix(sequence, scores)

                self.assertIsInstance(result, np.ndarray)
                self.assertEqual(result.shape, (15, 2))
                np.testing.assert_allclose(result, np.concatenate([
                    scores["a"][3:6], overlap, scores["b"][12:18],
                ]), rtol=1e-6, atol=1e-7)

    @unittest.skipIf(np is None, "needs NumPy")
    def test_mix_requires_stereo_source_samples_through_the_trim_end(self):
        sequence = plan([clip("a", 1, 4)], FPS, RATE)
        score = self.stereo_scores()["a"]
        invalid_scores = {
            "missing source": {},
            "mono source": {"a": score[:, :1]},
            "short source": {"a": score[:11]},
        }
        for reason, scores in invalid_scores.items():
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                mix(sequence, scores)

    @staticmethod
    def stereo_scores():
        samples = np.arange(24, dtype=np.float64) / 100
        return {
            "a": np.column_stack((samples, -2 * samples)),
            "b": np.column_stack((0.5 - samples, 0.25 + samples)),
        }


if __name__ == "__main__":
    unittest.main()
