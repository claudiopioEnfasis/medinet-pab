# Estado real — Cierre EVA03 MediNet PAB (pre-migración TLS)

**Fecha:** 2026-11-28  
**Autor:** agente OpenCode (modo contexto)  
**Rama/commit candidato en GitHub:** `main` / `065bef7c0c7746db3e4de498dc486cdfc9d0014f`  
**SHA local con parches de corrección (working tree, sin commitear ni subir):** `065bef7` + correcciones  
**Dominio:** `https://app.medinet-pab.dns.army`  
**Nodos AWS:** `i-03df810db56ef02cc` (us-east-1b, 10.20.21.52) y `i-03182bfd65752e62b` (us-east-1a, 10.20.20.94)

---

## 1. Estado real de CI, IaC y seguridad (no se asume aprobación)

| Run | Nombre | Resultado | SHA | Notas |
|-----|--------|-----------|-----|-------|
| `46194449260` | MediNet PAB - CI | **failure** | `065bef7` | Falló en el job `image-scan` (Build Docker + Security Scan Trivy), paso **Validar TLS interno de API, Nginx y Compose AWS**. Trivy **no quedó aprobado** y la publicación a GHCR **no se ejecutó** (`needs: [image-scan]`, no llegó). |
| `46194449234` | MediNet PAB - IaC Security | **success** | `065bef7` | Terraform fmt/validate, Checkov y tfsec pasaron. Esto solo valida IaC estático, no el despliegue ni las imágenes. |

**Conclusión:** CI **no aprobó**. El candidato `065bef7` no es desplegable hasta que el job `image-scan` pase y las imágenes queden publicadas en GHCR con su SHA.

### Defectos encontrados y corregidos localmente (working tree, sin subir)

1. **Alias Docker ausente:** el test CI levanta `medinet-api-tls-ci` sin `--network-alias api`, pero Nginx resuelve `proxy_pass https://api:8000/...`. Se añadió `--network-alias api`.
2. **Prueba negativa de confianza TLS:** se añadió un contenedor certificado no confiable (`untrusted.crt`) y se verifica que la API lo rechaza con `CERTIFICATE_VERIFY_FAILED`.
3. **Gitleaks allowlist:** se cambió de allowlist global a allowlist específica de la regla `generic-api-key` con `condition = "AND"`, exigiendo simultáneamente ruta (`ci-cd.yml`) y marcador exacto (`01234...`). No permite todo el workflow ni deja pasar otros secretos en esa ruta.
4. **Bootstrap/user_data:** AWS CLI se instalaba dentro de `/opt/medinet` **antes** de `git clone` al mismo destino, lo que impedía el clon inicial. Se cambió a `/opt/aws-cli` con bin en `/usr/local/bin`, dejando `/opt/medinet` limpio para el clone.
5. **Acceso autenticado y rutas HTTP transitorias:** se verificó `http://127.0.0.1:8080/`, `http://127.0.0.1:8000/health/ready`, `https://...:8443/docs`, `https://...:8444/health/ready`.

### Evidencia de pruebas TLS locales (verificada, sin AWS)

Resultado del smoke test local contra imágenes `medinet-pab-api:ci` / `medinet-pab-web:ci`:

```
nginx_config: True
api_trusted_cert_accepted: True
api_untrusted_cert_rejected: True
api_alias_present: True
http_front_transitional: True
http_api_transitional: True
https_front_docs: True
https_api_ready: True
compose_aws_valid: True
```

Versiones de imagen validadas: `python:3.12-alpine@sha256:e6dae589...` (API), `nginx/nginx-unprivileged:1.30.8-alpine-slim@sha256:04c98c78...` (web). API corre como `appuser` (uid 100/gid 101); Nginx como `nginx` (uid/gid 101). La clave privada TLS tiene modo `0440` y grupo `101` en el nodo; el certificado público `0444`.

**Estado de esta evidencia:** preparada y verificada localmente. No está desplegada en AWS.

---

## 2. Estado real de AWS (inventario medido por CloudShell, sin credenciales locales)

Obtenido vía `aws ec2 describe-instances` y `aws elbv2 describe-target-health` en CloudShell (región `us-east-1`, cuenta `767397983153`).

### Instancias EC2

| ID | Estado | Tipo | AZ | IP privada | Imagen | Security group |
|----|--------|------|----|------------|--------|----------------|
| `i-03df810db56ef02cc` | running | t3.micro | us-east-1b | 10.20.21.52 | `ami-0a951420c495183dc` | `sg-09d4a05c656de888a` |
| `i-03182bfd65752e62b` | running | t3.micro | us-east-1a | 10.20.20.94 | `ami-0a951420c495183dc` | `sg-09d4a05c656de888a` |

Ambas instancias están **running**, sin IP pública, en AZ distintas, con el mismo SG de aplicación.

### Target groups actuales (desplegados, HTTP — **no TLS**)

- `medinet-pab-eval03-tg-web` — HTTP 8080, health check HTTP `/`
- `medinet-pab-eval03-tg-api` — HTTP 8000, health check HTTP `/health/ready`

### Salud de los destiles actuales (medida)

| Target group | Puerto | `i-03df810db56ef02cc` | `i-03182bfd65752e62b` |
|--------------|--------|-----------------------|-----------------------|
| web | 8080 | healthy | healthy |
| api | 8000 | healthy | healthy |

**Ambos grupos están saludables con los dos nodos.** Esta es la línea base de reversión.

### Security Groups (desplegados)

- `sg-09d4a05c656de888a` (app): ingreso 8000 y 8080 solo desde `sg-08c01c602dd27cf68` (ALB). Egress: 5432 a `10.20.0.0/16`, 80/443 a `0.0.0.0/0`. **No tiene reglas 8443/8444.**
- `sg-08c01c602dd27cf68` (alb): egress 8000 y 8080 hacia `sg-09d4a05c65de888a`.
- ALB DNS: `medinet-pab-eval03-alb-837662003.us-east-1.elb.amazonaws.com`, estado activo, SG `sg-08c01c602dd27cf68`.

### Divergencia crítica

El código Terraform en `terraform/alb.tf` ya define los target groups en **TLS 8443/8444** con `create_before_destroy = true`, pero el estado desplegado (serial 38) tiene target groups **HTTP 8000/8080**. AWS conserva el despliegue anterior y **no hay TLS interno desplegado todavía**. No se asume lo contrario.

---

## 3. Terraform: versión, estado y plan esperado (sin aplicar)

- Versión CLI local: **no instalada** (`terraform` no está en PATH). El pipeline IaC usa **1.9.8**. El estado local es `terraform.tfstate` serial **38**, versión 1.9.8, linaje `c8c50ad7...`. El `.tfstate` está en `.gitignore` y **no se sube**.
- Provider AWS: `~> 5.60`. Backend: local (deshabilitado a propósito; no hay backend S3 en el laboratorio).
- Variables obligatorias sin default: `domain_name`, `certificate_arn`, `image_prefix`, `image_tag`. Variables sensibles: `ghcr_token`, `jwt_secret` (vía `TF_VAR_*`, nunca versionadas).

### Plan esperado al aplicar el código actual (solo revisión, no ejecutado)

El código `alb.tf` crea:
- `aws_lb_target_group.frontend`: HTTPS 8443, check `/`
- `aws_lb_target_group.backend`: HTTPS 8444, check `/health/ready`
- Ambos con `lifecycle { create_before_destroy = true }`
- Attachments de las 2 instancias en puertos 8443 y 8444
- Listener HTTPS 443 default forward al TG frontend; regla de backend para `/health` y `/health/ready`

**Impacto estimado sobre el estado actual (serial 38):**
- Se crearán **nuevos TG TLS** (8443/8444) antes de destruir los HTTP antiguos (`create_before_destroy`).
- El listener HTTPS se reenviará al nuevo TG frontend.
- Los attachments antiguos (HTTP 8000/8080) se reemplazarán por attachments TLS (8443/8444).
- **Las instancias EC2 no deberían reemplazarse** si `image_tag` y el resto del `user_data` no cambian. Riesgo: `user_data_replace_on_change = true` en `aws_instance.app`; si `image_tag` cambia (nuevo SHA de CI), Terraform querrá reemplazar instancias. **Para migrar sin reemplazar instancias, el `image_tag` aplicado debe coincidir con el que ya ejecutan los nodos**, o se debe quitar/ignorar ese cambio de user_data antes del apply.

**Advertencia del código:** `create_before_destroy` crea el nuevo TG, pero **no garantiza que los destinos nuevos estén saludables antes de cambiar el listener**. Debe esperarse a `healthy` en los TG TLS antes de mover el tráfico, y conservar los TG HTTP como reversión hasta validar ambos nodos.

### Requisitos para obtener el plan real con acceso autorizado

No se pudo ejecutar `terraform plan` real porque faltan las variables obligatorias (`domain_name`, `certificate_arn`, `image_prefix`, `image_tag`) y no se tienen sus valores del despliegue actual (no se extraen del `tfstate` de forma segura). Se requiere:
1. Ejecutar en CloudShell (sesión AWS Academy ya abierta en Brave): `cd terraform && terraform init -backend=false && terraform validate && terraform plan -refresh=false -out eva03-tls.tfplan` con las variables obligatorias vía `-var` o `TF_VAR_*`.
2. Revisar el plan: confirmar **0 reemplazos de `aws_instance.app`**, solo creación de TG TLS, attachments y actualización de listener.
3. Si el plan muestra reemplazo de instancias, detener y ajustar `image_tag`/`user_data_replace_on_change`.

**No se aplicará Terraform hasta que CI esté verde y el plan revise 0 reemplazos de EC2.**

---

## 4. Runbook de migración TLS (preparado, no ejecutado)

El objetivo es mover un nodo a la vez a TLS interno, sin reemplazar instancias y sin aplicar Terraform a ciegas. Requiere CI verde y nuevas imágenes publicadas en GHCR.

### Requisitos previos (bloqueantes)

- [ ] CI run verde para el SHA candidato (incluye `image-scan` Trivy aprobado y publicación a GHCR).
- [ ] Imágenes `sha-<commit>` disponibles en GHCR y verificadas.
- [ ] `terraform plan -refresh=false` revisado: 0 reemplazos de EC2, solo TG TLS + attachments + listener.
- [ ] Reversión identificada: TG HTTP actuales (8000/8080) con ambos nodos `healthy`.
- [ ] Acceso autorizado a AWS vía CloudShell (CLI local sin credenciales).

### Paso A — Preparar certificados con permisos restringidos (en cada nodo)

1. Generar certificado interno efímero por nodo (`CN=medinet-internal`, SAN `DNS:api,DNS:localhost,IP:127.0.0.1`, `serverAuth`, 365 días).
2. Directorio `/opt/medinet/tls` con `0750`, propietario `root:101`.
3. `internal.key`: `0440`, `root:101`. `internal.crt`: `0444`, `root:101`.
4. API y Nginx montan `./tls:/run/medinet-tls:ro`.

### Paso B — Migrar nodo 1 (nodo A)

1. **Retirar sus destinos** de ambos TG HTTP (deregistrar `i-03df810db56ef02cc` de web 8080 y api 8000).
2. **Esperar drenaje:** confirmar que los destinos del nodo A salen de rotación y que el nodo B sigue `healthy` en ambos TG HTTP.
3. **Instalar certificados** en el nodo A con permisos restringidos (Paso A).
4. **Actualizar API y web** en el nodo A a las imágenes `sha-<commit>` con TLS habilitado (`compose.aws.yaml` ya expone 8443/8444 y healthchecks HTTPS).
5. **Verificar rutas HTTP transitorias** en el nodo A: `http://127.0.0.1:8080/` y `http://127.0.0.1:8000/health/ready` aún responden (permiten drenaje controlado).
6. **Verificar HTTPS 8443/8444** en el nodo A: `https://127.0.0.1:8443/`, `https://127.0.0.1:8443/docs`, `https://127.0.0.1:8444/health/ready` con el certificado confiable.
7. **Registrar el nodo A en los TG TLS** (8443 y 8444).
8. **Esperar a que esté `healthy`** en ambos TG TLS antes de cambiar el tráfico.

### Paso C — Migrar nodo 2 (nodo B)

Repetir Paso B para `i-03182bfd65752e62b`, asegurando que el nodo A sigue `healthy` en los TG TLS mientras se drena el nodo B.

### Paso D — Cambiar tráfico y conservar reversión

1. Confirmar **ambos nodos `healthy` en los TG TLS** (8443 y 8444).
2. Cambiar el listener ALB / target groups al tráfico TLS (si el plan de Terraform aún no lo hizo).
3. **Conservar los TG HTTP y las instancias como reversión** hasta validar ambos nodos en producción.
4. Validar frontend, Swagger (`/docs`), readiness (`/health/ready`) y acceso autenticado (`/auth/login`) por HTTPS a través del ALB/FQDN.

### Paso E — Cerrar puertos HTTP antiguos (solo después de verificar TLS)

1. Verificar que todo el tráfico por HTTPS funciona y que los destinos TLS están `healthy`.
2. Desregistrar los destinos de los TG HTTP (8000/8080).
3. Eliminar o deshabilitar las reglas de Security Group que permiten 8000/8080 desde el ALB.
4. Confirmar que el SG final solo admite 8443 y 8444 desde el SG del ALB.

---

## 5. Reversión y criterios de paro

**Reversión inmediata (nodo en curso):** re-registrar el nodo en los TG HTTP (8000/8080) y quitarlo de los TG TLS; el tráfico vuelve al despliegue anterior sin interrupción.

**Reversión global:** si cualquier nodo falla al ponerse `healthy` en TLS tras el drenaje, detener la migración, mantener ambos nodos en los TG HTTP y no cerrar los puertos HTTP.

**Criterios de paro (no continuar si ocurre alguno):**
- CI no verde para el SHA candidato.
- `terraform plan` muestra reemplazo de `aws_instance.app`.
- Algún destino TLS no alcanza `healthy` tras tiempo razonable.
- Error de confianza TLS (certificado incorrecto aceptado) en la prueba negativa.
- Fallo de Swagger, readiness o acceso autenticado por HTTPS.

---

## 6. Bloqueos pendientes y siguiente paso

| Bloqueo | Estado | Acción requerida |
|---------|--------|------------------|
| CI `46194449260` | failure (image-scan, paso TLS) | Corregir localmente (parches en working tree), commitear, subir y reejecutar CI hasta verde. |
| Parches no subidos | working tree sin commitear | `git add .gitleaks.toml .github/workflows/ci-cd.yml terraform/templates/user_data.sh.tpl && git commit` y push al remoto. |
| Variables Terraform obligatorias | desconocidas | Obtener `domain_name`, `certificate_arn`, `image_prefix`, `image_tag` del despliegue actual o definirlas para el nuevo apply. |
| Acceso AWS local | sin credenciales | Usar CloudShell vía Brave (sesión ya abierta). |
| Trivy / GHCR | no aprobado / no publicado | Esperar CI verde para publicar `sha-<commit>` en GHCR. |

**Siguiente paso:** commitear y subir las correcciones, reejecutar CI, y una vez verde, obtener el `terraform plan` real en CloudShell antes de iniciar la migración nodo a nodo.

---

## 7. Clasificación de estados

| Elemento | Estado | Evidencia |
|----------|--------|-----------|
| Código con correcciones (alias, gitleaks, user_data, prueba negativa TLS) | **preparado** | working tree local, smoke test pasó (ver sección 1) |
| Imágenes publicadas en GHCR para `065bef7` | **no desplegado** | CI falló; publicación no ejecutó |
| TLS interno en AWS | **no desplegado** | Target groups son HTTP 8000/8080; SG sin 8443/8444 |
| Ambos grupos de destino saludables (línea base HTTP) | **verificado** | 4 destinos `healthy` medidos en CloudShell |
| Plan Terraform real revisado | **pendiente** | requiere variables obligatorias y acceso a CloudShell |
| Migración TLS nodo a nodo | **preparada, no ejecutada** | runbook en sección 4 |
| Puertos HTTP cerrados | **no hecho** | solo tras verificar TLS (sección 4, paso E) |

No se declara continuidad ni cumplimiento del 100 % de la rúbrica sin medir cada paso.
