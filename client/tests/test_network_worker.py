"""Регрессионный тест на гонку сборщика мусора в run_async.

До фикса: worker.signals (обычный QObject без родителя) не был ничем
удержан после возврата из run_async и мог быть собран GC раньше, чем
UI-поток успевал обработать поставленный в очередь сигнал — колбэк
просто не срабатывал (тот самый "иногда зависает" logout).
"""

import gc
import time

from PySide6.QtCore import QCoreApplication, QThreadPool

from app.workers.network_worker import run_async


def _pump(app: QCoreApplication, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def test_callback_survives_gc_collect_right_after_dispatch(qt_application: QCoreApplication) -> None:
    results: list[str] = []

    run_async(QThreadPool.globalInstance(), lambda: "ok", results.append, lambda exc: None)
    gc.collect()  # раньше именно это уничтожало worker.signals до обработки очереди событий

    _pump(qt_application, 1.0)

    assert results == ["ok"]


def test_many_concurrent_calls_all_deliver_on_main_thread(qt_application: QCoreApplication) -> None:
    import threading

    main_thread = threading.get_ident()
    results: list[tuple[int, int]] = []

    def make_success(i: int):
        def on_success(_result: object) -> None:
            results.append((i, threading.get_ident()))

        return on_success

    total = 100
    for i in range(total):
        run_async(QThreadPool.globalInstance(), lambda: "ok", make_success(i), lambda exc: None)

    gc.collect()
    _pump(qt_application, 2.0)

    assert len(results) == total
    assert all(thread_id == main_thread for _, thread_id in results)
