# Post-merge compatibility audit

The Phase 1 schema/migration is the database contract. The merged application
code has not yet been reconciled with it. In particular, the existing ORM
`Project`, `User`, and `CloneJob` models still use integer IDs and legacy fields
(`owner`, `name`, `full_name`, `is_cloned`, `clone_in_progress`, and `branch`)
that are not present in the Phase 1 schema. The new schema uses UUID IDs and
`github_connections`, `projects.repo_full_name`, and clone-job `status` values
including `cloning`.

Therefore, migration configuration and folder consolidation are fixed by this
change, but **the existing project/clone API is not yet verified compatible with
this schema**. Do not run the migration against a database containing existing
legacy tables, and do not claim the application is fully database-ready until
ORM models, project/clone services, authentication user creation, and API
schemas are migrated together in a follow-up change.

The GitHub login route is aliased to match the current frontend path, and the
missing FastAPI `status` import is corrected. The frontend still calls
`/api/github/me`, which is not implemented with the current token/session model.
The Docker initialization script creates the `DB_USER` role only for a fresh
PostgreSQL data volume; an existing volume is not retroactively modified.
The frontend clone payload (`repository_id`, `destination`, `folder_name`) also
does not match the backend clone endpoint's current body/query contract. Those
remain API integration issues for a follow-up; do not treat the application as
fully operational until they are reconciled.
