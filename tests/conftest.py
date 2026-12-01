"""Shared fixtures. All tests run against an isolated data/runtime under
tests/artifacts with the mock engine, on test-only port 6302."""

import os
import shutil
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ARTIFACTS = TESTS_DIR / "artifacts"

os.environ["STUDIO_ENGINE_MOCK"] = "1"
os.environ["STUDIO_DATA_DIR"] = str(ARTIFACTS / "data")
os.environ["STUDIO_RUNTIME_DIR"] = str(ARTIFACTS / "runtime")
os.environ["STUDIO_BACKEND_PORT"] = "6302"

sys.path.insert(0, str(TESTS_DIR.parent / "backend"))

import pytest


@pytest.fixture(scope="session")
def client():
    shutil.rmtree(ARTIFACTS, ignore_errors=True)
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client
