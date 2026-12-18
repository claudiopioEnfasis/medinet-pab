# MediNet PAB — Integración EVA 4

## Alcance y base conservada

Grupo 7, Desarrollo Seguro. Preparación de una demostración de integración sobre EVA 3, sin funcionalidades clínicas nuevas.

Base remota examinada: `dea1fea689663025856cb079e638263e67bd5697` (`main`, 15-12-2026). La copia local inicialmente estaba en `bbba237`; se actualizó exclusivamente la rama de trabajo `eva04`. La rama local `eva03-base-eva04` conserva la base remota y `main` local conserva su referencia anterior. La implementación se publicó exclusivamente en `eva04`; no se hizo merge a main ni despliegue AWS. El adjunto inicial y el segundo adjunto contienen la misma solicitud.

Arquitectura existente: React 19/Vite, Nginx sin root y límite de login por IP; JWT local HS256, Argon2id y bloqueo por cuenta; FastAPI, Pydantic, SQLAlchemy; PostgreSQL 17, Alembic, bloqueos transaccionales por recurso y comprobación triple de solapamientos. EVA 3 incluye auditoría local `audit_events` con permiso runtime de inserción solamente; se conserva. Terraform describe infraestructura Multi-AZ, RDS, ALB y TLS; las composiciones anteriores y el workflow CD se conservan sin modificaciones. La revisión final endurece el código Terraform y su gate IaC, sin aplicar los cambios a AWS; véase EVA04_REVISION_FINAL.md. Su presencia en Git no acredita que esa infraestructura esté desplegada o saludable actualmente.

## Mapa de integración

```mermaid
flowchart LR
  U[Navegador React] --> W[Nginx :3404 local]
  W --> P[FastAPI PAB]
  P -->|login y JWKS RS256| I[MOCK IAM · Grupo 2]
  P -->|REST pacientes| C[MOCK PAC · Grupo 6]
  P -->|REST profesionales| M[MOCK MED · Grupo 8]
  P --> D[(PostgreSQL real · EVA 4)]
  P -->|POST events y acuse| A[MOCK AUD · Grupo 1]
  R[Worker de reintentos] --> D
  R --> A
  A --> S[(SQLite persistente · eventos sintéticos)]
```

Las comunicaciones PAB/proveedores son HTTP REST real dentro de una red Docker interna. El frontend solo consulta PAB; no contiene catálogos simulados. Los cuatro mocks son aplicaciones FastAPI independientes y contenedores separados. Comparten la imagen del backend para reutilizar versiones y controles de seguridad. PostgreSQL es real; la simulación corresponde a los proveedores y sus datos.

Los contratos son **propuestas de demostración**, no contratos oficiales de otros grupos. Se usan mocks para una ejecución autónoma y repetible, conforme a la autorización académica informada por el equipo. No se ha aportado evidencia suficiente para afirmar disponibilidad, indisponibilidad o incumplimiento de otros equipos.

## Modos explícitos

| Modo | Autenticación | Catálogos | Auditoría externa |
|---|---|---|---|
| `local` (predeterminado) | EVA 3: HS256 y usuarios locales | PostgreSQL local, altas existentes habilitadas | Deshabilitada; registro EVA 3 y outbox local conservados |
| `mock` | IAM por HTTP; RS256 con JWKS, firma/iss/aud/exp/iat/sub/rol validados | PAC/MED por HTTP, selección revalidada al reservar | Outbox persistente y envío real a AUD |
| `real` | Reservado | Reservado | Arranque bloqueado con explicación hasta confirmar contratos oficiales |

No hay fallback entre modos. Un token local no permite acceso en `mock`. Si IAM no responde, login y operaciones autenticadas fallan con 503; si PAC/MED no responden, no se programa una cirugía usando referencias almacenadas como sustitución.

Configuración central: `app/config.py` y plantilla `.env.example`. Variables: `INTEGRATION_MODE`, `IAM_BASE_URL`, `PAC_BASE_URL`, `MED_BASE_URL`, `AUD_BASE_URL`, `IAM_JWT_ISSUER`, `IAM_JWT_AUDIENCE`, `INTEGRATION_TIMEOUT_SECONDS` (5 por defecto, rango >0 y <=30). El secreto de servicio se lee desde `INTEGRATION_SERVICE_TOKEN_FILE`. No se aceptan redirecciones HTTP ni proxies heredados del host. Los errores externos se convierten en respuestas sanitizadas.

## Persistencia e integridad

Los IDs externos de demostración son estables: pacientes `600001..600015`, profesionales `800001..800010`; usuarios IAM `20001..20003`. Al programar se consultan los detalles de cada selección, se validan con Pydantic y se guardan copias referenciales en `patients`/`medical_staff`, dentro de la transacción PostgreSQL. Los FK de `surgeries` y `surgery_staff` siguen activos. Una colisión con una referencia local diferente produce 409; no se sobreescriben identidades locales incompatibles. Los catálogos se administran en sus proveedores cuando el modo es `mock`.

La lógica PAB de horarios, estados y bloqueos se conserva. Los accesos a las referencias se serializan mediante bloqueos de catálogo y las reservas conservan sus bloqueos por pabellón/paciente/profesional. La consulta de disponibilidad también valida el proveedor; no reserva ni confirma una cirugía.

Alembic `0003` agrega solamente `integration_outbox`; `0002` y la tabla `audit_events` de EVA 3 permanecen intactas. Programación/cambio de estado escriben auditoría EVA 3 y outbox en la misma transacción de negocio. Login exitoso también genera un evento local. No se ejecutaron migraciones sobre la base original ni sobre AWS. La actualización de una instalación EVA 3 a este código requiere aplicar `scripts.migrate` y reaplicar grants con la cuenta administrativa, después del respaldo y la autorización correspondientes a esa instalación.

AUD recibe un UUID estable por evento. Confirma `received=true` y el mismo `event_id` solo después de persistir. PAB marca `delivered_at` únicamente con ese acuse. Un fallo deja `pending`, contador y error sanitizado; la cirugía ya persistida mantiene 201 y expone `X-Audit-Delivery: pending`. Un worker intenta lotes de hasta 20 cada 10 segundos; el administrador puede solicitar reintento. AUD deduplica por PK y devuelve 409 si un UUID existente llega con otro contenido. Esto ofrece entrega al menos una vez con recepción idempotente, también ante acuse perdido. No existe límite de reintentos ni retención automática en esta demostración.

No se envían procedimiento, nombre de paciente, contraseña, JWT ni contenido clínico a AUD. Los eventos contienen únicamente metadatos técnicos del contrato documentado.

## Ejecución local exacta

Desde el repositorio, con Docker Engine/Compose, Python 3.12 y dependencias disponibles:

```bash
cd /home/midnight/Escritorio/medinet-pab
# En una copia nueva, crear primero un entorno Python según la instalación local.
# En este equipo ya existe .venv; no se sobrescribió.
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-security.txt
.venv/bin/python -m scripts.eva04_setup
docker compose --env-file .eva04/config.env -f compose.eva04.yaml config --quiet
docker compose --env-file .eva04/config.env -f compose.eva04.yaml up -d --build --wait --wait-timeout 180
docker compose --env-file .eva04/config.env -f compose.eva04.yaml ps
```

Abrir **http://127.0.0.1:3404**, Swagger **http://127.0.0.1:3404/docs**. Usuarios: `mock_admin`, `mock_coordinator`, `mock_viewer`; contraseñas aleatorias en `.eva04/credentials.json`, archivo privado 0600. No incluirlo en el video ni publicarlo.

`eva04_setup` es idempotente y conserva los secretos existentes; si el directorio está incompleto, detiene la inicialización sin sobreescribirlo. `.eva04/` y sus claves están excluidos de Git y del contexto Docker. Los secretos que leen distintos UID dentro de contenedores tienen permiso de lectura 0644 dentro de un directorio del host 0700; no se empaquetan en la imagen. La clave privada RSA solo se monta en IAM; PAB recibe únicamente JWKS.

La composición tiene proyecto propio `medinet-pab-eva04`, puerto configurable mediante `EVA04_HTTP_PORT`, volúmenes `medinet-pab-eva04_eva04_postgres` y `medinet-pab-eva04_eva04_aud`, redes internas separadas para DB e integración, límites CPU/RAM/PID y usuarios sin root. Backend y mocks fijan UID/GID `10001:10001`, evitando cambios de propietario al actualizar Alpine. Se conserva además el grupo suplementario `101` requerido para leer las claves TLS `root:101`, modo 0440, del despliegue EVA 3. Solo web publica puerto, ligado a loopback. Bootstrap es un proceso de mantenimiento de una sola ejecución y el worker es un servicio auxiliar con latido de progreso verificado por su health check. El rol runtime no tiene DDL, DELETE, gestión de roles ni edición de contenido de auditoría; solo puede actualizar estado de entrega del outbox.

Detener conservando toda la persistencia:

```bash
docker compose --env-file .eva04/config.env -f compose.eva04.yaml stop
# Reiniciar sin borrar datos:
docker compose --env-file .eva04/config.env -f compose.eva04.yaml up -d --wait
```

No usar `down -v`, prune ni comandos contra las composiciones originales para esta demo. El stack anterior continúa en 3000/8000 y sus contenedores/volumen no fueron sustituidos. EVA 4 local usa HTTP en loopback y red privada; el TLS de los despliegues existentes no se modifica. No publicar estos mocks como servicios clínicos o de producción.

## CI/CD y alcance pendiente

El auxiliar de PostgreSQL se compila con Go 1.27.5 fijado por digest; se mantiene PostgreSQL 17.11. Para reconstruir capas locales antiguas y actualizar paquetes Alpine se ejecutó `docker compose --env-file .eva04/config.env -f compose.eva04.yaml build --no-cache`.

La suite Pytest completa incorpora procesos HTTP de los cuatro mocks y PostgreSQL temporal. El gate exige casos de integración y rechaza omisiones. Un job adicional construye el stack Compose y verifica cirugía, persistencia PostgreSQL y recepción en AUD antes del job de imágenes. Bandit amplía su alcance a `mocks`; pip-audit incluye HTTPX/cryptography y herramientas. Los mocks están en la misma imagen API escaneada con Trivy. Se conservan npm audit, Gitleaks, controles TLS, Checkov/tfsec, validación Terraform y CD separado.

Se corrigieron dependencias de desarrollo detectadas por SCA: Vite 7.3.8, semver transitivo 6.3.2 y filelock 4.3.0 para las herramientas Python. No se relajaron gates ni se agregaron exclusiones de seguridad.

Pendientes: contratos oficiales y adaptación del modo `real`, resolución de VPC Flow Logs y revisión de seis riesgos heredados con el administrador del laboratorio y cualquier despliegue AWS. No se implementaron infraestructura cloud adicional, API Gateway/WAF, escalado ni pruebas masivas.


Verificación remota de implementación y enlaces permanentes: [resultados de pruebas](EVA04_RESULTADOS_PRUEBAS.md#verificación-remota-conservada).
