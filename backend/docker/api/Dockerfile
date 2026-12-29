# RecruitO API for a server. It also runs the database migrations (see infra/production/compose.yml).
#
#   Build:  docker compose -f infra/production/compose.yml build api      (context: backend)
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 HF_HOME=/models
# The fonts are embedded in resume PDFs. libgomp runs the models.
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core libgomp1 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
# The processor build of PyTorch. The usual one brings several gigabytes for graphics cards.
RUN pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt docker/api/constraints.txt ./
RUN pip install -r requirements.txt -c constraints.txt
COPY docker/api/fetch_models.py /tmp/fetch_models.py
RUN python /tmp/fetch_models.py && rm /tmp/fetch_models.py
COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
# Resumes and the reporting data live in volumes, which start with the owner of these folders.
RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin recruito \
 && mkdir -p app/uploads/resumes /data \
 && chown -R 1000:1000 app/uploads /data /models && chmod 700 /data
ENV LOCALAPPDATA=/data HF_HUB_OFFLINE=1
USER 1000
EXPOSE 8000
# One process on purpose: background work and the models exist once. Only the web server can reach this port,
# so the visitor's address it passes on is trusted. The login limits need that address.
# Idle connections stay open longer than Caddy keeps them (2 minutes). Otherwise a visitor now and then gets a 502.
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--proxy-headers","--forwarded-allow-ips","*","--timeout-graceful-shutdown","25","--timeout-keep-alive","130"]
HEALTHCHECK --interval=15s --timeout=5s --start-period=120s --retries=4 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health/ready',timeout=4)"
