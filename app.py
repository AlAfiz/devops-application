import os
import socket
import time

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

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
ENVIRONMENT = os.getenv("ENVIRONMENT", "local")
REQUEST_COUNT = 0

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
    REQUEST_COUNT += 1
    return jsonify(
        {
            "service": "devops-api",
            "version": APP_VERSION,
            "environment": ENVIRONMENT,
            "hostname": socket.gethostname(),
            "requests_served": REQUEST_COUNT,
        }
    )


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"}), 200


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