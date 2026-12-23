import math
import unittest

from chipflow.audio.mixer import (
    NOTE_ORDER,
    PAL_CLOCK,
    PROTRACKER_PERIODS,
    PROTRACKER_PERIOD_TABLE,
    SAMPLE_LOOP_LEN,
    bar_seconds,
    bars_seconds,
    bars_to_samples,
    note_frequency,
    note_to_period,
    pattern_seconds,
    period_to_frequency,
    playback_rate_hz,
    row_seconds,
    tick_rate_hz,
    tick_seconds,
)
from chipflow.composer.harmony import note_name, note_to_midi


class TimingMathTests(unittest.TestCase):
    def test_protracker_timing_at_125_bpm(self):
        self.assertEqual(tick_rate_hz(125), 50.0)
        self.assertAlmostEqual(tick_seconds(125), 0.02, places=9)
        self.assertAlmostEqual(row_seconds(6, 125), 0.12, places=9)
        self.assertAlmostEqual(pattern_seconds(6, 125, 64), 7.68, places=9)

    def test_row_length_scales_with_speed_and_bpm(self):
        self.assertAlmostEqual(row_seconds(3, 125), 0.06, places=9)
        self.assertAlmostEqual(row_seconds(6, 100), 6 * 2.5 / 100, places=9)
        bpm = 118
        self.assertAlmostEqual(row_seconds(6, bpm), 6 * tick_seconds(bpm), places=9)

    def test_pattern_equals_four_bars_at_speed_6(self):
        for bpm in (70, 110, 118, 125, 132):
            self.assertAlmostEqual(
                pattern_seconds(6, bpm, 64), bars_seconds(4, bpm), places=9
            )

    def test_bar_duration_formula_and_sample_count(self):
        self.assertAlmostEqual(bar_seconds(110), 4 * 60 / 110, places=9)
        expected = 8 * 4 * 60 / 110
        self.assertAlmostEqual(bars_seconds(8, 110), expected, places=9)
        self.assertEqual(bars_to_samples(8, 110), round(expected * 44100))

    def test_note_names_and_period_mapping(self):
        self.assertEqual(note_to_midi("C-4"), 60)
        self.assertEqual(note_to_midi("A-4"), 69)
        self.assertEqual(note_name(60), "C-4")
        self.assertEqual(note_name(69), "A-4")
        self.assertEqual(note_name(61), "C#4")
        self.assertEqual(note_to_midi("C#4"), 61)
        self.assertAlmostEqual(note_frequency("A-4"), 440.0, delta=0.5)
        self.assertAlmostEqual(note_frequency("C-4"), 261.63, delta=0.5)
        period = note_to_period("A-4")
        self.assertAlmostEqual(period_to_frequency(period), 440.0, delta=0.5)

    def test_protracker_period_table_lookup(self):
        self.assertEqual(SAMPLE_LOOP_LEN, 32)
        self.assertEqual(len(NOTE_ORDER), 72)
        self.assertEqual(len(PROTRACKER_PERIODS), 72)
        self.assertEqual(len(PROTRACKER_PERIOD_TABLE), 72)
        self.assertTrue(all(isinstance(period, int) and period > 0 for period in PROTRACKER_PERIODS))
        # Tuned ProTracker-style small-integer period values for C-0..B-5.
        self.assertEqual(note_to_period("C-0"), 3389)
        self.assertEqual(note_to_period("C-4"), 212)
        self.assertEqual(note_to_period("A-4"), 126)
        self.assertEqual(note_to_period("C-5"), 106)
        self.assertEqual(note_to_period("B-5"), 56)
        # Periods decrease monotonically with pitch.
        for left, right in zip(PROTRACKER_PERIODS, PROTRACKER_PERIODS[1:]):
            self.assertGreater(left, right)
        with self.assertRaises(ValueError):
            note_to_period("C-6")
        with self.assertRaises(ValueError):
            note_to_period("not-a-note")

    def test_paula_playback_rate_and_a4_c4_tuning(self):
        self.assertEqual(PAL_CLOCK, 3_546_895)
        expected_rate = PAL_CLOCK / (2.0 * 126)
        self.assertAlmostEqual(playback_rate_hz(126), expected_rate, places=9)
        self.assertAlmostEqual(period_to_frequency(126), expected_rate / 32, places=9)
        a4 = note_frequency("A-4")
        c4 = note_frequency("C-4")
        self.assertAlmostEqual(a4, 440.0, delta=0.5)
        self.assertAlmostEqual(c4, 261.6256, delta=0.5)
        self.assertLess(abs(1200.0 * math.log2(a4 / 440.0)), 3.0)
        self.assertLess(abs(1200.0 * math.log2(c4 / 261.6256)), 3.0)
        with self.assertRaises(ValueError):
            playback_rate_hz(0)
        with self.assertRaises(ValueError):
            period_to_frequency(126, 0)


if __name__ == "__main__":
    unittest.main()
