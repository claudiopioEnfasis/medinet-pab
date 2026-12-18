"""Audita blobs exactos del índice Git; no lee ni publica secretos ignorados."""
import argparse
import json
from pathlib import PurePosixPath, Path
import re

from scripts.process import GIT, run_process

PRIVATE_KEY = re.compile(rb"-----BEGIN " + rb"(?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----")
PRIVATE_DIRECTORIES = {".aws", ".ssh", ".eva04", ".git", ".venv", "backups", "reports", ".terraform"}
PRIVATE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".dump", ".backup", ".sqlite3", ".sqlite", ".db", ".tfplan", ".sql", ".log"}


def inspect_blob(path, content, mode="100644"):
    name = PurePosixPath(path)
    leaf = name.name.lower()
    if mode not in {"100644", "100755"}:
        raise ValueError(f"Modo de archivo no admitido en publicación: {path}")
    private = bool(set(name.parts) & PRIVATE_DIRECTORIES)
    private |= leaf.startswith(".env") and leaf != ".env.example"
    private |= leaf.endswith(".env") or ".tfstate" in leaf
    private |= leaf.endswith((".tfvars", ".tfvars.json", ".sql.gz"))
    private |= name.suffix.lower() in PRIVATE_SUFFIXES
    private |= leaf in {".pgpass", ".netrc", ".npmrc", ".pypirc", ".envrc"}
    private |= leaf.startswith(("id_rsa", "id_ed25519", "id_ecdsa"))
    private |= leaf.startswith("credentials") and leaf.endswith(".json")
    if private:
        raise ValueError(f"Archivo privado no publicable: {path}")
    if PRIVATE_KEY.search(content):
        raise ValueError(f"Contenido de clave privada en archivo publicable: {path}")


def inspect_index():
    raw = run_process([GIT, "ls-files", "--stage", "-z"], capture_output=True).stdout
    entries = [entry.split("\t", 1) for entry in raw.split("\0") if entry]
    paths, size = [], 0
    for metadata, path in entries:
        mode, sha, stage = metadata.split()
        if stage != "0" or not re.fullmatch(r"[0-9a-f]{40,64}", sha):
            raise ValueError("Índice Git con conflictos o blob inválido")
        data = run_process([GIT, "cat-file", "blob", sha], capture_output=True, text=False).stdout
        inspect_blob(path, data, mode)
        size += len(data)
        paths.append(path)
    if not paths:
        raise ValueError("Índice vacío: no hay archivos auditables")
    return {"scope": "exact_git_index_blobs", "files_reviewed": len(paths), "bytes_reviewed": size,
            "private_files": 0, "private_key_blocks": 0, "files": sorted(paths)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = inspect_index()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps({key: value for key, value in result.items() if key != "files"}, ensure_ascii=False))
