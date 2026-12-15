"""Rolling Multi-Turn Conversation Memory and Session Context Summarizer.

Provides long-conversation persistence for Sankalit Intelligence:
1. Maintains recent conversational turns verbatim in an active working window.
2. Progressively condenses older dialogue into a compact, structured memory block.
3. Preserves established entities, user constraints, document citations, and facts across 10+ turns.
4. Prevents context window token exhaustion while maintaining deep multi-turn understanding.
"""

import re
from typing import Any, Dict, List, Optional, Set, Tuple


def extract_key_entities(text: str) -> Dict[str, Set[str]]:
    """
    Extract salient entities, document codes, numbers, and constraint terms from dialogue.
    """
    clean = text.strip()

    # Document codes and filenames
    doc_codes = set(re.findall(r'\b(?:SKL-[A-Z0-9_\-]+|[A-Za-z0-9_\-]+\.(?:pdf|docx|md|txt))\b', clean, re.IGNORECASE))

    # Specific policies, standards, or guidelines
    policy_matches = set(re.findall(r'\b(?:ISO-\d+|SOC\s*2|SEC-\d+|[A-Za-z0-9_\-]+(?:\s+policy|\s+guideline|\s+manual|\s+standard))\b', clean, re.IGNORECASE))

    # Time/metric numbers (e.g., 26 weeks, 5 days, 90 days, 64GB)
    metric_matches = set(re.findall(r'\b\d+\s*(?:weeks?|days?|months?|years?|hours?|gb|mb|percent|%)\b', clean, re.IGNORECASE))

    # User role or location directives (e.g., "for the Bangalore office", "as HR manager")
    role_loc_matches = set(re.findall(r'\b(?:Bangalore|Mumbai|Delhi|office|HR|management|client|engineer|director|manager)\b', clean, re.IGNORECASE))

    return {
        "documents": doc_codes,
        "policies": {p.strip() for p in policy_matches if len(p.strip()) > 3},
        "metrics": metric_matches,
        "contexts": role_loc_matches
    }


def summarize_older_turns(
    older_turns: List[Dict[str, str]],
    max_summary_chars: int = 600
) -> str:
    """
    Condense older conversation turns into a high-density, structured session memory block.
    Captures primary subjects discussed, established facts, user directives, and referenced documents.
    """
    if not older_turns:
        return ""

    topics_discussed: List[str] = []
    user_directives: List[str] = []
    documents_referenced: Set[str] = set()
    facts_established: List[str] = []

    for i in range(0, len(older_turns)):
        turn = older_turns[i]
        role = turn.get("role", "").lower()
        content = turn.get("content", "").strip()
        if not content:
            continue

        entities = extract_key_entities(content)
        documents_referenced.update(entities["documents"])

        if role == "user":
            # Extract core question intent
            cleaned_q = re.sub(
                r'^(?:can you|please|tell me|what is|whats|what are|explain|describe|how do i|do you know)\s+(?:the\s+)?',
                '',
                content,
                flags=re.IGNORECASE
            ).strip().rstrip('?.')

            # Check for user directive or constraint
            if any(k in content.lower() for k in ["keep in mind", "i am", "we are", "format as", "tone", "draft for", "writing for"]):
                directive_snip = content[:120].strip()
                if directive_snip not in user_directives:
                    user_directives.append(directive_snip)
            elif cleaned_q and len(cleaned_q) > 4:
                topic_snippet = cleaned_q[:80].strip()
                if topic_snippet not in topics_discussed:
                    topics_discussed.append(topic_snippet)

        elif role == "assistant":
            # Extract first sentence or core factual statement
            first_sentence = re.split(r'[.\n]', content)[0].strip()
            # Clean markdown formatting from sentence
            first_sentence = re.sub(r'^[#*>\-\s]+', '', first_sentence)
            if first_sentence and len(first_sentence) > 15 and not first_sentence.startswith("Error"):
                snip = first_sentence[:100].strip()
                if snip not in facts_established:
                    facts_established.append(snip)

    summary_lines: List[str] = []

    if topics_discussed:
        summary_lines.append(f"- Previously discussed subjects: {', '.join(topics_discussed[:3])}")

    if documents_referenced:
        summary_lines.append(f"- Referenced documentation: {', '.join(sorted(documents_referenced)[:4])}")

    if user_directives:
        summary_lines.append(f"- Active user preferences / directives: {'; '.join(user_directives[:2])}")

    if facts_established:
        summary_lines.append(f"- Established facts from earlier turns: {'; '.join(facts_established[:2])}")

    full_summary = "\n".join(summary_lines)
    if len(full_summary) > max_summary_chars:
        full_summary = full_summary[:max_summary_chars].rsplit("\n", 1)[0]

    return full_summary


def format_recent_turns(
    recent_turns: List[Dict[str, str]],
    max_chars: int = 1500
) -> str:
    """Format recent turns cleanly with role tags and character budget."""
    if not recent_turns:
        return ""

    formatted = []
    for turn in recent_turns:
        role = turn.get("role", "user").capitalize()
        content = turn.get("content", "").strip()
        if not content:
            continue
        # Truncate only very long assistant turns so continuous refinement retains context
        if len(content) > 1400:
            content = content[:1400] + "..."
        formatted.append(f"{role}: {content}")

    joined = "\n".join(formatted)
    if len(joined) > max_chars:
        joined = joined[-max_chars:]
    return joined


def prepare_rolling_history(
    history: Optional[List[Dict[str, str]]],
    window_size: int = 4,
    max_history_chars: int = 1500,
    max_summary_chars: int = 600
) -> Dict[str, Any]:
    """
    Split full conversation history into a verbatim recent window and a structured memory summary of older turns.

    Returns:
        {
            "has_memory": bool,
            "summary_str": str,
            "recent_history_str": str,
            "formatted_prompt_block": str,
            "total_turns": int,
            "older_turns_count": int
        }
    """
    if not history:
        return {
            "has_memory": False,
            "summary_str": "",
            "recent_history_str": "",
            "formatted_prompt_block": "",
            "total_turns": 0,
            "older_turns_count": 0
        }

    # Filter out empty or error messages
    clean_history = [
        t for t in history
        if t.get("content", "").strip() and not t.get("isError", False)
    ]

    total_turns = len(clean_history)

    if total_turns <= window_size:
        recent_str = format_recent_turns(clean_history, max_chars=max_history_chars)
        prompt_block = f"\n### RECENT CONVERSATION HISTORY:\n{recent_str}\n" if recent_str else ""
        return {
            "has_memory": False,
            "summary_str": "",
            "recent_history_str": recent_str,
            "formatted_prompt_block": prompt_block,
            "total_turns": total_turns,
            "older_turns_count": 0
        }

    # Split into older turns and recent window
    older_turns = clean_history[:-window_size]
    recent_turns = clean_history[-window_size:]

    summary_str = summarize_older_turns(older_turns, max_summary_chars=max_summary_chars)
    recent_str = format_recent_turns(recent_turns, max_chars=max_history_chars)

    prompt_parts = []
    if summary_str:
        prompt_parts.append(
            f"### CONVERSATION MEMORY & ESTABLISHED CONTEXT:\n{summary_str}\n"
        )
    if recent_str:
        prompt_parts.append(
            f"### RECENT CONVERSATION TURNS:\n{recent_str}\n"
        )

    formatted_block = "\n" + "\n".join(prompt_parts)

    return {
        "has_memory": bool(summary_str),
        "summary_str": summary_str,
        "recent_history_str": recent_str,
        "formatted_prompt_block": formatted_block,
        "total_turns": total_turns,
        "older_turns_count": len(older_turns)
    }


def reformulate_multi_turn_query(
    query: str,
    history: Optional[List[Dict[str, str]]] = None,
    summary_str: Optional[str] = None
) -> str:
    """
    Reformulate follow-up queries using both immediate previous turns and established session memory.
    Resolves pronouns ("it", "that", "the policy", "their guidelines") into search-optimized terms.
    """
    clean = query.strip()
    if not history:
        return clean

    lower = clean.lower()

    # Triggers indicating follow-up or anaphora
    anaphoric_words = {"it", "that", "this", "these", "those", "they", "them", "above", "mentioned", "earlier", "previous"}
    is_short = len(clean.split()) <= 7
    has_pronoun = any(w in lower.split() for w in anaphoric_words)
    followup_phrases = ["what about", "how about", "tell me more", "explain that", "any exceptions", "can it", "who approves", "how do i"]
    has_phrase = any(p in lower for p in followup_phrases)

    if not (is_short or has_pronoun or has_phrase):
        return clean

    # 1. Look for most recent user query
    prev_user_queries = [h.get("content", "").strip() for h in history if h.get("role") == "user" and h.get("content")]
    immediate_context = prev_user_queries[-1] if prev_user_queries else ""

    # Clean conversational filler from immediate previous query
    cleaned_immediate = re.sub(
        r'^(?:can you|please|tell me|what is|whats|what are|explain|describe)\s+(?:the\s+)?',
        '',
        immediate_context,
        flags=re.IGNORECASE
    ).strip()

    # 2. Extract key document or policy entity from summary if available
    entity_hint = ""
    if summary_str:
        doc_matches = re.findall(r'Referenced documentation:\s*([^\n]+)', summary_str)
        if doc_matches:
            entity_hint = doc_matches[0].split(',')[0].strip()

    combined_parts = []
    if cleaned_immediate:
        combined_parts.append(cleaned_immediate)
    if entity_hint and entity_hint not in cleaned_immediate:
        combined_parts.append(entity_hint)
    combined_parts.append(clean)

    return " ".join(combined_parts)
