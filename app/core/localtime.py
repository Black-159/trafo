"""Everything stored or compared stays in UTC. People read Istanbul time."""

from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")
