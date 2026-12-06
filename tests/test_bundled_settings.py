"""Instalação sem o clone: a configuração padrão empacotada e a pasta de trabalho obrigatória."""

import json

import pytest

from panorama_cleanup import config
from panorama_cleanup.errors import ConfigError


def test_bundled_settings_equal_the_project_settings():
    assert json.loads(config.BUNDLED_SETTINGS_FILE.read_text(encoding="utf-8")) == json.loads(
        config.DEFAULT_SETTINGS_FILE.read_text(encoding="utf-8"))


def test_without_clone_the_workdir_is_required(tmp_path, monkeypatch):
    missing = tmp_path / "config" / "settings.json"
    monkeypatch.setattr(config, "DEFAULT_SETTINGS_FILE", missing)
    with pytest.raises(ConfigError, match="--workdir"):
        config.load_settings(missing)


def test_without_clone_the_bundled_settings_are_used_under_the_workdir(tmp_path, monkeypatch):
    missing = tmp_path / "config" / "settings.json"
    monkeypatch.setattr(config, "DEFAULT_SETTINGS_FILE", missing)
    work = tmp_path / "trabalho"
    work.mkdir()
    settings = config.load_settings(missing, root=work)
    assert settings.root == work.resolve()
    assert settings.input_dir == (work / "input").resolve()


def test_an_explicit_missing_config_is_still_an_error(tmp_path):
    with pytest.raises(ConfigError, match="não encontrado"):
        config.load_settings(tmp_path / "outro" / "settings.json", root=tmp_path)
