from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
import hashlib
import json
import logging
from typing import Any, Awaitable, Callable
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from redis.exceptions import RedisError

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def knowledge_cutoff(explicit: datetime | None, bucket_seconds: int, *, now: datetime | None = None) -> tuple[datetime, bool]:
    now = now or now_utc()
    if explicit is not None:
        if explicit.tzinfo is None or explicit.utcoffset() is None:
            raise HTTPException(422, "as_of must include a timezone offset")
        explicit = explicit.astimezone(timezone.utc)
        if explicit > now:
            raise HTTPException(422, "as_of cannot be in the future")
        return explicit, False
    return datetime.fromtimestamp(int(now.timestamp()) // bucket_seconds * bucket_seconds, timezone.utc), True


def validate_window(start: date, end: date, max_days: int = 366) -> None:
    if start > end or (end - start).days >= max_days:
        raise HTTPException(422, f"Date window must be ordered and at most {max_days} inclusive days")


def ist_date(cutoff: datetime) -> date:
    return cutoff.astimezone(IST).date()


def json_safe(value: Any, key: str = "") -> Any:
    if value is None or isinstance(value, bool):
        return value
    # IDs and paise are string-encoded to avoid IEEE-754 precision loss in JavaScript.
    if isinstance(value, (int, Decimal)) and (key.endswith("_paise") or key in ("amount_minor","amount_high_minor") or key == "id" or key.endswith("_id")):
        return str(int(value))
    if isinstance(value, Decimal):
        if key.endswith("_pct"):
            return float(value)
        if key == "multiplier":
            return str(value)
        # SUM(bigint) returns numeric; seat counts are integral.
        return int(value) if value == value.to_integral_value() else str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: json_safe(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


async def cached(redis, *, namespace: str, params: dict, cutoff: datetime, live: bool,
                 ttl: int, load: Callable[[], Awaitable[dict]]) -> dict:
    if not live or redis is None:
        return json_safe(await load())
    payload = json.dumps(json_safe({"as_of": cutoff, **params}), sort_keys=True, separators=(",", ":"))
    key = f"boxoffice:v5:{namespace}:" + hashlib.sha256(payload.encode()).hexdigest()
    try:
        hit = await redis.get(key)
        if hit is not None:
            return json.loads(hit)
    except (RedisError, ValueError):
        log.warning("Cache read failed; querying PostgreSQL")
    result = json_safe(await load())
    try:
        await redis.set(key, json.dumps(result, separators=(",", ":")), ex=ttl)
    except RedisError:
        log.warning("Cache write failed")
    return result


def envelope(cutoff: datetime, data: Any, **extra) -> dict:
    return {"as_of": cutoff, "currency": "INR", "money_unit": "paise",
            "coverage": "registered_shows_only", **extra, "data": data}


def fact_params(start: date, end: date, cutoff: datetime, movie_id: int | None,
                advance: bool, language: str | None, state: str | None) -> tuple:
    return (start, end, cutoff, movie_id, advance, language, state)
