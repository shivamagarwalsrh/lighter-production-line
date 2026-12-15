"""Desktop HMI for the lighter production-line simulation."""

from __future__ import annotations

import queue
import random
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk

from prod import MachineState, ProductionLine, telemetry_from_environment


BG = "#f3f4ef"
CARD = "#ffffff"
INK = "#20342a"
MUTED = "#718078"
FOREST = "#193b2d"
GREEN = "#3e8b63"
LIME = "#c5e87c"
ORANGE = "#ec8054"
RED = "#bf554a"
LINE = "#d9e1d9"
BASE_CYCLE_DELAY = 0.12
MIN_SPEED_PERCENT = 25
MAX_SPEED_PERCENT = 200

COMPONENTS = (
    ("shell", "Shell", "#dce9b9"),
    ("chamber", "Fuel chamber", "#b9e2d4"),
    ("valve", "Valve", "#f6d5aa"),
    ("ignition", "Ignition module", "#d7d0f1"),
)
COMPONENT_COLORS = {key: color for key, _, color in COMPONENTS}
CANVAS_WIDTH = 1120
CANVAS_HEIGHT = 270
LANE_Y = (46, 99, 152, 205)
CENTRE_Y = 126
class HMI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Ember Works | Lighter line 01")
        self.configure(bg=BG)
        self.geometry("1180x810")
        self.minsize(1000, 740)
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._events: queue.Queue[dict[str, object]] = queue.Queue()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._line: ProductionLine | None = None
        self._stage_items: dict[str, tuple[int, int]] = {}
        self._active_stage: str | None = None
        self._speed_lock = threading.Lock()
        self._speed_percent = 100

        self._shipped_var = tk.StringVar(value="0")
        self._parts_var = tk.StringVar(value="0")
        self._rejected_var = tk.StringVar(value="0")
        self._yield_var = tk.StringVar(value="—")
        self._status_var = tk.StringVar(value="READY FOR SHIFT")
        self._hint_var = tk.StringVar(value="Line stopped · awaiting operator")
        self._build_ui()
        self.after(60, self._poll)

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=FOREST, padx=24, pady=16)
        header.pack(fill="x")
        brand = tk.Frame(header, bg=FOREST)
        brand.pack(side="left")
        tk.Label(
            brand, text="EMBER / WORKS", bg=FOREST, fg=LIME,
            font=("Helvetica", 10, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand, text="LIGHTER ASSEMBLY  /  LINE 01", bg=FOREST, fg="#ffffff",
            font=("Helvetica", 18, "bold"),
        ).pack(anchor="w", pady=(5, 0))

        status = tk.Frame(header, bg="#294c3c", padx=13, pady=8)
        status.pack(side="right", padx=(16, 0))
        tk.Label(
            status, textvariable=self._status_var, bg="#294c3c", fg=LIME,
            font=("Helvetica", 9, "bold"),
        ).pack()

        self._controls = tk.Frame(header, bg=FOREST)
        self._controls.pack(side="right")
        self._start_button = self._button(
            self._controls, "START LINE", self._start, bg=LIME, fg=FOREST
        )
        self._start_button.pack(side="left", padx=4)
        self._stop_button = self._button(
            self._controls, "STOP", self._stop, bg="#efb09d", fg="#512d25"
        )
        self._stop_button.pack(side="left", padx=4)
        self._reset_button = self._button(
            self._controls, "RESET", self._reset, bg="#ffffff", fg=FOREST
        )
        self._reset_button.pack(side="left", padx=4)
        self._stop_button.configure(state="disabled")

        body = tk.Frame(self, bg=BG, padx=22, pady=18)
        body.pack(fill="both", expand=True)
        tk.Label(
            body, text="SHIFT OVERVIEW", bg=BG, fg=MUTED,
            font=("Helvetica", 9, "bold"),
        ).pack(anchor="w", pady=(0, 9))

        metrics = tk.Frame(body, bg=BG)
        metrics.pack(fill="x", pady=(0, 16))
        self._metric_card(metrics, "SHIPPED LIGHTERS", self._shipped_var, GREEN, 0)
        self._metric_card(metrics, "COMPONENTS FORMED", self._parts_var, INK, 1)
        self._metric_card(metrics, "QUALITY REJECTS", self._rejected_var, ORANGE, 2)
        self._metric_card(metrics, "FIRST-PASS YIELD", self._yield_var, FOREST, 3)

        speed_card = tk.Frame(
            body, bg=CARD, padx=14, pady=8,
            highlightbackground=LINE, highlightthickness=1,
        )
        speed_card.pack(fill="x", pady=(0, 14))
        tk.Label(
            speed_card, text="LINE SPEED", bg=CARD, fg=INK,
            font=("Helvetica", 9, "bold"),
        ).pack(side="left", padx=(0, 12))
        tk.Label(
            speed_card, text="SLOW", bg=CARD, fg=MUTED,
            font=("Helvetica", 7, "bold"),
        ).pack(side="left")
        self._speed_scale = tk.Scale(
            speed_card, from_=MIN_SPEED_PERCENT, to=MAX_SPEED_PERCENT,
            resolution=5, orient=tk.HORIZONTAL, showvalue=False,
            variable=tk.IntVar(value=self._speed_percent),
            command=self._on_speed_change, bg=CARD, fg=INK,
            troughcolor="#e8eee8", activebackground=GREEN,
            highlightthickness=0, bd=0, length=420,
        )
        self._speed_scale.pack(side="left", fill="x", expand=True, padx=8)
        tk.Label(
            speed_card, text="FAST", bg=CARD, fg=MUTED,
            font=("Helvetica", 7, "bold"),
        ).pack(side="left", padx=(0, 12))
        self._speed_value_var = tk.StringVar(value="100%")
        tk.Label(
            speed_card, textvariable=self._speed_value_var, bg=CARD, fg=GREEN,
            font=("Helvetica", 11, "bold"), width=6, anchor="e",
        ).pack(side="right")

        line_card = tk.Frame(body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        line_card.pack(fill="x", pady=(0, 14))
        title_row = tk.Frame(line_card, bg=CARD, padx=16, pady=12)
        title_row.pack(fill="x")
        tk.Label(
            title_row, text="THE ASSEMBLY FLOW", bg=CARD, fg=INK,
            font=("Helvetica", 11, "bold"),
        ).pack(side="left")
        tk.Label(
            title_row, text="4 SUBASSEMBLIES  ·  2 QUALITY GATES",
            bg=CARD, fg=MUTED, font=("Helvetica", 8, "bold"),
        ).pack(side="right")
        self._canvas = tk.Canvas(
            line_card, width=CANVAS_WIDTH, height=CANVAS_HEIGHT,
            bg="#f8faf6", highlightthickness=0,
        )
        self._canvas.pack(fill="x", padx=12, pady=(0, 12))
        self._draw_pipeline()

        lower = tk.Frame(body, bg=BG)
        lower.pack(fill="both", expand=True)
        log_card = tk.Frame(lower, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        log_card.pack(side="left", fill="both", expand=True, padx=(0, 10))
        tk.Label(
            log_card, text="QUALITY & EVENT LOG", bg=CARD, fg=INK,
            font=("Helvetica", 10, "bold"), padx=15, pady=12,
        ).pack(anchor="w")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Line.Treeview", background=CARD, foreground=INK,
            fieldbackground=CARD, rowheight=25, font=("Helvetica", 9),
        )
        style.configure(
            "Line.Treeview.Heading", background="#e8eee8", foreground=INK,
            font=("Helvetica", 8, "bold"), relief="flat",
        )
        style.map("Line.Treeview", background=[("selected", "#dce9b9")])
        table_frame = tk.Frame(log_card, bg=CARD, padx=10, pady=10)
        table_frame.pack(fill="both", expand=True)
        columns = ("time", "item", "station", "reason")
        self._log = ttk.Treeview(
            table_frame, columns=columns, show="headings",
            style="Line.Treeview", height=7,
        )
        for column, label, width in (
            ("time", "TIME", 74),
            ("item", "ITEM", 130),
            ("station", "STATION", 175),
            ("reason", "DETAIL", 300),
        ):
            self._log.heading(column, text=label)
            self._log.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self._log.yview)
        self._log.configure(yscrollcommand=scrollbar.set)
        self._log.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        info = tk.Frame(lower, bg=FOREST, width=245, padx=17, pady=16)
        info.pack(side="right", fill="y")
        info.pack_propagate(False)
        tk.Label(
            info, text="LINE MONITOR", bg=FOREST, fg=LIME,
            font=("Helvetica", 9, "bold"),
        ).pack(anchor="w")
        tk.Label(
            info, textvariable=self._hint_var, bg=FOREST, fg="#ffffff",
            font=("Helvetica", 10), wraplength=205, justify="left",
        ).pack(anchor="w", pady=(12, 16))
        tk.Frame(info, bg="#41624e", height=1).pack(fill="x")
        tk.Label(
            info, text="PRODUCT", bg=FOREST, fg="#a6b8aa",
            font=("Helvetica", 8, "bold"),
        ).pack(anchor="w", pady=(14, 3))
        tk.Label(
            info, text="Consumer lighter", bg=FOREST, fg="#ffffff",
            font=("Helvetica", 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            info, text="Shell · fuel chamber · valve\nignition module",
            bg=FOREST, fg="#d0ddd3", font=("Helvetica", 9), justify="left",
        ).pack(anchor="w", pady=(7, 0))

    @staticmethod
    def _button(parent, text: str, command, *, bg: str, fg: str) -> tk.Button:
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg,
            activebackground=bg, activeforeground=fg,
            font=("Helvetica", 9, "bold"), padx=13, pady=9,
            relief="flat", borderwidth=0, cursor="hand2",
        )

    def _metric_card(
        self, parent: tk.Frame, label: str, variable: tk.StringVar,
        color: str, column: int,
    ) -> None:
        card = tk.Frame(
            parent, bg=CARD, padx=15, pady=11,
            highlightbackground=LINE, highlightthickness=1,
        )
        card.grid(row=0, column=column, sticky="nsew", padx=(0, 9))
        parent.grid_columnconfigure(column, weight=1)
        tk.Label(
            card, text=label, bg=CARD, fg=MUTED,
            font=("Helvetica", 8, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card, textvariable=variable, bg=CARD, fg=color,
            font=("Helvetica", 23, "bold"),
        ).pack(anchor="w", pady=(4, 0))

    def _draw_pipeline(self) -> None:
        c = self._canvas
        row_labels = {
            "shell": "SHELL",
            "chamber": "FUEL CHAMBER",
            "valve": "VALVE",
            "ignition": "IGNITION MODULE",
        }
        lane_positions = dict(zip(row_labels, LANE_Y))
        for key, y in lane_positions.items():
            c.create_text(8, y, text=row_labels[key], anchor="w",
                          fill=MUTED, font=("Helvetica", 7, "bold"))
            c.create_line(193, y, 257, y, fill=LINE, width=3)
            c.create_line(373, y, 424, y, fill=LINE, width=3)
            c.create_line(496, y, 566, CENTRE_Y, fill=LINE, width=2)
            self._draw_node(f"make_{key}", 135, y, "FORM", COMPONENT_COLORS[key])
            self._draw_node(f"inspect_{key}", 315, y, "INSPECT", COMPONENT_COLORS[key])
            self._draw_node(f"buffer_{key}", 460, y, "BUFFER", COMPONENT_COLORS[key], width=72)

        c.create_text(580, 20, text="ASSEMBLE", fill=MUTED,
                      font=("Helvetica", 7, "bold"))
        c.create_line(665, CENTRE_Y, 730, CENTRE_Y, fill=LINE, width=3, arrow=tk.LAST)
        c.create_text(755, 20, text="SAFETY", fill=MUTED,
                      font=("Helvetica", 7, "bold"))
        c.create_line(830, CENTRE_Y, 885, CENTRE_Y, fill=LINE, width=3, arrow=tk.LAST)
        c.create_text(915, 20, text="PACK", fill=MUTED,
                      font=("Helvetica", 7, "bold"))
        c.create_line(985, CENTRE_Y, 1010, CENTRE_Y, fill=LINE, width=3, arrow=tk.LAST)
        c.create_text(1060, 20, text="OUT", fill=MUTED,
                      font=("Helvetica", 7, "bold"))
        self._draw_node("assembly", 617, CENTRE_Y, "ASSEMBLY", "#dce9b9", width=102)
        self._draw_node("safety", 790, CENTRE_Y, "SAFETY TEST", "#b9e2d4", width=102)
        self._draw_node("packaging", 950, CENTRE_Y, "PACK", "#f6d5aa", width=72)
        self._draw_node("dispatch", 1067, CENTRE_Y, "SHIP", "#d7d0f1", width=64)

    def _draw_node(
        self, key: str, cx: int, cy: int, label: str, color: str,
        width: int = 116,
    ) -> None:
        x0, x1 = cx - width // 2, cx + width // 2
        rect = self._canvas.create_rectangle(
            x0, cy - 15, x1, cy + 15,
            fill="#ffffff", outline=LINE, width=1,
        )
        text = self._canvas.create_text(
            cx, cy, text=label, fill=INK,
            font=("Helvetica", 8, "bold"),
        )
        self._stage_items[key] = (rect, text)

    def _highlight(self, stage: str, component: str) -> None:
        if self._active_stage in self._stage_items:
            rect, text = self._stage_items[self._active_stage]
            self._canvas.itemconfigure(rect, fill="#ffffff", outline=LINE)
            self._canvas.itemconfigure(text, fill=INK)
        self._active_stage = stage
        if stage in self._stage_items:
            rect, text = self._stage_items[stage]
            component_key = {
                "fuel chamber": "chamber",
                "ignition module": "ignition",
            }.get(component, component)
            color = COMPONENT_COLORS.get(component_key, "#dce9b9")
            self._canvas.itemconfigure(rect, fill=color, outline=GREEN, width=2)
            self._canvas.itemconfigure(text, fill=INK)
            self._hint_var.set(f"Active workcell · {component.title()} · {stage.replace('_', ' ')}")

    def _reset_pipeline(self) -> None:
        if self._active_stage in self._stage_items:
            rect, text = self._stage_items[self._active_stage]
            self._canvas.itemconfigure(rect, fill="#ffffff", outline=LINE, width=1)
            self._canvas.itemconfigure(text, fill=INK)
        self._active_stage = None

    def _on_speed_change(self, value: str) -> None:
        percent = round(float(value))
        with self._speed_lock:
            self._speed_percent = percent
        self._speed_value_var.set(f"{percent}%")

    def _cycle_delay(self) -> float:
        with self._speed_lock:
            percent = self._speed_percent
        return BASE_CYCLE_DELAY * 100 / percent

    def _start(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        try:
            if self._line is None:
                self._line = ProductionLine(telemetry=telemetry_from_environment())
            self._stop_event.clear()
            self._worker = threading.Thread(
                target=self._line.run,
                kwargs={
                    "stop_event": self._stop_event,
                    "on_event": self._events.put,
                    "cycle_delay": self._cycle_delay,
                },
                daemon=True,
                name="lighter-production-line",
            )
            self._worker.start()
        except (RuntimeError, ValueError) as exc:
            self._status_var.set("FAULT")
            self._hint_var.set(str(exc))
            return
        self._start_button.configure(state="disabled")
        self._stop_button.configure(state="normal")
        self._reset_button.configure(state="disabled")

    def _stop(self) -> None:
        if self._worker and self._worker.is_alive():
            self._stop_event.set()
            self._stop_button.configure(state="disabled")
            self._hint_var.set("Stop requested · current workcell is finishing")

    def _reset(self) -> None:
        if self._worker and self._worker.is_alive():
            self._hint_var.set("Stop the line before resetting the shift counters")
            return
        if self._line is not None:
            try:
                self._line.reset()
            except RuntimeError as exc:
                self._hint_var.set(str(exc))
                return
        self._shipped_var.set("0")
        self._parts_var.set("0")
        self._rejected_var.set("0")
        self._yield_var.set("—")
        self._log.delete(*self._log.get_children())
        self._reset_pipeline()
        self._status_var.set("READY FOR SHIFT")
        self._hint_var.set("Line stopped · counters and quality log reset")
        self._start_button.configure(state="normal")
        self._stop_button.configure(state="disabled")

    def _handle_event(self, event: dict[str, object]) -> None:
        event_type = event.get("type")
        if event_type == "stage":
            self._highlight(str(event["stage"]), str(event["component"]))
        elif event_type in {"metrics", "rejected", "shipped"}:
            parts = int(event["parts_produced"])
            shipped = int(event["shipped"])
            rejected = int(event["rejected"])
            self._parts_var.set(str(parts))
            self._shipped_var.set(str(shipped))
            self._rejected_var.set(str(rejected))
            inspected = shipped + rejected
            self._yield_var.set(f"{100 * shipped / inspected:.1f}%" if inspected else "—")
            if event_type == "rejected":
                self._add_log(event)
        elif event_type == "state":
            state = str(event["state"])
            self._status_var.set(
                "RUNNING  ·  LIVE" if state == MachineState.RUNNING.value
                else "STOPPED  ·  READY"
            )
            if state == MachineState.STOPPED.value:
                self._finish_run()
        elif event_type == "fault":
            self._status_var.set("FAULT  ·  ACTION REQUIRED")
            self._hint_var.set(f"Line fault: {event['message']}")
            self._finish_run(faulted=True)

    def _add_log(self, event: dict[str, object]) -> None:
        self._log.insert(
            "", "end",
            values=(
                datetime.now().strftime("%H:%M:%S"),
                event["item"], event["station"], event["reason"],
            ),
        )
        children = self._log.get_children()
        if len(children) > 250:
            self._log.delete(children[0])
        self._log.yview_moveto(1.0)

    def _finish_run(self, *, faulted: bool = False) -> None:
        self._reset_pipeline()
        self._start_button.configure(state="normal")
        self._stop_button.configure(state="disabled")
        self._reset_button.configure(state="normal")
        if not faulted:
            shipped = self._shipped_var.get()
            self._hint_var.set(f"Line stopped · {shipped} lighter(s) shipped this shift")

    def _poll(self) -> None:
        try:
            while True:
                self._handle_event(self._events.get_nowait())
        except queue.Empty:
            pass
        self.after(60, self._poll)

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
    HMI().mainloop()
