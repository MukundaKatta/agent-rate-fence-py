# agent-rate-fence-py

Per-key sliding-window rate limiter for agent and tool calls. Prevents any single key (user, session, tool) from exceeding its call budget.

## Install

```bash
pip install agent-rate-fence-py
```

## Usage

```python
from agent_rate_fence import RateFence, RateLimitExceeded, rate_fence

# Allow 10 calls per minute per key
fence = RateFence(max_calls=10, window_seconds=60.0)

try:
    fence.check("user_123")  # raises after 10 calls in 60s
except RateLimitExceeded as e:
    print(f"{e.key}: limit {e.max_calls}/{e.window_seconds}s")

# Different keys are tracked independently
fence.check("user_456")  # separate counter

# Check remaining budget
print(fence.remaining("user_123"))  # calls left in current window

# Reset a key or all keys
fence.reset("user_123")
fence.reset()          # all keys

# Wrap a function
@fence.wrap("my_tool")
def my_tool(query: str) -> str:
    ...

# Factory shortcut
fence = rate_fence(max_calls=5, window_seconds=30.0)
```

## License

MIT
