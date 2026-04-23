
import redis
import time
import os
from django.conf import settings

_redis = redis.from_url(getattr(settings, 'REDIS_URL', 'redis://localhost:6379/0'))

SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local min_score = now - window
redis.call('ZREMRANGEBYSCORE', key, '-inf', min_score)
local count = redis.call('ZCARD', key)
if count < limit then
    redis.call('ZADD', key, now, now .. '-' .. math.random(1000000))
    redis.call('EXPIRE', key, math.ceil(window / 1000))
    return 1
else
    return 0
end
"""

class SlidingWindowRateLimiter:
    """
    Redis sliding-window rate limiter using a sorted set.
    Uses a Lua script for atomicity (MULTI/EXEC alternative).
    
    Why sliding window over token bucket:
    - No burst at window boundary (unlike fixed-window)
    - Simpler state: just a sorted set of timestamps
    - Atomic via Lua: ZREMRANGEBYSCORE + ZCARD + ZADD in one round trip
    
    Redis failure behaviour: fail OPEN (allow request) to avoid
    blocking legitimate traffic when Redis is unavailable.
    """
    def __init__(self, limit: int, window_ms: int, key_prefix: str = 'ratelimit'):
        self.limit = limit
        self.window_ms = window_ms
        self.key_prefix = key_prefix
        self._script = _redis.register_script(SLIDING_WINDOW_SCRIPT)

    def is_allowed(self, identifier: str) -> bool:
        key = f'{self.key_prefix}:{identifier}'
        now_ms = int(time.time() * 1000)
        try:
            result = self._script(keys=[key], args=[now_ms, self.window_ms, self.limit])
            return bool(result)
        except redis.RedisError:
            # Fail open: Redis unavailable, allow the request
            return True

    def remaining(self, identifier: str) -> int:
        key = f'{self.key_prefix}:{identifier}'
        now_ms = int(time.time() * 1000)
        try:
            _redis.zremrangebyscore(key, '-inf', now_ms - self.window_ms)
            count = _redis.zcard(key)
            return max(0, self.limit - count)
        except redis.RedisError:
            return self.limit


# Default limiter: 100 jobs per 60 seconds
default_limiter = SlidingWindowRateLimiter(limit=100, window_ms=60000, key_prefix='jobqueue')
