from __future__ import annotations

import json
import os
import re
import webbrowser
from html import escape as html_escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .db import (
    add_project,
    connect,
    default_db_path,
    end_session,
    ensure_schema,
    list_projects,
    list_sessions,
    show_session,
    update_project,
)
from .util import parse_time


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _read_body(handler: BaseHTTPRequestHandler) -> bytes:
    n = int(handler.headers.get("Content-Length") or "0")
    if n <= 0:
        return b""
    return handler.rfile.read(n)


def _parse_request_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    body = _read_body(handler)
    if not body:
        return {}
    try:
        return json.loads(body.decode("utf-8"))
    except Exception:
        return {}


def _asset_path() -> Path:
    return Path(__file__).resolve().parent / "assets" / "index.html"


def _html_page(db_path: Path) -> str:
    p = _asset_path()
    html = p.read_text(encoding="utf-8")
    html = html.replace("__DB__", html_escape(str(db_path)))
    return html


class _App:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def with_db(self, fn):
        conn = connect(self.db_path)
        try:
            ensure_schema(conn)
            return fn(conn)
        finally:
            conn.close()


def make_server(db_path: Path, host: str, port: int) -> ThreadingHTTPServer:
    app = _App(db_path)

    class Handler(BaseHTTPRequestHandler):
        server_version = "codexhub-web/0.4"

        def log_message(self, fmt: str, *args: Any) -> None:
            if os.getenv("CODEXHUB_LOG") in {"1", "true", "TRUE", "yes", "YES"}:
                super().log_message(fmt, *args)

        def _send_html(self, html: str) -> None:
            data = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            try:
                u = urlparse(self.path)

                if u.path == "/":
                    self._send_html(_html_page(app.db_path))
                    return

                if u.path == "/api/projects":
                    projects = app.with_db(lambda conn: list_projects(conn))
                    _json_response(self, 200, {"ok": True, "projects": projects})
                    return

                m = re.fullmatch(r"/api/projects/([^/]+)/sessions", u.path)
                if m:
                    name = m.group(1)
                    qs = parse_qs(u.query)
                    limit_s = (qs.get("limit") or ["200"])[0]
                    try:
                        limit = int(limit_s)
                    except ValueError:
                        limit = 200
                    limit = max(1, min(limit, 500))
                    sessions = app.with_db(lambda conn: list_sessions(conn, project_name=name, limit=limit))
                    _json_response(self, 200, {"ok": True, "sessions": sessions})
                    return

                if u.path == "/api/sessions":
                    qs = parse_qs(u.query)
                    limit_s = (qs.get("limit") or ["50"])[0]
                    try:
                        limit = int(limit_s)
                    except ValueError:
                        limit = 50
                    limit = max(1, min(limit, 500))
                    sessions = app.with_db(lambda conn: list_sessions(conn, project_name=None, limit=limit))
                    _json_response(self, 200, {"ok": True, "sessions": sessions})
                    return

                m2 = re.fullmatch(r"/api/sessions/([^/]+)", u.path)
                if m2:
                    sid = m2.group(1)
                    s = app.with_db(lambda conn: show_session(conn, sid))
                    if s is None:
                        _json_response(self, 404, {"ok": False, "error": "未找到会话"})
                        return
                    _json_response(self, 200, {"ok": True, "session": s})
                    return

                _json_response(self, 404, {"ok": False, "error": "接口不存在"})
            except Exception as e:
                _json_response(self, 500, {"ok": False, "error": str(e)})

        def do_POST(self) -> None:
            try:
                u = urlparse(self.path)
                data = _parse_request_json(self)

                if u.path == "/api/projects":
                    name = str(data.get("name") or "").strip()
                    path = str(data.get("path") or "").strip()
                    repo_url = str(data.get("repo_url") or "").strip() or None
                    typ = str(data.get("type") or "").strip() or None
                    cmds = data.get("common_commands")
                    cmds = str(cmds) if cmds is not None else None
                    if not name or not path:
                        _json_response(self, 400, {"ok": False, "error": "需要填写 名称 和 程序路径"})
                        return
                    app.with_db(
                        lambda conn: add_project(
                            conn,
                            name=name,
                            path=path,
                            repo_url=repo_url,
                            type=typ,
                            common_commands=cmds,
                            description=None,
                        )
                    )
                    _json_response(self, 200, {"ok": True})
                    return

                m = re.fullmatch(r"/api/projects/([^/]+)/update", u.path)
                if m:
                    name = m.group(1)
                    path = str(data.get("path") or "")
                    repo_url = str(data.get("repo_url") or "")
                    typ = str(data.get("type") or "")
                    cmds = str(data.get("common_commands") or "")
                    n = app.with_db(
                        lambda conn: update_project(
                            conn,
                            name=name,
                            path=path,
                            repo_url=repo_url,
                            type=typ,
                            common_commands=cmds,
                            description=None,
                        )
                    )
                    if n == 0:
                        _json_response(self, 404, {"ok": False, "error": "工程不存在"})
                        return
                    _json_response(self, 200, {"ok": True})
                    return

                m2 = re.fullmatch(r"/api/sessions/([^/]+)/end", u.path)
                if m2:
                    sid = m2.group(1)
                    ended = parse_time(str(data.get("ended") or "now").strip())
                    n = app.with_db(lambda conn: end_session(conn, sid, ended_at=ended))
                    if n == 0:
                        _json_response(self, 404, {"ok": False, "error": "未找到会话"})
                        return
                    _json_response(self, 200, {"ok": True})
                    return

                _json_response(self, 404, {"ok": False, "error": "接口不存在"})
            except Exception as e:
                _json_response(self, 500, {"ok": False, "error": str(e)})

    return ThreadingHTTPServer((host, port), Handler)


def serve(db_path: Path | None = None, host: str = "127.0.0.1", port: int = 8787, open_browser: bool = False) -> int:
    db = db_path or default_db_path()
    httpd = make_server(db, host, port)
    actual_host, actual_port = httpd.server_address[0], httpd.server_address[1]
    url = f"http://{actual_host}:{actual_port}/"

    print(f"Web 页面: {url}")
    print(f"数据库: {db}")

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        httpd.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        return 0
    finally:
        httpd.server_close()

    return 0

