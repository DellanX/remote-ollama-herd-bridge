"""Shared fixtures for the ROHB test suite.

The suite deliberately stubs external boundaries (SSH tunnel, Vast.ai API,
herd-node process) so it runs on a bare Python/CI environment with no
Vast.ai API key, no sshd, and no GPU/node.

Vast.ai API mocking is intentionally omitted: upstream does not publish a
mock/test helper package, and testing our own fake VastAI client would only
validate the fake. The ollama-herd CLI contract is tested against the real
installed package in test_herd.py.
"""
from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from rohb.cli import main as cli_main

CONFIG_ENV_VARS = (
    "VASTAI_API_KEY",
    "VASTAI_INSTANCE_ID",
    "VASTAI_INSTANCE_LABEL",
    "VASTAI_INSTANCE_INDEX",
    "VASTAI_HOST",
    "VASTAI_PORT",
    "SSH_USER",
    "SSH_IDENTITY_FILE",
    "SSH_PRIVATE_KEY",
    "ROHB_SSH_DIR",
    "LOCAL_HOST",
    "LOCAL_PORT",
    "REMOTE_HOST",
    "REMOTE_PORT",
    "WAIT_INTERVAL",
    "WAIT_MAX_RETRIES",
    "NODE_ID",
    "ROUTER_URL",
    "HERD_OLLAMA_HOST",
    "ADVERTISE_HOST",
    "ADVERTISE_PORT",
    "LEARN_CAPACITY",
    "LOG_LEVEL",
)


@pytest.fixture(autouse=True)
def clean_config_env(monkeypatch):
    """Keep tests independent of host/CI environment variables."""
    for name in CONFIG_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def run_cli(monkeypatch, capsys):
    """Invoke rohb.cli.main() with a given argv; return (stdout, stderr)."""
    def _run(*argv: str) -> tuple[str, str]:
        monkeypatch.setattr(sys, "argv", ["rohb", *argv])
        try:
            cli_main()
        except SystemExit:
            pass  # argparse exits on --help / invalid args
        captured = capsys.readouterr()
        return captured.out, captured.err

    return _run


@pytest.fixture
def stub_tunnel(monkeypatch):
    """Patch tunnel start/readiness; record calls in a SimpleNamespace."""
    calls = SimpleNamespace(start=[], wait=[], processes=[])

    def _start(host, port, config=None):
        calls.start.append((host, port, config))
        proc = MagicMock()
        proc.pid = 4242
        proc.poll.return_value = None
        calls.processes.append(proc)
        return proc

    def _wait(process, config=None):
        calls.wait.append((process, config))

    monkeypatch.setattr("rohb.cli.start_tunnel", _start)
    monkeypatch.setattr("rohb.cli.wait_for_tunnel", _wait)
    return calls


@pytest.fixture
def capture_herd_app(monkeypatch):
    """Capture the Typer app invocation from start_herd without launching a node."""
    calls = []

    def _fake_app(args, prog_name=None):
        calls.append((list(args), prog_name))

    monkeypatch.setattr("rohb.herd.herd_node_app", _fake_app)
    return calls


@pytest.fixture
def capture_start_herd(monkeypatch):
    """Capture calls to rohb.cli.start_herd (CLI-level handoff)."""
    calls = []

    def _fake_start_herd(config=None, ollama_host=None):
        calls.append((config, ollama_host))

    monkeypatch.setattr("rohb.cli.start_herd", _fake_start_herd)
    return calls
