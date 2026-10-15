#!/usr/bin/env bash
# Operate the AWS twin from your own computer (AWS CLI v2 + jq; credentials of the AWS account owner).
#
#   twin-ctl.sh start              start the GPU instance, wait until the dashboard and the twin are ready
#   twin-ctl.sh stop               back up data/ and stop the instance (billing for the GPU stops)
#   twin-ctl.sh status             instance state + twin readiness
#   twin-ctl.sh url                dashboard URL
#   twin-ctl.sh extend <hours>     the running instance stops itself <hours> from now (default max: 4 h after start)
#   twin-ctl.sh restart            restart the twin (re-reads config + new app bundle / stage / password)
#   twin-ctl.sh logs [isaac|caddy] follow the CloudWatch logs (default isaac)
#   twin-ctl.sh set-password       set / change the dashboard password (prompt; at least 12 characters)
#   twin-ctl.sh upload-app <tgz>   upload an app bundle (deploy/aws/scripts/package_release.sh)
#   twin-ctl.sh upload-stage <zip> upload the stage zip (supermarket_stage_v1.zip from the GitHub release)
#   twin-ctl.sh backup             back up data/ to S3 now
#   twin-ctl.sh shell              shell on the instance (SSM Session Manager; needs the session-manager-plugin)
#
# Settings come from 'terraform output' (deploy/aws/terraform). Override with TF_DIR=<dir>, or set
# TWIN_REGION / TWIN_INSTANCE_ID / TWIN_BUCKET / TWIN_URL / TWIN_PASSWORD_SECRET / TWIN_LOG_GROUP directly.
set -euo pipefail

TF_DIR="${TF_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../terraform" && pwd)}"
say() { printf '\033[1;33m[twin]\033[0m %s\n' "$*"; }
die() { say "$*"; exit 1; }

load_outputs() {
    command -v aws >/dev/null || die "AWS CLI v2 is required"
    command -v jq  >/dev/null || die "jq is required"
    if [[ -z "${TWIN_REGION:-}" || -z "${TWIN_BUCKET:-}" ]]; then
        command -v terraform >/dev/null || die "terraform not found - set TWIN_REGION / TWIN_BUCKET / ... instead"
        local out
        out=$(terraform -chdir="$TF_DIR" output -json) || die "terraform output failed in $TF_DIR"
        TWIN_REGION="${TWIN_REGION:-$(jq -r '.region.value' <<<"$out")}"
        TWIN_BUCKET="${TWIN_BUCKET:-$(jq -r '.bucket.value' <<<"$out")}"
        TWIN_INSTANCE_ID="${TWIN_INSTANCE_ID:-$(jq -r '.instance_id.value' <<<"$out")}"
        TWIN_URL="${TWIN_URL:-$(jq -r '.dashboard_url.value' <<<"$out")}"
        TWIN_PASSWORD_SECRET="${TWIN_PASSWORD_SECRET:-$(jq -r '.password_secret_id.value' <<<"$out")}"
        TWIN_LOG_GROUP="${TWIN_LOG_GROUP:-$(jq -r '.log_group.value' <<<"$out")}"
    fi
    : "${TWIN_INSTANCE_ID:=}" "${TWIN_URL:=}" "${TWIN_PASSWORD_SECRET:=}" "${TWIN_LOG_GROUP:=}"
    AWS=(aws --region "$TWIN_REGION")
}

need_instance() { [[ -n "${TWIN_INSTANCE_ID:-}" ]] || die "no instance yet (phase 2: terraform apply with create_instance = true)"; }

instance_state() {
    "${AWS[@]}" ec2 describe-instances --instance-ids "$TWIN_INSTANCE_ID" \
        --query 'Reservations[0].Instances[0].State.Name' --output text
}

# run a shell command on the instance through SSM Run Command; prints its output, returns its exit code
ssm_run() {
    local cmd_id status
    cmd_id=$("${AWS[@]}" ssm send-command --instance-ids "$TWIN_INSTANCE_ID" --document-name AWS-RunShellScript \
        --parameters "$(jq -cn --arg c "$1" '{commands: [$c]}')" --query 'Command.CommandId' --output text) || return 3
    for _ in $(seq 1 60); do
        sleep 2
        status=$("${AWS[@]}" ssm get-command-invocation --command-id "$cmd_id" --instance-id "$TWIN_INSTANCE_ID" \
            --query Status --output text 2>/dev/null || echo Pending)
        case "$status" in Pending|InProgress|Delayed) continue ;; esac
        "${AWS[@]}" ssm get-command-invocation --command-id "$cmd_id" --instance-id "$TWIN_INSTANCE_ID" \
            --query StandardOutputContent --output text
        [[ "$status" == Success ]] && return 0 || return 1
    done
    return 3
}

curl_opts() { [[ "$TWIN_URL" =~ ^https://[0-9.]+/ ]] && echo "-k" || true; }  # self-signed when there is no domain

cmd_start() {
    need_instance
    say "starting $TWIN_INSTANCE_ID ($TWIN_REGION) ..."
    "${AWS[@]}" ec2 start-instances --instance-ids "$TWIN_INSTANCE_ID" >/dev/null
    "${AWS[@]}" ec2 wait instance-running --instance-ids "$TWIN_INSTANCE_ID"
    say "instance running - waiting for the web server ..."
    local i
    for i in $(seq 1 90); do
        # shellcheck disable=SC2046
        curl -fsS $(curl_opts) -o /dev/null --max-time 5 "${TWIN_URL}healthz" 2>/dev/null && break
        sleep 10
    done
    say "web server up - waiting for Isaac Sim (a few minutes; much longer on the very first start) ..."
    for i in $(seq 1 120); do
        if ssm_run "/opt/twin/deploy/twin-ready.sh" >/dev/null 2>&1; then
            say "READY: $TWIN_URL  (one viewer at a time)"
            return 0
        fi
        printf '\r  waiting ... %3d min' $(( i / 2 ))
        sleep 30
    done
    echo
    die "the twin did not report ready within 60 min - see: twin-ctl.sh logs"
}

cmd_stop() {
    need_instance
    if [[ "$(instance_state)" == running ]]; then
        ssm_run "/opt/twin/deploy/twin-data.sh backup" >/dev/null 2>&1 || say "backup before stop failed (the stop still backs up)"
    fi
    "${AWS[@]}" ec2 stop-instances --instance-ids "$TWIN_INSTANCE_ID" >/dev/null
    say "stopping $TWIN_INSTANCE_ID ..."
    "${AWS[@]}" ec2 wait instance-stopped --instance-ids "$TWIN_INSTANCE_ID"
    say "stopped (no GPU charges; EBS volume + Elastic IP are still billed)"
}

cmd_status() {
    need_instance
    local state
    state=$(instance_state)
    say "instance $TWIN_INSTANCE_ID: $state"
    [[ "$state" == running ]] || return 0
    ssm_run "/opt/twin/deploy/twin-ready.sh; systemctl is-active twin.service; shutdown --show 2>&1 || true" || true
    say "dashboard: $TWIN_URL"
}

case "${1:-}" in
    start)   load_outputs; cmd_start ;;
    stop)    load_outputs; cmd_stop ;;
    status)  load_outputs; cmd_status ;;
    url)     load_outputs; echo "$TWIN_URL" ;;
    extend)
        load_outputs; need_instance
        hours="${2:-}"; [[ "$hours" =~ ^[0-9]+$ && "$hours" -ge 1 ]] || die "usage: $0 extend <hours>"
        ssm_run "shutdown -P +$(( hours * 60 )) 'twin: stop extended by ${hours} h'" && say "the instance now stops in ${hours} h" ;;
    restart)
        load_outputs; need_instance
        ssm_run "systemctl restart twin.service && systemctl is-active twin.service" && say "restarted - 'status' shows when Isaac Sim is ready" ;;
    logs)
        load_outputs; need_instance
        "${AWS[@]}" logs tail "$TWIN_LOG_GROUP" --follow --log-stream-name-prefix "$TWIN_INSTANCE_ID/${2:-isaac}" ;;
    set-password)
        load_outputs
        read -r -s -p "new dashboard password (min. 12 characters): " pw; echo
        (( ${#pw} >= 12 )) || die "too short"
        tmp=$(mktemp); chmod 600 "$tmp"; printf '%s' "$pw" > "$tmp"; unset pw
        "${AWS[@]}" secretsmanager put-secret-value --secret-id "$TWIN_PASSWORD_SECRET" --secret-string "file://$tmp" >/dev/null
        rm -f "$tmp"
        say "password stored. A running twin picks it up with: $0 restart" ;;
    upload-app)
        load_outputs
        [[ -f "${2:-}" ]] || die "usage: $0 upload-app <twin-app-*.tar.gz>"
        "${AWS[@]}" s3 cp "$2" "s3://$TWIN_BUCKET/artifacts/twin-app.tar.gz"
        say "uploaded. A running twin installs it with: $0 restart" ;;
    upload-stage)
        load_outputs
        [[ -f "${2:-}" ]] || die "usage: $0 upload-stage <supermarket_stage_v1.zip>"
        "${AWS[@]}" s3 cp "$2" "s3://$TWIN_BUCKET/artifacts/supermarket_stage.zip"
        say "uploaded. A running twin installs it with: $0 restart" ;;
    backup)
        load_outputs; need_instance
        ssm_run "/opt/twin/deploy/twin-data.sh backup" && say "backed up to s3://$TWIN_BUCKET/backups/data/" ;;
    shell)
        load_outputs; need_instance
        exec "${AWS[@]}" ssm start-session --target "$TWIN_INSTANCE_ID" ;;
    *)
        sed -n '2,18p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 2 ;;
esac
