"""Lighter MES: work-order queue, live line state, genealogy, and PDF reports."""

from __future__ import annotations

import queue
import random
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from mes import LineData, LineStatus, MES
from prod import Lighter, ProductionLine, telemetry_from_environment
from work_orders import (
    COMPONENT_NAMES,
    PART_CATALOG,
    WorkOrder,
    default_work_orders,
    load_presets,
    save_preset,
)


BG = "#f3f4ef"
CARD = "#ffffff"
INK = "#20342a"
MUTED = "#718078"
FOREST = "#193b2d"
GREEN = "#3e8b63"
LIME = "#c5e87c"
ORANGE = "#ec8054"
RED = "#bf554a"
PURPLE = "#8472c5"
LINE = "#d9e1d9"
HEADER = "#193b2d"
MAX_ORDERS = 6
BASE_CYCLE_DELAY = 0.12
MIN_SPEED_PERCENT = 25
MAX_SPEED_PERCENT = 200

COMPONENT_COLORS = {
    "shell": "#dce9b9",
    "fuel chamber": "#b9e2d4",
    "valve": "#f6d5aa",
    "ignition module": "#d7d0f1",
    "lighter": "#f2c65d",
}
LANE_Y = dict(zip(COMPONENT_NAMES, (42, 87, 132, 177)))
CENTRE_Y = 110
STAGE_KEYS = {
    "shell": "shell",
    "fuel chamber": "chamber",
    "valve": "valve",
    "ignition module": "ignition",
}
STAGE_X = {
    "assembly": 620,
    "safety": 790,
    "packaging": 945,
    "dispatch": 1070,
}


def _button(parent, text: str, command, *, background: str, foreground: str) -> tk.Button:
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=background,
        fg=foreground,
        activebackground=background,
        activeforeground=foreground,
        font=("Helvetica", 9, "bold"),
        padx=12,
        pady=8,
        relief="flat",
        borderwidth=0,
        cursor="hand2",
    )


class ProductionLinePanel(tk.Frame):
    """Current work order, live flow diagram, line counters, and queue preview."""

    def __init__(self, parent: tk.Widget, on_start, on_stop):
        super().__init__(
            parent,
            bg=CARD,
            highlightbackground=LINE,
            highlightthickness=1,
            padx=14,
            pady=12,
        )
        self._on_start = on_start
        self._on_stop = on_stop
        self._active_stage: str | None = None
        self._stage_items: dict[str, tuple[int, int]] = {}
        self._build()

    def _build(self) -> None:
        heading = tk.Frame(self, bg=CARD)
        heading.pack(fill="x")
        tk.Label(
            heading, text="ACTIVE PRODUCTION ORDER", bg=CARD, fg=MUTED,
            font=("Helvetica", 8, "bold"),
        ).pack(side="left")
        self._status_var = tk.StringVar(value=LineStatus.IDLE.value)
        tk.Label(
            heading, textvariable=self._status_var, bg=CARD, fg=GREEN,
            font=("Helvetica", 9, "bold"),
        ).pack(side="right")

        order_row = tk.Frame(self, bg=CARD)
        order_row.pack(fill="x", pady=(8, 2))
        self._current_name_var = tk.StringVar(value="No active order")
        tk.Label(
            order_row, textvariable=self._current_name_var, bg=CARD, fg=INK,
            font=("Helvetica", 14, "bold"),
        ).pack(side="left")
        self._target_var = tk.StringVar(value="Target: —")
        tk.Label(
            order_row, textvariable=self._target_var, bg=CARD, fg=MUTED,
            font=("Helvetica", 9, "bold"),
        ).pack(side="right")
        self._parts_var = tk.StringVar()
        tk.Label(
            self, textvariable=self._parts_var, bg=CARD, fg=MUTED,
            font=("Helvetica", 8), anchor="w",
        ).pack(fill="x", pady=(0, 9))

        self._canvas = tk.Canvas(
            self, width=1120, height=220, bg="#f8faf6", highlightthickness=0,
        )
        self._canvas.pack(fill="x", pady=(0, 8))
        self._draw_pipeline()

        footer = tk.Frame(self, bg=CARD)
        footer.pack(fill="x")
        self._progress_var = tk.StringVar(value="Produced 0 / 0")
        self._rejected_var = tk.StringVar(value="Rejected 0")
        self._yield_var = tk.StringVar(value="Yield —")
        for variable, color in (
            (self._progress_var, GREEN),
            (self._rejected_var, ORANGE),
            (self._yield_var, INK),
        ):
            tk.Label(
                footer, textvariable=variable, bg=CARD, fg=color,
                font=("Helvetica", 9, "bold"),
            ).pack(side="left", padx=(0, 20))
        self._start_button = _button(
            footer, "START QUEUE", self._on_start,
            background=LIME, foreground=FOREST,
        )
        self._start_button.pack(side="right", padx=(8, 0))
        self._stop_button = _button(
            footer, "STOP", self._on_stop,
            background="#efb09d", foreground="#512d25",
        )
        self._stop_button.pack(side="right")
        self._stop_button.configure(state="disabled")

        next_row = tk.Frame(self, bg="#edf2ed", padx=10, pady=8)
        next_row.pack(fill="x", pady=(10, 0))
        tk.Label(
            next_row, text="UP NEXT", bg="#edf2ed", fg=MUTED,
            font=("Helvetica", 8, "bold"),
        ).pack(side="left", padx=(0, 12))
        self._next_var = tk.StringVar(value="Queue is empty")
        tk.Label(
            next_row, textvariable=self._next_var, bg="#edf2ed", fg=INK,
            font=("Helvetica", 9), anchor="w",
        ).pack(side="left", fill="x", expand=True)

    def _draw_pipeline(self) -> None:
        canvas = self._canvas
        lanes = list(LANE_Y.items())
        for component, y in lanes:
            short = component.upper()
            canvas.create_text(
                8, y, text=short, anchor="w", fill=MUTED,
                font=("Helvetica", 7, "bold"),
            )
            canvas.create_line(192, y, 246, y, fill=LINE, width=3)
            canvas.create_line(374, y, 414, y, fill=LINE, width=3)
            canvas.create_line(496, y, 567, CENTRE_Y, fill=LINE, width=2)
            stage_key = STAGE_KEYS[component]
            self._draw_node(f"make_{stage_key}", 135, y, "FORM", COMPONENT_COLORS[component])
            self._draw_node(
                f"inspect_{stage_key}", 310, y, "INSPECT", COMPONENT_COLORS[component]
            )
            self._draw_node(
                f"buffer_{stage_key}", 455, y, "BUFFER",
                COMPONENT_COLORS[component], width=78,
            )

        for label, key, width in (
            ("ASSEMBLY", "assembly", 104),
            ("SAFETY", "safety", 92),
            ("PACK", "packaging", 76),
            ("DISPATCH", "dispatch", 84),
        ):
            x = STAGE_X[key]
            self._draw_node(key, x, CENTRE_Y, label, COMPONENT_COLORS["lighter"], width=width)
        for x1, x2 in ((673, 744), (836, 907), (983, 1028)):
            canvas.create_line(
                x1, CENTRE_Y, x2, CENTRE_Y,
                fill=LINE, width=3, arrow=tk.LAST,
            )

    def _draw_node(
        self, key: str, cx: int, cy: int, label: str, color: str,
        *, width: int = 118,
    ) -> None:
        rect = self._canvas.create_rectangle(
            cx - width // 2, cy - 14, cx + width // 2, cy + 14,
            fill=color, outline=LINE, width=1,
        )
        text = self._canvas.create_text(
            cx, cy, text=label, fill=INK,
            font=("Helvetica", 8, "bold"),
        )
        self._stage_items[key] = (rect, text)

    def begin_order(self, work_order: WorkOrder, data: LineData) -> None:
        self._current_name_var.set(
            f"{work_order.name}  ·  Order #{work_order.order_number}"
        )
        self._target_var.set(f"Target: {work_order.quantity}")
        self._parts_var.set(work_order.parts_summary())
        self._reset_pipeline()
        self.refresh(data)
        self._stop_button.configure(state="normal")

    def show_idle(self) -> None:
        self._current_name_var.set("No active order")
        self._target_var.set("Target: —")
        self._parts_var.set("")
        self._status_var.set(LineStatus.IDLE.value)
        self._progress_var.set("Produced 0 / 0")
        self._rejected_var.set("Rejected 0")
        self._yield_var.set("Yield —")
        self._stop_button.configure(state="disabled")
        self._reset_pipeline()

    def show_queue_complete(self) -> None:
        self._current_name_var.set("Production queue complete")
        self._target_var.set("")
        self._parts_var.set("")
        self._status_var.set(LineStatus.DONE.value)
        self._stop_button.configure(state="disabled")
        self._reset_pipeline()

    def pause_order(self, work_order: WorkOrder, data: LineData) -> None:
        self._current_name_var.set(
            f"{work_order.name}  ·  Order #{work_order.order_number}  ·  paused"
        )
        self.refresh(data)
        self._stop_button.configure(state="disabled")
        self._reset_pipeline()

    def set_next(self, work_order: WorkOrder | None) -> None:
        self._next_var.set(
            "Queue is empty" if work_order is None
            else f"{work_order.name}  ·  Order #{work_order.order_number}  ·  "
                 f"{work_order.quantity} units"
        )

    def enable_start(self, enabled: bool) -> None:
        self._start_button.configure(state="normal" if enabled else "disabled")

    def refresh(self, data: LineData) -> None:
        self._status_var.set(data.status.value)
        self._progress_var.set(f"Produced {data.produced} / {data.target}")
        self._rejected_var.set(f"Rejected {data.rejected}")
        self._yield_var.set(f"Yield {data.yield_pct():.1f}%")

    def highlight_stage(self, stage: str, component: str) -> None:
        self._reset_pipeline()
        if stage not in self._stage_items:
            return
        rect, text = self._stage_items[stage]
        color = COMPONENT_COLORS.get(component, COMPONENT_COLORS["lighter"])
        self._canvas.itemconfigure(rect, fill=color, outline=GREEN, width=2)
        self._canvas.itemconfigure(text, fill=INK)
        self._active_stage = stage

    def _reset_pipeline(self) -> None:
        for rect, text in self._stage_items.values():
            self._canvas.itemconfigure(rect, fill="#ffffff", outline=LINE, width=1)
            self._canvas.itemconfigure(text, fill=INK)
        self._active_stage = None


class OrderRow:
    """Editable work order row with selectable parts and saved recipes."""

    def __init__(
        self,
        parent: tk.Widget,
        work_order: WorkOrder,
        preset_names: list[str],
        on_presets_changed,
    ):
        self._on_presets_changed = on_presets_changed
        self.frame = tk.Frame(
            parent, bg=CARD, padx=10, pady=8,
            highlightbackground=LINE, highlightthickness=1,
        )
        self.frame.pack(fill="x", pady=4)
        self._name_var = tk.StringVar(value=work_order.name)
        self._quantity_var = tk.StringVar(value=str(work_order.quantity))
        self._part_vars = {
            component: tk.StringVar(value=work_order.part(component))
            for component in COMPONENT_NAMES
        }
        heading = tk.Frame(self.frame, bg=CARD)
        heading.pack(fill="x")
        tk.Label(
            heading, text=f"ORDER {work_order.order_number}", bg=CARD, fg=GREEN,
            font=("Helvetica", 8, "bold"),
        ).pack(side="left", padx=(0, 10))
        tk.Entry(
            heading, textvariable=self._name_var, width=27,
            font=("Helvetica", 10), relief="solid", bd=1,
        ).pack(side="left")
        tk.Label(
            heading, text="Target quantity", bg=CARD, fg=MUTED,
            font=("Helvetica", 8, "bold"),
        ).pack(side="left", padx=(16, 5))
        tk.Spinbox(
            heading, from_=1, to=10000, textvariable=self._quantity_var,
            width=8, font=("Helvetica", 10), justify="center",
        ).pack(side="left")

        selectors = tk.Frame(self.frame, bg=CARD)
        selectors.pack(fill="x", pady=(8, 0))
        for column, component in enumerate(COMPONENT_NAMES):
            part_frame = tk.Frame(selectors, bg=CARD)
            part_frame.grid(row=0, column=column, sticky="ew", padx=(0, 8))
            selectors.grid_columnconfigure(column, weight=1)
            tk.Label(
                part_frame, text=component.upper(), bg=CARD, fg=MUTED,
                font=("Helvetica", 7, "bold"),
            ).pack(anchor="w")
            ttk.Combobox(
                part_frame, textvariable=self._part_vars[component],
                values=tuple(PART_CATALOG[component]), state="readonly",
                width=23,
            ).pack(fill="x", pady=(3, 0))

        recipes = tk.Frame(self.frame, bg=CARD)
        recipes.pack(fill="x", pady=(7, 0))
        self._preset_var = tk.StringVar()
        self._preset_box = ttk.Combobox(
            recipes, textvariable=self._preset_var, values=preset_names,
            state="readonly", width=25,
        )
        self._preset_box.pack(side="left")
        _button(
            recipes, "LOAD RECIPE", self._load_preset,
            background="#e8eee8", foreground=INK,
        ).pack(side="left", padx=6)
        _button(
            recipes, "SAVE RECIPE", self._save_preset,
            background="#edf2ed", foreground=INK,
        ).pack(side="left")

    def _load_preset(self) -> None:
        name = self._preset_var.get()
        if not name:
            return
        try:
            parts = load_presets()[name]
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror("Could not load recipe", str(exc), parent=self.frame)
            return
        for component, variable in self._part_vars.items():
            variable.set(parts[component])

    def _save_preset(self) -> None:
        name = simpledialog.askstring(
            "Save recipe", "Name this lighter recipe:", parent=self.frame,
        )
        if name is None:
            return
        try:
            save_preset(name, {name: variable.get()
                               for name, variable in self._part_vars.items()})
        except (OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror("Could not save recipe", str(exc), parent=self.frame)
            return
        self._on_presets_changed()

    def set_preset_names(self, names: list[str]) -> None:
        self._preset_box.configure(values=names)

    def to_work_order(self, order_number: int) -> WorkOrder:
        try:
            quantity = int(self._quantity_var.get())
        except ValueError as exc:
            raise ValueError(f"Order {order_number} needs a whole-number quantity") from exc
        return WorkOrder(
            order_number=order_number,
            name=self._name_var.get(),
            quantity=quantity,
            parts={name: variable.get() for name, variable in self._part_vars.items()},
        )

    def destroy(self) -> None:
        self.frame.destroy()


class WorkOrderDialog(tk.Toplevel):
    """Configure the queue of lighter lots and their part recipes."""

    def __init__(self, parent: tk.Widget, work_orders: list[WorkOrder], on_apply):
        super().__init__(parent)
        self.title("Configure Lighter Work Orders")
        self.configure(bg=BG)
        self.geometry("1080x790")
        self.minsize(1000, 650)
        self.transient(parent)
        self.grab_set()
        self._on_apply = on_apply
        self._rows: list[OrderRow] = []

        tk.Label(
            self, text="WORK ORDER SETUP", bg=BG, fg=INK,
            font=("Helvetica", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            self,
            text="Choose the order quantity and component variants for each production lot.",
            bg=BG, fg=MUTED, font=("Helvetica", 9),
        ).pack(anchor="w", padx=18, pady=(0, 10))

        count_row = tk.Frame(self, bg=BG)
        count_row.pack(fill="x", padx=18, pady=(0, 8))
        tk.Label(
            count_row, text="Number of work orders", bg=BG, fg=INK,
            font=("Helvetica", 9, "bold"),
        ).pack(side="left")
        self._count_var = tk.StringVar(value=str(max(1, len(work_orders))))
        tk.Spinbox(
            count_row, from_=1, to=MAX_ORDERS, width=5,
            textvariable=self._count_var, justify="center",
        ).pack(side="left", padx=8)
        _button(
            count_row, "UPDATE COUNT", self._resize_rows,
            background="#e8eee8", foreground=INK,
        ).pack(side="left")

        self._rows_frame = tk.Frame(self, bg=BG, padx=18)
        self._rows_frame.pack(fill="both", expand=True)
        for work_order in work_orders:
            self._add_row(work_order)

        footer = tk.Frame(self, bg=BG, pady=12)
        footer.pack(fill="x")
        _button(
            footer, "CANCEL", self.destroy,
            background="#efb09d", foreground="#512d25",
        ).pack(side="right", padx=(4, 18))
        _button(
            footer, "APPLY WORK ORDERS", self._apply,
            background=LIME, foreground=FOREST,
        ).pack(side="right", padx=4)

    def _preset_names(self) -> list[str]:
        return sorted(load_presets())

    def _add_row(self, work_order: WorkOrder) -> None:
        self._rows.append(
            OrderRow(
                self._rows_frame, work_order,
                self._preset_names(), self._refresh_preset_lists,
            )
        )

    def _refresh_preset_lists(self) -> None:
        names = self._preset_names()
        for row in self._rows:
            row.set_preset_names(names)

    def _resize_rows(self) -> None:
        try:
            count = int(self._count_var.get())
        except ValueError:
            messagebox.showerror("Invalid count", "Enter a whole number of orders.", parent=self)
            return
        if not 1 <= count <= MAX_ORDERS:
            messagebox.showerror(
                "Invalid count", f"Choose between 1 and {MAX_ORDERS} orders.", parent=self,
            )
            return
        while len(self._rows) < count:
            index = len(self._rows) + 1
            self._add_row(WorkOrder(index, f"Lighter order {index}", 10))
        while len(self._rows) > count:
            self._rows.pop().destroy()
        self._count_var.set(str(count))

    def _apply(self) -> None:
        work_orders: list[WorkOrder] = []
        try:
            for number, row in enumerate(self._rows, start=1):
                work_orders.append(row.to_work_order(number))
        except ValueError as exc:
            messagebox.showerror("Invalid work order", str(exc), parent=self)
            return
        if self._on_apply(work_orders) is False:
            return
        self.destroy()


class MesHMI(tk.Tk):
    """MES control room for queued lighter work orders."""

    def __init__(self):
        super().__init__()
        self.title("Ember Works | Lighter MES")
        self.configure(bg=BG)
        self.geometry("1280x930")
        self.minsize(1100, 780)
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._mes = MES()
        self._events: queue.Queue[dict[str, object]] = queue.Queue()
        self._work_orders = default_work_orders()
        self._mes.configure(self._work_orders)
        self._pending: list[WorkOrder] = []
        self._current_order: WorkOrder | None = None
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._lines_by_order: dict[int, ProductionLine] = {}
        self._rejections: list[dict[str, object]] = []
        self._telemetry = None
        self._speed_lock = threading.Lock()
        self._speed_percent = 100

        self._queue_summary_var = tk.StringVar()
        self._status_var = tk.StringVar(value="READY FOR SHIFT")
        self._build_ui()
        self._reset_queue()
        self.after(60, self._poll)

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=HEADER, padx=22, pady=13)
        header.pack(fill="x")
        identity = tk.Frame(header, bg=HEADER)
        identity.pack(side="left")
        tk.Label(
            identity, text="EMBER / WORKS", bg=HEADER, fg=LIME,
            font=("Helvetica", 9, "bold"),
        ).pack(anchor="w")
        tk.Label(
            identity, text="LIGHTER MES  /  PRODUCTION CONTROL",
            bg=HEADER, fg="#ffffff", font=("Helvetica", 17, "bold"),
        ).pack(anchor="w", pady=(3, 0))
        actions = tk.Frame(header, bg=HEADER)
        actions.pack(side="right")
        _button(
            actions, "DOWNLOAD PDF REPORT", self._download_report,
            background=LIME, foreground=FOREST,
        ).pack(side="left", padx=4)
        _button(
            actions, "CONFIGURE WORK ORDERS", self._open_work_order_dialog,
            background="#ffffff", foreground=FOREST,
        ).pack(side="left", padx=4)

        toolbar = tk.Frame(self, bg="#e8eee8", padx=20, pady=7)
        toolbar.pack(fill="x")
        tk.Label(
            toolbar, textvariable=self._queue_summary_var, bg="#e8eee8",
            fg=INK, font=("Helvetica", 9, "bold"),
        ).pack(side="left")
        tk.Label(
            toolbar, text="LINE SPEED", bg="#e8eee8", fg=MUTED,
            font=("Helvetica", 8, "bold"),
        ).pack(side="left", padx=(24, 6))
        tk.Label(toolbar, text="SLOW", bg="#e8eee8", fg=MUTED,
                 font=("Helvetica", 7, "bold")).pack(side="left")
        self._speed_scale = tk.Scale(
            toolbar, from_=MIN_SPEED_PERCENT, to=MAX_SPEED_PERCENT,
            resolution=5, orient=tk.HORIZONTAL, showvalue=False,
            variable=tk.IntVar(value=self._speed_percent),
            command=self._on_speed_change, bg="#e8eee8", fg=INK,
            troughcolor="#cbd8cc", activebackground=GREEN,
            highlightthickness=0, bd=0, length=250,
        )
        self._speed_scale.pack(side="left", padx=5)
        tk.Label(toolbar, text="FAST", bg="#e8eee8", fg=MUTED,
                 font=("Helvetica", 7, "bold")).pack(side="left")
        self._speed_value_var = tk.StringVar(value="100%")
        tk.Label(
            toolbar, textvariable=self._speed_value_var, bg="#e8eee8",
            fg=GREEN, font=("Helvetica", 9, "bold"), width=6,
        ).pack(side="left", padx=(6, 0))

        body = tk.Frame(self, bg=BG, padx=18, pady=14)
        body.pack(fill="both", expand=True)
        self._line_panel = ProductionLinePanel(body, self._start_queue, self._stop_queue)
        self._line_panel.pack(fill="x")
        self._build_logs(body)

        footer = tk.Frame(body, bg=BG, pady=5)
        footer.pack(fill="x")
        tk.Label(
            footer, textvariable=self._status_var, bg=BG, fg=MUTED,
            font=("Helvetica", 8),
        ).pack(side="left")
        tk.Label(
            footer,
            text="MES records work-order output, quality rejects, and component genealogy",
            bg=BG, fg=MUTED, font=("Helvetica", 8),
        ).pack(side="right")

    def _build_logs(self, parent: tk.Widget) -> None:
        notebook = ttk.Notebook(parent)
        notebook.pack(fill="both", expand=True, pady=(12, 0))
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "MES.Treeview", background=CARD, foreground=INK,
            fieldbackground=CARD, rowheight=23, font=("Helvetica", 9),
        )
        style.configure(
            "MES.Treeview.Heading", background="#e8eee8", foreground=INK,
            font=("Helvetica", 8, "bold"), relief="flat",
        )
        style.map("MES.Treeview", background=[("selected", "#dce9b9")])

        reject_tab = tk.Frame(notebook, bg=CARD, padx=10, pady=10)
        genealogy_tab = tk.Frame(notebook, bg=CARD, padx=10, pady=10)
        notebook.add(reject_tab, text="  Quality / reject log  ")
        notebook.add(genealogy_tab, text="  Genealogy / traceability  ")

        self._reject_tree = self._make_tree(
            reject_tab,
            ("time", "order", "name", "item", "station", "reason"),
            (82, 65, 155, 150, 165, 340),
            7,
        )
        self._genealogy_tree = ttk.Treeview(
            genealogy_tab,
            columns=("variant", "machine", "timestamp", "order"),
            show="tree headings",
            style="MES.Treeview",
            height=8,
        )
        self._genealogy_tree.heading("#0", text="Lighter / component")
        self._genealogy_tree.column("#0", width=250, anchor="w")
        for column, width in (
            ("variant", 220), ("machine", 190), ("timestamp", 180), ("order", 80),
        ):
            self._genealogy_tree.heading(column, text=column.upper())
            self._genealogy_tree.column(column, width=width, anchor="w")
        genealogy_scroll = ttk.Scrollbar(
            genealogy_tab, orient="vertical", command=self._genealogy_tree.yview,
        )
        self._genealogy_tree.configure(yscrollcommand=genealogy_scroll.set)
        self._genealogy_tree.pack(side="left", fill="both", expand=True)
        genealogy_scroll.pack(side="right", fill="y")

    @staticmethod
    def _make_tree(
        parent: tk.Widget,
        columns: tuple[str, ...],
        widths: tuple[int, ...],
        height: int,
    ) -> ttk.Treeview:
        wrapper = tk.Frame(parent, bg=CARD)
        wrapper.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            wrapper, columns=columns, show="headings", style="MES.Treeview",
            height=height,
        )
        for column, width in zip(columns, widths):
            tree.heading(column, text=column.upper())
            tree.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(wrapper, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        return tree

    def _reset_queue(self) -> None:
        self._pending = list(self._work_orders)
        self._current_order = None
        self._line_panel.show_idle()
        self._advance_preview()
        self._sync_start_button()
        self._update_queue_summary()

    def _advance_preview(self) -> None:
        self._line_panel.set_next(self._pending[0] if self._pending else None)

    def _update_queue_summary(self) -> None:
        self._queue_summary_var.set(
            f"{len(self._pending)} work order(s) pending"
        )

    def _sync_start_button(self) -> None:
        enabled = self._current_order is None and bool(self._pending)
        self._line_panel.enable_start(enabled)

    def _open_work_order_dialog(self) -> None:
        if self._current_order is not None:
            messagebox.showwarning(
                "Production active",
                "Stop the current work order before changing the queue.",
                parent=self,
            )
            return
        WorkOrderDialog(self, list(self._work_orders), self._apply_work_orders)

    def _apply_work_orders(self, work_orders: list[WorkOrder]) -> bool:
        if self._mes.snapshot()[1] or self._rejections:
            proceed = messagebox.askyesno(
                "Start a new MES plan",
                "Applying this queue clears the current shift counts and logs. Continue?",
                parent=self,
            )
            if not proceed:
                return False
        self._work_orders = work_orders
        self._lines_by_order.clear()
        self._rejections.clear()
        for item in self._reject_tree.get_children():
            self._reject_tree.delete(item)
        for item in self._genealogy_tree.get_children():
            self._genealogy_tree.delete(item)
        self._mes.configure(work_orders)
        self._mes.clear_history()
        self._reset_queue()
        return True

    def _start_queue(self) -> None:
        if self._current_order is not None:
            return
        if not self._pending:
            messagebox.showinfo(
                "Queue complete", "Configure new work orders to start another shift.",
                parent=self,
            )
            return
        if self._telemetry is None:
            try:
                self._telemetry = telemetry_from_environment()
            except (RuntimeError, ValueError) as exc:
                messagebox.showerror("MES configuration error", str(exc), parent=self)
                return
        self._launch_next()

    def _launch_next(self) -> None:
        if not self._pending:
            self._current_order = None
            self._line_panel.show_queue_complete()
            self._sync_start_button()
            self._update_queue_summary()
            self._status_var.set("Queue complete")
            return

        order = self._pending.pop(0)
        self._current_order = order
        line = self._lines_by_order.get(order.order_number)
        if line is None:
            self._mes.reset_line(order.order_number)
            self._mes.set_target(order.order_number, order.quantity)
            line = ProductionLine(
                telemetry=self._telemetry,
                order_number=order.order_number,
                order_name=order.name,
                part_variants=order.parts,
                defect_multipliers=order.multipliers(),
            )
            self._lines_by_order[order.order_number] = line

        self._stop_event = threading.Event()
        self._mes.set_status(order.order_number, LineStatus.RUNNING)
        self._line_panel.begin_order(order, self._mes.data(order.order_number))
        self._line_panel.enable_start(False)
        self._advance_preview()
        self._update_queue_summary()
        self._status_var.set(f"Running {order.name} · Order #{order.order_number}")

        callback = self._event_callback(order)
        self._worker = threading.Thread(
            target=line.run,
            kwargs={
                "stop_event": self._stop_event,
                "on_event": callback,
                "target": order.quantity,
                "cycle_delay": self._cycle_delay,
            },
            daemon=True,
            name=f"lighter-mes-order-{order.order_number}",
        )
        self._worker.start()

    def _event_callback(self, order: WorkOrder):
        def capture(event: dict[str, object]) -> None:
            event = {
                **event,
                "order_number": order.order_number,
                "order_name": order.name,
            }
            event_type = event.get("type")
            if event_type == "rejected":
                self._mes.record_rejected(order.order_number)
            elif event_type == "shipped":
                lighter = event.get("lighter")
                if isinstance(lighter, Lighter):
                    self._mes.record_genealogy(lighter)
                    self._mes.record_produced(order.order_number)
            elif event_type == "state":
                state = event.get("state")
                if state == LineStatus.RUNNING.value:
                    self._mes.set_status(order.order_number, LineStatus.RUNNING)
                elif state == LineStatus.STOPPED.value:
                    data = self._mes.data(order.order_number)
                    if data.status is not LineStatus.DONE:
                        self._mes.set_status(order.order_number, LineStatus.STOPPED)
            elif event_type == "fault":
                self._mes.set_status(order.order_number, LineStatus.FAULTED)
            self._events.put(event)

        return capture

    def _stop_queue(self) -> None:
        if self._current_order is not None and self._worker and self._worker.is_alive():
            self._stop_event.set()
            self._line_panel._stop_button.configure(state="disabled")
            self._status_var.set("Stopping after the current workcell")

    def _finish_order(self, order_number: int) -> None:
        order = self._current_order
        if order is None or order.order_number != order_number:
            return
        data = self._mes.data(order_number)
        self._line_panel.refresh(data)
        self._current_order = None
        if data.status is LineStatus.DONE:
            self._lines_by_order.pop(order_number, None)
            if self._pending:
                self._launch_next()
            else:
                self._line_panel.show_queue_complete()
                self._sync_start_button()
                self._update_queue_summary()
                self._status_var.set("All work orders completed")
            return

        if not any(item.order_number == order_number for item in self._pending):
            self._pending.insert(0, order)
        self._line_panel.pause_order(order, data)
        self._line_panel.enable_start(True)
        self._advance_preview()
        self._update_queue_summary()
        if data.status is LineStatus.FAULTED:
            self._status_var.set("Line fault · inspect error log before resuming")
        else:
            self._status_var.set("Order paused · start to resume remaining quantity")

    def _on_speed_change(self, value: str) -> None:
        percent = round(float(value))
        with self._speed_lock:
            self._speed_percent = percent
        self._speed_value_var.set(f"{percent}%")

    def _cycle_delay(self) -> float:
        with self._speed_lock:
            percent = self._speed_percent
        return BASE_CYCLE_DELAY * 100 / percent

    def _add_rejection(self, event: dict[str, object]) -> None:
        record = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "order_number": event["order_number"],
            "order_name": event["order_name"],
            "item": event["item"],
            "station": event["station"],
            "reason": event["reason"],
        }
        self._rejections.append(record)
        self._reject_tree.insert(
            "", "end",
            values=(
                record["time"], record["order_number"], record["order_name"],
                record["item"], record["station"], record["reason"],
            ),
        )
        self._reject_tree.yview_moveto(1.0)

    def _add_genealogy(self, lighter: Lighter) -> None:
        created = datetime.fromtimestamp(lighter.timestamp).strftime("%Y-%m-%d %H:%M:%S")
        parent = self._genealogy_tree.insert(
            "", 0,
            text=f"Lighter #{lighter.serial} · {lighter.order_name}",
            values=("", "ASSEMBLY", created, lighter.order_number),
            open=True,
        )
        for component_name in COMPONENT_NAMES:
            component = lighter.components.get(component_name)
            if component is None:
                continue
            timestamp = datetime.fromtimestamp(component.timestamp).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            self._genealogy_tree.insert(
                parent, "end",
                text=component_name.title(),
                values=(
                    component.variant or "—", component.machine,
                    timestamp, lighter.order_number,
                ),
            )
        roots = self._genealogy_tree.get_children("")
        for old_root in roots[200:]:
            self._genealogy_tree.delete(old_root)

    def _poll(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                event_type = event.get("type")
                order_number = int(event.get("order_number", 0))
                is_current = (
                    self._current_order is not None
                    and self._current_order.order_number == order_number
                )
                if event_type == "stage" and is_current:
                    self._line_panel.highlight_stage(
                        str(event["stage"]), str(event["component"])
                    )
                elif event_type == "metrics" and is_current:
                    self._line_panel.refresh(self._mes.data(order_number))
                elif event_type == "rejected":
                    if is_current:
                        self._line_panel.refresh(self._mes.data(order_number))
                    self._add_rejection(event)
                elif event_type == "shipped":
                    lighter = event.get("lighter")
                    if isinstance(lighter, Lighter):
                        self._add_genealogy(lighter)
                    if is_current:
                        self._line_panel.refresh(self._mes.data(order_number))
                elif event_type == "state" and event.get("state") in {
                    LineStatus.STOPPED.value,
                }:
                    if is_current:
                        self.after_idle(lambda number=order_number: self._finish_order(number))
                elif event_type == "fault":
                    if is_current:
                        message = str(event.get("message", "Unknown production error"))
                        self._status_var.set(f"FAULT · {message}")
                        self.after_idle(lambda number=order_number: self._finish_order(number))
        except queue.Empty:
            pass
        self.after(60, self._poll)

    def _download_report(self) -> None:
        default_name = f"lighter_mes_report_{datetime.now():%Y%m%d_%H%M%S}.pdf"
        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Save lighter MES report",
            initialfile=default_name,
            defaultextension=".pdf",
            filetypes=(("PDF report", "*.pdf"),),
        )
        if not destination:
            return
        try:
            self._write_report(Path(destination))
        except (OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror("Report export failed", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Report downloaded", f"PDF report saved to:\n{destination}", parent=self,
        )

    def _write_report(self, destination: Path) -> None:
        lines, genealogy = self._mes.snapshot()
        rejection_rows = [
            [
                record["time"], record["order_number"], record["order_name"],
                record["item"], record["station"], record["reason"],
            ]
            for record in self._rejections
        ]
        with PdfPages(destination) as pdf:
            self._write_summary_page(pdf, lines, genealogy, len(rejection_rows))
            self._write_table_pages(
                pdf,
                "Configured work orders",
                ("Order", "Name", "Target", "Produced", "Rejected", "Yield", "Status"),
                [
                    (
                        data.order_number, data.name, data.target, data.produced,
                        data.rejected, f"{data.yield_pct():.1f}%", data.status.value,
                    )
                    for data in lines
                ],
            )
            self._write_table_pages(
                pdf,
                "Work-order component recipes",
                ("Order", "Name", *COMPONENT_NAMES),
                [
                    (data.order_number, data.name, *(data.parts.get(c, "—") for c in COMPONENT_NAMES))
                    for data in lines
                ],
            )
            self._write_table_pages(
                pdf,
                "Quality rejection log",
                ("Time", "Order", "Name", "Item", "Station", "Reason"),
                rejection_rows,
            )
            genealogy_rows = []
            for lighter in genealogy:
                for component_name in COMPONENT_NAMES:
                    component = lighter.components.get(component_name)
                    if component is None:
                        continue
                    genealogy_rows.append(
                        (
                            lighter.order_number,
                            f"#{lighter.serial}",
                            component_name,
                            component.variant or "—",
                            component.machine or "—",
                            datetime.fromtimestamp(component.timestamp).strftime(
                                "%Y-%m-%d %H:%M:%S"
                            ),
                        )
                    )
            self._write_table_pages(
                pdf,
                "Lighter genealogy and component traceability",
                ("Order", "Lighter", "Component", "Variant", "Machine", "Built at"),
                genealogy_rows,
            )

    @staticmethod
    def _write_summary_page(
        pdf: PdfPages,
        lines: list[LineData],
        genealogy: list[Lighter],
        rejected_count: int,
    ) -> None:
        produced = len(genealogy)
        yield_percent = (
            round(produced / (produced + rejected_count) * 100, 1)
            if produced + rejected_count else 0.0
        )
        figure = Figure(figsize=(11.7, 8.3), facecolor="white")
        figure.text(
            0.07, 0.92, "EMBER / WORKS  ·  LIGHTER MES",
            fontsize=10, color="#3e8b63", weight="bold",
        )
        figure.text(
            0.07, 0.86, "Production shift report",
            fontsize=24, color="#20342a", weight="bold",
        )
        figure.text(
            0.07, 0.81,
            f"Generated {datetime.now():%Y-%m-%d %H:%M:%S}",
            fontsize=9, color="#718078",
        )
        metrics = (
            ("LIGHTERS SHIPPED", produced),
            ("QUALITY REJECTS", rejected_count),
            ("ACTIVE WORK ORDERS", len(lines)),
            ("OVERALL YIELD", f"{yield_percent:.1f}%"),
        )
        for index, (label, value) in enumerate(metrics):
            x = 0.07 + index * 0.225
            figure.text(x, 0.70, label, fontsize=8, color="#718078", weight="bold")
            figure.text(x, 0.64, str(value), fontsize=18, color="#193b2d", weight="bold")

        axis = figure.add_axes((0.07, 0.10, 0.86, 0.43))
        axis.axis("off")
        axis.text(
            0.0, 1.08, "WORK ORDER PROGRESS",
            transform=axis.transAxes, fontsize=10, color="#20342a", weight="bold",
        )
        rows = [
            [
                data.order_number, data.name, data.target, data.produced,
                data.rejected, f"{data.yield_pct():.1f}%", data.status.value,
            ]
            for data in lines
        ] or [["—", "No work orders configured", "—", "—", "—", "—", "—"]]
        table = axis.table(
            cellText=rows,
            colLabels=("Order", "Name", "Target", "Produced", "Rejected", "Yield", "State"),
            cellLoc="left",
            colLoc="left",
            loc="upper left",
            bbox=(0, 0.15, 1, 0.78),
        )
        table.auto_set_font_size(False)
        table.set_fontsize(8)
        table.scale(1, 1.5)
        for (row, _), cell in table.get_celld().items():
            if row == 0:
                cell.set_facecolor("#193b2d")
                cell.get_text().set_color("white")
                cell.get_text().set_weight("bold")
            elif row % 2:
                cell.set_facecolor("#f3f4ef")
        pdf.savefig(figure)
        figure.clear()

    @staticmethod
    def _write_table_pages(
        pdf: PdfPages,
        title: str,
        columns: tuple[str, ...],
        rows: list[list[object] | tuple[object, ...]],
        *,
        rows_per_page: int = 26,
    ) -> None:
        pages = [
            rows[index:index + rows_per_page]
            for index in range(0, len(rows), rows_per_page)
        ] or [[]]
        for page_number, page_rows in enumerate(pages, start=1):
            figure = Figure(figsize=(11.7, 8.3), facecolor="white")
            figure.text(0.06, 0.94, "EMBER / WORKS  ·  LIGHTER MES",
                        fontsize=9, color="#3e8b63", weight="bold")
            figure.text(0.06, 0.88, title, fontsize=18,
                        color="#20342a", weight="bold")
            if not page_rows:
                figure.text(0.06, 0.76, "No records for this section.",
                            fontsize=10, color="#718078")
            else:
                axis = figure.add_axes((0.05, 0.08, 0.90, 0.73))
                axis.axis("off")
                table = axis.table(
                    cellText=[[str(value) for value in row] for row in page_rows],
                    colLabels=columns,
                    cellLoc="left",
                    colLoc="left",
                    loc="upper left",
                    bbox=(0, 0, 1, 1),
                )
                table.auto_set_font_size(False)
                table.set_fontsize(7)
                table.scale(1, 1.35)
                for (row, _), cell in table.get_celld().items():
                    if row == 0:
                        cell.set_facecolor("#193b2d")
                        cell.get_text().set_color("white")
                        cell.get_text().set_weight("bold")
                    elif row % 2:
                        cell.set_facecolor("#f3f4ef")
            figure.text(
                0.92, 0.035, f"Page {page_number}",
                ha="right", fontsize=8, color="#718078",
            )
            pdf.savefig(figure)
            figure.clear()

    def _close(self) -> None:
        if self._worker and self._worker.is_alive():
            self._stop_event.set()
            self.after(100, self._close_when_stopped)
        else:
            self.destroy()

    def _close_when_stopped(self) -> None:
        if self._worker and self._worker.is_alive():
            self.after(100, self._close_when_stopped)
        else:
            self.destroy()


if __name__ == "__main__":
    random.seed(42)
    MesHMI().mainloop()
