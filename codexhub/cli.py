from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .db import (
    add_project,
    add_session,
    connect,
    default_db_path,
    end_session,
    ensure_schema,
    export_all,
    init_db,
    list_projects,
    list_sessions,
    show_session,
)
from .util import find_git_root, format_table, parse_time
from .webapp import serve


def _resolve_db_path(cli_db: str | None) -> Path:
    if cli_db:
        return Path(cli_db).expanduser()
    env = os.getenv("CODEXHUB_DB")
    if env:
        return Path(env).expanduser()
    return default_db_path()


def _guess_program_path() -> str:
    cwd = Path.cwd()
    gr = find_git_root(cwd)
    return str(gr if gr else cwd)


def _localize_parser(p: argparse.ArgumentParser) -> None:
    p.add_argument("-h", "--help", action="help", help="显示帮助并退出。")
    p._positionals.title = "位置参数"
    p._optionals.title = "可选参数"


def cmd_init(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    init_db(db_path)
    print(f"数据库已初始化: {db_path}")
    return 0


def cmd_project_add(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        repo = args.github.strip() if args.github else None
        typ = args.type.strip() if args.type else None
        cmds = args.commands if args.commands else None
        add_project(
            conn,
            name=args.name,
            path=args.path,
            repo_url=repo,
            type=typ,
            common_commands=cmds,
            description=args.desc,
        )
    finally:
        conn.close()
    print(f"工程已添加: {args.name}")
    return 0


def cmd_project_list(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        rows = list_projects(conn)
    finally:
        conn.close()

    if not rows:
        print("暂无工程记录。")
        return 0

    view = [
        {
            "名称": r.get("name", ""),
            "类型": r.get("type", ""),
            "程序路径": r.get("path", ""),
            "GitHub": r.get("repo_url", ""),
            "常用指令": (r.get("common_commands", "") or "").replace("\r", " ").replace("\n", " ").strip()[:28],
            "最近会话": r.get("last_started_at", ""),
            "进行中": r.get("running_count", 0),
            "备注": r.get("description", ""),
        }
        for r in rows
    ]
    print(format_table(view, headers=["类型", "名称", "程序路径", "GitHub", "常用指令", "最近会话", "进行中", "备注"]))
    return 0


def cmd_session_add(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        # Default priority for program_path / GitHub:
        # 1) user-provided flags
        # 2) inherit from project (if --project is set)
        # 3) fall back to git root or cwd
        program_path = None
        if args.path and str(args.path).strip():
            program_path = str(args.path).strip()
        elif not args.project:
            program_path = _guess_program_path()

        repo_url = None
        if args.github and str(args.github).strip():
            repo_url = str(args.github).strip()
        add_session(
            conn,
            session_id=args.id,
            project_name=args.project,
            started_at=parse_time(args.started),
            ended_at=(parse_time(args.ended) if args.ended else None),
            title=args.title,
            commands=args.commands,
            program_path=program_path,
            repo_url=repo_url,
        )
    finally:
        conn.close()

    print(f"会话已添加: {args.id}")
    return 0


def cmd_session_capture(args: argparse.Namespace) -> int:
    sid = args.id or os.getenv("CODEX_SESSION_ID") or os.getenv("CODEX_SESSION")
    if not sid:
        print("缺少会话ID: 请传入 --id 或设置环境变量 CODEX_SESSION_ID。", file=sys.stderr)
        return 2

    args2 = argparse.Namespace(
        db=args.db,
        id=sid,
        title=args.title,
        commands=args.commands,
        started=args.started,
        ended=args.ended,
        path=args.path,
        github=args.github,
        project=args.project,
    )
    return cmd_session_add(args2)


def cmd_session_list(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        rows = list_sessions(conn, project_name=args.project, limit=args.limit)
    finally:
        conn.close()

    if not rows:
        print("暂无会话记录。")
        return 0

    def snip(s: str, n: int = 26) -> str:
        s = (s or "").replace("\r", " ").replace("\n", " ").strip()
        return s if len(s) <= n else (s[: n - 1] + "…")

    view = [
        {
            "会话ID": r.get("id", ""),
            "开始": r.get("started_at", ""),
            "结束": r.get("ended_at", ""),
            "工程": r.get("project", ""),
            "标题": r.get("title", ""),
            "常用指令": snip(r.get("commands", ""), 28),
            "程序路径": snip(r.get("program_path", ""), 22),
            "GitHub": snip(r.get("repo_url", ""), 22),
        }
        for r in rows
    ]

    print(format_table(view, headers=["会话ID", "开始", "结束", "工程", "标题", "常用指令", "程序路径", "GitHub"]))
    return 0


def cmd_session_show(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        s = show_session(conn, session_id=args.id)
    finally:
        conn.close()

    if s is None:
        print(f"未找到会话: {args.id}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
        return 0

    print(f"会话ID: {s.get('id','')}")
    if s.get("title"):
        print(f"标题: {s.get('title','')}")
    if s.get("project"):
        print(f"工程: {s.get('project','')}")
    print(f"开始时间: {s.get('started_at','')}")
    print(f"结束时间: {s.get('ended_at','') or '(未结束)'}")
    print(f"程序路径: {s.get('program_path','')}")
    if s.get("repo_url"):
        print(f"GitHub: {s.get('repo_url','')}")
    if s.get("commands"):
        print("常用指令:")
        print(s.get("commands", ""))

    return 0


def cmd_session_end(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        n = end_session(conn, session_id=args.id, ended_at=parse_time(args.ended))
    finally:
        conn.close()

    if n == 0:
        print(f"未找到会话: {args.id}", file=sys.stderr)
        return 1

    print(f"会话已结束: {args.id}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    out_path = Path(args.out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect(db_path)
    try:
        ensure_schema(conn)
        data = export_all(conn)
    finally:
        conn.close()

    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已导出: {out_path}")
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    db_path = _resolve_db_path(args.db)
    conn = connect(db_path)
    try:
        ensure_schema(conn)
    finally:
        conn.close()

    return int(serve(db_path=db_path, host=args.host, port=args.port, open_browser=args.open))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="codexhub",
        description="管理 Codex 会话信息（会话ID、标题、时间、常用指令、程序路径、GitHub）。",
        add_help=False,
    )
    p.add_argument("--db", help="SQLite 数据库路径（优先级高于环境变量 CODEXHUB_DB）。")
    p.add_argument("--version", action="version", version=f"codexhub {__version__}", help="显示版本并退出。")
    _localize_parser(p)

    sub = p.add_subparsers(dest="cmd", required=True)

    s_init = sub.add_parser("init", help="初始化/升级数据库。", add_help=False)
    _localize_parser(s_init)
    s_init.set_defaults(func=cmd_init)

    s_web = sub.add_parser("web", help="启动本地操作页面。", add_help=False)
    _localize_parser(s_web)
    s_web.add_argument("--host", default="127.0.0.1", help="绑定地址（默认 127.0.0.1）。")
    s_web.add_argument("--port", type=int, default=8787, help="端口（默认 8787，0 表示随机端口）。")
    s_web.add_argument("--open", action="store_true", help="自动打开浏览器。")
    s_web.set_defaults(func=cmd_web)

    s_session = sub.add_parser("session", help="会话管理（核心）。", add_help=False)
    _localize_parser(s_session)
    ss = s_session.add_subparsers(dest="session_cmd", required=True)

    ss_add = ss.add_parser("add", help="添加会话（手动输入会话ID）。", add_help=False)
    _localize_parser(ss_add)
    ss_add.add_argument("--id", required=True, help="会话ID（session id）。")
    ss_add.add_argument("--title", default=None, help="标题（可选）。")
    ss_add.add_argument("--project", default=None, help="工程名称（可选）。")
    ss_add.add_argument("--path", default=None, help="程序路径（可选，默认: 当前目录或 git 根目录）。")
    ss_add.add_argument("--github", default=None, help="GitHub 地址（可选）。")
    ss_add.add_argument("--commands", default=None, help="常用指令记录（可选，多行文本也可以）。")
    ss_add.add_argument("--started", default="now", help="开始时间（ISO-8601 / YYYY-MM-DD / now）。")
    ss_add.add_argument("--ended", default=None, help="结束时间（ISO-8601 / YYYY-MM-DD / now）。")
    ss_add.set_defaults(func=cmd_session_add)

    ss_cap = ss.add_parser("capture", help="从环境变量捕获会话ID（CODEX_SESSION_ID）。", add_help=False)
    _localize_parser(ss_cap)
    ss_cap.add_argument("--id", default=None, help="会话ID（可选，优先级高于环境变量）。")
    ss_cap.add_argument("--title", default=None, help="标题（可选）。")
    ss_cap.add_argument("--project", default=None, help="工程名称（可选）。")
    ss_cap.add_argument("--path", default=None, help="程序路径（可选）。")
    ss_cap.add_argument("--github", default=None, help="GitHub 地址（可选）。")
    ss_cap.add_argument("--commands", default=None, help="常用指令记录（可选）。")
    ss_cap.add_argument("--started", default="now", help="开始时间（ISO-8601 / YYYY-MM-DD / now）。")
    ss_cap.add_argument("--ended", default=None, help="结束时间（ISO-8601 / YYYY-MM-DD / now）。")
    ss_cap.set_defaults(func=cmd_session_capture)

    ss_list = ss.add_parser("list", help="列出会话。", add_help=False)
    _localize_parser(ss_list)
    ss_list.add_argument("--project", default=None, help="按工程筛选（可选）。")
    ss_list.add_argument("--limit", type=int, default=50, help="最多返回多少条（默认 50）。")
    ss_list.set_defaults(func=cmd_session_list)

    ss_show = ss.add_parser("show", help="查看某个会话详情。", add_help=False)
    _localize_parser(ss_show)
    ss_show.add_argument("--id", required=True, help="会话ID。")
    ss_show.add_argument("--json", action="store_true", help="以 JSON 输出（用于复制/导出）。")
    ss_show.set_defaults(func=cmd_session_show)

    ss_end = ss.add_parser("end", help="标记会话结束时间。", add_help=False)
    _localize_parser(ss_end)
    ss_end.add_argument("--id", required=True, help="会话ID。")
    ss_end.add_argument("--ended", default="now", help="结束时间（ISO-8601 / YYYY-MM-DD / now）。")
    ss_end.set_defaults(func=cmd_session_end)

    s_export = sub.add_parser("export", help="导出全部数据为 JSON 文件。", add_help=False)
    _localize_parser(s_export)
    s_export.add_argument("--out", required=True, help="输出路径。")
    s_export.set_defaults(func=cmd_export)

    s_project = sub.add_parser("project", help="工程信息（可选，用于复用路径/GitHub）。", add_help=False)
    _localize_parser(s_project)
    sp = s_project.add_subparsers(dest="project_cmd", required=True)

    sp_add = sp.add_parser("add", help="添加工程。", add_help=False)
    _localize_parser(sp_add)
    sp_add.add_argument("--name", required=True, help="工程名称（唯一）。")
    sp_add.add_argument("--path", required=True, help="程序路径（工程根目录）。")
    sp_add.add_argument("--github", default=None, help="GitHub 地址（可选）。")
    sp_add.add_argument("--type", default=None, help="类型（可选，例如 前端/后端/脚本/数据）。")
    sp_add.add_argument("--commands", default=None, help="常用指令（可选，多行文本也可以）。")
    sp_add.add_argument("--desc", default=None, help="备注（可选）。")
    sp_add.set_defaults(func=cmd_project_add)

    sp_list = sp.add_parser("list", help="列出工程。", add_help=False)
    _localize_parser(sp_list)
    sp_list.set_defaults(func=cmd_project_list)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
