"""邮件告警服务"""

import logging
import smtplib
from datetime import datetime
from email.mime.text import MIMEText

from app.config import settings

logger = logging.getLogger(__name__)


def send_anomaly_alert(user_no: int | None, anomaly_type: str, detail: str):
    """发送异常告警邮件。发送失败不抛异常，仅记录日志。"""
    cfg = settings.email
    if not cfg.enabled or not cfg.to_addrs:
        return

    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        subject = f"[Y2W告警] 异常行为检测 - {anomaly_type}"
        body = (
            f"时间: {now_str}\n"
            f"异常类型: {anomaly_type}\n"
            f"用户编号: {user_no or '未知'}\n"
            f"详情: {detail}\n"
            f"\n---\n此邮件由 Y2W 异常检测系统自动发送"
        )

        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = cfg.from_addr
        msg["To"] = cfg.to_addrs

        if cfg.smtp_port == 587:
            server = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10)
            server.starttls()
        else:
            server = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=10)

        server.login(cfg.username, cfg.password)
        server.sendmail(cfg.from_addr, cfg.to_addrs.split(","), msg.as_string())
        server.quit()

        logger.info(f"Anomaly alert email sent: {anomaly_type}")
    except Exception as e:
        logger.error(f"Failed to send anomaly alert email: {e}")
