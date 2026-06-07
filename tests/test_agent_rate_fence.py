"""Tests for agent-rate-fence-py."""

import time
import pytest
from agent_rate_fence import RateFence, RateLimitExceeded, rate_fence


def test_allows_calls_within_limit():
    fence = RateFence(max_calls=3, window_seconds=60.0)
    for _ in range(3):
        fence.check("user_1")  # should not raise


def test_raises_on_exceed():
    fence = RateFence(max_calls=2, window_seconds=60.0)
    fence.check("u")
    fence.check("u")
    with pytest.raises(RateLimitExceeded) as exc_info:
        fence.check("u")
    assert exc_info.value.key == "u"
    assert exc_info.value.max_calls == 2
    assert exc_info.value.window_seconds == 60.0
    assert "u" in str(exc_info.value)


def test_keys_are_isolated():
    fence = RateFence(max_calls=1, window_seconds=60.0)
    fence.check("alice")
    fence.check("bob")  # different key — should not raise
    with pytest.raises(RateLimitExceeded):
        fence.check("alice")


def test_remaining_decrements():
    fence = RateFence(max_calls=5, window_seconds=60.0)
    assert fence.remaining("x") == 5
    fence.check("x")
    assert fence.remaining("x") == 4
    fence.check("x")
    assert fence.remaining("x") == 3


def test_remaining_zero_at_limit():
    fence = RateFence(max_calls=2, window_seconds=60.0)
    fence.check("k")
    fence.check("k")
    assert fence.remaining("k") == 0


def test_remaining_unknown_key():
    fence = RateFence(max_calls=10, window_seconds=60.0)
    assert fence.remaining("new_key") == 10


def test_reset_single_key():
    fence = RateFence(max_calls=1, window_seconds=60.0)
    fence.check("k")
    fence.reset("k")
    fence.check("k")  # should not raise after reset


def test_reset_all_keys():
    fence = RateFence(max_calls=1, window_seconds=60.0)
    fence.check("a")
    fence.check("b")
    fence.reset()
    fence.check("a")  # should work after global reset
    fence.check("b")


def test_window_expiry():
    fence = RateFence(max_calls=1, window_seconds=0.1)
    fence.check("k")
    time.sleep(0.15)
    fence.check("k")  # should work — old call expired


def test_check_returns_count():
    fence = RateFence(max_calls=5, window_seconds=60.0)
    assert fence.check("k") == 1
    assert fence.check("k") == 2
    assert fence.check("k") == 3


def test_default_key():
    fence = RateFence(max_calls=2, window_seconds=60.0)
    fence.check()
    fence.check()
    with pytest.raises(RateLimitExceeded):
        fence.check()


def test_wrap_decorator():
    fence = RateFence(max_calls=2, window_seconds=60.0)

    @fence.wrap("search")
    def search(query):
        return f"results for {query}"

    assert search("python") == "results for python"
    assert search("java") == "results for java"
    with pytest.raises(RateLimitExceeded):
        search("go")


def test_rate_fence_factory():
    fence = rate_fence(max_calls=5, window_seconds=30.0)
    assert fence.max_calls == 5
    assert fence.window_seconds == 30.0


def test_error_message_includes_details():
    fence = RateFence(max_calls=1, window_seconds=10.0)
    fence.check("tok")
    with pytest.raises(RateLimitExceeded) as exc_info:
        fence.check("tok")
    msg = str(exc_info.value)
    assert "tok" in msg
    assert "1" in msg
    assert "10" in msg


@pytest.mark.parametrize("bad", [0, -1, -10])
def test_invalid_max_calls_rejected(bad):
    with pytest.raises(ValueError):
        RateFence(max_calls=bad, window_seconds=60.0)


@pytest.mark.parametrize("bad", [0, 0.0, -1.0])
def test_invalid_window_rejected(bad):
    with pytest.raises(ValueError):
        RateFence(max_calls=1, window_seconds=bad)


def test_remaining_recovers_after_window_expiry():
    fence = RateFence(max_calls=2, window_seconds=0.1)
    fence.check("k")
    fence.check("k")
    assert fence.remaining("k") == 0
    time.sleep(0.15)
    assert fence.remaining("k") == 2


def test_wrap_preserves_function_metadata():
    fence = RateFence(max_calls=5, window_seconds=60.0)

    @fence.wrap("tool")
    def documented(x):
        """A documented tool."""
        return x

    assert documented.__name__ == "documented"
    assert documented.__doc__ == "A documented tool."
