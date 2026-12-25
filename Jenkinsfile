// =====================================================================================
//  ShopLite CI/CD pipeline
//  GitHub (webhook) -> Build -> Unit tests -> Docker images (DockerHub) -> Selenium
//  functional tests -> Kubernetes (Minikube) deploy -> Prometheus/Grafana -> Cleanup
// =====================================================================================
def SERVICES = ['product-service', 'order-service', 'frontend']

pipeline {
    agent any

    triggers {
        githubPush()                       // fired by the GitHub webhook -> /github-webhook/
    }

    parameters {
        booleanParam(name: 'DEPLOY_MONITORING', defaultValue: true,
                     description: 'Install / upgrade Prometheus + Grafana (kube-prometheus-stack)')
        booleanParam(name: 'RUN_PERF_SMOKE', defaultValue: true,
                     description: 'Run a short Locust smoke load test after deployment')
        booleanParam(name: 'RUN_CLEANUP', defaultValue: true,
                     description: 'Tear everything down at the end of the pipeline')
        string(name: 'CLEANUP_DELAY_MINUTES', defaultValue: '10',
               description: 'Time to verify the app and dashboards before cleanup starts')
    }

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '15'))
        timeout(time: 90, unit: 'MINUTES')
    }

    environment {
        DOCKERHUB_CREDENTIALS = 'dockerhub'                // Jenkins username/password (access token) credential
        // DOCKERHUB_USER is a global Jenkins environment variable (Manage Jenkins -> System)
        IMAGE_PREFIX         = "${env.DOCKERHUB_USER}/shoplite"
        K8S_NAMESPACE        = 'shoplite'
        COMPOSE_PROJECT      = "shoplite-ft-${BUILD_NUMBER}"
        PIP_DISABLE_PIP_VERSION_CHECK = '1'
    }

    stages {

        // ------------------------------------------------------------------ 1. FETCH
        stage('1. Code Fetch') {
            steps {
                checkout scm
                script {
                    env.GIT_SHORT = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim()
                    env.IMAGE_TAG = "${BUILD_NUMBER}-${env.GIT_SHORT}"
                    currentBuild.displayName = "#${BUILD_NUMBER} (${env.GIT_SHORT})"
                }
                sh '''
                    echo "================ Repository information ================"
                    echo "Remote URL      : $(git config --get remote.origin.url)"
                    echo "Branch          : ${GIT_BRANCH}"
                    echo "Commit          : $(git rev-parse HEAD)"
                    echo "Author          : $(git log -1 --pretty='%an <%ae>')"
                    echo "Commit message  : $(git log -1 --pretty=%s)"
                    echo "Commit date     : $(git log -1 --pretty=%cd)"
                    echo "Image tag       : ${IMAGE_TAG}"
                    echo "================ Checkout status ======================="
                    git status --short --branch
                    echo "Last 5 commits:"
                    git log --oneline -5
                '''
            }
        }

        // ------------------------------------------------------------------ 2. BUILD
        stage('2. Build') {
            steps {
                script {
                    // Each microservice is built in parallel inside a python:3.12 Docker build agent.
                    parallel SERVICES.collectEntries { svc ->
                        [(svc): {
                            docker.image('python:3.12-slim').inside("-e HOME=${env.WORKSPACE}") {
                                dir("services/${svc}") {
                                    sh """
                                        echo ">>> Building ${svc}"
                                        python --version
                                        python -m venv .venv
                                        .venv/bin/pip install --quiet --cache-dir ${env.WORKSPACE}/.pip-cache -r requirements-dev.txt
                                        .venv/bin/pip check
                                        .venv/bin/python -m compileall -q app.py
                                        .venv/bin/python -c "import app; print('${svc}: import OK')"
                                    """
                                }
                            }
                        }]
                    }
                }
            }
            post {
                failure { echo 'BUILD FAILED - unit tests, image creation and deployment are skipped.' }
            }
        }

        // ------------------------------------------------------------------ 3. UNIT TESTS
        stage('3. Unit Tests') {
            steps {
                sh 'mkdir -p reports'
                script {
                    parallel SERVICES.collectEntries { svc ->
                        [(svc): {
                            docker.image('python:3.12-slim').inside("-e HOME=${env.WORKSPACE}") {
                                dir("services/${svc}") {
                                    sh ".venv/bin/python -m pytest -v --junitxml=${env.WORKSPACE}/reports/unit-${svc}.xml"
                                }
                            }
                        }]
                    }
                }
            }
            post {
                always  { junit testResults: 'reports/unit-*.xml', allowEmptyResults: false }
                failure { echo 'UNIT TESTS FAILED - pipeline stopped before Docker image creation.' }
            }
        }

        // ------------------------------------------------------------------ 4. DOCKER IMAGES
        stage('4. Docker Image Build & Push') {
            steps {
                script {
                    docker.withRegistry('https://index.docker.io/v1/', env.DOCKERHUB_CREDENTIALS) {
                        SERVICES.each { svc ->
                            def image = docker.build("${env.IMAGE_PREFIX}-${svc}:${env.IMAGE_TAG}",
                                                     "--label git-commit=${env.GIT_SHORT} services/${svc}")
                            image.push()             // <user>/shoplite-<svc>:<build>-<sha>
                            image.push('latest')     // <user>/shoplite-<svc>:latest
                        }
                    }
                }
                sh 'docker images --filter "reference=${IMAGE_PREFIX}-*" --format "table {{.Repository}}\\t{{.Tag}}\\t{{.Size}}"'
            }
        }

        // ------------------------------------------------------------------ 5. FUNCTIONAL TESTS
        stage('5. Functional Tests (Selenium)') {
            steps {
                sh '''
                    docker compose -p ${COMPOSE_PROJECT} -f docker-compose.test.yml up -d
                    docker build -t shoplite-functional-tests:${IMAGE_TAG} tests/functional
                    rm -rf reports/functional
                    set +e
                    docker run --name ${COMPOSE_PROJECT}-runner --network ${COMPOSE_PROJECT}_default \
                        -e BASE_URL=http://frontend:5000 \
                        -e SELENIUM_URL=http://selenium:4444/wd/hub \
                        shoplite-functional-tests:${IMAGE_TAG}
                    rc=$?
                    set -e
                    docker cp ${COMPOSE_PROJECT}-runner:/tests/reports reports/functional
                    docker rm -f ${COMPOSE_PROJECT}-runner
                    exit $rc
                '''
            }
            post {
                always {
                    junit testResults: 'reports/functional/functional-junit.xml', allowEmptyResults: true
                    publishHTML(target: [reportDir: 'reports/functional', reportFiles: 'functional-report.html',
                                         reportName: 'Selenium Functional Test Report', keepAll: true,
                                         alwaysLinkToLastBuild: true, allowMissing: true])
                    archiveArtifacts artifacts: 'reports/functional/screenshots/*.png', allowEmptyArchive: true
                    sh 'docker compose -p ${COMPOSE_PROJECT} -f docker-compose.test.yml logs --no-color > reports/functional-stack.log 2>&1 || true'
                    sh 'docker compose -p ${COMPOSE_PROJECT} -f docker-compose.test.yml down -v --remove-orphans || true'
                }
                failure { echo 'FUNCTIONAL TESTS FAILED - see screenshots; Kubernetes deployment skipped.' }
            }
        }

        // ------------------------------------------------------------------ 6. KUBERNETES
        stage('6. Deploy to Kubernetes (Minikube)') {
            environment {
                DB_PASSWORD = credentials('shoplite-db-password')
            }
            steps {
                sh '''
                    minikube status || minikube start
                    kubectl config use-context minikube
                    kubectl get nodes -o wide

                    # Render manifests with the image tag that was just tested and pushed
                    rm -rf build/k8s && mkdir -p build/k8s
                    for f in k8s/*.yaml; do
                      sed -e "s|__IMAGE_PREFIX__|${IMAGE_PREFIX}|g" \
                          -e "s|__IMAGE_TAG__|${IMAGE_TAG}|g" \
                          -e "s|__POSTGRES_PASSWORD__|${DB_PASSWORD}|g" "$f" > "build/k8s/$(basename "$f")"
                    done

                    kubectl apply -f build/k8s/
                    kubectl -n ${K8S_NAMESPACE} annotate deploy --all \
                        kubernetes.io/change-cause="Jenkins build ${BUILD_NUMBER} - image tag ${IMAGE_TAG}" --overwrite

                    for d in postgres product-service order-service frontend; do
                      kubectl -n ${K8S_NAMESPACE} rollout status deploy/$d --timeout=300s
                    done

                    echo "================ Deployed resources ================"
                    kubectl -n ${K8S_NAMESPACE} get deploy,rs,pods,svc,hpa,pvc -o wide
                    kubectl get pv shoplite-postgres-pv
                    echo "================ Images in use ======================"
                    kubectl -n ${K8S_NAMESPACE} get deploy -o custom-columns=DEPLOYMENT:.metadata.name,IMAGE:.spec.template.spec.containers[0].image

                    echo "================ Smoke tests ========================"
                    URL=http://$(minikube ip):30080
                    for i in $(seq 1 30); do curl -fs $URL/health && break; sleep 2; done
                    echo
                    kubectl -n ${K8S_NAMESPACE} run smoke-${BUILD_NUMBER} --rm -i --restart=Never --image=curlimages/curl:8.11.1 -- \
                        sh -c 'curl -fs http://product-service:5001/health && echo && curl -fs http://order-service:5002/health && echo && curl -fs http://product-service:5001/api/products | head -c 300; echo'
                    curl -fs $URL/ | grep -q 'id="products-table"' && echo "Frontend renders product catalogue: OK"
                '''
            }
        }

        // ------------------------------------------------------------------ 7. MONITORING
        stage('7. Prometheus & Grafana') {
            when { expression { params.DEPLOY_MONITORING } }
            environment {
                GRAFANA_PASSWORD = credentials('grafana-admin-password')
            }
            steps {
                sh '''
                    helm repo add prometheus-community https://prometheus-community.github.io/helm-charts --force-update
                    helm repo update prometheus-community
                    helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
                        --version 66.3.1 -n monitoring --create-namespace \
                        -f monitoring/kube-prometheus-stack-values.yaml \
                        --set grafana.adminPassword="${GRAFANA_PASSWORD}" \
                        --wait --timeout 15m

                    kubectl apply -f monitoring/servicemonitor.yaml
                    kubectl apply -f monitoring/grafana-dashboard-configmap.yaml
                    kubectl -n monitoring get pods,svc

                    # helm --wait does not cover the Prometheus StatefulSet (it is created later by the
                    # operator), so wait explicitly until the Prometheus pod exists and is Ready.
                    echo "Waiting for the Prometheus server pod to become Ready..."
                    for i in $(seq 1 30); do
                      kubectl -n monitoring get pod -l app.kubernetes.io/name=prometheus -o name | grep -q pod && break
                      sleep 5
                    done
                    kubectl -n monitoring wait --for=condition=Ready pod -l app.kubernetes.io/name=prometheus --timeout=300s

                    echo "Waiting for Prometheus to discover the ShopLite targets..."
                    PROM=http://$(minikube ip):30900
                    for i in $(seq 1 40); do
                      up=$(curl -s "$PROM/api/v1/query" --data-urlencode 'query=sum(up{namespace="shoplite"})' \
                           | python3 -c 'import sys,json
try:
    r=json.load(sys.stdin)["data"]["result"]; print(int(float(r[0]["value"][1])) if r else 0)
except Exception:
    print(0)')
                      echo "  shoplite targets up: $up"
                      [ "$up" -ge 6 ] && break
                      sleep 10
                    done
                    curl -s "$PROM/api/v1/targets?state=active" | python3 -c '
import sys, json
for t in json.load(sys.stdin)["data"]["activeTargets"]:
    if t["labels"].get("namespace") == "shoplite":
        print("  %-45s %s" % (t["scrapeUrl"], t["health"]))'
                '''
            }
        }

        // ------------------------------------------------------------------ PERF SMOKE (optional)
        stage('Performance Smoke Test') {
            when { expression { params.RUN_PERF_SMOKE } }
            steps {
                sh '''
                    mkdir -p reports/perf
                    docker run --rm --network host -u $(id -u):$(id -g) \
                        -v $PWD/loadtest:/mnt/locust:ro -v $PWD/reports/perf:/out \
                        locustio/locust:2.32.4 -f /mnt/locust/locustfile.py --headless \
                        --host http://$(minikube ip):30080 -u 20 -r 5 -t 60s \
                        --csv /out/smoke --html /out/smoke.html --only-summary
                    kubectl -n ${K8S_NAMESPACE} get hpa
                '''
            }
            post {
                always {
                    archiveArtifacts artifacts: 'reports/perf/*', allowEmptyArchive: true
                    publishHTML(target: [reportDir: 'reports/perf', reportFiles: 'smoke.html',
                                         reportName: 'Locust Smoke Test', keepAll: true, allowMissing: true])
                }
            }
        }

        // ------------------------------------------------------------------ 8. CLEANUP
        stage('8. Cleanup') {
            when { expression { params.RUN_CLEANUP } }
            steps {
                echo "Application: http://<EC2-IP>/  |  Grafana: http://<EC2-IP>:3000  |  Prometheus: http://<EC2-IP>:9090"
                echo "Waiting ${params.CLEANUP_DELAY_MINUTES} minute(s) for verification before cleanup..."
                sleep(time: params.CLEANUP_DELAY_MINUTES.toInteger(), unit: 'MINUTES')
                sh '''
                    echo "================ Removing Kubernetes application resources ================"
                    kubectl delete -f monitoring/servicemonitor.yaml --ignore-not-found
                    kubectl -n ${K8S_NAMESPACE} delete hpa,deploy,svc,pvc,secret --all --ignore-not-found
                    kubectl delete namespace ${K8S_NAMESPACE} --ignore-not-found --wait=true
                    kubectl delete pv shoplite-postgres-pv --ignore-not-found
                    minikube ssh -- sudo rm -rf /data/shoplite-postgres || true

                    echo "================ Removing Prometheus & Grafana ================"
                    helm uninstall monitoring -n monitoring --wait || true
                    kubectl delete namespace monitoring --ignore-not-found --wait=true
                    kubectl get crd -o name | grep monitoring.coreos.com | xargs -r kubectl delete

                    echo "================ Removing application Docker containers ================"
                    # Only containers belonging to this application (never the Minikube node container)
                    ids=$(docker ps -aq --filter "label=com.docker.compose.project=${COMPOSE_PROJECT}")
                    ids="$ids $(docker ps -aq --filter "ancestor=locustio/locust:2.32.4")"
                    ids="$ids $(docker ps -aq --filter "name=${COMPOSE_PROJECT}")"
                    [ -n "$(echo $ids | tr -d ' ')" ] && docker rm -f $ids || echo "no application containers left"

                    echo "================ Removing locally built Docker images ================"
                    docker images --format '{{.Repository}}:{{.Tag}}' \
                      | grep -E "^${IMAGE_PREFIX}-|^shoplite-functional-tests:" | xargs -r docker rmi -f
                    docker image prune -f

                    echo "================ State after cleanup ================"
                    kubectl get ns
                    kubectl get pv
                    docker ps --format 'table {{.Names}}\\t{{.Image}}\\t{{.Status}}'
                    docker images --format 'table {{.Repository}}\\t{{.Tag}}' | grep -E 'shoplite' || echo "no ShopLite images remain"
                '''
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: 'reports/**/*.xml, reports/*.log', allowEmptyArchive: true
        }
        success {
            echo "Pipeline succeeded. Images: ${env.IMAGE_PREFIX}-{product-service,order-service,frontend}:${env.IMAGE_TAG}"
        }
        failure {
            echo 'Pipeline FAILED - check the stage logs above. Later stages were not executed.'
        }
    }
}
