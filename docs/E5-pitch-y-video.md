# E5 · Guion del pitch (7 min) y del video (2 min)

Proyecto integrador DATA STARTUP · DulceDato · Jarom Cortes Pérez y Carlos Antonio Vogel Romero

## Pitch de 7 minutos

| Min. | Quién | Bloque | Qué se dice / se muestra |
|---|---|---|---|
| 0:00 | Carlos | Problema y cliente | Salomé hornea por intuición. Un sábado fuerte sin base preparada son pedidos rechazados (unos $500 cada uno); un martes con base de más son $150 de insumos tirados. Toma sus pedidos por WhatsApp e Instagram y no tiene a la mano cuánto vende por día. |
| 1:00 | Jarom | Demo en vivo | Se sube un CSV con la semana nueva a la API de ingesta (`/docs`, `X-Api-Key`). En segundos la Lambda limpia, carga a PostgreSQL y el tablero muestra el pronóstico de 7 días actualizado y el aviso de día fuerte. Se sube también un CSV con un pedido de 10,000 pasteles: la ingesta lo rechaza con 422. |
| 3:00 | Jarom | Arquitectura | Diagrama: ingesta, modelos y tablero en ECS Express con HTTPS; S3 `raw/` y `clean/`; SQS y Lambda; RDS privada. Todo con Terraform; se crea y se destruye con un comando. |
| 4:00 | Carlos | Modelo y su precisión | SARIMA semanal: en 52 semanas de backtesting se equivoca 23% menos que "lo mismo que la semana pasada" y gana 41 de 52 semanas. Una LSTM empata, así que nos quedamos con el modelo simple. El árbol de decisión avisa con dos días de anticipación y detecta 50 de 64 días fuertes. Cadena de Markov: 12.5% de los clientes en riesgo regresan solos; ahí conviene una promoción. |
| 5:00 | Jarom | Seguridad | Solo 443 abierto, base privada, cifrado con KMS y TLS obligatorio, llave y límite por cliente, 8 hallazgos de auditoría corregidos con Trivy y gitleaks. |
| 5:45 | Carlos | Costos y precio | Tabla de 1, 10 y 100 negocios: costo por cliente, precio de $399 al mes y margen (sección de costos del documento final). |
| 6:30 | Ambos | Siguiente paso | Conectar los pedidos de WhatsApp Business directo a la ingesta, sumar 5 negocios piloto en Colima y una llave KMS por cliente. |

Plan B si falla internet o AWS: `docker compose up` en la laptop levanta los siete servicios con los mismos datos; la demo se repite en `localhost`.

Preguntas cruzadas: los dos dominan todo. Carlos responde lo de Terraform y seguridad al menos una vez; Jarom responde lo de SARIMA y Markov al menos una vez.

## Video de 2 minutos (portafolio y LinkedIn)

| Seg. | Imagen | Voz |
|---|---|---|
| 0–15 | Vitrina de la postrería y el tablero en la laptop | "Una postrería pequeña pierde ventas por no saber cuánto hornear. Hicimos DulceDato para resolverlo." |
| 15–45 | Grabación de pantalla: se sube el CSV, el tablero se actualiza | "La dueña sube sus pedidos y en segundos ve cuánto va a vender la próxima semana y si viene un día fuerte." |
| 45–75 | Diagrama de arquitectura animado por bloques | "Corre en AWS con contenedores en ECS, una Lambda que limpia los datos y una base PostgreSQL privada, todo con Terraform." |
| 75–100 | Gráfica de backtesting y matriz de riesgos | "Validamos el modelo semana por semana: se equivoca 23% menos que la intuición, y blindamos el sistema contra ataques y datos envenenados." |
| 100–120 | Los dos frente a cámara y la URL del repositorio | "Somos Jarom y Carlos, del TecNM Campus Colima. El código está en GitHub." |

Se graba con la grabación de pantalla de Windows (Win + Alt + R) y el celular para las tomas de la tienda.
