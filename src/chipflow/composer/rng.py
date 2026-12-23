"""Deterministic seeded random helpers.

Never touch the global ``random`` state: every generator derives its own
``random.Random`` instance from ``(seed, tags...)`` using a stable hash, so
reordering calls in one generator cannot perturb another.
"""

from __future__ import annotations

import hashlib
import random


def derive_seed(seed: int, *tags: object) -> int:
    """Derive a stable 64-bit seed from a base seed and string/int tags."""
    digest = hashlib.sha256()
    digest.update(str(int(seed)).encode("utf-8"))
    for tag in tags:
        digest.update(b"\x00")
        digest.update(str(tag).encode("utf-8"))
    return int.from_bytes(digest.digest()[:8], "big")


def make_rng(seed: int, *tags: object) -> random.Random:
    """Return an isolated ``random.Random`` for the given seed and tags."""
    return random.Random(derive_seed(seed, *tags))
