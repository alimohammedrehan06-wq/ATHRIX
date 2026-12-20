"""ATHRIX 2.0.0 desktop launcher.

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
import subprocess
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "ATHRIX"
VERSION = "2.0.0"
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


def parse_port(raw) -> int:
    """ATHRIX_PORT must be a usable TCP port; fail with a clear message."""
    try:
        port = int(raw)
    except (TypeError, ValueError):
        raise SystemExit(
            f"ATHRIX {VERSION}: ATHRIX_PORT={raw!r} is not a number. "
            "Unset it (a free port is picked automatically) or set e.g. 8765.")
    if not 1 <= port <= 65535:
        raise SystemExit(
            f"ATHRIX {VERSION}: ATHRIX_PORT={port} is out of range (1-65535). "
            "Unset it to let ATHRIX pick a free port.")
    return port


def port_available(port: int) -> bool:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def restrict_acl_windows(folder: Path) -> None:
    """NTFS: data folder (DB + settings.env with API keys) for this user only.

    chmod is a no-op on Windows, so use icacls. Best-effort with a warning:
    a domain/redirected profile must not brick startup.
    """
    if not sys.platform.startswith("win"):
        return
    user = os.getenv("USERNAME") or ""
    domain = os.getenv("USERDOMAIN") or ""
    principal = f"{domain}\\{user}" if domain and user else user
    if not principal:
        return
    try:
        subprocess.run(
            ["icacls", str(folder), "/inheritance:r",
             "/grant:r", f"{principal}:(OI)(CI)F"],
            capture_output=True, timeout=30, check=False)
    except Exception as exc:  # never block startup on ACL tooling
        print(f"Warning: could not restrict permissions on {folder}: {exc}")


def watch_shutdown_request(folder: Path, server) -> None:
    """Graceful stop: installer/rollback drop shutdown.request in the data
    folder; uvicorn then shuts down cleanly (DB checkpoint, lock removed)."""
    flag = folder / "shutdown.request"
    while not server.should_exit:
        if flag.exists():
            try:
                flag.unlink()
            except OSError:
                pass
            print(f"ATHRIX {VERSION}: shutdown requested, stopping gracefully...")
            server.should_exit = True
            return
        time.sleep(0.5)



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
    restrict_acl_windows(folder)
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

    raw_port = os.getenv("ATHRIX_PORT")
    port = parse_port(raw_port) if raw_port else free_port()
    if raw_port and not port_available(port):
        print(f"ATHRIX {VERSION}: port {port} is already in use by another "
              "program. Close it, or unset ATHRIX_PORT so ATHRIX picks a "
              "free port automatically.")
        return 2
    url = f"http://127.0.0.1:{port}/"

    # Import after env is set so DB path + settings take effect.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    try:
        import uvicorn
        from recallops.main import app
    except ImportError as exc:
        print(f"ATHRIX {VERSION}: a required component is missing ({exc}).")
        print("Re-run Install-ATHRIX.bat to repair the installation "
              "(internet needed once for components).")
        return 2

    # Clear any stale shutdown flag, then publish the single-instance lock.
    try:
        (folder / "shutdown.request").unlink()
    except OSError:
        pass
    (folder / "instance.json").write_text(
        json.dumps({"port": port, "pid": os.getpid(), "version": VERSION}),
        encoding="utf-8")

    print(f"{APP_NAME} {VERSION} — AI-Powered Self-Learning Incident Intelligence Agent")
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

    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=watch_shutdown_request, args=(folder, server),
                     daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        print(f"ATHRIX {VERSION}: could not listen on {url} ({exc}). "
              "The port may have been taken after the check; restart "
              "ATHRIX or unset ATHRIX_PORT.")
        return 2
    finally:
        # Remove the lock only if it is still ours (a newer instance may
        # have replaced it); never delete another instance's lock.
        try:
            info = json.loads((folder / "instance.json").read_text(encoding="utf-8"))
            if int(info.get("pid", -1)) == os.getpid():
                (folder / "instance.json").unlink()
        except (OSError, ValueError):
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
