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
- `Dockerfile` and `docker-compose.yml` — headless lighter simulation,
  InfluxDB, and Grafana services.
- `grafana/dashboards/lighter-production.json` — provisioned eight-panel
  production dashboard.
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

## Docker, InfluxDB, and Grafana

Docker Compose starts three connected services: the lighter production
simulation (`lighter`), InfluxDB 2.x, and Grafana. Grafana provisions its
InfluxDB data source and the eight-panel dashboard automatically. The
simulation runs continuously in the container; its production, quality, and
line-state snapshots are written to InfluxDB.

Set non-default credentials before the first start. The fallback values in
Compose are for local development only:

```powershell
$env:INFLUX_TOKEN = "replace-with-a-long-random-token"
$env:INFLUX_PASSWORD = "replace-with-a-strong-password"
$env:GRAFANA_ADMIN_PASSWORD = "replace-with-a-strong-password"
docker compose up --build -d
```

Open Grafana at `http://localhost:3000` (username `admin`, password from
`GRAFANA_ADMIN_PASSWORD`, defaulting to `lighter-local-admin`) and select the
**Lighter Production Line** dashboard in the **Lighter Production** folder. It
includes shipped-lighters trend, component formation by type, quality rejects
by checkpoint, final safety pass rate, shipping rate, total components formed,
assembly/packaging flow, and line state. InfluxDB is available at
`http://localhost:8086`.

Useful container commands:

```powershell
docker compose ps
docker compose logs -f lighter
docker compose down
```

The named volumes preserve InfluxDB and Grafana data when the containers stop.
If you also want the desktop HMI to send telemetry, keep Compose running and
set the following values in the HMI's shell before launching it:

```powershell
$env:INFLUX_URL = "http://localhost:8086"
$env:INFLUX_TOKEN = "replace-with-a-long-random-token"
$env:INFLUX_ORG = "lighter-lab"
$env:INFLUX_BUCKET = "lighter-line"
python hmi.py
```

Use the same token entered before `docker compose up`. InfluxDB write failures
are surfaced as line faults by the HMI and as errors in the container logs.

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
