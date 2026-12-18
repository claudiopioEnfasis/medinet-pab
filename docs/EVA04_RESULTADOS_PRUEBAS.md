# Resultados comprobados — EVA 4

Fecha: **18-12-2026, America/Santiago**. Base de código `dea1fea689663025856cb079e638263e67bd5697`; cambios de EVA 4 en rama local `eva04`. No se ejecutaron pruebas de escritura en AWS ni en la instalación original. Este informe incluye verificaciones locales y GitHub Actions sobre la implementación `fc8b6d7`.

## Suite completa

Comando ejecutado:

```bash
.venv/bin/python -m scripts.eva04_test
```

Resultado final: **122 passed, 0 fallos, 0 errores, 0 omitidos; 59,89 segundos**. Incluye 80 pruebas de EVA 3, 23 casos de integración y 19 casos de revisión de seguridad/publicación. El gate `scripts.ci_checks tests` verificó los casos críticos y rechazará suites incompletas. Alembic migró a `0003` y `alembic check` pasó antes y después de la suite.

Se usó un contenedor PostgreSQL nuevo con almacenamiento tmpfs y credenciales aleatorias, puerto aleatorio ligado a loopback y esquemas de prueba aislados. El contenedor se detuvo al finalizar y su tmpfs se descartó; no se eliminaron volúmenes ni información de la instalación original. Los cuatro mocks de la suite fueron procesos Uvicorn separados en puertos locales temporales: **HTTP real, sin MockTransport ni sustituciones en el frontend**.

| Requisito | Evidencia de prueba |
|---|---|
| Login IAM y JWT correcto | `test_iam_http_login_and_rs256`, consulta real al `/auth/me` del mock |
| Tokens alterados, vencidos, emisor/audiencia incorrectos | 9 variantes de `test_iam_rejects_invalid_jwt` |
| Roles insuficientes | `test_iam_roles_and_admin_diagnostics`, casos EVA 3 y ensayo navegador |
| Consultas PAC y MED | `test_pac_med_http_catalogs`, listados y detalles HTTP |
| Programación y persistencia PostgreSQL | `test_eva04_postgres_http_complete_flow`, consulta ORM/FK real y ensayo SQL Docker |
| Conflictos de pabellón, paciente y profesionales | Suite anterior `test_api` y pruebas PostgreSQL de reservas/inicios/cambios concurrentes |
| Recepción AUD comprobada | Acuse y consulta real de eventos en `test_eva04_postgres_http_complete_flow` |
| Inicio/finalización/cancelación | Flujo PostgreSQL, ensayo HTTP Docker y flujo React |
| Pacientes/profesionales inexistentes | `test_pac_med_missing_resources`, selección rechazada con 404 |
| Indisponibilidad IAM/PAC/MED | `test_provider_unavailable_fails_closed`, 503 sin fallback local |
| AUD caído y recuperación | `test_eva04_aud_failure_retry_and_no_duplicates`, negocio persistido y evento pendiente |
| Reintentos/acuse perdido y deduplicación | Recepción adelantada simulando acuse perdido, dos workers concurrentes y un solo evento AUD |
| Lectura/escritura AUD protegidas | `test_aud_http_deduplicates_and_protects_read`, 401 sin secreto y 409 por UUID reutilizado con distinto contenido |
| Compatibilidad EVA 3 | Suite anterior completa, `test_local_eva03_mode_is_explicit` y auditoría local conservada |
| Migraciones y mínimo privilegio | Baseline v0.3 con datos conservados, migración vacía, grants y restricciones reales de PostgreSQL |

Aviso no bloqueante: Starlette informa de la futura sustitución de HTTPX por HTTPX2 para TestClient. Se mantiene la dependencia compatible usada por las pruebas existentes; no se ocultó el aviso.

## Docker, frontend y evidencia de negocio

Se construyeron las tres imágenes y se inició el stack independiente con `compose.eva04.yaml`. API, PostgreSQL, web y los cuatro mocks tienen health checks. Bootstrap terminó con código 0; el worker se mantiene en ejecución.

`python -m scripts.eva04_smoke --allow-write` comprueba login de los tres roles, listados reales, programación, conflicto 409, inicio/finalización/cancelación, 404 por referencias inexistentes y consulta SQL con el rol runtime. Compara el UUID y la correlación del evento enviado con la respuesta de `GET /events` de AUD. Los registros ficticios se conservan en los volúmenes de la demo.

`tests/browser_eva04.py` usa Chromium/Playwright: login admin/coordinator/viewer, creación de cirugía desde React, comprobación de disponibilidad, inicio y finalización desde los botones existentes, confirmación del evento en el panel, catálogos remotos de solo lectura, panel solo para admin, Swagger y ausencia de desbordamiento a 390/768 px. Las capturas no contienen contraseñas ni JWT.

`python -m scripts.eva04_resilience` detiene e inicia, secuencialmente, cada mock del stack EVA 4. Verifica 503 para IAM/PAC/MED, persistencia de cirugía con evento pendiente cuando AUD cae, recuperación automática por worker, persistencia de AUD tras reinicio y ausencia de duplicados. No modifica los contenedores EVA 3.

Las evidencias finales de estos ensayos se conservan en [evidencias/eva04](evidencias/eva04/). Consultar `docker-smoke.json`, `resilience.json`, `browser.json` y `verificacion.json` para identificadores y fecha efectiva de cada ejecución. Los reportes extensos privados están en `reports/eva04/` y no se publican automáticamente.

## Seguridad y pipeline

| Control ejecutado | Resultado local |
|---|---|
| Bandit 1.9.4 (`app scripts mocks`) | Cero hallazgos |
| pip-audit 2.10.1, requirements runtime/dev/browser/security | Sin vulnerabilidades conocidas, ejecutado en contenedor Python 3.12 con glibc |
| pip-audit del entorno Python local | Sin vulnerabilidades conocidas tras actualizar filelock 4.3.0 |
| npm audit, lockfile final | Cero vulnerabilidades |
| Gitleaks 8.30.1, árbol publicable e historial completo disponible | Sin secretos detectados; reportes con redacción |
| Trivy 0.76.1, todas las severidades, sin ignorar avisos sin parche | API: 0; web: 0; PostgreSQL: 0; gate HIGH/CRITICAL aprobado |
| actionlint, tres workflows | Sin errores |
| TLS local, clave 0440 root:101, UID 10001 y grupo suplementario 101 | HTTPS con certificado confiable y rechazo de certificado no confiable |
| Terraform 1.9.8 `fmt -check` y `validate` | Raíz y módulo ACM válidos, init sin backend ni credenciales |
| tfsec 1.28.13 | 28 comprobaciones aprobadas, 24 exclusiones heredadas efectivas, cero hallazgos de ninguna severidad |
| Checkov 3.4.6 | 90 aprobadas, **1 riesgo abierto revisado y 6 omisiones heredadas revisadas**, sin errores de parseo |

**Revisión de Checkov finalizada:** se corrigieron 14 de los 15 hallazgos originales. CKV2_AWS_11 (VPC Flow Logs) permanece fallando y visible por la restricción IAM reportada del laboratorio. El gate revisa explícitamente este riesgo y las seis omisiones heredadas, con responsable y caducidad 17-01-2027; falla ante resultados nuevos, errores o revisión vencida. No se considera aprobado por carecer de severidad. Detalle técnico y matriz individual: [revisión final](EVA04_REVISION_FINAL.md).

La revisión final también corrigió una discrepancia anterior: el JSON Bandit contenía 49 avisos en los verificadores, aunque el informe decía cero. Se reemplazaron asserts por verificaciones persistentes en Python optimizado, se parametrizó el ID consultado y se validó la ejecución de herramientas sin shell. El escaneo repetido dio cero; no se omitieron directorios ni se desactivaron reglas globalmente.

Las capas locales antiguas de Docker presentaron vulnerabilidades altas; se reconstruyeron sin caché para actualizar Alpine, se actualizó Go del auxiliar de PostgreSQL a 1.27.5 y Nginx a 1.30.9, ambos fijados por digest. PostgreSQL conserva 17.11. Las imágenes finales se volvieron a escanear; los hashes constan en el resumen de evidencia. La actualización de Alpine reveló que un UID asignado automáticamente podía cambiar: se fijó `10001:10001`, se corrigió únicamente la propiedad del volumen sintético AUD ya creado y se verificó conservación/recepción posterior de sus eventos. La salud de AUD comprueba ahora su almacenamiento y la de IAM carga sus claves/usuarios antes de declarar disponibilidad.

SCA detectó Vite/semver en el lockfile anterior y filelock en herramientas locales. Se corrigieron Vite 7.3.8, semver 6.3.2 y filelock 4.3.0. Referencias: [aviso oficial Vite](https://github.com/advisories/GHSA-p4f5-76q4-ffq7), [aviso semver](https://github.com/advisories/GHSA-rfgr-cjwv-66j6). Los gates permanecen activos.

Un intento local inicial de pip-audit por requirements no pudo crear un virtualenv porque el Python del host carece de ensurepip; un intento en Alpine no pudo resolver el wheel glibc de Playwright. Se ejecutó después la auditoría completa en `python:3.12-slim`, sin reducir dependencias auditadas. El primer ensayo posterior bajo alta contención tuvo un timeout artificial de 0,5 s de IAM; el test usa ahora los 5 s configurados para la integración y la suite completa final pasó. También se limitó la redacción del script a sus propios reportes para evitar modificar archivos generados por escáneres con otro UID.

## Límites y pendientes

- `real` está reservado y falla explícitamente hasta confirmar contratos oficiales. No se verificaron integraciones con los servicios oficiales de otros grupos.
- CI e IaC remotos aprobados para `fc8b6d7`; publicación exclusiva en `eva04`. No se hizo merge a main, publicación GHCR ni modificación AWS.
- Resolver VPC Flow Logs con un rol/destino autorizado por el laboratorio y revisar los seis riesgos heredados antes de producción; revisión vigente hasta 17-01-2027.
- La demo usa HTTP en loopback/red interna y un secreto compartido de servicio. No implementa IAM corporativo completo, revocación, rotación automática, retención o entrega exactamente una vez.
- El entorno local tiene espacio limitado; se retiraron únicamente las cachés de providers descargadas durante la validación. Los lockfiles y todos los volúmenes existentes permanecen conservados.
- El sistema anterior sigue ejecutándose en 3000/8000; sus `.env`, `.env.runtime` y volumen PostgreSQL no se modificaron. No se verificó el estado remoto actual de HTTPS/AWS ni se presenta como aprobado.


## Verificación remota conservada

Implementación verificada: [`fc8b6d7`](https://github.com/claudiopioEnfasis/medinet-pab/commit/fc8b6d700db40b32466f54c684f98575a297e258).

- [CI completo aprobado](https://github.com/claudiopioEnfasis/medinet-pab/actions/runs/50396340398): 122 pruebas PostgreSQL sin omisiones, compilación React, Bandit/pip-audit/npm audit, auditoría del índice, Gitleaks de árbol/historial, flujo Docker, resiliencia, TLS y Trivy. Las tres imágenes reportan cero vulnerabilidades de todas las severidades. La publicación GHCR fue omitida por ejecutarse en eva04.
- [IaC aprobado](https://github.com/claudiopioEnfasis/medinet-pab/actions/runs/50396339955): Terraform principal/ACM, tfsec y gate Checkov. El reporte original conserva 90 aprobados, 1 riesgo Flow Logs abierto y 6 omisiones heredadas revisadas.
- Main permaneció en `dea1fea689663025856cb079e638263e67bd5697` antes y después del push. No se ejecutó despliegue AWS.

Resumen permanente: [github-actions.json](evidencias/eva04/github-actions.json), [JUnit remoto](evidencias/eva04/pytest-github.xml), [flujo REST remoto](evidencias/eva04/github-docker-smoke.json), [resiliencia remota](evidencias/eva04/github-resilience.json) y [TLS remoto](evidencias/eva04/github-tls.json). Los artefactos completos descargados están en reports/eva04/github-fc8b6d7/. Esta actualización de documentación incorpora resultados de la implementación ya validada y se vuelve a verificar en Actions al publicarse.
