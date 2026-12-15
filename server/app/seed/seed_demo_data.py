"""Большой демонстрационный сид тестовых данных для ручной проверки статистики.

В отличие от seed_admin.py (создаёт ровно одного администратора), этот скрипт
насыщает базу пользователями, командами и задачами, специально подобранными
так, чтобы задеть граничные случаи агрегатной статистики
(StatisticsRepository.aggregate / StatisticsService._row_to_summary) и
клиентского TaskStatusBar:

- пустая выборка (total=0 → "н/д" на статус-баре, avg/on_time = None);
- ровные 0% и 100% (completion_rate, overdue_rate);
- периодическая дробь (1/3 → 33.3%) и .5-округление в клиентском баре, где
  round() — банковское (round-half-even), поэтому 12.5% округляется в 12,
  а 37.5% — в 38 (обе доли у одного и того же пользователя, см. round_half_even);
- точное равенство completed_at == due_date (засчитывается как "в срок",
  условие в репозитории — completed_at <= due_date) и опоздание ровно на
  1 секунду (уже не в срок);
- отменённая задача с просроченным due_date — не считается просроченной,
  т.к. overdue учитывает только is_final=False (см. StatisticsRepository);
- задачи без due_date — не влияют ни на overdue, ни на on_time_completion_rate
  (due_with_deadline=0 → None, а не 0.0 — это разные состояния UI);
- границы длины логина (3 и 50 символов, см. RegisterRequest) и названия
  задачи (1 и 200 символов, см. TaskCreate);
- границы периодов WEEK/MONTH в StatisticsService._resolve_period — задача,
  созданная ровно в начало периода (включается, фильтр ">="), и задача на
  1 микросекунду раньше (исключается);
- команда без единого участника, кроме тимлида (get_team_users_statistics
  возвращает [] при пустом member_ids, но get_team_statistics — не пустая
  сводка, т.к. сам тимлид входит в assignee_ids).

Все логины/e-mail и названия команд выводятся из констант _PREFIX/_TEAM_LABEL
(маска) ниже — чтобы не пересекаться с реальными данными или засеять второй,
независимый набор демо-данных параллельно с первым, достаточно поменять
_PREFIX в одном месте. Идемпотентность держится на команде-маркере
_MARKER_TEAM: если она уже существует, скрипт ничего не делает (как и
seed_admin.py, повторный запуск безопасен), а при смене _PREFIX маркер
меняется вместе с ним, и повторный запуск с новым префиксом создаёт новый
независимый набор, не трогая старый.

Администратор в системе только один: демо-администратор создаётся, только
если в базе его ещё нет, иначе для входа используется существующий.

Запуск: python -m app.seed.seed_demo_data
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone

from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password
from app.db.session import async_session_factory
from app.models.enums import RoleCode, TaskStatusCode, UserStatusCode
from app.models.role import Role
from app.models.task import Task
from app.models.task_status import TaskStatus
from app.models.team import Team
from app.models.team_membership import TeamMembership
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.repositories.task_status_repository import TaskStatusRepository
from app.repositories.team_repository import TeamRepository
from app.repositories.user_repository import UserRepository
from app.repositories.user_status_repository import UserStatusRepository

logger = get_logger(__name__)

# Маска: единственное место, которое нужно поменять, чтобы засеять данные под
# другим неймспейсом логинов/e-mail/команд (например, чтобы не пересекаться с
# реальными пользователями или держать параллельно несколько независимых
# демо-наборов).
_PREFIX = "design"
_EMAIL_DOMAIN = f"{_PREFIX}.local"
_TEAM_LABEL = _PREFIX.upper()

_BOUNDARY_TEAM_NAME = "Alpha"
_LONELY_TEAM_NAME = "Lonely"
_VOLUME_TEAM_NAME = "Volume"

_DEMO_PASSWORD = "QaDemo12345!"

_TASK_TITLE_POOL = [
    "Обновить документацию",
    "Исправить баг в модуле авторизации",
    "Провести код-ревью",
    "Подготовить отчёт для заказчика",
    "Настроить CI-пайплайн",
    "Оптимизировать запрос к БД",
    "Написать тесты на граничные случаи",
    "Согласовать макет интерфейса",
    "Развернуть новую версию на стенде",
    "Разобрать очередь входящих багов",
]


def _login(suffix: str) -> str:
    """Логин синтетического пользователя под текущей маской (_PREFIX)."""
    return f"{_PREFIX}_{suffix}"


def _team_name(name: str) -> str:
    """Название демо-команды под текущей маской (_TEAM_LABEL)."""
    return f"{_TEAM_LABEL} · {name}"


_MARKER_TEAM = _team_name(_BOUNDARY_TEAM_NAME)


async def seed_demo_data() -> None:
    async with async_session_factory() as db:
        teams_repo = TeamRepository(db)
        if await teams_repo.get_by_name(_MARKER_TEAM) is not None:
            logger.info("Демо-данные уже засеяны (найдена команда %r), пропускаем", _MARKER_TEAM)
            return

        roles = RoleRepository(db)
        statuses = TaskStatusRepository(db)

        worker_role = await roles.get_by_code(RoleCode.WORKER)
        lead_role = await roles.get_by_code(RoleCode.TEAM_LEAD)
        admin_role = await roles.get_by_code(RoleCode.ADMIN)
        if worker_role is None or lead_role is None or admin_role is None:
            raise RuntimeError(
                "Роли не найдены в базе данных. Убедитесь, что миграции Alembic применены."
            )

        status_by_code: dict[TaskStatusCode, TaskStatus] = {}
        for code in TaskStatusCode:
            status = await statuses.get_by_code(code)
            if status is None:
                raise RuntimeError(
                    "Справочник статусов задач пуст. Убедитесь, что миграции Alembic применены."
                )
            status_by_code[code] = status

        now = datetime.now(timezone.utc)
        password_hash = hash_password(_DEMO_PASSWORD)
        rng = random.Random(1337)
        title_cycle = iter(_cycle(_TASK_TITLE_POOL, rng))

        registration_statuses = {
            code: await UserStatusRepository(db).get_by_code(code) for code in UserStatusCode
        }

        def make_user(
            login: str,
            role: Role,
            *,
            status: UserStatusCode = UserStatusCode.APPROVED,
            is_active: bool = True,
        ) -> User:
            user = User(
                email=f"{login}@{_EMAIL_DOMAIN}",
                login=login,
                password_hash=password_hash,
                role_id=role.id,
                registration_status=registration_statuses[status],
                is_active=is_active,
            )
            db.add(user)
            return user

        def make_task(
            title: str,
            *,
            creator: User,
            assignee: User,
            status_code: TaskStatusCode,
            team: Team | None,
            created_at: datetime,
            due_date: datetime | None = None,
            completed_at: datetime | None = None,
        ) -> Task:
            task = Task(
                title=title,
                creator_id=creator.id,
                assignee_id=assignee.id,
                status_id=status_by_code[status_code].id,
                team_id=team.id if team is not None else None,
                created_at=created_at,
                due_date=due_date,
                completed_at=completed_at,
            )
            db.add(task)
            return task

        # --- Пользователи -----------------------------------------------------
        # Администратор в системе только один (триггер БД): если он уже есть
        # (например, из seed_admin.py), демо-администратор не создаётся.
        users_repo = UserRepository(db)
        admin_ids = await users_repo.list_ids_by_role_code(RoleCode.ADMIN)
        if admin_ids:
            existing_admin = await users_repo.get_by_id(admin_ids[0])
            admin_login = existing_admin.login if existing_admin is not None else "?"
            admin_password_hint = "(пароль администратора)"
        else:
            admin_login = _login("admin")
            admin_password_hint = _DEMO_PASSWORD
            make_user(admin_login, admin_role)

        lead_alpha = make_user(_login("lead_alpha"), lead_role)
        lead_lonely = make_user(_login("lead_lonely"), lead_role)
        lead_volume = make_user(_login("lead_volume"), lead_role)

        worker_zero = make_user(_login("zero"), worker_role)
        worker_all_done = make_user(_login("all_done"), worker_role)
        worker_all_overdue = make_user(_login("all_overdue"), worker_role)
        worker_half_half = make_user(_login("half_half"), worker_role)
        worker_third = make_user(_login("third"), worker_role)
        worker_round_half_even = make_user(_login("round_half_even"), worker_role)
        worker_on_time_exact = make_user(_login("on_time_exact"), worker_role)
        worker_late_by_second = make_user(_login("late_by_second"), worker_role)
        worker_cancelled_past_due = make_user(_login("cancelled_past_due"), worker_role)
        worker_no_due_date = make_user(_login("no_due_date"), worker_role)
        worker_long_title = make_user(_login("long_title"), worker_role)
        worker_inactive = make_user(_login("inactive"), worker_role, is_active=False)
        make_user(_login("pending"), worker_role, status=UserStatusCode.PENDING)
        make_user(_login("rejected"), worker_role, status=UserStatusCode.REJECTED)

        # Логин ровно на границах RegisterRequest.login_must_be_reasonable (3..50).
        # login_min не идёт через _login() — с длинным _PREFIX 3-символьный логин
        # через "{_PREFIX}_..." недостижим. Но и фиксированный литерал вроде "abc"
        # не годится: он не зависит от маски и сталкивается по уникальности при
        # повторном сиде под другим _PREFIX (см. отчёт об ошибке — duplicate key
        # "abc"). Поэтому берём первые 3 символа самого префикса — это и держит
        # ровно границу длины 3, и меняется вместе с маской, как и всё остальное.
        login_min = _PREFIX[:3].ljust(3, "0")
        login_base = _login("login_")
        assert len(login_base) < 50
        login_max = login_base + "9" * (50 - len(login_base))
        assert len(login_min) == 3
        assert len(login_max) == 50
        worker_login_min = make_user(login_min, worker_role)
        worker_login_max = make_user(login_max, worker_role)

        volume_workers = [make_user(_login(f"vol_{i:02d}"), worker_role) for i in range(1, 7)]

        await db.flush()

        # --- Команды ------------------------------------------------------------
        alpha = Team(name=_MARKER_TEAM, team_lead_id=lead_alpha.id)
        lonely = Team(name=_team_name(_LONELY_TEAM_NAME), team_lead_id=lead_lonely.id)
        volume = Team(name=_team_name(_VOLUME_TEAM_NAME), team_lead_id=lead_volume.id)
        db.add_all([alpha, lonely, volume])
        await db.flush()

        alpha_members = [
            worker_zero,
            worker_all_done,
            worker_all_overdue,
            worker_half_half,
            worker_third,
            worker_round_half_even,
            worker_on_time_exact,
            worker_late_by_second,
            worker_cancelled_past_due,
            worker_no_due_date,
            worker_long_title,
            worker_inactive,
            worker_login_min,
            worker_login_max,
        ]
        for member in alpha_members:
            db.add(TeamMembership(team_id=alpha.id, user_id=member.id))
        # "Lonely"-команда намеренно без единого TeamMembership — граница
        # get_team_users_statistics: member_ids=[] → результат [], но
        # get_team_statistics не пустая, т.к. сам тимлид входит в assignee_ids.
        for member in volume_workers:
            db.add(TeamMembership(team_id=volume.id, user_id=member.id))
        await db.flush()

        # --- Граничные задачи (по одной "истории" на пользователя) --------------

        # worker_zero: 0 задач — total=0 → "н/д" на статус-баре, avg/on_time = None.

        # worker_all_done: всё выполнено вовремя → completion_rate=100.0, overdue_rate=0.0.
        for n in range(4):
            due = now - timedelta(days=10 - n)
            make_task(
                f"{next(title_cycle)} #{n + 1}",
                creator=lead_alpha,
                assignee=worker_all_done,
                status_code=TaskStatusCode.DONE,
                team=alpha,
                created_at=due - timedelta(days=5),
                due_date=due,
                completed_at=due - timedelta(hours=1),
            )

        # worker_all_overdue: ничего не выполнено, все просрочены → completion_rate=0.0, overdue_rate=100.0.
        for n in range(3):
            due = now - timedelta(days=3 + n)
            make_task(
                f"{next(title_cycle)} #{n + 1}",
                creator=lead_alpha,
                assignee=worker_all_overdue,
                status_code=TaskStatusCode.IN_PROGRESS if n % 2 else TaskStatusCode.NEW,
                team=alpha,
                created_at=due - timedelta(days=10),
                due_date=due,
            )

        # worker_half_half: ровно 50%/50%, neutral-сегмент нулевой ширины.
        for n in range(2):
            due = now - timedelta(days=4 + n)
            make_task(
                f"{next(title_cycle)} (выполнено) #{n + 1}",
                creator=lead_alpha,
                assignee=worker_half_half,
                status_code=TaskStatusCode.DONE,
                team=alpha,
                created_at=due - timedelta(days=6),
                due_date=due,
                completed_at=due - timedelta(hours=2),
            )
        for n in range(2):
            due = now - timedelta(days=1 + n)
            make_task(
                f"{next(title_cycle)} (просрочено) #{n + 1}",
                creator=lead_alpha,
                assignee=worker_half_half,
                status_code=TaskStatusCode.NEW,
                team=alpha,
                created_at=due - timedelta(days=6),
                due_date=due,
            )

        # worker_third: 1 из 3 выполнено → 33.3% (периодическая дробь, а не круглое число).
        make_task(
            f"{next(title_cycle)} (выполнено)",
            creator=lead_alpha,
            assignee=worker_third,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=now - timedelta(days=7),
            due_date=now - timedelta(days=2),
            completed_at=now - timedelta(days=3),
        )
        for n in range(2):
            make_task(
                f"{next(title_cycle)} (в работе) #{n + 1}",
                creator=lead_alpha,
                assignee=worker_third,
                status_code=TaskStatusCode.NEW,
                team=alpha,
                created_at=now - timedelta(days=1),
                due_date=now + timedelta(days=14 + n),
            )

        # worker_round_half_even: 1/8 выполнено (12.5%) + 3/8 просрочено (37.5%) —
        # клиентский round() банковский, поэтому 12.5% → 12, а 37.5% → 38.
        make_task(
            "Граница округления: выполнено 1 из 8",
            creator=lead_alpha,
            assignee=worker_round_half_even,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=now - timedelta(days=10),
            due_date=now - timedelta(days=5),
            completed_at=now - timedelta(days=6),
        )
        for n in range(3):
            due = now - timedelta(days=1 + n)
            make_task(
                f"Граница округления: просрочено #{n + 1}",
                creator=lead_alpha,
                assignee=worker_round_half_even,
                status_code=TaskStatusCode.IN_PROGRESS,
                team=alpha,
                created_at=due - timedelta(days=8),
                due_date=due,
            )
        for n in range(4):
            make_task(
                f"Граница округления: в очереди #{n + 1}",
                creator=lead_alpha,
                assignee=worker_round_half_even,
                status_code=TaskStatusCode.NEW,
                team=alpha,
                created_at=now - timedelta(hours=n + 1),
                due_date=now + timedelta(days=20 + n),
            )

        # worker_on_time_exact: completed_at == due_date ровно — включается в
        # "вовремя" (условие в репозитории нестрогое: completed_at <= due_date).
        exact_due = now - timedelta(days=5)
        make_task(
            "Завершено точно в дедлайн",
            creator=lead_alpha,
            assignee=worker_on_time_exact,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=exact_due - timedelta(days=3),
            due_date=exact_due,
            completed_at=exact_due,
        )

        # worker_late_by_second: completed_at = due_date + 1 секунда — уже не "вовремя".
        late_due = now - timedelta(days=5)
        make_task(
            "Завершено на секунду позже дедлайна",
            creator=lead_alpha,
            assignee=worker_late_by_second,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=late_due - timedelta(days=3),
            due_date=late_due,
            completed_at=late_due + timedelta(seconds=1),
        )

        # worker_cancelled_past_due: отменённые задачи с due_date в прошлом — не
        # overdue, т.к. overdue считает только is_final=False (см. StatisticsRepository.aggregate).
        for n in range(2):
            make_task(
                f"Отменено, дедлайн уже прошёл #{n + 1}",
                creator=lead_alpha,
                assignee=worker_cancelled_past_due,
                status_code=TaskStatusCode.CANCELLED,
                team=alpha,
                created_at=now - timedelta(days=20 + n),
                due_date=now - timedelta(days=10 + n),
            )

        # worker_no_due_date: due_date=None — не участвует ни в overdue, ни в
        # on_time_completion_rate (due_with_deadline=0 → None, а не 0.0).
        make_task(
            "Выполнено без дедлайна",
            creator=lead_alpha,
            assignee=worker_no_due_date,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=now - timedelta(days=6),
            completed_at=now - timedelta(days=1),
        )
        make_task(
            "В работе без дедлайна",
            creator=lead_alpha,
            assignee=worker_no_due_date,
            status_code=TaskStatusCode.IN_PROGRESS,
            team=alpha,
            created_at=now - timedelta(days=4),
        )
        make_task(
            "Новая без дедлайна",
            creator=lead_alpha,
            assignee=worker_no_due_date,
            status_code=TaskStatusCode.NEW,
            team=alpha,
            created_at=now - timedelta(hours=6),
        )

        # worker_long_title: название ровно на границах TaskCreate.title (1 и 200 символов).
        title_200 = ("Название задачи ровно на границе допустимой длины в двести символов. " * 3)[:200]
        assert len(title_200) == 200
        make_task(
            title_200,
            creator=lead_alpha,
            assignee=worker_long_title,
            status_code=TaskStatusCode.NEW,
            team=alpha,
            created_at=now - timedelta(days=1),
            due_date=now + timedelta(days=10),
        )
        make_task(
            "Я",
            creator=lead_alpha,
            assignee=worker_long_title,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=now - timedelta(days=3),
            due_date=now - timedelta(days=1),
            completed_at=now - timedelta(days=2),
        )

        # worker_inactive: отключённый (is_active=False), но с историей —
        # статистика по отключённым пользователям всё равно должна считаться.
        make_task(
            "Задача отключённого пользователя (выполнена)",
            creator=lead_alpha,
            assignee=worker_inactive,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=now - timedelta(days=15),
            due_date=now - timedelta(days=10),
            completed_at=now - timedelta(days=11),
        )
        make_task(
            "Задача отключённого пользователя (просрочена)",
            creator=lead_alpha,
            assignee=worker_inactive,
            status_code=TaskStatusCode.IN_PROGRESS,
            team=alpha,
            created_at=now - timedelta(days=15),
            due_date=now - timedelta(days=2),
        )

        # worker_login_min / worker_login_max: по одной простой задаче, чтобы
        # аккаунт был не пустым при проверке UI с граничной длиной логина.
        make_task(
            "Простая задача (граница логина: минимум)",
            creator=lead_alpha,
            assignee=worker_login_min,
            status_code=TaskStatusCode.NEW,
            team=alpha,
            created_at=now - timedelta(days=1),
            due_date=now + timedelta(days=5),
        )
        make_task(
            "Простая задача (граница логина: максимум)",
            creator=lead_alpha,
            assignee=worker_login_max,
            status_code=TaskStatusCode.NEW,
            team=alpha,
            created_at=now - timedelta(days=1),
            due_date=now + timedelta(days=5),
        )

        # lead_alpha: пара собственных задач, чтобы "мои задачи" тимлида тоже
        # были не пустыми.
        make_task(
            "Собственная задача тимлида (выполнена)",
            creator=lead_alpha,
            assignee=lead_alpha,
            status_code=TaskStatusCode.DONE,
            team=alpha,
            created_at=now - timedelta(days=8),
            due_date=now - timedelta(days=3),
            completed_at=now - timedelta(days=4),
        )
        make_task(
            "Собственная задача тимлида (просрочена)",
            creator=lead_alpha,
            assignee=lead_alpha,
            status_code=TaskStatusCode.NEW,
            team=alpha,
            created_at=now - timedelta(days=8),
            due_date=now - timedelta(days=1),
        )

        # --- "Lonely"-команда: тимлид без единого участника команды -------------
        make_task(
            "Своя задача одинокого тимлида (выполнена)",
            creator=lead_lonely,
            assignee=lead_lonely,
            status_code=TaskStatusCode.DONE,
            team=lonely,
            created_at=now - timedelta(days=6),
            due_date=now - timedelta(days=1),
            completed_at=now - timedelta(days=2),
        )
        make_task(
            "Своя задача одинокого тимлида (в очереди)",
            creator=lead_lonely,
            assignee=lead_lonely,
            status_code=TaskStatusCode.NEW,
            team=lonely,
            created_at=now - timedelta(days=1),
            due_date=now + timedelta(days=7),
        )

        # --- "Volume"-команда: объём + границы периодов WEEK/MONTH --------------
        week_start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        make_task(
            "Граница периода: начало недели (включается, >=)",
            creator=lead_volume,
            assignee=volume_workers[0],
            status_code=TaskStatusCode.NEW,
            team=volume,
            created_at=week_start,
            due_date=now + timedelta(days=3),
        )
        make_task(
            "Граница периода: за 1мкс до начала недели (исключается)",
            creator=lead_volume,
            assignee=volume_workers[0],
            status_code=TaskStatusCode.NEW,
            team=volume,
            created_at=week_start - timedelta(microseconds=1),
            due_date=now + timedelta(days=3),
        )
        make_task(
            "Граница периода: начало месяца (включается, >=)",
            creator=lead_volume,
            assignee=volume_workers[0],
            status_code=TaskStatusCode.NEW,
            team=volume,
            created_at=month_start,
            due_date=now + timedelta(days=3),
        )
        make_task(
            "Граница периода: за 1мкс до начала месяца (исключается)",
            creator=lead_volume,
            assignee=volume_workers[0],
            status_code=TaskStatusCode.NEW,
            team=volume,
            created_at=month_start - timedelta(microseconds=1),
            due_date=now + timedelta(days=3),
        )

        weighted_statuses = [
            (TaskStatusCode.DONE, 45),
            (TaskStatusCode.IN_PROGRESS, 20),
            (TaskStatusCode.NEW, 20),
            (TaskStatusCode.CANCELLED, 15),
        ]
        for worker in volume_workers:
            for n in range(rng.randint(5, 9)):
                status_code = rng.choices(
                    [code for code, _ in weighted_statuses],
                    weights=[weight for _, weight in weighted_statuses],
                )[0]
                created_at = now - timedelta(
                    days=rng.randint(0, 90), hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
                )
                due_date = None
                completed_at = None
                if status_code == TaskStatusCode.DONE:
                    completed_at = min(created_at + timedelta(hours=rng.randint(1, 240)), now)
                    if rng.random() < 0.85:
                        due_date = created_at + timedelta(days=rng.randint(1, 30))
                elif status_code == TaskStatusCode.CANCELLED:
                    if rng.random() < 0.6:
                        due_date = created_at + timedelta(days=rng.randint(1, 30))
                else:
                    if rng.random() < 0.85:
                        due_date = created_at + timedelta(days=rng.randint(-10, 30))
                make_task(
                    f"{next(title_cycle)} #{n + 1}",
                    creator=lead_volume,
                    assignee=worker,
                    status_code=status_code,
                    team=volume,
                    created_at=created_at,
                    due_date=due_date,
                    completed_at=completed_at,
                )

        for n in range(3):
            due = now - timedelta(days=2 + n)
            make_task(
                f"Собственная задача тимлида объёмной команды #{n + 1}",
                creator=lead_volume,
                assignee=lead_volume,
                status_code=TaskStatusCode.DONE if n == 0 else TaskStatusCode.IN_PROGRESS,
                team=volume,
                created_at=due - timedelta(days=5),
                due_date=due,
                completed_at=(due - timedelta(hours=3)) if n == 0 else None,
            )

        await db.commit()
        logger.info(
            "Демо-данные засеяны: команды %r / %r / %r, логин %s / пароль %s (роль ADMIN) для входа.",
            _MARKER_TEAM,
            _team_name(_LONELY_TEAM_NAME),
            _team_name(_VOLUME_TEAM_NAME),
            admin_login,
            admin_password_hint,
        )


def _cycle(pool: list[str], rng: random.Random):
    """Бесконечно перемешанные заголовки задач, чтобы не повторять один и тот же

    пул подряд в одном порядке между пользователями.
    """
    while True:
        shuffled = pool[:]
        rng.shuffle(shuffled)
        yield from shuffled


def main() -> None:
    configure_logging()
    asyncio.run(seed_demo_data())


if __name__ == "__main__":
    main()
