"""Integración REST real: cuatro procesos independientes y PostgreSQL desechable."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.audit import deliver
from app.config import integration_settings
from app.db import get_db
from app.main import app
from app.models import IntegrationOutbox, OperatingRoom, Surgery
from scripts.eva04_setup import setup
from test_seed_demo import seed_session  # noqa: F401 — fixture PostgreSQL aislada

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def mock_services(tmp_path_factory):
    private = tmp_path_factory.mktemp("eva04-http") / "private"
    setup(private)
    token = (private / "secrets/service_token").read_text()
    env = {**os.environ, "INTEGRATION_SERVICE_TOKEN": token,
           "IAM_PRIVATE_KEY_FILE": str(private / "secrets/iam_private.pem"),
           "IAM_USERS_FILE": str(private / "secrets/iam_users.json"),
           "AUD_DATABASE_PATH": str(private / "events.sqlite3")}
    env.pop("INTEGRATION_SERVICE_TOKEN_FILE", None)
    processes, urls, logs = [], {}, []
    try:
        for service in ("IAM", "PAC", "MED", "AUD"):
            port = free_port()
            urls[service] = f"http://127.0.0.1:{port}"
            log = (private / f"{service}.log").open("w")
            logs.append(log)
            processes.append(subprocess.Popen([sys.executable, "-m", "uvicorn", f"mocks.{service.lower()}.main:app",
                "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], cwd=ROOT, env=env,
                stdout=log, stderr=subprocess.STDOUT))
        for service, url in urls.items():
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    if httpx.get(url + "/health", timeout=1, trust_env=False).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.05)
            else:
                pytest.fail(f"Mock {service} no inició; log privado {private}")
        yield {"urls": urls, "token": token, "private": private,
               "credentials": json.loads((private / "credentials.json").read_text())}
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for log in logs:
            log.close()


def configure(monkeypatch, services):
    monkeypatch.setenv("INTEGRATION_MODE", "mock")
    monkeypatch.setenv("INTEGRATION_SERVICE_TOKEN", services["token"])
    monkeypatch.delenv("INTEGRATION_SERVICE_TOKEN_FILE", raising=False)
    monkeypatch.setenv("INTEGRATION_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("IAM_JWT_ISSUER", "medinet-iam-mock")
    monkeypatch.setenv("IAM_JWT_AUDIENCE", "medinet-pab")
    for service, url in services["urls"].items():
        monkeypatch.setenv(service + "_BASE_URL", url)


def login(client, services, role="admin"):
    username = "mock_" + role
    response = client.post("/auth/login", json={"username": username, "password": services["credentials"][username]})
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["access_token"]
    return response


@pytest.fixture
def mock_client(client, mock_services, monkeypatch):
    configure(monkeypatch, mock_services)
    login(client, mock_services)
    return client


def body(room_id):
    return {"room_id": room_id, "patient_id": 600001, "staff_ids": [800001],
            "starts_at": "2098-01-05T10:00:00Z", "ends_at": "2098-01-05T11:00:00Z",
            "procedure": "Procedimiento FICTICIO", "urgency": "elective"}


def room(client):
    result = client.post("/operating-rooms", json={"code": "EVA04-" + uuid4().hex[:10], "name": "Sala ficticia EVA 4"})
    assert result.status_code == 201
    return result.json()["id"]


def test_iam_http_login_and_rs256(mock_client, mock_services):
    result = login(mock_client, mock_services)
    assert jwt.get_unverified_header(result.json()["access_token"])["alg"] == "RS256"
    assert mock_client.get("/auth/me").json() == {"id": 20001, "username": "mock_admin", "role": "admin"}
    assert result.headers["X-Audit-Delivery"] == "delivered"
    token = result.json()["access_token"]
    response = httpx.get(mock_services["urls"]["IAM"] + "/auth/me", headers={
        "Authorization": "Bearer " + token, "X-Service-Token": mock_services["token"]}, trust_env=False)
    assert response.status_code == 200


@pytest.mark.parametrize("kind", ["expired", "issuer", "audience", "altered", "unknown-key", "role", "missing-exp", "malformed-exp", "hs256"])
def test_iam_rejects_invalid_jwt(mock_client, mock_services, kind):
    now = datetime.now(timezone.utc)
    claims = {"sub": "20001", "username": "mock_admin", "role": "admin", "iss": "medinet-iam-mock",
              "aud": "medinet-pab", "iat": now, "exp": now + timedelta(minutes=10)}
    if kind == "expired":
        claims["exp"] = now - timedelta(seconds=1)
    if kind == "issuer":
        claims["iss"] = "otro-iam"
    if kind == "audience":
        claims["aud"] = "otro-modulo"
    if kind == "role":
        claims["role"] = "root"
    if kind == "missing-exp":
        del claims["exp"]
    if kind == "malformed-exp":
        claims["exp"] = []
    key = (mock_services["private"] / "secrets/iam_private.pem").read_text()
    token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "unknown" if kind == "unknown-key" else "eva04-iam-rsa-1"})
    if kind == "altered":
        segments = token.split(".")
        segments[2] = ("a" if segments[2][0] != "a" else "b") + segments[2][1:]
        token = ".".join(segments)
    if kind == "hs256":
        token = jwt.encode(claims, "test-only-local-key-with-32-characters", algorithm="HS256")
    assert mock_client.get("/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401


@pytest.mark.parametrize("role", ["viewer", "coordinator"])
def test_iam_roles_and_admin_diagnostics(mock_client, mock_services, role):
    login(mock_client, mock_services, role)
    assert mock_client.get("/integrations/status").status_code == 403
    assert mock_client.get("/integrations/events").status_code == 403
    assert mock_client.post("/integrations/events/retry").status_code == 403
    assert mock_client.post("/operating-rooms", json={"code": "DENIED", "name": "No crear"}).status_code == 403
    if role == "viewer":
        assert mock_client.post("/surgeries", json=body(1)).status_code == 403


def test_pac_med_http_catalogs(mock_client):
    assert mock_client.get("/patients").json()[0]["id"] == 600001
    assert mock_client.get("/patients/600001").json()["reference"] == "EVA04-P01"
    assert mock_client.get("/medical-staff").json()[0]["id"] == 800001
    assert mock_client.get("/medical-staff/800001").json()["specialty"] == "Cirugía general"
    assert mock_client.post("/patients", json={"reference": "LOCAL", "full_name": "Ficticio"}).status_code == 409


@pytest.mark.parametrize("field,value", [("patient_id", 699999), ("staff_ids", [899999])])
def test_pac_med_missing_resources(mock_client, field, value):
    payload = body(room(mock_client))
    payload[field] = value
    assert mock_client.post("/surgeries", json=payload).status_code == 404
    assert mock_client.get("/surgeries").json() == []


@pytest.mark.parametrize("service,path", [("PAC", "/patients"), ("MED", "/medical-staff"), ("IAM", "/auth/me")])
def test_provider_unavailable_fails_closed(mock_client, monkeypatch, service, path):
    monkeypatch.setenv(service + "_BASE_URL", f"http://127.0.0.1:{free_port()}")
    assert mock_client.get(path).status_code == 503
    if service in {"PAC", "MED"}:
        assert mock_client.post("/surgeries", json=body(room(mock_client))).status_code == 503
        status = mock_client.get("/integrations/status").json()
        assert status["services"][service]["status"] == "unavailable"
    else:
        assert mock_client.post("/auth/login", json={"username": "admin", "password": "valid-password-test-123"}).status_code == 503


def test_aud_http_deduplicates_and_protects_read(mock_services):
    url = mock_services["urls"]["AUD"] + "/events"
    event = {"event_id": str(uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(), "module": "PAB",
             "user": "mock_admin", "event_type": "surgery.scheduled", "resource_id": "surgery:123",
             "correlation_id": str(uuid4())}
    headers = {"X-Service-Token": mock_services["token"]}
    with httpx.Client(trust_env=False) as client:
        assert client.get(url).status_code == 401
        assert client.post(url, json=event).status_code == 401
        assert client.post(url, headers=headers, json=event).status_code == 201
        duplicate = client.post(url, headers=headers, json=event)
        assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
        assert client.post(url, headers=headers, json={**event, "resource_id": "surgery:456"}).status_code == 409
        assert sum(item["event_id"] == event["event_id"] for item in client.get(url + "?limit=100", headers=headers).json()) == 1
        assert client.post(url, headers=headers, json={**event, "password": "must-not-store"}).status_code == 422


@pytest.mark.postgres
def test_eva04_postgres_http_complete_flow(seed_session, mock_services, monkeypatch):
    configure(monkeypatch, mock_services)
    def override():
        with seed_session() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            login(client, mock_services, "coordinator")
            with seed_session.begin() as db:
                record = OperatingRoom(code="EVA04-PG", name="Pabellón PG ficticio", status="available")
                db.add(record)
                db.flush()
                rid = record.id
            payload = body(rid)
            correlation = str(uuid4())
            response = client.post("/surgeries", json=payload, headers={"X-Correlation-ID": correlation})
            assert response.status_code == 201, response.text
            assert response.headers["X-Audit-Delivery"] == "delivered"
            sid, event_id = response.json()["id"], response.headers["X-Audit-Event-ID"]
            with seed_session() as db:
                stored = db.get(Surgery, sid)
                assert stored.patient_id == 600001 and stored.staff[0].id == 800001
                outbox = db.get(IntegrationOutbox, event_id)
                assert outbox.delivered_at is not None and outbox.payload["correlation_id"] == correlation
                assert db.scalar(text("SELECT count(*) FROM audit_events")) == 1
            assert client.post("/surgeries", json=payload).status_code == 409
            for state in ("in_progress", "completed"):
                assert client.patch(f"/surgeries/{sid}/status", json={"status": state}).status_code == 200
            with seed_session() as db:
                assert db.get(Surgery, sid).status == "completed"
            login(client, mock_services)
            events = client.get("/integrations/events?limit=100").json()
            delivered = [event for event in events["received_by_aud"] if event["resource_id"] == f"surgery:{sid}"]
            assert {e["event_type"] for e in delivered} >= {"surgery.scheduled", "surgery.status_changed", "surgery.completed"}
            assert any(e["event_id"] == event_id for e in delivered)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.postgres
def test_eva04_aud_failure_retry_and_no_duplicates(seed_session, mock_services, monkeypatch):
    configure(monkeypatch, mock_services)
    def override():
        with seed_session() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            login(client, mock_services)
            rid = room(client)
            original = mock_services["urls"]["AUD"]
            monkeypatch.setenv("AUD_BASE_URL", f"http://127.0.0.1:{free_port()}")
            result = client.post("/surgeries", json=body(rid))
            assert result.status_code == 201
            assert result.headers["X-Audit-Delivery"] == "pending"
            eid = result.headers["X-Audit-Event-ID"]
            with seed_session() as db:
                row = db.get(IntegrationOutbox, eid)
                assert row.delivered_at is None and row.attempts == 1 and row.last_error
                assert db.get(Surgery, result.json()["id"])
                payload = row.payload
            assert client.get("/integrations/events").json()["aud_status"] == "unavailable"
            monkeypatch.setenv("AUD_BASE_URL", original)
            # Simular acuse perdido: AUD recibió, PAB todavía mantiene pendiente.
            assert httpx.post(original + "/events", json=payload,
                headers={"X-Service-Token": mock_services["token"]}, trust_env=False).status_code == 201
            def attempt(_):
                with seed_session() as db:
                    return deliver(db, eid)
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert all(pool.map(attempt, range(2)))
            retry = client.post("/integrations/events/retry").json()
            assert retry["attempted"] == 0
            events = client.get("/integrations/events?limit=100").json()
            assert sum(event["event_id"] == eid for event in events["received_by_aud"]) == 1
            assert next(event for event in events["local"] if event["event_id"] == eid)["delivery"] == "delivered"
            # Cancelación produce su evento específico y conserva auditoría EVA 3.
            cancelled = client.patch(f"/surgeries/{result.json()['id']}/status", json={"status": "cancelled"})
            assert cancelled.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_local_eva03_mode_is_explicit(client, monkeypatch):
    monkeypatch.setenv("INTEGRATION_MODE", "local")
    assert client.get("/patients").status_code == 200
    assert client.get("/system/config").json() == {"integration_mode": "local", "catalog_writable": True}
    assert client.get("/integrations/status").json()["services"]["IAM"]["status"] == "disabled"


def test_real_mode_requires_confirmed_contracts(monkeypatch):
    monkeypatch.setenv("INTEGRATION_MODE", "real")
    with pytest.raises(RuntimeError, match="contratos oficiales"):
        integration_settings()
