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

## CI/CD pipeline

Every push to `main` triggers Jenkins through a GitHub webhook (`/github-webhook/`):

1. **Code Fetch** – checkout, print repository / branch / commit / checkout status
2. **Build** – each service built in parallel inside a `python:3.12-slim` Docker build agent
3. **Unit Tests** – pytest per service, JUnit results published in Jenkins
4. **Docker Image Build & Push** – images tagged `<build>-<git-sha>` and `latest`, pushed to DockerHub
5. **Functional Tests** – Selenium WebDriver against an ephemeral compose stack, HTML report + failure screenshots
6. **Deploy to Kubernetes** – Minikube: Deployments, Services, PV/PVC, HPA, rolling update + smoke tests
7. **Prometheus & Grafana** – kube-prometheus-stack, ServiceMonitor, ShopLite dashboard
8. **Cleanup** – configurable delay, then removes Kubernetes resources, monitoring, containers and images

DockerHub images: `sohailkhan18/shoplite-frontend`, `sohailkhan18/shoplite-product-service`,
`sohailkhan18/shoplite-order-service`.

## Experiment summary (AWS EC2 m7i-flex.large, Minikube)

| Experiment | Result |
|---|---|
| 100 users, 1 replica vs HPA | median 150 ms → 11 ms, throughput 85 → 97 req/s, 0 failures |
| Pod crash (frontend, product-service) | replacement Ready in ~10 s, 0 failed requests |
| Rolling update v3 → v5 | 0 failed requests (probe every 0.3 s) |
| Defective commit (build #4) | stopped at unit tests; image/deploy stages skipped |

## Run locally

```bash
docker compose up --build        # http://localhost:8000
cd services/product-service && pip install -r requirements-dev.txt && pytest
```
