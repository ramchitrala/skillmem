"""Project settings.

All tunable values live in config.yaml, so an experiment changes one file.
Folder paths can be overridden with environment variables. Tests and check
scripts use that to work in throwaway folders instead of the real data.
"""
import functools
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

# Some libraries send usage statistics online by default. This is a privacy
# study, so nothing leaves the laptop that the study does not need. The
# libraries read these variables when they are imported, so every module
# imports this file before them.
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")   # Hugging Face
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")   # Chroma


def project_root() -> Path:
    # This file sits in <root>/src/skillmem/, two folders below the root.
    return Path(__file__).resolve().parents[2]


@functools.lru_cache(maxsize=1)
def load_config() -> dict:
    root = project_root()
    # The API key lives in .env. Loading it here means every module that
    # reads the settings also has the key in its environment.
    load_dotenv(root / ".env")
    with open(root / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _resolve(path_text: str) -> Path:
    path = Path(path_text)
    return path if path.is_absolute() else project_root() / path


def _folder(env_name: str, config_key: str) -> Path:
    # Read the environment on every call (not cached), so a test can point
    # a folder somewhere else at any time.
    override = os.environ.get(env_name)
    if override:
        return Path(override)
    return _resolve(load_config()["paths"][config_key])


def users_dir() -> Path:
    return _folder("SKILLMEM_USERS_DIR", "users_dir")


def logs_dir() -> Path:
    return _folder("SKILLMEM_LOGS_DIR", "logs_dir")


def index_dir() -> Path:
    return _folder("SKILLMEM_INDEX_DIR", "index_dir")


def data_dir() -> Path:
    return _resolve(load_config()["paths"]["data_dir"])
