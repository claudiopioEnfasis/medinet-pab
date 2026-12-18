"""Clientes REST de contratos propuestos EVA 4. Errores cerrados, sin datos alternativos."""
import json
from typing import Literal

import httpx
import jwt
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, TypeAdapter
from sqlalchemy.orm import Session

from .config import integration_settings
from .locking import lock_keys
from .models import MedicalStaff, Patient
from .schemas import LoginRequest, MedicalStaffOut, PatientOut, TokenOut


class Identity(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(gt=0, strict=True)
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-z][a-z0-9_.-]+$")
    role: Literal["admin", "coordinator", "viewer"]
    is_active: Literal[True] = True


def remote(service: str, method: str, path: str, *, body=None, bearer=None):
    settings = integration_settings()
    if settings.mode == "local":
        raise HTTPException(409, "Integración externa deshabilitada en modo local EVA 3")
    headers = {"X-Service-Token": settings.service_token}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    try:
        with httpx.Client(timeout=settings.timeout, trust_env=False, follow_redirects=False) as client:
            result = client.request(method, settings.urls[service] + path, json=body, headers=headers)
        if result.status_code == 404:
            raise HTTPException(404, f"{service}: recurso inexistente")
        if result.status_code == 401 and service == "IAM" and path == "/auth/login":
            raise HTTPException(401, "Credenciales incorrectas o cuenta bloqueada")
        if not 200 <= result.status_code < 300:
            raise HTTPException(503, f"{service}: servicio no disponible")
        return result.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, f"{service}: comunicación no disponible") from None


def validate_identity(token: str) -> Identity:
    invalid = HTTPException(401, "No autenticado", headers={"WWW-Authenticate": "Bearer"})
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise invalid
    except jwt.InvalidTokenError:
        raise invalid from None
    jwks = remote("IAM", "GET", "/.well-known/jwks.json")
    settings = integration_settings()
    try:
        keys = [item for item in jwks["keys"] if item.get("kid") == header["kid"]
                and item.get("kty") == "RSA" and item.get("alg") == "RS256" and item.get("use") == "sig"]
        if len(keys) != 1:
            raise invalid
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(keys[0]))
        claims = jwt.decode(token, public_key, algorithms=["RS256"], issuer=settings.issuer,
                            audience=settings.audience,
                            options={"require": ["sub", "iss", "aud", "exp", "iat", "username", "role"]})
        if not claims["sub"].isdigit() or claims.get("is_active", True) is not True:
            raise invalid
        return Identity(id=int(claims["sub"]), username=claims["username"], role=claims["role"])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError, ValidationError):
        raise invalid from None


def iam_login(payload: LoginRequest) -> tuple[TokenOut, Identity]:
    result = remote("IAM", "POST", "/auth/login", body=payload.model_dump())
    try:
        token = TokenOut.model_validate(result)
        if not 0 < token.expires_in <= 3600:
            raise ValueError("Respuesta IAM inválida")
    except (ValidationError, ValueError):
        raise HTTPException(502, "IAM: contrato de autenticación inválido") from None
    return token, validate_identity(token.access_token)


def catalog(service: str, identifier: int | None = None):
    model = PatientOut if service == "PAC" else MedicalStaffOut
    path = "/patients" if service == "PAC" else "/medical-staff"
    data = remote(service, "GET", path + (f"/{identifier}" if identifier is not None else ""))
    try:
        if identifier is not None:
            record = model.model_validate(data)
            if record.id != identifier or record.id <= 0:
                raise ValueError("ID inconsistente")
            return record
        records = TypeAdapter(list[model]).validate_python(data)
        if any(item.id <= 0 for item in records) or len({item.id for item in records}) != len(records):
            raise ValueError("IDs inválidos")
        return records
    except (ValidationError, ValueError):
        raise HTTPException(502, f"{service}: contrato de catálogo inválido") from None


def validate_resources(db: Session, patient_id: int, staff_ids: list[int]):
    if integration_settings().mode == "local":
        return
    # Consultar cada selección, incluso si ya existe una copia referencial local.
    patient = catalog("PAC", patient_id)
    staff = [catalog("MED", sid) for sid in staff_ids]
    lock_keys(db, ["catalog:patients", "catalog:medical_staff"])
    for model, incoming in [(Patient, patient), *((MedicalStaff, member) for member in staff)]:
        existing = db.get(model, incoming.id)
        if existing is not None and existing.reference != incoming.reference:
            raise HTTPException(409, "Colisión de identificadores del proveedor con datos locales")
        if existing is None:
            existing = model(**incoming.model_dump())
            db.add(existing)
        else:
            for key, value in incoming.model_dump().items():
                setattr(existing, key, value)
    try:
        db.flush()
    except Exception:
        db.rollback()
        raise HTTPException(409, "No se pudo sincronizar la referencia del proveedor") from None


def require_local_catalog():
    if integration_settings().mode != "local":
        raise HTTPException(409, "El catálogo se administra en PAC/MED; creación local solo en modo EVA 3")
