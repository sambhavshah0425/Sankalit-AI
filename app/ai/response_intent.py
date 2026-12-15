"""Response format and user intent detection engine for Sankalit Intelligence.
Detects user formatting expectations (Commercial Proposals, Technical Proposals,
Transmittal Emails, Comparisons, Spec Sheets, Executive Summaries, Compliance Audits, SOPs)
and generates targeted editorial directives strictly conforming to Sankalit Brand Style Guide Rev 05,
CCT-002, CPR-001, and PRP-001 standards.
"""

import re
from typing import Any, Dict, List, Optional

INTENT_COMMERCIAL_PROPOSAL = "COMMERCIAL_PROPOSAL"
INTENT_TECHNICAL_PROPOSAL = "TECHNICAL_PROPOSAL"
INTENT_EMAIL = "EMAIL"
INTENT_COMPARISON = "COMPARISON"
INTENT_SPEC_SHEET = "SPEC_SHEET"
INTENT_EXECUTIVE_SUMMARY = "EXECUTIVE_SUMMARY"
INTENT_COMPLIANCE = "COMPLIANCE"
INTENT_PROCEDURE = "PROCEDURE"
INTENT_BOQ = "BOQ"
INTENT_TABLE = "TABLE"
INTENT_STANDARD = "STANDARD"

COMMERCIAL_PROPOSAL_PATTERNS = [
    r"\bcommercial proposal\b",
    r"\bfee proposal\b",
    r"\bcpr-001\b",
    r"\bproposal pricing\b",
    r"\bfinancial proposal\b",
    r"\bfee quote\b",
    r"\bquotation for (?:engineering|consultancy|design)\b",
    r"\bcommercial offer\b",
]

TECHNICAL_PROPOSAL_PATTERNS = [
    r"\btechnical proposal\b",
    r"\bprp-001\b",
    r"\btechnical approach\b",
    r"\bmethodology proposal\b",
    r"\bengineering proposal\b",
    r"\bdesign proposal\b",
    r"\bconsulting proposal\b",
]

EMAIL_PATTERNS = [
    r"\bdraft (?:an? )?email\b",
    r"\bwrite (?:an? )?email\b",
    r"\bemail to (?:the )?(?:client|director|team|contractor|pm|consultant|shri)\b",
    r"\btransmittal email\b",
    r"\bformal (?:letter|email|note)\b",
    r"\bcompose (?:an? )?email\b",
    r"\bclient (?:communication|email|reply)\b",
    r"\bsend (?:an? )?email\b",
    r"\bemail response\b",
    r"\bcct-002\b",
]

COMPARISON_PATTERNS = [
    r"\bdifference between\b",
    r"\bcompare\b",
    r"\bcomparison\b",
    r"\bversus\b",
    r"\bvs\.?\b",
    r"\bhow does .* differ from\b",
    r"\bwhich is better\b",
    r"\bdistinguish between\b",
    r"\bcontrast\b",
    r"\bpros and cons\b",
    r"\badvantages and disadvantages\b",
]

SPEC_SHEET_PATTERNS = [
    r"\bspecifications?\b",
    r"\bspecs?\b",
    r"\bhardware specs?\b",
    r"\bnode specs?\b",
    r"\bdatasheet\b",
    r"\btechnical parameters?\b",
    r"\bratings?\b",
    r"\bcapacity\b",
    r"\bdimensions?\b",
    r"\bpower consumption\b",
    r"\bbandwidth\b",
    r"\bcpu\b",
    r"\bram\b",
    r"\bstorage capacity\b",
    r"\bnode configuration\b",
]

EXECUTIVE_SUMMARY_PATTERNS = [
    r"\bexecutive summary\b",
    r"\bsummarize\b",
    r"\bsummary\b",
    r"\bbrief\b",
    r"\bin short\b",
    r"\btldr\b",
    r"\btl;dr\b",
    r"\bhigh level overview\b",
    r"\bkey takeaways?\b",
    r"\bquick summary\b",
    r"\boverview for management\b",
]

COMPLIANCE_PATTERNS = [
    r"\bcomplian(?:t|ce)\b",
    r"\baudit\b",
    r"\bas per (?:bcas|icao|ashrae|nbc|is|ieee|sla|cpwd)\b",
    r"\bclause\b",
    r"\bmandate\b",
    r"\bregulations?\b",
    r"\bstandard requirements?\b",
    r"\bpolicy check\b",
]

PROCEDURE_PATTERNS = [
    r"\bhow to\b",
    r"\bsteps? to\b",
    r"\bprocedure\b",
    r"\bworkflow\b",
    r"\bprocess for\b",
    r"\bsop\b",
    r"\bchecklist\b",
    r"\bguidelines to\b",
]

BOQ_PATTERNS = [
    r"\bboq\b",
    r"\bbill of quantit(?:y|ies)\b",
    r"\bschedule of rates\b",
    r"\bsor\b",
    r"\bpricing schedule\b",
    r"\bitemized cost\b",
    r"\bcost estimate\b",
    r"\bquantity take[- ]?off\b",
]

TABLE_PATTERNS = [
    r"\bmarkdown table\b",
    r"\binto a table\b",
    r"\bas a table\b",
    r"\bstructured table\b",
    r"\btabular format\b",
    r"\bin table format\b",
]


def detect_response_intent(
    query: str,
    history: Optional[List[Dict[str, str]]] = None,
    override_mode: Optional[str] = None
) -> Dict[str, Any]:
    """
    Detect user formatting intent from query and conversation context, or apply explicit override.
    Returns the intent type, specialized formatting instructions conforming to Rev 05 & CCT-002,
    and follow-up guidance.
    """
    mode_clean = (override_mode or "").strip().lower()

    if mode_clean in ("commercial", "commercial_proposal", "cpr", "fee"):
        return {
            "intent": INTENT_COMMERCIAL_PROPOSAL,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: SANKALIT COMMERCIAL PROPOSAL (SKL-INT-CPR-001)\n"
                "Format strictly according to official Sankalit Commercial Proposal Master template:\n"
                "1. Document Header: SANKALIT CONSULTANT | Multi-Discipline Technology & Engineering Design Consultancy\n"
                "   Document Number: `SKL-[PRJ]-CPR-001` (Rev 01) | Tagline: \"It's all about Integration.\"\n"
                "2. Part A — Covering Letter:\n"
                "   - Salutation: \"Shri [Name] Ji,\" (Men) or \"[Name] Ji,\" (Women). NEVER \"Dear\".\n"
                "   - Value First: State the client's specific situation and engineering need in 1-2 lines.\n"
                "   - Validity: Exactly 30 days from proposal date.\n"
                "   - Note: No pricing numbers in the covering letter itself.\n"
                "   - Sign-off: \"With kind regards,\"\n"
                "3. Part B — The Value We Deliver:\n"
                "   - Exactly 5 to 7 concise bullet points stating tangible engineering integration value before discussing fees.\n"
                "   - Do NOT start bullet points with bold word + colon.\n"
                "4. Part C — Scope Summary:\n"
                "   - Markdown table detailing Disciplines, Covered Systems, and Deliverable Packages.\n"
                "5. Part D — Professional Fee Proposal:\n"
                "   - Lump-sum fee in Indian Rupees (INR) exclusive of applicable GST.\n"
                "   - Breakdown table by Engineering Discipline.\n"
                "6. Part E — Payment Milestones (Standard 100% Schedule):\n"
                "   - Milestone 1: Inception & Basis of Design — 10%\n"
                "   - Milestone 2: Concept Design & Options Report — 20%\n"
                "   - Milestone 3: Detailed Design & DBR Sign-off — 30%\n"
                "   - Milestone 4: Tender BOQ, Specifications & Vendor Documents — 25%\n"
                "   - Milestone 5: Construction Administration & GFC Drawings — 15%\n"
                "7. Part F — Summary of Key Commercial Terms (SKL-INT-CPR-001):\n"
                "   - Provide a concise markdown table summarizing essential terms: Invoicing & GST (30 days, 18%), Reimbursables (at actuals), Client Inputs, IP ownership, and Governing Law (Mumbai).\n"
                "   - Conclude strictly with transmittal closing: 'With kind regards,\\nFor Sankalit Consultant\\nJigar D. Mehta | Director'"
            ),
            "suggest_followups": False
        }

    if mode_clean in ("technical", "technical_proposal", "prp"):
        return {
            "intent": INTENT_TECHNICAL_PROPOSAL,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: SANKALIT TECHNICAL PROPOSAL (SKL-INT-PRP-001)\n"
                "Format strictly according to official Sankalit Technical Proposal Master template:\n"
                "1. Document Header: SANKALIT CONSULTANT | `SKL-[PRJ]-PRP-001` (Rev 01)\n"
                "2. Section 1: Executive Summary — The Value We Bring (Open directly on client's specific operational context)\n"
                "3. Section 2: Project Understanding & Specific Context\n"
                "4. Section 3: Technical Approach & Methodology (Concept -> DBR -> Detailed Design -> Tender BOQ -> GFC)\n"
                "5. Section 4: Proposed Team & Governance (Project Director Jigar D. Mehta, Lead Engineers)\n"
                "6. Section 5: Key Assumptions (MANDATORY: Minimum 2 explicit bullet points covering site data, client inputs, or base building parameters)\n"
                "7. Section 6: Relevant Experience & Track Record (Past benchmark projects: airports, data centers, high-tech campuses)\n"
                "8. Section 7: Quality Assurance & Standards Compliance (CPWD, NBC 2016, BIS, BCAS, ICAO, ASHRAE)\n"
                "9. Section 8: Deliverables & Transmittal Sign-off (Summary of deliverables, collaboration terms, and formal closing: 'With kind regards, For Sankalit Consultant')"
            ),
            "suggest_followups": False
        }

    if mode_clean == "email":
        return {
            "intent": INTENT_EMAIL,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: SANKALIT CLIENT COMMUNICATION EMAIL (CCT-001 / CCT-002)\n"
                "Draft a ready-to-send client email strictly following Sankalit Consultant email standards:\n"
                "- **Subject Line:** Concise, specific subject line reflecting the exact topic or project discussed.\n"
                "- **Opening Salutation:** \"Shri [Client Name] Ji,\" (male) or \"[Client Name] Ji,\" (female). NEVER use \"Dear\".\n"
                "- **Opening Sentence:** Address the client's specific need, system, or topic directly in 1-2 sentences. Never start with company history.\n"
                "- **Body:** Present the key technical points clearly in polite, dignified British/Indian English. Only reference attached proposal codes (`SKL-[PRJ]-PRP-001`, `SKL-[PRJ]-CPR-001`) if this is explicitly a proposal transmittal.\n"
                "- **CRITICAL PRICING RULE:** NEVER mention fee amounts or pricing numbers in the email body.\n"
                "- **Valediction:** Close strictly with: \"With kind regards,\"\n"
                "- **Signature Rule:** DO NOT append a typed name, title, or \"Team Sankalit\" below \"With kind regards,\"."
            ),
            "suggest_followups": False
        }

    if mode_clean in ("table", "markdown_table"):
        return {
            "intent": INTENT_TABLE,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: STRUCTURED MARKDOWN TABLE (STYLE GUIDE REV 05)\n"
                "Reorganize the information into a clean, scannable Markdown table:\n"
                "1. Intro: 1 brief sentence introducing the table.\n"
                "2. Markdown Table: Use proper pipe-delimited Markdown table syntax (`| Column 1 | Column 2 | ... |` and `| :--- | :--- | ... |`).\n"
                "   - Choose clear, meaningful column headers that best fit the data (e.g., Discipline/Topic, Scope/Function, Key Parameters/Integration).\n"
                "   - Keep every cell crisp, factual, and strictly derived from the reference information (no fabricated data).\n"
                "   - Preserve `[Source: ...]` citations where applicable.\n"
                "3. Takeaway: 1 concise sentence summarizing the key integration point below the table."
            ),
            "suggest_followups": False
        }

    if mode_clean in ("specs", "spec_sheet"):
        return {
            "intent": INTENT_SPEC_SHEET,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: TECHNICAL SPECIFICATIONS (STYLE GUIDE REV 05)\n"
                "Structure your response with engineering rigor:\n"
                "1. Overview: 1-sentence engineering summary of the subsystem/node.\n"
                "2. Specifications Table:\n"
                "   | Subsystem / Component | Parameter | Value / Specification | Engineering Remarks |\n"
                "   | :--- | :--- | :--- | :--- |\n"
                "   Include exact numbers, units (GHz, TB, RU, dB, lux, VAC), redundancy levels (N+1, 2N), and compliance standards.\n"
                "3. Operational Prerequisites: Power, cooling, cabling, and rack footprint dependencies.\n"
                "4. Suggested Follow-ups: Provide 2 relevant follow-up questions under '### Suggested Follow-ups'."
            ),
            "suggest_followups": True
        }

    if mode_clean in ("executive", "summary", "brief"):
        return {
            "intent": INTENT_EXECUTIVE_SUMMARY,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: EXECUTIVE BRIEFING (STYLE GUIDE REV 05)\n"
                "Be concise, authoritative, and strategic:\n"
                "1. Executive Takeaway: 1-2 clear sentences directly resolving the question.\n"
                "2. Strategic Highlights: Exactly 3-4 bullet points detailing engineering decisions and verified facts. Do NOT start bullets with bold word + colon.\n"
                "3. Operational & Commercial Impact: 1 sentence summarizing risk, timeline, or lifecycle cost impact."
            ),
            "suggest_followups": False
        }

    if mode_clean in ("compliance", "audit"):
        return {
            "intent": INTENT_COMPLIANCE,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: COMPLIANCE AUDIT (STYLE GUIDE REV 05)\n"
                "Structure your response with regulatory precision:\n"
                "1. Compliance Verdict: [COMPLIANT / NON-COMPLIANT / CONDITIONAL]\n"
                "2. Governing Standards: Exact authority and clause reference (e.g. BCAS, ICAO, NBC 2016, BIS, CPWD, ASHRAE).\n"
                "3. Audit Findings: Clear factual sentences evaluating actual parameters against thresholds.\n"
                "4. Required Engineering Rectification: Precise design adjustment required to achieve 100% compliance."
            ),
            "suggest_followups": True
        }

    if mode_clean in ("comparison", "compare"):
        return {
            "intent": INTENT_COMPARISON,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: COMPARISON TABLE WITH EXPLICIT RECOMMENDATION\n"
                "Structure your response as follows:\n"
                "1. Core Distinction: 1-2 sentences summarizing the architectural boundary.\n"
                "2. Markdown Comparison Table:\n"
                "   | Dimension / Parameter | [Option A] | [Option B] |\n"
                "   | :--- | :--- | :--- |\n"
                "   Compare along Primary Purpose, Core Architecture, Failure Impact, and Integration Boundary.\n"
                "3. Sankalit Recommendation: Mandatory explicit, unhedged recommendation:\n"
                "   \"Sankalit recommends [Option], because [clear measurable engineering/financial rationale].\"\n"
                "   Never hedge or leave the choice undecided.\n"
                "4. Suggested Follow-ups: Provide 2 relevant follow-up questions under '### Suggested Follow-ups'."
            ),
            "suggest_followups": True
        }

    if mode_clean in ("sop", "procedure", "checklist", "ops"):
        return {
            "intent": INTENT_PROCEDURE,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: STANDARD OPERATING PROCEDURE & CHECKLIST (SKL-INT-OPS-001)\n"
                "Format strictly according to official Sankalit Operating System standards:\n"
                "1. Document Header: SANKALIT CONSULTANT | Standard Operating Procedure\n"
                "   Reference Code: `SKL-[PRJ]-SOP-001` (Rev 01) | Section: Operations\n"
                "2. Section 1 — Purpose & Scope: Clear boundary statement of what this procedure achieves.\n"
                "3. Section 2 — Prerequisites & Tools: Required site inputs, access permissions, test equipment, safety PPE, and documentation.\n"
                "4. Section 3 — Step-by-Step Execution Workflow:\n"
                "   - Numbered sequential steps (`Step 1: `, `Step 2: `) with direct action verbs.\n"
                "   - Specific engineering checkpoints and tolerance thresholds at each milestone.\n"
                "5. Section 4 — Quality Acceptance & Sign-off Criteria:\n"
                "   - Formatted inspection checklist with [ ] checkboxes.\n"
                "   - Verification criteria and sign-off authority (Lead Engineer / Project Director)."
            ),
            "suggest_followups": False
        }

    if mode_clean in ("boq", "schedule_of_rates", "sor", "rates"):
        return {
            "intent": INTENT_BOQ,
            "format_guidance": (
                "### FORMATTING DIRECTIVE: BILL OF QUANTITIES & SCHEDULE OF RATES (STYLE GUIDE REV 05)\n"
                "Format strictly as a structured engineering BOQ adhering to Sankalit Rev 05 standards:\n"
                "1. Header: SANKALIT CONSULTANT | Bill of Quantities (BOQ) & Schedule of Rates\n"
                "   Document Number: `SKL-[PRJ]-BOQ-001` (Rev 01)\n"
                "2. Scope Summary: 1-sentence engineering scope summary.\n"
                "3. Itemized BOQ Table:\n"
                "   | Item No. | Description of Item & Technical Specifications | Make / Model | Qty | Unit | Unit Rate (INR) | Total Amount (INR) |\n"
                "   | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                "   - Fill in realistic engineering items, exact specifications, units (Nos, Rmt, Sqm, Lot, Set, KVA, HP), and professional formatting.\n"
                "4. Commercial Notes & Rate Assumptions:\n"
                "   - GST (18%) applicability, freight, un-loading, installation, testing & commissioning inclusions/exclusions.\n"
                "   - Validity and escalation terms."
            ),
            "suggest_followups": False
        }

    clean = query.strip()
    lower = clean.lower()

    # 1. Commercial Proposal Patterns
    for pat in COMMERCIAL_PROPOSAL_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_COMMERCIAL_PROPOSAL,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: SANKALIT COMMERCIAL PROPOSAL (SKL-INT-CPR-001)\n"
                    "Format strictly according to official Sankalit Commercial Proposal Master template:\n"
                    "1. Document Header: SANKALIT CONSULTANT | Multi-Discipline Technology & Engineering Design Consultancy\n"
                    "   Document Number: `SKL-[PRJ]-CPR-001` (Rev 01) | Tagline: \"It's all about Integration.\"\n"
                    "2. Part A — Covering Letter:\n"
                    "   - Salutation: \"Shri [Name] Ji,\" (Men) or \"[Name] Ji,\" (Women). NEVER \"Dear\".\n"
                    "   - Value First: State the client's specific situation and engineering need in 1-2 lines.\n"
                    "   - Validity: Exactly 30 days from proposal date.\n"
                    "   - Note: No pricing numbers in the covering letter itself.\n"
                    "   - Sign-off: \"With kind regards,\"\n"
                    "3. Part B — The Value We Deliver (5-7 bullet points, value before fee; no bold word + colon).\n"
                    "4. Part C — Scope Summary (Markdown table detailing Disciplines, Systems, and Deliverables).\n"
                    "5. Part D — Professional Fee Proposal (Lump-sum INR ex-GST, breakdown table).\n"
                    "6. Part E — Payment Milestones (Standard 100% Schedule: 10% Inception, 20% Concept, 30% Detailed Design, 25% Tender, 15% GFC).\n"
                    "7. Part F — Summary of Key Commercial Terms (SKL-INT-CPR-001): Markdown table of essential terms (Invoicing, Taxes, Reimbursables, Approvals, IP, Jurisdiction), followed by formal closing: 'With kind regards, For Sankalit Consultant, Jigar D. Mehta | Director'."
                ),
                "suggest_followups": False
            }

    # 2. Technical Proposal Patterns
    for pat in TECHNICAL_PROPOSAL_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_TECHNICAL_PROPOSAL,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: SANKALIT TECHNICAL PROPOSAL (SKL-INT-PRP-001)\n"
                    "Format strictly according to official Sankalit Technical Proposal Master template:\n"
                    "1. Document Header: SANKALIT CONSULTANT | `SKL-[PRJ]-PRP-001` (Rev 01)\n"
                    "2. Section 1: Executive Summary — The Value We Bring (Open directly on client's specific operational context)\n"
                    "3. Section 2: Project Understanding & Specific Context\n"
                    "4. Section 3: Technical Approach & Methodology (Concept -> DBR -> Detailed Design -> Tender BOQ -> GFC)\n"
                    "5. Section 4: Proposed Team & Governance (Project Director Jigar D. Mehta, Lead Engineers)\n"
                    "6. Section 5: Key Assumptions (MANDATORY: Minimum 2 explicit bullet points covering site data, client inputs, or base building parameters)\n"
                    "7. Section 6: Relevant Experience & Track Record (Past benchmark projects: airports, data centers, high-tech campuses)\n"
                    "8. Section 7: Quality Assurance & Standards Compliance (CPWD, NBC 2016, BIS, BCAS, ICAO, ASHRAE)\n"
                    "9. Section 8: Deliverables & Transmittal Sign-off (Summary of deliverables, collaboration terms, and formal closing: 'With kind regards, For Sankalit Consultant')"
                ),
                "suggest_followups": False
            }

    # 3. Transmittal Email / Client Communication Request
    for pat in EMAIL_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_EMAIL,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: SANKALIT TRANSMITTAL EMAIL (SKL-INT-CCT-002)\n"
                    "Format strictly according to official Sankalit Proposal Transmittal Email standards:\n"
                    "- **Subject Line:** Proposal Transmittal: [Scope/Discipline] — [Project Name]\n"
                    "- **Opening Salutation:** \"Shri [Client Name] Ji,\" (for male recipients) or \"[Client Name] Ji,\" (for female recipients). NEVER use \"Dear\".\n"
                    "- **Opening Paragraph:** State the client's real operational pain and value proposition in 1–2 sentences. Never begin with company history.\n"
                    "- **Document Attachments:** Explicitly reference attached proposal documents with formal codes (`SKL-[PRJ]-PRP-001` and `SKL-[PRJ]-CPR-001`).\n"
                    "- **CRITICAL PRICING RULE:** NEVER mention fee amounts or pricing numbers in the email body. State that the attached Commercial Proposal details the commercial terms.\n"
                    "- **Validity Clause:** State standard thirty (30) days validity from transmittal date.\n"
                    "- **Valediction:** Close strictly with: \"With kind regards,\"\n"
                    "- **Signature Rule:** DO NOT append a typed signature, name, or \"Team Sankalit\" (the user's email client appends corporate signature automatically)."
                ),
                "suggest_followups": False
            }

    # 4. Side-by-Side Comparison Request
    for pat in COMPARISON_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_COMPARISON,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: COMPARISON TABLE WITH EXPLICIT RECOMMENDATION\n"
                    "Structure your response as follows:\n"
                    "1. Core Distinction: 1-2 sentences summarizing the architectural boundary.\n"
                    "2. Markdown Comparison Table:\n"
                    "   | Dimension / Parameter | [Option A] | [Option B] |\n"
                    "   | :--- | :--- | :--- |\n"
                    "   Compare along Primary Purpose, Core Architecture, Failure Impact, and Integration Boundary.\n"
                    "3. Sankalit Recommendation: Mandatory explicit, unhedged recommendation:\n"
                    "   \"Sankalit recommends [Option], because [clear measurable engineering/financial rationale].\"\n"
                    "   Never hedge or leave the choice undecided.\n"
                    "4. Suggested Follow-ups: Provide 2 relevant follow-up questions under '### Suggested Follow-ups'."
                ),
                "suggest_followups": True
            }

    # 5. Technical Hardware / Node Specifications Request
    for pat in SPEC_SHEET_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_SPEC_SHEET,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: TECHNICAL SPECIFICATIONS (STYLE GUIDE REV 05)\n"
                    "Structure your response with engineering rigor:\n"
                    "1. Overview: 1-sentence engineering summary of the subsystem/node.\n"
                    "2. Specifications Table:\n"
                    "   | Subsystem / Component | Parameter | Value / Specification | Engineering Remarks |\n"
                    "   | :--- | :--- | :--- | :--- |\n"
                    "   Include exact numbers, units (GHz, TB, RU, dB, lux, VAC), redundancy levels (N+1, 2N), and compliance standards.\n"
                    "3. Operational Prerequisites: Power, cooling, cabling, and rack footprint dependencies.\n"
                    "4. Suggested Follow-ups: Provide 2 relevant follow-up questions under '### Suggested Follow-ups'."
                ),
                "suggest_followups": True
            }

    # 6. Executive Summary / Briefing Request
    for pat in EXECUTIVE_SUMMARY_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_EXECUTIVE_SUMMARY,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: EXECUTIVE BRIEFING (STYLE GUIDE REV 05)\n"
                    "Be concise, authoritative, and strategic:\n"
                    "1. Executive Takeaway: 1-2 clear sentences directly resolving the question.\n"
                    "2. Strategic Highlights: Exactly 3-4 bullet points detailing engineering decisions and verified facts. Do NOT start bullets with bold word + colon.\n"
                    "3. Operational & Commercial Impact: 1 sentence summarizing risk, timeline, or lifecycle cost impact."
                ),
                "suggest_followups": False
            }

    # 7. Standards Compliance & Regulatory Audit
    for pat in COMPLIANCE_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_COMPLIANCE,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: COMPLIANCE AUDIT (STYLE GUIDE REV 05)\n"
                    "Structure your response with regulatory precision:\n"
                    "1. Compliance Verdict: [COMPLIANT / NON-COMPLIANT / CONDITIONAL]\n"
                    "2. Governing Standards: Exact authority and clause reference (e.g. BCAS, ICAO, NBC 2016, BIS, CPWD, ASHRAE).\n"
                    "3. Audit Findings: Clear factual sentences evaluating actual parameters against thresholds.\n"
                    "4. Required Engineering Rectification: Precise design adjustment required to achieve 100% compliance."
                ),
                "suggest_followups": True
            }

    # 8. Standard Procedure / SOP Request
    for pat in PROCEDURE_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_PROCEDURE,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: STANDARD OPERATING PROCEDURE & CHECKLIST (SKL-INT-OPS-001)\n"
                    "Format strictly according to official Sankalit Operating System standards:\n"
                    "1. Document Header: SANKALIT CONSULTANT | Standard Operating Procedure\n"
                    "   Reference Code: `SKL-[PRJ]-SOP-001` (Rev 01) | Section: Operations\n"
                    "2. Section 1 — Purpose & Scope: Clear boundary statement of what this procedure achieves.\n"
                    "3. Section 2 — Prerequisites & Tools: Required site inputs, access permissions, test equipment, safety PPE, and documentation.\n"
                    "4. Section 3 — Step-by-Step Execution Workflow:\n"
                    "   - Numbered sequential steps (`Step 1: `, `Step 2: `) with direct action verbs.\n"
                    "   - Specific engineering checkpoints and tolerance thresholds at each milestone.\n"
                    "5. Section 4 — Quality Acceptance & Sign-off Criteria:\n"
                    "   - Formatted inspection checklist with [ ] checkboxes.\n"
                    "   - Verification criteria and sign-off authority (Lead Engineer / Project Director)."
                ),
                "suggest_followups": True
            }

    # 9. BOQ / Schedule of Rates Request
    for pat in BOQ_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_BOQ,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: BILL OF QUANTITIES & SCHEDULE OF RATES (STYLE GUIDE REV 05)\n"
                    "Format strictly as a structured engineering BOQ adhering to Sankalit Rev 05 standards:\n"
                    "1. Header: SANKALIT CONSULTANT | Bill of Quantities (BOQ) & Schedule of Rates\n"
                    "   Document Number: `SKL-[PRJ]-BOQ-001` (Rev 01)\n"
                    "2. Scope Summary: 1-sentence engineering scope summary.\n"
                    "3. Itemized BOQ Table:\n"
                    "   | Item No. | Description of Item & Technical Specifications | Make / Model | Qty | Unit | Unit Rate (INR) | Total Amount (INR) |\n"
                    "   | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
                    "   - Fill in realistic engineering items, exact specifications, units (Nos, Rmt, Sqm, Lot, Set, KVA, HP), and professional formatting.\n"
                    "4. Commercial Notes & Rate Assumptions:\n"
                    "   - GST (18%) applicability, freight, un-loading, installation, testing & commissioning inclusions/exclusions.\n"
                    "   - Validity and escalation terms."
                ),
                "suggest_followups": False
            }

    # 10. Structured Table Request
    for pat in TABLE_PATTERNS:
        if re.search(pat, lower):
            return {
                "intent": INTENT_TABLE,
                "format_guidance": (
                    "### FORMATTING DIRECTIVE: STRUCTURED MARKDOWN TABLE (STYLE GUIDE REV 05)\n"
                    "Reorganize the information into a clean, scannable Markdown table:\n"
                    "1. Intro: 1 brief sentence introducing the table.\n"
                    "2. Markdown Table: Use proper pipe-delimited Markdown table syntax (`| Column 1 | Column 2 | ... |` and `| :--- | :--- | ... |`).\n"
                    "   - Keep every cell crisp, factual, and strictly derived from the reference information.\n"
                    "3. Takeaway: 1 concise sentence summarizing the key takeaway below the table."
                ),
                "suggest_followups": False
            }

    # Fallback to standard enterprise response
    return {
        "intent": INTENT_STANDARD,
        "format_guidance": (
            "### FORMATTING DIRECTIVE: STRUCTURED TECHNICAL ANSWER (STYLE GUIDE REV 05)\n"
            "Provide a clear, authoritative engineering response with verified source citations, "
            "adhering to Sankalit Brand Style Guide Rev 05."
        ),
        "suggest_followups": True
    }
