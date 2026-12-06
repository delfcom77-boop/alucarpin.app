FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

COPY api_central.py autenticacion.py base_datos.py respaldo.py resumen_economico.py ./
COPY resumen_privado.py ./
COPY diario_trabajo.py ./
COPY costes_ayudantes.py imputaciones_api.py ./
COPY cuentas_reparaciones.py ./
COPY importes_faenas.py ./
COPY tareas.py tareas_api.py ./
COPY almacen.py ./
RUN mkdir -p app_web
COPY app_web/login.html app_web/inicio.html app_web/mi_control.html app_web/ayudantes_control.js app_web/agenda.html app_web/alarmas.html app_web/administrador.html app_web/configuracion.html app_web/ayudante.html app_web/remates.html app_web/manifest.json app_web/pwa.js app_web/sw.js app_web/icon.svg app_web/icon-192.png app_web/icon-512.png ./app_web/
COPY app_web/jornadas.js ./app_web/
COPY app_web/catalogo.js ./app_web/
COPY app_web/panel.js app_web/economia.js ./app_web/
COPY app_web/panel_comun.js app_web/panel_administracion.css app_web/gestion_trabajos.js ./app_web/
COPY app_web/resumen.html app_web/resumen_privado.js ./app_web/
COPY app_web/diario.js app_web/diario.css ./app_web/
COPY app_web/costes_dia.js ./app_web/
COPY app_web/obra.html app_web/obra.js app_web/exportar.js ./app_web/
COPY app_web/tareas.html app_web/tareas.css app_web/tareas.js ./app_web/
COPY app_web/inicio_ayudante.html app_web/almacen.html app_web/almacen.css app_web/almacen.js ./app_web/
COPY empresa.db ./empresa.db

ENV ALUCARPIN_DATABASE=/app/empresa.db
ENV PORT=8000

EXPOSE 8000

CMD ["sh", "-c", "uvicorn api_central:app --host 0.0.0.0 --port ${PORT}"]