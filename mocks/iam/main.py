"""IAM ficticio, Grupo 2. Clave privada y usuarios aprovisionados fuera de Git."""
from datetime import datetime, timezone, timedelta
from functools import lru_cache
import json
import os
from pathlib import Path
from threading import Lock
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from cryptography.hazmat.primitives import serialization
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from app.config import secret_value
from app.schemas import LoginRequest, TokenOut, UserOut
from mocks.common import mock_app, service_auth

app = mock_app("IAM", readiness=lambda: (key(), users()))
SCHEME = HTTPBearer(auto_error=False)
HASHER = PasswordHasher(time_cost=3, memory_cost=19456, parallelism=1)
DUMMY = HASHER.hash("dummy-iam-not-a-user")
LOCK = Lock()
FAILURES = {}
KID = "eva04-iam-rsa-1"


@lru_cache
def users():
    return json.loads(Path(os.environ["IAM_USERS_FILE"]).read_text())


@lru_cache
def key():
    return serialization.load_pem_private_key(secret_value("IAM_PRIVATE_KEY").encode(), password=None)


def issuer():
    return os.getenv("IAM_JWT_ISSUER", "medinet-iam-mock")


def audience():
    return os.getenv("IAM_JWT_AUDIENCE", "medinet-pab")


@app.get("/.well-known/jwks.json")
def jwks():
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key().public_key()))
    return {"keys": [{**public, "kid": KID, "use": "sig", "alg": "RS256"}]}


@app.post("/auth/login", response_model=TokenOut, dependencies=[Depends(service_auth)])
def login(payload: LoginRequest):
    user = users().get(payload.username)
    # Contador atómico por cuenta; nginx conserva además rate limit por IP.
    with LOCK:
        count, until = FAILURES.get(payload.username, (0, 0))
        try:
            valid = HASHER.verify(user["password_hash"] if user else DUMMY, payload.password)
        except (VerificationError, InvalidHashError):
            valid = False
        if not user or not user.get("is_active", True) or time.time() < until:
            raise HTTPException(401, "Credenciales incorrectas o cuenta bloqueada")
        if not valid:
            count += 1
            FAILURES[payload.username] = (0, time.time() + 900) if count >= 5 else (count, 0)
            raise HTTPException(401, "Credenciales incorrectas o cuenta bloqueada")
        FAILURES.pop(payload.username, None)
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": str(user["id"]), "username": payload.username, "role": user["role"],
                        "iss": issuer(), "aud": audience(), "iat": now,
                        "exp": now + timedelta(minutes=30)}, key(), algorithm="RS256", headers={"kid": KID})
    return TokenOut(access_token=token, expires_in=1800)


@app.get("/auth/me", response_model=UserOut, dependencies=[Depends(service_auth)])
def me(credentials: HTTPAuthorizationCredentials | None = Depends(SCHEME)):
    try:
        if not credentials or jwt.get_unverified_header(credentials.credentials).get("kid") != KID:
            raise ValueError("Token inválido")
        claims = jwt.decode(credentials.credentials, key().public_key(), algorithms=["RS256"],
                            issuer=issuer(), audience=audience(),
                            options={"require": ["sub", "exp", "iss", "aud", "iat", "username", "role"]})
        user = users()[claims["username"]]
        if str(user["id"]) != claims["sub"] or user["role"] != claims["role"] or not user.get("is_active", True):
            raise ValueError("Usuario inválido")
        return UserOut(id=user["id"], username=claims["username"], role=user["role"])
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise HTTPException(401, "No autenticado") from None
