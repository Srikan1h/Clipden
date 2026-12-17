"""
Configuration management for ClipDen.
Supports .env files, OS environment variables, and XDG local data paths for SQLite.
"""

import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv


def get_default_db_path() -> str:
    """Return the default XDG-compliant local SQLite database file path."""
    xdg_data_home = os.getenv("XDG_DATA_HOME")
    if xdg_data_home:
        base_dir = Path(xdg_data_home)
    else:
        base_dir = Path.home() / ".local" / "share"
    return str(base_dir / "clipden" / "clipden.db")


class Config:
    def __init__(self, env_path: Optional[str] = None):
        if env_path and os.path.exists(env_path):
            load_dotenv(dotenv_path=env_path)
        else:
            # Check user config directory first (~/.config/clipden/config.env), then local .env
            user_config_path = os.path.expanduser("~/.config/clipden/config.env")
            if os.path.exists(user_config_path):
                load_dotenv(dotenv_path=user_config_path)
            # Local .env for development
            load_dotenv()

        self._db_path: str = get_default_db_path()
        self._poll_interval: float = 0.35
        self.reload()

    def reload(self) -> None:
        """Reload configuration from environment variables."""
        env_db_path = os.getenv("CLIPDEN_DB_PATH")
        if env_db_path and env_db_path.strip():
            self._db_path = os.path.expanduser(env_db_path.strip())
        else:
            self._db_path = get_default_db_path()

        try:
            self._poll_interval = float(os.getenv("CLIPBOARD_POLL_INTERVAL", "0.35"))
            if self._poll_interval <= 0:
                self._poll_interval = 0.35
        except ValueError:
            self._poll_interval = 0.35

    @property
    def db_path(self) -> str:
        return self._db_path

    @property
    def poll_interval(self) -> float:
        return self._poll_interval

    @property
    def is_configured(self) -> bool:
        return bool(self._db_path)

    def update_settings(self, db_path: Optional[str] = None, poll_interval: Optional[float] = None) -> None:
        """Update runtime configuration values."""
        if db_path is not None and db_path.strip():
            clean_path = os.path.expanduser(db_path.strip())
            self._db_path = clean_path
            os.environ["CLIPDEN_DB_PATH"] = clean_path

        if poll_interval is not None and poll_interval > 0:
            self._poll_interval = float(poll_interval)
            os.environ["CLIPBOARD_POLL_INTERVAL"] = str(self._poll_interval)


# Singleton instance
config = Config()

