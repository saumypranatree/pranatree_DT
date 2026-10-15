#!/bin/bash
# Before every start of the twin (twin.service ExecStartPre, after twin-sync-deploy):
#   1. public IP + instance ID from the instance metadata (IMDSv2)
#   2. app bundle + stage zip from S3 (only when they changed)
#   3. restore the twin's own data/ files from the S3 backup (first start of a new instance only)
#   4. dashboard password (Secrets Manager) -> bcrypt hash for Caddy; optional NGC login
#   5. /opt/twin/run/compose.env for docker compose
#   6. schedule the automatic stop (max_runtime_hours)
set -euo pipefail

log()  { echo "[twin-prepare] $*"; }
fail() { echo "[twin-prepare] ERROR: $*" >&2; exit 1; }

# shellcheck source=/dev/null
source /etc/twin/bucket.env
# shellcheck source=/dev/null
source /opt/twin/config/twin.env

RUN=/opt/twin/run
REL=/opt/twin/releases
DEPLOY=/opt/twin/deploy
mkdir -p "$RUN" "$REL"
chmod 0700 "$RUN"
AWS=(aws --region "$TWIN_REGION")

# ------------------------------------------------------------------ 1. instance metadata (IMDSv2)
imds() {
    local token
    token=$(curl -fsS -X PUT "http://169.254.169.254/latest/api/token" \
        -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
    curl -fsS -H "X-aws-ec2-metadata-token: $token" "http://169.254.169.254/latest/meta-data/$1"
}
INSTANCE_ID=$(imds instance-id) || fail "cannot read the instance ID from the instance metadata"
PUBLIC_IP=$(imds public-ipv4 || true)
[[ -n "$PUBLIC_IP" ]] || fail "the instance has no public IPv4 address - is the Elastic IP associated?"
log "instance $INSTANCE_ID, public IP $PUBLIC_IP"

# ------------------------------------------------------------------ 2. app bundle + stage
s3_etag() {   # s3_etag <key> -> ETag, or nothing if the object does not exist
    "${AWS[@]}" s3api head-object --bucket "$TWIN_BUCKET" --key "$1" --query ETag --output text 2>/dev/null || true
}

app_etag=$(s3_etag "$TWIN_APP_BUNDLE_KEY")
[[ -n "$app_etag" ]] || fail "app bundle s3://$TWIN_BUCKET/$TWIN_APP_BUNDLE_KEY not found - upload it: twin-ctl.sh upload-app <bundle>"
if [[ "$app_etag" != "$(cat "$RUN/app.etag" 2>/dev/null)" || ! -d /opt/twin/app/exts ]]; then
    log "new app bundle ($app_etag) - installing"
    "${AWS[@]}" s3 cp --only-show-errors "s3://$TWIN_BUCKET/$TWIN_APP_BUNDLE_KEY" "$REL/twin-app.tar.gz"
    rm -rf /opt/twin/app.next
    mkdir -p /opt/twin/app.next
    tar -xzf "$REL/twin-app.tar.gz" -C /opt/twin/app.next
    [[ -d /opt/twin/app.next/exts/hover.extension.python ]] || fail "bundle has no exts/hover.extension.python"
    [[ -f /opt/twin/app.next/dashboard/dist/index.html ]]  || fail "bundle has no dashboard/dist/index.html"
    [[ -f /opt/twin/app.next/data/dt_data.json ]]          || fail "bundle has no data/dt_data.json"
    # keep what the running twin saved (camera views, store lights); dt_data.json comes from the bundle
    for f in cameras.json store_lights.json; do
        if [[ -f "/opt/twin/app/data/$f" ]]; then cp -p "/opt/twin/app/data/$f" "/opt/twin/app.next/data/$f"; fi
    done
    rm -rf /opt/twin/app.prev
    if [[ -d /opt/twin/app ]]; then mv /opt/twin/app /opt/twin/app.prev; fi
    mv /opt/twin/app.next /opt/twin/app
    echo "$app_etag" > "$RUN/app.etag"
    log "app bundle installed ($(cat /opt/twin/app/VERSION 2>/dev/null || echo 'no VERSION file'))"
fi
# mount point of the stage inside the read-only /twin mount (docker cannot create it there)
mkdir -p /opt/twin/app/stage

stage_etag=$(s3_etag "$TWIN_STAGE_ZIP_KEY")
[[ -n "$stage_etag" ]] || fail "stage zip s3://$TWIN_BUCKET/$TWIN_STAGE_ZIP_KEY not found - upload it: twin-ctl.sh upload-stage <zip>"
if [[ "$stage_etag" != "$(cat "$RUN/stage.etag" 2>/dev/null)" || ! -f /opt/twin/stage/Supermarket_Map.usd ]]; then
    log "new stage zip ($stage_etag) - downloading (~830 MB)"
    "${AWS[@]}" s3 cp --only-show-errors "s3://$TWIN_BUCKET/$TWIN_STAGE_ZIP_KEY" "$REL/stage.zip"
    rm -rf /opt/twin/stage.next
    mkdir -p /opt/twin/stage.next
    unzip -q "$REL/stage.zip" -d /opt/twin/stage.next     # same layout as scripts/get_stage.sh
    [[ -f /opt/twin/stage.next/Supermarket_Map.usd ]] || fail "the stage zip has no Supermarket_Map.usd at its top level"
    rm -rf /opt/twin/stage.prev
    if [[ -d /opt/twin/stage ]]; then mv /opt/twin/stage /opt/twin/stage.prev; fi
    mv /opt/twin/stage.next /opt/twin/stage
    rm -rf /opt/twin/stage.prev "$REL/stage.zip"
    echo "$stage_etag" > "$RUN/stage.etag"
fi

# ------------------------------------------------------------------ 3. data/ files from the backup
"$DEPLOY/twin-data.sh" restore

# ------------------------------------------------------------------ 4. password + NGC
secret_json=$("${AWS[@]}" secretsmanager get-secret-value --secret-id "$TWIN_PASSWORD_SECRET_ID" --output json 2>/dev/null) \
    || fail "dashboard password not set. Set it with: aws secretsmanager put-secret-value --secret-id $TWIN_PASSWORD_SECRET_ID --secret-string '<password>'"
secret_version=$(jq -r .VersionId <<<"$secret_json")
if [[ "$secret_version" != "$(cat "$RUN/password.version" 2>/dev/null)" || ! -s "$RUN/auth.caddy" ]]; then
    password=$(jq -r .SecretString <<<"$secret_json")
    (( ${#password} >= 12 )) || fail "the dashboard password must have at least 12 characters"
    [[ "$TWIN_DASHBOARD_USER" =~ ^[A-Za-z0-9._-]+$ ]] || fail "dashboard user name: letters, digits . _ - only"
    # the password goes to Caddy on stdin (never on a command line); Caddy prints a bcrypt hash
    hash=$(printf '%s\n' "$password" | docker run --rm -i "$TWIN_CADDY_IMAGE" caddy hash-password --algorithm bcrypt)
    unset password
    [[ "$hash" == \$2* ]] || fail "could not hash the dashboard password"
    umask 077
    cat > "$RUN/auth.caddy" <<EOF
basic_auth @protected {
	$TWIN_DASHBOARD_USER $hash
}
EOF
    echo "$secret_version" > "$RUN/password.version"
    log "dashboard password updated (secret version $secret_version)"
fi
unset secret_json

if [[ -n "${TWIN_NGC_SECRET_ID:-}" ]]; then
    # shellcheck disable=SC2016  # '$oauthtoken' is NGC's literal user name
    if "${AWS[@]}" secretsmanager get-secret-value --secret-id "$TWIN_NGC_SECRET_ID" --query SecretString --output text \
        | docker login nvcr.io --username '$oauthtoken' --password-stdin >/dev/null; then
        log "logged in to nvcr.io"
    else
        log "NGC login failed (continuing; public images still pull)"
    fi
fi

# ------------------------------------------------------------------ 5. compose environment
if [[ -n "$TWIN_DOMAIN" ]]; then
    site="$TWIN_DOMAIN"; tls=""
    global=""; [[ -n "$TWIN_ACME_EMAIL" ]] && global="email $TWIN_ACME_EMAIL"
else
    site="https://$PUBLIC_IP"; tls="tls internal"; global=""
fi
umask 077
cat > "$RUN/compose.env" <<EOF
TWIN_REGION='$TWIN_REGION'
TWIN_LOG_GROUP='$TWIN_LOG_GROUP'
TWIN_INSTANCE_ID='$INSTANCE_ID'
TWIN_PUBLIC_IP='$PUBLIC_IP'
TWIN_ISAAC_IMAGE='$TWIN_ISAAC_IMAGE'
TWIN_CADDY_IMAGE='$TWIN_CADDY_IMAGE'
TWIN_KIT_EXTRA_ARGS='$TWIN_KIT_EXTRA_ARGS'
TWIN_SITE_ADDRESS='$site'
TWIN_TLS='$tls'
TWIN_CADDY_GLOBAL='$global'
EOF
log "dashboard: ${site%/}/"

# ------------------------------------------------------------------ 6. automatic stop
if (( TWIN_MAX_RUNTIME_HOURS > 0 )); then
    if shutdown -P "+$(( TWIN_MAX_RUNTIME_HOURS * 60 ))" "twin: max runtime of ${TWIN_MAX_RUNTIME_HOURS} h reached - stopping the instance"; then
        log "the instance stops itself in ${TWIN_MAX_RUNTIME_HOURS} h (twin-ctl.sh extend <hours> to change)"
    else
        log "WARNING: could not schedule the automatic stop"
    fi
fi
exit 0
