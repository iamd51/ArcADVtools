from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path


APP_PORT = 47653
APP_URL = f"http://127.0.0.1:{APP_PORT}/"
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])).resolve()
DATA_ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ArcADVtools"
os.environ.setdefault("ARCADV_DATA_ROOT", str(DATA_ROOT))
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from fastapi import HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
import pystray  # noqa: E402
import uvicorn  # noqa: E402

from backend.app.main import app  # noqa: E402


FRONTEND_ROOT = BUNDLE_ROOT / "frontend" / "dist"
STATIC_ROOT = FRONTEND_ROOT / "app-static"
if not (FRONTEND_ROOT / "index.html").is_file() or not STATIC_ROOT.is_dir():
    raise RuntimeError("找不到已建置的前端，請先執行 npm run build")

app.mount("/app-static", StaticFiles(directory=STATIC_ROOT), name="desktop-frontend-static")


@app.get("/", include_in_schema=False)
def desktop_index() -> FileResponse:
    return FileResponse(FRONTEND_ROOT / "index.html")


@app.get("/{route:path}", include_in_schema=False)
def desktop_frontend(route: str) -> FileResponse:
    if route.startswith(("api/", "project-assets/", "project-thumbnails/", "assets/")):
        raise HTTPException(404, "Not found")
    candidate = (FRONTEND_ROOT / route).resolve()
    if FRONTEND_ROOT.resolve() in candidate.parents and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(FRONTEND_ROOT / "index.html")


def server_is_running() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/api/health", timeout=1) as response:
            body = json.loads(response.read().decode("utf-8"))
            return response.status == 200 and body.get("status") == "ok"
    except Exception:
        return False


def tray_image() -> Image.Image:
    image = Image.new("RGBA", (64, 64), "#172840")
    draw = ImageDraw.Draw(image)
    draw.line([(15, 51), (22, 36), (33, 23), (48, 12)], fill="white", width=4, joint="curve")
    draw.polygon([(21, 37), (19, 21), (30, 29), (30, 15), (43, 20), (49, 11), (46, 30), (34, 41)], fill="white")
    return image


def open_window(*_) -> None:
    if os.environ.get("ARCADV_NO_BROWSER") != "1":
        webbrowser.open(APP_URL)


def main() -> None:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    if server_is_running():
        open_window()
        return

    config = uvicorn.Config(app, host="127.0.0.1", port=APP_PORT, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, name="ArcADVtools API", daemon=True)
    server_thread.start()
    for _ in range(80):
        if server_is_running():
            break
        if not server_thread.is_alive():
            raise RuntimeError("敘事工坊本機服務啟動失敗")
        time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("敘事工坊本機服務啟動逾時")

    open_window()

    def exit_app(icon: pystray.Icon, _) -> None:
        server.should_exit = True
        icon.stop()

    icon = pystray.Icon(
        "ArcADVtools",
        tray_image(),
        "敘事工坊",
        pystray.Menu(
            pystray.MenuItem("開啟敘事工坊", open_window, default=True),
            pystray.MenuItem("結束", exit_app),
        ),
    )
    icon.run()
    server_thread.join(timeout=5)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_root = DATA_ROOT / "logs"
        log_root.mkdir(parents=True, exist_ok=True)
        (log_root / "desktop-crash.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
