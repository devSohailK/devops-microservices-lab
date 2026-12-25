#!/usr/bin/env bash
# Provisions a fresh Ubuntu 24.04 EC2 instance as the CI/CD + Kubernetes host:
#   Docker Engine + Compose, Jenkins LTS (JCasC, plugins), kubectl, Minikube, Helm, Nginx reverse proxy.
#
# Usage (as ubuntu, from the repo root on the instance):
#   sudo GITHUB_REPO_URL=https://github.com/<user>/<repo> DOCKERHUB_USER=<user> bash infra/ec2-bootstrap.sh
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

: "${GITHUB_REPO_URL:?}" "${DOCKERHUB_USER:?}"
PUBLIC_IP=$(curl -s -H "X-aws-ec2-metadata-token: $(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')" \
            http://169.254.169.254/latest/meta-data/public-ipv4)
REPO_DIR=$(cd "$(dirname "$0")/.." && pwd)

# ---------------------------------------------------------------- swap (8 GB RAM host)
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -w vm.swappiness=10 && echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf
fi

# ---------------------------------------------------------------- base packages
apt-get update
apt-get install -y ca-certificates curl gnupg git jq unzip conntrack nginx fontconfig openjdk-21-jre-headless python3

# ---------------------------------------------------------------- Docker Engine (official repo)
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
usermod -aG docker ubuntu

# ---------------------------------------------------------------- Jenkins LTS
curl -fsSL https://pkg.jenkins.io/debian-stable/jenkins.io-2026.key -o /etc/apt/keyrings/jenkins.asc
echo "deb [signed-by=/etc/apt/keyrings/jenkins.asc] https://pkg.jenkins.io/debian-stable binary/" \
  > /etc/apt/sources.list.d/jenkins.list
apt-get update
apt-get install -y jenkins
systemctl stop jenkins
usermod -aG docker jenkins

# ---------------------------------------------------------------- kubectl, minikube, helm
KVER=$(curl -Ls https://dl.k8s.io/release/stable.txt)
curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KVER}/bin/linux/amd64/kubectl"
chmod +x /usr/local/bin/kubectl
curl -fsSLo /usr/local/bin/minikube https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
chmod +x /usr/local/bin/minikube
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# ---------------------------------------------------------------- Jenkins plugins + JCasC
curl -fsSLo /opt/jenkins-plugin-manager.jar \
  https://github.com/jenkinsci/plugin-installation-manager-tool/releases/download/2.13.2/jenkins-plugin-manager-2.13.2.jar
java -jar /opt/jenkins-plugin-manager.jar --war /usr/share/java/jenkins.war \
  --plugin-download-directory /var/lib/jenkins/plugins --plugin-file "$REPO_DIR/infra/jenkins/plugins.txt"
mkdir -p /var/lib/jenkins/casc_configs
cp "$REPO_DIR/infra/jenkins/jenkins.yaml" /var/lib/jenkins/casc_configs/jenkins.yaml
chown -R jenkins:jenkins /var/lib/jenkins

# Secrets live only on the server (root-readable env file loaded by systemd)
if [ ! -f /etc/default/jenkins-lab ]; then
  cat > /etc/default/jenkins-lab <<EOF
JENKINS_ADMIN_PASSWORD=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 16)
GRAFANA_ADMIN_PASSWORD=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 16)
SHOPLITE_DB_PASSWORD=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 20)
EOF
  chmod 600 /etc/default/jenkins-lab
fi
sed -i '/^GITHUB_REPO_URL=/d;/^DOCKERHUB_USER=/d;/^JENKINS_URL=/d' /etc/default/jenkins-lab
cat >> /etc/default/jenkins-lab <<EOF
GITHUB_REPO_URL=${GITHUB_REPO_URL}
DOCKERHUB_USER=${DOCKERHUB_USER}
JENKINS_URL=http://${PUBLIC_IP}:8080/
EOF

mkdir -p /etc/systemd/system/jenkins.service.d
cat > /etc/systemd/system/jenkins.service.d/override.conf <<'EOF'
[Service]
EnvironmentFile=/etc/default/jenkins-lab
Environment="CASC_JENKINS_CONFIG=/var/lib/jenkins/casc_configs/jenkins.yaml"
Environment="JAVA_OPTS=-Djava.awt.headless=true -Xmx1g -Djenkins.install.runSetupWizard=false -Dhudson.model.DirectoryBrowserSupport.CSP="
EOF
systemctl daemon-reload

# ---------------------------------------------------------------- Minikube (owned by the jenkins user)
sudo -u jenkins -H minikube start --driver=docker --cpus=2 --memory=4600mb --disk-size=25g \
     --addons=metrics-server --kubernetes-version=stable
sudo -u jenkins -H minikube addons enable metrics-server
# let the ubuntu user drive the same cluster:  sudo -u jenkins -H kubectl ...
echo 'alias k="sudo -u jenkins -H kubectl"' >> /home/ubuntu/.bashrc

# ---------------------------------------------------------------- Nginx: public ports -> Minikube NodePorts
MKIP=$(sudo -u jenkins -H minikube ip)
cat > /etc/nginx/sites-available/shoplite <<EOF
server { listen 80 default_server;  location / { proxy_pass http://${MKIP}:30080; proxy_set_header Host \$host; proxy_next_upstream error timeout http_502; } }
server { listen 3000; location / { proxy_pass http://${MKIP}:30300; proxy_set_header Host \$host; } }
server { listen 9090; location / { proxy_pass http://${MKIP}:30900; proxy_set_header Host \$host; } }
EOF
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/shoplite /etc/nginx/sites-enabled/shoplite
nginx -t && systemctl restart nginx

# ---------------------------------------------------------------- start Jenkins
systemctl enable --now jenkins
for i in $(seq 1 60); do curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/login | grep -q 200 && break; sleep 5; done
echo "Jenkins is up at http://${PUBLIC_IP}:8080 (user: admin, password in /etc/default/jenkins-lab)"
