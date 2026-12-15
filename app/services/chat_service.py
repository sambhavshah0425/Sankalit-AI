"""User-scoped server-side persistence for chat sessions and messages in SQLite."""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.security.database import get_db


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_json_loads(raw: Optional[str]) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _row_to_message(row: Any) -> Dict[str, Any]:
    msg: Dict[str, Any] = {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "timestamp": row["timestamp"],
    }
    sources = _safe_json_loads(row["sources_json"])
    if sources is not None:
        msg["sources"] = sources
    grounding = _safe_json_loads(row["grounding_json"])
    if grounding is not None:
        msg["grounding"] = grounding
    if row["detected_domain"]:
        msg["detected_domain"] = row["detected_domain"]
    if row["retrieval_status"]:
        msg["retrieval_status"] = row["retrieval_status"]
    if row["model"]:
        msg["model"] = row["model"]
    if row["model_tier"]:
        msg["model_tier"] = row["model_tier"]
    if row["is_error"]:
        msg["isError"] = True
    return msg


def _row_to_session(row: Any, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    session: Dict[str, Any] = {
        "id": row["id"],
        "title": row["title"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "messages": messages,
    }
    if row["summary"]:
        session["summary"] = row["summary"]
    return session


def _verify_or_resolve_session_owner(conn: Any, session_id: str, user_id: int) -> Optional[Any]:
    row = conn.execute(
        "SELECT id, user_id, title, summary, created_at, updated_at FROM chat_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    if row and int(row["user_id"]) != int(user_id):
        raise PermissionError("Access denied to conversation session.")
    return row


def list_user_sessions(user_id: int, limit: int = 50, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Return all conversation sessions belonging to user_id, ordered newest first, with their messages."""
    with get_db(db_path) as conn:
        session_rows = conn.execute(
            """
            SELECT id, user_id, title, summary, created_at, updated_at
            FROM chat_sessions
            WHERE user_id = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()

        if not session_rows:
            return []

        session_ids = [r["id"] for r in session_rows]
        placeholders = ",".join("?" for _ in session_ids)
        msg_rows = conn.execute(
            f"""
            SELECT id, session_id, seq_order, role, content, timestamp,
                   sources_json, grounding_json, detected_domain,
                   retrieval_status, model, model_tier, is_error
            FROM chat_messages
            WHERE session_id IN ({placeholders})
            ORDER BY seq_order ASC, rowid ASC
            """,
            session_ids,
        ).fetchall()

        msgs_by_session: Dict[str, List[Dict[str, Any]]] = {sid: [] for sid in session_ids}
        for m in msg_rows:
            msgs_by_session.setdefault(m["session_id"], []).append(_row_to_message(m))

        return [_row_to_session(s, msgs_by_session.get(s["id"], [])) for s in session_rows]


def get_user_session(user_id: int, session_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Return a single conversation session with messages if owned by user_id."""
    with get_db(db_path) as conn:
        row = _verify_or_resolve_session_owner(conn, session_id, user_id)
        if not row:
            return None
        msg_rows = conn.execute(
            """
            SELECT id, session_id, seq_order, role, content, timestamp,
                   sources_json, grounding_json, detected_domain,
                   retrieval_status, model, model_tier, is_error
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY seq_order ASC, rowid ASC
            """,
            (session_id,),
        ).fetchall()
        return _row_to_session(row, [_row_to_message(m) for m in msg_rows])


def _upsert_messages_tx(conn: Any, session_id: str, messages: List[Dict[str, Any]]) -> None:
    """Persist a full ordered message array for an owned session."""
    keep_ids: List[str] = []
    for idx, msg in enumerate(messages):
        msg_id = str(msg.get("id") or f"msg_{uuid.uuid4().hex[:12]}")
        keep_ids.append(msg_id)
        role = str(msg.get("role") or "user")
        content = str(msg.get("content") or "")
        timestamp = str(msg.get("timestamp") or _now_iso())
        sources_json = json.dumps(msg["sources"]) if msg.get("sources") is not None else None
        grounding_json = json.dumps(msg["grounding"]) if msg.get("grounding") is not None else None
        detected_domain = msg.get("detected_domain")
        retrieval_status = msg.get("retrieval_status")
        model = msg.get("model")
        model_tier = msg.get("model_tier")
        is_error = 1 if (msg.get("isError") or msg.get("is_error")) else 0

        conn.execute(
            """
            INSERT INTO chat_messages (
                id, session_id, seq_order, role, content, timestamp,
                sources_json, grounding_json, detected_domain,
                retrieval_status, model, model_tier, is_error
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                seq_order = excluded.seq_order,
                role = excluded.role,
                content = excluded.content,
                timestamp = excluded.timestamp,
                sources_json = excluded.sources_json,
                grounding_json = excluded.grounding_json,
                detected_domain = excluded.detected_domain,
                retrieval_status = excluded.retrieval_status,
                model = excluded.model,
                model_tier = excluded.model_tier,
                is_error = excluded.is_error
            WHERE chat_messages.session_id = excluded.session_id
            """,
            (
                msg_id, session_id, idx, role, content, timestamp,
                sources_json, grounding_json, detected_domain,
                retrieval_status, model, model_tier, is_error,
            ),
        )

    if keep_ids:
        placeholders = ",".join("?" for _ in keep_ids)
        conn.execute(
            f"DELETE FROM chat_messages WHERE session_id = ? AND id NOT IN ({placeholders})",
            [session_id, *keep_ids],
        )
    else:
        conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))


def create_or_upsert_session(
    user_id: int,
    session_data: Dict[str, Any],
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Create or update a user-owned conversation session and optionally replace/sync its messages."""
    session_id = str(session_data.get("id") or f"conv_{uuid.uuid4().hex[:12]}")
    title = str(session_data.get("title") or "New Inquiry")[:200]
    summary = session_data.get("summary")
    now = _now_iso()
    created_at = str(session_data.get("createdAt") or session_data.get("created_at") or now)
    updated_at = str(session_data.get("updatedAt") or session_data.get("updated_at") or now)
    messages = session_data.get("messages")

    with get_db(db_path) as conn:
        existing = _verify_or_resolve_session_owner(conn, session_id, user_id)
        if existing:
            conn.execute(
                """
                UPDATE chat_sessions
                SET title = ?, summary = COALESCE(?, summary), updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (title, summary, updated_at, session_id, user_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO chat_sessions (id, user_id, title, summary, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, user_id, title, summary, created_at, updated_at),
            )

        if messages is not None:
            _upsert_messages_tx(conn, session_id, messages)
        conn.commit()

    return get_user_session(user_id, session_id, db_path=db_path) or {}


def upsert_session_message(
    user_id: int,
    session_id: str,
    message_data: Dict[str, Any],
    session_title: Optional[str] = None,
    session_summary: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Append or update a single message within an owned session (auto-creating the session if absent)."""
    now = _now_iso()
    msg_id = str(message_data.get("id") or f"msg_{uuid.uuid4().hex[:12]}")
    role = str(message_data.get("role") or "user")
    content = str(message_data.get("content") or "")
    timestamp = str(message_data.get("timestamp") or now)
    sources_json = json.dumps(message_data["sources"]) if message_data.get("sources") is not None else None
    grounding_json = json.dumps(message_data["grounding"]) if message_data.get("grounding") is not None else None
    detected_domain = message_data.get("detected_domain")
    retrieval_status = message_data.get("retrieval_status")
    model = message_data.get("model")
    model_tier = message_data.get("model_tier")
    is_error = 1 if (message_data.get("isError") or message_data.get("is_error")) else 0

    with get_db(db_path) as conn:
        existing = _verify_or_resolve_session_owner(conn, session_id, user_id)
        if not existing:
            conn.execute(
                """
                INSERT INTO chat_sessions (id, user_id, title, summary, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_id, user_id, (session_title or "New Inquiry")[:200], session_summary, now, now),
            )
        else:
            conn.execute(
                """
                UPDATE chat_sessions
                SET title = COALESCE(?, title),
                    summary = COALESCE(?, summary),
                    updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (session_title[:200] if session_title else None, session_summary, now, session_id, user_id),
            )

        existing_msg = conn.execute(
            "SELECT seq_order FROM chat_messages WHERE id = ? AND session_id = ?",
            (msg_id, session_id),
        ).fetchone()
        if existing_msg:
            seq_order = existing_msg["seq_order"]
        else:
            max_seq = conn.execute(
                "SELECT COALESCE(MAX(seq_order), -1) FROM chat_messages WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            seq_order = int(max_seq) + 1

        conn.execute(
            """
            INSERT INTO chat_messages (
                id, session_id, seq_order, role, content, timestamp,
                sources_json, grounding_json, detected_domain,
                retrieval_status, model, model_tier, is_error
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                role = excluded.role,
                content = excluded.content,
                timestamp = excluded.timestamp,
                sources_json = excluded.sources_json,
                grounding_json = excluded.grounding_json,
                detected_domain = excluded.detected_domain,
                retrieval_status = excluded.retrieval_status,
                model = excluded.model,
                model_tier = excluded.model_tier,
                is_error = excluded.is_error
            WHERE chat_messages.session_id = excluded.session_id
            """,
            (
                msg_id, session_id, seq_order, role, content, timestamp,
                sources_json, grounding_json, detected_domain,
                retrieval_status, model, model_tier, is_error,
            ),
        )
        conn.commit()

        row = conn.execute(
            """
            SELECT id, session_id, seq_order, role, content, timestamp,
                   sources_json, grounding_json, detected_domain,
                   retrieval_status, model, model_tier, is_error
            FROM chat_messages
            WHERE id = ? AND session_id = ?
            """,
            (msg_id, session_id),
        ).fetchone()
        return _row_to_message(row)


def delete_user_session(user_id: int, session_id: str, db_path: Optional[Path] = None) -> bool:
    """Delete a conversation session owned by user_id. Returns True if deleted."""
    with get_db(db_path) as conn:
        existing = _verify_or_resolve_session_owner(conn, session_id, user_id)
        if not existing:
            return False
        cur = conn.execute(
            "DELETE FROM chat_sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0
