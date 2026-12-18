"""create query tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18 14:03:39.176328

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Adds the persisted query runs, their attempts and the approval decisions, and an audit_logs.meta column.
    Like 0001 it grants nothing to querypilot_reader: the read-only role must never see any of this.
    """
    op.create_table('query_runs',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('run_id', sa.Text(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('question', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('finding', sa.Text(), nullable=True),
    sa.Column('chart_spec', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('no_chart_reason', sa.Text(), nullable=True),
    sa.Column('columns', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('rows', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('execution_ms', sa.Integer(), nullable=True),
    sa.Column('error', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('trail', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('sensitive_columns', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('cost_estimate', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('saved_state', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('running', 'success', 'retried', 'awaiting_approval', 'rejected', 'blocked', 'failed', 'timed_out', 'no_rows', 'cancelled')", name=op.f('ck_query_runs_status_valid')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_query_runs_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_query_runs')),
    sa.UniqueConstraint('run_id', name=op.f('uq_query_runs_run_id'))
    )
    op.create_index('ix_query_runs_created_at', 'query_runs', [sa.literal_column('created_at DESC')], unique=False)
    op.create_index('ix_query_runs_status', 'query_runs', ['status'], unique=False)
    op.create_index('ix_query_runs_user_id', 'query_runs', ['user_id'], unique=False)
    op.create_table('query_approvals',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('query_run_id', sa.Integer(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('estimate', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('requested_by_id', sa.Integer(), nullable=False),
    sa.Column('decided_by_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('rejection_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name=op.f('ck_query_approvals_status_valid')),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], name=op.f('fk_query_approvals_decided_by_id_users')),
    sa.ForeignKeyConstraint(['query_run_id'], ['query_runs.id'], name=op.f('fk_query_approvals_query_run_id_query_runs')),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_query_approvals_requested_by_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_query_approvals')),
    sa.UniqueConstraint('query_run_id', name=op.f('uq_query_approvals_query_run_id'))
    )
    op.create_index('ix_query_approvals_decided_by_id', 'query_approvals', ['decided_by_id'], unique=False)
    op.create_index('ix_query_approvals_requested_by_id', 'query_approvals', ['requested_by_id'], unique=False)
    op.create_index('ix_query_approvals_status', 'query_approvals', ['status'], unique=False)
    op.create_table('query_attempts',
    sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('query_run_id', sa.Integer(), nullable=False),
    sa.Column('attempt_number', sa.Integer(), nullable=False),
    sa.Column('sql', sa.Text(), nullable=False),
    sa.Column('rewritten_sql', sa.Text(), nullable=True),
    sa.Column('validation_errors', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('execution_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['query_run_id'], ['query_runs.id'], name=op.f('fk_query_attempts_query_run_id_query_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_query_attempts')),
    sa.UniqueConstraint('query_run_id', 'attempt_number', name='uq_query_attempts_query_run_id_attempt_number')
    )
    op.add_column('audit_logs', sa.Column('meta', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    """Downgrade schema (drops the query tables and their data)."""
    op.drop_column('audit_logs', 'meta')
    op.drop_table('query_attempts')
    op.drop_index('ix_query_approvals_status', table_name='query_approvals')
    op.drop_index('ix_query_approvals_requested_by_id', table_name='query_approvals')
    op.drop_index('ix_query_approvals_decided_by_id', table_name='query_approvals')
    op.drop_table('query_approvals')
    op.drop_index('ix_query_runs_user_id', table_name='query_runs')
    op.drop_index('ix_query_runs_status', table_name='query_runs')
    op.drop_index('ix_query_runs_created_at', table_name='query_runs')
    op.drop_table('query_runs')
