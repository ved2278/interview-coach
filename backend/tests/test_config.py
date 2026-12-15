import pytest

from app.config import ConfigError, Settings

GOOD_TOKEN = "x" * 32


def test_reads_token_and_port_and_binds_loopback():
    s = Settings.from_env({"IC_TOKEN": GOOD_TOKEN, "IC_PORT": "9123"})
    assert s.token == GOOD_TOKEN
    assert s.port == 9123
    assert s.host == "127.0.0.1"


def test_default_port():
    assert Settings.from_env({"IC_TOKEN": GOOD_TOKEN}).port == 8765


@pytest.mark.parametrize("token", ["", "short"])
def test_rejects_missing_or_short_token(token):
    with pytest.raises(ConfigError):
        Settings.from_env({"IC_TOKEN": token})


@pytest.mark.parametrize("port", ["abc", "80", "70000"])
def test_rejects_bad_port(port):
    with pytest.raises(ConfigError):
        Settings.from_env({"IC_TOKEN": GOOD_TOKEN, "IC_PORT": port})
