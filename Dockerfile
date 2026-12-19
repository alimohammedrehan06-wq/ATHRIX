# ATHRIX — single-instance FastAPI + SQLite image.
# One container / one replica only: the SQLite file (ATHRIX_DB_PATH)
# must live on a persistent volume mounted at /data. An ephemeral
# filesystem loses every account, incident and audit record on restart.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    ATHRIX_DB_PATH=/data/athrix.db \
    ATHRIX_ENV=production

WORKDIR /app

# Dependencies first for layer caching. Pinned in requirements.txt.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Application code + static frontend only. No .env, no *.db, no tests
# (see .dockerignore). Secrets are injected by the host at runtime.
COPY app.py ./
COPY recallops/ ./recallops/
COPY dist/ ./dist/
COPY scripts/ ./scripts/

# Non-root runtime user; /data is the persistent-volume mount point.
RUN groupadd --gid 10001 athrix \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin athrix \
 && mkdir -p /data \
 && chown -R athrix:athrix /app /data
USER athrix

VOLUME ["/data"]
EXPOSE 8000

# Liveness only (cheap, no Hindsight probe): GET /api/health.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request,sys; \
url='http://127.0.0.1:%s/api/health' % os.environ.get('PORT','8000'); \
sys.exit(0 if urllib.request.urlopen(url, timeout=4).status == 200 else 1)"

# Shell form so hosts that inject $PORT (Render/Railway/Fly) work.
# --workers 1 is deliberate: one SQLite writer, one instance.
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
