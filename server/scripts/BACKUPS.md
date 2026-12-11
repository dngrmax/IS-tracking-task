# Резервное копирование

`install_backups.py` устанавливает для текущего пользователя systemd-timer.
Он запускает `backup.py` ежедневно в **03:00 по Москве**, хранит 30 успешных
архивов и просит core проверять восстанавливаемость каждой пятой копии.
Установщик не вызывает копирование напрямую. При `Persistent=true` пропущенный
запуск может быть выполнен сразу после появления user-systemd.

## Установка

Перед установкой подготовьте существующий env-файл с теми же параметрами, с
которыми обычно запускается Compose. Установщик не читает его содержимое.

```bash
cd /path/to/semester-5/server
python3 scripts/install_backups.py --env-file /path/to/server/.env
```

Если файл находится в `server/.env`, достаточно не указывать `--env-file`.
Для проверки без записи файлов и вызовов `systemctl` используйте:

```bash
python3 scripts/install_backups.py --env-file /path/to/server/.env --dry-run
```

Путь к копиям по умолчанию:
`~/.local/state/task-tracker/backups/task-tracker-backup-<deployment-hash>`.
Его можно заменить через `--backup-dir`. Для нескольких Compose-файлов можно
повторять `--compose-override FILE`; имя Compose-проекта задаётся через
`--project-name`.

После dry-run unit-файлы можно проверить (до установки или после неё):

```bash
systemd-analyze --user verify ~/.config/systemd/user/task-tracker-backup-*.service
systemd-analyze --user verify ~/.config/systemd/user/task-tracker-backup-*.timer
```

User-timer работает только пока запущена пользовательская systemd-сессия.
Если копирование должно выполняться без входа в графическую сессию, один раз
выполните (это изменяет настройку user-systemd):

```bash
loginctl enable-linger "$USER"
```

После этого активируйте timer обычной установкой. Установщик сам linger не
включает.

## Первый запуск и ручная проверка

После установки выполните первую копию вручную и проверьте вывод. Это та же
команда, которую использует service. Точное имя service и каталог копий
установщик выводит в терминал. Можно запустить созданный service через
`systemctl --user start ИМЯ.service` либо вызвать core напрямую:

```bash
python3 scripts/backup.py run \
  --project-directory "$PWD" \
  --compose-file "$PWD/docker-compose.yml" \
  --env-file /path/to/server/.env \
  --backup-dir "$HOME/.local/state/task-tracker/backups/task-tracker-backup-<deployment-hash>" \
  --keep 30 --verify-every 5
```

Для уже созданного архива отдельная проверка не требует Compose: core берёт
идентификатор PostgreSQL из manifest и поднимает только временный disposable
контейнер без подключения к рабочей базе:

```bash
python3 scripts/backup.py verify \
  --backup-file /path/to/backup.dump \
  --backup-dir "$HOME/.local/state/task-tracker/backups/task-tracker-backup-<deployment-hash>"
```

Восстановление в production или удаление рабочей базы этой процедурой не
выполняется. Доступ к Docker должен быть у пользователя, запускающего timer.

## Контроль timer и журналов

```bash
systemctl --user status task-tracker-backup-<deployment-hash>.timer
systemctl --user list-timers 'task-tracker-backup-*'
journalctl --user -u task-tracker-backup-<deployment-hash>.service
```

`Persistent=true` запускает пропущенную задачу после входа пользователя. В
расписании нет случайной задержки. Ошибка копирования или проверки даёт
ненулевой exit code service; не прошедший проверку архив сохраняется для
диагностики, а последний успешно проверенный архив защищён от удаления.
Ротация удаляет только архивы, принадлежащие этому deployment.

Счётчик сохраняется в `state.json`. Проверяются копии №5, №10, №15 и далее.
После ошибки проверки дополнительно проверяется следующая новая копия;
плановые номера при этом не сдвигаются. Каждая проверка делает полный
`pg_restore --exit-on-error --single-transaction` в отдельном PostgreSQL той же
major-версии, затем читает таблицы и проверяет Alembic, ограничения и триггер
единственного администратора. Числа строк с работающей БД не сравниваются:
она могла измениться после создания дампа.

Архивы имеют формат `pg_dump --format=custom`, SHA-256 и JSON metadata.
Каталог закрыт правами `700`, файлы — `600`. Восстановление использует отдельный
volume, `--network none`, без опубликованных портов. После проверки контейнер
и его временные volumes удаляются. При SIGKILL автоматическая очистка не
гарантируется; оставшиеся проверочные контейнеры можно найти командой
`docker ps -a --filter label=task-tracker.restore-check`.

Обычно сохраняются последние 30 завершённых архивов. Последний успешно
восстановленный архив дополнительно защищён, поэтому файлов может быть больше.
При ошибке проверки ротация не выполняется. Прерванные публикации и удаления
обрабатываются через журнал операций; неизвестные файлы не удаляются.

Дамп содержит схему и данные выбранной БД. Конфигурация Compose, `.env`,
глобальные роли PostgreSQL и права объектов требуют отдельного хранения;
проверка использует `--no-owner --no-privileges`. Это логическая копия БД,
а не образ всего сервера. Перед постоянным использованием выполните ручную
проверку одной копии командой `backup.py verify`.

## Удаление timer

Удаление не трогает архивы и базу данных:

```bash
python3 scripts/install_backups.py --env-file /path/to/server/.env --uninstall
```

## Проверки реализации

```bash
.venv/bin/python -m pytest -q scripts/test_backup.py scripts/test_install_backups.py
```

Проверены 10 реальных копий на отдельной тестовой БД: восстановление №5 и №10,
отказ на повреждённой копии и автоматическая дополнительная проверка №7.
Отдельное восстановление прошло после удаления исходной тестовой БД.
Протокол: [backup-checks.json](../../verification/2026-12-11/backup-checks.json).
