"""Tiny in-memory rate limiter (free, no extra service).

Note: counters live per process. With 2 gunicorn workers the effective limit is
up to 2x the number set here, which is fine for abuse protection on a portfolio app.
"""
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from flask import request, g
from config import Config

_hits = defaultdict(deque)
_lock = threading.Lock()


def reset():
    with _lock:
        _hits.clear()


def rate_limit(name, limit, window=60, per_user=False):
    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if not Config.RATE_LIMIT_ENABLED:
                return f(*args, **kwargs)

            who = (g.get("user_id") if per_user else None) or request.remote_addr or "unknown"
            key = (name, who)
            now = time.monotonic()

            with _lock:
                q = _hits[key]
                while q and now - q[0] > window:
                    q.popleft()
                if len(q) >= limit:
                    retry = max(1, int(window - (now - q[0])))
                    resp = ({"error": f"Too many requests. Try again in {retry}s."}, 429, {"Retry-After": str(retry)})
                    return resp
                q.append(now)

            return f(*args, **kwargs)
        return wrapper
    return deco
