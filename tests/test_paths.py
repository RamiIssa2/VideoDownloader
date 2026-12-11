import importlib
import sys
from pathlib import Path

import app.infra.paths as paths


def test_development_paths_are_in_the_project(monkeypatch):
    # (the tools folder can be pointed elsewhere by an environment variable)
    monkeypatch.delenv("VIDEODOWNLOADER_TOOLS_DIR", raising=False)
    importlib.reload(paths)
    assert not paths.FROZEN
    assert paths.TOOLS_DIR == paths.PROJECT_ROOT / "tools"
    assert paths.LOGS_DIR == paths.PROJECT_ROOT / "logs"


def test_installed_app_keeps_tools_beside_the_exe_and_logs_in_user_data(
        monkeypatch, tmp_path):
    exe = tmp_path / "install" / "VideoDownloader.exe"
    exe.parent.mkdir()
    exe.write_text("x")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    monkeypatch.delenv("VIDEODOWNLOADER_TOOLS_DIR", raising=False)
    try:
        frozen = importlib.reload(paths)
        assert frozen.TOOLS_DIR == exe.parent.resolve() / "tools"
        assert frozen.LOGS_DIR == tmp_path / "data" / "VideoDownloader" / "logs"
    finally:
        monkeypatch.undo()
        importlib.reload(paths)


def test_user_data_dir_uses_local_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.user_data_dir() == tmp_path / "VideoDownloader"


def test_settings_file_is_in_user_data(monkeypatch, tmp_path):
    from app.infra.settings import default_settings_file
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert default_settings_file() == Path(tmp_path) / "VideoDownloader" / "settings.json"


def test_app_icon_file_exists():
    assert (paths.ASSETS_DIR / "app.ico").is_file()


def test_tools_folder_can_be_pointed_elsewhere(monkeypatch, tmp_path):
    monkeypatch.setenv("VIDEODOWNLOADER_TOOLS_DIR", str(tmp_path / "t"))
    try:
        assert importlib.reload(paths).TOOLS_DIR == tmp_path / "t"
    finally:
        monkeypatch.undo()
        importlib.reload(paths)
