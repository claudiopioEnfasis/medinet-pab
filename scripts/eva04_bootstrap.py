"""Inicialización exclusiva de BD demo aislada: Alembic, rol mínimo y pabellones."""
import io
import json
import sys

from sqlalchemy import select, text

from app.config import secret_value
from app.db import engine, SessionLocal
from app.models import OperatingRoom
from scripts.db_privileges import provision
from scripts.migrate import migrate


def main():
    if engine.url.database != "medinet_eva04" or engine.url.host != "db" or engine.url.username != "eva04_owner":
        raise RuntimeError("Bootstrap habilitado exclusivamente en la BD Docker EVA 4 aislada")
    migrate()
    with engine.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname='medinet_runtime'"))
    if exists:
        provision()
    else:
        previous = sys.stdin
        try:
            sys.stdin = io.StringIO(json.dumps({"password": secret_value("RUNTIME_PASSWORD")}))
            provision(create=True)
        finally:
            sys.stdin = previous
    with SessionLocal.begin() as db:
        for index in range(1, 5):
            code = f"EVA04-PAB-{index:02d}"
            if not db.scalar(select(OperatingRoom.id).where(OperatingRoom.code == code)):
                db.add(OperatingRoom(code=code, name=f"Pabellón DEMO EVA 4 · {index:02d}", status="available"))
    print("EVA 4 inicializada; datos existentes conservados")


if __name__ == "__main__":
    main()
