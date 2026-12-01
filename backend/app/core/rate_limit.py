"""
Small in-memory sliding-window rate limiter for abuse-prone endpoints (login, register, refresh).
Per-process and per-client-IP: good enough for a single-instance deployment. For multi-instance
production, move the counters to Redis. Behind a reverse proxy make sure the proxy sets
X-Forwarded-For and run uvicorn with --proxy-headers so request.client is the real client.
"""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

_hits: dict[tuple[str, str], deque] = defaultdict(deque)


def rate_limit(name: str, max_calls: int, per_seconds: int):
    async def dependency(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        key = (name, ip)
        now = time.monotonic()
        q = _hits[key]
        while q and now - q[0] > per_seconds:
            q.popleft()
        if len(q) >= max_calls:
            retry = int(per_seconds - (now - q[0])) + 1
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please slow down and try again shortly.",
                                headers={"Retry-After": str(retry)})
        q.append(now)

    return dependency


def reset_all() -> None:  # used by tests
    _hits.clear()
