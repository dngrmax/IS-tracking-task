from app.models.dto import UserStatus
from app.utils.user_filters import is_pickable_user


def test_is_pickable_user_true_for_active_approved() -> None:
    assert is_pickable_user(True, UserStatus.APPROVED) is True


def test_is_pickable_user_false_for_active_pending() -> None:
    assert is_pickable_user(True, UserStatus.PENDING) is False


def test_is_pickable_user_false_when_inactive() -> None:
    assert is_pickable_user(False, UserStatus.APPROVED) is False


def test_is_pickable_user_false_when_rejected() -> None:
    assert is_pickable_user(True, UserStatus.REJECTED) is False
