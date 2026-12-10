FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.rst LICENSE ./
COPY src ./src

RUN pip install ".[server]"

RUN useradd --system --uid 10001 --no-create-home app
USER app

EXPOSE 8080

# The control socket would be created in the home directory, and the worker
# heartbeat files in /tmp. Neither is writable on a read-only filesystem
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", \
     "--no-control-socket", "--worker-tmp-dir", "/dev/shm", "gha_prometheus.app:app"]

# For AWS Lambda, which needs the AWS Lambda Web Adapter as an extension. Build
# it with --target lambda. Lambda has no /dev/shm, so the worker heartbeat files
# go in /tmp. Lambda freezes between requests, which Gunicorn mistakes for a hung
# worker and kills it, so its timeout is off.
FROM app AS lambda

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 \
     /lambda-adapter /opt/extensions/lambda-adapter

CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", \
     "--no-control-socket", "--worker-tmp-dir", "/tmp", "--timeout", "0", \
     "gha_prometheus.app:app"]

# The last stage is the default target, so a plain build gives the main image
FROM app
