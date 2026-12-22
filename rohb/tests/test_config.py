"""Environment/config parsing tests."""
from __future__ import annotations

import pytest

from rohb.models import HerdConfig, IdentifyConfig, TunnelConfig


def test_identify_config_defaults():
    cfg = IdentifyConfig.from_env()
    assert cfg.host is None
    assert cfg.port is None
    assert cfg.api_key is None
    assert cfg.instance_id is None
    assert cfg.instance_label is None
    assert cfg.instance_index == 0


def test_identify_config_from_env(monkeypatch):
    monkeypatch.setenv("VASTAI_HOST", "1.2.3.4")
    monkeypatch.setenv("VASTAI_PORT", "4022")
    monkeypatch.setenv("VASTAI_API_KEY", "key")
    monkeypatch.setenv("VASTAI_INSTANCE_ID", "99")
    monkeypatch.setenv("VASTAI_INSTANCE_LABEL", "router")
    monkeypatch.setenv("VASTAI_INSTANCE_INDEX", "2")

    cfg = IdentifyConfig.from_env()
    assert cfg.host == "1.2.3.4"
    assert cfg.port == 4022
    assert cfg.api_key == "key"
    assert cfg.instance_id == 99
    assert cfg.instance_label == "router"
    assert cfg.instance_index == 2


def test_tunnel_config_defaults():
    cfg = TunnelConfig.from_env()
    assert cfg.ssh_user == "root"
    assert cfg.ssh_identity_file is None
    assert cfg.local_host == "0.0.0.0"
    assert cfg.local_port == 11434
    assert cfg.remote_host == "localhost"
    assert cfg.remote_port == 11434
    assert cfg.wait_interval == 2
    assert cfg.wait_max_retries == 30


def test_tunnel_config_from_env(monkeypatch):
    monkeypatch.setenv("SSH_USER", "bob")
    monkeypatch.setenv("SSH_IDENTITY_FILE", "/tmp/id")
    monkeypatch.setenv("LOCAL_HOST", "127.0.0.1")
    monkeypatch.setenv("LOCAL_PORT", "22222")
    monkeypatch.setenv("REMOTE_HOST", "remote")
    monkeypatch.setenv("REMOTE_PORT", "33333")
    monkeypatch.setenv("WAIT_INTERVAL", "1.5")
    monkeypatch.setenv("WAIT_MAX_RETRIES", "7")

    cfg = TunnelConfig.from_env()
    assert cfg.ssh_user == "bob"
    assert cfg.ssh_identity_file == "/tmp/id"
    assert cfg.local_host == "127.0.0.1"
    assert cfg.local_port == 22222
    assert cfg.remote_host == "remote"
    assert cfg.remote_port == 33333
    assert cfg.wait_interval == 1.5
    assert cfg.wait_max_retries == 7


def test_herd_config_defaults():
    cfg = HerdConfig.from_env()
    assert cfg.ollama_host is None
    assert cfg.node_id is None
    assert cfg.router_url is None
    assert cfg.learn_capacity is False
    assert cfg.log_level == "INFO"


def test_herd_config_ollama_host_from_env(monkeypatch):
    monkeypatch.setenv("HERD_OLLAMA_HOST", "http://bridge:11434")
    assert HerdConfig.from_env().ollama_host == "http://bridge:11434"


def test_herd_config_advertise_from_env(monkeypatch):
    monkeypatch.setenv("ADVERTISE_HOST", "192.168.0.57")
    monkeypatch.setenv("ADVERTISE_PORT", "11534")

    cfg = HerdConfig.from_env()
    assert cfg.advertise_host == "192.168.0.57"
    assert cfg.advertise_port == 11534


@pytest.mark.parametrize("value,expected", [("true", True), ("TRUE", True), ("false", False)])
def test_herd_config_learn_capacity(monkeypatch, value, expected):
    monkeypatch.setenv("LEARN_CAPACITY", value)
    assert HerdConfig.from_env().learn_capacity is expected


def test_herd_config_from_env(monkeypatch):
    monkeypatch.setenv("NODE_ID", "mynode")
    monkeypatch.setenv("ROUTER_URL", "http://router")
    monkeypatch.setenv("LEARN_CAPACITY", "true")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    cfg = HerdConfig.from_env()
    assert cfg.node_id == "mynode"
    assert cfg.router_url == "http://router"
    assert cfg.learn_capacity is True
    assert cfg.log_level == "DEBUG"
