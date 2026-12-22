# Remote Ollama Herd Bridge

Lightweight Docker images and a small Python CLI for connecting remote Ollama nodes (e.g. Vast.ai GPU instances) into a local [Ollama Herd](https://github.com/geeks-accelerator/ollama-herd) deployment.

This project publishes:

| Image | Purpose |
|---|---|
| `ghcr.io/<owner>/remote-ollama-herd-node` | GPU Ollama node (Vast.ai-friendly). Serves Ollama on `11434`. |
| `ghcr.io/<owner>/remote-ollama-herd-bridge` | Local bridge/router-side client. Discovers a Vast.ai instance, opens an SSH tunnel, waits for readiness, then runs `herd-node`. |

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
4. Launch `herd-node` (from `ollama-herd`) pointed at the local tunnel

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
  -e ROUTER_URL=http://<herd-router>:8000 \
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
  -e ROUTER_URL=http://<herd-router>:8000 \
  -e NODE_ID=vast-node-1 \
  ghcr.io/<owner>/remote-ollama-herd-bridge:latest
```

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
| `ROUTER_URL` | Herd router URL |
| `LEARN_CAPACITY` | Enable adaptive capacity learning (`true`/`false`) |
| `LOG_LEVEL` | Log level (default `INFO`) |

## CLI (rohb)

The bridge image entrypoint is `rohb`. For local/dev use:

```bash
cd rohb
uv sync
uv run rohb --help
uv run rohb run --host 1.2.3.4 --port 40222 --router-url http://router:8000 --node-id my-node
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
