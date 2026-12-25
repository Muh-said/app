import os

os.environ["ENVIRONMENT"] = "development"
os.environ["DATABASE_URL"] = "sqlite:///./test_attaralii.db"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["SMS_MODE"] = "demo"

from fastapi.testclient import TestClient

from app.main import app


def test_health_and_admin_login():
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        login = client.post(
            "/auth/admin/login",
            json={"username": "admin", "password": "AttarAlii2026"},
        )
        assert login.status_code == 200
        assert login.json()["role"] == "admin"


def test_otp_request_and_verify():
    with TestClient(app) as client:
        request = client.post("/auth/otp/request", json={"phone": "901234567"})
        assert request.status_code == 200
        code = request.json()["dev_otp"]
        verify = client.post(
            "/auth/otp/verify",
            json={"phone": "901234567", "code": code},
        )
        assert verify.status_code == 200
        assert verify.json()["role"] == "buyer"
