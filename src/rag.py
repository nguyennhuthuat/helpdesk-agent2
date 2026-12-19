import re
import unicodedata
from pathlib import Path

from rank_bm25 import BM25Okapi

POLICIES_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"
# Điểm BM25 tối thiểu của đoạn đứng đầu; thấp hơn coi như câu hỏi không liên quan chính sách
MIN_TOP_SCORE = 3.0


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


def _strip_accents(text: str) -> str:
    """'Đổi trả' -> 'doi tra'."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _index_tokens(text: str) -> list[str]:
    """Lưu cả từ có dấu và không dấu, để khách gõ kiểu nào cũng tìm được."""
    return _tokenize(text) + _tokenize(_strip_accents(text))


CHUNKS = build_index()
if not CHUNKS:
    raise RuntimeError(f"Không tìm thấy file chính sách nào trong {POLICIES_DIR}")
BM25 = BM25Okapi([_index_tokens(c["text"]) for c in CHUNKS])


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
        if s > 0
    ]
    if not results or results[0]["score"] < MIN_TOP_SCORE:
        return {
            "ok": False,
            "error": "no_match",
            "hint": "Không tìm thấy chính sách liên quan. Hãy hỏi lại khách hoặc chuyển nhân viên.",
        }
    return {"ok": True, "query": query, "chunks": results}


def verify_citations(answer: str, retrieved_citations: list[str]) -> dict:
    # Nhận cả dạng gộp [doc1#1, doc1#2] lẫn dạng đơn [doc1#1]
    found = []
    for group in re.findall(r"\[([^\[\]]*doc\d+#\d+[^\[\]]*)\]", answer or ""):
        found.extend(re.findall(r"doc\d+#\d+", group))
    invalid = [c for c in found if c not in retrieved_citations]
    return {
        "ok": bool(found) and not invalid,
        "has_citations": bool(found),
        "found_citations": found,
        "invalid_citations": invalid,
    }
