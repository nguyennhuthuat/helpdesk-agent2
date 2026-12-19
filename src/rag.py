from pathlib import Path
import re
from rank_bm25 import BM25Okapi

POLICIES_DIR = Path("data/policies")


def build_index(policies_dir: Path = POLICIES_DIR) -> list[dict]:
    chunks = []
    for path in sorted(policies_dir.glob("doc*.md")):
        doc_id = path.stem.split("_")[0]
        text = path.read_text(encoding="utf-8")
        doc_title = text.split("\n")[0].lstrip("# ").strip()
        for i, section in enumerate(text.split("\n## ")[1:], start=1):
            title, _, body = section.partition("\n")
            chunks.append(
                {
                    "citation": f"{doc_id}#{i}",
                    "title": title.strip(),
                    "content": body.strip(),
                    "text": f"{doc_title} {title} {body}",
                }
            )
    return chunks


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


CHUNKS = build_index()
BM25 = BM25Okapi([_tokenize(c["text"]) for c in CHUNKS])


def search_policy(query: str, top_k: int = 3) -> dict:
    if not (query or "").strip():
        return {
            "ok": False,
            "error": "empty_query",
            "hint": "Cần truyền câu hỏi về chính sách, ví dụ 'đổi trả mấy ngày'.",
        }
    scores = BM25.get_scores(_tokenize(query))
    ranked = sorted(zip(scores, CHUNKS), key=lambda pair: pair[0], reverse=True)[:top_k]
    results = [
        {
            "citation": c["citation"],
            "title": c["title"],
            "content": c["content"],
            "score": round(float(s), 3),
        }
        for s, c in ranked
    ]
    return {"ok": True, "query": query, "chunks": results}


def verify_citations(answer: str, retrieved_citations: list[str]) -> dict:
    found = re.findall(r"\[(doc\d+#\d+)\]", answer or "")
    invalid = [c for c in found if c not in retrieved_citations]
    return {
        "ok": bool(found) and not invalid,
        "has_citations": bool(found),
        "found_citations": found,
        "invalid_citations": invalid,
    }
