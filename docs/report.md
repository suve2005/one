# Project Report — O0.1 Request Handler PostgreSQL Persistence & Schema Investigation

## A. Common Report Structure

### 1. Report Metadata

- **Report ID:** `REP-O01-PG-001`
- **Title:** O0.1 Request Handler (`POST /api/request/`) PostgreSQL Schema, Transaction, and Integration-Test Blocking Issues
- **Report type:** `DEBUGGING`
- **Project:** RelayForge (AI Engineering Workspace)
- **Author or responsible agent:** Orchestrator (with read-only root-cause investigation by Debugger)
- **Date:** `2026-12-09`
- **Status:** `FINAL` (Teammate Handoff — Investigation Only, No Code Modified)

### 2. Executive Summary

A read-only static investigation of the O0.1 Request Handler (`POST /api/request/`), the Vash PostgreSQL schema and Alembic migrations (`0008_vash_core` through head `0009_vash_foundation`), the SQLAlchemy session/repository lifecycle, and the PostgreSQL integration test suite confirmed **two independent production defects in O0.1** and **three secondary test-suite defects** that will prevent O0.1 (`test_request_handler.py`) and O0.3 (`test_request_understanding_pg.py`) PostgreSQL integration tests from passing:

1. **Confirmed Production Bug (`RC-1`):** `RequestHandlerService.submit_request()` (`backend/app/services/request_service.py:86-95`) constructs a `WorkRequest` without setting `profile_scope_id`, while `vash.work_requests.profile_scope_id` is `NOT NULL` with no ORM default, database `server_default`, foreign key, listener, or trigger (`backend/app/models/vash.py:69`; `backend/alembic/versions/0008_vash_core_work_execution.py:44`). Flushing raises a PostgreSQL `NotNullViolation` (`IntegrityError` → HTTP 500).
2. **Confirmed Production Bug (`RC-2`):** `POST /api/request/` never commits its database transaction. `VashRepository.add_work_request()` (`backend/app/repositories/vash.py:47-65`) intentionally calls only `flush()`; neither `RequestHandlerService.submit_request()` nor `backend/app/api/request.py` calls `commit()`; and `get_db()` / `override_get_db()` (`autocommit=False`) only call `close()` (`backend/app/database/session.py:26-41`; `backend/tests/postgres/conftest.py:28-33, 125-130`). Any inserted `WorkRequest` is rolled back when the request ends and is invisible to subsequent HTTP requests and fresh sessions.
3. **Confirmed Test & Fixture Defects (`SM-1`, `SM-2`, `SM-3`):** Two list tests in `test_request_handler.py` omit the required `project_id` query parameter (HTTP 422); `TRUNCATE_SQL` in `tests/postgres/conftest.py` omits 4 orphan-root `vash.*` tables; and `test_vash_schema.py:110` still asserts exact equality against 12 Stage 1A tables while `conftest.py` enforces 20 tables (`0009_vash_foundation`).

Live PostgreSQL execution was not performed in this environment; all findings are derived from direct static verification of source code, ORM models, and Alembic DDL.

### 3. Objective

Investigate suspected O0.1 Request Handler persistence and schema issues surfaced during O0.3 verification, verify every hypothesis against the actual repository (code, SQLAlchemy models, Alembic migrations, session/transaction lifecycle, and PostgreSQL integration tests), separate confirmed root causes from secondary/test issues and unverified runtime items, and produce a clear handoff report for the PostgreSQL owner to resolve and verify in a live PostgreSQL environment.

### 4. Scope

- **Included:**
  - Full static execution trace of `POST /api/request/`, `GET /api/request/{request_id}`, and `GET /api/request/` across API, schema, service, repository, and ORM layers.
  - Complete inspection of `vash.work_requests` DDL and ORM parity across Alembic migrations (`0008_vash_core_work_execution.py` and `0009_vash_supporting_foundation.py`).
  - Repository-wide search for `profile_scope_id` usage, defaults, triggers, event hooks, and documented architectural decisions (`docs/handoff.md`).
  - End-to-end SQLAlchemy transaction ownership and session lifecycle trace (`session.py`, `VashRepository`, and comparison with other backend services).
  - Audit of `backend/tests/postgres/conftest.py`, `backend/tests/postgres/test_request_handler.py`, `backend/tests/postgres/test_request_understanding_pg.py`, and related `backend/tests/postgres/` suites.
- **Excluded:**
  - Modifying any production code, tests, models, Alembic migrations, or configuration files.
  - Connecting to or executing tests against a live PostgreSQL server (unavailable in the current sandbox environment).
  - Implementing O0.4 or modifying O0.2/O0.3 behavior.
- **Assumptions:**
  - The teammate's local PostgreSQL integration test database (`ai_engineering_workspace_api_test`) is migrated to Alembic head `0009_vash_foundation` as required by `backend/tests/postgres/conftest.py:24-25`.
  - Standard PostgreSQL / SQLAlchemy 2.x transactional behavior applies (`autocommit=False` rolls back uncommitted transactions on `Session.close()`).

### 5. Methodology

- **Approach:** Strictly read-only static source inspection, cross-file symbol tracing, ORM-to-DDL column/constraint parity diffing, and transaction-boundary comparison against all other mutating services in `backend/app/services/`.
- **Tools:** Repository file reader (`read_file`), read-only filesystem/code search conducted via the `debugger` subagent (`O0.1-PG-INV-1`). No database client, migration runner, or file-mutation tool was used on code or tests.
- **Data or evidence sources:**
  - `backend/app/api/request.py`
  - `backend/app/services/request_service.py`
  - `backend/app/schemas/request.py`
  - `backend/app/models/vash.py`, `backend/app/models/vash_foundation.py`, `backend/app/models/project.py`
  - `backend/app/repositories/vash.py`
  - `backend/app/database/session.py`
  - `backend/app/services/invocation_service.py`, `backend/app/services/vash_core_service.py`, `backend/app/services/vash_recorder.py`, `backend/app/services/engine_service.py`, `backend/app/services/project_service.py`, `backend/app/services/selection_service.py`
  - `backend/alembic/versions/0008_vash_core_work_execution.py`, `backend/alembic/versions/0009_vash_supporting_foundation.py`
  - `backend/tests/postgres/conftest.py`, `backend/tests/postgres/test_request_handler.py`, `backend/tests/postgres/test_request_understanding_pg.py`, `backend/tests/postgres/test_vash_schema.py`
  - `docs/handoff.md`

### 6. Findings

All items in this section are **direct factual observations** from the repository.

#### 6.1 Scope A — WorkRequest Creation & Request Handler Execution Path

1. **Router Registration:**
   - `backend/app/main.py:68` mounts `request.router` with `prefix="/api"`.
   - `backend/app/api/request.py:18` defines `router = APIRouter(prefix="/request", tags=["request"])`.
   - Effective routes: `POST /api/request/` (`L21-69`), `GET /api/request/{request_id}` (`L72-120`), and `GET /api/request/` (`L123-163`).
2. **Input & Output Schemas (`backend/app/schemas/request.py`):**
   - `RequestIn` (`L8-41`) defines `title`, `original_request`, `input_mode` (default `"provided_plan"`, validated in `{"provided_plan", "outcome", "hybrid"}`), and `project_id: UUID`. It contains **no** `profile_scope_id` field.
   - `RequestOut` (`L44-61`) defines `request_id`, `title`, `original_request`, `input_mode`, `status`, `project_id`, `user_id`, `created_at`, and computed `is_active`. It also contains **no** `profile_scope_id` field.
   - `RequestIn` uses deprecated Pydantic v1 `@validator("input_mode")` (`L5, L33`).
3. **Authentication & Ownership Enforcement:**
   - `POST /api/request/` (`api/request.py:29, 52-61`) authenticates via `get_current_user` (cookie JWT via `app/core/security.py:20-69`), checks `Project.id == request_in.project_id, Project.user_id == current_user.id`, and returns `404` if not found/owned. `RequestHandlerService.submit_request()` (`request_service.py:61-73`) repeats the same `Project` ownership query.
   - `GET /api/request/{request_id}` (`api/request.py:101-118`) loads `WorkRequest` first (`404` if missing), then checks `Project` ownership (`403` if not owned).
   - `GET /api/request/` (`api/request.py:128-163`) declares `project_id: UUID` as a **required query parameter** (`L129`), verifies `Project` ownership (`403` if missing/not owned), then calls `service.list_requests(project_id)`.
4. **WorkRequest Construction (`backend/app/services/request_service.py:86-95`):**
   - Explicitly populates only 6 fields: `title`, `original_request`, `input_mode`, `project_id`, `user_id`, and `status="created"`.
   - **`profile_scope_id` is not passed.**
5. **`profile_scope_id` Across the Repository:**
   - No SQLAlchemy column default, no `server_default`, no SQLAlchemy `event.listen` / `event.listens_for` hook, no ORM relationship, and no PostgreSQL trigger populates `profile_scope_id`.
   - Neither `public.users` (`models/project.py:24-59`) nor `public.projects` (`models/project.py:111-167`) has a `profile_scope_id` column.
   - `profile_scope_id` is `NOT NULL` across 6 Vash tables: `vash.work_requests` (`vash.py:69`), `vash.agent_definitions` (`vash.py:525`), `vash.model_configurations` (`vash.py:601`), `vash.producer_registry` (`vash_foundation.py:59`), `vash.resource_pools` (`vash_foundation.py:131`), and `vash.model_tier_assessments` (`vash_foundation.py:383`); nullable on `vash.ledger_events` (`vash_foundation.py:329`).
   - `docs/handoff.md:183` explicitly records: *"Project-to-profile-scope consistency remains unresolved. The implementation uses the resolved producer registry's `profile_scope_id` rather than inventing a default. This must be reconciled with the intended project/profile ownership model before it becomes a persisted event invariant."*
   - Downstream consumer: `ModelInvocationService._resolve_model_configuration()` (`backend/app/services/invocation_service.py:370-380`) falls back to matching `ModelConfiguration.profile_scope_id == work_request.profile_scope_id` when no `ModelConfiguration` matches `source_engine_profile_id`.
   - Existing unit/schema tests pass arbitrary test strings directly when instantiating `WorkRequest` (e.g., `"test-profile"` in `test_vash_schema.py:46`, `"test-profile-scope"` in `test_vash_foundation_schema.py:41`, `"scope-1"` in `test_model_invocation.py:869`, `"scope-o03"` in `test_request_understanding.py:133`).

#### 6.2 Scope B — Database Schema & Alembic Migrations

1. **Migration Chain (`backend/alembic/versions/`, 11 files):**
   - `vash.work_requests` is created in `0008_vash_core_work_execution.py` (`revision = "0008_vash_core"`, `down_revision = "47aa06c51e04"`, lines `36-126`).
   - Current head is `0009_vash_supporting_foundation.py` (`revision = "0009_vash_foundation"`, `down_revision = "0008_vash_core"`).
   - `0009_vash_supporting_foundation.py` does **not** alter `vash.work_requests` and creates no triggers (`L7-9`); it only adds incoming FKs to `vash.work_requests(request_id)` from `vash.resource_reservations` (`L147`) and `vash.ledger_events` (`L220`).
2. **Column & Constraint Parity (`models/vash.py:33-114` vs. `0008_vash_core_work_execution.py:36-126`):**
   - **Exact parity (zero schema drift):**
     - `profile_scope_id`: `sa.Text()`, `nullable=False` (`NOT NULL`), **no** `server_default`, **no** foreign-key constraint, **no** check constraint; indexed by `ix_vash_work_requests_profile_created(profile_scope_id, created_at)` (`0008:44, 121-126`; `vash.py:56-60, 69`).
     - `project_id`: `UUID`, `NOT NULL`, FK `public.projects(id)` `ON DELETE RESTRICT`.
     - `user_id`: `UUID`, `NULL`, FK `public.users(id)` `ON DELETE RESTRICT`.
     - `title`, `original_request`, `input_mode`: `Text`, `NOT NULL`, no server defaults.
     - `status` (`'created'`), `current_plan_version` (`1`), `global_learning_policy` (`'pending'`), `created_at` (`now()`), `updated_at` (`now()`), `request_id` (`gen_random_uuid()`): `NOT NULL` with server defaults matching ORM definitions.
     - Check constraints (`ck_vash_work_requests_input_mode`, `ck_vash_work_requests_plan_version`, `ck_vash_work_requests_learning_policy`) and both indexes match identically.

#### 6.3 Scope C — Transaction & Repository Lifecycle

1. **`VashRepository.add_work_request()` (`backend/app/repositories/vash.py:55-65`):**
   - Calls `_add(record)` → `self.db.add(record); self.db.flush(); return record`.
   - Repository docstrings (`L3-4`, `L47-49`) explicitly document the contract: `add_*` methods flush to materialize generated IDs and **deliberately never commit**; the surrounding application service or API owns `commit()`/`rollback()`.
2. **All Callers of `add_work_request()`:**
   - `VashCoreService.create_request()` (`backend/app/services/vash_core_service.py:41-44`): explicitly delegates transaction commit/rollback to its caller.
   - `RequestHandlerService.submit_request()` (`backend/app/services/request_service.py:95-106`): calls `self.repository.add_work_request(work_request)` and immediately returns `RequestOut` **without calling `commit()`**.
   - `submit_request()` endpoint (`backend/app/api/request.py:63-69`): returns the service result directly **without calling `commit()`**.
3. **Session Dependency Behavior:**
   - Production (`backend/app/database/session.py:26-41`): `SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)`; `get_db()` yields `db` and runs `finally: db.close()`. It never commits.
   - PostgreSQL test harness (`backend/tests/postgres/conftest.py:28-33, 125-130`): `TestSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)`; `override_get_db()` yields `session` and runs `finally: session.close()`. It never commits.
4. **Repository-Wide Service Convention:**
   - Every other mutating application service in `backend/app/services/` explicitly calls `commit()` (and `rollback()` on exception): `project_service.py` (`L134, 171, 187`), `engine_service.py` (`L87, 151, 226, 330, 445`), `selection_service.py` (`L70, 149`), `auth_service.py` (`L171`), `agent_service.py`, `skill_service.py`, `library_service.py`, `clone_service.py`, and `project_integration_service.py`. `request_service.py` is the only mutating service missing `commit()`.

#### 6.4 Scope D — PostgreSQL Test Suite Audit

1. **Test Database Initialization (`backend/tests/postgres/conftest.py`):**
   - Enforces local `DB_NAME == "ai_engineering_workspace_api_test"` (`L24, 57-69`) and `alembic_version == "0009_vash_foundation"` (`L25, 76-94`).
   - `isolate_test_data` (`L99-108`) runs `TRUNCATE_SQL` (`L35-51`, 13 `public.*` tables with `CASCADE`) before and after every test.
   - `TRUNCATE_SQL` transitively truncates `public.provider_credentials`, `public.engine_profiles`, `public.project_engine_configs`, `public.agent_engine_assignments`, and 16 of the 20 `vash.*` tables via FK `CASCADE`, but does **not** truncate 4 orphan-root `vash.*` tables that have no FK path to `public.*`: `vash.producer_registry`, `vash.producer_event_permissions`, `vash.resource_pools`, and `vash.event_stream_counters`.
2. **O0.1 Tests (`backend/tests/postgres/test_request_handler.py`, 7 tests):**
   - 5 of 7 tests call `POST /api/request/` directly to seed `WorkRequest` rows (`L35-127`).
   - `test_list_requests_success` (`L121-124`) and `test_list_requests_forbidden_for_other_user` (`L135-138`) call `client.get("/api/request/", headers=...)` **without** passing the required query parameter `project_id` (`api/request.py:129`).
   - `test_list_requests_success` (`L108-118`) does not assert the status code on the 3 `POST /api/request/` setup calls.
3. **O0.3 Tests (`backend/tests/postgres/test_request_understanding_pg.py`, 4 tests):**
   - All 4 tests depend on `seeded_o03_fixture` (`L81-159`), which calls `POST /api/request/` (`L94-108`, asserting `201`), then opens a **fresh** `Session(pg_engine)` (`L110-113`) to read `persisted_wr` and its `profile_scope_id` before committing `EngineProfile`, `ProjectEngineConfig`, and `ModelConfiguration` via `pg_session.commit()` (`L147`).
4. **Unrelated Suite Drift (`backend/tests/postgres/test_vash_schema.py:110`):**
   - Asserts exact equality `set(inspector.get_table_names(schema="vash")) == EXPECTED_TABLES` (the 12 Stage 1A tables at `L26-39`), while `conftest.py:25` enforces `0009_vash_foundation` (20 tables in schema `vash`).
5. **SQLite Coverage Gap:**
   - There are zero SQLite unit tests for `RequestHandlerService` or `/api/request/`, which is why `RC-1` and `RC-2` were not caught during non-PostgreSQL CI/unit runs.

### 7. Analysis and Discussion

#### Separation of Confirmed Root Causes, Secondary Issues, and Unverified Items

| ID | Classification | Status | Summary |
|---|---|---|---|
| **RC-1** | Production Bug (O0.1) | **Confirmed** | `RequestHandlerService.submit_request()` (`request_service.py:86-95`) omits `profile_scope_id`, violating `NOT NULL` on `vash.work_requests.profile_scope_id` (`0008:44`, `vash.py:69`). |
| **RC-2** | Production Bug (O0.1) | **Confirmed** | `POST /api/request/` never commits its transaction; `VashRepository.add_work_request()` intentionally flushes only, and `get_db()` closes without committing, causing SQLAlchemy (`autocommit=False`) to roll back every inserted `WorkRequest`. |
| **SM-1** | Test Bug (O0.1 PG Tests) | **Confirmed** | `test_list_requests_success` and `test_list_requests_forbidden_for_other_user` (`test_request_handler.py:121-138`) omit required query parameter `project_id` on `GET /api/request/`, producing HTTP `422` instead of `200`/`403`. |
| **SM-2** | Test Isolation Gap (PG Harness) | **Confirmed** | `TRUNCATE_SQL` in `tests/postgres/conftest.py:35-51` does not clear `vash.producer_registry`, `vash.producer_event_permissions`, `vash.resource_pools`, or `vash.event_stream_counters`. |
| **SM-3** | Pre-existing Test Mismatch (Outside O0.1) | **Confirmed** | `tests/postgres/test_vash_schema.py:110` checks `==` against 12 Stage 1A tables on a `0009_vash_foundation` (20-table) DB. |
| **SM-4** | Minor Code Hygiene (Non-blocking) | **Confirmed** | Duplicate `Project` ownership lookup in `api/request.py:52-61` and `request_service.py:61-73`; unused `Body` import in `api/request.py:8`; Pydantic v1 `@validator` in `schemas/request.py:5, 33`. |
| **UV-1** | Live PostgreSQL Execution | **Unverified** | Actual PostgreSQL error tracebacks and end-to-end passing run after fixes could not be executed in this sandbox. |

#### Architectural Context on `RC-1` (`profile_scope_id`)

The absence of `profile_scope_id` in `request_service.py` is not merely a forgotten keyword argument — it intersects with an explicit architectural open item recorded in `docs/handoff.md:183` (*"Project-to-profile-scope consistency remains unresolved"*). Because:
- `ModelInvocationService._resolve_model_configuration()` (`invocation_service.py:374`) compares `ModelConfiguration.profile_scope_id == work_request.profile_scope_id`, and
- Stage 2 Recorder (`vash_recorder.py:168`) reads `producer.profile_scope_id`,

inventing an arbitrary ad-hoc default string in `request_service.py` without coordinating its format with the Ledger/Vash ownership convention could silently break downstream `ModelConfiguration` fallback lookups and Stage 2 Recorder invariants.

#### Transaction Boundary Analysis on `RC-2`

The absence of `commit()` inside `VashRepository.add_work_request()` is **intentional and correct by design** (`repositories/vash.py:3-4, 47-49`) so multi-step orchestrator/core operations (`VashCoreService`) can group multiple repository operations in one atomic transaction. The bug lives in **`RequestHandlerService.submit_request()`** (`request_service.py:95-106`), which is the application-service transaction boundary (consistent with `engine_service.py`, `project_service.py`, and `selection_service.py`) and must own `commit()` / `rollback()`.

### 8. Recommendations

1. **Resolve `RC-1` (`profile_scope_id` convention — coordinate with Ledger/Orchestrator owner before editing):**
   - Choose one consistent canonical convention rather than an undocumented placeholder:
     - **Option A (Minimal, no migration):** Derive a deterministic `profile_scope_id` in `RequestHandlerService.submit_request()` (e.g., `f"project:{project_id}"` or `f"user:{user_id}"`, aligned with `docs/handoff.md:170`'s `project:<project_uuid>` stream convention) via a shared helper used across O0.1, `ModelConfiguration` creation, and `ProducerRegistry` seeding. Keeps `RequestIn` unchanged and preserves Alembic head `0009_vash_foundation`.
     - **Option B (API parameter + default):** Add optional `profile_scope_id: str | None = None` to `RequestIn` with a deterministic server-side derivation when omitted.
     - **Option C (Schema-backed invariant, requires new migration):** Add a canonical `profile_scope_id` column on `public.projects` or `public.users` via a new Alembic migration (`0010_*`) and update `tests/postgres/conftest.py:25` (`EXPECTED_ALEMBIC_REVISION`).
   - Decide whether `RequestOut` (`backend/app/schemas/request.py:44-61`) should expose `profile_scope_id` or keep it internal.
2. **Fix `RC-2` (Transaction commit in `RequestHandlerService.submit_request()`):**
   - Keep `VashRepository.add_work_request()` flush-only.
   - Commit and refresh inside `backend/app/services/request_service.py:95-106` with rollback on failure (matching `engine_service.py:86-111` and `selection_service.py:148-153`):
     ```python
     try:
         persisted_request = self.repository.add_work_request(work_request)
         self.repository.db.commit()
         self.repository.db.refresh(persisted_request)
     except Exception:
         self.repository.db.rollback()
         raise
     ```
3. **Fix `SM-1` (`backend/tests/postgres/test_request_handler.py`):**
   - Pass `params={"project_id": str(test_project.id)}` on `GET /api/request/` in `test_list_requests_success` (`L121-124`) and `test_list_requests_forbidden_for_other_user` (`L135-138`).
   - Assert `status.HTTP_201_CREATED` on all 3 `POST /api/request/` calls in `test_list_requests_success` (`L108-118`).
   - Add a fresh-session (`with Session(pg_engine)`) persistence assertion to `test_submit_request_success` to guard against `RC-2` regressions.
4. **Fix `SM-2` (`backend/tests/postgres/conftest.py`):**
   - Add `vash.producer_registry`, `vash.producer_event_permissions`, `vash.resource_pools`, and `vash.event_stream_counters` to `TRUNCATE_SQL` (`L35-51`).
5. **Address `SM-3` if running the full PostgreSQL suite:**
   - Update `backend/tests/postgres/test_vash_schema.py:110` from exact `==` to subset `EXPECTED_TABLES.issubset(actual_tables)` (or align with `0009_vash_foundation`'s 20 tables) if Stage 1A and Stage 1B schema tests are run together.
6. **Live Verification Commands (for teammate on PostgreSQL host):**
   ```bash
   cd backend
   alembic current
   DB_NAME=ai_engineering_workspace_api_test ../.venv/bin/pytest \
     -c tests/postgres/pytest.ini \
     tests/postgres/test_request_handler.py \
     tests/postgres/test_request_understanding_pg.py -v
   ```

### 9. Limitations and Uncertainties

- **No live PostgreSQL execution:** Local PostgreSQL (`127.0.0.1:5432`) is inaccessible from the investigation sandbox (`Operation not permitted`). Consequently, exact runtime psycopg/SQLAlchemy tracebacks for `RC-1`, `RC-2`, and `SM-1` have not been observed live; they are deduced from direct inspection of ORM definitions, Alembic DDL, and session lifecycle code.
- **Unresolved `profile_scope_id` domain contract:** While the missing field (`RC-1`) is confirmed, the authoritative naming/scoping rule for `profile_scope_id` across `WorkRequest`, `ModelConfiguration`, and Stage 2 `ProducerRegistry` is explicitly open (`docs/handoff.md:183`) and requires owner agreement before implementing the fix.
- **Untested interaction with `tests/postgres/run.ps1`:** Environment-variable wiring inside `run.ps1` was not executed live.

### 10. Conclusion

Both suspected O0.1 PostgreSQL defects are **confirmed in code and schema**: `POST /api/request/` fails on PostgreSQL due to omitting the `NOT NULL` `profile_scope_id` column (`RC-1`) and would still fail to persist across sessions due to never committing its SQLAlchemy transaction (`RC-2`). Together, `RC-1` and `RC-2` block 5 of 7 tests in `test_request_handler.py` and all 4 tests in `test_request_understanding_pg.py` (which seed `WorkRequest` via `POST /api/request/`). Additionally, `test_request_handler.py` has a confirmed missing-query-parameter bug (`SM-1`), `conftest.py` has a 4-table truncation gap (`SM-2`), and `test_vash_schema.py` has a pre-existing table-count assertion mismatch (`SM-3`). Resolving `RC-1` (with an agreed `profile_scope_id` convention), adding `commit()`/`rollback()` for `RC-2`, and fixing `SM-1`/`SM-2` will unblock PostgreSQL integration testing for both O0.1 and O0.3.

### 11. References

- **Papers:** None
- **Official documentation:** None (all findings grounded in repository source)
- **Standards:** None
- **Source links (repository-relative):**
  - `backend/app/api/request.py:18-163`
  - `backend/app/services/request_service.py:28-147`
  - `backend/app/schemas/request.py:5-74`
  - `backend/app/models/vash.py:33-114, 525, 601`
  - `backend/app/models/vash_foundation.py:59, 131, 329, 383`
  - `backend/app/models/project.py:24-167`
  - `backend/app/repositories/vash.py:1-76`
  - `backend/app/database/session.py:26-41`
  - `backend/app/services/invocation_service.py:370-380`
  - `backend/app/services/vash_core_service.py:41-44`
  - `backend/app/services/vash_recorder.py:168`
  - `backend/app/services/engine_service.py:86-111`
  - `backend/app/services/selection_service.py:148-153`
  - `backend/alembic/versions/0008_vash_core_work_execution.py:36-126`
  - `backend/alembic/versions/0009_vash_supporting_foundation.py:7-9, 47-109, 147, 186-192, 220`
  - `backend/tests/postgres/conftest.py:24-130`
  - `backend/tests/postgres/test_request_handler.py:7-139`
  - `backend/tests/postgres/test_request_understanding_pg.py:81-160`
  - `backend/tests/postgres/test_vash_schema.py:26-39, 110`
  - `docs/handoff.md:170, 181-184`

### 12. Appendices

- **Supporting data:**

  **Per-Test Failure Matrix (`backend/tests/postgres/test_request_handler.py`):**

  | Test | Lines | Expected | Static Prediction Before Fix | Blocking Cause(s) |
  |---|---|---|---|---|
  | `test_submit_request_invalid_input_mode` | `L7-19` | `422` | `422` (Pydantic validation before DB) | None |
  | `test_submit_request_missing_fields` | `L22-32` | `422` | `422` (Pydantic validation before DB) | None |
  | `test_submit_request_success` | `L35-52` | `201` | `500` (`NotNullViolation`) | `RC-1` (and silent rollback via `RC-2`) |
  | `test_get_request_success` | `L55-77` | `200` | `500` on POST (`KeyError` at `L68`), then `404` on GET | `RC-1`, `RC-2` |
  | `test_get_request_forbidden_for_other_user` | `L80-102` | `403` | `500` on POST (`KeyError` at `L95`), then `404` on GET | `RC-1`, `RC-2` |
  | `test_list_requests_success` | `L105-127` | `200` | `500` on 3 POSTs (unchecked) + `422` on GET | `RC-1`, `RC-2`, `SM-1` |
  | `test_list_requests_forbidden_for_other_user` | `L130-139` | `403` | `422` on GET (missing `project_id`) | `SM-1` |

  **Per-Test Failure Matrix (`backend/tests/postgres/test_request_understanding_pg.py`):**

  | Test | Lines | Expected | Static Prediction Before Fix | Blocking Cause(s) |
  |---|---|---|---|---|
  | All 4 O0.3 PG tests (via `seeded_o03_fixture`) | `L81-352` | `200` / `403` / `502` | Fixture setup fails at `L104` (`500` != `201`) and at `L112` (`persisted_wr is None` in fresh session) | `RC-1`, `RC-2` |

- **Logs:** None (live PostgreSQL not executed).
- **Calculations:** None.
- **Additional evidence:** None.

---

## B. Optional Domain-Specific Sections

### Debugging Report

- **Problem and expected behavior:**
  - Submitting a development goal via `POST /api/request/` should validate input, verify project ownership, persist a `WorkRequest` row in `vash.work_requests`, commit the transaction, and return `201 Created` (`RequestOut`) so subsequent requests (`GET /api/request/{request_id}`, `GET /api/request/?project_id=...`, `POST /api/request/{request_id}/invoke`, `POST /api/request/{request_id}/understand`) and fresh database sessions can read the persisted record.
- **Actual behavior and reproduction steps:**
  - *Observed statically (reproducible on any PostgreSQL instance at `0009_vash_foundation`):*
    1. Send an authenticated `POST /api/request/` with valid `RequestIn` (`title`, `original_request`, `input_mode`, `project_id`).
    2. `RequestHandlerService.submit_request()` (`backend/app/services/request_service.py:86-95`) instantiates `WorkRequest` without `profile_scope_id` and calls `VashRepository.add_work_request()`, which executes `db.flush()` against PostgreSQL `vash.work_requests` where `profile_scope_id TEXT NOT NULL` has no default (`0008_vash_core_work_execution.py:44`), causing `NotNullViolation` (`IntegrityError` → HTTP 500).
    3. Even with `profile_scope_id` supplied, no `db.commit()` is called before `get_db()` closes the session (`autocommit=False`), rolling back the transaction so any subsequent `GET /api/request/{request_id}` or `POST /api/request/{request_id}/understand` receives `404 Not Found`.
    4. Running `backend/tests/postgres/test_request_handler.py` additionally fails `test_list_requests_success` and `test_list_requests_forbidden_for_other_user` with `422` because `project_id` is omitted from `GET /api/request/`.
- **Diagnostic evidence and hypotheses:**
  - Confirmed ORM vs. DDL parity (`backend/app/models/vash.py:69` and `backend/alembic/versions/0008_vash_core_work_execution.py:44` both declare `profile_scope_id TEXT NOT NULL` with no default/FK/trigger).
  - Confirmed `VashRepository` flush-only design (`backend/app/repositories/vash.py:47-65`) vs. missing `commit()` in `request_service.py:95-106` (unlike all other mutating services in `backend/app/services/`).
  - Confirmed `get_db()` (`backend/app/database/session.py:35-41`) and `override_get_db()` (`backend/tests/postgres/conftest.py:125-130`) do not commit on exit.
  - Confirmed unresolved architectural context in `docs/handoff.md:183` and downstream consumer in `backend/app/services/invocation_service.py:374`.
- **Root cause:** **CONFIRMED (Static Analysis)** — Dual production defects (`RC-1`: omitted `NOT NULL` `profile_scope_id`; `RC-2`: missing `db.commit()` in `RequestHandlerService.submit_request()`), compounded by confirmed test defects (`SM-1`: missing `project_id` query param in `test_request_handler.py`; `SM-2`: 4 untruncated orphan `vash.*` tables in `conftest.py`). Live PostgreSQL execution tracebacks remain **UNVERIFIED** pending host execution.
- **Proposed corrective action:**
  1. Align on the canonical `profile_scope_id` rule with the Ledger/Orchestrator owner and populate `profile_scope_id` when constructing `WorkRequest` in `RequestHandlerService.submit_request()`.
  2. Add `commit()` / `refresh()` with `rollback()` error handling in `RequestHandlerService.submit_request()` while keeping `VashRepository.add_work_request()` flush-only.
  3. Pass `params={"project_id": str(test_project.id)}` and add a cross-session persistence check in `backend/tests/postgres/test_request_handler.py`.
  4. Add the 4 missing `vash.*` root tables to `TRUNCATE_SQL` in `backend/tests/postgres/conftest.py`.
  5. Re-run `test_request_handler.py` and `test_request_understanding_pg.py` against `ai_engineering_workspace_api_test` on the PostgreSQL host to confirm live green execution.
