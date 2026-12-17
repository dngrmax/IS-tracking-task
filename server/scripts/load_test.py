#!/usr/bin/env python3
"""Локальный нагрузочный тест REST и WebSocket. Нужны --allow-write и отдельная БД.

Задержка от начала запроса до получения события даёт верхнюю оценку задержки после фиксации транзакции.
Подготовка и прогрев под нагрузкой в статистику не входят.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import websockets


class Metrics:
    def __init__(self):
        self.reset()

    def reset(self):
        self.api, self.ws = defaultdict(list), defaultdict(list)
        self.errors, self.violations = Counter(), Counter()
        self.expected = self.received = self.missing = 0

    def record_api(self, method, path, duration, status):
        key = method + " " + re.sub(r"/\d+(?=/|$)", "/{id}", path)
        self.api[key].append(duration)
        if duration > 2:
            self.violations[key] += 1
        if status is None or status >= 400:
            self.errors[key + (f" HTTP {status}" if status else " transport error")] += 1


def describe(values):
    ordered = sorted(values)
    def percentile(p):
        return round(ordered[max(0, math.ceil(p * len(ordered)) - 1)], 6) if ordered else None
    return {"count": len(ordered), "max": max(ordered) if ordered else None,
            "p95": percentile(.95), "p99": percentile(.99)}


class Inbox:
    def __init__(self):
        self.events = defaultdict(list)
        self.changed = asyncio.Condition()

    async def put(self, user_id, payload):
        task_id = payload.get("data", {}).get("task", {}).get("id")
        if task_id is not None:
            async with self.changed:
                self.events[(user_id, payload.get("event"), task_id)].append(time.perf_counter())
                self.changed.notify_all()

    async def expect(self, user_id, name, task_id, started, metrics):
        metrics.expected += 1
        async with self.changed:
            while True:
                queued = self.events[(user_id, name, task_id)]
                while queued and queued[0] < started:
                    queued.pop(0)
                if queued:
                    latency = queued.pop(0) - started
                    metrics.ws[name].append(latency)
                    metrics.received += 1
                    if latency > 2:
                        metrics.violations["ws " + name] += 1
                    return
                remaining = started + 2 - time.perf_counter()
                if remaining <= 0:
                    metrics.missing += 1
                    return
                try:
                    await asyncio.wait_for(self.changed.wait(), remaining)
                except asyncio.TimeoutError:
                    metrics.missing += 1
                    return


class Client:
    def __init__(self, runner, login, password):
        self.runner, self.login, self.password = runner, login, password
        self.http = httpx.AsyncClient(base_url=runner.args.base_url, timeout=10)
        self.user_id = self.socket_task = None
        self.connected = asyncio.Event()
        self.live = False

    async def request(self, method, path, **kwargs):
        started, response = time.perf_counter(), None
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.HTTPError:
            pass
        if self.runner.measuring:
            self.runner.metrics.record_api(method, path, time.perf_counter() - started,
                                           response.status_code if response is not None else None)
        return response

    async def required(self, method, path, **kwargs):
        response = await self.request(method, path, **kwargs)
        if response is None or not response.is_success:
            status = response.status_code if response is not None else "transport"
            raise RuntimeError(f"{method} {path}: {status}")
        return response.json() if response.content else None

    async def login_user(self):
        user = await self.required("POST", "/auth/login", json={"login": self.login, "password": self.password})
        self.user_id = user["id"]

    async def listen(self):
        parsed = urlsplit(self.runner.args.base_url)
        url = ("wss" if parsed.scheme == "https" else "ws") + "://" + parsed.netloc + "/ws"
        try:
            cookie = self.http.cookies.get("access_token")
            async with websockets.connect(url, additional_headers={"Cookie": f"access_token={cookie}"},
                                          open_timeout=8, close_timeout=2, ping_interval=20) as socket:
                self.live = True
                self.connected.set()
                async for message in socket:
                    await self.runner.inbox.put(self.user_id, json.loads(message))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not self.runner.closing:
                self.runner.metrics.errors["websocket " + type(exc).__name__] += 1
        finally:
            self.live = False
            if not self.runner.closing and self.runner.measuring:
                self.runner.metrics.errors["websocket disconnected during measurement"] += 1


class Runner:
    def __init__(self, args):
        self.args = args
        self.metrics, self.inbox = Metrics(), Inbox()
        self.measuring = self.closing = False
        self.clients = []
        self.result = {"clients_requested": args.clients, "seed_tasks_requested": args.seed_tasks,
                       "duration_requested_seconds": args.duration, "warmup_seconds": args.warmup,
                       "worker_interval_seconds": args.interval, "event_interval_seconds": args.event_interval,
                       "websocket_clock": "REST request start to receipt; upper bound on commit-to-receipt",
                       "sla_seconds": 2, "passed": False}

    async def prepare(self):
        admin = Client(self, self.args.admin_login, self.args.admin_password)
        self.clients.append(admin)
        await admin.login_user()
        prefix = "load" + uuid.uuid4().hex[:10]
        for index in range(self.args.clients - 1):
            login, password = f"{prefix}_{index}", "Synthetic-load-password"
            await admin.required("POST", "/auth/register", json={"email": login + "@example.com", "login": login,
                "password": password, "password_confirmation": password, "personal_data_consent": True})
            pending = await admin.required("GET", "/users/pending")
            user = next(item for item in pending if item["login"] == login)
            await admin.required("POST", f"/users/{user['id']}/approve")
            worker = Client(self, login, password)
            self.clients.append(worker)
            await worker.login_user()
        semaphore = asyncio.Semaphore(5)
        async def seed(index):
            async with semaphore:
                worker = self.clients[1 + index % (len(self.clients) - 1)]
                await admin.required("POST", "/tasks", json={"title": f"{prefix}-seed-{index}",
                                                           "assignee_id": worker.user_id})
        await asyncio.gather(*(seed(index) for index in range(self.args.seed_tasks)))
        self.result["seed_tasks_created"] = self.args.seed_tasks
        self.result["roles"] = {"ADMIN": 1, "WORKER": len(self.clients) - 1}

    async def connect(self):
        for client in self.clients:
            client.socket_task = asyncio.create_task(client.listen())
        try:
            await asyncio.wait_for(asyncio.gather(*(c.connected.wait() for c in self.clients)), timeout=10)
        except asyncio.TimeoutError:
            self.metrics.errors["handshake gate failed"] += 1
        self.result["clients_connected_at_gate"] = sum(c.live for c in self.clients)
        if not all(c.live for c in self.clients):
            raise RuntimeError("Не все клиенты одновременно подключены")

    async def workload(self, seconds):
        started = time.perf_counter()
        deadline = started + seconds
        barrier = asyncio.Barrier(len(self.clients))
        async def read_worker(client):
            await barrier.wait()
            iteration, next_tick = 0, time.perf_counter()
            while time.perf_counter() < deadline:
                if not client.live:
                    self.metrics.errors["inactive websocket during worker request"] += 1
                await client.request("GET", "/tasks" if iteration % 2 == 0 else "/statistics/me")
                iteration += 1
                next_tick += self.args.interval
                await asyncio.sleep(max(0, next_tick - time.perf_counter()))
        async def events():
            await barrier.wait()
            index, admin = 0, self.clients[0]
            while time.perf_counter() < deadline:
                target = self.clients[1 + index % (len(self.clients) - 1)]
                async def mutate(client, method, path, names, **kwargs):
                    before = time.perf_counter()
                    response = await client.request(method, path, **kwargs)
                    if response is None or not response.is_success:
                        return None
                    task_id = response.json()["id"] if method == "POST" else int(path.rsplit("/", 1)[-1])
                    await asyncio.gather(*(self.inbox.expect(c.user_id, name, task_id, before, self.metrics)
                                           for c in (admin, target) for name in names))
                    return task_id
                task_id = await mutate(admin, "POST", "/tasks", ["task.created"],
                    json={"title": f"load-cycle-{uuid.uuid4().hex[:12]}", "assignee_id": target.user_id})
                if task_id:
                    path = f"/tasks/{task_id}"
                    await mutate(admin, "PATCH", path, ["task.updated"], json={"description": "Изменение под нагрузкой"})
                    await mutate(target, "PATCH", path, ["task.updated", "task.status_changed"], json={"status_code": "IN_PROGRESS"})
                    await mutate(admin, "DELETE", path, ["task.deleted"])
                await admin.request("GET", "/tasks")
                await admin.request("GET", "/statistics/admin")
                index += 1
                await asyncio.sleep(self.args.event_interval)
        await asyncio.gather(*(read_worker(c) for c in self.clients[1:]), events())
        return time.perf_counter() - started

    async def run(self):
        try:
            print(f"Preparing {self.args.clients} clients and {self.args.seed_tasks} tasks", file=sys.stderr, flush=True)
            await self.prepare()
            await self.connect()
            print(f"Connected {len(self.clients)} sockets; workload warmup", file=sys.stderr, flush=True)
            await self.workload(self.args.warmup)
            self.metrics.reset()
            self.inbox.events.clear()
            self.measuring = True
            print(f"Measuring {self.args.duration:g} seconds", file=sys.stderr, flush=True)
            self.result["duration_measured_seconds"] = await self.workload(self.args.duration)
            self.result["clients_connected_at_end"] = sum(c.live for c in self.clients)
        except Exception as exc:
            self.result["failure"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        finally:
            self.measuring = False
            self.closing = True
            for client in self.clients:
                if client.socket_task:
                    client.socket_task.cancel()
            await asyncio.gather(*(c.socket_task for c in self.clients if c.socket_task), return_exceptions=True)
            await asyncio.gather(*(c.http.aclose() for c in self.clients))
        self.result.update({"api": {key: describe(values) for key, values in self.metrics.api.items()},
            "websocket": {key: describe(values) for key, values in self.metrics.ws.items()},
            "websocket_all": describe([v for values in self.metrics.ws.values() for v in values]),
            "expected_events": self.metrics.expected, "received_events": self.metrics.received,
            "missing_events": self.metrics.missing, "errors": dict(self.metrics.errors),
            "violations_over_2s": dict(self.metrics.violations)})
        required_routes = {"GET /tasks", "GET /statistics/me", "GET /statistics/admin", "POST /tasks", "PATCH /tasks/{id}", "DELETE /tasks/{id}"}
        required_events = {"task.created", "task.updated", "task.status_changed", "task.deleted"}
        self.result["coverage_complete"] = required_routes <= self.metrics.api.keys() and required_events <= self.metrics.ws.keys()
        requests = sum(len(values) for values in self.metrics.api.values())
        self.result["measured_requests"] = requests
        elapsed = self.result.get("duration_measured_seconds", 0)
        self.result["requests_per_second"] = requests / elapsed if elapsed else 0
        self.result["passed"] = bool(not self.result.get("failure") and self.metrics.api and self.metrics.expected
            and not self.metrics.errors and not self.metrics.missing and not self.metrics.violations
            and self.result["coverage_complete"]
            and self.result.get("clients_connected_at_end") == self.args.clients)
        return self.result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--admin-login", default="admin")
    parser.add_argument("--admin-password", required=True)
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--duration", type=float, default=180)
    parser.add_argument("--warmup", type=float, default=10)
    parser.add_argument("--interval", type=float, default=1)
    parser.add_argument("--event-interval", type=float, default=1)
    parser.add_argument("--seed-tasks", type=int, default=1000)
    parser.add_argument("--allow-write", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    parsed = urlsplit(args.base_url)
    if not args.allow_write or parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.path not in {"", "/"}:
        parser.error("Нужны --allow-write и loopback base URL без пути; используйте отдельный тестовый сервер")
    if args.clients < 2 or args.seed_tasks < 0 or min(args.duration, args.interval, args.event_interval) <= 0 or args.warmup < 0:
        parser.error("Неверные параметры количества клиентов, задач или длительности")
    result = asyncio.run(Runner(args).run())
    encoded = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
