"""Reintento durable de outbox. Nunca imprime payloads ni credenciales."""
import logging
import time

from app.audit import retry_pending
from app.config import integration_settings
from app.db import SessionLocal


def main():
    if integration_settings().mode == "local":
        raise RuntimeError("Worker externo no habilitado en modo local")
    while True:
        try:
            with SessionLocal() as db:
                result = retry_pending(db)
                if result["attempted"]:
                    logging.info("Outbox: %s", result)
        except Exception:
            logging.error("Outbox: reintento pendiente por error; revisar diagnóstico administrativo")
        time.sleep(10)


if __name__ == "__main__":
    main()
