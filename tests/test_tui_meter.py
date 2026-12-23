import unittest

from chipflow.audio.streamer import StreamStats
from chipflow.tui.meter import (
    ENGINE_CLEAR_S,
    ENGINE_ENTER_S,
    PRODUCER_LATE_CLEAR_S,
    MeterModel,
    MeterSampler,
    MeterSnapshot,
    MetricSample,
    EngineCpuProvider,
    RssProvider,
    SystemCpuProvider,
    format_meter_line,
    format_warning,
    parse_proc_stat,
    parse_statm_rss_mb,
    parse_vm_rss_mb,
)


def _stats(**overrides):
    values = dict(
        queue_len=1,
        queue_capacity=3,
        last_mix_ms=12.5,
        producer_late=0,
        patterns_produced=4,
        patterns_written=3,
        bytes_written=1200,
        card_version=0,
        applied_card=None,
        applied_at_pattern=None,
        now_playing_index=2,
        now_playing_section="A",
        now_playing_energy=0.5,
    )
    values.update(overrides)
    return StreamStats(**values)


def _neutral_sample(**overrides):
    values = dict(
        engine_cpu=5.0,
        system_cpu=5.0,
        rss_mb=100.0,
        queue_len=0,
        queue_capacity=3,
        producer_late=0,
        player_running=True,
    )
    values.update(overrides)
    return MetricSample(**values)


class ProcParsingTests(unittest.TestCase):
    def test_parse_proc_stat(self):
        text = (
            "cpu  100 0 100 800 0 0 0 0 0 0\n"
            "cpu0 50 0 50 400 0 0 0 0 0 0\n"
            "cpu1 50 0 50 400 0 0 0 0 0 0\n"
        )
        self.assertEqual(parse_proc_stat(text), (200.0, 1000.0))
        self.assertEqual(
            parse_proc_stat("cpu 10 0 10 70 10 0 0 0 0 0\n"),
            (20.0, 100.0),
        )
        self.assertIsNone(parse_proc_stat(None))
        self.assertIsNone(parse_proc_stat(""))
        self.assertIsNone(parse_proc_stat("no cpu line\n"))
        self.assertIsNone(parse_proc_stat("cpu  x 0 0 1\n"))
        self.assertIsNone(parse_proc_stat("cpu  0 0 0 0 0 0 0 0\n"))

    def test_system_cpu_provider_deltas_and_missing_source(self):
        text1 = "cpu  100 0 100 800 0 0 0 0 0 0\n"
        text2 = "cpu  200 0 200 1600 0 0 0 0 0 0\n"
        texts = [text1, text2]
        provider = SystemCpuProvider(
            read_stat_fn=lambda: texts.pop(0) if texts else None
        )
        self.assertIsNone(provider.sample())  # baseline
        self.assertAlmostEqual(provider.sample(), 20.0)
        self.assertIsNone(provider.sample())  # missing source -> n/a
        broken = SystemCpuProvider(read_stat_fn=lambda: (_ for _ in ()).throw(OSError("no proc")))
        self.assertIsNone(broken.sample())

    def test_engine_cpu_provider_deltas_and_bad_readings(self):
        cpu = iter([1.0, 1.5, 1.5])
        wall = iter([10.0, 11.0, 11.0])
        provider = EngineCpuProvider(
            cpu_time_fn=lambda: next(cpu),
            wall_time_fn=lambda: next(wall),
        )
        self.assertIsNone(provider.sample())  # baseline
        self.assertAlmostEqual(provider.sample(), 50.0)
        self.assertIsNone(provider.sample())  # zero wall delta -> n/a

        cpu2 = iter([2.0, 1.0])
        wall2 = iter([1.0, 2.0])
        negative = EngineCpuProvider(
            cpu_time_fn=lambda: next(cpu2),
            wall_time_fn=lambda: next(wall2),
        )
        self.assertIsNone(negative.sample())
        self.assertIsNone(negative.sample())

        def boom():
            raise OSError("no clock")

        self.assertIsNone(EngineCpuProvider(cpu_time_fn=boom).sample())

    def test_rss_parsing_and_provider_fallback(self):
        status = "Name:\tpython3\nVmPeak:\t 900000 kB\nVmRSS:\t 153600 kB\nThreads:\t4\n"
        self.assertEqual(parse_vm_rss_mb(status), 150.0)
        self.assertIsNone(parse_vm_rss_mb(None))
        self.assertIsNone(parse_vm_rss_mb("Name: x\n"))
        self.assertIsNone(parse_vm_rss_mb("VmRSS:\t kB\n"))
        statm = "40000 38400 100 0 0 0 0\n"
        self.assertEqual(parse_statm_rss_mb(statm, 4096), 150.0)
        self.assertIsNone(parse_statm_rss_mb(statm, 0))
        self.assertIsNone(parse_statm_rss_mb("bad", 4096))
        self.assertIsNone(parse_statm_rss_mb("40000 1", -1))

        provider = RssProvider(
            read_status_fn=lambda: status,
            read_statm_fn=lambda: statm,
            page_size_fn=lambda: 4096,
        )
        self.assertEqual(provider.sample(), 150.0)
        fallback = RssProvider(
            read_status_fn=lambda: None,
            read_statm_fn=lambda: statm,
            page_size_fn=lambda: 4096,
        )
        self.assertEqual(fallback.sample(), 150.0)
        missing = RssProvider(
            read_status_fn=lambda: None,
            read_statm_fn=lambda: None,
            page_size_fn=lambda: 4096,
        )
        self.assertIsNone(missing.sample())
        no_page = RssProvider(
            read_status_fn=lambda: "VmRSS:\t 204800 kB\n",
            read_statm_fn=lambda: None,
            page_size_fn=lambda: None,
        )
        self.assertEqual(no_page.sample(), 200.0)
        bad_page = RssProvider(
            read_status_fn=lambda: None,
            read_statm_fn=lambda: statm,
            page_size_fn=lambda: None,
        )
        self.assertIsNone(bad_page.sample())


class MeterSamplerFormattingTests(unittest.TestCase):
    def test_sampler_reads_injected_providers_and_stream_stats(self):
        sampler = MeterSampler(
            engine_cpu_provider=lambda: 12.5,
            system_cpu_provider=lambda: 33.5,
            rss_provider=lambda: 256.0,
        )
        sample = sampler.read(_stats(), player_running=True)
        self.assertEqual(sample.engine_cpu, 12.5)
        self.assertEqual(sample.system_cpu, 33.5)
        self.assertEqual(sample.rss_mb, 256.0)
        self.assertEqual(sample.last_mix_ms, 12.5)
        self.assertEqual(sample.queue_len, 1)
        self.assertEqual(sample.queue_capacity, 3)
        self.assertEqual(sample.producer_late, 0)
        self.assertIs(sample.player_running, True)

        missing = sampler.read(None, player_running=None)
        self.assertIsNone(missing.queue_len)
        self.assertIsNone(missing.last_mix_ms)

        def boom():
            raise RuntimeError("provider broke")

        broken = MeterSampler(boom, boom, boom).read()
        self.assertIsNone(broken.engine_cpu)
        self.assertIsNone(broken.system_cpu)
        self.assertIsNone(broken.rss_mb)

    def test_meter_line_formatting_and_n_a(self):
        self.assertEqual(format_meter_line(None, "en"), "Meter n/a")
        self.assertEqual(format_meter_line(MeterSnapshot(), "en"), "Meter n/a")
        self.assertNotIn("0%", format_meter_line(MeterSnapshot(), "en"))
        self.assertEqual(format_meter_line(MeterSnapshot(), "sv"), "Mätare n/a")

        full = MeterSnapshot(
            engine_cpu=24.4,
            system_cpu=12.2,
            rss_mb=148.2,
            queue_len=2,
            queue_capacity=3,
            last_mix_ms=490.0,
        )
        self.assertEqual(
            format_meter_line(full, "en"),
            "Meter Engine 24% (1 core) - System 12% - RAM 148 MB - Audio 2/3 - Mix 490 ms",
        )
        self.assertEqual(
            format_meter_line(full, "sv"),
            "Mätare Motor 24% (1 kärna) · System 12% · RAM 148 MB · Ljud 2/3 · Mix 490 ms",
        )

        partial = MeterSnapshot(
            engine_cpu=None,
            system_cpu=5.0,
            rss_mb=120.0,
            queue_len=0,
            queue_capacity=3,
        )
        line = format_meter_line(partial, "en")
        self.assertEqual(
            line,
            "Meter Engine n/a (1 core) - System 5% - RAM 120 MB - Audio 0/3",
        )
        self.assertNotIn("Engine 0%", line)
        no_queue = MeterSnapshot(
            engine_cpu=1.0,
            system_cpu=2.0,
            rss_mb=3.0,
            queue_len=None,
            queue_capacity=None,
        )
        self.assertIn("Audio n/a", format_meter_line(no_queue, "en"))

    def test_display_truncates_instead_of_rounding_over_threshold(self):
        snapshot = MeterSnapshot(
            engine_cpu=29.6,
            system_cpu=29.9,
            rss_mb=1.0,
            queue_len=0,
            queue_capacity=3,
        )
        line = format_meter_line(snapshot, "en")
        self.assertIn("Engine 29%", line)
        self.assertIn("System 29%", line)
        self.assertNotIn("Engine 30%", line)
        self.assertNotIn("System 30%", line)
        thirty = format_meter_line(
            MeterSnapshot(
                engine_cpu=30.0,
                system_cpu=30.0,
                rss_mb=1.0,
                queue_len=0,
                queue_capacity=3,
            ),
            "en",
        )
        self.assertIn("Engine 30%", thirty)

    def test_ram_display_truncates_instead_of_rounding_over_threshold(self):
        below = MeterSnapshot(
            engine_cpu=1.0,
            system_cpu=1.0,
            rss_mb=899.6,
            queue_len=0,
            queue_capacity=3,
        )
        at = MeterSnapshot(
            engine_cpu=1.0,
            system_cpu=1.0,
            rss_mb=900.0,
            queue_len=0,
            queue_capacity=3,
        )
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                below_line = format_meter_line(below, lang)
                self.assertIn("RAM 899 MB", below_line)
                self.assertNotIn("RAM 900 MB", below_line)
                self.assertIn("RAM 900 MB", format_meter_line(at, lang))

    def test_meter_line_fits_80_columns_worst_case_in_both_languages(self):
        worst = MeterSnapshot(
            engine_cpu=100.0,
            system_cpu=100.0,
            rss_mb=9999.0,
            queue_len=3,
            queue_capacity=3,
            last_mix_ms=1235.0,
        )
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                self.assertLessEqual(len(format_meter_line(worst, lang)), 80)

    def test_warning_formatting(self):
        self.assertEqual(format_warning(None, "en"), "")
        self.assertEqual(format_warning(MeterSnapshot(), "en"), "")
        for warning, en, sv in (
            ("player_stopped", "player stopped", "spelaren stoppad"),
            ("producer_late", "producer late", "producenten är sen"),
            (
                "engine_budget",
                "engine over budget (>30% of 1 core, sustained)",
                "motorn över budget (>30 % av 1 kärna, ihållande)",
            ),
            (
                "ram_budget",
                "RAM over budget (>=900 MB, sustained)",
                "RAM över budget (>=900 MB, ihållande)",
            ),
            (
                "system_cpu",
                "system CPU >=90% (sustained)",
                "system-CPU >=90 % (ihållande)",
            ),
        ):
            with self.subTest(warning=warning):
                snap = MeterSnapshot(warning=warning)
                self.assertEqual(format_warning(snap, "en"), f"Warning: {en}")
                self.assertEqual(format_warning(snap, "sv"), f"Varning: {sv}")


class MeterModelTests(unittest.TestCase):
    def test_engine_hysteresis_enter_band_and_clear(self):
        model = MeterModel()
        # >30% sustained for 5 s enters warning (not earlier).
        for second in range(int(ENGINE_ENTER_S)):
            snapshot = model.update(second, _neutral_sample(engine_cpu=31.0))
            self.assertNotEqual(snapshot.warning, "engine_budget")
        snapshot = model.update(5, _neutral_sample(engine_cpu=31.0))
        self.assertEqual(snapshot.warning, "engine_budget")
        self.assertEqual(snapshot.engine_cpu, 31.0)

        # Hysteresis band 25..30 keeps the warning active.
        for second in range(6, 16):
            snapshot = model.update(second, _neutral_sample(engine_cpu=27.0))
            self.assertEqual(snapshot.warning, "engine_budget")

        # <25% sustained for 10 s clears; check just before and at clear.
        clear_at = None
        for second in range(16, 45):
            snapshot = model.update(second, _neutral_sample(engine_cpu=10.0))
            if snapshot.warning != "engine_budget":
                clear_at = second
                break
        self.assertIsNotNone(clear_at)
        self.assertGreaterEqual(clear_at - 16, ENGINE_CLEAR_S)

    def test_engine_exactly_30_does_not_enter_and_none_is_n_a(self):
        model = MeterModel()
        for second in range(20):
            snapshot = model.update(second, _neutral_sample(engine_cpu=30.0))
            self.assertIsNone(snapshot.warning)
        # The ~3 s smoothing window expires after the source disappears.
        for second in range(20, 23):
            model.update(second, _neutral_sample(engine_cpu=None))
        unavailable = model.update(23, _neutral_sample(engine_cpu=None))
        self.assertIsNone(unavailable.engine_cpu)
        self.assertIsNone(unavailable.warning)

    def test_ram_and_system_warning_thresholds(self):
        ram_model = MeterModel()
        for second in range(5):
            self.assertIsNone(
                ram_model.update(second, _neutral_sample(rss_mb=899.0)).warning
            )
        ram_model = MeterModel()
        for second in range(5):
            self.assertIsNone(
                ram_model.update(second, _neutral_sample(rss_mb=900.0)).warning
            )
        self.assertEqual(
            ram_model.update(5, _neutral_sample(rss_mb=900.0)).warning,
            "ram_budget",
        )

        system_model = MeterModel()
        for second in range(5):
            self.assertIsNone(
                system_model.update(second, _neutral_sample(system_cpu=89.0)).warning
            )
        system_model = MeterModel()
        for second in range(5):
            self.assertIsNone(
                system_model.update(second, _neutral_sample(system_cpu=90.0)).warning
            )
        self.assertEqual(
            system_model.update(5, _neutral_sample(system_cpu=90.0)).warning,
            "system_cpu",
        )

    def test_producer_late_warning_latches_clears_and_rearms(self):
        model = MeterModel()
        snap = model.update(0, _neutral_sample(producer_late=1))
        self.assertEqual(snap.warning, "producer_late")
        for second in range(1, int(PRODUCER_LATE_CLEAR_S)):
            snap = model.update(second, _neutral_sample(producer_late=1))
            self.assertEqual(snap.warning, "producer_late")
        cleared = model.update(
            int(PRODUCER_LATE_CLEAR_S), _neutral_sample(producer_late=1)
        )
        self.assertIsNone(cleared.warning)

        # A new increment re-arms the warning.
        rearmed = model.update(
            int(PRODUCER_LATE_CLEAR_S) + 1,
            _neutral_sample(producer_late=2),
        )
        self.assertEqual(rearmed.warning, "producer_late")
        still = model.update(
            int(PRODUCER_LATE_CLEAR_S) + 5,
            _neutral_sample(producer_late=2),
        )
        self.assertEqual(still.warning, "producer_late")
        cleared_again = model.update(
            2 * int(PRODUCER_LATE_CLEAR_S) + 2,
            _neutral_sample(producer_late=2),
        )
        self.assertIsNone(cleared_again.warning)

    def test_producer_late_latch_does_not_rearm_on_missing_stats(self):
        model = MeterModel()
        self.assertEqual(
            model.update(0, _neutral_sample(producer_late=1)).warning,
            "producer_late",
        )
        missing = model.update(1, _neutral_sample(producer_late=None))
        self.assertIsNone(missing.warning)
        # Same cumulative count after stats return is not a new increment.
        back = model.update(2, _neutral_sample(producer_late=1))
        self.assertIsNone(back.warning)
        newer = model.update(3, _neutral_sample(producer_late=2))
        self.assertEqual(newer.warning, "producer_late")

    def test_warning_priority_player_then_producer_then_engine_then_ram_then_system(self):
        # All continuous conditions active simultaneously: engine wins first.
        model = MeterModel()
        for second in range(6):
            snapshot = model.update(
                second,
                _neutral_sample(
                    engine_cpu=95.0,
                    system_cpu=95.0,
                    rss_mb=1000.0,
                ),
            )
        self.assertEqual(snapshot.warning, "engine_budget")

        # Player stopped outranks everything immediately.
        stopped = model.update(
            6,
            _neutral_sample(
                engine_cpu=95.0,
                system_cpu=95.0,
                rss_mb=1000.0,
                producer_late=7,
                player_running=False,
            ),
        )
        self.assertEqual(stopped.warning, "player_stopped")

        # Producer late outranks engine/RAM/system once player is running.
        late = model.update(
            7,
            _neutral_sample(
                engine_cpu=95.0,
                system_cpu=95.0,
                rss_mb=1000.0,
                producer_late=7,
                player_running=True,
            ),
        )
        self.assertEqual(late.warning, "producer_late")

        # RAM outranks system CPU when engine/producer are clear.
        ram_system = MeterModel()
        for second in range(6):
            snapshot = ram_system.update(
                second,
                _neutral_sample(system_cpu=95.0, rss_mb=950.0),
            )
        self.assertEqual(snapshot.warning, "ram_budget")

        # System CPU warning when it is the only condition over budget.
        system_only = MeterModel()
        for second in range(6):
            snapshot = system_only.update(
                second,
                _neutral_sample(system_cpu=95.0, rss_mb=200.0),
            )
        self.assertEqual(snapshot.warning, "system_cpu")


if __name__ == "__main__":
    unittest.main()
