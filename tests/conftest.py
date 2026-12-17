import os
import sys
import tempfile
from pathlib import Path

import eppy
import pytest

# Both are read when `util`/`main` are imported, so they must be set before any test imports those.
# The tests must never read or write the real ~/de-cist cache.
os.environ["DE_CIST_CACHE"] = tempfile.mkdtemp(prefix="de-cist-tests-")
# No test runs EnergyPlus, so an IDD bundled with eppy is enough on machines without it (such as CI).
if "ENERGYPLUS_IDD" not in os.environ and not Path("C:/EnergyPlusV23-1-0/Energy+.idd").is_file():
    os.environ["ENERGYPLUS_IDD"] = str(Path(eppy.__file__).parent / "resources" / "iddfiles" / "Energy+V8_6_0.idd")

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def main_mod(tmp_path, monkeypatch):
    """The `main` module with all user caches redirected to a temp dir (never ~/de-cist)."""
    import main

    monkeypatch.setattr(main, "cache_root", tmp_path)
    monkeypatch.setattr(main, "caches", {})
    yield main
    for c in main.caches.values():
        c.close()


@pytest.fixture
def client(main_mod):
    # No `with` block: the lifespan (full data load) must not run.
    return TestClient(main_mod.app)
