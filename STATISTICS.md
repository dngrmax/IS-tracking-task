# STATISTICS.md — Модуль статистики выполнения задач

Этот документ описывает раздел «Статистика» информационной системы учёта выполнения задач
сотрудниками компании: что он показывает каждой роли, как устроен на сервере и клиенте, как
считаются показатели и как обновляется в реальном времени. Общая архитектура backend — в
`server/SERVER.md`, клиента — в `client/CLIENT.md`; здесь — только то, что специфично для
статистики.

---

## 1. Что такое модуль статистики

Раздел «Статистика» показывает агрегированные показатели по задачам (сколько всего, сколько
выполнено, сколько просрочено и т.д.) без выгрузки самих задач на клиент. Все счётчики и проценты
вычисляет PostgreSQL через `COUNT`/`SUM`/`CASE`/`GROUP BY` внутри `StatisticsRepository` — клиент
получает уже готовые числа и только их отображает (карточки, таблицы, прогресс-бар).

Набор данных зависит от роли: WORKER видит только свои задачи (и их разбивку по своим командам),
TEAM_LEAD — задачи команд, которыми руководит (сводно, по каждой команде и по каждому участнику),
ADMIN — всю систему (и в разрезе команд, и в разрезе
пользователей). Ролевые ограничения проверяются на сервере при каждом запросе — скрытие вкладок и
кнопок на клиенте — это только удобство интерфейса.

"Задача команды" — задача, у которой указана эта команда (`tasks.team_id`). То же правило
определяет права тимлида в `TaskService`, поэтому статистика команды всегда совпадает с тем, что
тимлид видит и может фильтровать на вкладке «Задачи». Задачи "без команды" в статистику команд не
попадают, а участник нескольких команд не учитывается дважды.

---

## 2. Доступ по ролям

| Роль | Доступные эндпоинты | Что видит |
|---|---|---|
| WORKER | `GET /statistics/me`, `GET /statistics/me/teams` | только собственные задачи |
| TEAM_LEAD | `GET /statistics/me`, `GET /statistics/me/teams`, `GET /statistics/team`, `GET /statistics/team/teams`, `GET /statistics/team/users` | свои задачи + задачи руководимых команд |
| ADMIN | `GET /statistics/me`, `GET /statistics/admin`, `GET /statistics/admin/teams`, `GET /statistics/admin/users`, `GET /statistics/admin/users/{id}` | вся система: сводка, по каждой команде, по каждому пользователю |

WORKER не может получить статистику другого пользователя, команды или всей системы даже прямым
вызовом API — `/statistics/team*` и `/statistics/admin*` защищены `require_roles(...)` на уровне
endpoint (см. `server/app/endpoints/statistics.py`) и вернут `403`. TEAM_LEAD не может получить
данные другой команды: `/statistics/team*` не принимают ни `team_id`, ни `lead_id` — множество
команд всегда строится из `current_user.id` через `TeamRepository.list_led_team_ids`, то есть структурно невозможно запросить чужую
команду, а не просто "запрещено дополнительной проверкой".

---

## 3. API

Все маршруты — `GET`, принимают общие query-параметры фильтра периода (раздел 5) и возвращают
готовые DTO (раздел 7).

| Метод и путь | Роль | Возвращает |
|---|---|---|
| `GET /statistics/me` | любая авторизованная | `StatisticsSummary` — свои задачи |
| `GET /statistics/me/teams` | любая авторизованная | `list[TeamStatistics]` — свои задачи по каждой своей команде |
| `GET /statistics/team` | TEAM_LEAD | `StatisticsSummary` — сводка по руководимым командам |
| `GET /statistics/team/teams` | TEAM_LEAD | `list[TeamStatistics]` — по каждой руководимой команде |
| `GET /statistics/team/users` | TEAM_LEAD | `list[UserStatistics]` — по каждому участнику руководимых команд (включая тимлида) |
| `GET /statistics/admin` | ADMIN | `StatisticsSummary` — сводка по всей системе |
| `GET /statistics/admin/teams` | ADMIN | `list[TeamStatistics]` — по каждой команде |
| `GET /statistics/admin/users` | ADMIN | `list[UserStatistics]` — по каждому пользователю |
| `GET /statistics/admin/users/{user_id}` | ADMIN | `UserStatistics` — конкретный пользователь |

---

## 4. Архитектура: endpoint → service → repository

```text
HTTP GET /statistics/...
   │
   ▼
Endpoint (server/app/endpoints/statistics.py)
   — читает query-параметры (period/date_from/date_to), проверяет роль через
     require_roles (TEAM_LEAD-only / ADMIN-only маршруты) или просто
     get_current_user (/me — доступен любой роли), вызывает ровно один метод
     StatisticsService, оборачивает результат в response_model
   │
   ▼
StatisticsService (server/app/services/statistics_service.py)
   — вся бизнес-логика: разрешение PeriodFilter в конкретные границы дат,
     построение множества assignee_ids для нужной роли (свои задачи / участники
     команды тимлида + сам тимлид / без ограничения для ADMIN), вызов
     StatisticsRepository.aggregate(...), сборка Pydantic DTO из "сырых" сумм
     (rates, status_breakdown, teams). Не импортирует SQLAlchemy.
   │
   ▼
StatisticsRepository (server/app/repositories/statistics_repository.py)
   — один агрегирующий SQL-запрос (COUNT/SUM/CASE/GROUP BY), без единой
     проверки доступа и без бизнес-правил
   │
   ▼
PostgreSQL → одна строка сумм (или строка на пользователя при group_by)
```

Никакого SQL и никаких расчётов процентов в endpoint; никакой проверки ролей в repository —
структура полностью повторяет уже существующий паттерн `TaskService`/`TaskRepository`, описанный в
`server/SERVER.md` §3.

---

## 5. Фильтр периода

`PeriodFilter` (`server/app/schemas/statistics.py`): `ALL_TIME` (по умолчанию), `WEEK`, `MONTH`,
`CUSTOM`. Период фильтрует задачи по `created_at` — единая ось фильтрации: все показатели (всего,
разбивка по статусам, просрочено) считаются в рамках задач, созданных в выбранном периоде, поэтому
`total_tasks` при `period=WEEK` одновременно отвечает и на "сколько задач за неделю" (п. 2/3 ТЗ).

`StatisticsService._resolve_period` превращает фильтр в границы дат (в UTC). Query-параметр
`utc_offset_minutes` (от −720 до 840, по умолчанию 0) — смещение часового пояса клиента: "начало
недели/месяца" — это 00:00 по местному времени пользователя, а не по UTC.
- `ALL_TIME` → без ограничения;
- `WEEK` → с начала текущей календарной недели (понедельник 00:00 по местному времени) до текущего
  момента;
- `MONTH` → с 1-го числа текущего месяца 00:00 по местному времени до текущего момента;
- `CUSTOM` → обязателен `date_from` (иначе `400 Bad Request`), не позже текущего момента;
  `date_to` опционален (открытый диапазон "с даты и позже"). Клиент передаёт обе даты с
  часовым поясом; дата без часового пояса трактуется как UTC.

"Просрочено" считается на момент запроса, а не на конец периода.

Расчёт границ — единственное место в сервисе, где есть "календарная" логика; сам SQL-запрос всегда
получает уже готовые `datetime | None`.

---

## 6. Как считаются показатели

`StatisticsRepository.aggregate(...)` строит один SQL-запрос: `COUNT(*)` как `total`, по одной
условной сумме (`SUM(CASE WHEN status.code = '<CODE>' THEN 1 ELSE 0 END)`) на каждое значение
`TaskStatusCode` (`NEW`/`IN_PROGRESS`/`DONE`/`CANCELLED` — реальный enum проекта, не выдуманные
категории) и условную сумму для `overdue`. Просроченной считается задача, у которой:

```text
due_date IS NOT NULL AND due_date < now() AND status.is_final = false
```

т.е. статус "просрочено" не хранится отдельно — это всегда производное значение (проект не вводит
для этого новый статус). `completion_rate`/`overdue_rate` — `completed/total*100` и
`overdue/total*100`, округлённые до одного знака; при `total == 0` обе равны `0.0` (без деления на
ноль). Столбец «Выполнение» в таблицах — это `completion_rate`. Шкала соотношения на карточках
(`client/app/ui/statistics/status_bar_widget.py`) показывает другую величину —
`completed / (completed + overdue)`, и «н/д», если оба счётчика нулевые.

`StatisticsSummary` дополнительно содержит:
- `cancelled_tasks` — то же значение, что и `status_breakdown["CANCELLED"]`, вынесенное отдельным
  полем для карточки в UI.
- `avg_completion_hours` — среднее время от `created_at` до `completed_at` по задачам DONE в
  выборке (`AVG(EXTRACT(EPOCH FROM completed_at - created_at))`, в часах); `None`, если в выборке
  нет ни одной задачи DONE.
- `on_time_completion_rate` — доля задач DONE, у которых был указан `due_date` и
  `completed_at <= due_date`, от числа DONE-задач с `due_date` (не от `total`, в отличие от
  `completion_rate`); `None`, если ни у одной DONE-задачи не было `due_date`.

`TeamStatistics` (`/statistics/admin/teams`) и `UserStatistics`
(`/statistics/team/users`, `/statistics/admin/users`, `/statistics/admin/users/{id}`) несут те же
`avg_completion_hours` и `on_time_completion_rate`, посчитанные для задач команды/пользователя
(те же формулы, что и в `StatisticsSummary`) — используются в столбцах "Среднее время
выполнения"/"Выполнено в срок" соответствующих таблиц и в диалоге `UserStatisticsDialog`.
`cancelled_tasks` в `TeamStatistics`/`UserStatistics` не добавлен — для команд и пользователей
достаточно `status_breakdown["CANCELLED"]` там, где он есть, отдельная карточка не нужна (в
таблице, в отличие от карточек сводки, лишний столбец только мешает).

- **Своя статистика** (`/statistics/me`) — `assignee_ids=[current_user.id]`, без группировки.
- **Свои задачи по командам** (`/statistics/me/teams`) — `assignee_ids=[current_user.id]`,
  `team_ids` = команды пользователя, `group_by=Task.team_id`.
- **Статистика команды** (`/statistics/team`) — `team_ids` = команды, которыми руководит текущий
  тимлид (`TeamRepository.list_led_team_ids`).
- **По каждой команде тимлида** (`/statistics/team/teams`) — тот же фильтр с
  `group_by=Task.team_id`.
- **Статистика по каждому участнику команд** (`/statistics/team/users`) — `team_ids` команд
  тимлида, `group_by=Task.assignee_id`; в список входят участники и сам тимлид; участники без единой задачи в выборке дозаполняются нулевой
  строкой (GROUP BY не возвращает строку для пользователя без задач — это не "подсчёт в Python",
  а обычное заполнение пропуска в уже агрегированном результате).
- **Статистика всей системы** (`/statistics/admin`) — тот же запрос без фильтра по `assignee_ids`.
- **Статистика по командам** (`/statistics/admin/teams`) — один запрос с `group_by=Task.team_id`
  по всем командам; команды без задач дозаполняются нулями. Цифры тимлида и админа по одной и той
  же команде совпадают.
- **Статистика по всем пользователям** (`/statistics/admin/users`) — один запрос с
  `group_by=Task.assignee_id` без фильтра, дозаполнение нулями по списку всех пользователей.
- **"Команда" пользователя** в `UserStatistics.teams` — список названий команд, где пользователь
  участник (`team_memberships`) или сам тимлид; список, а не одно поле, потому что участие в
  командах — многие-ко-многим (`server/SERVER.md` §5).

---

## 7. WebSocket и обновление статистики

Статистика не пересчитывается через WebSocket-событие и не хранит собственных событий — сервер
рассылает только уже существующие `task.created`/`task.updated`/`task.status_changed`/
`task.deleted` (см. `server/SERVER.md` §7). Клиент (`client/app/ui/main_window.py`) подключает
`ws.task_event` к `MainWindow._on_task_event_for_statistics`, который вызывает `on_tasks_changed()`
у текущего виджета статистики — тот просто вызывает свой обычный `refresh()`, то есть заново
делает `GET /statistics/...` с текущим фильтром периода. Никакого дублирования расчётов на клиенте
и никакого постоянного polling — обновление происходит только по факту реального изменения задачи.

---

## 8. Клиент (PySide6)

`client/app/api/statistics_api.py::StatisticsApi` — тонкая обёртка над `HttpClient`, как
`TasksApi`/`TeamsApi`: каждый метод соответствует одному эндпоинту, передаёт `period`/`date_from`/
`date_to` и разбирает JSON в DTO (`StatisticsSummaryDto`/`UserStatisticsDto`/`TeamStatisticsDto`,
`client/app/models/dto.py`). Никаких вычислений на клиенте.

`client/app/ui/statistics/`:
- `cards_widget.py` — `StatisticsCardsWidget`: карточки (всего/новые/в работе/выполнено/
  просрочено/отменено) + сегментированный статус-бар (`status_bar_widget.py::TaskStatusBar` —
  синий сегмент — доля выполненных, красный — доля просроченных, серый — остальное, 100% ширины
  = все задачи выборки) + текстовые метрики (среднее время выполнения, % выполненных в срок);
  переиспользуется во всех трёх ролевых виджетах.
- `worker_statistics_widget.py` — WORKER: фильтр периода + карточки (`/statistics/me`).
- Список команд пользователя (там, где он показывается — столбец "Команды" таблицы ADMIN и
  строка "Команды" в `user_statistics_dialog.py`) рендерится построчно, а не через
  `", ".join(...)` в одну строку: у пользователя может быть много команд, и длинная строка
  растягивала бы столбец таблицы/диалог по ширине. Столбец "Команды" — фиксированной ширины
  (`QHeaderView.ResizeMode.Interactive`, а не `ResizeToContents`), с `setWordWrap(True)` и
  `resizeRowsToContents()` после заполнения строк.
- `team_lead_statistics_widget.py` — TEAM_LEAD: карточки команды (`/statistics/team`) + таблица
  участников (`/statistics/team/users`); двойной клик — `UserStatisticsDialog`.
- `admin_statistics_widget.py` — ADMIN: вложенные вкладки "Общая"/"Команды"/"Пользователи"
  (`/statistics/admin`, `/admin/teams`, `/admin/users`); двойной клик по пользователю —
  `UserStatisticsDialog` с настоящим запросом `/admin/users/{id}`.
- `user_statistics_dialog.py` — подробная статистика одного пользователя.

`MainWindow._build_statistics_widget` выбирает нужный виджет по `current_user.role.code` — тем же
способом, каким уже выбираются `MyTeamWidget`/`TeamsWidget` (`client/CLIENT.md` §7). Подробности
UI по ролям — там же, в разделе "Статистика".
