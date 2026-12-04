import logging

from services.mcp.instance import mcp
from services.rag.retrieval_service import search_similar_chunks
from utils.database import SessionLocal

logger = logging.getLogger("hrms-mcp-policies")


import logging
import re
from pathlib import Path

from services.mcp.instance import mcp
from services.rag.retrieval_service import search_similar_chunks
from utils.database import SessionLocal

logger = logging.getLogger("hrms-mcp-policies")

DOCS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "documents" / "policies"


def _search_local_policy_files(query: str, top_n: int = 2) -> str:
    """Fallback search directly over documents/policies/*.txt when vector DB is unreachable."""
    if not DOCS_DIR.exists():
        return ""

    q_words = [w.lower() for w in re.findall(r"\w+", query) if len(w) > 2]
    if not q_words:
        return ""

    scored_sections = []
    for f in DOCS_DIR.glob("*.txt"):
        try:
            text = f.read_text(encoding="utf-8")
        except Exception:
            continue

        # Split into logical sections by numbers or headers
        paragraphs = text.split("\n\n")
        for p in paragraphs:
            p_clean = p.strip()
            if len(p_clean) < 40:
                continue
            p_lower = p_clean.lower()
            # Score by keyword matches
            score = sum(p_lower.count(w) * 2 for w in q_words)
            # Bonus if header/first line matches
            first_line = p_lower.split("\n")[0]
            score += sum(first_line.count(w) * 5 for w in q_words)
            if score > 0:
                scored_sections.append((score, f.name, p_clean))

    scored_sections.sort(key=lambda x: x[0], reverse=True)
    if not scored_sections:
        return ""

    results = [
        f"### 📜 Company HR Policy Documents: \"{query}\"",
        "",
        "> 🔍 *Retrieved directly from repository documents/policies*",
        ""
    ]
    for i, (_, filename, content) in enumerate(scored_sections[:top_n], 1):
        clean_name = filename.replace("_", " ").replace(".txt", "").title()
        results.append(f"#### [{i}] 📄 {clean_name} (`{filename}`)\n{content}\n")
    return "\n".join(results)


@mcp.tool()
async def search_company_policies(query: str) -> str:
    """Search company HR policy documents (rules, eligibility, processes, guidelines)."""
    logger.info(f"MCP Tool executed: search_company_policies('{query}')")
    try:
        db = SessionLocal()
        try:
            chunks = search_similar_chunks(db=db, question=query, top_k=3)
            relevant = [c for c in chunks if c.get("similarity_score", 0) >= 0.45]
            if relevant:
                formatted = [
                    f"### 📜 Company HR Policy Knowledge Base: \"{query}\"",
                    "",
                    "> 🔍 *Retrieved from official company HR policy guidelines*",
                    ""
                ]
                for i, chunk in enumerate(relevant, 1):
                    src = chunk.get('source') or "Company Policy"
                    sec = ", ".join(chunk.get("sections", []))
                    sec_str = f" | Section: {sec}" if sec else ""
                    content = chunk.get('content', '').strip()
                    formatted.append(f"#### [{i}] 📄 Document: `{src}`{sec_str}\n{content}\n")
                return "\n".join(formatted)
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Vector DB unavailable ({e}), using direct policy repository fallback...")

    # Robust local fallback
    fallback_res = _search_local_policy_files(query)
    if fallback_res:
        return fallback_res

    return "No matching HR policy information found in the policy database or official policy documents."
