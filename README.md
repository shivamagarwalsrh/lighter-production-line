# Ember Works — Lighter Production Line and MES

A Python simulation of a consumer-lighter production line, with a redesigned
operator HMI and a Manufacturing Execution System (MES) work-order view. The
simulation models abstract manufacturing and inspection stages; it does not
model fuel handling or real manufacturing process parameters.

## Project files

The project keeps the same eight deliverable files as the ball-pen MES example:

- `anim.py` — generate the lighter-line animation.
- `lighter_production_line.gif` — generated production-line animation.
- `hmi.py` — standalone operator HMI with Start, Stop, Reset, and live speed.
- `mes.py` — work-order counters and lighter genealogy data.
- `mes_hmi.py` — MES queue, quality log, traceability screen, and PDF report
  download.
- `prod.py` — production stations, defect checks, lighter assembly, and optional
  InfluxDB telemetry.
- `work_orders.py` — work-order model, component variant catalog, and saved
  recipes.
- `README.md` — setup and run instructions.

Saved recipes are written to `wo_presets.json` when the operator chooses
**Save Recipe**.

## Setup

Use Python 3.10+ with Tk support. Matplotlib and Pillow are required for
generating the animation and MES PDF reports. From the project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install matplotlib Pillow
```

In VS Code, select `.venv/bin/python` as the interpreter (Windows:
`.venv\Scripts\python.exe`). Tkinter is included with most Python installers;
it is not installed with pip. If `import tkinter` fails, use a Python build
that includes Tcl/Tk.

## Run

Start the standalone production HMI:

```bash
python hmi.py
```

Start the MES version:

```bash
python mes_hmi.py
```

In the MES window, configure up to six work orders, select a variant for each
of the lighter's four subassemblies, then start the queue. Completed orders
advance automatically. A stopped order remains queued so the operator can
resume its remaining target. The line-speed slider adjusts pacing from 25% to
200%, including while an order is running.

Choose **Download PDF Report**, then select a destination. The report includes
work-order progress, selected component recipes, the rejection log, and
component-level genealogy/traceability.

Run a short backend-only batch or regenerate the animation with:

```bash
python prod.py
python anim.py
```

## InfluxDB and Grafana

Telemetry is optional. When configured, the HMI sends machine state, formed
parts, rejects, and shipped units to an InfluxDB 2.x bucket. Start InfluxDB and
Grafana with Docker. Replace the sample credentials before using these local
containers:

```bash
docker run -d --name lighter-influx \
  -p 8086:8086 \
  -e DOCKER_INFLUXDB_INIT_MODE=setup \
  -e DOCKER_INFLUXDB_INIT_USERNAME=operator \
  -e DOCKER_INFLUXDB_INIT_PASSWORD=change-this-password \
  -e DOCKER_INFLUXDB_INIT_ORG=lighter-lab \
  -e DOCKER_INFLUXDB_INIT_BUCKET=lighter-line \
  -e DOCKER_INFLUXDB_INIT_ADMIN_TOKEN=change-this-token \
  influxdb:2

docker run -d --name lighter-grafana \
  -p 3000:3000 grafana/grafana
```

Set the connection values before launching either HMI:

```bash
export INFLUX_URL=http://localhost:8086
export INFLUX_TOKEN=change-this-token
export INFLUX_ORG=lighter-lab
export INFLUX_BUCKET=lighter-line
python mes_hmi.py
```

In Grafana, configure an InfluxDB data source using the same URL, organization,
bucket, and token, with the Flux query language. A shipped-units time-series
panel can use:

```flux
from(bucket: "lighter-line")
  |> range(start: -1h)
  |> filter(fn: (r) => r._measurement == "lighter_line")
  |> filter(fn: (r) => r._field == "shipped")
  |> aggregateWindow(every: 10s, fn: last, createEmpty: false)
```

## Assignment and AI-use note

The MES version demonstrates work orders, component variants, quality rejects,
genealogy, HMI controls, optional InfluxDB telemetry, and report export. Add the
project report and website required by the assignment separately. Disclose AI
assistance in the report appendix with relevant prompts/outputs, testing and
correction steps, and a discussion of benefits and limitations.
