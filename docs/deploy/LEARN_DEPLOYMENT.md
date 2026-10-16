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

> Status: **Lab 1 is written and tested on this laptop** (HTTPS, password, dashboard, data file and redirect checked
> on 2026-10-16; the stream part is checked when you run it with the twin on). Labs 2-4 will be written and tested
> one by one, before you start each.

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

## Lab 2: containers (coming next)
`docker compose` for the whole stack. Then the NVIDIA Container Toolkit (sudo) and Isaac Sim 5.0.0 in NVIDIA's
official container, started by `deploy/aws/instance/twin-entrypoint.sh`, exactly as on the server. Needs ~40 GB
free disk (the image is a 7.6 GB download, larger once unpacked).

## Lab 3: Terraform with a fake AWS (coming)
Install Terraform and LocalStack. Then `terraform init / plan / apply / destroy` for the storage part of
`deploy/aws/terraform` (S3, Secrets Manager, logs). You see what Terraform creates, change a value, apply again,
and tear it all down. LocalStack cannot run a real GPU server; that is Lab 4.

## Lab 4: real AWS (when you have an account)
Create the account, MFA and a budget alert, request GPU quota, then follow `AWS_DEPLOYMENT.md` section 9 (runbook) +
the acceptance test, from the client's network too. Finish with `terraform destroy`, so it costs nothing afterwards.
