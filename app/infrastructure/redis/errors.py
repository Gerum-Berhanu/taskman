"""Shared Redis data-path exception groups."""

import json

from redis.exceptions import RedisError

# Data-path failures (not connect/init), including corrupt JSON payloads.
REDIS_DATA_ERRORS = (RedisError, TimeoutError, json.JSONDecodeError)
