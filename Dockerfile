FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .

RUN pip install -r requirements.txt

COPY pyproject.toml README.rst LICENSE ./
COPY src ./src

RUN pip install .

RUN useradd --system --uid 10001 --no-create-home app
USER app

EXPOSE 8080

# The control socket would be created in the home directory, and the worker
# heartbeat files in /tmp. Neither is writable on a read-only filesystem
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", \
     "--no-control-socket", "--worker-tmp-dir", "/dev/shm", "gha_prometheus.app:app"]
