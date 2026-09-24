# Graduation Thesis Report

LaTeX source for the graduation thesis:

**Đánh giá độ bền vững của các mô hình phát hiện ngôn ngữ độc hại tiếng Việt trước các biến thể ngôn ngữ không chuẩn trên mạng xã hội**

## Cách làm việc

- **Viết và chỉnh sửa báo cáo trực tiếp trên Overleaf.**
- Overleaf là bản báo cáo mới nhất của nhóm.
- Không chỉnh sửa song song file `.tex` ở local/GitHub để tránh lệch phiên bản.
- Khi hoàn thành một mốc quan trọng, Giang sẽ tải source từ Overleaf về và commit vào thư mục `thesis/` trên GitHub để lưu trữ.

## Structure

- `main.tex`: file chính
- `chapters/`: các chương của khóa luận
- `figures/`: hình ảnh và logo
- `references.bib`: tài liệu tham khảo

## Compiler

Project sử dụng:

- **XeLaTeX**
- **BibTeX**

Trên Overleaf:

`Settings → Compiler → XeLaTeX`

## Nếu mở bằng VS Code

Cài extension:

- **LaTeX Workshop** — James Yu

Máy cần có LaTeX distribution, ví dụ:

- MiKTeX

Sau đó có thể:

- Build LaTeX: `Ctrl + Alt + B`
- Xem PDF: `Ctrl + Alt + V`

Lưu ý: project sử dụng **XeLaTeX**, không dùng pdfLaTeX.

## GitHub

GitHub dùng để:

- lưu source code nghiên cứu;
- lưu rules, experiments và results;
- backup các phiên bản/milestone của báo cáo.

Không dùng GitHub làm nơi viết báo cáo hằng ngày.
