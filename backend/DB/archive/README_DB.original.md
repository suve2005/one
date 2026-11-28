# AI Engineering Workspace — Phase 1 database handoff

## Scope

This schema supports only Phase 1:

1. A local application user can connect a GitHub account.
2. A selected GitHub repository can be registered with its local clone path.
3. Clone attempts and their outcomes can be tracked.

It intentionally does not include agent, skill, AI-provider, model, or project-configuration tables. Those belong to later phases.

## Tables

- `users`: local application user record.
- `github_connections`: connected GitHub identity and a reference to a credential stored outside PostgreSQL.
- `projects`: selected repository metadata and its local filesystem path.
- `clone_jobs`: clone-attempt status, progress, timestamps, and errors.

## Apply the schema

Run `phase1_schema.sql` against an empty PostgreSQL database using the application database role. The script creates tables, constraints, and indexes in one transaction. It does not drop or overwrite existing objects.

The optional initial-user insert at the bottom of the SQL file is commented out. Uncomment/run it once if a local user record is needed immediately.

## Local connection details

For the current local development database:

- Host: `localhost`
- Port: `5432`
- Database: `ai_engineering_workspace`
- Database role: `workspace_app`
- Password: use the locally configured password; do not put it in this handoff or commit it to Git.

Other developers should configure their own local database credentials. Do not expose the PostgreSQL port to the public internet or share the local password.

## Credential handling

`github_connections.credential_ref` is only a reference to a credential stored in an OS credential store or another approved secret store. Do not store GitHub access tokens in this table, source control, or frontend code.

## Schema management note

This file is the initial Phase 1 schema handoff. When the backend repository's SQLAlchemy/Alembic setup is introduced, the schema should be represented by Alembic migrations and kept consistent with this definition. Avoid maintaining separate, conflicting schema definitions.
