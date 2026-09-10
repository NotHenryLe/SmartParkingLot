"""UUIDv7 generation (RFC 9562).

Implemented here rather than pulled from a package so that edge nodes — which
may run on a minimal ARM image — need no extra dependency to produce a valid
idempotency key. Time-ordered, so it also indexes well as a primary key.
"""

import secrets
import time
from uuid import UUID

__all__ = ["uuid7"]


def uuid7() -> UUID:
    """Return a time-ordered UUIDv7.

    Layout: 48-bit unix_ts_ms | 4-bit version | 12-bit rand_a
            | 2-bit variant | 62-bit rand_b
    """
    ts_ms = time.time_ns() // 1_000_000
    value = (ts_ms & 0xFFFF_FFFF_FFFF) << 80
    value |= 0x7 << 76
    value |= secrets.randbits(12) << 64
    value |= 0b10 << 62
    value |= secrets.randbits(62)
    return UUID(int=value)
