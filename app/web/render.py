"""Shared HTML rendering for the field pages and the control room."""

import hashlib
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app.web.language import ENGLISH, Language

STATIC = Path(__file__).parent / "static"
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

FIELD_MESSAGES = {
    "fault_type": "Choose a fault type.",
    "outcome": "Choose a result.",
    "note": "Describe what you saw.",
    "everyone_clear": "Tick the box once everyone is clear.",
    "tested": "Tick every step, and only once it is done.",
    "earthed": "Tick every step, and only once it is done.",
    "covered": "Tick every step, and only once it is done.",
    "resolution": "Write what was done.",
}


# The control room is in English. The field pages use `t`, the language of the request.
templates.env.filters.update(local_time=ENGLISH.time, age=ENGLISH.age, words=ENGLISH.words)
# The hash in the address makes browsers load a changed script at once.
templates.env.globals["live_js"] = (
    "/static/live.js?v=" + hashlib.sha256((STATIC / "live.js").read_bytes()).hexdigest()[:12]
)


def render(
    request: Request, name: str, context: dict, status: int = 200, t: Language = ENGLISH
) -> HTMLResponse:
    # no-store: a cached copy would show an old SCADA state as if it were the current one.
    headers = {"Cache-Control": "no-store"}
    return templates.TemplateResponse(
        request, name, context | {"t": t}, status_code=status, headers=headers
    )


def explain(error: ValidationError) -> str:
    """One sentence a person can act on, instead of the validator's technical text."""
    location = error.errors()[0]["loc"]
    return FIELD_MESSAGES.get(str(location[0]) if location else "", "Check the form fields.")
