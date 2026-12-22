from __future__ import annotations

import os
import time
import subprocess
from pathlib import Path
from typing import Optional
import urllib.request

from rohb.models import TunnelConfig

def prepare_private_key() -> Optional[str]:
    """
    Creates a temporary SSH private key file if
    SSH_PRIVATE_KEY is supplied.

    Returns the key path or None.
    """

    private_key = os.getenv("SSH_PRIVATE_KEY")

    if not private_key:
        return None

    ssh_dir = Path(os.environ.get("ROHB_SSH_DIR", str(Path.home() / ".ssh")))
    ssh_dir.mkdir(parents=True, exist_ok=True)

    key_file = ssh_dir / "id_rohb"

    key_file.write_text(private_key)
    key_file.chmod(0o600)

    return str(key_file)


def build_ssh_command(
    host: str,
    port: int,
    config: TunnelConfig,
) -> list[str]:
    """
    Construct SSH tunnel command.
    """

    config = config if config is not None else TunnelConfig.from_env()

    ssh_user = config.ssh_user

    identity_file = (
        prepare_private_key()
        or config.ssh_identity_file
    )

    cmd = [
        "ssh",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-N",
        "-L",
        f"{config.local_host}:{config.local_port}:{config.remote_host}:{config.remote_port}",
        "-p",
        str(port),
    ]

    if identity_file:
        cmd.extend(
            [
                "-i",
                identity_file,
            ]
        )

    cmd.append(f"{ssh_user}@{host}")

    return cmd


def start_tunnel(
    host: str,
    port: int,
    config: TunnelConfig | None = None,
) -> subprocess.Popen:
    """
    Start the SSH tunnel.

    Returns:
        subprocess.Popen
    """

    cmd = build_ssh_command(host, port, config)

    print(
        f"Starting SSH tunnel to "
        f"{host}:{port}",
        flush=True,
    )

    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

def readiness_url(config: TunnelConfig) -> str:
    """URL used to probe the local side of the SSH tunnel.

    A wildcard bind (``0.0.0.0`` / ``::``) is probed over loopback; a specific
    bind address is probed directly so readiness reflects where herd-node will
    actually connect.
    """
    host = config.local_host
    if not host or host in ("0.0.0.0", "::"):
        host = "127.0.0.1"
    elif ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{config.local_port}/api/tags"


def wait_for_tunnel(
    process: subprocess.Popen,
    config: TunnelConfig | None = None,
) -> None:
    config = config if config is not None else TunnelConfig.from_env()
    url = readiness_url(config)
    for attempt in range(
        1,
        config.wait_max_retries + 1,
    ):
        if process.poll() is not None:
            raise RuntimeError(
                "SSH tunnel exited unexpectedly."
            )

        try:
            
            with urllib.request.urlopen(
                url,
                timeout=2,
            ):
                print(
                    "Tunnel ready.",
                    flush=True,
                )
                return

        except Exception:
            pass

        print(
            f"Waiting for tunnel "
            f"({attempt}/{config.wait_max_retries})",
            flush=True,
        )

        time.sleep(config.wait_interval)

    raise RuntimeError(
        "Tunnel never became available."
    )