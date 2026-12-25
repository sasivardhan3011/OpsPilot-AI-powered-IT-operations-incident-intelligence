# OpsPilot — AI-Powered IT Operations & Incident Intelligence

OpsPilot is a full-stack **AIOps (AI for IT Operations)** and **incident intelligence** platform. It monitors microservices telemetry, detects anomalies using Machine Learning (`IsolationForest` + statistical detection), predicts failures before SLOs breach, investigates incidents autonomously with **Google Gemini + Hybrid Vector RAG**, correlates cascading alerts, and recommends step-by-step remediation and rollback commands.

---

## 1. Clear Explanation of the Project

In modern software systems made of multiple microservices (API gateways, checkout services, background workers, databases, ML inference services), outages rarely announce themselves cleanly. When latency spikes or requests fail, engineers normally have to jump between separate tools:
- **Metrics dashboards** (CPU, memory, latency, error rate)
- **Log viewers** (stack traces, trace IDs, error spikes)
- **CI/CD deployment history** (who shipped what and when)
- **Runbooks / internal wikis** (how to recover from similar failures)

**OpsPilot unifies all of those into one automated 5-stage pipeline:**

```text
[1. Data Ingestion]          Logs (OTel/Loki) + Metrics (Prometheus) + Deployment Events
        ↓
[2. Processing & Features]   Rolling Z-scores · EWMA drift · SLO linear slope · Context correlation
        ↓
[3. ML Anomaly Engine]       Scikit-learn IsolationForest + Statistical Scoring + Breach ETA Prediction
        ↓
[4. AI Investigation & RCA]  Google Gemini + Hybrid Vector RAG (Embeddings + TF-IDF) + 6-Step Agent
        ↓
[5. Dashboard & Alerts]      React/Recharts NOC UI · Smart Alert Correlation · Webhooks · Postmortems
```

### Tech Stack
| Component | Technology |
| --- | --- |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons |
| **Backend** | Python 3.13, FastAPI, Uvicorn, SQLAlchemy, Pydantic v2 |
| **ML & Statistics** | Scikit-learn (`IsolationForest`, `StandardScaler`, `TfidfVectorizer`), NumPy |
| **AI & Vector RAG** | Google Gemini (`gemini-3.5-flash-lite` + automatic fallback, `gemini-embedding-001` 768-dim embeddings) with offline deterministic fallback |
| **Database** | PostgreSQL (Docker / AWS production) or SQLite (zero-config local dev) |
| **Observability** | Prometheus (`/metrics` + pull collector), Grafana Loki, OpenTelemetry OTLP/JSON, WebSockets (`/api/v1/stream`) |
| **Auth & Security** | JWT (`PyJWT`), `bcrypt` password hashing, RBAC (`admin`, `sre`, `viewer`), Audit Logs |
| **Deployment & CI/CD** | Docker, Docker Compose, AWS ECS Fargate task definition, GitHub Actions |

---

## 2. Uses of This Project

1. **Early Failure Detection:** Flags abnormal spikes across CPU, memory, p95 latency, HTTP error rate, DB connection pools, and queue depth across multiple services.
2. **Pre-Breach Incident Prediction:** Estimates **Time-to-SLO-Breach (`time_to_breach_min`)** using linear trend slopes so engineers can intervene *before* users experience an outage.
3. **Automated Root Cause Analysis (RCA):** Correlates metric anomalies with error logs, trace IDs, recent CI/CD deployments, and service dependency blast radius to explain *why* an incident occurred.
4. **Autonomous Multi-Step Investigation:** Runs a 6-step Investigator Agent (`inspect_metrics_baseline` → `scan_error_logs` → `check_recent_deployments` → `analyze_blast_radius` → `retrieve_knowledge_base` → `synthesize_verdict`) and saves the full reasoning trace.
5. **Multimodal Error Triage:** Upload dashboard/terminal screenshots (PNG/JPEG/WebP) or paste raw stack traces / `kubectl describe` output to get structured diagnosis and fix commands.
6. **Alert Noise Reduction:** Groups cascading alerts from dependent services (e.g., `postgres-primary` saturation triggering `checkout-api` and `auth-gateway` errors) into one root-cause cluster.
7. **Institutional Memory & Runbook Automation:** Automatically saves resolved incidents into searchable **Incident Memory**, drafts reusable SRE runbooks with one click, and exports Markdown **Postmortem Reports**.
8. **Interactive SRE Copilot:** Lets engineers ask natural-language questions (e.g., *"Why is checkout-api alerting right now?"*) grounded in live telemetry, logs, deployments, and runbooks.
9. **Safe Fault Testing & Training:** Includes a built-in **Fault Simulator** (`db_pool_exhaustion`, `memory_leak`, `bad_canary_deploy`, `latency_spike`, `kafka_lag_surge`) to train SRE teams and test alerting pipelines safely.

---

## 3. Where to Use This Project

- **SaaS & E-Commerce Microservices:** Monitoring payment/checkout APIs, auth gateways, order queues, and primary databases where downtime directly costs revenue.
- **DevOps & Site Reliability Engineering (SRE) Teams:** Serving as a unified incident triage cockpit, on-call alert correlator, and postmortem generator.
- **Cloud-Native / Kubernetes Environments:** Ingesting OpenTelemetry Collector logs, Prometheus metrics, and Argo/GitHub Actions deployment events in AWS ECS/EKS or Docker clusters.
- **FinTech, Logistics & Healthcare Platforms (with internal governance):** Benefiting from JWT + RBAC (`admin`, `sre`, `viewer`), audit trails, maintenance window suppression, and human-in-the-loop command recommendations.
- **Engineering Education, Demos & Hackathons:** Demonstrating a complete end-to-end AIOps pipeline locally with zero external infrastructure thanks to SQLite fallback, telemetry simulation, and offline RAG fallbacks.

---

## 4. How to Use This Project

### A. Prerequisites
- **Python 3.11+** (tested on Python 3.13)
- **Node.js 18+** & npm (tested on Node v20)
- *(Optional)* **Docker Desktop** (for running PostgreSQL + Prometheus + Loki + OTel Collector together)
- *(Optional)* **Google Gemini API Key** (from Google AI Studio) — without it, OpsPilot runs in offline deterministic fallback mode.

### B. Configure Environment (`.env`)
1. Copy `.env.example` to `.env` in the project root (`.gitignore` excludes `.env` so secrets are never committed):
   ```powershell
   Copy-Item .env.example .env
   ```
2. For local SQLite mode, keep `DATABASE_URL` commented out. Optionally add your Gemini key and webhook URL:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-3.5-flash-lite
   GEMINI_EMBEDDING_MODEL=gemini-embedding-001
   ALERT_WEBHOOK_URL=
   ```

> **Security Tip:** Never paste real API keys into source code, git commits, or chat logs. If a key is ever exposed, rotate/regenerate it in Google AI Studio / Cloud Console.

### C. Run Locally (Zero-Config Mode)

**1. Start the Backend (FastAPI on port `8001`):**
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001
```
- API Docs (Swagger): `http://127.0.0.1:8001/docs`
- Prometheus Scrape Endpoint: `http://127.0.0.1:8001/metrics`

*(If setting up fresh on another machine, create the venv first: `python -m venv .venv`, then `.\.venv\Scripts\pip.exe install -r requirements.txt`.)*

**2. Start the Frontend (React + Vite on port `5173`):**
```powershell
cd frontend
npm install
npm run dev
```
- Open **`http://localhost:5173/`**

### D. Demo RBAC Accounts (Seeded Automatically)
| Role | Email | Password | Permissions |
| --- | --- | --- | --- |
| **Admin** | `admin@opspilot.ai` | `Admin123!` | Full access including user & RBAC role management |
| **Lead SRE** | `sre@opspilot.ai` | `SrePass123!` | Investigate, simulate faults, run AI RCA/Agent, edit rules, runbooks & maintenance windows |
| **Viewer** | `viewer@opspilot.ai` | `Viewer123!` | Read-only access to dashboards, incidents, logs, topology, and postmortems |

### E. Step-by-Step Dashboard Walkthrough
1. **Sign In:** Open `http://localhost:5173/` and sign in with `sre@opspilot.ai` (pre-filled).
2. **Verify Gemini AI (`AI Studio` tab):** Confirm the navbar badge says **`GEMINI LIVE`**, click **Test Gemini Connection**, and click **Reindex Vector RAG & Incident Memory** to embed runbooks & resolved incidents (`768`-dim vectors).
3. **Simulate a Failure (`Command Center` tab):**
   - Pick a target service (e.g., `postgres-primary` or `checkout-api`) and failure pattern (e.g., `DB Connection Pool Exhaustion`).
   - Click **Inject Failure & Trigger AI RCA** to watch OpsPilot ingest a correlated deploy, ramping metrics, and OTel error logs, run `IsolationForest`, open the incident, and generate a structured RCA.
   - Toggle **Live ON** in the top navbar to stream real-time WebSocket telemetry ticks every 4 seconds.
4. **Investigate & Remediate (`Incidents & AI RCA` tab):**
   - Click **Run Agent** to execute and inspect the 6-step autonomous investigation trace.
   - Review evidence citations, copy recommended/rollback `kubectl` commands, click **Draft Runbook** → **Approve & Index into RAG**, export **Postmortem (.md)**, or click **Mark Mitigated / Resolve**.
5. **Multimodal Triage & Alert Correlation (`AI Studio` tab):**
   - Upload a screenshot or paste a raw stack trace under **Multimodal Error & Screenshot Analyzer**.
   - Check **Smart Alert Correlation Clusters** to see cascading alerts collapsed into root-cause clusters.
   - Test **Hybrid Semantic RAG Search** to compare vector (`sem`) vs. keyword (`lex`) relevance scores.
6. **Tune Thresholds & Blast Radius (`Topology & SLO` tab):**
   - Click nodes in the SVG dependency graph to highlight upstream callers and downstream blast radius.
   - Tune per-service CPU/Memory/Latency/Error/DB Pool thresholds, ML `contamination`, and Slack/Discord webhook URLs.
   - Create a **Maintenance Window** to suppress incident creation during planned deployments.
   - Click **Sync Prom / Loki** when external Prometheus/Loki containers are running.
7. **Explore Logs, ML & Governance:**
   - **ML Engine:** Inspect `IsolationForest` scores, Z-score/EWMA drift, feature attributions, and trigger model retraining.
   - **Logs & Deploys:** Filter OTel/Loki logs by service, level, or keyword alongside the CI/CD deployment timeline.
   - **Runbooks & RBAC:** Manage runbooks, audit logs, and user roles (Admin required for role edits).
   - **Ask Copilot:** Click the floating **Ask Copilot** button in the navbar from any page to ask natural-language SRE questions.

### F. Run Full Stack with Docker (PostgreSQL + Prometheus + Loki + OTel Collector)
```bash
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000`
- Prometheus: `http://localhost:9090` · Loki: `http://localhost:3100` · OTel Collector: `4317` (gRPC) / `4318` (HTTP)

### G. Ingest Real External Telemetry (API Examples)
- **Push Metrics:** `POST /api/v1/telemetry/metrics`
- **Push OpenTelemetry Logs:** `POST /api/v1/telemetry/logs/otlp`
- **Push Loki Streams:** `POST /api/v1/telemetry/logs/loki`
- **Record CI/CD Deployment:** `POST /api/v1/telemetry/deployments`

*(All write endpoints require a Bearer JWT token for `sre` or `admin`.)*

---

## 5. Advantages

- **End-to-End AIOps Pipeline in One Repo:** Combines telemetry ingestion, feature engineering, classical ML (`IsolationForest` + Z-score/EWMA/slopes), hybrid vector RAG, LLM reasoning, topology blast radius, and RBAC dashboarding.
- **Proactive (Not Just Reactive):** Trend-based `time_to_breach_min` forecasting predicts saturation incidents *before* hard outages occur.
- **Evidence-Grounded AI (Lower Hallucination Risk):** Structured JSON outputs (`responseSchema`) force Gemini to cite actual metrics, log lines, trace IDs, deployments, and runbooks from the database.
- **Resilient & Zero-Lock-In Design:** Supports Google Gemini live with automatic model fallback (`gemini-3.5-flash-lite` → `gemini-flash-lite-latest`), plus full offline deterministic fallback when no API key is configured.
- **Alert Fatigue Reduction:** Topology-aware Union-Find clustering collapses cascading failures into root-cause clusters, and maintenance windows suppress planned deploy noise.
- **Continuous Learning Loop:** Resolved incidents are automatically saved into searchable **Incident Memory**, and SREs can turn investigations into new RAG-indexed runbooks with one click.
- **Safe Human-in-the-Loop Controls:** Suggests copyable remediation/rollback commands instead of blindly running destructive actions on production clusters; every action is protected by JWT + RBAC and logged to `AuditLog`.
- **Easy Local Testing:** Works immediately with SQLite + built-in simulator, while remaining ready for PostgreSQL, Docker Compose, AWS ECS Fargate, and GitHub Actions.

---

## 6. Disadvantages & Current Limitations

- **External Data Not Connected by Default:** Out of the box, telemetry comes from the built-in seeder and fault simulator until real Prometheus, Loki, OpenTelemetry Collectors, or CI/CD webhooks are pointed at the API.
- **No Automated Remediation Execution:** OpsPilot *recommends* `kubectl`/shell commands for engineers to copy and run manually — it does not execute autonomous self-healing against live Kubernetes/AWS clusters (safer, but requires a human operator).
- **Predictions Are Probabilistic Estimates:** `IsolationForest`, rolling Z-scores, and linear slopes can produce false positives during unusual-but-legitimate traffic spikes (e.g., holiday sales) or miss abrupt failures without prior trend buildup; `contamination` and thresholds must be tuned per service.
- **SQLite Default in Local Mode:** Great for zero-config demos, but concurrent high-throughput telemetry ingestion in production requires switching to PostgreSQL (configured in `docker-compose.yml`).
- **Gemini API Latency, Rate Limits & Cost:** Live LLM calls add network latency (typically 1.5s–6s per request) and depend on external API quotas/availability. Sending raw logs or screenshots to an external cloud LLM also requires data-privacy review for sensitive logs (PII/secrets should be scrubbed before ingestion).
- **Static In-Memory ML & Polling State:** Trained `IsolationForest` models live in backend process memory (`ml_engine.models`), so restarting uvicorn retrains them from DB history rather than loading versioned model artifacts from object storage/MLflow. Likewise, the frontend `dist/` bundle is ~682 kB (could be code-split further).
- **Basic Authentication Hardening Needed for Production:** Demo seed accounts and a default development `JWT_SECRET_KEY` exist for quick startup; production deployments should override `JWT_SECRET_KEY` via AWS Secrets Manager, disable/rotate demo accounts, enable HTTPS/TLS, and add rate limiting and token refresh.
- **Frontend UI Tests Not Included Yet:** Backend API/ML/RAG flows are covered by `pytest`, and the frontend is verified via TypeScript (`tsc -b`) and Vite production builds, but automated Playwright/Cypress E2E browser tests are not included yet.

---

## 7. Testing & Verification
```powershell
# Backend test suite (5 comprehensive tests)
.\backend\.venv\Scripts\pytest.exe backend/tests -v

# Frontend TypeScript check & production build
cd frontend
npm run build
```

## 8. Deployment & CI/CD Files
- **Containers:** [docker-compose.yml](docker-compose.yml), [backend/Dockerfile](backend/Dockerfile), [frontend/Dockerfile](frontend/Dockerfile)
- **Observability Configs:** [infra/observability/prometheus.yml](infra/observability/prometheus.yml), [infra/observability/otel-collector.yaml](infra/observability/otel-collector.yaml)
- **AWS ECS Fargate:** [infra/aws/ecs-task-definition.json](infra/aws/ecs-task-definition.json)
- **GitHub Actions:** [.github/workflows/ci-cd.yml](.github/workflows/ci-cd.yml)
