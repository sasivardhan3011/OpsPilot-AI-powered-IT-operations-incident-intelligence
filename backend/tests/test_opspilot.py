import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test_opspilot.db"

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def _get_token(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_health_and_prometheus_metrics():
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "healthy"

        m = client.get("/metrics")
        assert m.status_code == 200
        assert "opspilot_" in m.text or "python_" in m.text


def test_rbac_enforcement_and_auth():
    with TestClient(app) as client:
        unauth = client.get("/api/v1/incidents")
        assert unauth.status_code == 401

        viewer_token = _get_token(client, "viewer@opspilot.ai", "Viewer123!")
        sre_token = _get_token(client, "sre@opspilot.ai", "SrePass123!")
        admin_token = _get_token(client, "admin@opspilot.ai", "Admin123!")

        # Viewer can read summary & incidents, cannot mutate or inject
        r_view = client.get("/api/v1/reports/summary", headers={"Authorization": f"Bearer {viewer_token}"})
        assert r_view.status_code == 200
        assert r_view.json()["kpis"]["runbooks_indexed"] >= 5

        r_forbidden = client.post(
            "/api/v1/telemetry/simulate/inject",
            json={"service": "auth-gateway", "scenario": "bad_canary_deploy", "trigger_rca": True},
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        assert r_forbidden.status_code == 403

        # SRE cannot manage RBAC users
        r_sre_users = client.post(
            "/api/v1/auth/users",
            json={"email": "new@opspilot.ai", "full_name": "New", "password": "Password123!", "role": "viewer"},
            headers={"Authorization": f"Bearer {sre_token}"},
        )
        assert r_sre_users.status_code == 403

        # Admin can list users
        r_admin_users = client.get("/api/v1/auth/users", headers={"Authorization": f"Bearer {admin_token}"})
        assert r_admin_users.status_code == 200
        assert len(r_admin_users.json()) >= 3


def test_ml_anomaly_scenario_and_rag_rca_pipeline():
    with TestClient(app) as client:
        sre_token = _get_token(client, "sre@opspilot.ai", "SrePass123!")
        headers = {"Authorization": f"Bearer {sre_token}"}

        # Inject db_pool_exhaustion scenario on checkout-api
        inj = client.post(
            "/api/v1/telemetry/simulate/inject",
            json={"service": "checkout-api", "scenario": "db_pool_exhaustion", "trigger_rca": True},
            headers=headers,
        )
        assert inj.status_code == 200, inj.text
        data = inj.json()
        assert data["incident_id"] is not None
        assert data["rca_generated"] is True

        # Verify structured RCA report
        inc_resp = client.get(f"/api/v1/incidents/{data['incident_id']}", headers=headers)
        assert inc_resp.status_code == 200
        inc = inc_resp.json()
        assert inc["rca_report"] is not None
        assert inc["rca_report"]["confidence"] >= 0.5
        assert len(inc["rca_report"]["evidence_citations"]) >= 2
        assert len(inc["rca_report"]["recommended_fixes"]) >= 1

        # Verify OTLP & Loki ingestion endpoints
        otlp = client.post(
            "/api/v1/telemetry/logs/otlp",
            json={
                "resourceLogs": [
                    {
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "order-worker"}}]},
                        "scopeLogs": [
                            {
                                "logRecords": [
                                    {
                                        "severityText": "ERROR",
                                        "body": {"stringValue": "OTel test consumer lag warning"},
                                        "traceId": "abc123",
                                    }
                                ]
                            }
                        ],
                    }
                ]
            },
            headers=headers,
        )
        assert otlp.status_code == 202
        assert otlp.json()["ingested"] == 1

        loki = client.post(
            "/api/v1/telemetry/logs/loki",
            json={
                "streams": [
                    {
                        "stream": {"service": "auth-gateway", "level": "WARN"},
                        "values": [["1760000000000000000", "Loki test rate limit spike"]],
                    }
                ]
            },
            headers=headers,
        )
        assert loki.status_code == 202
        assert loki.json()["ingested"] == 1


def test_topology_rules_maintenance_postmortem_and_copilot():
    with TestClient(app) as client:
        sre_token = _get_token(client, "sre@opspilot.ai", "SrePass123!")
        headers = {"Authorization": f"Bearer {sre_token}"}

        # 1. Topology & Blast Radius
        topo = client.get("/api/v1/topology", headers=headers)
        assert topo.status_code == 200
        assert len(topo.json()) >= 5

        blast = client.get("/api/v1/topology/blast-radius/postgres-primary", headers=headers)
        assert blast.status_code == 200
        assert blast.json()["risk_level"] == "critical"
        assert "checkout-api" in blast.json()["impacted_services"]

        # 2. Configurable Alert Rules
        rules = client.get("/api/v1/rules", headers=headers)
        assert rules.status_code == 200
        assert len(rules.json()) >= 5

        upd_rule = client.put(
            "/api/v1/rules",
            json={
                "service": "auth-gateway",
                "cpu_threshold_pct": 88.0,
                "memory_threshold_pct": 88.0,
                "latency_threshold_ms": 600.0,
                "error_rate_threshold_pct": 2.5,
                "db_connections_threshold_pct": 90.0,
                "ml_contamination": 0.1,
                "webhook_url": "",
                "enabled": True,
            },
            headers=headers,
        )
        assert upd_rule.status_code == 200
        assert upd_rule.json()["latency_threshold_ms"] == 600.0

        # 3. Maintenance Window creation & cleanup
        mw = client.post(
            "/api/v1/maintenance-windows",
            json={"service": "order-worker", "reason": "Planned Kafka upgrade", "duration_minutes": 30},
            headers=headers,
        )
        assert mw.status_code == 201
        mw_id = mw.json()["id"]
        assert mw.json()["is_active"] is True

        # 4. Postmortem Markdown Export
        incs = client.get("/api/v1/incidents", headers=headers).json()
        assert len(incs) >= 1
        pm = client.get(f"/api/v1/incidents/{incs[0]['id']}/postmortem", headers=headers)
        assert pm.status_code == 200
        assert "# Incident Postmortem" in pm.json()["markdown"]
        assert "Service Blast Radius" in pm.json()["markdown"]

        # 5. Ask OpsPilot Copilot
        cop = client.post(
            "/api/v1/copilot/ask",
            json={"question": "Why is checkout-api alerting?", "service": "checkout-api"},
            headers=headers,
        )
        assert cop.status_code == 200
        assert len(cop.json()["citations"]) >= 2
        assert "checkout-api" in cop.json()["answer"]

        # 6. Collector status & graceful sync
        col_sync = client.post("/api/v1/telemetry/collector/sync", headers=headers)
        assert col_sync.status_code == 200
        assert "status_message" in col_sync.json()

        # Cleanup maintenance window
        del_mw = client.delete(f"/api/v1/maintenance-windows/{mw_id}", headers=headers)
        assert del_mw.status_code == 204

        # 7. Gemini AI status & safe connection check
        ai_st = client.get("/api/v1/ai/status", headers=headers)
        assert ai_st.status_code == 200
        assert ai_st.json()["provider"] == "google_gemini"
        assert "api_key" not in str(ai_st.json()).lower()

        ai_test = client.post("/api/v1/ai/test", headers=headers)
        assert ai_test.status_code == 200
        assert ai_test.json()["provider"] == "google_gemini"


def test_advanced_gemini_ai_features_suite():
    with TestClient(app) as client:
        sre_token = _get_token(client, "sre@opspilot.ai", "SrePass123!")
        headers = {"Authorization": f"Bearer {sre_token}"}

        incs = client.get("/api/v1/incidents", headers=headers).json()
        assert len(incs) >= 1
        inc_id = incs[0]["id"]

        # 1. Multi-step Autonomous Investigator Agent
        inv = client.post(f"/api/v1/incidents/{inc_id}/investigate", headers=headers)
        assert inv.status_code == 200, inv.text
        inv_data = inv.json()
        assert len(inv_data["steps"]) == 6
        assert inv_data["steps"][0]["tool_name"] == "inspect_metrics_baseline"
        assert inv_data["steps"][-1]["tool_name"] == "synthesize_verdict"

        inv_get = client.get(f"/api/v1/incidents/{inc_id}/investigation", headers=headers)
        assert inv_get.status_code == 200
        assert inv_get.json()["id"] == inv_data["id"]

        # 2. Hybrid Vector RAG reindex & search
        reidx = client.post("/api/v1/rag/reindex", headers=headers)
        assert reidx.status_code == 200
        assert reidx.json()["runbooks_total"] >= 5

        search = client.get("/api/v1/rag/search?q=HikariPool+connection+timeout", headers=headers)
        assert search.status_code == 200
        assert len(search.json()) >= 1

        # 3. AI Auto-Runbook Draft
        draft = client.post(f"/api/v1/incidents/{inc_id}/draft-runbook", headers=headers)
        assert draft.status_code == 200
        assert len(draft.json()["remediation_steps"]) >= 1

        # 4. Smart Alert Correlation across cascading services
        client.post(
            "/api/v1/telemetry/simulate/inject",
            json={"service": "postgres-primary", "scenario": "db_pool_exhaustion", "trigger_rca": False},
            headers=headers,
        )
        corr = client.get("/api/v1/alerts/correlations", headers=headers)
        assert corr.status_code == 200
        assert corr.json()["cluster_count"] >= 1
        assert corr.json()["total_active_incidents"] >= 1

        # 5. Multimodal Error Screenshot / Log Analyzer (text + multipart PNG check)
        mm = client.post(
            "/api/v1/ai/analyze-multimodal",
            data={"raw_text": "java.lang.OutOfMemoryError: Java heap space on checkout-api pod"},
            headers=headers,
        )
        assert mm.status_code == 200, mm.text
        assert mm.json()["detected_service"] == "checkout-api"
        assert mm.json()["error_category"] == "memory_exhaustion"

        hist = client.get("/api/v1/ai/analyses", headers=headers)
        assert hist.status_code == 200
        assert len(hist.json()) >= 1


def teardown_module():
    db_file = Path("test_opspilot.db")
    if db_file.exists():
        try:
            db_file.unlink()
        except OSError:
            pass
