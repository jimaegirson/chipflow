"""Small deterministic repetition transforms shared by the generators.

The engine never wants two patterns to be an exact loop. These helpers keep
variations deterministic and musical instead of adding random noise.
"""

from __future__ import annotations

import random
from typing import Sequence, TypeVar

T = TypeVar("T")


def clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def humanize(
    rng: random.Random,
    value: int,
    spread: int = 2,
    min_value: int = 8,
    max_value: int = 100,
) -> int:
    """Add a small deterministic velocity/volume jitter and clamp."""
    if spread <= 0:
        return int(clamp(value, min_value, max_value))
    jitter = rng.randint(-spread, spread)
    return int(clamp(value + jitter, min_value, max_value))


def rotate(seq: Sequence[T], offset: int) -> tuple[T, ...]:
    """Return ``seq`` rotated left by ``offset`` (no-op on empty sequence)."""
    if not seq:
        return ()
    n = len(seq)
    offset %= n
    if offset == 0:
        return tuple(seq)
    return tuple(seq[offset:]) + tuple(seq[:offset])


def invert_contour(
    degrees: Sequence[int],
    pivot: int,
    min_degree: int,
    max_degree: int,
) -> tuple[int, ...]:
    """Mirror a scale-degree contour around ``pivot``, clamped to range."""
    out = []
    for degree in degrees:
        mirrored = pivot - (degree - pivot)
        out.append(int(clamp(mirrored, min_degree, max_degree)))
    return tuple(out)


def transpose_degrees(
    degrees: Sequence[int],
    shift: int,
    min_degree: int,
    max_degree: int,
) -> tuple[int, ...]:
    return tuple(
        int(clamp(degree + shift, min_degree, max_degree)) for degree in degrees
    )


def take_every(seq: Sequence[T], step: int, start: int = 0) -> tuple[T, ...]:
    """Thin a sequence by keeping every ``step``-th element."""
    if step <= 1:
        return tuple(seq)
    return tuple(seq[start::step])
