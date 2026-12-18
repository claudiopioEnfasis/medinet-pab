"""Regresiones del gate IaC y de ejecución sin shell de los verificadores."""
from datetime import date
from pathlib import Path
import json
import sys

import pytest

from scripts.check_iac_report import verify_report
from scripts.process import ensure, run_process


@pytest.fixture
def policy():
    return json.loads(Path("security/eva04_iac_risks.json").read_text())


def report(failures=(), skips=()):
    return {"summary": {"parsing_errors": 0}, "results": {"passed_checks": [{"check_id": "tested"}],
        "failed_checks": [{"check_id": c, "resource": r} for c, r in failures],
        "skipped_checks": [{"check_id": c, "resource": r} for c, r in skips]}}


def test_iac_gate_retains_documented_open_risk(policy):
    result = verify_report(report([("CKV2_AWS_11", "aws_vpc.main")]), policy, today=date(2026, 12, 18))
    assert result["failed_raw"] == 1 and result["open_reviewed_risks"]


@pytest.mark.parametrize("problem", ["new-finding", "new-suppression", "expired", "empty", "parse-error"])
def test_iac_gate_rejects_security_regressions(policy, problem):
    data = report()
    if problem == "new-finding":
        data = report([("NEW_SECURITY_CHECK", "aws_instance.app")])
    elif problem == "new-suppression":
        data = report(skips=[("NEW_SECURITY_CHECK", "aws_instance.app")])
    elif problem == "expired":
        policy["review_expires"] = "2026-12-17"
    elif problem == "empty":
        data = {}
    else:
        data["summary"]["parsing_errors"] = 1
    with pytest.raises(ValueError):
        verify_report(data, policy, today=date(2026, 12, 18))


def test_verification_process_rejects_unapproved_executable():
    with pytest.raises(ValueError, match="allowlist"):
        run_process(["/bin/sh", "-c", "exit 0"])
    with pytest.raises(ValueError):
        run_process([sys.executable], timeout=0)


def test_verification_checks_survive_optimized_python():
    with pytest.raises(RuntimeError):
        ensure(False)
    result = run_process([sys.executable, "-O", "-c", "from scripts.process import ensure; ensure(False)"], capture_output=True, check=False)
    assert result.returncode != 0


@pytest.mark.parametrize("path", [".env", ".env.runtime", ".eva04/credentials.json", "terraform/terraform.tfstate", "terraform/x.tfplan", "terraform/terraform.tfvars", "backups/synthetic.dump", "keys/id_ed25519", "keys/iam.key"])
def test_publication_rejects_private_files(path):
    from scripts.audit_publication import inspect_blob
    with pytest.raises(ValueError):
        inspect_blob(path, b"contents deliberately not printed")


def test_publication_rejects_private_key_in_document():
    from scripts.audit_publication import inspect_blob
    key = b"-----BEGIN " + b"PRIVATE KEY-----\nnot-a-real-key\n"
    with pytest.raises(ValueError, match="clave privada"):
        inspect_blob("docs/note.md", key)


def test_publication_allows_sanitized_templates_and_rejects_symlinks():
    from scripts.audit_publication import inspect_blob
    inspect_blob(".env.example", b"PASSWORD=replace-me")
    inspect_blob("terraform/terraform.tfvars.example", b"# template")
    with pytest.raises(ValueError, match="Modo"):
        inspect_blob("link", b"/private/path", "120000")
