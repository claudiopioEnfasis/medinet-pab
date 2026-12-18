"""Diagnóstico de demostración, restringido a administradores en el servidor."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, text
import jwt
import json
from pydantic import TypeAdapter, ValidationError
from .event_contract import AuditEnvelope
from sqlalchemy.orm import Session

from .audit import retry_pending
from .config import integration_settings
from .db import get_db
from .integrations import catalog, remote
from .models import IntegrationOutbox
from .security import current_user, require_roles

router = APIRouter()


@router.get("/system/config", tags=["Sistema"], dependencies=[Depends(current_user)])
def config():
    mode = integration_settings().mode
    return {"integration_mode": mode, "catalog_writable": mode == "local"}


@router.get("/integrations/status", tags=["Integraciones"], dependencies=[Depends(require_roles("admin"))])
def status(db: Session = Depends(get_db)):
    settings = integration_settings()
    services = {}
    for name in ("IAM", "PAC", "MED", "AUD"):
        state = "disabled"
        if settings.mode != "local":
            try:
                if name in {"PAC", "MED"}:
                    catalog(name)
                elif name == "IAM":
                    result = remote(name, "GET", "/.well-known/jwks.json")
                    if not isinstance(result, dict) or not result.get("keys"):
                        raise HTTPException(502, "JWKS inválido")
                    for key in result["keys"]:
                        if key.get("alg") != "RS256" or key.get("use") != "sig" or not key.get("kid"):
                            raise ValueError("JWKS inválido")
                        jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key))
                else:
                    result = remote(name, "GET", "/events?limit=1")
                    TypeAdapter(list[AuditEnvelope]).validate_python(result)
                state = "connected"
            except (HTTPException, ValueError, TypeError, AttributeError, jwt.PyJWTError):
                state = "unavailable"
        services[name] = {"status": state, "label": "MOCK" if settings.mode == "mock" else "LOCAL"}
    try:
        db.execute(text("SELECT 1"))
        pg = "connected"
    except Exception:
        db.rollback()
        pg = "unavailable"
    services["PostgreSQL"] = {"status": pg, "label": "REAL"}
    return {"mode": settings.mode, "checked_at": datetime.now(timezone.utc), "services": services}


@router.get("/integrations/events", tags=["Integraciones"], dependencies=[Depends(require_roles("admin"))])
def events(limit: int = Query(ge=1, le=100, default=30), db: Session = Depends(get_db)):
    rows = db.scalars(select(IntegrationOutbox).order_by(IntegrationOutbox.created_at.desc()).limit(limit)).all()
    local = [{**row.payload, "delivery": "local" if row.mode == "local" else "delivered" if row.delivered_at else "pending",
              "attempts": row.attempts, "last_error": row.last_error} for row in rows]
    if integration_settings().mode == "local":
        return {"local": local, "received_by_aud": [], "aud_status": "disabled"}
    try:
        received = remote("AUD", "GET", f"/events?limit={limit}")
        TypeAdapter(list[AuditEnvelope]).validate_python(received)
        return {"local": local, "received_by_aud": received, "aud_status": "connected"}
    except (HTTPException, ValidationError):
        return {"local": local, "received_by_aud": [], "aud_status": "unavailable"}


@router.post("/integrations/events/retry", tags=["Integraciones"], dependencies=[Depends(require_roles("admin"))])
def retry(db: Session = Depends(get_db)):
    return retry_pending(db)
