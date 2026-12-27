"""Command-line entry point and interactive setup."""

import argparse
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx2
import questionary
from dotenv import load_dotenv
from google import genai
from google.genai.errors import APIError
from rich.text import Text
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

from querypilot import __version__
from querypilot.config import (
    DATABASE_PASSWORD_ACCOUNT,
    GEMINI_KEY_ACCOUNT,
    SecretStore,
    SettingsStore,
    build_database_url,
)
from querypilot.db import Database, normalize_database_url
from querypilot.style import console

_QUESTIONARY_COLOR_RULES = (
    ("qmark", "fg:ansicyan bold"),
    ("question", "bold"),
    ("answer", "fg:ansigreen bold"),
    ("pointer", "fg:ansicyan bold"),
    ("highlighted", "fg:ansiblack bg:ansiyellow bold"),
    ("selected", "fg:ansigreen bold"),
    ("instruction", "italic"),
    ("text", ""),
    ("disabled", "fg:ansibrightblack italic"),
    ("validation-toolbar", "fg:ansired bold"),
    ("choice.sqlite", "fg:ansicyan bold"),
    ("choice.postgresql", "fg:ansiblue bold"),
    ("choice.mysql", "fg:ansiyellow bold"),
    ("choice.local", "fg:ansigreen bold"),
    ("choice.remote", "fg:ansimagenta bold"),
    ("choice.retry", "fg:ansigreen bold"),
    ("choice.change", "fg:ansiyellow bold"),
    ("choice.cancel", "fg:ansired bold"),
)
_QUESTIONARY_STYLE: Any | None = None
_QUESTIONARY_STYLE_NO_COLOR: bool | None = None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=Path(sys.argv[0]).stem,
        description="Ask plain-English questions about a SQL database.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--db",
        metavar="URL",
        help="use this database URL for this run without saving it",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=("connect", "key", "reset"),
        help="connect a database, change the Gemini API key, or reset settings",
    )
    return parser


def _load_cwd_environment() -> None:
    load_dotenv(dotenv_path=Path.cwd() / ".env")


def _ask(prompt):
    answer = prompt.ask()
    if answer is None:
        raise KeyboardInterrupt
    return answer


def _questionary_style_rules(no_color: bool) -> list[tuple[str, str]]:
    if not no_color:
        return list(_QUESTIONARY_COLOR_RULES)
    return [
        (
            name,
            " ".join(
                token
                for token in style.split()
                if not token.startswith(("fg:", "bg:"))
            ),
        )
        for name, style in _QUESTIONARY_COLOR_RULES
    ]


def _questionary_style() -> questionary.Style:
    global _QUESTIONARY_STYLE, _QUESTIONARY_STYLE_NO_COLOR
    no_color = bool(os.environ.get("NO_COLOR"))
    if _QUESTIONARY_STYLE is None or no_color != _QUESTIONARY_STYLE_NO_COLOR:
        _QUESTIONARY_STYLE = questionary.Style(_questionary_style_rules(no_color))
        _QUESTIONARY_STYLE_NO_COLOR = no_color
    return _QUESTIONARY_STYLE


def _choice(title: str, value: str, color: str) -> questionary.Choice:
    return questionary.Choice(
        title=[(f"class:choice.{color}", title)],
        value=value,
    )


def _print_setup_header() -> None:
    console.print(Text("QueryPilot setup", style="bold cyan"))


def _print_success(message: str) -> None:
    console.print(Text(message, style="bold green"))


def _print_error(message: str) -> None:
    console.print(Text(message, style="bold red"))


def _validate_required(value: str) -> bool | str:
    return bool(value.strip()) or "This field is required."


def _validate_port(value: str) -> bool | str:
    if not value.isdecimal():
        return "Enter a numeric port."
    if not 1 <= int(value) <= 65535:
        return "Enter a port between 1 and 65535."
    return True


def _validate_sqlite_path(value: str) -> bool | str:
    if Path(value).expanduser().is_file():
        return True
    return "Choose an existing SQLite database file."


def _prompt_database() -> tuple[dict[str, Any], str | None]:
    database_type = _ask(
        questionary.select(
            "Choose a database",
            choices=[
                _choice("SQLite", "SQLite", "sqlite"),
                _choice("PostgreSQL", "PostgreSQL", "postgresql"),
                _choice("MySQL", "MySQL", "mysql"),
            ],
            style=_questionary_style(),
        )
    )
    if database_type == "SQLite":
        path = _ask(
            questionary.path(
                "SQLite database file",
                only_directories=False,
                validate=_validate_sqlite_path,
                style=_questionary_style(),
            )
        )
        return {
            "type": "sqlite",
            "path": str(Path(path).expanduser().resolve()),
        }, None

    location = _ask(
        questionary.select(
            "Local or Remote?",
            choices=[
                _choice("Local", "Local", "local"),
                _choice("Remote", "Remote", "remote"),
            ],
            style=_questionary_style(),
        )
    )
    if location == "Remote":
        print(
            "SSH tunnel tip: forward a local port with "
            "`ssh -N -L local_port:db_host:db_port user@bastion`."
        )

    default_port = "5432" if database_type == "PostgreSQL" else "3306"
    settings = {
        "type": "postgresql" if database_type == "PostgreSQL" else "mysql",
        "host": _ask(
            questionary.text(
                "Host",
                default="localhost",
                validate=_validate_required,
                style=_questionary_style(),
            )
        ).strip(),
        "port": _ask(
            questionary.text(
                "Port",
                default=default_port,
                validate=_validate_port,
                style=_questionary_style(),
            )
        ).strip(),
        "database": _ask(
            questionary.text(
                "Database",
                validate=_validate_required,
                style=_questionary_style(),
            )
        ).strip(),
        "username": _ask(
            questionary.text(
                "Username",
                validate=_validate_required,
                style=_questionary_style(),
            )
        ).strip(),
    }
    password = _ask(questionary.password("Password", style=_questionary_style()))
    return settings, password


def _prompt_api_key() -> str:
    api_key = _ask(
        questionary.password("Gemini API key", style=_questionary_style())
    ).strip()
    if not api_key:
        raise ValueError("The Gemini API key cannot be empty.")
    _check_api_key(api_key)
    return api_key


def _check_database(url: str | URL) -> None:
    database = Database(url)
    try:
        database.test_connection()
    except SQLAlchemyError as error:
        details = str(error)
        if database.url.password:
            details = details.replace(database.url.password, "[redacted]")
            details = details.replace(
                quote(database.url.password, safe=""),
                "[redacted]",
            )
            details = details.replace(
                database.url.render_as_string(hide_password=False),
                database.url.render_as_string(hide_password=True),
            )
        raise RuntimeError(
            f"Database connection failed ({database.dialect}): {details}"
        ) from error
    finally:
        database.close()


def _check_api_key(api_key: str) -> None:
    try:
        client = genai.Client(api_key=api_key)
        next(iter(client.models.list(config={"page_size": 1})), None)
    except APIError as error:
        raise RuntimeError(
            "Gemini API key validation failed. Check that the key is valid "
            "and has access to the Gemini API."
        ) from error
    except (httpx2.HTTPError, OSError) as error:
        raise RuntimeError(
            "Could not reach the Gemini API to validate the key. Check your network."
        ) from error


def _connect_with_retry(
    settings: dict[str, Any] | None,
    password: str | None,
    url: URL | None = None,
) -> tuple[dict[str, Any] | None, str | None, URL, bool] | None:
    changed_details = False
    while True:
        active_url = url or build_database_url(settings or {}, password)
        try:
            _check_database(active_url)
            return settings, password, active_url, changed_details
        except RuntimeError as error:
            _print_error(_redact(str(error), (password, active_url.password)))

        action = _ask(
            questionary.select(
                "What would you like to do?",
                choices=[
                    _choice("Retry", "Retry", "retry"),
                    _choice("Change details", "Change details", "change"),
                    _choice("Cancel", "Cancel", "cancel"),
                ],
                style=_questionary_style(),
            )
        )
        if action == "Retry":
            continue
        if action == "Change details":
            settings, password = _prompt_database()
            url = None
            changed_details = True
            continue
        return None


def _persist_database(
    settings_store: SettingsStore,
    secret_store: SecretStore,
    settings: dict[str, Any],
    password: str | None,
) -> None:
    previous_settings = settings_store.load()
    if password:
        if secret_store.set(DATABASE_PASSWORD_ACCOUNT, password):
            settings_store.save(settings)
            return
        if secret_store.available and not secret_store.delete(DATABASE_PASSWORD_ACCOUNT):
            raise RuntimeError("Could not replace the saved database password in the keyring.")
        settings_store.save(settings)
        print(
            "No usable system keyring is available. The database password was not "
            "saved; you will be asked for it on each run."
        )
        return
    if secret_store.available and not secret_store.delete(DATABASE_PASSWORD_ACCOUNT):
        raise RuntimeError("Could not replace the saved database password in the keyring.")
    settings_store.save(settings)
    if (
        not secret_store.available
        and previous_settings is not None
        and previous_settings.get("type") != "sqlite"
    ):
        print("No usable system keyring is available to remove an old database password.")


def _persist_api_key(secret_store: SecretStore, api_key: str) -> bool:
    if secret_store.set(GEMINI_KEY_ACCOUNT, api_key):
        return True
    if secret_store.available and not secret_store.delete(GEMINI_KEY_ACCOUNT):
        raise RuntimeError("Could not replace the Gemini API key in the keyring.")
    print(
        "No usable system keyring is available. The API key was not saved; "
        "you will be asked for it on each run."
    )
    return False


def _connect_command(
    settings_store: SettingsStore,
    secret_store: SecretStore,
) -> None:
    _print_setup_header()
    settings, password = _prompt_database()
    result = _connect_with_retry(settings, password)
    if result is None:
        print("Connection setup cancelled. No settings were saved.")
        return
    settings, password, _url, _changed = result
    _persist_database(settings_store, secret_store, settings, password)
    _print_success("Database connection tested and settings saved.")


def _key_command(secret_store: SecretStore) -> None:
    if _persist_api_key(secret_store, _prompt_api_key()):
        _print_success("Gemini API key tested and saved securely.")
    else:
        print("Gemini API key tested, but not saved.")


def _reset(settings_store: SettingsStore, secret_store: SecretStore) -> None:
    if not secret_store.available:
        settings_store.delete()
        raise RuntimeError(
            "Saved settings were deleted, but no usable system keyring is available "
            "to verify or remove stored secrets."
        )
    for account in (DATABASE_PASSWORD_ACCOUNT, GEMINI_KEY_ACCOUNT):
        if not secret_store.delete(account):
            raise RuntimeError(
                "Could not delete secrets from the system keyring. "
                "Settings were left in place."
            )
    settings_store.delete()
    _print_success("Saved QueryPilot settings and keyring secrets were deleted.")


def _resolve_api_key(secret_store: SecretStore) -> tuple[str, str | None]:
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        return api_key, None
    api_key = secret_store.get(GEMINI_KEY_ACCOUNT)
    if api_key:
        return api_key, None
    api_key = _prompt_api_key()
    return api_key, api_key


def _resolve_database(
    settings_store: SettingsStore,
    secret_store: SecretStore,
    one_time_url: str | None,
) -> tuple[URL, str | None, dict[str, Any] | None] | None:
    persist_changes = False
    settings = None
    password = None
    url = None

    if one_time_url:
        url = normalize_database_url(one_time_url)
        password = url.password
    elif os.getenv("DATABASE_URL"):
        url = normalize_database_url(os.environ["DATABASE_URL"])
        password = url.password
    else:
        settings = settings_store.load()
        if settings is None:
            return None
        persist_changes = True
        if settings.get("type") != "sqlite":
            password = secret_store.get(DATABASE_PASSWORD_ACCOUNT)
            if password is None:
                password = _ask(
                    questionary.password(
                        "Database password",
                        style=_questionary_style(),
                    )
                )

    result = _connect_with_retry(settings, password, url)
    if result is None:
        return None
    settings, password, url, changed = result
    settings_to_save = settings if persist_changes and changed else None
    return url, password, settings_to_save


def _first_run_setup(
    settings_store: SettingsStore,
    secret_store: SecretStore,
) -> tuple[URL, str | None, str] | None:
    _print_setup_header()
    settings, password = _prompt_database()
    result = _connect_with_retry(settings, password)
    if result is None:
        print("Setup cancelled. No settings were saved.")
        return None
    settings, password, url, _changed = result

    api_key, key_to_save = _resolve_api_key(secret_store)
    if key_to_save is None:
        _check_api_key(api_key)

    _persist_database(settings_store, secret_store, settings, password)
    if key_to_save:
        _persist_api_key(secret_store, key_to_save)
    _print_success("Setup complete.")
    return url, password, api_key


def _redact(message: str, secrets: tuple[str | None, ...]) -> str:
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[redacted]")
            message = message.replace(quote(secret, safe=""), "[redacted]")
    return message


def _url_password(url: URL) -> str | None:
    return url.password


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    _load_cwd_environment()

    settings_store = SettingsStore()
    secret_store = SecretStore()
    try:
        if args.command == "reset":
            _reset(settings_store, secret_store)
            return
        if args.command == "connect":
            _connect_command(settings_store, secret_store)
            return
        if args.command == "key":
            _key_command(secret_store)
            return

        if (
            not args.db
            and not os.getenv("DATABASE_URL")
            and settings_store.load() is None
        ):
            setup = _first_run_setup(settings_store, secret_store)
            if setup is None:
                return
            database_url, database_password, api_key = setup
        else:
            database = _resolve_database(
                settings_store,
                secret_store,
                args.db,
            )
            if database is None:
                return
            database_url, database_password, settings_to_save = database
            api_key, key_to_save = _resolve_api_key(secret_store)
            if os.getenv("GEMINI_API_KEY"):
                _check_api_key(api_key)
            if settings_to_save is not None:
                _persist_database(
                    settings_store,
                    secret_store,
                    settings_to_save,
                    database_password,
                )
            if key_to_save:
                _persist_api_key(secret_store, key_to_save)

        from querypilot.agent import run_chat

        database = Database(database_url)
        try:
            run_chat(api_key, database)
        finally:
            database.close()
    except KeyboardInterrupt:
        print("\nCancelled.")
    except (OSError, SQLAlchemyError, RuntimeError, ValueError) as error:
        password = _url_password(database_url) if "database_url" in locals() else None
        api_key = locals().get("api_key")
        _print_error(_redact(str(error), (password, api_key)))
        raise SystemExit(1) from error
