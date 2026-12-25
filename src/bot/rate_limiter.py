"""Per-group cooldown + global request rate limiting."""

import time
from collections import defaultdict


class RateLimiter:
    """Simple in-memory rate limiter.

    - Per-group cooldown: minimum seconds between replies to the same group.
    - Global RPM: maximum requests per minute across all groups (sliding window).
    """

    def __init__(self, per_group_cooldown: float = 2.0, global_rpm: int = 30) -> None:
        self._per_group_cooldown = per_group_cooldown
        self._global_rpm = global_rpm

        self._last_group_time: dict[str, float] = {}
        self._global_timestamps: list[float] = []

    def allow_group(self, group_id: str) -> bool:
        """Check whether *group_id* is allowed to trigger a reply right now.

        Returns True if allowed, False if rate-limited.
        """
        now = time.monotonic()

        # --- per-group cooldown ---
        last = self._last_group_time.get(group_id, 0.0)
        if now - last < self._per_group_cooldown:
            return False

        # --- global rate (sliding 60-second window) ---
        cutoff = now - 60.0
        self._global_timestamps = [t for t in self._global_timestamps if t > cutoff]
        if len(self._global_timestamps) >= self._global_rpm:
            return False

        # --- record and allow ---
        self._last_group_time[group_id] = now
        self._global_timestamps.append(now)
        return True
