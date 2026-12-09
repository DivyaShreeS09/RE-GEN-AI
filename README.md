<div align="center">

<img src="docs/screenshots/logo.png" alt="RE:GEN AI" width="180" />

# RE:GEN AI

### Detect the invisible. Recover the overlooked.

**Water. Energy. Waste. One intelligent platform.**

What if every building could tell you where it was wasting resources — before the next bill arrived?

[![Watch the original demo](https://img.shields.io/badge/Watch-Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/o9Hy4onNEkQ)
[![Explore the code](https://img.shields.io/badge/Explore-Source-181717?style=for-the-badge&logo=github)](https://github.com/DivyaShreeS09/RE-GEN-AI)

[Features](#meet-your-resource-intelligence-team) · [How it works](#from-data-to-decisions) · [Architecture](#architecture) · [Run locally](#local-development)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![React](https://img.shields.io/badge/React-Frontend-61DAFB?logo=react&logoColor=black) ![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?logo=postgresql&logoColor=white)

</div>

![RE:GEN AI landing page](docs/screenshots/01-landing.jpg)

> **Software release:** Local validation complete at the December 9 freeze. New hosted staging deployment and physical sensor commissioning are pending. Screenshots and video show the original interface.

## Imagine this.

It's midnight. A university building is empty, but its water meter keeps moving. Electricity consumption refuses to fall. Across campus, discarded textbooks and recyclable packaging sit in a waste collection area.

These are three different problems — usually managed by three different teams.

**RE:GEN AI brings them into one place.** It examines available evidence, identifies suspicious patterns, explores recovery opportunities and helps staff decide what to investigate first.

No sensors yet? Start with spreadsheets or the built-in synthetic demo. Have meters already? Connect them through the authenticated telemetry interface.

## Meet your resource intelligence team

<table>
<tr><td width="50%" valign="top">

### 💧 Water Intelligence

**Why is water flowing when nobody is using it?**

Investigate unusual night flow, consumption spikes, tank and pump behaviour using available meter evidence.

<img src="docs/screenshots/11-water-panel.png" alt="Silent water loss panel" />

</td><td width="50%" valign="top">

### ⚡ Energy Intelligence

**What is consuming power after everyone leaves?**

Explore off-hours usage, abnormal consumption and equipment-level patterns where metering supports them.

<img src="docs/screenshots/12-energy-panel.png" alt="Energy waste panel" />

</td></tr>
<tr><td valign="top">

### ♻️ Waste-to-Wealth

**Is that waste actually worth something?**

Enter materials, quantities and condition. Explore ranked reuse, repair, resale, donation, recycling and other suitable pathways.

<img src="docs/screenshots/08-waste-to-wealth.png" alt="Waste recovery interface" />

</td><td valign="top">

### 🏙️ Interactive Digital Twin

**Where exactly is the problem?**

Navigate a schematic 3D representation of your configured buildings, floors, rooms and assets. Inspect supported findings without inventing missing readings.

<img src="docs/screenshots/06-digital-twin.png" alt="Original facility visualisation" />

</td></tr>
<tr><td valign="top">

### 🧠 Agent War Room

**Why did the system recommend this action?**

Explore agent findings, evidence, investigation progress and the distinction between rule-based and AI-assisted decisions.

<img src="docs/screenshots/07-war-room.png" alt="Agent War Room" />

</td><td valign="top">

### 🎯 Sustainability Action Plan

**What should the facility team do next?**

Prioritise interventions, assign work orders, review estimated impacts and export reports for decision-makers.

<img src="docs/screenshots/09-action-plan.png" alt="Action plan" />

</td></tr>
</table>

## From data to decisions

```mermaid
flowchart LR
    A[Observe] --> B[Understand]
    B --> C[Investigate]
    C --> D[Prioritise]
    D --> E[Act with human approval]
    E --> F[Track outcomes]
```

| Start here | What you can do |
|---|---|
| 🎮 **Demo mode** | Explore with bundled synthetic data — no hardware required. |
| 📂 **Upload mode** | Analyse CSV, Excel or manually entered resource records. |
| 🏢 **Facility mode** | Configure sites, assets and authenticated device telemetry. |

### Your command center

![Command Center](docs/screenshots/05-dashboard.png)

Bring water, energy, recovery opportunities, the RE:GEN Score, Resource Loss Map and action priorities into a shared operational view. Missing evidence remains visible rather than being filled with invented numbers.

## Built for more than one building

| 🏫 Universities | 🏘️ Apartments | 🏨 Hotels |
|---|---|---|
| Labs, classrooms, hostels | Common pumps, tanks, shared spaces | Guest areas, kitchens, utilities |
| **🏥 Hospitals** | **🏢 Offices** | **🏭 Industry** |
| Facility utilities and safe recovery guidance | Off-hours energy and resource use | Configurable assets and process-specific evidence |

One configurable hierarchy — organisation → site → nested zones → assets → devices. These are intended use cases, not claims of completed installations.

## What makes RE:GEN AI different?

- **Not just a dashboard:** persistent investigations and prioritised work orders connect findings to action.
- **Not just a chatbot:** deterministic calculations and validated model responses keep numerical evidence separate from AI explanations.
- **Not just a recycling directory:** recovery recommendations consider material, condition, preparation and feasibility; unsupported prices are withheld.
- **Not tied to one campus:** configurable facility topology supports different environments.
- **Not dependent on live AI:** offline analysis remains available when a model provider is unavailable.

## Engineering behind the experience

## Architecture

```mermaid
flowchart TD
    A[Demo / file upload / manual entry] --> V[Validation and normalisation]
    B[Meter / gateway telemetry] --> V
    V --> E[Resource evidence and persistence]
    E --> W[Water intelligence]
    E --> N[Energy intelligence]
    E --> R[Waste recovery intelligence]
    W --> I[Impact assessment]
    N --> I
    R --> I
    I --> P[Decision engine and sustainability score]
    P --> J[Investigation jobs and bounded tools]
    J -. Optional validated AI reasoning .-> L[Gemini / Ollama / configured provider]
    J --> H[Human review and work orders]
    P --> U[Dashboard / Digital Twin / Loss Map]
    H --> U
    U --> Q[Reports and outcome tracking]
```

The original seven-agent analysis pipeline covers water, energy, waste, pollution and impact, decision ranking, sustainability scoring and reporting. The facility workflow extends this with persistent investigations, monitoring and operational evidence.

### Agentic reasoning without invented measurements

Investigations select bounded tools, record findings and maintain execution state. Deterministic calculations remain separate from optional model-generated interpretation. Provider responses are validated; unavailable AI services degrade to explicitly identified rule-based behaviour. Cloud inference requires appropriate configuration and consent.

### Data integrity

- Normalises supported units and interval, cumulative and instantaneous readings.
- Handles duplicate observations, missing intervals, counter resets and documented rollover.
- Uses configured timezones and preserves explicit timestamp offsets.
- Tracks meter provenance, calibration and freshness where supplied.
- Distinguishes observed values, estimates, assumptions and missing evidence.

## Waste-to-Wealth

Material descriptions, quantities and conditions inform recovery recommendations. Depending on the material, feasible pathways may include reuse, repair, donation, resale, recycling, composting or collective recovery.

Indicative market references are not buyer quotations. Unknown composition or unsupported prices must remain uncertain. PIN-code context can inform locality-aware guidance without requiring GPS. Hazardous waste requires appropriate handling and qualified or authorised facilities.

Recovery estimates, avoided purchases and realised financial outcomes are distinct. A recommendation is not a completed sale or verified saving.

## Hardware integration

RE:GEN AI provides a receive-only device integration contract. It does not autonomously switch mains equipment, actuate valves or operate safety-critical systems.

```mermaid
flowchart LR
    M[Physical meter / sensor] --> G[Gateway and local buffer]
    G -->|Authenticated HTTPS| A[Telemetry API v1]
    A --> D[(PostgreSQL)]
    D --> W[Monitoring / investigation]
    W --> H[Facility staff review]
```

Provisioning, telemetry ingestion, heartbeat, idempotency, credential rotation and revocation are covered by the versioned integration design. Physical calibration, installation and commissioning must be completed separately.

See [Hardware Handover](docs/HARDWARE_HANDOVER.md) and [Facility and Hardware Guide](docs/FACILITY_AND_HARDWARE_GUIDE.md).

## Security and responsible AI

- Signed identity tokens and trusted tenant, role and site permissions.
- Tenant-scoped access, device authentication and server-side background-job revocation checks.
- Validated uploads, bounded execution and protected evidence access.
- Explicit cloud AI consent and offline testing support.
- No unsupported environmental savings, guaranteed recovery revenue or fabricated sensor measurements.
- Human approval for consequential operational decisions.

Interactive sessions may remain valid until token expiry after access revocation; short-lived tokens and an appropriate operational revocation procedure are required. Independent penetration testing and field validation are still pending.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, JavaScript |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy |
| Data analysis | pandas, scikit-learn and deterministic domain rules |
| AI | Configurable Gemini, Ollama and optional provider routing |
| Database | PostgreSQL for hosted operation; SQLite for local development/testing |
| Authentication | Signed tokens and OIDC-compatible integration |
| Operations | Docker Compose, persistent jobs, monitoring and backup/restore tooling |
| Verification | pytest, Vitest, browser checks, hardware contract tests, GitHub Actions |
| Hosting | Vercel and Render; Supabase PostgreSQL planned for hosted staging |

## Engineering validation

The following results were reported for the December 9, 2026 local software freeze, before subsequent hosting-specific changes. They are not live deployment or independent certification results.

| Verification | Reported result |
|---|---:|
| SQLite regression suite | 614 passed, 2 skipped |
| PostgreSQL regression suite | 616 passed |
| Frontend tests | 87 passed |
| Browser checks | 70/70 |
| Hardware contract checks | 18/18 |
| Frontend lint and build | Passed |

Synthetic held-out anomaly evaluation reported event-level precision 0.68, recall 0.76 and F1 0.72 after detector improvements. These results are dataset-specific and do not establish physical leak-detection accuracy. Small consumption increases remain challenging.

See [Acceptance Audit](ACCEPTANCE_AUDIT.md), [Progress](PROGRESS.md) and [Project State](PROJECT_STATE.md) for engineering evidence and limitations.

## Local development

Requirements: Python 3.12, Node.js 22, npm and Git. Docker is recommended for PostgreSQL and release-stack testing.

```bash
git clone https://github.com/DivyaShreeS09/RE-GEN-AI.git
cd RE-GEN-AI
```

For Windows PowerShell, use two terminals from the repository root.

**Backend — local demonstration only**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:REGEN_ENV = 'development'
$env:REGEN_DEV_IDENTITY = '1'
$env:REGEN_DEMO_ROLE = 'admin'
$env:REGEN_DEMO_AI_PROVIDER = 'offline'
.\.venv\Scripts\python.exe scripts\local_demo.py
```

**Frontend**

```powershell
cd frontend
npm.cmd ci
$env:VITE_LOCAL_IDENTITY = '1'
npm.cmd run dev -- --host 127.0.0.1 --port 15173 --strictPort
```

Open `http://127.0.0.1:15173`. Never enable local demonstration identity on a public deployment.

### Tests

```powershell
# Backend, from backend/
.\.venv\Scripts\python.exe -m pytest -q

# Frontend, from frontend/
npm.cmd run lint
npm.cmd run test
npm.cmd run build
```

Use the repository's documented PostgreSQL test configuration for database-specific regression tests. Keep real credentials outside Git.

## Deployment and operations

Hosted staging uses a separately configured frontend, backend, persistent PostgreSQL and secure identity provider. The software freeze requires database schema revision 7; follow the current migration and backup instructions before deploying. Never apply development authentication to public hosting.

Free hosting may sleep, has resource limits and cannot guarantee continuous monitoring. Manual-trigger execution is the intended staging strategy; its live behaviour must be verified before claiming availability.

See [Operations](docs/OPERATIONS.md) for deployment, migration, backup and recovery procedures. The new branded frontend URL will be added after successful live acceptance.

## Sustainability alignment

RE:GEN AI supports the objectives of SDG 6 (Clean Water and Sanitation), SDG 7 (Affordable and Clean Energy), SDG 12 (Responsible Consumption and Production) and SDG 13 (Climate Action). Alignment describes the project's intended contribution, not independently verified impact or UN endorsement.

## Roadmap and readiness

| Stage | Status |
|---|---|
| Core software and local demonstration | Validated at software freeze |
| Hosted staging | Deployment and live acceptance pending |
| Physical hardware integration | Next phase |
| Supervised facility pilot | Requires calibrated meters, site access, staff review and operational acceptance |
| Commercial continuous operation | Requires field evidence, security review, reliable hosting and support procedures |

## Author

**Divya Shree S** — B.E. Computer Science and Engineering (AI & ML), Sathyabama Institute of Science and Technology, Chennai.

[GitHub profile](https://github.com/DivyaShreeS09)

---

RE:GEN AI is a decision-support platform under development. Recommendations do not replace qualified engineering, regulatory, financial or safety advice. Estimated outcomes are not guaranteed savings.
