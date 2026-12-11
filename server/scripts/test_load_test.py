"""Проверки измерителя: SLA не должен проходить из-за потери/неверной корреляции событий."""
import time

import pytest

from scripts.load_test import Inbox, Metrics, describe


def test_single_slow_request_fails_even_when_percentiles_are_fast():
    metrics = Metrics()
    for _ in range(200):
        metrics.record_api("GET", "/tasks", .01, 200)
    metrics.record_api("GET", "/tasks", 2.1, 200)
    assert describe(metrics.api["GET /tasks"])["p99"] == .01
    assert metrics.violations["GET /tasks"] == 1


def test_api_metrics_group_task_ids_and_preserve_methods_and_transport_failures():
    metrics = Metrics()
    metrics.record_api("PATCH", "/tasks/12", .1, 200)
    metrics.record_api("PATCH", "/tasks/45", .2, 200)
    metrics.record_api("DELETE", "/tasks/45", .1, None)
    assert len(metrics.api["PATCH /tasks/{id}"]) == 2
    assert metrics.errors["DELETE /tasks/{id} transport error"] == 1


@pytest.mark.asyncio
async def test_inbox_correlates_each_recipient_and_event_without_discarding_others():
    inbox, metrics = Inbox(), Metrics()
    started = time.perf_counter()
    for user_id, task_id in [(2, 3), (1, 4), (1, 3)]:
        await inbox.put(user_id, {"event": "task.created", "data": {"task": {"id": task_id}}})
    await inbox.expect(1, "task.created", 3, started, metrics)
    await inbox.expect(2, "task.created", 3, started, metrics)
    await inbox.expect(1, "task.created", 4, started, metrics)
    assert metrics.received == metrics.expected == 3
    assert not metrics.missing


@pytest.mark.asyncio
async def test_missing_event_expires_against_request_start_not_last_unrelated_message():
    inbox, metrics = Inbox(), Metrics()
    await inbox.put(2, {"event": "task.created", "data": {"task": {"id": 5}}})
    await inbox.expect(1, "task.created", 5, time.perf_counter() - 3, metrics)
    assert metrics.missing == 1
    assert len(inbox.events[(2, "task.created", 5)]) == 1


@pytest.mark.asyncio
async def test_late_delivery_is_counted_as_sla_violation():
    inbox, metrics = Inbox(), Metrics()
    started = time.perf_counter() - 2.1
    await inbox.put(1, {"event": "task.updated", "data": {"task": {"id": 3}}})
    await inbox.expect(1, "task.updated", 3, started, metrics)
    assert metrics.received == 1
    assert metrics.violations["ws task.updated"] == 1
