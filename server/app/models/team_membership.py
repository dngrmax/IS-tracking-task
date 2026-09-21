from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.team import Team
    from app.models.user import User


class TeamMembership(Base):
    """Связующая таблица многие-ко-многим между users и teams.

    Один сотрудник (или администратор) может состоять в нескольких командах —
    это и есть ровно та гибкость, ради которой участие вынесено в отдельную
    таблицу, а не смоделировано как одиночный FK на users (как раньше было
    с manager_id).
    """

    __tablename__ = "team_memberships"
    __table_args__ = (UniqueConstraint("team_id", "user_id", name="uq_team_memberships_team_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    team: Mapped["Team"] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship()
