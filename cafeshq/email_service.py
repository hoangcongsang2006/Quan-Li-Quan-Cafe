"""Dịch vụ gửi email (mã OTP khôi phục mật khẩu & thông báo) qua Flask-Mail cho CAFE SHQ."""

import logging

from flask_mail import Message

from cafeshq import app, mail

logger = logging.getLogger(__name__)


def send_mail(to, subject, body, html=None):
    if not app.config.get("MAIL_SERVER"):
        logger.info("[EMAIL-DEV-LOG] Chưa cấu hình SMTP_HOST | To=%s | Subject=%s | Body=%s", to, subject, body)
        print(f"[EMAIL-DEV-LOG] To={to} | Subject={subject} | {body}", flush=True)
        return False

    sender = app.config.get("MAIL_DEFAULT_SENDER") or app.config.get("MAIL_USERNAME")
    msg = Message(subject=subject, sender=sender, recipients=[to], body=body)
    if html:
        msg.html = html
    mail.send(msg)
    logger.info("Đã gửi email tới %s với tiêu đề %r", to, subject)
    return True


def send_otp_email(to_email, otp):
    subject = "[CAFE SHQ] Mã OTP khôi phục mật khẩu"
    body = f"Mã xác thực (OTP) lấy lại mật khẩu của bạn là: {otp}"
    html = f"""
    <div style="font-family: Arial, sans-serif; max-width: 520px; margin: auto; border: 1px solid #ebd9c6; border-radius: 10px; overflow: hidden;">
      <div style="background-color: #7B3A10; padding: 18px; text-align: center; color: #ffffff;">
        <h2 style="margin: 0; letter-spacing: 2px;">CAFE SHQ</h2>
      </div>
      <div style="padding: 24px; background-color: #ffffff; color: #4A2511;">
        <p>Xin chào,</p>
        <p>Bạn vừa yêu cầu lấy lại mật khẩu tại <strong>CAFE SHQ</strong>. Mã xác thực (OTP) của bạn là:</p>
        <div style="text-align: center; margin: 20px 0;">
          <span style="display: inline-block; padding: 12px 28px; font-size: 26px; font-weight: bold; letter-spacing: 6px; background: #FFF3E6; color: #7B3A10; border: 1px dashed #7B3A10; border-radius: 8px;">{otp}</span>
        </div>
        <p style="font-size: 13px; color: #777;">Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email này.</p>
      </div>
    </div>
    """
    return send_mail(to_email, subject, body, html=html)
