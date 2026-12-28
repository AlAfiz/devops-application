import json
import logging
import os
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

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

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests processed by devops-web",
    ["method", "endpoint", "status"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
)

UPSTREAM_ERRORS_TOTAL = Counter(
    "upstream_errors_total",
    "Total upstream request failures from devops-web",
    ["upstream"],
)


def get_api_url():
    return os.getenv("API_URL", "http://devops-api").rstrip("/")


def fetch_upstream_json(path, timeout=2):
    url = f"{get_api_url()}{path}"
    req = Request(url, headers={"Accept": "application/json"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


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
def index():
    try:
        _, upstream_payload = fetch_upstream_json("/")
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        logger.warning("Upstream devops-api call failed: %s", exc)
        UPSTREAM_ERRORS_TOTAL.labels(upstream="devops-api").inc()
        return (
            jsonify(
                {
                    "service": "devops-web",
                    "tier": "frontend",
                    "environment": ENVIRONMENT,
                    "hostname": socket.gethostname(),
                    "error": "upstream devops-api unreachable",
                }
            ),
            502,
        )

    return (
        jsonify(
            {
                "service": "devops-web",
                "tier": "frontend",
                "version": APP_VERSION,
                "environment": ENVIRONMENT,
                "hostname": socket.gethostname(),
                "upstream": upstream_payload,
            }
        ),
        200,
    )


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"}), 200


@app.route("/readyz")
def readyz():
    try:
        status, _ = fetch_upstream_json("/readyz")
        if status == 200:
            return jsonify({"status": "ready", "upstream": "connected"}), 200
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        logger.warning("Upstream devops-api /readyz check failed: %s", exc)
        UPSTREAM_ERRORS_TOTAL.labels(upstream="devops-api").inc()
    return jsonify({"status": "degraded", "upstream": "unreachable"}), 503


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