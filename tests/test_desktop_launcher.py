import importlib.util, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("athrix_desktop", ROOT / "desktop" / "athrix_desktop.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

def test_data_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("ATHRIX_DATA_DIR", str(tmp_path / "data"))
    assert mod.data_dir() == tmp_path / "data"

def test_settings_created_without_secrets_and_loaded(tmp_path, monkeypatch):
    monkeypatch.delenv("MEMORY_MODE", raising=False)
    p = mod.load_settings(tmp_path)
    text = p.read_text()
    assert "HINDSIGHT_API_KEY=\n" in text and "gsk_" not in text
    assert os.environ.get("MEMORY_MODE") == "mock"

def test_free_port_and_unhealthy():
    assert mod.free_port() > 0
    assert mod.healthy(mod.free_port()) is False

def test_packaging_files_exist():
    for rel in ["desktop/ATHRIX.spec", "desktop/installer.iss",
                "desktop/build_windows.ps1", "desktop/athrix.ico",
                ".github/workflows/build-desktop.yml"]:
        assert (ROOT / rel).exists(), rel
    wf = (ROOT / ".github/workflows/build-desktop.yml").read_text()
    assert "windows-latest" in wf and "ATHRIX-Setup.exe" in wf


def test_legacy_env_and_data_folder_migration(tmp_path, monkeypatch):
    # Old settings.env names still work via alias mapping.
    monkeypatch.setenv("PROJECT_K_PORT", "8123")
    monkeypatch.delenv("ATHRIX_PORT", raising=False)
    mod._apply_legacy_env_aliases()
    assert os.environ["ATHRIX_PORT"] == "8123"
    # Existing pre-rename data folder is kept when no ATHRIX folder exists.
    monkeypatch.delenv("ATHRIX_DATA_DIR", raising=False)
    monkeypatch.delenv("PROJECT_K_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(mod.sys, "platform", "win32")
    (tmp_path / "PROJECT-K").mkdir()
    assert mod.data_dir() == tmp_path / "PROJECT-K"
    (tmp_path / "ATHRIX").mkdir()
    assert mod.data_dir() == tmp_path / "ATHRIX"
