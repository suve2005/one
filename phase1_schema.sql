-- AI Engineering Workspace
-- Phase 1 database schema
-- Scope: GitHub account connection and local repository clone tracking.
-- PostgreSQL 18 compatible.
-- Run against an empty database as the application database role.

BEGIN;

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name VARCHAR(100),
    email VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE github_connections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL UNIQUE
        REFERENCES users(id) ON DELETE CASCADE,
    github_user_id BIGINT NOT NULL UNIQUE,
    github_username VARCHAR(100) NOT NULL,
    credential_ref VARCHAR(255) NOT NULL,
    connected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL
        REFERENCES users(id) ON DELETE CASCADE,
    github_connection_id UUID
        REFERENCES github_connections(id) ON DELETE SET NULL,
    github_repo_id BIGINT NOT NULL,
    repo_full_name VARCHAR(511) NOT NULL,
    repo_url TEXT NOT NULL,
    default_branch VARCHAR(255),
    local_path TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_projects_local_path
    ON projects (LOWER(local_path));

CREATE INDEX ix_projects_user_id
    ON projects (user_id);

CREATE INDEX ix_projects_github_repo_id
    ON projects (github_repo_id);

CREATE INDEX ix_projects_github_connection_id
    ON projects (github_connection_id);

CREATE TABLE clone_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL
        REFERENCES projects(id) ON DELETE CASCADE,
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'cloning', 'completed', 'failed', 'cancelled')),
    progress SMALLINT NOT NULL DEFAULT 0
        CHECK (progress BETWEEN 0 AND 100),
    current_step VARCHAR(100),
    error_message TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX ix_clone_jobs_project_created
    ON clone_jobs (project_id, created_at DESC);

CREATE INDEX ix_clone_jobs_status
    ON clone_jobs (status);

-- Permit only one pending/running clone attempt per project.
CREATE UNIQUE INDEX uq_clone_jobs_one_active_per_project
    ON clone_jobs (project_id)
    WHERE status IN ('pending', 'cloning');

COMMIT;

-- Optional initial local user (run once after schema creation):
-- INSERT INTO users (display_name)
-- VALUES ('Local User')
-- RETURNING id, display_name, created_at;
