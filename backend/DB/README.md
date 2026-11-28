# Database (Phase 1)

This directory contains database handoff material and SQL reference files.
The active migration history is **`backend/alembic/`**; do not maintain a second
Alembic directory or run the SQL reference file manually alongside migrations.

## Phase 1 schema

`phase1_schema.sql` is the reviewed PostgreSQL schema reference for:

- `users`
- `github_connections`
- `projects`
- `clone_jobs`

The equivalent migration is `backend/alembic/versions/0001_phase1_initial_schema.py`.
For a new empty database, apply it through Alembic after configuring the root
`.env` with `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD`.

Local defaults from the handoff: host `localhost`, port `5432`, database
`ai_engineering_workspace`, and application role `workspace_app`. Keep the
password only in the local `.env` file. Docker Compose creates the application
role on first initialization using `backend/DB/init/01-create-app-user.sh`.

From the repository root:

```powershell
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini current
```

Do not run `phase1_schema.sql` as well as the migration; they create the same
objects. `archive/20240101_initial.legacy.py` is retained only as historical
reference and is not an active migration. Docker init scripts run only when the
PostgreSQL data volume is first created; an existing volume needs the app role
created manually if it does not already exist.

## Credential handling

`github_connections.credential_ref` is a reference to a credential stored in an
OS credential store or another approved secret store. Never store GitHub access
tokens in PostgreSQL, source control, or frontend code.
