import pytest

from app.secrets import SERVICE, InvalidKey, KeyStore
from tests.fakes import KEY_A, MemoryKeyring


def test_set_get_delete_round_trip():
    kr = MemoryKeyring()
    ks = KeyStore(kr)
    assert ks.configured() == {
        "deepgram": False,
        "groq": False,
        "mistral": False,
        "anthropic": False,
    }
    ks.set("deepgram", f"  {KEY_A}\n")
    assert kr.data[(SERVICE, "deepgram")] == KEY_A
    assert ks.get("deepgram") == KEY_A
    assert ks.configured()["deepgram"] is True
    ks.delete("deepgram")
    ks.delete("deepgram")  # idempotent
    assert ks.get("deepgram") is None


@pytest.mark.parametrize(
    "bad", ["", "short", "has space in it 1234567890", "x" * 300, "key;rm -rf"]
)
def test_rejects_malformed_keys(bad):
    with pytest.raises(InvalidKey):
        KeyStore(MemoryKeyring()).set("groq", bad)


def test_rejects_unknown_provider_and_survives_broken_keychain():
    with pytest.raises(InvalidKey):
        KeyStore(MemoryKeyring()).set("openai", KEY_A)
    KeyStore(MemoryKeyring()).set("anthropic", "sk-ant-" + "x" * 40)

    class Broken(MemoryKeyring):
        def get_password(self, service, username):
            raise RuntimeError("keychain locked")

    assert KeyStore(Broken()).get("groq") is None
