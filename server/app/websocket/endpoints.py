from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.core.dependencies import get_auth_service
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.services.auth_service import AuthService
from app.websocket.manager import connection_manager

router = APIRouter(tags=["websocket"])
logger = get_logger(__name__)


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    """WebSocket-эндпоинт для событий в реальном времени.

    Авторизация выполняется той же session cookie с JWT, что и HTTP API —
    токен не передаётся в query string. Если cookie отсутствует или токен
    недействителен, соединение закрывается до accept().
    """
    token = websocket.cookies.get(settings.cookie_name)
    if not token:
        await websocket.close(code=4401, reason="Не авторизован")
        return

    try:
        user = await auth_service.get_current_user(token)
    except AppError:
        await websocket.close(code=4401, reason="Не авторизован")
        return

    await connection_manager.connect(user.id, websocket)
    try:
        while True:
            # Клиент не обязан ничего отправлять — сервер только рассылает события.
            # receive_text() нужен, чтобы вовремя обнаружить разрыв соединения.
            await websocket.receive_text()
    except WebSocketDisconnect:
        await connection_manager.disconnect(user.id, websocket)
    except Exception:
        logger.exception("Ошибка WebSocket-соединения user_id=%s", user.id)
        await connection_manager.disconnect(user.id, websocket)
