import json
import os

import pytest

import querypilot.cli as cli
from querypilot.cli import _load_cwd_environment
from querypilot.config import SecretStore, SettingsStore, build_database_url


class PromptAnswer:
    def __init__(self, answer):
        self.answer = answer

    def ask(self):
        return self.answer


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


def test_sqlite_setup_uses_completing_path_prompt_and_requires_existing_file(
    tmp_path, monkeypatch
):
    existing_file = tmp_path / "analytics.db"
    existing_file.touch()
    path_arguments = {}
    monkeypatch.setattr(
        cli.questionary,
        "select",
        lambda _message, **_kwargs: PromptAnswer("SQLite"),
    )
    monkeypatch.setattr(
        cli.questionary,
        "path",
        lambda _message, **kwargs: (
            path_arguments.update(kwargs) or PromptAnswer(str(existing_file))
        ),
    )

    settings, password = cli._prompt_database()

    assert settings == {
        "type": "sqlite",
        "path": str(existing_file.resolve()),
    }
    assert password is None
    assert path_arguments["only_directories"] is False
    assert path_arguments["validate"](str(existing_file)) is True
    assert path_arguments["validate"](str(tmp_path / "missing.db")) != True


def test_remote_setup_shows_tunnel_tip_and_hides_password_prompt(
    monkeypatch, capsys
):
    selections = iter(["MySQL", "Remote"])
    text_answers = iter(["localhost", "3306", "analytics", "reader"])
    password_prompt = []
    monkeypatch.setattr(
        cli.questionary,
        "select",
        lambda *_args, **_kwargs: PromptAnswer(next(selections)),
    )
    monkeypatch.setattr(
        cli.questionary,
        "text",
        lambda label, **kwargs: (
            PromptAnswer(next(text_answers))
            if label
            else PromptAnswer("")
        ),
    )
    monkeypatch.setattr(
        cli.questionary,
        "password",
        lambda label: (password_prompt.append(label) or PromptAnswer("hidden-secret")),
    )

    settings, password = cli._prompt_database()

    assert settings == {
        "type": "mysql",
        "host": "localhost",
        "port": "3306",
        "database": "analytics",
        "username": "reader",
    }
    assert password == "hidden-secret"
    assert password_prompt == ["Password"]
    assert "SSH tunnel tip" in capsys.readouterr().out


def test_cancelled_first_run_does_not_save_settings_or_secrets(
    tmp_path, monkeypatch, capsys
):
    store = SettingsStore(tmp_path / "config.json")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    class DisabledBackend:
        priority = 0

    class FakeKeyring:
        @staticmethod
        def get_keyring():
            return DisabledBackend()

    monkeypatch.setattr(cli, "_load_cwd_environment", lambda: None)
    monkeypatch.setattr(cli, "SettingsStore", lambda: store)
    monkeypatch.setattr(cli, "SecretStore", lambda: SecretStore(FakeKeyring))
    monkeypatch.setattr(
        cli.questionary,
        "select",
        lambda *_args, **_kwargs: PromptAnswer(None),
    )

    cli.main([])

    assert not store.path.exists()
    assert "Cancelled." in capsys.readouterr().out


@pytest.mark.parametrize("source", ["--db", "DATABASE_URL", "saved settings"])
def test_missing_sqlite_file_is_rejected_for_all_connection_sources(
    tmp_path, monkeypatch, source
):
    path = tmp_path / "missing.sqlite"
    settings = {"type": "sqlite", "path": str(path)}
    settings_store = SettingsStore(tmp_path / "config.json")
    database_url = build_database_url(settings).render_as_string(
        hide_password=False
    )
    one_time_url = None

    monkeypatch.delenv("DATABASE_URL", raising=False)
    if source == "--db":
        one_time_url = database_url
    elif source == "DATABASE_URL":
        monkeypatch.setenv("DATABASE_URL", database_url)
    else:
        settings_store.save(settings)

    with pytest.raises(FileNotFoundError, match="SQLite database path"):
        cli._resolve_database(
            settings_store,
            SecretStore(keyring_module=None),
            one_time_url,
        )

    assert not path.exists()


def test_failed_connection_can_be_retried(monkeypatch):
    attempts = []
    selections = iter(["Retry"])

    def check_connection(_url):
        attempts.append(None)
        if len(attempts) == 1:
            raise RuntimeError("temporary connection failure")

    monkeypatch.setattr(cli, "_check_database", check_connection)
    monkeypatch.setattr(
        cli.questionary,
        "select",
        lambda *_args, **_kwargs: PromptAnswer(next(selections)),
    )
    settings = {"type": "sqlite", "path": "not-used.db"}

    result = cli._connect_with_retry(settings, None)

    assert result is not None
    assert len(attempts) == 2


def test_cancel_after_connection_failure_does_not_save_or_print_password(
    tmp_path, monkeypatch, capsys
):
    store = SettingsStore(tmp_path / "config.json")
    settings = {
        "type": "postgresql",
        "host": "db.test",
        "port": "5432",
        "database": "analytics",
        "username": "reader",
    }

    def fail_connection(_url):
        raise RuntimeError("failed: hidden-password")

    monkeypatch.setattr(cli, "_prompt_database", lambda: (settings, "hidden-password"))
    monkeypatch.setattr(cli, "_check_database", fail_connection)
    monkeypatch.setattr(
        cli.questionary,
        "select",
        lambda *_args, **_kwargs: PromptAnswer("Cancel"),
    )

    cli._connect_command(store, SecretStore(keyring_module=None))

    output = capsys.readouterr().out
    assert "hidden-password" not in output
    assert not store.path.exists()


def test_change_details_retries_with_new_database(monkeypatch):
    attempts = []
    selections = iter(["Change details"])
    original_settings = {"type": "sqlite", "path": "old.db"}
    replacement = {
        "type": "mysql",
        "host": "localhost",
        "port": "3306",
        "database": "analytics",
        "username": "reader",
    }

    def check_connection(_url):
        attempts.append(None)
        if len(attempts) == 1:
            raise RuntimeError("connection failed")

    monkeypatch.setattr(cli, "_check_database", check_connection)
    monkeypatch.setattr(cli, "_prompt_database", lambda: (replacement, "db-password"))
    monkeypatch.setattr(
        cli.questionary,
        "select",
        lambda *_args, **_kwargs: PromptAnswer(next(selections)),
    )

    result = cli._connect_with_retry(original_settings, None)

    assert result is not None
    assert result[0] == replacement
    assert result[1] == "db-password"
    assert result[3] is True
    assert len(attempts) == 2


def test_first_run_does_not_save_database_before_key_validation(
    tmp_path, monkeypatch
):
    store = SettingsStore(tmp_path / "config.json")
    settings = {"type": "sqlite", "path": str(tmp_path / "db.sqlite")}

    monkeypatch.setattr(cli, "_prompt_database", lambda: (settings, None))
    monkeypatch.setattr(cli, "_check_database", lambda _url: None)
    monkeypatch.setattr(
        cli,
        "_resolve_api_key",
        lambda _secret_store: (_ for _ in ()).throw(KeyboardInterrupt),
    )

    with pytest.raises(KeyboardInterrupt):
        cli._first_run_setup(store, SecretStore(keyring_module=None))

    assert not store.path.exists()
