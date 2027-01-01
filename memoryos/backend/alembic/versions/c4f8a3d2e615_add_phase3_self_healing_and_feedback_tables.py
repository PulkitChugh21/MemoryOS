"""add_phase3_self_healing_and_feedback_tables

Revision ID: c4f8a3d2e615
Revises: b3e7f2a1c504
Create Date: 2027-01-01 20:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'c4f8a3d2e615'
down_revision: Union[str, None] = 'b3e7f2a1c504'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- memory_conflicts table (Phase 3 Self-Healing Engine) ---
    op.create_table(
        'memory_conflicts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'project_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('projects.id', ondelete='CASCADE'),
            nullable=False,
            index=True,
        ),
        sa.Column('conflict_type', sa.String(50), nullable=False, server_default='contradiction'),
        sa.Column(
            'fact_a_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('memory_facts.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column(
            'fact_b_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('memory_facts.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('resolution', sa.Text(), nullable=True),
        sa.Column('status', sa.String(30), nullable=False, server_default='unresolved'),
        sa.Column(
            'detected_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_conflicts_project_status', 'memory_conflicts', ['project_id', 'status'])

    # --- feedback table (Phase 3 Feedback & Issue Reporting MVP) ---
    op.create_table(
        'feedback',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'user_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='SET NULL'),
            nullable=True,
            index=True,
        ),
        sa.Column(
            'project_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('projects.id', ondelete='SET NULL'),
            nullable=True,
            index=True,
        ),
        sa.Column('project_name', sa.String(255), nullable=True),
        sa.Column('email', sa.String(255), nullable=False, index=True),
        sa.Column('feedback_type', sa.String(60), nullable=False),
        sa.Column('subject', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('source_page', sa.String(60), nullable=False),
        sa.Column('status', sa.String(30), nullable=False, server_default='New'),
        sa.Column('notification_status', sa.String(30), nullable=False, server_default='Pending'),
        sa.Column('notification_error', sa.String(500), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
    )
    op.create_index('ix_feedback_user_created', 'feedback', ['user_id', 'created_at'])
    op.create_index('ix_feedback_status_notif', 'feedback', ['status', 'notification_status'])

    # Enable RLS on Supabase PostgreSQL with default-deny so public anon/PostgREST
    # clients cannot read or modify other users' feedback rows.
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute('ALTER TABLE feedback ENABLE ROW LEVEL SECURITY;')


def downgrade() -> None:
    op.drop_index('ix_feedback_status_notif', table_name='feedback')
    op.drop_index('ix_feedback_user_created', table_name='feedback')
    op.drop_table('feedback')

    op.drop_index('ix_conflicts_project_status', table_name='memory_conflicts')
    op.drop_table('memory_conflicts')
