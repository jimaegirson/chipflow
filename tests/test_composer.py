import random
import re
import unittest

from chipflow.audio.mixer import PERCUSSION_TOKENS
from chipflow.audio.samples import SAMPLE_NAMES, get_bank
from chipflow.composer import variations
from chipflow.composer.arranger import (
    compose_bars,
    compose_endless_pattern,
    compose_section,
    context_for,
    cycle_pattern_count,
    endless_context,
)
from chipflow.composer.events import NOTE_OFF
from chipflow.composer.harmony import (
    MIDI_MAX,
    MIDI_MIN,
    build_schedule,
    chord_at,
    note_to_midi,
    parse_chord,
)
from chipflow.stylecard import PALETTE_VALUES, StyleCardError, list_presets, load_preset

PITCHED_NOTE_RE = re.compile(r"^[A-G](?:-|#)[0-5]$")


class ComposerDeterminismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = {sample.index: sample for sample in get_bank()}

    def test_same_seed_and_section_are_identical_for_all_presets(self):
        for name in list_presets():
            card = load_preset(name)
            for section_index in (0, 1, 3):
                first = compose_section(card, 42, section_index)
                second = compose_section(card, 42, section_index)
                self.assertEqual(first, second, f"{name} section {section_index}")

    def test_different_seed_changes_events(self):
        for name in list_presets():
            card = load_preset(name)
            first = compose_section(card, 1, 1)
            second = compose_section(card, 2, 1)
            self.assertNotEqual(first, second, name)

    def test_patterns_0_to_15_are_all_unique(self):
        for name in list_presets():
            card = load_preset(name)
            patterns = [tuple(compose_section(card, 1, index)) for index in range(16)]
            self.assertEqual(len(set(patterns)), 16, name)

    def test_determinism_independent_of_global_random_state(self):
        for name in list_presets():
            card = load_preset(name)
            random.seed(12345)
            first = compose_section(card, 9, 1)
            random.seed(999)
            for _ in range(10):
                random.random()
            random.seed(42)
            second = compose_section(card, 9, 1)
            self.assertEqual(first, second, name)

    def test_adjacent_patterns_never_repeat_exactly(self):
        for name in list_presets():
            card = load_preset(name)
            patterns = [compose_section(card, 7, index) for index in range(8)]
            for index in range(len(patterns) - 1):
                self.assertNotEqual(
                    patterns[index],
                    patterns[index + 1],
                    f"{name} patterns {index} and {index + 1}",
                )

    def test_all_presets_compose_valid_events(self):
        for name in list_presets():
            card = load_preset(name)
            for section_index in range(4):
                events = compose_section(card, 3, section_index)
                self.assertTrue(events, f"{name} section {section_index} has no events")
                seen = set()
                for event in events:
                    self.assertGreaterEqual(event.row, 0)
                    self.assertLess(event.row, 64)
                    self.assertIn(event.channel, (1, 2, 3, 4))
                    self.assertGreaterEqual(event.volume, 0)
                    self.assertLessEqual(event.volume, 100)
                    self.assertIsInstance(event.effect, str)
                    self.assertEqual(len(event.effect), 3)
                    cell = (event.row, event.channel)
                    self.assertNotIn(cell, seen, f"{name}: duplicate {cell}")
                    seen.add(cell)
                    role = card.channels[f"ch{event.channel}"]
                    self.assertNotEqual(role, "rest", f"{name}: event on rest channel")
                    if event.note == NOTE_OFF:
                        self.assertIsNone(event.sample)
                        if event.volume == 0:
                            self.assertEqual(event.effect, "C00")
                    else:
                        self.assertIn(event.sample, self.bank)
                        if event.note in PERCUSSION_TOKENS:
                            self.assertTrue(self.bank[event.sample].loop is False)
                        else:
                            self.assertRegex(event.note, PITCHED_NOTE_RE)
                            midi = note_to_midi(event.note)
                            self.assertGreaterEqual(midi, MIDI_MIN)
                            self.assertLessEqual(midi, MIDI_MAX)
                            self.assertTrue(self.bank[event.sample].loop)

    def test_sample_bank_covers_palette_vocabulary(self):
        palette_names = {
            sample_name
            for values in PALETTE_VALUES.values()
            for sample_name in values
        }
        self.assertTrue(palette_names.issubset(set(SAMPLE_NAMES)))
        bank = get_bank()
        self.assertEqual([sample.index for sample in bank], list(range(1, len(bank) + 1)))
        self.assertEqual({sample.name for sample in bank}, set(SAMPLE_NAMES))
        # Approximate 8-bit bank size stays far under the 500 KB architecture budget.
        self.assertLess(sum(len(sample.data) for sample in bank), 500_000)

    def test_every_active_role_gets_events(self):
        for name in list_presets():
            card = load_preset(name)
            combined = []
            for section_index in range(4):
                combined.extend(compose_section(card, 11, section_index))
            channels_used = {event.channel for event in combined}
            for channel_num, ch_key in enumerate(("ch1", "ch2", "ch3", "ch4"), start=1):
                role = card.channels[ch_key]
                if role != "rest":
                    self.assertIn(channel_num, channels_used, f"{name} {ch_key} {role}")

    def test_endless_context_reports_real_cycle_and_global_pattern_index(self):
        card = load_preset("lofi-coding")
        cycle_len = cycle_pattern_count(card)
        self.assertEqual(cycle_len, 10)
        for index in (0, 1, cycle_len - 1, cycle_len, cycle_len + 1, 2 * cycle_len):
            ctx = endless_context(card, 1, index)
            self.assertEqual(ctx.section_index, index)
            self.assertEqual(ctx.cycle_index, index // cycle_len)
            if index < cycle_len:
                self.assertEqual(ctx, context_for(card, 1, index))
            self.assertEqual(ctx, endless_context(card, 1, index))
        self.assertEqual(endless_context(card, 1, cycle_len).section_name, "intro")
        self.assertEqual(endless_context(card, 1, cycle_len).cycle_index, 1)
        self.assertEqual(
            compose_endless_pattern(card, 1, cycle_len),
            compose_endless_pattern(card, 1, cycle_len),
        )

    def test_context_section_names_follow_stylecard(self):
        card = load_preset("christmas")
        names = []
        for index in range(10):
            ctx = context_for(card, 1, index)
            names.append(ctx.section_name)
        self.assertEqual(
            names,
            ["intro", "A", "A", "A'", "A'", "B", "B", "A''", "A''", "outro"],
        )

    def test_compose_bars_truncates_to_bar_boundary(self):
        card = load_preset("christmas")
        for bars, expected_patterns in ((1, 1), (2, 1), (4, 1), (5, 2), (8, 2)):
            track = compose_bars(card, 1, bars)
            self.assertEqual(track.bars, bars)
            self.assertEqual(track.total_rows, bars * 16)
            self.assertEqual(track.patterns, expected_patterns)
            for event in track.events:
                self.assertLess(event.row, bars * 16)
        track_a = compose_bars(card, 5, 5)
        track_b = compose_bars(card, 5, 5)
        self.assertEqual(track_a, track_b)

    def test_compose_bars_rejects_bad_args(self):
        card = load_preset("christmas")
        with self.assertRaises(ValueError):
            compose_bars(card, 1, 0)
        with self.assertRaises(ValueError):
            compose_bars(card, 1, -2)


class HarmonyTests(unittest.TestCase):
    def test_chord_roots_and_qualities(self):
        major = load_preset("christmas")  # C major
        self.assertEqual(parse_chord("I", major).root_pc, 0)
        self.assertEqual(parse_chord("I", major).intervals, (0, 4, 7))
        self.assertEqual(parse_chord("ii", major).root_pc, 2)
        self.assertEqual(parse_chord("ii", major).intervals, (0, 3, 7))
        self.assertEqual(parse_chord("IV", major).root_pc, 5)
        self.assertEqual(parse_chord("V", major).root_pc, 7)
        self.assertEqual(parse_chord("vi", major).root_pc, 9)
        self.assertEqual(parse_chord("vi", major).intervals, (0, 3, 7))

        minor = load_preset("funk-pop-80s")  # F# minor
        self.assertEqual(parse_chord("i", minor).root_pc, 6)
        self.assertEqual(parse_chord("III", minor).root_pc, 9)  # A
        self.assertEqual(parse_chord("VI", minor).root_pc, 2)  # D
        self.assertEqual(parse_chord("VII", minor).root_pc, 4)  # E
        self.assertEqual(parse_chord("iv", minor).root_pc, 11)  # B
        v7 = parse_chord("V7", minor)
        self.assertEqual(v7.root_pc, 1)  # C#
        self.assertEqual(v7.intervals, (0, 4, 7, 10))

        dorian = load_preset("ambient")  # D dorian
        self.assertEqual(parse_chord("i", dorian).root_pc, 2)  # D
        self.assertEqual(parse_chord("IV", dorian).root_pc, 7)  # G
        self.assertEqual(parse_chord("VII", dorian).root_pc, 0)  # C

    def test_unsupported_chord_raises(self):
        card = load_preset("christmas")
        with self.assertRaises(StyleCardError):
            parse_chord("bVI", card)
        with self.assertRaises(StyleCardError):
            parse_chord("VIII", card)

    def test_schedule_spans_cover_pattern(self):
        card = load_preset("ambient")
        schedule = build_schedule(card, ("i", "IV"), 64)
        self.assertEqual(len(schedule), 2)
        self.assertEqual((schedule[0].start_row, schedule[0].end_row), (0, 32))
        self.assertEqual((schedule[1].start_row, schedule[1].end_row), (32, 64))
        self.assertEqual(chord_at(schedule, 0).symbol, "i")
        self.assertEqual(chord_at(schedule, 31).symbol, "i")
        self.assertEqual(chord_at(schedule, 32).symbol, "IV")
        self.assertEqual(chord_at(schedule, 63).symbol, "IV")

    def test_schedule_distributes_odd_progression_lengths(self):
        card = load_preset("christmas")
        schedule = build_schedule(card, ("I", "IV", "V"), 64)
        self.assertEqual(schedule[0].start_row, 0)
        self.assertEqual(schedule[-1].end_row, 64)
        for left, right in zip(schedule, schedule[1:]):
            self.assertEqual(left.end_row, right.start_row)


class VariationTests(unittest.TestCase):
    def test_deterministic_helpers(self):
        self.assertEqual(variations.rotate((1, 2, 3, 4), 1), (2, 3, 4, 1))
        self.assertEqual(variations.rotate((), 3), ())
        self.assertEqual(variations.invert_contour((0, 2, 4), 2, 0, 5), (4, 2, 0))
        self.assertEqual(variations.transpose_degrees((0, 2, 4), 2, 0, 5), (2, 4, 5))
        self.assertEqual(variations.take_every((0, 1, 2, 3, 4), 2), (0, 2, 4))
        a = [variations.humanize(random.Random(5), 50, 3) for _ in range(5)]
        b = [variations.humanize(random.Random(5), 50, 3) for _ in range(5)]
        self.assertEqual(a, b)
        for value in a:
            self.assertGreaterEqual(value, 8)
            self.assertLessEqual(value, 100)


if __name__ == "__main__":
    unittest.main()
