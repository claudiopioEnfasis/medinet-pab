"""Genera secretos sintéticos una sola vez; no lee ni sobrescribe archivos .env."""
import argparse
import json
import os
from pathlib import Path
import secrets

from argon2 import PasswordHasher
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def setup(directory: Path):
    if directory.exists():
        required = [directory / "config.env", directory / "credentials.json"] + [
            directory / "secrets" / name for name in ("db_owner_password", "db_runtime_password", "service_token", "iam_private.pem", "iam_users.json")]
        if not all(path.is_file() for path in required):
            raise RuntimeError("Directorio incompleto: preservar y revisar manualmente; no se sobrescriben secretos")
        print("Configuración EVA 4 existente conservada")
        return
    directory.mkdir(mode=0o700, parents=True)
    private = directory / "secrets"
    private.mkdir(mode=0o700)

    def write(path, content, mode=0o600):
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(content)

    for name in ("db_owner_password", "db_runtime_password", "service_token"):
        write(private / name, secrets.token_hex(32), 0o644)
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    write(private / "iam_private.pem", key.private_bytes(serialization.Encoding.PEM,
          serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode(), 0o644)
    credentials, users = {}, {}
    hasher = PasswordHasher(time_cost=3, memory_cost=19456, parallelism=1)
    for identifier, role in enumerate(("admin", "coordinator", "viewer"), 20001):
        username = "mock_" + role
        password = secrets.token_hex(24)
        credentials[username] = password
        users[username] = {"id": identifier, "role": role, "is_active": True, "password_hash": hasher.hash(password)}
    write(private / "iam_users.json", json.dumps(users), 0o644)
    write(directory / "credentials.json", json.dumps(credentials, indent=2))
    write(directory / "config.env", "EVA04_HTTP_PORT=3404\n")
    print(f"Configuración privada creada en {directory}. Credenciales: {directory / 'credentials.json'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".eva04"))
    setup(parser.parse_args().directory)
