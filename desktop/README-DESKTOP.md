# ATHRIX 2.0.0 desktop (Windows)

## Install (zip)
1. Extract the ATHRIX 2.0.0 zip fully (right-click > Extract All); do not
   run anything from inside the zip.
2. Double-click `Install-ATHRIX.bat`. It gracefully closes the old ATHRIX
   (exact installed process only), backs up your database/settings to
   `%LOCALAPPDATA%\ATHRIX\backups\pre-upgrade-<date-time>`, restricts the
   data folder to your Windows user (icacls), installs a fresh app folder
   (previous one kept as `app-previous` for rollback), downloads a
   checksum-verified Python 3.12.7 runtime + pinned pip wheel on first
   install, writes `SHA256SUMS.txt` for the installed tree, creates the
   **ATHRIX 2.0.0** Desktop shortcut, starts the app, and verifies it
   answers `/api/health`. Every step is error-checked; a failure names the
   step instead of printing "Done".
3. Keep the small console window open; close it / Ctrl+C to stop. If the
   browser shows the old screen after an upgrade, press Ctrl+F5 once.
4. Sign up in the app and start. No system Python, VS Code, or terminal
   needed. Internet is needed for the first install (runtime + components)
   and for component updates on upgrade.

Unsigned build: Windows SmartScreen may warn because there is no paid
code-signing certificate - click **More info -> Run anyway**. Download
integrity: the Python zip is verified against the official MD5 published
on python.org, the pip wheel against its pinned PyPI SHA256, and the
installed tree is covered by `%LOCALAPPDATA%\Programs\ATHRIX\SHA256SUMS.txt`
(regenerate/verify with `desktop\Write-Sha256Sums.ps1` or
`desktop\make_sha256sums.py`).

## Rollback
Run `Rollback-ATHRIX.bat` (installer folder, or
`%LOCALAPPDATA%\Programs\ATHRIX\app\desktop\`). It stops ATHRIX, swaps
the previous app folder back, and restores the database/settings from the
newest pre-upgrade backup (pass a backup folder path to choose another).
Restoring loses anything entered after that backup. An older app refuses a
newer-schema database by design, which is why rollback restores both.

## Your data and API keys
- Data folder: `%LOCALAPPDATA%\ATHRIX` (database, settings, backups),
  ACL-restricted to your Windows user by the installer and launcher.
- API keys: edit `%LOCALAPPDATA%\ATHRIX\settings.env`
  (set `MEMORY_MODE=hindsight` + your `HINDSIGHT_API_KEY`), save, restart.
  Never share or commit that file, or the `backups` folder. No keys are
  embedded in the download.
- Port: a free `127.0.0.1` port is picked automatically. `ATHRIX_PORT`
  overrides it; an invalid or already-used port now fails with a clear
  message instead of a traceback or a silent clash.
- Uninstall: delete `%LOCALAPPDATA%\Programs\ATHRIX` and the shortcut.
  Your data stays in `%LOCALAPPDATA%\ATHRIX` until you delete it.

## Installer .exe (only if a release is actually published)
`desktop\installer.iss` (Inno Setup, version 2.0.0) and
`desktop\build_windows.ps1` build `ATHRIX-Setup.exe` + a portable zip +
`SHA256SUMS.txt` on Windows. Do not promise a GitHub Releases download
until a release is live-checked; the zip installer above is the supported
path today.

## Build it yourself
GitHub: Actions tab -> "Build ATHRIX 2.0.0 desktop (Windows)" -> Run
workflow, then download the artifact / release. Locally on Windows:
`powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1`

## One-time: enable the automatic Windows build
The Muse GitHub App cannot create workflow files (403, no workflows
permission), so add it once yourself (2 minutes):
1. Open https://github.com/alimohammedrehan06-wq/ATHRIX -> Add file ->
   Create new file -> name it `.github/workflows/build-desktop.yml`
2. Paste the contents of `desktop/build-desktop-workflow.yml` from this
   repo (also included in the zips) and commit.
3. Actions tab -> "Build ATHRIX 2.0.0 desktop (Windows)" -> Run workflow.
4. When green, download the artifacts and verify `SHA256SUMS.txt`.

## Renamed from PROJECT-K (migration)
ATHRIX is the same app, renamed. Existing installs keep working:
- If `%LOCALAPPDATA%\PROJECT-K` exists and `%LOCALAPPDATA%\ATHRIX` does
  not, the launcher keeps using the old folder, so your database and
  `settings.env` (API keys) are untouched.
- A pre-rename `project-k.db` database file is still opened when no
  `athrix.db` exists yet.
- Legacy `PROJECT_K_*` environment variables in an old `.env` /
  `settings.env` are still honoured (mapped to `ATHRIX_*`); new installs
  should use the `ATHRIX_*` names.
- The installer removes the old PROJECT-K and pre-2.0.0 ATHRIX Desktop
  shortcuts; the old program folder under
  `%LOCALAPPDATA%\Programs\PROJECT-K` can be deleted manually once
  ATHRIX 2.0.0 runs.
