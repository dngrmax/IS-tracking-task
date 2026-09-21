from datetime import datetime, timezone

from app.core.session import Session
from app.models.dto import RoleDto, UserDto, UserStatus

USER = UserDto(
    id=1,
    email="admin@example.com",
    login="admin",
    role=RoleDto(id=3, code="ADMIN", name="Администратор"),  # type: ignore[arg-type]
    status=UserStatus.APPROVED,
    is_active=True,
    created_at=datetime.now(timezone.utc),
)


def test_session_starts_unauthenticated() -> None:
    session = Session()
    assert session.is_authenticated is False
    assert session.current_user is None


def test_set_user_emits_logged_in_on_first_login() -> None:
    session = Session()
    received = []
    session.logged_in.connect(received.append)

    session.set_user(USER)

    assert session.is_authenticated is True
    assert session.current_user == USER
    assert received == [USER]


def test_set_user_emits_user_updated_when_already_authenticated() -> None:
    session = Session()
    session.set_user(USER)

    updated = []
    session.user_updated.connect(updated.append)
    session.set_user(USER)

    assert updated == [USER]


def test_clear_emits_logged_out_only_when_authenticated() -> None:
    session = Session()
    logged_out_calls = []
    session.logged_out.connect(lambda: logged_out_calls.append(True))

    session.clear()
    assert logged_out_calls == []

    session.set_user(USER)
    session.clear()
    assert logged_out_calls == [True]
    assert session.is_authenticated is False
