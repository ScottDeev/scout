"""the user's plan review decision: runs.review_decision, kept as the record of what the user approved

Revision ID: 2bcbae96d695
Revises: f65e413babaf
Create Date: 2027-01-02 10:03:56.791314
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '2bcbae96d695'
down_revision: str | None = 'f65e413babaf'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('runs', sa.Column('review_decision', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('runs', 'review_decision')
