from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.team_membership import TeamMembership
    from app.models.user import User


class Team(Base):
    """Команда сотрудников. У каждой команды ровно один тимлид (team_lead_id)."""

    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    team_lead_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    team_lead: Mapped["User"] = relationship()
    memberships: Mapped[list["TeamMembership"]] = relationship(
        back_populates="team", cascade="all, delete-orphan"
    )

    @property
    def members(self) -> list["User"]:
        """Участники команды (через team_memberships) — удобный доступ для схем ответа."""
        return [membership.user for membership in self.memberships]
