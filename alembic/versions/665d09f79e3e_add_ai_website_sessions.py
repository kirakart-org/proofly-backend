
"""baseline existing database"""

from typing import Sequence, Union

from alembic import op

# Revision identifiers
revision: str = "665d09f79e3e"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
