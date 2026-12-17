"""Добавление необязательного поля team_id в tasks

Идентификатор ревизии: 0003
Предыдущая ревизия: 0002
Дата создания: 2026-09-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=True))
    op.create_index("ix_tasks_team_id", "tasks", ["team_id"])


def downgrade() -> None:
    op.drop_index("ix_tasks_team_id", table_name="tasks")
    op.drop_column("tasks", "team_id")
