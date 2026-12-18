"""add row_count to query_runs

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('query_runs', sa.Column('row_count', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('query_runs', 'row_count')
