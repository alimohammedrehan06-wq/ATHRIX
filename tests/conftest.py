"""Every test runs against a throwaway SQLite database, never the repo's
project-k.db. Pytest loads this before any test module imports the app, so
the module-level store in recallops.main opens the temp file. Store-level
tests additionally use their own tmp_path databases."""
import os
import tempfile

os.environ["PROJECT_K_DB_PATH"] = os.path.join(
    tempfile.mkdtemp(prefix="project-k-tests-"), "test.db")
os.environ["MEMORY_MODE"] = "mock"
os.environ.pop("LLM_MODE", None)
