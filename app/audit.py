"""Outbox durable: commit de negocio + evento; entrega confirmada e idempotente."""
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import integration_settings
from .event_contract import AuditEnvelope
from .integrations import remote
from .models import IntegrationOutbox


def enqueue(db: Session, user, event_type: str, resource_id: str, correlation_id: UUID) -> IntegrationOutbox:
    event = AuditEnvelope(event_id=uuid4(), timestamp=datetime.now(timezone.utc),
                          user=user.username, event_type=event_type,
                          resource_id=resource_id, correlation_id=correlation_id)
    row = IntegrationOutbox(event_id=str(event.event_id), payload=event.model_dump(mode="json"),
                     mode=integration_settings().mode, created_at=event.timestamp)
    db.add(row)
    return row


def deliver(db: Session, event_id: str) -> bool:
    # Retiene el bloqueo hasta registrar acuse/error: workers concurrentes no
    # envían el mismo evento a la vez. AUD también deduplica ante acuse perdido.
    row = db.scalar(select(IntegrationOutbox).where(IntegrationOutbox.event_id == event_id).with_for_update().execution_options(populate_existing=True))
    if row is None:
        return False
    if row.delivered_at is not None:
        return True
    if row.mode == "local" or row.mode != integration_settings().mode:
        return False
    row.attempts += 1
    try:
        receipt = remote("AUD", "POST", "/events", body=row.payload)
        if not isinstance(receipt, dict) or receipt.get("event_id") != row.event_id or receipt.get("received") is not True:
            raise HTTPException(502, "AUD: acuse inválido")
        row.delivered_at = datetime.now(timezone.utc)
        row.last_error = None
    except HTTPException as exc:
        row.last_error = str(exc.detail)[:160]
    db.commit()
    return row.delivered_at is not None


def finish(db: Session, row: IntegrationOutbox, response: Response):
    # Llamar solo después del commit de negocio. Un AUD caído no revierte una
    # cirugía ya persistida ni la anuncia fallida de forma engañosa.
    response.headers["X-Audit-Event-ID"] = row.event_id
    response.headers["X-Audit-Delivery"] = (
        "local" if row.mode == "local" else "delivered" if deliver(db, row.event_id) else "pending"
    )


def retry_pending(db: Session, limit: int = 20):
    mode = integration_settings().mode
    if mode == "local":
        return {"attempted": 0, "delivered": 0}
    ids = list(db.scalars(select(IntegrationOutbox.event_id).where(
        IntegrationOutbox.delivered_at.is_(None), IntegrationOutbox.mode == mode,
    ).order_by(IntegrationOutbox.created_at).limit(limit)))
    delivered = sum(deliver(db, identifier) for identifier in ids)
    return {"attempted": len(ids), "delivered": delivered}
