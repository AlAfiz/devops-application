import logging
import os
import socket
import time

import redis
from flask import Flask, Response, g, jsonify, request
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
    multiprocess,
)

app = Flask(__name__)
logger = logging.getLogger(__name__)

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
ENVIRONMENT = os.getenv("ENVIRONMENT", "local")
REQUEST_COUNT = 0
_redis_client = None

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests processed by devops-api",
    ["method", "endpoint", "status"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
)

REDIS_ERRORS_TOTAL = Counter(
    "redis_errors_total",
    "Total Redis operation failures in devops-api",
    ["operation"],
)


def get_redis_client():
    global _redis_client
    host = os.getenv("REDIS_HOST", "").strip()
    if not host:
        return None
    if _redis_client is None:
        port = int(os.getenv("REDIS_PORT", "6379"))
        _redis_client = redis.Redis(
            host=host,
            port=port,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )
    return _redis_client


@app.before_request
def _start_request_timer():
    g.request_start_time = time.perf_counter()


@app.after_request
def _record_request_metrics(response):
    endpoint = request.url_rule.rule if request.url_rule else "unmatched"
    if endpoint == "/metrics":
        return response

    start_time = getattr(g, "request_start_time", None)
    elapsed = time.perf_counter() - start_time if start_time is not None else 0.0

    HTTP_REQUESTS_TOTAL.labels(
        method=request.method,
        endpoint=endpoint,
        status=str(response.status_code),
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=request.method,
        endpoint=endpoint,
    ).observe(elapsed)
    return response


@app.route("/")
def home():
    global REQUEST_COUNT
    client = get_redis_client()
    if client is not None:
        try:
            count = client.incr("devops_api:requests_served")
            storage = "redis"
        except redis.RedisError as exc:
            logger.warning("Redis INCR failed, falling back to memory: %s", exc)
            REDIS_ERRORS_TOTAL.labels(operation="incr").inc()
            REQUEST_COUNT += 1
            count = REQUEST_COUNT
            storage = "memory-fallback"
    else:
        REQUEST_COUNT += 1
        count = REQUEST_COUNT
        storage = "memory"

    return jsonify(
        {
            "service": "devops-api",
            "version": APP_VERSION,
            "environment": ENVIRONMENT,
            "hostname": socket.gethostname(),
            "requests_served": count,
            "storage": storage,
        }
    )


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"}), 200


@app.route("/readyz")
def readyz():
    client = get_redis_client()
    if client is None:
        return jsonify({"status": "ready", "redis": "disabled"}), 200
    try:
        client.ping()
        return jsonify({"status": "ready", "redis": "connected"}), 200
    except redis.RedisError as exc:
        logger.warning("Redis PING failed on /readyz: %s", exc)
        REDIS_ERRORS_TOTAL.labels(operation="ping").inc()
        return jsonify({"status": "degraded", "redis": "unreachable"}), 503


@app.route("/metrics")
def metrics():
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        payload = generate_latest(registry)
    else:
        payload = generate_latest()
    return Response(payload, status=200, content_type=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)