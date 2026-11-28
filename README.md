# AI Engineering Workspace

A local-first platform that allows developers to manage multiple software projects and configure AI-powered development teams within each project. Users can connect GitHub repositories, select or customize agents and skills from a central library, assign different AI models and providers to individual agents, and use an Orchestrator to understand project requirements, ask clarifying questions, and generate project documentation.

## Table of Contents

- [Overview](#overview)
- [Prerequisites](#prerequisites)
- [Setup Steps](#setup-steps)
  - [1. Clone the Repository](#1-clone-the-repository)
  - [2. Set Up Python Environment](#2-set-up-python-environment)
  - [3. Configure Environment Variables](#3-configure-environment-variables)
  - [4. Set Up PostgreSQL Database](#4-set-up-postgresql-database)
  - [5. Run Database Migrations](#5-run-database-migrations)
  - [6. Start the Backend Server](#6-start-the-backend-server)
- [API Documentation](#api-documentation)
- [Available Endpoints](#available-endpoints)
- [Project Structure](#project-structure)
- [Next Steps](#next-steps)

## Overview

The AI Engineering Workspace provides:

- **Local-first project management** - Manage multiple projects without cloud dependencies
- **GitHub integration** - Connect repositories and extract project requirements
- **Agent library** - Select and customize AI agents with different skills
- **Configuration engine** - Auto-install agents and generate runtime configurations
- **CLI tools** - Run the Orchestrator to analyze requirements and generate documentation

## Prerequisites

Before getting started, ensure you have the following installed:

| Tool | Version | Purpose |
|------|---------|---------|
| Python | 3.10+ | Backend runtime |
| PostgreSQL | 14+ | Database |
| Git | 2.30+ | Repository operations |
| VS Code | 1.70+ | Editor integration |
| pip | latest | Package management |

## Setup Steps

### 1. Clone the Repository

```bash
git clone <repository-url>
cd one
```

### 2. Set Up Python Environment

Create a virtual environment and install dependencies:

```bash
# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate  # macOS/Linux
# or
.\.venv\Scripts\activate  # Windows

# Install dependencies
cd backend
pip install -r requirements.txt

# Verify installation
python test_imports.py
```

### 3. Configure Environment Variables

Copy the example environment file and configure your settings:

```bash
# Copy example environment file
cp .env.example .env  # Create if exists, or create manually

# Or set environment variables directly
export GITHUB_CLIENT_ID="your-github-client-id"
export GITHUB_CLIENT_SECRET="your-github-client-secret"
export GITHUB_REDIRECT_URI="http://localhost:8000/auth/github/callback"
export DB_HOST="localhost"
export DB_PORT="5432"
export DB_NAME="ai_workspace"
export DB_USER="postgres"
export DB_PASSWORD="your-password"
export DEBUG="False"
export FRONTEND_URL="http://localhost:3000"
```

**Required environment variables:**

| Variable | Description | Default |
|----------|-------------|---------|
| `GITHUB_CLIENT_ID` | GitHub OAuth App Client ID | (empty) |
| `GITHUB_CLIENT_SECRET` | GitHub OAuth App Client Secret | (empty) |
| `GITHUB_REDIRECT_URI` | OAuth callback URL | http://localhost:8000/auth/github/callback |
| `DB_HOST` | PostgreSQL host | localhost |
| `DB_PORT` | PostgreSQL port | 5432 |
| `DB_NAME` | Database name | ai_workspace |
| `DB_USER` | Database user | postgres |
| `DB_PASSWORD` | Database password | (empty) |
| `VSCODE_PATH` | VS Code executable path | /Applications/Visual Studio Code.app/Contents/MacOS/code |

### 4. Set Up PostgreSQL Database

#### Option A: Using PostgreSQL directly

```sql
-- Connect to PostgreSQL as superuser
psql -U postgres

-- Create database and user
CREATE DATABASE ai_workspace;
CREATE USER postgres WITH PASSWORD 'your-password';
ALTER USER postgres CREATEDB;
GRANT ALL PRIVILEGES ON DATABASE ai_workspace TO postgres;
\q
```

#### Option B: Using Docker

```bash
# Run PostgreSQL container
docker run --name ai-workspace-postgres \
  -e POSTGRES_PASSWORD=your-password \
  -e POSTGRES_DB=ai_workspace \
  -p 5432:5432 \
  -d postgres:14
```

### 5. Run Database Migrations

```bash
# From the backend directory
cd backend

# Initialize Alembic (if needed)
alembic upgrade head

# Verify migration status
alembic current
```

### 6. Start the Backend Server

```bash
# From the backend directory
cd backend

# Start the development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# The API will be available at http://localhost:8000
# API documentation at http://localhost:8000/docs
```

## API Documentation

Once the server is running, interactive API documentation is available:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI Schema**: http://localhost:8000/openapi.json

## Available Endpoints

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/auth/github/login` | Redirect to GitHub OAuth |
| GET | `/api/auth/github-url` | Generate GitHub OAuth authorization URL |
| GET | `/api/auth/github/callback` | Handle GitHub OAuth callback |
| GET | `/api/auth/github/user` | Get authenticated GitHub user information |
| POST | `/api/auth/test-token` | Test GitHub token validity |

### GitHub

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/github/me` | Get connected GitHub profile |
| GET | `/api/github/repositories` | List user's repositories |
| GET | `/api/github/repositories/{owner}/{name}` | Get repository details |
| GET | `/api/github/user` | Get authenticated GitHub user information |
| GET | `/api/github/test-connection` | Test stored GitHub connection |
| DELETE | `/api/github/connection` | Disconnect GitHub without deleting local projects |

### Projects

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /api/projects/ | List all projects (with pagination) |
| GET | /api/projects/{project_id} | Get project by ID |
| GET | /api/projects/path/{local_path} | Get project by path |
| POST | /api/projects/ | Create new project |
| PATCH | /api/projects/{project_id} | Update project |
| DELETE | /api/projects/{project_id} | Delete project |

### Clone

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /api/clone/trigger | Trigger repository clone |
| GET | /api/clone/status/{job_id} | Get clone job status |
| GET | /api/clone/project/{project_id}/status | Get project clone status |
| GET | /api/clone/progress/{job_id} | Get clone progress |


### Toolkit Library

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/library/status` | Get toolkit library initialization and sync status |
| POST | `/api/library/initialize` | Initialize the toolkit library if it does not exist |
| POST | `/api/library/sync` | Explicitly synchronize the toolkit library |

### Agent and Skill Catalog

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/agents` | List discovered agents |
| GET | `/api/agents/{agent_id}` | Get agent details |
| GET | `/api/skills` | List discovered skills |
| GET | `/api/skills/domains` | List skill domains |
| GET | `/api/skills/{skill_id}` | Get skill details |
| GET | `/api/catalog/diagnostics` | Get catalog discovery diagnostics |

### Project Configuration

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/projects/{project_id}/selections/agents` | Get selected agents |
| PUT | `/api/projects/{project_id}/selections/agents` | Replace selected agents |
| GET | `/api/projects/{project_id}/selections/skills` | Get selected skills |
| PUT | `/api/projects/{project_id}/selections/skills` | Replace selected skills |
| GET | `/api/projects/{project_id}/configuration/validation` | Validate saved project configuration |

### Health Check

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /health | Health check endpoint |

## Project Structure

```
one/
├── README.md                 # This file
├── ISSUE_TRACKER.md          # Issue tracking
├── architecture-decision.md  # Architecture decisions
├── project-spec.md           # Project specifications
├── project_brief.md          # Project brief and goals
├── agents/                   # Agent definitions
│   ├── orchestrator.md       # Orchestrator agent
│   ├── architect.md          # Architect agent
│   ├── coder.md              # Coder agent
│   ├── researcher.md         # Researcher agent
│   └── ...
├── backend/                  # Backend application
│   ├── main.py              # Entry point
│   ├── app/
│   │   ├── api/             # API routers
│   │   ├── services/        # Business logic
│   │   ├── models/          # SQLAlchemy models
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── core/            # Configuration
│   │   └── database/        # Database setup
│   ├── requirements.txt     # Python dependencies
│   ├── test_imports.py    # Import validation tests
│   └── alembic/           # Database migrations
├── skills/                   # Available skills
├── templates/                # Project templates
└── references/               # Reference documentation
```

## Next Steps

### Frontend Integration

The frontend application will consume the backend API:

1. **Run Frontend**: Follow frontend-specific setup instructions
2. **OAuth Flow**: Configure frontend to handle GitHub OAuth redirect
3. **API Integration**: Use the Swagger UI docs for endpoint integration

### Orchestrator Usage

Use the Orchestrator agent to:

1. Analyze project requirements
2. Generate project documentation (README.md, ADRs)
3. Understand codebase structure
4. Create and track issues

```bash
# Example: Use the Orchestrator to analyze a project
# Invoke the orchestrator agent with your project requirements
```

### Production Deployment

For production deployment:

1. **CORS Configuration**: Update `FRONTEND_URL` in `.env`
2. **Secret Management**: Use proper secret management for GitHub tokens
3. **Database**: Configure connection pooling
4. **Logging**: Set up structured logging
5. **HTTPS**: Configure reverse proxy with SSL termination

## Troubleshooting

### Common Issues

1. **Database Connection Failed**
   - Verify PostgreSQL is running
   - Check DB credentials in environment variables
   - Ensure database exists

2. **GitHub OAuth Error**
   - Verify `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` are set
   - Check redirect URI matches in GitHub OAuth App settings

3. **VS Code Not Found**
   - Update `VSCODE_PATH` in environment variables
   - Or install VS Code in default location

## License

This project is developed as an AI Engineering Workspace platform.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

---

*Last updated: November 2026*