import json
from pathlib import Path

from src.rag import search_policy

ROOT = Path(__file__).resolve().parent.parent
cases = json.loads((ROOT / "eval" / "rag_golden.json").read_text(encoding="utf-8"))
rows = []
for case in cases:
    top3 = [c["citation"] for c in search_policy(case["question"], top_k=3)["chunks"]]
    hit = any(e in top3 for e in case["expected_citations"])
    rows.append({**case, "retrieved": top3, "hit": hit})
    print(
        case["id"],
        "HIT " if hit else "MISS",
        "cần",
        case["expected_citations"],
        "tìm được",
        top3,
    )

hits = sum(r["hit"] for r in rows)
print(f"Recall@3 = {hits}/{len(rows)} = {hits / len(rows):.1%}")
out = ROOT / "runs" / "rag_eval.json"
out.parent.mkdir(exist_ok=True)
result = {
    "recall_at_3": hits / len(rows),
    "hits": hits,
    "total": len(rows),
    "cases": rows,
}
out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
