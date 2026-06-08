# agent-rate-fence-py

Per-key sliding-window rate limiter for agent and tool calls. Prevents any
single key (user, session, tool) from exceeding its call budget.

- **Sliding window** — counts calls over the trailing `window_seconds`, not
  fixed buckets, so there are no edge-of-window bursts.
- **Per-key isolation** — every key (user ID, session ID, tool name, API
  token, ...) gets its own independent budget.
- **Thread-safe** — all state mutations are guarded by a lock, so a single
  `RateFence` can be shared across threads.
- **Zero dependencies** — pure standard library, Python 3.9+.

## Install

```bash
pip install agent-rate-fence-py
```

## Usage

```python
from agent_rate_fence import RateFence, RateLimitExceeded, rate_fence

# Allow 10 calls per minute per key
fence = RateFence(max_calls=10, window_seconds=60.0)

# 1) Raising style: check() raises once the limit is hit
try:
    fence.check("user_123")  # raises after 10 calls in 60s
except RateLimitExceeded as e:
    print(f"{e.key}: limit {e.max_calls}/{e.window_seconds}s")

# 2) Non-raising style: allow() returns True/False
if fence.allow("user_123"):
    do_work()
else:
    queue_for_later()

# Different keys are tracked independently
fence.check("user_456")  # separate counter

# Check remaining budget without consuming it
print(fence.remaining("user_123"))  # calls left in current window

# Reset a key, or all keys
fence.reset("user_123")
fence.reset()          # all keys

# Wrap a function so every call is rate-limited
@fence.wrap("my_tool")
def my_tool(query: str) -> str:
    ...

# Factory shortcut (window_seconds defaults to 60.0)
fence = rate_fence(max_calls=5, window_seconds=30.0)
```

## API

### `RateFence(max_calls: int, window_seconds: float)`

Construct a limiter that permits at most `max_calls` calls per key within any
trailing `window_seconds` window.

- `max_calls` must be `>= 1`, otherwise `ValueError` is raised.
- `window_seconds` must be `> 0`, otherwise `ValueError` is raised.

Timing uses `time.monotonic()`, so the limiter is unaffected by wall-clock
adjustments (NTP steps, daylight-saving changes, etc.).

#### `check(key: str = "default") -> int`

Record a call for `key`. Returns the number of calls in the current window
(including this one). Raises `RateLimitExceeded` if the limit has already been
reached.

#### `allow(key: str = "default") -> bool`

Non-raising variant of `check`. Returns `True` if the call was permitted
(and records it) or `False` if the key is currently throttled. A rejected call
does **not** consume a slot, so the key recovers as soon as its window clears.

#### `remaining(key: str = "default") -> int`

Return the number of calls still available for `key` in the current window.
This is read-only — it does not record a call.

#### `reset(key: str | None = None) -> None`

Clear the recorded history for `key`, or for **all** keys when `key` is
`None`. Resetting an unknown key is a no-op.

#### `wrap(key: str = "default") -> Callable`

Decorator that calls `check(key)` before each invocation of the wrapped
function, raising `RateLimitExceeded` when the limit is hit. Function metadata
is preserved via `functools.wraps`.

### `RateLimitExceeded`

Raised by `check` (and `wrap`) when a limit is exceeded. Exposes `key`,
`max_calls`, and `window_seconds` attributes for structured handling.

### `rate_fence(max_calls: int, window_seconds: float = 60.0) -> RateFence`

Convenience factory that returns a configured `RateFence`.

## Development

Run the test suite with the standard library only — no extra packages needed:

```bash
python -m unittest discover -s tests
```

## License

MIT
