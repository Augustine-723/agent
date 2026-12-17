"""Allowlisted HTTP transport to one local Duo runtime."""

from http.client import HTTPConnection, HTTPException
import json
import os
import re

def upstream_from_env():
    port = os.environ.get("DUO_UPSTREAM_PORT", "18747")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1024 <= int(port) <= 65535:
        raise ValueError("DUO_UPSTREAM_PORT must be a local TCP port (1024–65535)")
    return f"127.0.0.1:{int(port)}"


UPSTREAM = upstream_from_env()
JSON_LIMITS = dict.fromkeys(
    ("personal", "chat-history", "takeover12", "workspace11", "studio", "usage",
     "stream", "pair", "research", "run"), 1_500_000
)
JSON_LIMITS.update(agent9=40_000_000, chat114=40_000_000, retrieve=25_000_000,
                   archive=11_000_000, pdf=11_000_000)
UPLOADS = {
    "personal/source": ("application/octet-stream", 2 * 1024**2),
    "chat-history/upload": ("application/octet-stream", 512 * 1024**2),
    "workspace11/upload": ("application/octet-stream", 256 * 1024**2),
    "zip91/talk": ("application/zip", 128 * 1024**2),
    "zip91/project": ("application/zip", 128 * 1024**2),
}
MATH_FILE = re.compile(r"math/[\w.-]+(?:/[\w.-]+)*\.(?:css|js|woff2?|ttf)", re.ASCII)


def error(status, message):
    return status, "application/json; charset=utf-8", json.dumps({"error":message}, ensure_ascii=False), None


def relay(incoming, resource):
    method = incoming.method
    body = None
    headers = {}
    if method == "GET":
        if resource:
            if not MATH_FILE.fullmatch(resource) or {"..", "."}.intersection(resource.split("/")):
                return error(404, "找不到 Duo 資源")
    elif method == "POST":
        rules = UPLOADS.get(resource)
        if rules is None:
            if resource not in JSON_LIMITS:
                return error(404, "找不到 Duo API")
            rules = ("application/json", JSON_LIMITS[resource])
        if incoming.headers.get("Origin") != incoming.host_url.rstrip("/"):
            return error(403, "Duo 僅接受同一個 Odoo 網站發出的請求")
        media_type, limit = rules
        length = incoming.content_length
        if incoming.headers.get("Transfer-Encoding") or not length or length < 0:
            return error(400, "Duo 請求須有明確的內容長度")
        if length > limit:
            return error(413, "內容超過 Duo 此端點的大小上限")
        if incoming.mimetype != media_type:
            return error(415, "Duo 請求格式不符")
        body = incoming.stream
        headers = {"Content-Type":media_type, "Content-Length":str(length), "Origin":"http://" + UPSTREAM}
        for name in ("X-Duo-Filename", "X-Duo-Topic"):
            if name in incoming.headers:
                headers[name] = incoming.headers[name]
    else:
        return error(405, "Duo 不支援此請求方法")

    connection = HTTPConnection(UPSTREAM, timeout=360)
    try:
        connection.request(method, "/" + resource, body=body, headers=headers)
        response = connection.getresponse()
    except (OSError, HTTPException):
        connection.close()
        return error(503, "Duo 引擎無法連線，請確認同主機的 Duo 已啟動")

    def chunks():
        try:
            while data := response.read1(64 * 1024):
                yield data
        finally:
            connection.close()

    return response.status, response.getheader("Content-Type", "application/octet-stream"), chunks(), connection.close


class DuoUnavailable(Exception):
    """The engine could not be contacted."""


class DuoRequestError(Exception):
    """The engine refused the request or returned an invalid response."""


def agent_request(payload):
    connection = HTTPConnection(UPSTREAM, timeout=5)
    try:
        connection.request("POST", "/agent9", json.dumps(payload).encode("utf-8"),
                           {"Content-Type":"application/json", "Origin":"http://" + UPSTREAM})
        response = connection.getresponse()
        data = json.loads(response.read(8 * 1024**2 + 1))
        if response.status != 200 or not isinstance(data,dict) or not isinstance(data.get("answer"),dict):
            clue = data.get("error") if isinstance(data,dict) else ""
            raise DuoRequestError(str(clue or "Duo 回覆格式無法處理")[:400])
        return data["answer"]
    except (OSError, HTTPException) as exc:
        raise DuoUnavailable("Duo 引擎暫時無法連線，已保留待同步資料") from exc
    except (ValueError, UnicodeError) as exc:
        raise DuoRequestError("Duo 回覆格式無法處理") from exc
    finally:
        connection.close()
