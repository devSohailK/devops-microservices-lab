from unittest.mock import MagicMock

import pytest
import requests

import app as order_app
from app import create_app

PRODUCT = {"id": 1, "name": "Mechanical Keyboard", "price": 79.99, "stock": 50}


def fake_response(status, payload):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload
    return resp


@pytest.fixture()
def client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'orders.db'}")
    app.testing = True
    return app.test_client()


@pytest.fixture()
def product_ok(monkeypatch):
    """Simulate a healthy product-service."""
    monkeypatch.setattr(order_app.requests, "get", lambda *a, **k: fake_response(200, PRODUCT))
    monkeypatch.setattr(order_app.requests, "post",
                        lambda *a, **k: fake_response(200, {**PRODUCT, "stock": 48}))


def test_health(client):
    assert client.get("/health").get_json()["status"] == "ok"


def test_orders_initially_empty(client):
    assert client.get("/api/orders").get_json() == []


def test_place_order_success(client, product_ok):
    resp = client.post("/api/orders", json={"product_id": 1, "quantity": 2, "customer": "Ali"})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["product_name"] == "Mechanical Keyboard"
    assert body["total"] == pytest.approx(159.98)
    assert client.get("/api/orders").get_json()[0]["customer"] == "Ali"


def test_place_order_product_not_found(client, monkeypatch):
    monkeypatch.setattr(order_app.requests, "get", lambda *a, **k: fake_response(404, {}))
    resp = client.post("/api/orders", json={"product_id": 99, "quantity": 1, "customer": "Ali"})
    assert resp.status_code == 404


def test_place_order_insufficient_stock(client, monkeypatch):
    monkeypatch.setattr(order_app.requests, "get", lambda *a, **k: fake_response(200, PRODUCT))
    monkeypatch.setattr(order_app.requests, "post",
                        lambda *a, **k: fake_response(409, {"error": "insufficient stock", "available": 1}))
    resp = client.post("/api/orders", json={"product_id": 1, "quantity": 5, "customer": "Ali"})
    assert resp.status_code == 409
    assert resp.get_json()["available"] == 1
    assert client.get("/api/orders").get_json() == []  # nothing persisted


def test_place_order_product_service_down(client, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(order_app.requests, "get", boom)
    resp = client.post("/api/orders", json={"product_id": 1, "quantity": 1, "customer": "Ali"})
    assert resp.status_code == 503


@pytest.mark.parametrize("payload", [
    {},
    {"product_id": "x", "quantity": 1, "customer": "Ali"},
    {"product_id": 1, "quantity": 0, "customer": "Ali"},
    {"product_id": 1, "quantity": 1, "customer": "  "},
])
def test_place_order_validation(client, payload):
    assert client.post("/api/orders", json=payload).status_code == 400


def test_metrics_endpoint(client, product_ok):
    client.post("/api/orders", json={"product_id": 1, "quantity": 1, "customer": "Ali"})
    body = client.get("/metrics").get_data(as_text=True)
    assert "orders_placed_total" in body
    assert "http_request_duration_seconds" in body
