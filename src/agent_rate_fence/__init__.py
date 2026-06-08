"""agent-rate-fence-py — per-key sliding-window rate limiter for agent/tool calls."""

from __future__ import annotations

import functools
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable


class RateLimitExceeded(Exception):
    """Raised when a rate limit is exceeded."""

    def __init__(self, key: str, max_calls: int, window_seconds: float) -> None:
        self.key = key
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        super().__init__(
            f"Rate limit exceeded for '{key}': "
            f"{max_calls} calls per {window_seconds}s window."
        )


@dataclass
class RateFence:
    """
    Per-key sliding-window rate limiter.

    Tracks call timestamps for each key in a deque. When .check(key) is called,
    it prunes timestamps outside the window and raises RateLimitExceeded if
    the cap is hit. Thread-safe.

    Example::

        fence = RateFence(max_calls=10, window_seconds=60.0)

        # Raises RateLimitExceeded if >10 calls in the last 60s for "user_123"
        fence.check("user_123")

        # Non-raising variant: returns True/False instead of raising
        if fence.allow("user_123"):
            ...

        # Or wrap a function
        @fence.wrap("tool_name")
        def my_tool(query: str) -> str:
            ...
    """

    max_calls: int
    window_seconds: float
    _windows: dict[str, deque] = field(default_factory=dict, init=False, repr=False)
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )

    def __post_init__(self) -> None:
        if self.max_calls < 1:
            raise ValueError(f"max_calls must be >= 1, got {self.max_calls}")
        if self.window_seconds <= 0:
            raise ValueError(f"window_seconds must be > 0, got {self.window_seconds}")

    def check(self, key: str = "default") -> int:
        """
        Record a call for *key* and raise if the rate limit is exceeded.

        Args:
            key: Identifier to track independently (e.g. user ID, tool name).

        Returns:
            Number of calls in the current window (including this one).

        Raises:
            RateLimitExceeded: If max_calls has been reached in the window.
        """
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._windows:
                self._windows[key] = deque()
            window = self._windows[key]
            # prune old timestamps
            while window and window[0] <= cutoff:
                window.popleft()
            if len(window) >= self.max_calls:
                raise RateLimitExceeded(key, self.max_calls, self.window_seconds)
            window.append(now)
            return len(window)

    def allow(self, key: str = "default") -> bool:
        """
        Non-raising variant of :meth:`check`.

        Records a call for *key* and returns ``True`` if it was within the
        limit, or ``False`` if the limit has been reached. Unlike
        :meth:`check`, a rejected call does **not** consume a slot, so a key
        that is being throttled can recover as soon as its window clears.

        This is convenient when you want to branch on the result instead of
        catching :class:`RateLimitExceeded`::

            if fence.allow("user_123"):
                do_work()
            else:
                queue_for_later()

        Args:
            key: Identifier to track independently (e.g. user ID, tool name).

        Returns:
            ``True`` if the call was permitted, ``False`` if it was throttled.
        """
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            window = self._windows.get(key)
            if window is None:
                window = deque()
                self._windows[key] = window
            # prune old timestamps
            while window and window[0] <= cutoff:
                window.popleft()
            if len(window) >= self.max_calls:
                return False
            window.append(now)
            return True

    def remaining(self, key: str = "default") -> int:
        """Return calls remaining in the current window for *key*."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            window = self._windows.get(key, deque())
            count = sum(1 for ts in window if ts > cutoff)
            return max(0, self.max_calls - count)

    def reset(self, key: str | None = None) -> None:
        """Reset the window for *key*, or all keys if key is None."""
        with self._lock:
            if key is None:
                self._windows.clear()
            else:
                self._windows.pop(key, None)

    def wrap(self, key: str = "default") -> Callable:
        """
        Decorator that rate-limits a function under *key*.

        The wrapped function calls :meth:`check` before each invocation, so it
        raises :class:`RateLimitExceeded` once the limit is hit. Function
        metadata (name, docstring, signature) is preserved via
        :func:`functools.wraps`.

        Example::

            @fence.wrap("search_tool")
            def search(query: str) -> str:
                ...
        """

        def decorator(fn: Callable) -> Callable:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                self.check(key)
                return fn(*args, **kwargs)

            return wrapper

        return decorator


def rate_fence(max_calls: int, window_seconds: float = 60.0) -> RateFence:
    """Convenience factory for RateFence."""
    return RateFence(max_calls=max_calls, window_seconds=window_seconds)


__all__ = ["RateFence", "RateLimitExceeded", "rate_fence"]
