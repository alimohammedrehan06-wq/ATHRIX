"""FastAPI entrypoint (repo root): ``uvicorn app:app``.

PROJECT-K runs locally: structured data is a persistent SQLite file on
this machine (see recallops/stores.py). No serverless persistence is
claimed — a host with an ephemeral filesystem would lose that file.
"""
from recallops.main import app  # noqa: F401
