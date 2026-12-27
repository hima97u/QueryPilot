"""Configuration persistence and secure secret storage."""

import json
import os
from pathlib import Path
from typing import Any

from platformdirs import user_config_path
from sqlalchemy.engine import URL

SERVICE_NAME = "querypilot-ai"
DATABASE_PASSWORD_ACCOUNT = "database-password"
GEMINI_KEY_ACCOUNT = "gemini-api-key"


class SettingsStore:
    """Persist non-secret connection settings in the user's config directory."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or user_config_path("querypilot-ai", appauthor=False) / "config.json"

    def load(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if not isinstance(data, dict):
            raise ValueError(f"Invalid QueryPilot configuration: {self.path}")
        return data

    def save(self, settings: dict[str, Any]) -> None:
        allowed_keys = {"type", "path", "host", "port", "database", "username"}
        if set(settings) - allowed_keys:
            raise ValueError("Secrets must be stored in the system keyring, not settings.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(settings, indent=2) + "\n",
            encoding="utf-8",
        )
        if os.name != "nt":
            self.path.chmod(0o600)

    def delete(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


class SecretStore:
    """Use the operating-system keyring, never a plaintext fallback."""

    def __init__(self, keyring_module: Any | None = None) -> None:
        if keyring_module is None:
            try:
                import keyring as keyring_module
            except ImportError:
                keyring_module = None
        self._keyring = keyring_module
        self._errors: tuple[type[BaseException], ...] = ()
        if self._keyring is not None:
            from keyring.errors import KeyringError

            self._errors = (KeyringError, RuntimeError, OSError)

    def _available(self) -> bool:
        if self._keyring is None:
            return False
        try:
            return self._keyring.get_keyring().priority > 0
        except self._errors:
            return False

    @property
    def available(self) -> bool:
        return self._available()

    def get(self, account: str) -> str | None:
        if not self._available():
            return None
        try:
            return self._keyring.get_password(SERVICE_NAME, account)
        except self._errors:
            return None

    def set(self, account: str, value: str) -> bool:
        if not self._available():
            return False
        try:
            self._keyring.set_password(SERVICE_NAME, account, value)
            return True
        except self._errors:
            return False

    def delete(self, account: str) -> bool:
        if not self._available():
            return False
        try:
            if self._keyring.get_password(SERVICE_NAME, account) is not None:
                self._keyring.delete_password(SERVICE_NAME, account)
            return True
        except self._errors:
            return False


def build_database_url(settings: dict[str, Any], password: str | None = None) -> URL:
    """Construct a SQLAlchemy URL without interpolating credential characters."""
    database_type = settings.get("type")
    if database_type == "sqlite":
        path = settings.get("path")
        if not isinstance(path, str) or not path:
            raise ValueError("A SQLite database file path is required.")
        return URL.create("sqlite+pysqlite", database=path)

    if database_type == "postgresql":
        drivername = "postgresql+psycopg"
        default_port = 5432
    elif database_type == "mysql":
        drivername = "mysql+pymysql"
        default_port = 3306
    else:
        raise ValueError("Choose SQLite, PostgreSQL, or MySQL.")

    host = settings.get("host")
    database = settings.get("database")
    username = settings.get("username")
    port = settings.get("port", default_port)
    if not all(isinstance(value, str) and value for value in (host, database, username)):
        raise ValueError("Host, database, and username are required.")
    try:
        port = int(port)
    except (TypeError, ValueError) as error:
        raise ValueError("The database port must be a number.") from error
    if not 1 <= port <= 65535:
        raise ValueError("The database port must be between 1 and 65535.")

    return URL.create(
        drivername,
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
    )
