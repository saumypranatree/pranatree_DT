# Supermarket Digital Twin on AWS: deployment and hand-over

**Audience:** the owner of the AWS account that will run the twin, plus the developers of this repo.
**Status:** this is a hand-over package. **None of it has been deployed or tested on AWS.** The Terraform
configuration, scripts and Caddy config were checked offline (see [Validation](#14-what-was-validated-and-what-was-not)).
Run it first in a test account or region and do the [acceptance test](#acceptance-test-first-deployment).
**Facts checked on:** 2026-10-15. Claims carry a source link. Anything we could not check is marked **UNVERIFIED**.

Decisions already made by the project owner:
- Region **ap-south-1 (Mumbai)**.
- The GPU instance is **started on demand** for demos. It does not run 24/7.
- The dashboard is **password-protected**.
- **One viewer at a time.** This is a limit of the Kit livestream.

---

## 1. What runs today (locally) and what changes in the cloud

The local setup is `scripts/start_all.sh`, which does three things:
- It runs `scripts/run_stream.sh`, which starts Isaac Sim 5.0.0 headless. The launcher is `isaac-sim.streaming.sh`
  (app `isaacsim.exp.full.streaming.kit`), started with `--ext-folder <repo>/exts --enable hover.extension.python
  --/exts/hover.extension.python/stream_layout=true`.
- It starts the React dashboard (`dashboard/`, Vite dev server, port 5174).
- The dashboard uses `@nvidia/ov-web-rtc` 6.7 (`dashboard/src/twin/streamClient.ts`). It connects to Kit's
  livestream signalling server on `ws://<page host>:49100`. Video arrives over WebRTC on UDP 47998. The store
  data travels as livestream custom messages on the same connection: `dtState` / `dtSelection` / `dtCommand`
  (see `docs/DASHBOARD_CONTRACT.md` and `twin_bridge.py`).

In the cloud, the same pieces run on **one GPU instance**:

| Local | AWS |
|---|---|
| Isaac Sim installed in `~/isaacsim` | **Official container** `nvcr.io/nvidia/isaac-sim:5.0.0` (pinned by digest). The repo is bind-mounted and `runheadless.sh` is called with the same arguments as `run_stream.sh` |
| Vite dev server, port 5174 | Built dashboard (`dashboard/dist`) served by **Caddy** on 443 with HTTPS and a password |
| Browser to `ws://host:49100` (signalling) | Browser to `wss://host/signal/...`. Caddy proxies this to Kit's 49100 on localhost. **Needs a small app-code change** (section 11) |
| UDP 47998 (media) | Same: UDP 47998, open only to the allowed CIDRs. Kit is told the Elastic IP with `--/app/livestream/publicEndpointAddress` |
| `data/` in the repo | `/opt/twin/app/data`. The files the twin writes are backed up to S3 every 15 min and on stop |
| Stage zip from the GitHub release (`gh`) | Stage zip uploaded once to the account's S3 bucket. The instance has no GitHub credentials |

## 2. Architecture

```mermaid
flowchart LR
    subgraph Viewer["Viewer (Chrome / Edge), allowed CIDR only"]
        B[Dashboard page]
    end
    subgraph AWS["AWS ap-south-1 - dedicated VPC, 1 public subnet"]
        EIP((Elastic IP))
        subgraph EC2["EC2 g6e.2xlarge - Ubuntu 24.04 + NVIDIA driver R580 + Docker + NVIDIA Container Toolkit"]
            C["Caddy 2.11 :443 / :80<br/>HTTPS + basic auth<br/>/ = dashboard/dist<br/>/data/dt_data.json<br/>/signal/* -> 127.0.0.1:49100"]
            K["Isaac Sim 5.0.0 container (host network)<br/>runheadless.sh + hover.extension.python<br/>signalling 49100/tcp (local only)<br/>media 47998/udp"]
            C -- "ws (localhost)" --> K
        end
        S3[("S3 bucket (private, versioned)<br/>deploy/ scripts + config<br/>artifacts/ app bundle + stage zip<br/>backups/data/")]
        SM[("Secrets Manager<br/>dashboard password<br/>(optional NGC key)")]
        CW[("CloudWatch Logs<br/>isaac + caddy")]
        SCH["EventBridge Scheduler<br/>nightly stop"]
    end
    Owner["Account owner laptop<br/>terraform + twin-ctl.sh<br/>(AWS CLI, SSM)"]
    NGC[("nvcr.io<br/>Isaac Sim image")]

    B -- "HTTPS 443: page + wss signalling" --> EIP --> C
    K -- "WebRTC media UDP 47998" --> B
    EC2 -- "S3 gateway endpoint" --> S3
    EC2 --> SM
    EC2 --> CW
    EC2 -- "image pull (first start)" --> NGC
    SCH -- "ec2:StopInstances" --> EC2
    Owner -- "start / stop / status (EC2 API, SSM)" --> EC2
    Owner -- "upload bundle + stage" --> S3
```

**Ports:**
- Inbound to the instance: **443/tcp** (page and signalling) and **47998/udp** (media) from `allowed_cidrs` only.
- **80/tcp** carries the HTTP-to-HTTPS redirect and the Let's Encrypt challenge. It is open to the world only when a
  domain is used, because Let's Encrypt must reach it. Without a domain it is limited to `allowed_cidrs`.
- **49100/tcp is not opened.** Only Caddy reaches it, over localhost.
- No SSH. The shell is SSM Session Manager.

### Why a single instance with Caddy (and not CloudFront/S3 or an ALB)
- **The signalling must come from the same place as the page.** The dashboard is served over HTTPS, so the
  browser only allows a secure WebSocket (`wss://`). Kit 5.0 serves plain `ws://` on 49100. A reverse proxy that
  terminates TLS in front of 49100 is required in any design. Putting it on the instance next to Kit is the
  simplest option.
- **The password has to protect the page and the stream together.** One Caddy site does both with `basic_auth`.
- **The instance is stopped most of the time.** CloudFront/S3 would keep serving a dashboard whose twin is off. A
  page that only loads while the twin runs is easier to explain to viewers.
- **An ALB costs money 24/7 and does not carry UDP.** The media has to go straight to the instance anyway.
- **Caddy renews certificates by itself** (Let's Encrypt with a domain, or its internal CA without one) and has a
  one-line password setup. nginx would need certbot and htpasswd. Both would work.

### Why the official container (and not a native install)
- NVIDIA's own Isaac Sim 5.0 container and AWS docs use this path: `docker pull nvcr.io/nvidia/isaac-sim:5.0.0`,
  then `./runheadless.sh --/app/livestream/publicEndpointAddress=$PUBLIC_IP --/app/livestream/port=49100` on a
  Linux EC2 instance.
  [Isaac Sim 5.0.0 AWS deployment](http://web.archive.org/web/20260519013225/https://docs.isaacsim.omniverse.nvidia.com/5.0.0/installation/install_advanced_cloud_setup_aws.html)
  (archived copy - the live 5.0.0 docs URL returns 404 as of 2026-10-15),
  [Isaac Sim 5.0.0 container installation](http://web.archive.org/web/20260426163955/https://docs.isaacsim.omniverse.nvidia.com/5.0.0/installation/install_container.html).
- The image is pinned by digest. A host rebuild or an upgrade means changing one variable, not reinstalling ~20 GB
  of Isaac Sim.
- **No custom Dockerfile is needed, so none is supplied.** The repo is bind-mounted into the unchanged image, and
  only the entrypoint is replaced.
  - The image's `ENTRYPOINT` is the shell form `/bin/sh -c /isaac-sim/runheadless.sh`, which ignores extra
    arguments. `deploy/aws/instance/twin-entrypoint.sh` therefore calls the same `runheadless.sh` with our
    arguments.
  - Checked from the image config on nvcr.io (2026-10-15): tag `5.0.0`, digest `sha256:499e1fd7…e410`, created
    2025-07-31, 35 layers, ~7.6 GB compressed, user `root`, `ExposedPorts` 47998/udp + 49100/tcp,
    `NVIDIA_DRIVER_CAPABILITIES=all`, `MIN_DRIVER_VERSION=535.129.03`.
  - `runheadless.sh` in that image runs `license.sh && privacy.sh && isaac-sim.streaming.sh
    --/persistent/isaac/asset_root/default="$OMNI_SERVER" --merge-config=/isaac-sim/config/open_endpoint.toml
    --allow-root "$@"`.
- **The image pulled anonymously from nvcr.io on 2026-10-15** (anonymous registry token, manifest HTTP 200). An NGC
  API key is therefore optional. The Terraform variable `ngc_secret_enabled` adds one in case NVIDIA changes this.

### Why Terraform (and not CloudFormation)
- **Multi-file uploads.** Terraform uploads the instance scripts to S3 (`fileset` + `aws_s3_object`) and renders the
  config with no extra packaging step. CloudFormation would need a separate upload or a custom resource.
- **Offline validation.** `terraform fmt` / `validate` ran here without an AWS account.
- **Simple two-phase apply.** A single `create_instance` switch drives the phased first deployment.
- The owner needs Terraform >= 1.6 and AWS CLI v2. Validated with Terraform 1.16.6 and AWS provider 6.69.0
  (lock file committed).

## 3. Instance choice and cost

### What NVIDIA requires (Isaac Sim 5.0)
From the [Isaac Sim 5.0.0 requirements](http://web.archive.org/web/20251130210906/https://docs.isaacsim.omniverse.nvidia.com/5.0.0/installation/requirements.html):
- **Minimum:** GeForce RTX 4080, 16 GB VRAM, 32 GB RAM, 4 cores, 50 GB SSD.
- **Good:** RTX 5080, 16 GB VRAM, 64 GB RAM, 8 cores.
- *"GPUs without RT Cores (A100, H100) are not supported."*
- The container is Linux only.
- The 5.0.0 AWS page says: *"Set the Instance type to g6e.2xlarge … (Only the g6e.2xlarge instance type is
  supported.)"* (for NVIDIA's Marketplace AMI; same page as above).

### GPU instances offered in ap-south-1, on-demand Linux, USD/hour

| Type | GPU (VRAM) | vCPU / RAM | $/h Mumbai | Isaac Sim 5.0 fit |
|---|---|---|---|---|
| **g6e.2xlarge** | 1x NVIDIA L40S (44 GiB usable) | 8 / 64 GiB | **2.6927** | **Chosen.** The only type NVIDIA names for Isaac Sim 5.0 on AWS. Meets "Good" RAM / cores |
| g6e.xlarge | 1x L40S | 4 / 32 GiB | 2.2350 | Minimum RAM / cores only. Not named by NVIDIA |
| g6.2xlarge | 1x L4 (22 GiB) | 8 / 32 GiB | 1.1739 | Ada GPU with RT cores ([NVIDIA L4](https://www.nvidia.com/en-us/data-center/l4/)), but much slower than L40S. **UNVERIFIED for this scene.** Benchmark before using |
| g5.2xlarge | 1x A10G (22 GiB) | 8 / 32 GiB | 1.4554 | Ampere with RT cores. Not named by NVIDIA. UNVERIFIED |
| g4dn.2xlarge | 1x T4 (16 GiB) | 8 / 32 GiB | 0.8280 | Turing, the weakest. Not recommended |
| g7e.2xlarge | 1x RTX PRO 6000 Blackwell Server (96 GiB) | 8 / 64 GiB | 5.4930 | NVIDIA's "Ideal" GPU class. Twice the price; not needed for one 720p stream |
| g6f.* | 0.25-0.5 L4 (fractional) | - | from 0.24 | Fractional GPU, needs GRID drivers. Not suitable |

**Sources:**
- Prices: AWS public price list for EC2 on-demand, Asia Pacific (Mumbai), Linux, publication date
  2026-10-12T19:39:25Z. These are the files behind the [EC2 On-Demand pricing page](https://aws.amazon.com/ec2/pricing/on-demand/):
  `https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ec2-ondemand-without-sec-sel/Asia%20Pacific%20(Mumbai)/Linux/index.json`.
- GPU, vCPU and memory: [EC2 accelerated computing specifications](https://docs.aws.amazon.com/ec2/latest/instancetypes/ac.html).
- **Availability:** all types in the table are listed in the Mumbai price list. Which **availability zones** offer
  them is not checked here. Terraform picks the first AZ that offers the type (`aws_ec2_instance_type_offerings`).
  An offering is not a capacity guarantee.

**Why g6e.2xlarge, not g6.2xlarge:**
- The twin runs today on a laptop RTX 5060 with 8 GB at about 15 FPS, using the "fast" render profile. That
  suggests an L4 might be enough, but this is UNVERIFIED.
- For a client hand-over we pick the only configuration NVIDIA documents for Isaac Sim 5.0 on AWS.
- Switching later is one variable (`instance_type = "g6.2xlarge"`), so the owner can benchmark the cheaper type.

### Cost per demo-hour (g6e.2xlarge, Mumbai)

| Item | Rate (source: AWS price list files, see above) | Per demo-hour |
|---|---|---|
| EC2 g6e.2xlarge on-demand | $2.69266 / h | $2.693 |
| Public IPv4 (Elastic IP, in use) | $0.005 / h (`vpc.json`, 2026-10) | $0.005 |
| Data transfer out to the internet | $0.1093 / GB, first 10 TB (`datatransfer.json`, 2026-09-16) | ~$0.25 at 5 Mbit/s (2.25 GB/h); stream bitrate **UNVERIFIED** |
| **Total** | | **≈ $2.95 per demo-hour** |

**Fixed monthly cost, also while stopped:**
- EBS gp3 150 GB × $0.0912 = **$13.68**.
- Elastic IP idle, $0.005/h × 730 = **$3.65** (the EIP is billed per hour whether or not it is in use).
- Secrets Manager: $0.40 per secret.
- S3: about 1 GB × $0.025 per GB-month.
- CloudWatch Logs ingestion: $0.67/GB.
- **Total: about $18 per month.**

**Example:** 10 demo-hours a month ≈ $30 + $18 ≈ **$48 per month**, plus about 1 h of one-off setup time at the
first start (image pull and shader cache).

**Before the first start, check the vCPU quota.** The account needs a quota of at least 8 vCPUs for **"Running
On-Demand G and VT instances"** in ap-south-1. New accounts may have a low or zero quota. Request an increase in
Service Quotas ([EC2 instance type quotas](https://docs.aws.amazon.com/ec2/latest/instancetypes/ec2-instance-quotas.html)).

## 4. Host software
- **AMI:** Canonical Ubuntu Server 24.04, resolved from Canonical's public SSM parameter
  `/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id`
  ([Canonical docs](https://documentation.ubuntu.com/aws/aws-how-to/instances/find-ubuntu-images/)).
  - The AMI is read only when the instance is created, because of `ignore_changes = [ami]`.
  - SSM Agent is preinstalled on Ubuntu 24.04 AMIs
    ([AWS](https://docs.aws.amazon.com/systems-manager/latest/userguide/ami-preinstalled-agent.html)).
- **NVIDIA driver:** Ubuntu package `nvidia-driver-580-server`, version 580.178.04 in noble-updates on 2026-10-15
  ([packages.ubuntu.com](https://packages.ubuntu.com/noble-updates/nvidia-driver-580-server)).
  - **This is the same driver version the twin is developed on** (580.178.04, open flavour, on the RTX 5060 laptop).
  - The R580 branch is validated by NVIDIA for Omniverse on Ada data-center GPUs: 580.95.05 in
    [Omniverse technical requirements](https://docs.omniverse.nvidia.com/dev-guide/latest/common/technical-requirements.html),
    which the Isaac Sim 5.0 driver section points to.
  - The image needs at least 535.129.03 (`MIN_DRIVER_VERSION`).
  - We **avoid R595**. The current Omniverse page notes a 595.58.03 build that *"is not compatible with Kit versions
    older than 109.0.5"* (Isaac Sim 5.0 is Kit 107.3), and the newest AWS Deep Learning Base AMIs ship 595.x.
  - AWS lists Tesla (public), GRID and gaming drivers as all supporting OpenGL and Vulkan on G6e
    ([AWS NVIDIA drivers](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/install-nvidia-driver.html)).
  - Unattended upgrades are told not to touch `nvidia-*` / `libnvidia-*`.
- **Alternative AMI (not used):** "Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 24.04) 20251010" ships
  driver 580.95.05, NVIDIA Container Toolkit 1.17.8 and Docker
  ([release notes](https://docs.aws.amazon.com/dlami/latest/devguide/aws-deep-learning-ami-gpubaseoss-ul2404-2025-10-14.html)).
  It cannot be pinned by a stable SSM name, and newer releases moved to R595, so we install the driver ourselves.
- **Docker:** Ubuntu's `docker.io` + `docker-compose-v2` (2.40.3 in noble-updates).
- **NVIDIA Container Toolkit:** installed with the exact commands from NVIDIA's Isaac Sim 5.0 docs.

## 5. How the parts get onto the instance (no secrets in git)

| What | Where it lives | How the instance gets it |
|---|---|---|
| Instance scripts, compose, Caddyfile, systemd units (`deploy/aws/instance/`) | S3 `deploy/instance/` (uploaded by Terraform) | user-data on first boot. `twin-sync-deploy` on every start |
| Config (`twin.env`: images, user name, domain, secret IDs - **no secret values**) | S3 `deploy/config/twin.env` (rendered by Terraform) | every start |
| App bundle (`exts/`, `data/dt_data.json`, `data/cameras.json`, `dashboard/dist`, `VERSION`) | S3 `artifacts/twin-app.tar.gz`, uploaded by `twin-ctl.sh upload-app` | every start, only if its ETag changed |
| Stage (`supermarket_stage_v1.zip`, ~830 MB, from the GitHub release) | S3 `artifacts/supermarket_stage.zip`, uploaded once by `twin-ctl.sh upload-stage` | every start, only if changed |
| Dashboard password | Secrets Manager `<prefix>/dashboard-password` | `twin-prepare.sh` reads it and makes a bcrypt hash with Caddy. Only the hash goes to disk (`/opt/twin/run/auth.caddy`, mode 0600) |
| NGC API key (optional) | Secrets Manager `<prefix>/ngc-api-key` | `docker login nvcr.io` (user `$oauthtoken`) |
| AWS credentials | **None on disk.** EC2 instance role (IMDSv2 only) | |

**Why S3 and not GitHub:**
- The instance never gets GitHub credentials.
- The account owner does not need access to the private repo.
- The bucket blocks public access, enforces TLS, encrypts with SSE-S3 and keeps versions.

**About the password:**
- Leave `dashboard_password` unset in Terraform and set the password with `twin-ctl.sh set-password`. If it is set as
  a Terraform variable, it is also stored in the Terraform state.
- The password needs at least 12 characters.

## 6. Start / stop on demand
- **`deploy/aws/scripts/twin-ctl.sh start`** runs on the owner's laptop. It:
  1. calls `ec2 start-instances` and waits for `running`;
  2. waits for `https://<host>/healthz`;
  3. polls `twin-ready.sh` through SSM Run Command until Isaac Sim logs `placeholder data:` (the same ready signal
     `start_all.sh` uses);
  4. prints the URL.
- **`twin-ctl.sh stop`** backs up `data/` and calls `ec2 stop-instances`. GPU billing stops. EBS and the EIP keep
  billing.
- **Three safety nets against a forgotten instance:**
  1. **Max runtime:** every start schedules `shutdown -P +<max_runtime_hours×60>` (default 4 h).
     - The instance is set to `instance_initiated_shutdown_behavior = stop`, so it stops; it is not terminated.
     - `twin-ctl.sh extend <h>` moves the deadline.
     - A `restart` resets the deadline to `max_runtime_hours` from the restart.
  2. **Nightly stop:** an EventBridge Scheduler universal target `arn:aws:scheduler:::aws-sdk:ec2:stopInstances` stops
     the instance at 22:00 Asia/Kolkata
     ([universal targets](https://docs.aws.amazon.com/scheduler/latest/UserGuide/managing-targets-universal.html)).
  3. **Budget:** optional AWS Budget e-mail alerts (`budget_monthly_usd`).
- **Why not Lambda:** a Lambda function for start/stop is not needed. The owner already uses the AWS CLI, and the
  scheduler covers the automatic stop without any code to maintain.

**Startup times (estimates, UNVERIFIED on AWS):**
- First start of a new instance: package install and reboot (~5-10 min), then image pull of ~7.6 GB compressed plus
  the stage download, then the first Isaac Sim start with shader compilation. NVIDIA says the warm-up *"may take
  15 minutes or longer"*.
- Later starts reuse the image and the caches on the EBS volume. Locally the twin is ready in 30 s to 2 min.

## 7. Logging and monitoring
- **CloudWatch Logs** group `/<prefix>/twin` (default 30-day retention), via the Docker `awslogs` driver:
  - stream `<instance-id>/isaac` holds the Kit / Isaac Sim stdout, including `[perf]` FPS lines and `[twin]` bridge
    lines;
  - stream `<instance-id>/caddy` holds the JSON access log (user name, path, status).
- Follow the logs with `twin-ctl.sh logs [isaac|caddy]`.
- Kit's own log files persist on the host in `/opt/twin/cache/logs`.
- The first-boot log is `/var/log/twin-bootstrap.log`.
- Unit status: `systemctl status twin.service`, through `twin-ctl.sh shell`.
- `docker logs twin-isaac` still works on the host (Docker's dual logging; `twin-ready.sh` relies on it).
  **UNVERIFIED** with the awslogs driver on this exact Docker version. If it does not work, `twin-ready.sh` must read
  Kit's log file in `/opt/twin/cache/logs` instead.

## 8. Backup of the `data/` files
- **What the twin writes:** `data/cameras.json` (the "Save camera" view) and `data/store_lights.json` (dimmer
  level). `data/dt_data.json` comes from the app bundle.
- **How it is backed up:** `twin-data.sh backup` uploads changed `data/*.json` to `s3://<bucket>/backups/data/`.
  - It runs every 15 min (`twin-backup.timer`), after every stop (`twin.service` `ExecStopPost`, including the
    automatic stops) and on `twin-ctl.sh stop`.
  - Bucket versioning keeps old versions for `backup_noncurrent_days` (default 90).
- **How it is restored:** on the first start of a **new** instance (for example after
  `terraform apply -replace`), `cameras.json` and `store_lights.json` are restored from the backup.
- A new app bundle keeps the running twin's `cameras.json` / `store_lights.json`.
  - To ship new default camera views, delete `backups/data/cameras.json` and the instance's
    `/opt/twin/app/data/cameras.json` first.
- Everything else on the instance can be rebuilt (OS, image, caches). Snapshots are not needed.

## 9. Runbook for the account owner

**Prerequisites on your computer:**
- AWS CLI v2 configured for the account.
- Terraform >= 1.6, `jq`.
- For `twin-ctl.sh shell` only: the Session Manager plugin.

**From the developers you receive:**
- the app bundle `twin-app-<version>.tar.gz`, built with `deploy/aws/scripts/package_release.sh`;
- the stage zip `supermarket_stage_v1.zip` (see the open question on asset licensing in section 15);
- this repo's `deploy/aws/` folder.

1. **Quota:** in Service Quotas (ap-south-1), check that "Running On-Demand G and VT instances" is at least 8. If
   not, request an increase and wait for approval.
2. **Configure:**
   ```bash
   cd deploy/aws/terraform
   cp terraform.tfvars.example terraform.tfvars
   ```
   Edit `terraform.tfvars`:
   - `allowed_cidrs` = the public IP of every viewer location (`curl https://checkip.amazonaws.com`);
   - optionally `domain_name` (+ `route53_zone_id`, `acme_email`);
   - `create_instance = false`.
3. **Phase 1 - storage, secret, logs:**
   ```bash
   terraform init && terraform apply
   ```
4. **Password and artifacts:**
   ```bash
   ../scripts/twin-ctl.sh set-password                      # prompt, >= 12 characters
   ../scripts/twin-ctl.sh upload-stage ~/supermarket_stage_v1.zip
   ../scripts/twin-ctl.sh upload-app   ~/twin-app-<version>.tar.gz
   ```
5. **Phase 2 - the GPU instance:** set `create_instance = true`, then run `terraform apply`. Note the outputs
   `dashboard_url` and `public_ip`.
   - With a domain but no `route53_zone_id`, create an **A record** `domain_name -> public_ip` now. The certificate is
     issued once DNS resolves.
6. **First start:** the instance boots, installs packages, reboots and starts the twin by itself. Watch it with:
   ```bash
   ../scripts/twin-ctl.sh status      # repeat; or: twin-ctl.sh logs isaac
   ```
   The first start can take 30+ minutes.
7. **Open `dashboard_url` in Chrome or Edge** and log in with `dashboard_user` and the password.
   - Without a domain, the browser warns about the self-signed certificate. Accept it once for this address.
8. **Stop it:** `../scripts/twin-ctl.sh stop`.

**For each demo:**
- `twin-ctl.sh start`, then open the URL, then `twin-ctl.sh stop`.
- If the demo runs longer than 4 h: `twin-ctl.sh extend 2`.

**Common changes:**

| Change | How |
|---|---|
| New app version | `twin-ctl.sh upload-app <tgz>`, then `twin-ctl.sh restart` (or the next start) |
| New password | `twin-ctl.sh set-password`, then `twin-ctl.sh restart` |
| New viewer IP | Add it to `allowed_cidrs`, then `terraform apply` (takes effect immediately) |
| Instance type, Kit args, images, max runtime | Edit `terraform.tfvars`, then `terraform apply`, then `twin-ctl.sh restart`. An instance type change needs the instance stopped (Terraform handles it) |
| Changed systemd units | `twin-ctl.sh shell`, then `sudo /opt/twin/deploy/bootstrap.sh --units` |

### Acceptance test (first deployment)
1. `twin-ctl.sh status` reports `isaac: READY`.
2. The dashboard loads after the password prompt. A wrong password gives 401. `/healthz` works without a password.
3. **The video plays and `dtState` arrives** (panels fill, about once a second). Click a shelf: the twin glides there
   (`dtCommand`) and the selected-object card fills (`dtSelection`).
   - **This also confirms two UNVERIFIED points:** that browsers send the basic-auth credentials on the WebSocket
     upgrade, and that Kit's signalling works behind the `/signal` proxy.
4. A second browser window shows the "already being watched" message.
5. `twin-ctl.sh stop`, then `twin-ctl.sh start`: the saved camera views are still there.
6. CloudWatch shows both log streams. `s3://<bucket>/backups/data/` contains `store_lights.json` after a dimmer
   change.
7. Test from the client's real network (office Wi-Fi or VPN). **UDP 47998 must be allowed outbound** (see the known
   limits).

## 10. Rollback
- **App bundle:** the bucket keeps versions. Copy the previous version back, then `twin-ctl.sh restart`:
  ```bash
  aws s3api list-object-versions --bucket <bucket> --prefix artifacts/twin-app.tar.gz
  aws s3api copy-object --bucket <bucket> --key artifacts/twin-app.tar.gz \
      --copy-source "<bucket>/artifacts/twin-app.tar.gz?versionId=<old-version-id>"
  ```
  The previous unpacked app is also kept on the instance as `/opt/twin/app.prev`.
- **Instance scripts / config:** `git checkout <previous commit> -- deploy/aws`, then `terraform apply`, then
  `twin-ctl.sh restart`.
- **Isaac Sim / Caddy image:** set `isaac_sim_image` / `caddy_image` back to the previous digest, then
  `terraform apply`, then restart.
- **Broken host:**
  ```bash
  terraform apply -replace='aws_instance.twin[0]'
  ```
  This creates a fresh instance (same EIP and bucket; data files are restored from the backup). The first start is
  slow again.
- **Remove everything:** `terraform destroy`.
  - The bucket is protected (`force_destroy = false`). Empty it first, including all versions, if you really want to
    delete it.
  - The secrets have a 7-day recovery window.

## 11. Required app-code changes (checklist for the developers - NOT done in this package)
Only files under `deploy/` and `docs/deploy/` were added. The application must change as follows before the cloud
dashboard can work.

- [ ] **1. Signalling through the HTTPS origin (blocker).** `dashboard/src/twin/streamClient.ts` now always uses
  `signalingServer = location.hostname`, `signalingPort = 49100`, no path.
  - On an `https://` page, ov-web-rtc would open `ws://host:49100`. Browsers block that as mixed content, and 49100 is
    not open in the security group anyway.
  - ov-web-rtc 6.7.0 builds the URL as `(secure ? "wss" : "ws")://server:port[/signalingPath]/sign_in?...` and uses
    `secure` when `signalingPort === 443 || forceWSS` (checked in the package source:
    `isSecure(){return!(443!==this._props.signalingPort&&!this._props.forceWSS)}`, plus the `DirectConfig` typings
    for `signalingPath` and `forceWSS`).
  - Proposed change: add the options `signalingPath` / `forceWSS`, and choose defaults from the page.
    ```ts
    // in the StreamClient constructor (sketch)
    const params = new URLSearchParams(window.location.search);
    const https = window.location.protocol === 'https:';
    const envPort = Number(import.meta.env.VITE_TWIN_SIGNALING_PORT) || undefined;
    this.opts.signalingPort = options.signalingPort
        ?? (Number(params.get('signalPort')) || envPort || (https ? Number(window.location.port) || 443 : 49100));
    this.opts.signalingPath = options.signalingPath
        ?? params.get('signalPath') ?? import.meta.env.VITE_TWIN_SIGNALING_PATH ?? (https ? '/signal' : '');
    // DirectConfig: signalingPath: this.opts.signalingPath || undefined, forceWSS: https
    ```
  - Local development (`http://localhost:5174`) must keep working unchanged.
  - `package_release.sh` refuses to build until `streamClient.ts` mentions `signalingPath`. It sets
    `VITE_TWIN_SIGNALING_PORT=443` and `VITE_TWIN_SIGNALING_PATH=/signal` at build time.
- [ ] **2. Error text.** `classifyStartError()` says "Is Isaac Sim running (scripts/run_stream.sh)?". Make it neutral
  for the cloud, for example "The digital twin is not running - start it (twin-ctl.sh start) and reload".
- [ ] **3. Test basic auth with the WebSocket** in Chrome, Edge, Firefox and Safari (acceptance step 3).
  - If a browser does not send the credentials on the `wss://` upgrade (UNVERIFIED), switch to cookie-based auth for
    `/signal`, for example a Caddy `forward_auth` or a signed cookie set after the page login.
- [ ] **4. Optional: stream size for the L40S.** `width / height / fps` default to 1280x720 at 30, tuned for the
  laptop. On g6e, 1920x1080 is probably fine (UNVERIFIED; it raises the bitrate and the data-transfer cost).
- [ ] **5. Optional: render profile.** The uncommitted extension 1.17 in the main checkout adds
  `stream_render_profile = "showcase"` "for stronger GPUs (AWS)". Once committed, set it with
  `kit_extra_args = "--/exts/hover.extension.python/stream_render_profile=showcase"`. No code change is needed here.
- [ ] **6. Commit `dashboard/`, `scripts/run_stream.sh` etc. to the branch that will be packaged.**
  `package_release.sh` packs the working tree.
- [ ] **7. README.** Add a "Cloud (AWS)" section pointing to this document.
- **No change is needed in the Kit extension.**
  - `--/app/livestream/publicEndpointAddress` and `--/app/livestream/port` are command-line settings.
  - `paths.py` resolves the repo from its own location. The repo is mounted at `/twin`, so the stage is at
    `/twin/stage` and data at `/twin/data`.
  - The extension writes only `data/cameras.json` and `data/store_lights.json`, and that mount is writable.
  - The extension folder is mounted **read-only**. Python then skips `__pycache__`. If Kit needs to write anything
    else there (UNVERIFIED), change `/opt/twin/app:/twin:ro` to `:rw` in `docker-compose.yml`.

## 12. Security checklist
- [x] No secrets in git, Terraform files or user-data. The password and NGC key are in Secrets Manager. Only a bcrypt
  hash is on disk (mode 0600).
- [x] Security group:
  - 443/tcp and 47998/udp from `allowed_cidrs` only;
  - 80/tcp to the world only for the Let's Encrypt challenge with a domain;
  - 49100 never exposed;
  - no SSH by default (SSM Session Manager instead).
- [x] HTTPS everywhere. HTTP redirects to HTTPS (308). The dashboard, `/data/dt_data.json` and the signalling are
  all behind the password, except `/healthz` ("ok"). The `Authorization` header is not forwarded to Kit.
- [x] IMDSv2 required (hop limit 1). Instance role with least privilege:
  - read `deploy/`, `artifacts/`, `backups/`; write `backups/` only;
  - read the two secrets;
  - write to the one log group;
  - plus `AmazonSSMManagedInstanceCore`.
- [x] Encryption: EBS encrypted. The S3 bucket is private (Block Public Access, BucketOwnerEnforced), denies non-TLS
  access, uses SSE-S3 and is versioned.
- [x] Images pinned by digest. NVIDIA driver updates are held back from unattended upgrades. Ubuntu security updates
  stay on (unattended-upgrades default).
- [x] Opted out of NVIDIA telemetry: `PRIVACY_CONSENT` is not set.
- [ ] **Owner:**
  - keep `allowed_cidrs` tight;
  - use a long password and rotate it after demos with external guests;
  - store the Terraform state safely: it contains resource IDs, and the password too if it was passed as a variable.
    An S3 backend with encryption is recommended.
- [ ] **Owner:** enable the budget alert and activate the `Project` cost allocation tag.
- **Known residual risks:**
  - The containers use host networking, so the Isaac Sim process could reach the instance metadata service and use
    the instance role (same trust level as the host).
  - Basic auth has no lockout or rate limit. Caddy uses bcrypt, cost 14 by default.
  - The self-signed certificate mode trains users to click through warnings. Prefer a domain.

## 13. Known limits
- **One viewer at a time.** This is the Kit livestream in Isaac Sim 5.0 (see `docs/DASHBOARD_CONTRACT.md`). A second
  viewer sees "already being watched".
- **UDP 47998 must be reachable from the viewer.**
  - Networks that block outbound UDP (some corporate firewalls or proxies) get no video.
  - Isaac Sim 5.0 does not support changing the livestream ports. NVIDIA staff on the
    [NVIDIA forum](https://forums.developer.nvidia.com/t/specify-ports-when-running-on-a-remote-machine/342701),
    2025-08-21: *"We currently do not support changing of the live-streaming ports in Isaac Sim 5.0."*
  - **TURN relay:** ov-web-rtc has an `iceServerConfiguration` option. Whether Kit 107.3's livestream works through a
    TURN relay is **UNVERIFIED**, so no TURN server is included. Test from the client network early.
- **Latency:** the stream comes from Mumbai. Viewers far away get higher input latency.
- **No high availability.** It is one instance in one AZ. If the AZ has no g6e capacity at start time, the start fails
  with `InsufficientInstanceCapacity`. Retry later, or move the subnet to another AZ (`availability_zone`, which
  recreates the instance).
- **Startup time:** minutes, not seconds. Start the twin before the meeting.
- **All store data is simulated.** No customer or sensor data leaves the instance. The twin only sends the simulated
  `dtState` to the viewer.
- **Isaac Sim 5.0.0 status:** the live 5.0.0 documentation is no longer online (404 on 2026-10-15; we cite archived
  copies), and NVIDIA marks 5.1.0 as "no longer supported". Plan an upgrade path to a supported Isaac Sim release.
  The extension targets 5.0 / Kit 107.3.

## 14. What was validated and what was not

| Check | Result |
|---|---|
| `terraform fmt` + `terraform validate` (Terraform 1.16.6, AWS provider 6.69.0, `init -backend=false`) | **Passed** |
| User-data template rendered with `terraform console`, then shellcheck | **Passed** |
| `shellcheck` 0.11.0 on all scripts (`deploy/aws/instance/*.sh`, `deploy/aws/scripts/*.sh`) | **Passed** (no findings) |
| `caddy validate` (Caddy 2.11.4) in both modes: IP + `tls internal`, and domain + ACME e-mail | **Passed** |
| Caddy run locally (high ports, fake upstream instead of Kit) | **Passed**: `/healthz` 200 without auth; 401 without or with a wrong password; dashboard and SPA fallback; `/data/dt_data.json`; `/signal/sign_in?...` arrives upstream as `/sign_in?...` without the `Authorization` header; HTTP to HTTPS 308 |
| `caddy hash-password` from stdin | Works; needs a trailing newline, which the script sends |
| `docker compose config` (Compose 2.40.3, sample env) | **Passed** |
| Isaac Sim image tag / digest / entrypoint / ports, anonymous pull | Checked against the nvcr.io registry API (manifest + config). **Not pulled** (7.6 GB) |
| `terraform plan` / `apply`, anything on AWS | **Not run.** No AWS credentials here, by design |
| Isaac Sim in the container, WebRTC through the proxy, basic auth on the WebSocket, Kit behind `publicEndpointAddress` with an EIP | **Not run.** Isaac Sim was not started on this machine (rule). These are covered by the acceptance test |
| Dashboard build for the cloud | Not run (needs the app-code change in section 11) |

## 15. Open questions

**For the AWS account owner:**
1. Is the vCPU quota "Running On-Demand G and VT instances" in ap-south-1 at least 8, and will you request it?
2. Domain: can you provide a DNS name (Route 53 zone or another DNS provider) for a trusted certificate? Without one,
   viewers see a certificate warning.
3. Which public IPs or CIDRs will the viewers come from? Is outbound UDP 47998 allowed on the client's networks?
4. Where should the Terraform state live (local file or an S3 backend in your account)?
5. Company policies on tagging, KMS keys (we use SSE-S3 / default EBS encryption), CloudTrail or GuardDuty, and
   allowed regions or instance types.
6. Do you accept the NVIDIA Omniverse License Agreement for the Isaac Sim container (linked from NVIDIA's
   [container docs](http://web.archive.org/web/20260426163955/https://docs.isaacsim.omniverse.nvidia.com/5.0.0/installation/install_container.html))? `ACCEPT_EULA=Y` is set on your behalf in `docker-compose.yml`. The licence terms for commercial or
   client demos must be checked by you. We did not review them.
7. A budget alert e-mail address and a monthly limit?

**For the project owner (user):**
1. **Asset licence:** the README says the stage *"contains third-party Unreal assets - do not redistribute"*.
   Uploading the stage zip to the client's AWS account may count as redistribution. Please confirm the licence allows
   it.
2. Choose the instance: g6e.2xlarge (NVIDIA-documented, about $2.95 per demo-hour) or benchmark g6.2xlarge (about
   $1.45 per demo-hour) first?
3. Who builds and delivers the app bundle (`package_release.sh`) after the streamClient change, and from which
   branch? `feature/extension_edit` currently holds the code, and extension 1.17 is uncommitted.
4. Isaac Sim 5.0.0 docs are offline and 5.1 is marked unsupported. Should an upgrade be planned before the client
   relies on it long-term?
5. Is 1280x720 at 30 fps enough on AWS, or should it be 1080p (more bandwidth and cost)?

## 16. Files

```
deploy/aws/
  terraform/        versions.tf, variables.tf, main.tf (VPC, SG, EC2, EIP, DNS), storage.tf (S3, objects,
                    secrets, logs), iam.tf, ops.tf (nightly stop, budget), outputs.tf,
                    user_data.sh.tftpl, twin.env.tftpl, terraform.tfvars.example, .terraform.lock.hcl
  instance/         (copied to S3 by Terraform, run on the instance)
    bootstrap.sh        first boot: driver, Docker, NVIDIA Container Toolkit, units, reboot
    twin-sync-deploy.sh refresh scripts + config from S3 before each start
    twin-prepare.sh     before each start: IMDS, bundle/stage, restore, password hash, compose env, auto-stop
    docker-compose.yml  Isaac Sim 5.0.0 (official image) + Caddy
    twin-entrypoint.sh  inside the Isaac Sim container: runheadless.sh with the twin's arguments
    Caddyfile           HTTPS, basic auth, /signal proxy, dashboard, dt_data.json
    twin-data.sh        backup / restore of data/*.json
    twin-ready.sh       ready check ("placeholder data:")
    systemd/            twin.service, twin-backup.service, twin-backup.timer
  scripts/
    package_release.sh  (developer) build the app bundle
    twin-ctl.sh         (account owner) start / stop / status / extend / logs / upload / password / shell
docs/deploy/AWS_DEPLOYMENT.md  this document
```
