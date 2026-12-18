# Revisión final de publicación EVA 4

Fecha de revisión: 18-12-2026, America/Santiago. Rama exclusiva: `eva04`. No se autoriza ni se ejecuta `terraform plan/apply`, cambio de `main`, publicación GHCR ni despliegue AWS. Los cambios Terraform son propuestas de endurecimiento del código; no acreditan configuración efectiva de la cuenta.

## Resolución de los 15 hallazgos Checkov

Se examinó el JSON original con 78 aprobados, 15 fallidos y 8 omitidos. La versión revisada, antes de validación Terraform, arroja **90 aprobados, 1 fallido abierto y 6 omitidos heredados revisados**. El fallo abierto permanece en el reporte original, no está suprimido.

| # | Hallazgo original / recurso | Análisis y resolución en código |
|---|---|---|
| 1 | CKV_AWS_8 / app[0] | Cifrado estaba en launch template. Se declara también root_block_device cifrado en la instancia. |
| 2 | CKV_AWS_126 / app[0] | Monitoring estaba en template; monitoring=true explícito en instancia. |
| 3 | CKV_AWS_135 / app[0] | EBS optimizado estaba en template; ebs_optimized=true explícito. |
| 4 | CKV_AWS_79 / app[0] | IMDSv2 estaba en template; http_tokens=required también en instancia. |
| 5 | CKV_AWS_8 / app[1] | Misma corrección declarativa de cifrado; conserva tamaño/tipo gp3. |
| 6 | CKV_AWS_126 / app[1] | Monitoring explícito, sin crear servicios o roles. |
| 7 | CKV_AWS_135 / app[1] | EBS optimizado explícito; mismo tipo de instancia. |
| 8 | CKV_AWS_79 / app[1] | IMDSv2 explícito. Se retiran las dos exclusiones tfsec que cubrían template/instancia. |
| 9 | CKV_AWS_394 / aws_availability_zones.available | Lista cerrada allowed_availability_zones con filtro zone-name. Defaults us-east-1a/b son ejemplos de laboratorio que deben contrastarse con las AZ ya usadas antes de aplicar. No se acepta expansión silenciosa. |
| 10 | CKV2_AWS_11 / aws_vpc.main | **Abierto por restricción IAM reportada del laboratorio**, véase sección siguiente. No se inventa un rol ni se crea aws_flow_log con count=0 para aparentar corrección. |
| 11 | CKV2_AWS_12 / aws_vpc.main | aws_default_security_group sin ingress/egress. Su eventual adopción requiere revisar que ningún recurso existente utilice el SG por defecto. |
| 12 | CKV2_AWS_30 / aws_db_instance.main | Parameter group PostgreSQL asociado: consultas lentas >=1000 ms, log_statement=none, parámetros normales/de error redactados con longitud 0. TLS obligatorio. |
| 13 | CKV2_AWS_41 / app[0] | iam_instance_profile explícito reutiliza data.aws_iam_instance_profile.lab.name. No se crea ni modifica IAM. |
| 14 | CKV2_AWS_41 / app[1] | Misma asociación explícita del perfil del laboratorio. |
| 15 | CKV_AWS_378 / aws_lb_target_group.backend | Todos los TG y health checks pasan a HTTPS, con puertos 8443/8444. Las direcciones históricas se conservan, pero ningún peso de tls_traffic_percent permite volver a HTTP. Se retiran las reglas ALB->APP 8080/8000 del código. |

También se fija la versión del launch template mediante su atributo latest_version, en lugar del alias mutable `$Latest`. Se habilita la capacidad de autenticación IAM en RDS, que no obliga al usuario runtime a abandonar su conexión por contraseña; se retira la exclusión anterior cuyo motivo atribuía falta de soporte al driver. Se activa protección de borrado y snapshot final por defecto, retirando CKV_AWS_293. Se retiran además los comentarios obsoletos CKV_AWS_92 y CKV_AWS_2, que no correspondían a omisiones efectivas del reporte; no se amplía la lista de excepciones.

La instrumentación de consultas lentas es para datos sintéticos. log_parameter_max_length=0 evita valores enlazados, pero no elimina literales que un administrador incluya directamente en SQL/DDL. Antes de uso clínico se requiere revisión de privacidad, retención, acceso a CloudWatch y del procedimiento de creación/rotación de roles. No se habilita log_statement=all para satisfacer al escáner.

**Impacto futuro:** aplicar estos archivos puede reemplazar TG, ajustar nodos, adoptar el SG por defecto y asociar parámetros RDS. La AZ cerrada debe coincidir con la infraestructura existente. Requiere plan, respaldo, revisión de costos y ventana autorizada; nada de ello se ejecutó aquí. Este commit no cambia el despliegue en funcionamiento.

## Riesgo abierto de AWS Academy

**CKV2_AWS_11, aws_vpc.main: VPC Flow Logs ausentes.** Para publicar en CloudWatch se requiere un rol con permisos logs:CreateLogStream/PutLogEvents y trust en `vpc-flow-logs.amazonaws.com`. El LabInstanceProfile de EC2 no demuestra esa relación de confianza. La limitación de crear roles/políticas está reportada por el equipo en [EVA03_PLAN, sección 5](EVA03_PLAN.md#5-limitaciones-del-laboratorio-aws-academy).

No se consultaron políticas de la cuenta ni se obtuvo un AccessDenied nuevo. Por tanto se distingue **restricción reportada** de restricción comprobada: no se afirma que todas las cuentas AWS Academy prohíban lo mismo. Un administrador podría proporcionar un rol/destino preexistentes autorizados y resolver el hallazgo sin ampliar permisos del estudiante. No se adivina ni se crea ese ARN.

Riesgo residual: ausencia de trazas de conexiones aceptadas/rechazadas y menor investigación de movimiento lateral. Compensaciones existentes: EC2/RDS privados, SG encadenados, salida acotada, TLS entre capas y auditoría PAB; estas medidas **no equivalen a Flow Logs**. Responsable: Grupo 7 y administrador del laboratorio. Revisar a más tardar **17-01-2027** y resolver antes de producción.

La regla sigue fallando en `checkov-final-raw.json`. [security/eva04_iac_risks.json](../security/eva04_iac_risks.json) registra este único riesgo abierto. El gate no filtra por severidad ausente: falla ante cualquier hallazgo nuevo, nueva omisión, error de parseo, reporte vacío o revisión vencida. No se añadió `checkov:skip` para VPC Flow Logs.

## Revisión de las seis omisiones efectivas heredadas

| Regla | Motivo revisado | Alcance y límite |
|---|---|---|
| CKV_AWS_91 | ALB access logs a S3 requieren bucket/política autorizados; restricción reportada | Sin logs ALB centralizados; requiere validación de permisos, no se declara imposible por definición de Academy. |
| CKV2_AWS_28 | WAF fuera del alcance académico, reportado no habilitado | No se simula un WAF operativo; pendiente antes de producción. |
| CKV_AWS_118 | Enhanced Monitoring requiere rol con trust de servicio diferente de EC2 | No se presume que LabRole pueda utilizarse; requiere administrador. |
| CKV_AWS_353 | Performance Insights fuera del presupuesto/alcance acordado | Decisión de alcance, **no denegación técnica demostrada**. Revisar compatibilidad/costo antes de producción. |
| CKV_AWS_260 | Puerto 80 del ALB solo redirige 301 a 443 | Justificación por comportamiento explícito del listener, sin contenido HTTP. |
| CKV_AWS_382 | SG de RDS sin conexiones salientes iniciadas | Respuestas stateful a sesiones de entrada; revisar reglas efectivas antes de aplicar. |

Estas omisiones se enumeran en el JSON de riesgo y caducan con la revisión; no se permitió un aumento silencioso de exclusiones. Las dos exclusiones tfsec de cifrado/IMDS desaparecen al corregir la declaración. No se desactivan escáneres ni se aplica ignore-CVE/ignore-unfixed.

## Correcciones de los verificadores y de las evidencias

La revisión descubrió **49 avisos Bandit** en scripts de verificación que el resumen anterior había declarado erróneamente como cero. Esta discrepancia se reconoce y se corrige: se sustituyen assert por comprobaciones que siguen activas con python -O, se evita construir SQL/código con el ID concatenado y se centralizan procesos externos con binarios absolutos permitidos, argv separado, shell=False y timeout.

Hay dos anotaciones Bandit locales, justificadas en scripts/process.py, para B404/B603: solo cubren el import y la única llamada al runner validado. No se excluyeron directorios/reglas. Las pruebas rechazan un ejecutable de shell y comprueban que las validaciones fallan incluso con Python optimizado. El reporte Bandit corregido tiene cero avisos; el conteo anterior se conserva como antecedente y no como resultado aprobado.

Las verificaciones de publicación usan el índice Git exacto. Se bloquean archivos privados, claves, bases, backups, tfstate/tfplan/tfvars reales y contenido PEM privado. Se permite únicamente `.env.example` como plantilla revisada. Gitleaks analiza archivos completos publicables y todo el historial disponible con redacción. Las credenciales de prueba, claves sintéticas generadas, `.env` reales y volúmenes permanecen fuera del commit.

## Publicación y GitHub Actions

La autorización abarca solo commit y push de `eva04` si la revisión es satisfactoria. No se modifica main ni se hace merge. El workflow de CD queda limitado a main; los jobs de publicación GHCR también requieren main. La revisión IaC mantiene raw JSON/SARIF y un resumen separado de riesgos.

Al comenzar esta revisión, el conector GitHub solo permitía lectura y gh auth status indicó token local inválido. La autenticación local fue restablecida y se comprobó permiso de escritura en el repositorio; no se pidieron tokens por chat. Se verificaron las ejecuciones del commit fc8b6d7 y se conservaron sus URL y resultados descargados en docs/evidencias/eva04/github-actions.json; no se presentan URL predecibles como prueba de éxito.

## Fuentes técnicas

- [AWS: rol IAM y trust para VPC Flow Logs](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-iam-role.html).
- [AWS: logs PostgreSQL, límites y costos de instrumentación](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_LogAccess.Concepts.PostgreSQL.html).
- Código de reglas Checkov 3.4.6 instalado y usado por el workflow, contrastado con los atributos/relaciones del reporte original.


## Primera publicación y corrección de compatibilidad Compose

Implementación publicada en [`e5cdbeb`](https://github.com/claudiopioEnfasis/medinet-pab/commit/e5cdbebb2405b97bb605cb4161c9eb58bcf8aa4a). El [pipeline IaC](https://github.com/claudiopioEnfasis/medinet-pab/actions/runs/50395450693) terminó correctamente: 90 checks aprobados, el riesgo Flow Logs visible y seis omisiones revisadas. El [primer CI](https://github.com/claudiopioEnfasis/medinet-pab/actions/runs/50395450719) aprobó Pytest/PostgreSQL, Bandit, pip-audit, npm audit y Gitleaks, pero falló al iniciar Compose porque el worker no tenía health check y el runner lo exige con --wait. La versión local de Compose toleraba esa ausencia.

Se agregó un latido real al finalizar cada ciclo del worker con acceso PostgreSQL. Su health check exige un latido reciente; no basta con que exista el proceso y no se retiró --wait. El TTL de 150 segundos contempla un lote máximo de 20 envíos con timeout de 5 segundos. Un AUD caído mantiene eventos pendientes; la salud del worker solo verifica progreso, no recepción en AUD. El arranque local con --wait y la salud real del worker volvieron a comprobarse.

La ejecución corregida fc8b6d7 pasó el CI completo (50396340398) y IaC (50396339955), comprobados por SHA. El resumen descargado se conserva en docs/evidencias/eva04/github-actions.json y además en reports/eva04/github-actions-final.json. La ejecución fallida se conserva como evidencia y no se presenta como aprobada. No se modificaron main, permisos AWS ni infraestructura.
