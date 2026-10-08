from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.team_membership import TeamMembership
    from app.models.user import User


class Team(Base):
    """Команда сотрудников. У каждой команды ровно один тимлид (team_lead_id),

    который автоматически входит в её состав (см. members).
    """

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
        """Участники команды: тимлид (первым) + записи team_memberships.

        Тимлид автоматически считается участником своей команды — строки в
        team_memberships для него не создаётся, иначе при смене тимлида
        пришлось бы синхронизировать членство.
        """
        others = [m.user for m in self.memberships if m.user_id != self.team_lead_id]
        return [self.team_lead, *others]
