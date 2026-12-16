"""HTTP routes under /api/v1. Each handler parses input, calls one service function and
shapes the response. No business decisions here."""

from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request, Response, status
from sqlalchemy import select, text

from app.api.deps import CurrentUser, DispatcherDep, NotifierDep, SessionDep, SettingsDep
from app.models import Resource, User
from app.schemas import (
    MAX_DB_ID,
    AccessRequestCreate,
    AccessRequestFilters,
    AccessRequestRead,
    AuditEventRead,
    DecisionCreate,
    ErrorResponse,
    HealthRead,
    ResourceRead,
    UserRead,
)
from app.services import access_requests as svc


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Document error responses with our error shape. 422 is always listed so FastAPI does
    not document its own validation schema, which our handler replaces."""
    return {code: {"model": ErrorResponse} for code in (*codes, 422)}


router = APIRouter(prefix="/api/v1")

RequestId = Annotated[int, Path(ge=1, le=MAX_DB_ID, description="Access request id")]


@router.get("/health", response_model=HealthRead, tags=["system"])
async def health(session: SessionDep, request: Request) -> HealthRead:
    await session.execute(text("SELECT 1"))
    return HealthRead(status="ok", database="ok", okta=request.app.state.okta_mode)


# --- Users and resources ---------------------------------------------------------------


@router.get(
    "/users",
    response_model=list[UserRead],
    tags=["users"],
    summary="List users (feeds the demo identity switcher)",
)
async def list_users(session: SessionDep) -> Any:
    return (await session.scalars(select(User).order_by(User.id))).all()


@router.get("/users/me", response_model=UserRead, tags=["users"], responses=_errors(401))
async def me(user: CurrentUser) -> Any:
    return user


@router.get(
    "/resources",
    response_model=list[ResourceRead],
    tags=["resources"],
    summary="Requestable resources (active catalog entries)",
    responses=_errors(401),
)
async def list_resources(session: SessionDep, _: CurrentUser) -> Any:
    query = select(Resource).where(Resource.active).order_by(Resource.name)
    return (await session.scalars(query)).all()


# --- Access requests -------------------------------------------------------------------


@router.post(
    "/requests",
    response_model=AccessRequestRead,
    status_code=status.HTTP_201_CREATED,
    tags=["requests"],
    responses=_errors(401, 409, 413, 429),
)
async def create_request(
    body: AccessRequestCreate, user: CurrentUser, session: SessionDep, settings: SettingsDep
) -> Any:
    return await svc.create_request(session, user, body, settings.approver_email)


@router.get(
    "/requests",
    response_model=list[AccessRequestRead],
    tags=["requests"],
    summary="List requests: your own, or all of them if you are an approver",
    responses=_errors(401, 422),
)
async def list_requests(
    filters: Annotated[AccessRequestFilters, Query()], user: CurrentUser, session: SessionDep
) -> Any:
    return await svc.list_requests(session, user, filters)


@router.get(
    "/requests/{request_id}",
    response_model=AccessRequestRead,
    tags=["requests"],
    responses=_errors(401, 404),
)
async def get_request(request_id: RequestId, user: CurrentUser, session: SessionDep) -> Any:
    return await svc.get_visible_request(session, user, request_id)


@router.post(
    "/requests/{request_id}/decide",
    response_model=AccessRequestRead,
    tags=["requests"],
    summary="Approve or deny. Approve returns 202: provisioning continues in the background",
    responses={**_errors(401, 403, 404, 409, 413, 429), 202: {"model": AccessRequestRead}},
)
async def decide(
    request_id: RequestId,
    body: DecisionCreate,
    user: CurrentUser,
    session: SessionDep,
    dispatcher: DispatcherDep,
    notifier: NotifierDep,
    response: Response,
) -> Any:
    request = await svc.decide(session, user, request_id, body, dispatcher, notifier)
    if body.decision == "approve":
        response.status_code = status.HTTP_202_ACCEPTED
    return request


@router.post(
    "/requests/{request_id}/retry",
    response_model=AccessRequestRead,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["requests"],
    summary="Retry provisioning of a failed request",
    responses=_errors(401, 403, 404, 409, 413, 429),
)
async def retry(
    request_id: RequestId, user: CurrentUser, session: SessionDep, dispatcher: DispatcherDep
) -> Any:
    return await svc.retry(session, user, request_id, dispatcher)


@router.get(
    "/requests/{request_id}/audit",
    response_model=list[AuditEventRead],
    tags=["requests"],
    responses=_errors(401, 404),
)
async def audit(request_id: RequestId, user: CurrentUser, session: SessionDep) -> Any:
    return await svc.list_audit_events(session, user, request_id)
