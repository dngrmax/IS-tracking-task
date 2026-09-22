from fastapi import APIRouter, Depends, status

from app.core.dependencies import get_current_user, get_task_service, require_roles
from app.models.enums import RoleCode, TaskStatusCode
from app.models.task import Task
from app.models.user import User
from app.schemas.task import TaskCreate, TaskRead, TaskUpdate
from app.services.task_service import TaskService

router = APIRouter(prefix="/tasks", tags=["tasks"])

can_manage_tasks = require_roles(RoleCode.TEAM_LEAD, RoleCode.ADMIN)


@router.post(
    "",
    response_model=TaskRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(can_manage_tasks)],
)
async def create_task(
    data: TaskCreate,
    current_user: User = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> Task:
    return await task_service.create_task(current_user, data)


@router.get("", response_model=list[TaskRead])
async def list_tasks(
    status_filter: TaskStatusCode | None = None,
    team_id: int | None = None,
    current_user: User = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> list[Task]:
    return await task_service.list_tasks(current_user, status_code=status_filter, team_id=team_id)


@router.get("/{task_id}", response_model=TaskRead)
async def get_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> Task:
    return await task_service.get_task(current_user, task_id)


@router.patch("/{task_id}", response_model=TaskRead)
async def update_task(
    task_id: int,
    data: TaskUpdate,
    current_user: User = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> Task:
    return await task_service.update_task(current_user, task_id, data)


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(can_manage_tasks)],
)
async def delete_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    task_service: TaskService = Depends(get_task_service),
) -> None:
    await task_service.delete_task(current_user, task_id)
