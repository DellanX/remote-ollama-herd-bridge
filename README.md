# Remote Ollama Herd Bridge

Lightweight Docker images and a small Python CLI for connecting remote Ollama nodes (e.g. Vast.ai GPU instances) into a local [Ollama Herd](https://github.com/geeks-accelerator/ollama-herd) deployment.

This project publishes:

| Image | Purpose |
|---|---|
| `ghcr.io/<owner>/remote-ollama-herd-node` | GPU Ollama node (Vast.ai-friendly). Serves Ollama on `11434`. |
| `ghcr.io/<owner>/remote-ollama-herd-bridge` | Local bridge/router-side client. Discovers a Vast.ai instance, opens an SSH tunnel, waits for readiness, then runs `herd-node` and its sidecar servers. |

> Replace `<owner>` with the GitHub owner (e.g. `dellanx`).

## Architecture

```text
+-------------------+            SSH tunnel            +-------------------+
| Local machine     |  localhost:11434 -> remote:11434  | Vast.ai instance  |
|                   | --------------------------------> |                   |
| bridge (rohb)     |                                   | node image        |
|  - identify       |                                   |  - sshd           |
|  - tunnel         |                                   |  - ollama serve   |
|  - herd-node      |                                   |  - GPU            |
+-------------------+                                   +-------------------+
```

The bridge (`rohb`) flow:

1. Resolve target (manual host/port, Vast.ai instance ID/label, or first running instance)
2. Start SSH local port-forward to the remote Ollama port
3. Wait until the tunneled Ollama API is ready (`/api/tags`)
4. Launch `herd-node` (from `ollama-herd`) pointed at `http://127.0.0.1:<LOCAL_PORT>`

Base Ollama serves all of its APIs (chat, embeddings, vision) on one port, `11434`, so only that port crosses the SSH tunnel. The additional ports used by ollama-herd's native sidecars are served by `herd-node` locally in the bridge container — see [Ports and embeddings](#ports-and-embeddings).

## Node image

Image: `ghcr.io/<owner>/remote-ollama-herd-node`

Provides:
- Ollama server (`ollama serve`)
- SSH server (for tunnel access)
- NVIDIA/Vast.ai base image compatibility

### Run locally

```bash
docker run --rm --gpus all -p 11434:11434 -p 2222:22 \
  ghcr.io/<owner>/remote-ollama-herd-node:latest
```

Ollama API: `http://localhost:11434`

### Vast.ai

Use the node image as the Vast.ai instance image. The bridge connects over SSH and forwards Ollama to the local machine.

## Bridge image

Image: `ghcr.io/<owner>/remote-ollama-herd-bridge`

Two variants are published (same image repo, different tags):

| Variant | Tags (example) | Contents |
|---|---|---|
| Base | `latest`, `vX.Y.Z` | `remote-ollama-herd-bridge` + base `ollama-herd` |
| Embedding | `embedding`, `vX.Y.Z-embedding` | Base + `ollama-herd[embedding]` extras (embedding/vector deps) |

The embedding variant is for deployments that need ollama-herd's embedding extra; the node image does not need ollama-herd.

### Run (auto-discover Vast.ai instance)

```bash
docker run --rm \
  -e VASTAI_API_KEY=... \
  -e ROUTER_URL=http://<herd-router>:11435 \
  -e NODE_ID=vast-node-1 \
  ghcr.io/<owner>/remote-ollama-herd-bridge:latest
```

### Run (explicit instance / label)

```bash
# by instance id
docker run --rm -e VASTAI_API_KEY=... -e VASTAI_INSTANCE_ID=12345678 ... ghcr.io/<owner>/remote-ollama-herd-bridge:latest

# by label (lowest id among running matches; use VASTAI_INSTANCE_INDEX for others)
docker run --rm -e VASTAI_API_KEY=... -e VASTAI_INSTANCE_LABEL=router ... ghcr.io/<owner>/remote-ollama-herd-bridge:latest
```

### Run (manual host/port, no Vast.ai API)

```bash
docker run --rm \
  -e VASTAI_HOST=1.2.3.4 \
  -e VASTAI_PORT=40222 \
  -e ROUTER_URL=http://<herd-router>:11435 \
  -e NODE_ID=vast-node-1 \
  ghcr.io/<owner>/remote-ollama-herd-bridge:latest
```

## Ports and embeddings

Base Ollama listens on a single port (`11434`; set with `OLLAMA_HOST`) and serves chat, `/api/embed`, `/api/embeddings`, vision models, and native Ollama image models there. **No extra ports need to be exposed on the node image or forwarded over SSH for Ollama-side embeddings or images.**

Ollama Herd's native sidecar servers are started by `herd-node` itself (inside the bridge container, not on the Vast.ai GPU node). Ports are **not negotiated**: they are derived from the port of `herd-node --ollama-host` — i.e. `ADVERTISE_PORT` (default `LOCAL_PORT`) — and advertised to the router in heartbeats. The router connects to them on the same host as the advertised node address.

| Port (default) | Offset | Server | Started when |
|---|---:|---|---|
| `11434` | base | Tunneled Ollama | Always (SSH `-L`) |
| `11435` | +1 | Herd router (`FLEET_PORT`) | Reserved — do not set `LOCAL_PORT` to this |
| `11436` | +2 | Image generation (`/api/generate-image`) | `mflux` / DiffusionKit binaries present (Apple Silicon only) |
| `11437` | +3 | Transcription (`/api/transcribe`) | `mlx-qwen3-asr` binary present (Apple Silicon only) |
| `11438` | +4 | Vision embeddings (`/api/embed-image`) | `embedding` image + vision weights cached (`herd-node pull-vision ...`) |
| `11439` | +5 | Native text embeddings (`nomic-embed-text`, rerank) | `embedding` image (`fastembed` / ONNX); auto-starts |

The bridge image already declares `EXPOSE 11434 11436 11437 11438 11439` and a volume at `/root/.fleet-manager` for ONNX model caches. Using the `:embedding` tag enables the native text embedding server on `11439` automatically; to enable vision embeddings, pre-cache a model (`docker run --rm -v herd-bridge-data:/root/.fleet-manager ghcr.io/<owner>/remote-ollama-herd-bridge:embedding herd-node pull-vision clip-vit-b32`) and mount that same volume into the bridge.

If the router runs in a different container/network, publish the sidecar ports too:

```yaml
services:
  router:
    image: ghcr.io/geeks-accelerator/ollama-herd:latest
    ports: ["11435:11435"]
    volumes: ["herd-router-data:/home/herd/.fleet-manager"]

  bridge:
    image: ghcr.io/<owner>/remote-ollama-herd-bridge:embedding
    ports:
      - "11434:11434"
      - "11436:11436"
      - "11437:11437"
      - "11438:11438"
      - "11439:11439"
    volumes: ["herd-bridge-data:/root/.fleet-manager"]
    environment:
      VASTAI_HOST: 1.2.3.4
      VASTAI_PORT: "40222"
      ROUTER_URL: http://router:11435
      NODE_ID: vast-node-1

volumes:
  herd-router-data:
  herd-bridge-data:
```

When the router and bridge share the same Docker network, host publishing is not required — the router can reach the bridge container's `11434` and `11436`–`11439` directly, and multiple bridges on one host can each use the same internal ports without colliding. If you change `LOCAL_PORT` (or `ADVERTISE_PORT`), the sidecar ports shift to `ADVERTISE_PORT + 2` … `ADVERTISE_PORT + 5` and the Compose mappings must be updated accordingly. Note that once a herd has embedded `nomic-embed-text` with the native fastembed backend (`11439`), switching back to Ollama's own model produces different vectors and requires re-embedding the index.

### Advertising the bridge to a remote router

`ADVERTISE_HOST` / `--advertise-host` sets the host or IP that `herd-node` reports to the router in its heartbeats; `ADVERTISE_PORT` / `--advertise-port` sets the port (default: `LOCAL_PORT`). ollama-herd has a single `--ollama-host` used both to dial Ollama locally and to advertise the node, so this address must be reachable **from the router and from the bridge itself** (loopback is only suitable when both run on the same host).

For example, with the herd router at `192.168.0.83:11435` and the bridge on `192.168.0.57:11534` (host networking, so `11534` is the port the SSH tunnel binds):

```bash
docker run --rm --network host \
  -e VASTAI_HOST=1.2.3.4 \
  -e VASTAI_PORT=40222 \
  -e LOCAL_PORT=11534 \
  -e ADVERTISE_HOST=192.168.0.57 \
  -e ROUTER_URL=http://192.168.0.83:11435 \
  -e NODE_ID=vast-node-1 \
  ghcr.io/<owner>/remote-ollama-herd-bridge:embedding
```

The bridge advertises `http://192.168.0.57:11534`, and `herd-node` binds its sidecars on `11536`–`11539` on that same interface. If the bridge container uses published ports instead of `--network host`, set `ADVERTISE_PORT` to the host port and publish `ADVERTISE_PORT` and `ADVERTISE_PORT + 2` … `ADVERTISE_PORT + 5` to the same ports on the host (the bridge must be able to reach its own host IP for the tunneled Ollama URL). For a full URL override, `--ollama-host` / `HERD_OLLAMA_HOST` takes precedence over `ADVERTISE_HOST` and `ADVERTISE_PORT`.

## Bridge configuration

### Discovery

| Variable | Description |
|---|---|
| `VASTAI_API_KEY` | Vast.ai API key (required for API discovery) |
| `VASTAI_INSTANCE_ID` | Select a specific instance |
| `VASTAI_INSTANCE_LABEL` | Select by label (running instances) |
| `VASTAI_INSTANCE_INDEX` | Index within label matches (default `0`) |
| `VASTAI_HOST` / `VASTAI_PORT` | Manual target override (skips API) |

### Tunnel

| Variable | Description | Default |
|---|---|---:|
| `SSH_USER` | SSH user | `root` |
| `SSH_IDENTITY_FILE` | Path to private key | |
| `SSH_PRIVATE_KEY` | Private key contents (written to temp file) | |
| `ROHB_SSH_DIR` | Directory for generated key file | `~/.ssh` |
| `LOCAL_HOST` | Local bind host | `0.0.0.0` |
| `LOCAL_PORT` | Local bind port | `11434` |
| `REMOTE_HOST` | Remote Ollama host | `localhost` |
| `REMOTE_PORT` | Remote Ollama port | `11434` |
| `WAIT_INTERVAL` | Seconds between readiness checks | `2` |
| `WAIT_MAX_RETRIES` | Max readiness attempts | `30` |

### Herd

| Variable | Description |
|---|---|
| `NODE_ID` | Node identifier |
| `ROUTER_URL` | Herd router URL (default router port is `11435`) |
| `ADVERTISE_HOST` | Host/IP reported to the herd router in heartbeats (CLI: `--advertise-host`; default `127.0.0.1`) |
| `ADVERTISE_PORT` | Port reported to the herd router in heartbeats (CLI: `--advertise-port`; default `LOCAL_PORT`) |
| `HERD_OLLAMA_HOST` | Full URL override passed to `herd-node` (CLI: `--ollama-host`); takes precedence over `ADVERTISE_HOST` / `ADVERTISE_PORT` |
| `LEARN_CAPACITY` | Enable adaptive capacity learning (`true`/`false`) |
| `LOG_LEVEL` | Log level (default `INFO`) |

## CLI (rohb)

The bridge image entrypoint is `rohb`. For local/dev use:

```bash
cd rohb
uv sync
uv run rohb --help
uv run rohb run --host 1.2.3.4 --port 40222 --router-url http://router:11435 --node-id my-node
```

Commands: `identify`, `tunnel`, `herd`, `run` (default: `run`).

## Development / validation

The test suite is pure Python and self-contained: no Vast.ai API key, no `sshd`, no GPU or external node. It validates the real installed `ollama-herd` CLI contract and the bridge's CLI/config/tunnel logic with external boundaries stubbed.

```bash
cd rohb
uv sync --extra dev
uv run pytest -q
```

Optional feature suites: `uv run pytest -q tests/test_herd.py`, `tests/test_cli.py`, `tests/test_tunnel.py`, `tests/test_config.py`.

CI runs the same suite on GitHub Actions (`.github/workflows/ci.yml`).

## Security

- No embedded API keys or SSH keys.
- Prefer SSH key auth (`SSH_IDENTITY_FILE` / mounted key, or `SSH_PRIVATE_KEY` via secret).
- The node image exposes SSH; restrict network access appropriately.

## License

MIT (this repo). Upstream components (Ollama, Ollama Herd, Vast.ai) have their own licenses.
