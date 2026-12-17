# Bài tập Lab cá nhân: Xây dựng helpdesk Agent tối thiểu
> NNT Helpdesk Agent.
---

## 1. Giới thiệu chung về doanh nghiệp hư cấu

- **Tên thương hiệu:** **NNT Badminton** *(Shop Cầu Lông NNT)*
- **Lĩnh vực kinh doanh:** Bán lẻ dụng cụ, trang phục cầu lông chính hãng và cung cấp dịch vụ đan vợt theo yêu cầu (mô hình tương tự VNB, hoàn toàn hư cấu với quy định và dữ liệu riêng).
- **Kênh bán hàng:** Website, Fanpage, và 2 chi nhánh tại TP.HCM (Quận 5 & TP. Thủ Đức).
- **Giờ làm việc:** 08:30 – 21:00 hằng ngày (kể cả Thứ 7, Chủ nhật).
- **Khách hàng mục tiêu:** Người mới tập chơi, sinh viên đánh phong trào, và người chơi bán chuyên cần tư vấn chọn vợt, chọn size giày và đan cước đúng mức cân.

---

## 2. Năm loại yêu cầu khách hay gửi

Đây là 5 nhóm ý định chính mà **NNT Helpdesk Agent** sẽ tiếp nhận và phân loại ở cửa vào:

| # | Mã `intent` gợi ý | Loại yêu cầu | Ví dụ tin nhắn của khách |
| :---: | :--- | :--- | :--- |
| 1 | `order_lookup` | **Tra cứu trạng thái đơn hàng** | *"Shop kiểm tra giúp mình đơn NNT1024 giao tới đâu rồi, SĐT 0901234567"* |
| 2 | `stock_check` | **Kiểm tra tồn kho & biến thể** | *"Vợt NNT StrikePro 77 bản 4U còn hàng không? Giày CourtGrip S1 còn size 41 không?"* |
| 3 | `return_warranty` | **Đổi trả, hoàn tiền & bảo hành** | *"Mình mới nhận giày đơn NNT1025 bị chật, muốn đổi sang size 42 có được không?"* |
| 4 | `product_policy_faq` | **Tư vấn sản phẩm & hỏi chính sách** | *"Mới tập chơi nên mua vợt nào nhẹ? Vợt đã đan cước có được đổi không?"* |
| 5 | `complaint_escalation` | **Khiếu nại / ngoài phạm vi / gặp người thật** | *"Shop giao nhầm vợt 3U thành 4U và bị trầy khung, cho mình gặp quản lý giải quyết gấp!"* |

---
