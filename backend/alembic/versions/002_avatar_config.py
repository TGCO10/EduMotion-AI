"""
Add saved presenter avatar configuration to projects.

Revision ID: 002_avatar_config
Revises: 001_initial
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "002_avatar_config"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("avatar_config", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "avatar_config")
