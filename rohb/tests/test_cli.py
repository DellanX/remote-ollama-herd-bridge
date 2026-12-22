"""CLI command and startup-flow tests with external boundaries stubbed."""
from __future__ import annotations

import json


def test_cli_help(run_cli):
    out, _ = run_cli("--help")
    assert "identify" in out
    assert "tunnel" in out
    assert "herd" in out
    assert "run" in out


def test_bare_cli_defaults_to_run(run_cli, stub_tunnel, capture_start_herd, monkeypatch):
    """Bare `rohb` should resolve config and run without an AttributeError."""
    monkeypatch.setenv("VASTAI_HOST", "1.2.3.4")
    monkeypatch.setenv("VASTAI_PORT", "40222")

    out, _ = run_cli()

    data, _ = json.JSONDecoder().raw_decode(out)
    assert data["host"] == "1.2.3.4"
    assert data["port"] == 40222
    assert len(stub_tunnel.start) == 1
    assert len(stub_tunnel.wait) == 1
    assert len(capture_start_herd) == 1
    config, ollama_host = capture_start_herd[0]
    assert ollama_host is None
    assert config.ollama_host == "http://127.0.0.1:11434"


def test_identify_manual(run_cli):
    out, _ = run_cli("identify", "--host", "127.0.0.1", "--port", "22")
    data = json.loads(out)
    assert data == {
        "id": -1,
        "host": "127.0.0.1",
        "port": 22,
        "label": "manual",
        "status": "manual",
    }


def test_tunnel_command(run_cli, stub_tunnel):
    out, _ = run_cli(
        "tunnel",
        "--host", "1.2.3.4",
        "--port", "40222",
        "--local-host", "127.0.0.1",
        "--local-port", "11435",
        "--wait-interval", "0.5",
        "--wait-max-retries", "4",
    )
    assert '"status": "manual"' in out
    assert "4242" in out
    assert len(stub_tunnel.start) == 1
    host, port, cfg = stub_tunnel.start[0]
    assert (host, port) == ("1.2.3.4", 40222)
    assert cfg.local_host == "127.0.0.1"
    assert cfg.local_port == 11435
    assert cfg.wait_interval == 0.5
    assert cfg.wait_max_retries == 4
    assert len(stub_tunnel.wait) == 1
    stub_tunnel.processes[0].wait.assert_called_once_with()


def test_herd_command_wires_tunnel_endpoint(run_cli, capture_herd_app):
    run_cli(
        "herd",
        "--local-host", "127.0.0.1",
        "--local-port", "11435",
        "--node-id", "n1",
        "--router-url", "http://router",
    )
    assert capture_herd_app == [(
        [
            "--node-id", "n1",
            "--ollama-host", "http://127.0.0.1:11435",
            "--router-url", "http://router",
            "--log-level", "INFO",
        ],
        "herd-node",
    )]


def test_herd_command_honors_explicit_ollama_host(run_cli, capture_herd_app):
    run_cli("herd", "--ollama-host", "http://custom:1234")
    assert capture_herd_app == [(
        ["--ollama-host", "http://custom:1234", "--log-level", "INFO"],
        "herd-node",
    )]


def test_run_command_sequence(run_cli, stub_tunnel, capture_start_herd):
    out, _ = run_cli(
        "run",
        "--host", "1.2.3.4",
        "--port", "40222",
        "--local-host", "127.0.0.1",
        "--local-port", "11436",
        "--node-id", "node-1",
        "--router-url", "http://router",
        "--learn-capacity",
        "--log-level", "DEBUG",
    )
    assert '"status": "manual"' in out
    assert "4242" in out
    assert stub_tunnel.start[0][:2] == ("1.2.3.4", 40222)
    assert len(stub_tunnel.wait) == 1

    config, ollama_host = capture_start_herd[0]
    assert ollama_host is None
    assert config.ollama_host == "http://127.0.0.1:11436"
    assert config.node_id == "node-1"
    assert config.router_url == "http://router"
    assert config.learn_capacity is True
    assert config.log_level == "DEBUG"


def test_local_host_bind_is_not_advertised_to_herd(
    run_cli, stub_tunnel, capture_start_herd, monkeypatch
):
    """LOCAL_HOST is an SSH bind address; herd-node needs a loopback URL."""
    monkeypatch.setenv("VASTAI_HOST", "1.2.3.4")
    monkeypatch.setenv("VASTAI_PORT", "40222")
    run_cli("run", "--local-host", "192.168.1.50", "--local-port", "11434")

    config, _ = capture_start_herd[0]
    assert config.ollama_host == "http://127.0.0.1:11434"


def test_herd_ollama_host_env_override(run_cli, stub_tunnel, capture_start_herd, monkeypatch):
    monkeypatch.setenv("VASTAI_HOST", "1.2.3.4")
    monkeypatch.setenv("VASTAI_PORT", "40222")
    monkeypatch.setenv("HERD_OLLAMA_HOST", "http://bridge:11434")
    run_cli()

    config, _ = capture_start_herd[0]
    assert config.ollama_host == "http://bridge:11434"


def test_advertise_host_and_port_cli_args(run_cli, stub_tunnel, capture_start_herd):
    run_cli(
        "run",
        "--host", "1.2.3.4",
        "--port", "40222",
        "--local-port", "11434",
        "--advertise-host", "192.168.0.57",
        "--advertise-port", "11534",
    )

    config, _ = capture_start_herd[0]
    assert config.ollama_host == "http://192.168.0.57:11534"


def test_advertise_host_env_defaults_to_local_port(
    run_cli, stub_tunnel, capture_start_herd, monkeypatch
):
    monkeypatch.setenv("VASTAI_HOST", "1.2.3.4")
    monkeypatch.setenv("VASTAI_PORT", "40222")
    monkeypatch.setenv("LOCAL_PORT", "11534")
    monkeypatch.setenv("ADVERTISE_HOST", "192.168.0.57")
    run_cli()

    config, _ = capture_start_herd[0]
    assert config.ollama_host == "http://192.168.0.57:11534"


def test_ollama_host_overrides_advertise_args(run_cli, stub_tunnel, capture_start_herd):
    run_cli(
        "run",
        "--host", "1.2.3.4",
        "--port", "40222",
        "--advertise-host", "192.168.0.57",
        "--ollama-host", "http://bridge-host:11534",
    )

    config, _ = capture_start_herd[0]
    assert config.ollama_host == "http://bridge-host:11534"
