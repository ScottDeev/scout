"""run plan and resumable report draft: runs.plan; reports.draft becomes JSON, the rest is filled by verify

Revision ID: f65e413babaf
Revises: 0fbaead1db10
Create Date: 2027-01-02 09:14:53.162523
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'f65e413babaf'
down_revision: str | None = '0fbaead1db10'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column('reports', 'draft',
               existing_type=sa.TEXT(),
               type_=postgresql.JSONB(astext_type=sa.Text()),
               existing_nullable=False,
               postgresql_using="jsonb_build_object('text', draft)")   # Postgres won't cast text to jsonb by itself
    op.alter_column('reports', 'markdown',
               existing_type=sa.TEXT(),
               nullable=True)
    op.alter_column('reports', 'citations',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               nullable=True)
    op.alter_column('reports', 'quality',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               nullable=True)
    op.add_column('runs', sa.Column('plan', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('runs', 'plan')
    op.alter_column('reports', 'quality',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               nullable=False)
    op.alter_column('reports', 'citations',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               nullable=False)
    op.alter_column('reports', 'markdown',
               existing_type=sa.TEXT(),
               nullable=False)
    op.alter_column('reports', 'draft',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               type_=sa.TEXT(),
               existing_nullable=False,
               postgresql_using="draft->>'text'")
