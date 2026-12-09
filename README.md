# AI Engineering Workspace

A local-first platform for managing software projects and configuring AI-powered development teams. Users can connect GitHub repositories, select and customize agents and skills, assign models and providers, and use the Orchestrator to understand development requirements and coordinate work.

The platform combines an existing project-management and AI configuration application with **Vash**, its execution-history and evidence infrastructure. Vash provides structured records of what happened during development, while the Orchestrator remains responsible for workflow decisions and task coordination.

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Vash Development Roadmap](#vash-development-roadmap)
- [Documentation Guide](#documentation-guide)
- [Technology Stack](#technology-stack)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [Environment Configuration](#environment-configuration)
- [Running the Application](#running-the-application)
- [API Documentation](#api-documentation)
- [Testing](#testing)
- [Database and Migration Guidelines](#database-and-migration-guidelines)
- [Development Guidelines](#development-guidelines)
- [Current Implementation Boundaries](#current-implementation-boundaries)

---

## Overview

The application provides the following capabilities:

### Project Management
- Manage multiple development projects.
- Connect GitHub repositories.
- Maintain project metadata and local project paths.
- Manage project-level configurations.

### Agent and Skill Management
- Discover available agents and skills.
- Select and customize agents for individual projects.
- Configure compatible skills.
- Validate project configuration and dependencies.

### AI Engine Configuration
- Configure model providers and credentials.
- Manage model and engine profiles.
- Assign model configurations to agents.
- Support different model configurations for different project tasks.

### Orchestrator
- Accept development goals as work requests.
- Interpret requirements and produce structured understanding.
- Coordinate work through the Orchestrator layer.
- Keep workflow decisions and task allocation under one central decision-maker.

### Vash Ledger
Vash is the execution-history and evidence infrastructure inside the existing application.

Its purpose is to provide reliable structured records of:
- What happened during development.
- Which producer or runtime reported an event.
- Which project and work entities an event relates to.
- What trust and assurance metadata applies.
- How execution history and evidence can be recovered.

Vash is not a second Orchestrator. It provides reliable information that the Orchestrator and other application components can use.

---

## Architecture

The application uses a single existing backend and PostgreSQL database. Vash extends this application through its own PostgreSQL `vash` schema and associated models, services, repositories and migrations.

### High-level responsibilities

| Component | Responsibility |
|---|---|
| Existing application | Projects, users, authentication, agents, skills and model configuration |
| Orchestrator (O) | Workflow decisions, task allocation, coordination and model assignment |
| Vash Ledger | Structured event history, execution records, provenance and evidence |
| Runtime adapters | Translate supported runtime observations into trusted application events |
| Reader | Provide bounded, reproducible reads and evidence packets |
| Profiler | Derive model-performance information from comparable evidence |
| Supervisor | Detect mechanical execution issues and resource signals |

**Core architectural principle:** O remains the central decision-maker. Agents are specialist workers, not independent schedulers. The Ledger records and supplies evidence; it does not take over O's decision-making.

### Vash event flow

The intended event flow is:

1. A producer reports an event through a trusted backend boundary.
2. The Recorder validates the event and resolves trusted producer metadata.
3. The Recorder persists the event with its sequence and hash-chain information.
4. PostgreSQL emits a best-effort notification after commit.
5. Consumers use persisted stream positions to discover and recover events.

The persisted event stream is authoritative. Notifications are wake-up signals, not durable event delivery.

---

## Vash Development Roadmap

The following stage numbering is the project roadmap's canonical numbering.

| Stage | Name | Responsibility |
|---|---|---|
| Stage 0 | Current-state audit | Understand the existing application, database, migrations and runtime capabilities |
| Stage 1 | Core schema integration | Integrate Vash's initial schema with existing application entities |
| Stage 2 | Recorder | Establish the trusted event-recording foundation |
| Stage 3 | Action/Attempt lifecycle | Track execution attempts, leases, fencing and uncertain outcomes |
| Stage 4 | Runtime adapter | Connect supported runtime observations to the Recorder |
| Stage 5 | Workspace evidence and verification | Capture workspace observations and bind verification to the state tested |
| Stage 6 | Reader and evidence packets | Provide deterministic, bounded reads |
| Stage 7 | O allocation integration | Record assignments and decisions made by the Orchestrator |
| Stage 8 | Profiler | Derive model-performance profiles from verified evidence |
| Stage 9 | Supervisor, quota and UI integration | Add execution monitoring, resource observations and application read integration |
| Stage 10 | Integrity hardening | Add stronger database privileges, signed checkpoints, backup/recovery and operational safeguards |

### Stage 2 — Recorder progress

Stage 2 is divided into four implementation substages.

| Substage | Scope | Status |
|---|---|---|
| S2.1 | Event submission contract and producer validation | Complete |
| S2.2 | Canonical serialization and deterministic event hashing | Complete |
| S2.3 | Transactional persistence, sequencing, hash-chain continuation and idempotency | Complete |
| S2.4 | Append-only protection, post-commit notifications and durable event recovery | Complete |

Stage 2 establishes the reliable event-recording foundation.

**Stage 3 is the next major Ledger stage.** It addresses Action/Attempt execution lifecycle and fencing. The initial database schema already contains Action and Attempt tables, but their complete lifecycle and fencing behavior belong to Stage 3.

See [`docs/roadmap.md`](docs/roadmap.md) for the complete implementation sequence and [`docs/architecture/vash-ledger.md`](docs/architecture/vash-ledger.md) for the detailed Stage 2 technical reference.

---

## Documentation Guide

Documentation is maintained in the repository's existing `docs/` structure.

| Document | Purpose |
|---|---|
| [`docs/README.md`](docs/README.md) | Documentation index and navigation |
| [`docs/roadmap.md`](docs/roadmap.md) | Canonical implementation roadmap and stage status |
| [`docs/handoff.md`](docs/handoff.md) | Current development status, completed work, limitations and next steps |
| [`docs/architecture/vash-ledger.md`](docs/architecture/vash-ledger.md) | Detailed Vash Ledger architecture and implementation reference |
| [`docs/decisions/architecture-decision.md`](docs/decisions/architecture-decision.md) | Existing application technology-stack ADR |
| [`docs/report.md`](docs/report.md) | Historical technical investigation report |
| [`docs/archive/`](docs/archive/) | Superseded and historical documentation |

### Documentation conventions for development agents

Before implementing a feature:

1. Read the relevant project rules and agent instructions.
2. Read the roadmap to understand the current stage.
3. Read the handoff for current implementation status and known limitations.
4. Read the relevant architecture reference for established contracts and decisions.
5. Inspect the relevant source and tests before modifying implementation.

Documentation is intended to preserve architectural decisions, contracts, implementation locations, constraints and known limitations. Agents should not repeatedly rediscover established decisions by searching the codebase.

When an implementation changes a documented contract or behavior, update the relevant canonical documentation as part of completing the feature.

Do not create duplicate architecture documents or append contradictory status snapshots to existing documents.

---

## Technology Stack

### Backend

| Technology | Purpose |
|---|---|
| Python 3.12 | Backend runtime |
| FastAPI | Application API |
| SQLAlchemy 2.x | ORM and database access |
| PostgreSQL | Application and Vash persistence |
| psycopg 3 | PostgreSQL driver |
| Alembic | Database migrations |
| Pydantic 2 | Schema validation |
| Uvicorn | ASGI application server |

### Frontend

| Technology | Purpose |
|---|---|
| React 18 | UI framework |
| JavaScript / JSX | Frontend implementation |
| Vite 6 | Development server and build tooling |
| lucide-react | Icons |

### Development and infrastructure

- Git for version control.
- Docker Compose for local PostgreSQL provisioning.
- VS Code as the development environment.
- OpenCode and configured AI models for agent-assisted implementation.

---

## Repository Structure

The repository is organized as follows:

```text
one/
├── .agents/
│   ├── agents/                 # Repository agent definitions
│   └── skills/                 # Reusable development skills
│
├── backend/
│   ├── app/
│   │   ├── api/                # FastAPI routers
│   │   ├── core/               # Application configuration and security
│   │   ├── database/           # Database engine and sessions
│   │   ├── models/             # SQLAlchemy models
│   │   ├── repositories/       # Data-access layer
│   │   ├── schemas/            # Pydantic schemas
│   │   └── services/           # Application and domain services
│   │
│   ├── alembic/
│   │   └── versions/           # Database migration history
│   │
│   ├── DB/                     # Database initialization scripts
│   ├── tests/                  # Unit and integration tests
│   │   └── postgres/           # PostgreSQL-specific tests and fixtures
│   │
│   ├── alembic.ini
│   └── requirements.txt
│
├── docs/
│   ├── architecture/           # Technical architecture references
│   ├── decisions/              # Architecture decision records
│   ├── archive/                # Historical documentation
│   ├── README.md               # Documentation index
│   ├── handoff.md              # Current implementation handoff
│   ├── roadmap.md              # Development roadmap
│   └── report.md               # Technical investigation reports
│
├── frontend/
│   ├── src/                    # React application
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
│
├── .env.example                # Environment variable template
├── .gitignore
├── .python-version             # Python version specification
├── compose.yml                 # Local PostgreSQL service
├── requirements.txt            # Root-level Python dependencies
├── README.md
│
├── LEDGER_COMPATIBILITY_REPORT.md
└── ORCHESTRATOR_HANDOFF_SUMMARY.md
```

The two root-level contributor handoff documents are maintained separately. Do not overwrite or delete them when updating the main project documentation.

---

## Getting Started

### Prerequisites

Install the following:

| Tool | Purpose |
|---|---|
| Python 3.12 | Backend development |
| PostgreSQL 18 / Docker | Local database |
| Git | Version control |
| Node.js and npm | Frontend development |
| VS Code | Recommended development environment |

Docker is the recommended way to provision the repository's local PostgreSQL service.

### 1. Clone the repository

```bash
git clone <repository-url>
cd one
```

### 2. Create the environment file

Copy the environment template:

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS**

```bash
cp .env.example .env
```

Edit `.env` and configure the database credentials and other required settings.

### 3. Start PostgreSQL

From the repository root:

```bash
docker compose up -d postgres
```

Verify that the container is running:

```bash
docker compose ps
```

The Compose configuration exposes PostgreSQL on `127.0.0.1:5432`.

### 4. Create and activate a Python environment

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

Install the backend dependencies:

```bash
cd backend
python -m pip install -r requirements.txt
```

Return to the repository root when needed for frontend commands.

### 5. Apply database migrations

From the `backend/` directory, with the repository-root `.env` configured:

```bash
python -m alembic upgrade head
```

Check the current migration revision:

```bash
python -m alembic current
```

Do not manually create Vash tables or bypass the Alembic migration history.

---

## Environment Configuration

The root `.env.example` is the authoritative environment-variable template.

Important settings include:

| Variable | Purpose |
|---|---|
| `POSTGRES_DB` | Database initialized by the PostgreSQL container |
| `POSTGRES_USER` | PostgreSQL container administrator user |
| `POSTGRES_PASSWORD` | PostgreSQL administrator password |
| `DB_HOST` | Application database host |
| `DB_PORT` | Application database port |
| `DB_NAME` | Application database name |
| `DB_USER` | Application database role |
| `DB_PASSWORD` | Application database role password |
| `GITHUB_CLIENT_ID` | GitHub OAuth application ID |
| `GITHUB_CLIENT_SECRET` | GitHub OAuth application secret |
| `GITHUB_REDIRECT_URI` | GitHub OAuth callback URL |
| `FRONTEND_URL` | Frontend origin used by the backend |
| `VITE_API_BASE_URL` | Backend API base URL used by the frontend |
| `SESSION_SECRET_KEY` | Application session signing secret |
| `GEMINI_API_KEY` | Optional Gemini API credential for supported local model invocation |

Generate a session signing secret with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Do not commit `.env` or expose API credentials in source code, documentation examples, logs or test fixtures.

The backend reads the repository-root `.env` file. Alembic also reads the same file when constructing its database connection.

---

## Running the Application

### Backend

From the `backend/` directory, with the Python environment activated:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The backend is available at:

- API base: `http://localhost:8000`
- Interactive OpenAPI documentation: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- OpenAPI JSON: `http://localhost:8000/openapi.json`
- Health check: `http://localhost:8000/health`

### Frontend

Open a separate terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite normally serves the frontend at:

`http://localhost:5173`

The frontend API base URL is configured through `VITE_API_BASE_URL`.

For a production frontend build:

```bash
npm run build
```

---

## API Documentation

The running FastAPI application generates its API reference from the actual registered routes and schemas.

Use:

`http://localhost:8000/docs`

The application currently contains API groups for:

- Authentication and GitHub integration.
- Projects and project configuration.
- Agent and skill catalog discovery.
- Toolkit library management.
- AI engine and model configuration.
- Work request handling.
- Model invocation.
- Request understanding.

### Work request endpoints

The current request-related API includes:

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/api/request/` | Submit a development goal |
| GET | `/api/request/{request_id}` | Retrieve a work request |
| GET | `/api/request/?project_id={project_id}` | List project work requests |
| POST | `/api/request/{request_id}/invoke` | Invoke the configured model |
| POST | `/api/request/{request_id}/understand` | Generate structured understanding |

These endpoints belong to the application and Orchestrator-related workflow. They are not a public Vash event-ingestion API.

The Vash Recorder currently exists as an internal service boundary. Public producer authentication and event-ingestion exposure remain future integration work.

---

## Testing

Backend tests are located in:

```text
backend/tests/
```

PostgreSQL-specific tests and fixtures are located in:

```text
backend/tests/postgres/
```

### Unit tests

Run tests from the `backend/` directory:

```bash
python -m pytest -q --ignore=tests/postgres
```

### PostgreSQL integration tests

Vash and other PostgreSQL-specific behavior must be verified against PostgreSQL rather than relying exclusively on SQLite.

The isolated integration-test database is:

`ai_engineering_workspace_api_test`

The development database is:

`ai_engineering_workspace`

Never run integration tests or test migrations against the development database.

For the repository's grouped PostgreSQL and SQLite test workflow on Windows, inspect and use:

```powershell
.\tests\postgres\run.ps1
```

This runner checks the isolated PostgreSQL test database, applies migrations to that database, executes PostgreSQL tests, and then runs the SQLite regression suite. Review its behavior before executing it.

For Vash-specific test commands and expected behavior, use the test section in [`docs/architecture/vash-ledger.md`](docs/architecture/vash-ledger.md).

Do not treat unrelated pre-existing suite failures as proof that a focused Vash implementation is broken. Identify the failing area and compare it with the relevant baseline before expanding the scope of a repair.

---

## Database and Migration Guidelines

The application uses one PostgreSQL database with application tables in the existing public schema and Vash-specific tables in the `vash` schema.

### Migration rules

- Use Alembic for schema changes.
- Inspect the current migration history before adding a migration.
- Do not modify migrations that have already been applied.
- Add new migrations for schema changes.
- Verify both upgrade behavior and downgrade behavior where applicable.
- Ensure SQLAlchemy models and database constraints remain consistent.
- Run migrations against the intended database only.

### Database safety

There are two important database targets:

| Database | Purpose |
|---|---|
| `ai_engineering_workspace` | Local development database |
| `ai_engineering_workspace_api_test` | Isolated PostgreSQL integration-test database |

Do not run destructive test cleanup, test fixtures, or migration experiments against `ai_engineering_workspace`.

The PostgreSQL integration-test fixtures are designed around the isolated test database. Preserve that separation.

---

## Development Guidelines

### Work boundaries

The Orchestrator and Ledger have separate responsibilities.

- O owns workflow decisions and task allocation.
- Ledger records structured execution history and supplies evidence.
- Agents perform assigned specialist work.
- Runtime adapters report observations through approved boundaries.
- Deterministic workflow decisions must not be silently invented by implementation agents.

### Implementation workflow

For a new feature:

1. Read the current roadmap and handoff.
2. Read the relevant architecture reference and approved decisions.
3. Inspect the actual models, schemas, services, repositories and tests involved.
4. Implement the complete agreed feature scope.
5. Run a small, focused set of meaningful tests for its critical invariants.
6. Update the canonical documentation when implementation behavior or contracts change.
7. Provide a completion report with changed files, verification results and unresolved limitations.

Prefer completing coherent feature packages rather than splitting work into unnecessary micro-tasks.

### Working-tree and Git safety

- Do not discard existing working-tree changes.
- Do not reset or clean the branch unless explicitly authorized.
- Do not commit or push unless requested by the repository owner.
- Avoid editing files owned by another contributor without coordination.
- Keep generated files, secrets and local environment files out of commits.

### Documentation discipline

Documentation should preserve information that future agents need to avoid rediscovering the architecture.

Record:
- Approved contracts and decisions.
- Important implementation locations.
- Database and transaction behavior.
- Integration boundaries.
- Known limitations and deferred responsibilities.
- Focused verification commands.

Do not document an unimplemented feature as complete. Do not silently turn a proposed design into an approved decision.

---

## Current Implementation Boundaries

The following distinctions are important when working on the current repository.

### Vash Ledger

- Stage 1 established the initial Vash core schema and supporting foundation.
- Stage 2 Recorder substages S2.1–S2.4 are complete according to the current handoff.
- The Recorder validates producer submissions, allocates stream positions, persists events transactionally, and maintains the hash chain.
- V1 uses one event stream per project. Its stream identity is `project:<project_uuid>`.
- Persisted events are protected against row-level `UPDATE` and `DELETE`.
- PostgreSQL notifications use the `vash_ledger_events` channel and carry `event_id`, `stream_id` and `stream_seq`.
- Notifications are best-effort signals. Consumers recover through persisted stream positions.

### Known V1 limitations

- A trusted production producer-instance authentication and registration boundary has not yet been implemented.
- The internal `ProducerContext` must be constructed by trusted backend code; it must not be accepted from an event submission body.
- Events requiring fencing are rejected because authoritative fencing-token resolution is not implemented.
- Project-to-profile-scope consistency remains unresolved.
- Append-only row triggers do not block `TRUNCATE`, and database owners can disable triggers. Broader privilege and tamper hardening belongs to Stage 10.
- No public Vash event-ingestion endpoint or public Reader API is currently provided.

### Next Ledger stage

The next major stage is Stage 3: Action/Attempt lifecycle and fencing.

Do not treat the existence of the initial `actions` and `action_attempts` tables as evidence that their complete lifecycle behavior has already been implemented.

Consult the roadmap and Vash technical reference before starting Stage 3 work.

---

## Contributing

1. Understand the current architecture and implementation boundaries.
2. Follow the repository's agent and development conventions.
3. Keep changes focused on the assigned responsibility.
4. Verify meaningful behavior with focused tests.
5. Update the canonical documentation when a contract or implementation changes.
6. Report changed files, tests, limitations and working-tree status.

---

**Project:** AI Engineering Workspace / Vash  
**Primary branch for current Ledger work:** `ledger`  
**Documentation entry point:** [`docs/README.md`](docs/README.md)