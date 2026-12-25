from unittest.mock import MagicMock

import redis
from prometheus_client import CONTENT_TYPE_LATEST
from prometheus_client.parser import text_string_to_metric_families

import app as app_module
from app import app

client = app.test_client()


def _find_samples(metrics_text, sample_name):
    samples = []
    for family in text_string_to_metric_families(metrics_text):
        for sample in family.samples:
            if sample.name == sample_name:
                samples.append(sample)
    return samples


def test_healthz():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_home():
    response = client.get("/")
    assert response.status_code == 200
    assert response.get_json()["service"] == "devops-api"


def test_metrics_endpoint_returns_prometheus_format():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.content_type == CONTENT_TYPE_LATEST
    assert b"http_requests_total" in response.data


def test_metrics_records_healthz_and_excludes_metrics_route():
    health_response = client.get("/healthz")
    assert health_response.status_code == 200

    body = client.get("/metrics").get_data(as_text=True)
    request_samples = _find_samples(body, "http_requests_total")
    duration_samples = _find_samples(body, "http_request_duration_seconds_count")

    assert any(
        s.labels == {"method": "GET", "endpoint": "/healthz", "status": "200"}
        and s.value >= 1.0
        for s in request_samples
    )
    assert any(
        s.labels == {"method": "GET", "endpoint": "/healthz"} and s.value >= 1.0
        for s in duration_samples
    )
    assert all(s.labels.get("endpoint") != "/metrics" for s in request_samples)


def test_metrics_uses_unmatched_label_for_404():
    raw_path = "/definitely-not-a-real-route-xyz"
    not_found_response = client.get(raw_path)
    assert not_found_response.status_code == 404

    body = client.get("/metrics").get_data(as_text=True)
    request_samples = _find_samples(body, "http_requests_total")

    assert any(
        s.labels == {"method": "GET", "endpoint": "unmatched", "status": "404"}
        and s.value >= 1.0
        for s in request_samples
    )
    assert raw_path not in body


def test_readyz_when_redis_disabled(monkeypatch):
    monkeypatch.delenv("REDIS_HOST", raising=False)
    monkeypatch.setattr(app_module, "_redis_client", None)

    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ready", "redis": "disabled"}


def test_home_and_readyz_with_connected_redis(monkeypatch):
    mock_redis = MagicMock()
    mock_redis.incr.return_value = 42
    mock_redis.ping.return_value = True
    monkeypatch.setattr(app_module, "get_redis_client", lambda: mock_redis)

    home_res = client.get("/")
    assert home_res.status_code == 200
    assert home_res.get_json()["requests_served"] == 42
    assert home_res.get_json()["storage"] == "redis"

    ready_res = client.get("/readyz")
    assert ready_res.status_code == 200
    assert ready_res.get_json() == {"status": "ready", "redis": "connected"}


def test_home_degrades_gracefully_on_redis_error(monkeypatch):
    mock_redis = MagicMock()
    mock_redis.incr.side_effect = redis.ConnectionError("connection refused")
    monkeypatch.setattr(app_module, "get_redis_client", lambda: mock_redis)

    response = client.get("/")
    assert response.status_code == 200
    assert response.get_json()["storage"] == "memory-fallback"

    body = client.get("/metrics").get_data(as_text=True)
    error_samples = _find_samples(body, "redis_errors_total")
    assert any(
        s.labels == {"operation": "incr"} and s.value >= 1.0 for s in error_samples
    )


def test_readyz_returns_503_but_healthz_stays_200_on_redis_error(monkeypatch):
    mock_redis = MagicMock()
    mock_redis.ping.side_effect = redis.ConnectionError("connection refused")
    monkeypatch.setattr(app_module, "get_redis_client", lambda: mock_redis)

    ready_res = client.get("/readyz")
    assert ready_res.status_code == 503
    assert ready_res.get_json() == {"status": "degraded", "redis": "unreachable"}

    health_res = client.get("/healthz")
    assert health_res.status_code == 200