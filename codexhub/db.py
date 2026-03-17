from __future__ import annotations

import sqlite3
from pathlib import Path

from .util import ensure_dir, now_iso


SCHEMA_VERSION = 5


def default_db_path() -> Path:
    # Default: repo-local .\data\codexhub.sqlite3
    repo_root = Path(__file__).resolve().parents[1]
    data_dir = repo_root / "data"
    ensure_dir(data_dir)
    return data_dir / "codexhub.sqlite3"


def connect(db_path: Path) -> sqlite3.Connection:
    ensure_dir(db_path.parent)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _get_schema_version(conn: sqlite3.Connection) -> int | None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        );
        """
    )
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version';").fetchone()
    if row is None:
        return None
    return int(row["value"])


def _set_schema_version(conn: sqlite3.Connection, v: int) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('schema_version', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value;",
        (str(v),),
    )


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
    return any(r["name"] == column for r in rows)


def ensure_schema(conn: sqlite3.Connection) -> None:
    existing = _get_schema_version(conn)
    if existing is None:
        _set_schema_version(conn, SCHEMA_VERSION)
        conn.commit()
        existing = SCHEMA_VERSION

    if existing > SCHEMA_VERSION:
        raise RuntimeError(f"DB schema_version={existing} is newer than supported={SCHEMA_VERSION}")

    # Latest schema shape.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS projects (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL UNIQUE,
          path TEXT NOT NULL,
          repo_url TEXT,
          type TEXT,
          common_commands TEXT,
          description TEXT,
          created_at TEXT NOT NULL
        );
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
          id TEXT PRIMARY KEY,
          project_id INTEGER,
          started_at TEXT NOT NULL,
          ended_at TEXT,
          title TEXT,
          commands TEXT,
          program_path TEXT,
          repo_url TEXT,
          notes TEXT,
          tags TEXT,
          workdir TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE SET NULL
        );
        """
    )

    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_project_id ON sessions(project_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at);")

    # Migrations
    if existing < 2:
        if not _has_column(conn, "sessions", "commands"):
            conn.execute("ALTER TABLE sessions ADD COLUMN commands TEXT;")
        _set_schema_version(conn, 2)
        existing = 2

    if existing < 3:
        if not _has_column(conn, "projects", "repo_url"):
            conn.execute("ALTER TABLE projects ADD COLUMN repo_url TEXT;")
        _set_schema_version(conn, 3)
        existing = 3

    if existing < 4:
        if not _has_column(conn, "sessions", "program_path"):
            conn.execute("ALTER TABLE sessions ADD COLUMN program_path TEXT;")
        if not _has_column(conn, "sessions", "repo_url"):
            conn.execute("ALTER TABLE sessions ADD COLUMN repo_url TEXT;")
        # Backfill from the old field if available.
        if _has_column(conn, "sessions", "workdir"):
            conn.execute(
                """
                UPDATE sessions
                SET program_path = COALESCE(program_path, workdir)
                WHERE (program_path IS NULL OR program_path = '') AND workdir IS NOT NULL AND workdir <> '';
                """
            )
        _set_schema_version(conn, 4)
        existing = 4

    if existing < 5:
        if not _has_column(conn, "projects", "type"):
            conn.execute("ALTER TABLE projects ADD COLUMN type TEXT;")
        if not _has_column(conn, "projects", "common_commands"):
            conn.execute("ALTER TABLE projects ADD COLUMN common_commands TEXT;")
        _set_schema_version(conn, 5)
        existing = 5

    conn.commit()


def init_db(db_path: Path) -> None:
    conn = connect(db_path)
    try:
        ensure_schema(conn)
    finally:
        conn.close()


def get_project_id(conn: sqlite3.Connection, project_name: str) -> int | None:
    row = conn.execute("SELECT id FROM projects WHERE name = ?;", (project_name,)).fetchone()
    if row is None:
        return None
    return int(row["id"])


def get_project(conn: sqlite3.Connection, project_name: str) -> dict | None:
    row = conn.execute(
        "SELECT id, name, path, COALESCE(repo_url,'') AS repo_url, COALESCE(description,'') AS description, created_at FROM projects WHERE name=?;",
        (project_name,),
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def add_project(
    conn: sqlite3.Connection,
    name: str,
    path: str,
    repo_url: str | None,
    type: str | None,
    common_commands: str | None,
    description: str | None,
) -> None:
    conn.execute(
        "INSERT INTO projects(name, path, repo_url, type, common_commands, description, created_at) VALUES(?,?,?,?,?,?,?);",
        (name, path, repo_url, type, common_commands, description, now_iso()),
    )
    conn.commit()


def list_projects(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT
          p.name AS name,
          p.path AS path,
          COALESCE(p.repo_url,'') AS repo_url,
          COALESCE(p.type,'') AS type,
          COALESCE(p.common_commands,'') AS common_commands,
          COALESCE(p.description,'') AS description,
          COALESCE(MAX(s.started_at),'') AS last_started_at,
          COALESCE(SUM(CASE WHEN s.id IS NOT NULL AND s.ended_at IS NULL THEN 1 ELSE 0 END), 0) AS running_count,
          p.created_at AS created_at
        FROM projects p
        LEFT JOIN sessions s ON s.project_id = p.id
        GROUP BY p.id
        ORDER BY p.name;
        """
    ).fetchall()
    return [dict(r) for r in rows]


def update_project(
    conn: sqlite3.Connection,
    name: str,
    path: str | None,
    repo_url: str | None,
    type: str | None,
    common_commands: str | None,
    description: str | None,
) -> int:
    """
    Update project fields. Pass None to keep existing; pass "" to clear text fields.
    """
    cur = conn.execute(
        """
        UPDATE projects
        SET
          path = COALESCE(?, path),
          repo_url = COALESCE(?, repo_url),
          type = COALESCE(?, type),
          common_commands = COALESCE(?, common_commands),
          description = COALESCE(?, description)
        WHERE name = ?;
        """,
        (path, repo_url, type, common_commands, description, name),
    )
    conn.commit()
    return int(cur.rowcount)


def add_session(
    conn: sqlite3.Connection,
    session_id: str,
    project_name: str | None,
    started_at: str,
    ended_at: str | None,
    title: str | None,
    commands: str | None,
    program_path: str | None,
    repo_url: str | None,
) -> None:
    project_id = None
    if project_name:
        project_id = get_project_id(conn, project_name)
        if project_id is None:
            raise ValueError(f"未知工程: {project_name}。请先添加: project add --name {project_name}")
        # If fields are omitted, inherit from project.
        p = get_project(conn, project_name)
        if p is not None:
            if program_path is None or not str(program_path).strip():
                program_path = p.get("path") or program_path
            if repo_url is None or not str(repo_url).strip():
                repo_url = p.get("repo_url") or repo_url

    ts = now_iso()
    conn.execute(
        """
        INSERT INTO sessions(
          id, project_id, started_at, ended_at, title, commands, program_path, repo_url, created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?);
        """,
        (
            session_id,
            project_id,
            started_at,
            ended_at,
            title,
            commands,
            program_path,
            repo_url,
            ts,
            ts,
        ),
    )
    conn.commit()


def end_session(conn: sqlite3.Connection, session_id: str, ended_at: str) -> int:
    ts = now_iso()
    cur = conn.execute(
        "UPDATE sessions SET ended_at=?, updated_at=? WHERE id=?;",
        (ended_at, ts, session_id),
    )
    conn.commit()
    return int(cur.rowcount)


def list_sessions(conn: sqlite3.Connection, project_name: str | None, limit: int) -> list[dict]:
    params: list[object] = []
    where = ""
    if project_name:
        pid = get_project_id(conn, project_name)
        if pid is None:
            raise ValueError(f"未知工程: {project_name}")
        where = "WHERE s.project_id = ?"
        params.append(pid)

    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT
          s.id AS id,
          COALESCE(p.name,'') AS project,
          s.started_at AS started_at,
          COALESCE(s.ended_at,'') AS ended_at,
          COALESCE(s.title,'') AS title,
          COALESCE(s.commands,'') AS commands,
          COALESCE(s.program_path, s.workdir, '') AS program_path,
          COALESCE(s.repo_url, COALESCE(p.repo_url,''), '') AS repo_url
        FROM sessions s
        LEFT JOIN projects p ON p.id = s.project_id
        {where}
        ORDER BY s.started_at DESC
        LIMIT ?;
        """,
        tuple(params),
    ).fetchall()
    return [dict(r) for r in rows]


def show_session(conn: sqlite3.Connection, session_id: str) -> dict | None:
    row = conn.execute(
        """
        SELECT
          s.id AS id,
          COALESCE(p.name,'') AS project,
          s.started_at AS started_at,
          COALESCE(s.ended_at,'') AS ended_at,
          COALESCE(s.title,'') AS title,
          COALESCE(s.commands,'') AS commands,
          COALESCE(s.program_path, s.workdir, '') AS program_path,
          COALESCE(s.repo_url, COALESCE(p.repo_url,''), '') AS repo_url,
          s.created_at AS created_at,
          s.updated_at AS updated_at
        FROM sessions s
        LEFT JOIN projects p ON p.id = s.project_id
        WHERE s.id = ?;
        """,
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def export_all(conn: sqlite3.Connection) -> dict:
    projects = conn.execute(
        "SELECT id, name, path, COALESCE(repo_url,'') AS repo_url, COALESCE(description,'') AS description, created_at FROM projects ORDER BY name;"
    ).fetchall()
    sessions = conn.execute(
        """
        SELECT
          s.id AS id,
          COALESCE(p.name,'') AS project,
          s.started_at AS started_at,
          COALESCE(s.ended_at,'') AS ended_at,
          COALESCE(s.title,'') AS title,
          COALESCE(s.commands,'') AS commands,
          COALESCE(s.program_path, s.workdir, '') AS program_path,
          COALESCE(s.repo_url, COALESCE(p.repo_url,''), '') AS repo_url,
          s.created_at AS created_at,
          s.updated_at AS updated_at
        FROM sessions s
        LEFT JOIN projects p ON p.id = s.project_id
        ORDER BY s.started_at DESC;
        """
    ).fetchall()

    return {
        "schema_version": SCHEMA_VERSION,
        "exported_at": now_iso(),
        "projects": [dict(r) for r in projects],
        "sessions": [dict(r) for r in sessions],
    }


def update_session_basic(
    conn: sqlite3.Connection,
    session_id: str,
    title: str | None,
    commands: str | None,
    program_path: str | None,
    repo_url: str | None,
) -> int:
    ts = now_iso()
    cur = conn.execute(
        """
        UPDATE sessions
        SET title = ?, commands = ?, program_path = ?, repo_url = ?, updated_at = ?
        WHERE id = ?;
        """,
        (title, commands, program_path, repo_url, ts, session_id),
    )
    conn.commit()
    return int(cur.rowcount)
