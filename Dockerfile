FROM python:3.12

WORKDIR /app

COPY requirements.txt pyproject.toml README.rst LICENSE .

RUN pip install -r requirements.txt

COPY src ./src

RUN pip install .

EXPOSE 8080

CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "8", "gha_prometheus.app:app"]
