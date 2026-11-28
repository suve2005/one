# ADR-001: Technical Stack Selection for AI Engineering Workspace

**Date:** 2026-11-28  
**Author:** Suvethican  
**Status:** Proposed

## 1. Context

**Problem:** Select the technology stack for the AI Engineering Workspace platform. The platform must support a web-based UI, GitHub integration, configuration management, and local-first operation while remaining compatible with Claude Code and GitHub Copilot runtimes.

**Background:** The project requires a local-first platform that manages AI development teams across multiple projects. The UI must provide a rich multi-project experience. The execution model delegates AI operations to external runtimes rather than building an internal LLM engine.

**Decision necessity:** Technology choices are difficult to reverse without significant refactoring. The stack must support both immediate development velocity and future extensibility.

## 2. Requirements and Constraints

**Functional requirements:**
- Web UI for project, agent, skill, and configuration management
- Backend API for orchestration and configuration engine
- Persistent storage for application state and project metadata
- GitHub OAuth/App integration for repository connectivity
- Local filesystem operations for project configuration persistence
- VS Code CLI integration for editor launching

**Non-functional requirements:**
- Cross-platform support (macOS, Linux, Windows)
- Secure credential handling (GitHub tokens, model API keys)
- Performance suitable for rapid UI interactions (< 500ms for most interactions)

**Technical constraints:**
- Must remain local-first with optional local database provisioning
- Must integrate with Claude Code and GitHub Copilot runtimes
- Must use YAML for configuration files validated by JSON Schema
- Must maintain extensibility for new agents/skills/plugins
- Must avoid building a custom LLM execution engine

## 3. Options Considered

### Option A: Full-stack TypeScript/Node.js

- **Backend:** Node.js/Express or Fastify
- **Frontend:** React + TypeScript
- **Database:** PostgreSQL via Prisma ORM
- **Git operations:** simple-git or nodegit

### Option B: Full-stack Python (Selected)

- **Backend:** Python + FastAPI
- **Frontend:** React + TypeScript
- **Database:** PostgreSQL via SQLAlchemy ORM
- **Migrations:** Alembic
- **Git operations:** GitPython or Git CLI
- **API validation:** Pydantic

### Option C: Polyglot microservices

- Different services in different languages
- Communication via gRPC or message queues
- Each service specialized (auth, config, orchestration, UI)

## 4. Decision

- **Selected option:** Option B — Full-stack Python with FastAPI backend
- **Decision:** Adopt Python + FastAPI backend with React + TypeScript frontend, PostgreSQL database, SQLAlchemy ORM, Alembic migrations, GitPython for git operations, and Pydantic for API validation.

## 5. Rationale

**Why this option was selected:**
- Python ecosystem aligns with existing agent/toolkit investments and future ML integrations
- FastAPI provides excellent async support, automatic OpenAPI documentation, and Pydantic validation
- SQLAlchemy is mature, widely adopted, and supports async operations
- The stack enables rapid prototyping while remaining production-ready
- Local database provisioning is achievable with PostgreSQL (e.g., via Docker or local installation)
- Avoids the complexity of maintaining multiple language contexts in microservices

**Why alternatives were not selected:**
- **Option A (TypeScript/Node.js):** While the frontend is TypeScript, the backend choice of Python better serves the planned agent/skill definitions and ML tooling ecosystem. Maintaining two language ecosystems adds unnecessary complexity for v1.
- **Option C (Polyglot microservices):** Over-engineered for the v1 scope. Introduces significant operational overhead (service discovery, inter-service communication, deployment complexity) without proportional benefit for a single-product platform starting out.

## 6. Consequences

**Positive consequences:**
- Rapid development velocity with Python's mature ecosystem
- Strong type safety via Pydantic for API contracts
- Familiar patterns for the project team
- Excellent async support for I/O-bound operations (GitHub API, filesystem, database)
- OpenAPI/Swagger auto-generation for clear frontend-backend contracts
- Pydantic models serve as both API validation and configuration structure

**Negative consequences:**
- Language boundary between frontend (TypeScript) and backend (Python) requires careful API design
- Database migrations add operational overhead (mitigated by Alembic and setup scripts)
- Local database provisioning requires user setup (mitigated by scripts/Docker Compose)
- Two-language maintenance (mitigated by clear API boundaries and type contracts)

**Trade-offs:**
- TypeScript frontend provides type safety but introduces a second language in the codebase
- Local database provisioning instead of cloud-managed database shifts ops responsibility to the user
- Python backend requires Python runtime on the user's machine (acceptable for a developer tool)

## 7. Future implications or follow-up work

- Document API contracts between frontend and backend (OpenAPI specification)
- Establish CI/CD pipelines for both frontend and backend components
- Create database deployment scripts for local provisioning
- Evaluate connection pooling and performance tuning for PostgreSQL
- Plan for future async driver upgrades as usage scales

## 8. Risks and Mitigations

| Risk | Likelihood and impact | Mitigation | Residual risk |
|---|---|---|---|
| Cross-language complexity | Medium | Use OpenAPI/Swagger for clear API contracts; generate TypeScript types from Python models | Low |
| Local database provisioning complexity | Medium | Provide PostgreSQL setup scripts; optionally Docker Compose for local development | Medium |
| Frontend-backend integration bugs | Low | Comprehensive integration tests; type-generated contracts | Low |
| Migration errors during schema evolution | Low | Squash migrations; test upgrade paths; maintain backward compatibility | Low |

## 9. Approval

- **Proposed by:** Suvethican
- **Reviewed by:** 
- **Approved by:** Pending
- **Approval date:** Pending
- **Approval evidence:** Pending

## 10. References

- **Technical documentation:** Project Brief, Implementation Plan, memory files (ai-workspace-ui-stack.md, ai-workspace-config-format.md)
- **Research papers:** N/A
- **Standards:** None
- **Related ADRs:** None