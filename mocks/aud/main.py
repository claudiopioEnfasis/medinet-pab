"""AUD ficticio, Grupo 1. Recepción persistente, protegida e idempotente."""
import json
import os
import sqlite3

from fastapi import Depends, HTTPException, Query, Response

from app.event_contract import AuditEnvelope
from mocks.common import mock_app, service_auth



def connection():
    db = sqlite3.connect(os.getenv("AUD_DATABASE_PATH", "/data/events.sqlite3"), timeout=5)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS events (event_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, payload TEXT NOT NULL)")
    return db


def storage_ready():
    db = connection()
    try:
        db.execute("SELECT 1")
    finally:
        db.close()


app = mock_app("AUD", readiness=storage_ready)


@app.post("/events", dependencies=[Depends(service_auth)])
def receive(event: AuditEnvelope, response: Response):
    payload = json.dumps(event.model_dump(mode="json"), sort_keys=True)
    try:
        with connection() as db:
            cursor = db.execute("INSERT OR IGNORE INTO events(event_id, timestamp, payload) VALUES (?, ?, ?)",
                                (str(event.event_id), event.timestamp.isoformat(), payload))
            inserted = cursor.rowcount == 1
            stored = db.execute("SELECT payload FROM events WHERE event_id = ?", (str(event.event_id),)).fetchone()[0]
            if stored != payload:
                raise HTTPException(409, "event_id ya utilizado con otro contenido")
        response.status_code = 201 if inserted else 200
        return {"event_id": str(event.event_id), "received": True, "duplicate": not inserted}
    except sqlite3.Error:
        raise HTTPException(503, "AUD: persistencia no disponible") from None
    finally:
        if 'db' in locals():
            db.close()


@app.get("/events", response_model=list[AuditEnvelope], dependencies=[Depends(service_auth)])
def events(limit: int = Query(default=30, ge=1, le=100)):
    try:
        with connection() as db:
            rows = db.execute("SELECT payload FROM events ORDER BY timestamp DESC, event_id DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(row[0]) for row in rows]
    except sqlite3.Error:
        raise HTTPException(503, "AUD: persistencia no disponible") from None
    finally:
        if 'db' in locals():
            db.close()
