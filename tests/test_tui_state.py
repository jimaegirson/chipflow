import json
import string
import unittest

from chipflow.composer.arranger import endless_context
from chipflow.i18n import (
    STRINGS,
    can_encode_lang,
    detect_lang,
    normalize_lang,
    resolve_lang_for_terminal,
    t,
)
from chipflow.stylecard import (
    DENSITY_MAX,
    DENSITY_MIN,
    TEMPO_MAX,
    TEMPO_MIN,
    StyleCardError,
    card_with,
    load_preset,
    repo_root,
)
from chipflow.tui.meter import MeterSnapshot
from chipflow.tui.render import FRAME_HEIGHT, FRAME_WIDTH, ascii_bar, render_frame
from chipflow.tui.state import (
    CONTROL_IDS,
    DENSITY_COARSE,
    DENSITY_STEP,
    KEY_DOWN,
    KEY_ESCAPE,
    KEY_HELP,
    KEY_LEFT,
    KEY_PAGE_DOWN,
    KEY_PAGE_UP,
    KEY_QUIT,
    KEY_RIGHT,
    KEY_UP,
    PITCH_CLASSES,
    SUPPORTED_SCALES,
    TuiState,
    adjust_control,
    cancel_pending,
    control_label,
    control_value,
    describe_card_changes,
    handle_key,
    mark_applied,
    set_control_value,
)


def _state(lang="en", preset="lofi-coding"):
    card = load_preset(preset)
    context = endless_context(card, 1, 0)
    return TuiState(
        card=card,
        lang=lang,
        section_name=context.section_name,
        energy=context.energy,
    )


def _placeholders(template):
    return {
        field_name
        for _, field_name, _, _ in string.Formatter().parse(template)
        if field_name is not None
    }


class ControlArithmeticTests(unittest.TestCase):
    def test_tempo_step_coarse_accumulate_and_clamp(self):
        state = _state()
        self.assertEqual(state.card.tempo_bpm, 84)
        self.assertTrue(adjust_control(state, "tempo", 1))
        self.assertEqual(state.pending_card.tempo_bpm, 85)
        self.assertTrue(adjust_control(state, "tempo", 1))
        self.assertEqual(state.pending_card.tempo_bpm, 86)
        self.assertTrue(adjust_control(state, "tempo", -1, coarse=True))
        self.assertEqual(state.pending_card.tempo_bpm, 81)
        # Committed card never changes via pending edits.
        self.assertEqual(state.card.tempo_bpm, 84)

        high = _state()
        self.assertTrue(set_control_value(high, "tempo", 200))
        self.assertFalse(adjust_control(high, "tempo", 1))
        self.assertEqual(high.pending_card.tempo_bpm, 200)

        low = _state()
        self.assertTrue(set_control_value(low, "tempo", 50))
        self.assertFalse(adjust_control(low, "tempo", -1, coarse=True))
        self.assertEqual(low.pending_card.tempo_bpm, 50)

    def test_key_wraps_all_twelve_pitch_classes(self):
        self.assertEqual(
            PITCH_CLASSES,
            ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"),
        )
        state = _state()
        self.assertEqual(state.card.key, "D")
        self.assertTrue(set_control_value(state, "key", "B"))
        adjust_control(state, "key", 1)
        self.assertEqual(state.pending_card.key, "C")
        adjust_control(state, "key", -1)
        self.assertEqual(state.pending_card.key, "B")
        visited = []
        for _ in range(12):
            self.assertTrue(adjust_control(state, "key", 1))
            effective = state.pending_card or state.card
            visited.append(effective.key)
        self.assertEqual(set(visited), set(PITCH_CLASSES))
        self.assertEqual(len(set(visited)), 12)

    def test_scale_cycles_only_supported_scales(self):
        self.assertEqual(SUPPORTED_SCALES, ("major", "minor", "dorian"))
        state = _state()
        self.assertEqual(state.card.scale, "dorian")
        adjust_control(state, "scale", 1)
        self.assertEqual(state.pending_card.scale, "major")
        adjust_control(state, "scale", 1)
        self.assertEqual(state.pending_card.scale, "minor")
        adjust_control(state, "scale", 1)
        # Back to committed -> no pending edit.
        self.assertIsNone(state.pending_card)
        adjust_control(state, "scale", -1)
        self.assertEqual(state.pending_card.scale, "minor")

    def test_complexity_step_coarse_clamp_display(self):
        state = _state()
        self.assertEqual(state.card.feel.density, 0.5)
        self.assertTrue(adjust_control(state, "complexity", 1))
        self.assertEqual(state.pending_card.feel.density, 0.55)
        self.assertTrue(adjust_control(state, "complexity", 1, coarse=True))
        self.assertEqual(state.pending_card.feel.density, 0.65)
        adjust_control(state, "complexity", -1, coarse=True)
        self.assertEqual(state.pending_card.feel.density, 0.55)
        self.assertEqual(control_value(state.pending_card, "complexity", "en"), "55%")

        high = _state()
        set_control_value(high, "complexity", 1.0)
        self.assertFalse(adjust_control(high, "complexity", 1))
        self.assertEqual(high.pending_card.feel.density, 1.0)
        self.assertEqual(control_value(high.pending_card, "complexity", "sv"), "100%")
        low = _state()
        set_control_value(low, "complexity", 0.0)
        self.assertFalse(adjust_control(low, "complexity", -1, coarse=True))
        self.assertEqual(low.pending_card.feel.density, 0.0)
        self.assertEqual(control_value(low.pending_card, "complexity", "en"), "0%")

    def test_pending_validation_rejects_invalid_edits(self):
        state = _state()
        for control, value in (
            ("tempo", 49),
            ("tempo", 201),
            ("tempo", 50.5),
            ("key", "H"),
            ("scale", "blues"),
            ("scale", "mixolydian"),
            ("complexity", 1.5),
            ("complexity", -0.1),
        ):
            with self.subTest(control=control, value=value):
                with self.assertRaises(StyleCardError):
                    set_control_value(state, control, value)
                self.assertIsNone(state.pending_card)
        with self.assertRaises(ValueError):
            adjust_control(state, "bogus", 1)
        self.assertEqual(state.card.tempo_bpm, 84)

    def test_control_constants_parity_with_schema(self):
        schema = json.loads(
            (repo_root() / "schema" / "stylecard.schema.json").read_text(
                encoding="utf-8"
            )
        )
        props = schema["properties"]
        self.assertEqual(props["tempo_bpm"]["minimum"], TEMPO_MIN)
        self.assertEqual(props["tempo_bpm"]["maximum"], TEMPO_MAX)
        self.assertEqual(tuple(props["key"]["enum"]), PITCH_CLASSES)
        self.assertTrue(set(SUPPORTED_SCALES).issubset(set(props["scale"]["enum"])))
        feel = props["feel"]["properties"]
        self.assertEqual(feel["density"]["minimum"], DENSITY_MIN)
        self.assertEqual(feel["density"]["maximum"], DENSITY_MAX)
        self.assertGreater(DENSITY_STEP, 0)
        self.assertGreater(DENSITY_COARSE, DENSITY_STEP)

    def test_card_with_roundtrips_and_validates(self):
        card = load_preset("lofi-coding")
        other = card_with(card, {"tempo_bpm": 95, "feel": {"density": 0.6}})
        self.assertEqual(other.tempo_bpm, 95)
        self.assertEqual(other.feel.density, 0.6)
        self.assertEqual(other.feel.swing, card.feel.swing)
        self.assertEqual(other.channels, card.channels)
        with self.assertRaises(StyleCardError):
            card_with(card, {"tempo_bpm": 999})


class KeyHandlingTests(unittest.TestCase):
    def test_repeat_adjust_and_multiple_edits_accumulate(self):
        state = _state()
        for _ in range(5):
            result = handle_key(state, KEY_RIGHT)
            self.assertTrue(result.pending_changed)
        self.assertEqual(state.pending_card.tempo_bpm, 89)
        # Down x3 selects Complexity, then right adds density.
        for _ in range(3):
            handle_key(state, KEY_DOWN)
        self.assertEqual(state.selected_control, "complexity")
        handle_key(state, KEY_RIGHT)
        self.assertEqual(state.pending_card.tempo_bpm, 89)
        self.assertEqual(state.pending_card.feel.density, 0.55)
        self.assertEqual(state.card.tempo_bpm, 84)
        self.assertEqual(state.card.feel.density, 0.5)

    def test_selection_up_down_wraps(self):
        state = _state()
        self.assertEqual(state.selected, 0)
        handle_key(state, KEY_UP)
        self.assertEqual(state.selected, len(CONTROL_IDS) - 1)
        handle_key(state, KEY_DOWN)
        self.assertEqual(state.selected, 0)
        for _ in range(4):
            handle_key(state, KEY_DOWN)
        self.assertEqual(state.selected, 0)

    def test_page_keys_are_coarse(self):
        state = _state()
        handle_key(state, KEY_PAGE_UP)
        self.assertEqual(state.pending_card.tempo_bpm, 79)
        handle_key(state, KEY_PAGE_DOWN)
        self.assertIsNone(state.pending_card)
        for _ in range(3):
            handle_key(state, KEY_DOWN)
        handle_key(state, KEY_PAGE_UP)
        self.assertEqual(state.pending_card.feel.density, 0.4)
        handle_key(state, KEY_PAGE_DOWN)
        self.assertIsNone(state.pending_card)

    def test_esc_cancels_all_pending_edits(self):
        state = _state()
        handle_key(state, KEY_RIGHT)  # tempo
        for _ in range(3):
            handle_key(state, KEY_DOWN)
        handle_key(state, KEY_RIGHT)  # complexity
        self.assertIsNotNone(state.pending_card)
        result = handle_key(state, KEY_ESCAPE)
        self.assertTrue(result.pending_changed)
        self.assertIsNone(state.pending_card)
        result = handle_key(state, KEY_ESCAPE)
        self.assertFalse(result.pending_changed)
        self.assertEqual(state.card.tempo_bpm, 84)

    def test_help_toggles_and_blocks_adjust(self):
        state = _state()
        result = handle_key(state, KEY_HELP)
        self.assertTrue(result.handled)
        self.assertTrue(state.help_open)
        handle_key(state, KEY_RIGHT)
        self.assertIsNone(state.pending_card)
        frame = render_frame(state, "en")
        self.assertIsNone(frame.selected_line)
        self.assertTrue(any("Help" in line for line in frame.lines))
        handle_key(state, KEY_ESCAPE)
        self.assertFalse(state.help_open)
        handle_key(state, KEY_HELP)
        self.assertTrue(state.help_open)
        handle_key(state, KEY_HELP)
        self.assertFalse(state.help_open)

    def test_quit_flag(self):
        state = _state()
        result = handle_key(state, KEY_QUIT)
        self.assertTrue(result.quit)
        self.assertTrue(result.handled)

    def test_unknown_key_is_ignored(self):
        state = _state()
        result = handle_key(state, "not-a-key")
        self.assertFalse(result.handled)
        self.assertFalse(result.quit)


class AppliedAndFrameTests(unittest.TestCase):
    def test_header_keeps_committed_values_while_pending(self):
        state = _state("en")
        before = render_frame(state, "en").lines
        adjust_control(state, "tempo", 1)
        adjust_control(state, "key", 1)
        adjust_control(state, "scale", 1)
        adjust_control(state, "complexity", 1)
        pending_frame = render_frame(state, "en")
        # Header/Now lines are unchanged; pending edits never leak there.
        self.assertEqual(pending_frame.lines[3:7], before[3:7])
        self.assertIn("Tempo: 84 BPM", before[4])
        rows = pending_frame.lines[9:13]
        self.assertIn("84 BPM -> 85 BPM - pending, next pattern", rows[0])
        self.assertIn("D -> D# - pending, next pattern", rows[1])
        self.assertIn("Dorian -> Major - pending, next pattern", rows[2])
        self.assertIn("50% -> 55% - pending, next pattern", rows[3])
        self.assertIn("Changes apply at the next pattern boundary.", pending_frame.lines[15])
        self.assertEqual(pending_frame.lines[9][0], ">")

    def test_mark_applied_updates_committed_and_status(self):
        state = _state("en")
        adjust_control(state, "tempo", 1)
        adjust_control(state, "complexity", 1)
        pending = state.pending_card
        self.assertTrue(mark_applied(state, pending))
        self.assertEqual(state.card.tempo_bpm, 85)
        self.assertEqual(state.card.feel.density, 0.55)
        self.assertIsNone(state.pending_card)
        self.assertEqual(
            state.status_message,
            "Applied: Tempo 84 BPM -> 85 BPM, Complexity 50% -> 55%",
        )
        frame = render_frame(state, "en")
        self.assertIn("85 BPM", frame.lines[4])
        self.assertIn("Applied: Tempo 84 BPM -> 85 BPM", frame.lines[14])
        self.assertNotIn("pending", frame.lines[9])

    def test_mark_applied_keeps_newer_pending_edit(self):
        state = _state("en")
        adjust_control(state, "tempo", 1)
        first_pending = state.pending_card
        adjust_control(state, "key", 1)
        newer_pending = state.pending_card
        self.assertNotEqual(newer_pending, first_pending)
        self.assertTrue(mark_applied(state, first_pending))
        self.assertEqual(state.card.tempo_bpm, 85)
        self.assertEqual(state.card.key, "D")
        self.assertEqual(state.pending_card, newer_pending)
        self.assertEqual(state.pending_card.tempo_bpm, 85)
        self.assertEqual(state.pending_card.key, "D#")

    def test_applied_two_line_summary_wins_over_newer_pending_hint(self):
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                state = _state(lang)
                adjust_control(state, "tempo", 1)
                adjust_control(state, "key", 1)
                adjust_control(state, "scale", 1)
                adjust_control(state, "complexity", 1)
                applied = state.pending_card
                adjust_control(state, "tempo", 1)
                newer_pending = state.pending_card
                self.assertNotEqual(newer_pending, applied)
                self.assertTrue(mark_applied(state, applied))
                self.assertEqual(state.pending_card, newer_pending)
                frame = render_frame(
                    state, lang, width=FRAME_WIDTH, height=FRAME_HEIGHT
                )
                status_region = [
                    line.strip() for line in frame.lines[14:16]
                ]
                self.assertTrue(all(status_region))
                # Both reserved status rows carry the full applied summary;
                # the pending hint is omitted instead of truncating it.
                self.assertEqual(" ".join(status_region), state.status_message)
                self.assertNotIn(
                    t(lang, "pending_hint").strip(), " ".join(status_region)
                )
                self.assertIn(t(lang, "pending_note"), frame.lines[9])

    def test_invalid_edit_leaves_existing_valid_pending_untouched(self):
        state = _state("en")
        adjust_control(state, "tempo", 1)
        pending = state.pending_card
        with self.assertRaises(StyleCardError):
            set_control_value(state, "tempo", 999)
        self.assertEqual(state.pending_card, pending)
        self.assertEqual(state.card.tempo_bpm, 84)
        with self.assertRaises(StyleCardError):
            set_control_value(state, "key", "H")
        self.assertEqual(state.pending_card, pending)

    def test_repeated_edits_and_apply_do_not_grow_source_label(self):
        state = _state("en")
        adjust_control(state, "tempo", 1)
        self.assertTrue(state.pending_card.source.endswith(" (tui pending)"))
        self.assertEqual(state.pending_card.source.count("(tui pending)"), 1)
        mark_applied(state, state.pending_card)
        self.assertEqual(state.card.source.count("(tui pending)"), 1)
        adjust_control(state, "key", 1)
        adjust_control(state, "scale", 1)
        self.assertEqual(state.pending_card.source.count("(tui pending)"), 1)
        self.assertNotIn("(tui pending) (tui pending)", state.pending_card.source)

    def test_mark_applied_summary_sv_and_all_four_controls(self):
        state = _state("sv")
        adjust_control(state, "tempo", 1)
        adjust_control(state, "key", 1)
        adjust_control(state, "scale", 1)
        adjust_control(state, "complexity", 1)
        mark_applied(state, state.pending_card)
        self.assertTrue(state.status_message.startswith("Tillämpat: "))
        self.assertIn("Tempo 84 BPM → 85 BPM", state.status_message)
        self.assertIn("Tonart D → D#", state.status_message)
        self.assertIn("Skala Dorisk → Dur", state.status_message)
        self.assertIn("Komplexitet 50% → 55%", state.status_message)
        self.assertEqual(
            describe_card_changes(state.card, state.card, "sv"),
            "",
        )

    def test_scale_labels_localized(self):
        state = _state("en")
        self.assertEqual(control_value(state.card, "scale", "en"), "Dorian")
        self.assertEqual(control_value(state.card, "scale", "sv"), "Dorisk")
        minor = card_with(state.card, {"scale": "minor"})
        major = card_with(state.card, {"scale": "major"})
        self.assertEqual(control_value(minor, "scale", "sv"), "Moll")
        self.assertEqual(control_value(major, "scale", "sv"), "Dur")
        self.assertEqual(control_value(minor, "scale", "en"), "Minor")
        self.assertEqual(control_value(major, "scale", "en"), "Major")
        self.assertEqual(control_label("sv", "complexity"), "Komplexitet")

    def test_frame_80x24_en_and_sv(self):
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                state = _state(lang)
                state.meter = MeterSnapshot(
                    engine_cpu=24.4,
                    system_cpu=12.2,
                    rss_mb=148.2,
                    queue_len=2,
                    queue_capacity=3,
                    last_mix_ms=490.0,
                )
                frame = render_frame(state, lang, width=FRAME_WIDTH, height=FRAME_HEIGHT)
                self.assertEqual(len(frame.lines), 24)
                self.assertTrue(all(len(line) == 80 for line in frame.lines))
                self.assertEqual(frame.selected_line, 9)
                self.assertTrue(frame.lines[9].startswith("> "))
                for row in range(10, 13):
                    self.assertFalse(frame.lines[row].startswith("> "))
                # ASCII bars only (no Unicode block drawing characters).
                joined = "\n".join(frame.lines)
                for bad in ("█", "▓", "▒", "░"):
                    self.assertNotIn(bad, joined)
                self.assertIn("[", frame.lines[5])
                self.assertIn("#", frame.lines[5])
                self.assertIn("-", frame.lines[5])
                if lang == "en":
                    self.assertIn("Key: D", frame.lines[4])
                    self.assertIn("Scale: Dorian", frame.lines[4])
                    self.assertIn("base density, varies by section", frame.lines[12])
                    self.assertIn(
                        "Meter Engine 24% (1 core) - System 12% - RAM 148 MB - Audio 2/3 - Mix 490 ms",
                        frame.lines[17],
                    )
                else:
                    self.assertIn("Tonart: D", frame.lines[4])
                    self.assertIn("Skala: Dorisk", frame.lines[4])
                    self.assertIn("grunddensitet, varierar per sektion", frame.lines[12])
                    self.assertIn(
                        "Mätare Motor 24% (1 kärna) · System 12% · RAM 148 MB · Ljud 2/3 · Mix 490 ms",
                        frame.lines[17],
                    )

    def test_english_frames_are_ascii_only_normally_and_in_help(self):
        state = _state("en")
        state.status_message = "Applied: Tempo 84 BPM -> 85 BPM"
        state.meter = MeterSnapshot(
            engine_cpu=24.4,
            system_cpu=12.2,
            rss_mb=148.2,
            queue_len=2,
            queue_capacity=3,
            last_mix_ms=490.0,
            warning="engine_budget",
        )
        for help_open in (False, True):
            with self.subTest(help_open=help_open):
                state.help_open = help_open
                frame = render_frame(state, "en", width=80, height=24)
                joined = "\n".join(frame.lines)
                self.assertTrue(
                    all(ord(char) < 128 for char in joined),
                    "English 80x24 frame contains non-ASCII text",
                )

    def test_frame_without_meter_shows_meter_na(self):
        state = _state("en")
        frame = render_frame(state, "en")
        self.assertEqual(frame.lines[17].strip(), "Meter n/a")
        self.assertEqual(frame.lines[18].strip(), "")
        sv = _state("sv")
        sv_frame = render_frame(sv, "sv")
        self.assertEqual(sv_frame.lines[17].strip(), "Mätare n/a")

    def test_ascii_bar_bounds(self):
        self.assertEqual(ascii_bar(0.0, width=10), "[----------]")
        self.assertEqual(ascii_bar(1.0, width=10), "[##########]")
        self.assertEqual(ascii_bar(-1.0, width=10), "[----------]")
        self.assertEqual(ascii_bar(2.0, width=10), "[##########]")
        self.assertEqual(ascii_bar(0.5, width=10), "[#####-----]")

    def test_help_frame_80x24_both_languages(self):
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                state = _state(lang)
                state.help_open = True
                frame = render_frame(state, lang, width=80, height=24)
                self.assertEqual(len(frame.lines), 24)
                self.assertTrue(all(len(line) <= 80 for line in frame.lines))
                self.assertIsNone(frame.selected_line)
                joined = "\n".join(frame.lines)
                self.assertIn(t(lang, "help_title"), joined)
                self.assertIn(t(lang, "help_close_hint"), joined)
                self.assertIn(t(lang, "help_pending_text").split()[0], joined)
                # Review copy stays within the same 23 content rows (row 23
                # remains available as padding).
                self.assertEqual(frame.lines[23].strip(), "")
                self.assertIn(t(lang, "help_quit"), joined)
                self.assertIn(t(lang, "help_meter_text").split()[0], joined)

    def test_help_copy_review_fixes_both_languages(self):
        en_state = _state("en")
        en_state.help_open = True
        en_joined = " ".join(
            " ".join(render_frame(en_state, "en").lines).split()
        )
        self.assertIn("Up/Down", en_joined)
        self.assertNotIn("↑", en_joined)
        self.assertIn("5 s over / 10 s under thresholds", en_joined)
        sv_state = _state("sv")
        sv_state.help_open = True
        sv_joined = " ".join(
            " ".join(render_frame(sv_state, "sv").lines).split()
        )
        self.assertIn("processens CPU på en kärna", sv_joined)
        self.assertIn("Avsluta och stoppa uppspelningen", sv_joined)
        self.assertIn("rullar runt", sv_joined)
        self.assertIn("5 s över / 10 s under trösklar", sv_joined)
        self.assertNotIn("processorns CPU", sv_joined)

    def test_help_frame_states_warning_thresholds_both_languages(self):
        expected = {
            "en": ">30% engine CPU, >=900 MB RAM, >=90% system CPU",
            "sv": ">30 % motor-CPU, >=900 MB RAM, >=90 % system-CPU",
        }
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                state = _state(lang)
                state.help_open = True
                frame = render_frame(state, lang, width=FRAME_WIDTH, height=FRAME_HEIGHT)
                joined = " ".join(" ".join(frame.lines).split())
                self.assertIn(expected[lang], joined)
                self.assertTrue(all(len(line) <= 80 for line in frame.lines))
                self.assertEqual(frame.lines[23].strip(), "")

    def test_hint_coarse_is_grovsteg_in_swedish(self):
        state = _state("sv")
        frame = render_frame(state, "sv")
        hints = "\n".join(frame.lines[20:22])
        self.assertIn("PgUp/PgDn grovsteg", hints)
        for line in frame.lines:
            self.assertLessEqual(len(line), 80)

    def test_small_terminal_notice_both_languages(self):
        for lang in ("en", "sv"):
            for width, height in ((79, 24), (80, 23), (40, 10)):
                with self.subTest(lang=lang, width=width, height=height):
                    state = _state(lang)
                    frame = render_frame(
                        state, lang, width=width, height=height
                    )
                    self.assertEqual(len(frame.lines), height)
                    self.assertTrue(
                        all(len(line) == width for line in frame.lines)
                    )
                    self.assertIsNone(frame.selected_line)
                    joined = " ".join(" ".join(frame.lines).split())
                    expected = " ".join(
                        t(
                            lang,
                            "terminal_too_small",
                            width=width,
                            height=height,
                        ).split()
                    )
                    self.assertIn(expected, joined)
                    self.assertIn(f"{width}x{height}", joined)
                    self.assertNotIn("CONTROLS", joined)
                    self.assertNotIn("KONTROLLER", joined)


class I18nTests(unittest.TestCase):
    def test_catalog_key_and_placeholder_parity(self):
        self.assertEqual(set(STRINGS["en"]), set(STRINGS["sv"]))
        for key in STRINGS["en"]:
            with self.subTest(key=key):
                english = STRINGS["en"][key]
                swedish = STRINGS["sv"][key]
                self.assertTrue(english)
                self.assertTrue(swedish)
                self.assertEqual(
                    _placeholders(english), _placeholders(swedish)
                )
        self.assertNotEqual(STRINGS["en"]["scale_dorian"], STRINGS["sv"]["scale_dorian"])
        self.assertEqual(STRINGS["en"]["help_title"], t("en", "help_title"))
        self.assertEqual(STRINGS["sv"]["help_title"], t("sv", "help_title"))

    def test_detect_lang_precedence(self):
        self.assertEqual(detect_lang({}), "en")
        self.assertEqual(detect_lang({"LANG": "sv_SE.UTF-8"}), "sv")
        self.assertEqual(detect_lang({"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(
            detect_lang({"LC_ALL": "sv_SE.UTF-8", "LANG": "en_US.UTF-8"}), "sv"
        )
        self.assertEqual(
            detect_lang({"LC_ALL": "C", "LANG": "sv_SE.UTF-8"}), "en"
        )
        self.assertEqual(
            detect_lang({"LC_ALL": "", "LC_MESSAGES": "sv", "LANG": "en"}), "sv"
        )

    def test_normalize_lang(self):
        self.assertEqual(normalize_lang("sv"), "sv")
        self.assertEqual(normalize_lang("EN"), "en")
        self.assertEqual(normalize_lang(None), "en")
        with self.assertRaises(ValueError):
            normalize_lang("fr")

    def test_english_catalogue_is_ascii_only(self):
        for key, value in STRINGS["en"].items():
            with self.subTest(key=key):
                self.assertTrue(
                    all(ord(char) < 128 for char in value),
                    f"non-ASCII English string {key!r}: {value!r}",
                )

    def test_encoding_fallback_for_swedish(self):
        self.assertTrue(can_encode_lang("en", "ascii"))
        self.assertFalse(can_encode_lang("sv", "ascii"))
        self.assertTrue(can_encode_lang("sv", "utf-8"))
        self.assertEqual(
            resolve_lang_for_terminal(
                "sv", env={"LANG": "sv_SE.UTF-8"}, encoding="utf-8"
            ),
            "sv",
        )
        self.assertEqual(
            resolve_lang_for_terminal(
                "sv", env={"LC_ALL": "C", "LANG": "C"}, encoding="utf-8"
            ),
            "en",
        )
        self.assertEqual(
            resolve_lang_for_terminal(
                "sv",
                env={"LC_ALL": "C", "LC_CTYPE": "en_US.UTF-8", "LANG": "C"},
                encoding="utf-8",
            ),
            "en",
        )
        self.assertEqual(
            resolve_lang_for_terminal("sv", encoding="ascii"), "en"
        )
        self.assertEqual(
            resolve_lang_for_terminal("en", encoding="ascii"), "en"
        )


if __name__ == "__main__":
    unittest.main()
