# ShopLite — Automated, Scalable & Resilient Microservices Deployment

CSC336 Parallel and Distributed Computing (DevOps) — Lab Project.

A three-microservice web shop with a PostgreSQL database, built, tested, containerised and deployed
by a Jenkins CI/CD pipeline onto Kubernetes (Minikube) running on AWS EC2, monitored by Prometheus
and Grafana.

```
 Browser ──► frontend (Flask UI, :5000, NodePort 30080)
               │  REST                     │ REST
               ▼                           ▼
        product-service (:5001) ◄──REST── order-service (:5002)
               │                           │
               └──────────► PostgreSQL ◄───┘      (PV + PVC)
```

| Service | Responsibility | Talks to |
|---|---|---|
| `frontend` | Server-rendered catalogue, checkout and order history | product-service, order-service |
| `product-service` | Product catalogue and stock reservation | PostgreSQL |
| `order-service` | Validates and stores orders | product-service, PostgreSQL |
| `postgres` | Persistent storage (`products`, `orders` tables) | — |

All services expose `/health` and Prometheus `/metrics` (request count, latency histogram).

## Repository layout

| Path | Contents |
|---|---|
| `services/*/` | Source, `Dockerfile`, `requirements*.txt` and pytest unit tests per microservice |
| `tests/functional/` | Selenium WebDriver end-to-end tests (+ test-runner Dockerfile) |
| `Jenkinsfile` | Declarative CI/CD pipeline (8 stages) |
| `docker-compose.yml` | Local dev stack · `docker-compose.test.yml` ephemeral stack for Selenium |
| `k8s/` | Namespace, PostgreSQL (Secret, PV, PVC, Deployment, Service), service Deployments/Services, HPA |
| `monitoring/` | kube-prometheus-stack values, ServiceMonitor, Grafana dashboard |
| `loadtest/` | Locust load test (fixed and gradual step workloads) |
| `scripts/` | Load test, HPA, fault-tolerance and rolling-update demonstrations |
| `infra/` | EC2 bootstrap script, Jenkins plugins + Configuration-as-Code |

## Run locally

```bash
docker compose up --build        # http://localhost:8000
cd services/product-service && pip install -r requirements-dev.txt && pytest
```
