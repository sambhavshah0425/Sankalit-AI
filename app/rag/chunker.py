
import re
from typing import Dict, List, Tuple


_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+.+|\[Page\s+\d+\]|(?:SECTION|PART|CHAPTER|APPENDIX)\s+[A-Z0-9]+(?:\.\d+)*[:.\s\-].*|\d+(?:\.\d+){0,2}\s+[A-Z][^\n]{2,80})$"
)
_TABLE_LINE_RE = re.compile(r"^.*\|.*\|.*$")


def _is_heading_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 100:
        return False
    if _HEADING_RE.match(s):
        return True
    if len(s) <= 70 and s.isupper() and any(ch.isalpha() for ch in s):
        return True
    return False


def _is_table_line(line: str) -> bool:
    s = line.strip()
    return bool(s and (_TABLE_LINE_RE.match(s) or (s.startswith("|") and s.endswith("|"))))


def _split_oversized_block(block: str, max_len: int, overlap: int) -> List[str]:
    """Split an oversized paragraph or table cleanly on row/sentence/word boundaries."""
    lines = block.split("\n")
    if len(lines) >= 2 and _is_table_line(lines[0]):
        header = lines[0]
        parts: List[str] = []
        buf = header
        start_idx = 1
        if len(lines) > 1 and set(lines[1].replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            header = f"{lines[0]}\n{lines[1]}"
            buf = header
            start_idx = 2
        for row in lines[start_idx:]:
            candidate = f"{buf}\n{row}" if buf else row
            if len(candidate) <= max_len or buf == header:
                buf = candidate
            else:
                parts.append(buf)
                buf = f"{header}\n{row}" if len(header) + len(row) + 1 <= max_len else row
        if buf:
            parts.append(buf)
        return parts

    # Split prose on sentence boundaries first, then words
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\[])", block)
    if len(sentences) > 1:
        parts = []
        buf = ""
        for sent in sentences:
            candidate = f"{buf} {sent}".strip() if buf else sent
            if len(candidate) <= max_len:
                buf = candidate
            else:
                if buf:
                    parts.append(buf)
                if len(sent) <= max_len:
                    buf = sent
                else:
                    parts.extend(_split_words(sent, max_len, overlap))
                    buf = ""
        if buf:
            parts.append(buf)
        return parts
    return _split_words(block, max_len, overlap)


def _split_words(text: str, max_len: int, overlap: int) -> List[str]:
    text = text.strip()
    out: List[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_len, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start:
                end = boundary
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        next_start = max(start + 1, end - overlap)
        while next_start < end and not text[next_start - 1].isspace():
            next_start += 1
        start = next_start
    return out


def _extract_structural_blocks(text: str) -> List[Tuple[str, str]]:
    """Group text into (section_heading, block_text) pairs keeping tables and headings intact."""
    blocks: List[Tuple[str, str]] = []
    lines = text.splitlines()
    current_heading = ""
    pending_headings: List[str] = []
    prose_buf: List[str] = []
    table_buf: List[str] = []

    def flush_prose() -> None:
        if prose_buf:
            body = "\n".join(prose_buf).strip()
            if pending_headings:
                body = "\n".join(pending_headings) + "\n" + body
                pending_headings.clear()
            if body:
                blocks.append((current_heading, body))
            prose_buf.clear()

    def flush_table() -> None:
        if table_buf:
            body = "\n".join(table_buf).strip()
            if pending_headings:
                body = "\n".join(pending_headings) + "\n" + body
                pending_headings.clear()
            if body:
                blocks.append((current_heading, body))
            table_buf.clear()

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            flush_table()
            flush_prose()
            continue

        if _is_table_line(stripped):
            flush_prose()
            table_buf.append(stripped)
            continue

        flush_table()
        if _is_heading_line(stripped):
            flush_prose()
            if not stripped.startswith("[Page"):
                current_heading = stripped.lstrip("#").strip()
            pending_headings.append(stripped)
        else:
            prose_buf.append(stripped)

    flush_table()
    flush_prose()
    if pending_headings:
        blocks.append((current_heading, "\n".join(pending_headings)))
    return blocks


def chunk_text(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 150,
    min_chunk_size: int = 100
) -> List[Dict]:
    """Split text into structure-aware chunks keeping tables, headings, and clauses coherent."""
    if not text or not text.strip():
        return []

    if chunk_size <= 0:
        raise ValueError("Chunk size must be greater than zero.")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("Overlap must be smaller than chunk size.")

    if min_chunk_size < 0 or min_chunk_size > chunk_size:
        raise ValueError("Invalid minimum chunk size.")

    structural_blocks = _extract_structural_blocks(text.strip())
    units: List[Tuple[str, str]] = []
    for heading, block in structural_blocks:
        if len(block) <= chunk_size:
            units.append((heading, block))
        else:
            for part in _split_oversized_block(block, chunk_size, overlap):
                units.append((heading, part))

    raw_chunks: List[str] = []
    current_parts: List[str] = []
    current_len = 0
    prev_heading = ""

    for heading, unit in units:
        sep = "\n\n" if current_parts else ""
        if current_len + len(sep) + len(unit) <= chunk_size:
            current_parts.append(unit)
            current_len += len(sep) + len(unit)
            prev_heading = heading or prev_heading
            continue

        chunk_str = "\n\n".join(current_parts).strip()
        if chunk_str:
            raw_chunks.append(chunk_str)

        # Carry clean word-aligned tail overlap within the same section, or anchor section heading
        overlap_prefix = ""
        if overlap > 0 and chunk_str and not _is_table_line(unit.split("\n", 1)[0]):
            tail = chunk_str[-overlap:]
            space_pos = tail.find(" ")
            clean_tail = tail[space_pos + 1:].strip() if space_pos != -1 else tail.strip()
            if clean_tail and len(clean_tail) + 2 + len(unit) <= chunk_size:
                overlap_prefix = clean_tail

        if heading and heading == prev_heading and heading not in unit and not overlap_prefix:
            anchor = f"[{heading}]"
            if len(anchor) + 1 + len(unit) <= chunk_size:
                overlap_prefix = anchor

        if overlap_prefix:
            current_parts = [overlap_prefix, unit]
            current_len = len(overlap_prefix) + 2 + len(unit)
        else:
            current_parts = [unit]
            current_len = len(unit)
        prev_heading = heading or prev_heading

    if current_parts:
        tail_str = "\n\n".join(current_parts).strip()
        if tail_str:
            if len(tail_str) < min_chunk_size and raw_chunks and len(raw_chunks[-1]) + 2 + len(tail_str) <= chunk_size + min_chunk_size:
                raw_chunks[-1] = f"{raw_chunks[-1]}\n\n{tail_str}"
            elif len(tail_str) >= min_chunk_size or not raw_chunks:
                raw_chunks.append(tail_str)

    return [
        {
            "chunk_index": idx,
            "text": ch,
            "character_count": len(ch),
        }
        for idx, ch in enumerate(raw_chunks)
    ]
