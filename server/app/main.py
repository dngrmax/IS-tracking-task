from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.exceptions import (
    AppError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.logging import configure_logging, get_logger
from app.db.session import engine
from app.endpoints import auth, statistics, tasks, teams, users
from app.websocket import endpoints as websocket_endpoints

logger = get_logger(__name__)

_ERROR_STATUS_CODES: dict[type[AppError], int] = {
    BadRequestError: 400,
    UnauthorizedError: 401,
    ForbiddenError: 403,
    NotFoundError: 404,
    ConflictError: 409,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging()
    logger.info("Запуск приложения")
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    logger.info("Подключение к PostgreSQL успешно")
    yield
    await engine.dispose()
    logger.info("Остановка приложения")


app = FastAPI(
    title="Учёт выполнения задач сотрудниками компании",
    description="Backend информационной системы: регистрация, роли, задачи, WebSocket-уведомления.",
    version="0.1.0",
    lifespan=lifespan,
)


def _error_handler(status_code: int):
    async def handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=status_code, content={"detail": exc.message})

    return handler


for exc_type, status_code in _ERROR_STATUS_CODES.items():
    app.add_exception_handler(exc_type, _error_handler(status_code))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Возвращает безопасные и понятные пользователю сообщения валидации."""
    details: list[dict[str, object]] = []
    for error in exc.errors():
        error_type = str(error.get("type", ""))
        location = [str(item) for item in error.get("loc", ())]
        field_name = location[-1] if location else ""
        if field_name == "email" and error_type == "value_error":
            message = "Введите корректный адрес электронной почты"
        elif error_type == "missing":
            message = "Поле обязательно для заполнения"
        elif error_type in {"value_error", "assertion_error"}:
            context = error.get("ctx") or {}
            original = context.get("error") if isinstance(context, dict) else None
            message = str(original) if isinstance(original, ValueError) else "Некорректное значение поля"
        elif error_type in {"value_error.email", "string_pattern_mismatch"}:
            message = "Введите корректный адрес электронной почты"
        elif (
            error_type in {"datetime_type", "datetime_parsing", "date_from_datetime_parsing"}
            or "datetime" in error_type
        ):
            message = "Введите дату и время в формате ISO 8601 с указанием часового пояса"
        elif error_type == "bool_type":
            message = "Укажите логическое значение"
        elif error_type in {"greater_than_equal", "less_than_equal", "greater_than", "less_than"}:
            message = "Значение находится вне допустимого диапазона"
        else:
            message = "Некорректное значение поля"
        details.append({"loc": location, "msg": message, "type": error_type})
    return JSONResponse(status_code=422, content={"detail": details})


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(teams.router)
app.include_router(tasks.router)
app.include_router(statistics.router)
app.include_router(websocket_endpoints.router)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
