"""add phone and job_title to users

Revision ID: a1b2c3d4e5f6
Revises: 5808a91b80f8
Create Date: 2026-07-10 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = '5808a91b80f8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column(
        'phone',
        sa.String(20),
        nullable=True,
        comment='Phone number in international format',
    ))
    op.add_column('users', sa.Column(
        'job_title',
        sa.String(100),
        nullable=True,
        comment='User job title',
    ))


def downgrade() -> None:
    op.drop_column('users', 'job_title')
    op.drop_column('users', 'phone')