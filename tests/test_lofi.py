import array
import dataclasses
import math
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from chipflow.audio.mixer import bars_seconds, bars_to_samples, render_events, row_seconds
from chipflow.audio.samples import SAMPLE_RATE, sample_by_index, sample_index
from chipflow.composer.arranger import (
    compose_bars,
    compose_section,
    context_for,
    cycle_pattern_count,
)
from chipflow.composer.events import Event
from chipflow.composer.harmony import (
    build_schedule,
    chord_at,
    note_name,
    note_to_midi,
    parse_chord,
)
from chipflow.export.wav import write_wav
from chipflow.stylecard import (
    KEY_PITCH_CLASSES,
    SCALE_INTERVALS,
    list_presets,
    load_preset,
)


def _notes(events, channel):
    return [e for e in events if e.channel == channel and e.note != "---"]


class LofiPresetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.card = load_preset("lofi-coding")

    def test_lofi_preset_loads_with_expected_configuration(self):
        card = self.card
        self.assertIn("lofi-coding", list_presets())
        self.assertEqual(card.genre, "lo-fi")
        self.assertEqual(card.tempo_bpm, 84)
        self.assertEqual(card.meter, "4/4")
        self.assertEqual(card.key, "D")
        self.assertEqual(card.scale, "dorian")
        self.assertEqual(
            card.channels,
            {"ch1": "lead", "ch2": "chords", "ch3": "bass", "ch4": "drums"},
        )
        self.assertEqual(card.styles["melody"], "pentatonic-riff")
        self.assertEqual(card.styles["bass"], "walking")
        self.assertEqual(card.styles["drums"], "boom-bap")
        self.assertEqual(card.styles["chords"], "block-chords")
        self.assertEqual(card.palette["lead"], "triangle")
        self.assertEqual(card.palette["chords"], "warm_pad")
        self.assertEqual(card.palette["bass"], "tri_bass")
        self.assertEqual(card.palette["drums_kick"], "soft_kick")
        self.assertEqual(card.palette["drums_snare"], "snare1")
        self.assertEqual(card.palette["drums_hat"], "hat1")
        self.assertEqual(card.palette["noise"], "shaker")
        self.assertAlmostEqual(card.feel.swing, 0.22)
        self.assertAlmostEqual(card.feel.density, 0.5)
        self.assertAlmostEqual(card.feel.energy, 0.45)
        self.assertAlmostEqual(card.feel.brightness, 0.45)
        self.assertEqual(
            [(s.name, s.bars, s.energy) for s in card.sections],
            [
                ("intro", 4, 0.3),
                ("A", 8, 0.45),
                ("A'", 8, 0.5),
                ("B", 8, 0.55),
                ("A''", 8, 0.45),
                ("outro", 4, 0.3),
            ],
        )
        self.assertEqual(cycle_pattern_count(card), 10)
        for progression in card.progression:
            for symbol in progression:
                parse_chord(symbol, card)

    def test_lofi_composes_deterministically(self):
        for index in (0, 1, 2, 5, 9):
            first = compose_section(self.card, 7, index)
            second = compose_section(self.card, 7, index)
            self.assertEqual(first, second)
            self.assertTrue(first)

    def test_lofi_renders_8_bars_non_silent_in_time_and_deterministic(self):
        card = self.card
        track = compose_bars(card, 1, 8)
        self.assertEqual(track.total_rows, 128)
        samples = render_events(card, track.events, track.total_rows, speed=track.speed)
        expected_samples = bars_to_samples(8, card.tempo_bpm)
        self.assertEqual(expected_samples, 1_008_000)  # 22.857 s at 84 BPM
        self.assertEqual(len(samples), expected_samples)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lofi.wav"
            write_wav(path, samples)
            data = path.read_bytes()
            with wave.open(str(path), "rb") as handle:
                params = handle.getparams()
                frames = handle.readframes(params.nframes)
            self.assertEqual(
                (params.nchannels, params.sampwidth, params.framerate, params.nframes),
                (1, 2, 44100, expected_samples),
            )
            self.assertAlmostEqual(
                params.nframes / params.framerate,
                bars_seconds(8, card.tempo_bpm),
                delta=0.05,
            )
            pcm = array.array("h")
            pcm.frombytes(frames)
            if sys.byteorder != "little":
                pcm.byteswap()
            peak = max(abs(value) for value in pcm) / 32768.0
            rms = math.sqrt(sum(value * value for value in pcm) / len(pcm)) / 32768.0
            self.assertLess(peak, 1.0)
            self.assertGreater(peak, 0.1)
            self.assertGreater(rms, 0.02)
            # Same args produce deterministic bytes.
            track2 = compose_bars(card, 1, 8)
            samples2 = render_events(card, track2.events, track2.total_rows, speed=track2.speed)
            path2 = Path(tmp) / "lofi2.wav"
            write_wav(path2, samples2)
            self.assertEqual(data, path2.read_bytes())


class LofiIdiomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.card = load_preset("lofi-coding")

    def test_boom_bap_swing_ghost_shaker_and_section_fill(self):
        events = compose_section(self.card, 1, 1)  # A, non-final pattern
        drums = [e for e in events if e.channel == 4]
        names = {sample_by_index(e.sample).name for e in drums}
        self.assertEqual(names, {"soft_kick", "snare1", "hat1", "shaker"})

        kicks = [e for e in drums if e.note == "k-1"]
        self.assertTrue(any(e.row % 4 != 0 for e in kicks), "syncopated kick missing")
        snares = [e for e in drums if e.note == "s-1"]
        backbeats = [e for e in snares if e.row % 16 in (4, 12) and e.volume >= 55]
        ghosts = [e for e in snares if e.row % 16 not in (4, 12) and e.volume < 40]
        self.assertGreaterEqual(len(backbeats), 6)
        self.assertTrue(ghosts, "boom-bap ghost snares missing")
        shakers = [e for e in drums if e.note == "n-1"]
        self.assertTrue(shakers)
        self.assertTrue(any(e.row % 2 == 1 for e in shakers), "shaker should sit on swung 16ths")
        self.assertTrue(any(e.row % 2 == 1 for e in kicks + snares))

        # Section-end fill: last pattern's final bar is a denser snare turnaround.
        final_pattern = compose_section(self.card, 1, 2)  # A section last pattern
        fill_bar = [e for e in final_pattern if e.channel == 4 and e.row >= 48]
        normal_bar = [e for e in drums if e.row >= 48]
        fill_snares = {e.row for e in fill_bar if e.note == "s-1"}
        self.assertTrue({60, 61, 62}.issubset(fill_snares))
        self.assertGreater(
            len([e for e in fill_bar if e.note == "s-1"]),
            len([e for e in normal_bar if e.note == "s-1"]),
        )
        # Template variation respects energy/density: B has extra 16th texture.
        b_pattern = [e for e in compose_section(self.card, 1, 5) if e.channel == 4]
        self.assertGreater(len(b_pattern), len(drums))

    def test_swing_offsets_odd_16th_event_onsets(self):
        events = [Event(1, 1, "A-4", sample_index("triangle"), 70, "000")]
        plain_card = dataclasses.replace(
            self.card,
            feel=dataclasses.replace(self.card.feel, swing=0.0),
        )
        swung = render_events(self.card, events, 2)
        plain = render_events(plain_card, events, 2)

        def first_onset(samples):
            for index, value in enumerate(samples):
                if abs(value) > 1e-6:
                    return index
            raise AssertionError("no audible onset")

        delta = first_onset(swung) - first_onset(plain)
        expected = round(self.card.feel.swing * 0.5 * row_seconds(6, 84) * SAMPLE_RATE)
        self.assertGreater(expected, 0)
        self.assertLessEqual(abs(delta - expected), 2)

    def test_walking_bass_chord_tones_and_stepwise_approach(self):
        card = self.card
        ctx = context_for(card, 1, 1)
        schedule = build_schedule(card, card.progression[ctx.progression_index], 64)
        events = compose_section(card, 1, 1)
        bass = _notes(events, 3)
        self.assertEqual(len(bass), 16)
        for bar in range(4):
            start = bar * 16
            bar_notes = {e.row: e for e in bass if start <= e.row < start + 16}
            self.assertEqual(set(bar_notes), {start, start + 4, start + 8, start + 12})
            chord = chord_at(schedule, start)
            chord_pcs = {(chord.root_pc + interval) % 12 for interval in chord.intervals}
            for row in (start, start + 4, start + 8):
                pc = note_to_midi(bar_notes[row].note) % 12
                self.assertIn(pc, chord_pcs, f"bar {bar} row {row} is not a chord tone")
            # The beat-4 note approaches the next bar's root by a scale step.
            # For the last bar this matches the documented cross-pattern
            # approximation (progression loops to progression[0]).
            approach = note_to_midi(bar_notes[start + 12].note)
            next_chord = schedule[bar + 1].chord if bar + 1 < len(schedule) else schedule[0].chord
            next_root = 36 + next_chord.root_pc
            diff = abs(approach - next_root)
            self.assertGreater(diff, 0)
            self.assertLessEqual(diff, 2)
            scale_pcs = {
                (KEY_PITCH_CLASSES[card.key] + interval) % 12
                for interval in SCALE_INTERVALS[card.scale]
            }
            self.assertIn(approach % 12, scale_pcs)
            # Root, third and fifth are present as chord tones in each triad bar.
            if len(chord.intervals) == 3:
                used = {note_to_midi(bar_notes[row].note) % 12 for row in (start, start + 4, start + 8)}
                self.assertTrue(chord_pcs.issubset(used))

        # Seventh chords include the chord seventh.
        v7_card = dataclasses.replace(card, progression=(("i", "V7"),))
        v7_schedule = build_schedule(v7_card, v7_card.progression[0], 64)
        v7_events = compose_section(v7_card, 1, 1)
        v7_bass = _notes(v7_events, 3)
        seventh_pc = (parse_chord("V7", v7_card).root_pc + 10) % 12
        v7_pcs = {note_to_midi(e.note) % 12 for e in v7_bass if e.row >= 32}
        self.assertIn(seventh_pc, v7_pcs)
        self.assertEqual(v7_schedule[-1].chord.symbol, "V7")

    def test_block_chords_follow_changes_with_rests_and_clean_register(self):
        card = self.card
        ctx = context_for(card, 1, 1)
        schedule = build_schedule(card, card.progression[ctx.progression_index], 64)
        events = compose_section(card, 1, 1)
        chords = [e for e in events if e.channel == 2]
        notes = [e for e in chords if e.note != "---"]
        cuts = [e for e in chords if e.note == "---"]
        self.assertTrue(notes)
        self.assertTrue(cuts, "comping should leave rests")
        self.assertTrue(any(sample_by_index(e.sample).name == "warm_pad" for e in notes))
        for event in notes:
            chord = chord_at(schedule, event.row)
            midi = note_to_midi(event.note)
            self.assertEqual(midi % 12, chord.root_pc)
            self.assertGreaterEqual(midi, 52)
            self.assertLessEqual(midi, 63, "chord blocks should stay in a clean mid register")
            expected_effect = (
                "04A"
                if chord.symbol == "V7"
                else f"0{chord.third_interval:X}{chord.fifth_interval:X}"
            )
            self.assertEqual(event.effect, expected_effect)
        # Each bar has multiple chord blocks, and there are gaps between blocks.
        for bar in range(4):
            row_start = bar * 16
            bar_rows = sorted(e.row - row_start for e in notes if row_start <= e.row < row_start + 16)
            self.assertGreaterEqual(len(bar_rows), 2)
            self.assertTrue(any(b - a >= 3 for a, b in zip(bar_rows, bar_rows[1:])))

    def test_pentatonic_riff_reuses_hook_with_rests_and_variation(self):
        card = self.card
        scale_intervals = SCALE_INTERVALS[card.scale]
        penta_degrees = (0, 1, 2, 4, 5) if card.scale == "major" else (0, 2, 3, 4, 6)
        penta_pcs = {
            (KEY_PITCH_CLASSES[card.key] + scale_intervals[degree % 7]) % 12
            for degree in penta_degrees
        }

        for seed in (1, 2, 7, 42):
            section_indices = {"A": 1, "A'": 3, "B": 5}
            events_by_section = {}
            for label, section_index in section_indices.items():
                ctx = context_for(card, seed, section_index)
                schedule = build_schedule(
                    card, card.progression[ctx.progression_index], 64
                )
                events = compose_section(card, seed, section_index)
                events_by_section[label] = events
                notes = _notes(events, 1)
                self.assertTrue(notes, f"{label} seed {seed}")
                self.assertLess(len(notes), 30, f"{label} seed {seed}: space/rests")
                rows = {e.row for e in notes}
                self.assertLess(len(rows), 40, f"{label} seed {seed}: rests")
                for event in notes:
                    chord = chord_at(schedule, event.row)
                    chord_pcs = {
                        (chord.root_pc + interval) % 12 for interval in chord.intervals
                    }
                    pc = note_to_midi(event.note) % 12
                    if pc not in chord_pcs:
                        # Non-chord-tone notes must stay in the pentatonic subset,
                        # including the B-section contrast.
                        self.assertIn(
                            pc,
                            penta_pcs,
                            f"{label} seed {seed} row {event.row} is not pentatonic",
                        )

            a_events = events_by_section["A"]
            ap_events = events_by_section["A'"]
            b_events = events_by_section["B"]
            a_rows = {e.row for e in _notes(a_events, 1)}
            ap_rows = {e.row for e in _notes(ap_events, 1)}
            b_rows = {e.row for e in _notes(b_events, 1)}
            # Hook rhythm is reused while A/A'/B are not exact repeats.
            self.assertGreaterEqual(len(a_rows & ap_rows), 8)
            self.assertGreaterEqual(len(a_rows & b_rows), 6)
            self.assertNotEqual(a_events, ap_events)
            self.assertNotEqual(a_events, b_events)
            self.assertNotEqual(ap_events, b_events)

        intro_events = compose_section(card, 1, 0)
        # Intro keeps the first phrase silent (space), entering on second phrase.
        intro_notes = _notes(intro_events, 1)
        self.assertTrue(intro_notes)
        self.assertTrue(all(e.row >= 32 for e in intro_notes))


if __name__ == "__main__":
    unittest.main()
