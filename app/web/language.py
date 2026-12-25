"""The language of the field pages: Turkish for a Turkish phone, otherwise English.

The English sentences in the code are the keys of tr.json. A page can be read without looking
anything up, and a missing translation would show the English sentence.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request, Response

from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.localtime import ISTANBUL

COOKIE = "language"
ONE_YEAR = 365 * 24 * 60 * 60


@dataclass
class Language:
    code: str
    name: str
    texts: Mapping[str, str]
    months: list[str]
    decimal: str

    def __call__(self, text: str, **values: object) -> str:
        """Text typed by people goes into `values`, never into `text`."""
        text = self.texts.get(text, text)
        return text.format(**values) if values else text

    def error(self, error: DomainError) -> str:
        return self(error.template, **error.values)

    def words(self, value: str) -> str:
        """oil_leak -> Oil leak"""
        return self(value.replace("_", " ").capitalize())

    def number(self, value: float) -> str:
        return str(value).replace(".", self.decimal)

    def month(self, value: datetime) -> str:
        local = value.astimezone(ISTANBUL)
        return f"{self.months[local.month - 1]} {local.year}"

    def time(self, value: datetime) -> str:
        local = value.astimezone(ISTANBUL)
        return f"{local:%d} {self.month(value)} {local:%H:%M}"

    def age(self, value: datetime) -> str:
        minutes = max(0, int((datetime.now(UTC) - value).total_seconds() // 60))
        if minutes < 1:
            return self("just now")
        if minutes < 120:
            return self("{n} min ago", n=minutes)
        if minutes < 48 * 60:
            return self("{n} hours ago", n=minutes // 60)
        return self("{n} days ago", n=minutes // (24 * 60))


ENGLISH = Language(
    code="en",
    name="English",
    texts={},
    months="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    decimal=".",
)
TURKISH = Language(
    code="tr",
    name="Türkçe",
    texts=json.loads(Path(__file__).with_name("tr.json").read_text(encoding="utf-8")),
    months="Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split(),
    decimal=",",
)
BY_CODE = {language.code: language for language in (ENGLISH, TURKISH)}


def other(language: Language) -> Language:
    return ENGLISH if language is TURKISH else TURKISH


def of(request: Request) -> Language:
    """What the person chose on the page, otherwise what the phone asks for."""
    chosen = BY_CODE.get(request.cookies.get(COOKIE, ""))
    return chosen or _preferred(request.headers.get("accept-language", ""))


def _preferred(header: str) -> Language:
    """Reads for example "tr-TR,tr;q=0.9,en;q=0.8". The highest weight wins, then the order."""
    best, best_weight = ENGLISH, 0.0
    for entry in header.split(","):
        tag, _, weight = entry.partition(";q=")
        language = BY_CODE.get(tag.strip().split("-")[0].lower())
        try:
            value = float(weight or 1)
        except ValueError:
            continue
        if language is not None and value > best_weight:
            best, best_weight = language, value
    return best


def remember(response: Response, code: str, path: str) -> None:
    if code in BY_CODE:
        response.set_cookie(
            COOKIE,
            code,
            max_age=ONE_YEAR,
            path=path,
            httponly=True,
            samesite="lax",
            secure=get_settings().base_url.startswith("https://"),
        )
