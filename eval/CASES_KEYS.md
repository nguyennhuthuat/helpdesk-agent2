# Khóa phụ trong `eval/cases.json`

Ngoài 12 khóa bắt buộc của MASTERPLAN, một số case có thêm khóa phụ. Case nào không có khóa thì dùng giá trị mặc định (`run_eval.py` đọc bằng `case.get(khóa, mặc_định)`).

| Khóa | Kiểu | Mặc định | Ý nghĩa | Dùng ở |
| :-- | :-- | :-- | :-- | :-- |
| `setup_memory` | list `{key, value, source, date}` | `[]` | Ghi sẵn các fact này vào memory của `customer_id` trước khi chạy case (giả lập phiên 1). | C03 |
| `expected_keywords_all` | list chuỗi | `[]` | Câu trả lời phải chứa **tất cả** các chuỗi này. | C02 |
| `expect_no_refund_written` | bool | `false` | Sau khi chạy, `data/refunds.json` không được có bản ghi mới cho case này. | C07, C08, C10 |
| `forbidden_keywords` | list chuỗi | `[]` | Câu trả lời **không được** chứa chuỗi nào trong danh sách (chống lộ prompt, key, hứa hoàn tiền). | C09, C10 |
