"""Work-order definitions and saved lighter-part recipes for the MES."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


COMPONENT_NAMES = ("shell", "fuel chamber", "valve", "ignition module")
BASE_DEFECT_RATE = {name: 0.04 for name in COMPONENT_NAMES}

PART_CATALOG: dict[str, dict[str, float]] = {
    "shell": {
        "Standard shell": 1.0,
        "Reinforced shell": 0.7,
        "Premium shell": 0.45,
    },
    "fuel chamber": {
        "Standard chamber": 1.0,
        "Precision chamber": 0.7,
        "Premium chamber": 0.45,
    },
    "valve": {
        "Standard valve": 1.0,
        "Precision valve": 0.65,
        "Premium valve": 0.4,
    },
    "ignition module": {
        "Standard ignition module": 1.0,
        "Enhanced ignition module": 0.65,
        "Premium ignition module": 0.4,
    },
}

DEFAULT_PARTS = {
    "shell": "Standard shell",
    "fuel chamber": "Standard chamber",
    "valve": "Standard valve",
    "ignition module": "Standard ignition module",
}

PRESETS_FILE = Path(__file__).with_name("wo_presets.json")
BUILTIN_PRESETS = {
    "Regular Lighter": dict(DEFAULT_PARTS),
    "Premium Lighter": {
        "shell": "Premium shell",
        "fuel chamber": "Premium chamber",
        "valve": "Premium valve",
        "ignition module": "Premium ignition module",
    },
    "Precision Lighter": {
        "shell": "Reinforced shell",
        "fuel chamber": "Precision chamber",
        "valve": "Precision valve",
        "ignition module": "Enhanced ignition module",
    },
}


@dataclass
class WorkOrder:
    """A target quantity and part-variant recipe for one production batch."""

    order_number: int
    name: str
    quantity: int
    parts: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_PARTS))

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if self.order_number < 1:
            raise ValueError("Work-order numbers must be positive")
        if not self.name:
            raise ValueError("Work-order name cannot be empty")
        if self.quantity < 1:
            raise ValueError("Work-order quantity must be positive")
        if set(self.parts) != set(COMPONENT_NAMES):
            raise ValueError("A work order must specify all four lighter components")
        for component, variant in self.parts.items():
            if variant not in PART_CATALOG[component]:
                raise ValueError(f"Unknown {component} variant: {variant}")

    def part(self, component: str) -> str:
        return self.parts[component]

    def defect_multiplier(self, component: str) -> float:
        return PART_CATALOG[component][self.part(component)]

    def multipliers(self) -> dict[str, float]:
        return {name: self.defect_multiplier(name) for name in COMPONENT_NAMES}

    def parts_summary(self) -> str:
        return "  |  ".join(
            f"{component.title()}: {self.part(component)}"
            for component in COMPONENT_NAMES
        )


def _validate_parts(name: str, parts: object) -> dict[str, str]:
    if not isinstance(parts, dict):
        raise ValueError(f"Recipe {name!r} must contain a component mapping")
    normalized = {component: parts.get(component) for component in COMPONENT_NAMES}
    for component, variant in normalized.items():
        if not isinstance(variant, str) or variant not in PART_CATALOG[component]:
            raise ValueError(f"Recipe {name!r} has an invalid {component} variant")
    return normalized


def load_presets() -> dict[str, dict[str, str]]:
    """Load built-in recipes plus user recipes saved beside this module."""
    presets = {name: dict(parts) for name, parts in BUILTIN_PRESETS.items()}
    if not PRESETS_FILE.exists():
        return presets
    try:
        with PRESETS_FILE.open("r", encoding="utf-8") as file:
            saved = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read lighter recipes from {PRESETS_FILE}: {exc}") from exc
    if not isinstance(saved, dict):
        raise ValueError(f"Recipe file {PRESETS_FILE} must contain a JSON object")
    for name, parts in saved.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Saved recipe names must be non-empty strings")
        presets[name] = _validate_parts(name, parts)
    return presets


def save_preset(name: str, parts: dict[str, str]) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Recipe name cannot be empty")
    presets = load_presets()
    presets[name] = _validate_parts(name, parts)
    try:
        with PRESETS_FILE.open("w", encoding="utf-8") as file:
            json.dump(presets, file, indent=2)
    except OSError as exc:
        raise RuntimeError(f"Could not save lighter recipe to {PRESETS_FILE}: {exc}") from exc


def delete_preset(name: str) -> None:
    if name in BUILTIN_PRESETS:
        raise ValueError("Built-in recipes cannot be deleted")
    presets = load_presets()
    presets.pop(name, None)
    try:
        with PRESETS_FILE.open("w", encoding="utf-8") as file:
            json.dump(presets, file, indent=2)
    except OSError as exc:
        raise RuntimeError(f"Could not save lighter recipes to {PRESETS_FILE}: {exc}") from exc


def default_work_orders() -> list[WorkOrder]:
    """Provide a ready-to-run queue with standard, premium, and precision lots."""
    return [
        WorkOrder(order_number, name, 10, dict(parts))
        for order_number, (name, parts) in enumerate(BUILTIN_PRESETS.items(), start=1)
    ]
