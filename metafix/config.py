"""Runtime configuration and shared desktop session state."""
import json
import logging

from .app_log import APP_DIR

CONFIG = APP_DIR / "data" / "config.json"
state = {"files": [], "last_batch": [], "config": {}}

def load_config():
    if CONFIG.exists():
        try:
            # utf-8-sig also reads files saved with a BOM, which Windows editors can add.
            with CONFIG.open("r", encoding="utf-8-sig") as config_file:
                return json.load(config_file)
        except (OSError, ValueError) as error:
            logging.getLogger(__name__).warning("Settings could not be read, so defaults are used: %s", error)
    return {}


def save_config(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with CONFIG.open("w", encoding="utf-8") as config_file:
        json.dump(cfg, config_file, indent=2)


state["config"] = load_config()
