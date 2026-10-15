#!/bin/bash
# First-boot setup of the twin instance (run once by user-data; safe to run again).
#   bootstrap.sh           packages (NVIDIA driver, Docker, NVIDIA Container Toolkit), systemd units, reboot
#   bootstrap.sh --units   only (re)install the systemd units + helper (after changing deploy/aws/instance/systemd)
# Log: /var/log/twin-bootstrap.log
set -euo pipefail

DEPLOY=/opt/twin/deploy
log() { echo "[bootstrap] $(date -Is) $*"; }

# shellcheck source=/dev/null
source /etc/twin/bucket.env   # TWIN_REGION, TWIN_BUCKET (written by user-data)
mkdir -p /opt/twin/config
aws s3 cp --region "$TWIN_REGION" "s3://$TWIN_BUCKET/deploy/config/twin.env" /opt/twin/config/twin.env
# shellcheck source=/dev/null
source /opt/twin/config/twin.env

install_units() {
    install -m 0755 "$DEPLOY/twin-sync-deploy.sh" /usr/local/sbin/twin-sync-deploy
    install -m 0644 "$DEPLOY"/systemd/*.service "$DEPLOY"/systemd/*.timer /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable twin.service twin-backup.timer
}

if [[ "${1:-}" == "--units" ]]; then
    install_units
    log "units installed"
    exit 0
fi

export DEBIAN_FRONTEND=noninteractive
log "installing packages (driver: $TWIN_NVIDIA_DRIVER_PACKAGE)"
apt-get update -y
apt-get install -y --no-install-recommends gnupg jq docker.io docker-compose-v2
# The full driver package (not -headless): Isaac Sim renders with Vulkan, which needs libnvidia-gl.
apt-get install -y "$TWIN_NVIDIA_DRIVER_PACKAGE"

# NVIDIA Container Toolkit - same commands as NVIDIA's Isaac Sim 5.0 container / AWS docs.
if ! command -v nvidia-ctk >/dev/null 2>&1; then
    log "installing NVIDIA Container Toolkit"
    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
        | gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
    curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
        | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
        > /etc/apt/sources.list.d/nvidia-container-toolkit.list
    apt-get update -y
    apt-get install -y nvidia-container-toolkit
fi
nvidia-ctk runtime configure --runtime=docker
systemctl enable docker
systemctl restart docker

# Unattended upgrades must not swap the NVIDIA driver under a running twin (library / kernel module mismatch).
cat > /etc/apt/apt.conf.d/51twin-hold-nvidia <<'EOF'
Unattended-Upgrade::Package-Blacklist {
    "nvidia-";
    "libnvidia-";
};
EOF

mkdir -p /opt/twin/{app,stage,run,releases} \
         /opt/twin/cache/{kit,ov,pip,glcache,computecache,logs,data,documents}
chmod 0700 /opt/twin/run

install_units
mkdir -p /var/lib/twin
touch /var/lib/twin/bootstrapped
log "done - rebooting to load the NVIDIA driver; twin.service starts after the reboot"
systemctl reboot
