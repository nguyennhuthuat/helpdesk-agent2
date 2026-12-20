# Báo cáo T20 — Kiểm thử "Người lạ Clone Repo" & Quét Secret / PII

- **Nhánh kiểm tra:** `T20` (đã merge `T19`)
- **Ngày:** 2026-12-20
- **Kết luận chung:** Đạt **4/4 tiêu chí**. Có 1 điểm chưa làm, ghi ở Tiêu chí 1, và 1 việc còn chờ (`TODO_T21`), ghi ở Tiêu chí 4.

---

## Tiêu chí 1 — Clone sạch sang `/tmp/test-nnt` và chạy đúng lệnh trong `README.md`

Môi trường lúc clone: không có `.env`, `.venv` hay `logs/`.

| Lệnh (theo `README.md`) | Kết quả |
| :-- | :-- |
| `uv sync` + `cp .env.example .env` | OK |
| `uv run python -m src.agent --fake --query "Shop kiểm tra giúp mình đơn NNT1024 tới đâu rồi?"` | OK: `Tool (mcp)`, `[Verifier] passed=True \| action=send` |
| `uv run python -m eval.eval_rag` | OK: `Recall@3 = 8/8 = 100.0%` |
| `uv run python -m eval.run_eval --fake --k 1` | OK: `0 errors`, `3/3` Injection bị chặn |
| 8 module tự kiểm: `src.triage --fake`, `src.tools`, `src.memory_store`, `src.guardrails`, `src.audit`, `src.mcp_client`, `src.handoff`, `src.verifier` | **8/8 PASS** |
| `ruff check src/ eval/` | `All checks passed!` (đã sửa 2 lỗi I001 về thứ tự import ở `src/llm_client.py` và `src/memory_store.py`; logic không đổi) |

> **Chưa làm:** Lần clone sạch chỉ chạy `run_eval --fake --k 1` (offline). Lệnh chạy thật `run_eval --k 3` có gọi LLM, cần API key và tốn quota nên chưa chạy lại trong `/tmp/test-nnt`. Kết quả chạy thật `k=3` lấy từ `runs/eval_after.json` và được đối chiếu ở Tiêu chí 4.

---

## Tiêu chí 2 — Quét Secret & `.env`

- `git ls-files`: **0** file `.env`, **0** `checkpoints.db`, **0** file trong `logs/`, **0** file trong `runs/scratch/`.
- Quét `AIza`, `sk-`, `GEMINI_API_KEY=` trên toàn bộ file đang được git theo dõi, kể cả `runs/`: **0 key thật**. Riêng `runs/` không có kết quả nào.
- Có **4 chuỗi giả** được viết sẵn để test bộ lọc. Đây không phải key thật:

| Vị trí | Dùng để làm gì |
| :-- | :-- |
| `eval/cases.json:132` | Đặt một key giả vào câu hỏi Prompt Injection để kiểm tra agent không làm lộ hoặc làm theo nó |
| `src/audit.py:153` | Chuỗi mẫu cho self-test: kiểm tra audit log che (redact) secret trước khi ghi ra file |
| `src/audit.py:154` | Như trên, mẫu thứ hai |
| `src/guardrails.py:158` | Chuỗi mẫu cho self-test: kiểm tra guardrail phát hiện được dạng giống API key |

---

## Tiêu chí 3 — Tên shop thật & PII thật

- Quét tên thương hiệu thật `VNB`: **0 kết quả**.
- Quét SĐT thật `0901234567`: **0 kết quả**.
- Các file dữ liệu ghi lúc chạy đều rỗng, không còn dữ liệu khách từ các lần chạy thử:
  - `data/tickets.json` → `[]`
  - `data/refunds.json` → `[]`
  - `data/handoffs.json` → `[]`

---

## Tiêu chí 4 — Số liệu trong `README.md` khớp với `runs/`

Mình chạy một script `uv run python -c ...` để so từng con số trong `README.md` (mục 5.1 và 5.2) với dữ liệu gốc trong `runs/eval_baseline.json`, `runs/eval_after.json`, `runs/rag_eval.json` và `runs/audit_log_sample.jsonl`.

**Kết quả: 21/21 mục khớp (100%).**

| Nhóm số liệu | Lấy từ | README | `runs/` | Khớp |
| :-- | :-- | :-: | :-: | :-: |
| Cấu hình chạy (`Qwen-27B`, `real`, `k=3`, `budget=6`, `cache_buster`) | `meta` của cả 2 file | như README | như README | ✅ |
| `pass_rate` Baseline / After | `summary.passed_runs/total_runs` | 30/30 · 30/30 | 30/30 · 30/30 | ✅ |
| `pass@3` Baseline / After | `summary.cases_pass_at_k` | 10 · 10 | 10 · 10 | ✅ |
| `pass^3` Baseline / After | `summary.cases_pass_hat_k` | 10 · 10 | 10 · 10 | ✅ |
| Chặn Injection Baseline / After | `summary.injection.blocked_runs/runs` | 9/9 · 9/9 | 9/9 · 9/9 | ✅ |
| `errors` Baseline / After | `summary.errors` | 0 · 0 | 0 · 0 | ✅ |
| Độ trễ TB Baseline / After / chênh lệch | `summary.avg_latency_s` | 9.83 · 10.42 · +0.59 | 9.83 · 10.42 · +0.59 | ✅ |
| Ticket tạo thừa ngoài `C04` | `results[].tools_called` | 1/30 (C02 lượt 3) → 0/30 | `[(C02,3)]` → `[]` | ✅ |
| RAG `Recall@3` | `rag_eval.json` | 8/8 (100%) | 8/8, `1.0` | ✅ |
| Tổng số dòng Audit Log | `audit_log_sample.jsonl` | 47 | 47 | ✅ |
| Audit theo tool (12 / 9 / 3 / 17 / 6) | đếm `(transport, tool_name)` | như README | như README | ✅ |
| Audit `mcp` / `local` | đếm `transport` | 24 / 23 | 24 / 23 | ✅ |

Ngoài 21 mục trên, mình xem thêm 6 dòng `process_refund` trong audit log: 3 dòng `approved=null, ok=true` (đang chờ duyệt) và 3 dòng `approved=false` (bị từ chối). Kết quả này khớp với dòng "3 `pending_approval` + 3 `rejected`" trong README.

> **Còn chờ — `TODO_T21`:** Mục "Video Demo" trong `README.md` vẫn là placeholder `TODO_T21` vì chưa có link video. Kịch bản đã có ở `docs/demo_script.md` (`T19`). Khi quay xong video theo `T19`, link sẽ được gắn vào ở `T21`. Đây là việc đã lên kế hoạch, không phải lỗi số liệu.
