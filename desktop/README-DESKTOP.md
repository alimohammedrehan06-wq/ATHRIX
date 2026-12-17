# PROJECT-K desktop (Windows)

## Easiest: installer from GitHub Releases
1. Open https://github.com/alimohammedrehan06-wq/ATHRIX/releases
2. Download **PROJECT-K-Setup.exe** from the newest "PROJECT-K desktop build".
3. Double-click it. Windows SmartScreen may warn because the app is unsigned:
   click **More info -> Run anyway**. (Unsigned = no paid code-signing
   certificate; the source is public in this repo.)
4. Finish install, then double-click the **PROJECT-K** Desktop shortcut.
   A small console window opens and your browser opens the app.
   Keep the console open while using it; close it / Ctrl+C to stop.
5. Sign up in the app and start. No Python, VS Code or terminal needed.

Portable option: download **PROJECT-K-portable.zip**, unzip anywhere,
double-click `PROJECT-K\PROJECT-K.exe`.

## Your data and API keys
- Data folder: `%LOCALAPPDATA%\PROJECT-K` (database, settings, logs).
- API keys: edit `%LOCALAPPDATA%\PROJECT-K\settings.env`
  (set `MEMORY_MODE=hindsight` + `HINDSIGHT_API_KEY=...`), save, restart.
  Never share or commit that file. No keys are embedded in the download.
- Uninstall: Windows Settings -> Apps -> PROJECT-K. Uninstalling removes the
  program but **keeps** `%LOCALAPPDATA%\PROJECT-K` so your data survives;
  delete that folder manually for a full wipe.

## Build it yourself
GitHub: Actions tab -> "Build PROJECT-K desktop (Windows)" -> Run workflow,
then download the artifact / release. Locally on Windows:
`powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1`
