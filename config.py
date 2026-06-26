"""
Configuration management for SHM Sticker Print Service.

Stores and retrieves settings from a local config.json file,
including security tokens, CORS settings, printer settings, and logo.
"""

import json
import os
from typing import Any

# Path to the config file — stored alongside the application
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

# Default configuration values
DEFAULT_CONFIG: dict[str, Any] = {
    "api_token": "",               # Secret token that Frappe will send to authenticate
    "allowed_origin": "*",         # CORS origin (e.g., https://erp.yourdomain.com)
    "logo_path": "",               # Path to the uploaded SHM logo
    "printer_name": "",
    "printer_type": "windows",     # "usb", "network", "serial", or "windows"
    "printer_address": "",         # IP:port for network, COM port for serial
    "print_data_type": "raw",      # "raw" (Thermal ESC/POS) or "text" (Plain text)
    "auto_start_worker": False,    # Auto-start print worker on app startup
    # Thermal receipt layout settings
    "paper_width": 42,             # Characters per line (42 for 80mm paper)
    "auto_cut": True,              # Send ESC/POS paper cut after printing
    "feed_lines": 3,               # Blank lines before cut (for tear-off)
}

# In-memory cache of the current configuration
_config: dict[str, Any] = {}


def load_config() -> dict[str, Any]:
    """
    Load configuration from config.json on disk.

    If the file does not exist, returns a copy of the default config.
    Merges any missing keys from DEFAULT_CONFIG so that new fields
    added in future versions are always present.

    Returns:
        dict: The loaded configuration dictionary.
    """
    global _config

    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                stored = json.load(f)

            # Merge defaults for any keys not yet in the stored config
            merged = {**DEFAULT_CONFIG, **stored}
            _config = merged
        except (json.JSONDecodeError, IOError) as exc:
            print(f"[config] Warning: Failed to read {CONFIG_FILE}: {exc}")
            _config = DEFAULT_CONFIG.copy()
    else:
        _config = DEFAULT_CONFIG.copy()

    # If no token exists, generate a random one
    if not _config.get("api_token"):
        import secrets
        _config["api_token"] = secrets.token_hex(16)
        
    return _config.copy()


def save_config(data: dict[str, Any]) -> dict[str, Any]:
    """
    Save the provided configuration dictionary to config.json.

    Merges the incoming data with DEFAULT_CONFIG so that every
    expected key is present and correctly typed.

    Args:
        data: A dict of configuration values to persist.

    Returns:
        dict: The saved configuration dictionary.

    Raises:
        IOError: If the file cannot be written.
    """
    global _config

    # Start from defaults, overlay with incoming data
    merged = {**DEFAULT_CONFIG, **data}

    # Strip whitespace from string fields
    for key in ("api_token", "allowed_origin",
                "printer_name", "printer_type", "printer_address", "logo_path", "print_data_type"):
        if isinstance(merged.get(key), str):
            merged[key] = merged[key].strip()

    _config = merged

    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    return _config.copy()


def get_config() -> dict[str, Any]:
    """
    Return the current in-memory configuration.

    If the config has not been loaded yet, loads it from disk first.

    Returns:
        dict: The current configuration dictionary.
    """
    if not _config:
        load_config()
    return _config.copy()


def is_configured() -> bool:
    """
    Check whether the minimum required settings are present.

    The service needs at least a printer name to operate.

    Returns:
        bool: True if the essential fields are populated.
    """
    cfg = get_config()
    return all([
        cfg.get("printer_name"),
    ])
