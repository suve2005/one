"""Merge engine and selection migration heads."""

from typing import Sequence, Union

from alembic import op

revision: str = "47aa06c51e04"
down_revision: Union[str, Sequence[str], None] = (
    "0006_engine_configuration",
    "0007_selection_timestamps",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
