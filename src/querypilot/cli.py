"""Command-line entry point and first-run setup."""

import argparse
import getpass
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai.errors import APIError
from sqlalchemy.engine import URL, make_url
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


def _prompt_database() -> tuple[dict[str, Any], str | None]:
    while True:
        choice = input("Database type (1 SQLite, 2 PostgreSQL, 3 MySQL): ").strip().lower()
        if choice in {"1", "sqlite"}:
            path = input("SQLite file path: ").strip()
            if path:
                return {"type": "sqlite", "path": str(Path(path).expanduser().resolve())}, None
            print("Enter a SQLite file path.")
            continue
        if choice in {"2", "postgresql", "postgres", "3", "mysql"}:
            database_type = (
                "postgresql" if choice in {"2", "postgresql", "postgres"} else "mysql"
            )
            host = input("Host: ").strip()
            default_port = "5432" if database_type == "postgresql" else "3306"
            port_text = input(f"Port [{default_port}]: ").strip() or default_port
            database = input("Database: ").strip()
            username = input("Username: ").strip()
            password = getpass.getpass("Password: ")
            settings = {
                "type": database_type,
                "host": host,
                "port": port_text,
                "database": database,
                "username": username,
            }
            return settings, password
        print("Choose SQLite, PostgreSQL, or MySQL.")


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


def _persist_database(
    settings_store: SettingsStore,
    secret_store: SecretStore,
    settings: dict[str, Any],
    password: str | None,
) -> None:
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
    if not secret_store.available:
        print("No usable system keyring is available to remove an old database password.")


def _connect_command(
    settings_store: SettingsStore,
    secret_store: SecretStore,
) -> None:
    settings, password = _prompt_database()
    url = build_database_url(settings, password)
    _check_database(url)
    _persist_database(settings_store, secret_store, settings, password)
    print("Database connection tested and settings saved.")


def _key_command(secret_store: SecretStore) -> None:
    api_key = getpass.getpass("Gemini API key: ").strip()
    if not api_key:
        raise ValueError("The Gemini API key cannot be empty.")
    _check_api_key(api_key)
    if secret_store.set(GEMINI_KEY_ACCOUNT, api_key):
        print("Gemini API key tested and saved securely.")
    else:
        if secret_store.available and not secret_store.delete(GEMINI_KEY_ACCOUNT):
            raise RuntimeError("Could not replace the Gemini API key in the keyring.")
        print(
            "Gemini API key tested, but no usable system keyring is available. "
            "It was not saved; you will be asked again on the next run."
        )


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
    print("Saved QueryPilot settings and keyring secrets were deleted.")


def _url_password(url: URL) -> str | None:
    return url.password


def _resolve_database(
    settings_store: SettingsStore,
    secret_store: SecretStore,
    one_time_url: str | None,
) -> tuple[URL, str | None]:
    if one_time_url:
        url = normalize_database_url(one_time_url)
        _check_database(url)
        return url, _url_password(url)

    environment_url = os.getenv("DATABASE_URL")
    if environment_url:
        url = normalize_database_url(environment_url)
        _check_database(url)
        return url, _url_password(url)

    settings = settings_store.load()
    if settings is None:
        print("Let's configure your database.")
        settings, password = _prompt_database()
        url = build_database_url(settings, password)
        _check_database(url)
        _persist_database(settings_store, secret_store, settings, password)
        return url, password

    password = None
    if settings.get("type") != "sqlite":
        password = secret_store.get(DATABASE_PASSWORD_ACCOUNT)
        if password is None:
            password = getpass.getpass("Database password: ")
    url = build_database_url(settings, password)
    _check_database(url)
    return url, password


def _resolve_api_key(secret_store: SecretStore) -> str:
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        return api_key
    api_key = secret_store.get(GEMINI_KEY_ACCOUNT)
    if api_key:
        return api_key
    api_key = getpass.getpass("Gemini API key: ").strip()
    if not api_key:
        raise ValueError("The Gemini API key cannot be empty.")
    _check_api_key(api_key)
    if not secret_store.set(GEMINI_KEY_ACCOUNT, api_key):
        if secret_store.available and not secret_store.delete(GEMINI_KEY_ACCOUNT):
            raise RuntimeError("Could not replace the Gemini API key in the keyring.")
        print(
            "No usable system keyring is available. The API key was not saved; "
            "you will be asked for it on each run."
        )
    return api_key


def _redact(message: str, secrets: tuple[str | None, ...]) -> str:
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[redacted]")
            message = message.replace(quote(secret, safe=""), "[redacted]")
    return message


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

        database_url, database_password = _resolve_database(
            settings_store,
            secret_store,
            args.db,
        )
        api_key = _resolve_api_key(secret_store)
        if os.getenv("GEMINI_API_KEY"):
            _check_api_key(api_key)

        from querypilot.agent import run_chat

        database = Database(database_url)
        try:
            run_chat(api_key, database)
        finally:
            database.close()
    except (OSError, SQLAlchemyError, RuntimeError, ValueError) as error:
        password = _url_password(database_url) if "database_url" in locals() else None
        api_key = locals().get("api_key")
        print(_redact(str(error), (password, api_key)))
        raise SystemExit(1) from error
