"""Configuración explícita: ningún modo permite fallback automático."""
from dataclasses import dataclass
import os
from pathlib import Path
from urllib.parse import urlsplit


def secret_value(name: str) -> str:
    path = os.getenv(name + "_FILE")
    return Path(path).read_text().strip() if path else os.getenv(name, "")


@dataclass(frozen=True)
class IntegrationSettings:
    mode: str
    urls: dict[str, str]
    issuer: str
    audience: str
    timeout: float
    service_token: str


def integration_settings() -> IntegrationSettings:
    mode = os.getenv("INTEGRATION_MODE", "local")
    if mode not in {"local", "mock", "real"}:
        raise RuntimeError("INTEGRATION_MODE debe ser local, mock o real")
    # Los contratos oficiales todavía no están confirmados. No reutilizar
    # contratos de demostración contra producción por cambiar una URL.
    if mode == "real":
        raise RuntimeError("Modo real pendiente de contratos oficiales y revisión de seguridad")
    urls = {name: os.getenv(name + "_BASE_URL", "").rstrip("/") for name in ("IAM", "PAC", "MED", "AUD")}
    timeout = float(os.getenv("INTEGRATION_TIMEOUT_SECONDS", "5"))
    if not 0 < timeout <= 30:
        raise RuntimeError("Timeout de integración fuera de rango")
    token = secret_value("INTEGRATION_SERVICE_TOKEN")
    if mode != "local":
        for url in urls.values():
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
                raise RuntimeError("URL de integración ausente o inválida")
        if len(token) < 32:
            raise RuntimeError("Falta secreto de autenticación entre servicios")
    return IntegrationSettings(mode, urls, os.getenv("IAM_JWT_ISSUER", "medinet-iam-mock"),
                               os.getenv("IAM_JWT_AUDIENCE", "medinet-pab"), timeout, token)
