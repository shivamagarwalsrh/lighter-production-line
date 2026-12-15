"""Generate a looping GIF overview of the lighter production line."""

from __future__ import annotations

import random

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import FancyBboxPatch, Rectangle


random.seed(23)
COMPONENTS = ("shell", "fuel chamber", "valve", "ignition module")
COLORS = {
    "shell": "#b9d479",
    "fuel chamber": "#55b99b",
    "valve": "#eda36f",
    "ignition module": "#a998e4",
    "lighter": "#f0c45b",
}
LANE_Y = dict(zip(COMPONENTS, (7.5, 5.8, 4.1, 2.4)))
MAKER_X, QC_X, BUFFER_X = 1.4, 4.0, 6.4
ASSEMBLY_X, SAFETY_X, PACK_X, SHIP_X = 9.0, 11.3, 13.3, 15.1
CENTRE_Y = 5.0
FRAMES = 144

fig, ax = plt.subplots(figsize=(13, 6), dpi=90)
fig.patch.set_facecolor("#14231e")
ax.set_facecolor("#14231e")
ax.set_xlim(0, 16.3)
ax.set_ylim(0, 9.2)
ax.axis("off")

ax.text(0.65, 8.65, "EMBER / WORKS", color="#c5e87c",
        fontsize=10, weight="bold")
ax.text(0.65, 8.15, "LIGHTER ASSEMBLY  /  LINE 01", color="#f4f4ed",
        fontsize=19, weight="bold")
ax.text(15.7, 8.55, "SHIFT SIMULATION", ha="right", color="#91a69a",
        fontsize=8, weight="bold")


def station(x, y, width, height, label, fill, *, label_color="#20342a"):
    box = FancyBboxPatch(
        (x - width / 2, y - height / 2), width, height,
        boxstyle="round,pad=0.07,rounding_size=0.12",
        facecolor=fill, edgecolor="#385346", linewidth=1.2, zorder=2,
    )
    ax.add_patch(box)
    ax.text(x, y, label, ha="center", va="center",
            fontsize=8, weight="bold", color=label_color, zorder=3)


for component, y in LANE_Y.items():
    ax.text(0.65, y, component.upper(), color="#8da398",
            fontsize=7, weight="bold", va="center")
    ax.plot([MAKER_X + 0.68, BUFFER_X - 0.55], [y, y],
            color="#385346", linewidth=2, zorder=1)
    ax.plot([BUFFER_X + 0.58, ASSEMBLY_X - 0.9], [y, CENTRE_Y],
            color="#385346", linewidth=1.5, zorder=1)
    station(MAKER_X, y, 1.45, 0.74, "FORM", "#f4f4ed")
    station(QC_X, y, 1.35, 0.74, "INSPECT", "#d7e8d7")
    station(BUFFER_X, y, 1.35, 0.74, "BUFFER", "#ecedd9")

for x1, x2 in (
    (ASSEMBLY_X + 0.85, SAFETY_X - 0.75),
    (SAFETY_X + 0.75, PACK_X - 0.7),
    (PACK_X + 0.7, SHIP_X - 0.75),
):
    ax.plot([x1, x2], [CENTRE_Y, CENTRE_Y], color="#385346", linewidth=2, zorder=1)

station(ASSEMBLY_X, CENTRE_Y, 1.8, 2.8, "ASSEMBLY", "#c5e87c")
station(SAFETY_X, CENTRE_Y, 1.5, 0.95, "SAFETY", "#55b99b")
station(PACK_X, CENTRE_Y, 1.35, 0.95, "PACK", "#eda36f")
station(SHIP_X, CENTRE_Y, 1.35, 2.8, "DISPATCH", "#d7d0f1")

status_text = ax.text(
    0.65, 0.78, "", color="#f4f4ed", fontsize=9, weight="bold",
)
detail_text = ax.text(
    15.7, 0.78, "", ha="right", color="#91a69a", fontsize=9,
)
moving_artists = []
shipped_marks = []


def _draw_token(x, y, color, label, width=0.36):
    token = FancyBboxPatch(
        (x - width / 2, y - 0.13), width, 0.26,
        boxstyle="round,pad=0.03,rounding_size=0.08",
        facecolor=color, edgecolor="#f4f4ed", linewidth=0.8, zorder=5,
    )
    ax.add_patch(token)
    text = ax.text(x, y, label, ha="center", va="center",
                   color="#14231e", fontsize=5.5, weight="bold", zorder=6)
    moving_artists.extend((token, text))


def _component_position(age, y):
    segments = ((0, 15, MAKER_X, QC_X), (15, 29, QC_X, BUFFER_X))
    for start, end, x1, x2 in segments:
        if start <= age < end:
            return x1 + (x2 - x1) * (age - start) / (end - start), y
    return None


def update(frame):
    global moving_artists, shipped_marks
    for artist in moving_artists:
        artist.remove()
    moving_artists = []
    for artist in shipped_marks:
        artist.remove()
    shipped_marks = []

    for lane_index, component in enumerate(COMPONENTS):
        y = LANE_Y[component]
        for batch in range(4):
            birth = lane_index * 9 + batch * 34
            age = (frame - birth) % FRAMES
            position = _component_position(age, y)
            if position is not None:
                _draw_token(*position, COLORS[component], ("S", "F", "V", "I")[lane_index])

    cycle = (frame - 30) % 42
    if frame >= 30 and cycle < 36:
        route = (
            (0, 8, ASSEMBLY_X, CENTRE_Y, ASSEMBLY_X, CENTRE_Y),
            (8, 17, ASSEMBLY_X, CENTRE_Y, SAFETY_X, CENTRE_Y),
            (17, 26, SAFETY_X, CENTRE_Y, PACK_X, CENTRE_Y),
            (26, 36, PACK_X, CENTRE_Y, SHIP_X, CENTRE_Y),
        )
        for start, end, x1, y1, x2, y2 in route:
            if start <= cycle < end:
                progress = (cycle - start) / (end - start)
                _draw_token(
                    x1 + progress * (x2 - x1),
                    y1 + progress * (y2 - y1),
                    COLORS["lighter"], "L", width=0.48,
                )
                break

    shipped = max(0, (frame - 66) // 42 + 1)
    for index in range(min(shipped, 8)):
        col, row = index % 2, index // 2
        mark = Rectangle(
            (SHIP_X - 0.35 + col * 0.35, CENTRE_Y - 0.7 + row * 0.36),
            0.18, 0.18, facecolor=COLORS["lighter"],
            edgecolor="#385346", linewidth=0.6, zorder=4,
        )
        ax.add_patch(mark)
        shipped_marks.append(mark)
    status_text.set_text(f"PARTS FORMED   {frame // 3:03d}     ·     REJECTS   {frame // 47}")
    detail_text.set_text(f"LIGHTERS SHIPPED   {shipped:02d}")
    return [status_text, detail_text, *moving_artists, *shipped_marks]


animation = FuncAnimation(
    fig, update, frames=FRAMES, interval=70, blit=False, repeat=True,
)

if __name__ == "__main__":
    output = "lighter_production_line.gif"
    animation.save(output, writer=PillowWriter(fps=14))
    print(f"Saved animation to {output}")
