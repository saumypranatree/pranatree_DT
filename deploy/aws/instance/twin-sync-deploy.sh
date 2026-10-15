#!/bin/bash
# Installed as /usr/local/sbin/twin-sync-deploy (stable path, so it is never replaced while running).
# Refreshes /opt/twin/deploy (scripts, compose, Caddyfile) and /opt/twin/config/twin.env from S3 before each
# start, so 'terraform apply' + restart applies changes. If S3 is unreachable the local copy is kept.
set -uo pipefail
log() { echo "[twin-sync-deploy] $*"; }

# shellcheck source=/dev/null
source /etc/twin/bucket.env
NEXT=/opt/twin/deploy.next
rm -rf "$NEXT"
mkdir -p "$NEXT"

if ! aws s3 sync --region "$TWIN_REGION" --only-show-errors "s3://$TWIN_BUCKET/deploy/instance/" "$NEXT/"; then
    log "S3 sync failed - keeping the local copy"
    rm -rf "$NEXT"
    exit 0
fi
if aws s3 cp --region "$TWIN_REGION" --only-show-errors "s3://$TWIN_BUCKET/deploy/config/twin.env" /opt/twin/config/twin.env.next; then
    mv -f /opt/twin/config/twin.env.next /opt/twin/config/twin.env
else
    log "config download failed - keeping the local copy"
fi
chmod 0755 "$NEXT"/*.sh
rm -rf /opt/twin/deploy.prev
mv /opt/twin/deploy /opt/twin/deploy.prev
mv "$NEXT" /opt/twin/deploy
log "deploy files updated"
