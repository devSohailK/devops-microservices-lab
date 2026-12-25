from unittest.mock import MagicMock

import pytest
import requests

import app as fe
from app import create_app

PRODUCTS = [
    {"id": 1, "name": "Mechanical Keyboard", "price": 79.99, "stock": 50},
    {"id": 2, "name": "Wireless Mouse", "price": 24.5, "stock": 120},
]
ORDERS = [{"id": 7, "product_id": 1, "product_name": "Mechanical Keyboard", "quantity": 2,
           "customer": "Ali", "total": 159.98, "created_at": "2026-12-25 10:00:00 UTC"}]


def fake_response(status, payload):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload
    resp.content = b"x"
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(str(status))
    return resp


@pytest.fixture()
def client():
    app = create_app()
    app.testing = True
    return app.test_client()


def fake_get(url, **_):
    return fake_response(200, ORDERS if "orders" in url else PRODUCTS)


def test_health(client):
    assert client.get("/health").get_json()["status"] == "ok"


def test_index_lists_products(client, monkeypatch):
    monkeypatch.setattr(fe.requests, "get", fake_get)
    html = client.get("/").get_data(as_text=True)
    assert "Mechanical Keyboard" in html and "Wireless Mouse" in html
    assert 'id="order-form"' in html


def test_index_handles_product_service_down(client, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError()
    monkeypatch.setattr(fe.requests, "get", boom)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Backend unavailable" in resp.get_data(as_text=True)


def test_orders_page(client, monkeypatch):
    monkeypatch.setattr(fe.requests, "get", fake_get)
    html = client.get("/orders").get_data(as_text=True)
    assert "#7" in html and "Ali" in html


def test_place_order_success_redirects_to_orders(client, monkeypatch):
    monkeypatch.setattr(fe.requests, "post", lambda *a, **k: fake_response(201, ORDERS[0]))
    resp = client.post("/order", data={"product_id": "1", "quantity": "2", "customer": "Ali"})
    assert resp.status_code == 302
    assert "/orders" in resp.headers["Location"]


def test_place_order_failure_redirects_home_with_error(client, monkeypatch):
    monkeypatch.setattr(fe.requests, "post",
                        lambda *a, **k: fake_response(409, {"error": "insufficient stock"}))
    resp = client.post("/order", data={"product_id": "1", "quantity": "999", "customer": "Ali"})
    assert resp.status_code == 302
    assert "status=error" in resp.headers["Location"]


def test_place_order_when_order_service_down(client, monkeypatch):
    def boom(*a, **k):
        raise requests.Timeout()
    monkeypatch.setattr(fe.requests, "post", boom)
    resp = client.post("/order", data={"product_id": "1", "quantity": "1", "customer": "Ali"})
    assert "unavailable" in resp.headers["Location"]


def test_metrics(client):
    client.get("/health")
    assert "http_requests_total" in client.get("/metrics").get_data(as_text=True)
