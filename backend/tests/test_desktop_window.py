from pathlib import Path

from backend import desktop
from backend.desktop_window import WINDOW_MIN_SIZE, start_desktop_window


class FakeWebview:
    def __init__(self) -> None:
        self.settings: dict[str, bool] = {}
        self.window_call: tuple[tuple, dict] | None = None
        self.start_call: dict | None = None

    def create_window(self, *args, **kwargs) -> None:
        self.window_call = (args, kwargs)

    def start(self, **kwargs) -> None:
        self.start_call = kwargs


def test_desktop_window_uses_resizable_zoomable_webview2_shell(tmp_path: Path) -> None:
    webview = FakeWebview()
    start_desktop_window("http://127.0.0.1:47653/", tmp_path, webview)

    assert webview.window_call is not None
    args, window_options = webview.window_call
    assert args == ("敘事工坊", "http://127.0.0.1:47653/")
    assert window_options["resizable"] is True
    assert window_options["zoomable"] is True
    assert window_options["min_size"] == WINDOW_MIN_SIZE
    assert window_options["maximized"] is False
    assert webview.start_call == {
        "gui": "edgechromium",
        "debug": False,
        "private_mode": False,
        "storage_path": str(tmp_path / "webview"),
    }
    assert webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] is True
    assert (tmp_path / "webview").is_dir()


def test_desktop_launch_url_uses_frontend_build_fingerprint() -> None:
    expected_fingerprint = (desktop.FRONTEND_ROOT / "index.html").stat().st_mtime_ns

    assert desktop.desktop_launch_url() == f"{desktop.APP_URL}?build={expected_fingerprint}"


def test_desktop_index_disables_cache() -> None:
    response = desktop.desktop_index()

    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["expires"] == "0"
