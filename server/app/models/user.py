from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import DDL, Boolean, DateTime, Enum, ForeignKey, String, event, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.role import Role


class UserStatus(StrEnum):
    """Статус подтверждения регистрации пользователя администратором."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    login: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    status: Mapped[UserStatus] = mapped_column(
        Enum(
            UserStatus,
            name="user_status",
            native_enum=False,
            length=20,
            create_constraint=True,
        ),
        nullable=False,
        default=UserStatus.PENDING,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    role: Mapped["Role"] = relationship(back_populates="users")


# Администратор в системе только один. Частичный уникальный индекс здесь не
# подходит — id роли ADMIN не константа, — поэтому проверку делает триггер.
# Advisory-lock сериализует параллельные транзакции: без него две вставки
# администратора не увидели бы друг друга. Для рабочей БД триггер создаёт
# миграция 0005 (тот же SQL), здесь — для Base.metadata.create_all (тесты).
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

# Два отдельных DDL: asyncpg не выполняет несколько statement за один вызов.
event.listen(User.__table__, "after_create", DDL(SINGLE_ADMIN_FUNCTION_SQL))
event.listen(User.__table__, "after_create", DDL(SINGLE_ADMIN_TRIGGER_SQL))
