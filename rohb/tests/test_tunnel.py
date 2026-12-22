"""Tunnel command/key preparation and readiness tests (no sshd required)."""
from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from rohb.models import TunnelConfig
from rohb.tunnel import build_ssh_command, prepare_private_key, readiness_url, wait_for_tunnel


def test_build_ssh_command():
    cfg = TunnelConfig(
        ssh_user="root",
        ssh_identity_file="/tmp/mykey",
        local_host="127.0.0.1",
        local_port=11434,
        remote_host="localhost",
        remote_port=11434,
    )
    cmd = build_ssh_command("1.2.3.4", 4022, cfg)
    assert cmd[0] == "ssh"
    assert "-N" in cmd
    assert "ExitOnForwardFailure=yes" in cmd
    assert "127.0.0.1:11434:localhost:11434" in cmd
    assert "-p" in cmd and "4022" in cmd
    assert "-i" in cmd and "/tmp/mykey" in cmd
    assert cmd[-1] == "root@1.2.3.4"


def test_prepare_private_key(tmp_path, monkeypatch):
    monkeypatch.setenv("ROHB_SSH_DIR", str(tmp_path))
    monkeypatch.setenv("SSH_PRIVATE_KEY", "FAKEKEY\n")

    key_path = prepare_private_key()
    assert key_path == str(tmp_path / "id_rohb")
    assert Path(key_path).read_text() == "FAKEKEY\n"
    assert Path(key_path).stat().st_mode & 0o777 == 0o600


def test_prepare_private_key_absent(tmp_path, monkeypatch):
    monkeypatch.setenv("ROHB_SSH_DIR", str(tmp_path))
    monkeypatch.delenv("SSH_PRIVATE_KEY", raising=False)
    assert prepare_private_key() is None


@pytest.fixture
def mock_ollama_http():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/api/tags":
                body = json.dumps({"models": []}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args):
            return

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        srv.shutdown()
        srv.server_close()


def _fake_process(exit_code=None):
    proc = SimpleNamespace()
    proc.poll = lambda: exit_code
    proc.wait = lambda timeout=None: exit_code
    return proc


@pytest.mark.parametrize(
    "local_host,expected",
    [
        ("0.0.0.0", "http://127.0.0.1:11434/api/tags"),
        ("::", "http://127.0.0.1:11434/api/tags"),
        ("127.0.0.1", "http://127.0.0.1:11434/api/tags"),
        ("192.168.1.50", "http://192.168.1.50:11434/api/tags"),
        ("::1", "http://[::1]:11434/api/tags"),
    ],
)
def test_readiness_url(local_host, expected):
    assert readiness_url(TunnelConfig(local_host=local_host, local_port=11434)) == expected


def test_wait_for_tunnel_ready(mock_ollama_http, capsys):
    cfg = TunnelConfig(local_host="127.0.0.1", local_port=mock_ollama_http, wait_interval=0)
    wait_for_tunnel(_fake_process(), cfg)
    assert "Tunnel ready." in capsys.readouterr().out


def test_wait_for_tunnel_process_exits():
    cfg = TunnelConfig(wait_interval=0, wait_max_retries=3)
    with pytest.raises(RuntimeError, match="SSH tunnel exited unexpectedly"):
        wait_for_tunnel(_fake_process(exit_code=255), cfg)


def test_wait_for_tunnel_timeout():
    # Port 1 is not listening; retries are instant.
    cfg = TunnelConfig(local_host="127.0.0.1", local_port=1, wait_interval=0, wait_max_retries=2)
    with pytest.raises(RuntimeError, match="Tunnel never became available"):
        wait_for_tunnel(_fake_process(), cfg)
