#!/bin/bash
# Backup / restore of the files the running twin writes into data/ (S3 bucket, versioned).
#   twin-data.sh backup    upload changed data/*.json to s3://<bucket>/backups/data/ (timer every 15 min + on stop)
#   twin-data.sh restore   first start of a NEW instance only: cameras.json + store_lights.json from the backup
# dt_data.json is backed up too but never restored: it belongs to the app bundle (upload a new bundle to change it).
set -euo pipefail
log() { echo "[twin-data] $*"; }

# shellcheck source=/dev/null
source /etc/twin/bucket.env
DATA=/opt/twin/app/data
RUN=/opt/twin/run
PREFIX="s3://$TWIN_BUCKET/backups/data"
AWS=(aws --region "$TWIN_REGION")

case "${1:-}" in
backup)
    [[ -d "$DATA" ]] || exit 0
    for f in "$DATA"/*.json; do
        [[ -f "$f" ]] || continue
        name=$(basename "$f")
        sum=$(md5sum "$f" | cut -d' ' -f1)
        if [[ "$sum" != "$(cat "$RUN/backup.$name.md5" 2>/dev/null)" ]]; then
            "${AWS[@]}" s3 cp --only-show-errors "$f" "$PREFIX/$name"
            echo "$sum" > "$RUN/backup.$name.md5"
            log "backed up $name"
        fi
    done
    ;;
restore)
    [[ -f "$RUN/data-restored" ]] && exit 0
    for name in cameras.json store_lights.json; do
        if "${AWS[@]}" s3 cp --only-show-errors "$PREFIX/$name" "$DATA/$name.restore" 2>/dev/null; then
            mv -f "$DATA/$name.restore" "$DATA/$name"
            log "restored $name from the backup"
        fi
    done
    touch "$RUN/data-restored"
    ;;
*)
    echo "usage: $0 backup|restore" >&2
    exit 2
    ;;
esac
