# Ember Works — Lighter Production Line

A Python simulation and operator HMI for a consumer-lighter assembly line. The
dashboard and animation are a fresh visual design, not a reskin of the ball-pen
example. This is a classroom simulation: it models abstract workcells and
quality results, not fuel handling or real manufacturing parameters.

## Production concept

Four subassemblies feed the line: a shell, fuel chamber, valve, and ignition
module. Each part is formed and inspected before the parts converge at lighter
assembly. A final safety inspection rejects failed assemblies; accepted units
are packaged and dispatched. The simulation marks defective parts and finished
assemblies with a specific inspection reason.

## Project files

- `prod.py` — typed production model, quality gates, counters, and optional
  InfluxDB 2.x telemetry.
- `hmi.py` — operator interface with Start, Stop, and Reset controls, live
  production metrics, active-workcell highlighting, and a rejection log.
- `anim.py` — generates the animated line overview.
- `lighter_production_line.gif` — generated production-line animation.
- `README.md` — setup and run instructions.

## Run locally

Python 3.10+ with Tk support is needed for the HMI. Matplotlib and Pillow are
needed only to regenerate the GIF. From the project folder, create the
environment and install the listed dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python hmi.py
```

In VS Code, select `.venv/bin/python` as the Python interpreter (on Windows,
select `.venv\Scripts\python.exe`). Tkinter comes with most Python installers
and is not a pip package; if `import tkinter` fails, install a Python build
that includes Tcl/Tk. The HMI runs without InfluxDB when no telemetry settings
are configured.

Run a short backend-only production batch:

```bash
python prod.py
```

Regenerate the animation:

```bash
python anim.py
```

## InfluxDB and Grafana

Telemetry is optional for local simulation. To meet the project dashboard
requirement, run InfluxDB 2.x and Grafana (Docker required):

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

Use your own strong credentials/tokens. Configure the HMI process with the
InfluxDB connection values before launching it:

```bash
export INFLUX_URL=http://localhost:8086
export INFLUX_TOKEN=change-this-token
export INFLUX_ORG=lighter-lab
export INFLUX_BUCKET=lighter-line
python3 hmi.py
```

In Grafana, add an InfluxDB data source using the Flux query language, URL
`http://localhost:8086`, organization `lighter-lab`, bucket `lighter-line`,
and the same token. A time-series panel can use:

```flux
from(bucket: "lighter-line")
  |> range(start: -1h)
  |> filter(fn: (r) => r._measurement == "lighter_line")
  |> filter(fn: (r) => r._field == "shipped")
  |> aggregateWindow(every: 10s, fn: last, createEmpty: false)
```

The backend sends `parts_produced`, `shipped`, `rejected`, and
`machine_state` snapshots. InfluxDB write failures are shown as a line fault in
the HMI instead of being silently ignored.

## Controls and state

- **Start** runs the simulated line on a worker thread while the HMI remains
  responsive.
- **Stop** requests a controlled stop between workcell operations.
- **Reset** clears counters and the quality log when the line has stopped.
- **Line speed** adjusts production pacing from 25% to 200% of the default,
  including while the line is running. The new speed applies at the next stage.
- A telemetry or runtime error changes the displayed state to **FAULT** and
  shows the error in the line monitor.

## Assignment and AI-use note

The implementation covers the backend, operator HMI, InfluxDB telemetry, and
the Grafana dashboard path described in the Advanced Programming Project
guidelines. Before submission, add your own project report and website, and
document the AI assistance used: include relevant prompts and outputs in the
appendix, describe how you tested and corrected generated code, and discuss
benefits and limitations. The report, website, and student-specific submission
documents are not included in this five-file code deliverable.
