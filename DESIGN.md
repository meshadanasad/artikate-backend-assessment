# Section 2: Job Queue Architecture Design

## Architecture Choice: Celery + Redis

### Options Evaluated

#### Option A: Celery + Redis (CHOSEN)
**Pros:**
- Battle-tested at scale; millions of tasks/day in production
- Rich feature set: task routing, priorities, canvas workflows, beat scheduler
- acks_late + reject_on_worker_lost give at-least-once delivery guarantees
- Redis as broker is fast (sub-millisecond enqueue) and simple to operate
- Extensive Django ecosystem integration (django-celery-results, flower)

**Cons:**
- Operational overhead: separate worker process, Redis dependency
- Redis is not a true message broker (no dead-letter queue natively)
- AMQP semantics emulated, not native

#### Option B: Django Q
**Pros:**
- Pure Django; tasks stored in the Django ORM database
- No separate broker required
**Cons:**
- Polling-based: database hammering on high throughput
- Less mature ecosystem; fewer production case studies at scale
- No built-in rate limiting primitives

#### Option C: Custom Implementation
**Pros:**
- Full control; no external dependencies
**Cons:**
- Re-inventing the wheel; significant engineering investment
- Reliability edge cases (at-least-once, ordering) require months of hardening
- No monitoring tooling out of the box

**Decision**: Celery + Redis. The acks_late pattern solves the SIGKILL durability
requirement directly. Redis atomic operations (via Lua scripts) solve the rate
limiter atomicity requirement without language-level locks.

## Rate Limiter Design: Sliding Window

### Why Sliding Window over Token Bucket
The token bucket requires storing the current token count and the last refill
timestamp. Under concurrent workers, INCR + TTL has a race condition unless
wrapped in MULTI/EXEC. The sliding window uses a sorted set:

- Key: rate_limit:{identifier}
- Score: timestamp in milliseconds
- Member: unique value (timestamp + random suffix)

Lua script performs ZREMRANGEBYSCORE + ZCARD + ZADD atomically in a single
round trip, which is equivalent to MULTI/EXEC but more expressive.

### Why Lua over MULTI/EXEC
MULTI/EXEC with WATCH requires a retry loop on WATCH failures. The Lua script
executes server-side atomically with no retry overhead.

### Failure Mode
If Redis is unreachable, the limiter fails **open** (allows requests). This is
a deliberate trade-off: blocking all jobs because the rate limiter is down is
worse than temporarily exceeding the rate limit. Alert on Redis errors.

## SIGKILL Durability

With acks_late=True:
1. Worker fetches message from Redis queue -> message stays UNACKED
2. Worker starts executing task
3. SIGKILL is delivered mid-execution
4. Celery heartbeat detects worker loss
5. Redis re-delivers the UNACKED message to another worker
6. Task re-executes (at-least-once semantics)

Without acks_late:
- Message is ACKed on receipt (before execution)
- SIGKILL mid-execution = task silently lost

reject_on_worker_lost=True is also set so the message is NACKed (not just
dropped) when the worker connection drops, ensuring re-queuing.
