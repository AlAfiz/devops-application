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

def test_metrics():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert b"app_requests_total" in response.data
