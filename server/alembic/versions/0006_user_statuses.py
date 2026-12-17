"""Перенос статусов регистрации в справочник с сохранением учётных записей."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    statuses = op.create_table(
        "user_statuses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
        sa.Column("name", sa.String(50), nullable=False),
    )
    op.bulk_insert(statuses, [
        {"code": "PENDING", "name": "Ожидает подтверждения"},
        {"code": "APPROVED", "name": "Подтверждена"},
        {"code": "REJECTED", "name": "Отклонена"},
    ])
    op.add_column("users", sa.Column("status_id", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE users AS u SET status_id = s.id
        FROM user_statuses AS s WHERE s.code = u.status
    """)
    # SET NOT NULL прервёт транзакцию, если для старого кода не нашлось статуса.
    op.alter_column("users", "status_id", nullable=False, server_default="1")
    op.create_foreign_key("fk_users_status_id", "users", "user_statuses", ["status_id"], ["id"])
    op.drop_constraint("ck_users_status", "users", type_="check")
    op.drop_column("users", "status")


def downgrade() -> None:
    op.add_column("users", sa.Column("status", sa.String(20), nullable=True))
    op.execute("""
        UPDATE users AS u SET status = s.code
        FROM user_statuses AS s WHERE s.id = u.status_id
    """)
    op.alter_column("users", "status", nullable=False, server_default="PENDING")
    op.create_check_constraint(
        "ck_users_status", "users", "status IN ('PENDING', 'APPROVED', 'REJECTED')"
    )
    op.drop_constraint("fk_users_status_id", "users", type_="foreignkey")
    op.drop_column("users", "status_id")
    op.drop_table("user_statuses")
