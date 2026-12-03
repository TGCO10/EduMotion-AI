"""
FastAPI application entry point for EduMotion AI.
"""
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import engine, Base
from .routers import auth, projects, files, knowledge

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    debug=settings.DEBUG,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# CORS — tighten origins in production via CORS_ORIGINS env var
origins = settings.CORS_ORIGINS if hasattr(settings, "CORS_ORIGINS") else ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(auth.router,     prefix="/api/v1/auth",     tags=["auth"])
app.include_router(projects.router, prefix="/api/v1/projects", tags=["projects"])
app.include_router(files.router,    prefix="/api/v1/files",    tags=["files"])
app.include_router(knowledge.router, prefix="/api/v1/projects", tags=["knowledge"])


@app.get("/api/health", tags=["health"])
async def health():
    return {"status": "ok", "service": settings.PROJECT_NAME}


# Auto-create tables in development (Alembic manages production migrations)
@app.on_event("startup")
async def on_startup():
    if settings.DEBUG:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
    )
