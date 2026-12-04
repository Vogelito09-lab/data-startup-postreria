"""API de ingesta de pedidos de Salomé (FastAPI).

Recibe pedidos como CSV o como JSON, los guarda tal cual en raw/ y publica un mensaje
en la cola. Responde 202 en cuanto el archivo quedó guardado: la limpieza la hace el
worker después, así Salomé no se queda esperando.

Documentación interactiva (OpenAPI): http://<servidor>:8000/docs

Variables de entorno: BUCKET, QUEUE_URL, DATABASE_URL, AWS_REGION,
AWS_PROFILE=ingesta en el servidor, AWS_ENDPOINT_URL solo en pruebas locales.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import time
import uuid
from datetime import date, datetime, timezone
from typing import Literal

import boto3
import psycopg2
from botocore.exceptions import BotoCoreError, ClientError
import hmac

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

log = logging.getLogger("ingesta")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

COLUMNAS = ["pedido_id", "cliente_id", "fecha_pedido", "hora_pedido", "fecha_entrega", "producto",
            "categoria", "unidades", "precio_unitario", "total", "canal", "entrega", "metodo_pago"]
MAX_BYTES = int(os.getenv("MAX_BYTES", str(5 * 1024 * 1024)))
MAX_RENGLONES = int(os.getenv("MAX_RENGLONES", "50000"))
TOPE_TEXTO = 120

TOKEN = os.getenv("INGESTA_TOKEN", "")
LIMITE_POR_MINUTO = int(os.getenv("LIMITE_POR_MINUTO", "30"))
_ventanas: dict[str, list[float]] = {}


def limitar(request: Request, x_api_key: str | None = Header(default=None, include_in_schema=False)):
    """Máximo LIMITE_POR_MINUTO peticiones por cliente (su llave, o su IP si no trae llave).
    shortcut: el conteo vive en la memoria de cada copia; con varias tareas el límite real es
    LIMITE × copias. Si crece, moverlo a un contador compartido (por ejemplo, Redis o el WAF)."""
    cliente = x_api_key or (request.client.host if request.client else "anonimo")
    ahora = time.monotonic()
    recientes = [t for t in _ventanas.get(cliente, []) if ahora - t < 60]
    if len(recientes) >= LIMITE_POR_MINUTO:
        raise HTTPException(429, "Demasiadas peticiones; espera un minuto.", headers={"Retry-After": "60"})
    _ventanas[cliente] = recientes + [ahora]


def autorizar(x_api_key: str | None = Header(default=None, description="Llave de la ingesta (obligatoria en la nube)")):
    """Con la API publicada en internet (ECS), solo quien tenga la llave puede subir pedidos.
    En local, sin INGESTA_TOKEN definido, la revisión se omite."""
    if TOKEN and not (x_api_key and hmac.compare_digest(x_api_key, TOKEN)):
        raise HTTPException(401, "Falta la llave o no es válida (encabezado X-Api-Key).")


app = FastAPI(
    title="Salomé · API de ingesta",
    version="2.0.0",
    description=("Recibe los pedidos de Salomé (CSV o JSON), los guarda sin tocar en `raw/` del data lake "
                 "y avisa al worker por la cola SQS. La limpieza ocurre de forma asíncrona; el estado de cada "
                 "carga se consulta en `GET /cargas/{carga_id}`."),
)


class LineaPedido(BaseModel):
    """Un renglón tal como Salomé lo captura. Se aceptan textos porque raw/ guarda los datos como llegan;
    el worker se encarga de corregirlos."""
    pedido_id: int = Field(gt=0, examples=[8001])
    cliente_id: str = Field(min_length=1, max_length=20, pattern=r"^C\d{3,6}$", examples=["C0042"])
    fecha_pedido: str = Field(max_length=20, examples=["2026-11-03"])
    hora_pedido: str | None = Field(default=None, max_length=8, examples=["20:41"])
    fecha_entrega: str = Field(max_length=20, examples=["2026-11-05"])
    producto: str = Field(min_length=2, max_length=TOPE_TEXTO, examples=["Cheesecake frutos rojos entero"])
    categoria: str = Field(max_length=TOPE_TEXTO, examples=["Pasteles enteros"])
    unidades: str | int = Field(examples=[1])
    precio_unitario: float | None = Field(default=None, ge=0, le=20000, examples=[590])
    total: float | None = Field(default=None, ge=0, le=100000, examples=[590])
    canal: str = Field(max_length=20, examples=["WhatsApp"])
    entrega: str = Field(max_length=20, examples=["Domicilio"])
    metodo_pago: str = Field(max_length=20, examples=["Transferencia"])


class CargaAceptada(BaseModel):
    carga_id: str
    estado: Literal["recibida"]
    s3_key: str
    renglones: int
    mensaje: str


class EstadoCarga(BaseModel):
    carga_id: str
    estado: str
    recibida_en: datetime
    procesada_en: datetime | None
    registros_crudos: int | None
    registros_limpios: int | None
    intentos: int
    reporte: dict | None
    error: str | None


def _s3():
    return boto3.client("s3")


def _sqs():
    return boto3.client("sqs")


def _db():
    return psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=5)


# Reglas de negocio de la ingesta (E4). Solo rechazan lo imposible: los errores de captura que el
# worker sabe corregir (unidades en texto, un cero de más, signo negativo, fechas al revés o en
# DD/MM/AAAA) sí pasan. Así un archivo envenenado no llega al modelo y el historial real entra completo.
CLIENTE = re.compile(r"^C\d{3,6}$")
PALABRAS_UNIDAD = {"uno", "un", "una", "dos", "tres", "cuatro", "cinco", "seis"}
MAX_UNIDADES, MAX_PRECIO, MAX_TOTAL, MAX_DIAS_ANTICIPO = 100, 20000, 100000, 366


def _fecha(texto: str) -> date | None:
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto.strip(), formato).date()
        except ValueError:
            pass
    return None


def _numero(texto: str, tope: float) -> str | None:
    """None si el valor es aceptable (vacío o número entre -tope y tope); si no, el motivo."""
    if not texto.strip():
        return None
    try:
        v = float(texto)
    except ValueError:
        return "no es número"
    return None if abs(v) <= tope else f"fuera de rango (máximo {tope:,.0f})"


def regla_negocio(r: dict) -> str | None:
    """Motivo por el que un renglón es imposible, o None si puede pasar."""
    if not CLIENTE.match(r["cliente_id"].strip()):
        return "cliente_id debe ser un código como C0042 (sin nombres ni teléfonos)"
    hoy = date.today()
    fechas = {}
    for col in ("fecha_pedido", "fecha_entrega"):
        f = _fecha(r[col])
        if f is None:
            return f"{col} no es una fecha AAAA-MM-DD ni DD/MM/AAAA"
        if not date(2020, 1, 1) <= f <= date(hoy.year + 1, 12, 31):
            return f"{col} fuera del periodo del negocio (2020 a {hoy.year + 1})"
        fechas[col] = f
    if abs((fechas["fecha_entrega"] - fechas["fecha_pedido"]).days) > MAX_DIAS_ANTICIPO:
        return "más de un año entre pedido y entrega"
    u = r["unidades"].strip().lower()
    u = u.split()[0] if u else u
    if u not in PALABRAS_UNIDAD and (motivo := _numero(u, MAX_UNIDADES)):
        return f"unidades {motivo}"
    for col, tope in (("precio_unitario", MAX_PRECIO), ("total", MAX_TOTAL)):
        if motivo := _numero(r[col], tope):
            return f"{col} {motivo}"
        if r[col].strip() and float(r[col]) < 0:
            return f"{col} negativo"
    return None


def _validar_csv(contenido: bytes) -> int:
    if len(contenido) == 0:
        raise HTTPException(400, "El archivo está vacío.")
    if len(contenido) > MAX_BYTES:
        raise HTTPException(413, f"El archivo pesa más de {MAX_BYTES // 1024 // 1024} MB.")
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "El archivo debe estar en UTF-8 (en Excel: Guardar como > CSV UTF-8).")
    lector = csv.reader(io.StringIO(texto))
    try:
        encabezado = [c.strip() for c in next(lector)]
    except StopIteration:
        raise HTTPException(400, "El archivo no tiene encabezado.")
    faltan = [c for c in COLUMNAS if c not in encabezado]
    if faltan:
        raise HTTPException(422, {"error": "Faltan columnas", "faltan": faltan, "esperadas": COLUMNAS})
    pos = encabezado.index("pedido_id")
    n = 0
    rechazados = []
    for i, fila in enumerate(lector, start=2):
        if not any(c.strip() for c in fila):
            continue
        if len(fila) != len(encabezado):
            raise HTTPException(422, f"El renglón {i} tiene {len(fila)} columnas y el encabezado {len(encabezado)}.")
        if not fila[pos].strip().isdigit():
            raise HTTPException(422, f"El renglón {i} no tiene un pedido_id numérico.")
        if any(len(c) > TOPE_TEXTO for c in fila):
            raise HTTPException(422, f"El renglón {i} tiene un valor de más de {TOPE_TEXTO} caracteres.")
        if motivo := regla_negocio(dict(zip(encabezado, fila))):
            rechazados.append({"renglon": i, "motivo": motivo})
        n += 1
        if n > MAX_RENGLONES:
            raise HTTPException(413, f"Máximo {MAX_RENGLONES} renglones por carga.")
    if n == 0:
        raise HTTPException(400, "El archivo no trae renglones.")
    if rechazados:  # se rechaza la carga completa: un archivo a medias no debe llegar al modelo
        raise HTTPException(422, {"error": "Renglones imposibles", "total": len(rechazados), "primeros": rechazados[:20]})
    return n


def _registrar(contenido: bytes, renglones: int, origen: str) -> CargaAceptada:
    bucket, cola = os.environ["BUCKET"], os.environ["QUEUE_URL"]
    carga_id = str(uuid.uuid4())
    ahora = datetime.now(timezone.utc)
    key = f"raw/pedidos/fecha_carga={ahora:%Y-%m-%d}/{carga_id}.csv"

    try:  # 1) el archivo crudo, inmutable
        _s3().put_object(Bucket=bucket, Key=key, Body=contenido, ContentType="text/csv",
                         Metadata={"carga_id": carga_id, "origen": origen})
    except (ClientError, BotoCoreError) as e:
        log.exception("no se pudo guardar en S3")
        raise HTTPException(503, "No se pudo guardar el archivo; intenta de nuevo en un momento.") from e

    try:  # 2) registro de la carga para poder consultar su estado
        with _db() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO cargas (carga_id, s3_key, origen, recibida_en, estado) VALUES (%s,%s,%s,%s,'recibida')",
                        (carga_id, key, origen, ahora))
        conn.close()
    except psycopg2.Error:
        log.exception("no se pudo registrar la carga en la base; el worker la registrará igual")

    try:  # 3) aviso al worker
        _sqs().send_message(QueueUrl=cola, MessageBody=json.dumps(
            {"carga_id": carga_id, "bucket": bucket, "key": key, "recibida_en": ahora.isoformat(), "renglones": renglones}))
    except (ClientError, BotoCoreError) as e:
        log.exception("el archivo quedó en raw/ pero no se pudo avisar a la cola")
        raise HTTPException(503, f"El archivo quedó guardado ({key}) pero no se pudo encolar; vuelve a enviarlo.") from e

    return CargaAceptada(carga_id=carga_id, estado="recibida", s3_key=key, renglones=renglones,
                         mensaje="Recibido. Consulta GET /cargas/{carga_id}; normalmente queda listo en segundos.")


@app.get("/salud", summary="Revisa que la API esté viva")
def salud():
    return {"estado": "ok", "hora": datetime.now(timezone.utc).isoformat()}


@app.post("/pedidos/csv", status_code=status.HTTP_202_ACCEPTED, response_model=CargaAceptada,
          summary="Sube un CSV de pedidos",
          responses={401: {"description": "Falta la llave X-Api-Key"}, 400: {"description": "Archivo vacío o mal codificado"}, 413: {"description": "Archivo demasiado grande"},
                     422: {"description": "Faltan columnas o hay renglones mal formados"}, 503: {"description": "Falla temporal de la nube"},
                     429: {"description": "Más peticiones por minuto de las permitidas"}})
async def subir_csv(archivo: UploadFile = File(..., description="CSV con las 13 columnas del diccionario de datos"),
                    _: None = Depends(autorizar), __: None = Depends(limitar)):
    contenido = await archivo.read(MAX_BYTES + 1)
    n = _validar_csv(contenido)
    return _registrar(contenido, n, "csv")


@app.post("/pedidos", status_code=status.HTTP_202_ACCEPTED, response_model=CargaAceptada,
          summary="Envía pedidos como JSON", responses={422: {"description": "Algún campo no pasa la validación"}})
def subir_json(lineas: list[LineaPedido], _: None = Depends(autorizar), __: None = Depends(limitar)):
    if not lineas:
        raise HTTPException(400, "La lista de pedidos está vacía.")
    if len(lineas) > MAX_RENGLONES:
        raise HTTPException(413, f"Máximo {MAX_RENGLONES} renglones por carga.")
    rechazados = [{"renglon": i, "motivo": m} for i, l in enumerate(lineas, start=1)
                  if (m := regla_negocio({k: "" if v is None else str(v) for k, v in l.model_dump().items()}))]
    if rechazados:
        raise HTTPException(422, {"error": "Renglones imposibles", "total": len(rechazados), "primeros": rechazados[:20]})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS)
    w.writeheader()
    for l in lineas:
        w.writerow(l.model_dump())
    return _registrar(buf.getvalue().encode("utf-8"), len(lineas), "json")


@app.get("/cargas/{carga_id}", response_model=EstadoCarga, summary="Estado de una carga",
         responses={404: {"description": "No existe esa carga"}})
def estado(carga_id: uuid.UUID, _: None = Depends(autorizar), __: None = Depends(limitar)):
    with _db() as conn, conn.cursor() as cur:
        cur.execute("""SELECT carga_id::text, estado, recibida_en, procesada_en, registros_crudos, registros_limpios,
                              intentos, reporte, error FROM cargas WHERE carga_id = %s""", (str(carga_id),))
        fila = cur.fetchone()
    conn.close()
    if not fila:
        raise HTTPException(404, "No existe esa carga.")
    campos = ["carga_id", "estado", "recibida_en", "procesada_en", "registros_crudos", "registros_limpios",
              "intentos", "reporte", "error"]
    return EstadoCarga(**dict(zip(campos, fila)))
