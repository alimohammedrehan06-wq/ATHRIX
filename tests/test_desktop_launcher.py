import importlib.util, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pk_desktop", ROOT / "desktop" / "project_k_desktop.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

def test_data_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("PROJECT_K_DATA_DIR", str(tmp_path / "data"))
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
    for rel in ["desktop/PROJECT-K.spec", "desktop/installer.iss",
                "desktop/build_windows.ps1", "desktop/project-k.ico",
                ".github/workflows/build-desktop.yml"]:
        assert (ROOT / rel).exists(), rel
    wf = (ROOT / ".github/workflows/build-desktop.yml").read_text()
    assert "windows-latest" in wf and "PROJECT-K-Setup.exe" in wf
