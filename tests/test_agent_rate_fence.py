"""Tests for agent-rate-fence-py.

These tests use only the Python standard library (``unittest``) so they can
run with no third-party dependencies::

    python3 -m unittest discover -s tests

The ``src`` layout is added to ``sys.path`` below so the suite can run against
the working tree without installing the package first.
"""

import os
import sys
import time
import unittest

# Make ``src/`` importable when running from the repo without installing.
_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from agent_rate_fence import (  # noqa: E402
    RateFence,
    RateLimitExceeded,
    rate_fence,
)


class CheckTests(unittest.TestCase):
    def test_allows_calls_within_limit(self):
        fence = RateFence(max_calls=3, window_seconds=60.0)
        for _ in range(3):
            fence.check("user_1")  # should not raise

    def test_raises_on_exceed(self):
        fence = RateFence(max_calls=2, window_seconds=60.0)
        fence.check("u")
        fence.check("u")
        with self.assertRaises(RateLimitExceeded) as ctx:
            fence.check("u")
        self.assertEqual(ctx.exception.key, "u")
        self.assertEqual(ctx.exception.max_calls, 2)
        self.assertEqual(ctx.exception.window_seconds, 60.0)
        self.assertIn("u", str(ctx.exception))

    def test_keys_are_isolated(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        fence.check("alice")
        fence.check("bob")  # different key — should not raise
        with self.assertRaises(RateLimitExceeded):
            fence.check("alice")

    def test_check_returns_count(self):
        fence = RateFence(max_calls=5, window_seconds=60.0)
        self.assertEqual(fence.check("k"), 1)
        self.assertEqual(fence.check("k"), 2)
        self.assertEqual(fence.check("k"), 3)

    def test_default_key(self):
        fence = RateFence(max_calls=2, window_seconds=60.0)
        fence.check()
        fence.check()
        with self.assertRaises(RateLimitExceeded):
            fence.check()

    def test_window_expiry(self):
        fence = RateFence(max_calls=1, window_seconds=0.1)
        fence.check("k")
        time.sleep(0.15)
        fence.check("k")  # should work — old call expired


class AllowTests(unittest.TestCase):
    def test_allow_returns_true_within_limit(self):
        fence = RateFence(max_calls=2, window_seconds=60.0)
        self.assertTrue(fence.allow("k"))
        self.assertTrue(fence.allow("k"))

    def test_allow_returns_false_when_throttled(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        self.assertTrue(fence.allow("k"))
        self.assertFalse(fence.allow("k"))

    def test_allow_does_not_consume_slot_when_rejected(self):
        # A rejected allow() must not push the window further out: once the
        # window clears, the key recovers fully.
        fence = RateFence(max_calls=1, window_seconds=0.1)
        self.assertTrue(fence.allow("k"))
        self.assertFalse(fence.allow("k"))
        self.assertFalse(fence.allow("k"))  # still rejected, still no slot used
        time.sleep(0.15)
        self.assertTrue(fence.allow("k"))  # recovered after window

    def test_allow_isolated_keys(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        self.assertTrue(fence.allow("a"))
        self.assertTrue(fence.allow("b"))
        self.assertFalse(fence.allow("a"))

    def test_allow_and_check_share_state(self):
        fence = RateFence(max_calls=2, window_seconds=60.0)
        fence.check("k")
        self.assertTrue(fence.allow("k"))
        # Both slots used now.
        self.assertFalse(fence.allow("k"))
        with self.assertRaises(RateLimitExceeded):
            fence.check("k")

    def test_allow_default_key(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        self.assertTrue(fence.allow())
        self.assertFalse(fence.allow())


class RemainingTests(unittest.TestCase):
    def test_remaining_decrements(self):
        fence = RateFence(max_calls=5, window_seconds=60.0)
        self.assertEqual(fence.remaining("x"), 5)
        fence.check("x")
        self.assertEqual(fence.remaining("x"), 4)
        fence.check("x")
        self.assertEqual(fence.remaining("x"), 3)

    def test_remaining_zero_at_limit(self):
        fence = RateFence(max_calls=2, window_seconds=60.0)
        fence.check("k")
        fence.check("k")
        self.assertEqual(fence.remaining("k"), 0)

    def test_remaining_unknown_key(self):
        fence = RateFence(max_calls=10, window_seconds=60.0)
        self.assertEqual(fence.remaining("new_key"), 10)

    def test_remaining_recovers_after_window_expiry(self):
        fence = RateFence(max_calls=2, window_seconds=0.1)
        fence.check("k")
        fence.check("k")
        self.assertEqual(fence.remaining("k"), 0)
        time.sleep(0.15)
        self.assertEqual(fence.remaining("k"), 2)


class ResetTests(unittest.TestCase):
    def test_reset_single_key(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        fence.check("k")
        fence.reset("k")
        fence.check("k")  # should not raise after reset

    def test_reset_all_keys(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        fence.check("a")
        fence.check("b")
        fence.reset()
        fence.check("a")  # should work after global reset
        fence.check("b")

    def test_reset_unknown_key_is_noop(self):
        fence = RateFence(max_calls=1, window_seconds=60.0)
        fence.reset("never_seen")  # must not raise


class WrapTests(unittest.TestCase):
    def test_wrap_decorator(self):
        fence = RateFence(max_calls=2, window_seconds=60.0)

        @fence.wrap("search")
        def search(query):
            return f"results for {query}"

        self.assertEqual(search("python"), "results for python")
        self.assertEqual(search("java"), "results for java")
        with self.assertRaises(RateLimitExceeded):
            search("go")

    def test_wrap_preserves_function_metadata(self):
        fence = RateFence(max_calls=5, window_seconds=60.0)

        @fence.wrap("tool")
        def documented(x):
            """A documented tool."""
            return x

        self.assertEqual(documented.__name__, "documented")
        self.assertEqual(documented.__doc__, "A documented tool.")

    def test_wrap_passes_args_and_kwargs(self):
        fence = RateFence(max_calls=5, window_seconds=60.0)

        @fence.wrap("adder")
        def add(a, b, c=0):
            return a + b + c

        self.assertEqual(add(1, 2), 3)
        self.assertEqual(add(1, 2, c=4), 7)


class FactoryAndValidationTests(unittest.TestCase):
    def test_rate_fence_factory(self):
        fence = rate_fence(max_calls=5, window_seconds=30.0)
        self.assertEqual(fence.max_calls, 5)
        self.assertEqual(fence.window_seconds, 30.0)

    def test_rate_fence_factory_default_window(self):
        fence = rate_fence(max_calls=3)
        self.assertEqual(fence.window_seconds, 60.0)

    def test_error_message_includes_details(self):
        fence = RateFence(max_calls=1, window_seconds=10.0)
        fence.check("tok")
        with self.assertRaises(RateLimitExceeded) as ctx:
            fence.check("tok")
        msg = str(ctx.exception)
        self.assertIn("tok", msg)
        self.assertIn("1", msg)
        self.assertIn("10", msg)

    def test_invalid_max_calls_rejected(self):
        for bad in (0, -1, -10):
            with self.subTest(max_calls=bad):
                with self.assertRaises(ValueError):
                    RateFence(max_calls=bad, window_seconds=60.0)

    def test_invalid_window_rejected(self):
        for bad in (0, 0.0, -1.0):
            with self.subTest(window_seconds=bad):
                with self.assertRaises(ValueError):
                    RateFence(max_calls=1, window_seconds=bad)


if __name__ == "__main__":
    unittest.main()
