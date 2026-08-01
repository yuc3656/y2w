"""邮件告警服务"""

import logging
import smtplib
from datetime import datetime
from email.mime.text import MIMEText

from app.config import settings

logger = logging.getLogger(__name__)


def _send_email(subject: str, body: str) -> bool:
    """底层邮件发送。返回是否成功，发送失败不抛异常。"""
    cfg = settings.email
    if not cfg.enabled or not cfg.to_addrs:
        logger.warning("邮件未启用或收件人为空，跳过发送")
        return False

    try:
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
        return True
    except Exception as e:
        logger.error(f"Failed to send email: {e}")
        return False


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

        if _send_email(subject, body):
            logger.info(f"Anomaly alert email sent: {anomaly_type}")
        else:
            logger.error(f"Anomaly alert email send failed: {anomaly_type}")
    except Exception as e:
        logger.error(f"Failed to send anomaly alert email: {e}")


def send_failure_alert(tasks: list[dict]):
    """发送转写任务失败预警邮件。

    Args:
        tasks: 失败任务列表，每个元素包含:
            - task_id: 任务ID
            - created_at: 创建时间
            - error_message: 错误信息
            - user_no: 用户编号
            - original_filename: 文件名
            - asr_model: ASR模型
    """
    cfg = settings.email
    if not cfg.enabled or not cfg.to_addrs:
        return

    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        count = len(tasks)
        subject = f"[Y2W 预警] {count} 个转写任务失败 - {now_str}"

        lines = [
            "⚠️ Y2W 转写任务失败预警",
            "",
            f"检测时间：{now_str}",
            f"失败数量：{count} 个任务",
            "",
            "────────────────────────────────────",
        ]

        for i, t in enumerate(tasks, 1):
            created = t.get("created_at", "")
            if hasattr(created, "strftime"):
                created = created.strftime("%Y-%m-%d %H:%M:%S")
            lines.extend([
                f"【任务 #{i}】",
                f"  任务ID：{t.get('task_id', '-')}",
                f"  文件名：{t.get('original_filename', '-')}",
                f"  创建时间：{created}",
                f"  ASR模型：{t.get('asr_model', '-')}",
                f"  错误信息：{t.get('error_message', '-')}",
                f"  用户：{t.get('user_no', '-')}",
                "",
            ])

        lines.extend([
            "────────────────────────────────────",
            "",
            "请及时排查系统问题。",
        ])

        body = "\n".join(lines)
        if _send_email(subject, body):
            logger.info(f"Failure alert email sent: {count} tasks")
        else:
            logger.error(f"Failure alert email send failed: {count} tasks")
    except Exception as e:
        logger.error(f"Failed to send failure alert email: {e}")


def send_feedback_alert(feedback: dict):
    """新反馈创建提醒。每张反馈单仅在创建时调用一次。"""
    cfg = settings.email
    if not cfg.enabled or not cfg.to_addrs:
        return

    try:
        category_labels = {
            "task_failure": "任务失败",
            "bug": "功能异常/Bug",
            "suggestion": "功能建议",
            "question": "使用咨询",
            "other": "其他",
        }
        created = feedback.get("created_at")
        if hasattr(created, "strftime"):
            created = created.strftime("%Y-%m-%d %H:%M:%S")
        content = str(feedback.get("content") or "")
        if len(content) > 1000:
            content = content[:1000] + "……"
        category = category_labels.get(feedback.get("category"), feedback.get("category") or "-")
        subject = f"[Y2W 反馈] 待回复：{feedback.get('feedback_no', '-')} - {feedback.get('title', '-')}"
        body = "\n".join([
            "Y2W 收到一张新的用户反馈单",
            "",
            f"反馈编号：{feedback.get('feedback_no', '-')}",
            f"分类：{category}",
            f"用户编号：{feedback.get('user_no', '-')}",
            f"标题：{feedback.get('title', '-')}",
            f"关联任务：{feedback.get('related_task_id') or '-'}",
            f"创建时间：{created or '-'}",
            "",
            "用户描述：",
            content,
            "",
            "请登录 Y2W 反馈中心处理。后续会话消息不会重复发送邮件。",
        ])
        if _send_email(subject, body):
            logger.info("Feedback alert email sent: %s", feedback.get("feedback_no"))
        else:
            logger.error("Feedback alert email send failed: %s", feedback.get("feedback_no"))
    except Exception as e:
        logger.error(f"Failed to send feedback alert email: {e}")
