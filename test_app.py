from prometheus_client import CONTENT_TYPE_LATEST

from app import app

client = app.test_client()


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
    assert 'http_requests_total{method="GET",endpoint="/healthz",status="200"}' in body
    assert (
        'http_request_duration_seconds_count{method="GET",endpoint="/healthz"}' in body
    )
    assert 'endpoint="/metrics"' not in body


def test_metrics_uses_unmatched_label_for_404():
    raw_path = "/definitely-not-a-real-route-xyz"
    not_found_response = client.get(raw_path)
    assert not_found_response.status_code == 404

    body = client.get("/metrics").get_data(as_text=True)
    assert (
        'http_requests_total{method="GET",endpoint="unmatched",status="404"}' in body
    )
    assert raw_path not in body