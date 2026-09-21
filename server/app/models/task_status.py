from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TaskStatus(Base):
    """Справочник статусов задач (NEW, IN_PROGRESS, DONE, CANCELLED)."""

    __tablename__ = "task_statuses"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
