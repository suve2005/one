
# Main application entry point

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth,
    github,
    projects,
    clone,
    library,
    catalog,
    selections,
    validation,
    request,
    settings as settings_router,
    project_integration,
    engine,
    invocation,
    understanding,
)
from app.core.config import settings

app = FastAPI(
    title="AI Engineering Workspace Backend",
    description="Backend for AI Engineering Workspace - GitHub integration and project management",
    version="0.1.0",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.frontend_url,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(github.router, prefix="/api/github", tags=["github"])
app.include_router(projects.router, prefix="/api/projects", tags=["projects"])
app.include_router(selections.router, prefix="/api/projects", tags=["selections"])
app.include_router(clone.router, prefix="/api/clone", tags=["clone"])
app.include_router(library.router, prefix="/api/library", tags=["library"])
app.include_router(catalog.router, tags=["catalog"])
app.include_router(
    validation.router,
    prefix="/api/projects",
    tags=["Configuration"],
)
app.include_router(settings_router.router, tags=["settings"])
app.include_router(
    project_integration.router,
    prefix="/api/projects",
    tags=["project-integration"],
)
app.include_router(
    engine.router,
    prefix="/api",
    tags=["AI Engine"],
)
app.include_router(request.router, prefix="/api", tags=["request"])
app.include_router(invocation.router, prefix="/api", tags=["model-invocation"])
app.include_router(
    understanding.router,
    prefix="/api",
    tags=["request-understanding"],
)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}
