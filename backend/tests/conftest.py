import os

# Test-only values; CI and local runs can override them through the environment.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://planner:test-only@localhost:5432/planner_test"
)
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-0123456789abcdef0123456789")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("COOKIE_SECURE", "false")
