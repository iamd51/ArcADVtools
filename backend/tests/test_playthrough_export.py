import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.main import PLAYTHROUGH_ENGINE_PATH, app, playthrough_engine_script

client = TestClient(app)
assert client.post("/api/projects/project-yumachi/open").status_code == 200
ROOT = Path(__file__).resolve().parents[2]


def test_offline_html_inlines_the_shared_playthrough_engine():
    response = client.get("/api/projects/project-yumachi/exports/html")
    assert response.status_code == 200
    page = response.content.decode("utf-8")
    assert "__ARCADV_PLAYTHROUGH_ENGINE__" not in page
    assert "const ArcPlaythrough=(function(){" in page
    assert 'data-action="play"' in page and "試玩路線" in page
    script = playthrough_engine_script()
    assert not re.search(r"^\s*export\b", script, flags=re.MULTILINE)
    for name in ("buildPlaythroughModel", "startPlaythrough", "getChoices", "choose", "stepBack", "isRouteEnd"):
        assert name in script.rsplit("return {", 1)[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_inlined_engine_is_valid_javascript(tmp_path):
    script = tmp_path / "engine.js"
    script.write_text(playthrough_engine_script() + "\nif(typeof ArcPlaythrough.getChoices!=='function')throw new Error('missing');\n", encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_windows_package_ships_the_playthrough_engine():
    spec = (ROOT / "packaging" / "ArcADVtools.spec").read_text(encoding="utf-8")
    assert '"playthrough_engine.mjs"), "backend/app"' in spec
    assert '"playthrough_runner.mjs"), "backend/app"' in spec
    assert PLAYTHROUGH_ENGINE_PATH.is_file()
