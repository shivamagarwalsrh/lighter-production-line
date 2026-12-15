"""MES state, production counters, and lighter genealogy records."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from threading import RLock

from prod import Lighter
from work_orders import WorkOrder


class LineStatus(Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    DONE = "DONE"
    STOPPED = "STOPPED"
    FAULTED = "FAULTED"


@dataclass
class LineData:
    order_number: int = 0
    name: str = ""
    target: int = 0
    produced: int = 0
    rejected: int = 0
    status: LineStatus = LineStatus.IDLE
    parts: dict[str, str] = field(default_factory=dict)

    def yield_pct(self) -> float:
        total = self.produced + self.rejected
        return round(self.produced / total * 100, 1) if total else 0.0

    def target_met(self) -> bool:
        return self.target > 0 and self.produced >= self.target


class MES:
    """Thread-safe work-order totals and finished-unit traceability."""

    def __init__(self) -> None:
        self.lines: dict[int, LineData] = {}
        self.genealogy: list[Lighter] = []
        self._lock = RLock()

    def configure(self, work_orders: list[WorkOrder]) -> None:
        with self._lock:
            self.lines = {
                order.order_number: LineData(
                    order_number=order.order_number,
                    name=order.name,
                    target=order.quantity,
                    parts=dict(order.parts),
                )
                for order in work_orders
            }

    def set_target(self, order_number: int, target: int) -> None:
        if target < 1:
            raise ValueError("Work-order target must be positive")
        with self._lock:
            self.lines[order_number].target = target

    def reset_line(self, order_number: int) -> None:
        with self._lock:
            data = self.lines[order_number]
            data.produced = 0
            data.rejected = 0
            data.status = LineStatus.IDLE

    def record_produced(self, order_number: int) -> bool:
        with self._lock:
            data = self.lines[order_number]
            data.produced += 1
            if data.target_met():
                data.status = LineStatus.DONE
                return True
            return False

    def record_rejected(self, order_number: int) -> None:
        with self._lock:
            self.lines[order_number].rejected += 1

    def set_status(self, order_number: int, status: LineStatus) -> None:
        with self._lock:
            data = self.lines[order_number]
            if data.status is not LineStatus.DONE or status is LineStatus.FAULTED:
                data.status = status

    def record_genealogy(self, lighter: Lighter) -> None:
        with self._lock:
            self.genealogy.append(lighter)

    def data(self, order_number: int) -> LineData:
        with self._lock:
            data = self.lines[order_number]
            return LineData(
                order_number=data.order_number,
                name=data.name,
                target=data.target,
                produced=data.produced,
                rejected=data.rejected,
                status=data.status,
                parts=dict(data.parts),
            )

    def snapshot(self) -> tuple[list[LineData], list[Lighter]]:
        with self._lock:
            lines = [
                LineData(
                    order_number=data.order_number,
                    name=data.name,
                    target=data.target,
                    produced=data.produced,
                    rejected=data.rejected,
                    status=data.status,
                    parts=dict(data.parts),
                )
                for data in self.lines.values()
            ]
            return lines, list(self.genealogy)

    def clear_history(self) -> None:
        with self._lock:
            self.genealogy.clear()
