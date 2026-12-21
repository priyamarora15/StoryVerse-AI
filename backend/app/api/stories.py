from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import StoryVerseError
from app.database import get_db
from app.schemas.story import (
    CharacterCreate,
    CharacterRead,
    SessionCreate,
    SessionRead,
    StoryCreate,
    StoryRead,
)
from app.services.story_service import StoryService

router = APIRouter(prefix="/api/stories", tags=["stories"])


def _require_owner(x_owner_id: str | None = Header(default=None)) -> str:
    if not x_owner_id or not x_owner_id.strip():
        raise StoryVerseError("X-Owner-Id header is required", code="unauthorized", status_code=401)
    return x_owner_id.strip()


@router.get("", response_model=list[StoryRead])
async def list_stories(
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[StoryRead]:
    stories = await StoryService.list_stories(db, owner_id=owner_id)
    return [StoryRead.model_validate(s) for s in stories]


@router.post("", response_model=StoryRead, status_code=status.HTTP_201_CREATED)
async def create_story(
    payload: StoryCreate,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> StoryRead:
    story = await StoryService.create_story(db, payload, owner_id=owner_id)
    return StoryRead.model_validate(story)


@router.get("/{story_id}", response_model=StoryRead)
async def get_story(
    story_id: str,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> StoryRead:
    story = await StoryService.get_story(db, story_id, owner_id=owner_id)
    return StoryRead.model_validate(story)


@router.get("/{story_id}/characters", response_model=list[CharacterRead])
async def list_characters(
    story_id: str,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[CharacterRead]:
    chars = await StoryService.list_characters(db, story_id, owner_id=owner_id)
    return [CharacterRead.model_validate(c) for c in chars]


@router.post(
    "/{story_id}/characters",
    response_model=CharacterRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_character(
    story_id: str,
    payload: CharacterCreate,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> CharacterRead:
    char = await StoryService.create_character(db, story_id, payload, owner_id=owner_id)
    return CharacterRead.model_validate(char)


@router.post(
    "/{story_id}/sessions",
    response_model=SessionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    story_id: str,
    payload: SessionCreate,
    owner_id: str = Depends(_require_owner),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    payload = payload.model_copy(update={"owner_id": owner_id})
    session = await StoryService.create_session(db, story_id, payload, owner_id=owner_id)
    story = await StoryService.get_story(db, story_id, owner_id=owner_id)
    return SessionRead(
        id=session.id,
        story_id=session.story_id,
        owner_id=session.owner_id,
        title=session.title,
        current_state_version=session.current_state_version,
        last_played_at=session.last_played_at,
        created_at=session.created_at,
        story_title=story.title,
        story_genre=story.genre,
    )
