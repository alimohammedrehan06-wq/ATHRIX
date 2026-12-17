@echo off
cd /d %~dp0
if not exist .venv python -m venv .venv
.venv\Scripts\pip install -q -r requirements.txt
echo PROJECT-K local (SQLite: project-k.db unless PROJECT_K_DB_PATH is set) - http://127.0.0.1:8000
.venv\Scripts\uvicorn app:app --host 127.0.0.1 --port 8000
