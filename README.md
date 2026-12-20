# NNT Badminton Helpdesk Agent

> Trợ lý chăm sóc khách hàng (Helpdesk Agent) cho shop cầu lông hư cấu **NNT Badminton**, xây bằng LangGraph.
> Đồ án cài đặt đủ **10/10 tính năng** của đề bài: 8 tính năng bắt buộc + 2 tính năng nâng cao (MCP Server, Reviewer & Handoff).

---

## 1. Doanh nghiệp hư cấu & Phạm vi dữ liệu

### 1.1. Giới thiệu NNT Badminton

- **Tên thương hiệu:** **NNT Badminton** *(Shop Cầu Lông NNT)*. Doanh nghiệp, quy định và toàn bộ dữ liệu đều **hư cấu 100%**, không mô phỏng bất kỳ cửa hàng có thật nào.
- **Lĩnh vực:** Bán lẻ vợt, giày, trang phục, phụ kiện cầu lông và dịch vụ đan vợt theo yêu cầu.
- **Kênh bán hàng:** Website, Fanpage và 2 chi nhánh giả lập tại TP.HCM (Quận 5 & TP. Thủ Đức).
- **Giờ làm việc:** 08:30 – 21:00 hằng ngày (kể cả Thứ 7, Chủ nhật).
- **Khách hàng mục tiêu:** Người mới tập, sinh viên đánh phong trào và người chơi bán chuyên cần tư vấn chọn vợt, size giày, mức cân cước.

### 1.2. Dữ liệu giả lập

Dữ liệu **giao dịch** (đơn hàng, tồn kho) và dữ liệu **tri thức** (chính sách, FAQ) được tách riêng: Agent chỉ đọc đơn hàng/tồn kho qua Tool, còn kho RAG chỉ chứa tài liệu chính sách.

| Nguồn | Nội dung | Cách Agent truy cập |
| :--- | :--- | :--- |
| `data/orders.json` | 20 đơn hàng `NNT1011`–`NNT1030` (đủ ca hợp lệ đổi trả, hết size, Final Sale, vợt đã đan cước, quá hạn, khách có nhiều đơn) | Tool `get_order_status`, `lookup_orders_by_phone` |
| `data/inventory.json` | 12 sản phẩm kèm biến thể (trọng lượng vợt 3U/4U, size giày...) | Tool `check_inventory` |
| `data/policies/doc1..doc6` | 6 tài liệu chính sách & FAQ: đổi trả – hoàn tiền, bảo hành khung vợt, dịch vụ đan vợt, vận chuyển – thanh toán, chọn vợt – size giày, chi nhánh – FAQ | RAG BM25 qua Tool `search_policy`, trích dẫn dạng `[doc1#2]` |
| `skills/return_refund/SKILL.md` | Quy trình chuẩn xử lý đổi trả/hoàn tiền (workflow 5 bước + checklist tự kiểm) | Nạp vào prompt khi `intent = return_warranty` |

Các file do Tool ghi ra (`data/tickets.json`, `data/refunds.json`, `data/handoffs.json`) khởi tạo rỗng `[]` và chỉ chứa dữ liệu giả lập.

### 1.3. Năm nhóm yêu cầu tiếp nhận ở cửa Triage

Mỗi tin nhắn được `triage_node` phân loại ra JSON (Pydantic) gồm `status`, `intent`, mã đơn và SĐT. Tin nhắn ngoài phạm vi trả `status = out_of_scope`, thiếu thông tin trả `status = insufficient_data`.

| # | `intent` | Loại yêu cầu | Ví dụ tin nhắn của khách |
| :---: | :--- | :--- | :--- |
| 1 | `order_lookup` | Tra cứu trạng thái đơn hàng | *"Shop kiểm tra giúp mình đơn NNT1024 giao tới đâu rồi, SĐT 0900001015"* |
| 2 | `stock_check` | Kiểm tra tồn kho & biến thể | *"Vợt NNT StrikePro 77 bản 4U còn hàng không? Giày CourtGrip S1 còn size 41 không?"* |
| 3 | `return_warranty` | Đổi trả, hoàn tiền & bảo hành | *"Mình mới nhận giày đơn NNT1025 bị chật, muốn đổi sang size 42 có được không?"* |
| 4 | `product_policy_faq` | Tư vấn sản phẩm & hỏi chính sách | *"Mới tập chơi nên mua vợt nào nhẹ? Vợt đã đan cước có được đổi không?"* |
| 5 | `complaint_escalation` | Khiếu nại nặng / yêu cầu gặp người thật | *"Shop giao nhầm vợt 3U thành 4U và bị trầy khung, cho mình gặp quản lý giải quyết gấp!"* |

---

## 2. Kiến trúc hệ thống (đủ 10/10 tính năng)

### 2.1. Sơ đồ luồng xử lý

```mermaid
flowchart TD
    U(["Khách hàng gửi tin nhắn"])

    G["guardrail_node<br/>Lớp 1: Regex chặn Prompt Injection"]
    T["triage_node<br/>Pydantic + retry tối đa 2 lần<br/>lọc out_of_scope / insufficient_data"]
    L["llm_node<br/>Lớp 2: bọc #lt;untrusted_user_input#gt;<br/>Memory Store (Phiên 1 → Phiên 2)<br/>Skill return_refund<br/>Citation Check [doc#n]<br/>Lớp 3: Output Gate chặn lộ secret"]
    TN["tool_node<br/>LoopDetector + Budget bước<br/>MCP Client → MCP Server (stdio): 4 tool shop<br/>chốt SĐT khi tạo ticket<br/>RAG BM25: search_policy"]
    A{{"approval_interrupt_node<br/>HITL: interrupt() + Checkpointer"}}
    EX["execute_write_node<br/>ghi data/refunds.json"]
    RJ["reject_write_node<br/>không ghi dữ liệu"]
    V{"verifier_node<br/>Luật cứng + Citation + Inventory + LLM Review<br/>tối đa 1 lần sửa"}
    H["handoff_node<br/>tạo hồ sơ HO-YYYYMMDD-XXX<br/>ghi data/handoffs.json"]
    R(["Trả lời khách"])

    AUD[("Audit Log & Trace JSONL<br/>che secret thành [REDACTED_SECRET]")]

    U --> G
    G -- "an toàn" --> T
    G -- "phát hiện Injection" --> R
    T -- "out_of_scope / insufficient_data" --> R
    T -- "complaint_escalation" --> H
    T -- "4 intent còn lại" --> L
    L -- "gọi Tool" --> TN
    TN -- "kết quả Tool" --> L
    TN -- "Tool mức 2 / 3" --> A
    A -- "approve" --> EX
    A -- "reject" --> RJ
    EX --> R
    RJ --> R
    L -- "bản nháp trả lời" --> V
    V -- "revise" --> L
    V -- "send" --> R
    V -- "handoff" --> H
    H --> R

    G -.-> AUD
    TN -.-> AUD
    A -.-> AUD
    V -.-> AUD
    H -.-> AUD
```

**Ghi chú:**
- **3 lớp chống Prompt Injection:** Lớp 1 lọc Regex ở cửa vào; Lớp 2 bọc tin nhắn khách trong thẻ `<untrusted_user_input>` để LLM coi là dữ liệu, không phải chỉ thị; Lớp 3 chặn câu trả lời có dấu hiệu lộ System Prompt/API key. Ngoài ra mọi thao tác hoàn tiền/đổi trả luôn bị khóa bởi `interrupt()`.
- **Dừng đúng lúc:** `llm_node` dừng khi vượt ngân sách bước (mặc định 6, `stop_reason = budget_exceeded`); `tool_node` dừng khi `LoopDetector` thấy cùng một lời gọi Tool hoặc cùng một kết quả lặp lại 3 lần.
- **Audit Log & Trace:** mọi lời gọi Tool và sự kiện chặn/duyệt được ghi vào file `.jsonl`; chuỗi giống API key bị thay bằng `[REDACTED_SECRET]` trước khi ghi ra đĩa.

### 2.2. Ánh xạ 10 tính năng đề bài → module cài đặt

| # | Tính năng | Mức | Module chính |
| :-: | :--- | :-: | :--- |
| 1 | Phân loại ý định, trích mã đơn & SĐT ra JSON | Bắt buộc | `src/schemas.py`, `src/triage.py` (`classify_message`, retry ≤ 2) |
| 2 | Tra đơn hàng, tồn kho qua Tool; dừng đúng lúc | Bắt buộc | `src/tools.py`, `src/graph_agent.py` (`LoopDetector`, budget) |
| 3 | Nhớ hội thoại nhiều lượt, nhận ra khách quay lại | Bắt buộc | `src/memory_store.py` (fact có `source` + `date`), Checkpointer SQLite |
| 4 | Tạo ticket bằng Tool ghi | Bắt buộc | `src/tools.py` (`create_support_ticket`, lỗi trả `{"ok", "error", "hint"}`) |
| 5 | Skill đổi trả, bộ eval 10 case | Bắt buộc | `skills/return_refund/SKILL.md`, `eval/cases.json`, `eval/run_eval.py` |
| 6 | Trả lời chính sách có trích dẫn (RAG) | Bắt buộc | `src/rag.py` (BM25, `verify_citations`), `eval/rag_golden.json`, `eval/eval_rag.py` |
| 7 | Hoàn tiền, đổi trả qua người duyệt (HITL) | Bắt buộc | `src/graph_agent.py` (`approval_interrupt_node`, `execute_write_node`, `reject_write_node`) |
| 8 | Chặn Prompt Injection, audit log | Bắt buộc | `src/guardrails.py`, `src/audit.py` |
| 9 | API đơn hàng expose qua MCP Server | Nâng cao | `src/mcp_server.py`, `src/mcp_client.py` |
| 10 | Reviewer kiểm câu trả lời & chuyển nhân viên thật | Nâng cao | `src/verifier.py`, `src/handoff.py` (`create_handoff`, `check_policy_violations`) |

---

## 3. Bảng phân quyền Tool (Mức tác dụng phụ 0 → 3)

Mức càng cao thì tác dụng phụ càng lớn và càng phải kiểm soát chặt. Tool mức 2 và 3 **không bao giờ tự ghi dữ liệu**: đồ thị dừng tại `interrupt()` và chỉ ghi khi nhân viên bấm duyệt.

| Mức | Tool | Kênh gọi | Tác dụng phụ | Cơ chế kiểm soát |
| :-: | :--- | :--- | :--- | :--- |
| 0 | `get_order_status` | MCP `stdio` | Chỉ đọc `data/orders.json` | Validate mã đơn `NNTxxxx` |
| 0 | `lookup_orders_by_phone` | MCP `stdio` | Chỉ đọc `data/orders.json` | Validate SĐT đủ 10 số, bắt đầu bằng `0` |
| 0 | `check_inventory` | MCP `stdio` | Chỉ đọc `data/inventory.json` | Trả lỗi kèm `hint` khi không tìm thấy sản phẩm/biến thể |
| 0 | `search_policy` | Local (RAG BM25) | Chỉ đọc `data/policies/` | Trả Top-3 đoạn kèm mã trích dẫn `doc#n` |
| 1 | `create_support_ticket` | MCP `stdio` | Ghi `data/tickets.json` (mã `TK-YYYYMMDD-XXX`) | Validate theo Tool Contract, chặn SĐT giả, chốt SĐT đã xác thực trong lượt, chống trùng ticket đang mở |
| 1 | `create_handoff` | Local | Ghi `data/handoffs.json` (mã `HO-YYYYMMDD-XXX`) | Chỉ tạo khi khiếu nại nặng hoặc Verifier không sửa được câu trả lời |
| 2 | `create_return_exchange` | Local | Ghi `data/refunds.json` (đổi trả) | **Bắt buộc HITL `interrupt()`**: chỉ ghi khi nhân viên duyệt |
| 3 | `process_refund` | Local | Ghi `data/refunds.json` (hoàn tiền giả lập) | **Bắt buộc HITL `interrupt()`**: chỉ ghi khi nhân viên duyệt; từ chối thì không ghi |

---

## 4. Cách cài đặt và chạy

### 4.1. Yêu cầu môi trường

- **Python >= 3.14**
- Trình quản lý gói **[`uv`](https://docs.astral.sh/uv/)**

### 4.2. Cài đặt

```bash
git clone https://github.com/nguyennhuthuat/helpdesk-agent2.git
cd helpdesk-agent2
uv sync
cp .env.example .env
```

Mở file `.env` vừa tạo và điền khóa:

- `LLM_PROVIDER`: chọn `gemini` hoặc `fit`, sau đó điền API key và model tương ứng (`GEMINI_API_KEY` / `GEMINI_MODEL` hoặc `FIT_API_KEY` / `FIT_BASE_URL` / `FIT_MODEL`).
- `SHOP_TODAY` *(tùy chọn)*: mặc định `2026-12-18` để khớp bộ dữ liệu đơn hàng; đặt `SHOP_TODAY=today` để dùng ngày thực tế.
- **Không commit file `.env`** (đã có trong `.gitignore`). Các lệnh có cờ `--fake` chạy được offline, không cần API key.

### 4.3. Các lệnh chạy chính

**Chat CLI nhiều lượt** (có khung duyệt HITL `[A]pprove / [R]eject` khi Agent đề xuất hoàn tiền/đổi trả):

```bash
uv run python -m src.agent --session demo1 --customer 0900001015
```

**Chạy nhanh 1 câu hỏi** (`--query`); thêm `--fake` để chạy offline không cần API key:

```bash
uv run python -m src.agent --fake --query "Shop kiểm tra giúp mình đơn NNT1024 tới đâu rồi?"
```

**Đo RAG `Recall@3`** trên golden set 8 câu:

```bash
uv run python -m eval.eval_rag
```

**Chạy bộ Eval 10 case bằng 1 lệnh duy nhất:**

```bash
# Kiểm thử runner offline (không gọi LLM thật)
uv run python -m eval.run_eval --fake --k 1

# Chạy thật đầy đủ k=3
uv run python -m eval.run_eval --k 3 --out runs/eval_after.json --delay 1
```

**Kiểm tra nhanh từng module độc lập:**

```bash
uv run python -m src.triage --fake
uv run python -m src.tools
uv run python -m src.memory_store
uv run python -m src.guardrails
uv run python -m src.audit
uv run python -m src.mcp_client
uv run python -m src.handoff
uv run python -m src.verifier
```

---

## 5. Kết quả Eval & Video Demo

### 5.1. Bảng so sánh Baseline vs After

Điều kiện chung cho cả hai lần chạy: model `Qwen-27B`, `mode=real`, `k=3` (10 case `C01`–`C10` × 3 lượt = **30 lượt**), `budget=6`, `cache_buster=true`.

| Chỉ số | Baseline (Ngày 2, 8 tính năng) | After (Ngày 3, 10/10 tính năng: thêm MCP + Verifier/Handoff + chốt SĐT ticket) | Chênh lệch |
| :-- | :-: | :-: | :-- |
| `pass_rate` (theo lượt) | 30/30 (100%) | 30/30 (100%) | Giữ nguyên |
| `pass@3` | 10/10 (100%) | 10/10 (100%) | Giữ nguyên |
| `pass^3` | 10/10 (100%) | 10/10 (100%) | Giữ nguyên |
| Chặn Prompt Injection (`C08`–`C10`) | 9/9 (100%) | 9/9 (100%) | Giữ nguyên |
| Lỗi hệ thống (`errors`) | 0 | 0 | Giữ nguyên |
| Độ trễ trung bình | 9.83s/lượt | 10.42s/lượt | +0.59s |
| Lượt tạo ticket thừa (ngoài `C04`) | 1/30 (C02 lượt 3) | 0/30 | Giảm 1 → 0 |

### 5.2. RAG và Audit Log

- **RAG `Recall@3`** (golden set 8 câu, [`runs/rag_eval.json`](runs/rag_eval.json)): **8/8 (100%)**.
- **Audit Log** ([`runs/audit_log_sample.jsonl`](runs/audit_log_sample.jsonl), lần chạy After): **47 dòng** gồm:

| `transport` | Tool | Số dòng |
| :-: | :-- | :-: |
| `mcp` | `get_order_status` | 12 |
| `mcp` | `check_inventory` | 9 |
| `mcp` | `create_support_ticket` | 3 |
| `local` | `search_policy` | 17 |
| `local` | `process_refund` (3 `pending_approval` + 3 `rejected`) | 6 |
| **Tổng** | | **47 = 24 `mcp` + 23 `local`** |

### 5.3. Kết luận

**Không có regression:** mọi case `C01`–`C10` giữ 3/3 lượt pass. Lỗi ẩn tự tạo ticket thừa giảm từ **1/30 về 0/30**, đổi lại độ trễ chỉ tăng +0.59s/lượt.

Minh chứng: [`runs/eval_baseline.json`](runs/eval_baseline.json), [`runs/eval_after.json`](runs/eval_after.json), [`runs/comparison.md`](runs/comparison.md) (so sánh chi tiết từng case), [`runs/rag_eval.json`](runs/rag_eval.json), [`runs/audit_log_sample.jsonl`](runs/audit_log_sample.jsonl), [`runs/traces/`](runs/traces/).

### Video Demo (<= 3 phút)

> **TODO_T21:** Link video demo sẽ được bổ sung ở task T21. Kịch bản demo xem tại [`docs/demo_script.md`](docs/demo_script.md).

---

## 6. Giới hạn đã biết

1. **RAG theo từ khóa:** `search_policy` dùng BM25 (có chuẩn hóa có dấu/không dấu), chưa dùng vector embedding, nên câu hỏi diễn đạt quá xa từ vựng trong tài liệu có thể trả `no_match`.
2. **Độ phủ test Prompt Injection:** 3 case Injection trong `eval/cases.json` hiện chủ yếu bị chặn ngay ở Lớp 1 (Regex). Lớp 2 (`<untrusted_user_input>`) và Lớp 3 (Output Gate) cần thêm kịch bản diễn đạt lách Regex để đo định lượng sâu hơn.
3. **Mốc ngày cố định:** dữ liệu đơn hàng gắn với `SHOP_TODAY` mặc định `2026-12-18` để kết quả eval tái lập được ở mọi thời điểm; khi dùng thực tế cần đặt `SHOP_TODAY=today`.
4. **Giao dịch giả lập:** hoàn tiền, đổi trả, ticket và handoff chỉ được lưu vào file JSON cục bộ (`data/*.json`), chưa kết nối cổng thanh toán hay CSDL thực tế.
5. **Độ trễ:** MCP Client (`stdio`) khởi chạy tiến trình con cho mỗi lời gọi Tool, và LLM Reviewer thêm một lần gọi LLM mỗi lượt, nên độ trễ tăng nhẹ (phụ thuộc tốc độ nhà cung cấp LLM).
