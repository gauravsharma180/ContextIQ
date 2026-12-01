import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import chat, documents, health
from app.core.config import get_settings
from app.core.errors import ContextIQError
from app.core.logging import configure_logging
from app.db.session import get_db, init_db
from app.services.container import get_embedder
from app.services.ingestion_service import DocumentService

log = logging.getLogger("contextiq")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    db = next(get_db())
    try:
        DocumentService(db, settings, get_embedder()).recover()
    finally:
        db.close()
    log.info(
        "ContextIQ ready (embeddings=%s, llm=%s)", get_embedder().model_name, settings.llm_provider
    )
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ContextIQ API",
        version="1.0.0",
        description="Upload PDFs and ask grounded questions with page-level citations.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ContextIQError)
    async def _domain_error(_: Request, exc: ContextIQError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        msg = first.get("msg", "Invalid request")
        return JSONResponse(status_code=422, content={"detail": f"{loc}: {msg}" if loc else msg})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("Unhandled error")
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    for router in (documents.router, chat.router, health.router):
        app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
