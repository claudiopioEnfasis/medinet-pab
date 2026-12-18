"""Gate Checkov: falla ante resultados nuevos, errores o revisión de riesgos vencida.

Los riesgos aprobados permanecen en el reporte original; nunca se convierten
artificialmente en checks aprobados ni se descartan por carecer de severidad.
"""
import argparse
from datetime import date, datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo


def verify_report(report, policy, *, today=None):
    today = today or datetime.now(ZoneInfo("America/Santiago")).date()
    if date.fromisoformat(policy["review_expires"]) < today:
        raise ValueError("Revisión de riesgos IaC vencida")
    if not policy.get("owner"):
        raise ValueError("Falta responsable de riesgos")
    reports = report if isinstance(report, list) else [report]
    actual, suppressed = set(), set()
    passed = 0
    for item in reports:
        if item.get("summary", {}).get("parsing_errors", 0) or item.get("results", {}).get("parsing_errors"):
            raise ValueError("Checkov no pudo analizar todos los archivos")
        results = item.get("results")
        if not isinstance(results, dict) or not isinstance(results.get("passed_checks"), list):
            raise ValueError("Reporte Checkov incompleto")
        passed += len(results["passed_checks"])
        actual.update((c["check_id"], c["resource"]) for c in results.get("failed_checks", []))
        suppressed.update((c["check_id"], c["resource"]) for c in results.get("skipped_checks", []))
    if not passed:
        raise ValueError("Reporte Checkov vacío")
    allowed = set()
    for entry in policy["open_findings"]:
        if not all(entry.get(key) for key in ("reason", "risk", "compensating_controls", "resolution", "evidence")):
            raise ValueError("Riesgo abierto sin justificación completa")
        if not Path(entry["evidence"].split("#")[0]).is_file():
            raise ValueError("Falta evidencia de revisión")
        allowed.add((entry["check_id"], entry["resource"]))
    reviewed_skips = set()
    for entry in policy["existing_suppressions"]:
        if not entry.get("reason") or not entry.get("risk"):
            raise ValueError("Supresión existente sin revisión")
        reviewed_skips.add((entry["check_id"], entry["resource"]))
    unexpected = actual - allowed
    new_skips = suppressed - reviewed_skips
    if unexpected or new_skips:
        raise ValueError(f"Hallazgos sin revisar: {sorted(unexpected)}; supresiones no revisadas: {sorted(new_skips)}")
    return {"passed": passed, "failed_raw": len(actual), "open_reviewed_risks": sorted(actual),
            "existing_reviewed_suppressions": sorted(suppressed), "risk_review_expires": policy["review_expires"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--policy", type=Path, default=Path("security/eva04_iac_risks.json"))
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    result = verify_report(json.loads(args.report.read_text()), json.loads(args.policy.read_text()))
    if args.summary:
        args.summary.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps(result, indent=2, ensure_ascii=False))
