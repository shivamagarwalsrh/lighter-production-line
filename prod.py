"""Backend simulation for a small consumer-lighter assembly line.

The simulation models four abstract subassemblies, quality gates, final safety
inspection, packaging, and optional InfluxDB telemetry. It does not model
flammable materials or manufacturing process parameters.
"""

from __future__ import annotations

import json
import os
import random
import signal
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, auto
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


class Quality(Enum):
    PASS = auto()
    DEFECTIVE = auto()


class MachineState(Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    FAULTED = "FAULTED"


@dataclass
class Component:
    name: str
    serial: int
    quality: Quality
    defect_reason: str | None = None


@dataclass
class Lighter:
    serial: int
    components: dict[str, Component]
    quality: Quality
    defect_reason: str | None = None
    packaged: bool = False


class Station(ABC):
    def __init__(self, name: str, defect_rate: float = 0.0):
        self.name = name
        self.defect_rate = defect_rate
        self.processed = 0
        self.rejected = 0

    @abstractmethod
    def process(self, item):
        raise NotImplementedError

    def reset(self) -> None:
        self.processed = 0
        self.rejected = 0


class ComponentMaker(Station):
    DEFECT_REASONS = (
        "Visual inspection failed",
        "Fit check outside acceptance range",
    )

    def __init__(self, component_name: str, defect_rate: float = 0.04):
        super().__init__(f"Form {component_name}", defect_rate)
        self.component_name = component_name

    def process(self, _item=None) -> Component:
        self.processed += 1
        defective = random.random() < self.defect_rate
        return Component(
            name=self.component_name,
            serial=self.processed,
            quality=Quality.DEFECTIVE if defective else Quality.PASS,
            defect_reason=random.choice(self.DEFECT_REASONS) if defective else None,
        )


class QualityControl(Station):
    def __init__(self, component_name: str):
        super().__init__(f"Inspect {component_name}")

    def process(self, component: Component) -> Component | None:
        self.processed += 1
        if component.quality is Quality.DEFECTIVE:
            self.rejected += 1
            return None
        return component


class AssemblyStation(Station):
    def __init__(self, defect_rate: float = 0.02):
        super().__init__("Lighter assembly", defect_rate)

    def process(self, components: dict[str, Component]) -> Lighter:
        self.processed += 1
        defective = random.random() < self.defect_rate
        return Lighter(
            serial=self.processed,
            components=components,
            quality=Quality.DEFECTIVE if defective else Quality.PASS,
            defect_reason="Assembly fit check failed" if defective else None,
        )


class SafetyInspection(Station):
    def __init__(self):
        super().__init__("Final safety inspection")

    def process(self, lighter: Lighter) -> Lighter | None:
        self.processed += 1
        if lighter.quality is Quality.DEFECTIVE:
            self.rejected += 1
            return None
        if len(lighter.components) != len(ProductionLine.COMPONENT_NAMES):
            self.rejected += 1
            lighter.defect_reason = "Required subassembly missing"
            return None
        return lighter


class Packaging(Station):
    def __init__(self):
        super().__init__("Packaging")

    def process(self, lighter: Lighter) -> Lighter:
        self.processed += 1
        lighter.packaged = True
        return lighter


class InfluxTelemetry:
    """Write production snapshots to an InfluxDB 2.x bucket."""

    def __init__(self, url: str, token: str, org: str, bucket: str):
        parsed_url = urlsplit(url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise ValueError("INFLUX_URL must be an http or https URL")
        if not token or not org or not bucket:
            raise ValueError("InfluxDB token, organization, and bucket are required")
        self.write_url = (
            f"{url.rstrip('/')}/api/v2/write?"
            f"{urlencode({'org': org, 'bucket': bucket, 'precision': 'ns'})}"
        )
        self.token = token

    def write_snapshot(
        self,
        state: MachineState,
        parts_produced: int,
        shipped: int,
        rejected: int,
        station_metrics: dict[str, int] | None = None,
    ) -> None:
        timestamp = time.time_ns()
        fields = {
            "parts_produced": parts_produced,
            "shipped": shipped,
            "rejected": rejected,
            **(station_metrics or {}),
        }
        numeric_fields = ",".join(
            f"{name}={value}i" for name, value in fields.items()
        )
        line = (
            "lighter_line,product=lighter "
            f'machine_state="{state.value}",{numeric_fields} {timestamp}'
        )
        request = Request(
            self.write_url,
            data=line.encode("utf-8"),
            headers={
                "Authorization": f"Token {self.token}",
                "Content-Type": "text/plain; charset=utf-8",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=3) as response:
                if response.status not in (200, 204):
                    raise RuntimeError(
                        f"InfluxDB write returned unexpected HTTP {response.status}"
                    )
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError(f"InfluxDB telemetry write failed: {exc}") from exc


def telemetry_from_environment() -> InfluxTelemetry | None:
    """Return telemetry when configured; reject incomplete configuration."""
    names = ("INFLUX_URL", "INFLUX_TOKEN", "INFLUX_ORG", "INFLUX_BUCKET")
    values = {name: os.environ.get(name, "").strip() for name in names}
    configured = [bool(value) for value in values.values()]
    if not any(configured):
        return None
    if not all(configured):
        missing = ", ".join(name for name, value in values.items() if not value)
        raise ValueError(f"Incomplete InfluxDB configuration; missing: {missing}")
    return InfluxTelemetry(
        url=values["INFLUX_URL"],
        token=values["INFLUX_TOKEN"],
        org=values["INFLUX_ORG"],
        bucket=values["INFLUX_BUCKET"],
    )


EventCallback = Callable[[dict[str, object]], None]
CycleDelay = float | Callable[[], float]


class ProductionLine:
    """Run the four-subassembly lighter line until stopped or target is met."""

    COMPONENT_NAMES = ("shell", "fuel chamber", "valve", "ignition module")
    STAGE_KEYS = {
        "shell": "shell",
        "fuel chamber": "chamber",
        "valve": "valve",
        "ignition module": "ignition",
    }

    def __init__(self, telemetry: InfluxTelemetry | None = None):
        self.telemetry = telemetry
        self.makers = {name: ComponentMaker(name) for name in self.COMPONENT_NAMES}
        self.qcs = {name: QualityControl(name) for name in self.COMPONENT_NAMES}
        self.assembly = AssemblyStation()
        self.safety_inspection = SafetyInspection()
        self.packaging = Packaging()
        self.shipped: list[Lighter] = []
        self.parts_produced = 0
        self.rejected = 0
        self.state = MachineState.IDLE

    def _emit(
        self,
        event: dict[str, object],
        callback: EventCallback | None,
        *,
        write_telemetry: bool = False,
    ) -> None:
        if callback is not None:
            callback(event)
        if write_telemetry and self.telemetry is not None:
            self.telemetry.write_snapshot(
                self.state,
                self.parts_produced,
                len(self.shipped),
                self.rejected,
                self._telemetry_metrics(),
            )

    def _telemetry_metrics(self) -> dict[str, int]:
        metrics = {
            f"component_{self.STAGE_KEYS[name]}_formed": maker.processed
            for name, maker in self.makers.items()
        }
        metrics.update(
            {
                f"component_{self.STAGE_KEYS[name]}_rejected": qc.rejected
                for name, qc in self.qcs.items()
            }
        )
        metrics.update(
            {
                "assembly_attempts": self.assembly.processed,
                "safety_inspected": self.safety_inspection.processed,
                "safety_rejected": self.safety_inspection.rejected,
                "packaged": self.packaging.processed,
            }
        )
        return metrics

    def _stage(
        self,
        key: str,
        component: str,
        stop_event,
        callback: EventCallback | None,
        delay: CycleDelay,
    ) -> bool:
        self._emit(
            {"type": "stage", "stage": key, "component": component},
            callback,
        )
        wait_seconds = delay() if callable(delay) else delay
        if wait_seconds < 0:
            raise ValueError("cycle_delay must not be negative")
        return not stop_event.wait(wait_seconds)

    def _record_rejection(
        self,
        item: str,
        station: str,
        reason: str,
        callback: EventCallback | None,
    ) -> None:
        self.rejected += 1
        self._emit(
            {
                "type": "rejected",
                "item": item,
                "station": station,
                "reason": reason,
                **self._metrics(),
            },
            callback,
            write_telemetry=True,
        )

    def _metrics(self) -> dict[str, int]:
        return {
            "parts_produced": self.parts_produced,
            "shipped": len(self.shipped),
            "rejected": self.rejected,
        }

    def _make_good_component(
        self,
        name: str,
        stop_event,
        callback: EventCallback | None,
        delay: CycleDelay,
    ) -> Component | None:
        stage_name = self.STAGE_KEYS[name]
        while not stop_event.is_set():
            if not self._stage(f"make_{stage_name}", name, stop_event, callback, delay):
                return None
            component = self.makers[name].process()
            self.parts_produced += 1
            self._emit(
                {"type": "metrics", **self._metrics()},
                callback,
                write_telemetry=True,
            )

            if not self._stage(f"inspect_{stage_name}", name, stop_event, callback, delay):
                return None
            inspected = self.qcs[name].process(component)
            if inspected is not None:
                return inspected
            self._record_rejection(
                item=f"{name.title()} #{component.serial}",
                station=f"Inspection — {name}",
                reason=component.defect_reason or "Component inspection failed",
                callback=callback,
            )
        return None

    def run(
        self,
        stop_event,
        on_event: EventCallback | None = None,
        *,
        target: int | None = None,
        cycle_delay: CycleDelay = 0.12,
    ) -> None:
        """Run production; exceptions are surfaced as HMI fault events."""
        if not callable(cycle_delay) and cycle_delay < 0:
            raise ValueError("cycle_delay must not be negative")
        self.state = MachineState.RUNNING
        try:
            self._emit(
                {"type": "state", "state": self.state.value},
                on_event,
                write_telemetry=True,
            )
            while not stop_event.is_set() and (
                target is None or len(self.shipped) < target
            ):
                components: dict[str, Component] = {}
                for name in self.COMPONENT_NAMES:
                    component = self._make_good_component(
                        name, stop_event, on_event, cycle_delay
                    )
                    if component is None:
                        break
                    components[name] = component
                if stop_event.is_set() or len(components) != len(self.COMPONENT_NAMES):
                    break

                if not self._stage("assembly", "lighter", stop_event, on_event, cycle_delay):
                    break
                lighter = self.assembly.process(components)
                if not self._stage(
                    "safety", "lighter", stop_event, on_event, cycle_delay
                ):
                    break
                inspected = self.safety_inspection.process(lighter)
                if inspected is None:
                    self._record_rejection(
                        item=f"Lighter #{lighter.serial}",
                        station="Final safety inspection",
                        reason=lighter.defect_reason or "Safety inspection failed",
                        callback=on_event,
                    )
                    continue

                if not self._stage("packaging", "lighter", stop_event, on_event, cycle_delay):
                    break
                if not self._stage("dispatch", "lighter", stop_event, on_event, cycle_delay):
                    break
                packaged = self.packaging.process(inspected)
                self.shipped.append(packaged)
                self._emit(
                    {"type": "shipped", **self._metrics()},
                    on_event,
                    write_telemetry=True,
                )

            self.state = MachineState.STOPPED
            self._emit(
                {"type": "state", "state": self.state.value},
                on_event,
                write_telemetry=True,
            )
        except Exception as exc:
            self.state = MachineState.FAULTED
            self._emit(
                {"type": "fault", "message": str(exc), "state": self.state.value},
                on_event,
            )
            if on_event is None:
                raise

    def reset(self) -> None:
        if self.state is MachineState.RUNNING:
            raise RuntimeError("Stop the production line before resetting it")
        for station in (
            *self.makers.values(),
            *self.qcs.values(),
            self.assembly,
            self.safety_inspection,
            self.packaging,
        ):
            station.reset()
        self.shipped.clear()
        self.parts_produced = 0
        self.rejected = 0
        self.state = MachineState.IDLE

    def report(self) -> str:
        lines = ["Production summary"]
        lines.extend(
            f"{station.name:<25} processed={station.processed:<4} rejected={station.rejected}"
            for station in (
                *self.makers.values(),
                *self.qcs.values(),
                self.assembly,
                self.safety_inspection,
                self.packaging,
            )
        )
        lines.append(
            f"Parts produced: {self.parts_produced} | "
            f"Rejected: {self.rejected} | Shipped: {len(self.shipped)}"
        )
        return "\n".join(lines)


if __name__ == "__main__":
    random.seed(42)
    target_value = os.environ.get("LIGHTER_TARGET", "5").strip()
    target = int(target_value) if target_value else None
    if target is not None and target < 0:
        raise ValueError("LIGHTER_TARGET must not be negative")
    cycle_delay = float(os.environ.get("LIGHTER_CYCLE_DELAY", "0.12"))
    stop_event = threading.Event()
    signal.signal(signal.SIGINT, lambda _signum, _frame: stop_event.set())
    signal.signal(signal.SIGTERM, lambda _signum, _frame: stop_event.set())
    line = ProductionLine(telemetry=telemetry_from_environment())

    def log_event(event: dict[str, object]) -> None:
        if event.get("type") in {"metrics", "rejected", "shipped", "state", "fault"}:
            print(json.dumps(event, sort_keys=True), flush=True)

    line.run(
        stop_event,
        on_event=log_event,
        target=target,
        cycle_delay=cycle_delay,
    )
    if line.state is MachineState.FAULTED:
        raise RuntimeError("Production line stopped in FAULTED state")
    print(line.report())
