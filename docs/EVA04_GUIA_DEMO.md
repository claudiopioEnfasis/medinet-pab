# Guía de video — EVA 4, Grupo 7 PAB

## Preparación

Usar exclusivamente el stack local separado de EVA 4. No ejecutar pruebas de escritura contra AWS ni contra la instalación EVA 3. Los comandos completos están en [integración](EVA04_INTEGRACION.md).

```bash
cd /home/midnight/Escritorio/medinet-pab
.venv/bin/python -m scripts.eva04_setup
docker compose --env-file .eva04/config.env -f compose.eva04.yaml up -d --build --wait --wait-timeout 180
docker compose --env-file .eva04/config.env -f compose.eva04.yaml ps
```

Abrir http://127.0.0.1:3404. Consultar las contraseñas en `.eva04/credentials.json` fuera de la grabación. No mostrar archivos privados, variables de entorno, pestañas de red que contengan tokens ni respuestas de login con JWT.

## Guion sugerido (6–8 minutos)

1. **Declaración inicial.** “Esta demostración conserva la lógica PAB de EVA 3. IAM, PAC, MED y AUD son servicios FastAPI simulados con datos sintéticos y contratos propuestos, no oficiales. Las comunicaciones HTTP y la persistencia PostgreSQL son reales. Utilizamos mocks para una demostración autónoma y reproducible, conforme a la autorización académica”. No atribuir fallos a otros grupos sin evidencia.
2. **Arquitectura y contenedores.** Mostrar el diagrama de integración y `compose ... ps`. Solo web expone 3404; proveedores y DB permanecen en redes privadas. Aclarar el uso de dos procesos auxiliares: bootstrap y worker.
3. **Autenticación.** Ingresar con `mock_admin` en la pantalla habitual. Explicar que el navegador llama a PAB y PAB consulta IAM. RS256/JWKS, emisor, audiencia, expiración y roles son validados; la clave privada permanece exclusivamente en IAM. No mostrar el valor del token.
4. **Conexiones comprobadas.** Abrir “Diagnóstico técnico de integraciones · Administrador”. Actualizar y mostrar IAM/PAC/MED/AUD etiquetados `MOCK`, PostgreSQL `REAL`, fecha de comprobación y estados efectivos. No usar una captura antigua para afirmar disponibilidad actual.
5. **Catálogos.** Mostrar “Pacientes y equipo”: referencias `EVA04-P..` y `EVA04-M..`, especialidades y nombres ficticios. Explicar que vienen de PAC/MED por REST y que no se administran como altas locales en este modo.
6. **Cirugía.** Seleccionar un pabellón disponible, paciente y equipo. Ingresar procedimiento ficticio y un horario futuro libre. Comprobar disponibilidad y guardar. En Programación, iniciar y finalizar. Mostrar el estado final y el cambio del pabellón a sanitización. Crear otra reserva ficticia para demostrar cancelación si se requiere.
7. **Auditoría efectiva.** Actualizar el panel. Mostrar el evento `surgery.scheduled`/`surgery.completed`, usuario, recurso y correlación. Comparar registro local y tabla “eventos almacenados por AUD”. Explicar que `pending` no significa entregado y que el acuse requiere recepción persistida en AUD.
8. **Permisos y fallos.** Cerrar sesión y entrar con `mock_viewer`: sin botones de escritura ni panel técnico. Con `mock_coordinator` se permite programar y cambiar estados, pero no consultar auditoría administrativa. Mostrar evidencia de tests de token alterado/vencido, solapamientos, proveedores inexistentes y proveedores caídos.
9. **Pruebas y límites.** Mostrar [resultados](EVA04_RESULTADOS_PRUEBAS.md), identificando éxitos, avisos y pendientes reales. El modo `real` está reservado hasta confirmar contratos. AWS, escalado y controles cloud adicionales quedan fuera de esta implementación.

## Evidencia reproducible

Suite completa: crea PostgreSQL nuevo con tmpfs, ejecuta migraciones y todos los tests existentes/nuevos, comprueba ausencia de omisiones y detiene exclusivamente ese contenedor temporal:

```bash
.venv/bin/python -m scripts.eva04_test
```

Ensayo HTTP sobre el stack de demostración (agrega y conserva registros ficticios):

```bash
.venv/bin/python -m scripts.eva04_smoke --allow-write
```

Comprueba login de tres roles, catálogos, cirugía, conflicto 409, cambios de estado, cancelación, recursos inexistentes, recepción AUD y consulta SQL de la cirugía con el rol runtime. Evidencia: `reports/eva04/docker-smoke.json`.

Ensayo de disponibilidad sobre los cuatro mocks de EVA 4:

```bash
.venv/bin/python -m scripts.eva04_resilience
```

Este comando detiene e inicia únicamente `mock-iam`, `mock-pac`, `mock-med`, `mock-aud` de `compose.eva04.yaml`. Con PAC/MED/IAM caídos verifica 503 sin omitir controles. Con AUD caído crea una cirugía y verifica evento pendiente; luego comprueba entrega automática, persistencia tras reinicio y ausencia de duplicados. Cada servicio se restaura mediante `finally`. No borra volúmenes. Ejecutar de forma secuencial, sin reconstrucciones ni otros ensayos que cambien el mismo stack simultáneamente.

Navegador automatizado, con Playwright/Chromium instalados:

```bash
.venv/bin/python -m pip install -r requirements-browser.txt
PLAYWRIGHT_BROWSERS_PATH=/tmp/medinet-playwright .venv/bin/python -m playwright install chromium
PLAYWRIGHT_BROWSERS_PATH=/tmp/medinet-playwright .venv/bin/python tests/browser_eva04.py
```

Compatibilidad TLS del backend con los permisos de EVA 3 (certificados exclusivamente sintéticos en `/tmp` del contenedor):

```bash
.venv/bin/python tests/tls_eva04.py
```

Guarda capturas y JSON sin credenciales en `docs/evidencias/eva04/`. Comprueba flujo de cirugía, acuse AUD, tres roles, Swagger y ausencia de desbordamiento a 390/768 px. Es un ensayo complementario de escritura y no se recoge automáticamente por Pytest.

## Demostración manual breve de indisponibilidad

Con sesión admin activa, detener solo PAC:

```bash
docker compose --env-file .eva04/config.env -f compose.eva04.yaml stop mock-pac
```

Actualizar el panel: PAC debe figurar no disponible. Intentar guardar una cirugía no debe omitir la validación. Restablecer:

```bash
docker compose --env-file .eva04/config.env -f compose.eva04.yaml start mock-pac
```

Para AUD, el comportamiento es distinto por diseño: una cirugía confirmada en PostgreSQL se conserva y su evento queda pendiente hasta que AUD vuelva y el worker reciba el acuse. Explicar este comportamiento para evitar reintentos innecesarios de la operación clínica.

## Cierre

Mostrar la arquitectura con los proveedores simulados identificados. Detener la demo con `docker compose --env-file .eva04/config.env -f compose.eva04.yaml stop`, conservando volúmenes. No grabar `credentials.json`, la clave privada, `.env` ni logs que contengan datos de sesión. No afirmar ejecución remota del pipeline ni despliegue AWS si no existe evidencia del commit correspondiente.
