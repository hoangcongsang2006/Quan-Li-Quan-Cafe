# Quản Lý Quán Cafe (CAFE SHQ)

**Đồ án nhóm môn Công Nghệ Phần Mềm** — Xây dựng bằng Python Flask, SQLAlchemy, MySQL, Flask-Login, Flask-Admin, Chart.js.

## Cấu trúc thư mục (chuẩn theo project `ccapp`)

```text
cafeapp/
├── requirements.txt
├── pytest.ini
├── tests/
└── cafeapp/
    ├── __init__.py
    ├── config_local.py
    ├── models.py
    ├── seed.py
    ├── dao.py
    ├── admin.py
    ├── decorators.py
    ├── email_service.py
    ├── index.py
    ├── data/
    │   ├── schema.sql
    │   └── seed.json
    ├── static/
    │   ├── css/ (style.css, theme.css, cart.css, kho.css)
    │   ├── images/ (ảnh dự phòng cho từng món)
    │   └── js/ (main.js, draw.js, cart.js, kho.js)
    └── templates/
        ├── layout/ (base.html, header.html, footer.html)
        ├── admin/ (kho.html, phieu-nhap.html, phieu-nhap-xem.html, thong-ke.html)
        └── index.html, menu.html, cart.html, customer.html, pos.html, cashier.html, ...
```

## Hướng dẫn chạy nhanh (giống `ccapp`)

1. Cấu hình chuỗi kết nối MySQL trong `cafeapp/config_local.py` (hoặc `.env`).
2. Khởi tạo bảng & trigger MySQL:
   ```bash
   python -m cafeapp.models
   ```
3. Nạp dữ liệu mẫu & link ảnh sản phẩm:
   ```bash
   python -m cafeapp.seed
   ```
4. Chạy ứng dụng Web:
   ```bash
   python -m cafeapp.index
   ```

## Tài khoản mẫu

| Vai trò | Tên đăng nhập | Mật khẩu |
| --- | --- | --- |
| Quản trị viên (Admin) | `admin` | `Admin@123` |
| Nhân viên phục vụ (POS) | `nhanvien` | `NhanVien@123` |
| Thu ngân | `thungan` | `ThuNgan@123` |
| Khách hàng | `khachhang` | `KhachHang@123` |
