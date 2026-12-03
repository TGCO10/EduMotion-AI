"""
Add visual style and per-scene render manifest metadata.

Revision ID: 005_visual_pipeline
Revises: 004_knowledge_base
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "005_visual_pipeline"
down_revision: Union[str, None] = "004_knowledge_base"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("render_manifest", sa.JSON(), nullable=True))
    op.add_column("storyboards", sa.Column("visual_style", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("storyboards", "visual_style")
    op.drop_column("projects", "render_manifest")
