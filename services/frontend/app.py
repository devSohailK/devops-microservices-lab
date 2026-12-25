"""
frontend — server-rendered web UI for ShopLite.

Calls product-service (catalogue) and order-service (checkout / order history).

Routes
  GET  /            product catalogue + order form
  POST /order       place an order (proxied to order-service)
  GET  /orders      order history
  GET  /health      liveness / readiness probe
  GET  /metrics     Prometheus metrics
"""
import os
import time

import requests
from flask import Flask, g, redirect, render_template, request, url_for
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

SERVICE = "frontend"
VERSION = os.environ.get("APP_VERSION", "1.0.0")
PRODUCT_SERVICE_URL = os.environ.get("PRODUCT_SERVICE_URL", "http://localhost:5001")
ORDER_SERVICE_URL = os.environ.get("ORDER_SERVICE_URL", "http://localhost:5002")
HTTP_TIMEOUT = float(os.environ.get("HTTP_TIMEOUT", "3"))

REQUESTS = Counter(
    "http_requests_total", "Total HTTP requests", ["service", "method", "endpoint", "status"]
)
LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency in seconds", ["service", "method", "endpoint"]
)


def fetch_json(url):
    """GET a JSON list from a backend service; return (data, error_message)."""
    try:
        resp = requests.get(url, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        return resp.json(), None
    except requests.RequestException as exc:
        return [], f"Backend unavailable: {exc.__class__.__name__}"


def create_app():
    app = Flask(__name__)

    @app.context_processor
    def inject_globals():
        return {"version": VERSION, "pod": os.environ.get("HOSTNAME", "local")}

    @app.before_request
    def _start_timer():
        g.start = time.perf_counter()

    @app.after_request
    def _record_metrics(response):
        endpoint = request.url_rule.rule if request.url_rule else "unknown"
        if endpoint != "/metrics":
            LATENCY.labels(SERVICE, request.method, endpoint).observe(time.perf_counter() - g.start)
            REQUESTS.labels(SERVICE, request.method, endpoint, response.status_code).inc()
        return response

    @app.get("/health")
    def health():
        return {"status": "ok", "service": SERVICE, "version": VERSION}

    @app.get("/metrics")
    def metrics():
        return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}

    @app.get("/")
    def index():
        products, error = fetch_json(f"{PRODUCT_SERVICE_URL}/api/products")
        return render_template(
            "index.html",
            products=products,
            error=error,
            message=request.args.get("message"),
            status=request.args.get("status", "success"),
        )

    @app.post("/order")
    def order():
        payload = {
            "product_id": request.form.get("product_id"),
            "quantity": request.form.get("quantity"),
            "customer": request.form.get("customer", ""),
        }
        try:
            resp = requests.post(f"{ORDER_SERVICE_URL}/api/orders", json=payload, timeout=HTTP_TIMEOUT)
        except requests.RequestException:
            return redirect(url_for("index", message="Order service is unavailable, please retry.",
                                    status="error"))
        if resp.status_code == 201:
            body = resp.json()
            msg = (f"Order #{body['id']} placed: {body['quantity']} x {body['product_name']} "
                   f"(total ${body['total']:.2f})")
            return redirect(url_for("orders", message=msg))
        error = resp.json().get("error", "order failed") if resp.content else "order failed"
        return redirect(url_for("index", message=f"Order failed: {error}", status="error"))

    @app.get("/orders")
    def orders():
        data, error = fetch_json(f"{ORDER_SERVICE_URL}/api/orders")
        return render_template("orders.html", orders=data, error=error, message=request.args.get("message"))

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
