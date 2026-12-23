import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from chipflow.stylecard import (
    StyleCardError,
    default_presets_dir,
    list_presets,
    load_preset,
    load_stylecard,
    parse_stylecard,
    repo_root,
)


class StyleCardTests(unittest.TestCase):
    def test_builtin_presets_load(self):
        names = list_presets()
        self.assertEqual(
            names, ["ambient", "christmas", "funk-pop-80s", "lofi-coding", "techno"]
        )
        for name in names:
            card = load_preset(name)
            self.assertEqual(card.version, 1)
            self.assertEqual(card.meter, "4/4")
            self.assertTrue(card.title)
            self.assertGreaterEqual(len(card.progression), 1)
            self.assertEqual(set(card.channels), {"ch1", "ch2", "ch3", "ch4"})

    def test_unknown_preset_is_clear_error(self):
        with self.assertRaises(StyleCardError) as caught:
            load_preset("no-such-preset")
        message = str(caught.exception)
        self.assertIn("unknown preset", message)
        self.assertIn("no-such-preset", message)
        self.assertIn("christmas", message)

    def test_invalid_json_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(StyleCardError) as caught:
                load_stylecard(path)
            self.assertIn("invalid JSON", str(caught.exception))

    def test_unsupported_style_vocabulary_fails_fast(self):
        data = json.loads((default_presets_dir() / "christmas.json").read_text(encoding="utf-8"))
        data["styles"]["melody"] = "classical-motif"
        with self.assertRaises(StyleCardError) as caught:
            parse_stylecard(data)
        message = str(caught.exception)
        self.assertIn("unsupported style", message)
        self.assertIn("classical-motif", message)

    def test_unexpected_property_errors_include_source_path(self):
        data = json.loads((default_presets_dir() / "christmas.json").read_text(encoding="utf-8"))
        data["channels"]["ch5"] = "lead"
        data["extra_field"] = True
        with self.assertRaises(StyleCardError) as caught:
            parse_stylecard(data, source="my-card.json")
        message = str(caught.exception)
        self.assertIn("my-card.json: card: unexpected properties ['extra_field']", message)
        self.assertIn("my-card.json: channels: unexpected properties ['ch5']", message)

    def test_unsupported_progression_symbol_fails_fast(self):
        data = json.loads((default_presets_dir() / "christmas.json").read_text(encoding="utf-8"))
        data["progression"][0][0] = "VIII"
        with self.assertRaises(StyleCardError) as caught:
            parse_stylecard(data)
        message = str(caught.exception)
        self.assertIn("unsupported chord symbol", message)
        self.assertIn("VIII", message)

    def test_invalid_fields_fail_fast(self):
        data = json.loads((default_presets_dir() / "ambient.json").read_text(encoding="utf-8"))
        del data["title"]
        data["tempo_bpm"] = 500
        with self.assertRaises(StyleCardError) as caught:
            parse_stylecard(data)
        message = str(caught.exception)
        self.assertIn("missing required property 'title'", message)
        self.assertIn("tempo_bpm", message)

    def test_unsupported_role_and_meter_fail_fast(self):
        data = json.loads((default_presets_dir() / "ambient.json").read_text(encoding="utf-8"))
        data["channels"]["ch4"] = "counter"
        data["meter"] = "3/4"
        with self.assertRaises(StyleCardError) as caught:
            parse_stylecard(data)
        message = str(caught.exception)
        self.assertIn("unsupported role 'counter'", message)
        self.assertIn("unsupported meter '3/4'", message)

    def test_malformed_value_types_raise_stylecard_error(self):
        base = json.loads((default_presets_dir() / "christmas.json").read_text(encoding="utf-8"))

        def mutated(mutator):
            data = json.loads(json.dumps(base))
            mutator(data)
            return data

        cases = {
            "genre_list": mutated(lambda d: d.__setitem__("genre", ["christmas"])),
            "key_dict": mutated(lambda d: d.__setitem__("key", {"C": 1})),
            "scale_list": mutated(lambda d: d.__setitem__("scale", ["major"])),
            "meter_list": mutated(lambda d: d.__setitem__("meter", ["4/4"])),
            "progression_symbol_list": mutated(
                lambda d: d["progression"][0].__setitem__(0, ["I"])
            ),
            "role_list": mutated(lambda d: d["channels"].__setitem__("ch1", ["lead"])),
            "style_dict": mutated(
                lambda d: d["styles"].__setitem__("melody", {"name": "carol-stepwise"})
            ),
            "palette_list": mutated(lambda d: d["palette"].__setitem__("lead", ["bell"])),
            "section_name_list": mutated(
                lambda d: d["sections"][0].__setitem__("name", ["intro"])
            ),
            "influences_dict": mutated(lambda d: d.__setitem__("influences", {"x": 1})),
        }
        for label, data in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(StyleCardError):
                    parse_stylecard(data)

    def test_load_preset_rejects_path_traversal(self):
        for name in ("../christmas", "sub/christmas", "..", ".hidden", "a\\b", "/etc/passwd"):
            with self.subTest(name=name):
                with self.assertRaises(StyleCardError):
                    load_preset(name)

    def test_validation_error_order_is_deterministic(self):
        data = json.loads((default_presets_dir() / "christmas.json").read_text(encoding="utf-8"))
        data["genre"] = ["christmas"]
        data["styles"]["melody"] = ["carol-stepwise"]
        for key in ("lead", "bass", "drums_kick", "drums_snare", "drums_hat", "noise"):
            data["palette"][key] = {"bad": True}
        data["palette"]["arp"] = ["bad"]
        data["palette"]["chords"] = ["bad"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            script = (
                "import sys\n"
                "from chipflow.stylecard import StyleCardError, load_stylecard\n"
                "try:\n"
                "    load_stylecard(sys.argv[1])\n"
                "except StyleCardError as exc:\n"
                "    print(str(exc))\n"
            )
            outputs = []
            for hash_seed in ("1", "2"):
                env = dict(os.environ)
                env["PYTHONPATH"] = str(repo_root() / "src")
                env["PYTHONHASHSEED"] = hash_seed
                result = subprocess.run(
                    [sys.executable, "-c", script, str(path)],
                    capture_output=True,
                    text=True,
                    check=True,
                    env=env,
                )
                outputs.append(result.stdout)
            self.assertEqual(outputs[0], outputs[1])
            self.assertIn("invalid style card", outputs[0])


if __name__ == "__main__":
    unittest.main()
