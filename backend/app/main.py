from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.sessions import router as sessions_router
from app.api.stories import router as stories_router
from app.api.websocket import router as ws_router
from app.config import get_settings
from app.core.exceptions import StoryVerseError
from app.core.logging import configure_logging
from app.database import async_session_factory, engine
from app.llm.provider import get_llm_provider
from app.services.turn_service import TurnService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    provider = get_llm_provider(settings)
    if not hasattr(app.state, "session_factory"):
        app.state.session_factory = async_session_factory
    if not hasattr(app.state, "turn_service"):
        app.state.turn_service = TurnService(
            session_factory=app.state.session_factory,
            settings=settings,
            provider=provider,
        )
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="StoryVerse AI",
        version="0.1.0",
        description="Interactive multi-character AI storytelling engine",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(StoryVerseError)
    async def domain_error_handler(_request: Request, exc: StoryVerseError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.message, "code": exc.code},
        )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["system"])
    async def ready() -> JSONResponse:
        try:
            async with async_session_factory() as db:
                await db.execute(text("SELECT 1"))
            return JSONResponse(status_code=200, content={"status": "ready", "database": "ok"})
        except Exception:
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "database": "error"},
            )

    app.include_router(stories_router)
    app.include_router(sessions_router)
    app.include_router(ws_router)
    return app


app = create_app()
