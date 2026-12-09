from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path


TEST_DATA_ROOT = Path(tempfile.mkdtemp(prefix="arcadvtools-pytest-")).resolve()
os.environ["ARCADV_DATA_ROOT"] = str(TEST_DATA_ROOT)


def pytest_sessionfinish() -> None:
    """Release SQLite handles and remove only this session's isolated data."""
    from backend.app import main as main_module

    main_module.engine.dispose()
    safe_target = TEST_DATA_ROOT.parent == Path(tempfile.gettempdir()).resolve() and TEST_DATA_ROOT.name.startswith("arcadvtools-pytest-")
    if not safe_target:
        raise RuntimeError(f"Refusing to remove unexpected pytest data path: {TEST_DATA_ROOT}")

    for attempt in range(20):
        try:
            shutil.rmtree(TEST_DATA_ROOT, ignore_errors=False)
            return
        except (OSError, PermissionError):
            if attempt == 19:
                raise
            time.sleep(0.05)
