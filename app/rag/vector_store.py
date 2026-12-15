import json
import logging
import math
from operator import mul
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple

logger = logging.getLogger(__name__)

from app.config import DATABASE_PATH

EXPECTED_EMBEDDING_DIM = 768

_VECTOR_CACHE_LOCK = threading.Lock()
_NORMALIZED_VECTOR_CACHE: Dict[str, Dict[int, Tuple[float, ...]]] = {}


def _to_unit_tuple(vec: List[float]) -> Optional[Tuple[float, ...]]:
    """Return a unit-normalized float tuple, or None for zero-magnitude vectors."""
    if not vec:
        return None
    mag = math.sqrt(sum(map(mul, vec, vec)))
    if mag == 0.0:
        return None
    inv = 1.0 / mag
    return tuple(x * inv for x in vec)


def _get_db_cache_key(db_path: Optional[Path]) -> str:
    return str((Path(db_path) if db_path else DATABASE_PATH).resolve())


def _invalidate_vector_cache(db_path: Optional[Path] = None) -> None:
    key = _get_db_cache_key(db_path)
    with _VECTOR_CACHE_LOCK:
        _NORMALIZED_VECTOR_CACHE.pop(key, None)


def warmup_vector_cache(db_path: Optional[Path] = None) -> int:
    """Pre-load active chunk unit vectors into memory so the first query avoids cold JSON parsing."""
    db_key = _get_db_cache_key(db_path)
    with _VECTOR_CACHE_LOCK:
        existing = _NORMALIZED_VECTOR_CACHE.get(db_key)
        if existing:
            return len(existing)
    loaded: Dict[int, Tuple[float, ...]] = {}
    with get_db(db_path) as connection:
        rows = connection.execute(
            """
            SELECT c.id, c.embedding
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE d.status = 'active'
            """
        ).fetchall()
    for row in rows:
        try:
            parsed = json.loads(row["embedding"])
            if isinstance(parsed, list) and parsed:
                uvec = _to_unit_tuple(parsed)
                if uvec is not None:
                    loaded[row["id"]] = uvec
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    if loaded:
        with _VECTOR_CACHE_LOCK:
            _NORMALIZED_VECTOR_CACHE[db_key] = loaded
    return len(loaded)


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """
    Create a raw connection to the SQLite database with row factory and foreign keys enabled.
    Caller is responsible for closing this connection.
    """
    target_path = Path(db_path) if db_path else DATABASE_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(target_path))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON;")
    return connection


@contextmanager
def get_db(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager that yields a database connection and guarantees it is closed on exit.
    Essential on Windows to prevent WinError 32 file lock issues.
    """
    connection = get_connection(db_path)
    try:
        yield connection
    finally:
        connection.close()


def initialize_database(db_path: Optional[Path] = None) -> None:
    """Create the document and chunk tables, necessary indexes, and run migrations."""
    _invalidate_vector_cache(db_path)
    with get_db(db_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                content_hash TEXT NOT NULL UNIQUE,
                character_count INTEGER NOT NULL,
                owner_id INTEGER,
                visibility TEXT NOT NULL DEFAULT 'COMPANY',
                access_policy TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                text TEXT NOT NULL,
                embedding TEXT NOT NULL,

                FOREIGN KEY (document_id)
                    REFERENCES documents(id)
                    ON DELETE CASCADE,

                UNIQUE(document_id, chunk_index)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_chunks_document_id
            ON document_chunks(document_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_documents_content_hash
            ON documents(content_hash)
        """)

        # SQLite FTS5 Full-Text Search virtual table with external content sync
        connection.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks_fts USING fts5(
                text,
                content='document_chunks',
                content_rowid='id'
            );
        """)

        connection.execute("""
            CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON document_chunks BEGIN
                INSERT INTO document_chunks_fts(rowid, text) VALUES (new.id, new.text);
            END;
        """)

        connection.execute("""
            CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON document_chunks BEGIN
                INSERT INTO document_chunks_fts(document_chunks_fts, rowid, text) VALUES('delete', old.id, old.text);
            END;
        """)

        connection.execute("""
            CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON document_chunks BEGIN
                INSERT INTO document_chunks_fts(document_chunks_fts, rowid, text) VALUES('delete', old.id, old.text);
                INSERT INTO document_chunks_fts(rowid, text) VALUES (new.id, new.text);
            END;
        """)

        # Rebuild/sync FTS5 index for any pre-existing chunks
        try:
            connection.execute("INSERT INTO document_chunks_fts(document_chunks_fts) VALUES ('rebuild');")
        except Exception:
            pass

        connection.commit()

    # Apply RBAC, users, departments, and security schema migrations
    from app.security.database import migrate_database_schema
    migrate_database_schema(db_path)


def calculate_cosine_similarity(
    vector_a: List[float],
    vector_b: List[float]
) -> float:
    """
    Calculate cosine similarity between two numeric vectors.
    Returns 0.0 for zero-magnitude vectors.
    Raises ValueError if lengths do not match or vectors are empty.
    """
    if not vector_a or not vector_b:
        raise ValueError("Vectors must not be empty.")

    if len(vector_a) != len(vector_b):
        raise ValueError(
            f"Vector dimensions do not match: {len(vector_a)} != {len(vector_b)}"
        )

    dot_product = sum(map(mul, vector_a, vector_b))
    magnitude_a = math.sqrt(sum(map(mul, vector_a, vector_a)))
    magnitude_b = math.sqrt(sum(map(mul, vector_b, vector_b)))

    if magnitude_a == 0.0 or magnitude_b == 0.0:
        return 0.0

    return dot_product / (magnitude_a * magnitude_b)


def get_document_by_hash(
    content_hash: str,
    db_path: Optional[Path] = None
) -> Optional[Dict[str, Any]]:
    """Retrieve document metadata by SHA-256 content hash."""
    with get_db(db_path) as connection:
        row = connection.execute(
            """
            SELECT d.id, d.filename, d.file_type, d.content_hash, d.character_count,
                   d.owner_id, d.visibility, d.status, d.created_at,
                   COUNT(c.id) as chunk_count
            FROM documents d
            LEFT JOIN document_chunks c ON d.id = c.document_id
            WHERE d.content_hash = ?
            GROUP BY d.id
            """,
            (content_hash,)
        ).fetchone()

        if row:
            return dict(row)
        return None


def get_document(
    document_id: int,
    db_path: Optional[Path] = None
) -> Optional[Dict[str, Any]]:
    """Retrieve document metadata, chunk count, department, and taxonomy associations by ID."""
    with get_db(db_path) as connection:
        row = connection.execute(
            """
            SELECT d.id, d.filename, d.file_type, d.content_hash, d.character_count,
                   d.owner_id, d.visibility, d.access_policy, d.status, d.created_at, d.updated_at,
                   d.document_title, d.domain_id, d.category_id, d.project_name, d.project_identifier,
                   d.document_type, d.document_date, d.document_version, d.confidentiality_level,
                   d.classification_status, d.classification_confidence, d.classification_explanation,
                   kd.name as domain_name, kd.slug as domain_slug,
                   kc.name as category_name, kc.slug as category_slug,
                   u.username as owner_username,
                   COUNT(c.id) as chunk_count
            FROM documents d
            LEFT JOIN document_chunks c ON d.id = c.document_id
            LEFT JOIN users u ON u.id = d.owner_id
            LEFT JOIN knowledge_domains kd ON kd.id = d.domain_id
            LEFT JOIN knowledge_categories kc ON kc.id = d.category_id
            WHERE d.id = ?
            GROUP BY d.id
            """,
            (document_id,)
        ).fetchone()

        if not row:
            return None

        doc_dict = dict(row)
        # Fetch associated departments
        dept_rows = connection.execute(
            """
            SELECT d.id, d.name, d.code
            FROM departments d
            JOIN document_departments dd ON dd.department_id = d.id
            WHERE dd.document_id = ?
            """,
            (document_id,)
        ).fetchall()
        doc_dict["departments"] = [dict(r) for r in dept_rows]
        return doc_dict


def list_documents(
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    classification_status: Optional[str] = None,
    db_path: Optional[Path] = None
) -> List[Dict[str, Any]]:
    """
    List indexed documents with metadata, optionally filtered by user-authorized document IDs
    and domain/project/type criteria.
    If allowed_document_ids is provided as an empty list, returns [] immediately.
    """
    if allowed_document_ids is not None and len(allowed_document_ids) == 0:
        return []

    with get_db(db_path) as connection:
        query = """
            SELECT d.id, d.filename, d.file_type, d.content_hash, d.character_count,
                   d.owner_id, d.visibility, d.access_policy, d.status, d.created_at, d.updated_at,
                   d.document_title, d.domain_id, d.category_id, d.project_name, d.project_identifier,
                   d.document_type, d.document_date, d.document_version, d.confidentiality_level,
                   d.classification_status, d.classification_confidence, d.classification_explanation,
                   kd.name as domain_name, kd.slug as domain_slug,
                   kc.name as category_name, kc.slug as category_slug,
                   u.username as owner_username,
                   COUNT(c.id) as chunk_count
            FROM documents d
            LEFT JOIN document_chunks c ON d.id = c.document_id
            LEFT JOIN users u ON u.id = d.owner_id
            LEFT JOIN knowledge_domains kd ON kd.id = d.domain_id
            LEFT JOIN knowledge_categories kc ON kc.id = d.category_id
            WHERE 1=1
        """
        params: List[Any] = []

        if allowed_document_ids is not None:
            placeholders = ",".join("?" for _ in allowed_document_ids)
            query += f" AND d.id IN ({placeholders})"
            params.extend(allowed_document_ids)

        if domain_id is not None:
            query += " AND d.domain_id = ?"
            params.append(domain_id)

        if category_id is not None:
            query += " AND d.category_id = ?"
            params.append(category_id)

        if department_id is not None:
            query += """ AND d.id IN (
                SELECT document_id FROM document_departments WHERE department_id = ?
            )"""
            params.append(department_id)

        if project_name:
            query += " AND d.project_name LIKE ?"
            params.append(f"%{project_name}%")

        if document_type:
            query += " AND d.document_type = ?"
            params.append(document_type)

        if classification_status:
            query += " AND d.classification_status = ?"
            params.append(classification_status)

        query += " GROUP BY d.id ORDER BY d.created_at DESC"

        rows = connection.execute(query, params).fetchall()

        results = []
        for r in rows:
            d_dict = dict(r)
            dept_rows = connection.execute(
                """
                SELECT d.id, d.name, d.code
                FROM departments d
                JOIN document_departments dd ON dd.department_id = d.id
                WHERE dd.document_id = ?
                """,
                (r["id"],)
            ).fetchall()
            d_dict["departments"] = [dict(dept) for dept in dept_rows]
            results.append(d_dict)

        return results


def get_document_chunks(
    document_id: int,
    db_path: Optional[Path] = None
) -> List[Dict[str, Any]]:
    """Retrieve all chunks for a document ordered by chunk_index."""
    with get_db(db_path) as connection:
        rows = connection.execute(
            """
            SELECT id, document_id, chunk_index, text
            FROM document_chunks
            WHERE document_id = ?
            ORDER BY chunk_index ASC
            """,
            (document_id,)
        ).fetchall()

        return [dict(row) for row in rows]


def delete_document(
    document_id: int,
    db_path: Optional[Path] = None
) -> bool:
    """
    Delete a document by ID. Cascades to document_chunks, document_departments,
    and document_permissions via SQLite foreign keys.
    Returns True if deleted, False if document was not found.
    """
    with get_db(db_path) as connection:
        chunk_rows = connection.execute(
            "SELECT id FROM document_chunks WHERE document_id = ?",
            (document_id,)
        ).fetchall()
        deleted_chunk_ids = [r["id"] for r in chunk_rows]
        cursor = connection.execute(
            "DELETE FROM documents WHERE id = ?",
            (document_id,)
        )
        connection.commit()
        deleted = cursor.rowcount > 0

    if deleted and deleted_chunk_ids:
        db_key = _get_db_cache_key(db_path)
        with _VECTOR_CACHE_LOCK:
            cache = _NORMALIZED_VECTOR_CACHE.get(db_key)
            if cache:
                for cid in deleted_chunk_ids:
                    cache.pop(cid, None)
    return deleted


def save_document(
    filename: str,
    file_type: str,
    content_hash: str,
    character_count: int,
    chunks: List[Dict[str, Any]],
    owner_id: Optional[int] = None,
    visibility: str = "COMPANY",
    access_policy: Optional[str] = None,
    department_ids: Optional[List[int]] = None,
    document_title: Optional[str] = None,
    domain_id: Optional[int] = None,
    category_id: Optional[int] = None,
    project_name: Optional[str] = None,
    project_identifier: Optional[str] = None,
    document_type: str = "general",
    document_date: Optional[str] = None,
    document_version: str = "1.0",
    confidentiality_level: str = "INTERNAL",
    classification_status: str = "UNCLASSIFIED",
    classification_confidence: float = 0.0,
    classification_explanation: Optional[str] = None,
    db_path: Optional[Path] = None
) -> int:
    """
    Save a document and its embedded chunks transactionally with security & taxonomy metadata.
    Returns document_id. If content_hash already exists, returns existing ID.
    """
    if not chunks:
        raise ValueError("Cannot save a document without chunks.")

    with get_db(db_path) as connection:
        # Check existing by content_hash
        existing = connection.execute(
            "SELECT id FROM documents WHERE content_hash = ?",
            (content_hash,)
        ).fetchone()

        if existing:
            return existing["id"]

        actual_owner_id = owner_id
        if actual_owner_id is not None:
            user_exists = connection.execute("SELECT 1 FROM users WHERE id = ?", (actual_owner_id,)).fetchone()
            if not user_exists:
                actual_owner_id = None

        try:
            cursor = connection.execute(
                """
                INSERT INTO documents (
                    filename,
                    file_type,
                    content_hash,
                    character_count,
                    owner_id,
                    visibility,
                    access_policy,
                    status,
                    document_title,
                    domain_id,
                    category_id,
                    project_name,
                    project_identifier,
                    document_type,
                    document_date,
                    document_version,
                    confidentiality_level,
                    classification_status,
                    classification_confidence,
                    classification_explanation
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    file_type,
                    content_hash,
                    character_count,
                    actual_owner_id,
                    visibility,
                    access_policy,
                    document_title or filename,
                    domain_id,
                    category_id,
                    project_name,
                    project_identifier,
                    document_type or "general",
                    document_date,
                    document_version or "1.0",
                    confidentiality_level or "INTERNAL",
                    classification_status or "UNCLASSIFIED",
                    classification_confidence or 0.0,
                    classification_explanation
                )
            )

            document_id = cursor.lastrowid

            # Associate departments
            if department_ids:
                for dept_id in department_ids:
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO document_departments (document_id, department_id)
                        VALUES (?, ?)
                        """,
                        (document_id, dept_id)
                    )

            chunk_records = []
            for chunk in chunks:
                embedding = chunk.get("embedding")
                if not embedding or not isinstance(embedding, list):
                    raise ValueError(
                        f"Chunk {chunk.get('chunk_index')} has missing or invalid embedding."
                    )

                if len(embedding) != EXPECTED_EMBEDDING_DIM:
                    raise ValueError(
                        f"Chunk {chunk.get('chunk_index')} embedding dimension mismatch: "
                        f"got {len(embedding)}, expected {EXPECTED_EMBEDDING_DIM}."
                    )

                chunk_records.append((
                    document_id,
                    chunk["chunk_index"],
                    chunk["text"],
                    json.dumps(embedding)
                ))

            connection.executemany(
                """
                INSERT INTO document_chunks (
                    document_id,
                    chunk_index,
                    text,
                    embedding
                )
                VALUES (?, ?, ?, ?)
                """,
                chunk_records
            )

            inserted_rows = connection.execute(
                "SELECT id, chunk_index FROM document_chunks WHERE document_id = ? ORDER BY chunk_index ASC",
                (document_id,)
            ).fetchall()
            connection.commit()

            db_key = _get_db_cache_key(db_path)
            emb_by_idx = {c["chunk_index"]: c["embedding"] for c in chunks}
            with _VECTOR_CACHE_LOCK:
                cache = _NORMALIZED_VECTOR_CACHE.get(db_key)
                if cache is not None:
                    for row in inserted_rows:
                        raw_vec = emb_by_idx.get(row["chunk_index"])
                        if raw_vec:
                            uvec = _to_unit_tuple(raw_vec)
                            if uvec is not None:
                                cache[row["id"]] = uvec

            return document_id

        except Exception:
            connection.rollback()
            raise


def search_similar_chunks(
    query_embedding: List[float],
    top_k: int = 5,
    min_score: float = 0.0,
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    filename: Optional[str] = None,
    db_path: Optional[Path] = None,
    preferred_domain_slug: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Find top_k most similar document chunks matching query_embedding.
    CRITICAL SECURITY GUARANTEE:
    If allowed_document_ids is provided, ONLY chunks belonging to those authorized
    documents are queried from the database. Unauthorized chunks never reach memory,
    similarity calculation, or the LLM context.
    """
    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    if not query_embedding or not isinstance(query_embedding, list):
        raise ValueError("query_embedding must be a non-empty list of floats.")

    if len(query_embedding) != EXPECTED_EMBEDDING_DIM:
        raise ValueError(
            f"Query embedding dimension mismatch: got {len(query_embedding)}, "
            f"expected {EXPECTED_EMBEDDING_DIM}."
        )

    # If the user is authorized to view 0 documents, return [] immediately without DB query
    if allowed_document_ids is not None and len(allowed_document_ids) == 0:
        return []

    query_unit = _to_unit_tuple(query_embedding)
    if query_unit is None:
        return []

    db_key = _get_db_cache_key(db_path)
    with _VECTOR_CACHE_LOCK:
        cached_map = dict(_NORMALIZED_VECTOR_CACHE.get(db_key, {}))

    need_embeddings_in_select = len(cached_map) == 0
    embedding_col = "c.embedding," if need_embeddings_in_select else ""

    with get_db(db_path) as connection:
        query = f"""
            SELECT
                c.id AS chunk_id,
                c.document_id,
                c.chunk_index,
                c.text,
                {embedding_col}
                d.filename,
                d.file_type,
                d.document_title,
                d.domain_id,
                kd.name as domain_name,
                kd.slug as domain_slug,
                d.category_id,
                kc.name as category_name,
                kc.slug as category_slug,
                d.project_name,
                d.document_version,
                d.document_type
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            LEFT JOIN knowledge_domains kd ON kd.id = d.domain_id
            LEFT JOIN knowledge_categories kc ON kc.id = d.category_id
            WHERE d.status = 'active'
        """
        params: List[Any] = []

        # 1. Authorization filter (mandatory)
        if allowed_document_ids is not None:
            placeholders = ",".join("?" for _ in allowed_document_ids)
            query += f" AND c.document_id IN ({placeholders})"
            params.extend(allowed_document_ids)

        # 2. Metadata filters
        if domain_id is not None:
            query += " AND d.domain_id = ?"
            params.append(domain_id)

        if category_id is not None:
            query += " AND d.category_id = ?"
            params.append(category_id)

        if department_id is not None:
            query += """ AND d.id IN (
                SELECT document_id FROM document_departments WHERE department_id = ?
            )"""
            params.append(department_id)

        if project_name:
            query += " AND d.project_name LIKE ?"
            params.append(f"%{project_name}%")

        if document_type:
            query += " AND d.document_type = ?"
            params.append(document_type)

        if filename:
            query += " AND d.filename LIKE ?"
            params.append(f"%{filename}%")

        rows = connection.execute(query, params).fetchall()

        missing_ids = [row["chunk_id"] for row in rows if row["chunk_id"] not in cached_map] if not need_embeddings_in_select else []
        newly_cached: Dict[int, Tuple[float, ...]] = {}
        if missing_ids:
            for start in range(0, len(missing_ids), 500):
                batch_ids = missing_ids[start:start + 500]
                ph = ",".join("?" for _ in batch_ids)
                emb_rows = connection.execute(
                    f"SELECT id, embedding FROM document_chunks WHERE id IN ({ph})",
                    batch_ids,
                ).fetchall()
                for er in emb_rows:
                    try:
                        parsed = json.loads(er["embedding"])
                        if isinstance(parsed, list) and len(parsed) == len(query_unit):
                            uvec = _to_unit_tuple(parsed)
                            if uvec is not None:
                                newly_cached[er["id"]] = uvec
                    except (json.JSONDecodeError, ValueError, TypeError):
                        continue

    if need_embeddings_in_select:
        for row in rows:
            cid = row["chunk_id"]
            if cid not in cached_map:
                try:
                    parsed = json.loads(row["embedding"])
                    if isinstance(parsed, list) and len(parsed) == len(query_unit):
                        uvec = _to_unit_tuple(parsed)
                        if uvec is not None:
                            newly_cached[cid] = uvec
                except (json.JSONDecodeError, ValueError, TypeError):
                    continue

    if newly_cached:
        cached_map.update(newly_cached)
        with _VECTOR_CACHE_LOCK:
            _NORMALIZED_VECTOR_CACHE.setdefault(db_key, {}).update(newly_cached)

    results = []
    for row in rows:
        unit_vec = cached_map.get(row["chunk_id"])
        if unit_vec is None or len(unit_vec) != len(query_unit):
            continue
        score = sum(map(mul, query_unit, unit_vec))

        if score >= min_score:
            results.append({
                "chunk_id": row["chunk_id"],
                "document_id": row["document_id"],
                "filename": row["filename"],
                "file_type": row["file_type"],
                "chunk_index": row["chunk_index"],
                "text": row["text"],
                "similarity": round(score, 6),
                "document_title": row["document_title"],
                "domain_id": row["domain_id"],
                "domain_name": row["domain_name"],
                "domain_slug": row["domain_slug"],
                "category_id": row["category_id"],
                "category_name": row["category_name"],
                "category_slug": row["category_slug"],
                "project_name": row["project_name"],
                "document_version": row["document_version"],
                "document_type": row["document_type"]
            })

    results.sort(key=lambda item: item["similarity"], reverse=True)
    return results[:top_k]


def sanitize_fts_query(query: str) -> str:
    """
    Sanitize a user query into safe, balanced SQLite FTS5 MATCH syntax.
    Extracts alphanumeric tokens (plus underscores/dashes), filters basic conversational stop words,
    and joins keywords with OR to ensure high recall without syntax crashes.
    """
    if not query or not query.strip():
        return ""

    raw_tokens = re.findall(r'[a-zA-Z0-9_\-]+', query.strip())
    if not raw_tokens:
        return ""

    tokens: List[str] = []
    for t in raw_tokens:
        tokens.append(t)
        if "-" in t:
            parts = [p for p in t.split("-") if p]
            tokens.extend(parts)

    stop_words = {
        "the", "is", "at", "which", "on", "what", "how", "why", "who", "where",
        "when", "in", "for", "to", "a", "an", "and", "or", "of", "with", "do",
        "does", "did", "are", "was", "were", "be", "been", "has", "have", "had",
        "will", "would", "could", "should", "may", "might", "can", "tell", "me",
        "about", "please", "i", "my", "our", "we", "you", "your", "it", "its",
        "this", "that", "these", "those", "there", "their", "they", "them",
        "from", "into", "by", "as", "any", "some", "all", "more", "most",
        "explain", "describe", "give", "show", "simple", "way", "main",
        "sankalit", "consultant", "company", "system", "systems",
    }

    filtered = [t for t in tokens if t.lower() not in stop_words and len(t) > 1]
    effective = filtered if filtered else tokens

    # Preserve uniqueness while maintaining order
    unique_tokens = list(dict.fromkeys(effective))

    # Wrap each keyword in double quotes to prevent FTS5 operator collisions
    return " OR ".join(f'"{t}"' for t in unique_tokens)


def search_bm25_chunks(
    query: str,
    top_k: int = 10,
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    filename: Optional[str] = None,
    db_path: Optional[Path] = None,
    preferred_domain_slug: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search document chunks using SQLite FTS5 BM25 keyword ranking.
    Respects document security boundaries, metadata filters, and active status.
    """
    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    if not query or not query.strip():
        return []

    if allowed_document_ids is not None and len(allowed_document_ids) == 0:
        return []

    fts_query = sanitize_fts_query(query)
    if not fts_query:
        return []

    with get_db(db_path) as connection:
        sql = """
            SELECT
                c.id AS chunk_id,
                c.document_id,
                c.chunk_index,
                c.text,
                c.embedding,
                d.filename,
                d.file_type,
                d.document_title,
                d.domain_id,
                kd.name as domain_name,
                kd.slug as domain_slug,
                d.category_id,
                kc.name as category_name,
                kc.slug as category_slug,
                d.project_name,
                d.document_version,
                d.document_type,
                bm25(document_chunks_fts) AS bm25_score
            FROM document_chunks_fts
            JOIN document_chunks c ON c.id = document_chunks_fts.rowid
            JOIN documents d ON d.id = c.document_id
            LEFT JOIN knowledge_domains kd ON kd.id = d.domain_id
            LEFT JOIN knowledge_categories kc ON kc.id = d.category_id
            WHERE d.status = 'active'
              AND document_chunks_fts MATCH ?
        """
        params: List[Any] = [fts_query]

        if allowed_document_ids is not None:
            placeholders = ",".join("?" for _ in allowed_document_ids)
            sql += f" AND c.document_id IN ({placeholders})"
            params.extend(allowed_document_ids)

        if domain_id is not None:
            sql += " AND d.domain_id = ?"
            params.append(domain_id)

        if category_id is not None:
            sql += " AND d.category_id = ?"
            params.append(category_id)

        if department_id is not None:
            sql += """ AND d.id IN (
                SELECT document_id FROM document_departments WHERE department_id = ?
            )"""
            params.append(department_id)

        if project_name:
            sql += " AND d.project_name LIKE ?"
            params.append(f"%{project_name}%")

        if document_type:
            sql += " AND d.document_type = ?"
            params.append(document_type)

        if filename:
            sql += " AND d.filename LIKE ?"
            params.append(f"%{filename}%")

        sql += " ORDER BY bm25_score ASC LIMIT ?"
        params.append(top_k)

        try:
            rows = connection.execute(sql, params).fetchall()
        except sqlite3.OperationalError as e:
            logger.warning("FTS5 query failed for '%s': %s", fts_query, e)
            return []

    results = []
    for row in rows:
        results.append({
            "chunk_id": row["chunk_id"],
            "document_id": row["document_id"],
            "filename": row["filename"],
            "file_type": row["file_type"],
            "chunk_index": row["chunk_index"],
            "text": row["text"],
            "embedding": row["embedding"],
            "bm25_score": round(float(row["bm25_score"]), 6),
            "document_title": row["document_title"],
            "domain_id": row["domain_id"],
            "domain_name": row["domain_name"],
            "domain_slug": row["domain_slug"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "category_slug": row["category_slug"],
            "project_name": row["project_name"],
            "document_version": row["document_version"],
            "document_type": row["document_type"]
        })
    return results


def search_hybrid_chunks(
    query: str,
    query_embedding: List[float],
    top_k: int = 5,
    min_score: float = 0.0,
    vector_weight: float = 1.0,
    bm25_weight: float = 0.8,
    rrf_k: int = 60,
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    filename: Optional[str] = None,
    db_path: Optional[Path] = None,
    preferred_domain_slug: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Perform Hybrid Search fusing Dense Semantic Vector Retrieval + Sparse BM25 Keyword Search.
    Uses Reciprocal Rank Fusion (RRF) to merge ranks fairly and resiliently.
    Guarantees strict security filtering and preserves cosine similarity metrics.
    """
    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    if allowed_document_ids is not None and len(allowed_document_ids) == 0:
        return []

    candidate_k = max(top_k * 3, 20)

    # 1. Fetch dense vector results
    vector_results = search_similar_chunks(
        query_embedding=query_embedding,
        top_k=candidate_k,
        min_score=0.0,
        allowed_document_ids=allowed_document_ids,
        domain_id=domain_id,
        category_id=category_id,
        department_id=department_id,
        project_name=project_name,
        document_type=document_type,
        filename=filename,
        db_path=db_path
    )

    # 2. Fetch BM25 keyword results
    bm25_results = search_bm25_chunks(
        query=query,
        top_k=candidate_k,
        allowed_document_ids=allowed_document_ids,
        domain_id=domain_id,
        category_id=category_id,
        department_id=department_id,
        project_name=project_name,
        document_type=document_type,
        filename=filename,
        db_path=db_path
    )

    # 3. Reciprocal Rank Fusion
    chunk_map: Dict[int, Dict[str, Any]] = {}
    rrf_scores: Dict[int, float] = {}

    for rank_idx, item in enumerate(vector_results, start=1):
        cid = item["chunk_id"]
        item_copy = dict(item)
        item_copy["vector_rank"] = rank_idx
        chunk_map[cid] = item_copy
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (vector_weight / (rrf_k + rank_idx))

    db_key = _get_db_cache_key(db_path)
    query_unit = _to_unit_tuple(query_embedding)
    with _VECTOR_CACHE_LOCK:
        cached_map = _NORMALIZED_VECTOR_CACHE.get(db_key, {})

    for rank_idx, item in enumerate(bm25_results, start=1):
        cid = item["chunk_id"]
        if cid not in chunk_map:
            sim_score = 0.0
            unit_vec = cached_map.get(cid)
            if unit_vec is not None and query_unit is not None and len(unit_vec) == len(query_unit):
                sim_score = sum(map(mul, query_unit, unit_vec))
            else:
                raw_emb = item.get("embedding")
                if raw_emb:
                    try:
                        stored_emb = json.loads(raw_emb) if isinstance(raw_emb, str) else raw_emb
                        if isinstance(stored_emb, list) and len(stored_emb) == len(query_embedding):
                            sim_score = calculate_cosine_similarity(query_embedding, stored_emb)
                    except Exception:
                        pass
            item_copy = dict(item)
            item_copy["similarity"] = round(sim_score, 6)
            chunk_map[cid] = item_copy

        chunk_map[cid]["bm25_rank"] = rank_idx
        chunk_map[cid]["bm25_score"] = item.get("bm25_score")
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (bm25_weight / (rrf_k + rank_idx))

    pref_slug = preferred_domain_slug.strip().lower() if preferred_domain_slug and domain_id is None else None

    for cid, item in chunk_map.items():
        item.pop("embedding", None)
        boost = 0.006 if (pref_slug and str(item.get("domain_slug") or "").lower() == pref_slug) else 0.0
        item["rrf_score"] = round(rrf_scores[cid] + boost, 6)
        has_v = "vector_rank" in item
        has_b = "bm25_rank" in item
        item["retrieval_method"] = "hybrid" if (has_v and has_b) else ("vector" if has_v else "bm25")

    final_candidates = list(chunk_map.values())

    # Apply min_score threshold if specified
    if min_score > 0.0:
        final_candidates = [
            c for c in final_candidates
            if c.get("similarity", 0.0) >= min_score or (c.get("bm25_rank", 999) <= 2 and c.get("similarity", 0.0) >= min_score * 0.6)
        ]

    # Rank primarily by rrf_score descending, tie-break by similarity
    final_candidates.sort(key=lambda x: (x["rrf_score"], x.get("similarity", 0.0)), reverse=True)
    return final_candidates[:top_k]


def get_database_stats(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return document, chunk, user, and department counts along with database path."""
    target_path = Path(db_path) if db_path else DATABASE_PATH
    with get_db(target_path) as connection:
        doc_row = connection.execute("SELECT COUNT(*) FROM documents").fetchone()
        chunk_row = connection.execute("SELECT COUNT(*) FROM document_chunks").fetchone()
        user_row = connection.execute("SELECT COUNT(*) FROM users").fetchone()
        dept_row = connection.execute("SELECT COUNT(*) FROM departments").fetchone()

        document_count = doc_row[0] if doc_row else 0
        chunk_count = chunk_row[0] if chunk_row else 0
        user_count = user_row[0] if user_row else 0
        dept_count = dept_row[0] if dept_row else 0

    return {
        "documents": document_count,
        "chunks": chunk_count,
        "users": user_count,
        "departments": dept_count,
        "database_path": str(target_path)
    }
