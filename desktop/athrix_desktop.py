"""ATHRIX desktop launcher.

Double-click entry point (packaged as ATHRIX.exe on Windows):
- data + settings live in the per-user app-data folder, never beside the exe
  (%LOCALAPPDATA%\\ATHRIX on Windows, ~/.local/share/ATHRIX elsewhere;
  override with ATHRIX_DATA_DIR)
- settings.env in that folder is loaded if present (created from a template
  on first run, no secrets embedded); real environment variables win
- single instance: a second launch just reopens the running app
- picks a free 127.0.0.1 port, starts the server, opens the app window
  (default browser), clean shutdown on Ctrl+C / window close of console
"""
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "ATHRIX"
SETTINGS_TEMPLATE = """# ATHRIX desktop settings. Edit, save, restart the app.
# Never share this file: it may contain your API keys.
MEMORY_MODE=mock
# For live Hindsight memory, set MEMORY_MODE=hindsight and your key:
HINDSIGHT_BASE_URL=https://api.hindsight.ai
HINDSIGHT_API_KEY=
HINDSIGHT_BANK_PREFIX=recallops
LLM_MODE=disabled
GROQ_API_KEY=
"""


# Pre-rename names, honoured for migration only (see README-DESKTOP.md):
# an existing legacy data folder / settings / database keeps working.
_LEGACY_APP_NAME = "PROJECT-K"
_LEGACY_ENV_PREFIX = "PROJECT_K_"


def _apply_legacy_env_aliases():
    for key in list(os.environ):
        if key.startswith(_LEGACY_ENV_PREFIX):
            os.environ.setdefault("ATHRIX_" + key[len(_LEGACY_ENV_PREFIX):],
                                  os.environ[key])


def data_dir() -> Path:
    _apply_legacy_env_aliases()
    override = os.getenv("ATHRIX_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = Path(os.getenv("LOCALAPPDATA")
                    or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.getenv("XDG_DATA_HOME")
                    or Path.home() / ".local" / "share")
    new_folder, legacy_folder = base / APP_NAME, base / _LEGACY_APP_NAME
    # Migration: keep using the pre-rename folder (data + settings.env with
    # API keys) until/unless a new ATHRIX folder exists.
    if legacy_folder.is_dir() and not new_folder.is_dir():
        return legacy_folder
    return new_folder


def load_settings(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    settings = folder / "settings.env"
    if not settings.exists():
        settings.write_text(SETTINGS_TEMPLATE, encoding="utf-8")
        try:
            settings.chmod(0o600)
        except OSError:
            pass
    for line in settings.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value
    _apply_legacy_env_aliases()  # old settings.env may use legacy names
    return settings


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def running_instance(folder: Path):
    lock = folder / "instance.json"
    try:
        info = json.loads(lock.read_text(encoding="utf-8"))
        if healthy(int(info["port"])):
            return info
    except Exception:
        pass
    return None


def main() -> int:
    folder = data_dir()
    settings = load_settings(folder)
    _db = folder / "athrix.db"
    if not _db.exists() and (folder / "project-k.db").exists():
        _db = folder / "project-k.db"  # pre-rename database, keep using it
    os.environ.setdefault("ATHRIX_DB_PATH", str(_db))

    existing = running_instance(folder)
    if existing and "--new-instance" not in sys.argv:
        url = f"http://127.0.0.1:{existing['port']}/"
        print(f"{APP_NAME} is already running: {url}")
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        return 0

    port = int(os.getenv("ATHRIX_PORT") or free_port())
    url = f"http://127.0.0.1:{port}/"
    (folder / "instance.json").write_text(
        json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")

    # Import after env is set so DB path + settings take effect.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import uvicorn
    from recallops.main import app

    print(f"{APP_NAME} — AI-Powered Self-Learning Incident Intelligence Agent")
    print(f"Open: {url}")
    print(f"Data: {folder}")
    print(f"Settings (API keys): {settings}")
    print("Keep this window open while using the app. Ctrl+C stops it.")

    if "--no-browser" not in sys.argv:
        def opener():
            for _ in range(100):
                if healthy(port):
                    webbrowser.open(url)
                    return
                time.sleep(0.2)
        threading.Thread(target=opener, daemon=True).start()

    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    except KeyboardInterrupt:
        pass
    finally:
        try:
            (folder / "instance.json").unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
