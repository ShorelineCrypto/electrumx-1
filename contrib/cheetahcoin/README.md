# ElectrumX Docker Guide for Cheetahcoin (`CHTA`)

Run a hardened Cheetahcoin ElectrumX server on `x86_64` (`amd64`) or `arm64` (`aarch64`) Linux using Docker Compose (recommended) or `docker run`.

## Security & Runtime Defaults

- **Non-root container user:** runs as `electrumx` (`UID 1000`, `GID 1000`).
- **`ALLOW_ROOT` disabled:** set to `""` (empty string). In ElectrumX, **any** non-empty value for `ALLOW_ROOT` — including `"0"` or `"false"` — enables running as root.
- **Loopback-only RPC:** `SERVICES` binds ElectrumX RPC strictly to `rpc://127.0.0.1:8007` instead of `0.0.0.0`.
- **Clean shutdown:** `STOPSIGNAL SIGTERM` is configured with a `2m` grace period in Compose so LevelDB flushes cleanly on stop/restart.
- **Read-only SSL mount:** `/opt/electrumx/ssl` is mounted read-only (`:ro`).

---

## 1. Prepare Host User & Directories

Create a non-login host user matching the container's `UID:GID` (`1000:1000`) and prepare the mounted directories:

```bash
# Skip if UID/GID 1000 already belongs to your dedicated electrumx user (check with: id 1000)
sudo groupadd -g 1000 electrumx
sudo useradd -m -u 1000 -g 1000 -s /usr/sbin/nologin electrumx

sudo mkdir -p /opt/electrumx/db-CHTA /opt/electrumx/ssl
sudo chown -R 1000:1000 /opt/electrumx/db-CHTA /opt/electrumx/ssl
sudo chmod 600 /opt/electrumx/ssl/privkey.pem   # after placing fullchain.pem & privkey.pem
```

Verify the user IDs:

```bash
id electrumx
# Expected: uid=1000(electrumx) gid=1000(electrumx) groups=1000(electrumx)
```

*(If UID/GID `1000` is already taken on your host, pick another unused ID and update `user:` in `docker-compose.yml` or pass `--user <UID>:<GID>` to `docker run`.)*

---

## 2. Obtain the Docker Image

Pull a prebuilt image from Docker Hub:

**x86_64 (`amd64`):**
```bash
docker pull shorelinecrypto/electrumx-chta:amd64
docker tag shorelinecrypto/electrumx-chta:amd64 electrumx-chta:latest
```

**arm64 (`aarch64`):**
```bash
docker pull shorelinecrypto/electrumx-chta:arm64
docker tag shorelinecrypto/electrumx-chta:arm64 electrumx-chta:latest
```

Or build from source inside `contrib/cheetahcoin/` (see `docker compose up -d --build` below):
```bash
docker build -t electrumx-chta .
```

> **Note:** The `Dockerfile` currently clones `https://github.com/ShorelineCrypto/electrumx-1` during build. Make sure any local patches are pushed to the cloned default branch before rebuilding, or update the `Dockerfile` to `COPY` from your local checkout.

---

## 3. Run with Docker Compose & `.env` (Recommended)

`contrib/cheetahcoin/docker-compose.yml` reads environment overrides from a local `.env` file in the same directory. Keeping credentials in `.env` avoids hardcoding secrets in `docker-compose.yml` or shell history.

### Create `.env`

```bash
cd contrib/cheetahcoin
cat <<'EOF' > .env
DAEMON_URL=http://youruser:yourpass@127.0.0.1:8546
REPORT_SERVICES=tcp://yourhost:10007,ssl://yourhost:10008,wss://yourhost:10009
EOF
chmod 600 .env
```

> **Security:** `.env` is ignored by `.gitignore`. Never commit `.env` or real RPC credentials to git.

### `.env` Variables

| Variable | Required | Default in `docker-compose.yml` | Description |
| --- | --- | --- | --- |
| `DAEMON_URL` | **Yes** | `http://youruser:yourpass@127.0.0.1:8546` | Full node RPC URL (`rpcuser`, `rpcpassword`, and `rpcport`, e.g. `8546`). |
| `REPORT_SERVICES` | **Yes** | `tcp://yourhost:10007,ssl://yourhost:10008,wss://yourhost:10009` | Public services advertised to wallets and peers. Replace `yourhost` with your domain name or public IP. |
| `SERVICES` | No | `tcp://:10007,rpc://127.0.0.1:8007,ssl://:10008,wss://:10009` | Listening interfaces/ports. Keep `rpc://` bound to `127.0.0.1`. If terminating TLS in host nginx instead, drop `ssl://` and `wss://` (e.g. `ws://127.0.0.1:10009`) and remove the `/ssl` volume mount. |

### Manage the Service

```bash
cd contrib/cheetahcoin

# Start using the pulled image:
docker compose up -d

# Or build from Dockerfile and start:
docker compose up -d --build

# Follow real-time logs:
docker compose logs -f

# Graceful restart (sends SIGTERM, e.g. after SSL certificate renewal):
docker compose restart

# Graceful stop and remove container (sends SIGTERM and waits up to 2m for LevelDB flush):
docker compose down
```

*(On older systems without the Docker Compose v2 plugin, install `docker-compose-plugin`.)*

---

## 4. Alternative: Run Directly with `docker run`

If you prefer not to use Compose, replace the credentials and hostname below:

```bash
docker run -d --name electrumx-chta --net=host \
  --restart unless-stopped \
  --user 1000:1000 \
  --security-opt no-new-privileges:true \
  --ulimit nofile=1048576:1048576 \
  -v /opt/electrumx/db-CHTA/:/db \
  -v /opt/electrumx/ssl:/ssl:ro \
  -e DAEMON_URL="http://youruser:yourpass@127.0.0.1:8546" \
  -e REPORT_SERVICES=tcp://yourhost:10007,ssl://yourhost:10008,wss://yourhost:10009 \
  electrumx-chta
```

Check status, logs, stop cleanly, and clean up:

```bash
docker ps
docker logs -f electrumx-chta
docker stop electrumx-chta        # sends SIGTERM (or: docker kill --signal="TERM" electrumx-chta)
docker rm electrumx-chta
```

---

## 5. SSL Certificate Renewal (Certbot Deploy Hook)

- Files under `/etc/letsencrypt/live/<domain>/` are symlinks pointing to `../../archive/<domain>/` (`root:root`, `0700`/`0600`), so mounting only `live/<domain>/` breaks the symlinks and non-root UID `1000` cannot read `privkey.pem`.
- ElectrumX loads SSL certificates **once at startup** and caches the SSL context, so the container must be restarted after renewal for the new certificate to take effect.

Instead of a manual crontab `cp`, create a Certbot deploy hook at `/etc/letsencrypt/renewal-hooks/deploy/electrumx.sh` (only runs when a certificate actually renews):

```bash
#!/bin/bash
set -euo pipefail

DOMAIN="YOUR_DOMAIN"
SSL_DIR="/opt/electrumx/ssl"

install -o electrumx -g electrumx -m 644 "/etc/letsencrypt/live/${DOMAIN}/fullchain.pem" "${SSL_DIR}/fullchain.pem"
install -o electrumx -g electrumx -m 600 "/etc/letsencrypt/live/${DOMAIN}/privkey.pem" "${SSL_DIR}/privkey.pem"

# Graceful restart (uses STOPSIGNAL SIGTERM)
docker restart electrumx-chta
```

Make it executable and test renewal hooks:

```bash
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/electrumx.sh
sudo certbot renew --dry-run --run-deploy-hooks
```

*(If you run both Cheetahcoin and Nengcoin on the same host, list both container names on the `docker restart` line: `docker restart electrumx-neng electrumx-chta`.)*

---

## 6. Crash Maintenance (`electrumx_compact_history`)

Occasionally ElectrumX may exit with a history overflow error such as:

```text
struct.error: 'H' format requires 0 <= number <= 65535
```

### Automatic Recovery (Built-In)

Newly built images from `contrib/cheetahcoin/Dockerfile` use `contrib/electrumx_entrypoint.py` as their `CMD`, which handles this automatically inside the container (no host cron job or Docker socket mount required):

- Streams `electrumx_server` logs normally and forwards `SIGTERM`/`SIGINT` cleanly so LevelDB flushes on stop/restart.
- When the server exits with `'H' format requires 0 <= number <= 65535`, it automatically runs `electrumx_compact_history` as the same non-root `electrumx` user (`1000:1000`) and restarts `electrumx_server` once compaction completes.
- Stops with a non-zero exit code if compaction fails or if overflow recurs immediately after compaction (preventing an infinite crash loop).

### Manual Recovery (Older Prebuilt Images)

If you are running an older image without `electrumx_entrypoint.py`, fix it **as non-root UID `1000:1000`** so LevelDB files are not overwritten as `root` (which would break the next non-root startup):

1. Stop/remove the exited container:
   ```bash
   cd contrib/cheetahcoin
   docker compose down
   ```
   *(If not using Compose: `docker ps -a` and `docker rm <CONTAINER_ID>`.)*

2. Run `electrumx_compact_history` against `/opt/electrumx/db-CHTA/` (this can take several minutes):
   ```bash
   docker run --rm --user 1000:1000 \
     -v /opt/electrumx/db-CHTA/:/db \
     electrumx-chta python3.10 electrumx_compact_history
   ```

3. Restart the server:
   ```bash
   docker compose up -d
   ```
