-- Schema CSDL Quản lý quán cafe CAFE SHQ (MySQL 8.0.16+)
-- Lưu ý: Không chứa CREATE DATABASE / USE (được quản lý bởi lệnh init-db hoặc models.py)

-- 1. Quy định hệ thống
CREATE TABLE quydinh (
    maQD INT AUTO_INCREMENT PRIMARY KEY,
    phiPhucVu DECIMAL(5, 2) NOT NULL DEFAULT 5.00,
    soMonToiDa INT NOT NULL DEFAULT 10,
    CONSTRAINT chk_quydinh_phiphucvu CHECK (phiPhucVu >= 0 AND phiPhucVu <= 100),
    CONSTRAINT chk_quydinh_somontoida CHECK (soMonToiDa >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Người dùng & phân vai (Single-table inheritance trên cột vaiTro)
CREATE TABLE nguoidung (
    maND INT AUTO_INCREMENT PRIMARY KEY,
    tenDangNhap VARCHAR(100) NOT NULL UNIQUE,
    matKhau VARCHAR(255) NOT NULL,
    hoTen VARCHAR(120) NULL,
    email VARCHAR(150) UNIQUE,
    diaChi VARCHAR(255) NULL,
    vaiTro ENUM('NHAN_VIEN', 'THU_NGAN', 'KHACH_HANG', 'ADMIN') NOT NULL,
    soDienThoai VARCHAR(20) NULL,
    avatar VARCHAR(300) NULL,
    active TINYINT(1) NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Danh mục món ăn
CREATE TABLE danhmuc (
    maDM INT AUTO_INCREMENT PRIMARY KEY,
    tenDM VARCHAR(100) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. Món ăn (kèm cột hinhAnh lưu link ảnh đúng từng sản phẩm)
CREATE TABLE monan (
    maMon INT AUTO_INCREMENT PRIMARY KEY,
    tenMon VARCHAR(120) NOT NULL UNIQUE,
    donViTinh VARCHAR(50) NOT NULL,
    gia DECIMAL(12, 2) NOT NULL,
    hinhAnh VARCHAR(300) NULL DEFAULT 'https://images.unsplash.com/photo-1509042239860-f550ce710b93?auto=format&fit=crop&w=600&q=80',
    active TINYINT(1) NOT NULL DEFAULT 1,
    maDM INT NOT NULL,
    CONSTRAINT chk_monan_gia CHECK (gia > 0),
    CONSTRAINT fk_monan_danhmuc
        FOREIGN KEY (maDM) REFERENCES danhmuc(maDM)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 5. Hóa đơn
-- Lưu ý MySQL 8: Không đặt CHECK lên các cột FK có ON UPDATE CASCADE / ON DELETE SET NULL (maNV, maThuNgan, maKH, maQD);
-- Toàn bộ ràng buộc nghiệp vụ trên các cột này được kiểm tra bằng Stored Procedure & Trigger bên dưới.
CREATE TABLE hoadon (
    maHD INT AUTO_INCREMENT PRIMARY KEY,
    ngayLap DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    kenhBan ENUM('TAI_QUAN', 'ONLINE') NOT NULL DEFAULT 'TAI_QUAN',
    trangThai ENUM('NHAP', 'CHO_THANH_TOAN', 'DA_THANH_TOAN', 'HUY') NOT NULL DEFAULT 'NHAP',
    phiPhucVu DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    maQD INT NULL,
    maNV INT NULL,
    maThuNgan INT NULL,
    maKH INT NULL,
    CONSTRAINT chk_hoadon_phiphucvu CHECK (phiPhucVu >= 0 AND phiPhucVu <= 100),
    CONSTRAINT fk_hoadon_quydinh
        FOREIGN KEY (maQD) REFERENCES quydinh(maQD)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT fk_hoadon_nhanvien
        FOREIGN KEY (maNV) REFERENCES nguoidung(maND)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_hoadon_thungan
        FOREIGN KEY (maThuNgan) REFERENCES nguoidung(maND)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_hoadon_khachhang
        FOREIGN KEY (maKH) REFERENCES nguoidung(maND)
        ON UPDATE CASCADE ON DELETE SET NULL,
    INDEX idx_hoadon_ngaylap (ngayLap),
    INDEX idx_hoadon_trangthai (trangThai)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 6. Chi tiết hóa đơn (chốt donGia tại thời điểm bán)
CREATE TABLE chitiethoadon (
    maHD INT NOT NULL,
    maMon INT NOT NULL,
    soLuong INT NOT NULL,
    donGia DECIMAL(12, 2) NOT NULL,
    PRIMARY KEY (maHD, maMon),
    CONSTRAINT chk_cthd_soluong CHECK (soLuong > 0),
    CONSTRAINT chk_cthd_dongia CHECK (donGia >= 0),
    CONSTRAINT fk_cthd_hoadon
        FOREIGN KEY (maHD) REFERENCES hoadon(maHD)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_cthd_monan
        FOREIGN KEY (maMon) REFERENCES monan(maMon)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 7. Nguyên liệu
CREATE TABLE nguyenlieu (
    maNL INT AUTO_INCREMENT PRIMARY KEY,
    tenNL VARCHAR(120) NOT NULL UNIQUE,
    donVi VARCHAR(50) NOT NULL,
    soLuongTon DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
    mucTonToiThieu DECIMAL(12, 3) NOT NULL DEFAULT 5.000,
    CONSTRAINT chk_nguyenlieu_soluongton CHECK (soLuongTon >= 0),
    CONSTRAINT chk_nguyenlieu_muctontoithieu CHECK (mucTonToiThieu >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 8. Phiếu nhập kho
CREATE TABLE phieunhapkho (
    maPhieu INT AUTO_INCREMENT PRIMARY KEY,
    ngayNhap DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    maNguoiLap INT NOT NULL,
    CONSTRAINT fk_pnk_nguoidung
        FOREIGN KEY (maNguoiLap) REFERENCES nguoidung(maND)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 9. Chi tiết phiếu nhập
CREATE TABLE chitietphieunhap (
    maPhieu INT NOT NULL,
    maNL INT NOT NULL,
    soLuong DECIMAL(12, 3) NOT NULL,
    donGiaNhap DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    donViNhap VARCHAR(50) NOT NULL,
    PRIMARY KEY (maPhieu, maNL),
    CONSTRAINT chk_ctpn_soluong CHECK (soLuong > 0),
    CONSTRAINT chk_ctpn_dongianhap CHECK (donGiaNhap >= 0),
    CONSTRAINT fk_ctpn_phieunhap
        FOREIGN KEY (maPhieu) REFERENCES phieunhapkho(maPhieu)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_ctpn_nguyenlieu
        FOREIGN KEY (maNL) REFERENCES nguyenlieu(maNL)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =====================================================================
-- STORED PROCEDURES & TRIGGERS KIỂM TRA RÀNG BUỘC NGHIỆP VỤ
-- =====================================================================

DELIMITER $$

-- Kiểm tra người dùng tồn tại và có đúng vai trò yêu cầu
CREATE PROCEDURE sp_kiem_tra_vai_tro_nguoidung(
    IN p_maND INT,
    IN p_vaiTroMongDoi VARCHAR(20),
    IN p_thongBao VARCHAR(255)
)
BEGIN
    DECLARE v_vaiTro VARCHAR(20) DEFAULT NULL;

    SELECT vaiTro INTO v_vaiTro
    FROM nguoidung
    WHERE maND = p_maND;

    IF v_vaiTro IS NULL OR v_vaiTro <> p_vaiTroMongDoi THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = p_thongBao;
    END IF;
END$$

-- Kiểm tra toàn bộ ràng buộc nghiệp vụ trên bảng hoadon
CREATE PROCEDURE sp_kiem_tra_hoadon(
    IN p_maHD INT,
    IN p_kenhBan VARCHAR(20),
    IN p_trangThai VARCHAR(30),
    IN p_maQD INT,
    IN p_maNV INT,
    IN p_maThuNgan INT,
    IN p_maKH INT
)
BEGIN
    DECLARE v_soMonToiDa INT DEFAULT 10;
    DECLARE v_soDongHienTai INT DEFAULT 0;

    -- Đơn tại quán bắt buộc có nhân viên lập đơn
    IF p_kenhBan = 'TAI_QUAN' AND p_maNV IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Đơn bán tại quán (TAI_QUAN) bắt buộc phải có nhân viên (maNV).';
    END IF;

    -- Đơn tại quán ở trạng thái ĐÃ THANH TOÁN bắt buộc có thu ngân
    IF p_kenhBan = 'TAI_QUAN' AND p_trangThai = 'DA_THANH_TOAN' AND p_maThuNgan IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Đơn bán tại quán chuyển DA_THANH_TOAN bắt buộc phải có thu ngân (maThuNgan).';
    END IF;

    -- Kiểm tra đúng vai trò từng khóa ngoại người dùng
    IF p_maNV IS NOT NULL THEN
        CALL sp_kiem_tra_vai_tro_nguoidung(
            p_maNV,
            'NHAN_VIEN',
            'maNV trên hóa đơn phải thuộc người dùng có vai trò NHAN_VIEN.'
        );
    END IF;

    IF p_maThuNgan IS NOT NULL THEN
        CALL sp_kiem_tra_vai_tro_nguoidung(
            p_maThuNgan,
            'THU_NGAN',
            'maThuNgan trên hóa đơn phải thuộc người dùng có vai trò THU_NGAN.'
        );
    END IF;

    IF p_maKH IS NOT NULL THEN
        CALL sp_kiem_tra_vai_tro_nguoidung(
            p_maKH,
            'KHACH_HANG',
            'maKH trên hóa đơn phải thuộc người dùng có vai trò KHACH_HANG.'
        );
    END IF;

    -- Nếu cập nhật maQD trên hóa đơn đã có chi tiết, đảm bảo không vượt soMonToiDa mới
    IF p_maHD IS NOT NULL THEN
        IF p_maQD IS NOT NULL THEN
            SELECT soMonToiDa INTO v_soMonToiDa
            FROM quydinh
            WHERE maQD = p_maQD;
            SET v_soMonToiDa = COALESCE(v_soMonToiDa, 10);
        ELSE
            SET v_soMonToiDa = 10;
        END IF;

        SELECT COUNT(*) INTO v_soDongHienTai
        FROM chitiethoadon
        WHERE maHD = p_maHD;

        IF v_soDongHienTai > v_soMonToiDa THEN
            SIGNAL SQLSTATE '45000'
                SET MESSAGE_TEXT = 'Số dòng chi tiết hiện tại vượt quá số món tối đa của quy định.';
        END IF;
    END IF;
END$$

-- Kiểm tra giới hạn số dòng chi tiết hóa đơn theo quydinh.soMonToiDa (mặc định 10)
CREATE PROCEDURE sp_kiem_tra_gioi_han_mon_hoadon(
    IN p_maHD INT
)
BEGIN
    DECLARE v_maQD INT DEFAULT NULL;
    DECLARE v_soMonToiDa INT DEFAULT 10;
    DECLARE v_soDong INT DEFAULT 0;

    SELECT maQD INTO v_maQD
    FROM hoadon
    WHERE maHD = p_maHD;

    IF v_maQD IS NOT NULL THEN
        SELECT soMonToiDa INTO v_soMonToiDa
        FROM quydinh
        WHERE maQD = v_maQD;
        SET v_soMonToiDa = COALESCE(v_soMonToiDa, 10);
    ELSE
        SET v_soMonToiDa = 10;
    END IF;

    SELECT COUNT(*) INTO v_soDong
    FROM chitiethoadon
    WHERE maHD = p_maHD;

    IF v_soDong >= v_soMonToiDa THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Mỗi hóa đơn không được vượt quá số món tối đa theo quy định.';
    END IF;
END$$

-- Trigger BEFORE INSERT / UPDATE trên hoadon
CREATE TRIGGER trg_hoadon_before_insert
BEFORE INSERT ON hoadon
FOR EACH ROW
BEGIN
    CALL sp_kiem_tra_hoadon(
        NULL,
        NEW.kenhBan,
        NEW.trangThai,
        NEW.maQD,
        NEW.maNV,
        NEW.maThuNgan,
        NEW.maKH
    );
END$$

CREATE TRIGGER trg_hoadon_before_update
BEFORE UPDATE ON hoadon
FOR EACH ROW
BEGIN
    CALL sp_kiem_tra_hoadon(
        NEW.maHD,
        NEW.kenhBan,
        NEW.trangThai,
        NEW.maQD,
        NEW.maNV,
        NEW.maThuNgan,
        NEW.maKH
    );
END$$

-- Trigger BEFORE INSERT / UPDATE trên chitiethoadon
CREATE TRIGGER trg_cthd_before_insert
BEFORE INSERT ON chitiethoadon
FOR EACH ROW
BEGIN
    CALL sp_kiem_tra_gioi_han_mon_hoadon(NEW.maHD);
END$$

CREATE TRIGGER trg_cthd_before_update
BEFORE UPDATE ON chitiethoadon
FOR EACH ROW
BEGIN
    IF NEW.maHD <> OLD.maHD THEN
        CALL sp_kiem_tra_gioi_han_mon_hoadon(NEW.maHD);
    END IF;
END$$

-- Trigger BEFORE INSERT / UPDATE trên phieunhapkho: người lập phải là ADMIN
CREATE TRIGGER trg_pnk_before_insert
BEFORE INSERT ON phieunhapkho
FOR EACH ROW
BEGIN
    CALL sp_kiem_tra_vai_tro_nguoidung(
        NEW.maNguoiLap,
        'ADMIN',
        'Người lập phiếu nhập kho (maNguoiLap) bắt buộc phải có vai trò ADMIN.'
    );
END$$

CREATE TRIGGER trg_pnk_before_update
BEFORE UPDATE ON phieunhapkho
FOR EACH ROW
BEGIN
    CALL sp_kiem_tra_vai_tro_nguoidung(
        NEW.maNguoiLap,
        'ADMIN',
        'Người lập phiếu nhập kho (maNguoiLap) bắt buộc phải có vai trò ADMIN.'
    );
END$$

-- Trigger bảo vệ tính toàn vẹn khi đổi vaiTro trên nguoidung đã phát sinh chứng từ
CREATE TRIGGER trg_nguoidung_before_update
BEFORE UPDATE ON nguoidung
FOR EACH ROW
BEGIN
    DECLARE v_thamChieu INT DEFAULT 0;

    IF NEW.vaiTro <> OLD.vaiTro THEN
        SELECT (
            (SELECT COUNT(*) FROM hoadon WHERE maNV = OLD.maND OR maThuNgan = OLD.maND OR maKH = OLD.maND)
            +
            (SELECT COUNT(*) FROM phieunhapkho WHERE maNguoiLap = OLD.maND)
        ) INTO v_thamChieu;

        IF v_thamChieu > 0 THEN
            SIGNAL SQLSTATE '45000'
                SET MESSAGE_TEXT = 'Không thể thay đổi vai trò của người dùng đã phát sinh hóa đơn hoặc phiếu nhập.';
        END IF;
    END IF;
END$$

DELIMITER ;
