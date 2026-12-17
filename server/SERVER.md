# SERVER.md — Backend информационной системы учёта выполнения задач сотрудниками компании

Этот документ подробно описывает реализацию серверной части курсовой работы
«Проектирование информационной системы учета выполнения задач сотрудниками компании»:
назначение, архитектуру, структуру БД, авторизацию, WebSocket, CRUD, миграции и порядок запуска.

---

## 1. Назначение сервера

Backend реализует клиент-серверную информационную систему, которая позволяет компании
учитывать выполнение задач сотрудниками:

- сотрудники регистрируются в системе и после подтверждения администратором получают доступ;
- администратор объединяет сотрудников в команды и назначает каждой команде ровно одного тимлида;
- тимлиды создают задачи и назначают их сотрудникам своих команд;
- сотрудники отслеживают и обновляют статус своих задач;
- администратор управляет пользователями, ролями, командами и подтверждением регистраций;
- все клиенты, подключённые по WebSocket, получают уведомления о событиях в реальном времени
  (создание/изменение/удаление задач, изменение статуса регистрации).

Сервер — единственный источник истины: вся бизнес-логика и хранение данных находятся здесь,
клиент обращается к REST API и WebSocket.

---

## 2. Структура проекта

```text
server/
├── app/
│   ├── main.py                 # создание FastAPI-приложения, роутеры, обработчики ошибок
│   ├── core/
│   │   ├── config.py            # Pydantic Settings — чтение переменных окружения
│   │   ├── security.py          # хеширование паролей (bcrypt), выпуск/проверка JWT
│   │   ├── exceptions.py        # доменные исключения (не зависят от FastAPI)
│   │   ├── logging.py           # настройка структурированного логирования
│   │   └── dependencies.py      # DI: сборка repository → service, get_current_user, require_roles
│   ├── db/
│   │   ├── base.py               # DeclarativeBase
│   │   └── session.py            # async engine, async_sessionmaker, get_db_session
│   ├── models/                   # SQLAlchemy ORM-модели (roles, users, task_statuses, tasks, teams, ...)
│   ├── schemas/                  # Pydantic DTO: auth, user, task, team, statistics, ws (WebSocket-события)
│   ├── repositories/              # доступ к БД: только select/insert/update/delete через SQLAlchemy
│   ├── services/                   # бизнес-логика: auth_service, user_service, task_service, team_service,
│   │                                  statistics_service
│   ├── endpoints/                  # HTTP-роутеры: auth, users, teams, tasks, statistics
│   ├── websocket/                  # ConnectionManager + /ws эндпоинт
│   └── seed/
│       ├── seed_admin.py           # идемпотентный seed первоначального администратора
│       └── seed_demo_data.py       # большой сид тестовых данных для статистики, включая граничные случаи
├── alembic/                        # миграции схемы БД
│   ├── env.py
│   └── versions/0001_initial.py, 0002_teams.py
├── tests/                          # pytest: auth, tasks, teams, websocket
├── docker-compose.yml               # PostgreSQL и backend в контейнерах
├── Dockerfile                        # образ backend
├── docker-entrypoint.sh              # миграции, seed администратора, запуск uvicorn
├── alembic.ini
├── pyproject.toml
├── .env.example
└── SERVER.md
```

---

## 3. Архитектура: endpoint → service → repository

Каждый обычный HTTP/WebSocket-запрос проходит строго через три слоя:

```text
HTTP запрос
   │
   ▼
Endpoint (app/endpoints/*.py, app/websocket/endpoints.py)
   — разбирает запрос, валидирует тело через Pydantic-схему,
     проверяет роль через зависимость require_roles/get_current_user,
     вызывает ровно один метод service, оборачивает результат в response_model
   │
   ▼
Service (app/services/*.py)
   — вся бизнес-логика: кто что может делать, проверки состояния,
     переходы статусов, формирование WebSocket-событий.
     Не импортирует Request/Response/HTTPException — только доменные
     исключения из app.core.exceptions.
   │
   ▼
Repository (app/repositories/*.py)
   — только SQLAlchemy-запросы (select/insert/update/delete),
     без единого if/бизнес-правила.
   │
   ▼
SQLAlchemy (AsyncSession) → PostgreSQL
```

### Пример: изменение статуса задачи сотрудником

1. **Endpoint** `PATCH /tasks/{task_id}` (`app/endpoints/tasks.py::update_task`) получает
   `task_id` из пути, тело запроса валидируется схемой `TaskUpdate`, текущий пользователь
   получен через зависимость `get_current_user` (декодирует JWT из cookie). Endpoint вызывает
   `task_service.update_task(current_user, task_id, data)` — и больше ничего не делает.
2. **Service** (`TaskService.update_task` в `app/services/task_service.py`) получает задачу через
   репозиторий, проверяет право доступа (`_can_view`), затем, так как роль пользователя —
   WORKER, разрешает менять только `status_code` и `description`, применяет новый статус
   (переход в любой статус разрешён — порядок NEW → IN_PROGRESS → DONE лишь рекомендуемый,
   контролируется предупреждением на клиенте, а не сервером), при финальном статусе
   проставляет `completed_at`, коммитит изменения через репозиторий и рассылает событие
   `task.status_changed` через `ConnectionManager`.
3. **Repository** (`TaskRepository` в `app/repositories/task_repository.py`) выполняет только
   `select(Task)...` с `joinedload` создателя/исполнителя/статуса, `session.commit()`,
   `session.refresh()` — никаких проверок прав или бизнес-условий.
4. Endpoint получает обновлённый `Task` (ORM-объект) и FastAPI сериализует его в `TaskRead`
   благодаря `response_model=TaskRead` (`from_attributes=True`).

Запрещённые практики, которых в проекте нет:
- endpoint не выполняет `select`/`session.execute` напрямую;
- service не импортирует `fastapi.Request`/`Response`/`HTTPException`;
- repository не содержит проверок ролей или бизнес-условий (например, workflow статусов задачи).

---

## 4. Основные классы и модули

### Модели (`app/models`)
- `Role` — справочник ролей (`WORKER`, `TEAM_LEAD`, `ADMIN`).
- `User` — пользователь: email, login, password_hash, роль (FK), статус регистрации
  (`PENDING`/`APPROVED`/`REJECTED`), `is_active`.
- `Team` — команда сотрудников: `name` (уникальное), `team_lead_id` (FK на `users.id`, ровно один
  тимлид на команду).
- `TeamMembership` — связующая таблица многие-ко-многим между `users` и `teams` (один сотрудник
  или админ может состоять в нескольких командах); `UNIQUE(team_id, user_id)`.
- `TaskStatus` — справочник статусов задачи (`NEW`, `IN_PROGRESS`, `DONE`, `CANCELLED`),
  с флагом `is_final`.
- `Task` — задача: title, description, creator (FK User), assignee (FK User), status (FK
  TaskStatus), created_at, due_date, completed_at.
- `app/models/enums.py` — `RoleCode`/`TaskStatusCode`, Python-перечисления, используемые в
  бизнес-логике и Pydantic-схемах (значения совпадают с `code` в таблицах-справочниках).

### Schemas (`app/schemas`)
Отдельные Pydantic-модели для входа/выхода на каждый сценарий: `RegisterRequest`/`RegisterResponse`,
`LoginRequest`, `MeResponse`; `UserRead`/`UserBrief`/`UserUpdateByAdmin`; `TeamRead`/`TeamCreate`/
`TeamUpdate`/`TeamMemberAdd`; `TaskCreate`/`TaskUpdate`/`TaskRead`; `ws.py` — типизированные события
WebSocket (`TaskCreatedEvent`, `TaskStatusChangedEvent`, `UserRegistrationPendingEvent` и т.д.).
ORM-модели никогда не отдаются напрямую как ответ API.

### Repositories (`app/repositories`)
`RoleRepository`, `TaskStatusRepository`, `UserRepository`, `TeamRepository`, `TaskRepository`,
`StatisticsRepository` —
каждый принимает `AsyncSession` в конструкторе и предоставляет узкий набор методов (`get_by_id`,
`list_all`, `list_tasks(...)`, `add`, `commit`, `refresh` и т.п.). `TeamRepository` дополнительно
отвечает за членство (`add_membership`/`remove_membership`/`get_membership`, `is_member` —
тимлид считается участником своей команды) и за запросы, которыми пользуется `TaskService`
для определения зоны ответственности тимлида: `list_led_team_ids(lead_id)`,
`list_member_user_ids_for_lead(lead_id)` и `get_lead_id(team_id)`.

### Services (`app/services`)
- `AuthService` — регистрация, аутентификация (проверка пароля и статуса пользователя),
  выпуск JWT, получение текущего пользователя по токену.
- `UserService` — административные операции: список пользователей, список ожидающих
  подтверждения, подтверждение/отклонение регистрации (отклонённую заявку можно подтвердить
  повторно), обновление роли/активности. Запрещает назначать роль ADMIN (администратор в
  системе один, 409), менять собственную роль, деактивировать себя, понижать и деактивировать
  тимлида, пока он руководит командами (409).
- `TeamService` — создание/переименование команды, назначение и смена тимлида (обязательно
  пользователь с ролью `TEAM_LEAD`; он автоматически входит в состав команды и не может быть
  исключён), добавление/удаление участников, видимость команд (ADMIN — все, TEAM_LEAD — только
  свои). При удалении команды её задачи остаются "без команды" (`ON DELETE SET NULL`).
- `TaskService` — создание/чтение/обновление/удаление задач. Права определяются командой
  задачи (`team_id`): ADMIN управляет любой задачей, TEAM_LEAD — задачами руководимых команд и
  созданными им, исполнитель любой роли меняет статус и описание своей задачи. Исполнитель
  задачи с командой обязан состоять в этой команде.
- `StatisticsService` — статистика выполнения задач по ролям (свои задачи/команда
  тимлида/вся система для ADMIN), разрешение фильтра периода в границы дат, агрегирование через
  `StatisticsRepository` и сборка DTO. Подробности — в `STATISTICS.md`.

### Dependencies (`app/core/dependencies.py`)
FastAPI dependency-функции, которые вручную собирают цепочку `Repository → Service`
(`get_auth_service`, `get_user_service`, `get_task_service`), `get_current_user` (декодирует JWT
из cookie через `AuthService`) и `require_roles(*roles)` — фабрика зависимости для проверки роли
на уровне endpoint.

### WebSocket manager (`app/websocket/manager.py`)
`ConnectionManager` — реестр активных соединений `dict[user_id, set[WebSocket]]` с методами
`connect`, `disconnect`, `send_to_user`, `send_to_users`, `broadcast`. Не содержит бизнес-логики:
кому отправлять событие решает вызывающий service. Синглтон `connection_manager` используется и
эндпоинтом `/ws`, и сервисами.

### Конфигурация (`app/core/config.py`)
`Settings` (Pydantic Settings) читает `.env`/переменные окружения: `DATABASE_URL`, `JWT_SECRET`,
`JWT_EXPIRE_MINUTES`, параметры cookie, данные seed-администратора. `JWT_SECRET` значения по
умолчанию не имеет — без него сервер не запустится.

### Security (`app/core/security.py`)
- `hash_password`/`verify_password` — bcrypt.
- `create_access_token`/`decode_access_token` — JWT (PyJWT), payload содержит `user_id` и `exp`.

---

## 5. База данных

### Таблицы

| Таблица            | Назначение                                                                |
|--------------------|-----------------------------------------------------------------------------|
| `roles`            | Справочник ролей: `id`, `code` (уникальный), `name`                         |
| `task_statuses`    | Справочник статусов задач: `id`, `code` (уникальный), `name`, `is_final`    |
| `users`            | Пользователи: email/login (уникальны), password_hash, role_id (FK),         |
|                    | status, is_active, created_at                                               |
| `teams`            | Команды: `id`, `name` (уникальное), `team_lead_id` (FK users, ровно один    |
|                    | тимлид на команду)                                                          |
| `team_memberships` | Участие сотрудников в командах (многие-ко-многим): `team_id` (FK teams),    |
|                    | `user_id` (FK users), `UNIQUE(team_id, user_id)`                            |
| `tasks`            | Задачи: title, description, creator_id (FK users), assignee_id (FK          |
|                    | users), status_id (FK task_statuses), created_at, due_date, completed_at    |

### Связи и внешние ключи
- `users.role_id → roles.id` (многие пользователи — одна роль).
- `teams.team_lead_id → users.id`: тимлид команды (ровно один — колонка `NOT NULL`).
- `team_memberships.team_id → teams.id`, `team_memberships.user_id → users.id`: разрешающая
  таблица многие-ко-многим — один пользователь может состоять в нескольких командах, у одной
  команды может быть несколько участников.
- `tasks.creator_id → users.id`, `tasks.assignee_id → users.id`: создатель и исполнитель задачи
  (два разных FK на одну таблицу, поэтому у `Task` два разных `relationship` с явным
  `foreign_keys`).
- `tasks.status_id → task_statuses.id`.
- `tasks.team_id → teams.id` (`ON DELETE SET NULL`): команда задачи, необязательна.

Видимость и права тимлида над задачей определяются её командой (`tasks.team_id`): тимлид
управляет задачами команд, которыми руководит (`teams.team_lead_id`), а также задачами, которые
создал сам; задачу, назначенную ему, видит как исполнитель. Тимлид считается участником своей
команды без отдельной строки в `team_memberships`.

### Ограничения
- `UNIQUE(users.email)`, `UNIQUE(users.login)` — уникальность на уровне БД, а не только в
  сервисе.
- `UNIQUE(roles.code)`, `UNIQUE(task_statuses.code)`, `UNIQUE(teams.name)`.
- `UNIQUE(team_memberships.team_id, team_memberships.user_id)` — нельзя дважды добавить одного
  и того же пользователя в одну и ту же команду.
- `CHECK(users.status IN ('PENDING','APPROVED','REJECTED'))`.
- Триггер `trg_users_single_admin` (`BEFORE INSERT OR UPDATE OF role_id ON users`, миграция
  0005) — администратор в системе только один: вставка второго ADMIN или назначение роли ADMIN
  при существующем администраторе отклоняется с `unique_violation`. Частичный уникальный индекс
  не подошёл — id роли ADMIN не константа. Миграция 0005 перед созданием триггера понижает до
  WORKER всех администраторов, кроме самого раннего активного (необратимо). Для
  `Base.metadata.create_all` (тесты) тот же триггер создаётся через `after_create` в
  `app/models/user.py`.
- Индексы на `users.email`, `users.login`, `tasks.assignee_id`, `tasks.creator_id`,
  `team_memberships.team_id`, `team_memberships.user_id` — под частые фильтры (логин при входе,
  "мои задачи", "участники команды").

### Почему структура в 3NF

1. **1НФ (атомарность)** — каждое поле хранит одно неделимое значение (например, `email`,
   `status`, `due_date` — не составные и не списки). Нет повторяющихся групп: у задачи один
   исполнитель, одна роль в одном поле, а не список ролей в текстовом виде; принадлежность
   пользователя нескольким командам не хранится как список id в одной колонке, а разворачивается
   в отдельные строки `team_memberships`.
2. **2НФ (нет частичных зависимостей)** — все таблицы имеют суррогатный первичный ключ `id`
   (не составной), поэтому частичная зависимость от части ключа в принципе невозможна.
   `team_memberships` — классическая разрешающая таблица для связи многие-ко-многим: сама по
   себе не хранит ничего, кроме двух FK и своего собственного `id`.
3. **3НФ (нет транзитивных зависимостей)** — ключевой момент дизайна:
   - Роль пользователя не хранится как текст в `users` (`"ADMIN"` строкой в каждой строке),
     а вынесена в `roles` и связана через `role_id`. Название роли (`name`, отображаемое
     значение) зависит только от `roles.id`, а не от `users.id` — иначе при переименовании
     роли пришлось бы обновлять её во всех строках `users`.
   - Статус задачи аналогично вынесен в `task_statuses`: `name` и `is_final` статуса зависят
     только от `status_id`, а не от конкретной задачи — иначе текст статуса дублировался бы в
     каждой задаче, и изменение бы требовало обновления множества строк.
   - Данные пользователя (email, логин) не дублируются в `tasks` — там хранятся только
     внешние ключи (`creator_id`, `assignee_id`), а сами атрибуты пользователя читаются через
     JOIN. Изменение email пользователя не требует правок ни в одной задаче.
   - Принадлежность сотрудника команде — это факт о паре (сотрудник, команда), а не о самом
     сотруднике и не о самой команде по отдельности, поэтому он и живёт в отдельной связующей
     таблице `team_memberships`, а не колонкой ни в `users`, ни в `teams`. Более ранний вариант
     дизайна (self-FK `users.manager_id`) искусственно ограничивал сотрудника ровно одним
     тимлидом и не позволял состоять в нескольких командах — с приходом требования "у одного
     сотрудника может быть несколько команд" такое поле стало бы моделировать многие-ко-многим
     через одно-ко-многим, что напрямую нарушает 1NF/3NF; правильным решением стало выделение
     `teams`/`team_memberships`.

Лишних таблиц "на всякий случай" нет: каждая из шести таблиц имеет ровно одно назначение
и используется в реальных запросах приложения.

---

## 6. Авторизация

Полный цикл:

```text
POST /auth/register
   → пользователь создаётся со статусом PENDING, роль по умолчанию WORKER
   → все админы получают WebSocket-событие user.registration_pending
   → клиенту возвращается сообщение "Ожидайте подтверждения"

Администратор просматривает GET /users/pending
   → POST /users/{id}/approve  (или /reject)
   → всем админам отправляется user.registration_approved / user.registration_rejected
     (сам пользователь до подтверждения войти не может — результат он узнаёт при входе)

POST /auth/login (только для APPROVED и is_active пользователей)
   → AuthService проверяет пароль (bcrypt) и статус
   → создаётся JWT (PyJWT), payload = {user_id, exp}
   → JWT кладётся в HttpOnly Secure(зависит от окружения) SameSite=lax cookie "access_token"
   → тело ответа — данные текущего пользователя (без JWT — клиент не хранит токен сам)

Любой защищённый запрос
   → get_current_user (FastAPI dependency) читает cookie, декодирует JWT через AuthService,
     подгружает пользователя из БД
   → require_roles(...) дополнительно проверяет роль для admin-only/team_lead-only маршрутов

POST /auth/logout
   → cookie удаляется на сервере (Set-Cookie с истёкшим сроком действия)
```

JWT никогда не передаётся в query string и не сохраняется на клиенте в localStorage — только
в HttpOnly cookie, которую JS на фронтенде прочитать не может.

---

## 7. WebSocket

- **Подключение**: клиент открывает `ws(s)://<host>/ws`. Никакого токена в URL — браузер
  автоматически отправляет ту же cookie `access_token`, что используется для HTTP.
- **Авторизация**: эндпоинт `app/websocket/endpoints.py::websocket_endpoint` читает
  `websocket.cookies.get(settings.cookie_name)`, декодирует JWT через `AuthService`
  (тот же сервис и те же правила, что и для HTTP). Если cookie отсутствует или токен
  недействителен — соединение закрывается кодом `4401` **до** `accept()`.
- **Регистрация соединения**: после успешной проверки `ConnectionManager.connect(user_id, ws)`
  добавляет сокет в `dict[user_id, set[WebSocket]]` — один пользователь может иметь несколько
  открытых вкладок/сессий одновременно.
- **Истечение токена**: после авторизации отдельный таймер закрывает только соединение,
  открытое с этим JWT, кодом `4401` в момент `exp`. Другие действующие соединения
  пользователя остаются открытыми. Соединение с PostgreSQL освобождается до
  долгого ожидания WebSocket; таймер отменяется при отключении клиента.
- **События**:

  | Событие                          | Кто получает                                   |
  |-----------------------------------|--------------------------------------------------|
  | `task.created`                    | исполнитель, создатель, тимлид команды задачи, все ADMIN |
  | `task.updated`                    | то же + прежние исполнитель и тимлид команды     |
  | `task.status_changed`             | то же, что `task.updated`                         |
  | `task.deleted`                    | исполнитель, создатель, тимлид команды задачи, все ADMIN |
  | `user.registration_pending`       | все пользователи с ролью ADMIN                    |
  | `user.registration_approved`      | все пользователи с ролью ADMIN                    |
  | `user.registration_rejected`      | все пользователи с ролью ADMIN                    |
  | `user.updated`                    | все ADMIN и сам пользователь (смена роли/активности) |

  Формат сообщения: `{"event": "task.status_changed", "data": {"task": {...TaskRead...}}}`
  (типизировано в `app/schemas/ws.py`, сериализуется `model_dump(mode="json")`).
- **Рассылка**: `TaskService`/`UserService` формируют типизированное pydantic-событие и вызывают
  `ConnectionManager.send_to_user(...)` / `send_to_users(...)` — сам `ConnectionManager` не знает
  ничего про роли и бизнес-правила, только доставляет сообщения по списку `user_id`.
- **Деактивация**: `UserService` после деактивации вызывает `ConnectionManager.disconnect_user`,
  который закрывает все сокеты пользователя кодом `4403`; переподключение не пройдёт —
  `get_current_user` отклоняет неактивных.
- **Отключение**: `WebSocketDisconnect` (или любая другая ошибка сокета) ловится в
  `websocket_endpoint`, вызывается `ConnectionManager.disconnect(...)`, которая убирает сокет
  из реестра (и очищает пустые записи пользователей) — утечек соединений не остаётся.
- **Потеря соединения при отправке**: при ошибке `send_json` в `ConnectionManager._send_to_sockets`
  "мёртвый" сокет помечается и удаляется из реестра, не прерывая рассылку остальным клиентам.

---

## 8. CRUD — поток запроса

```text
HTTP request (например, POST /tasks)
   → endpoint (app/endpoints/tasks.py) — валидация тела (TaskCreate), извлечение current_user
   → service (TaskService.create_task) — проверка, что исполнитель управляется тимлидом (если
     не админ), выбор статуса NEW, бизнес-правила
   → repository (TaskRepository.add/flush/commit/refresh) — INSERT в tasks
   → PostgreSQL — сохранение строки, генерация id и created_at (server_default)
   → response — ORM Task конвертируется в TaskRead через response_model
```

Полный CRUD реализован для:
- **Задачи** (`/tasks`): Create (`POST`), Read (`GET`/`GET /{id}`), Update (`PATCH`),
  Delete (`DELETE`).
- **Команды** (`/teams`, ADMIN — полный CRUD, TEAM_LEAD — только чтение своих команд):
  Create (`POST` — название + `team_lead_id`, лидом может быть только пользователь с ролью
  `TEAM_LEAD`), Read (`GET`/`GET /{id}`), Update (`PATCH` — переименование и/или смена лида),
  Delete (`DELETE`), плюс управление составом: `POST /{id}/members` и
  `DELETE /{id}/members/{user_id}` (тоже только ADMIN). Тимлид входит в `members`
  автоматически; при удалении команды задачи получают `team_id = NULL`.
- **Пользователи** (`/users`, только ADMIN): Read (`GET`/`GET /{id}`/`GET /pending`),
  Update (`PATCH` — роль/активность, `POST /approve`/`POST /reject` — решение по
  регистрации), Delete (`DELETE` — деактивация: задачи, созданные/назначенные пользователю,
  должны сохранять историю, поэтому это мягкое удаление через `is_active=False`, а не
  физическое удаление строки). Деактивация обратима — `POST /{id}/reactivate` возвращает
  `is_active=True` тем же способом, что и `PATCH .../is_active`, но как отдельное явное
  действие (симметрично `DELETE`). Create для пользователя выполняется через обычную регистрацию
  (`POST /auth/register`) — отдельного admin-эндпоинта создания пользователя с обходом
  регистрации нет, так как это противоречило бы требованию "система регистрации не должна
  обходить обычные правила безопасности".

---

## 9. Миграции (Alembic)

Конфигурация — `alembic.ini` + `alembic/env.py` (асинхронный движок, URL берётся из
`app.core.config.settings.database_url`, метаданные — `app.db.base.Base.metadata`).

Начальная миграция `alembic/versions/0001_initial.py` создаёт таблицы `roles`, `task_statuses`,
`users`, `tasks` со связями, уникальными ограничениями, индексами и **заполняет справочники**
`roles` и `task_statuses` фиксированными значениями
(`WORKER`/`TEAM_LEAD`/`ADMIN`, `NEW`/`IN_PROGRESS`/`DONE`/`CANCELLED`) через `op.bulk_insert`.

Миграция `alembic/versions/0002_teams.py` убирает `users.manager_id` (более ранний, слишком
узкий способ связать сотрудника с тимлидом — допускал только одного тимлида на сотрудника) и
создаёт `teams`/`team_memberships` — правильную модель многие-ко-многим для команд.

Применить миграции при запуске без Docker:

```bash
alembic upgrade head
```

Откатить последнюю миграцию:

```bash
alembic downgrade -1
```

Создать новую миграцию после изменения моделей в `app/models`:

```bash
alembic revision --autogenerate -m "описание изменения"
# проверить сгенерированный файл в alembic/versions/ перед применением
alembic upgrade head
```

---

## 10. Docker Compose: PostgreSQL и backend

При каждом старте backend выполняет `alembic upgrade head` до запуска API. Каталог
`alembic/versions` подключён только для чтения, поэтому новые миграции видны без пересборки.
После изменения кода приложения или зависимостей нужен `docker compose up -d --build backend`.

`docker-compose.yml` собирает и запускает PostgreSQL и backend. Backend подключается к базе
по имени сервиса `postgres`, применяет миграции, создаёт первоначального администратора и
запускает uvicorn от непривилегированного пользователя.

```bash
export JWT_SECRET='замените-на-длинный-секрет'
export ADMIN_PASSWORD='замените-на-пароль-администратора'
docker compose up -d --build
docker compose ps        # дождаться healthy
```

Переменные `POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB` берутся из `.env` (см.
`.env.example`), данные сохраняются в именованном volume `postgres_data`. Адрес backend
на хосте задаётся `BACKEND_PORT` (по умолчанию `8000`). Для backend обязательны
`JWT_SECRET` и `ADMIN_PASSWORD`; Compose завершится с ошибкой, если они не заданы.

---

## 11. Запуск проекта с нуля

```bash
cd server
cp .env.example .env            # при необходимости отредактировать значения
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

docker compose up -d --build    # собрать и поднять PostgreSQL и backend
docker compose logs -f backend  # миграции и запуск видны в логах
docker compose restart backend  # применить новые миграции без пересборки образа
```

Для локального запуска без контейнера backend по-прежнему можно запустить вручную:

```bash
docker compose up -d postgres   # поднять только PostgreSQL
alembic upgrade head            # применить миграции
python -m app.seed.seed_admin   # создать администратора
python -m app.seed.seed_demo_data   # засеять тестовые данные для статистики (опционально, идемпотентно)

uvicorn app.main:app --reload   # запустить backend, http://localhost:8000
```

Проверка:
- `GET http://localhost:8000/health` → `{"status": "ok"}`
- `GET http://localhost:8000/docs` → интерактивная документация OpenAPI

Запуск тестов (требуется поднятый PostgreSQL и отдельная база `task_tracker_test`):

```bash
docker compose exec postgres psql -U task_tracker -d task_tracker -c \
  "CREATE DATABASE task_tracker_test;"
pytest
```

---

## 12. API

| Метод и путь                | Доступ                    | Назначение                                   |
|------------------------------|----------------------------|-----------------------------------------------|
| `POST /auth/register`        | публичный                  | регистрация, статус PENDING; требуется `personal_data_consent: true` |
| `POST /auth/login`           | публичный (APPROVED-only)  | вход, выдача JWT в cookie                      |
| `POST /auth/logout`          | авторизован                | завершение сессии                              |
| `GET /auth/me`                | авторизован                | данные текущего пользователя                   |
| `GET /users`                  | ADMIN                      | список пользователей (фильтр по статусу)        |
| `GET /users/pending`          | ADMIN                      | список ожидающих подтверждения                  |
| `GET /users/{id}`             | ADMIN                      | карточка пользователя                           |
| `PATCH /users/{id}`           | ADMIN                      | смена роли / активности                          |
| `POST /users/{id}/approve`    | ADMIN                      | подтвердить регистрацию (в т.ч. отклонённую)    |
| `POST /users/{id}/reject`     | ADMIN                      | отклонить регистрацию                           |
| `DELETE /users/{id}`          | ADMIN                      | деактивировать пользователя                     |
| `POST /users/{id}/reactivate` | ADMIN                      | активировать ранее деактивированного пользователя |
| `POST /teams`                 | ADMIN                      | создать команду (название + team_lead_id)       |
| `GET /teams`                  | ADMIN, TEAM_LEAD            | список команд (ADMIN — все, TEAM_LEAD — только свои) |
| `GET /teams/{id}`             | ADMIN, TEAM_LEAD (свою)     | карточка команды с участниками                   |
| `PATCH /teams/{id}`           | ADMIN                      | переименовать / сменить тимлида                  |
| `DELETE /teams/{id}`          | ADMIN                      | удалить команду                                  |
| `POST /teams/{id}/members`    | ADMIN                      | добавить участника                               |
| `DELETE /teams/{id}/members/{user_id}` | ADMIN             | убрать участника                                 |
| `POST /tasks`                 | TEAM_LEAD, ADMIN            | создать задачу                                  |
| `GET /tasks`                  | авторизован (фильтр по роли)| список задач, видимых пользователю               |
| `GET /tasks/{id}`             | авторизован (по доступу)    | карточка задачи                                 |
| `PATCH /tasks/{id}`           | авторизован (по доступу)    | обновление задачи / статуса                      |
| `DELETE /tasks/{id}`          | TEAM_LEAD, ADMIN            | удалить задачу                                  |
| `GET /statistics/me`          | авторизован                 | статистика собственных задач                     |
| `GET /statistics/me/teams`    | авторизован                 | свои задачи в разрезе своих команд                |
| `GET /statistics/team`        | TEAM_LEAD                   | сводная статистика руководимых команд             |
| `GET /statistics/team/teams`  | TEAM_LEAD                   | статистика по каждой руководимой команде          |
| `GET /statistics/team/users`  | TEAM_LEAD                   | статистика по каждому участнику руководимых команд |
| `GET /statistics/admin`       | ADMIN                       | сводная статистика по всей системе                 |
| `GET /statistics/admin/teams` | ADMIN                       | статистика по каждой команде                        |
| `GET /statistics/admin/users` | ADMIN                       | статистика по каждому пользователю                   |
| `GET /statistics/admin/users/{id}` | ADMIN                  | статистика конкретного пользователя                   |
| `WS /ws`                      | авторизован (cookie)        | канал real-time событий                         |

Все маршруты `/statistics/*` принимают общие query-параметры `period`
(`ALL_TIME`/`WEEK`/`MONTH`/`CUSTOM`, по умолчанию `ALL_TIME`) и, для `CUSTOM`,
`date_from`/`date_to`, а также `utc_offset_minutes` — смещение часового пояса клиента для
границ "текущей недели/месяца". Подробности расчёта и архитектура — в `STATISTICS.md`.

---

## 13. Безопасность

- **Пароли**: хранятся только как bcrypt-хеш (`app/core/security.py::hash_password`), поле
  `password_confirmation` из запроса регистрации нигде не сохраняется и не покидает валидатор
  Pydantic. В открытом виде пароль не логируется и не хранится.
- **JWT**: подписывается `JWT_SECRET` (из переменных окружения, не хардкожен), содержит только
  `user_id` и `exp`, живёт `JWT_EXPIRE_MINUTES` минут.
- **Cookie**: `HttpOnly` (недоступна из JS), `Secure` управляется `COOKIE_SECURE` (включать в
  production за HTTPS), `SameSite=lax` по умолчанию — защита от части CSRF-сценариев при
  сохранении удобства обычной навигации. Токен никогда не передаётся в query string.
- **Разграничение доступа**: на уровне endpoint (`require_roles`) для маршрутов, доступных
  только конкретной роли целиком, и на уровне service (проверка владения/зоны ответственности)
  для маршрутов, доступных нескольким ролям с разной видимостью данных (задачи).
- **Секреты**: `.env` в `.gitignore`, в репозитории только `.env.example` с плейсхолдерами.
- **Ошибки**: единообразный формат `{"detail": "..."}` для 400/401/403/404/409 через доменные
  исключения (`app/core/exceptions.py`) и глобальные обработчики в `app/main.py`; ошибки
  валидации возвращаются как HTTP 422 с безопасными сообщениями на русском языке.

Даты и время в `due_date`, `date_from` и `date_to` должны передаваться в ISO 8601
с указанием часового пояса (например, `2026-12-11T15:00:00+03:00` или с суффиксом `Z`).
Наивные даты без часового пояса отклоняются с HTTP 422.

Регистрация принимает обязательное поле `personal_data_consent`. Сервер принимает заявку
только при значении `true`; наличие одного лишь флажка в интерфейсе клиента не считается
достаточным.

## 14. Резервное копирование

`python3 scripts/install_backups.py --dry-run` показывает systemd user service
и timer без установки. Для установки на сервере с настроенным `server/.env`
запустите `python3 scripts/install_backups.py`.

Расписание — ежедневно в 03:00 по Москве, хранение — 30 завершённых копий,
полная проверка восстановления — каждая пятая копия. Проверка выполняется
в отдельном контейнере PostgreSQL; рабочая БД не перезаписывается.
Установка таймера, linger, ручные запуски и диагностика описаны в
[scripts/BACKUPS.md](scripts/BACKUPS.md).
