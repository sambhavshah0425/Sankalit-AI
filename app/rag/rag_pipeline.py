"""Production-conscious local RAG pipeline with Company-First AI identity,
domain-aware retrieval, structured context isolation, and citation validation.
"""

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import httpx
from dotenv import load_dotenv

from app.ai.citation_validator import validate_citations
from app.ai.grounding_engine import evaluate_answer_grounding
from app.ai.conversation_memory import (
    format_recent_turns,
    prepare_rolling_history,
    reformulate_multi_turn_query,
)
from app.ai.conversational_rewriter import (
    analyze_conversational_intent,
    extract_last_turns,
)
from app.ai.context_builder import build_rag_context
from app.ai.query_classifier import (
    CLASS_GENERAL_KNOWLEDGE,
    CLASS_GENERAL_PROFESSIONAL,
    classify_query,
)
from app.ai.query_normalizer import normalize_query
from app.ai.response_intent import detect_response_intent
from app.ai.system_prompt import build_conversational_system_prompt, build_system_prompt
from app.rag.retriever import retrieve_relevant_chunks
from app.rag.vector_store import warmup_vector_cache

load_dotenv()

logger = logging.getLogger(__name__)

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")

AVAILABLE_MODELS = {
    "fast": "qwen3:1.7b",
    "deep": "qwen2.5:3b",
    "qwen3:1.7b": "qwen3:1.7b",
    "qwen2.5:3b": "qwen2.5:3b",
}


def resolve_model(model_tier: Optional[str] = None) -> str:
    """Resolve requested model tier to an approved local Ollama model."""
    if not model_tier or not str(model_tier).strip():
        return OLLAMA_MODEL
    clean_tier = str(model_tier).strip().lower()
    return AVAILABLE_MODELS.get(clean_tier, OLLAMA_MODEL)


def get_inference_options(model_tier: Optional[str], target_model: str) -> Dict[str, Any]:
    """Return hardware-optimized inference parameters based on model tier."""
    is_deep = "2.5" in target_model or "3b" in target_model or "deep" in str(model_tier).lower()
    return {
        "num_ctx": 3072 if is_deep else 2048,
        "num_predict": 1024 if is_deep else 448,
        "temperature": 0.1,
        "num_thread": 8,
    }


async def warmup_models_async() -> None:
    """Pre-warm vector cache, embedding model, and Fast (1.7B) model so first query avoids cold latency."""
    try:
        cached_count = await asyncio.to_thread(warmup_vector_cache)
        logger.info(f"Pre-warmed {cached_count} normalized chunk vectors in RAM.")
    except Exception as exc:
        logger.debug(f"Vector cache pre-warm skipped: {exc}")

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            await client.post(
                f"{OLLAMA_URL}/api/embed",
                json={
                    "model": os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
                    "input": ["warmup"],
                    "keep_alive": "24h",
                    "options": {"num_ctx": 512, "num_batch": 512, "num_gpu": 0},
                },
            )
            await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": resolve_model("fast"),
                    "prompt": "",
                    "stream": False,
                    "keep_alive": "24h",
                    "options": get_inference_options("fast", resolve_model("fast")),
                },
            )
        logger.info("Pre-warmed local embedding and Fast (1.7B) models in Ollama.")
    except Exception as exc:
        logger.debug(f"Model pre-warm skipped: {exc}")

INSUFFICIENT_CONTEXT_MESSAGE = (
    "The available documents do not contain enough information in the Sankalit company knowledge base to answer this question accurately."
)


def are_list_titles_similar(t1: str, t2: str) -> bool:
    """Check if two list item titles are substantially identical or duplicates."""
    w1 = set(re.findall(r"\b[a-zA-Z]{3,}\b", t1.lower()))
    w2 = set(re.findall(r"\b[a-zA-Z]{3,}\b", t2.lower()))
    if not w1 or not w2:
        return False
    if w1.issubset(w2) or w2.issubset(w1):
        return True
    overlap = len(w1.intersection(w2))
    return overlap >= 2 or (overlap / min(len(w1), len(w2))) >= 0.7


def deduplicate_list_items(text: str) -> str:
    """Detect and remove duplicate numbered items in LLM responses and renumber them sequentially."""
    lines = text.split("\n")
    new_lines = []
    seen_titles = []
    current_num = 1

    for line in lines:
        match = re.match(r"^(\s*)(\d+)\.\s+(.*)$", line)
        if match:
            indent, orig_num, rest = match.groups()
            title_match = re.match(r"^(?:\*\*)?([^:\n*]+)(?:\*\*)?(?::|\s*-\s*|\s*—\s*)(.*)$", rest)
            if title_match:
                title, content = title_match.groups()
            else:
                title = rest[:40]
                content = ""

            title_clean = title.strip()
            is_dup = any(are_list_titles_similar(title_clean, seen) for seen in seen_titles)

            if is_dup:
                continue

            seen_titles.append(title_clean)
            new_lines.append(f"{indent}{current_num}. {rest}")
            current_num += 1
        else:
            new_lines.append(line)

    return "\n".join(new_lines)


def cleanup_truncated_citations(text: str) -> str:
    """Safely close or remove uncompleted citation tags at the end of generated text."""
    clean = text.strip()
    last_open = clean.rfind("[")
    last_close = clean.rfind("]")
    if last_open != -1 and last_open > last_close:
        unclosed = clean[last_open:]
        if "source" in unclosed.lower() or "skl" in unclosed.lower():
            if re.search(r"SKL-[A-Z0-9_\-]+", unclosed, re.IGNORECASE):
                clean = clean + "]"
            else:
                clean = clean[:last_open].rstrip()
    return clean


def sanitize_response_text(text: str) -> str:
    """Sanitize LLM output by removing unescaped prompt leaks, deduplicating list items, and stripping fourth-wall system meta-language."""
    if not text:
        return ""
    clean = text
    # Strip unescaped prompt artifacts if leaked by LLM
    clean = re.sub(r"<context>.*?</context>", "", clean, flags=re.DOTALL)
    clean = re.sub(r"<source_material>.*?</source_material>", "", clean, flags=re.DOTALL)
    clean = clean.replace("<context>", "").replace("</context>", "")
    clean = clean.replace("<source_material>", "").replace("</source_material>", "")
    clean = clean.replace("### SYSTEM INSTRUCTIONS:", "")
    clean = clean.replace("### RETRIEVED CONTEXT:", "")
    clean = clean.replace("### SOURCE MATERIAL TO TRANSFORM:", "")
    clean = clean.replace("### USER QUESTION:", "")
    clean = clean.replace("### USER REQUEST:", "")
    clean = clean.replace("### RESPONSE:", "")
    
    # Strip fourth-wall system meta-language leaks
    fourth_wall_patterns = [
        r"(?i)All of the above services are outlined in the official documentation provided in the retrieved context\.?",
        r"(?i)as outlined in the official documentation provided in the retrieved context\.?",
        r"(?i)outlined in the official documentation provided in the retrieved context\.?",
        r"(?i)provided in the retrieved context\.?",
        r"(?i)in the retrieved context\.?",
        r"(?i)from the retrieved context\.?",
        r"(?i)based on the retrieved context\.?",
        r"(?i)according to the retrieved context\.?",
        r"(?i)the documentation provided in the retrieved context\.?",
    ]
    for pat in fourth_wall_patterns:
        clean = re.sub(pat, "", clean)

    # Remove escaped quotes
    clean = clean.replace(r'\"', '"').replace(r"\'", "'")
    # Deduplicate numbered list items
    clean = deduplicate_list_items(clean)
    # Fix any truncated citations at the end
    clean = cleanup_truncated_citations(clean)
    # Normalize excessive newlines
    clean = re.sub(r"\n{4,}", "\n\n\n", clean)
    return clean.strip()


# Backward-compatibility alias
clean_plain_text = sanitize_response_text


def build_context_string(chunks: List[Dict[str, Any]]) -> str:
    """Format chunks into context string (backwards compatibility wrapper)."""
    ctx, _ = build_rag_context(chunks)
    return ctx


def format_conversation_history(history: Optional[List[Dict[str, str]]], max_chars: int = 1500) -> str:
    """Format recent conversation turns into a clean, compact block for prompt injection."""
    return format_recent_turns(history, max_chars=max_chars)


def build_search_query(query: str, history: Optional[List[Dict[str, str]]] = None) -> str:
    """
    If the current query is anaphoric/conversational (short or refers to previous messages),
    supplement it with context from conversation memory and previous user turns to ensure robust retrieval.
    """
    clean = query.strip()
    if not history:
        return clean

    memory_info = prepare_rolling_history(history)
    return reformulate_multi_turn_query(clean, history, summary_str=memory_info.get("summary_str"))


def build_chat_messages(
    system_prompt: str,
    user_content: str,
    history: Optional[List[Dict[str, str]]] = None,
    max_turns: int = 4,
    max_turn_chars: int = 1600,
) -> List[Dict[str, str]]:
    """Construct native ChatML messages for Ollama /api/chat with clean turn boundaries."""
    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
    if history:
        clean_turns = [
            t for t in history
            if t.get("content", "").strip()
            and not t.get("isError", False)
            and str(t.get("role", "")).lower() in ("user", "assistant")
        ][-max_turns:]
        for turn in clean_turns:
            role = str(turn.get("role", "user")).lower()
            content = turn.get("content", "").strip()
            if len(content) > max_turn_chars:
                content = content[:max_turn_chars] + "..."
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_content})
    return messages


def _should_use_direct_chat(
    classification: Dict[str, Any],
    conv_info: Dict[str, Any],
    has_explicit_domain: bool,
    response_mode: Optional[str],
    reference_content: Optional[str],
) -> bool:
    """Return True when the turn is natural conversation, meta-AI chat, or non-retrieval continuous building."""
    if has_explicit_domain or reference_content:
        return False
    mode_lower = str(response_mode or "").lower()
    if mode_lower in ("email", "table", "markdown_table", "executive", "summary", "brief", "comparison", "proposal"):
        return False
    if classification.get("classification") == "CONVERSATIONAL" and classification.get("use_llm"):
        return True
    if conv_info.get("intent") == "META_CHAT":
        return True
    if conv_info.get("intent") == "BUILD_ON" and not conv_info.get("needs_new_retrieval", False):
        return True
    return False


def _prepare_direct_chat_payload(
    clean_query: str,
    conv_info: Dict[str, Any],
    history: Optional[List[Dict[str, str]]],
    model_tier: Optional[str],
    target_model: str,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build /api/chat messages, inference options, and metadata for conversational and continuous-build turns."""
    is_build_on = conv_info.get("intent") == "BUILD_ON"
    sys_prompt = build_conversational_system_prompt(db_path=db_path)
    user_msg = (
        f"[Instruction: Build directly on your previous answer to fulfill the request below without repeating unchanged parts unnecessarily.]\n\n{clean_query}"
        if is_build_on
        else clean_query
    )
    messages = build_chat_messages(
        system_prompt=sys_prompt,
        user_content=user_msg,
        history=history,
        max_turns=6 if is_build_on else 4,
        max_turn_chars=2200 if is_build_on else 1200,
    )
    opts = get_inference_options(model_tier, target_model)
    opts["temperature"] = 0.15 if is_build_on else 0.3
    return {
        "messages": messages,
        "options": opts,
        "retrieval_status": "success" if is_build_on else "conversational",
        "format_intent": "BUILD_ON" if is_build_on else "CONVERSATIONAL",
    }


def _extract_chat_response_text(result: Dict[str, Any]) -> str:
    msg = result.get("message")
    if isinstance(msg, dict):
        return (msg.get("content") or "").strip()
    return (result.get("response") or "").strip()


def _resolve_retrieval_scope(
    has_explicit_domain: bool,
    explicit_domain_slug: Optional[str],
    classification: Dict[str, Any],
    conv_info: Dict[str, Any],
    history: Optional[List[Dict[str, str]]],
) -> Tuple[Optional[str], Optional[str]]:
    """Return (strict_domain_slug, preferred_domain_slug).
    Strict domain filtering applies ONLY when explicitly selected by the user;
    auto-detected or inherited domains apply as a soft RRF boost instead of locking out other docs.
    """
    if has_explicit_domain:
        return explicit_domain_slug, None

    inherited_slug = None
    if conv_info.get("is_followup") and conv_info.get("needs_new_retrieval", True):
        last_u, _ = extract_last_turns(history)
        if last_u:
            inherited_slug = classify_query(last_u).get("domain_slug")

    preferred = classification.get("domain_slug") or inherited_slug
    return None, (preferred.strip().lower() if preferred else None)


def _has_weak_rag_match_only(
    classification: Dict[str, Any],
    retrieved_chunks: List[Dict[str, Any]],
    has_explicit_domain: bool,
) -> bool:
    """Detect noise-level vector matches on general/ambiguous talk so unrelated chunks are not forced."""
    if has_explicit_domain or not retrieved_chunks:
        return False
    if classification.get("classification") not in (
        CLASS_GENERAL_KNOWLEDGE,
        CLASS_GENERAL_PROFESSIONAL,
        "AMBIGUOUS",
    ):
        return False
    return all(c.get("similarity", 0.0) < 0.36 and not c.get("bm25_rank") for c in retrieved_chunks)


def _build_rag_chat_messages(
    query: str,
    context_str: str,
    system_prompt: str,
    history: Optional[List[Dict[str, str]]] = None,
    conversational_guidance: Optional[str] = None,
    is_fast: bool = False,
) -> List[Dict[str, str]]:
    """Build ChatML messages keeping system instructions, recent dialogue turns, and RAG evidence clearly separated."""
    guidance_section = f"{conversational_guidance}\n\n" if conversational_guidance else ""
    user_content = (
        f"### RETRIEVED CONTEXT:\n<context>\n{context_str}\n</context>\n\n"
        f"{guidance_section}### USER QUESTION:\n{query}"
    )
    return build_chat_messages(
        system_prompt=system_prompt,
        user_content=user_content,
        history=history,
        max_turns=4 if is_fast else 6,
        max_turn_chars=1400 if is_fast else 1800,
    )


def build_rag_prompt(
    query: str,
    context_str: str,
    system_prompt: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
    conversational_guidance: Optional[str] = None,
    is_fast: bool = False,
    memory_info: Optional[Dict[str, Any]] = None,
) -> str:
    """Construct full prompt separating system instructions, context, rolling history/memory, guidance, and user question."""
    if system_prompt is None:
        system_prompt = build_system_prompt(compact=is_fast)

    if memory_info is None:
        memory_info = (
            prepare_rolling_history(history, window_size=2, max_history_chars=700)
            if is_fast
            else prepare_rolling_history(history)
        )
    history_section = memory_info.get("formatted_prompt_block", "")

    guidance_section = f"{conversational_guidance}\n" if conversational_guidance else ""

    return f"""### SYSTEM INSTRUCTIONS:
{system_prompt}

### RETRIEVED CONTEXT:
<context>
{context_str}
</context>
{history_section}
{guidance_section}### USER QUESTION:
{query}

### RESPONSE:"""


EMPTY_GROUNDING = {
    "grounding_score": None,
    "supported_count": 0,
    "partially_supported_count": 0,
    "contradicted_count": 0,
    "unsupported_count": 0,
    "verifiable_claims_count": 0,
    "claims": [],
}


def build_general_prompt(
    clean_query: str,
    db_path: Optional[Path] = None,
    history: Optional[List[Dict[str, str]]] = None,
    response_mode: Optional[str] = None,
) -> str:
    """Construct a prompt for general professional/technical queries with history and formatting directives."""
    system_prompt = build_system_prompt(
        db_path=db_path,
        compact=True,
        include_emails=bool(response_mode and "email" in str(response_mode).lower()),
    )
    intent_info = detect_response_intent(clean_query, history=history, override_mode=response_mode)
    memory_info = prepare_rolling_history(history, window_size=2, max_history_chars=1200)
    history_block = memory_info.get("formatted_prompt_block", "")
    format_block = intent_info.get("format_guidance", "")
    return (
        f"{system_prompt}\n"
        f"{history_block}\n"
        f"{format_block}\n\n"
        f"USER QUESTION: {clean_query}\n\n"
        f"INSTRUCTIONS: Answer concisely based on standard industry principles. "
        f"Note clearly if this relies on general engineering knowledge outside internal company documents."
    )


def prepare_transform_context(
    clean_query: str,
    reference_content: str,
    reference_sources: Optional[List[Dict[str, Any]]],
    history: Optional[List[Dict[str, str]]],
    response_mode: Optional[str],
    is_fast_tier: bool,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Prepare prompt, chunks, and source metadata when transforming a specific assistant message (Email/Table/Summary)."""
    intent_info = detect_response_intent(clean_query, history=history, override_mode=response_mode)
    is_email = intent_info["intent"] == "EMAIL"
    system_prompt = build_system_prompt(
        db_path=db_path,
        compact=is_fast_tier,
        include_proposals=False,
        include_emails=is_email,
    )

    ref_limit = 3500 if is_fast_tier else 6000
    trimmed_ref = reference_content.strip()[:ref_limit]

    included_chunks: List[Dict[str, Any]] = []
    sources: List[Dict[str, Any]] = []
    for idx, src in enumerate(reference_sources or []):
        chunk_text = src.get("content") or src.get("text") or ""
        chunk_idx = src.get("chunk_index", idx)
        fname = src.get("filename") or "Source Document"
        sources.append({
            "filename": fname,
            "chunk_index": chunk_idx,
            "similarity": src.get("similarity", 1.0),
            "document_title": src.get("document_title"),
            "domain_slug": src.get("domain_slug"),
            "content": chunk_text,
            "retrieval_method": src.get("retrieval_method"),
        })
        if chunk_text:
            included_chunks.append({
                "chunk_id": idx + 1,
                "filename": fname,
                "chunk_index": chunk_idx,
                "similarity": src.get("similarity", 1.0),
                "document_title": src.get("document_title"),
                "domain_slug": src.get("domain_slug"),
                "text": chunk_text,
                "retrieval_method": src.get("retrieval_method"),
            })

    format_guidance = intent_info.get("format_guidance", "")
    user_payload = (
        f"<source_material>\n{trimmed_ref}\n</source_material>\n\n"
        + (f"{format_guidance}\n\n" if format_guidance else "")
        + "### TRANSFORMATION RULES:\n"
        + "- Transform ONLY the facts in <source_material> above into the exact requested format.\n"
        + "- Preserve accurate `[Source: <filename>, Chunk <chunk_index>]` citations where present.\n"
        + "- Do NOT invent client fees, pricing figures, or unrelated details not present in <source_material>.\n"
        + "- Speak directly and courteously as Sankalit Consultant without mentioning 'source_material' or 'retrieved context'.\n\n"
        + f"### USER REQUEST:\n{clean_query}"
    )

    messages = build_chat_messages(
        system_prompt=system_prompt,
        user_content=user_payload,
        history=None,
    )

    return {
        "messages": messages,
        "intent_info": intent_info,
        "included_chunks": included_chunks,
        "sources": sources,
    }


def handle_conversational_response(classification: Dict[str, Any], query: str) -> str:
    """Generate a polite, dignified, decent response for conversational interactions."""
    subtype = classification.get("conversational_subtype", "GREETING")
    if subtype == "GREETING":
        return (
            "Hello! Welcome to Sankalit Intelligence. How may I assist you today?\n\n"
            "I can assist you with:\n"
            "- Engineering standards & specifications across Airport Systems, Acoustics, Architectural Lighting, MEP, and IT/ELV Infrastructure.\n"
            "- Company documentation, employee policies, and operational SOPs.\n"
            "- Drafting official Client Transmittals (`SKL-INT-CCT-002`) and formal proposals (`CPR-001` Commercial / `PRP-001` Technical).\n"
            "- Exploring past project benchmarks, deliverables, and engineering calculations.\n\n"
            "Please let me know what topic, project, or policy you would like to explore!"
        )
    elif subtype == "IDENTITY":
        return (
            "I am **Sankalit Intelligence**, the official AI engineering design and corporate intelligence assistant for **Sankalit Consultant** (*It's all about Integration.*).\n\n"
            "### Core Capabilities:\n"
            "1. **Multi-Discipline Engineering**: Technical criteria and sizing for Airport Systems, Acoustics, Architectural Lighting, MEP, and IT/ELV Infrastructure.\n"
            "2. **Official Documentation & Policies**: Quick access to employee handbooks, leave rules, and operations protocols.\n"
            "3. **Deliverable Standards**: Automated generation of Commercial Proposals (`SKL-INT-CPR-001`), Technical Proposals (`SKL-INT-PRP-001`), and Client Transmittals (`SKL-INT-CCT-002`).\n"
            "4. **Project Benchmarks**: Direct retrieval of past project transmittals and engineering deliverables.\n\n"
            "How can I assist your workflow today?"
        )
    elif subtype == "GRATITUDE":
        return (
            "You are very welcome! If you need any further technical calculations, documentation review, or proposal drafting, please let me know. I am here to assist."
        )
    elif subtype == "FAREWELL":
        return (
            "Thank you for reaching out to Sankalit Intelligence. Have a productive and pleasant day ahead!"
        )
    elif subtype == "SMALLTALK":
        return (
            "Everything is operating smoothly! I am ready to assist you with any engineering design queries, project transmittals, or company policies for Sankalit Consultant. What would you like to explore?"
        )
    return (
        "Hello! I am Sankalit Intelligence. How can I assist you with your engineering queries, projects, or company documentation today?"
    )


def answer_query(
    query: str,
    history: Optional[List[Dict[str, str]]] = None,
    top_k: int = 5,
    min_score: float = 0.25,
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    domain_slug: Optional[str] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    db_path: Optional[Path] = None,
    timeout: float = 300.0,
    response_mode: Optional[str] = None,
    model_tier: Optional[str] = None,
    reference_content: Optional[str] = None,
    reference_sources: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Synchronous end-to-end RAG pipeline with company intelligence and document security:
    1. Query understanding and normalization.
    2. Semantic retrieval restricted to authorized documents and domains.
    3. Context construction with untrusted evidence isolation boundaries.
    4. Local LLM inference via selected local model tier.
    5. Citation validation against retrieved chunks.
    """
    target_model = resolve_model(model_tier)

    if not query or not query.strip():
        return {
            "answer": "Query cannot be empty.",
            "sources": [],
            "retrieved_chunks": [],
            "model": target_model,
            "retrieval_status": "empty_query"
        }

    clean_query = query.strip()

    # Step 1: Query Understanding & Normalization
    classification = classify_query(clean_query)
    norm_info = normalize_query(clean_query)
    
    # Enforce strict domain scope filtering: do not silently restrict unconstrained searches
    has_explicit_domain = (domain_id is not None) or bool(domain_slug and domain_slug.strip())
    effective_domain_slug = domain_slug.strip().lower() if (domain_slug and domain_slug.strip()) else None

    # Conversational shortcut ONLY for pure canned greetings/identity/gratitude/farewell
    if (
        classification.get("classification") == "CONVERSATIONAL"
        and not classification.get("use_llm")
        and not has_explicit_domain
    ):
        conv_text = handle_conversational_response(classification, clean_query)
        return {
            "answer": conv_text,
            "query": clean_query,
            "sources": [],
            "retrieved_chunks": [],
            "classification": classification["classification"],
            "model": target_model,
            "retrieval_status": "conversational",
            "grounding": dict(EMPTY_GROUNDING),
        }

    # Conversational intent & multi-turn resolution
    conv_info = analyze_conversational_intent(
        query=norm_info["rewritten_query"],
        history=history,
        detected_domain=effective_domain_slug or classification.get("domain_slug")
    )
    strict_domain_slug, preferred_domain_slug = _resolve_retrieval_scope(
        has_explicit_domain=has_explicit_domain,
        explicit_domain_slug=effective_domain_slug,
        classification=classification,
        conv_info=conv_info,
        history=history,
    )

    is_fast_tier = ("fast" in str(model_tier).lower() or "1.7b" in str(target_model).lower())

    # Direct conversational / meta-AI / non-retrieval continuous-build turn via ChatML /api/chat
    if _should_use_direct_chat(classification, conv_info, has_explicit_domain, response_mode, reference_content):
        chat_cfg = _prepare_direct_chat_payload(
            clean_query=clean_query,
            conv_info=conv_info,
            history=history,
            model_tier=model_tier,
            target_model=target_model,
            db_path=db_path,
        )
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": target_model,
                    "messages": chat_cfg["messages"],
                    "stream": False,
                    "think": False,
                    "keep_alive": "24h",
                    "options": chat_cfg["options"],
                },
            )
            response.raise_for_status()
            answer_text = sanitize_response_text(_extract_chat_response_text(response.json()))
        return {
            "answer": answer_text or handle_conversational_response(classification, clean_query),
            "query": clean_query,
            "normalized_query": norm_info["normalized_query"],
            "classification": classification["classification"],
            "detected_domain": None,
            "format_intent": chat_cfg["format_intent"],
            "sources": [],
            "citations": [],
            "unverified_citations": [],
            "has_valid_citations": False,
            "grounding": dict(EMPTY_GROUNDING),
            "retrieved_chunks": [],
            "session_summary": None,
            "model": target_model,
            "retrieval_status": chat_cfg["retrieval_status"],
        }

    # Direct message transformation path (Draft Email, Table, Summary quick actions or manual "above answer" transform)
    effective_ref = (reference_content or "").strip()
    if not effective_ref and conv_info.get("intent") == "TRANSFORM" and history:
        _, last_a = extract_last_turns(history)
        effective_ref = (last_a or "").strip()

    if effective_ref and (
        str(response_mode or "").lower() in ("email", "table", "markdown_table", "executive", "summary", "brief", "comparison")
        or conv_info.get("intent") == "TRANSFORM"
    ):
        tx = prepare_transform_context(
            clean_query=clean_query,
            reference_content=effective_ref,
            reference_sources=reference_sources,
            history=history,
            response_mode=response_mode,
            is_fast_tier=is_fast_tier,
            db_path=db_path,
        )
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": target_model,
                    "messages": tx["messages"],
                    "stream": False,
                    "think": False,
                    "keep_alive": "24h",
                    "options": get_inference_options(model_tier, target_model),
                },
            )
            response.raise_for_status()
            answer_text = sanitize_response_text(_extract_chat_response_text(response.json()))

        inc_chunks = tx["included_chunks"]
        citation_analysis = validate_citations(answer_text, inc_chunks) if inc_chunks else {"validated_citations": [], "unverified_citations": [], "has_valid_citations": False}
        grounding_analysis = evaluate_answer_grounding(answer_text, inc_chunks) if inc_chunks else dict(EMPTY_GROUNDING)
        return {
            "answer": answer_text or INSUFFICIENT_CONTEXT_MESSAGE,
            "query": clean_query,
            "normalized_query": norm_info["normalized_query"],
            "classification": classification["classification"],
            "detected_domain": classification["domain_slug"],
            "format_intent": tx["intent_info"]["intent"],
            "sources": tx["sources"],
            "citations": citation_analysis["validated_citations"],
            "unverified_citations": citation_analysis["unverified_citations"],
            "has_valid_citations": citation_analysis["has_valid_citations"],
            "grounding": grounding_analysis,
            "retrieved_chunks": inc_chunks,
            "session_summary": None,
            "model": target_model,
            "retrieval_status": "success",
        }

    effective_search_query = conv_info["rewritten_search_query"]
    effective_top_k = min(top_k, 3) if is_fast_tier else top_k
    if conv_info["is_followup"]:
        effective_top_k = max(effective_top_k, conv_info["recommended_top_k"])

    # Step 2: Semantic retrieval restricted to authorized documents
    retrieved_chunks = retrieve_relevant_chunks(
        query=effective_search_query,
        top_k=effective_top_k,
        min_score=min_score,
        allowed_document_ids=allowed_document_ids,
        domain_id=domain_id,
        domain_slug=strict_domain_slug,
        category_id=category_id,
        department_id=department_id,
        project_name=project_name,
        document_type=document_type,
        db_path=db_path,
        preferred_domain_slug=preferred_domain_slug,
    )

    # Step 3: Insufficient Context & General Question Handling
    if not retrieved_chunks or _has_weak_rag_match_only(classification, retrieved_chunks, has_explicit_domain):
        if _has_weak_rag_match_only(classification, retrieved_chunks, has_explicit_domain):
            retrieved_chunks = []
        # If user explicitly requested a domain scope, produce an honest insufficient-context response.
        # NEVER silently fall back to all domains!
        if has_explicit_domain:
            scope_name = effective_domain_slug or (f"Domain #{domain_id}" if domain_id else "the selected scope")
            return {
                "question": clean_query,
                "answer": (
                    f"The available company documents in the selected scope ({scope_name}) do not contain "
                    f"enough verified information in the knowledge base to answer this question with complete certainty."
                ),
                "sources": [],
                "retrieval_status": "insufficient_context",
                "detected_domain": scope_name,
                "classification": classification["classification"],
                "response_mode": response_mode or "auto",
                "grounding": dict(EMPTY_GROUNDING),
            }
        is_general = classification["classification"] in (CLASS_GENERAL_KNOWLEDGE, CLASS_GENERAL_PROFESSIONAL, "AMBIGUOUS")
        if is_general:
            # Answer general professional or normal conversational question via ChatML
            try:
                gen_messages = build_chat_messages(
                    system_prompt=build_conversational_system_prompt(db_path=db_path),
                    user_content=clean_query,
                    history=history,
                    max_turns=4,
                    max_turn_chars=1400,
                )
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(
                        f"{OLLAMA_URL}/api/chat",
                        json={
                            "model": target_model,
                            "messages": gen_messages,
                            "stream": False,
                            "think": False,
                            "keep_alive": "24h",
                            "options": {
                                "num_ctx": 2048,
                                "num_predict": 384,
                                "temperature": 0.25,
                                "num_thread": 8,
                            }
                        }
                    )
                    resp.raise_for_status()
                    answer_text = sanitize_response_text(_extract_chat_response_text(resp.json()))
                return {
                    "answer": answer_text,
                    "query": clean_query,
                    "sources": [],
                    "retrieved_chunks": [],
                    "classification": classification["classification"],
                    "model": target_model,
                    "retrieval_status": "general_knowledge"
                }
            except Exception:
                pass

        return {
            "answer": INSUFFICIENT_CONTEXT_MESSAGE,
            "query": clean_query,
            "sources": [],
            "retrieved_chunks": [],
            "classification": classification["classification"],
            "model": target_model,
            "retrieval_status": "insufficient_context"
        }

    # Step 4: Context Construction & Intent Detection
    memory_info = (
        prepare_rolling_history(history, window_size=2, max_history_chars=700)
        if is_fast_tier
        else prepare_rolling_history(history)
    )
    context_str, included_chunks = build_rag_context(retrieved_chunks, is_fast=is_fast_tier)
    include_prop = bool(response_mode and "proposal" in str(response_mode).lower())
    include_eml = bool(response_mode and ("email" in str(response_mode).lower() or "transmittal" in str(response_mode).lower()))
    system_prompt = build_system_prompt(
        db_path=db_path,
        compact=is_fast_tier,
        include_proposals=include_prop,
        include_emails=include_eml
    )
    intent_info = detect_response_intent(clean_query, history=history, override_mode=response_mode)

    guidance_parts = []
    if conv_info.get("prompt_guidance"):
        guidance_parts.append(conv_info["prompt_guidance"])
    if intent_info.get("format_guidance"):
        guidance_parts.append(intent_info["format_guidance"])
    combined_guidance = "\n\n".join(guidance_parts) if guidance_parts else None

    chat_messages = _build_rag_chat_messages(
        clean_query,
        context_str,
        system_prompt,
        history=history,
        conversational_guidance=combined_guidance,
        is_fast=is_fast_tier,
    )

    sources = [
        {
            "filename": c.get("filename"),
            "chunk_index": c.get("chunk_index"),
            "similarity": c.get("similarity"),
            "document_title": c.get("document_title"),
            "domain_slug": c.get("domain_slug"),
            "content": c.get("text", ""),
            "retrieval_method": c.get("retrieval_method")
        }
        for c in included_chunks
    ]

    # Step 5: Local LLM Inference
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": target_model,
                    "messages": chat_messages,
                    "stream": False,
                    "think": False,
                    "keep_alive": "24h",
                    "options": get_inference_options(model_tier, target_model)
                }
            )
            response.raise_for_status()
            result = response.json()
            answer_text = _extract_chat_response_text(result)
            answer_text = sanitize_response_text(answer_text)
            if answer_text and len(answer_text) > len(INSUFFICIENT_CONTEXT_MESSAGE) + 40:
                answer_text = answer_text.replace(INSUFFICIENT_CONTEXT_MESSAGE, "").strip()

        # Step 6: Citation Validation & Claim Evidence Grounding
        citation_analysis = validate_citations(answer_text, included_chunks)
        grounding_analysis = evaluate_answer_grounding(answer_text, included_chunks)

        return {
            "answer": answer_text or INSUFFICIENT_CONTEXT_MESSAGE,
            "query": clean_query,
            "normalized_query": norm_info["normalized_query"],
            "classification": classification["classification"],
            "detected_domain": classification["domain_slug"],
            "format_intent": intent_info["intent"],
            "sources": sources,
            "citations": citation_analysis["validated_citations"],
            "unverified_citations": citation_analysis["unverified_citations"],
            "has_valid_citations": citation_analysis["has_valid_citations"],
            "grounding": grounding_analysis,
            "retrieved_chunks": included_chunks,
            "session_summary": memory_info.get("summary_str") or None,
            "model": target_model,
            "retrieval_status": "success"
        }

    except Exception as exc:
        logger.error(f"RAG generation failed: {exc}")
        raise RuntimeError(f"RAG inference error: {exc}") from exc


async def answer_query_async(
    query: str,
    history: Optional[List[Dict[str, str]]] = None,
    top_k: int = 5,
    min_score: float = 0.25,
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    domain_slug: Optional[str] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    db_path: Optional[Path] = None,
    timeout: float = 300.0,
    response_mode: Optional[str] = None,
    model_tier: Optional[str] = None,
    reference_content: Optional[str] = None,
    reference_sources: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Asynchronous end-to-end RAG pipeline for FastAPI endpoints.
    """
    target_model = resolve_model(model_tier)

    if not query or not query.strip():
        return {
            "answer": "Query cannot be empty.",
            "sources": [],
            "retrieved_chunks": [],
            "model": target_model,
            "retrieval_status": "empty_query"
        }

    clean_query = query.strip()

    # Step 1: Query Understanding & Normalization
    classification = classify_query(clean_query)
    norm_info = normalize_query(clean_query)
    
    # Enforce strict domain scope filtering: do not silently restrict unconstrained searches
    has_explicit_domain = (domain_id is not None) or bool(domain_slug and domain_slug.strip())
    effective_domain_slug = domain_slug.strip().lower() if (domain_slug and domain_slug.strip()) else None

    # Conversational shortcut ONLY for pure canned greetings/identity/gratitude/farewell
    if (
        classification.get("classification") == "CONVERSATIONAL"
        and not classification.get("use_llm")
        and not has_explicit_domain
    ):
        conv_text = handle_conversational_response(classification, clean_query)
        return {
            "answer": conv_text,
            "query": clean_query,
            "sources": [],
            "retrieved_chunks": [],
            "classification": classification["classification"],
            "model": target_model,
            "retrieval_status": "conversational",
            "grounding": dict(EMPTY_GROUNDING),
        }

    # Conversational intent & multi-turn resolution
    conv_info = analyze_conversational_intent(
        query=norm_info["rewritten_query"],
        history=history,
        detected_domain=effective_domain_slug or classification.get("domain_slug")
    )
    strict_domain_slug, preferred_domain_slug = _resolve_retrieval_scope(
        has_explicit_domain=has_explicit_domain,
        explicit_domain_slug=effective_domain_slug,
        classification=classification,
        conv_info=conv_info,
        history=history,
    )

    is_fast_tier = ("fast" in str(model_tier).lower() or "1.7b" in str(target_model).lower())

    # Direct conversational / meta-AI / non-retrieval continuous-build turn via ChatML /api/chat
    if _should_use_direct_chat(classification, conv_info, has_explicit_domain, response_mode, reference_content):
        chat_cfg = _prepare_direct_chat_payload(
            clean_query=clean_query,
            conv_info=conv_info,
            history=history,
            model_tier=model_tier,
            target_model=target_model,
            db_path=db_path,
        )
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": target_model,
                    "messages": chat_cfg["messages"],
                    "stream": False,
                    "think": False,
                    "keep_alive": "24h",
                    "options": chat_cfg["options"],
                },
            )
            response.raise_for_status()
            answer_text = sanitize_response_text(_extract_chat_response_text(response.json()))
        return {
            "answer": answer_text or handle_conversational_response(classification, clean_query),
            "query": clean_query,
            "normalized_query": norm_info["normalized_query"],
            "classification": classification["classification"],
            "detected_domain": None,
            "format_intent": chat_cfg["format_intent"],
            "sources": [],
            "citations": [],
            "unverified_citations": [],
            "has_valid_citations": False,
            "grounding": dict(EMPTY_GROUNDING),
            "retrieved_chunks": [],
            "session_summary": None,
            "model": target_model,
            "retrieval_status": chat_cfg["retrieval_status"],
        }

    # Direct message transformation path (Draft Email, Table, Summary quick actions or manual "above answer" transform)
    effective_ref = (reference_content or "").strip()
    if not effective_ref and conv_info.get("intent") == "TRANSFORM" and history:
        _, last_a = extract_last_turns(history)
        effective_ref = (last_a or "").strip()

    if effective_ref and (
        str(response_mode or "").lower() in ("email", "table", "markdown_table", "executive", "summary", "brief", "comparison")
        or conv_info.get("intent") == "TRANSFORM"
    ):
        tx = prepare_transform_context(
            clean_query=clean_query,
            reference_content=effective_ref,
            reference_sources=reference_sources,
            history=history,
            response_mode=response_mode,
            is_fast_tier=is_fast_tier,
            db_path=db_path,
        )
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": target_model,
                    "messages": tx["messages"],
                    "stream": False,
                    "think": False,
                    "keep_alive": "24h",
                    "options": get_inference_options(model_tier, target_model),
                },
            )
            response.raise_for_status()
            answer_text = sanitize_response_text(_extract_chat_response_text(response.json()))

        inc_chunks = tx["included_chunks"]
        citation_analysis = validate_citations(answer_text, inc_chunks) if inc_chunks else {"validated_citations": [], "unverified_citations": [], "has_valid_citations": False}
        grounding_analysis = evaluate_answer_grounding(answer_text, inc_chunks) if inc_chunks else dict(EMPTY_GROUNDING)
        return {
            "answer": answer_text or INSUFFICIENT_CONTEXT_MESSAGE,
            "query": clean_query,
            "normalized_query": norm_info["normalized_query"],
            "classification": classification["classification"],
            "detected_domain": classification["domain_slug"],
            "format_intent": tx["intent_info"]["intent"],
            "sources": tx["sources"],
            "citations": citation_analysis["validated_citations"],
            "unverified_citations": citation_analysis["unverified_citations"],
            "has_valid_citations": citation_analysis["has_valid_citations"],
            "grounding": grounding_analysis,
            "retrieved_chunks": inc_chunks,
            "session_summary": None,
            "model": target_model,
            "retrieval_status": "success",
        }

    effective_search_query = conv_info["rewritten_search_query"]
    effective_top_k = min(top_k, 3) if is_fast_tier else top_k
    if conv_info["is_followup"]:
        effective_top_k = max(effective_top_k, conv_info["recommended_top_k"])

    # Step 2: Semantic retrieval restricted to authorized documents
    retrieved_chunks = await asyncio.to_thread(
        retrieve_relevant_chunks,
        query=effective_search_query,
        top_k=effective_top_k,
        min_score=min_score,
        allowed_document_ids=allowed_document_ids,
        domain_id=domain_id,
        domain_slug=strict_domain_slug,
        category_id=category_id,
        department_id=department_id,
        project_name=project_name,
        document_type=document_type,
        db_path=db_path,
        preferred_domain_slug=preferred_domain_slug,
    )

    # Step 3: Insufficient Context & General Question Handling
    if not retrieved_chunks or _has_weak_rag_match_only(classification, retrieved_chunks, has_explicit_domain):
        if _has_weak_rag_match_only(classification, retrieved_chunks, has_explicit_domain):
            retrieved_chunks = []
        # If user explicitly requested a domain scope, produce an honest insufficient-context response.
        # NEVER silently fall back to all domains!
        if has_explicit_domain:
            scope_name = effective_domain_slug or (f"Domain #{domain_id}" if domain_id else "the selected scope")
            return {
                "question": clean_query,
                "answer": (
                    f"The available company documents in the selected scope ({scope_name}) do not contain "
                    f"enough verified information in the knowledge base to answer this question with complete certainty."
                ),
                "sources": [],
                "retrieval_status": "insufficient_context",
                "detected_domain": scope_name,
                "classification": classification["classification"],
                "response_mode": response_mode or "auto",
                "grounding": dict(EMPTY_GROUNDING),
            }
        is_general = classification["classification"] in (CLASS_GENERAL_KNOWLEDGE, CLASS_GENERAL_PROFESSIONAL, "AMBIGUOUS")
        if is_general:
            try:
                gen_messages = build_chat_messages(
                    system_prompt=build_conversational_system_prompt(db_path=db_path),
                    user_content=clean_query,
                    history=history,
                    max_turns=4,
                    max_turn_chars=1400,
                )
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(
                        f"{OLLAMA_URL}/api/chat",
                        json={
                            "model": target_model,
                            "messages": gen_messages,
                            "stream": False,
                            "think": False,
                            "keep_alive": "24h",
                            "options": {
                                "num_ctx": 2048,
                                "num_predict": 384,
                                "temperature": 0.25,
                                "num_thread": 8,
                            }
                        }
                    )
                    resp.raise_for_status()
                    answer_text = sanitize_response_text(_extract_chat_response_text(resp.json()))
                return {
                    "answer": answer_text,
                    "query": clean_query,
                    "sources": [],
                    "retrieved_chunks": [],
                    "classification": classification["classification"],
                    "model": target_model,
                    "retrieval_status": "general_knowledge"
                }
            except Exception:
                pass

        return {
            "answer": INSUFFICIENT_CONTEXT_MESSAGE,
            "query": clean_query,
            "sources": [],
            "retrieved_chunks": [],
            "classification": classification["classification"],
            "model": target_model,
            "retrieval_status": "insufficient_context"
        }

    # Step 4: Context Construction & Intent Detection
    memory_info = (
        prepare_rolling_history(history, window_size=2, max_history_chars=700)
        if is_fast_tier
        else prepare_rolling_history(history)
    )
    context_str, included_chunks = build_rag_context(retrieved_chunks, is_fast=is_fast_tier)
    include_prop = bool(response_mode and "proposal" in str(response_mode).lower())
    include_eml = bool(response_mode and ("email" in str(response_mode).lower() or "transmittal" in str(response_mode).lower()))
    system_prompt = build_system_prompt(
        db_path=db_path,
        compact=is_fast_tier,
        include_proposals=include_prop,
        include_emails=include_eml
    )
    intent_info = detect_response_intent(clean_query, history=history, override_mode=response_mode)

    guidance_parts = []
    if conv_info.get("prompt_guidance"):
        guidance_parts.append(conv_info["prompt_guidance"])
    if intent_info.get("format_guidance"):
        guidance_parts.append(intent_info["format_guidance"])
    combined_guidance = "\n\n".join(guidance_parts) if guidance_parts else None

    chat_messages = _build_rag_chat_messages(
        clean_query,
        context_str,
        system_prompt,
        history=history,
        conversational_guidance=combined_guidance,
        is_fast=is_fast_tier,
    )

    sources = [
        {
            "filename": c.get("filename"),
            "chunk_index": c.get("chunk_index"),
            "similarity": c.get("similarity"),
            "document_title": c.get("document_title"),
            "domain_slug": c.get("domain_slug"),
            "content": c.get("text", ""),
            "retrieval_method": c.get("retrieval_method")
        }
        for c in included_chunks
    ]

    # Step 5: Local LLM Inference via async httpx
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": target_model,
                    "messages": chat_messages,
                    "stream": False,
                    "think": False,
                    "keep_alive": "24h",
                    "options": get_inference_options(model_tier, target_model)
                }
            )
            response.raise_for_status()
            result = response.json()
            answer_text = _extract_chat_response_text(result)
            answer_text = sanitize_response_text(answer_text)
            if answer_text and len(answer_text) > len(INSUFFICIENT_CONTEXT_MESSAGE) + 40:
                answer_text = answer_text.replace(INSUFFICIENT_CONTEXT_MESSAGE, "").strip()

        # Step 6: Citation Validation & Claim Evidence Grounding
        citation_analysis = validate_citations(answer_text, included_chunks)
        grounding_analysis = evaluate_answer_grounding(answer_text, included_chunks)

        return {
            "answer": answer_text or INSUFFICIENT_CONTEXT_MESSAGE,
            "query": clean_query,
            "normalized_query": norm_info["normalized_query"],
            "classification": classification["classification"],
            "detected_domain": classification["domain_slug"],
            "format_intent": intent_info["intent"],
            "sources": sources,
            "citations": citation_analysis["validated_citations"],
            "unverified_citations": citation_analysis["unverified_citations"],
            "has_valid_citations": citation_analysis["has_valid_citations"],
            "grounding": grounding_analysis,
            "retrieved_chunks": included_chunks,
            "session_summary": memory_info.get("summary_str") or None,
            "model": target_model,
            "retrieval_status": "success"
        }

    except Exception as exc:
        logger.error(f"RAG async generation failed: {exc}")
        raise RuntimeError(f"RAG inference error: {exc}") from exc


async def answer_query_stream_async(
    query: str,
    history: Optional[List[Dict[str, str]]] = None,
    top_k: int = 5,
    min_score: float = 0.25,
    allowed_document_ids: Optional[List[int]] = None,
    domain_id: Optional[int] = None,
    domain_slug: Optional[str] = None,
    category_id: Optional[int] = None,
    department_id: Optional[int] = None,
    project_name: Optional[str] = None,
    document_type: Optional[str] = None,
    db_path: Optional[Path] = None,
    timeout: float = 300.0,
    response_mode: Optional[str] = None,
    model_tier: Optional[str] = None,
    reference_content: Optional[str] = None,
    reference_sources: Optional[List[Dict[str, Any]]] = None,
):
    """
    Streaming generator for RAG query.
    Yields Server-Sent Event (SSE) strings:
    - event: metadata -> initial sources, status, domain, model
    - event: delta -> live token chunks
    - event: done -> validation citations and final completion
    """
    target_model = resolve_model(model_tier)
    resolved_tier = "deep" if ("2.5" in target_model or "3b" in target_model) else "fast"

    if not query or not query.strip():
        yield f"event: metadata\ndata: {json.dumps({'retrieval_status': 'empty_query', 'sources': [], 'model': target_model, 'model_tier': resolved_tier})}\n\n"
        yield f"event: delta\ndata: {json.dumps({'text': 'Query cannot be empty.'})}\n\n"
        yield f"event: done\ndata: {json.dumps({'status': 'done'})}\n\n"
        return

    clean_query = query.strip()

    # Step 1: Query Understanding & Normalization
    classification = classify_query(clean_query)
    norm_info = normalize_query(clean_query)
    
    # Enforce strict domain scope filtering: do not silently restrict unconstrained searches
    has_explicit_domain = (domain_id is not None) or bool(domain_slug and domain_slug.strip())
    effective_domain_slug = domain_slug.strip().lower() if (domain_slug and domain_slug.strip()) else None

    # Conversational shortcut ONLY for pure canned greetings/identity/gratitude/farewell in streaming
    if (
        classification.get("classification") == "CONVERSATIONAL"
        and not classification.get("use_llm")
        and not has_explicit_domain
    ):
        conv_text = handle_conversational_response(classification, clean_query)
        yield f"event: metadata\ndata: {json.dumps({'sources': [], 'retrieval_status': 'conversational', 'classification': classification['classification'], 'model': target_model, 'model_tier': resolved_tier})}\n\n"
        words = conv_text.split(" ")
        for i, word in enumerate(words):
            chunk = word if i == len(words) - 1 else word + " "
            yield f"event: delta\ndata: {json.dumps({'text': chunk})}\n\n"
        yield f"event: done\ndata: {json.dumps({'status': 'done', 'retrieval_status': 'conversational', 'grounding': dict(EMPTY_GROUNDING)})}\n\n"
        return

    # Conversational intent & multi-turn resolution
    conv_info = analyze_conversational_intent(
        query=norm_info["rewritten_query"],
        history=history,
        detected_domain=effective_domain_slug or classification.get("domain_slug")
    )
    strict_domain_slug, preferred_domain_slug = _resolve_retrieval_scope(
        has_explicit_domain=has_explicit_domain,
        explicit_domain_slug=effective_domain_slug,
        classification=classification,
        conv_info=conv_info,
        history=history,
    )

    is_fast_tier = ("fast" in str(model_tier).lower() or "1.7b" in str(target_model).lower())

    # Direct conversational / meta-AI / non-retrieval continuous-build turn via streaming ChatML /api/chat
    if _should_use_direct_chat(classification, conv_info, has_explicit_domain, response_mode, reference_content):
        chat_cfg = _prepare_direct_chat_payload(
            clean_query=clean_query,
            conv_info=conv_info,
            history=history,
            model_tier=model_tier,
            target_model=target_model,
            db_path=db_path,
        )
        yield f"event: metadata\ndata: {json.dumps({'sources': [], 'retrieval_status': chat_cfg['retrieval_status'], 'classification': classification['classification'], 'format_intent': chat_cfg['format_intent'], 'model': target_model, 'model_tier': resolved_tier})}\n\n"
        full_chat_text: List[str] = []
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    f"{OLLAMA_URL}/api/chat",
                    json={
                        "model": target_model,
                        "messages": chat_cfg["messages"],
                        "stream": True,
                        "think": False,
                        "keep_alive": "24h",
                        "options": chat_cfg["options"],
                    },
                ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            parsed = json.loads(line)
                            tok = parsed.get("message", {}).get("content", "") or parsed.get("response", "")
                            if tok:
                                full_chat_text.append(tok)
                                yield f"event: delta\ndata: {json.dumps({'text': tok})}\n\n"
                        except Exception:
                            pass
            final_chat = sanitize_response_text("".join(full_chat_text).strip())
            yield f"event: done\ndata: {json.dumps({'status': 'done', 'final_text': final_chat, 'retrieval_status': chat_cfg['retrieval_status'], 'grounding': dict(EMPTY_GROUNDING)})}\n\n"
        except Exception as exc:
            logger.error(f"Conversational streaming failed: {exc}")
            yield f"event: error\ndata: {json.dumps({'error': str(exc)})}\n\n"
        return

    # Direct message transformation path (Draft Email, Table, Summary quick actions or manual "above answer" transform)
    effective_ref = (reference_content or "").strip()
    if not effective_ref and conv_info.get("intent") == "TRANSFORM" and history:
        _, last_a = extract_last_turns(history)
        effective_ref = (last_a or "").strip()

    is_transform_mode = bool(
        effective_ref
        and (
            str(response_mode or "").lower()
            in ("email", "table", "markdown_table", "executive", "summary", "brief", "comparison")
            or conv_info.get("intent") == "TRANSFORM"
        )
    )

    if is_transform_mode:
        tx = prepare_transform_context(
            clean_query=clean_query,
            reference_content=effective_ref,
            reference_sources=reference_sources,
            history=history,
            response_mode=response_mode,
            is_fast_tier=is_fast_tier,
            db_path=db_path,
        )
        chat_messages = tx["messages"]
        included_chunks = tx["included_chunks"]
        sources = tx["sources"]
        intent_info = tx["intent_info"]
        session_summary = None
    else:
        effective_search_query = conv_info["rewritten_search_query"]
        effective_top_k = min(top_k, 3) if is_fast_tier else min(top_k, 4)
        if conv_info["is_followup"]:
            effective_top_k = max(effective_top_k, conv_info["recommended_top_k"])

        # Step 2: Semantic retrieval
        retrieved_chunks = await asyncio.to_thread(
            retrieve_relevant_chunks,
            query=effective_search_query,
            top_k=effective_top_k,
            min_score=min_score,
            allowed_document_ids=allowed_document_ids,
            domain_id=domain_id,
            domain_slug=strict_domain_slug,
            category_id=category_id,
            department_id=department_id,
            project_name=project_name,
            document_type=document_type,
            db_path=db_path,
            preferred_domain_slug=preferred_domain_slug,
        )

        # Step 3: Handle Insufficient Context & General Knowledge
        if not retrieved_chunks or _has_weak_rag_match_only(classification, retrieved_chunks, has_explicit_domain):
            if _has_weak_rag_match_only(classification, retrieved_chunks, has_explicit_domain):
                retrieved_chunks = []
            if has_explicit_domain:
                scope_name = effective_domain_slug or (f"Domain #{domain_id}" if domain_id else "the selected scope")
                scope_msg = (
                    f"The available company documents in the selected scope ({scope_name}) do not contain "
                    f"enough verified information in the knowledge base to answer this question with complete certainty."
                )
                yield f"event: metadata\ndata: {json.dumps({'retrieval_status': 'insufficient_context', 'sources': [], 'detected_domain': scope_name, 'classification': classification['classification'], 'model': target_model, 'model_tier': resolved_tier})}\n\n"
                yield f"event: delta\ndata: {json.dumps({'text': scope_msg})}\n\n"
                yield f"event: done\ndata: {json.dumps({'status': 'done', 'retrieval_status': 'insufficient_context', 'grounding': dict(EMPTY_GROUNDING)})}\n\n"
                return
            is_general = classification["classification"] in (CLASS_GENERAL_KNOWLEDGE, CLASS_GENERAL_PROFESSIONAL, "AMBIGUOUS")
            if is_general:
                gen_messages = build_chat_messages(
                    system_prompt=build_conversational_system_prompt(db_path=db_path),
                    user_content=clean_query,
                    history=history,
                    max_turns=4,
                    max_turn_chars=1400,
                )
                yield f"event: metadata\ndata: {json.dumps({'sources': [], 'retrieval_status': 'general_knowledge', 'classification': classification['classification'], 'model': target_model, 'model_tier': resolved_tier})}\n\n"
                try:
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        async with client.stream(
                            "POST",
                            f"{OLLAMA_URL}/api/chat",
                            json={
                                "model": target_model,
                                "messages": gen_messages,
                                "stream": True,
                                "think": False,
                                "keep_alive": "24h",
                                "options": get_inference_options(model_tier, target_model)
                            }
                        ) as resp:
                            resp.raise_for_status()
                            async for line in resp.aiter_lines():
                                if not line:
                                    continue
                                try:
                                    parsed = json.loads(line)
                                    tok = parsed.get("message", {}).get("content", "") or parsed.get("response", "")
                                    if tok:
                                        yield f"event: delta\ndata: {json.dumps({'text': tok})}\n\n"
                                except Exception:
                                    pass
                except Exception as e:
                    logger.error(f"General streaming error: {e}")
                yield f"event: done\ndata: {json.dumps({'status': 'done', 'grounding': dict(EMPTY_GROUNDING)})}\n\n"
                return

            yield f"event: metadata\ndata: {json.dumps({'sources': [], 'retrieval_status': 'insufficient_context', 'classification': classification['classification'], 'model': target_model, 'model_tier': resolved_tier})}\n\n"
            yield f"event: delta\ndata: {json.dumps({'text': INSUFFICIENT_CONTEXT_MESSAGE})}\n\n"
            yield f"event: done\ndata: {json.dumps({'status': 'done'})}\n\n"
            return

        # Step 4: Context Construction & Intent Detection
        memory_info = (
            prepare_rolling_history(history, window_size=2, max_history_chars=700)
            if is_fast_tier
            else prepare_rolling_history(history)
        )
        context_str, included_chunks = build_rag_context(retrieved_chunks, is_fast=is_fast_tier)
        include_prop = bool(response_mode and "proposal" in str(response_mode).lower())
        include_eml = bool(response_mode and ("email" in str(response_mode).lower() or "transmittal" in str(response_mode).lower()))
        system_prompt = build_system_prompt(
            db_path=db_path,
            compact=is_fast_tier,
            include_proposals=include_prop,
            include_emails=include_eml
        )
        intent_info = detect_response_intent(clean_query, history=history, override_mode=response_mode)

        guidance_parts = []
        if conv_info.get("prompt_guidance"):
            guidance_parts.append(conv_info["prompt_guidance"])
        if intent_info.get("format_guidance"):
            guidance_parts.append(intent_info["format_guidance"])
        combined_guidance = "\n\n".join(guidance_parts) if guidance_parts else None

        chat_messages = _build_rag_chat_messages(
            clean_query,
            context_str,
            system_prompt,
            history=history,
            conversational_guidance=combined_guidance,
            is_fast=is_fast_tier,
        )

        sources = [
            {
                "filename": c.get("filename"),
                "chunk_index": c.get("chunk_index"),
                "similarity": c.get("similarity"),
                "document_title": c.get("document_title"),
                "domain_slug": c.get("domain_slug"),
                "content": c.get("text", ""),
                "retrieval_method": c.get("retrieval_method")
            }
            for c in included_chunks
        ]
        session_summary = memory_info.get("summary_str") or None

    metadata_payload = {
        "sources": sources,
        "classification": classification["classification"],
        "detected_domain": classification["domain_slug"],
        "format_intent": intent_info["intent"],
        "retrieval_status": "success",
        "model": target_model,
        "model_tier": resolved_tier,
        "session_summary": session_summary
    }
    yield f"event: metadata\ndata: {json.dumps(metadata_payload)}\n\n"

    # Step 5: Stream inference tokens from Ollama
    full_text = []
    try:
        ollama_endpoint = f"{OLLAMA_URL}/api/chat"
        ollama_payload = {
            "model": target_model,
            "messages": chat_messages,
            "stream": True,
            "think": False,
            "keep_alive": "24h",
            "options": get_inference_options(model_tier, target_model),
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                ollama_endpoint,
                json=ollama_payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        parsed = json.loads(line)
                        tok = parsed.get("message", {}).get("content", "") or parsed.get("response", "")
                        if tok:
                            full_text.append(tok)
                            yield f"event: delta\ndata: {json.dumps({'text': tok})}\n\n"
                    except Exception:
                        pass

        # Step 6: Validate citations, verify evidence grounding, and complete
        accumulated = "".join(full_text).strip()
        sanitized_final = sanitize_response_text(accumulated)
        if sanitized_final and len(sanitized_final) > len(INSUFFICIENT_CONTEXT_MESSAGE) + 40:
            sanitized_final = sanitized_final.replace(INSUFFICIENT_CONTEXT_MESSAGE, "").strip()
        citation_analysis = (
            validate_citations(sanitized_final, included_chunks)
            if included_chunks
            else {"validated_citations": [], "unverified_citations": [], "has_valid_citations": False}
        )
        grounding_analysis = (
            evaluate_answer_grounding(sanitized_final, included_chunks)
            if included_chunks
            else dict(EMPTY_GROUNDING)
        )
        done_payload = {
            "status": "done",
            "final_text": sanitized_final,
            "citations": citation_analysis["validated_citations"],
            "unverified_citations": citation_analysis["unverified_citations"],
            "has_valid_citations": citation_analysis["has_valid_citations"],
            "grounding": grounding_analysis
        }
        yield f"event: done\ndata: {json.dumps(done_payload)}\n\n"

    except Exception as exc:
        logger.error(f"RAG streaming generation failed: {exc}")
        yield f"event: error\ndata: {json.dumps({'error': str(exc)})}\n\n"
