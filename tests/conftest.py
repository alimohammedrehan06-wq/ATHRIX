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
# Rate limits are production defaults; the suite makes many calls from
# one test IP, so raise them here. Security tests lower them explicitly.
os.environ.setdefault("PROJECT_K_RATE_API_PER_MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_SIGNUP_PER_HOUR", "100000")
os.environ.setdefault("PROJECT_K_RATE_LOGIN_PER_5MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_LOGIN_EMAIL_PER_5MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_LOGIN_IP_PER_5MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_MEMORY_PER_MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_BENCHMARK_PER_MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_MFA_PER_5MIN", "100000")
os.environ.setdefault("PROJECT_K_RATE_SSO_PER_5MIN", "100000")
