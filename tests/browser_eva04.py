"""Flujo React real EVA 4. Ejecutar únicamente contra stack sintético local 3404."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import sync_playwright


def verify():
    url = "http://127.0.0.1:3404"
    credentials = json.loads(Path(".eva04/credentials.json").read_text())
    output = Path("docs/evidencias/eva04")
    output.mkdir(parents=True, exist_ok=True)
    evidence, errors = {}, []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="es-CL", timezone_id="America/Santiago")
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        def login(role):
            page.goto(url)
            page.get_by_label("Usuario", exact=True).fill("mock_" + role)
            page.get_by_label("Contraseña", exact=True).fill(credentials["mock_" + role])
            with page.expect_response(lambda r: r.url.endswith("/api/auth/login") and r.request.method == "POST") as response:
                page.get_by_role("button", name="Entrar al sistema").click()
            assert response.value.status == 200
            page.locator(".room-card").first.wait_for()
            evidence["login_" + role] = True
        login("admin")
        page.locator(".integration-panel summary").click()
        page.get_by_text("Acuses comprobados: eventos almacenados por AUD").wait_for()
        assert page.locator(".integration-services .integration-ok").count() == 5
        page.screenshot(path=str(output / "dashboard-integraciones.png"), full_page=True)
        marker = "EVA04-NAVEGADOR-" + uuid4().hex[:8]
        page.get_by_role("button", name="Programar cirugía", exact=True).first.click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("Procedimiento", exact=True).fill(marker)
        # Fecha única para conservar todas las demostraciones anteriores.
        starts = datetime(2096, 1, 1, 10) + timedelta(minutes=int(uuid4().hex[:5], 16))
        dialog.get_by_label("Inicio", exact=True).fill(starts.strftime("%Y-%m-%dT%H:%M"))
        dialog.get_by_label("Término", exact=True).fill((starts + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M"))
        dialog.get_by_role("button", name="Verificar disponibilidad").click()
        dialog.get_by_text("Horario disponible", exact=True).wait_for()
        with page.expect_response(lambda r: r.url.endswith("/api/surgeries") and r.request.method == "POST") as created:
            dialog.get_by_role("button", name="Guardar cirugía").click()
        assert created.value.status == 201
        assert created.value.headers["x-audit-delivery"] == "delivered"
        sid = created.value.json()["id"]
        eid = created.value.headers["x-audit-event-id"]
        page.get_by_role("dialog").wait_for(state="hidden")
        page.get_by_role("button", name="Programación", exact=True).first.click()
        row = page.locator(".surgery-row").filter(has_text=marker)
        row.wait_for()
        row.get_by_role("button", name="Iniciar", exact=True).click()
        row.get_by_role("button", name="Finalizar", exact=True).wait_for()
        row.get_by_role("button", name="Finalizar", exact=True).click()
        row.get_by_text("Finalizada", exact=True).wait_for()
        page.get_by_role("button", name="Comprobar conexiones", exact=True).click()
        page.locator(".integration-events").filter(has_text="Acuses comprobados").get_by_text(eid, exact=True).wait_for()
        evidence.update(surgery_id=sid, audit_event_id=eid, schedule_start_complete=True, aud_received=True)
        page.screenshot(path=str(output / "cirugia-finalizada-aud.png"), full_page=True)
        page.get_by_role("button", name="Pacientes y equipo", exact=True).first.click()
        assert page.get_by_text("PAC y MED conectados por HTTP a servicios MOCK", exact=False).is_visible()
        assert page.get_by_role("button", name="Agregar", exact=True).count() == 0
        evidence["remote_catalogs_read_only"] = True
        for width in (390, 768):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Desbordamiento a {width}"
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=str(output / "panel-mobile.png"), full_page=True)
        evidence["responsive_no_overflow"] = True
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_role("button", name="Salir", exact=True).click()
        for role in ("viewer", "coordinator"):
            login(role)
            assert page.locator(".integration-panel").count() == 0
            if role == "viewer":
                assert page.get_by_role("button", name="Programar cirugía", exact=True).count() == 0
            page.get_by_role("button", name="Salir", exact=True).click()
        evidence["diagnostics_admin_only"] = True
        page.goto(url + "/docs")
        page.locator(".swagger-ui .info .title").wait_for()
        evidence["swagger"] = True
        assert not errors, errors
        evidence.update(page_errors=errors, checked_at=datetime.now(timezone.utc).isoformat())
        browser.close()
    (output / "browser.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False))
    print(json.dumps(evidence, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    verify()
