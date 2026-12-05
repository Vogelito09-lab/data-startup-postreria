# E5 · DulceDato: documento técnico final

Proyecto integrador DATA STARTUP · Cómputo en la Nube (IAD-2408) × Analítica de Datos (IAD-2403) · TecNM Campus Colima

| | |
|---|---|
| Integrantes | Jarom Cortes Pérez (Cloud Lead) · Carlos Antonio Vogel Romero (Data Lead) |
| Repositorio | https://github.com/Vogelito09-lab/data-startup-postreria · etiqueta `e5` |
| Cliente | Salomé, postrería casera en Villa de Álvarez, Colima (pedidos por WhatsApp, Instagram y Facebook) |
| Fecha | 4 de diciembre de 2026 |

Este documento basta para operar el sistema: qué hace, cómo está armado, por qué se decidió así, qué tan bien predice, cómo se protege, cuánto cuesta y cómo se levanta y se apaga. El detalle de cada etapa está en `docs/E0-propuesta.pdf` a `docs/E4-blindaje.md`.

## 1. Problema y producto

Salomé decide cada día cuánta base de pastel preparar sin ver sus números. Un día fuerte sin preparar significa pedidos rechazados (unos $500 cada uno); preparar de más un día flojo son unos $150 de insumos. DulceDato recibe sus pedidos, los limpia y le muestra en un tablero cuánto vendió, cuánto va a vender los próximos 7 a 30 días y, con dos días de anticipación, si viene un día fuerte.

## 2. Arquitectura

![](img/e3_0_arquitectura.png)

```
CSV / JSON ─► API de ingesta (ECS) ─► S3 raw/ ─► SQS ─► Lambda worker (limpieza) ─► S3 clean/ + PostgreSQL (RDS)
                                                  └─► DLQ tras 3 intentos                           │
                                     tablero (ECS) ◄── API de modelos (ECS: SARIMA + árbol) ◄───────────┘
```

Región `us-east-2` (Ohio).

| Pieza | Servicio | Código |
|---|---|---|
| Ingesta | ECS Express Mode (Fargate), HTTPS, `X-Api-Key`, límite 30/min, reglas de negocio | `services/ingesta/` |
| Cola | SQS con DLQ (`maxReceiveCount = 3`) | `infra/terraform/sqs.tf` |
| Worker | Lambda con imagen de contenedor, disparada por la cola | `services/worker/` |
| Data lake | S3 `raw/` (inmutable) y `clean/`, versionado, SSE-KMS, solo TLS | `infra/terraform/s3.tf` |
| Base de datos | RDS PostgreSQL 16, db.t4g.micro, privada, cifrada | `infra/aws/crear_infra_e2.sh` |
| Modelos | ECS Express, SARIMA y árbol de decisión, `X-Api-Key`, límite 120/min | `services/modelos/` |
| Tablero | ECS Express, Streamlit, consume la API de modelos | `services/tablero/` |
| Infraestructura | Terraform (entornos `prueba` y `prod`) | `infra/terraform/` |
| Local | `docker compose` con PostgreSQL y moto (S3 y SQS emulados) | `docker-compose.yml` |
| Orquestación (demostración) | Kubernetes en kind | `k8s/` |

## 3. Decisiones y su justificación

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| ECS Express Mode | App Runner | App Runner ya no acepta clientes nuevos; Express crea Fargate, balanceador con HTTPS y autoescalado en una llamada, y los tres servicios comparten un solo balanceador (CloudTrail registra un solo `CreateLoadBalancer` para los tres) |
| Worker en Lambda | Proceso en la EC2 | Solo corre cuando llega un archivo; a este volumen queda en la capa gratuita |
| SARIMA(0,0,0)(0,1,1)₇ | SARIMA con más parámetros, regresión, LSTM | Elegido por BIC antes de ver la prueba; en el backtesting empata o gana a todos y se explica en una línea |
| Árbol de decisión de profundidad 2 | SVM, KNN, Naive Bayes | Mejor F2 en validación y en prueba; F2 porque perder un día fuerte cuesta más que una falsa alarma |
| Decidir dos días antes | El mismo día | El cheesecake reposa una noche y el queso crema se compra un día antes |
| Llaves KMS administradas por AWS | Llave propia (CMK) | La CMK cuesta 1 USD al mes y no agrega protección con una sola cuenta |
| Parameter Store | Secrets Manager | SecureString estándar no cuesta; Secrets Manager cobra 0.40 USD por secreto al mes |
| Datos en S3 + RDS | Solo S3 | El tablero necesita consultas por fecha rápidas; S3 guarda el original para reconstruir |

## 4. Resultados de los modelos

Pronóstico de venta diaria, backtesting walk-forward con 52 orígenes semanales (noviembre de 2025 a octubre de 2026, 295 días abiertos):

| Modelo | MAE | RMSE | MASE |
|---|---|---|---|
| Ingenuo estacional | $647 | $956 | 1.000 |
| SARIMA (producción) | $498 | $682 | 0.771 |
| LSTM (32 unidades) | $507 | $705 | 0.784 |

El SARIMA se equivoca 23% menos que el ingenuo y gana 41 de 52 semanas (prueba de signos, p = 0.00002). La LSTM no es mejor (p = 0.26). La banda de 95% contiene 88% de los días reales: sirve como rango aproximado.

Clasificador de día fuerte (2 o más pasteles enteros), año de prueba: F2 = 0.74, recall 0.78, AUC 0.87; detectó 50 de 64 días fuertes con 30 falsas alarmas en 232 días normales.

Cadena de Markov del cliente: 12.5% de los clientes en riesgo vuelven a comprar al mes siguiente, 41% pasan a perdidos; a largo plazo 93% de los clientes quedan perdidos. A 1 mes la predicción coincide con lo observado (3.0% contra 2.9% de frecuentes).

Detalle: `notebooks/E3_*.ipynb`, `notebooks/E4_validacion_lstm_markov.ipynb`, `docs/resultados_e3.json`, `docs/resultados_e4.json`.

## 5. Seguridad

Resumen de E4 (`docs/E4-blindaje.md`):

- Red: solo el 443 del balanceador está abierto a internet; RDS sin IP pública; Lambda sin entrada; ningún grupo abre el 22.
- Cifrado: S3 con SSE-KMS y política que niega peticiones sin TLS; RDS, SQS y Parameter Store cifrados con KMS; HTTPS en las tres URLs.
- Secretos en Parameter Store; ninguno en el código ni en Git (gitleaks: 0 hallazgos en el historial).
- API: llave por cliente y límite de peticiones, con pruebas automatizadas.
- Auditoría: 8 hallazgos corregidos con evidencia (Trivy, IAM, red, CloudTrail, uso de la cuenta raíz).
- Ingesta: reglas de negocio que rechazan registros imposibles antes de llegar al modelo.

## 6. Costos

Precios por unidad de la AWS Price List API, la misma fuente que usa la calculadora oficial (calculator.aws), región us-east-2, consultados el 4 de diciembre de 2026 con `scripts/costos_e5.py`; 730 horas al mes, sin créditos ni capa gratuita de 12 meses (es lo que pagaría la startup). Tipo de cambio supuesto: 18.5 pesos por dólar. Resultado completo en `docs/costos_e5.json`.

| Concepto (USD al mes) | 1 negocio | 10 negocios | 100 negocios |
|---|---|---|---|
| ECS Fargate (ingesta, modelos, tablero) | 45.05 | 81.09 | 162.18 |
| Balanceador (uno compartido) | 22.27 | 22.27 | 33.95 |
| IPv4 públicas del balanceador (3) | 10.95 | 10.95 | 10.95 |
| RDS PostgreSQL | 13.98 (t4g.micro) | 25.66 (t4g.small) | 53.20 (t4g.medium, 50 GB) |
| S3, CloudWatch Logs, ECR | 0.72 | 2.81 | 16.12 |
| Lambda, SQS, Parameter Store | 0.00 | 0.00 | 0.00 |
| **Total** | **92.97** | **142.78** | **276.40** |
| Total en pesos | $1,720 | $2,641 | $5,113 |
| **Costo por negocio** | **$1,720** | **$264** | **$51** |
| Precio propuesto | $399 | $399 | $399 |
| **Margen bruto** | **−331%** | **34%** | **87%** |

Supuestos de carga: con 1 negocio, una tarea por servicio; con 10, dos tareas de modelos y de tablero y RDS small; con 100, cuatro tareas de modelos y de tablero, dos de ingesta, RDS medium y más bitácoras. Un negocio como Salomé sube alrededor de 1 MB al mes, así que S3, SQS y Lambda casi no pesan; el costo es casi todo fijo (balanceador, tareas encendidas, base de datos).

Verificación con la calculadora oficial (calculator.aws, 4 de diciembre de 2026): el escenario de 1 negocio, capturado servicio por servicio con la misma configuración, da **92.95 USD al mes** (Fargate 9.01 + 36.04, RDS 13.98, balanceador 22.27, IPv4 10.95, ECR 0.20, CloudWatch 0.50). El script da 92.97; los 2 centavos de diferencia son S3, que no se agregó en la calculadora. Como cada línea coincide al centavo, los escenarios de 10 y 100 negocios usan los mismos precios.

![Evidencia: Calculadora oficial de AWS con el total mensual del escenario de 1 negocio](img/evidencia/e5_calculadora_total.jpg)

![Evidencia: Calculadora oficial de AWS con el costo de cada servicio](img/evidencia/e5_calculadora_servicios.jpg)

Precio: $399 al mes es menos de lo que Salomé pierde con un solo sábado fuerte sin preparar (dos o tres pedidos rechazados). Con la arquitectura de un negocio el punto de equilibrio está en 5 clientes (5 × $399 = $1,995 contra $1,720). Con 10 clientes el margen es de 34% y con 100 de 87%, porque el balanceador y la base se reparten.

Cómo bajarlo si se necesita: Fargate Spot para el tablero (hasta 70% menos), apagar las tareas fuera del horario del negocio, o un plan de pago anual.

## 7. Cómo operar el sistema

Requisitos: Docker Desktop, Python 3.12 o 3.13, Terraform 1.x, AWS CLI v2 con un usuario de IAM (nunca la raíz) y `aws login --profile salome --region us-east-2`.

| Tarea | Comando |
|---|---|
| Todo en local | `docker compose up --build` (tablero en `localhost:8501`, ingesta en `localhost:8000/docs`, modelos en `localhost:8100/docs`) |
| Pruebas | `python -m pytest tests/` (62 pasan; la de Lambda pide `TEST_DATABASE_URL`) |
| Infraestructura base | `terraform -chdir=infra/terraform workspace select prod` y `terraform -chdir=infra/terraform apply -var-file=prod.tfvars` |
| Secretos (una vez) | `aws ssm put-parameter --type SecureString --name /salome/<servicio>/DATABASE_URL --value ...` y `/salome/ingesta/TOKEN` |
| Imágenes | `bash infra/aws/subir_imagenes.sh <versión>` |
| Servicios en ECS | `python infra/aws/desplegar_ecs.py --version <versión>` |
| Cargar pedidos | `POST /pedidos/csv` en la API de ingesta con `X-Api-Key` y el CSV; `GET /cargas/{id}` dice si ya se procesó |
| Reentrenar | `python scripts/entrenar_e3.py` y redesplegar la imagen de modelos |
| Revisar seguridad | Trivy sobre cada imagen y gitleaks sobre el repositorio (comandos en `docs/E4-blindaje.md`) |
| Apagar | Sección 8 |

Si la ingesta responde 422, el cuerpo dice qué renglones son imposibles; si un archivo falla 3 veces en la Lambda queda en la DLQ `salome-pedidos-dlq` para revisarlo.

## 8. Apagado responsable

El 4 de diciembre de 2026, después de la evaluación, se borró toda la infraestructura de AWS. El equipo decidió no seguir operando con esta cuenta.

| Paso | Resultado |
|---|---|
| Vaciar el bucket (9 versiones de objetos) y los repositorios de ECR | Necesario porque en `prod` Terraform no fuerza el borrado de datos |
| `terraform destroy -var-file=prod.tfvars` (workspace `prod`) | Primera pasada: 46 recursos destruidos; los repositorios con capas internas y el grupo de seguridad de la Lambda esperaron a que AWS liberara sus interfaces de red. Segunda pasada: los 4 restantes. `terraform state list` queda en 0 |
| `aws rds delete-db-instance --skip-final-snapshot` | RDS `salome-db` borrada, sin snapshots |
| `aws ec2 terminate-instances` | EC2 de E1/E2 terminada, sin volúmenes EBS |
| Parameter Store y grupos de seguridad creados a mano | 4 parámetros bajo `/salome/` y los grupos `tablero-salome-sg` y `salome-rds` borrados |

Inventario final: sin RDS, EC2, volúmenes, buckets, Lambda, colas, repositorios, balanceadores, servicios de ECS, IP elásticas ni snapshots; solo queda el grupo de seguridad `default` de la VPC, que viene con la cuenta y no cobra. Evidencia completa: `docs/evidencia/e5/terraform_destroy.txt` y `docs/evidencia/e5/rds_ec2_borrado.txt`. Todo se vuelve a crear con los comandos de la sección 7.

## 9. Lecciones aprendidas

- El modelo más simple ganó. Con poco más de un pedido al día, lo único predecible es el día de la semana; la LSTM no encontró nada más. Medir contra el ingenuo antes de complicar el modelo nos ahorró semanas.
- La validación honesta cambia la historia: la banda de 95% cubría solo 88% de los días, y lo reportamos en lugar de esconderlo.
- La seguridad se encuentra revisando, no suponiendo. Trivy encontró 60 vulnerabilidades altas en imágenes que creíamos limpias, y CloudTrail mostró que la cuenta raíz se había usado.
- En la nube el costo es casi todo fijo: un negocio solo no paga la infraestructura, cinco sí. El modelo de negocio depende de sumar clientes, no de bajar la nube.
- Infraestructura como código desde el principio: lo que se creó a mano en E1 y E2 tuvo que importarse a Terraform en E3.
- Apagar entre revisiones fue lo que mantuvo el gasto en cero con los créditos del Plan gratuito.

## 10. Siguiente paso

Conectar WhatsApp Business directo a la ingesta para que Salomé no tenga que exportar nada, sumar cinco negocios piloto en Colima para llegar al punto de equilibrio y dar una llave KMS por cliente cuando haya más de uno.

## 11. Declaración de uso de IA

| Entregable | Uso de IA |
|---|---|
| Código de E4 y E5 (API, pruebas, Dockerfiles, Terraform, scripts de costos y figuras) | Escrito por Claude (Anthropic) |
| Notebook E4, auditoría y cálculo de costos | Ejecutados por Claude; los números son la salida real de las herramientas y de la API de precios de AWS |
| Este documento, E4 y el guion del pitch y del video | Redactados por Claude |

El equipo da las instrucciones, inicia sesión y autoriza cada acción en AWS, revisa los resultados y presenta el proyecto.
