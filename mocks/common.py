"""Autenticación de servicio y salud común, sin acceso a PostgreSQL PAB."""
from secrets import compare_digest

from fastapi import Header, HTTPException, FastAPI
from app.config import secret_value


def service_auth(x_service_token: str | None = Header(default=None)):
    expected = secret_value("INTEGRATION_SERVICE_TOKEN")
    if len(expected) < 32 or not compare_digest(x_service_token or "", expected):
        raise HTTPException(401, "Servicio no autenticado")


def mock_app(name: str, readiness=None) -> FastAPI:
    app = FastAPI(title=f"MOCK {name} — contrato propuesto EVA 4", version="0.1.0")

    @app.get("/health")
    def health():
        if readiness is not None:
            try:
                readiness()
            except Exception:
                raise HTTPException(503, "Dependencias del mock no disponibles") from None
        return {"status": "ok", "service": name, "simulation": "MOCK"}

    return app
