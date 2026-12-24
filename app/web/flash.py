"""A message shown once, after the redirect that follows a successful form.

It travels in a cookie and not in the address. Reloading the page an hour later must not claim
again that the power is back.
"""

from fastapi import Request, Response
from fastapi.responses import RedirectResponse

COOKIE = "done"


def redirect(url: str, path: str, done: str) -> Response:
    # Redirect after POST: refreshing the page does not send the form again.
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(COOKIE, done, max_age=30, path=path, httponly=True, samesite="lax")
    return response


def read(request: Request, messages: dict[str, str]) -> str | None:
    return messages.get(request.cookies.get(COOKIE, ""))


def drop(response: Response, path: str) -> Response:
    response.delete_cookie(COOKIE, path=path)
    return response
