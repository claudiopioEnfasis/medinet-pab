"""Evidencia HTTP del stack Docker EVA 4, con datos exclusivamente ficticios."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from scripts.process import DOCKER, ensure, run_process
from uuid import uuid4
from urllib.parse import urlsplit

import httpx


def verify(url: str, credentials_file: Path, output: Path):
    parsed = urlsplit(url)
    if parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("El ensayo de escritura exige stack demo local aislado")
    credentials = json.loads(credentials_file.read_text())
    evidence = {"checked_at": datetime.now(timezone.utc).isoformat(), "url": url, "checks": {}}
    with httpx.Client(base_url=url + "/api", timeout=40, trust_env=False) as client:
        def login(role):
            username = "mock_" + role
            response = client.post("/auth/login", json={"username": username, "password": credentials[username]})
            ensure(response.status_code == 200, 'eva04_smoke: verificación en línea 23')
            client.headers["Authorization"] = "Bearer " + response.json()["access_token"]
            evidence["checks"]["login_" + role] = True
        login("admin")
        ensure(client.get("/system/config").json()["integration_mode"] == "mock", 'eva04_smoke: verificación en línea 27')
        diagnostics = client.get("/integrations/status").json()
        ensure(all(item["status"] == "connected" for item in diagnostics["services"].values()), diagnostics)
        evidence["integrations"] = diagnostics
        patients, staff = client.get("/patients").json(), client.get("/medical-staff").json()
        evidence["catalog_counts"] = {"PAC": len(patients), "MED": len(staff)}
        room = client.post("/operating-rooms", json={"code": "EVA04-SMOKE-" + uuid4().hex[:8], "name": "Pabellón FICTICIO de verificación"})
        ensure(room.status_code == 201, 'eva04_smoke: verificación en línea 34')
        payload = {"room_id": room.json()["id"], "patient_id": patients[0]["id"], "staff_ids": [staff[0]["id"]],
                   "procedure": "EVA04 · Procedimiento FICTICIO verificable", "urgency": "elective",
                   "starts_at": "2097-02-03T10:00:00Z", "ends_at": "2097-02-03T11:00:00Z"}
        # Fechas diferentes por ejecución para evitar conflictos entre datos sintéticos conservados.
        minute = int(uuid4().hex[:4], 16) % (24 * 60)
        day = 1 + int(uuid4().hex[:4], 16) % 20
        payload["starts_at"] = f"2097-02-{day:02d}T{minute // 60:02d}:{minute % 60:02d}:00Z"
        from datetime import timedelta
        payload["ends_at"] = (datetime.fromisoformat(payload["starts_at"].replace("Z", "+00:00")) + timedelta(minutes=30)).isoformat()
        correlation = str(uuid4())
        created = client.post("/surgeries", json=payload, headers={"X-Correlation-ID": correlation})
        ensure(created.status_code == 201, created.text)
        ensure(created.headers["X-Audit-Delivery"] == "delivered", 'eva04_smoke: verificación en línea 47')
        sid = created.json()["id"]
        event_id = created.headers["X-Audit-Event-ID"]
        ensure(client.post("/surgeries", json=payload).status_code == 409, 'eva04_smoke: verificación en línea 50')
        for state in ("in_progress", "completed"):
            ensure(client.patch(f"/surgeries/{sid}/status", json={"status": state}).status_code == 200, 'eva04_smoke: verificación en línea 52')
        ensure(client.get(f"/surgeries/{sid}").json()["status"] == "completed", 'eva04_smoke: verificación en línea 53')
        # Segunda cirugía para comprobar cancelación real y su evento.
        ensure(client.patch(f"/operating-rooms/{payload['room_id']}/status", json={"status": "available"}).status_code == 200, 'eva04_smoke: verificación en línea 55')
        second = client.post("/surgeries", json=payload)
        ensure(second.status_code == 201, 'eva04_smoke: verificación en línea 57')
        ensure(client.patch(f"/surgeries/{second.json()['id']}/status", json={"status": "cancelled"}).status_code == 200, 'eva04_smoke: verificación en línea 58')
        ensure(client.post("/surgeries", json={**payload, "patient_id": 699999}).status_code == 404, 'eva04_smoke: verificación en línea 59')
        ensure(client.post("/surgeries", json={**payload, "staff_ids": [899999]}).status_code == 404, 'eva04_smoke: verificación en línea 60')
        audit = client.get("/integrations/events?limit=100").json()
        received = next(event for event in audit["received_by_aud"] if event["event_id"] == event_id)
        ensure(received["correlation_id"] == correlation, 'eva04_smoke: verificación en línea 63')
        ensure({"surgery.scheduled", "surgery.status_changed", "surgery.completed", "surgery.cancelled"}.issubset({e["event_type"] for e in audit["received_by_aud"]}), 'eva04_smoke: verificación en línea 64')
        evidence.update(surgery=created.json(), final_status="completed", audit_receipt=received)
        evidence["checks"].update(schedule=True, conflict_rejected=True, transitions=True, cancellation=True,
                                   unknown_resources_rejected=True, aud_received=True)
        ensure(client.post("/integrations/events/retry").json()["attempted"] == 0, 'eva04_smoke: verificación en línea 68')
        for role in ("viewer", "coordinator"):
            login(role)
            ensure(client.get("/integrations/events").status_code == 403, 'eva04_smoke: verificación en línea 71')
            if role == "viewer":
                ensure(client.post("/surgeries", json=payload).status_code == 403, 'eva04_smoke: verificación en línea 73')
        evidence["checks"]["rbac"] = True
    # Consultar la base real usando el rol runtime del contenedor, sin revelar URL.
    code = """import json, sys
from sqlalchemy import text
from app.db import engine
with engine.connect() as connection:
    row = connection.execute(text('SELECT id, status FROM surgeries WHERE id=:id'),
                             {'id': int(sys.argv[1])}).mappings().one()
    print(json.dumps(dict(row)))
"""
    result = run_process([DOCKER, "compose", "--env-file", ".eva04/config.env", "-f", "compose.eva04.yaml", "exec", "-T", "api", "python", "-c", code, str(int(sid))],
                         check=True, capture_output=True, text=True, timeout=30)
    stored = json.loads(result.stdout)
    ensure(stored == {"id": sid, "status": "completed"}, 'eva04_smoke: verificación en línea 82')
    evidence["postgresql_record"] = stored
    evidence["checks"]["postgresql_persistence"] = True
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(evidence, indent=2, ensure_ascii=False))
    print(json.dumps(evidence, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3404")
    parser.add_argument("--credentials-file", type=Path, default=Path(".eva04/credentials.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/eva04/docker-smoke.json"))
    parser.add_argument("--allow-write", action="store_true")
    args = parser.parse_args()
    if not args.allow_write:
        parser.error("Confirmar datos sintéticos y stack aislado con --allow-write")
    verify(args.url.rstrip("/"), args.credentials_file, args.output)
