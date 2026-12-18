"""Suite completa en PostgreSQL tmpfs nuevo; no utiliza .env ni volúmenes existentes."""
import argparse
import json
import os
from pathlib import Path
import secrets
from scripts.process import DOCKER, ensure, run_process
import sys
import time
from uuid import uuid4


def run(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    name = "medinet-eva04-test-" + uuid4().hex[:12]
    password = secrets.token_hex(32)
    environment = {**os.environ, "POSTGRES_USER": "ci_user", "POSTGRES_PASSWORD": password,
                   "POSTGRES_DB": "medinet_ci", "INTEGRATION_MODE": "local"}
    environment.pop("POSTGRES_PASSWORD_FILE", None)
    def docker(*args):
        return run_process([DOCKER, *args], env=environment, check=True, capture_output=True, text=True, timeout=60).stdout.strip()
    started = False
    try:
        docker("run", "-d", "--rm", "--name", name, "--label", "medinet.eva04.test=true",
               "--mount", "type=tmpfs,destination=/var/lib/postgresql/data", "-p", "127.0.0.1::5432",
               "-e", "POSTGRES_USER", "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB", "medinet-pab-eva04-db:dev")
        started = True
        port = docker("port", name, "5432/tcp").rsplit(":", 1)[1]
        environment["TEST_DATABASE_URL"] = f"postgresql+psycopg://ci_user:{password}@127.0.0.1:{port}/medinet_ci"
        for _ in range(60):
            ready = run_process([DOCKER, "exec", name, "pg_isready", "-U", "ci_user", "-d", "medinet_ci"], capture_output=True, check=False, timeout=5)
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("PostgreSQL desechable no inició")
        migration_env = {**environment, "DATABASE_URL": environment["TEST_DATABASE_URL"]}
        with (output / "migrations.log").open("w") as log:
            for command in ([sys.executable, "-m", "scripts.migrate"], [sys.executable, "-m", "alembic", "check"]):
                run_process(command, env=migration_env, stdout=log, merge_stderr=True, check=True, timeout=60)
        xml = output / "pytest.xml"
        with (output / "pytest.log").open("w") as log:
            tests = run_process([sys.executable, "-m", "pytest", "-q", "--tb=short", "--junitxml=" + str(xml)],
                                   env=environment, stdout=log, merge_stderr=True, check=False, timeout=600)
        # Redactar antes de hacer inspeccionable la evidencia.
        for path in (xml, output / "migrations.log", output / "pytest.log"):
            if path.is_file():
                content = path.read_text().replace(environment["TEST_DATABASE_URL"], "[TEST_DATABASE_URL]").replace(password, "[REDACTED]")
                path.write_text(content)
        print((output / "pytest.log").read_text())
        run_process([sys.executable, "-m", "scripts.ci_checks", "tests", str(xml)], env=environment, check=True, timeout=30)
        with (output / "migrations-after.log").open("w") as log:
            run_process([sys.executable, "-m", "alembic", "check"], env=migration_env, stdout=log, merge_stderr=True, check=True, timeout=60)
        if tests.returncode:
            raise RuntimeError("Suite fallida: revisar reporte")
        print("Suite terminada; PostgreSQL de pruebas detenido y tmpfs descartado")
    finally:
        if started:
            docker("stop", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("reports/eva04"))
    run(parser.parse_args().output)
