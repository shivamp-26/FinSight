from io import BytesIO
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.local_safety import MAX_REQUEST_BYTES, local_origins
from app.main import app
from storage_fixture import audit_database


@pytest.fixture
def client():
    with audit_database(), TestClient(app, base_url="http://localhost") as api:
        token = api.post("/api/workspace").json()["token"]
        api.headers["Authorization"] = "Bearer " + token
        yield api


def upload(client, filename, data):
    return client.post("/api/analyze", files={"file": (filename, data, "text/csv")})


@pytest.mark.parametrize(("name", "data", "status"), [
    ("empty.csv", b"", 422),
    ("readme.txt", b"amount\n123", 400),
    ("missing.csv", b"memo\nexample", 422),
    ("bad.csv", b"\xff\xfe\x00\xee", 422),
    ("missing-values.csv", b"amount,date\n,2025-01-02\nN/A,2025-01-03\n", 422),
    ("tiny.csv", b"amount\n0\n", 200),
])
def test_upload_validation(client, name, data, status):
    response = upload(client, name, data)
    assert response.status_code == status
    if status == 200:
        assert response.json()["analytics"]["kpis"]["total_transaction_value"] == 0
        assert response.json()["benford"]["applicable"] is False


def test_pipeline_and_reports(client):
    source = b"amount,date,vendor,description\n100,2025-01-02,Acme,Invoice\n100,2025-01-02,Acme,Invoice\n-25,2025-02-03,Other,Refund\n0,invalid,,<strong>memo</strong>\n,invalid,,Ignored\n"
    result = upload(client, "mixed.csv", source).json()
    assert result["total_transactions"] == 4
    kpis = result["analytics"]["kpis"]
    assert kpis["total_transaction_value"] == 175
    assert kpis["duplicate_transaction_count"] == 2
    assert result["analytics"]["monthly"][0]["expenditure"] == 200
    assert result["data_quality"]["invalid_by_field"]["date"] == 2
    audit = result["report_id"]
    path = f"/api/audits/{audit}"
    report = f"/api/report/{audit}"
    assert client.get(path).json()["analytics"]["kpis"] == kpis
    assert client.get(report + "/analytics", params={"vendor": "Acme"}).json()["analytics"]["kpis"]["total_transaction_count"] == 2
    assert client.get(path + "/findings", params={"q": "%"}).json()["total"] == 0
    assert client.put(path + "/findings/2/review", json={"status": "Reviewed"}).status_code == 200
    assert client.put(path + "/findings/2/review", json={"status": "invalid"}).status_code == 422
    assert client.post(report + "/assistant", json={"allow_external": False}).json()["mode"] == "local"
    assert client.post(report + "/assistant/review", json={"decision": "approved"}).json()["status"] == "approved"
    pdf = client.get(report + "/pdf")
    assert pdf.content.startswith(b"%PDF-")
    assert pdf.headers["Cache-Control"] == "no-store"
    assert client.get("/api/audits").json()[0]["id"] == audit

    stranger = client.post("/api/workspace").json()["token"]
    headers = {"Authorization": "Bearer " + stranger}
    for suffix in ("", "/findings", "/review"):
        assert (client.get(path + suffix, headers=headers) if suffix != "/review"
                else client.post(path + suffix, headers=headers, json={"status": "Reviewed"})).status_code == 404
    assert client.get(report + "/pdf", headers=headers).status_code == 404
    assert client.delete(path, headers=headers).status_code == 404


def test_real_model_and_large_ledger(client):
    stream = BytesIO()
    stream.write(b"amount,date,description\n")
    for index in range(12_000):
        amount = f"{1.037 ** (index % 330):.2f}"
        stream.write(f"{amount},2025-01-03,".encode() + b"x" * 1024 + b"\n")
    data = stream.getvalue()
    assert 11 * 1024 * 1024 < len(data) < 15 * 1024 * 1024
    response = upload(client, "large.csv", data)
    assert response.status_code == 200, response.text[:300]
    audit = response.json()
    assert audit["total_transactions"] == 12_000
    assert audit["benford"]["applicable"]
    assert audit["model"]["explanation_status"] == "verified_tree_shap"
    assert audit["summary"]["Model-detected anomalies"] > 0
    assert any("SHAP=" in reason for item in audit["flagged"] for reason in item["reasons"])
    assert all(0 <= item["risk_score"] <= 100 for item in audit["flagged"])


def test_local_cors_hosts_request_caps_and_database_error(client, monkeypatch):
    preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}
    allowed = client.options("/api/analyze", headers={**preflight, "Origin": "http://localhost:5173"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    denied = client.options("/api/analyze", headers={**preflight, "Origin": "https://example.org"})
    assert denied.status_code == 400 and "access-control-allow-origin" not in denied.headers
    assert client.get("/api/health", headers={"Host": "example.org"}).status_code == 400
    with pytest.raises(RuntimeError, match="explicit local origins"):
        local_origins("*")
    assert client.post("/api/analyze", headers={"Content-Length": str(MAX_REQUEST_BYTES + 1)}).status_code == 413
    packet = b"x" * (32 * 1024)
    response = client.post("/api/workspace", content=iter([packet, packet, packet]))
    assert response.status_code == 413
    assert upload(client, "too-many.csv", b"amount\n" + b"17\n" * 50_001).status_code == 422

    def unavailable():
        raise OperationalError("test", {}, RuntimeError("private diagnostic"))

    monkeypatch.setattr("app.storage.database", unavailable)
    response = client.get("/api/audits")
    assert response.status_code == 503
    assert "private diagnostic" not in response.text
