import threading
import time
import unittest

from chipflow.audio.streamer import (
    CardPatternSource,
    PatternChunk,
    PcmStreamer,
)
from chipflow.composer.arranger import endless_context
from chipflow.stylecard import card_with, load_preset


class FakeCardSource:
    """Fast duck-typed card source for deterministic streamer control tests."""

    def __init__(self, card, seed):
        self._lock = threading.Lock()
        self._card = card
        self._seed = seed
        self.build_events = {}

    @property
    def card(self):
        with self._lock:
            return self._card

    def set_card(self, card):
        with self._lock:
            self._card = card

    def build(self, index):
        with self._lock:
            tempo = self._card.tempo_bpm
            event = self.build_events.get(index)
        if event is not None:
            event.set()
        return PatternChunk(
            data=f"{tempo}:{index}".encode("ascii"),
            section_name=f"S{index}",
            energy=0.1 * (index % 9),
        )


class StreamerControlTests(unittest.TestCase):
    def test_commit_at_next_boundary_flushes_queued_old_patterns(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})
        source = FakeCardSource(card_a, 1)
        built_two = threading.Event()
        source.build_events[2] = built_two

        writes = []
        first_write = threading.Event()
        release_first = threading.Event()
        holder = {}

        def write(data):
            writes.append(data.decode("ascii"))
            if len(writes) == 1:
                first_write.set()
                release_first.wait(2.0)
            elif len(writes) == 3:
                holder["streamer"].stop()

        streamer = PcmStreamer(
            source.build,
            write,
            queue_maxsize=1,
            card_source=source,
        )
        holder["streamer"] = streamer
        thread = threading.Thread(target=streamer.run)
        thread.start()
        try:
            self.assertTrue(first_write.wait(2.0), "consumer never wrote pattern 0")
            self.assertTrue(built_two.wait(2.0), "producer never reached pattern 2")
            before = streamer.stats_snapshot()
            self.assertEqual(before.card_version, 0)
            self.assertEqual(before.queue_len, 1)
            self.assertEqual(before.queue_capacity, 1)
            self.assertIsNone(before.applied_card)

            streamer.request_card(card_b)
            deadline = time.time() + 2.0
            while time.time() < deadline and streamer.stats_snapshot().card_version < 1:
                time.sleep(0.005)
            self.assertEqual(source.card.tempo_bpm, 95)
            committed = streamer.stats_snapshot()
            self.assertEqual(committed.card_version, 1)
            self.assertEqual(committed.applied_card, card_b)
            self.assertEqual(committed.applied_at_pattern, 1)
        finally:
            release_first.set()
            thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        # Old pattern 1 was queued-and-unsent when the card committed: flushed,
        # and the new card takes over at the very next pattern index (1).
        self.assertEqual(writes, ["84:0", "95:1", "95:2"])
        final = streamer.stats_snapshot()
        self.assertEqual(final.card_version, 1)
        self.assertEqual(final.applied_card, card_b)
        self.assertEqual(final.now_playing_index, 2)
        self.assertEqual(final.now_playing_section, "S2")
        self.assertAlmostEqual(final.now_playing_energy, 0.2)
        self.assertIsNotNone(final.last_mix_ms)
        self.assertGreaterEqual(final.last_mix_ms, 0.0)
        self.assertIsNone(streamer.error)

    def test_cancel_pending_card_before_commit_keeps_old_card(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})
        source = FakeCardSource(card_a, 1)
        writes = []
        streamer = PcmStreamer(
            source.build,
            writes.append,
            patterns=1,
            card_source=source,
        )
        streamer.request_card(card_b)
        streamer.cancel_pending_card()
        streamer.run()
        self.assertEqual(writes, [b"84:0"])
        stats = streamer.stats_snapshot()
        self.assertEqual(stats.card_version, 0)
        self.assertIsNone(stats.applied_card)
        self.assertEqual(source.card.tempo_bpm, 84)

    def test_commit_with_empty_queue_applies_card_at_next_pattern(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})
        source = FakeCardSource(card_a, 1)
        writes = []
        streamer = PcmStreamer(
            source.build,
            writes.append,
            patterns=1,
            card_source=source,
        )
        streamer.request_card(card_b)
        streamer.run()
        self.assertEqual(writes, [b"95:0"])
        stats = streamer.stats_snapshot()
        self.assertEqual(stats.card_version, 1)
        self.assertEqual(stats.applied_card, card_b)
        self.assertEqual(stats.applied_at_pattern, 0)
        self.assertIsNotNone(stats.last_mix_ms)

    def test_cancel_pending_while_producer_is_running_keeps_old_card(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})

        class GatedSource(FakeCardSource):
            def __init__(self, card, seed):
                super().__init__(card, seed)
                self.entered_gate = threading.Event()
                self.release_gate = threading.Event()
                self._gated = False

            def build(self, index):
                if index == 1 and not self._gated:
                    self._gated = True
                    self.entered_gate.set()
                    self.release_gate.wait(2.0)
                return super().build(index)

        source = GatedSource(card_a, 1)
        writes = []
        streamer = PcmStreamer(
            source.build,
            writes.append,
            patterns=2,
            queue_maxsize=1,
            card_source=source,
        )
        thread = threading.Thread(target=streamer.run)
        thread.start()
        try:
            self.assertTrue(source.entered_gate.wait(2.0))
            streamer.request_card(card_b)
            streamer.cancel_pending_card()
            source.release_gate.set()
            thread.join(timeout=3.0)
        finally:
            source.release_gate.set()
            if thread.is_alive():
                streamer.stop()
                thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(writes, [b"84:0", b"84:1"])
        stats = streamer.stats_snapshot()
        self.assertEqual(stats.card_version, 0)
        self.assertIsNone(stats.applied_card)
        self.assertEqual(source.card.tempo_bpm, 84)
        self.assertIsNone(streamer.error)

    def test_rollback_on_new_card_build_failure_keeps_old_queue_and_card(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})

        class FailingNewCardSource(FakeCardSource):
            def build(self, index):
                with self._lock:
                    tempo = self._card.tempo_bpm
                    event = self.build_events.get(index)
                if event is not None:
                    event.set()
                if tempo == 95:
                    raise RuntimeError("new card build failed")
                return PatternChunk(
                    data=f"{tempo}:{index}".encode("ascii"),
                    section_name=f"S{index}",
                    energy=0.1 * (index % 9),
                )

        source = FailingNewCardSource(card_a, 1)
        built_two = threading.Event()
        source.build_events[2] = built_two
        writes = []
        first_write = threading.Event()
        release_first = threading.Event()
        holder = {}

        def write(data):
            writes.append(data.decode("ascii"))
            if len(writes) == 1:
                first_write.set()
                release_first.wait(2.0)

        streamer = PcmStreamer(
            source.build,
            write,
            queue_maxsize=1,
            card_source=source,
        )
        holder["streamer"] = streamer
        thread_errors = []

        def runner():
            try:
                streamer.run()
            except Exception as exc:  # noqa: BLE001 - asserted below
                thread_errors.append(exc)

        thread = threading.Thread(target=runner)
        thread.start()
        try:
            self.assertTrue(first_write.wait(2.0))
            self.assertTrue(built_two.wait(2.0))
            streamer.request_card(card_b)
            deadline = time.time() + 2.0
            while time.time() < deadline and streamer.error is None:
                time.sleep(0.005)
            self.assertIsInstance(streamer.error, RuntimeError)
            self.assertEqual(str(streamer.error), "new card build failed")
            # Old queue/card/version stay intact after the failed rebuild.
            rolled_back = streamer.stats_snapshot()
            self.assertEqual(rolled_back.queue_len, 1)
            self.assertEqual(rolled_back.card_version, 0)
            self.assertIsNone(rolled_back.applied_card)
            self.assertEqual(source.card.tempo_bpm, 84)
        finally:
            release_first.set()
            thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(writes, ["84:0", "84:1"])
        self.assertEqual(len(thread_errors), 1)
        self.assertIsInstance(thread_errors[0], RuntimeError)
        final = streamer.stats_snapshot()
        self.assertEqual(final.card_version, 0)
        self.assertIsNone(final.applied_card)

    def test_card_version_start_offsets_commits_and_validates(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})
        source = FakeCardSource(card_a, 1)
        writes = []
        streamer = PcmStreamer(
            source.build,
            writes.append,
            patterns=1,
            card_source=source,
            card_version_start=4,
        )
        streamer.request_card(card_b)
        streamer.run()
        self.assertEqual(writes, [b"95:0"])
        self.assertEqual(streamer.stats_snapshot().card_version, 5)
        for bad in (-1, True, 1.5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    PcmStreamer(
                        source.build,
                        lambda data: None,
                        card_version_start=bad,
                    )

    def test_request_card_validation(self):
        card = load_preset("lofi-coding")
        plain = PcmStreamer(lambda index: b"x", lambda data: None, patterns=1)
        with self.assertRaises(RuntimeError):
            plain.request_card(card)
        with self.assertRaises(RuntimeError):
            plain.cancel_pending_card()
        with self.assertRaises(TypeError):
            PcmStreamer(
                lambda index: b"x",
                lambda data: None,
                card_source=object(),
            )
        source = FakeCardSource(card, 1)
        streamer = PcmStreamer(
            source.build,
            lambda data: None,
            card_source=source,
        )
        with self.assertRaises(TypeError):
            streamer.request_card("not-a-card")

    def test_producer_late_increments_when_consumer_starves(self):
        release = threading.Event()
        writes = []

        def factory(index):
            if index == 1:
                release.wait(2.0)
            return f"p{index}".encode("ascii")

        streamer = PcmStreamer(
            factory,
            writes.append,
            patterns=2,
            queue_maxsize=2,
        )
        thread = threading.Thread(target=streamer.run)
        thread.start()
        try:
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if streamer.stats_snapshot().producer_late >= 1:
                    break
                time.sleep(0.005)
            during = streamer.stats_snapshot()
            self.assertGreaterEqual(during.producer_late, 1)
            self.assertEqual(during.patterns_written, 1)
            self.assertEqual(during.queue_len, 0)
        finally:
            release.set()
            thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(writes, [b"p0", b"p1"])
        final = streamer.stats_snapshot()
        self.assertGreaterEqual(final.producer_late, 1)
        self.assertEqual(final.patterns_written, 2)
        self.assertIsNone(streamer.error)

    def test_producer_late_does_not_count_startup_wait(self):
        def factory(index):
            time.sleep(0.35)
            return f"p{index}".encode("ascii")

        writes = []
        streamer = PcmStreamer(
            factory, writes.append, patterns=1, queue_maxsize=2
        )
        streamer.run()
        self.assertEqual(writes, [b"p0"])
        self.assertEqual(streamer.stats_snapshot().producer_late, 0)

    def test_producer_late_does_not_count_flush_rebuild_wait(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})

        class SlowNewCardSource(FakeCardSource):
            def __init__(self, card, seed):
                super().__init__(card, seed)
                self.new_build_started = threading.Event()
                self._new_builds = 0

            def build(self, index):
                with self._lock:
                    tempo = self._card.tempo_bpm
                    event = self.build_events.get(index)
                if event is not None:
                    event.set()
                if tempo == 95:
                    self._new_builds += 1
                    if self._new_builds == 1:
                        self.new_build_started.set()
                        time.sleep(0.35)
                return PatternChunk(
                    data=f"{tempo}:{index}".encode("ascii"),
                    section_name=f"S{index}",
                    energy=0.0,
                )

        source = SlowNewCardSource(card_a, 1)
        built_two = threading.Event()
        source.build_events[2] = built_two
        writes = []
        first_write = threading.Event()
        release_first = threading.Event()
        holder = {}

        def write(data):
            writes.append(data.decode("ascii"))
            if len(writes) == 1:
                first_write.set()
                release_first.wait(2.0)
            elif len(writes) == 2:
                holder["streamer"].stop()

        streamer = PcmStreamer(
            source.build,
            write,
            queue_maxsize=1,
            card_source=source,
        )
        holder["streamer"] = streamer
        thread = threading.Thread(target=streamer.run)
        thread.start()
        try:
            self.assertTrue(first_write.wait(2.0))
            self.assertTrue(built_two.wait(2.0))
            streamer.request_card(card_b)
            self.assertTrue(source.new_build_started.wait(2.0))
            # Release the blocked first write while the rebuild is building
            # the new-card pattern; the consumer then waits empty for > grace.
            release_first.set()
            thread.join(timeout=3.0)
        finally:
            release_first.set()
            if thread.is_alive():
                streamer.stop()
                thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(writes, ["84:0", "95:1"])
        final = streamer.stats_snapshot()
        self.assertEqual(final.producer_late, 0)
        self.assertEqual(final.card_version, 1)
        self.assertEqual(final.applied_card, card_b)
        self.assertIsNone(streamer.error)

    def test_stats_snapshot_exposes_chunk_metadata_and_mix_time(self):
        def factory(index):
            time.sleep(0.01)
            return PatternChunk(
                data=bytes([index]) * 3,
                section_name=f"P{index}",
                energy=0.25 * index,
            )

        writes = []
        streamer = PcmStreamer(factory, writes.append, patterns=2, queue_maxsize=3)
        streamer.run()
        self.assertEqual(writes, [b"\x00\x00\x00", b"\x01\x01\x01"])
        stats = streamer.stats_snapshot()
        self.assertEqual(stats.queue_len, 0)
        self.assertEqual(stats.queue_capacity, 3)
        self.assertEqual(stats.patterns_produced, 2)
        self.assertEqual(stats.patterns_written, 2)
        self.assertEqual(stats.bytes_written, 6)
        self.assertIsNotNone(stats.last_mix_ms)
        self.assertGreaterEqual(stats.last_mix_ms, 5.0)
        self.assertEqual(stats.now_playing_index, 1)
        self.assertEqual(stats.now_playing_section, "P1")
        self.assertAlmostEqual(stats.now_playing_energy, 0.25)
        self.assertIsInstance(stats.producer_late, int)
        self.assertGreaterEqual(stats.producer_late, 0)

    def test_real_card_pattern_source_is_deterministic_for_control_sequence(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})

        def sequence():
            source = CardPatternSource(card_a, 3)
            first = source.build(0)
            source.set_card(card_b)
            second = source.build(0)
            return first, second, source

        first_a, first_b, source = sequence()
        second_a, second_b, _ = sequence()
        self.assertEqual(first_a.data, second_a.data)
        self.assertEqual(first_b.data, second_b.data)
        self.assertNotEqual(first_a.data, first_b.data)
        context_a = endless_context(card_a, 3, 0)
        self.assertEqual(first_a.section_name, context_a.section_name)
        self.assertAlmostEqual(first_a.energy, context_a.energy)
        self.assertEqual(source.card, card_b)

    def test_real_card_source_live_control_edits_change_rendered_pcm(self):
        base = load_preset("lofi-coding")
        source = CardPatternSource(base, 1)
        base_chunk = source.build(0)
        self.assertGreater(len(base_chunk.data), 0)
        for label, changes in (
            ("key", {"key": "E"}),
            ("scale", {"scale": "major"}),
            ("complexity", {"feel": {"density": 0.1}}),
        ):
            with self.subTest(control=label):
                edited = card_with(base, changes)
                source.set_card(edited)
                chunk = source.build(0)
                self.assertEqual(len(chunk.data), len(base_chunk.data))
                self.assertNotEqual(chunk.data, base_chunk.data)
                context = endless_context(edited, 1, 0)
                self.assertEqual(chunk.section_name, context.section_name)
                self.assertAlmostEqual(chunk.energy, context.energy)


if __name__ == "__main__":
    unittest.main()
