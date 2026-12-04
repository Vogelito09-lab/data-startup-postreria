"""Costo mensual de DulceDato para 1, 10 y 100 negocios clientes (E5).

    python scripts/costos_e5.py   # precios en vivo de la API de precios de AWS; requiere sesión (AWS_PROFILE=salome)

Los precios por unidad salen de la AWS Price List API (la misma fuente que usa la calculadora
oficial, calculator.aws) para us-east-2. Quedan en docs/costos_e5.json junto con los supuestos.
"""
import json
import os
from pathlib import Path

import boto3

RAIZ = Path(__file__).resolve().parents[1]
HORAS = 730  # horas por mes que usa la calculadora de AWS
TIPO_CAMBIO = float(os.getenv("TIPO_CAMBIO", "18.5"))  # pesos por dólar, supuesto
UBICACION = "US East (Ohio)"

pricing = boto3.client("pricing", region_name="us-east-1")  # credenciales del entorno o de AWS_PROFILE


def precio(servicio, **filtros):
    """Precio OnDemand en USD por unidad del primer producto que cumple los filtros."""
    f = [{"Type": "TERM_MATCH", "Field": k, "Value": v} for k, v in filtros.items()]
    for p in pricing.get_products(ServiceCode=servicio, Filters=f, MaxResults=20)["PriceList"]:
        for termino in json.loads(p)["terms"].get("OnDemand", {}).values():
            for d in termino["priceDimensions"].values():
                usd = float(d["pricePerUnit"]["USD"])
                if usd > 0:
                    return usd
    raise LookupError(f"sin precio para {servicio} {filtros}")


P = {
    "fargate_vcpu_h": precio("AmazonECS", usagetype="USE2-Fargate-vCPU-Hours:perCPU"),
    "fargate_gb_h": precio("AmazonECS", usagetype="USE2-Fargate-GB-Hours"),
    "alb_h": precio("AmazonEC2", usagetype="USE2-LoadBalancerUsage", productFamily="Load Balancer-Application"),
    "alb_lcu_h": precio("AmazonEC2", usagetype="USE2-LCUUsage", productFamily="Load Balancer-Application"),
    "ipv4_h": precio("AmazonVPC", usagetype="USE2-PublicIPv4:InUseAddress"),
    "s3_gb_mes": precio("AmazonS3", usagetype="USE2-TimedStorage-ByteHrs"),
    "logs_gb": precio("AmazonCloudWatch", usagetype="USE2-DataProcessing-Bytes"),
    "ecr_gb_mes": precio("AmazonECR", usagetype="USE2-TimedStorage-ByteHrs"),
    "rds_gp2_gb_mes": precio("AmazonRDS", usagetype="USE2-RDS:GP2-Storage"),
}
for clase in ("db.t4g.micro", "db.t4g.small", "db.t4g.medium"):
    P[clase] = precio("AmazonRDS", location=UBICACION, instanceType=clase, databaseEngine="PostgreSQL",
                      deploymentOption="Single-AZ")

# Supuestos de carga por escenario: tareas de Fargate (vCPU, GB, cuántas), clase de RDS, GB en S3 y en logs.
# Un negocio como Salomé sube ~1 MB al mes; el tablero y la API son lo que más consume.
ESCENARIOS = {
    1: dict(tareas=[(0.25, 0.5, 1), (0.5, 1, 1), (0.5, 1, 1)], rds="db.t4g.micro", disco=20, s3=1, logs=1, lcu=1),
    10: dict(tareas=[(0.25, 0.5, 1), (0.5, 1, 2), (0.5, 1, 2)], rds="db.t4g.small", disco=20, s3=5, logs=5, lcu=1),
    100: dict(tareas=[(0.25, 0.5, 2), (0.5, 1, 4), (0.5, 1, 4)], rds="db.t4g.medium", disco=50, s3=40, logs=30, lcu=3),
}
IPS_PUBLICAS = 3  # el balanceador vive en 3 zonas de disponibilidad
IMAGENES_GB = 2   # cinco imágenes en ECR
PRECIO_MXN = 399  # precio mensual propuesto por negocio


def costo(n, e):
    fargate = sum(v * P["fargate_vcpu_h"] * HORAS * k + g * P["fargate_gb_h"] * HORAS * k for v, g, k in e["tareas"])
    partes = {
        "ECS Fargate (ingesta, modelos, tablero)": fargate,
        "Balanceador (ALB compartido por ECS Express)": (P["alb_h"] + e["lcu"] * P["alb_lcu_h"]) * HORAS,
        "IPv4 públicas del balanceador": IPS_PUBLICAS * P["ipv4_h"] * HORAS,
        f"RDS PostgreSQL {e['rds']} + {e['disco']} GB": P[e["rds"]] * HORAS + e["disco"] * P["rds_gp2_gb_mes"],
        "S3 (data lake)": e["s3"] * P["s3_gb_mes"],
        "CloudWatch Logs": e["logs"] * P["logs_gb"],
        "ECR (imágenes)": IMAGENES_GB * P["ecr_gb_mes"],
        "Lambda, SQS, Parameter Store": 0.0,  # dentro de la capa gratuita permanente a este volumen
    }
    total = sum(partes.values())
    por_cliente_mxn = total * TIPO_CAMBIO / n
    return {"clientes": n, "partes_usd": {k: round(v, 2) for k, v in partes.items()}, "total_usd": round(total, 2),
            "total_mxn": round(total * TIPO_CAMBIO), "por_cliente_mxn": round(por_cliente_mxn),
            "precio_mxn": PRECIO_MXN, "margen": round(1 - por_cliente_mxn / PRECIO_MXN, 3)}


r = {"precios_usd": P, "tipo_cambio": TIPO_CAMBIO, "region": "us-east-2", "horas_mes": HORAS,
     "escenarios": [costo(n, e) for n, e in ESCENARIOS.items()]}
assert r["escenarios"][0]["total_usd"] > r["escenarios"][0]["partes_usd"]["ECS Fargate (ingesta, modelos, tablero)"]
(RAIZ / "docs/costos_e5.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
for e in r["escenarios"]:
    print(e["clientes"], "clientes:", e["total_usd"], "USD/mes,", e["por_cliente_mxn"], "MXN por cliente, margen", e["margen"])
