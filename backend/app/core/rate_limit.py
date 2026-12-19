"""Simple sliding-window in-memory rate limiter for API protection."""

import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Per-key sliding window rate limiter."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        queue = self._hits[key]
        while queue and queue[0] < cutoff:
            queue.popleft()
        if len(queue) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry shortly.",
            )
        queue.append(now)

    def reset(self) -> None:
        self._hits.clear()


api_rate_limiter = SlidingWindowRateLimiter(max_requests=240, window_seconds=60)
auth_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)


async def enforce_api_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    api_rate_limiter.check(f"api:{client_ip}")
