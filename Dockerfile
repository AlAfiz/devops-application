# STAGE 1: Temporary build stage to install dependencies
FROM alpine:3.23 AS builder
ENV PYTHONDONTWRITEBYTECODE=1
RUN apk add --no-cache python3 py3-pip
RUN python3 -m venv /opt/venv
WORKDIR /app
COPY requirements.txt .
RUN /opt/venv/bin/pip install --no-cache-dir --no-compile -r requirements.txt \
    && /opt/venv/bin/pip uninstall -y pip \
    && find /opt/venv -type d -name "__pycache__" -exec rm -rf {} + \
    && find /opt/venv -type f -name "*.py[co]" -delete


# STAGE 2: Final stage to run the application
FROM alpine:3.23 AS runtime
RUN apk add --no-cache python3 '!pyc' && apk upgrade --no-cache
WORKDIR /app
ENV PATH="/opt/venv/bin:${PATH}"
ENV PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus_multiproc
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
RUN adduser -S -H zacks \
    && mkdir -p "${PROMETHEUS_MULTIPROC_DIR}" \
    && chown -R zacks "${PROMETHEUS_MULTIPROC_DIR}"
COPY --from=builder /opt/venv /opt/venv
COPY app.py gunicorn.conf.py ./
EXPOSE 8080
USER zacks
CMD ["gunicorn", "-c", "gunicorn.conf.py", "--workers", "2", "--threads", "2", "--bind", "0.0.0.0:8080", "app:app"]
