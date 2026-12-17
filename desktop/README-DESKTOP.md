# ATHRIX desktop (Windows)

## Easiest: installer from GitHub Releases
1. Open https://github.com/alimohammedrehan06-wq/ATHRIX/releases
2. Download **ATHRIX-Setup.exe** from the newest "ATHRIX desktop build".
3. Double-click it. Windows SmartScreen may warn because the app is unsigned:
   click **More info -> Run anyway**. (Unsigned = no paid code-signing
   certificate; the source is public in this repo.)
4. Finish install, then double-click the **ATHRIX** Desktop shortcut.
   A small console window opens and your browser opens the app.
   Keep the console open while using it; close it / Ctrl+C to stop.
5. Sign up in the app and start. No Python, VS Code or terminal needed.

Portable option: download **ATHRIX-portable.zip**, unzip anywhere,
double-click `ATHRIX\ATHRIX.exe`.

## Your data and API keys
- Data folder: `%LOCALAPPDATA%\ATHRIX` (database, settings, logs).
- API keys: edit `%LOCALAPPDATA%\ATHRIX\settings.env`
  (set `MEMORY_MODE=hindsight` + `HINDSIGHT_API_KEY=...`), save, restart.
  Never share or commit that file. No keys are embedded in the download.
- Uninstall: Windows Settings -> Apps -> ATHRIX. Uninstalling removes the
  program but **keeps** `%LOCALAPPDATA%\ATHRIX` so your data survives;
  delete that folder manually for a full wipe.

## Build it yourself
GitHub: Actions tab -> "Build ATHRIX desktop (Windows)" -> Run workflow,
then download the artifact / release. Locally on Windows:
`powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1`

## One-time: enable the automatic Windows build
The Muse GitHub App cannot create workflow files (403, no workflows
permission), so add it once yourself (2 minutes):
1. Open https://github.com/alimohammedrehan06-wq/ATHRIX -> Add file ->
   Create new file -> name it `.github/workflows/build-desktop.yml`
2. Paste the contents of `desktop/build-desktop-workflow.yml` from this repo
   (also included in the zips) and commit.
3. Actions tab -> "Build ATHRIX desktop (Windows)" -> Run workflow.
4. When green, download ATHRIX-Setup.exe from Releases.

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
- The installer removes the old PROJECT-K Desktop shortcut; the old
  program folder under `%LOCALAPPDATA%\Programs\PROJECT-K` can be
  deleted manually once ATHRIX runs.
