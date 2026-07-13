# Tài liệu Thiết kế: Tối giản hóa Giao diện Chat (Phong cách Gemini)

Tài liệu này đặc tả các thay đổi về mặt thiết kế giao diện (UI) và trải nghiệm người dùng (UX) cho màn hình chat của HistoriAI nhằm đạt được sự gọn gàng, tinh tế và tối giản tương tự Google Gemini.

## 1. Mục tiêu & Định hướng
- **Tối giản hóa trang chào mừng (Empty State)**: Loại bỏ các thành phần rườm rà (thẻ quy trình RAG, logo lớn, danh sách câu hỏi gợi ý lớn) để màn hình thoáng đãng.
- **Tích hợp khung nhập liệu (Input Bar)**: Hợp nhất bộ chọn mô hình (Model Selector) và bộ lọc RAG nâng cao vào trong khung nhập liệu dạng viên thuốc (pill-shaped).
- **Trải nghiệm mượt mà**: Hiệu ứng chuyển dịch nền (gradient) tinh tế và chuyển động mượt mà khi bắt đầu cuộc trò chuyện.

## 2. Chi tiết các thay đổi thiết kế

### 2.1. Trang chào mừng tối giản (Empty State)
- **Vị trí**: `apps/web/src/pages/ChatPage.tsx` -> thành phần `EmptyState`.
- **Bố cục & Styling**:
  - Loại bỏ hoàn toàn component `<SpikeMarkLogo size={48} />` ở trung tâm trang chào mừng.
  - Loại bỏ đoạn mô tả MVP ngắn: *"MVP seminar tập trung vào Agentic RAG..."*.
  - Loại bỏ hoàn toàn mảng thẻ quy trình `<div aria-label="Luồng demo MVP">...</div>`.
  - Loại bỏ mảng câu hỏi gợi ý nhanh `SUGGESTED_PROMPTS` dạng pills.
  - Thêm tiêu đề chào mừng lớn ở chính giữa:
    ```tsx
    <h2 className="text-[32px] sm:text-[40px] font-sans font-normal tracking-tight text-[#2d2a26] dark:text-stone-200 mb-8 animate-fade-in">
      {user?.username ? `Đến lượt bạn rồi, ${user.username} thân mến!` : "Chào mừng đến với HistoriAI"}
    </h2>
    ```
- **Nền Gradient**:
  - Cập nhật màu nền trang chào mừng và trang chat bằng gradient dịu mắt.
  - Sử dụng gradient radial/linear mềm mại (`bg-gradient-to-tr from-[#f9f8f6] via-[#f3f6f7] to-[#ecf3f5]` ở chế độ sáng và tương ứng ở chế độ tối).

### 2.2. Khung nhập liệu tích hợp (Pill Input Bar)
- **Vị trí**: `apps/web/src/pages/ChatPage.tsx` -> thành phần `InputBar`.
- **Cấu trúc lại hàng ngang**:
  - Hộp nhập liệu có viền bo tròn hoàn toàn `rounded-[28px]`, nền trắng hoặc mờ kính, đổ bóng nhẹ.
  - **Trái (Công cụ đính kèm & Bộ lọc)**:
    - Nút đính kèm tệp (`Paperclip` icon) được giữ nguyên.
    - Thêm nút bộ lọc nâng cao (`Sliders` hoặc `Search` icon) kế bên để bật/tắt bộ lọc RAG.
    - Popover bộ lọc RAG sẽ hiển thị dạng thẻ nhỏ bay phía trên khung chat thay vì hiển thị trực tiếp chen chúc.
  - **Giữa (Văn bản)**:
    - Textarea tự giãn chiều cao, bỏ toàn bộ border và focus ring, placeholder: *"Hỏi HistoriAI..."*.
  - **Phải (Bộ chọn mô hình & Nút Gửi)**:
    - **Nút chọn mô hình (Model Selector Button)**:
      - Thiết kế siêu nhỏ gọn, hiển thị tên mô hình rút gọn (ví dụ: `qwen3.7-max` hiển thị là `Qwen 3.7`, `gemini-1.5-pro` là `Gemini 1.5 Pro`).
      - Đi kèm icon mũi tên xuống `ChevronDown` siêu nhỏ.
      - Click vào sẽ mở popover danh sách nhà cung cấp và mô hình bay lên trên khung chat.
    - **Nút gửi tin nhắn (Send Button)**:
      - Nút tròn tối giản nằm sát cạnh nút chọn mô hình.

### 2.3. Điều chỉnh Popover chọn mô hình
- Thay đổi thuộc tính định vị của dropdown chọn mô hình thành `absolute bottom-full mb-3 right-0` để popover mở rộng hướng lên trên từ nút chọn mô hình bên trong khung chat, tránh bị lệch bố cục hoặc bị tràn khỏi khung nhìn.

## 3. Kế hoạch xác thực (Verification)
- **Xác thực giao diện**: Chạy thử dev server và kiểm tra giao diện trên cả màn hình desktop lẫn thiết bị di động (responsive).
- **Kiểm tra chức năng**:
  - Đảm bảo việc bấm chọn mô hình và cấu hình API Key trong popover hoạt động bình thường, ghi nhận chính xác vào `localStorage` và gửi sự kiện cập nhật cấu hình.
  - Xác nhận chức năng đính kèm tệp và kích hoạt bộ lọc nâng cao không bị ảnh hưởng sau khi cấu trúc lại vị trí các nút bấm.
  - Kiểm tra luồng gửi câu hỏi và chuyển cảnh từ Welcome State sang Chat Feed diễn ra mượt mà, không giật lag.
