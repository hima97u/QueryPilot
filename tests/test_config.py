import json
import os

import pytest

from querypilot.cli import _load_cwd_environment
from querypilot.config import SecretStore, SettingsStore, build_database_url


def test_database_url_escapes_special_credentials():
    password = "p@ss:/?#%word"
    settings = {
        "type": "postgresql",
        "host": "db.example.test",
        "port": "5432",
        "database": "analytics",
        "username": "reader@example.test",
    }

    url = build_database_url(settings, password)

    assert url.username == "reader@example.test"
    assert url.password == password
    assert url.host == "db.example.test"
    assert url.database == "analytics"


def test_settings_persist_non_secret_values_only(tmp_path):
    store = SettingsStore(tmp_path / "config.json")
    settings = {"type": "mysql", "host": "localhost", "username": "reader"}

    store.save(settings)

    assert store.load() == settings
    assert json.loads(store.path.read_text(encoding="utf-8")) == settings


def test_settings_reject_secret_fields(tmp_path):
    store = SettingsStore(tmp_path / "config.json")

    with pytest.raises(ValueError, match="system keyring"):
        store.save({"type": "postgresql", "password": "not-a-real-password"})

    assert not store.path.exists()


def test_unavailable_keyring_never_stores_secrets():
    class DisabledBackend:
        priority = 0

    class FakeKeyring:
        @staticmethod
        def get_keyring():
            return DisabledBackend()

    store = SecretStore(FakeKeyring)

    assert not store.available
    assert store.get("gemini-api-key") is None
    assert not store.set("gemini-api-key", "not-a-real-key")


def test_dotenv_is_loaded_from_current_working_directory(tmp_path, monkeypatch):
    dotenv_file = tmp_path / ".env"
    dotenv_file.write_text("QUERY_PILOT_TEST_VALUE=from-cwd\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("QUERY_PILOT_TEST_VALUE", raising=False)

    _load_cwd_environment()

    assert os.environ["QUERY_PILOT_TEST_VALUE"] == "from-cwd"
    monkeypatch.delenv("QUERY_PILOT_TEST_VALUE", raising=False)
