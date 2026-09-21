"""Выполнение сетевых вызовов (HTTP) вне UI-потока через QThreadPool.

Ни один API-вызов не должен выполняться напрямую в обработчике сигнала
QWidget — иначе на время запроса подвиснет всё окно. UI-код вызывает
`run_async`, передавая вызов API-класса и два колбэка; результат/ошибка
приходят обратно уже в UI-потоке через Qt-сигналы (thread-safe by design).

Важная деталь реализации: `_WorkerSignals` — обычный QObject без родителя
и без связи с Qt-владением `QThreadPool` (тот управляет жизнью только
самого QRunnable, а не произвольных Python-атрибутов на нём). Если не
держать на него ни одной сильной Python-ссылки после возврата из
`run_async`, сборщик мусора может уничтожить его в промежутке между
`emit()` в фоновом потоке и обработкой очереди событий в UI-потоке —
тогда колбэк просто не сработает (симптом: "иногда зависает/вылетает",
особенно на logout). Поэтому каждый активный worker хранится в
`_pending` до тех пор, пока его колбэк не будет реально вызван.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

_pending: set["ApiWorker"] = set()


class _WorkerSignals(QObject):
    succeeded = Signal(object)
    failed = Signal(object)  # Exception


class ApiWorker(QRunnable):
    def __init__(self, call: Callable[[], object]) -> None:
        super().__init__()
        self._call = call
        self.signals = _WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self._call()
        except Exception as exc:  # выполняется в фоновом потоке — исключение нельзя поднимать дальше
            self.signals.failed.emit(exc)
        else:
            self.signals.succeeded.emit(result)


def run_async(
    thread_pool: QThreadPool,
    call: Callable[[], object],
    on_success: Callable[[object], None],
    on_error: Callable[[Exception], None],
) -> None:
    """Запускает `call` в пуле потоков и доставляет результат обратно в UI-поток."""
    worker = ApiWorker(call)
    _pending.add(worker)

    def _handle_succeeded(result: object) -> None:
        _pending.discard(worker)
        on_success(result)

    def _handle_failed(exc: object) -> None:
        _pending.discard(worker)
        on_error(exc)  # type: ignore[arg-type]

    worker.signals.succeeded.connect(_handle_succeeded)
    worker.signals.failed.connect(_handle_failed)
    thread_pool.start(worker)
