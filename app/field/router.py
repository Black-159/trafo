"""The mobile page a technician sees after scanning the QR code on a transformer."""

import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, get_args
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.errors import Conflict
from app.core.security import matches
from app.core.throttle import FailureThrottle
from app.faults import repository as faults
from app.faults import service as fault_service
from app.faults.schemas import FaultCreate, FaultType
from app.transformers import service as transformers
from app.transformers.models import Transformer

router = APIRouter(prefix="/t", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
ISTANBUL = ZoneInfo("Europe/Istanbul")
access_code_throttle = FailureThrottle(limit=10, window_seconds=15 * 60)


def _local_time(value: datetime) -> str:
    return value.astimezone(ISTANBUL).strftime("%d %b %Y %H:%M")


templates.env.filters["local_time"] = _local_time


def _page(
    request: Request,
    session: Session,
    transformer: Transformer,
    status_code: int = 200,
    error: str | None = None,
    form: dict[str, str] | None = None,
) -> HTMLResponse:
    context = {
        "transformer": transformer,
        "open_faults": faults.list_page(session, "open", transformer.id, 20, 0)[0],
        "fault_types": get_args(FaultType),
        "saved": request.query_params.get("saved") == "1" and error is None,
        "error": error,
        "form": form or {},
    }
    return templates.TemplateResponse(request, "transformer.html", context, status_code=status_code)


@router.get("/{token}")
def show(token: uuid.UUID, request: Request, session: SessionDep) -> HTMLResponse:
    return _page(request, session, transformers.get_by_token(session, token))


@router.post("/{token}/faults")
def report_fault(
    token: uuid.UUID,
    request: Request,
    session: SessionDep,
    access_code: Annotated[str, Form()] = "",
    fault_type: Annotated[str, Form()] = "",
    reported_by: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
):
    transformer = transformers.get_by_token(session, token)
    # Handed back on error so nothing has to be typed twice. The code is not.
    form = {"fault_type": fault_type, "reported_by": reported_by, "description": description}

    client = request.client.host if request.client else "unknown"
    if not access_code_throttle.start(client):
        message = "Too many wrong access codes. Try again in 15 minutes."
        return _page(request, session, transformer, 429, message, form)
    if not matches(access_code, get_settings().field_access_code):
        return _page(request, session, transformer, 401, "Wrong access code.", form)
    access_code_throttle.succeed(client)
    try:
        fault_service.open_fault(session, FaultCreate(transformer_id=transformer.id, **form))
    except ValidationError:
        return _page(request, session, transformer, 422, "Check the form fields.", form)
    except Conflict as error:
        return _page(request, session, transformer, error.status_code, error.message, form)
    # Redirect after POST: refreshing the page does not send the form again.
    return RedirectResponse(f"/t/{token}?saved=1", status_code=303)
