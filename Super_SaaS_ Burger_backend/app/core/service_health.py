"""Bounded, process-local telemetry for a small allowlist of support flows."""

from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
import time
from uuid import UUID

FLOWS = ("pdv", "menu", "checkout")
WINDOW_MINUTES = 15


def _stamp(value: float) -> str:
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


@dataclass
class Bucket:
    minute: int
    ok: int = 0
    errors: int = 0
    total_ms: float = 0


@dataclass
class FlowMetrics:
    buckets: deque[Bucket] = field(default_factory=lambda: deque(maxlen=WINDOW_MINUTES))
    last_ok: float | None = None
    last_error: tuple[float, int, str | None] | None = None

    def observe(self, now: float, status: int, duration_ms: float, request_id: str | None):
        minute = int(now // 60)
        if not self.buckets or self.buckets[-1].minute != minute:
            self.buckets.append(Bucket(minute))
        bucket = self.buckets[-1]
        bucket.total_ms += duration_ms
        if status >= 500:
            bucket.errors += 1
            self.last_error = (now, status, request_id)
        else:
            bucket.ok += 1
            self.last_ok = now

    def snapshot(self, now: float):
        since = int(now // 60) - WINDOW_MINUTES + 1
        recent = [item for item in self.buckets if item.minute >= since]
        ok = sum(item.ok for item in recent)
        errors = sum(item.errors for item in recent)
        total = ok + errors
        if errors >= 3 and not ok:
            status = "failure"
        elif errors >= 3 and errors / total >= 0.2:
            status = "unstable"
        elif ok:
            status = "operational"
        elif errors:
            status = "observing"
        else:
            status = "idle"
        last_error = self.last_error
        return {
            "status": status, "successes": ok, "errors": errors,
            "average_ms": round(sum(item.total_ms for item in recent) / total, 1) if total else None,
            "last_success_at": _stamp(self.last_ok) if self.last_ok is not None else None,
            "last_failure": {"at": _stamp(last_error[0]), "code": last_error[1], "reference": last_error[2]}
            if last_error is not None else None,
        }


class ServiceHealth:
    def __init__(self, max_stores: int = 1024):
        self._lock = Lock()
        self._max_stores = max_stores
        self._global = {flow: FlowMetrics() for flow in FLOWS}
        self._stores: OrderedDict[int, dict[str, FlowMetrics]] = OrderedDict()

    def observe(self, flow: str, store_id: int, status: int, duration_ms: float, request_id: str):
        if flow not in self._global or store_id <= 0 or not (200 <= status < 300 or 500 <= status <= 599):
            return
        reference = None
        if status >= 500 and len(request_id) == 36:
            try:
                reference = str(UUID(request_id))
            except ValueError:
                pass
        with self._lock:
            now = time.time()
            self._global[flow].observe(now, status, duration_ms, reference)
            store = self._stores.get(store_id)
            if store is None:
                if len(self._stores) >= self._max_stores:
                    self._stores.popitem(last=False)
                store = {}
                self._stores[store_id] = store
            self._stores.move_to_end(store_id)
            metric = store.get(flow)
            if metric is None:
                metric = store[flow] = FlowMetrics()
            metric.observe(now, status, duration_ms, reference)

    def snapshot(self, store_id: int | None = None):
        with self._lock:
            now = time.time()
            metrics = self._global if store_id is None else self._stores.get(store_id, {})
            return {flow: (metrics.get(flow) or FlowMetrics()).snapshot(now) for flow in FLOWS}


service_health = ServiceHealth()
