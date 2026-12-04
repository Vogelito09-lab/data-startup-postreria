# syntax=docker/dockerfile:1
# Construir desde la raíz del repositorio:  docker build -f services/modelos/Dockerfile -t salome-modelos .
FROM python:3.13-slim AS dependencias
WORKDIR /w
COPY services/modelos/requirements.txt .
RUN pip install --no-cache-dir --prefix=/instalado -r requirements.txt

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# E4 (Trivy): parches de seguridad del sistema y sin pip en la imagen final (sus copias internas de
# urllib3, setuptools y msgpack tenían CVE altos y en producción no se instala nada).
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app
COPY --from=dependencias /instalado /usr/local
WORKDIR /app
COPY services/modelos/app.py services/modelos/nucleo.py ./
COPY services/tablero/analitica.py services/tablero/fuente.py ./
COPY services/tablero/referencia/ ./referencia/
COPY models/ ./models/
ENV MODELOS_DIR=/app/models
USER app
EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8100/salud', timeout=4)" || exit 1
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8100", "--workers", "2"]
