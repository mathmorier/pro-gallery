import os
import sqlite3
from datetime import datetime
from typing import List, Dict, Any, Optional

DB_PATH = os.environ.get("DB_PATH", "/data/gallery.db")
TRASH_RETENTION_DAYS = 30

def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        is_archived INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    try:
        cursor.execute("ALTER TABLE projects ADD COLUMN is_archived INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
        filename TEXT NOT NULL,
        original_name TEXT NOT NULL,
        file_path TEXT NOT NULL,
        thumb_path TEXT NOT NULL,
        file_size INTEGER NOT NULL,
        width INTEGER,
        height INTEGER,
        mime_type TEXT,
        note TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        deleted_at TIMESTAMP DEFAULT NULL
    )
    """)

    try:
        cursor.execute("ALTER TABLE photos ADD COLUMN deleted_at TIMESTAMP DEFAULT NULL")
    except sqlite3.OperationalError:
        pass
    
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_photos_project ON photos(project_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_photos_created ON photos(created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_photos_deleted ON photos(deleted_at)")
    
    cursor.execute("SELECT COUNT(*) as count FROM projects")
    if cursor.fetchone()["count"] == 0:
        default_codes = os.environ.get("DEFAULT_PROJECTS", "PROJ-01:Projet Principal,DIY:Bricolage & DIY")
        initial_rows = []
        for item in default_codes.split(","):
            item = item.strip()
            if not item:
                continue
            if ":" in item:
                c, n = item.split(":", 1)
                initial_rows.append((c.strip().upper(), n.strip(), "Projet initial"))
            else:
                initial_rows.append((item.upper(), item.upper(), "Projet initial"))
        if initial_rows:
            cursor.executemany(
                "INSERT INTO projects (code, name, description) VALUES (?, ?, ?)",
                initial_rows
            )
    
    conn.commit()
    conn.close()
    purge_expired_trash()

def purge_expired_trash(days: int = TRASH_RETENTION_DAYS) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        f"SELECT id, file_path, thumb_path FROM photos WHERE deleted_at IS NOT NULL AND deleted_at < datetime('now', '-{int(days)} days')"
    )
    expired = [dict(r) for r in cursor.fetchall()]
    if expired:
        ids = [r["id"] for r in expired]
        placeholders = ",".join("?" for _ in ids)
        cursor.execute(f"DELETE FROM photos WHERE id IN ({placeholders})", tuple(ids))
        conn.commit()
    conn.close()

    for item in expired:
        for p in (item.get("file_path"), item.get("thumb_path")):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
    return len(expired)

def compute_days_remaining(deleted_at_str: Optional[str]) -> Optional[int]:
    if not deleted_at_str:
        return None
    try:
        dt = datetime.strptime(deleted_at_str[:19], "%Y-%m-%d %H:%M:%S")
        elapsed = (datetime.utcnow() - dt).total_seconds() / 86400.0
        rem = int(round(TRASH_RETENTION_DAYS - elapsed))
        return max(1, min(TRASH_RETENTION_DAYS, rem))
    except Exception:
        return TRASH_RETENTION_DAYS

def get_trash_count() -> int:
    purge_expired_trash()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) AS cnt FROM photos WHERE deleted_at IS NOT NULL")
    cnt = cursor.fetchone()["cnt"]
    conn.close()
    return cnt

def list_projects(archived: Optional[bool] = None) -> List[Dict[str, Any]]:
    purge_expired_trash()
    conn = get_connection()
    cursor = conn.cursor()
    where_clause = ""
    params = []
    if archived is not None:
        where_clause = "WHERE p.is_archived = ?"
        params.append(1 if archived else 0)

    cursor.execute(f"""
        SELECT p.id, p.code, p.name, p.description, p.is_archived, p.created_at,
               COUNT(ph.id) AS photo_count
        FROM projects p
        LEFT JOIN photos ph ON p.id = ph.project_id AND ph.deleted_at IS NULL
        {where_clause}
        GROUP BY p.id
        ORDER BY p.code DESC
    """, tuple(params))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def set_project_archive(project_id: int, is_archived: bool) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE projects SET is_archived = ? WHERE id = ?", (1 if is_archived else 0, project_id))
    conn.commit()
    cursor.execute("""
        SELECT p.id, p.code, p.name, p.description, p.is_archived, p.created_at,
               COUNT(ph.id) AS photo_count
        FROM projects p
        LEFT JOIN photos ph ON p.id = ph.project_id AND ph.deleted_at IS NULL
        WHERE p.id = ?
        GROUP BY p.id
    """, (project_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def create_project(code: str, name: Optional[str] = None, description: str = "") -> Dict[str, Any]:
    code = code.strip().upper()
    if not name or not name.strip():
        name = code
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO projects (code, name, description) VALUES (?, ?, ?)",
            (code, name.strip(), (description or "").strip())
        )
        conn.commit()
        project_id = cursor.lastrowid
        cursor.execute("SELECT * FROM projects WHERE id = ?", (project_id,))
        row = cursor.fetchone()
        res = dict(row)
        res["photo_count"] = 0
        return res
    finally:
        conn.close()

def update_project(
    project_id: int,
    code: Optional[str] = None,
    name: Optional[str] = None,
    description: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM projects WHERE id = ?", (project_id,))
        existing = cursor.fetchone()
        if not existing:
            return None

        new_code = code.strip().upper() if (code is not None and code.strip()) else existing["code"]
        new_name = name.strip() if name is not None else existing["name"]
        if not new_name:
            new_name = new_code
        new_desc = description.strip() if description is not None else (existing["description"] or "")

        cursor.execute(
            "UPDATE projects SET code = ?, name = ?, description = ? WHERE id = ?",
            (new_code, new_name, new_desc, project_id)
        )
        conn.commit()

        cursor.execute("""
            SELECT p.id, p.code, p.name, p.description, p.is_archived, p.created_at,
                   COUNT(ph.id) AS photo_count
            FROM projects p
            LEFT JOIN photos ph ON p.id = ph.project_id AND ph.deleted_at IS NULL
            WHERE p.id = ?
            GROUP BY p.id
        """, (project_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def delete_project(project_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()

def list_photos(
    project_id: Optional[int] = None,
    archived_projects: Optional[bool] = None,
    trashed: bool = False
) -> List[Dict[str, Any]]:
    purge_expired_trash()
    conn = get_connection()
    cursor = conn.cursor()
    conditions = []
    params = []

    if trashed:
        conditions.append("ph.deleted_at IS NOT NULL")
        if project_id:
            conditions.append("ph.project_id = ?")
            params.append(project_id)
        order_by = "ph.deleted_at DESC"
    else:
        conditions.append("ph.deleted_at IS NULL")
        if project_id:
            conditions.append("ph.project_id = ?")
            params.append(project_id)
        elif archived_projects is not None:
            if archived_projects:
                conditions.append("p.is_archived = 1")
            else:
                conditions.append("(p.is_archived = 0 OR p.is_archived IS NULL)")
        order_by = "ph.created_at DESC"

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    cursor.execute(f"""
        SELECT ph.*, p.code AS project_code, p.name AS project_name, p.is_archived AS project_is_archived
        FROM photos ph
        LEFT JOIN projects p ON ph.project_id = p.id
        {where_clause}
        ORDER BY {order_by}
    """, tuple(params))
    rows = cursor.fetchall()
    conn.close()

    results = []
    for row in rows:
        item = dict(row)
        if item.get("deleted_at"):
            item["days_remaining"] = compute_days_remaining(item["deleted_at"])
        results.append(item)
    return results

def get_photo(photo_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ph.*, p.code AS project_code, p.name AS project_name, p.is_archived AS project_is_archived
        FROM photos ph
        LEFT JOIN projects p ON ph.project_id = p.id
        WHERE ph.id = ?
    """, (photo_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    item = dict(row)
    if item.get("deleted_at"):
        item["days_remaining"] = compute_days_remaining(item["deleted_at"])
    return item

def insert_photo(project_id: Optional[int], filename: str, original_name: str,
                 file_path: str, thumb_path: str, file_size: int,
                 width: int, height: int, mime_type: str, note: str = "",
                 created_at: Optional[str] = None) -> Dict[str, Any]:
    conn = get_connection()
    cursor = conn.cursor()
    if created_at:
        cursor.execute("""
            INSERT INTO photos (project_id, filename, original_name, file_path, thumb_path,
                                file_size, width, height, mime_type, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (project_id, filename, original_name, file_path, thumb_path,
              file_size, width, height, mime_type, note, created_at))
    else:
        cursor.execute("""
            INSERT INTO photos (project_id, filename, original_name, file_path, thumb_path,
                                file_size, width, height, mime_type, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (project_id, filename, original_name, file_path, thumb_path,
              file_size, width, height, mime_type, note))
    conn.commit()
    photo_id = cursor.lastrowid
    conn.close()
    return get_photo(photo_id)

def update_photo(photo_id: int, project_id: Optional[int] = None, note: Optional[str] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    fields = []
    params = []
    if project_id is not None:
        fields.append("project_id = ?")
        params.append(project_id)
    if note is not None:
        fields.append("note = ?")
        params.append(note)
    if not fields:
        conn.close()
        return get_photo(photo_id)
    params.append(photo_id)
    query = f"UPDATE photos SET {', '.join(fields)} WHERE id = ?"
    cursor.execute(query, tuple(params))
    conn.commit()
    conn.close()
    return get_photo(photo_id)

def soft_delete_photo(photo_id: int) -> Optional[Dict[str, Any]]:
    photo = get_photo(photo_id)
    if not photo:
        return None
    now_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE photos SET deleted_at = ? WHERE id = ?", (now_str, photo_id))
    conn.commit()
    conn.close()
    return get_photo(photo_id)

def restore_photo(photo_id: int) -> Optional[Dict[str, Any]]:
    photo = get_photo(photo_id)
    if not photo:
        return None
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE photos SET deleted_at = NULL WHERE id = ?", (photo_id,))
    conn.commit()
    conn.close()
    return get_photo(photo_id)

def delete_photo_record(photo_id: int) -> Optional[Dict[str, Any]]:
    photo = get_photo(photo_id)
    if not photo:
        return None
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
    conn.commit()
    conn.close()
    return photo

def empty_trash_records() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM photos WHERE deleted_at IS NOT NULL")
    rows = [dict(r) for r in cursor.fetchall()]
    if rows:
        cursor.execute("DELETE FROM photos WHERE deleted_at IS NOT NULL")
        conn.commit()
    conn.close()
    return rows
