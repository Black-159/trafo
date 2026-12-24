"""Browser sign-in for the field pages and the control room.

Each area has one shared code. The right code gives a signed cookie that holds the person's name
for one shift. Because the code is shared, the name is a claim and not proof of identity.
"""

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request, Response
from pydantic import TypeAdapter, ValidationError

from app.core.config import Settings, get_settings
from app.core.errors import Invalid, TooManyAttempts, Unauthorized
from app.core.schemas import Name
from app.core.security import matches
from app.core.throttle import FailureThrottle

SHIFT_SECONDS = 12 * 60 * 60
throttle = FailureThrottle(limit=10, window_seconds=15 * 60)
_name = TypeAdapter(Name)


@dataclass(frozen=True)
class Area:
    path: str
    cookie: str
    code: Callable[[Settings], str]


FIELD = Area("/t", "field", lambda settings: settings.field_access_code)
CONTROL_ROOM = Area("/control-room", "operator", lambda settings: settings.api_key)


def check(request: Request, area: Area, name: str, code: str) -> str:
    """Returns the cleaned name, or raises with a message for the person."""
    try:
        name = _name.validate_python(name)
    except ValidationError as error:
        raise Invalid("Enter your full name.") from error

    # Counted per area, so a known field code cannot be used to reset guesses at the other one.
    client = f"{area.cookie}:{request.client.host if request.client else 'unknown'}"
    if not throttle.start(client):
        raise TooManyAttempts("Too many wrong codes. Try again in 15 minutes.")
    if not matches(code, area.code(get_settings())):
        raise Unauthorized("Wrong code.")
    throttle.succeed(client)
    return name


def remember(response: Response, area: Area, name: str) -> None:
    until = int(time.time()) + SHIFT_SECONDS
    payload = json.dumps({"name": name, "until": until}).encode().hex()
    response.set_cookie(
        area.cookie,
        f"{payload}.{_sign(area, payload)}",
        max_age=SHIFT_SECONDS,
        path=area.path,
        httponly=True,
        samesite="lax",  # also stops other sites from submitting the forms
        secure=get_settings().base_url.startswith("https://"),
    )


def forget(response: Response, area: Area) -> None:
    response.delete_cookie(area.cookie, path=area.path)


def who(request: Request, area: Area) -> str | None:
    """The name of the signed-in person, or None."""
    payload, _, signature = request.cookies.get(area.cookie, "").partition(".")
    if not matches(signature, _sign(area, payload)):
        return None
    content = json.loads(bytes.fromhex(payload))
    return content["name"] if content["until"] > time.time() else None


def _sign(area: Area, payload: str) -> str:
    settings = get_settings()
    # The code is part of the message: changing it signs everybody out.
    message = f"{area.cookie}:{area.code(settings)}:{payload}".encode()
    return hmac.new(settings.session_secret.encode(), message, hashlib.sha256).hexdigest()
