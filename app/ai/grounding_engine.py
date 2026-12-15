"""Claim-Level Evidence Grounding Engine for Sankalit Intelligence.

Performs deterministic, high-efficiency claim extraction, evidence passage comparison,
support status classification (SUPPORTED, PARTIALLY_SUPPORTED, CONTRADICTED, UNSUPPORTED, NOT_VERIFIABLE),
and transparent mathematical grounding scoring without redundant LLM generation passes.
"""

import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple


# Status Definitions
STATUS_SUPPORTED = "SUPPORTED"
STATUS_PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
STATUS_CONTRADICTED = "CONTRADICTED"
STATUS_UNSUPPORTED = "UNSUPPORTED"
STATUS_NOT_VERIFIABLE = "NOT_VERIFIABLE"

# Conversational & Structural Patterns to Exclude from Factual Claims
CONVERSATIONAL_PREFIXES = [
    r"^hello\b", r"^hi\b", r"^greetings\b", r"^here is\b", r"^here are\b",
    r"^in summary\b", r"^to summarize\b", r"^please note\b", r"^note that\b",
    r"^let me know\b", r"^feel free\b", r"^if you have\b", r"^hope this helps\b",
    r"^based on the available\b", r"^according to the provided\b",
    r"^the available (?:company )?documents do not contain\b",
    r"^as requested\b", r"^thank you\b", r"^please reach out\b", r"^reach out\b"
]

RECOMMENDATION_INDICATORS = [
    r"\byou should\b", r"\byou can\b", r"\bit is recommended\b",
    r"\bit is advisable\b", r"\bwe recommend\b", r"\bsankalit recommends\b",
    r"\brecommended approach\b", r"\bconsider\b", r"\bone might\b", r"\bmay want to\b"
]

# Patterns Indicating Concrete Factual Assertions (Dates, Numbers, Policies, Technical Specs, Disciplines)
FACTUAL_INDICATORS = [
    r"\b(?:19|20)\d{2}\b",                          # Years (e.g., 2014, 2023)
    r"\b\d+(?:\.\d+)?\s*(?:%|percent)\b",           # Percentages (e.g., 99.9%, 15 percent)
    r"\b\d+\s*(?:days?|weeks?|months?|years?|hours?|hrs?|minutes?|mins?|seconds?|secs?)\b", # Durations
    r"\b\d+(?:\.\d+)?\s*(?:db|dba|hz|khz|mhz|ghz|w|kw|mw|v|kv|a|ma|lux|m|mm|cm|km|sqm|sqft|kg|tonnes?)\b", # Engineering units
    r"\b(?:iso|nbc|bcas|icao|ieee|ashrae|nfpa|din|bs|en|astm)[-\s]?\d*\b", # Standards / Regulations
    r"\b(?:skl|skl-[a-z0-9_\-]+)\b",                # Sankalit document / policy IDs
    r"\b(?:established|founded|headquartered|located|comprises|consists of|mandates|requires|prohibits)\b",
    r"\b(?:specializes in|specializing in|focuses on|portfolio includes|expertise in)\b",
    r"\b(?:responsible for|governed by|managed by|approved by|certified by)\b",
    r"\b(?:department|division|director|manager|engineer|consultant|firm|company|client)\b",
    r"\b(?:budget|cost|fee|inr|rs\.?|usd|\$|lakh|crore|million|billion)\b", # Financial terms
    r"\b(?:version|revision|v\d+(?:\.\d+)?)\b",      # Versioning
    r"\b(?:sla|slas|uptime|availability|downtime|redundancy)\b",
]


def extract_sentences(text: str) -> List[str]:
    """
    Split text into distinct sentences while preserving table rows, bullet points, and code blocks.
    """
    if not text or not text.strip():
        return []

    lines = text.strip().split("\n")
    sentences = []

    for line in lines:
        cleaned_line = line.strip()
        if not cleaned_line:
            continue

        # Skip markdown headers or separators
        if cleaned_line.startswith("#") or cleaned_line.startswith("---") or cleaned_line.startswith("==="):
            continue

        # Skip markdown table borders
        if cleaned_line.startswith("|") and ("---" in cleaned_line or ":---" in cleaned_line):
            continue

        # If it's a markdown table data row, treat individual content cells as sentences
        if cleaned_line.startswith("|") and cleaned_line.endswith("|"):
            cells = [c.strip() for c in cleaned_line.split("|")[1:-1] if c.strip()]
            for cell in cells:
                if len(cell) > 5 and not cell.isdigit():
                    sentences.append(cell)
            continue

        # Clean bullet marker from start of list item
        clean_text = re.sub(r"^(\d+[\.\)]\s*|[-*•]\s*)", "", cleaned_line).strip()
        if not clean_text:
            continue

        # Remove citation pills like [Source: ..., Chunk X] before splitting sentences
        clean_text = re.sub(r"\[(?:Source:[^\]]+|Chunk\s*\d+)\]", "", clean_text).strip()

        # Split on sentence terminals (.!?) followed by space or end-of-string
        raw_parts = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', clean_text)
        for part in raw_parts:
            part_clean = part.strip()
            if len(part_clean) > 8:
                sentences.append(part_clean)

    return sentences


def classify_sentence_nature(sentence: str) -> Tuple[str, bool]:
    """
    Classify whether a sentence is:
    - 'FACTUAL': Contains specific verifiable dates, metrics, specifications, policies, or procedures.
    - 'CONVERSATIONAL': Politeness, introductions, transitions, or meta-commentary.
    - 'RECOMMENDATION': Advisory statements or best-practice suggestions.
    - 'GENERAL_EXPLANATION': General definitions or non-verifiable descriptive prose.

    Returns: (category, is_verifiable)
    """
    clean_lower = sentence.lower().strip()

    # 1. Check conversational patterns
    for pattern in CONVERSATIONAL_PREFIXES:
        if re.search(pattern, clean_lower):
            return "CONVERSATIONAL", False

    # 2. Check recommendations
    for pattern in RECOMMENDATION_INDICATORS:
        if re.search(pattern, clean_lower):
            return "RECOMMENDATION", False

    # 3. Check factual indicators
    for pattern in FACTUAL_INDICATORS:
        if re.search(pattern, clean_lower):
            return "FACTUAL", True

    # 4. Fallback: if sentence has a proper noun or company name + transitive verb
    if "sankalit" in clean_lower or "company" in clean_lower:
        if any(v in clean_lower for v in ["is", "has", "provides", "offers", "delivers", "includes", "was"]):
            return "FACTUAL", True

    # Otherwise treated as general explanation
    return "GENERAL_EXPLANATION", False


SYNONYM_MAP = {
    "founded": "established",
    "started": "established",
    "created": "established",
    "firm": "company",
    "consultancy": "company",
    "organization": "company",
    "uptime": "availability",
    "available": "availability",
    "specializing": "specializes",
    "specialized": "specializes",
    "focuses": "specializes",
    "focusing": "specializes",
    "guidelines": "standards",
    "standard": "standards",
    "rules": "standards",
    "connectivity": "connect",
    "connected": "connect",
    "integrates": "integrate",
    "integrated": "integrate",
    "integration": "integrate",
    "reliable": "rely",
    "reliability": "rely",
    "efficient": "efficiency",
    "manages": "manage",
    "managed": "manage",
    "management": "manage",
    "operating": "operate",
    "operation": "operate",
    "operational": "operate",
    "compliant": "comply",
    "compliance": "comply",
    "infrastructure": "system",
    "systems": "system",
    "networks": "network",
    "networking": "network",
    "buildings": "building",
}


def _normalize_stem(token: str) -> str:
    """Lightweight morphological normalizer so paraphrased claims match source roots."""
    canonical = SYNONYM_MAP.get(token, token)
    if canonical != token or len(canonical) <= 4:
        return canonical
    if canonical.endswith("ies") and len(canonical) > 5:
        canonical = canonical[:-3] + "y"
    elif canonical.endswith("ing") and len(canonical) > 6:
        canonical = canonical[:-3]
    elif canonical.endswith("ed") and len(canonical) > 5:
        canonical = canonical[:-2]
    elif canonical.endswith("s") and not canonical.endswith("ss"):
        canonical = canonical[:-1]
    return SYNONYM_MAP.get(canonical, canonical)


def extract_claim_tokens(claim_text: str) -> Set[str]:
    """
    Extract meaningful lexical tokens (alphanumeric, stemmed & normalized synonyms, ignoring stopwords).
    """
    tokens = re.findall(r'[a-zA-Z0-9_\-]+', claim_text.lower())
    stop_words = {
        "the", "is", "at", "which", "on", "what", "how", "why", "who", "where",
        "when", "in", "for", "to", "a", "an", "and", "or", "of", "with", "do",
        "can", "tell", "me", "about", "please", "i", "my", "our", "we", "you",
        "it", "its", "that", "this", "these", "those", "are", "was", "were",
        "be", "been", "being", "have", "has", "had", "by", "as", "from", "also",
        "such", "other", "context", "project", "projects", "ensures", "ensure",
    }
    result = set()
    for t in tokens:
        if t not in stop_words and len(t) > 1:
            result.add(_normalize_stem(t))
    return result


def extract_numbers_and_dates(text: str) -> Set[str]:
    """
    Extract exact numeric quantities, dates, and metric values to detect contradictions.
    """
    matches = re.findall(r'\b\d+(?:\.\d+)?(?:%|db|hz|khz|mhz|ghz|w|kw|mw|v|kv|a|ma|lux|m|mm|cm|km|kg)?\b', text.lower())
    return set(matches)


def extract_page_number_from_text(chunk_text: str) -> Optional[int]:
    """
    Extract page number marker from PDF chunk text (e.g. '[Page 4]').
    """
    match = re.search(r'\[Page\s*(\d+)\]', chunk_text, re.IGNORECASE)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def match_claim_to_evidence(
    claim_text: str,
    evidence_chunks: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Compare a single verifiable claim against all retrieved evidence chunks.
    Determines support status: SUPPORTED, PARTIALLY_SUPPORTED, CONTRADICTED, or UNSUPPORTED.
    """
    claim_tokens = extract_claim_tokens(claim_text)
    claim_numbers = extract_numbers_and_dates(claim_text)

    if not claim_tokens:
        return {
            "status": STATUS_NOT_VERIFIABLE,
            "confidence": 1.0,
            "best_chunk": None,
            "relevant_excerpt": "",
            "contradiction_details": None
        }

    best_match_score = 0.0
    best_chunk: Optional[Dict[str, Any]] = None
    best_excerpt = ""
    has_contradiction = False
    contradiction_detail = None

    for chunk in evidence_chunks:
        chunk_text = chunk.get("text", "") or chunk.get("content", "")
        if not chunk_text:
            continue

        chunk_tokens = extract_claim_tokens(chunk_text)
        if not chunk_tokens:
            continue

        # 1. Lexical Token Overlap (Jaccard-like recall over claim tokens)
        common_tokens = claim_tokens.intersection(chunk_tokens)
        token_overlap = len(common_tokens) / len(claim_tokens)

        # 2. Check for number/date consistency or conflict
        chunk_numbers = extract_numbers_and_dates(chunk_text)
        if claim_numbers:
            common_numbers = claim_numbers.intersection(chunk_numbers)
            # If claim specifies numbers, but chunk has matching surrounding tokens with conflicting numbers
            if not common_numbers and token_overlap > 0.4 and chunk_numbers:
                # Potential contradiction found (e.g., claiming 2018 when doc says 2014)
                has_contradiction = True
                contradiction_detail = f"Claim mentions {claim_numbers}, but document contains {chunk_numbers}."

        # 3. Substring sentence match boost
        # Extract best matching sentence from chunk
        chunk_sentences = re.split(r'(?<=[.!?\n])\s+', chunk_text)
        best_sentence = ""
        best_sentence_overlap = 0.0

        for cs in chunk_sentences:
            cs_clean = cs.strip()
            if not cs_clean:
                continue
            cs_tokens = extract_claim_tokens(cs_clean)
            cs_common = claim_tokens.intersection(cs_tokens)
            cs_overlap = len(cs_common) / len(claim_tokens) if claim_tokens else 0
            if cs_overlap > best_sentence_overlap:
                best_sentence_overlap = cs_overlap
                best_sentence = cs_clean

        # Combined Match Score: rewards multi-sentence chunk synthesis as well as direct sentence matches
        combined_score = max(token_overlap * 0.85, (token_overlap * 0.6) + (best_sentence_overlap * 0.4))

        if combined_score > best_match_score:
            best_match_score = combined_score
            best_chunk = chunk
            best_excerpt = best_sentence if best_sentence else chunk_text[:240].strip()

    # Determine status from score and consistency
    if has_contradiction and best_match_score >= 0.35:
        status = STATUS_CONTRADICTED
    elif best_match_score >= 0.48:
        status = STATUS_SUPPORTED
    elif best_match_score >= 0.25:
        status = STATUS_PARTIALLY_SUPPORTED
    else:
        status = STATUS_UNSUPPORTED

    return {
        "status": status,
        "confidence": round(min(best_match_score, 1.0), 3),
        "best_chunk": best_chunk,
        "relevant_excerpt": best_excerpt,
        "contradiction_details": contradiction_detail if status == STATUS_CONTRADICTED else None
    }


def evaluate_answer_grounding(
    answer_text: str,
    retrieved_chunks: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Perform complete claim extraction, evidence mapping, and grounding verification.

    Returns:
    {
        "total_sentences": int,
        "verifiable_claims_count": int,
        "supported_count": int,
        "partially_supported_count": int,
        "contradicted_count": int,
        "unsupported_count": int,
        "not_verifiable_count": int,
        "grounding_score": Optional[float],
        "formula": str,
        "claims": List[Dict[str, Any]]
    }
    """
    if not answer_text or not answer_text.strip():
        return {
            "total_sentences": 0,
            "verifiable_claims_count": 0,
            "supported_count": 0,
            "partially_supported_count": 0,
            "contradicted_count": 0,
            "unsupported_count": 0,
            "not_verifiable_count": 0,
            "grounding_score": None,
            "formula": "None",
            "claims": []
        }

    sentences = extract_sentences(answer_text)
    claims: List[Dict[str, Any]] = []

    supported_count = 0
    partially_supported_count = 0
    contradicted_count = 0
    unsupported_count = 0
    not_verifiable_count = 0

    claim_idx = 1
    for s in sentences:
        nature, is_verifiable = classify_sentence_nature(s)

        if not is_verifiable or not retrieved_chunks:
            # Non-verifiable statement or zero evidence available
            status = STATUS_NOT_VERIFIABLE if not is_verifiable else STATUS_UNSUPPORTED
            if status == STATUS_NOT_VERIFIABLE:
                not_verifiable_count += 1
            else:
                unsupported_count += 1

            claims.append({
                "claim_id": f"claim_{claim_idx}",
                "claim_text": s,
                "nature": nature,
                "is_verifiable": is_verifiable,
                "status": status,
                "confidence": 0.0,
                "evidence_chunk_id": None,
                "source_document": None,
                "page_number": None,
                "chunk_index": None,
                "relevant_excerpt": "",
                "contradiction_details": None
            })
            claim_idx += 1
            continue

        # Evaluate against evidence chunks
        eval_result = match_claim_to_evidence(s, retrieved_chunks)
        status = eval_result["status"]
        chunk = eval_result["best_chunk"]

        if status == STATUS_SUPPORTED:
            supported_count += 1
        elif status == STATUS_PARTIALLY_SUPPORTED:
            partially_supported_count += 1
        elif status == STATUS_CONTRADICTED:
            contradicted_count += 1
        elif status == STATUS_UNSUPPORTED:
            unsupported_count += 1
        else:
            not_verifiable_count += 1

        page_num = None
        if chunk:
            page_num = extract_page_number_from_text(chunk.get("text", "") or chunk.get("content", ""))

        claims.append({
            "claim_id": f"claim_{claim_idx}",
            "claim_text": s,
            "nature": nature,
            "is_verifiable": is_verifiable,
            "status": status,
            "confidence": eval_result["confidence"],
            "evidence_chunk_id": chunk.get("chunk_id") if chunk else None,
            "source_document": chunk.get("filename") if chunk else None,
            "document_title": chunk.get("document_title") if chunk else None,
            "domain_slug": chunk.get("domain_slug") if chunk else None,
            "page_number": page_num,
            "chunk_index": chunk.get("chunk_index") if chunk else None,
            "relevant_excerpt": eval_result["relevant_excerpt"],
            "contradiction_details": eval_result["contradiction_details"]
        })
        claim_idx += 1

    verifiable_claims_count = supported_count + partially_supported_count + contradicted_count + unsupported_count

    # Calculate transparent, evidence-grounded score:
    # Supported: +1.0, Partially Supported: +0.5, Contradicted: -1.0, Unsupported: 0.0
    # Denominator: total verifiable claims
    grounding_score = None
    if verifiable_claims_count > 0:
        raw_score = (
            (supported_count * 1.0) +
            (partially_supported_count * 0.5) -
            (contradicted_count * 1.0)
        ) / verifiable_claims_count
        # Clamp to 0.0 - 100.0%
        grounding_score = round(max(0.0, min(raw_score * 100.0, 100.0)), 1)

    formula_doc = (
        "Grounding Score = max(0, min(100, ((supported * 1.0 + partially_supported * 0.5 - contradicted * 1.0) "
        "/ verifiable_claims) * 100))"
    )

    return {
        "total_sentences": len(sentences),
        "verifiable_claims_count": verifiable_claims_count,
        "supported_count": supported_count,
        "partially_supported_count": partially_supported_count,
        "contradicted_count": contradicted_count,
        "unsupported_count": unsupported_count,
        "not_verifiable_count": not_verifiable_count,
        "grounding_score": grounding_score,
        "formula": formula_doc,
        "claims": claims
    }
