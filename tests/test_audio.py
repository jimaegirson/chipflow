import dataclasses
import math
import unittest

from chipflow.audio.mixer import (
    note_frequency,
    render_events,
    row_seconds,
)
from chipflow.audio.samples import (
    CYCLE_LEN,
    LOOPED_SAMPLES,
    SAMPLE_NAMES,
    SAMPLE_RATE,
    get_bank,
    sample_by_name,
    sample_index,
)
from chipflow.composer.arranger import compose_section
from chipflow.composer.events import Event
from chipflow.stylecard import load_preset


def _estimate_frequency(samples, sample_rate, start_seconds=0.08, end_seconds=0.08):
    """Estimate a steady sine tone frequency from interpolated rising zero crossings."""
    start = int(start_seconds * sample_rate)
    end = len(samples) - int(end_seconds * sample_rate)
    crossings = []
    previous = samples[start]
    for index in range(start + 1, end):
        current = samples[index]
        if previous <= 0.0 < current:
            fraction = -previous / (current - previous)
            crossings.append(index - 1 + fraction)
        previous = current
    if len(crossings) < 2:
        raise AssertionError("not enough zero crossings to estimate pitch")
    return (len(crossings) - 1) / ((crossings[-1] - crossings[0]) / sample_rate)


class SampleBankTests(unittest.TestCase):
    def test_looped_waveforms_are_32_bytes_and_not_zeroed_at_wrap(self):
        self.assertEqual(CYCLE_LEN, 32)
        bank = {sample.name: sample for sample in get_bank()}
        for name in LOOPED_SAMPLES:
            data = bank[name].data
            self.assertTrue(bank[name].loop, name)
            self.assertEqual(len(data), 32, name)
            self.assertTrue(all(math.isfinite(value) for value in data), name)
            self.assertTrue(all(abs(value) <= 1.0 for value in data), name)
        # Looped samples must not get the one-shot forced-zero ending.
        for natural_nonzero in ("sine", "triangle", "bell", "organ", "warm_pad"):
            self.assertNotEqual(bank[natural_nonzero].data[-1], 0.0, natural_nonzero)

    def test_smooth_looped_waveforms_have_bounded_wrap_step(self):
        bank = {sample.name: sample for sample in get_bank()}
        for name in ("sine", "triangle", "sub_sine", "tri_bass"):
            data = bank[name].data
            steps = [abs(data[i + 1] - data[i]) for i in range(len(data) - 1)]
            steps.append(abs(data[0] - data[-1]))  # wrap step
            max_step = max(steps)
            self.assertLessEqual(
                max_step,
                0.30,
                f"{name}: max loop step {max_step} is too large for a smooth waveform",
            )

    def test_one_shots_end_cleanly_at_zero(self):
        bank = {sample.name: sample for sample in get_bank()}
        oneshots = set(SAMPLE_NAMES) - LOOPED_SAMPLES
        self.assertTrue(oneshots)
        for name in sorted(oneshots):
            sample = bank[name]
            self.assertFalse(sample.loop, name)
            self.assertGreater(len(sample.data), 100, name)
            self.assertEqual(sample.data[-1], 0.0, name)

    def test_triangle_and_shaker_assets(self):
        triangle = sample_by_name("triangle")
        self.assertTrue(triangle.loop)
        self.assertEqual(len(triangle.data), CYCLE_LEN)
        self.assertEqual(len(triangle.data), 32)
        self.assertNotEqual(triangle.data[-1], 0.0)
        shaker = sample_by_name("shaker")
        self.assertFalse(shaker.loop)
        self.assertLess(len(shaker.data), 6000)  # short one-shot noise
        self.assertGreater(len(shaker.data), 1000)
        self.assertEqual(shaker.data[-1], 0.0)
        self.assertGreater(max(abs(value) for value in shaker.data), 0.5)
        # Noise-like: many sign changes and no single dominant DC value.
        sign_changes = sum(
            1
            for left, right in zip(shaker.data, shaker.data[1:])
            if (left < 0) != (right < 0)
        )
        self.assertGreater(sign_changes, 100)


class MixerEdgeTests(unittest.TestCase):
    def test_silent_and_empty_render(self):
        card = load_preset("christmas")
        samples = render_events(card, [], 64)
        expected_len = round(64 * row_seconds(6, card.tempo_bpm) * SAMPLE_RATE)
        self.assertEqual(len(samples), expected_len)
        self.assertTrue(all(value == 0.0 for value in samples))
        self.assertEqual(max((abs(value) for value in samples), default=0.0), 0.0)
        # Silent render stays deterministic.
        self.assertEqual(samples, render_events(card, [], 64))

    def test_short_loop_and_low_sample_rate_wraps_phase_safely(self):
        card = load_preset("christmas")
        events = [Event(0, 1, "A-4", sample_index("sine"), 80, "000")]
        # At 100 Hz output, the Paula step advances >1 full 32-byte loop per
        # output sample; this used to risk an IndexError without modulo wrap.
        samples = render_events(card, events, 2, sample_rate=100)
        expected_len = round(2 * row_seconds(6, card.tempo_bpm) * 100)
        self.assertEqual(len(samples), expected_len)
        self.assertTrue(all(math.isfinite(value) for value in samples))
        self.assertGreater(max(abs(value) for value in samples), 0.0)
        self.assertLessEqual(max(abs(value) for value in samples), 1.0)

    def test_rendered_64_row_duration_at_speed_6_125_bpm_is_7_68s(self):
        card = dataclasses.replace(load_preset("christmas"), tempo_bpm=125)
        events = compose_section(card, 1, 1)
        samples = render_events(card, events, 64, speed=6)
        self.assertEqual(len(samples), 338688)
        self.assertAlmostEqual(len(samples) / 44100.0, 7.68, places=9)

    def test_rendered_pitch_uses_paula_period_semantics(self):
        card = dataclasses.replace(load_preset("christmas"), tempo_bpm=125)
        events = [Event(0, 1, "A-4", sample_index("sine"), 80, "000")]
        samples = render_events(card, events, 8, speed=6)
        estimated = _estimate_frequency(samples, SAMPLE_RATE)
        expected = note_frequency("A-4")
        # Period 126 with a 32-byte loop and PAL clock gives 439.84 Hz.
        self.assertAlmostEqual(expected, 439.843, delta=0.05)
        self.assertAlmostEqual(estimated, expected, delta=0.5)
        self.assertLess(abs(estimated - 440.0), 0.5)


if __name__ == "__main__":
    unittest.main()
