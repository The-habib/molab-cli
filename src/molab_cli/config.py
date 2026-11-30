"""
Configuration management for molab-cli.
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional

CONFIG_DIR = Path.home() / ".config" / "molab"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)

DEFAULT_SESSION_ID = ""
DEFAULT_ORG_ID = ""


def load_config() -> Dict[str, Any]:
    """Load configuration dictionary from disk."""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(cfg: Dict[str, Any]) -> None:
    """Save configuration dictionary to disk with secure permissions."""
    import sys
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    try:
        if sys.platform != "win32":
            CONFIG_FILE.chmod(0o600)
    except Exception:
        pass


def get_config_dir() -> Path:
    """Return the configuration directory path, ensuring it exists."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    return CONFIG_DIR


def get_db_path(name: str) -> Path:
    """Return the absolute path to a SQLite database in the config dir."""
    return get_config_dir() / name


def get_client_cookie() -> str:
    """Retrieve the persistent Clerk __client cookie."""
    return load_config().get("client_cookie", "")


def set_client_cookie(cookie: str) -> None:
    """Save the persistent Clerk __client cookie."""
    cfg = load_config()
    cfg["client_cookie"] = cookie.strip()
    save_config(cfg)


def get_session_id() -> str:
    """Retrieve the Clerk session ID."""
    return load_config().get("session_id", DEFAULT_SESSION_ID)


def get_org_id() -> str:
    """Retrieve the active organization ID."""
    return load_config().get("org_id", DEFAULT_ORG_ID)


def get_active_notebook_id() -> Optional[str]:
    """Retrieve the last active / selected notebook ID from config."""
    return load_config().get("active_notebook_id")


def set_active_notebook_id(nb_id: str) -> None:
    """Persist the active notebook ID in config for zero-typing follow-up commands."""
    if not nb_id:
        return
    clean_id = nb_id if nb_id.startswith("nb_") else f"nb_{nb_id}"
    cfg = load_config()
    cfg["active_notebook_id"] = clean_id
    save_config(cfg)


def clear_active_notebook_id() -> None:
    """Clear the active notebook ID from config."""
    cfg = load_config()
    if "active_notebook_id" in cfg:
        del cfg["active_notebook_id"]
        save_config(cfg)


SESSION_CACHE_FILE = CONFIG_DIR / "session_cache.json"


def _session_cache_path() -> Path:
    return CONFIG_DIR / "session_cache.json"


def get_cached_sandbox_session(notebook_id: str, min_ttl_seconds: int = 90) -> Optional[Dict[str, Any]]:
    """
    Return cached sandbox token payload if still valid and not running under pytest.
    """
    import os
    import time

    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("MOLAB_NO_SESSION_CACHE"):
        return None
    cache_path = _session_cache_path()
    if not cache_path.exists():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        entry = data.get(notebook_id)
        if not isinstance(entry, dict):
            return None
        expires_at = entry.get("expires_at")
        if expires_at is not None:
            # Handle millisecond vs second epoch safely
            exp_sec = expires_at / 1000.0 if expires_at > 1e12 else float(expires_at)
            if exp_sec - min_ttl_seconds <= time.time():
                return None
        if entry.get("sandbox_id") and entry.get("auth_token"):
            return entry
    except Exception:
        pass
    return None


def set_cached_sandbox_session(notebook_id: str, token_obj: Dict[str, Any]) -> None:
    """Persist resolved sandbox session tokens to avoid redundant inspect scrapes."""
    import os
    import sys

    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("MOLAB_NO_SESSION_CACHE"):
        return
    if not token_obj or not token_obj.get("sandbox_id") or not token_obj.get("auth_token"):
        return
    cache_path = _session_cache_path()
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data: Dict[str, Any] = {}
        if cache_path.exists():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
        data[notebook_id] = {
            "sandbox_id": token_obj.get("sandbox_id"),
            "auth_token": token_obj.get("auth_token"),
            "expires_at": token_obj.get("expires_at"),
        }
        cache_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        if sys.platform != "win32":
            cache_path.chmod(0o600)
    except Exception:
        pass
