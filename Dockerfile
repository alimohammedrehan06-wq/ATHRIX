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
    ATHRIX_ENV=production \
    ATHRIX_ALLOW_SIGNUP=0 \
    ATHRIX_COOKIE_SECURE=1 \
    ATHRIX_FORWARDED_ALLOW_IPS=127.0.0.1

WORKDIR /app

# Dependencies first for layer caching. Installed ONLY from the
# hashed transitive lock (SEC-12); requirements.txt holds the direct
# pins the lock was generated from and is not installed directly.
# pip itself is pinned+hashed first: the base image's bundled pip
# (24.0-era) has known vulnerabilities (pip-audit 2026-12-20).
COPY requirements.lock ./
RUN printf 'pip==26.3.1 \\\n    --hash=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb \\\n    --hash=sha256:ee241985dd691cdaad474d27452e5014a546fb24b174c8b6419f8b77792c6a79\n' \
      | pip install --no-cache-dir --require-hashes -r /dev/stdin \
 && pip install --no-cache-dir --require-hashes -r requirements.lock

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
# Trusted proxy (SEC-10): forwarded headers are honoured ONLY from
# ATHRIX_FORWARDED_ALLOW_IPS (default loopback). Hosted operators
# whose platform proxy connects from another address must set it to
# that proxy's exact IP/CIDR — never "*". Until they do, forwarded
# headers are ignored (fail-closed: rate limits see the proxy IP).
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips=${ATHRIX_FORWARDED_ALLOW_IPS:-127.0.0.1}"]
