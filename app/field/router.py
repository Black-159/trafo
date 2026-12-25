"""The mobile page a technician sees after scanning the QR code on a transformer.

It shows what SCADA last reported and what went wrong here before, and it sends signals to the
SCADA operator. It cannot close a fault or restore power.
"""

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.db import SessionDep
from app.core.errors import DomainError
from app.faults import service as faults
from app.faults.schemas import FaultCreate
from app.field import page as field_page
from app.transformers import service as transformers
from app.transformers.models import Transformer
from app.visits import service as visits
from app.visits.schemas import Clearance, Earthing
from app.web import flash, language, sign_in
from app.web.render import explain, render
from app.web.sign_in import FIELD

router = APIRouter(prefix="/t", include_in_schema=False)
Text = Annotated[str, Form()]
DONE = {
    "fault": "Fault reported. The SCADA operator can see it.",
    "arrive": "The SCADA operator can see that you are on site.",
    "ask": "The SCADA operator can see your request. Treat the transformer as live for now.",
    "earthed": "The SCADA operator can see that it is tested and earthed.",
    "clear": "Signal sent. The SCADA operator closes the fault and restores power.",
}


def _render(request: Request, template: str, context: dict, status: int) -> Response:
    t = language.of(request)
    return render(request, template, context | {"other": language.other(t)}, status, t)


def _ask_code(
    request: Request, transformer: Transformer, status: int = 200, error: str | None = None
) -> Response:
    context = {"transformer": transformer, "error": error}
    return _render(request, "field_sign_in.html", context, status)


def _show(
    request: Request, session: Session, transformer: Transformer, name: str,
    status: int = 200, **extra: object,
) -> Response:  # fmt: skip
    context = field_page.build(session, transformer, name, language.of(request)) | extra
    return _render(request, "field_transformer.html", context, status)


@router.get("/{token}")
def show(token: uuid.UUID, request: Request, session: SessionDep) -> Response:
    transformer = transformers.get_by_token(session, token)
    name = sign_in.who(request, FIELD)
    if name is None:
        return _ask_code(request, transformer)
    done = flash.read(request, DONE)
    message = language.of(request)(done) if done else None
    page = _show(request, session, transformer, name, message=message)
    return flash.drop(page, FIELD.path)


@router.post("/{token}/sign-in")
def enter(
    token: uuid.UUID, request: Request, session: SessionDep, name: Text = "", code: Text = ""
) -> Response:
    transformer = transformers.get_by_token(session, token)
    try:
        name = sign_in.check(request, FIELD, name, code)
    except DomainError as error:
        message = language.of(request).error(error)
        return _ask_code(request, transformer, error.status_code, message)
    response = RedirectResponse(f"/t/{token}", status_code=303)
    sign_in.remember(response, FIELD, name)
    return response


@router.post("/{token}/language")
def change_language(
    token: uuid.UUID, code: Annotated[str, Form(alias="language")] = ""
) -> Response:
    response = RedirectResponse(f"/t/{token}", status_code=303)
    language.remember(response, code, FIELD.path)
    return response


@router.post("/{token}/change-name")
def change_name(token: uuid.UUID) -> Response:
    response = RedirectResponse(f"/t/{token}", status_code=303)
    sign_in.forget(response, FIELD)
    return response


@router.post("/{token}/faults")
def report_fault(
    token: uuid.UUID,
    request: Request,
    session: SessionDep,
    fault_type: Text = "",
    description: Text = "",
) -> Response:
    def action(transformer: Transformer, name: str) -> None:
        data = FaultCreate(
            transformer_id=transformer.id,
            fault_type=fault_type,
            description=description,
            reported_by=name,
        )
        faults.open_fault(session, data)

    typed = {"fault_type": fault_type, "description": description}
    return _submit(request, session, token, "fault", action, typed)


@router.post("/{token}/arrive")
def arrive(token: uuid.UUID, request: Request, session: SessionDep) -> Response:
    def action(transformer: Transformer, name: str) -> None:
        visits.arrive(session, transformer.id, name)

    return _submit(request, session, token, "arrive", action)


@router.post("/{token}/ask-power-off")
def ask_power_off(token: uuid.UUID, request: Request, session: SessionDep) -> Response:
    def action(transformer: Transformer, name: str) -> None:
        visits.request_power_off(session, transformer.id, name)

    return _submit(request, session, token, "ask", action)


@router.post("/{token}/earthed")
def report_earthed(
    token: uuid.UUID,
    request: Request,
    session: SessionDep,
    tested: Text = "",
    earthed: Text = "",
    covered: Text = "",
) -> Response:
    def action(transformer: Transformer, name: str) -> None:
        steps = Earthing(tested=tested, earthed=earthed, covered=covered)
        visits.report_earthed(session, transformer.id, name, steps)

    return _submit(request, session, token, "earthed", action)


@router.post("/{token}/clear")
def clear(
    token: uuid.UUID,
    request: Request,
    session: SessionDep,
    outcome: Text = "",
    note: Text = "",
    everyone_clear: Text = "",
) -> Response:
    def action(transformer: Transformer, name: str) -> None:
        data = Clearance(outcome=outcome, note=note, everyone_clear=everyone_clear)
        visits.clear(session, transformer.id, name, data)

    typed = {"outcome": outcome, "note": note}
    return _submit(request, session, token, "clear", action, typed)


def _submit(
    request: Request,
    session: Session,
    token: uuid.UUID,
    done: str,
    action: Callable[[Transformer, str], None],
    typed: dict[str, str] | None = None,
) -> Response:
    """Runs the action for the signed-in person. Errors come back on the same page."""
    t = language.of(request)
    transformer = transformers.get_by_token(session, token)
    name = sign_in.who(request, FIELD)
    if name is None:
        return _ask_code(request, transformer, 401, t("Sign in again. Nothing was sent."))
    try:
        action(transformer, name)
    except ValidationError as error:
        status, message = 422, t(explain(error))
    except DomainError as error:
        status, message = error.status_code, t.error(error)
    else:
        return flash.redirect(f"/t/{token}", FIELD.path, done)
    # What was typed goes back into the form that failed, so nothing has to be typed twice.
    return _show(
        request, session, transformer, name, status, error=message, form={done: typed or {}}
    )
