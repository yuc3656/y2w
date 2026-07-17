"""验证码服务 —— 阿里云验证码2.0（滑块/点选图片）

前端加载 SDK 完成验证后回调得到 CaptchaVerifyParam，
后端调用 VerifyIntelligentCaptcha 接口校验。
"""

import logging

from app.config import settings

logger = logging.getLogger(__name__)


def verify_captcha(captcha_verify_param: str) -> bool:
    """
    调用阿里云 VerifyIntelligentCaptcha API 验证。

    Args:
        captcha_verify_param: 前端回调的验证参数，原封不动传入

    Returns:
        bool: 是否验证通过
    """
    cfg = settings.captcha
    if not cfg.app_key or not cfg.scene_id:
        logger.warning("[CAPTCHA] Not configured, allowing through")
        return True  # 未配置时放行

    try:
        from alibabacloud_captcha20230305.client import Client
        from alibabacloud_captcha20230305 import models
        from alibabacloud_tea_openapi.models import Config

        config = Config(
            access_key_id=settings.sms.access_key_id,
            access_key_secret=settings.sms.access_key_secret,
            endpoint=cfg.endpoint,
        )
        client = Client(config)

        req = models.VerifyIntelligentCaptchaRequest(
            captcha_verify_param=captcha_verify_param,
            scene_id=cfg.scene_id,
        )
        resp = client.verify_intelligent_captcha(req)
        body = resp.body

        if body.result and body.result.verify_result:
            return True

        logger.warning(
            f"[CAPTCHA] Verify failed: code={body.result.verify_code if body.result else 'N/A'}, "
            f"msg={body.message}"
        )
        return False
    except Exception as e:
        logger.error(f"[CAPTCHA] Verify error: {e}")
        return False
