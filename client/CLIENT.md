# CLIENT.md — Тонкий десктоп-клиент информационной системы учёта задач

Клиент реализован на PySide6 и обращается к уже существующему backend
(FastAPI, см. `server/SERVER.md`) по HTTP API и WebSocket. Документ
объясняет назначение клиента, его структуру, поток данных, авторизацию,
WebSocket, роли, сборку под Windows/Linux и горячие клавиши.

---

## 1. Назначение клиента — что такое thin client

Клиент **не содержит бизнес-логики предметной области** и не имеет
доступа к базе данных. Вся правда о том, что разрешено пользователю,
какие переходы статуса задачи допустимы, кто кого может видеть —
находится на сервере. Клиент:

- отображает данные, которые вернул сервер;
- собирает действия пользователя (клик, ввод формы) и превращает их в
  HTTP-запросы или WebSocket-подписку;
- обновляет экран, когда приходит HTTP-ответ или WebSocket-событие;
- **не решает сам**, разрешено ли действие — он либо скрывает кнопку для
  удобства (например, WORKER не видит поле "Название" редактируемым),
  либо просто показывает пользователю ошибку, которую вернул сервер
  (403/400/404 и т.д.). Скрытие кнопки — это удобство интерфейса, а не
  защита: реальная проверка прав каждый раз происходит на сервере.

```text
PySide6 UI  →  Client API layer (AuthApi/TasksApi/TeamsApi/UsersApi)  →  FastAPI HTTP API
PySide6 UI  →  WebSocketClient                                        →  FastAPI WebSocket
```

Клиент физически отделён от сервера (`client/` и `server/` — независимые
Python-проекты со своими `pyproject.toml` и виртуальными окружениями);
в клиенте нет ни одного `import server...`, ни SQLAlchemy, ни моделей БД.

---

## 2. Структура проекта

```text
client/
├── app/
│   ├── main.py                    # точка входа, AppController (ServerConnection/Login/Registration/Main)
│   ├── core/
│   │   ├── config.py               # Settings из .env (адрес по умолчанию, таймаут, файлы профиля)
│   │   ├── connection_store.py      # адрес сервера: проверка формата, ws-адрес, connection.json
│   │   ├── session.py               # состояние текущего пользователя (QObject + сигналы)
│   │   ├── app_context.py           # композиционный корень: собирает все зависимости
│   │   └── exceptions.py            # ApiError / NetworkError / SessionExpiredError
│   ├── api/
│   │   ├── http_client.py            # единый HTTP-клиент (requests.Session, cookies, ошибки)
│   │   ├── auth_api.py                 # register/login/logout/me
│   │   ├── tasks_api.py                 # CRUD задач
│   │   ├── teams_api.py                  # CRUD команд, управление составом участников
│   │   ├── users_api.py                   # список/approve/reject/роль/деактивация пользователей
│   │   └── statistics_api.py               # статистика: свои/команда/вся система, фильтр периода
│   ├── websocket/
│   │   ├── client.py                    # WebSocketClient (QtWebSockets, reconnect/backoff)
│   │   └── events.py                     # разбор сообщений в TaskEvent/UserEvent
│   ├── models/
│   │   ├── dto.py                        # DTO ответов сервера (UserDto, TaskDto, TeamDto, ...)
│   │   └── requests.py                    # тела запросов + сентинел UNSET для PATCH
│   ├── workers/
│   │   └── network_worker.py               # ApiWorker/run_async — сеть в QThreadPool
│   ├── ui/
│   │   ├── server_connection_dialog.py       # модальное окно «Подключение к серверу»
│   │   ├── login_window.py                  # экран входа (+ строка «Сервер: …» и «Изменить…»)
│   │   ├── registration_window.py            # экран регистрации
│   │   ├── main_window.py                     # каркас: топбар, вкладки, статус WS
│   │   ├── tasks/
│   │   │   ├── tasks_widget.py                 # таблица задач + фильтр по статусу
│   │   │   └── task_form_dialog.py              # создание/просмотр/редактирование задачи
│   │   ├── teams/
│   │   │   ├── teams_widget.py                   # список команд + состав участников (ADMIN)
│   │   │   └── team_form_dialog.py                # создание/переименование команды, смена лида
│   │   ├── users/
│   │   │   └── users_widget.py                   # управление пользователями (ADMIN)
│   │   └── statistics/
│   │       ├── cards_widget.py                     # карточки счётчиков + прогресс-бар выполнения
│   │       ├── worker_statistics_widget.py          # статистика WORKER (только свои задачи)
│   │       ├── team_lead_statistics_widget.py        # статистика TEAM_LEAD (команда + участники)
│   │       ├── admin_statistics_widget.py             # статистика ADMIN (система/команды/пользователи)
│   │       └── user_statistics_dialog.py               # подробная статистика одного пользователя
│   └── utils/
│       ├── errors.py                       # ApiError/NetworkError → понятный текст
│       ├── files.py                         # restrict_to_owner — права 600 на файлы профиля
│       └── qt_helpers.py                    # combo_enum_data — безопасное чтение enum из QComboBox
├── tests/                              # pytest: DTO, HTTP-клиент, session, WS-события, network worker, ошибки
├── pyproject.toml
├── .env.example
├── build_windows.ps1
├── build_linux.sh
└── CLIENT.md
```

---

## 3. Основные классы

### HttpClient (`api/http_client.py`)
Единственное место в проекте, которое умеет ходить в сеть по HTTP.
Инкапсулирует `requests.Session` (а вместе с ней — cookie jar: именно
сюда сервер кладёт `Set-Cookie` при логине, и именно отсюда она
автоматически уходит в следующих запросах), базовый URL, таймаут,
разбор JSON и преобразование ошибок HTTP в `ApiError`/`NetworkError`. Ни
один UI-файл не создаёт свой `requests.Session()` — только через этот
класс.

### API-сервисы (`api/auth_api.py`, `tasks_api.py`, `teams_api.py`, `users_api.py`, `statistics_api.py`)
Тонкие обёртки над `HttpClient`: каждый метод соответствует одному
HTTP-эндпоинту сервера и превращает JSON в типизированный DTO
(`UserDto`, `TaskDto`, `TeamDto`, ...). Никакой логики принятия решений здесь нет —
только "собрать запрос, разобрать ответ". `StatisticsApi` дополнительно всегда передаёт
параметр периода (`PeriodFilter`) — сам расчёт и фильтрация остаются на сервере, клиент лишь
отображает уже готовый `StatisticsSummaryDto`/`UserStatisticsDto`/`TeamStatisticsDto`.

### Session (`core/session.py`)
`QObject` с сигналами `logged_in`/`logged_out`/`user_updated`, хранящий
текущего `UserDto`. Не содержит пароль и не содержит JWT — только те
данные о пользователе, которые вернул `/auth/me` или `/auth/login`.

### AppContext (`core/app_context.py`)
Композиционный корень: создаёт `HttpClient`, все API-сервисы, `Session`,
`WebSocketClient` и `QThreadPool` один раз при старте приложения и
передаёт готовый объект в конструкторы окон — вместо разбросанных по
модулям глобальных синглтонов.

### WebSocketClient (`websocket/client.py`)
Подключается к `/ws` через `QtWebSockets.QWebSocket`, авторизуется той
же cookie, что и HTTP, умеет переподключаться с экспоненциальным
backoff. Рассылает Qt-сигналы `task_event`/`user_event` с уже
разобранными типами из `websocket/events.py` — сам класс ничего не знает
про `QWidget` и не завязан ни на один конкретный экран.

### DTO (`models/dto.py`, `models/requests.py`)
`dataclass`-и, повторяющие форму JSON, который реально отдаёт сервер
(`UserDto`, `RoleDto`, `TaskDto`, `TaskStatusDto`, `UserBriefDto`) — не
копии SQLAlchemy-моделей backend, а именно DTO клиента. `requests.py`
содержит тела запросов (`LoginRequest`, `RegisterRequest`,
`TaskCreateRequest`) и сентинел `UNSET`, которым PATCH-запросы отличают
"поле не менялось" от "поле сброшено в null" — так же, как это делает
сервер через `model_fields_set` (см. `SERVER.md`).

### QWidget-экраны (`ui/`)
`LoginWindow`, `RegistrationWindow`, `MainWindow`, `TasksWidget`,
`TaskFormDialog`, `TeamsWidget`, `TeamFormDialog`, `UsersWidget` —
обычные PySide6-виджеты. Ни один напрямую не создаёт `HttpClient` — все
сетевые вызовы идут через `AppContext`, переданный в конструктор.

### Background workers (`workers/network_worker.py`)
`ApiWorker(QRunnable)` + функция `run_async(...)` — общий механизм
запуска любого вызова API-слоя в `QThreadPool`, с результатом/ошибкой,
доставленными обратно в UI-поток через Qt-сигналы. Используется
абсолютно всеми экранами вместо ручного создания потоков в каждом файле.

**Важная деталь реализации, из-за которой раньше иногда "зависал"
logout**: `ApiWorker.signals` — обычный `QObject` без родителя. Если не
удержать на него Python-ссылку после возврата из `run_async`, сборщик
мусора мог уничтожить его в промежутке между `emit()` в фоновом потоке
и обработкой очереди событий в UI-потоке — колбэк просто не срабатывал.
`run_async` держит каждый активный `worker` в module-level `set` до тех
пор, пока его колбэк реально не сработает, и только тогда убирает его
оттуда. См. `tests/test_network_worker.py` — регрессионный тест,
эмулирующий эту гонку через `gc.collect()` сразу после запуска.

### combo_enum_data (`utils/qt_helpers.py`)
`QComboBox.currentData()` хранит произвольные Python-объекты через
`QVariant`. Для значений на основе `StrEnum` (`RoleCode`, `UserStatus`,
`TaskStatusCode`) это на практике означает, что обратно из комбобокса
приходит обычная `str`, а не исходный enum — `TaskStatusCode.NEW`
превращается в `"NEW"`, и код вида `status.value` падает с
`AttributeError`. `combo_enum_data(combo, EnumClass)` всегда пересобирает
нужный enum явно и возвращает `None`, если элемент не выбран. Используется
везде, где из `QComboBox` читается значение такого enum (фильтры статусов
в `TasksWidget`/`UsersWidget`, выбор статуса в `TaskFormDialog`).

---

## 4. Поток данных на примере "сменить статус задачи"

```text
Пользователь выбирает новый статус и жмёт "Сохранить"
        ↓
TaskFormDialog._on_save()
        ↓
run_async(thread_pool, lambda: tasks_api.update_task(id, status_code=...), ...)
        ↓                                   (выполняется в QThreadPool, не в UI-потоке)
TasksApi.update_task → HttpClient.patch("/tasks/{id}", payload)
        ↓
FastAPI: endpoint → service → repository → PostgreSQL   (см. SERVER.md)
        ↓
HTTP-ответ (TaskRead JSON) или ошибка (400/403/404 + detail)
        ↓
сигнал succeeded(TaskDto) / failed(Exception) — возврат в UI-поток
        ↓
TaskFormDialog: закрывает диалог и отдаёт TaskDto наружу, либо
показывает humanize_error(exc) в подписи под формой
        ↓
TasksWidget.upsert_task(task) — обновляется только одна строка таблицы
```

Параллельно тот же самый переход статуса приходит **всем** подключённым
клиентам (включая тот, что его инициировал) через WebSocket-событие
`task.status_changed` → `WebSocketClient.task_event` →
`TasksWidget.handle_task_event(event)` — тоже точечное обновление
строки, без полной перезагрузки списка.

---

## 5. Подключение к серверу и авторизация

### Окно «Подключение к серверу» (`ui/server_connection_dialog.py`)

Адрес сервера не зашит в сборку: пользователь указывает его сам.

```text
startup → connection.json есть? → да  → обычный запуск (восстановление сессии / LoginWindow)
                                → нет → ServerConnectionDialog (модальное)
                                          поле «Адрес сервера» (по умолчанию API_BASE_URL из .env)
                                          «Проверить»    → формат адреса + GET /health
                                          «Подключиться» → то же; при успехе адрес сохраняется
                                          «Отмена»       → приложение закрывается
LoginWindow → «Сервер: host:port» [Изменить…] → тот же диалог
```

- Формат адреса проверяет `normalize_api_url`: только `http://` / `https://`,
  обязателен хост, без пути и query (`http://127.0.0.1:8000`). Без схемы
  подставляется `http://`.
- Доступность проверяется запросом `GET /health` временным `HttpClient` без
  файла сессии: проверка не отправляет и не сохраняет cookie. Ответ должен
  быть `{"status": "ok"}`, иначе по адресу отвечает не сервер системы.
- Адрес WebSocket не вводится: он выводится из адреса API (`http → ws`,
  `https → wss`, `derive_ws_url`).
- После смены адреса `AppController` останавливает старый `WebSocketClient`,
  удаляет файл сессии (cookie прежнего сервера новому не нужна и не должна
  ему уходить) и пересоздаёт `AppContext` с новым адресом.

### Где хранятся сессия и адрес сервера

Оба файла лежат в каталоге профиля пользователя ОС:

- Windows: `%APPDATA%\task-tracking-client\` (обычно `C:\Users\<user>\AppData\Roaming\task-tracking-client\`);
- Linux: `$XDG_DATA_HOME/task-tracking-client/` (по умолчанию `~/.local/share/task-tracking-client/`).

| Файл | Содержимое | Когда пишется / удаляется | Переопределение |
|---|---|---|---|
| `session` | JSON версии 2 с именем и значением HttpOnly cookie и временем её истечения. Пароль не хранится. Старый формат `access_token=<JWT>` читается для совместимости. | Пишется после входа, читается при старте. Удаляется при выходе, истечении cookie, ответе 401 защищённого API или 401/403 на `/auth/me`, а также при смене сервера. | `SESSION_FILE` |
| `connection.json` | `{"api_base_url": "http://127.0.0.1:8000"}` | Пишется после успешного «Подключиться», читается при старте. Повреждённый файл считается отсутствующим. | `CONNECTION_FILE` |

На Linux оба файла получают права `600` (`utils/files.restrict_to_owner`); на
Windows каталог `%APPDATA%` и так доступен только владельцу профиля. Чтобы
сбросить настройки, достаточно удалить `connection.json` (при следующем
запуске снова откроется окно подключения) и/или `session` (потребуется
войти заново).

### Авторизация

Регистрация передаёт обязательное поле `personal_data_consent: true` из
флажка согласия. Без явного согласия сервер возвращает `422`.
Текст согласия содержит подтверждённые сведения об операторе и контактах;
отзыв направляется на указанную в нём электронную почту.

```text
RegistrationWindow → POST /auth/register → сервер создаёт пользователя
                                              со статусом PENDING
     ↓
Сообщение пользователю: "Регистрация отправлена на подтверждение
администратора. Ожидайте подтверждения." (дословно из ответа сервера)
     ↓
Администратор подтверждает через UsersWidget (ADMIN) → POST /users/{id}/approve
     ↓
LoginWindow → POST /auth/login {login, password}
     ↓
Сервер проверяет пароль (bcrypt) и статус пользователя, создаёт JWT,
кладёт его в HttpOnly cookie ответа
     ↓
requests.Session внутри HttpClient сохраняет эту cookie, а AuthApi.login
записывает её значение в файл сессии в профиле пользователя
(Settings.session_file: %APPDATA%\task-tracking-client\session на Windows,
$XDG_DATA_HOME/task-tracking-client/session на Linux, права 600; путь можно
переопределить переменной SESSION_FILE). Клиент не разбирает JWT — только
передаёт cookie дальше
     ↓
AppController показывает MainWindow, MainWindow запускает WebSocketClient
```

При запуске приложения (`AppController.start()`) клиент восстанавливает
cookie из файла сессии (`HttpClient.restore_session`) и вызывает
`GET /auth/me`. Если cookie от предыдущего запуска ещё валидна, сервер
вернёт текущего пользователя, и приложение сразу откроет `MainWindow`.
Если файла нет — сразу `LoginWindow`; если сервер ответил 401/403 (сессия
истекла, учётная запись деактивирована) — файл удаляется и показывается
`LoginWindow`. При сетевой ошибке файл сохраняется: сервер мог быть
временно недоступен.

Во время работы срок cookie отслеживается таймером Qt, поэтому истёкшая
сессия закрывается и без доступа к сети. Если приложение закрыто, просроченный
файл удаляется при следующем запуске. Ответ `401` защищённого API или
закрытие WebSocket с кодом `4401` завершает текущую сессию, останавливает
переподключение и возвращает окно входа. Код `4403` также завершает сессию.
Обычный `403` из операции с недостаточными правами не вызывает выход.
При отказе в WebSocket handshake клиент один раз проверяет `/auth/me`:
успешный ответ или сетевая ошибка сохраняют сессию и обычный режим
переподключения. Ответы старой сессии не затрагивают новый вход.

При попытке входа ещё не подтверждённого пользователя `LoginWindow`
показывает ровно тот текст, который вернул сервер (403 с описанием
причины — "Регистрация ещё не подтверждена администратором" /
"отклонена" / "деактивирована"), а не общую фразу "недостаточно прав" —
это единственное место в клиенте, где текст ошибки сервера показывается
напрямую, потому что он и есть самое полезное сообщение для пользователя
в этой ситуации.

При Logout (`MainWindow._on_logout`): окно сначала отключается от
сигналов `WebSocketClient` и останавливает переподключение (события,
пришедшие во время выхода, не должны запускать запросы с уже очищенной
cookie), затем вызывает `POST
/auth/logout` (сервер удаляет cookie) и **в любом случае** — успех это был
или сетевая ошибка — удаляет файл сессии, останавливает `WebSocketClient`,
очищает `Session` и возвращает пользователя на `LoginWindow`.

Если по WebSocket приходит `user.updated` о текущем пользователе (админ
сменил его роль или деактивировал учётную запись), `MainWindow` показывает
сообщение через `AppController` и завершает локальную сессию: набор вкладок
и прав зависит от роли.

---

## 6. WebSocket

- **Подключение**: `MainWindow` после показа окна берёт значение JWT из
  cookie (`HttpClient.cookie_value("access_token")`) и передаёт его в
  `WebSocketClient.start(token)`.
- **Авторизация**: `WebSocketClient` открывает соединение через
  `QNetworkRequest` с вручную выставленным заголовком
  `Cookie: access_token=<token>` — `QWebSocket` не разделяет cookie jar
  с `requests.Session`, поэтому cookie передаётся явно. Токен никогда не
  попадает в URL.
- **Переподключение**: при разрыве (`disconnected`/`errorOccurred`)
  клиент планирует повторную попытку через `QTimer` с экспоненциальным
  backoff (1с → 2с → 4с → ... до потолка в 30с), не делая агрессивный
  цикл переподключений.
- **События**: `WebSocketClient` парсит входящий JSON
  (`websocket/events.py`) и различает `task.*`/`user.*` события по
  контракту `SERVER.md`, эмитируя типизированные Qt-сигналы
  `task_event(TaskEvent)` / `user_event(UserEvent)`.
- **Передача в UI**: сам `WebSocketClient` не знает ни про один
  `QWidget`. Соединение сигналов с конкретными обработчиками делает
  `MainWindow` (композиционный корень для UI):
  `ws.task_event.connect(tasks_widget.handle_task_event)`,
  `ws.user_event.connect(MainWindow._on_user_event)` — он передаёт событие
  в `users_widget.handle_user_event` (если вкладка "Пользователи"
  существует, т.е. для ADMIN) и обрабатывает изменения собственной
  учётной записи. `TasksWidget.upsert_task` убирает строку, если после
  переназначения или смены команды задача перестала быть видна
  пользователю (то же правило, что у сервера). Отдельно
  `ws.task_event` подключён к `MainWindow._on_task_event_for_statistics`,
  который просто вызывает `on_tasks_changed()` у текущего виджета
  статистики — вкладка "Статистика" не пересчитывает ничего сама, только
  считает уже показанные цифры устаревшими и заново запрашивает их у
  сервера (см. `STATISTICS.md` §6).
- Индикатор состояния соединения — постоянный виджет в статус-баре
  `MainWindow` ("подключено" / "переподключение..." / "ошибка (...)").

**Важная деталь реализации**: `context.ws_client` — один и тот же объект
на весь процесс (живёт в `AppContext`, переживает logout/login), а
`MainWindow` пересоздаётся при каждом входе. Поэтому `_connect_websocket`
подключает сигналы `connected`/`disconnected`/`connection_error` к
настоящим bound methods (`self._on_ws_connected` и т.д.), а не к лямбдам.
Qt автоматически отключает соединение, когда QObject-получатель
уничтожается — но только если получатель зарегистрирован как настоящий
слот (bound method); с лямбдой, которая лишь замыкает `self` в своём
теле, Qt не может связать время жизни соединения с этим объектом, и
соединение осталось бы висеть на `ws_client` даже после закрытия старого
`MainWindow`. При следующем событии такая лямбда обратилась бы к уже
удалённому `QLabel` статус-бара — именно так проявлялся баг "logout
иногда вылетает" при повторных входах в течение одной сессии
приложения.

---

## 7. Роли и что видно в интерфейсе

| Роль | Вкладки | Что доступно в TaskFormDialog |
|---|---|---|
| WORKER | "Задачи", "Команда", "Статистика" | видит все поля, редактировать может только статус и описание (остальные поля задизейблены) |
| TEAM_LEAD | "Задачи", "Команда", "Статистика" | создаёт задачи, назначает исполнителя из числа участников своих команд, включая себя (список подтягивается через `GET /teams`, который сервер сам ограничивает только командами, которыми руководит этот тимлид); при выбранной команде список исполнителей сужается до её участников. Полностью редактирует и удаляет задачи своих команд и созданные им; задачу, назначенную ему из другой команды, — как исполнитель (статус и описание) |
| ADMIN | "Задачи", "Пользователи", "Команды", "Статистика" | полный доступ к задачам; на вкладке "Пользователи" — подтверждение/отклонение регистрации, смена роли (только WORKER/TEAM_LEAD: администратор в системе один, роль ADMIN не назначается и собственная роль не меняется), деактивация; на вкладке "Команды" — создание команд, назначение/смена тимлида, добавление и удаление участников |

### Статистика (`ui/statistics/`)

Вкладка "Статистика" есть у всех ролей, но показывает разные виджеты — `MainWindow._build_statistics_widget`
выбирает класс по `current_user.role.code`, ровно как уже делает выбор между `MyTeamWidget`/`TeamsWidget`:

- **WORKER** → `WorkerStatisticsWidget`: только фильтр периода и карточки `StatisticsCardsWidget`
  (`GET /statistics/me`) — всего/новые/в работе/выполнено/просрочено + прогресс-бар выполнения.
- **TEAM_LEAD** → `TeamLeadStatisticsWidget`: карточки сводки команды (`GET /statistics/team`) сверху
  и таблица участников (`GET /statistics/team/users`) снизу; двойной клик по строке открывает
  `UserStatisticsDialog` с уже загруженными данными (без лишнего запроса — `/statistics/admin/users/{id}`
  тимлиду всё равно недоступен).
- **ADMIN** → `AdminStatisticsWidget`: три вложенные вкладки "Общая"/"Команды"/"Пользователи"
  (`GET /statistics/admin`, `/admin/teams`, `/admin/users`); двойной клик по строке пользователя
  дополнительно делает настоящий запрос `GET /statistics/admin/users/{id}` через `UserStatisticsDialog`.

Ни один из этих виджетов не считает статистику сам — они только собирают параметр периода
(`PeriodFilter`, комбобокс с подписями из `PERIOD_LABELS`) и рендерят DTO, который вернул сервер.
Подробности расчётов — в `STATISTICS.md`.

Список задач (`TasksWidget`) одинаков у всех ролей по коду — какие
именно задачи в нём окажутся, решает сервер (`GET /tasks` возвращает
разные наборы для WORKER/TEAM_LEAD/ADMIN, см. `SERVER.md` §11). Клиент
не хранит и не проверяет правило видимости сам.

### Команды (`TeamsWidget`, только ADMIN)

У каждой команды ровно один тимлид — сервер требует это на уровне
`POST /teams`/`PATCH /teams/{id}` (`team_lead_id` обязателен и должен
принадлежать пользователю с ролью `TEAM_LEAD`); `TeamFormDialog`
подгружает список кандидатов через `GET /users`, отфильтрованный на
клиенте по роли — только для удобства выбора, финальную проверку
всё равно делает сервер. Один сотрудник (или админ) может состоять в
нескольких командах одновременно — `TeamsWidget` показывает состав
выбранной команды справа и позволяет добавлять/убирать участников по
одному через `POST/DELETE /teams/{id}/members`. Создавать команды,
назначать тимлидов и менять состав участников может только ADMIN —
кнопки на вкладке "Задачи"/"Пользователи" для этого нет ни у кого
другого, а сами эндпоинты `/teams` (кроме чтения) сервер защищает от
любой другой роли.

Показ/скрытие кнопок (например, кнопка "Создать задачу" видна только
TEAM_LEAD/ADMIN) — это удобство интерфейса. Если бы WORKER всё же
отправил `POST /tasks` в обход интерфейса, сервер ответил бы 403 —
именно так реальная защита и работает.

---

## 8. Сборка Windows (.exe)

Через PyInstaller, скрипт `build_windows.ps1`:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```

Скрипт создаёт `.venv`, ставит зависимости (`pyproject.toml`, включая
`pyinstaller` из `[project.optional-dependencies].dev`), копирует
`.env.example` → `.env`, если его ещё нет, и запускает `PyInstaller` в
режиме `--windowed` (без консольного окна) в один каталог
`dist\TaskTrackingClient\`. Результат — `TaskTrackingClient.exe` и папка
`_internal` рядом с ним; `.exe` самодостаточен и не требует установленного
Python на целевой машине. Файл `.env` рядом с `.exe` необязателен: адрес
сервера пользователь указывает в окне «Подключение к серверу» при первом
запуске (`API_BASE_URL` из `.env` лишь подставляется в поле этого окна).

---

## 9. Запуск и сборка под Linux (GNOME + Wayland)

Клиент не использует ничего X11-специфичного: он не перехватывает
события через Xlib/X11, не полагается на глобальные хоткеи через
X-сервер и не использует API, недоступные под Wayland. PySide6/Qt сам
выбирает подходящий QPA-плагин (`wayland` под GNOME Wayland, `xcb` под
X11) — в этом проекте нигде не задаётся `QT_QPA_PLATFORM` принудительно,
поэтому под GNOME Wayland приложение просто использует нативный
Wayland-плагин Qt (это было явно проверено: `QApplication(...).platformName()`
возвращает `"wayland"` в реальной сессии GNOME/Wayland).

Сборка (`build_linux.sh`) аналогична Windows-скрипту, но создаёт
Linux-бинарник:

```bash
./build_linux.sh
./dist/TaskTrackingClient/TaskTrackingClient
```

После PyInstaller скрипт создаёт Debian-пакет
`dist/task-tracking-client_<версия>_<архитектура>.deb`.
Для упаковки требуются `dpkg-deb`, `file` и `readelf` (пакет `binutils`).
Версия приложения берётся из `pyproject.toml`, минимальная версия glibc
определяется по символам в собранных ELF-файлах.
Пакет содержит автономное приложение, команду `task-tracking-client`
и ярлык «Учёт выполнения задач» в меню приложений. Python на целевом
компьютере устанавливать не требуется.

Установка и удаление на Debian/Ubuntu:

```bash
sudo apt install ./dist/task-tracking-client_0.1.0_amd64.deb
task-tracking-client
sudo apt remove task-tracking-client
```

Упаковка уже собранного каталога без повторного запуска PyInstaller:

```bash
./packaging/build_deb.sh dist/TaskTrackingClient dist
```

Сборку нужно выполнять на системе с архитектурой и версиями системных
библиотек, совместимыми с целевой ОС. Сборка на более новой Ubuntu сама
по себе не гарантирует запуск на более старых выпусках.

---

## 10. Горячие клавиши

Приложение использует только локальные, стандартные для Qt-форм
комбинации:

- `Enter` в поле пароля на экране входа — отправляет форму (обычное
  поведение `QLineEdit.returnPressed`, не перехват на уровне окна);
- `Esc` закрывает модальные диалоги (`QDialog` делает это по умолчанию);
- `Enter`/`Esc` в диалоге создания/редактирования задачи — стандартные
  кнопки `QDialogButtonBox` (Save/Cancel).

Приложение **не регистрирует** глобальные системные комбинации
(`Super`, `Alt+Tab`, `Ctrl+Alt+...`) и не пытается перехватывать
клавиши на уровне X11/Xlib — под Wayland это в принципе не работает
предсказуемо и не является задачей курсовой. Все системные хоткеи GNOME
продолжают работать как обычно, пока запущен клиент.

---

## 11. Запуск из исходников

```bash
cd client
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cp .env.example .env               # API_BASE_URL — адрес по умолчанию для окна подключения

python -m app.main
```

Предполагается, что backend (`server/`) уже запущен — см. `server/SERVER.md`
раздел "Запуск проекта с нуля" (PostgreSQL в Docker, миграции, seed
администратора, `uvicorn app.main:app`).

---

## 12. Сборка

### Windows
```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```
Результат: `dist\TaskTrackingClient\TaskTrackingClient.exe`.

### Linux
```bash
./build_linux.sh
```
Результат: `dist/TaskTrackingClient/TaskTrackingClient` и
`dist/task-tracking-client_<версия>_<архитектура>.deb`.

Оба скрипта используют PyInstaller и один и тот же `app/main.py` как
точку входа. Linux-скрипт дополнительно упаковывает приложение в `.deb`.

---

## 13. Тесты

```bash
cd client
QT_QPA_PLATFORM=offscreen pytest -q
```

`QT_QPA_PLATFORM=offscreen` нужен, если тесты запускаются без реального
дисплея (например, в CI). Фикстура `QApplication` в `tests/conftest.py`
создаёт общее приложение для сигналов `QObject` и экранных форм.
Тесты покрывают восстановление сессии при запуске (`test_startup.py`),
согласие при регистрации, блокировку формы подключения и остановку
переподключения при изменении учётной записи (`test_forms.py`),
разбор DTO, включая `TeamDto`
(`test_dto.py`), построение PATCH-payload с семантикой UNSET
(`test_requests_payload.py`), `HttpClient` — успех/ошибки/сетевой сбой
(`test_http_client.py`), `Session` (`test_session.py`), разбор
WebSocket-событий (`test_ws_events.py`), сообщения об ошибках
(`test_errors.py`), и гонку сборщика мусора в `run_async`
(`test_network_worker.py`).
