"""The operator's screen. It stands in for a real SCADA system and switches nothing."""

from collections.abc import Callable
from typing import Annotated, get_args

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.control_room import service
from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.errors import DomainError
from app.core.schemas import DbId
from app.faults import service as faults
from app.faults.schemas import FaultClose, FaultCreate, FaultType
from app.outages import service as outages
from app.outages.schemas import OutageIsolate, OutageRestore
from app.transformers import qr
from app.transformers import service as transformers
from app.visits import service as visits
from app.visits.schemas import OperatorClearance, Outcome
from app.web import flash, sign_in
from app.web.render import explain, render
from app.web.sign_in import CONTROL_ROOM

router = APIRouter(prefix="/control-room", include_in_schema=False)
Text = Annotated[str, Form()]
HOME = "/control-room"
LABELS = {  # text and colour per stage
    "live_although_locked": ("Locked, but SCADA shows power", "red"),
    "power_off_requested": ("Crew asks for power off", "red"),
    "live_with_crew": ("Power on, crew on site", "red"),
    "left_unsafe": ("Marked unsafe", "red"),
    "power_lost": ("Power lost, not recorded", "red"),
    "scada_alarm": ("SCADA alarm", "red"),
    "repaired": ("Crew reports repaired", "green"),
    "crew_on_site": ("Crew on site", "amber"),
    "not_repaired": ("Not repaired", "amber"),
    "waiting": ("No crew yet", "grey"),
}
DONE = {
    "cut": "Power is off and locked. The next SCADA reading will confirm it.",
    "lock": "The crew can see that it is switched off and locked.",
    "restore": "Power is back. The next SCADA reading will confirm it.",
    "fault": "Fault opened.",
    "close": "Fault closed.",
    "clear": "Marked as clear.",
}


def _ask_code(request: Request, status: int = 200, error: str | None = None) -> Response:
    return render(request, "control_sign_in.html", {"error": error}, status)


@router.get("")
def show_list(request: Request, session: SessionDep, find: str = "") -> Response:
    name = sign_in.who(request, CONTROL_ROOM)
    if name is None:
        return _ask_code(request)
    status, error = 200, None
    if find.strip():
        try:
            transformer = transformers.get_by_code(session, find)
        except DomainError as problem:
            status, error = problem.status_code, problem.message
        else:
            return RedirectResponse(f"{HOME}/{transformer.id}", status_code=303)
    context = {
        "name": name,
        "situations": service.situations(session),
        "labels": LABELS,
        "find": find,
        "error": error,
    }
    return render(request, "control_list.html", context, status)


@router.post("/sign-in")
def enter(request: Request, name: Text = "", code: Text = "") -> Response:
    try:
        name = sign_in.check(request, CONTROL_ROOM, name, code)
    except DomainError as error:
        return _ask_code(request, error.status_code, error.message)
    response = RedirectResponse(HOME, status_code=303)
    sign_in.remember(response, CONTROL_ROOM, name)
    return response


@router.post("/sign-out")
def leave() -> Response:
    response = RedirectResponse(HOME, status_code=303)
    sign_in.forget(response, CONTROL_ROOM)
    return response


@router.get("/{transformer_id}")
def show_one(transformer_id: DbId, request: Request, session: SessionDep) -> Response:
    if sign_in.who(request, CONTROL_ROOM) is None:
        return _ask_code(request)
    page = _show(request, session, transformer_id, message=flash.read(request, DONE))
    return flash.drop(page, CONTROL_ROOM.path)


@router.post("/{transformer_id}/cut")
def cut_power(transformer_id: DbId, request: Request, session: SessionDep) -> Response:
    return _submit(
        request, session, transformer_id, "cut",
        lambda name: outages.cut_power(session, transformer_id, name),
    )  # fmt: skip


@router.post("/{transformer_id}/lock/{outage_id}")
def confirm_lock(
    transformer_id: DbId, outage_id: DbId, request: Request, session: SessionDep
) -> Response:
    def action(name: str) -> None:
        outages.confirm_isolation(session, outage_id, OutageIsolate(isolated_by=name))

    return _submit(request, session, transformer_id, "lock", action)


@router.post("/{transformer_id}/restore/{outage_id}")
def restore_power(
    transformer_id: DbId,
    outage_id: DbId,
    request: Request,
    session: SessionDep,
    unsafe_acknowledged: Text = "",
) -> Response:
    def action(name: str) -> None:
        data = OutageRestore(restored_by=name, unsafe_acknowledged=unsafe_acknowledged == "yes")
        outages.restore(session, outage_id, data)

    return _submit(request, session, transformer_id, "restore", action)


@router.post("/{transformer_id}/faults")
def open_fault(
    transformer_id: DbId,
    request: Request,
    session: SessionDep,
    fault_type: Text = "",
    description: Text = "",
) -> Response:
    def action(name: str) -> None:
        data = FaultCreate(
            transformer_id=transformer_id,
            fault_type=fault_type,
            description=description,
            reported_by=name,
        )
        faults.open_fault(session, data)

    typed = {"fault_type": fault_type, "description": description}
    return _submit(request, session, transformer_id, "fault", action, typed)


@router.post("/{transformer_id}/faults/{fault_id}/close")
def close_fault(
    transformer_id: DbId,
    fault_id: DbId,
    request: Request,
    session: SessionDep,
    resolution: Text = "",
) -> Response:
    def action(name: str) -> None:
        faults.close_fault(session, fault_id, FaultClose(closed_by=name, resolution=resolution))

    return _submit(request, session, transformer_id, "close", action)


@router.post("/{transformer_id}/visits/{visit_id}/clear")
def clear_visit(
    transformer_id: DbId,
    visit_id: DbId,
    request: Request,
    session: SessionDep,
    outcome: Text = "",
    note: Text = "",
    earthing_removed: Text = "",
) -> Response:
    def action(name: str) -> None:
        data = OperatorClearance(
            operator=name,
            outcome=outcome,
            note=note,
            earthing_removed=earthing_removed == "yes",
        )
        visits.clear_for_someone(session, visit_id, data)

    return _submit(request, session, transformer_id, "clear", action)


def _show(
    request: Request, session: Session, transformer_id: int, status: int = 200, **extra: object
) -> Response:
    transformer = transformers.get(session, transformer_id)
    field_url = qr.field_url(get_settings().base_url, transformer.qr_token)
    context = {
        "transformer": transformer,
        "situation": service.situation(session, transformer_id),
        "labels": LABELS,
        "outcomes": get_args(Outcome),
        "fault_types": get_args(FaultType),
        "field_url": field_url,
        "qr_image": qr.data_uri(field_url),
    }
    return render(request, "control_transformer.html", context | extra, status)


def _submit(
    request: Request,
    session: Session,
    transformer_id: int,
    done: str,
    action: Callable[[str], object],
    typed: dict[str, str] | None = None,
) -> Response:
    name = sign_in.who(request, CONTROL_ROOM)
    if name is None:
        return _ask_code(request, 401, "Sign in again. Nothing was changed.")
    try:
        action(name)
    except ValidationError as error:
        status, message = 422, explain(error)
    except DomainError as error:
        status, message = error.status_code, error.message
    else:
        return flash.redirect(f"{HOME}/{transformer_id}", CONTROL_ROOM.path, done)
    return _show(request, session, transformer_id, status, error=message, typed=typed or {})
