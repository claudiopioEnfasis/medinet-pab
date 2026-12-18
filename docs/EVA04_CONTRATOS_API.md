# Contratos REST propuestos — EVA 4

**No son contratos oficiales de IAM/PAC/MED/AUD.** Todos los ejemplos son ficticios. PAB consume HTTP con timeout explícito y sin sustituciones locales automáticas.

## Autenticación entre servicios

PAC/MED/AUD y login/me de IAM exigen `X-Service-Token`, obtenido desde un archivo secreto fuera de Git. JWKS y `/health` son públicos dentro de la red privada. Los mocks no publican puertos. El acceso humano a AUD ocurre exclusivamente por endpoints PAB protegidos con JWT y rol admin.

## IAM — Grupo 2, `http://mock-iam:8000`

`POST /auth/login`:

```json
{"username":"mock_admin","password":"<contraseña aleatoria privada>"}
```

200:

```json
{"access_token":"<JWT RS256>","token_type":"bearer","expires_in":1800}
```

Usuarios `mock_admin`/`mock_coordinator`/`mock_viewer`, roles `admin`/`coordinator`/`viewer`. Los usuarios y hashes Argon2id se generan fuera de Git. Cinco intentos fallidos bloquean la cuenta 15 minutos; el contador del mock se reinicia con el proceso. Nginx PAB conserva el límite por IP.

JWT: cabecera `alg=RS256`, `kid=eva04-iam-rsa-1`; claims `sub` como string numérico positivo, `username`, `role`, `iss=medinet-iam-mock`, `aud=medinet-pab`, `iat`, `exp`. Firma RSA 3072 bits, vigencia 30 minutos. PAB solo acepta RS256 en modo mock y valida claims requeridos. No usa `jku`/`x5u` proporcionados por el token. El mock no implementa refresh tokens, revocación ni rotación automática de claves.

`GET /.well-known/jwks.json`: 200 `{"keys":[{"kty":"RSA","kid":"eva04-iam-rsa-1","alg":"RS256","use":"sig","n":"<base64url>","e":"AQAB"}]}`. Nunca incluye parámetros privados.

`GET /auth/me`, con Bearer JWT y secreto de servicio: 200 `{"id":20001,"username":"mock_admin","role":"admin"}`.

401: credenciales/token inválidos o cuenta bloqueada; 422: entrada inválida. PAB transforma indisponibilidad/errores de comunicación en 503 y contrato de login inválido en 502. El frontend sigue usando `POST /api/auth/login` y `GET /api/auth/me` de PAB.

## PAC — Grupo 6, `http://mock-pac:8000`

`GET /patients`: lista de 15 pacientes sintéticos. `GET /patients/{id}`: un paciente o 404.

```json
{"id":600001,"reference":"EVA04-P01","full_name":"Paciente FICTICIO 01"}
```

IDs `600001..600015`. `reference` cumple el patrón alfanumérico/guion del modelo PAB; no contiene RUN. PAB consulta el detalle antes de programar, valida modelo/ID y preserva FK en PostgreSQL.

## MED — Grupo 8, `http://mock-med:8000`

`GET /medical-staff`: lista de 10 profesionales sintéticos. `GET /medical-staff/{id}`: uno o 404.

```json
{"id":800001,"reference":"EVA04-M01","full_name":"Profesional FICTICIO 01","specialty":"Cirugía general"}
```

IDs `800001..800010`. PAB consulta cada profesional seleccionado; los conflictos de horarios se siguen resolviendo en PAB/PostgreSQL.

En ambos catálogos: 401 sin secreto de servicio, 422 para identificador no entero; PAB devuelve 404 si falta una selección, 502 para JSON/modelo/identificador inconsistente y 503 si el proveedor no responde. Las altas locales de pacientes/profesionales se rechazan con 409 en modo mock. La UI deshabilita esas altas; no se ocultan restricciones solo en el navegador.

## AUD — Grupo 1, `http://mock-aud:8000`

`POST /events`, con secreto de servicio:

```json
{
  "event_id":"1585f939-546c-43bb-9c28-fd30cbd72fbe",
  "timestamp":"2026-12-18T20:00:00Z",
  "module":"PAB",
  "user":"mock_admin",
  "event_type":"surgery.scheduled",
  "resource_id":"surgery:1",
  "correlation_id":"0d668cb3-e02b-4eb1-bd10-a382336eecda"
}
```

`event_id` y `correlation_id`: UUID. `timestamp`: fecha con zona, normalizada a UTC. Campos adicionales se rechazan con 422. `user` es el usuario responsable; `resource_id` se expresa como `user:<id>` o `surgery:<id>`.

| Operación real PAB | `event_type` |
|---|---|
| Login exitoso | `login.succeeded` |
| Programar cirugía | `surgery.scheduled` |
| Iniciar cirugía | `surgery.status_changed` |
| Cancelar cirugía | `surgery.cancelled` |
| Finalizar cirugía | `surgery.completed` |

201 al insertar; 200 al repetir el mismo evento exactamente:

```json
{"event_id":"1585f939-546c-43bb-9c28-fd30cbd72fbe","received":true,"duplicate":false}
```

Una repetición devuelve `duplicate=true`. UUID igual con contenido diferente: 409. Error de persistencia: 503, sin acuse positivo. Los eventos se guardan en SQLite bajo `/data`, volumen Docker independiente.

`GET /events?limit=30`: lista de los eventos realmente recibidos, descendente por timestamp, límite 1..100. Exige secreto de servicio, sin excepción para demostración.

## Diagnóstico PAB

Todos se consumen desde el frontend con prefijo `/api`:

| Endpoint PAB | Permiso | Respuesta |
|---|---|---|
| `GET /system/config` | JWT válido | Modo y posibilidad de alta local; ningún secreto |
| `GET /integrations/status` | admin | Fecha de comprobación, modo y estado efectivo IAM/PAC/MED/AUD/PostgreSQL |
| `GET /integrations/events?limit=30` | admin | `local` con entrega/intentos/error y `received_by_aud` obtenido de AUD; `aud_status` explícito |
| `POST /integrations/events/retry` | admin | `attempted`/`delivered`; máximo 20 pendientes |
| `GET /patients/{id}` / `GET /medical-staff/{id}` | JWT válido | Detalle del proveedor o detalle local según modo |

Estados técnicos: `connected`, `unavailable`, `disabled`; etiqueta `MOCK` para proveedores simulados y `REAL` para PostgreSQL. Si IAM cae, la autenticación también falla: el panel no puede ofrecer comprobaciones autenticadas hasta su recuperación y muestra el error.

Cada respuesta PAB expone `X-Correlation-ID`. Se conserva un UUID válido recibido o se genera uno nuevo. Login/programación/cambio de estado incluyen `X-Audit-Event-ID` y `X-Audit-Delivery` (`local`, `pending`, `delivered`). Los cuerpos clínicos existentes y sus códigos de éxito permanecen compatibles. Ni 201 de cirugía ni un evento local equivalen a recepción por AUD; se debe comprobar acuse o consulta de eventos recibidos.
