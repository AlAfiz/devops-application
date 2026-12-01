import os
import socket

from flask import Flask, jsonify

app = Flask(__name__)

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
ENVIRONMENT = os.getenv("ENVIRONMENT", "local")
REQUEST_COUNT = 0

@app.route("/")
def home():
    global REQUEST_COUNT
    REQUEST_COUNT += 1
    return jsonify({
        "service": "devops-api",
        "version": APP_VERSION,
        "environment": ENVIRONMENT,
        "hostname": socket.gethostname(),
        "requests_served": REQUEST_COUNT
    })

@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"}), 200

@app.route("/metrics")
def metrics():
    return (
        f"# HELP app_requests_total Total number of requests served\n"
        f"# TYPE app_requests_total counter\n"
        f"app_requests_total {REQUEST_COUNT}\n"
    ), 200, {"Content-Type": "text/plain; charset=utf-8"}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
