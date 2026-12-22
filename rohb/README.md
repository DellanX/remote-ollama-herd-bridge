# ROHB

**Remote Ollama Herd Bridge**

ROHB is a lightweight bridge between **Vast.ai** and **Ollama Herd**.

It discovers Vast.ai instances, establishes secure SSH tunnels to remote Ollama nodes, waits for connectivity, and then launches `herd-node` using the tunneled endpoint.

The goal is to allow cloud-hosted Ollama instances to participate in a local Ollama Herd deployment without requiring direct network exposure.

---

## Features

- Vast.ai instance discovery
- Instance selection by ID
- Instance selection by label
- Automatic discovery of running instances
- SSH tunnel management
- Readiness checks
- Ollama Herd integration
- Environment variable support
- CLI argument overrides
- Local development friendly

---

## Installation

### Using uv

```bash
uv add remote-ollama-herd-bridge
```

With ollama-herd's embedding extra:

```bash
uv add "remote-ollama-herd-bridge[embedding]"
```

ROHB requires `ollama-herd>=0.12.15` (0.12+ Typer `herd-node` CLI).

### Development

```bash
git clone https://github.com/DellanX/remote-ollama-herd-bridge.git
cd rohb

uv sync
```

Run the CLI:

```bash
uv run rohb run
```

---

## Concepts

ROHB manages three stages:

```text
identify
    ↓
tunnel
    ↓
herd-node
```

### Identify

Resolve a target Vast.ai instance.

Sources are checked in the following order:

```text
1. Manual host/port
2. Instance ID
3. Instance label
4. First running instance
```

### Tunnel

Create an SSH tunnel from a local port to the remote Ollama instance.

Example:

```text
localhost:11434
    ↓
vast.ai instance
    ↓
localhost:11434
```

Base Ollama serves all APIs (chat, embeddings, vision) on that single port, so no additional ports cross the SSH tunnel.

### Herd

Launches `herd-node` using `http://<ADVERTISE_HOST>:<ADVERTISE_PORT>` (defaults to `127.0.0.1:<LOCAL_PORT>`). Set `ADVERTISE_HOST` to this machine's LAN IP when the herd router runs on another host — ollama-herd uses that URL both to reach Ollama and to tell the router where this node lives. `herd-node` starts its own local sidecar servers on `ADVERTISE_PORT + 2` through `ADVERTISE_PORT + 5` for image generation, transcription, vision embeddings, and native text embeddings. See the port table in the root [README](../README.md#ports-and-embeddings).

---

## Commands

### Run

Default Command:

```bash
rohb run
```

Startup flow:

```text
identify
    ↓
tunnel
    ↓
wait
    ↓
herd-node
```

---

### Identify

Discover the target instance.

```bash
rohb identify
```

Example output:

```json
{
  "id": 123456,
  "host": "1.2.3.4",
  "port": 40222,
  "label": "router",
  "status": "running"
}
```

---

### Tunnel

Create and validate an SSH tunnel.

```bash
rohb tunnel
```

Or manually specify a target:

```bash
rohb tunnel \
  --host 1.2.3.4 \
  --port 40222
```

---

### Herd

Launch Herd directly.

```bash
rohb herd
```

Useful for testing an existing tunnel.

---

## Configuration

### Vast.ai Discovery

| Variable | Description |
|-----------|-------------|
| `VASTAI_API_KEY` | Vast.ai API key |
| `VASTAI_INSTANCE_ID` | Direct instance selection |
| `VASTAI_INSTANCE_LABEL` | Instance label |
| `VASTAI_INSTANCE_INDEX` | Index within matching labels |
| `VASTAI_HOST` | Manual host override |
| `VASTAI_PORT` | Manual port override |

---

### Tunnel

| Variable | Description |
|-----------|-------------|
| `SSH_USER` | SSH username |
| `SSH_IDENTITY_FILE` | SSH private key path |
| `SSH_PRIVATE_KEY` | Private key contents (written to a temp key file) |
| `ROHB_SSH_DIR` | Directory for generated key file |
| `LOCAL_HOST` | Local bind address |
| `LOCAL_PORT` | Local bind port |
| `REMOTE_HOST` | Remote host |
| `REMOTE_PORT` | Remote port |
| `WAIT_INTERVAL` | Seconds between readiness checks |
| `WAIT_MAX_RETRIES` | Maximum readiness attempts |

---

### Herd

| Variable | Description |
|-----------|-------------|
| `NODE_ID` | Herd node identifier |
| `ROUTER_URL` | Herd router URL (default router port is `11435`) |
| `ADVERTISE_HOST` | Host/IP reported to the herd router (CLI: `--advertise-host`; default `127.0.0.1`) |
| `ADVERTISE_PORT` | Port reported to the herd router (CLI: `--advertise-port`; default `LOCAL_PORT`) |
| `HERD_OLLAMA_HOST` | Full URL override passed to `herd-node` (CLI: `--ollama-host`); takes precedence over `ADVERTISE_HOST` / `ADVERTISE_PORT` |
| `LEARN_CAPACITY` | Enable adaptive capacity learning |
| `LOG_LEVEL` | Logging level |

---

## Examples

### Connect to a Specific Vast.ai Instance

```bash
rohb run \
  --instance-id 12345678
```

### Connect by Label

```bash
rohb run \
  --instance-label inference
```

### Skip Discovery Completely

```bash
rohb run \
  --host 1.2.3.4 \
  --port 40222
```

### Use a Specific SSH Identity

```bash
rohb run \
  --ssh-identity-file ~/.ssh/id_ed25519
```

### Custom Tunnel Port

```bash
rohb run \
  --local-port 21434
```

Keep `--local-port` at least 2 below the next port you want to use: `herd-node` derives its sidecar ports as `LOCAL_PORT + 2` (image), `+3` (transcription), `+4` (vision embeddings), `+5` (native text embeddings). Avoid `11435`, which is the herd router's default port.

---

## Architecture

```text
+-------------+
| Ollama Herd |
| Router      |
+------+------+
       ^
       |
       |
+------+------+
| ROHB         |
| SSH Tunnel   |
+------+------+
       |
       |
       v
+------+------+
| Vast.ai      |
| Ollama Node  |
+-------------+
```

---

## Docker images

Two bridge image variants are published from `Dockerfile.router`:

| Variant | Tags | Installs |
|---------|------|----------|
| Base | `latest`, `vX.Y.Z` | `remote-ollama-herd-bridge` (base `ollama-herd`) |
| Embedding | `embedding`, `vX.Y.Z-embedding` | `remote-ollama-herd-bridge[embedding]` |

The bridge image exposes `11434` (tunneled Ollama) and `11436`–`11439` (`herd-node` sidecars) and mounts a volume at `/root/.fleet-manager` for ONNX embedding model caches. The `embedding` variant installs `ollama-herd[embedding]` so the native text embedding server starts on `11439` automatically; vision embedding weights can be pre-cached with `herd-node pull-vision <model>` for `11438`.

The separate node image (`remote-ollama-herd-node`) serves base Ollama on `11434` and does not install ollama-herd — no extra ports are needed there.

## Validation

Structured pytest suite by feature (no Vast.ai API key, `sshd`, or external node):

```bash
uv sync --extra dev
uv run pytest -q
```

- `tests/test_herd.py` — real installed `ollama-herd` CLI options and exact handoff argv
- `tests/test_cli.py` — CLI commands and `run` flow with tunnel/herd stubbed
- `tests/test_tunnel.py` — SSH command/key preparation and readiness against a local HTTP server
- `tests/test_config.py` — environment/config parsing and defaults

Vast.ai API mocking is intentionally omitted: upstream publishes no mock/test package, and validating our own fake client would not test the real API.

## Security

ROHB does not store credentials.

Recommended authentication:

```text
SSH public/private keys
```

Avoid password-based authentication whenever possible.

---

## License

MIT