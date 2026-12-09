from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import re
import secrets
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx


GOOGLE_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_REVOCATION_ENDPOINT = "https://oauth2.googleapis.com/revoke"
GOOGLE_SHEETS_API_ROOT = "https://sheets.googleapis.com/v4"
GOOGLE_SHEETS_SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/spreadsheets",
)


class GoogleSheetsError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def atomic_json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(path)


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def validate_oauth_client(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or not isinstance(value.get("installed"), dict):
        raise GoogleSheetsError(400, "請匯入 Google Cloud 的「電腦版應用程式」OAuth JSON。")
    installed = value["installed"]
    client_id = str(installed.get("client_id", "")).strip()
    client_secret = str(installed.get("client_secret", "")).strip()
    auth_uri = str(installed.get("auth_uri", GOOGLE_AUTHORIZATION_ENDPOINT)).rstrip("/")
    token_uri = str(installed.get("token_uri", GOOGLE_TOKEN_ENDPOINT)).rstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.apps\.googleusercontent\.com", client_id):
        raise GoogleSheetsError(400, "OAuth JSON 缺少有效的 Google client_id。")
    if not client_secret or len(client_secret) > 500:
        raise GoogleSheetsError(400, "OAuth JSON 缺少 client_secret。")
    if auth_uri not in {"https://accounts.google.com/o/oauth2/auth", GOOGLE_AUTHORIZATION_ENDPOINT}:
        raise GoogleSheetsError(400, "OAuth JSON 的授權端點不是 Google 官方網址。")
    if token_uri != GOOGLE_TOKEN_ENDPOINT:
        raise GoogleSheetsError(400, "OAuth JSON 的權杖端點不是 Google 官方網址。")
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "auth_uri": GOOGLE_AUTHORIZATION_ENDPOINT,
        "token_uri": GOOGLE_TOKEN_ENDPOINT,
    }


def save_oauth_client(path: Path, value: Any) -> dict[str, str]:
    client = validate_oauth_client(value)
    atomic_json_write(path, client)
    return client


def load_oauth_client(path: Path) -> dict[str, str]:
    value = load_json(path)
    if not value:
        return {}
    try:
        return validate_oauth_client({"installed": value})
    except GoogleSheetsError:
        return {}


def _protect_windows(value: str) -> str:
    raw = value.encode("utf-8")
    buffer = ctypes.create_string_buffer(raw)
    source = DataBlob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    protected = DataBlob()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(source), "ArcADVtools Google OAuth", None, None, None, 0, ctypes.byref(protected)
    ):
        raise ctypes.WinError()
    try:
        encrypted = ctypes.string_at(protected.pbData, protected.cbData)
        return base64.b64encode(encrypted).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(protected.pbData)


def _unprotect_windows(value: str) -> str:
    raw = base64.b64decode(value)
    buffer = ctypes.create_string_buffer(raw)
    source = DataBlob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    clear = DataBlob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source), None, None, None, None, 0, ctypes.byref(clear)
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(clear.pbData, clear.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(clear.pbData)


def protect_refresh_token(value: str) -> tuple[str, str]:
    if os.name == "nt":
        return "windows-dpapi", _protect_windows(value)
    return "local-file", base64.b64encode(value.encode("utf-8")).decode("ascii")


def unprotect_refresh_token(storage: str, value: str) -> str:
    if storage == "windows-dpapi":
        if os.name != "nt":
            raise GoogleSheetsError(409, "這份 Google 授權只能在原本的 Windows 使用者帳戶使用。")
        try:
            return _unprotect_windows(value)
        except (OSError, ValueError) as exc:
            raise GoogleSheetsError(409, "無法解開本機 Google 授權，請重新連結帳戶。") from exc
    try:
        return base64.b64decode(value).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise GoogleSheetsError(409, "Google 授權資料已損壞，請重新連結帳戶。") from exc


def decode_id_token_email(id_token: str) -> str:
    try:
        segment = id_token.split(".")[1]
        segment += "=" * (-len(segment) % 4)
        payload = json.loads(base64.urlsafe_b64decode(segment).decode("utf-8"))
        return str(payload.get("email", "")) if payload.get("email_verified", True) else ""
    except (IndexError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return ""


def save_google_token(path: Path, token_response: dict[str, Any], previous_refresh_token: str = "") -> dict[str, Any]:
    refresh_token = str(token_response.get("refresh_token") or previous_refresh_token).strip()
    if not refresh_token:
        raise GoogleSheetsError(400, "Google 未回傳長期授權，請重新連結並允許離線存取。")
    storage, protected = protect_refresh_token(refresh_token)
    payload = {
        "version": 1,
        "storage": storage,
        "refresh_token": protected,
        "email": decode_id_token_email(str(token_response.get("id_token", ""))),
        "scope": str(token_response.get("scope", " ".join(GOOGLE_SHEETS_SCOPES))),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    atomic_json_write(path, payload)
    return payload


def load_google_token(path: Path) -> tuple[dict[str, Any], str]:
    payload = load_json(path)
    if not payload.get("refresh_token"):
        return {}, ""
    refresh_token = unprotect_refresh_token(str(payload.get("storage", "local-file")), str(payload["refresh_token"]))
    return payload, refresh_token


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorization_url(client: dict[str, str], redirect_uri: str, state: str, code_challenge: str) -> str:
    query = urlencode({
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(GOOGLE_SHEETS_SCOPES),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    })
    return f"{GOOGLE_AUTHORIZATION_ENDPOINT}?{query}"


def token_request(data: dict[str, str]) -> dict[str, Any]:
    try:
        response = httpx.post(GOOGLE_TOKEN_ENDPOINT, data=data, timeout=30)
    except httpx.HTTPError as exc:
        raise GoogleSheetsError(502, "目前無法連線 Google OAuth，請稍後再試。") from exc
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code >= 400:
        description = str(payload.get("error_description", ""))
        if payload.get("error") == "invalid_grant":
            raise GoogleSheetsError(401, "Google 授權已失效，請重新連結帳戶。")
        raise GoogleSheetsError(502, description or "Google OAuth 未完成授權。")
    return payload


def exchange_authorization_code(
    client: dict[str, str], code: str, redirect_uri: str, code_verifier: str
) -> dict[str, Any]:
    return token_request({
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "code": code,
        "code_verifier": code_verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    })


def refresh_access_token(client: dict[str, str], refresh_token: str) -> str:
    payload = token_request({
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    })
    access_token = str(payload.get("access_token", ""))
    if not access_token:
        raise GoogleSheetsError(502, "Google 沒有回傳可用的存取權杖。")
    return access_token


def revoke_token(refresh_token: str) -> None:
    try:
        httpx.post(GOOGLE_REVOCATION_ENDPOINT, data={"token": refresh_token}, timeout=15)
    except httpx.HTTPError:
        pass


def normalize_spreadsheet_id(value: str) -> str:
    candidate = value.strip()
    match = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", candidate)
    if match:
        candidate = match.group(1)
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", candidate):
        raise GoogleSheetsError(400, "請輸入有效的 Google Sheets 網址或 spreadsheet_id。")
    return candidate


def sheets_api_request(
    method: str,
    path: str,
    access_token: str,
    *,
    payload: dict[str, Any] | None = None,
    params: dict[str, str] | None = None,
) -> dict[str, Any]:
    url = f"{GOOGLE_SHEETS_API_ROOT}{path}"
    try:
        response = httpx.request(
            method,
            url,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            json=payload,
            params=params,
            timeout=45,
        )
    except httpx.HTTPError as exc:
        raise GoogleSheetsError(502, "目前無法連線 Google Sheets，請稍後再試。") from exc
    if response.status_code >= 400:
        try:
            error = response.json().get("error", {})
            message = str(error.get("message", ""))
        except ValueError:
            message = ""
        if response.status_code == 401:
            raise GoogleSheetsError(401, "Google 授權已失效，請重新連結帳戶。")
        if response.status_code == 403:
            raise GoogleSheetsError(403, "沒有這份試算表的編輯權限，或 Google Sheets API 尚未啟用。")
        if response.status_code == 404:
            raise GoogleSheetsError(404, "找不到指定的 Google 試算表。")
        if response.status_code == 429:
            raise GoogleSheetsError(429, "Google Sheets 發佈配額暫時用完，請稍後再試。")
        raise GoogleSheetsError(502, message or "Google Sheets 發佈失敗。")
    if not response.content:
        return {}
    try:
        value = response.json()
        return value if isinstance(value, dict) else {}
    except ValueError as exc:
        raise GoogleSheetsError(502, "Google Sheets 回傳了無法辨識的資料。") from exc
