FROM python:3.12-slim
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus_multiproc
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py gunicorn.conf.py ./
EXPOSE 8080
RUN useradd --system --no-create-home zacks \
    && mkdir -p "${PROMETHEUS_MULTIPROC_DIR}" \
    && chown -R zacks "${PROMETHEUS_MULTIPROC_DIR}"
USER zacks
CMD ["gunicorn", "-c", "gunicorn.conf.py", "--workers", "2", "--threads", "2", "--bind", "0.0.0.0:8080", "app:app"]
