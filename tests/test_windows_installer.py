"""Static/script tests for the ATHRIX 2.0.0 Windows installer (Phase 5).

These run on Linux: they assert properties of the shipped .bat/.ps1/.iss
scripts and exercise the launcher's pure helpers. They do NOT prove the
installer works on Windows - that still needs a real Windows laptop run.
"""
import importlib.util
import re
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "desktop"


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")


INSTALLER = read("desktop/Install-ATHRIX.bat")
STOP = read("desktop/Stop-ATHRIX.ps1")
ROLLBACK = read("desktop/Rollback-ATHRIX.bat")
RUN_BAT = read("run.bat")
LAUNCHER = read("desktop/athrix_desktop.py")

spec = importlib.util.spec_from_file_location(
    "athrix_desktop", DESKTOP / "athrix_desktop.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


# --- installer brought into source (was zip-only) ---------------------------
def test_installer_and_helpers_exist_in_source():
    for rel in ["desktop/Install-ATHRIX.bat", "desktop/START-HERE.txt",
                "desktop/Stop-ATHRIX.ps1", "desktop/Backup-ATHRIXData.ps1",
                "desktop/Rollback-ATHRIX.bat", "desktop/Test-ATHRIXHealth.ps1",
                "desktop/Write-Sha256Sums.ps1", "desktop/make_sha256sums.py",
                "desktop/athrix.ico"]:
        assert (ROOT / rel).exists(), rel


# --- self-kill fix -----------------------------------------------------------
def test_no_broad_commandline_kill_pattern():
    for text in (INSTALLER, STOP, ROLLBACK):
        assert "-like '*athrix" not in text.lower()
        assert "-like \"*athrix" not in text.lower()
        assert "Programs\\ATHRIX*" not in text
        assert "taskkill" not in text.lower()


def test_stop_matches_exact_exe_and_excludes_own_pid():
    assert "$_.ProcessId -ne $PID" in STOP
    assert "$id -ne $PID" in STOP
    assert 'Join-Path $Dest "python\\python.exe"' in STOP
    assert 'Join-Path $Dest "ATHRIX.exe"' in STOP
    assert "$_.ExecutablePath -eq $exactPython" in STOP
    assert "$_.ExecutablePath -eq $exactExe" in STOP
    # command line must contain the exact script path, not a substring glob
    assert "app\\desktop\\athrix_desktop.py" in STOP
    assert "IndexOf($exactScript" in STOP


def test_graceful_shutdown_then_verify_before_lock_delete():
    assert "shutdown.request" in STOP
    assert "shutdown.request" in LAUNCHER  # launcher watches for it
    assert "server.should_exit = True" in LAUNCHER
    # exit must be verified before any instance.json removal
    verify_at = STOP.index("verified exited")
    lock_delete_at = STOP.index('Remove-Item $lock')
    assert verify_at < lock_delete_at
    assert "Wait-Exit" in STOP
    # failure leaves the lock untouched and aborts
    assert "Lock left untouched" in STOP
    assert "exit 1" in STOP
    # force is only a fallback after the graceful timeout
    assert STOP.index("shutdown.request") < STOP.index("Stop-Process -Id $id -Force")


def test_launcher_never_deletes_another_instances_lock():
    assert 'int(info.get("pid", -1)) == os.getpid()' in LAUNCHER


# --- error checks on every step ---------------------------------------------
def test_installer_checks_errorlevel_throughout():
    assert INSTALLER.count("if errorlevel 1 goto :fail") >= 20
    assert 'set "STEP=' in INSTALLER and "INSTALL FAILED at step: %STEP%" in INSTALLER
    # every powershell invocation is followed (within 2 lines) by a check
    lines = INSTALLER.splitlines()
    for i, line in enumerate(lines):
        if line.strip().lower().startswith("powershell "):
            following = "\n".join(lines[i + 1:i + 3])
            assert "if errorlevel 1 goto :fail" in following, line
    assert ROLLBACK.count("if errorlevel 1 goto :fail") >= 10
    assert RUN_BAT.count("if errorlevel 1") >= 8
    for rel in ["desktop/Stop-ATHRIX.ps1", "desktop/Backup-ATHRIXData.ps1",
                "desktop/Write-Sha256Sums.ps1", "desktop/build_windows.ps1"]:
        assert '$ErrorActionPreference = "Stop"' in read(rel), rel
    assert "LASTEXITCODE" in read("desktop/build_windows.ps1")


def test_installer_verifies_start_with_health_check():
    assert "Test-ATHRIXHealth.ps1" in INSTALLER
    assert "/api/health" in read("desktop/Test-ATHRIXHealth.ps1")


# --- backup / rollback / stale cleanup --------------------------------------
def test_pre_upgrade_backup_and_rollback():
    backup = read("desktop/Backup-ATHRIXData.ps1")
    for name in ["athrix.db", "athrix.db-wal", "settings.env",
                 "project-k.db", "BACKUP-README.txt"]:
        assert name in backup, name
    assert "pre-upgrade-" in INSTALLER
    assert "Backup-ATHRIXData.ps1" in INSTALLER
    # backup happens before the app folder is swapped
    assert INSTALLER.index("Backup-ATHRIXData.ps1") < INSTALLER.index("app-previous")
    assert "app-previous" in ROLLBACK and "athrix.db" in ROLLBACK
    assert "settings.env" in ROLLBACK
    assert "Rollback-ATHRIX.bat" in INSTALLER  # failure message points there


def test_stale_file_cleanup():
    # fresh app folder (previous moved aside) instead of xcopy-over
    assert 'move "%DEST%\\app" "%DEST%\\app-previous"' in INSTALLER
    assert 'mkdir "%DEST%\\app"' in INSTALLER
    for stale in ["app\\.env", "app\\athrix.db", ".pytest_cache",
                  "ATHRIX.lnk", "PROJECT-K.lnk"]:
        assert stale in INSTALLER, stale


# --- downloads: checksum verification ---------------------------------------
def test_downloads_are_pinned_and_checksum_verified():
    assert "get-pip" not in INSTALLER.lower().replace(
        "no unpinned get-pip.py", "")
    # Python embeddable zip: official python.org MD5, checked before extract
    assert "python-3.12.7-embed-amd64.zip" in INSTALLER
    assert "4C0A5A44D4CA1D0BC76FE08EA8B76ADC" in INSTALLER
    assert INSTALLER.index("Get-FileHash") < INSTALLER.index("Expand-Archive")
    # pip wheel: pinned version + SHA256, checked before use
    assert "pip-24.2-py3-none-any.whl" in INSTALLER
    assert ("2CD581CF58AB7FCFCA4CE8EFA6DCACD0DE5BF8D0A3EB9EC927E07405F4D9E2A2"
            in INSTALLER)
    assert "-Algorithm SHA256" in INSTALLER
    assert "checksum mismatch" in INSTALLER.lower()
    # SHA256SUMS generation for installed/release trees
    assert "Write-Sha256Sums.ps1" in INSTALLER
    assert "SHA256SUMS.txt" in INSTALLER
    assert "Get-FileHash" in read("desktop/Write-Sha256Sums.ps1")


def test_make_sha256sums_functional(tmp_path):
    spec2 = importlib.util.spec_from_file_location(
        "make_sha256sums", DESKTOP / "make_sha256sums.py")
    mod = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mod)
    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("world")
    lines = mod.sha256sums(tmp_path, tmp_path / "SHA256SUMS.txt")
    assert len(lines) == 2
    assert all(re.fullmatch(r"[0-9a-f]{64}  .+", ln) for ln in lines)
    assert any(ln.endswith("sub/b.txt") for ln in lines)


# --- dependency / port handling ---------------------------------------------
def test_python_and_port_handling():
    # installer verifies bundled runtime is really 3.12, replaces if not
    assert "sys.version_info[:2]==(3,12)" in INSTALLER
    assert "python-previous" in INSTALLER
    # run.bat: python presence + version + port-in-use messages
    assert "Python was not found" in RUN_BAT
    assert "already in use" in RUN_BAT
    assert "ATHRIX_PORT" in RUN_BAT
    # launcher: friendly invalid/busy port handling, no raw int() crash
    assert "def parse_port" in LAUNCHER
    assert "already in use" in LAUNCHER
    assert "required component is missing" in LAUNCHER
    assert "Install-ATHRIX.bat to repair" in LAUNCHER


def test_parse_port():
    assert launcher.parse_port("8765") == 8765
    for bad in ["abc", "", "0", "70000", "-1"]:
        with pytest.raises(SystemExit):
            launcher.parse_port(bad)


def test_port_available_detects_busy_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        busy = sock.getsockname()[1]
        assert launcher.port_available(busy) is False
    assert launcher.port_available(launcher.free_port()) is True


# --- ACLs --------------------------------------------------------------------
def test_data_dir_acls_current_user_only():
    assert 'icacls "%DATADIR%" /inheritance:r /grant:r "%USERDOMAIN%\\%USERNAME%:(OI)(CI)F"' in INSTALLER
    assert "icacls" in ROLLBACK
    assert "icacls" in LAUNCHER and "/inheritance:r" in LAUNCHER
    assert "USERDOMAIN" in LAUNCHER and "USERNAME" in LAUNCHER


# --- version consistency: 2.0.0 everywhere in scope -------------------------
def test_version_2_0_0_consistent():
    assert launcher.VERSION == "2.0.0"
    assert 'set "VERSION=2.0.0"' in INSTALLER
    assert 'set "VERSION=2.0.0"' in RUN_BAT
    assert '#define MyAppVersion "2.0.0"' in read("desktop/installer.iss")
    scope = [p for p in DESKTOP.iterdir()
             if p.is_file() and p.suffix in {".bat", ".ps1", ".py", ".iss",
                                             ".md", ".txt", ".yml", ".spec"}]
    scope.append(ROOT / "run.bat")
    for path in scope:
        text = path.read_text(encoding="utf-8", errors="replace")
        assert "1.3.0" not in text, path.name
        # 'ATHRIX 2.0' not followed by '.0' is stale, except the deliberate
        # old-shortcut cleanup entry in the installer
        cleaned = text.replace("ATHRIX 2.0.lnk", "")
        assert not re.search(r"ATHRIX 2\.0(?!\.0)", cleaned), path.name
        assert "2.0.0" in text, f"{path.name} has no 2.0.0 version string"
