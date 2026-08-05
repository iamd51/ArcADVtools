from __future__ import annotations

from pathlib import Path
from types import ModuleType


WINDOW_TITLE = "敘事工坊"
WINDOW_WIDTH = 1440
WINDOW_HEIGHT = 900
WINDOW_MIN_SIZE = (1024, 680)


def start_desktop_window(url: str, data_root: Path, webview_module: ModuleType | None = None) -> None:
    if webview_module is None:
        import webview as webview_module

    storage_path = data_root / "webview"
    storage_path.mkdir(parents=True, exist_ok=True)
    webview_module.settings["ALLOW_DOWNLOADS"] = True
    webview_module.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview_module.create_window(
        WINDOW_TITLE,
        url,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=WINDOW_MIN_SIZE,
        resizable=True,
        maximized=False,
        zoomable=True,
        text_select=True,
        background_color="#f4f7fb",
    )
    webview_module.start(
        gui="edgechromium",
        debug=False,
        private_mode=False,
        storage_path=str(storage_path),
    )
