"""Style-card loading, validation and preset lookup.

The style card is the contract between the director and the music engine.
There is no director yet, so this module validates the subset of the schema
vocabulary that the procedural composer currently implements (slices 1-3,
including live-control edits validated through ``card_with``) and fails fast
with a clear error for anything outside it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


class StyleCardError(ValueError):
    """Raised when a style card is malformed or uses unsupported vocabulary."""


# ---------------------------------------------------------------------------
# Vocabulary (mirrors schema/stylecard.schema.json and the current engine)
# ---------------------------------------------------------------------------

KEY_PITCH_CLASSES: dict[str, int] = {
    "C": 0,
    "C#": 1,
    "D": 2,
    "D#": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "G": 7,
    "G#": 8,
    "A": 9,
    "A#": 10,
    "B": 11,
}

SCALE_INTERVALS: dict[str, tuple[int, ...]] = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
}

TEMPO_MIN = 50
TEMPO_MAX = 200
DENSITY_MIN = 0.0
DENSITY_MAX = 1.0

GENRES = frozenset(
    {
        "christmas",
        "funk-pop",
        "disco",
        "techno",
        "house",
        "ambient",
        "lo-fi",
        "chiptune",
        "jazz",
        "classical",
        "synthwave",
        "downtempo",
        "drum-and-bass",
        "rock",
        "blues",
        "folk",
        "game",
    }
)

SECTION_NAMES = frozenset({"intro", "A", "A'", "B", "A''", "bridge", "break", "outro"})

SUPPORTED_METER = "4/4"

SUPPORTED_ROLES = frozenset(
    {"lead", "arp", "chords", "bass", "drums", "pad", "rest"}
)

SUPPORTED_PROGRESSION_SYMBOLS = frozenset(
    {"I", "ii", "IV", "V", "vi", "i", "III", "VI", "VII", "iv", "V7"}
)

SUPPORTED_STYLES: dict[str, frozenset[str]] = {
    "melody": frozenset(
        {
            "carol-stepwise",
            "syncopated-hook",
            "arp-lead",
            "ambient-drift",
            "pentatonic-riff",
            "none",
        }
    ),
    "bass": frozenset(
        {"root-fifth", "octave-funk", "driving-8ths", "sub-drone", "walking", "none"}
    ),
    "drums": frozenset({"soft-4otf", "4otf", "boom-bap", "none"}),
    "arp": frozenset({"bell-arpeggio", "pluck-arp", "none"}),
    "chords": frozenset({"offbeat-stabs", "pad-swell", "block-chords", "none"}),
}

PALETTE_VALUES: dict[str, frozenset[str]] = {
    "lead": frozenset(
        {"bell", "pulse12", "pulse25", "pulse50", "saw", "triangle", "sine", "organ"}
    ),
    "bass": frozenset({"tri_bass", "saw_bass", "pulse_bass", "sub_sine"}),
    "arp": frozenset({"bell_hi", "pluck", "pulse12_hi", "saw_hi"}),
    "chords": frozenset({"organ", "warm_pad", "pulse25", "strings"}),
    "drums_kick": frozenset({"kick1", "kick2", "soft_kick"}),
    "drums_snare": frozenset({"snare1", "snare2", "rim"}),
    "drums_hat": frozenset({"hat1", "hat2", "open_hat"}),
    "noise": frozenset({"sleigh", "noise_hit", "shaker"}),
}

PALETTE_REQUIRED = ("lead", "bass", "drums_kick", "drums_snare", "drums_hat")
PALETTE_OPTIONAL = ("arp", "chords", "noise")
PALETTE_KEYS_ORDER = PALETTE_REQUIRED + PALETTE_OPTIONAL
PALETTE_KEYS = frozenset(PALETTE_KEYS_ORDER)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Feel:
    swing: float
    density: float
    energy: float
    brightness: float


@dataclass(frozen=True)
class Section:
    name: str
    bars: int
    energy: float


@dataclass(frozen=True)
class StyleCard:
    version: int
    title: str
    genre: str
    influences: tuple[str, ...]
    tempo_bpm: int
    meter: str
    key: str
    scale: str
    progression: tuple[tuple[str, ...], ...]
    channels: dict[str, str]
    styles: dict[str, str]
    palette: dict[str, str]
    feel: Feel
    sections: tuple[Section, ...]
    source: str = "<card>"


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_keys(
    data: dict[str, Any],
    allowed: set[str] | frozenset[str],
    where: str,
    fail: Callable[[str], None],
) -> None:
    extra = sorted(set(data) - set(allowed), key=str)
    if extra:
        fail(f"{where}: unexpected properties {extra}")


def _validate_stylecard(data: Any, source: str) -> StyleCard:
    errors: list[str] = []

    def fail(msg: str) -> None:
        errors.append(f"{source}: {msg}")

    if not isinstance(data, dict):
        raise StyleCardError(f"{source}: style card must be a JSON object")

    allowed_top = {
        "version",
        "title",
        "genre",
        "influences",
        "tempo_bpm",
        "meter",
        "key",
        "scale",
        "progression",
        "channels",
        "styles",
        "palette",
        "feel",
        "sections",
    }
    _check_keys(data, allowed_top, "card", fail)

    required_top = (
        "version",
        "title",
        "genre",
        "tempo_bpm",
        "meter",
        "key",
        "scale",
        "progression",
        "channels",
        "styles",
        "palette",
        "feel",
        "sections",
    )
    for key in required_top:
        if key not in data:
            fail(f"missing required property {key!r}")

    version = data.get("version")
    if not _is_int(version) or version != 1:
        fail(f"version must be 1, got {version!r}")

    title = data.get("title")
    if not isinstance(title, str) or not (1 <= len(title) <= 60):
        fail("title must be a string of 1..60 characters")

    genre = data.get("genre")
    if not isinstance(genre, str) or genre not in GENRES:
        fail(f"unsupported genre {genre!r}")

    influences_raw = data.get("influences", [])
    influences: tuple[str, ...] = ()
    if not isinstance(influences_raw, list) or len(influences_raw) > 4:
        fail("influences must be an array of at most 4 strings")
    else:
        bad = False
        for item in influences_raw:
            if not isinstance(item, str) or not (1 <= len(item) <= 40):
                fail(f"influences entry {item!r} must be a string of 1..40 characters")
                bad = True
                break
        if not bad:
            influences = tuple(influences_raw)

    tempo = data.get("tempo_bpm")
    if not _is_int(tempo) or not (TEMPO_MIN <= tempo <= TEMPO_MAX):
        fail(f"tempo_bpm must be an integer in {TEMPO_MIN}..{TEMPO_MAX}")
        tempo = 125

    meter = data.get("meter")
    if not isinstance(meter, str) or meter != SUPPORTED_METER:
        fail(f"unsupported meter {meter!r} (current engine supports {SUPPORTED_METER!r})")

    key = data.get("key")
    if not isinstance(key, str) or key not in KEY_PITCH_CLASSES:
        fail(f"unsupported key {key!r}")

    scale = data.get("scale")
    if not isinstance(scale, str) or scale not in SCALE_INTERVALS:
        fail(f"unsupported scale {scale!r}")

    progression_raw = data.get("progression")
    progression: list[tuple[str, ...]] = []
    if not isinstance(progression_raw, list) or not (1 <= len(progression_raw) <= 4):
        fail("progression must be an array of 1..4 progressions")
    else:
        for p_idx, entry in enumerate(progression_raw):
            if not isinstance(entry, list) or not (2 <= len(entry) <= 8):
                fail(f"progression[{p_idx}] must be an array of 2..8 chord symbols")
                continue
            symbols: list[str] = []
            for s_idx, symbol in enumerate(entry):
                if not isinstance(symbol, str) or symbol not in SUPPORTED_PROGRESSION_SYMBOLS:
                    fail(
                        f"progression[{p_idx}][{s_idx}]: unsupported chord symbol "
                        f"{symbol!r} (supported: {', '.join(sorted(SUPPORTED_PROGRESSION_SYMBOLS))})"
                    )
                    continue
                symbols.append(symbol)
            if len(symbols) == len(entry):
                progression.append(tuple(symbols))

    channels_raw = data.get("channels")
    channels: dict[str, str] = {}
    if not isinstance(channels_raw, dict):
        fail("channels must be an object")
    else:
        _check_keys(channels_raw, {"ch1", "ch2", "ch3", "ch4"}, "channels", fail)
        for ch in ("ch1", "ch2", "ch3", "ch4"):
            if ch not in channels_raw:
                fail(f"channels.{ch} is required")
                continue
            role = channels_raw[ch]
            if not isinstance(role, str) or role not in SUPPORTED_ROLES:
                fail(
                    f"channels.{ch}: unsupported role {role!r} "
                    f"(supported: {', '.join(sorted(SUPPORTED_ROLES))})"
                )
                continue
            channels[ch] = role

    styles_raw = data.get("styles")
    styles: dict[str, str] = {}
    if not isinstance(styles_raw, dict):
        fail("styles must be an object")
    else:
        _check_keys(styles_raw, {"melody", "bass", "drums", "arp", "chords"}, "styles", fail)
        for key_name in ("melody", "bass", "drums"):
            if key_name not in styles_raw:
                fail(f"styles.{key_name} is required")
        for key_name in ("melody", "bass", "drums", "arp", "chords"):
            if key_name not in styles_raw:
                continue
            value = styles_raw[key_name]
            if not isinstance(value, str) or value not in SUPPORTED_STYLES[key_name]:
                fail(
                    f"styles.{key_name}: unsupported style {value!r} "
                    f"(supported: {', '.join(sorted(SUPPORTED_STYLES[key_name]))})"
                )
                continue
            styles[key_name] = value

    palette_raw = data.get("palette")
    palette: dict[str, str] = {}
    if not isinstance(palette_raw, dict):
        fail("palette must be an object")
    else:
        _check_keys(palette_raw, PALETTE_KEYS, "palette", fail)
        for key_name in PALETTE_REQUIRED:
            if key_name not in palette_raw:
                fail(f"palette.{key_name} is required")
        for key_name in PALETTE_KEYS_ORDER:
            if key_name not in palette_raw:
                continue
            value = palette_raw[key_name]
            if not isinstance(value, str) or value not in PALETTE_VALUES[key_name]:
                fail(
                    f"palette.{key_name}: unsupported sample {value!r} "
                    f"(supported: {', '.join(sorted(PALETTE_VALUES[key_name]))})"
                )
                continue
            palette[key_name] = value

    feel_raw = data.get("feel")
    feel = Feel(swing=0.0, density=0.5, energy=0.5, brightness=0.5)
    if not isinstance(feel_raw, dict):
        fail("feel must be an object")
    else:
        _check_keys(feel_raw, {"swing", "density", "energy", "brightness"}, "feel", fail)
        ranges = {
            "swing": (0.0, 0.5),
            "density": (DENSITY_MIN, DENSITY_MAX),
            "energy": (0.0, 1.0),
            "brightness": (0.0, 1.0),
        }
        values: dict[str, float] = {}
        for key_name, (lo, hi) in ranges.items():
            if key_name not in feel_raw:
                fail(f"feel.{key_name} is required")
                continue
            value = feel_raw[key_name]
            if not _is_number(value) or not (lo <= value <= hi):
                fail(f"feel.{key_name} must be a number in {lo}..{hi}")
                continue
            values[key_name] = float(value)
        if len(values) == 4:
            feel = Feel(**values)

    sections_raw = data.get("sections")
    sections: list[Section] = []
    if not isinstance(sections_raw, list) or not (1 <= len(sections_raw) <= 8):
        fail("sections must be an array of 1..8 sections")
    else:
        for idx, item in enumerate(sections_raw):
            where = f"sections[{idx}]"
            if not isinstance(item, dict):
                fail(f"{where} must be an object")
                continue
            _check_keys(item, {"name", "bars", "energy"}, where, fail)
            name = item.get("name")
            bars = item.get("bars")
            energy = item.get("energy")
            ok = True
            if not isinstance(name, str) or name not in SECTION_NAMES:
                fail(f"{where}.name: unsupported section name {name!r}")
                ok = False
            if not _is_int(bars) or not (4 <= bars <= 32):
                fail(f"{where}.bars must be an integer in 4..32")
                ok = False
            elif bars % 4 != 0:
                fail(
                    f"{where}.bars must be a multiple of 4 in the current engine "
                    "(a 64-row pattern is 4 bars)"
                )
                ok = False
            if not _is_number(energy) or not (0.0 <= energy <= 1.0):
                fail(f"{where}.energy must be a number in 0..1")
                ok = False
            if ok:
                sections.append(Section(name=name, bars=bars, energy=float(energy)))

    # Semantic checks for the current engine roles.
    if channels and styles and palette:
        roles_present = set(channels.values())
        if "arp" in roles_present:
            if "arp" not in styles:
                fail("a channel has role 'arp' but styles.arp is missing")
            if "arp" not in palette:
                fail("a channel has role 'arp' but palette.arp is missing")
        if "chords" in roles_present:
            if "chords" not in styles:
                fail("a channel has role 'chords' but styles.chords is missing")
            if "chords" not in palette:
                fail("a channel has role 'chords' but palette.chords is missing")
        if "pad" in roles_present:
            if "chords" not in styles:
                fail("a channel has role 'pad' but styles.chords is missing")
            if "chords" not in palette:
                fail("a channel has role 'pad' but palette.chords is missing")

    if errors:
        raise StyleCardError("invalid style card:\n  - " + "\n  - ".join(errors))

    return StyleCard(
        version=1,
        title=str(title),
        genre=str(genre),
        influences=influences,
        tempo_bpm=int(tempo),
        meter=str(meter),
        key=str(key),
        scale=str(scale),
        progression=tuple(progression),
        channels=channels,
        styles=styles,
        palette=palette,
        feel=feel,
        sections=tuple(sections),
        source=source,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def parse_stylecard(data: Any, source: str = "<card>") -> StyleCard:
    """Validate an already-decoded style-card JSON object."""
    return _validate_stylecard(data, source)


def stylecard_to_dict(card: StyleCard) -> dict[str, Any]:
    """Return a fresh JSON-serialisable dict for ``card``."""
    if not isinstance(card, StyleCard):
        raise TypeError(f"expected StyleCard, got {type(card).__name__}")
    return {
        "version": card.version,
        "title": card.title,
        "genre": card.genre,
        "influences": list(card.influences),
        "tempo_bpm": card.tempo_bpm,
        "meter": card.meter,
        "key": card.key,
        "scale": card.scale,
        "progression": [list(entry) for entry in card.progression],
        "channels": dict(card.channels),
        "styles": dict(card.styles),
        "palette": dict(card.palette),
        "feel": {
            "swing": card.feel.swing,
            "density": card.feel.density,
            "energy": card.feel.energy,
            "brightness": card.feel.brightness,
        },
        "sections": [
            {"name": section.name, "bars": section.bars, "energy": section.energy}
            for section in card.sections
        ],
    }


def card_with(
    card: StyleCard,
    changes: dict[str, Any],
    *,
    source: str | None = None,
) -> StyleCard:
    """Return a validated copy of ``card`` with top-level/``feel`` changes.

    Nested ``feel`` changes are shallow-merged into the existing feel object.
    The result is validated through the regular style-card rules, so invalid
    edits fail fast with ``StyleCardError``.
    """
    if not isinstance(changes, dict):
        raise TypeError("changes must be a dict")
    data = stylecard_to_dict(card)
    for key, value in changes.items():
        if key == "feel":
            if not isinstance(value, dict):
                data["feel"] = value
            else:
                merged = dict(data["feel"])
                merged.update(value)
                data["feel"] = merged
        else:
            data[key] = value
    label = source if source is not None else f"{card.source} (edited)"
    return parse_stylecard(data, source=label)


def repo_root() -> Path:
    """Return the repository root (``src/chipflow/stylecard.py`` -> root)."""
    return Path(__file__).resolve().parents[2]


def default_presets_dir() -> Path:
    return repo_root() / "presets"


def list_presets(presets_dir: Path | None = None) -> list[str]:
    directory = Path(presets_dir) if presets_dir is not None else default_presets_dir()
    if not directory.is_dir():
        return []
    return sorted(path.stem for path in directory.glob("*.json"))


def load_stylecard(path: str | Path) -> StyleCard:
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StyleCardError(f"cannot read style card {file_path}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StyleCardError(f"{file_path}: invalid JSON: {exc}") from exc
    return parse_stylecard(data, source=str(file_path))


def load_preset(name: str, presets_dir: Path | None = None) -> StyleCard:
    if not isinstance(name, str) or not name or "/" in name or "\\" in name or name.startswith("."):
        available = ", ".join(list_presets(presets_dir)) or "none"
        raise StyleCardError(f"unknown preset {name!r} (available: {available})")
    directory = Path(presets_dir) if presets_dir is not None else default_presets_dir()
    path = directory / f"{name}.json"
    if not path.is_file():
        available = ", ".join(list_presets(directory)) or "none"
        raise StyleCardError(f"unknown preset {name!r} (available: {available})")
    return load_stylecard(path)
