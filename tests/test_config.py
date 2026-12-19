import importlib
import os

from skillmem import config


def test_library_usage_statistics_are_off(monkeypatch):
    monkeypatch.delenv("HF_HUB_DISABLE_TELEMETRY", raising=False)
    monkeypatch.delenv("ANONYMIZED_TELEMETRY", raising=False)
    importlib.reload(config)
    assert os.environ["HF_HUB_DISABLE_TELEMETRY"] == "1"
    assert os.environ["ANONYMIZED_TELEMETRY"] == "False"


def test_users_dir_follows_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLMEM_USERS_DIR", str(tmp_path / "u"))
    assert config.users_dir() == tmp_path / "u"


def test_relative_paths_resolve_to_project_root(monkeypatch):
    monkeypatch.delenv("SKILLMEM_INDEX_DIR")
    assert config.index_dir() == config.project_root() / "data" / "index"


def test_load_config_works_from_any_folder(tmp_path, monkeypatch):
    # Streamlit and the scripts can start from another folder; the project's
    # config.yaml must still be found.
    config.load_config.cache_clear()
    monkeypatch.chdir(tmp_path)
    cfg = config.load_config()
    assert {"paths", "models", "style", "privacy", "budget"} <= set(cfg)
