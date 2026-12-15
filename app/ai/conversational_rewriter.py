"""Conversational query reformulation and multi-turn intent resolution for Sankalit Intelligence.
Enables seamless follow-up questions, negative-constraint exclusions ("other than X, what else?"),
completeness checks ("did you tell me all details?"), elaboration requests ("tell me more"),
and conversational domain inheritance.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

# Follow-up intent categories
INTENT_STANDALONE = "STANDALONE"
INTENT_COMPLETENESS = "COMPLETENESS"
INTENT_ELABORATION = "ELABORATION"
INTENT_SPECIFIC_FOLLOWUP = "SPECIFIC_FOLLOWUP"
INTENT_EXCLUSION = "EXCLUSION"
INTENT_TRANSFORM = "TRANSFORM"
INTENT_BUILD_ON = "BUILD_ON"
INTENT_META_CHAT = "META_CHAT"

# Patterns indicating continuous response building / iterative refinement on the previous answer
BUILD_ON_PATTERNS = [
    r"^(?:continue|keep going|go on|carry on|finish(?: that| this| it)?|complete(?: that| this| it)?|next)[!.\s]*$",
    r"\b(?:make|keep)\s+(?:it|that|this|your answer|the response)\s+(?:more\s+)?(?:short|shorter|brief|concise|longer|simple|simpler|easier|clear|clearer|formal|casual|friendly|polite|detailed)\b",
    r"\b(?:in\s+simple(?:r)?\s+words|layman(?:'s)?\s+terms|eli5|tone\s+down|more\s+conversational|talk\s+normally)\b",
    r"\b(?:build\s+on|expand\s+on|elaborate\s+on)\s+(?:this|that|it|above|your\s+answer)\b",
    r"\b(?:add|include|append)\s+(?:more|a\s+section|examples?|points?|bullets?|details?|summary|conclusion|steps?)\b",
    r"\b(?:rewrite|rephrase|rework|modify|update|adjust|tweak|polish|refine|simplify)\s+(?:this|that|it|the\s+above|the\s+answer|the\s+response)?\b",
    r"\b(?:convert|turn|put|format|structure|present)\s+(?:this|that|it|the\s+answer|the\s+response)?\s*(?:into|as|in)\s+(?:a\s+)?(?:bullet|bullets|bullet\s+points?|numbered\s+list|list|points|steps|table|email|summary|paragraph)\b",
    r"\b(?:no,?\s*(?:i\s+meant|not\s+that)|actually,?\s*(?:focus|talk|explain)|focus\s+(?:only\s+)?on|only\s+(?:explain|cover|include))\b",
]

# Patterns indicating conversational/meta-AI turns that should NOT trigger RAG document rewriting
META_CHAT_PATTERNS = [
    r"\b(?:are\s+you|r\s+u)\s+(?:\d+%?\s*)?(?:accurate|sure|certain|right|correct|real|human|a\s+bot|an\s+ai|guessing|hallucinating)\b",
    r"\bhow\s+(?:accurate|reliable|sure)\s+are\s+you\b",
    r"\b(?:do\s+you|can\s+you)\s+(?:make\s+mistakes|hallucinate|talk\s+normally|chat\s+normally|understand)\b",
    r"\b(?:why\s+did\s+you|you\s+just|you\s+keep)\s+(?:repeat|say\s+the\s+same|give\s+the\s+same|say\s+that)\b",
    r"\b(?:can\s+i|should\s+i)\s+trust\s+(?:you|your\s+answers?)\b",
]

# Patterns indicating the user wants to transform/reformat the previous answer (email, table, summary)
TRANSFORM_PATTERNS = [
    r"\b(?:the\s+)?(?:above|previous|last)\s+(?:\w+\s+)?(?:answer|response|details|message|explanation|summary|points|text)\b",
    r"\b(?:based on|from)\s+(?:the\s+above|that\s+answer|this\s+answer|your\s+response|this\s+response)\b",
    r"\b(?:put|convert|turn|restructure|format)\s+.*\binto\s+(?:a\s+)?(?:structured\s+)?(?:markdown\s+)?(?:table|email|summary|brief|bullets?)\b",
    r"\bsummariz(?:e|ing)\s+(?:the\s+)?(?:above|that|this)(?:\s+\w+)?\b",
    r"\bdraft\b.*\bemail\b.*\b(?:above|based on|this response)\b",
]

# Patterns indicating user is asking to EXCLUDE previously mentioned items and explore what else exists
EXCLUSION_PATTERNS = [
    r"\bother\s+(?:than|then)\s+(?:the\s+)?(?:above|these|those|services|disciplines|points|items|listed)\b",
    r"\bexcept\s+(?:the\s+)?(?:above|these|those|services|disciplines|points|items|that|this)\b",
    r"\bapart\s+from\s+(?:the\s+)?(?:above|these|those|services|disciplines|points|items|that|this)\b",
    r"\bbesides\s+(?:the\s+)?(?:above|these|those|services|disciplines|points|items|that|this)\b",
    r"\bexcluding\s+(?:the\s+)?(?:above|these|those|services|disciplines|points|items|that|this)\b",
    r"\bleaving\s+(?:out|aside)\b",
    r"\bnot\s+including\b",
    r"\bwhat\s+else\s+(?:did|does|do|can)\b",
    r"\bwhat\s+else\s+did\s+you\s+know\b",
    r"\bother\s+(?:than|then)\b",
    r"\bexcept\s+those\b",
    r"\banything\s+else\s+(?:besides|apart|other)\b",
]

# Patterns indicating user is asking if all details were covered / if anything was missed
COMPLETENESS_PATTERNS = [
    r"\bdid you (?:tell|told|give|gave|provide) me all\b",
    r"\ball (?:the )?(?:details|information|rules|points)\b",
    r"\bis that (?:all|everything)\b",
    r"\bis there (?:anything|any more|more) (?:else|left)\b",
    r"\bdid (?:i|we|you) miss (?:anything|any detail)\b",
    r"\bare there (?:any )?(?:more|other) (?:details|information|rules)\b",
    r"\btell me (?:all|everything|anything else)\b",
    r"\bwhat else\b",
    r"\banything else\b",
    r"\bany other details\b",
    r"\bhave you covered all\b",
    r"\bwas that all\b",
]

# Patterns indicating user is asking to expand on a specific point or clarify
ELABORATION_PATTERNS = [
    r"\btell me more\b",
    r"\belaborate\b",
    r"\bexplain (?:that|more|further)\b",
    r"\bexpand on\b",
    r"\bclarify\b",
    r"\bmore details? on\b",
    r"\bwhat does (?:that|this) mean\b",
    r"\bcan you explain\b",
    r"\bpoint (\d+)\b",
]

# General conversational pronouns or anaphoric phrases
ANAPHORIC_PATTERNS = [
    r"\bwhy is that\b",
    r"\bhow so\b",
    r"\bhow do i\b",
    r"\bwho approves\b",
    r"\bwhat about\b",
    r"\band what about\b",
    r"\bwho is responsible\b",
    r"\bwhen does this apply\b",
]

# Colloquial conversational shells to strip for search retrieval
COLLOQUIAL_PATTERNS = [
    r"^(?:what\s+i'm\s+tryna\s+ask\s+(?:is|about)|what\s+i\s+am\s+tryna\s+ask\s+(?:is|about)|what\s+i\s+wanna\s+know\s+(?:is|about))\s+",
    r"^(?:i'm\s+tryna\s+ask|i\s+am\s+tryna\s+ask|i'm\s+tryna\s+know|tryna\s+ask|tryna\s+know|tryna\s+find\s+out)\s+",
    r"^(?:i\s+wanna\s+know|wanna\s+know|i\s+want\s+to\s+know|wanna\s+ask|i\s+wanna\s+ask)\s+",
    r"^(?:tell\s+me\s+bout|talk\s+to\s+me\s+about|lemme\s+know\s+about|can\s+you\s+tell\s+me\s+about)\s+",
    r"^(?:what\s+actually\s+is|what\s+actually\s+are|what's\s+the\s+deal\s+with)\s+",
]

# Specialized engineering and corporate disciplines across Sankalit's full knowledge base
SANKALIT_EXPANDED_DISCIPLINES = [
    ("Acoustic Engineering", "Acoustics noise vibration control sound isolation auditorium broadcast acoustic design SKL-INT-MAN-003"),
    ("Architectural Lighting Design", "Architectural lighting facade daylight harvesting lighting control systems lux simulation"),
    ("Baggage Handling Systems", "Baggage Handling Systems BHS sortation conveyor in-line screening EDS check-in"),
    ("Airport Operational Database & Systems", "Airport Operational Database AODB FIDS BIDS Command Control Center CCC resource management"),
    ("Electronic Security & Access Control", "Electronic security access control systems ACS CCTV video surveillance perimeter intrusion detection"),
    ("Integrated Building Management Systems", "Building Management Systems BMS IBMS environmental energy automation controls HVAC monitoring"),
    ("Audiovisual & Conferencing Infrastructure", "Meeting room audiovisual AV digital signage boardrooms telepresence sound reinforcement"),
    ("Deliverable Governance & Proposals", "Commercial Proposal CPR-001 Technical Proposal PRP-001 Client Transmittal CCT-002 fee milestones"),
]


def extract_core_intent(text: str) -> str:
    """Strip colloquial prefixes to reveal the core semantic subject."""
    cleaned = text.strip()
    for pat in COLLOQUIAL_PATTERNS:
        cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned if cleaned else text.strip()


def extract_last_turns(history: Optional[List[Dict[str, str]]]) -> Tuple[Optional[str], Optional[str]]:
    """Extract the most recent user query and assistant response from history."""
    if not history:
        return None, None

    last_user = None
    last_assistant = None

    for turn in reversed(history):
        role = turn.get("role", "").lower()
        content = turn.get("content", "").strip()
        if not content:
            continue
        if role == "user" and last_user is None:
            last_user = content
        elif role == "assistant" and last_assistant is None:
            last_assistant = content
        if last_user and last_assistant:
            break

    return last_user, last_assistant


def extract_mentioned_items(assistant_text: str) -> List[str]:
    """Extract titles, numbered items, or bolded disciplines previously mentioned."""
    if not assistant_text:
        return []
    items: List[str] = []

    # 1. Numbered items: "1. Airport Systems: ..." or "1. **Airport Systems**"
    numbered_matches = re.findall(
        r"^\s*\d+\.\s*(?:\*\*)?([^:\n*]+)(?:\*\*)?(?::|\s*-\s*|\s*—\s*|$)",
        assistant_text,
        re.MULTILINE
    )
    for m in numbered_matches:
        clean_m = m.strip().strip("*").strip()
        if len(clean_m) >= 3 and len(clean_m) <= 60 and clean_m not in items:
            items.append(clean_m)

    # 2. Bulleted items: "- Airport Systems:" or "* Airport Systems:"
    bullet_matches = re.findall(
        r"^\s*[-*•]\s*(?:\*\*)?([^:\n*]+)(?:\*\*)?(?::|\s*-\s*|\s*—\s*|$)",
        assistant_text,
        re.MULTILINE
    )
    for m in bullet_matches:
        clean_m = m.strip().strip("*").strip()
        if len(clean_m) >= 3 and len(clean_m) <= 60 and clean_m not in items:
            items.append(clean_m)

    return items


def analyze_conversational_intent(
    query: str,
    history: Optional[List[Dict[str, str]]] = None,
    detected_domain: Optional[str] = None
) -> Dict[str, Any]:
    """
    Analyze if the query is a multi-turn follow-up.
    Returns structured analysis with intent type, rewritten search query,
    recommended top_k, and specialized LLM prompt instructions.
    """
    clean = query.strip()
    core_query = extract_core_intent(clean)
    lower = clean.lower()

    if not history:
        return {
            "is_followup": False,
            "intent": INTENT_STANDALONE,
            "rewritten_search_query": core_query,
            "recommended_top_k": 3,
            "prompt_guidance": "",
            "inherited_domain": detected_domain
        }

    last_user_query, last_assistant_response = extract_last_turns(history)

    # -1. Check for conversational / meta-AI questions addressing the assistant directly
    if any(re.search(pat, lower) for pat in META_CHAT_PATTERNS):
        return {
            "is_followup": False,
            "intent": INTENT_META_CHAT,
            "rewritten_search_query": clean,
            "recommended_top_k": 0,
            "prompt_guidance": "",
            "inherited_domain": None,
            "needs_new_retrieval": False,
        }

    # 0. Check for Reformat / Transform of previous response ("draft email based on above", "put in table", "summarize")
    is_transform = any(re.search(pat, lower) for pat in TRANSFORM_PATTERNS)
    if is_transform and (last_assistant_response or last_user_query):
        topic_query = last_user_query or clean
        guidance = (
            "\n[DIRECTIVE: The user wants to reformat or distill the previous explanation.\n"
            "Transform ONLY the verified facts from the previous explanation and reference context into the exact requested format.\n"
            "Do NOT introduce unrelated topics or invent facts.]\n"
        )
        return {
            "is_followup": True,
            "intent": INTENT_TRANSFORM,
            "rewritten_search_query": topic_query.strip(),
            "recommended_top_k": 4,
            "prompt_guidance": guidance,
            "inherited_domain": detected_domain,
            "needs_new_retrieval": False,
        }

    # 0.5 Check for Continuous Response Building / Iterative Refinement ("make it shorter", "continue", "simplify", "add examples")
    is_build_on = any(re.search(pat, lower) for pat in BUILD_ON_PATTERNS)
    if is_build_on and last_assistant_response:
        needs_new = bool(
            re.search(r"\b(?:add|include|also|focus\s+on|about|expand|elaborate|new|example)\b", lower)
            and not re.search(r"\b(?:make\s+it|shorter|brief|simplify|in\s+simple|continue|keep\s+going|rewrite|rephrase|bullets?|list|table|summary|tone)\b", lower)
        )
        guidance = (
            "\n[DIRECTIVE: Continuous response building — modify, extend, or refine your immediately preceding answer "
            "according to the user's exact request without repeating unchanged text verbatim.]\n"
        )
        return {
            "is_followup": True,
            "intent": INTENT_BUILD_ON,
            "rewritten_search_query": f"{last_user_query or ''} {clean}".strip(),
            "recommended_top_k": 3 if needs_new else 0,
            "prompt_guidance": guidance,
            "inherited_domain": detected_domain if needs_new else None,
            "needs_new_retrieval": needs_new,
        }

    # 1. Check for Negative-Constraint Exclusions ("other than above", "except those", "what else")
    is_exclusion = any(re.search(pat, lower) for pat in EXCLUSION_PATTERNS)
    if is_exclusion and (last_assistant_response or last_user_query):
        mentioned_items = extract_mentioned_items(last_assistant_response or "")
        
        # Build search query targeting disciplines NOT in the mentioned set
        search_terms = []
        for name, query_chunk in SANKALIT_EXPANDED_DISCIPLINES:
            norm_name = re.sub(r"[^a-zA-Z]", "", name.lower())
            already_mentioned = any(
                norm_name in re.sub(r"[^a-zA-Z]", "", m.lower()) or
                re.sub(r"[^a-zA-Z]", "", m.lower()) in norm_name
                for m in mentioned_items
            )
            if not already_mentioned:
                search_terms.append(query_chunk)

        if search_terms:
            rewritten_query = " ".join(search_terms[:4])
        else:
            rewritten_query = "Acoustics Architectural Lighting Baggage Handling BHS AODB Access Control CCTV IBMS BMS AV services disciplines"

        excluded_label = ", ".join(mentioned_items[:6]) if mentioned_items else "the previously mentioned services"
        guidance = (
            f"\n[DIRECTIVE: The user explicitly requested capabilities and services EXCLUDING what was already discussed.\n"
            f"1. STRICT EXCLUSION: Do NOT repeat, re-list, or mention any of the following previously covered areas: {excluded_label}.\n"
            f"2. Focus entirely on OTHER distinct engineering disciplines and solutions present in the reference context below "
            f"(such as Acoustic Engineering, Architectural Lighting Design, Baggage Handling Systems BHS, Electronic Security & Access Control, IBMS / BMS, or Transmittal Deliverables).\n"
            f"3. DEDUPLICATION: Ensure every listed item is completely unique. Never repeat the same service under different numbers.\n"
            f"4. SANKALIT VOICE: Speak directly, politely, and authoritatively as Sankalit Consultant. Never mention 'retrieved context' or 'provided documents'.]\n"
        )

        return {
            "is_followup": True,
            "intent": INTENT_EXCLUSION,
            "rewritten_search_query": rewritten_query.strip(),
            "recommended_top_k": 6,
            "prompt_guidance": guidance,
            "inherited_domain": None  # Do not inherit previous domain, allow broad discovery
        }

    # 2. Check for Completeness Check ("did you tell me all details?", "is that everything?")
    is_completeness = any(re.search(pat, lower) for pat in COMPLETENESS_PATTERNS)
    if is_completeness and (last_user_query or last_assistant_response):
        base_subject = last_user_query or ""
        cleaned_subject = re.sub(
            r"^(?:tell me|what is|whats|what are|explain|describe|give me)\s+(?:the\s+)?",
            "",
            base_subject,
            flags=re.IGNORECASE
        ).strip()

        rewritten = f"{cleaned_subject} {clean} full details rules exceptions policy"
        
        guidance = (
            "\n[DIRECTIVE: The user is asking whether all details from company standards were provided.\n"
            "Review the facts below against the recent conversation:\n"
            "1. If there are additional provisions, exceptions, or rules not yet covered, explain them clearly in clean flowing prose.\n"
            "2. If all major provisions have already been accurately explained, confirm that key details have been covered and highlight the main conclusions.\n"
            "3. Speak directly and authoritatively as Sankalit Consultant without referencing prompt or system artifacts.]\n"
        )

        return {
            "is_followup": True,
            "intent": INTENT_COMPLETENESS,
            "rewritten_search_query": rewritten.strip(),
            "recommended_top_k": 6,
            "prompt_guidance": guidance,
            "inherited_domain": detected_domain
        }

    # 3. Check for Elaboration ("tell me more about point 2", "elaborate")
    is_elaboration = any(re.search(pat, lower) for pat in ELABORATION_PATTERNS)
    if is_elaboration and last_user_query:
        rewritten = f"{last_user_query} {clean}"
        guidance = (
            "\n[DIRECTIVE: The user is asking for deeper elaboration on the previously discussed topic.\n"
            "Provide an expanded, detailed engineering breakdown of the relevant points with clear technical specifications.\n"
            "Speak directly as Sankalit Consultant in polite, professional British/Indian English.]\n"
        )
        return {
            "is_followup": True,
            "intent": INTENT_ELABORATION,
            "rewritten_search_query": rewritten.strip(),
            "recommended_top_k": 4,
            "prompt_guidance": guidance,
            "inherited_domain": detected_domain
        }

    # 4. Check for true anaphoric/domain follow-ups (skip meta-AI or pure second-person chat)
    addresses_ai = bool(re.search(r"\b(?:you|your|yours|yourself)\b", lower)) and not bool(
        re.search(r"\b(?:explain|tell|give|show|what|how|describe)\b.*\b(?:about|more|details?|example)\b", lower)
    )
    has_explicit_anaphora = (
        any(re.search(pat, lower) for pat in ANAPHORIC_PATTERNS)
        or any(w in lower.split() for w in ["it", "they", "this", "that", "these", "those"])
    )
    is_short_domain_followup = (len(clean.split()) <= 5 and not addresses_ai and "?" in clean)
    is_anaphoric = (has_explicit_anaphora or is_short_domain_followup) and not addresses_ai
    if is_anaphoric and last_user_query:
        rewritten = f"{last_user_query} {clean}"
        guidance = (
            "\n[DIRECTIVE: Follow-up question building on the recent conversation. "
            "Answer the user's NEW question directly without repeating your previous answer verbatim.]\n"
        )
        return {
            "is_followup": True,
            "intent": INTENT_SPECIFIC_FOLLOWUP,
            "rewritten_search_query": rewritten.strip(),
            "recommended_top_k": 4,
            "prompt_guidance": guidance,
            "inherited_domain": detected_domain,
            "needs_new_retrieval": True,
        }

    # Default standalone
    return {
        "is_followup": False,
        "intent": INTENT_STANDALONE,
        "rewritten_search_query": clean,
        "recommended_top_k": 3,
        "prompt_guidance": "",
        "inherited_domain": detected_domain,
        "needs_new_retrieval": True,
    }
