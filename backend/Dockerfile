FROM python:3.12-slim

# The numeric libraries otherwise start one thread per CPU core in every API process (about 47 on a 24-core host), which
# exhausted the container's process limit under load. Requests are already served concurrently; one thread each is enough.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1

WORKDIR /app

RUN groupadd --system regen \
    && useradd --system --gid regen --home-dir /app regen

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY core ./core
COPY agents ./agents
COPY scripts/mission_worker.py scripts/monitor_worker.py ./scripts/
COPY data/*.csv data/*.json ./data/
COPY main.py .

RUN chown -R regen:regen /app

USER regen

EXPOSE 8000

# One process serves roughly 20 telemetry batches/s alongside dashboard traffic (see docs/OPERATIONS.md); scale with REGEN_API_WORKERS.
CMD ["sh", "-c", "exec python -m uvicorn main:app --host 0.0.0.0 --port 8000 --no-proxy-headers --workers ${REGEN_API_WORKERS:-2}"]
