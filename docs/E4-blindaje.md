# E4 · Blindaje: confianza a prueba de ataques

Proyecto integrador DATA STARTUP · Cómputo en la Nube (IAD-2408) × Analítica de Datos (IAD-2403) · TecNM Campus Colima

| | |
|---|---|
| Integrantes | Jarom Cortes Pérez (Cloud Lead) · Carlos Antonio Vogel Romero (Data Lead) |
| Repositorio | https://github.com/Vogelito09-lab/data-startup-postreria · etiqueta `e4` |
| Notebook de analítica | `notebooks/E4_validacion_lstm_markov.ipynb` (lo genera `scripts/crear_notebook_e4.py`) |
| Resultados | `docs/resultados_e4.json` |

En E3 el sistema ya vivía en la nube. E4 revisa dos preguntas antes de venderlo: ¿puede un atacante leer, alterar o tumbar los datos de Salomé?, y ¿el pronóstico de verdad le gana a la regla más simple que usaría la dueña? Para la primera auditamos nuestro propio sistema con Trivy, gitleaks, la revisión de IAM y de la red, y corregimos lo encontrado. Para la segunda repetimos la prueba del SARIMA semana por semana durante un año y la comparamos con un modelo ingenuo y con una red LSTM.

## 1. Responsabilidad compartida

| Componente | Lo protege AWS | Lo protegemos nosotros |
|---|---|---|
| S3 (data lake `raw/` y `clean/`) | Hardware, durabilidad, cifrado con KMS una vez activado, servicio KMS | Bloqueo de acceso público, cifrado SSE-KMS por defecto, política que rechaza peticiones sin TLS, versionado, permisos de IAM por prefijo |
| SQS (cola de cargas) | Infraestructura, cifrado SSE-SQS | Quién puede enviar y recibir (rol de ingesta solo envía, worker solo recibe) |
| RDS PostgreSQL | Parches del motor, hardware, respaldos automáticos, cifrado del disco | Sin IP pública, grupo de seguridad que solo acepta 5432 desde la Lambda y ECS, usuarios con mínimo privilegio (`ingesta`, `worker`, `lectura`), contraseñas en Parameter Store |
| ECS Express (Fargate) | Hipervisor, sistema del host, balanceador y su certificado TLS | Imagen del contenedor (parches, sin pip, usuario sin privilegios), variables y secretos, autenticación y límite de peticiones del API |
| Lambda (worker) | Entorno de ejecución, escalado | Código, imagen, rol con mínimo privilegio, grupo de seguridad sin entrada |
| ECR | Almacenamiento de imágenes | Qué imagen se sube y su escaneo (Trivy) |
| IAM | Servicio de identidades | Usuario `jarom` con MFA para operar, cuenta raíz sin uso, roles por servicio con políticas acotadas |
| Parameter Store / KMS | Custodia y rotación de la llave `aws/ssm` | Qué se guarda (SecureString), quién lo lee (solo `/salome/*`) |
| Código y repositorio | GitHub (disponibilidad) | Ningún secreto ni `terraform.tfstate` en Git, escaneo con gitleaks |

## 2. Red y cortafuegos

| Recurso | Entrada permitida | Desde | Notas |
|---|---|---|---|
| Balanceador de ECS Express (ingesta, modelos, tablero) | 443 (HTTPS) | Internet | Único puerto público. El certificado y TLS los administra ECS |
| Tareas de ECS (`salome-ecs-tareas`) | Puerto del contenedor | Solo el grupo del balanceador | Terraform no les abre nada; ECS agrega la regla desde su balanceador |
| Lambda worker (`salome-lambda-worker`) | Ninguna | — | Solo salida, hacia RDS y al endpoint de S3 tipo gateway (sin NAT) |
| RDS `salome-db` | 5432 | Grupos de la Lambda y de ECS | `--no-publicly-accessible`, sin IP pública |
| SSH (22) | Cerrado | — | Ningún servicio en producción tiene SSH; Fargate y Lambda no lo usan |

Reglas en código: `infra/terraform/lambda.tf` (grupos y regla de RDS), `infra/aws/desplegar_ecs.py` (servicios de ECS). La EC2 de E1/E2 quedó fuera de la arquitectura desde E3; su revisión está en el hallazgo 6.

## 3. Cifrado y secretos

| Dónde | En reposo | En tránsito |
|---|---|---|
| S3 | SSE-KMS (`aws:kms`, llave administrada `aws/s3`) con bucket key. Antes: SSE-S3 (AES256) | Política `SoloTLS`: niega toda petición con `aws:SecureTransport = false` |
| RDS | Disco cifrado con KMS (`--storage-encrypted`, llave `aws/rds`) | Las cadenas de conexión de E2 usan `sslmode=require`; RDS acepta TLS con el certificado de AWS |
| SQS | SSE-SQS | HTTPS (endpoint de AWS) |
| Parameter Store | SecureString cifrado con KMS (`aws/ssm`) | HTTPS |
| APIs y tablero | — | HTTPS en el balanceador de ECS Express |

Usamos las llaves administradas por AWS y no una llave propia (CMK) porque una CMK cuesta 1 USD al mes y no cambia lo que protege en un bucket de una sola cuenta; AWS las rota sola cada año. Si un cliente exigiera revocar el acceso a sus datos por separado, el paso siguiente sería una CMK por cliente.

Secretos: las cadenas de conexión y la llave del API viven en Parameter Store bajo `/salome/<servicio>/`; ECS las inyecta al arrancar y el rol de ejecución solo puede leer ese prefijo. El código lee variables de entorno, nunca un valor fijo. `.gitignore` excluye `*.env`, `*.tfstate` y `terraform.tfstate.d/`.

## 4. Protección del API

| API | Autenticación | Límite de peticiones | Prueba |
|---|---|---|---|
| Ingesta (`services/ingesta/app.py`) | Encabezado `X-Api-Key`, comparado con `hmac.compare_digest` | 30 por minuto por llave (o por IP si no trae llave), responde 429 con `Retry-After` | `tests/test_ingesta.py::test_limite_de_peticiones` |
| Modelos (`services/modelos/app.py`) | `X-Api-Key` cuando `MODELOS_TOKEN` está definido; `/salud` queda abierta para el balanceador | 120 por minuto por llave o IP | `tests/test_modelos_api.py::test_llave_y_limite_de_peticiones` |
| Tablero | Llama a la API de modelos enviando su llave | — | — |

Resultado de las pruebas: `pytest` pasa 62, 1 omitida. La prueba del límite manda tres peticiones con límite 2: responde 200, 200 y 429. Sin llave, 401.

`shortcut:` el contador vive en la memoria de cada tarea, así que con 2 tareas el límite real es el doble; si el negocio crece se pasa a AWS WAF con regla de tasa o a un contador en ElastiCache.

## 5. Auditoría de seguridad

Herramientas: Trivy 0.67.2 sobre las imágenes de ECR, gitleaks 8.24.3 sobre todo el historial de Git y sobre la carpeta del proyecto, revisión manual de las políticas de IAM y de Terraform, y la bitácora de CloudTrail. Los reportes crudos están en `docs/evidencia/e4/`.

| # | Hallazgo | Severidad | Antes | Corrección | Después |
|---|---|---|---|---|---|
| 1 | Imágenes con CVE altos (OpenSSL, zlib, zstd y las copias de urllib3, setuptools y msgpack dentro de pip) | Alta | Trivy: 60 HIGH en cada imagen Debian, 17 HIGH en la de Lambda | Cada Dockerfile aplica los parches del sistema (`apt-get upgrade` / `dnf upgrade`) y desinstala pip de la imagen final | Ver tabla de Trivy abajo |
| 2 | API de modelos abierta: cualquiera podía consultarla sin límite (abuso del endpoint, costo) | Alta | Sin llave ni límite | Llave `X-Api-Key` y límite de 120/min | Prueba automatizada: 401 sin llave, 429 al pasar el límite |
| 3 | Ingesta sin límite ni reglas de negocio: un cliente con llave podía saturarla o envenenar el modelo con renglones imposibles | Alta | Aceptaba precios negativos, 10,000 piezas o fechas de 1900 si el formato era válido | Límite de 30/min y reglas de negocio (sección 7) | 422 con la lista de renglones rechazados; pruebas con 8 casos de ataque |
| 4 | Bucket con SSE-S3 (AES256) y sin exigir TLS | Media | `get-bucket-encryption`: `AES256`, bucket key apagada; `get-bucket-policy`: `NoSuchBucketPolicy` | SSE-KMS con bucket key y política `SoloTLS` en `infra/terraform/s3.tf`, aplicado con `terraform apply` el 4 de diciembre | `aws:kms` con bucket key; una petición por HTTP recibe `AccessDenied ... explicit deny`, por HTTPS funciona (`s3_tls_prueba.txt`) |
| 5 | Secretos fuera del repositorio pero en una carpeta sincronizada con OneDrive (`secretos_e2.env`, `terraform.tfstate.d/`) | Media | gitleaks sobre el historial: 0 fugas; sobre la carpeta: el archivo de E2 aparece fuera del repo | Rotar las contraseñas de RDS y borrar el archivo local; el estado de Terraform nunca se sube (`.gitignore`) | gitleaks del historial: 0 fugas en 20 commits. La RDS y los parámetros se borraron en el apagado de E5, así que esas contraseñas ya no abren nada |
| 6 | Grupo `tablero-salome-sg` de la EC2 de E1 con el 8501 abierto a `0.0.0.0/0`, aunque el tablero ya vive en ECS | Media | Regla `tcp 8501 0.0.0.0/0` (`sg_tablero_antes.json`) | Regla revocada; la EC2 y el grupo se eliminaron en el apagado de E5 | Solo queda el 8000 limitado a la IP del equipo (`sg_tablero_despues.json`); ningún grupo abre el 22 |
| 7 | Sin bitácora de auditoría revisada | Baja | No se consultaba | CloudTrail (historial de eventos de administración, 90 días sin costo) revisado para el usuario `jarom` | Cada cambio de E4 aparece con su usuario y hora: `PutBucketPolicy`, `PutBucketEncryption`, `RevokeSecurityGroupIngress` (`cloudtrail_eventos.txt`) |
| 8 | La cuenta raíz se usó para operar (CloudTrail: `ConsoleLogin`, `DeleteSecurityGroup`, `DeleteTargetGroup` y otros eventos de `root` el 12 y 13 de noviembre) | Alta | Eventos de `root` en el historial | Desde el 13 de noviembre todo se opera con `jarom` (MFA, sesiones temporales con `aws login`); la raíz conserva MFA y no tiene llaves de acceso | El último evento de `root` es del 13 de noviembre (`cloudtrail_ultimo_uso_raiz.txt`); todos los cambios de E4 aparecen con `jarom` |

Revisión de IAM: cada servicio tiene su rol (`salome-ingesta`, `salome-worker`, ECS de ejecución) con permisos acotados por prefijo (`raw/*`, `clean/*`, `/salome/*`, una sola cola). En `infra/terraform/iam.tf` no hay `"Action": "*"`; el único `"Resource": "*"` es `kms:Decrypt` del rol de ejecución de ECS y está condicionado a `kms:ViaService = ssm`, o sea que solo sirve para descifrar parámetros de `/salome/*`. La cuenta raíz no se usa, tiene MFA y no tiene llaves de acceso (`get-account-summary`: `AccountMFAEnabled = 1`, `AccountAccessKeysPresent = 0`); se opera con el usuario `jarom`. RDS confirmada en AWS: `PubliclyAccessible = False`, `StorageEncrypted = True` con llave KMS.

### Trivy antes y después

| Imagen | HIGH antes | HIGH después | CRITICAL antes | CRITICAL después |
|---|---|---|---|---|
| salome-ingesta | 60 | 47 | 0 | 0 |
| salome-modelos | 60 | 47 | 0 | 0 |
| salome-tablero | 60 | 47 | 0 | 0 |
| salome-worker-lambda | 17 | 2 | 0 | 0 |

Resumen en `docs/evidencia/e4/trivy_resumen.csv`. En las imágenes Debian no queda ninguna vulnerabilidad alta con parche disponible: las 47 que quedan (util-linux, login y otras del sistema base) no tienen versión corregida publicada a la fecha del escaneo. En la imagen de Lambda quedan 2, ambas de `cyrus-sasl-lib`: el paquete viene en la imagen base de AWS Lambda con una versión de Enterprise Linux 7 que `dnf upgrade` no reemplaza; el código del worker no usa SASL, y se corrige cuando AWS publique una imagen base nueva.

![Evidencia: CloudTrail con los cambios de E4 hechos por jarom](img/evidencia/e4_cloudtrail.jpg)

![Evidencia: el bucket con cifrado SSE-KMS por defecto](img/evidencia/e4_s3_kms.jpg)

## 6. Matriz de riesgos

Probabilidad e impacto de 1 (bajo) a 3 (alto); nivel = probabilidad × impacto.

| # | Riesgo | Prob. | Impacto | Nivel | Mitigación |
|---|---|---|---|---|---|
| R1 | Envenenamiento de datos por la ingesta (renglones falsos que mueven el pronóstico) | 2 | 3 | 6 | Llave por cliente, reglas de negocio que rechazan lo imposible, `raw/` inmutable para reconstruir, límite de peticiones |
| R2 | Fuga de datos de entrenamiento (nombres de clientes y ventas de Salomé) | 2 | 3 | 6 | Bucket privado, SSE-KMS, solo TLS, roles por prefijo, la API solo expone agregados, nunca renglones |
| R3 | Deriva del modelo (cambia el patrón de venta y el SARIMA se queda viejo) | 3 | 2 | 6 | Backtesting semanal, prueba KS y MAE por trimestre (sección 8); reentrenar cuando el MAE de 4 semanas pase de 1.2 veces el de validación |
| R4 | Abuso del endpoint (scraping o consultas masivas que suben el costo) | 2 | 2 | 4 | Llave y límite por minuto; autoescalado con máximo de tareas fijo para acotar el costo |
| R5 | Llave del API filtrada | 2 | 2 | 4 | Llave en Parameter Store, rotación cambiando el parámetro y redesplegando, una llave por cliente |
| R6 | Imagen con vulnerabilidades conocidas | 3 | 2 | 6 | Trivy antes de cada despliegue, parches del sistema en el Dockerfile, sin pip en la imagen final |
| R7 | Credenciales de AWS robadas (laptop del equipo) | 1 | 3 | 3 | MFA en `jarom`, sesiones temporales con `aws login`, raíz sin llaves, presupuesto con alerta |
| R8 | Base de datos expuesta a internet | 1 | 3 | 3 | Sin IP pública, grupo de seguridad que solo acepta a la Lambda y ECS |
| R9 | Borrado accidental de datos | 2 | 2 | 4 | Versionado de S3, `raw/` nunca se sobrescribe, respaldo automático de RDS |
| R10 | Gasto inesperado en la nube | 2 | 2 | 4 | Presupuesto de AWS con alerta, servicios de ECS borrados entre revisiones, `terraform destroy` al final |
| R11 | Incumplimiento de la ley de datos personales (LFPDPPP) | 1 | 3 | 3 | Aviso de privacidad del negocio, los clientes se guardan como código `C0001`, no se guardan teléfonos |

![](img/e4_riesgos.png)

## 7. Validación de datos en la ingesta

Además de revisar columnas y formato (E2), desde E4 cada renglón pasa por `regla_negocio()` antes de llegar a S3:

| Regla | Rechaza |
|---|---|
| Cliente | Lo que no sea un código `C` seguido de 3 a 6 dígitos (por ejemplo un nombre o una inyección) |
| Fechas | Formato distinto de AAAA-MM-DD o DD/MM/AAAA, años antes de 2020 o después del próximo, entrega más de 366 días después del pedido |
| Unidades | Más de 100 piezas en un renglón (salvo que venga escrito como palabra, que corrige la limpieza) |
| Precio y total | Negativos, no numéricos o fuera de rango (precio hasta 20,000; total hasta 100,000) |

Si hay renglones imposibles, la ingesta responde 422 con el total y los primeros casos, y no sube nada. El historial completo de Salomé (2,627 renglones) pasa sin rechazos; los 8 casos de ataque de la prueba se rechazan y los 7 casos corregibles (formatos que la limpieza ya sabe arreglar) se aceptan. Aquí la analítica y la seguridad son la misma defensa: un pedido de 10,000 pasteles no llega al SARIMA.

## 8. Validación del pronóstico

### Backtesting walk-forward

52 orígenes semanales desde el 1 de noviembre de 2025; en cada uno el SARIMA(0,0,0)(0,1,1,7) se ajusta solo con los datos anteriores y pronostica los 7 días siguientes. El orden de la serie nunca se revuelve: mezclar días del futuro en el entrenamiento le daría al modelo información que en la vida real no tendría. Se compara con el ingenuo estacional, "el próximo sábado vendo lo mismo que el sábado pasado".

| Modelo | MAE | RMSE | MASE | Mejora del MAE |
|---|---|---|---|---|
| Ingenuo estacional | 646.7 | 955.9 | 1.000 | — |
| SARIMA, ventana expansiva | 498.4 | 682.3 | 0.771 | 22.9% |
| SARIMA, ventana móvil de 3 años | 502.3 | 678.9 | 0.777 | 22.3% |

El SARIMA gana 41 de 52 semanas (prueba de signos, p = 0.00002). Conclusión: supera al ingenuo de forma consistente y no por una semana afortunada.

![](img/e4_backtesting.png)

### LSTM contra SARIMA

Red LSTM de 32 unidades con ventana de 28 días, día de la semana y cierres como entradas, 6,078 parámetros, parada temprana y reentrenada cada 4 semanas dentro del mismo walk-forward.

| Modelo | MAE | RMSE | MASE |
|---|---|---|---|
| SARIMA | 498.4 | 682.3 | 0.771 |
| LSTM | 506.8 | 705.1 | 0.784 |

La diferencia no es significativa (t pareada, p = 0.26). Nos quedamos con el SARIMA: mismo error, se explica en una línea y entrena en segundos. La LSTM resuelve el desvanecimiento del gradiente con sus compuertas, pero con unos 2,000 días de historia no tiene más patrón que aprender que la estacionalidad semanal que el SARIMA ya captura.

![](img/e4_lstm_vs_sarima.png)

### Cadena de Markov del cliente

Estados por mes: nuevo (primera compra), frecuente (compró este mes y ya era cliente), en riesgo (no compró este mes pero sí en los dos anteriores) y perdido (3 meses o más sin comprar). Matriz estimada con las transiciones de febrero de 2020 a octubre de 2025:

| De \ A | frecuente | en riesgo | perdido |
|---|---|---|---|
| nuevo | 0.127 | 0.873 | 0.000 |
| frecuente | 0.220 | 0.780 | 0.000 |
| en riesgo | 0.125 | 0.465 | 0.411 |
| perdido | 0.018 | 0.000 | 0.982 |

A 1 mes predice 3.0% frecuentes contra 2.9% observado; a 12 meses, 93.0% perdidos contra 97.1%. La distribución estacionaria deja 93% de clientes perdidos: casi todos compran para una fecha y no regresan. Para el negocio la lectura es que el estado "en riesgo" es la ventana para recuperar al cliente: el 12.5% vuelve solo, y una promoción en ese mes es más barata que conseguir uno nuevo.

![](img/e4_markov.png)

### Deriva

Venta media de 463 en entrenamiento contra 553 en prueba, pero la prueba de Kolmogorov-Smirnov no rechaza la misma distribución (p = 0.35) y el MAE trimestral del SARIMA se mantiene entre 457 y 533. No hay deriva que obligue a reentrenar; la regla de monitoreo queda en R3.

## 9. Declaración de uso de IA

| Entregable | Uso de IA |
|---|---|
| Código de API (llave, límite, reglas de negocio), pruebas, Dockerfiles y Terraform | Escritos por Claude (Anthropic) a partir de la rúbrica de E4 |
| Notebook E4 (walk-forward, LSTM, Markov, deriva) | Diseñado, programado y ejecutado por Claude; los números son la salida del notebook |
| Auditoría (Trivy, gitleaks, IAM, red) | Las herramientas las ejecutó Claude; los reportes crudos están en `docs/evidencia/e4/` |
| Matriz de riesgos y este documento | Redactados por Claude |

El equipo da las instrucciones, autoriza cada acción en AWS (inicio de sesión, MFA, cualquier recurso con costo), revisa los resultados y responde por ellos en la presentación.
