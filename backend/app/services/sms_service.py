"""短信验证码服务 —— 阿里云号码认证服务·短信认证

个人开发者无需企业资质，无需申请签名/模板。开通即用。
"""

import json
import logging
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.models.sms_code import SmsCode
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)

SMS_CODE_EXPIRE_SECONDS = 300  # 5 分钟


def _gen_code() -> str:
    """6 位数字验证码。

    必须用 secrets：`random` 是进程全局状态，会被 SenseVoice 预加载时的
    `random.seed(固定值)` 固定播种，届时验证码就变成可预测的固定序列。
    """
    return "".join(str(secrets.randbelow(10)) for _ in range(6))


def _get_dypns_client():
    cfg = settings.sms
    from alibabacloud_tea_openapi import models as openapi_models
    from alibabacloud_dypnsapi20170525.client import Client as DypnsClient

    config = openapi_models.Config(
        access_key_id=cfg.access_key_id,
        access_key_secret=cfg.access_key_secret,
        endpoint="dypnsapi.aliyuncs.com",
    )
    return DypnsClient(config)


def send_sms_code(db: Session, phone: str, ip: str):
    cfg = settings.sms
    if not cfg.enabled:
        raise BusinessException("短信服务未启用")

    phone = phone.strip()
    if not phone.isdigit() or len(phone) != 11 or not phone.startswith("1"):
        raise BusinessException("请输入正确的手机号")

    now = datetime.now()

    recent_phone = db.query(SmsCode).filter(
        SmsCode.phone == phone,
        SmsCode.created_at >= now - timedelta(seconds=60),
    ).first()
    if recent_phone:
        raise BusinessException("验证码已发送，请60秒后重试")

    ip_hour_count = db.query(SmsCode).filter(
        SmsCode.ip == ip,
        SmsCode.created_at >= now - timedelta(hours=1),
    ).count()
    if ip_hour_count >= 5:
        raise BusinessException("发送过于频繁，请稍后再试")

    ip_day_count = db.query(SmsCode).filter(
        SmsCode.ip == ip,
        SmsCode.created_at >= now.replace(hour=0, minute=0, second=0, microsecond=0),
    ).count()
    if ip_day_count >= 10:
        raise BusinessException("今日短信发送次数已达上限")

    try:
        from alibabacloud_dypnsapi20170525 import models as dypns_models
        client = _get_dypns_client()

        code = _gen_code()
        req = dypns_models.SendSmsVerifyCodeRequest(
            phone_number=phone,
            sign_name=cfg.sign_name,
            template_code=cfg.template_code,
            template_param=json.dumps({"code": code, "min": "5"}, ensure_ascii=False),
        )
        resp = client.send_sms_verify_code(req)
        body = resp.body
        if body.code == "OK":
            pass
        elif body.code in ("biz.FREQUENCY", "isv.FREQUENCY_LIMIT"):
            raise BusinessException("验证码已发送，请60秒后重试")
        else:
            raise Exception(f"code={body.code}, msg={body.message}")

        logger.info(f"[SMS] Sent to {phone}, request_id={body.request_id}")
    except BusinessException:
        raise
    except Exception as e:
        logger.error(f"[SMS] Send failed for {phone}: {e}")
        raise BusinessException("短信发送失败，请稍后再试")

    record = SmsCode(
        phone=phone,
        code=code,
        ip=ip,
        expires_at=now + timedelta(seconds=SMS_CODE_EXPIRE_SECONDS),
    )
    db.add(record)
    db.commit()


def verify_sms_code(db: Session, phone: str, code: str) -> bool:
    """本地验证短信验证码（5分钟有效，一次性使用）"""
    if not settings.sms.enabled:
        return True

    record = db.query(SmsCode).filter(
        SmsCode.phone == phone,
        SmsCode.code == code,
        SmsCode.used == False,
        SmsCode.expires_at > datetime.now(),
    ).order_by(SmsCode.created_at.desc()).first()

    if not record:
        return False

    record.used = True
    db.commit()
    return True
