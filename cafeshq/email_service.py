"""Khung dịch vụ gửi email qua SMTP cho hệ thống CAFE ZQ.

TODO (Giai đoạn tiếp theo):
- Tích hợp gửi mã khôi phục mật khẩu cho chức năng Quên mật khẩu (forgot-pass).
- Tích hợp gửi email xác nhận đơn hàng online cho khách hàng có đăng ký email.
"""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

logger = logging.getLogger(__name__)


def send_mail(to: str, subject: str, body: str) -> bool:
    """Gửi email văn bản thuần qua cấu hình SMTP trong .env.

    Nếu chưa cấu hình SMTP_HOST thì chỉ ghi log thông tin để phục vụ môi trường phát triển.
    """
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port_raw = os.getenv("SMTP_PORT", "587").strip() or "587"
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    smtp_from = os.getenv("SMTP_FROM", smtp_user or "noreply@cafezq.local").strip()

    if not smtp_host:
        logger.info(
            "[EMAIL-DEV-LOG] Chưa cấu hình SMTP_HOST. Bỏ qua gửi thật tới=%s | Tiêu đề=%s | Nội dung=%s",
            to,
            subject,
            body,
        )
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_from
    msg["To"] = to
    msg.set_content(body)

    port = int(smtp_port_raw)
    with smtplib.SMTP(smtp_host, port, timeout=10) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        if smtp_user:
            server.login(smtp_user, smtp_password)
        server.send_message(msg)

    logger.info("Đã gửi email tới %s với tiêu đề %r", to, subject)
    return True
