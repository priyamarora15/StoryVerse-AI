from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.exceptions import StoryVerseError
from app.database import get_db
from app.schemas.story import MessageRead, SessionRead, StoryStateRead
from app.schemas.turn import SessionInspectorRead, TurnRead, UsageRecordRead
from app.services.story_service import StoryService
from app.services.turn_service import TurnService

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _require_owner(x_owner_id: str | None = Header(default=None)) -> str:
    if not x_owner_id or not x_owner_id.strip():
        raise StoryVerseError("X-Owner-Id header is required", code="unauthorized", status_code=401)
    return x_owner_id.strip()


@router.get("", response_model=list[SessionRead])
async def list_sessions(
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[SessionRead]:
    return await StoryService.list_sessions(db, owner_id=owner_id)


@router.get("/{session_id}", response_model=SessionRead)
async def get_session(
    session_id: str,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    sess = await StoryService.get_session(db, session_id, owner_id=owner_id)
    story = await StoryService.get_story(db, sess.story_id, owner_id=owner_id)
    return SessionRead(
        id=sess.id,
        story_id=sess.story_id,
        owner_id=sess.owner_id,
        title=sess.title,
        current_state_version=sess.current_state_version,
        last_played_at=sess.last_played_at,
        created_at=sess.created_at,
        story_title=story.title,
        story_genre=story.genre,
    )


@router.get("/{session_id}/messages", response_model=list[MessageRead])
async def get_session_messages(
    session_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tail: bool = Query(default=False),
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[MessageRead]:
    msgs = await StoryService.list_messages(
        db, session_id, owner_id=owner_id, limit=limit, offset=offset, tail=tail
    )
    return [MessageRead.model_validate(m) for m in msgs]


@router.get("/{session_id}/state", response_model=StoryStateRead)
async def get_session_state(
    session_id: str,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> StoryStateRead:
    state = await StoryService.get_latest_state(db, session_id, owner_id=owner_id)
    return StoryStateRead.model_validate(state)


@router.get("/{session_id}/usage", response_model=list[UsageRecordRead])
async def get_session_usage(
    session_id: str,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[UsageRecordRead]:
    records = await StoryService.get_usage_records(db, session_id, owner_id=owner_id)
    return [UsageRecordRead.model_validate(r) for r in records]


@router.get("/{session_id}/inspector", response_model=SessionInspectorRead)
async def get_session_inspector(
    session_id: str,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SessionInspectorRead:
    return await StoryService.get_inspector(db, session_id, settings=settings, owner_id=owner_id)


@router.post("/{session_id}/turns/{turn_id}/cancel", response_model=TurnRead)
async def cancel_turn(
    session_id: str,
    turn_id: str,
    request: Request,
    owner_id: str = Depends(_require_owner),
) -> TurnRead:
    turn_service: TurnService = request.app.state.turn_service
    turn = await turn_service.cancel_turn(session_id, turn_id, owner_id=owner_id)
    return TurnRead.model_validate(turn)
