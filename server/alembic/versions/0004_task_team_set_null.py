"""Обнуление tasks.team_id при удалении команды

При удалении команды её задачи не удаляются и не блокируют удаление, а
остаются "без команды".

Идентификатор ревизии: 0004
Предыдущая ревизия: 0003
Дата создания: 2026-10-02
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Имя, которое PostgreSQL присвоил безымянному FK из миграции 0003.
FK_NAME = "tasks_team_id_fkey"


def upgrade() -> None:
    op.drop_constraint(FK_NAME, "tasks", type_="foreignkey")
    op.create_foreign_key(FK_NAME, "tasks", "teams", ["team_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint(FK_NAME, "tasks", type_="foreignkey")
    op.create_foreign_key(FK_NAME, "tasks", "teams", ["team_id"], ["id"])
