"""
Add metadata columns used by uploaded character images.

Revision ID: 003_character_images
Revises: 002_avatar_config
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "003_character_images"
down_revision: Union[str, None] = "002_avatar_config"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("project_assets", sa.Column("display_name", sa.String(length=500), nullable=True))
    op.add_column("project_assets", sa.Column("metadata", sa.JSON(), nullable=True))
    op.create_index("ix_project_assets_asset_type", "project_assets", ["asset_type"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_project_assets_asset_type", table_name="project_assets")
    op.drop_column("project_assets", "metadata")
    op.drop_column("project_assets", "display_name")
