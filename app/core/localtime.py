"""Times as people in the field read them. Everything stored or compared stays in UTC."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")


def local_time(value: datetime) -> str:
    return value.astimezone(ISTANBUL).strftime("%d %b %Y %H:%M")


def local_month(value: datetime) -> str:
    return value.astimezone(ISTANBUL).strftime("%b %Y")


def age(value: datetime) -> str:
    minutes = max(0, int((datetime.now(UTC) - value).total_seconds() // 60))
    if minutes < 1:
        return "just now"
    if minutes < 120:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} hours ago"
    return f"{minutes // (24 * 60)} days ago"
