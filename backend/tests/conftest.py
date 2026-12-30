import os

import pytest


def pytest_configure(config):
    for var in ("DATABASE_URL", "DATABASE_SYNC_URL"):
        url = os.environ.get(var, "")
        if not url.rstrip("/").endswith("/tandyropt_test"):
            raise pytest.UsageError(f"{var} must point to the isolated tandyropt_test database")
    if os.environ.get("ENVIRONMENT") != "test":
        raise pytest.UsageError("ENVIRONMENT must be 'test'")
