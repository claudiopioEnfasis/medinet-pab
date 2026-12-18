"""Pruebas destructivas solo de disponibilidad de contenedores MOCK propios.

Detiene/inicia servicios EVA 4; nunca elimina contenedores, datos ni volúmenes.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
from scripts.process import DOCKER, ensure, run_process
import time
from uuid import uuid4

import httpx

COMPOSE = [DOCKER, "compose", "--env-file", ".eva04/config.env", "-f", "compose.eva04.yaml"]


def control(action, service):
    if service not in {"mock-iam", "mock-pac", "mock-med", "mock-aud"}:
        raise ValueError("Solo mocks del stack EVA 4")
    run_process([*COMPOSE, action, service], check=True, capture_output=True, timeout=30)


def verify():
    credentials = json.loads(Path(".eva04/credentials.json").read_text())
    evidence = {"checked_at": datetime.now(timezone.utc).isoformat(), "checks": {}}
    with httpx.Client(base_url="http://127.0.0.1:3404/api", trust_env=False, timeout=40) as client:
        auth = {"username": "mock_admin", "password": credentials["mock_admin"]}
        result = client.post("/auth/login", json=auth)
        ensure(result.status_code == 200, 'eva04_resilience: verificación en línea 29')
        client.headers["Authorization"] = "Bearer " + result.json()["access_token"]
        ensure(client.get("/system/config").json()["integration_mode"] == "mock", 'eva04_resilience: verificación en línea 31')
        room = client.post("/operating-rooms", json={"code": "RESILIENCE-" + uuid4().hex[:10], "name": "Pabellón FICTICIO de resiliencia"}).json()
        payload = {"room_id": room["id"], "patient_id": 600001, "staff_ids": [800001], "procedure": "FICTICIO · Prueba de entrega pendiente",
                   "starts_at": "2095-03-04T10:00:00Z", "ends_at": "2095-03-04T11:00:00Z"}
        before = {event["event_id"] for event in client.get("/integrations/events?limit=100").json()["received_by_aud"]}
        def ready():
            for _ in range(40):
                result = client.get("/integrations/status")
                if result.status_code == 200 and all(x["status"] == "connected" for x in result.json()["services"].values()):
                    return
                time.sleep(0.5)
            raise RuntimeError("Servicio no recuperó disponibilidad")
        for service, endpoint in (("pac", "/patients"), ("med", "/medical-staff"), ("iam", "/auth/me")):
            control("stop", "mock-" + service)
            try:
                ensure(client.get(endpoint).status_code == 503, 'eva04_resilience: verificación en línea 46')
                ensure(client.post("/surgeries", json=payload).status_code == 503, 'eva04_resilience: verificación en línea 47')
                if service == "iam":
                    ensure(client.post("/auth/login", json=auth).status_code == 503, 'eva04_resilience: verificación en línea 49')
                else:
                    state = client.get("/integrations/status").json()["services"][service.upper()]
                    ensure(state["status"] == "unavailable", 'eva04_resilience: verificación en línea 52')
                evidence["checks"][service + "_unavailable_no_bypass"] = True
            finally:
                control("start", "mock-" + service)
                ready()
        control("stop", "mock-aud")
        try:
            result = client.post("/surgeries", json=payload)
            ensure(result.status_code == 201, result.text)
            ensure(result.headers["X-Audit-Delivery"] == "pending", 'eva04_resilience: verificación en línea 61')
            eid, sid = result.headers["X-Audit-Event-ID"], result.json()["id"]
            audit = client.get("/integrations/events?limit=100").json()
            ensure(audit["aud_status"] == "unavailable", 'eva04_resilience: verificación en línea 64')
            ensure(next(event for event in audit["local"] if event["event_id"] == eid)["delivery"] == "pending", 'eva04_resilience: verificación en línea 65')
            evidence["checks"]["aud_down_surgery_persisted_event_pending"] = True
        finally:
            control("start", "mock-aud")
            ready()
        # Sin retry manual: comprobar la recuperación automática del worker.
        for _ in range(30):
            audit = client.get("/integrations/events?limit=100").json()
            matches = [event for event in audit["received_by_aud"] if event["event_id"] == eid]
            local = next(event for event in audit["local"] if event["event_id"] == eid)
            if matches and local["delivery"] == "delivered":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Worker no confirmó entrega recuperada")
        ensure(len(matches) == 1, 'eva04_resilience: verificación en línea 80')
        ensure(before.issubset({event["event_id"] for event in audit["received_by_aud"]}), 'eva04_resilience: verificación en línea 81')
        ensure(client.post("/integrations/events/retry").json()["attempted"] == 0, 'eva04_resilience: verificación en línea 82')
        evidence["checks"].update(automatic_retry=True, aud_persistence_after_restart=True, no_duplicate_events=True)
        evidence.update(event_id=eid, surgery_id=sid, attempts=local["attempts"])
        ensure(client.patch(f"/surgeries/{sid}/status", json={"status": "cancelled"}).status_code == 200, 'eva04_resilience: verificación en línea 85')
    output = Path("reports/eva04/resilience.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(evidence, indent=2, ensure_ascii=False))
    print(json.dumps(evidence, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    verify()
