"""Documents: resume versions and other files (cover letters, offer letters).

Rows live in the current user's own DB (`documents` table, created lazily) and
uploaded files under data/users/<uid>/documents/, so both are per-user.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

DOC_KINDS = ("resume", "cover_letter", "offer_letter", "other")
UPLOAD_EXTS = {".pdf", ".doc", ".docx", ".txt", ".md", ".tex", ".rtf", ".odt"}
MAX_UPLOAD = 10 * 1024 * 1024


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS documents (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               kind        TEXT NOT NULL DEFAULT 'other',
               name        TEXT NOT NULL,
               role        TEXT,
               source      TEXT NOT NULL DEFAULT 'uploaded',
               path        TEXT,
               content     TEXT,
               lead_id     INTEGER,
               created_at  TEXT DEFAULT (datetime('now'))
           )"""
    )


def save_generated_resume(conn: sqlite3.Connection, role: str, latex: str, snapshot_id=None) -> int:
    """Persist one Resume Builder output as a resume version for this user."""
    ensure_table(conn)
    role = (role or "").strip() or "General"
    n = conn.execute("SELECT COUNT(*) FROM documents WHERE kind='resume' AND source='generated' AND role = ?",
                     (role,)).fetchone()[0]
    cur = conn.execute(
        "INSERT INTO documents (kind, name, role, source, content) VALUES ('resume', ?, ?, 'generated', ?)",
        (f"{role} v{n + 1}", role, latex),
    )
    conn.commit()
    return cur.lastrowid


def user_dir(uid) -> Path:
    import db
    base = db.USERS_DIR / str(uid) if uid is not None else Path("data") / "legacy"
    d = base / "documents"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_upload(conn: sqlite3.Connection, uid, filename: str, data: bytes, kind: str, role: str = "",
                lead_id: int | None = None) -> dict:
    ensure_table(conn)
    kind = kind if kind in DOC_KINDS else "other"
    name = Path(filename or "").name
    if not name or Path(name).suffix.lower() not in UPLOAD_EXTS:
        return {"error": f"Unsupported file type. Allowed: {', '.join(sorted(UPLOAD_EXTS))}", "code": 400}
    if len(data) > MAX_UPLOAD:
        return {"error": "File too large. Max 10 MB.", "code": 413}
    cur = conn.execute("INSERT INTO documents (kind, name, role, source, lead_id) VALUES (?, ?, ?, 'uploaded', ?)",
                       (kind, name, role or None, lead_id))
    doc_id = cur.lastrowid
    dest = user_dir(uid) / f"{doc_id}_{name}"
    dest.write_bytes(data)
    conn.execute("UPDATE documents SET path = ? WHERE id = ?", (str(dest), doc_id))
    conn.commit()
    return {"id": doc_id, "name": name, "kind": kind}


def get_document(conn: sqlite3.Connection, doc_id: int) -> dict | None:
    ensure_table(conn)
    row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    return dict(row) if row else None


def delete_document(conn: sqlite3.Connection, doc_id: int) -> bool:
    doc = get_document(conn, doc_id)
    if not doc:
        return False
    if doc.get("path"):
        try:
            Path(doc["path"]).unlink(missing_ok=True)
        except OSError:
            pass
    conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    conn.commit()
    return True


def _usage(conn: sqlite3.Connection, doc_id: int) -> tuple[int | None, int | None]:
    """(linked applications, reply rate %) for a document linked to leads via lead_id.
    Usage is only known for documents attached to an application record."""
    rows = conn.execute(
        """SELECT pl.stage FROM documents d JOIN pipeline_leads pl ON pl.id = d.lead_id WHERE d.id = ?""",
        (doc_id,)).fetchall()
    if not rows:
        return 0, None
    replied = sum(1 for r in rows if r["stage"] != "applied")
    return len(rows), round(100 * replied / len(rows))


def list_documents(conn: sqlite3.Connection, profile: dict, legacy_variants: list[dict] | None = None) -> dict:
    """{resumes:[...], others:[...]} for the current user."""
    ensure_table(conn)
    resumes: list[dict] = []

    for v in legacy_variants or []:
        if v.get("exists"):
            resumes.append({"id": f"variant:{v['name']}", "name": v["name"].replace("-", " ").title(),
                            "role": v.get("description", ""), "source": "variant", "created_at": None,
                            "downloadable": False, "applications": None, "reply_rate": None})

    rp = (profile.get("resume_path") or "").strip()
    if rp and Path(rp).is_file():
        p = Path(rp)
        resumes.append({"id": "profile", "name": p.name, "role": "Main resume (Settings)", "source": "uploaded",
                        "created_at": None, "downloadable": False, "applications": None, "reply_rate": None,
                        "size_kb": round(p.stat().st_size / 1024)})

    others: list[dict] = []
    for r in conn.execute("SELECT id, kind, name, role, source, lead_id, created_at, path IS NOT NULL AS has_file "
                          "FROM documents ORDER BY created_at DESC, id DESC").fetchall():
        d = dict(r)
        apps, rate = _usage(conn, d["id"])
        d.update(applications=apps, reply_rate=rate, downloadable=True)
        (resumes if d["kind"] == "resume" else others).append(d)
    return {"status": "ok", "resumes": resumes, "others": others}
