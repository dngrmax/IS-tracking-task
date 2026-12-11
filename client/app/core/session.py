from PySide6.QtCore import QObject, Signal

from app.models.dto import UserDto


class Session(QObject):
    """Состояние текущей сессии пользователя внутри приложения.

    Сама по себе ничего не проверяет и не хранит JWT — только текущего
    UserDto, полученного от сервера (после login или GET /auth/me), и
    оповещает остальной UI через сигналы, когда это состояние меняется.
    """

    logged_in = Signal(object)  # UserDto
    logged_out = Signal()
    user_updated = Signal(object)  # UserDto
    unauthorized = Signal(object, str, str, int)  # session, path, cookie, generation

    def __init__(self) -> None:
        super().__init__()
        self._current_user: UserDto | None = None

    @property
    def current_user(self) -> UserDto | None:
        return self._current_user

    @property
    def is_authenticated(self) -> bool:
        return self._current_user is not None

    def set_user(self, user: UserDto) -> None:
        became_authenticated = not self.is_authenticated
        self._current_user = user
        if became_authenticated:
            self.logged_in.emit(user)
        else:
            self.user_updated.emit(user)

    def clear(self) -> None:
        if self._current_user is None:
            return
        self._current_user = None
        self.logged_out.emit()

    def notify_unauthorized(self, path: str, cookie: str, generation: int) -> None:
        self.unauthorized.emit(self, path, cookie, generation)
