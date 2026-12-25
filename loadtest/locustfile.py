"""
Locust load test for ShopLite.

Simulated user journey (weights):  browse catalogue (6) / view orders (2) / place order (1)

Modes
  * fixed users      : locust -f locustfile.py --headless -u 50 -r 10 -t 3m --host http://<frontend>
  * gradual step load: LOAD_SHAPE=step locust -f locustfile.py --headless --host http://<frontend>
      users ramp 10 -> 25 -> 50 -> 100 -> 150 (STEP_SECONDS each), then back to 0
"""
import os
import random

import requests
from locust import HttpUser, LoadTestShape, between, events, task

# product-service is internal (ClusterIP). scripts/load-test.sh opens a kubectl port-forward to it
# and passes the URL in PRODUCT_API; without it the restock step is skipped.
PRODUCT_API = os.environ.get("PRODUCT_API")


@events.test_start.add_listener
def restock_before_test(environment, **_):
    """Top up stock so 'place order' keeps exercising the full order path instead of failing on
    'insufficient stock' after the first few minutes of load (issue found in the first runs)."""
    if not PRODUCT_API:
        return
    for pid in range(1, 6):
        try:
            requests.post(f"{PRODUCT_API}/api/products/{pid}/restock", json={"quantity": 100000}, timeout=5)
        except requests.RequestException as exc:
            print(f"restock of product {pid} failed: {exc}")


class ShopLiteUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task(6)
    def browse_products(self):
        self.client.get("/", name="GET /")

    @task(2)
    def view_orders(self):
        self.client.get("/orders", name="GET /orders")

    @task(1)
    def place_order(self):
        self.client.post(
            "/order",
            data={"product_id": random.randint(1, 5), "quantity": 1,
                  "customer": f"locust-{random.randint(1, 10_000)}"},
            name="POST /order",
        )


if os.environ.get("LOAD_SHAPE") == "step":
    class StepLoadShape(LoadTestShape):
        """Gradually increasing workload, used to demonstrate HPA scale-out."""
        step_seconds = int(os.environ.get("STEP_SECONDS", "90"))
        steps = [10, 25, 50, 100, 150]

        def tick(self):
            run_time = self.get_run_time()
            idx = int(run_time // self.step_seconds)
            if idx < len(self.steps):
                users = self.steps[idx]
                return users, users  # (user_count, spawn_rate)
            return None  # stop the test
