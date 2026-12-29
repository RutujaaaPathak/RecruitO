# RecruitO code worker. It takes jobs from PostgreSQL and starts one hardened sandbox per run.
#
# The worker is trusted: it may use the Docker socket. Candidate code never runs in this container. It runs in
# separate sandboxes (backend/docker/code-runner) without network, socket, secrets or database access.
#
#   Build:  docker compose -f infra/compose.yml build      (context: backend)
FROM docker:28-cli AS cli

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /srv
COPY requirements-worker.txt docker/api/constraints.txt ./
RUN pip install --no-cache-dir -r requirements-worker.txt -c constraints.txt \
 && useradd --uid 1000 --no-create-home --shell /usr/sbin/nologin worker \
 && mkdir -p /exchange && chown 1000:0 /exchange && chmod 750 /exchange
COPY app ./app
USER 1000
# `exec` makes Celery receive the stop signal itself, so that running jobs can finish.
CMD ["sh","-c","exec celery -A app.execution.worker worker -P threads -c ${WORKER_SLOTS:-2} -Q ${RECRUITO_CLASSES:-official,practice} --without-gossip --without-mingle --without-heartbeat -l WARNING"]
# The engine touches this file after each heartbeat that reached PostgreSQL.
HEALTHCHECK --interval=15s --timeout=3s --start-period=40s --retries=3 \
  CMD test $(( $(date +%s) - $(stat -c %Y /tmp/alive) )) -lt 45
