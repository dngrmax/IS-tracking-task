"""В системе только один администратор

Сначала чистка: если администраторов несколько, остаётся один — самый ранний
активный (ORDER BY is_active DESC, id), остальные получают роль WORKER. Затем
триггер trg_users_single_admin запрещает вставку второго администратора и
назначение роли ADMIN при уже существующем.

downgrade удаляет только триггер: пониженные администраторы роль обратно не
получают — чистка необратима.

Идентификатор ревизии: 0005
Предыдущая ревизия: 0004
Дата создания: 2026-10-08
"""

import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger("alembic.runtime.migration")

# Тот же SQL, что в app/models/user.py (миграции не импортируют код приложения).
SINGLE_ADMIN_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION ensure_single_admin() RETURNS trigger AS $$
BEGIN
    IF NEW.role_id = (SELECT id FROM roles WHERE code = 'ADMIN') THEN
        PERFORM pg_advisory_xact_lock(hashtext('users_single_admin'));
        IF EXISTS (SELECT 1 FROM users WHERE role_id = NEW.role_id AND id <> NEW.id) THEN
            RAISE EXCEPTION 'В системе может быть только один администратор'
                USING ERRCODE = 'unique_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""

SINGLE_ADMIN_TRIGGER_SQL = """
CREATE TRIGGER trg_users_single_admin
    BEFORE INSERT OR UPDATE OF role_id ON users
    FOR EACH ROW EXECUTE FUNCTION ensure_single_admin()
"""

# Все администраторы, кроме того, кто остаётся (самый ранний активный).
EXTRA_ADMINS_SQL = """
SELECT u.id, u.login
FROM users u
JOIN roles r ON r.id = u.role_id
WHERE r.code = 'ADMIN'
  AND u.id <> (
      SELECT u2.id
      FROM users u2
      JOIN roles r2 ON r2.id = u2.role_id
      WHERE r2.code = 'ADMIN'
      ORDER BY u2.is_active DESC, u2.id
      LIMIT 1
  )
ORDER BY u.id
"""


def upgrade() -> None:
    if op.get_context().as_sql:
        # При генерации SQL нет соединения: выбираем лишних администраторов в самом запросе.
        op.execute(
            f"WITH extra AS ({EXTRA_ADMINS_SQL}) "
            "UPDATE users SET role_id = (SELECT id FROM roles WHERE code = 'WORKER') "
            "WHERE id IN (SELECT id FROM extra)"
        )
        op.execute(SINGLE_ADMIN_FUNCTION_SQL)
        op.execute(SINGLE_ADMIN_TRIGGER_SQL)
        return

    bind = op.get_bind()
    extra_admins = bind.execute(sa.text(EXTRA_ADMINS_SQL)).all()
    if extra_admins:
        logger.warning(
            "Лишние администраторы понижены до WORKER: %s",
            ", ".join(f"{row.login} (id={row.id})" for row in extra_admins),
        )
        bind.execute(
            sa.text(
                "UPDATE users SET role_id = (SELECT id FROM roles WHERE code = 'WORKER') "
                "WHERE id = ANY(:ids)"
            ),
            {"ids": [row.id for row in extra_admins]},
        )

    op.execute(SINGLE_ADMIN_FUNCTION_SQL)
    op.execute(SINGLE_ADMIN_TRIGGER_SQL)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_users_single_admin ON users")
    op.execute("DROP FUNCTION IF EXISTS ensure_single_admin()")
