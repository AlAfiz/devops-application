from urllib.error import URLError

import web_app as web_module
from prometheus_client import CONTENT_TYPE_LATEST
from prometheus_client.parser import text_string_to_metric_families
from web_app import app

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


def test_index_proxies_upstream_api(monkeypatch):
    fake_api = {
        "service": "devops-api",
        "requests_served": 7,
        "storage": "redis",
    }
    monkeypatch.setattr(
        web_module, "fetch_upstream_json", lambda path, timeout=2: (200, fake_api)
    )

    response = client.get("/")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["service"] == "devops-web"
    assert payload["tier"] == "frontend"
    assert payload["upstream"] == fake_api


def test_index_returns_502_when_upstream_fails(monkeypatch):
    def _boom(path, timeout=2):
        raise URLError("connection refused")

    monkeypatch.setattr(web_module, "fetch_upstream_json", _boom)

    response = client.get("/")
    assert response.status_code == 502
    assert response.get_json()["error"] == "upstream devops-api unreachable"

    body = client.get("/metrics").get_data(as_text=True)
    error_samples = _find_samples(body, "upstream_errors_total")
    assert any(
        s.labels == {"upstream": "devops-api"} and s.value >= 1.0
        for s in error_samples
    )


def test_readyz_connected_and_degraded(monkeypatch):
    monkeypatch.setattr(
        web_module,
        "fetch_upstream_json",
        lambda path, timeout=2: (200, {"status": "ready"}),
    )
    ok_res = client.get("/readyz")
    assert ok_res.status_code == 200
    assert ok_res.get_json() == {"status": "ready", "upstream": "connected"}

    def _boom(path, timeout=2):
        raise URLError("connection refused")

    monkeypatch.setattr(web_module, "fetch_upstream_json", _boom)
    bad_res = client.get("/readyz")
    assert bad_res.status_code == 503
    assert bad_res.get_json() == {"status": "degraded", "upstream": "unreachable"}
    assert client.get("/healthz").status_code == 200


def test_metrics_endpoint_returns_prometheus_format():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.content_type == CONTENT_TYPE_LATEST
    assert b"http_requests_total" in response.data