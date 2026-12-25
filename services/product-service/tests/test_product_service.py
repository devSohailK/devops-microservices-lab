import pytest

from app import SEED_PRODUCTS, create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'test.db'}")
    app.testing = True
    return app.test_client()


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


def test_seed_products_listed(client):
    resp = client.get("/api/products")
    assert resp.status_code == 200
    names = [p["name"] for p in resp.get_json()]
    assert names == [p[0] for p in SEED_PRODUCTS]


def test_get_single_product(client):
    resp = client.get("/api/products/1")
    assert resp.status_code == 200
    assert resp.get_json()["name"] == SEED_PRODUCTS[0][0]


def test_get_missing_product_returns_404(client):
    assert client.get("/api/products/999").status_code == 404


def test_create_product(client):
    resp = client.post("/api/products", json={"name": "Webcam", "price": 59.5, "stock": 10})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["name"] == "Webcam" and body["stock"] == 10


def test_create_duplicate_product_conflicts(client):
    resp = client.post("/api/products", json={"name": SEED_PRODUCTS[0][0], "price": 1, "stock": 1})
    assert resp.status_code == 409


@pytest.mark.parametrize("payload", [{}, {"name": "", "price": 1}, {"name": "X", "price": "abc"},
                                     {"name": "X", "price": -1, "stock": 1}])
def test_create_product_validation(client, payload):
    assert client.post("/api/products", json=payload).status_code == 400


def test_reserve_decrements_stock(client):
    before = client.get("/api/products/2").get_json()["stock"]
    resp = client.post("/api/products/2/reserve", json={"quantity": 3})
    assert resp.status_code == 200
    assert resp.get_json()["stock"] == before - 3


def test_reserve_insufficient_stock(client):
    resp = client.post("/api/products/3/reserve", json={"quantity": 10_000})
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "insufficient stock"


def test_reserve_invalid_quantity(client):
    assert client.post("/api/products/1/reserve", json={"quantity": 0}).status_code == 400


def test_reserve_missing_product(client):
    assert client.post("/api/products/999/reserve", json={"quantity": 1}).status_code == 404


def test_restock_increases_stock(client):
    before = client.get("/api/products/1").get_json()["stock"]
    resp = client.post("/api/products/1/restock", json={"quantity": 25})
    assert resp.status_code == 200
    assert resp.get_json()["stock"] == before + 25


def test_restock_validation_and_missing_product(client):
    assert client.post("/api/products/1/restock", json={"quantity": 0}).status_code == 400
    assert client.post("/api/products/999/restock", json={"quantity": 5}).status_code == 404


def test_metrics_endpoint_exposes_counters(client):
    client.get("/api/products")
    body = client.get("/metrics").get_data(as_text=True)
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
