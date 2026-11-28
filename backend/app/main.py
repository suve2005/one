# Main application entry point

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, github, projects, clone

app = FastAPI(
    title="AI Engineering Workspace Backend",
    description="Backend for AI Engineering Workspace - GitHub integration and project management",
    version="0.1.0",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # TODO: Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(github.router, prefix="/api/github", tags=["github"])
app.include_router(projects.router, prefix="/api/projects", tags=["projects"])
app.include_router(clone.router, prefix="/api/clone", tags=["clone"])


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}