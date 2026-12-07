# Team Workflow

## 1. Work ownership

Every work package must have one directly responsible owner. Other contributors
may review or advise, but should not modify the same files or database area
without coordinating first.

## 2. Branches and pull requests

- Use a separate branch for each coherent work package.
- Keep pull requests focused and describe the affected areas.
- Do not force-push shared branches.
- Do not reset, clean, rebase, or discard another contributor's work.
- Do not merge until required review and verification are complete.

## 3. Before starting work

1. Read the relevant architecture decisions and workstream boundaries.
2. Check the current branch and working tree.
3. Check `ACTIVE_WORK.md` for overlapping work.
4. Confirm the task's scope, files/areas owned, and acceptance criteria.

## 4. During work

- Keep changes within the assigned package.
- Coordinate before changing shared contracts, migrations, or interfaces.
- Do not silently change another workstream's files.
- Report blockers early with the exact conflict and affected interface.

## 5. Completion

A work package is complete when its acceptance criteria are met and its
verification results are recorded. A PR description must state:

- What changed.
- Which interfaces/files/schema areas changed.
- Tests and commands actually run, with results.
- Known limitations or follow-up work.

## 6. Handoffs

Use `templates/HANDOFF.md` for a real ownership transfer. Routine progress
belongs in the issue/PR and `ACTIVE_WORK.md`, not a new handoff document.
