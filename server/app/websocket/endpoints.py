import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.dependencies import get_auth_service, get_connection_manager
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.security import decode_access_token
from app.db.session import get_db_session
from app.websocket.manager import ConnectionManager

router = APIRouter(tags=["websocket"])
logger = get_logger(__name__)


async def _close_when_token_expires(websocket: WebSocket, expires_at: datetime) -> None:
    """Закрывает сокет после истечения использованного для него JWT."""
    delay = max(0.0, (expires_at - datetime.now(timezone.utc)).total_seconds())
    await asyncio.sleep(delay)
    try:
        await websocket.close(code=4401, reason="Сеанс истёк")
    except Exception:
        logger.debug("WebSocket уже закрыт к моменту истечения токена")


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    db: AsyncSession = Depends(get_db_session),
    manager: ConnectionManager = Depends(get_connection_manager),
) -> None:
    """WebSocket-эндпоинт для событий в реальном времени.

    Авторизация выполняется той же session cookie с JWT, что и HTTP API —
    токен не передаётся в query string. Если cookie отсутствует или токен
    недействителен, соединение закрывается до accept().
    """
    token = websocket.cookies.get(settings.cookie_name)
    if not token:
        await db.close()
        await websocket.close(code=4401, reason="Не авторизован")
        return

    token_expires_at: datetime
    try:
        # AuthService проверяет учётную запись и её статус. Здесь токен также
        # декодируется, чтобы сохранить проверенное время exp для таймера
        # длительности соединения после accept().
        token_expires_at = decode_access_token(token).exp
        user = await get_auth_service(db, manager).get_current_user(token)
        user_id = user.id
    except AppError:
        await websocket.close(code=4401, reason="Не авторизован")
        return
    finally:
        # Авторизация завершена: долгоживущий сокет не должен занимать
        # соединение PostgreSQL. Финализатор зависимости закроет сессию
        # повторно; AsyncSession.close() допускает повторный вызов.
        await db.close()

    await manager.connect(user_id, websocket)
    expiry_task = asyncio.create_task(
        _close_when_token_expires(websocket, token_expires_at),
        name=f"ws-expiry-{user_id}",
    )
    try:
        while True:
            # Клиент не обязан ничего отправлять — сервер только рассылает события.
            # receive_text() нужен, чтобы вовремя обнаружить разрыв соединения.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Ошибка WebSocket-соединения user_id=%s", user_id)
    finally:
        expiry_task.cancel()
        try:
            await expiry_task
        except asyncio.CancelledError:
            pass
        await manager.disconnect(user_id, websocket)
