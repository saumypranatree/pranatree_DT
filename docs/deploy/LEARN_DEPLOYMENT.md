# Learn the deployment, step by step (no AWS account needed until Lab 4)

This guide teaches you how the digital twin runs "in the cloud" by rebuilding the cloud setup piece by piece, on
your own laptop first. **You type every command.** Each step says what the command does and what you should see.
If something looks different, copy the output to Claude and we fix it together.

The real cloud design is in `docs/deploy/AWS_DEPLOYMENT.md`. The real cloud files are in `deploy/aws/`. The labs
use **the same files**, so what you learn here is exactly what runs on AWS.

| Lab | You learn | Needs |
|---|---|---|
| 1. The front door | Web server (Caddy): HTTPS, password, reverse proxy, the cloud build of the dashboard | Docker (you have it) |
| 2. Containers | `docker compose`; Isaac Sim itself in NVIDIA's container, exactly like on the server | NVIDIA Container Toolkit (sudo), ~40 GB free disk |
| 3. Infrastructure as code | Terraform against LocalStack (a fake AWS on your laptop): S3, secrets, logs | Terraform, LocalStack |
| 4. The real thing | AWS account, budget, quota, the runbook, test, stop, clean up | AWS account, ~$3-6 per test run |

> Status (2026-10-16):
> - **Lab 1:** written and tested on this laptop by you. 401 / 502 / 200 / 308 all as expected.
> - **Lab 2:** written. These parts are tested on this laptop: the Compose file with the lab override, the
>   app bundle, and the folder layout. These parts come from NVIDIA's documentation, fetched 2026-10-16, and are not yet run
>   here: the NVIDIA Container Toolkit install and Isaac Sim in its container. We check those together while you do it.
> - **Labs 3-4:** written and tested before you start each.

---

## Words you will meet

| Word | Meaning |
|---|---|
| **Server** | A computer that waits for requests from other computers (browsers) and answers them |
| **Port** | A numbered "door" on a computer. 443 = HTTPS websites, 80 = plain HTTP, 49100 = Isaac Sim's stream signalling, 47998 = the video itself |
| **HTTPS / TLS certificate** | Encryption between the browser and the server. The certificate proves the server's identity (the padlock in the browser) |
| **Reverse proxy** | A server in front of other programs. It receives every request and forwards each one to the right program inside |
| **Caddy** | The web server we use as reverse proxy. It gets HTTPS certificates by itself |
| **Basic auth** | The browser's built-in username + password prompt |
| **bcrypt hash** | A one-way scrambled form of the password. The server stores only the hash, never the password |
| **Docker image / container** | Image = a packaged program with everything it needs. Container = a running copy of an image |
| **WebRTC** | How the video gets from Isaac Sim to the browser. First a "signalling" chat over a WebSocket (port 49100, through Caddy), then the video over UDP 47998 |
| **WebSocket (ws / wss)** | A connection that stays open for messages both ways. wss = the encrypted version, required on HTTPS pages |

---

## Lab 1: the front door (Caddy) - about 30 minutes

### What you build

```
 Chrome ──https://localhost (443)──►  Caddy (Docker container, same image + Caddyfile as AWS)
                                        ├─ asks for the password (basic auth)
                                        ├─ /               → the dashboard, built like the cloud build (1080p)
                                        ├─ /data/...       → data/dt_data.json
                                        └─ /signal/...     → Isaac Sim 127.0.0.1:49100 (stream signalling)
 Chrome ◄──────────── video over UDP 47998 ─────────────── Isaac Sim (your twin, running as usual)
```

On AWS it is the same picture. The only differences: the address is the server's public IP or domain instead of
`localhost`, and Isaac Sim runs in a container (that is Lab 2).

### Step 0 - open a terminal and set two shortcuts

```bash
export REPO=~/pranatree_work/hover.extensio.python
export CADDY_IMAGE='caddy:2.11.4@sha256:0c994536bddb66445885237f1a5dcc1916bccea922661c76b4e9fc24061f9b52'
mkdir -p ~/twin-lab/lab1 && cd ~/twin-lab/lab1
```
- `export` makes a variable for this terminal, so you can write `$REPO` instead of the long path. If you open a new
  terminal, run these lines again.
- `CADDY_IMAGE` is the exact Caddy version the cloud uses. `@sha256:...` pins it to one exact file, so nobody can
  swap it.
- `~/twin-lab/lab1` is your practice folder, outside the repo, so nothing in the project changes.

### Step 1 - start the twin, then close every dashboard tab

```bash
$REPO/scripts/start_all.sh --no-open
```
Wait for `twin ready`. Then **close every browser tab with localhost:5174**. Only one viewer can watch the twin, and
in this lab Chrome will watch it through Caddy instead.

### Step 2 - download Caddy (the Docker image)

```bash
docker pull "$CADDY_IMAGE"
```
You should see `Status: Downloaded newer image` or `Image is up to date`. The image is small (tens of MB).

### Step 3 - build the dashboard the way the cloud does

```bash
cd $REPO/dashboard
VITE_TWIN_STREAM_HEIGHT=1080 npx vite build --outDir ~/twin-lab/lab1/dist --emptyOutDir
cd ~/twin-lab/lab1
```
- During development, Vite serves the dashboard live (port 5174). For a server, you **build** it once into plain
  files (`dist/`: HTML, JavaScript, CSS) that any web server can hand out.
- `VITE_TWIN_STREAM_HEIGHT=1080` asks the twin for a 1920 x 1080 stream, like the cloud build
  (`deploy/aws/scripts/package_release.sh`).
- You do not need to set the stream port: on an `https://` page, the dashboard automatically connects through the
  page's own address + `/signal` (`dashboard/src/twin/streamClient.ts`).
- At the end you should see `✓ built in ...`.

### Step 4 - make the password file

Pick a password with at least 12 characters (the cloud requires that). Then:
```bash
read -rs -p "Lab password: " PW; echo
HASH=$(printf '%s\n' "$PW" | docker run --rm -i "$CADDY_IMAGE" caddy hash-password --algorithm bcrypt); unset PW
printf 'basic_auth @protected {\n\tlearner %s\n}\n' "$HASH" > auth.caddy
cat auth.caddy
```
- `read -rs` asks for the password without showing it on screen, and keeps it out of your shell history.
- `caddy hash-password` turns it into a bcrypt hash. You should see a line starting with `learner $2a$14$...`.
- On AWS, `deploy/aws/instance/twin-prepare.sh` does exactly this, with the password from Secrets Manager.
- The user name is `learner`.

### Step 5 - start Caddy with the real cloud Caddyfile

```bash
docker run -d --name lab1-caddy --network host \
  -e TWIN_SITE_ADDRESS=https://localhost \
  -e TWIN_TLS="tls internal" \
  -e TWIN_CADDY_GLOBAL="" \
  -v $REPO/deploy/aws/instance/Caddyfile:/etc/caddy/Caddyfile:ro \
  -v ~/twin-lab/lab1/auth.caddy:/etc/caddy/auth.caddy:ro \
  -v ~/twin-lab/lab1/dist:/srv/dashboard:ro \
  -v $REPO/data:/srv/data:ro \
  "$CADDY_IMAGE"
```
Line by line:
- `-d` runs it in the background. `--name lab1-caddy` gives it a name for later commands.
- `--network host` lets the container use the laptop's ports directly (443, 80) and reach Isaac Sim on
  `127.0.0.1:49100`. On AWS it is the same.
- The three `-e` lines fill the placeholders in the Caddyfile:
  - `TWIN_SITE_ADDRESS`: the address the site answers on.
  - `TWIN_TLS="tls internal"`: Caddy makes its own certificate. On AWS without a domain it is the same; with a
    domain, Let's Encrypt issues a real one.
  - `TWIN_CADDY_GLOBAL`: an email for Let's Encrypt; not needed here.
- The `-v` lines map files from your laptop into the container: the **cloud Caddyfile itself**, your password file,
  the built dashboard and the data folder. `:ro` = read-only.

Open `$REPO/deploy/aws/instance/Caddyfile` in VS Code and read it now. Every block is explained in its comments.

Check that Caddy runs:
```bash
docker ps --filter name=lab1-caddy
docker logs lab1-caddy 2>&1 | tail -5
```
`docker ps` should say `Up ...`. Warnings about `certutil` or HTTP/2 on port 80 are normal.

### Step 6 - test it like a server engineer, with curl

```bash
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost/healthz                       # expect 200
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost/                              # expect 401
curl -sk -o /dev/null -w '%{http_code}\n' -u learner:wrongpassword https://localhost/      # expect 401
read -rs -p "Lab password: " PW; echo
curl -sk -o /dev/null -w '%{http_code}\n' -u "learner:$PW" https://localhost/              # expect 200
curl -sk -o /dev/null -w '%{http_code}\n' -u "learner:$PW" https://localhost/data/dt_data.json   # expect 200
curl -sk -o /dev/null -w '%{http_code}\n' -u "learner:$PW" "https://localhost/signal/sign_in?peer_id=test"
unset PW
curl -s -o /dev/null -w '%{http_code} -> %{redirect_url}\n' http://localhost/              # expect 308 -> https://localhost/
```
- `-k` accepts the self-made certificate. `-w '%{http_code}'` prints only the answer code.
- The codes: 200 = OK, 401 = "who are you?" (password missing or wrong), 308 = "go to the https address instead",
  502 = Caddy could not reach the program behind it.
- `/healthz` answers without a password on purpose: `twin-ctl.sh` uses it to check that the server is up.
- **The `/signal` line:** any code **except 502** means Caddy reached Isaac Sim (a plain curl is not a real stream
  client, so Isaac Sim may answer with an error code - that is fine). **502 means the twin is not running** - go back
  to step 1.

### Step 7 - watch the twin through the front door

1. Open **https://localhost** in Chrome.
2. Chrome warns "Your connection is not private". That is because of `tls internal`: the certificate was made by
   Caddy, not by a public authority. Click **Advanced → Proceed to localhost**. On AWS with a domain this warning
   disappears.
3. The login box appears: user `learner` + your password.
4. The dashboard loads and the twin video appears. It is now 1920 x 1080.
5. Check the twin's side of it:
   ```bash
   grep "stream client connected" $REPO/logs/twin.log | tail -1
   docker logs lab1-caddy 2>&1 | grep '/signal' | tail -2
   ```
   You should see the connection, and Caddy's log lines for `/signal/...` with your user name.

**What just happened:** the browser loaded the page over HTTPS. The dashboard opened the WebSocket
`wss://localhost/signal/sign_in?...` (encrypted, port 443). Caddy checked the password, removed it from the
request (`header_up -Authorization`, so Isaac Sim never sees it) and passed the request to `127.0.0.1:49100`. Isaac
Sim and the browser then agreed on the video and sent it over UDP 47998.

**This was the step nobody had tested yet:** that browsers send the password on the WebSocket and that Isaac Sim's
signalling works behind the `/signal` proxy. If the video plays, it works.

### Step 8 - clean up

```bash
docker rm -f lab1-caddy            # stop and delete the container (your files in ~/twin-lab stay)
$REPO/scripts/stop_all.sh          # optional: stop the twin
```

### Lab 1 troubleshooting

| You see | Meaning / fix |
|---|---|
| `bind: address already in use` in `docker logs lab1-caddy` | Another program uses port 443 or 80. Check with `sudo ss -ltnp \| grep -E ':(80\|443) '` |
| 502 everywhere on `/signal` | The twin is not running (step 1), or still loading - wait for `twin ready` |
| Page loads but "already being watched" / busy | A localhost:5174 tab is still open. Close it and reload |
| Login box keeps coming back | Wrong password. Redo step 4, then `docker restart lab1-caddy` |
| Video black but dashboard data arrives | Video goes over UDP 47998. It works on one laptop; on a server this is the firewall rule to check |

### What you learned, and where it is on AWS

| In this lab | On AWS |
|---|---|
| `docker run ... caddy` | `deploy/aws/instance/docker-compose.yml`, service `caddy` (Lab 2) |
| `https://localhost` + `tls internal` | `https://<Elastic IP>` + `tls internal`, or your domain + Let's Encrypt |
| `auth.caddy` made by hand | `twin-prepare.sh` makes it from the Secrets Manager password |
| `npx vite build` with 1080p | `package_release.sh` builds the app bundle |
| `-v .../dist:/srv/dashboard` | The app bundle unpacked on the server, then the same mount |
| Port 443 free on the laptop | Security group: 443/tcp + 47998/udp open only for `allowed_cidrs` |

---

## Lab 2: containers - the whole server on your laptop (about 1-2 hours, mostly waiting for downloads)

### What you build

In Lab 2, **your laptop plays the AWS server.** You do by hand what the server's scripts do by themselves, with
the **same files**. Only the logging changes (the laptop has no CloudWatch).

```
 your repo ──package_release.sh──► twin-app-<version>.tar.gz ─┐
 stage zip ───────────────────────────────────────────────────┤  (on AWS: uploaded to S3, then twin-prepare.sh)
                                                              ▼
 /opt/twin/  (exactly the server's layout)
   app/      ← bundle unpacked: exts/hover.extension.python, data/, dashboard/dist, VERSION
   stage/    ← Supermarket_Map.usd + Assets/
   deploy/   ← docker-compose.yml, Caddyfile, twin-entrypoint.sh  (from deploy/aws/instance/)
   run/      ← auth.caddy (password hash), compose.env (settings)
   cache/    ← Isaac Sim caches (created by Docker on first start)
                                                              │
 docker compose up  (same command as the server's twin.service)
   ├─ container twin-isaac : NVIDIA's unchanged isaac-sim:5.0.0 image + /opt/twin folders mounted in
   │                         → twin-entrypoint.sh → Isaac Sim + hover.extension.python
   └─ container twin-caddy : the Lab 1 front door, now started by Compose
```

New words:

| Word | Meaning |
|---|---|
| **Docker Compose** | Starts several containers together from one file (`docker-compose.yml`), instead of one long `docker run` each |
| **Bind mount (`volumes:`)** | A folder of the host computer shown inside a container. How your code gets into NVIDIA's image without changing the image |
| **NVIDIA Container Toolkit** | Lets containers use the GPU. Without it, Docker cannot see the RTX card |
| **Image digest (`@sha256:...`)** | The exact fingerprint of an image. Pins the version, so the server and your laptop run the identical image |

### Step 0 - shortcuts (new terminal? run these again)

```bash
export REPO=~/pranatree_work/hover.extensio.python
export ISAAC_IMAGE='nvcr.io/nvidia/isaac-sim:5.0.0@sha256:499e1fd7a3ffc68c6c6fff466d4a6a6dc9ab1573e0a28dbd5f100501ea64e410'
export CADDY_IMAGE='caddy:2.11.4@sha256:0c994536bddb66445885237f1a5dcc1916bccea922661c76b4e9fc24061f9b52'
mkdir -p ~/twin-lab/lab2 && cd ~/twin-lab/lab2
df -h /
```
- The two image names are copied from `deploy/aws/terraform/variables.tf`, so you use exactly what the server uses.
- `df -h /` shows free disk. You need about 40 GB free (Isaac Sim's image is a 7.6 GB download and much larger
  once unpacked).

### Step 1 - stop everything from Lab 1

```bash
docker rm -f lab1-caddy
$REPO/scripts/stop_all.sh
```
- Your laptop has one GPU with 8 GB: two Isaac Sims at the same time do not fit.
- Port 49100 (signalling) and 443 (Caddy) can only be used by one program each.

### Step 2 - install Docker Compose

```bash
sudo apt-get update
sudo apt-get install -y docker-compose-v2
docker compose version
```
- Your Docker comes from Ubuntu's `docker.io` package, which does not include Compose. `docker-compose-v2` is
  Ubuntu's Compose package (version 2.40.3 on Ubuntu 24.04, checked with `apt-cache policy` on 2026-10-16).
- Expect `Docker Compose version 2.40.3...`.

### Step 3 - let Docker use the GPU (NVIDIA Container Toolkit)

These commands are from NVIDIA's install guide
(docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html, fetched 2026-10-16;
version 1.20.1-1 is the latest in NVIDIA's package list that day). Run them one block at a time.

a) Prerequisites:
```bash
sudo apt-get update && sudo apt-get install -y --no-install-recommends \
   ca-certificates \
   curl \
   gnupg2
```

b) Add NVIDIA's package repository (a signing key, so apt trusts it, plus the repository address):
```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg \
  && curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | \
    sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
    sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
```

c) Install, pinned to one version (the same idea as the image digest):
```bash
sudo apt-get update
export NVIDIA_CONTAINER_TOOLKIT_VERSION=1.20.1-1
sudo apt-get install -y \
    nvidia-container-toolkit=${NVIDIA_CONTAINER_TOOLKIT_VERSION} \
    nvidia-container-toolkit-base=${NVIDIA_CONTAINER_TOOLKIT_VERSION} \
    libnvidia-container-tools=${NVIDIA_CONTAINER_TOOLKIT_VERSION} \
    libnvidia-container1=${NVIDIA_CONTAINER_TOOLKIT_VERSION}
```

d) Tell Docker about it, then restart Docker:
```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
docker info | grep -i runtimes
```
Expect `nvidia` in the runtimes list. Before, it was only `io.containerd.runc.v2 runc`.

e) Test (NVIDIA's sample workload):
```bash
sudo docker run --rm --runtime=nvidia --gpus all ubuntu nvidia-smi
```
You should see a table with **NVIDIA GeForce RTX 5060 Laptop GPU**. That table was printed **inside a container**:
the GPU is now available to containers. On AWS, `deploy/aws/instance/bootstrap.sh` does Steps 2 and 3 by itself.

### Step 4 - download Isaac Sim's container image (the big one)

```bash
docker pull "$ISAAC_IMAGE"
docker images | grep -E 'isaac-sim|caddy'
```
- This is NVIDIA's official image, the same one the server pulls. It takes a while (7.6 GB compressed).
- No login is needed: the image could be pulled anonymously when the AWS package was written.
- `docker images` shows its size on disk once unpacked.

### Step 5 - build the app bundle (what you would upload to AWS)

```bash
cd $REPO
deploy/aws/scripts/package_release.sh
ls -lh deploy/aws/dist/
tar -tzf deploy/aws/dist/twin-app-*.tar.gz | grep -E '^\./(VERSION|data/|exts/hover.extension.python/config/)' | head
cd ~/twin-lab/lab2
```
- The script builds the dashboard for the cloud (HTTPS port 443, `/signal`, 1080p) with `npm ci`. `npm ci`
  reinstalls the dashboard's packages, so it takes a couple of minutes.
- It then packs `exts/`, `data/dt_data.json`, `data/cameras.json` and `dashboard/dist` into one `.tar.gz` (about
  0.6 MB).
- **The 3D store is not inside.** It travels separately (Step 6).
- The file name contains the version from `git describe`. `-dirty` means you have uncommitted changes (your
  `cameras.json`).

### Step 6 - be the server: build /opt/twin by hand

On AWS, `twin-prepare.sh` does exactly this. Read it side by side: `$REPO/deploy/aws/instance/twin-prepare.sh`,
part 2 (app + stage) and part 5 (compose.env).

a) The folder, owned by you (so the rest needs no sudo):
```bash
sudo mkdir -p /opt/twin && sudo chown "$USER": /opt/twin
mkdir -p /opt/twin/app /opt/twin/stage /opt/twin/deploy /opt/twin/run
```

b) Unpack the app bundle:
```bash
tar -xzf $REPO/deploy/aws/dist/twin-app-*.tar.gz -C /opt/twin/app
mkdir -p /opt/twin/app/stage            # empty mount point for the stage (twin-prepare.sh line 65)
ls /opt/twin/app /opt/twin/app/exts
```
Expect `VERSION dashboard data exts stage`, and `hover.extension.python` inside `exts`.

c) Unpack the 3D store (on AWS it comes from S3; here from your local copy of the release zip):
```bash
unzip -q /home/saumy/Works/Unreal/For_Digitaltwin/supermarket_stage_v1.zip -d /opt/twin/stage
ls /opt/twin/stage
```
Expect `Assets  Supermarket_Map.usd`. twin-prepare.sh checks the same thing (line 75).

d) The server's files, straight from the repo:
```bash
cp $REPO/deploy/aws/instance/docker-compose.yml $REPO/deploy/aws/instance/Caddyfile \
   $REPO/deploy/aws/instance/twin-entrypoint.sh /opt/twin/deploy/
cp ~/twin-lab/lab1/auth.caddy /opt/twin/run/       # your Lab 1 password (user learner)
```

e) The settings file. On AWS, twin-prepare.sh writes it with the server's real public IP; here the "public IP" is
your own laptop:
```bash
cat > /opt/twin/run/compose.env <<EOF
TWIN_REGION='lab'
TWIN_LOG_GROUP='lab'
TWIN_INSTANCE_ID='laptop'
TWIN_PUBLIC_IP='127.0.0.1'
TWIN_ISAAC_IMAGE='$ISAAC_IMAGE'
TWIN_CADDY_IMAGE='$CADDY_IMAGE'
TWIN_KIT_EXTRA_ARGS=''
TWIN_SITE_ADDRESS='https://localhost'
TWIN_TLS='tls internal'
TWIN_CADDY_GLOBAL=''
EOF
cat /opt/twin/run/compose.env
```
The `TWIN_ISAAC_IMAGE` and `TWIN_CADDY_IMAGE` lines must show the full names with `@sha256:`. If they are empty,
run Step 0 again and redo this step.

f) The only lab-specific file: logs to Docker instead of AWS CloudWatch:
```bash
cat > ~/twin-lab/lab2/docker-compose.lab.yml <<'EOF'
# Lab 2 only: no AWS CloudWatch on the laptop -> normal Docker logs (docker logs twin-isaac / twin-caddy).
services:
  isaac:
    logging: !override
      driver: json-file
  caddy:
    logging: !override
      driver: json-file
EOF
```
`!override` means "replace the whole `logging:` block of the main file". Compose reads the files in order and merges
them; this was checked with `docker compose config` (Compose 2.40.3).

g) Look at what Compose will really run, with all values filled in:
```bash
docker compose --project-name twin --env-file /opt/twin/run/compose.env \
  -f /opt/twin/deploy/docker-compose.yml -f ~/twin-lab/lab2/docker-compose.lab.yml config | less
```
Find `image:`, `entrypoint:`, `volumes:`, `runtime: nvidia` and `logging: driver: json-file`. Press `q` to quit.

### Step 7 - start the server

```bash
docker compose --project-name twin --env-file /opt/twin/run/compose.env \
  -f /opt/twin/deploy/docker-compose.yml -f ~/twin-lab/lab2/docker-compose.lab.yml up -d
docker compose --project-name twin ps
```
- This is the server's start command (`deploy/aws/instance/systemd/twin.service`, line `ExecStart`) plus the lab
  file.
- `up -d` = start everything in the background. `ps` should list `twin-isaac` and `twin-caddy` as running.

### Step 8 - watch Isaac Sim start inside the container

```bash
docker logs -f twin-isaac
```
Look for these lines, in this order:
1. `[twin] public endpoint 127.0.0.1, extension folder /twin/exts ...` - twin-entrypoint.sh started.
2. `[ext: hover.extension.python-1.17.0] startup` - **your extension was loaded from outside the image**.
3. A line with `placeholder data:` - the store is simulated and ready. The server's ready check
   (`twin-ready.sh`) waits for exactly this line.

The **first start is slow** (shader caches are built: 10-30+ minutes is normal). Later starts are faster, because
the caches are kept in `/opt/twin/cache`. `Ctrl+C` stops *watching*; the container keeps running.

### Step 9 - use it

1. Open **https://localhost**, accept the certificate warning, and log in as `learner` with your Lab 1 password.
2. The twin should stream like in Lab 1. This time **everything** runs in containers, exactly like on AWS.
3. Look inside:
   ```bash
   docker exec twin-isaac ls /twin /twin/exts      # your bundle, as the container sees it
   docker exec twin-isaac nvidia-smi               # the GPU from inside the container
   docker stats --no-stream                        # CPU / memory of both containers
   ls /opt/twin/cache                              # caches that survive restarts
   ```

### Step 10 (optional) - option 2: build your own image

For your earlier question "should the repo go into Docker?", here is the other way, so you have seen both:
```bash
mkdir -p ~/twin-lab/lab2/image
cat > ~/twin-lab/lab2/image/Dockerfile <<EOF
FROM $ISAAC_IMAGE
COPY exts /twin/exts
COPY data /twin/data
EOF
docker build -t pranatree-twin:lab -f ~/twin-lab/lab2/image/Dockerfile /opt/twin/app
docker images | grep -E 'pranatree-twin|isaac-sim'
docker history pranatree-twin:lab | head -4
```
- `docker build` uses `/opt/twin/app` as the "build context" (the files `COPY` can see).
- `docker history` shows your two small layers on top of NVIDIA's big ones. On AWS, you would `docker push` this to
  ECR. The server would then pull it, and its compose file would use `image: pranatree-twin:<version>` and drop the
  `/opt/twin/app` mount.
- We keep option 1 for this project. This step is only so you have seen the difference.

### Step 11 - clean up

```bash
docker compose --project-name twin --env-file /opt/twin/run/compose.env \
  -f /opt/twin/deploy/docker-compose.yml -f ~/twin-lab/lab2/docker-compose.lab.yml down
docker image rm pranatree-twin:lab 2>/dev/null       # if you did Step 10
```
- Keep `/opt/twin` and the Isaac Sim image if you want to repeat the lab.
- To free all the space: `sudo rm -rf /opt/twin && docker image rm "$ISAAC_IMAGE"`.
- Your normal setup (`twin` / `twin-stop`) is unaffected and works as before. Stop the containers first.

### Lab 2 troubleshooting

| You see | Meaning / fix |
|---|---|
| `unknown or invalid runtime name: nvidia` | Step 3 d) was not done, or Docker was not restarted |
| `could not select device driver "nvidia" with capabilities: [[gpu]]` | Container Toolkit not installed or not configured (Step 3) |
| `bind source path does not exist: /opt/twin/...` | A folder from Step 6 is missing. Check `ls /opt/twin/*` |
| `twin-isaac` exits right away | `docker logs twin-isaac`. `TWIN_PUBLIC_IP is not set` = compose.env (Step 6e) |
| Caddy log `address already in use` | Lab 1's `lab1-caddy` or something else still holds port 443 (Step 1) |
| 502 on `/signal` | Isaac Sim not ready yet (Step 8), or crashed: `docker logs twin-isaac \| tail -50` |
| GPU out of memory / very slow | The native twin is still running (Step 1). Check `nvidia-smi` on the laptop |

### What you learned, and where it is on AWS

| In this lab | On AWS |
|---|---|
| `sudo apt-get install docker-compose-v2` + Container Toolkit | `deploy/aws/instance/bootstrap.sh` (first boot) |
| `docker pull $ISAAC_IMAGE` | Done by `docker compose up` on first start |
| `package_release.sh` | Same, then `twin-ctl.sh upload-app` (to S3) |
| `/opt/twin` built by hand | `twin-prepare.sh`, from S3, with checks + `app.prev` for rollback |
| `compose.env` with 127.0.0.1 | Written by `twin-prepare.sh` with the Elastic IP |
| `docker-compose.lab.yml` (local logs) | Not used: logs go to CloudWatch (`awslogs` driver) |
| `docker compose ... up -d` | `twin.service` (systemd) at boot / `twin-ctl.sh start` |
| `docker logs -f twin-isaac` | `twin-ctl.sh logs isaac` (CloudWatch) |

## Lab 3: Terraform with a fake AWS (coming)
Install Terraform and LocalStack. Then `terraform init / plan / apply / destroy` for the storage part of
`deploy/aws/terraform` (S3, Secrets Manager, logs). You see what Terraform creates, change a value, apply again,
and tear it all down. LocalStack cannot run a real GPU server; that is Lab 4.

## Lab 4: real AWS (when you have an account)
Create the account, MFA and a budget alert, request GPU quota, then follow `AWS_DEPLOYMENT.md` section 9 (runbook) +
the acceptance test, from the client's network too. Finish with `terraform destroy`, so it costs nothing afterwards.
