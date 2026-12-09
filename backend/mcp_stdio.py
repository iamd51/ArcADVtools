"""stdio bridge for MCP clients that can only launch a local command (e.g. Claude Desktop).

It forwards newline-delimited JSON-RPC messages from stdin to the running 敘事工坊 app's Streamable HTTP
endpoint (``/mcp``) and writes the replies to stdout. Only the Python standard library is used, so the
packaged ``ArcADVtools-mcp.exe`` stays tiny. The app itself stays the only process that writes project data.

Usage:  ArcADVtools-mcp.exe          (installed app, http://127.0.0.1:47653/mcp)
        python -m backend.mcp_stdio  (development, also tries http://127.0.0.1:8000/mcp)
Set ARCADVTOOLS_MCP_URL to point at a different address.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Iterable

DEFAULT_URLS = ("http://127.0.0.1:47653/mcp", "http://127.0.0.1:8000/mcp")
OFFLINE_MESSAGE = "無法連線到敘事工坊。請先開啟敘事工坊，並在「設定 → AI 代理連線」允許連線。"


class Bridge:
    def __init__(self, urls: Iterable[str], timeout: float = 120.0) -> None:
        self.urls = list(urls)
        self.timeout = timeout
        self.working: str | None = None

    def post(self, message: Any) -> tuple[int, Any]:
        """POST one message; returns (status, parsed body or None). Raises ConnectionError when no app answers."""
        body = json.dumps(message, ensure_ascii=False).encode("utf-8")
        candidates = [self.working] + [url for url in self.urls if url != self.working] if self.working else self.urls
        last_error: Exception | None = None
        for url in candidates:
            request = urllib.request.Request(url, data=body, method="POST", headers={
                "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
            })
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    self.working = url
                    raw = response.read()
                    return response.status, json.loads(raw.decode("utf-8")) if raw.strip() else None
            except urllib.error.HTTPError as error:
                self.working = url
                raw = error.read()
                try:
                    return error.code, json.loads(raw.decode("utf-8")) if raw.strip() else None
                except ValueError:
                    return error.code, None
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as error:
                last_error = error
        raise ConnectionError(str(last_error) if last_error else "no endpoint")

    def handle(self, message: Any) -> list[Any]:
        """Forward one incoming message and return the messages to write back."""
        is_request = isinstance(message, dict) and "id" in message and "method" in message
        try:
            status, reply = self.post(message)
        except ConnectionError:
            if not is_request:
                return []
            return [offline_reply(message)]
        if reply is None:
            if is_request:
                return [{"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32000, "message": f"敘事工坊回應 HTTP {status}"}}]
            return []
        return reply if isinstance(reply, list) else [reply]


def offline_reply(message: dict[str, Any]) -> dict[str, Any]:
    method = message.get("method")
    if method == "initialize":
        # Let the client finish connecting; tools become available once the app is opened.
        requested = str((message.get("params") or {}).get("protocolVersion") or "2025-06-18")
        return {"jsonrpc": "2.0", "id": message["id"], "result": {
            "protocolVersion": requested, "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "arcadvtools", "title": "敘事工坊 ArcADVtools（未連線）", "version": "bridge"},
            "instructions": OFFLINE_MESSAGE,
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": message["id"], "result": {}}
    if method == "tools/call":
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"content": [{"type": "text", "text": OFFLINE_MESSAGE}], "isError": True}}
    return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": OFFLINE_MESSAGE}}


def configured_urls() -> list[str]:
    override = (os.environ.get("ARCADVTOOLS_MCP_URL") or os.environ.get("ARCNOTE_MCP_URL", "")).strip()
    return [override] if override else list(DEFAULT_URLS)


def main() -> int:
    bridge = Bridge(configured_urls())
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    for raw_line in stdin:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            replies: list[Any] = [{"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}]
        else:
            replies = []
            for item in message if isinstance(message, list) else [message]:
                replies.extend(bridge.handle(item))
        for reply in replies:
            stdout.write(json.dumps(reply, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
        stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
