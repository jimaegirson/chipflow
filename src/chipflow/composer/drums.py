"""16th-grid drum generators with fills and ghost/velocity variation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..audio.samples import sample_index
from ..stylecard import StyleCard
from .events import Event
from .rng import make_rng
from .variations import humanize

if TYPE_CHECKING:  # pragma: no cover
    from .arranger import SectionContext


def _perc_token(sample_name: str) -> str:
    if sample_name in ("kick1", "kick2", "soft_kick"):
        return "k-1"
    if sample_name == "rim":
        return "r-1"
    if sample_name in ("snare1", "snare2"):
        return "s-1"
    if sample_name == "open_hat":
        return "o-1"
    if sample_name in ("hat1", "hat2"):
        return "h-1"
    return "n-1"


def _vol(ctx: "SectionContext", base: float, rng, spread: int = 3) -> int:
    factor = 0.82 + 0.25 * ctx.energy
    return humanize(rng, int(round(base * factor)), spread, min_value=12, max_value=100)


def _bar_soft(
    ctx: "SectionContext",
    bar_index: int,
    rng,
    kick_name: str,
    snare_name: str,
    hat_name: str,
    noise_name: str | None,
) -> list[tuple[int, str, int, int]]:
    """Return hits for one soft-4otf bar as (offset, token, sample_idx, volume)."""
    kick_idx = sample_index(kick_name)
    snare_idx = sample_index(snare_name)
    hat_idx = sample_index(hat_name)
    noise_idx = sample_index(noise_name) if noise_name else None
    kick_token = _perc_token(kick_name)
    snare_token = _perc_token(snare_name)
    hat_token = _perc_token(hat_name)
    noise_token = _perc_token(noise_name) if noise_name else None
    hits: dict[int, tuple[str, int, int]] = {}

    def put(offset: int, token: str, sample_idx: int, base: float, spread: int = 3):
        hits[offset] = (token, sample_idx, _vol(ctx, base, rng, spread))

    put(0, kick_token, kick_idx, 60)
    put(4, kick_token, kick_idx, 56)
    put(8, kick_token, kick_idx, 58)
    put(12, kick_token, kick_idx, 56)
    put(2, hat_token, hat_idx, 34)
    put(6, hat_token, hat_idx, 30)
    put(10, hat_token, hat_idx, 34)
    put(14, hat_token, hat_idx, 30)

    # Soft backbeat on odd bars; pattern-parity variation at beat 3.
    if bar_index % 2 == 1:
        put(12, snare_token, snare_idx, 50)
    if ctx.section_index % 2 == 1:
        put(8, snare_token, snare_idx, 46)

    # Soft noise/sleigh jingle on alternate bars (offbeat pickups).
    if noise_token is not None and noise_idx is not None and bar_index % 2 == 0:
        put(14, noise_token, noise_idx, 42)

    # Sparse ghost snare/rim ticks at higher energy.
    if ctx.energy > 0.48 and ctx.density > 0.45:
        if rng.random() < 0.6:
            put(3, snare_token, snare_idx, 28, 2)
        if rng.random() < 0.5:
            put(11, snare_token, snare_idx, 30, 2)

    # Light phrase-end fill on the last bar of non-final patterns.
    if bar_index == 3 and not ctx.is_last_pattern and ctx.density > 0.5:
        put(13, snare_token, snare_idx, 42, 2)
        put(14, snare_token, snare_idx, 46, 2)
        if noise_token is not None and noise_idx is not None:
            put(15, noise_token, noise_idx, 44, 2)

    return [(offset, hit[0], hit[1], hit[2]) for offset, hit in sorted(hits.items())]


def _bar_4otf(
    ctx: "SectionContext",
    bar_index: int,
    rng,
    kick_name: str,
    snare_name: str,
    hat_name: str,
    noise_name: str | None,
) -> list[tuple[int, str, int, int]]:
    kick_idx = sample_index(kick_name)
    snare_idx = sample_index(snare_name)
    hat_idx = sample_index(hat_name)
    noise_idx = sample_index(noise_name) if noise_name else None
    kick_token = _perc_token(kick_name)
    snare_token = _perc_token(snare_name)
    hat_token = _perc_token(hat_name)
    noise_token = _perc_token(noise_name) if noise_name else None
    hits: dict[int, tuple[str, int, int]] = {}

    def put(offset: int, token: str, sample_idx: int, base: float, spread: int = 3):
        hits[offset] = (token, sample_idx, _vol(ctx, base, rng, spread))

    put(0, kick_token, kick_idx, 86)
    put(4, kick_token, kick_idx, 80)
    put(8, kick_token, kick_idx, 84)
    put(12, kick_token, kick_idx, 80)
    put(2, hat_token, hat_idx, 40)
    put(6, hat_token, hat_idx, 34)
    put(10, hat_token, hat_idx, 38)
    put(14, hat_token, hat_idx, 34)

    # Snare backbeat every other bar (one channel cannot layer kick + snare).
    if bar_index % 2 == 1:
        put(12, snare_token, snare_idx, 78)

    if ctx.energy > 0.55 and ctx.density > 0.55:
        put(3, snare_token, snare_idx, 27, 2)
        put(11, snare_token, snare_idx, 29, 2)
        if ctx.section_index % 2 == 1:
            put(15, snare_token, snare_idx, 34, 2)

    if bar_index == 3 and not ctx.is_last_pattern and ctx.density > 0.55:
        put(13, snare_token, snare_idx, 58, 2)
        put(14, snare_token, snare_idx, 62, 2)
        put(15, snare_token, snare_idx, 68, 2)

    return [(offset, hit[0], hit[1], hit[2]) for offset, hit in sorted(hits.items())]


def _bar_boom_bap(
    ctx: "SectionContext",
    bar_index: int,
    rng,
    kick_name: str,
    snare_name: str,
    hat_name: str,
    noise_name: str | None,
) -> list[tuple[int, str, int, int]]:
    """Mellow swung boom-bap bar: syncopated kick, backbeat, ghosts, shaker."""
    kick_idx = sample_index(kick_name)
    snare_idx = sample_index(snare_name)
    hat_idx = sample_index(hat_name)
    noise_idx = sample_index(noise_name) if noise_name else None
    kick_token = _perc_token(kick_name)
    snare_token = _perc_token(snare_name)
    hat_token = _perc_token(hat_name)
    noise_token = _perc_token(noise_name) if noise_name else None
    hits: dict[int, tuple[str, int, int]] = {}

    def put(offset: int, token: str, sample_idx: int, base: float, spread: int = 3):
        hits[offset] = (token, sample_idx, _vol(ctx, base, rng, spread))

    templates = (
        {"kicks": (0, 7), "ghost": (11,), "shaker": (3, 15)},
        {"kicks": (0, 10), "ghost": (7, 15), "shaker": (3, 11)},
        {"kicks": (0, 7, 14), "ghost": (11,), "shaker": (3, 15)},
        {"kicks": (0, 10), "ghost": (7, 11), "shaker": (3, 15)},
    )
    template = templates[(ctx.section_index + bar_index) % len(templates)]

    # Swung 8th-note hats with varied velocities; kicks/snares overwrite when
    # they share a row (the drum channel is monophonic, like a tracker track).
    for slot, offset in enumerate((2, 6, 10, 14)):
        base_hat = (36, 30, 34, 28)[slot]
        if ctx.section_name in ("intro", "outro") and slot == 3:
            base_hat -= 4
        put(offset, hat_token, hat_idx, base_hat)

    for offset in template["kicks"]:
        put(offset, kick_token, kick_idx, 78 if offset == 0 else 68)
    put(4, snare_token, snare_idx, 74)
    put(12, snare_token, snare_idx, 78)

    if ctx.energy >= 0.25:
        for offset in template["ghost"]:
            if offset not in hits:
                put(offset, snare_token, snare_idx, 28, 2)
    if noise_token is not None and noise_idx is not None and ctx.density >= 0.25:
        for offset in template["shaker"]:
            if offset not in hits:
                put(offset, noise_token, noise_idx, 24, 2)

    # Sparse extra 16th texturing on higher-energy/higher-density sections.
    if ctx.energy >= 0.5 and ctx.density > 0.5:
        for offset in (1, 9):
            if offset not in hits:
                put(offset, hat_token, hat_idx, 22, 2)

    return [(offset, hit[0], hit[1], hit[2]) for offset, hit in sorted(hits.items())]


def _fill_boom_bap(
    ctx: "SectionContext",
    rng,
    kick_name: str,
    snare_name: str,
    hat_name: str,
    noise_name: str | None,
) -> list[tuple[int, str, int, int]]:
    kick_idx = sample_index(kick_name)
    snare_idx = sample_index(snare_name)
    hat_idx = sample_index(hat_name)
    kick_token = _perc_token(kick_name)
    snare_token = _perc_token(snare_name)
    hat_token = _perc_token(hat_name)
    if noise_name:
        last_token, last_idx = _perc_token(noise_name), sample_index(noise_name)
    else:
        last_token, last_idx = snare_token, snare_idx
    # Warm boom-bap turnaround: syncopated kick, snare roll build, shaker flick.
    template = (
        (0, kick_token, kick_idx, 74),
        (2, hat_token, hat_idx, 34),
        (3, last_token, last_idx, 26),
        (4, snare_token, snare_idx, 70),
        (6, hat_token, hat_idx, 32),
        (7, kick_token, kick_idx, 64),
        (8, snare_token, snare_idx, 58),
        (10, snare_token, snare_idx, 64),
        (11, last_token, last_idx, 28),
        (12, snare_token, snare_idx, 76),
        (13, snare_token, snare_idx, 58),
        (14, snare_token, snare_idx, 66),
        (15, last_token, last_idx, 30),
    )
    return [
        (offset, token, sample_idx, _vol(ctx, base, rng, 2))
        for offset, token, sample_idx, base in template
    ]


def _fill_soft(
    ctx: "SectionContext",
    rng,
    kick_name: str,
    snare_name: str,
    hat_name: str,
    noise_name: str | None,
) -> list[tuple[int, str, int, int]]:
    kick_idx = sample_index(kick_name)
    snare_idx = sample_index(snare_name)
    hat_idx = sample_index(hat_name)
    kick_token = _perc_token(kick_name)
    snare_token = _perc_token(snare_name)
    hat_token = _perc_token(hat_name)
    last_token, last_idx = (
        (_perc_token(noise_name), sample_index(noise_name))
        if noise_name
        else (snare_token, snare_idx)
    )
    template = (
        (0, kick_token, kick_idx, 60),
        (2, hat_token, hat_idx, 34),
        (4, snare_token, snare_idx, 46),
        (6, hat_token, hat_idx, 32),
        (8, kick_token, kick_idx, 56),
        (9, snare_token, snare_idx, 42),
        (10, snare_token, snare_idx, 46),
        (11, snare_token, snare_idx, 44),
        (12, snare_token, snare_idx, 50),
        (13, snare_token, snare_idx, 50),
        (14, snare_token, snare_idx, 54),
        (15, last_token, last_idx, 48),
    )
    return [
        (offset, token, sample_idx, _vol(ctx, base, rng, 2))
        for offset, token, sample_idx, base in template
    ]


def _fill_hard(
    ctx: "SectionContext",
    rng,
    kick_name: str,
    snare_name: str,
    hat_name: str,
    noise_name: str | None,
) -> list[tuple[int, str, int, int]]:
    kick_idx = sample_index(kick_name)
    snare_idx = sample_index(snare_name)
    hat_idx = sample_index(hat_name)
    noise_idx = sample_index(noise_name) if noise_name else snare_idx
    kick_token = _perc_token(kick_name)
    snare_token = _perc_token(snare_name)
    hat_token = _perc_token(hat_name)
    noise_token = _perc_token(noise_name) if noise_name else snare_token
    if noise_name:
        template = (
            (0, kick_token, kick_idx, 86),
            (2, hat_token, hat_idx, 38),
            (4, kick_token, kick_idx, 82),
            (6, hat_token, hat_idx, 36),
            (8, noise_token, noise_idx, 62),
            (9, snare_token, snare_idx, 58),
            (10, snare_token, snare_idx, 64),
            (11, snare_token, snare_idx, 62),
            (12, snare_token, snare_idx, 72),
            (13, snare_token, snare_idx, 68),
            (14, snare_token, snare_idx, 78),
            (15, snare_token, snare_idx, 84),
        )
    else:
        template = (
            (0, kick_token, kick_idx, 86),
            (2, hat_token, hat_idx, 38),
            (4, kick_token, kick_idx, 82),
            (6, hat_token, hat_idx, 36),
            (8, snare_token, snare_idx, 62),
            (9, snare_token, snare_idx, 58),
            (10, snare_token, snare_idx, 64),
            (11, snare_token, snare_idx, 62),
            (12, snare_token, snare_idx, 72),
            (13, snare_token, snare_idx, 68),
            (14, snare_token, snare_idx, 78),
            (15, snare_token, snare_idx, 84),
        )
    return [
        (offset, token, sample_idx, _vol(ctx, base, rng, 2))
        for offset, token, sample_idx, base in template
    ]


def compose_drums(
    card: StyleCard,
    ctx: "SectionContext",
    channel: int,
    seed: int,
) -> list[Event]:
    style = card.styles["drums"]
    if style == "none" or ctx.section_name == "break":
        return []
    rng = make_rng(seed, "drums", ctx.section_index)
    events: list[Event] = []
    for bar in range(4):
        bar_start = bar * 16
        kick_name = card.palette["drums_kick"]
        snare_name = card.palette["drums_snare"]
        hat_name = card.palette["drums_hat"]
        noise_name = card.palette.get("noise")
        if ctx.is_last_pattern and bar == 3:
            if style == "soft-4otf":
                hits = _fill_soft(ctx, rng, kick_name, snare_name, hat_name, noise_name)
            elif style == "boom-bap":
                hits = _fill_boom_bap(ctx, rng, kick_name, snare_name, hat_name, noise_name)
            else:
                hits = _fill_hard(ctx, rng, kick_name, snare_name, hat_name, noise_name)
        elif style == "soft-4otf":
            hits = _bar_soft(ctx, bar, rng, kick_name, snare_name, hat_name, noise_name)
        elif style == "4otf":
            hits = _bar_4otf(ctx, bar, rng, kick_name, snare_name, hat_name, noise_name)
        elif style == "boom-bap":
            hits = _bar_boom_bap(ctx, bar, rng, kick_name, snare_name, hat_name, noise_name)
        else:  # pragma: no cover - validated by stylecard
            raise ValueError(f"unsupported drums style {style!r}")
        for offset, token, sample_idx, volume in hits:
            events.append(Event(bar_start + offset, channel, token, sample_idx, volume, "000"))
    events.sort(key=lambda ev: ev.row)
    return events
