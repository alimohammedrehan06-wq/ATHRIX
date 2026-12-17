"""PROJECT-K desktop launcher.

Double-click entry point (packaged as PROJECT-K.exe on Windows):
- data + settings live in the per-user app-data folder, never beside the exe
  (%LOCALAPPDATA%\\PROJECT-K on Windows, ~/.local/share/PROJECT-K elsewhere;
  override with PROJECT_K_DATA_DIR)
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

APP_NAME = "PROJECT-K"
SETTINGS_TEMPLATE = """# PROJECT-K desktop settings. Edit, save, restart the app.
# Never share this file: it may contain your API keys.
MEMORY_MODE=mock
# For live Hindsight memory, set MEMORY_MODE=hindsight and your key:
HINDSIGHT_BASE_URL=https://api.hindsight.ai
HINDSIGHT_API_KEY=
HINDSIGHT_BANK_PREFIX=recallops
LLM_MODE=disabled
GROQ_API_KEY=
"""


def data_dir() -> Path:
    override = os.getenv("PROJECT_K_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP_NAME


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
    os.environ.setdefault("PROJECT_K_DB_PATH", str(folder / "project-k.db"))

    existing = running_instance(folder)
    if existing and "--new-instance" not in sys.argv:
        url = f"http://127.0.0.1:{existing['port']}/"
        print(f"{APP_NAME} is already running: {url}")
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        return 0

    port = int(os.getenv("PROJECT_K_PORT") or free_port())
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
