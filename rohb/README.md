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

### Herd

Launches `herd-node` using the local side of the tunnel.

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
| `ROUTER_URL` | Herd router URL |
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
  --local-port 11435
```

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

The separate node image (`remote-ollama-herd-node`) serves Ollama on `11434` and does not install ollama-herd.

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