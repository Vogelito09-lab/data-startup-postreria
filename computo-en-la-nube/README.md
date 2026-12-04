# Cómputo en la Nube (IAD-2408) · Guía de revisión

Proyecto integrador **DATA STARTUP · DulceDato**, la plataforma que le dice a la postrería Salomé cuánto hornear cada día.
Equipo: Jarom Cortes Pérez (Cloud Lead) · Carlos Antonio Vogel Romero (Data Lead).

Esta página reúne en un solo lugar todo lo que corresponde a Cómputo en la Nube. El código vive en las carpetas de la raíz del repositorio; aquí están los enlaces directos a cada pieza.

## 1. Entregables

| Entrega | Documento | Versión entregada |
|---|---|---|
| E0 · Propuesta | [E0-propuesta.pdf](../docs/E0-propuesta.pdf) | etiqueta [`e0`](https://github.com/Vogelito09-lab/data-startup-postreria/tree/e0) |
| E1 · Dashboard empresarial | [E1-dashboard.pdf](../docs/E1-dashboard.pdf) | etiqueta [`e1`](https://github.com/Vogelito09-lab/data-startup-postreria/tree/e1) |
| E2 · Cimientos en la nube | [E2-cimientos.pdf](../docs/E2-cimientos.pdf) | etiqueta [`e2`](https://github.com/Vogelito09-lab/data-startup-postreria/tree/e2) |
| E3 · Inteligencia en producción | [E3-produccion.pdf](../docs/E3-produccion.pdf) | etiqueta [`e3`](https://github.com/Vogelito09-lab/data-startup-postreria/tree/e3) |
| E4 · Blindaje | [E4-blindaje.pdf](../docs/E4-blindaje.pdf) | etiqueta [`e4`](https://github.com/Vogelito09-lab/data-startup-postreria/tree/e4) |
| E5 · Documento técnico final | [E5-documento-final.pdf](../docs/E5-documento-final.pdf) · [guion del pitch y del video](../docs/E5-pitch-y-video.md) | etiqueta [`e5`](https://github.com/Vogelito09-lab/data-startup-postreria/tree/e5) |
| Speech del proyecto | [Diapositivas](speech/DulceDato_presentacion.pdf) | esta carpeta |

Cada PDF incluye sus capturas; las imágenes originales están en [docs/img/evidencia/](../docs/img/evidencia/).

## 2. Cómo funciona (arquitectura)

![Arquitectura E3](../docs/img/e3_0_arquitectura.png)

```
CSV de pedidos ─► API de ingesta (ECS) ─► S3 raw/ ─► cola SQS ─► Lambda (limpieza) ─► S3 clean/ + PostgreSQL (RDS)
                                                        └─► cola de errores tras 3 intentos          │
                                   tablero (ECS) ◄── API de modelos (ECS: SARIMA + árbol de decisión) ◄┘
```

Región `us-east-2` (Ohio). Infraestructura con Terraform; servicios en contenedores Docker sobre Amazon ECS Express Mode.

## 3. Dónde está cada requisito

### E1 · Almacenamiento y tablero en la nube (tema 2.4)

| Requisito | Dónde verlo |
|---|---|
| Data lake con zonas `raw/` y `clean/` | [E1, sección 7](../docs/E1-dashboard.pdf) · captura `e1_bucket.png` |
| Tablero que lee de `clean/` en la nube | [services/tablero/fuente.py](../services/tablero/fuente.py) · [app.py](../services/tablero/app.py) |
| Credenciales fuera del código | [.gitignore](../.gitignore) · el servidor usa un rol de IAM, sin llaves |
| Mínimo privilegio | [infra/iam/politica-tablero.json](../infra/iam/politica-tablero.json) |
| Acceso seguro y alerta de presupuesto | capturas `e0_raiz_mfa.png`, `e0_identity_center.png`, `e0_budgets.png` |

### E2 · Cimientos (temas 2.1 a 2.5)

| Requisito | Dónde verlo |
|---|---|
| Diagrama de arquitectura | [docs/arquitectura_e2.dot](../docs/arquitectura_e2.dot) · [imagen](../docs/img/e2_0_arquitectura.png) |
| Base de datos con esquema | [infra/sql/esquema.sql](../infra/sql/esquema.sql) · [usuarios.sql](../infra/sql/usuarios.sql) |
| Microservicio de ingesta con OpenAPI | [services/ingesta/app.py](../services/ingesta/app.py) · [openapi-ingesta.json](../docs/openapi-ingesta.json) |
| Cola, worker, reintentos y cola de errores | [services/worker/worker.py](../services/worker/worker.py) · [infra/aws/crear_infra_e2.sh](../infra/aws/crear_infra_e2.sh) |
| Rol de servicio de mínimo privilegio | [infra/iam/](../infra/iam/) · [probar_privilegios.sh](../infra/aws/probar_privilegios.sh) (16 de 16) |
| Limpieza automatizada con pruebas | [services/worker/limpieza.py](../services/worker/limpieza.py) · [tests/test_limpieza.py](../tests/test_limpieza.py) |
| Flujo de punta a punta | [tests/demo_punta_a_punta.sh](../tests/demo_punta_a_punta.sh) · captura `e2_demo_ec2.png` |
| Instalación en la EC2 | [infra/ec2/](../infra/ec2/) (Session Manager y systemd) |

### E3 · Producción (temas 3.1 a 3.6)

| Requisito | Dónde verlo |
|---|---|
| Contenedores (un Dockerfile por servicio, multi-stage) | [ingesta](../services/ingesta/Dockerfile) · [modelos](../services/modelos/Dockerfile) · [tablero](../services/tablero/Dockerfile) · [worker](../services/worker/Dockerfile) |
| Todo con un comando | [docker-compose.yml](../docker-compose.yml) (7 servicios) · captura `e3_compose.png` |
| Despliegue administrado con URL pública | [infra/aws/desplegar_ecs.py](../infra/aws/desplegar_ecs.py) · [subir_imagenes.sh](../infra/aws/subir_imagenes.sh) · captura `e3_ecs.png` |
| Orquestación con Kubernetes y HPA | [k8s/](../k8s/) · captura `e3_hpa.png` (de 1 a 5 réplicas) |
| Serverless | [services/worker/lambda_handler.py](../services/worker/lambda_handler.py) · [Dockerfile.lambda](../services/worker/Dockerfile.lambda) · captura `e3_lambda_logs.png` |
| Autoescalado y prueba de carga | [tests/locustfile.py](../tests/locustfile.py) · resultados en [docs/carga/](../docs/carga/) · captura `e3_locust_ecs.png` |
| Infraestructura como código | [infra/terraform/](../infra/terraform/) · captura `e3_terraform.png` (44 recursos destruidos y recreados) |
| Cómputo para entrenar y modelos versionados | [scripts/entrenar_e3.py](../scripts/entrenar_e3.py) · [models/registro.json](../models/registro.json) |
| API de modelos | [services/modelos/app.py](../services/modelos/app.py) · [openapi-modelos.json](../docs/openapi-modelos.json) |

### E4 · Blindaje (temas 4.1 a 4.4)

| Requisito | Dónde verlo |
|---|---|
| Responsabilidad compartida, red y cortafuegos | [E4, secciones 1 y 2](../docs/E4-blindaje.pdf) |
| Cifrado con KMS, solo TLS y secretos | [infra/terraform/s3.tf](../infra/terraform/s3.tf) · [prueba de TLS](../docs/evidencia/e4/s3_tls_prueba.txt) · captura `e4_s3_kms.jpg` |
| Protección del API (llave y límite de peticiones) | [services/modelos/app.py](../services/modelos/app.py) · [services/ingesta/app.py](../services/ingesta/app.py) · [pruebas](../tests/) |
| Auditoría: 8 hallazgos con antes y después | [E4, sección 5](../docs/E4-blindaje.pdf) · [docs/evidencia/e4/](../docs/evidencia/e4/) · captura `e4_cloudtrail.jpg` |
| Matriz de riesgos (11 riesgos, incluidos los de IA) | [E4, sección 6](../docs/E4-blindaje.pdf) · [figura](../docs/img/e4_riesgos.png) |
| Backtesting, LSTM, Markov y validación de la ingesta | [notebooks/E4_validacion_lstm_markov.ipynb](../notebooks/E4_validacion_lstm_markov.ipynb) |

### E5 · Demo Day

| Requisito | Dónde verlo |
|---|---|
| Costos para 1, 10 y 100 negocios, precio y margen | [E5, sección 6](../docs/E5-documento-final.pdf) · [scripts/costos_e5.py](../scripts/costos_e5.py) · [docs/costos_e5.json](../docs/costos_e5.json) |
| Documento técnico final | [docs/E5-documento-final.pdf](../docs/E5-documento-final.pdf) |
| Pitch y video | [docs/E5-pitch-y-video.md](../docs/E5-pitch-y-video.md) |
| Apagado responsable (`terraform destroy`) | [docs/evidencia/e5/](../docs/evidencia/e5/) |

## 4. Resultados

| Indicador | Resultado |
|---|---|
| Error del pronóstico contra copiar la semana pasada | 23% menor |
| Días fuertes avisados con dos días de anticipación | 50 de 64 (árbol v1 desplegado en E3; el árbol optimizado de Análisis de Datos, con otras variables, acierta 49 de 64) |
| Del archivo subido al tablero actualizado | menos de 2 minutos (40 s de la Lambda en frío más hasta 60 s de caché del tablero) |
| Autoescalado en Kubernetes con 50 usuarios | de 1 a 5 réplicas |
| Infraestructura recreada con Terraform | 44 recursos |
| Backtesting de 52 semanas contra el modelo ingenuo | SARIMA gana 41; la LSTM no lo mejora |
| Hallazgos de seguridad corregidos | 8 |
| Costo por negocio con 100 clientes | $51 al mes (precio propuesto $399) |
| Pruebas automáticas | 62 pasan, 1 requiere PostgreSQL de prueba |

## 5. Cómo correrlo

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests/          # pruebas
docker compose up --build           # todo el sistema en local: tablero en localhost:8501
bash k8s/levantar_kind.sh           # Kubernetes local con autoescalado
```

Para desplegar en AWS, el paso a paso está en el [README principal](../README.md#desplegar-en-aws-e3). El 4 de diciembre de 2026 se borró toda la infraestructura de AWS (apagado responsable de E5); se vuelve a crear con esos pasos.
