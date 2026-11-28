# Architecture Decision Record

> **Approval warning:** A Proposed ADR is not an approved decision. Do not implement it as approved until the required human approval is recorded. Do not change an Accepted ADR in place; document and obtain approval for a replacement decision.

## 1. Decision Metadata

- **ADR ID:** ADR-001
- **Title:** Technical Stack Selection for AI Engineering Workspace
- **Date:** 2026-11-28
- **Author:** Suvethican
- **Status:** Proposed
- **Related issues and documents:** Project Brief, Implementation Plan

## 2. Context

- **Problem:** Need to select the technology stack for the AI Engineering Workspace platform. The platform must support a web-based UI, GitHub integration, configuration management, and local-first operation.

- **Background:** The project brief identifies a need for a local-first platform that manages AI development teams across multiple projects. The UI decision favored web-based over TUI or CLI approaches. The execution model delegates AI operations to external runtimes (Claude Code, GitHub Copilot).

- **Why a decision is necessary:** Technology choices are irreversible without significant refactoring. Selecting the wrong stack will lead to technical debt, performance issues, or inability to support future requirements.

## 3. Requirements and Constraints

- **Functional requirements:**
  - Web UI with React-based frontend for project management
  - Backend API with FastAPI for orchestration
  - Persistent storage via PostgreSQL for application state
  - GitHub OAuth integration for repository connectivity
  - Local filesystem operations for project configuration
  - VS Code CLI integration for editor launching

- **Non-functional requirements:**
  - Cross-platform support (macOS, Linux, Windows)
  - Secure credential handling (GitHub tokens, API keys)
  - Performance suitable for rapid UI interactions

- **Technical constraints:**
  - Must remain local-first with optional database provision
  - Must integrate with Claude Code and GitHub Copilot runtimes
  - Must use YAML/JSON Schema for configuration files
  - Must maintain extensibility for plugins

- **Budget, safety and environmental constraints:** N/A

## 4. Options Considered

### Option A: Full-stack TypeScript/JavaScript

Use Node.js backend with Express/Fastify, React frontend, PostgreSQL via Prisma ORM.

>Description

### Option B: Full-stack Python (Selected)

Use Python + FastAPI backend with React/TypeScript frontend. Database is PostgreSQL with SQLAlchemy ORM.

>Description

### Option C: Polyglot microservices

Different services in different languages, communicating via gRPC or message queues.

>Other options or none identified

## 5. Evaluation

Compare only criteria relevant to this decision.

| Criterion | Option A (TypeScript) | Option B (Python) | Option C (Polyglot) |
|---|---|---|---|
| Technical fit | Moderate - Node.js ecosystem is good but Python ML ecosystem preferred for future integrations | High - Python ecosystem aligns with existing agent-toolkit and ML tooling | Low - Over-engineered for v1 scope |
| Advantages | Single language; good ecosystem | Python ecosystem; good async support; mature AI tooling; fast to prototype | Flexibility to choose best language per service |
| Disadvantages | Python ecosystem preferred for future agent/skill definitions | Requires TypeScript in frontend; some language context switching | Significant complexity; overkill for v1 |
| Cost and complexity | Moderate | Low (familiar stack, rapid development) | High |
| Performance and reliability | N/A | Good async support with FastAPI | Variable |
| Maintainability, security and compatibility | Good Node.js security practices | Strong Python security ecosystem | Complex security surface |

## 6. Decision

- **Selected option:** Option B - Full-stack Python (FastAPI backend)
- **Decision:** Adopt Python + FastAPI backend with React + TypeScript frontend, PostgreSQL database, SQLAlchemy ORM, Alembic migrations, and GitPython for git operations.

## 7. Rationale

- **Why this option was selected:** Python ecosystem is well-suited for the planned agent and skill definitions. FastAPI provides excellent async support and Pydantic validation. SQLAlchemy is mature and widely used. This matches the proposed tech stack exactly.

- **Why alternatives were not selected:** TypeScript-only stack lacks the ML ecosystem alignment. Polyglot microservices is over-engineered for the v1 scope and introduces operational complexity.

## 8. Consequences

- **Positive consequences:**
  - Rapid prototyping and development in Python
  - Strong ecosystem for agent/tool development
  - Type-safe API contracts via Pydantic
  - Familiar patterns for the project team

- **Negative consequences:**
  - Language boundary between frontend (TypeScript) and backend (Python) requires careful API design
  - Database migrations add operational overhead

- **Trade-offs:**
  - TypeScript frontend provides type safety but introduces a second language
  - Local database provision required instead of cloud-managed database

- **Future implications or follow-up work:**
  - Document API contracts for frontend-backend communication
  - Establish CI/CD for both frontend and backend components
  - Create database deployment scripts for local provisioning

## 9. Risks and Mitigations

| Risk | Likelihood and impact | Mitigation | Residual risk |
|---|---|---|---|
| Cross-language complexity | Medium | Use OpenAPI/Swagger for clear API contracts | Low |
| Local database provisioning complexity | Medium | Provide setup scripts and Docker Compose | Medium |
| Frontend-backend integration bugs | Low | Comprehensive integration tests | Low |

## 10. Approval

- **Proposed by:** Suvethican
- **Reviewed by:** 
- **Approved by:** Pending
- **Approval date:** Pending
- **Approval evidence:** Pending

## 11. References

- **Technical documentation:** Project Brief, Implementation Plan
- **Research papers:** N/A
- **Standards:** None
- **Related ADRs:** None