"""ollama-herd CLI contract and handoff.

This is the primary integration-risk suite: ollama-herd >=0.12 exposes
`start` as a Typer command callback, so we verify both the real installed
CLI's options and the exact argv our bridge emits.
"""
from __future__ import annotations

import re
import subprocess

from rohb.herd import start_herd
from rohb.models import HerdConfig

REQUIRED_OPTIONS = (
    "--node-id",
    "--ollama-host",
    "--router-url",
    "--learn-capacity",
    "--log-level",
)


def test_herd_node_cli_exposes_required_options():
    result = subprocess.run(
        ["herd-node", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    for option in REQUIRED_OPTIONS:
        assert option in result.stdout, f"missing {option} in herd-node --help"


def test_herd_node_version():
    result = subprocess.run(
        ["herd-node", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", result.stdout + result.stderr)
    assert match, "expected a version in herd-node --version output"
    assert tuple(map(int, match.groups())) >= (0, 12, 15)


def test_start_herd_passes_exact_argv(capture_herd_app):
    config = HerdConfig(
        node_id="n1",
        router_url="http://router",
        ollama_host="http://127.0.0.1:11434",
        learn_capacity=True,
        log_level="DEBUG",
    )
    start_herd(config)

    assert capture_herd_app == [(
        [
            "--node-id", "n1",
            "--ollama-host", "http://127.0.0.1:11434",
            "--router-url", "http://router",
            "--learn-capacity",
            "--log-level", "DEBUG",
        ],
        "herd-node",
    )]


def test_start_herd_omits_unset_options(capture_herd_app):
    start_herd(HerdConfig())
    assert capture_herd_app == [(
        ["--log-level", "INFO"],
        "herd-node",
    )]


def test_start_herd_ollama_host_override(capture_herd_app):
    start_herd(HerdConfig(node_id="n1"), ollama_host="http://localhost:11435")
    assert capture_herd_app == [(
        [
            "--node-id", "n1",
            "--ollama-host", "http://localhost:11435",
            "--log-level", "INFO",
        ],
        "herd-node",
    )]
